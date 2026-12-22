import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.auth_helpers import login


def test_douyin_downloads_are_authenticated_and_separate(data_dir, monkeypatch):
    gate = threading.Event()
    started = threading.Event()
    app = create_app(Settings(), start_worker=False)

    class Process:
        def __init__(self, args, **kwargs):
            assert args[-1] == "https://www.douyin.com/video/123"
            assert kwargs["stdout"] is not None
            self.done = False
            self.stdout = self.lines()

        def lines(self):
            yield "Chrome đã mở. Nếu cần, hãy đăng nhập và phát video bạn muốn tải.\n"
            started.set()
            assert gate.wait(5)
            yield "Đang tải video...\n"

        def wait(self):
            directory = app.state.douyin.directory
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "123.mp4").write_bytes(b"video")
            self.done = True
            return 0

        def poll(self):
            return 0 if self.done else None

        def terminate(self):
            gate.set()

    monkeypatch.setattr("app.douyin_download.subprocess.Popen", Process)
    with TestClient(app) as client:
        assert client.get("/api/douyin/downloads").status_code == 401
        assert client.post("/api/douyin/downloads", json={"url": "https://www.douyin.com/video/123"}).status_code == 401
        login(client)
        assert client.get("/api/douyin/downloads").json() == []
        assert client.post("/api/douyin/downloads", json={"url": "https://www.douyin.com/video/123"}).status_code == 202
        assert started.wait(5)
        assert client.get("/api/douyin/status").json()["status"] == "waiting"
        assert client.post("/api/douyin/downloads", json={"url": "https://www.douyin.com/video/456"}).status_code == 409
        gate.set()
        for _ in range(100):
            if client.get("/api/douyin/status").json()["status"] == "completed":
                break
            time.sleep(0.01)
        assert client.get("/api/douyin/status").json()["status"] == "completed"
        videos = client.get("/api/douyin/downloads").json()
        assert len(videos) == 1
        assert videos[0]["id"] == "123" and videos[0]["size_bytes"] == 5
        assert client.get("/api/douyin/downloads/123").content == b"video"
        rednote = "rednote_6aef35b5000000000602fb76"
        (app.state.douyin.directory / f"{rednote}.mp4").write_bytes(b"rednote")
        assert {item["id"] for item in client.get("/api/douyin/downloads").json()} == {"123", rednote}
        assert client.get(f"/api/douyin/downloads/{rednote}").content == b"rednote"
        assert client.get("/api/douyin/downloads/not-a-number").status_code == 404
        assert client.get("/api/jobs").json() == []


def test_douyin_download_failure_is_visible(data_dir, monkeypatch):
    class Process:
        def __init__(self, _args, **_kwargs):
            self.stdout = iter(["Lỗi: Link video không hợp lệ.\n"])

        def wait(self):
            return 1

        def poll(self):
            return 1

    monkeypatch.setattr("app.douyin_download.subprocess.Popen", Process)
    with TestClient(create_app(Settings(), start_worker=False)) as client:
        login(client)
        assert client.post("/api/douyin/downloads", json={"url": "https://example.com"}).status_code == 202
        for _ in range(100):
            status = client.get("/api/douyin/status").json()
            if status["status"] == "failed":
                break
            time.sleep(0.01)
        assert status == {"status": "failed", "message": "Link video không hợp lệ."}
        assert client.get("/api/douyin/downloads").json() == []


@pytest.mark.parametrize("video_id", [
    "123", "rednote_6aef35b5000000000602fb76", "tiktok_7705835423964138770", "facebook_1164599729758425",
])
def test_import_download_creates_job_and_keeps_original(data_dir, media, video_id):
    app = create_app(Settings(), start_worker=False)
    directory = app.state.douyin.directory
    directory.mkdir(parents=True, exist_ok=True)
    original = directory / f"{video_id}.mp4"
    original.write_bytes(media["sample"].read_bytes())
    with TestClient(app) as client:
        assert client.post(f"/api/douyin/downloads/{video_id}/import").status_code == 401
        assert client.delete(f"/api/douyin/downloads/{video_id}").status_code == 401
        login(client)
        assert [item["id"] for item in client.get("/api/douyin/downloads").json()] == [video_id]
        assert client.get(f"/api/douyin/downloads/{video_id}").content == original.read_bytes()
        response = client.post(f"/api/douyin/downloads/{video_id}/import")
        assert response.status_code == 201
        job = response.json()
        assert job["filename"] == f"{video_id}.mp4"
        assert job["status"] == "queued"
        assert job["options"]["subtitle_source"] == "audio"
        assert (data_dir / job["id"] / "input.mp4").read_bytes() == original.read_bytes()
        assert [item["id"] for item in client.get("/api/douyin/downloads").json()] == [video_id]
        assert [item["id"] for item in client.get("/api/jobs").json()] == [job["id"]]
        assert client.delete(f"/api/douyin/downloads/{video_id}").status_code == 204
        assert not original.exists()
        assert (data_dir / job["id"] / "input.mp4").read_bytes() == media["sample"].read_bytes()
        assert client.get("/api/douyin/downloads").json() == []
        assert client.get(f"/api/jobs/{job['id']}").status_code == 200
        assert client.delete(f"/api/douyin/downloads/{video_id}").status_code == 404


