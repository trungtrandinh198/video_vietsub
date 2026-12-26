import io
import json
import wave

import httpx
import pytest
from fastapi.testclient import TestClient
from google.auth.exceptions import DefaultCredentialsError

from app.config import Settings, get_settings, reset_settings_cache
from app.main import create_app
from app.model_manager import CATALOG
from app.models import Job, ModelDefault, SegmentRow
from app.pipeline.translate.llama_backend import OllamaTranslator
from tests.auth_helpers import login

QWEN = CATALOG["qwen-1.5b"]


def test_gemini_quota_reads_google_limits_and_paginated_samples(data_dir, monkeypatch):
    class Credentials:
        def refresh(self, request):
            pass

        def apply(self, headers):
            headers["authorization"] = "Bearer test-token"

    monkeypatch.setattr("app.pipeline.gemini_quota.google.auth.default", lambda **_: (Credentials(), None))
    calls = []

    def handle(_transport, req):
        assert req.headers["authorization"] == "Bearer test-token"
        calls.append(req)
        if req.url.host == "serviceusage.googleapis.com":
            assert req.url.params["view"] == "FULL"
            return httpx.Response(200, json={"metrics": [{
                "metric": "generativelanguage.googleapis.com/example", "displayName": "Requests",
                "consumerQuotaLimits": [{"unit": "1/min/{project}", "quotaBuckets": [
                    {"effectiveLimit": "20", "dimensions": {"model": "flash"}},
                ]}],
            }]})
        assert req.url.host == "monitoring.googleapis.com"
        series = {
            "metric": {"labels": {"quota_metric": "example", "limit_name": "per-minute"}},
            "resource": {"labels": {"location": "global"}},
            "points": [{"value": {"int64Value": "4"}, "interval": {"endTime": "2025-01-01T00:00:00Z"}}],
        }
        if "pageToken" not in req.url.params:
            return httpx.Response(200, json={"timeSeries": [series], "nextPageToken": "next"})
        series["points"][0]["value"]["int64Value"] = "2"
        return httpx.Response(200, json={"timeSeries": [series]})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    app = create_app(Settings(gemini_quota_project_id="test-project"), start_worker=False)
    with TestClient(app) as c:
        login(c)
        response = c.get("/api/model-settings/usage/gemini")
    assert response.status_code == 200
    data = response.json()
    assert data["project"] == "test-project" and len(calls) == 3
    assert data["limits"][0]["value"] == "20"
    assert data["limits"][0]["dimensions"] == {"model": "flash"}
    assert len(data["usage"]) == 1 and data["usage"][0]["value"] == "4"


@pytest.mark.parametrize("failure", ["credentials", "permission", "missing"])
def test_gemini_quota_reports_unavailable_without_inventing_zero(data_dir, monkeypatch, failure):
    class Credentials:
        def refresh(self, request):
            pass

        def apply(self, headers):
            pass

    def credentials(**_):
        if failure == "credentials":
            raise DefaultCredentialsError("private credential details")
        return Credentials(), None

    monkeypatch.setattr("app.pipeline.gemini_quota.google.auth.default", credentials)
    monkeypatch.setattr(
        httpx.HTTPTransport, "handle_request",
        lambda *_: httpx.Response(403) if failure == "permission" else httpx.Response(200, json={}),
    )
    app = create_app(Settings(gemini_quota_project_id="test-project"), start_worker=False)
    with TestClient(app) as c:
        login(c)
        response = c.get("/api/model-settings/usage/gemini")
    if failure == "missing":
        assert response.json()["limits"] == [] and response.json()["usage"] == []
    else:
        assert response.status_code in (502, 503)
        assert "private credential details" not in response.text


