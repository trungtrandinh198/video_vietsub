import logging
import os
import re
import subprocess
import sys
import uuid
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from pathlib import Path
from threading import Lock, Thread
from typing import Literal, NotRequired, TypedDict

import psutil

from .errors import AppError

log = logging.getLogger(__name__)
SCRIPT = Path(__file__).resolve().parents[2] / "video_downloader" / "download.py"
VIDEO_NAME = re.compile(r"(?:(?:tiktok_|facebook_)?[0-9]+|rednote_[0-9a-f]{24})")
Status = Literal["idle", "queued", "starting", "waiting", "downloading", "completed", "failed"]
ACTIVE = {"starting", "waiting", "downloading"}
MAX_PARALLEL = 5
SAMPLE_SECONDS = 3


class Capacity(TypedDict):
    cpu_percent: float
    available_gb: float
    limit: int


def measure_capacity() -> Capacity:
    cpu = psutil.cpu_percent(interval=0.2)
    available = psutil.virtual_memory().available / 1024**3
    limit = 1
    for min_ram, max_cpu in ((2, 85), (4, 70), (6, 60), (8, 50)):
        if available < min_ram or cpu >= max_cpu:
            break
        limit += 1
    return {"cpu_percent": cpu, "available_gb": round(available, 1), "limit": limit}


class Progress(TypedDict):
    status: Status
    message: str


class DownloadItem(Progress):
    link: str


class DownloadStatus(Progress):
    items: NotRequired[list[DownloadItem]]
    capacity: NotRequired[Capacity]


class ShortcutStatus(DownloadStatus):
    video_id: NotRequired[str]


class DouyinDownloads:
    def __init__(self, data_dir: Path):
        self.directory = data_dir / "douyin_downloads"
        self._lock = Lock()
        self._state: DownloadStatus = {"status": "idle", "message": ""}
        self._items: list[DownloadItem] = []
        self._capacity: Capacity | None = None
        self._processes: dict[int, subprocess.Popen] = {}
        self._thread: Thread | None = None
        self._stopping = False
        self._shortcut_tasks: dict[str, ShortcutStatus] = {}

    def status(self) -> DownloadStatus:
        with self._lock:
            return self._snapshot()

    def _snapshot(self) -> DownloadStatus:
        state = self._state.copy()
        if self._items:
            state["items"] = [item.copy() for item in self._items]
        if self._capacity and state["status"] in ACTIVE:
            state["capacity"] = self._capacity.copy()
        return state

    def _set(self, index: int, status: Status, message: str, task_id: str | None) -> None:
        with self._lock:
            self._state = {"status": status, "message": message}
            if self._items:
                self._items[index].update(self._state)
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
            links = [url]
            if task_id is None:
                matches = re.findall(r"https?://[^\s<>\"'，。！？、）】]+", url)
                if not matches:
                    raise AppError("INVALID_URL", "Hãy dán ít nhất một link video.", 400)
                links = list(dict.fromkeys(link.rstrip(".,;!?)]}") for link in matches))
            self._items = [
                DownloadItem(link=link.split("?")[0].split("#")[0], status="queued", message="Đang chờ")
                for link in links
            ] if task_id is None else []
            self._capacity = None
            self._state = {"status": "starting", "message": "Đang phân tích..."}
            if len(self._items) == 1:
                self._items[0].update(self._state)
            if task_id is not None:
                if len(self._shortcut_tasks) >= 100:
                    del self._shortcut_tasks[next(iter(self._shortcut_tasks))]
                self._shortcut_tasks[task_id] = self._state.copy()
            self._thread = Thread(target=self._run_queue, args=(links, task_id), daemon=True)
            self._thread.start()
            return self._snapshot()

    def _run_queue(self, links: list[str], task_id: str | None) -> None:
        if len(links) == 1:
            self._run(0, links[0], task_id)
            return

        pending: set[Future[None]] = set()
        index = 0
        try:
            with ThreadPoolExecutor(max_workers=MAX_PARALLEL) as pool:
                while index < len(links) or pending:
                    try:
                        capacity = measure_capacity()
                    except (OSError, psutil.Error):
                        log.exception("Không đo được CPU/RAM, chuyển sang tải lần lượt")
                        capacity = None
                    limit = capacity["limit"] if capacity else 1
                    with self._lock:
                        if self._stopping:
                            return
                        self._capacity = capacity
                        while index < len(links) and len(pending) < limit:
                            self._items[index].update(status="starting", message="Đang phân tích...")
                            pending.add(pool.submit(self._run, index, links[index], None))
                            index += 1
                    # A lower limit only delays new work; never interrupt active downloads.
                    finished, pending = wait(pending, timeout=SAMPLE_SECONDS, return_when=FIRST_COMPLETED)
                    for future in finished:
                        future.result()
        except (RuntimeError, OSError):
            log.exception("Lỗi điều phối hàng đợi tải video")
            with self._lock:
                for item in self._items:
                    if item["status"] not in ("completed", "failed"):
                        item.update(status="failed", message="Không thể tiếp tục hàng đợi.")
        with self._lock:
            total = len(self._items)
            done = sum(item["status"] == "completed" for item in self._items)
            self._state = {
                "status": "completed" if done == total else "failed",
                "message": f"Đã tải {done}/{total} video. Lỗi: {total - done}.",
            }

    def _run(self, index: int, url: str, task_id: str | None) -> None:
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
                self._processes[index] = process
            assert process.stdout is not None
            for line in process.stdout:
                text = line.strip()
                if text.startswith("Chrome đã mở."):
                    self._set(index, "waiting", "Đang tìm video...", task_id)
                elif text == "Đang tải video...":
                    self._set(index, "downloading", "Đang tải video...", task_id)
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
                self._processes.pop(index, None)
                if len(self._items) <= 1:
                    self._state = result
                if self._items:
                    self._items[index].update(result)
                if task_id is not None:
                    self._shortcut_tasks[task_id].update(result)
                    if result["status"] == "completed":
                        self._shortcut_tasks[task_id]["video_id"] = video_id

    def stop(self) -> None:
        with self._lock:
            self._stopping = True
            processes, thread = list(self._processes.values()), self._thread
        for process in processes:
            if process.poll() is None:
                process.terminate()
        if thread:
            thread.join(timeout=5)
        for process in processes:
            if process.poll() is None:
                process.kill()
        if thread and thread.is_alive():
            thread.join(timeout=5)
