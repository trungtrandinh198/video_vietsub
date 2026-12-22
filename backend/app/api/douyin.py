import logging
import subprocess
from datetime import UTC, datetime
from threading import BoundedSemaphore

from fastapi import APIRouter, Depends, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..douyin_download import VIDEO_NAME
from ..errors import AppError
from ..schemas import JobOut
from .deps import get_db
from .jobs import create_job

router = APIRouter(prefix="/douyin")
log = logging.getLogger(__name__)
thumbnail_slots = BoundedSemaphore(2)


class DownloadInput(BaseModel):
    url: str = Field(min_length=1, max_length=8192)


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
        if not VIDEO_NAME.fullmatch(path.stem) or path.is_symlink() or not path.is_file():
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
    if not VIDEO_NAME.fullmatch(video_id):
        raise AppError("NOT_FOUND", "Không tìm thấy video.", 404)
    path = request.app.state.douyin.directory / f"{video_id}.mp4"
    if path.is_symlink() or not path.is_file():
        raise AppError("NOT_FOUND", "Không tìm thấy video.", 404)
    return path


@router.get("/downloads/{video_id}")
def download(video_id: str, request: Request):
    path = _video_path(video_id, request)
    return FileResponse(path, media_type="video/mp4", filename=path.name)


@router.get("/downloads/{video_id}/preview")
def preview_video(video_id: str, request: Request):
    return FileResponse(_video_path(video_id, request), media_type="video/mp4")


@router.get("/downloads/{video_id}/thumbnail")
def thumbnail(video_id: str, request: Request):
    path = _video_path(video_id, request)
    try:
        with thumbnail_slots:
            result = subprocess.run(
                ["ffmpeg", "-nostdin", "-v", "error", "-threads", "1", "-i", str(path),
                 "-map", "0:v:0", "-frames:v", "1", "-vf", "scale=144:144:force_original_aspect_ratio=decrease",
                 "-c:v", "mjpeg", "-f", "image2pipe", "pipe:1"],
                capture_output=True, timeout=10, check=True,
            )
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("Không tạo được ảnh thu nhỏ cho %s: %s", video_id, exc)
        raise AppError("THUMBNAIL_FAILED", "Không tạo được ảnh thu nhỏ.", 500) from exc
    if not result.stdout:
        raise AppError("THUMBNAIL_FAILED", "Video không có khung hình.", 422)
    return Response(result.stdout, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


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