def test_delete_download_reports_errors_and_preserves_other_files(data_dir, monkeypatch):
    app = create_app(Settings(), start_worker=False)
    directory = app.state.douyin.directory
    directory.mkdir(parents=True, exist_ok=True)
    target, other = directory / "123.mp4", directory / "456.mp4"
    target.write_bytes(b"video")
    other.write_bytes(b"other")
    original_unlink = Path.unlink

    def unlink(path, *args, **kwargs):
        if path == target:
            raise PermissionError("locked")
        return original_unlink(path, *args, **kwargs)

    with TestClient(app) as client:
        login(client)
        assert client.delete("/api/douyin/downloads/invalid").status_code == 404
        monkeypatch.setattr(Path, "unlink", unlink)
        response = client.delete("/api/douyin/downloads/123")
        assert response.status_code == 500
        assert response.json()["error"]["code"] == "DELETE_FAILED"
        assert target.read_bytes() == b"video"
        assert other.read_bytes() == b"other"


def test_import_rejects_missing_invalid_and_oversized_downloads(data_dir, media):
    app = create_app(Settings(), start_worker=False)
    directory = app.state.douyin.directory
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "123.mp4").write_bytes(b"not a video")
    with TestClient(app) as client:
        login(client)
        assert client.post("/api/douyin/downloads/invalid/import").status_code == 404
        assert client.post("/api/douyin/downloads/999/import").status_code == 404
        response = client.post("/api/douyin/downloads/123/import")
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "BAD_VIDEO"
        (directory / "123.mp4").write_bytes(media["sample"].read_bytes())
        app.state.settings.max_upload_mb = 0
        response = client.post("/api/douyin/downloads/123/import")
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "TOO_LARGE"
        assert client.get("/api/jobs").json() == []


def test_shortcut_api_returns_protected_download_and_keeps_prior_result(data_dir, monkeypatch):
    gate = threading.Event()
    opened = threading.Event()
    key = "a" * 40
    app = create_app(Settings(shortcut_api_key=key), start_worker=False)

    class Process:
        def __init__(self, args, **_kwargs):
            assert "--reuse-existing" in args
            self.done = False
            self.stdout = self.lines()

        def lines(self):
            yield "Chrome đã mở. Đang tìm video.\n"
            opened.set()
            assert gate.wait(5)
            directory = app.state.douyin.directory
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "123.mp4").write_bytes(b"video")
            yield "VIDEO_ID:123\n"

        def wait(self):
            self.done = True
            return 0

        def poll(self):
            return 0 if self.done else None

        def terminate(self):
            gate.set()

    monkeypatch.setattr("app.douyin_download.subprocess.Popen", Process)
    headers = {"Authorization": f"Bearer {key}"}
    with TestClient(app) as client:
        url = "/api/shortcuts/downloads"
        assert client.post(url, json={"url": "https://www.douyin.com/video/123"}).status_code == 401
        assert client.post(url, headers={"Authorization": "Bearer wrong"}, json={"url": "x"}).status_code == 401
        assert client.post(url, headers=headers, json={"url": "  "}).status_code == 422
        response = client.post(url, headers=headers, json={"url": "https://www.douyin.com/video/123"})
        assert response.status_code == 202
        first_id = response.json()["task_id"]
        assert opened.wait(5)
        assert client.get(f"{url}/{first_id}", headers=headers).json()["status"] == "waiting"
        assert client.post(url, headers=headers, json={"url": "https://www.douyin.com/video/123"}).status_code == 409
        gate.set()
        for _ in range(100):
            status = client.get(f"{url}/{first_id}", headers=headers).json()
            if status["status"] == "completed":
                break
            time.sleep(0.01)
        assert status["download_url"] == "http://testserver/api/shortcuts/videos/123.mp4"
        download_response = client.get(status["download_url"])
        assert download_response.content == b"video"
        assert download_response.headers["content-type"] == "video/mp4"
        assert 'filename="123.mp4"' in download_response.headers["content-disposition"]
        assert client.get("/api/shortcuts/videos/123", headers=headers).content == b"video"
        second = client.post(url, headers=headers, json={"url": "https://www.douyin.com/video/123"}).json()
        assert second["task_id"] != first_id
        assert client.get(f"{url}/{first_id}", headers=headers).json()["download_url"] == status["download_url"]
        assert client.get(f"{url}/missing", headers=headers).status_code == 404


