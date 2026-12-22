import logging
import os
import re
import subprocess
import sys
import uuid
from pathlib import Path
from threading import Lock, Thread
from typing import Literal, NotRequired, TypedDict

from .errors import AppError

log = logging.getLogger(__name__)
SCRIPT = Path(__file__).resolve().parents[2] / "video_downloader" / "download.py"
VIDEO_NAME = re.compile(r"(?:(?:tiktok_|facebook_)?[0-9]+|rednote_[0-9a-f]{24})")
Status = Literal["idle", "starting", "waiting", "downloading", "completed", "failed"]
ACTIVE = {"starting", "waiting", "downloading"}


class DownloadStatus(TypedDict):
    status: Status
    message: str


class ShortcutStatus(DownloadStatus):
    video_id: NotRequired[str]


class DouyinDownloads:
    def __init__(self, data_dir: Path):
        self.directory = data_dir / "douyin_downloads"
        self._lock = Lock()
        self._state: DownloadStatus = {"status": "idle", "message": ""}
        self._process: subprocess.Popen | None = None
        self._thread: Thread | None = None
        self._stopping = False
        self._shortcut_tasks: dict[str, ShortcutStatus] = {}

    def status(self) -> DownloadStatus:
        with self._lock:
            return self._state.copy()

    def _set(self, status: Status, message: str, task_id: str | None = None) -> None:
        with self._lock:
            self._state = {"status": status, "message": message}
            if task_id is not None:
                self._shortcut_tasks[task_id].update(self._state)

    def start(self, url: str) -> DownloadStatus:
        return self._start(url)

    def start_shortcut(self, url: str) -> tuple[str, DownloadStatus]:
        task_id = uuid.uuid4().hex
        return task_id, self._start(url, task_id)

    def shortcut_status(self, task_id: str) -> ShortcutStatus:
        with self._lock:
            if task_id not in self._shortcut_tasks:
                raise AppError("NOT_FOUND", "Không tìm thấy tác vụ tải video.", 404)
            return self._shortcut_tasks[task_id].copy()

    def _start(self, url: str, task_id: str | None = None) -> DownloadStatus:
        with self._lock:
            if self._stopping or self._state["status"] in ACTIVE:
                raise AppError("DOUYIN_BUSY", "Đang có video được tải.", 409)
            self._state = {"status": "starting", "message": "Đang phân tích.."}
            if task_id is not None:
                if len(self._shortcut_tasks) >= 100:
                    del self._shortcut_tasks[next(iter(self._shortcut_tasks))]
                self._shortcut_tasks[task_id] = self._state.copy()
            self._thread = Thread(target=self._run, args=(url, task_id), daemon=True)
            self._thread.start()
            return self._state.copy()

    def _run(self, url: str, task_id: str | None) -> None:
        failure = ""
        video_id = ""
        process: subprocess.Popen | None = None
        result: DownloadStatus = {"status": "failed", "message": "Không tải được video. Kiểm tra Chrome và thử lại."}
        try:
            with self._lock:
                if self._stopping:
                    return
                command = [sys.executable, "-u", str(SCRIPT), "--auto", "--output-dir", str(self.directory)]
                if task_id is not None:
                    command.append("--reuse-existing")
                command.append(url)
                process = subprocess.Popen(
                    command,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                )
                self._process = process
            assert process.stdout is not None
            for line in process.stdout:
                text = line.strip()
                if text.startswith("Chrome đã mở."):
                    self._set("waiting", "Đang tìm video...", task_id)
                elif text == "Đang tải video...":
                    self._set("downloading", "Đang tải video...", task_id)
                elif text.startswith("Lỗi:"):
                    failure = text.removeprefix("Lỗi:").strip()
                elif text.startswith("VIDEO_ID:"):
                    video_id = text.removeprefix("VIDEO_ID:").strip()
            code = process.wait()
            if code == 0:
                path = self.directory / f"{video_id}.mp4"
                if task_id is not None and (
                    not VIDEO_NAME.fullmatch(video_id)
                    or path.is_symlink() or not path.is_file()
                ):
                    result["message"] = "Không xác định được video đã tải."
                else:
                    result = {"status": "completed", "message": "Đã tải video. Xem danh sách bên dưới."}
            else:
                result["message"] = failure or result["message"]
        except Exception:
            log.exception("Không chạy được công cụ tải video")
            result["message"] = "Không chạy được công cụ tải video. Kiểm tra cài đặt và thử lại."
            if process and process.poll() is None:
                try:
                    process.terminate()
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                except OSError:
                    log.exception("Không dừng được công cụ tải Douyin")
        finally:
            with self._lock:
                self._process = None
                self._state = result
                if task_id is not None:
                    self._shortcut_tasks[task_id].update(result)
                    if result["status"] == "completed":
                        self._shortcut_tasks[task_id]["video_id"] = video_id

    def stop(self) -> None:
        with self._lock:
            self._stopping = True
            process, thread = self._process, self._thread
        if process and process.poll() is None:
            process.terminate()
        if thread:
            thread.join(timeout=5)
        if process and process.poll() is None:
            process.kill()
            if thread:
                thread.join(timeout=5)
