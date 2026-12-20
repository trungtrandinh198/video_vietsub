import logging
import re
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..errors import AppError
from ..schemas import JobOut
from .deps import get_db
from .jobs import create_job

router = APIRouter(prefix="/douyin")
log = logging.getLogger(__name__)


class DownloadInput(BaseModel):
    url: str = Field(min_length=1, max_length=8192)


VIDEO_NAME = r"(?:[0-9]+|rednote_[0-9a-f]{24})"


@router.get("/status")
def status(request: Request):
    return request.app.state.douyin.status()


@router.post("/downloads", status_code=202)
def start_download(body: DownloadInput, request: Request):
    return request.app.state.douyin.start(body.url.strip())


@router.get("/downloads")
def list_downloads(request: Request):
    directory = request.app.state.douyin.directory
    if not directory.exists():
        return []
    result = []
    for path in directory.glob("*.mp4"):
        if not re.fullmatch(VIDEO_NAME, path.stem) or path.is_symlink() or not path.is_file():
            continue
        try:
            stat = path.stat()
        except FileNotFoundError:
            continue
        result.append({
            "id": path.stem,
            "filename": path.name,
            "size_bytes": stat.st_size,
            "created_at": datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
        })
    return sorted(result, key=lambda item: item["created_at"], reverse=True)


def _video_path(video_id: str, request: Request):
    if not re.fullmatch(VIDEO_NAME, video_id):
        raise AppError("NOT_FOUND", "Không tìm thấy video.", 404)
    path = request.app.state.douyin.directory / f"{video_id}.mp4"
    if path.is_symlink() or not path.is_file():
        raise AppError("NOT_FOUND", "Không tìm thấy video.", 404)
    return path


@router.get("/downloads/{video_id}")
def download(video_id: str, request: Request):
    path = _video_path(video_id, request)
    return FileResponse(path, media_type="video/mp4", filename=path.name)


@router.delete("/downloads/{video_id}", status_code=204)
def delete_download(video_id: str, request: Request):
    path = _video_path(video_id, request)
    try:
        path.unlink()
    except FileNotFoundError as exc:
        raise AppError("NOT_FOUND", "Không tìm thấy video.", 404) from exc
    except OSError as exc:
        log.exception("Không xóa được video đã tải")
        raise AppError("DELETE_FAILED", "Không thể xóa video khỏi máy chủ.", 500) from exc
    return Response(status_code=204)


@router.post("/downloads/{video_id}/import", response_model=JobOut, status_code=201)
async def import_video(video_id: str, request: Request, db: Session = Depends(get_db)):
    path = _video_path(video_id, request)
    with path.open("rb") as source:
        return await create_job(request, UploadFile(file=source, filename=path.name), options="", db=db)