def test_shortcut_api_fails_closed_and_surfaces_download_failure(data_dir, monkeypatch):
    app = create_app(Settings(), start_worker=False)
    with TestClient(app) as client:
        assert client.post("/api/shortcuts/downloads", json={"url": "x"}).status_code == 503

    class Process:
        def __init__(self, _args, **_kwargs):
            self.stdout = iter(["Lỗi: Không lấy được video.\n"])

        def wait(self):
            return 1

        def poll(self):
            return 1

    monkeypatch.setattr("app.douyin_download.subprocess.Popen", Process)
    key = "b" * 40
    headers = {"Authorization": f"Bearer {key}"}
    with TestClient(create_app(Settings(shortcut_api_key=key), start_worker=False)) as client:
        response = client.post("/api/shortcuts/downloads", headers=headers, json={"url": "x"})
        task_id = response.json()["task_id"]
        for _ in range(100):
            status = client.get(f"/api/shortcuts/downloads/{task_id}", headers=headers).json()
            if status["status"] == "failed":
                break
            time.sleep(0.01)
        assert status["message"] == "Không lấy được video."
        assert "download_url" not in status


@pytest.mark.parametrize("wait", [False, True])
def test_shortcut_reuses_existing_video_through_real_subprocess(data_dir, media, wait):
    key = "c" * 40
    headers = {"Authorization": f"Bearer {key}"}
    app = create_app(Settings(shortcut_api_key=key), start_worker=False)
    directory = app.state.douyin.directory
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "123.mp4").write_bytes(media["sample"].read_bytes())
    with TestClient(app) as client:
        endpoint = "/api/shortcuts/downloads/wait" if wait else "/api/shortcuts/downloads"
        response = client.post(endpoint, headers=headers, json={
            "url": "xem ngay vidoe của tôi https://www.douyin.com/jingxuan?modal_id=123 , vidoe rất hay",
        })
        assert response.status_code == (200 if wait else 202)
        task_id = response.json()["task_id"]
        if wait:
            status = response.json()
        else:
            for _ in range(500):
                status = client.get(f"/api/shortcuts/downloads/{task_id}", headers=headers).json()
                if status["status"] in ("failed", "completed"):
                    break
                time.sleep(0.01)
        assert status["status"] == "completed", status
        assert client.get(status["download_url"]).content == media["sample"].read_bytes()


def test_shortcut_wait_returns_link_only_after_download(data_dir, monkeypatch):
    gate = threading.Event()
    opened = threading.Event()
    finished = threading.Event()
    key = "d" * 40
    app = create_app(Settings(shortcut_api_key=key), start_worker=False)

    class Process:
        def __init__(self, _args, **_kwargs):
            self.done = False
            self.stdout = self.lines()

        def lines(self):
            yield "Chrome đã mở. Đang tìm video.\n"
            opened.set()
            assert gate.wait(5)
            directory = app.state.douyin.directory
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "123.mp4").write_bytes(b"video")
            yield "VIDEO_ID:123\n"

        def wait(self):
            self.done = True
            return 0

        def poll(self):
            return 0 if self.done else None

        def terminate(self):
            gate.set()

    monkeypatch.setattr("app.douyin_download.subprocess.Popen", Process)
    headers = {"Authorization": f"Bearer {key}"}
    with TestClient(app) as client:
        path = "/api/shortcuts/downloads/wait"
        body = {"url": "https://www.douyin.com/video/123"}
        assert client.post(path, json=body).status_code == 401
        responses = []

        def send():
            responses.append(client.post(path, headers=headers, json=body))
            finished.set()

        thread = threading.Thread(target=send)
        thread.start()
        try:
            assert opened.wait(5)
            assert not finished.wait(0.2)
        finally:
            gate.set()
            thread.join(5)
        assert finished.is_set()
        response = responses[0]
        assert response.status_code == 200
        assert response.json()["status"] == "completed"
        assert client.get(response.json()["download_url"]).content == b"video"


def test_shortcut_wait_reports_failure_and_timeout(data_dir, monkeypatch):
    key = "e" * 40
    app = create_app(Settings(shortcut_api_key=key), start_worker=False)
    manager = app.state.douyin
    monkeypatch.setattr(manager, "start_shortcut", lambda _url: ("task123", {"status": "starting", "message": ""}))
    monkeypatch.setattr(manager, "shortcut_status", lambda _task: {
        "status": "failed", "message": "Không lấy được video.",
    })
    headers = {"Authorization": f"Bearer {key}"}
    with TestClient(app) as client:
        path = "/api/shortcuts/downloads/wait"
        response = client.post(path, headers=headers, json={"url": "https://www.douyin.com/video/123"})
        assert response.status_code == 502
        assert response.json()["error"] == {"code": "DOWNLOAD_FAILED", "message": "Không lấy được video."}
        monkeypatch.setattr(manager, "shortcut_status", lambda _task: {"status": "waiting", "message": ""})
        monkeypatch.setattr("app.api.shortcuts.WAIT_SECONDS", 0.01)
        response = client.post(path, headers=headers, json={"url": "https://www.douyin.com/video/123"})
        assert response.status_code == 504
        assert "task123" in response.json()["error"]["message"]