def test_project_gemini_key_overrides_shell_only_when_set(data_dir, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GEMINI_API_KEY", "shell-key")
    monkeypatch.setenv("DEEPL_API_KEY", "shell-deepl")
    env = tmp_path / ".env"
    env.write_text('GEMINI_API_KEY="project-key"\nDEEPL_API_KEY=file-deepl\n')
    assert get_settings().gemini_api_key.get_secret_value() == "project-key"
    assert get_settings().deepl_api_key.get_secret_value() == "shell-deepl"
    env.write_text("GEMINI_API_KEY=\n")
    reset_settings_cache()
    assert get_settings().gemini_api_key.get_secret_value() == "shell-key"


@pytest.mark.parametrize("recover", [True, False])
def test_gemini_503_retry(data_dir, monkeypatch, recover):
    monkeypatch.setenv("GEMINI_API_KEY", "test-google-key")
    app = create_app(Settings(), start_worker=False)
    waits = []
    calls = []
    monkeypatch.setattr("app.pipeline.translate.gemini.sleep", waits.append)

    def handle(_transport, req):
        calls.append((req.url, req.content))
        if recover and len(calls) == 3:
            return httpx.Response(200, json={"status": "completed", "steps": [
                {"type": "model_output", "content": [{"type": "text", "text": '{"line_0":"Xin chào"}'}]},
            ]})
        return httpx.Response(503, headers={"Retry-After": "3"} if len(calls) == 2 else {})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    with TestClient(app) as c:
        login(c)
        model = "gemini-4-hydrogen" if recover else "gemini-2.5-flash"
        response = c.post("/api/model-settings/test", json={"value": model})
        assert waits == [1, 3] and calls == [calls[0]] * 3
        if recover:
            assert response.is_success and "Xin chào" in response.text
        else:
            assert response.status_code == 502 and "503" in response.text and model in response.text


def test_gemini_invalid_key_error(data_dir, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-google-key")
    app = create_app(Settings(), start_worker=False)
    error = {"message": "private provider error", "details": [{"reason": "API_KEY_INVALID"}]}
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", lambda *_: httpx.Response(400, json={"error": error}))
    with TestClient(app) as c:
        login(c)
        response = c.post("/api/model-settings/test", json={"value": "gemini"})
        assert response.status_code == 502 and "API_KEY_INVALID" in response.text
        assert "private provider error" not in response.text and "test-google-key" not in response.text


@pytest.mark.parametrize("model_id", ["gemini", "gemini-4-hydrogen"])
@pytest.mark.parametrize("mode,expected_calls", [("separate", 3), ("joint", 1), ("full", 1)])
def test_gemini_manual_translation_instructions_are_scoped_to_request(
    data_dir, media, monkeypatch, model_id, mode, expected_calls,
):
    monkeypatch.setenv("GEMINI_API_KEY", "test-google-key")
    app = create_app(Settings(), start_worker=False)
    calls = []

    def handle(_transport, req):
        body = json.loads(req.content)
        hydrogen = model_id == "gemini-4-hydrogen"
        payload = json.loads(body["input"] if hydrogen else body["contents"][0]["parts"][0]["text"])
        system = body["system_instruction"] if hydrogen else body["systemInstruction"]["parts"][0]["text"]
        assert "user_instruction" in system
        calls.append(payload)
        result = {key: f"Dịch {text}" for key, text in payload["lines"].items()}
        if hydrogen:
            return httpx.Response(200, json={"status": "completed", "steps": [
                {"type": "model_output", "content": [{"type": "text", "text": json.dumps(result)}]},
            ]})
        return httpx.Response(200, json={"candidates": [{
            "finishReason": "STOP", "content": {"parts": [{"text": json.dumps(result)}]},
        }]})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    with TestClient(app) as c:
        login(c)
        with app.state.worker.db.session() as db:
            db.merge(ModelDefault(stage="translate", model_id=model_id))
        job = c.post("/api/jobs", files={"file": ("clip.mp4", media["sample"].read_bytes(), "video/mp4")}).json()
        while app.state.worker.run_once():
            pass
        url = f"/api/jobs/{job['id']}/segments"
        original = c.get(url).json()
        response = c.post(f"{url}/translate-all?translation_mode={mode}",
                          json={"instructions": "  Đây là tiếng Quảng Đông  "})
        assert response.status_code == 200 and len(calls) == expected_calls
        assert all(call["user_instruction"] == "Đây là tiếng Quảng Đông" for call in calls)
        assert c.get(url).json() == original
        calls.clear()
        assert c.post(f"{url}/translate-all?translation_mode={mode}").status_code == 200
        assert len(calls) == expected_calls and all("user_instruction" not in call for call in calls)
        assert c.post(f"{url}/translate-all", json={"instructions": "x" * 2001}).status_code == 422
        with app.state.worker.db.session() as db:
            db.merge(ModelDefault(stage="translate", model_id="deepl"))
        response = c.post(f"{url}/translate-all?translation_mode={mode}", json={"instructions": "Tiếng Quảng Đông"})
        assert response.status_code == 422 and "Gemini" in response.text and len(calls) == expected_calls


@pytest.mark.parametrize("model_id", ["gemini", "gemini-4-hydrogen"])
def test_gemini_full_translation_sends_all_lines_once_and_rejects_incomplete(data_dir, media, monkeypatch, model_id):
    monkeypatch.setenv("GEMINI_API_KEY", "test-google-key")
    app = create_app(Settings(), start_worker=False)
    calls = []

    def handle(_transport, req):
        body = json.loads(req.content)
        hydrogen = model_id == "gemini-4-hydrogen"
        payload = json.loads(body["input"] if hydrogen else body["contents"][0]["parts"][0]["text"])
        calls.append(payload)
        assert len(payload["lines"]) == 44
        assert payload["lines"]["line_5"] == "句6"
        assert payload["timings"]["line_5"] == {"start_ms": 6000, "end_ms": 6900}
        assert payload["previous"] == []
        result = {key: f"Việt {value}" for key, value in reversed(list(payload["lines"].items()))}
        if len(calls) == 2:
            result.pop("line_1")
        if hydrogen:
            return httpx.Response(200, json={"status": "completed", "steps": [
                {"type": "model_output", "content": [{"type": "text", "text": json.dumps(result)}]},
            ]})
        return httpx.Response(200, json={"candidates": [{
            "finishReason": "STOP", "content": {"parts": [{"text": json.dumps(result)}]},
        }]})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    with TestClient(app) as c:
        login(c)
        with app.state.worker.db.session() as db:
            db.merge(ModelDefault(stage="translate", model_id=model_id))
        job = c.post("/api/jobs", files={"file": ("clip.mp4", media["sample"].read_bytes(), "video/mp4")}).json()
        while app.state.worker.run_once():
            pass
        url = f"/api/jobs/{job['id']}/segments"
        with app.state.worker.db.session() as db:
            db.query(SegmentRow).filter_by(job_id=job["id"]).delete()
            db.add_all(SegmentRow(job_id=job["id"], idx=i, start_ms=i * 1000, end_ms=i * 1000 + 900,
                                  zh="" if i == 5 else f"句{i}", vi="Nháp cũ") for i in range(45))
        before = c.get(url).json()
        response = c.post(f"{url}/translate-all?translation_mode=full")
        assert response.status_code == 200 and len(calls) == 1
        result = response.json()
        assert len(result["translations"]) == 44 and result["errors"] == {}
        assert result["translations"]["6"] == "Việt 句6" and "5" not in result["translations"]
        assert c.get(url).json() == before
        response = c.post(f"{url}/translate-all?translation_mode=full")
        assert response.status_code == 502 and "thiếu" in response.text
        assert len(calls) == 2 and c.get(url).json() == before
        with app.state.worker.db.session() as db:
            db.merge(ModelDefault(stage="translate", model_id="deepl"))
        response = c.post(f"{url}/translate-all?translation_mode=full")
        assert response.status_code == 422 and "Gemini" in response.text and len(calls) == 2


@pytest.mark.parametrize("model_id,remote", [
    ("gemini", "gemini-3.1-flash-lite"), ("gemini-2.5-pro", "gemini-2.5-pro"),
    ("gemini-4-hydrogen", "gemini-4-hydrogen"),
])
def test_gemini_verified_default_and_retranslation(data_dir, media, monkeypatch, model_id, remote):
    monkeypatch.setenv("GEMINI_API_KEY", "test-google-key")
    app = create_app(Settings(), start_worker=False)
    monkeypatch.setattr(app.state.model_manager, "tags", lambda: ({}, "Ollama offline"))
    calls = []

    def handle(_transport, req):
        assert req.headers["x-goog-api-key"] == "test-google-key"
        body = json.loads(req.content)
        if remote == "gemini-4-hydrogen":
            assert str(req.url) == "https://generativelanguage.googleapis.com/v1beta/interactions"
            assert req.headers["Api-Revision"] == "2026-05-20"
            assert body["model"] == remote and body["store"] is False
            instruction = body["system_instruction"]
            payload = json.loads(body["input"])
            schema = body["response_format"]["schema"]
        else:
            assert str(req.url) == f"https://generativelanguage.googleapis.com/v1beta/models/{remote}:generateContent"
            instruction = body["systemInstruction"]["parts"][0]["text"]
            payload = json.loads(body["contents"][0]["parts"][0]["text"])
            schema = body["generationConfig"]["responseJsonSchema"]
        assert all(language in instruction for language in ("Quan Thoại", "tiếng Quảng Đông", "sang tiếng Việt"))
        calls.append(payload)
        assert schema["required"] == list(payload["lines"])
        if len(calls) == 5:
            return httpx.Response(429, text="private error")
        result = {key: f"Bản dịch {key[-1]}" for key in reversed(payload["lines"])}
        if remote == "gemini-4-hydrogen":
            return httpx.Response(200, json={"status": "completed", "steps": [
                {"type": "thought"}, {"type": "model_output", "content": [{"type": "text", "text": json.dumps(result)}]},
            ]})
        return httpx.Response(200, json={"candidates": [{
            "finishReason": "STOP", "content": {"parts": [{"text": json.dumps(result)}]},
        }]})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    with TestClient(app) as c:
        login(c)
        defaults = {"models": [model_id]}
        assert c.put("/api/model-settings/defaults", json=defaults).status_code == 422
        assert c.post("/api/model-settings/test", json={"value": model_id}).is_success
        assert c.put("/api/model-settings/defaults", json={"models": ["gemini-2.5-flash"]}).status_code == 422
        assert c.put("/api/model-settings/defaults", json=defaults).is_success
        settings = c.get("/api/model-settings")
        assert "test-google-key" not in settings.text
        assert next(m for m in settings.json()["entries"] if m["id"] == model_id)["active"]
        job = c.post("/api/jobs", files={"file": ("clip.mp4", media["sample"].read_bytes(), "video/mp4")},
                     data={"options": json.dumps({"translation_mode": "joint"})}).json()
        assert job["options"]["models"]["translate"] == model_id
        while app.state.worker.run_once():
            pass
        url = f"/api/jobs/{job['id']}/segments"
        assert [s["vi"] for s in c.get(url).json()] == [f"Bản dịch {i}" for i in range(3)]
        with app.state.worker.model_lock("whisper-small"):
            assert c.post(f"{url}/1/translate").json() == {"vi": "Bản dịch 0"}
            assert calls[2]["previous"] == [["大家好", "Bản dịch 0"]]
            preview = c.post(f"{url}/translate-all").json()
            assert set(preview["translations"]) == {"0", "2"}
            assert "hạn mức" in preview["errors"]["1"] and "private error" not in str(preview)


def test_usage_reads_only_provider_counters(data_dir, monkeypatch):
    monkeypatch.setenv("DEEPL_API_KEY", "test:fx")
    monkeypatch.setenv("VIENEU_KEY", "test-only-key")
    app = create_app(Settings(), start_worker=False)

    def handle(_transport, req):
        assert req.method == "GET"
        if req.url.host == "api-free.deepl.com":
            assert req.url.path == "/v2/usage"
            return httpx.Response(200, json={"character_count": 5, "character_limit": 100, "private": "hidden"})
        assert str(req.url) == "https://api.vieneu.io/api/v1/balance"
        return httpx.Response(200, json={"remaining": 30, "spendableTokens": 30, "totalRemainingTokens": 90,
                                         "activeGrants": 1, "plan": {"totalTokens": 120, "remainingTokens": 90,
                                                                     "dailyRemaining": 30, "private": "hidden"}})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    with TestClient(app) as c:
        login(c)
        url = "/api/model-settings/usage"
        deepl = c.get(f"{url}/deepl")
        balance = c.get(f"{url}/vieneu")
        assert deepl.json()["character_count"] == 5
        assert balance.json()["plan"]["remainingTokens"] == 90
        assert balance.json()["remaining"] == 30
        assert "hidden" not in deepl.text + balance.text
        monkeypatch.setattr(httpx.HTTPTransport, "handle_request", lambda *_: httpx.Response(403, text="hidden"))
        for name in ("deepl", "vieneu"):
            error = c.get(f"{url}/{name}")
            assert error.status_code == 502 and "hidden" not in error.text


def test_export_setting(data_dir, monkeypatch):
    app = create_app(Settings(), start_worker=False)
    monkeypatch.setattr(app.state.model_manager, "tags", lambda: ({}, None))
    with TestClient(app) as c:
        login(c)
        url = "/api/model-settings"
        assert c.get(url).json()["fast_export"] is True
        assert c.put(f"{url}/export", json={"fast": False}).is_success
        assert c.get(url).json()["fast_export"] is False
        assert c.put(f"{url}/export", json={"fast": "invalid"}).status_code == 422
        assert c.put(f"{url}/export", json={"fast": True}).is_success
        assert c.get(url).json()["fast_export"] is True


def test_deepl_overrides_saved_gemma_for_old_line_and_retry(data_dir, media, monkeypatch):
    monkeypatch.setenv("DEEPL_API_KEY", "test-key:fx")
    app = create_app(Settings(), start_worker=False)
    worker = app.state.worker
    calls = []

    def handle(_transport, req):
        assert req.url.host == "api-free.deepl.com"
        calls.append(json.loads(req.content)["text"])
        return httpx.Response(200, json={"translations": [{"text": "Xin chào"}]})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    with TestClient(app) as c:
        login(c)
        with worker.db.session() as db:
            db.add(ModelDefault(stage="translate", model_id="gemma-4b"))
        job = c.post("/api/jobs", files={"file": ("clip.mp4", media["sample"].read_bytes(), "video/mp4")},
                     data={"options": json.dumps({"translation_mode": "separate"})}).json()
        assert job["options"]["models"]["translate"] == "gemma-4b"
        url = f"/api/jobs/{job['id']}"
        with worker.db.session() as db:
            row = db.get(Job, job["id"])
            row.status, row.failed_step = "failed", "translating"
            db.merge(ModelDefault(stage="translate", model_id="deepl"))
        assert c.post(f"{url}/retry").status_code == 202
        assert worker.run_once()
        assert c.get(url).json()["status"] == "review"
        assert len(calls) == 3
        assert any("DeepL" in (event["detail"] or "") for event in c.get(f"{url}/details").json()["events"])
        with worker.db.session() as db:
            db.get(Job, job["id"]).options = job["options"]
        with worker.model_lock("whisper-small"):
            assert c.post(f"{url}/segments/0/translate").json() == {"vi": "Xin chào"}
        assert len(calls) == 4


@pytest.mark.parametrize("key,host", [("sample:fx", "api-free.deepl.com"), ("sample-pro", "api.deepl.com")])
def test_deepl_default_joint_translation_and_single_line(data_dir, media, monkeypatch, key, host):
    monkeypatch.setenv("DEEPL_API_KEY", key)
    app = create_app(Settings(), start_worker=False)
    monkeypatch.setattr(app.state.model_manager, "tags", lambda: ({}, "Ollama offline"))
    requests = []

    def handle(_transport, req):
        assert str(req.url) == f"https://{host}/v2/translate"
        assert req.method == "POST" and req.headers["authorization"] == f"DeepL-Auth-Key {key}"
        body = json.loads(req.content)
        assert (body["source_lang"], body["target_lang"]) == ("ZH", "VI")
        requests.append(body)
        if len(requests) == 4:
            return httpx.Response(456, text="private provider error")
        if len(requests) == 6:
            return httpx.Response(200, json={"translations": [{"text": "Con ếch 433斤"}]})
        texts = ["Xin chào", "Chào mừng", "Bắt đầu"] if len(body["text"]) == 3 else ["Câu mẫu"]
        return httpx.Response(200, json={"translations": [{"text": text} for text in texts]})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    with TestClient(app) as c:
        login(c)
        defaults = {"models": ["deepl"]}
        assert c.put("/api/model-settings/defaults", json=defaults).status_code == 422
        assert c.post("/api/model-settings/test", json={"value": "deepl"}).is_success
        assert c.put("/api/model-settings/defaults", json=defaults).is_success
        settings = c.get("/api/model-settings")
        assert key not in settings.text
        entry = next(m for m in settings.json()["entries"] if m["id"] == "deepl")
        assert entry["active"] and entry["check"] and not entry["runtime_error"]
        job = c.post("/api/jobs", files={"file": ("clip.mp4", media["sample"].read_bytes(), "video/mp4")},
                     data={"options": json.dumps({"translation_mode": "joint"})}).json()
        assert job["options"]["models"]["translate"] == "deepl"
        while app.state.worker.run_once():
            pass
        url = f"/api/jobs/{job['id']}/segments"
        assert [s["vi"] for s in c.get(url).json()] == ["Xin chào", "Chào mừng", "Bắt đầu"]
        assert requests[1]["text"] == ["大家好", "欢迎收看", "我们开始吧"]
        assert c.post(f"{url}/1/translate").json() == {"vi": "Câu mẫu"}
        assert requests[2]["text"] == ["欢迎收看"] and requests[2]["context"] == "大家好"
        error = c.post(f"{url}/1/translate")
        assert error.status_code == 502 and "hạn mức" in error.text and "private provider error" not in error.text
        assert len(requests) == 4
        with app.state.worker.model_lock("whisper-small"):
            preview = c.post(f"{url}/translate-all")
            assert preview.status_code == 200
            assert [r["text"] for r in requests[4:]] == [["大家好"], ["欢迎收看"], ["我们开始吧"]]
            assert preview.json()["translations"] == {"0": "Câu mẫu", "1": "Con ếch 433斤", "2": "Câu mẫu"}
            assert preview.json()["errors"] == {}
            assert c.post(f"{url}/1/translate").json() == {"vi": "Câu mẫu"}
        assert len(requests) == 8


def test_cloud_invalid_key_does_not_expose_provider_response_or_enable_cloud(data_dir, monkeypatch):
    monkeypatch.setenv("VIENEU_KEY", "test-rejected-key")
    app = create_app(Settings(), start_worker=False)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request",
                        lambda *_: httpx.Response(401, text="test-rejected-key"))
    with TestClient(app) as c:
        login(c)
        response = c.post("/api/model-settings/test", json={"value": "vieneu-v4"})
        assert response.status_code == 502 and "401" in response.text
        assert "test-rejected-key" not in response.text
        assert c.put("/api/model-settings/defaults", json={"models": ["vieneu-v4"]}).status_code == 422


@pytest.mark.parametrize("whole", [True, False])
def test_cloud_dubbing_existing_job_and_cache(data_dir, media, monkeypatch, whole):
    monkeypatch.setenv("VIENEU_KEY", "test-only-key")
    app = create_app(Settings(), start_worker=False)
    monkeypatch.setattr(app.state.model_manager, "tags", lambda: ({}, None))
    monkeypatch.setattr("app.pipeline.dub.synthesize", lambda *_: pytest.fail("local TTS called"))
    calls = []
    downloads = []

    def handle(_transport, req):
        if req.url.host == "audio.example.org":
            assert "authorization" not in req.headers
            downloads.append(req.url.path)
            audio = io.BytesIO()
            with wave.open(audio, "wb") as wav:
                wav.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
                wav.writeframes(b"\x10\x20" * 240000)
            return httpx.Response(200, content=audio.getvalue())
        assert req.url.host == "api.vieneu.io"
        assert req.headers["authorization"] == "Bearer test-only-key"
        if req.url.path == "/api/v1/audio/voices":
            return httpx.Response(200, json={"voices": ["thien-minh", "duyen-ha-my"]})
        if req.url.path == "/api/v1/voices":
            assert req.url.params["engine"] == "v4"
            return httpx.Response(200, json={"voices": [
                {"engine": "v4", "id": "duyen-ha-my", "name": "Duyên Hà My", "description": "Nữ"},
                {"engine": "v4", "id": "thien-minh", "name": "Thiện Minh", "description": "Nam"},
            ]})
        if whole:
            assert req.url.path == "/api/v1/srt" and req.method == "POST"
            form = req.read().decode()
            assert 'name="voiceId"\r\n\r\nthien-minh' in form
            assert 'name="file"; filename="video.srt"' in form
            assert form.count(" --> ") == 2 and "Xin chào" in form and "Tạm biệt" in form and "Bỏ qua" not in form
            calls.append("srt")
            return httpx.Response(201, json={
                "success": True, "cuesCount": 2, "audioUrl": "https://audio.example.org/track.wav",
                "placements": [
                    {"index": i, "scheduledStartMs": row["start_ms"], "actualStartMs": row["start_ms"] + 40,
                     "durationMs": 500, "windowMs": row["end_ms"] - row["start_ms"], "speed": 1.2}
                    for i, row in enumerate((rows[0], rows[2]), 1)
                ],
            })
        assert req.url.path == "/api/v1/audio/speech" and req.method == "POST"
        body = json.loads(req.content)
        assert body["model"] == "vieneu-v4" and body["response_format"] == "pcm"
        assert body["sample_rate"] == 48000
        calls.append((body["voice"], body["input"]))
        return httpx.Response(200, content=b"\x10\x20" * 9600, headers={"Content-Type": "application/octet-stream"})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    with TestClient(app) as c:
        login(c)
        job = c.post("/api/jobs", files={"file": ("clip.mp4", media["sample"].read_bytes(), "video/mp4")}).json()
        url = f"/api/jobs/{job['id']}"
        worker = app.state.worker
        while worker.run_once():
            pass
        assert not c.get(url).json()["dub_cloud"]
        defaults = {"models": ["vieneu-v4"]}
        assert c.put("/api/model-settings/defaults", json=defaults).status_code == 422
        assert c.post("/api/model-settings/test", json={"value": "vieneu-v4"}).status_code == 200
        assert c.put("/api/model-settings/defaults", json=defaults).status_code == 200
        assert "test-only-key" not in c.get("/api/model-settings").text
        current = c.get(url).json()
        assert current["dub_cloud"] and list(current["dub_voices"]) == ["Thiện Minh", "Duyên Hà My"]
        assert not calls
        rows = c.get(f"{url}/segments").json()
        for row in rows:
            row["vi"] = "Xin chào"
        if whole:
            rows[1].update(vi="Bỏ qua", excluded=True)
            rows[2]["vi"] = "Tạm biệt"
        assert c.put(f"{url}/segments", json=rows).is_success
        assert c.post(f"{url}/render?mode=dub").status_code == 409
        for background in ("none", "duck"):
            mode = "" if whole else "&srt=false"
            assert c.post(f"{url}/render?mode=dub&cloud=true&background={background}{mode}").status_code == 202
            while worker.run_once():
                pass
            result = c.get(url).json()
            assert result["status"] == "done" and result["outputs"] == ["dub"], result["error"]
        if whole:
            assert calls == ["srt"] and downloads == ["/track.wav"]
            lines = c.get(f"{url}/dub-report").json()["lines"]
            assert [line["idx"] for line in lines] == [0, 2]
            assert lines[1]["start_ms"] == rows[2]["start_ms"] + 40
        else:
            assert calls == [("Thiện Minh", "Xin chào")]


def test_install_test_and_activate_preserve_already_queued_video(data_dir, media, monkeypatch):
    settings = Settings()
    app = create_app(settings, start_worker=False)
    manager = app.state.model_manager
    installed = {}

    def install(model):
        assert model == QWEN
        installed[model.tag] = {"digest": "one-local-version"}

    def generate(req):
        assert req.url.path == "/api/chat"
        assert QWEN.tag.encode() in req.content
        return httpx.Response(200, json={"message": {"content": "Dịch bằng Qwen"}})

    monkeypatch.setattr(manager, "tags", lambda: (installed, None))
    monkeypatch.setattr(manager, "install", install)
    translator = OllamaTranslator("http://127.0.0.1:8081", model=QWEN.tag,
                                  client=httpx.Client(transport=httpx.MockTransport(generate)))
    monkeypatch.setattr(manager, "translator", lambda model: translator if model == QWEN else pytest.fail(str(model)))
    with translator.client, TestClient(app) as c:
        login(c)

        def upload():
            return c.post("/api/jobs", files={"file": ("sample.mp4", media["sample"].read_bytes(), "video/mp4")},
                          data={"options": json.dumps({"translation_mode": "separate"})}).json()

        old = upload()
        defaults = {"models": [QWEN.id]}
        assert c.put("/api/model-settings/defaults", json=defaults).status_code == 422
        assert c.post("/api/model-settings/install", json={"value": "https://example.invalid/x.gguf"}).status_code == 422
        assert c.post("/api/model-settings/install", json={"value": f"https://ollama.com/library/{QWEN.tag}"}).status_code == 200
        assert c.put("/api/model-settings/defaults", json=defaults).status_code == 422
        assert c.post("/api/model-settings/test", json={"value": QWEN.id}).status_code == 200
        installed[QWEN.tag]["digest"] = "changed-outside-the-app"
        assert c.put("/api/model-settings/defaults", json=defaults).status_code == 422
        assert c.post("/api/model-settings/test", json={"value": QWEN.id}).status_code == 200
        assert c.put("/api/model-settings/defaults", json=defaults).status_code == 200
        assert c.delete(f"/api/model-settings/{QWEN.id}").status_code == 409
        new = upload()
        assert old["options"]["models"].get("translate") is None
        assert new["options"]["models"]["translate"] == QWEN.id
        while app.state.worker.run_once():
            pass
        assert c.get(f"/api/jobs/{old['id']}/segments").json()[0]["vi"] == "[VI] 大家好"
        old_url = f"/api/jobs/{old['id']}/segments"
        with app.state.worker.model_lock("whisper-small"):
            assert c.post(f"{old_url}/translate-all").status_code == 200
        saved = c.get(old_url).json()
        saved[1].update(zh="", vi="Dòng thủ công")
        saved = c.put(old_url, json=saved).json()
        preview = c.post(f"{old_url}/translate-all")
        assert preview.json() == {"translations": {"0": "Dịch bằng Qwen", "2": "Dịch bằng Qwen"}, "errors": {}}
        assert c.get(old_url).json() == saved
        assert c.get(f"/api/jobs/{new['id']}/segments").json()[0]["vi"] == "Dịch bằng Qwen"
        assert any(QWEN.label in (e["detail"] or "") for e in c.get(f"/api/jobs/{new['id']}/details").json()["events"])

    restarted = create_app(settings, start_worker=False)
    monkeypatch.setattr(restarted.state.model_manager, "tags", lambda: (installed, None))
    with TestClient(restarted) as client:
        login(client)
        row = next(m for m in client.get("/api/model-settings").json()["entries"] if m["id"] == QWEN.id)
        assert row["active"] and row["installed"] and "Dịch bằng Qwen" in row["check"]
