import asyncio
import hmac

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from ..errors import AppError
from .douyin import _video_path

router = APIRouter(prefix="/shortcuts")
bearer = HTTPBearer(auto_error=False)
WAIT_SECONDS = 15 * 60


def require_key(request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    key = request.app.state.settings.shortcut_api_key
    expected = key.get_secret_value() if key else ""
    if len(expected) < 32:
        raise AppError("SHORTCUT_NOT_CONFIGURED", "Chưa cấu hình SHORTCUT_API_KEY (ít nhất 32 ký tự).", 503)
    if credentials is None or not hmac.compare_digest(credentials.credentials.encode(), expected.encode()):
        raise AppError("UNAUTHENTICATED", "API key không hợp lệ.", 401)


class ShortcutInput(BaseModel):
    url: str = Field(min_length=1, max_length=8192)


def _start(body: ShortcutInput, request: Request):
    if not body.url.strip():
        raise AppError("VALIDATION", "Hãy nhập link video.", 422)
    return request.app.state.douyin.start_shortcut(body.url.strip())


@router.post("/downloads", status_code=202, dependencies=[Depends(require_key)])
def start(body: ShortcutInput, request: Request):
    task_id, status = _start(body, request)
    return {"task_id": task_id, **status}


@router.post("/downloads/wait", dependencies=[Depends(require_key)])
async def start_and_wait(body: ShortcutInput, request: Request):
    task_id, _ = _start(body, request)
    deadline = asyncio.get_running_loop().time() + WAIT_SECONDS
    while True:
        state = request.app.state.douyin.shortcut_status(task_id)
        if state["status"] == "completed":
            video_id = state.get("video_id")
            if not video_id:
                raise AppError("DOWNLOAD_FAILED", "Không xác định được video đã tải.", 500)
            return {
                "task_id": task_id,
                "status": "completed",
                "download_url": str(request.url_for("shortcut_video", video_id=video_id)),
            }
        if state["status"] == "failed":
            raise AppError("DOWNLOAD_FAILED", state["message"], 502)
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            raise AppError("DOWNLOAD_TIMEOUT", f"Quá thời gian chờ. Mã tác vụ: {task_id}", 504)
        await asyncio.sleep(min(0.5, remaining))


@router.get("/downloads/{task_id}", dependencies=[Depends(require_key)])
def status(task_id: str, request: Request):
    state = request.app.state.douyin.shortcut_status(task_id)
    video_id = state.pop("video_id", None)
    result = {"task_id": task_id, **state}
    if video_id:
        result["download_url"] = str(request.url_for("shortcut_video", video_id=video_id))
    return result


@router.get("/videos/{video_id}", include_in_schema=False, dependencies=[Depends(require_key)])
@router.get("/videos/{video_id}.mp4", name="shortcut_video")
def video(video_id: str, request: Request):
    path = _video_path(video_id, request)
    return FileResponse(path, media_type="video/mp4", filename=path.name, headers={"Cache-Control": "private, no-store"})
