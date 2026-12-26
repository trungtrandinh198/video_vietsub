import uuid
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Body, Depends, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from .. import activity
from ..errors import AppError
from ..model_manager import snapshot
from ..models import Job, JobEvent, SegmentRow
from ..pipeline import audio, dub, steps, subtitle, vieneu_cloud
from ..pipeline.types import DEFAULT_SUBTITLE_BOTTOM_PCT, DEFAULT_WATERMARK
from ..schemas import (
    ActivityOut,
    JobOut,
    MediaOut,
    Options,
    RecognitionChoice,
    SegmentIO,
    SourceChoice,
    VideoDetails,
)
from ..worker import RUNNING, can_render
from .deps import cloud_enabled, dub_voices, get_db, get_job_or_404

router = APIRouter()
ALLOWED_EXT = {".mp4", ".mkv", ".mov", ".webm"}
CHUNK = 1024 * 1024
TRANSCRIPTS: dict[Literal["audio", "ocr"], str] = {"audio": "asr.json", "ocr": "ocr_transcript.json"}


def _parse_options(raw: str) -> dict:
    try:
        return (Options.model_validate_json(raw) if raw.strip() else Options()).model_dump()
    except ValidationError as e:
        raise AppError("VALIDATION", f"Tùy chọn không hợp lệ: {e.errors()[0]['msg']}", 422) from e


@router.post("/jobs", response_model=JobOut, status_code=201)
async def create_job(request: Request, file: UploadFile, options: str = Form(""), db: Session = Depends(get_db)):
    settings = request.app.state.settings
    name = Path(file.filename or "").name
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_EXT:
        raise AppError("BAD_EXTENSION", "Chỉ nhận file .mp4, .mkv, .mov, .webm.", 400)
    opts = _parse_options(options)
    job_id = uuid.uuid4().hex
    d = settings.data_dir / job_id
    d.mkdir(parents=True, exist_ok=True)
    dst = d / f"input{ext}"
    limit = settings.max_upload_mb * 1024 * 1024
    size = 0
    try:
        with dst.open("wb") as f:
            while chunk := await file.read(CHUNK):
                size += len(chunk)
                if size > limit:
                    raise AppError("TOO_LARGE", f"File lớn hơn {settings.max_upload_mb} MB.", 413)
                f.write(chunk)
        audio.probe(dst)
    except Exception:
        import shutil

        shutil.rmtree(d, ignore_errors=True)
        raise
    def save_job() -> Job:
        with request.app.state.model_manager.selection:
            opts["models"] = snapshot(db, settings)
            job = Job(id=job_id, filename=name[:255], status="queued", progress=0, options=opts)
            db.add(job)
            db.flush()
            activity.record(db, job_id, "uploaded", "Đã tải video lên", activity.SOURCE_LABEL[opts["subtitle_source"]])
            db.commit()
        db.refresh(job)
        return job

    job = await run_in_threadpool(save_job)
    request.app.state.worker.notify()
    return job


@router.get("/jobs", response_model=list[JobOut])
def list_jobs(db: Session = Depends(get_db)):
    return db.scalars(select(Job).order_by(Job.created_at.desc(), Job.id)).all()


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: str, request: Request, db: Session = Depends(get_db)):
    return _editor_job(get_job_or_404(db, job_id), request, db)


@router.patch("/jobs/{job_id}/title", response_model=JobOut)
def rename_job(job_id: str, request: Request, title: str = Body(embed=True), db: Session = Depends(get_db)):
    job = get_job_or_404(db, job_id)
    title = title.strip()
    suffix = Path(job.filename).suffix
    if suffix.lower() not in ALLOWED_EXT:
        suffix = ""
    if not title.strip(". ") or "/" in title or "\\" in title or not title.isprintable():
        raise AppError("VALIDATION", "Tên video không hợp lệ. Không dùng dấu /, \\ hoặc ký tự điều khiển.", 422)
    filename = title + suffix
    if len(filename) > 255:
        raise AppError("VALIDATION", "Tên video gồm cả đuôi tệp không được quá 255 ký tự.", 422)
    if filename != job.filename:
        activity.record(db, job_id, "renamed", "Đã đổi tên video", f"{job.filename} → {filename}")
        job.filename = filename
        db.commit()
        db.refresh(job)
    return _editor_job(job, request, db)


def _editor_job(job: Job, request: Request, db: Session) -> JobOut:
    d = request.app.state.settings.data_dir / job.id
    cloud = cloud_enabled(db)
    error = None
    try:
        voices = dub_voices(request, db) if can_render(job) or not cloud else {}
    except AppError as exc:
        voices, error = {}, exc.message
    return JobOut.model_validate(job).model_copy(update={
        "options": {"watermark": DEFAULT_WATERMARK, **job.options},
        "outputs": [kind for kind, filename in (("mp4", "output.mp4"), ("dub", dub.DUB_OUTPUT))
                    if kind not in job.options.get("invalid_outputs", []) and (d / filename).is_file()],
        "dub_cloud": cloud, "dub_error": error, "dub_voices": voices,
        "default_dub_voice": dub.DEFAULT_VOICE if dub.DEFAULT_VOICE in voices else next(iter(voices), None),
    })


def _has_translation(db: Session, job_id: str) -> bool:
    return bool(db.scalar(select(select(SegmentRow.idx).where(
        SegmentRow.job_id == job_id, SegmentRow.excluded.is_(False), func.trim(SegmentRow.vi) != "",
    ).exists())))


@router.get("/jobs/{job_id}/details", response_model=VideoDetails)
def get_video_details(job_id: str, request: Request, db: Session = Depends(get_db)):
    job = get_job_or_404(db, job_id)
    d = request.app.state.settings.data_dir / job_id
    transcript_dir = steps.recognition_dir(d, job.options.get("recognition_generation"))
    current = _editor_job(job, request, db)
    count = db.scalar(select(func.count()).select_from(SegmentRow).where(SegmentRow.job_id == job_id))
    has_translation = _has_translation(db, job_id)
    events = [ActivityOut.model_validate(event) for event in db.scalars(
        select(JobEvent).where(JobEvent.job_id == job_id).order_by(JobEvent.id.desc())
    )]
    db.rollback()
    media = None
    media_error = None
    try:
        src = steps.find_input(d)
        media = MediaOut(size_bytes=src.stat().st_size, **audio.probe(src))
    except FileNotFoundError:
        media_error = "Không tìm thấy video gốc trên đĩa."
    except AppError as e:
        media_error = e.message
    return VideoDetails(
        job=current, media=media, media_error=media_error, segment_count=count or 0, events=events,
        has_translation=has_translation,
        transcript_sources=[source for source, filename in TRANSCRIPTS.items() if (transcript_dir / filename).is_file()],
    )


@router.get("/jobs/{job_id}/transcripts/{source}", response_model=list[SegmentIO])
def get_transcript(job_id: str, source: Literal["audio", "ocr"], request: Request, db: Session = Depends(get_db)):
    job = get_job_or_404(db, job_id)
    d = steps.recognition_dir(request.app.state.settings.data_dir / job_id, job.options.get("recognition_generation"))
    try:
        return steps.load_segments(d / TRANSCRIPTS[source])
    except FileNotFoundError as e:
        raise AppError("NO_TRANSCRIPT", "Chưa có nội dung nhận dạng từ nguồn này.", 404) from e


@router.delete("/jobs/{job_id}", status_code=204)
def delete_job(job_id: str, request: Request, db: Session = Depends(get_db)):
    job = get_job_or_404(db, job_id)
    if job.status in RUNNING or job.status in ("queued", "render_queued"):
        raise AppError("JOB_BUSY", "Công việc đang chạy hoặc chờ chạy.", 409)
    db.delete(job)
    db.commit()
    request.app.state.worker.delete_files(job_id)
    return Response(status_code=204)


@router.patch("/jobs/{job_id}/options", response_model=JobOut)
def patch_options(job_id: str, body: Options, request: Request, db: Session = Depends(get_db)):
    job = get_job_or_404(db, job_id)
    if job.status in RUNNING or job.status in ("queued", "render_queued"):
        raise AppError("JOB_BUSY", "Công việc đang chạy.", 409)
    source = job.options.get("subtitle_source", "audio")
    if "subtitle_source" in body.model_fields_set and body.subtitle_source != source:
        raise AppError("BAD_SOURCE", "Không thể đổi nguồn phụ đề trong tùy chọn kết xuất.", 409)
    options = {**job.options, **body.model_dump(), "subtitle_source": source}
    if "subtitle_placement" not in body.model_fields_set:
        options["subtitle_placement"] = job.options.get("subtitle_placement")
    previous_position = job.options.get("subtitle_bottom_pct", DEFAULT_SUBTITLE_BOTTOM_PCT)
    changed_placement = steps.uses_subtitle_tracking(job.options) != steps.uses_subtitle_tracking(options)
    previous = Options.model_validate(job.options)
    options["watermark"] = body.watermark.strip() if "watermark" in body.model_fields_set else previous.watermark
    changed_logo = previous.watermark != options["watermark"]
    if (changed_logo or changed_placement or previous_position != body.subtitle_bottom_pct
            or previous.mask != body.mask or previous.font_size != body.font_size):
        if changed_logo or job.options.get("dub_layers", {}).get("subtitles"):
            (request.app.state.settings.data_dir / job_id / dub.DUB_OUTPUT).unlink(missing_ok=True)
        activity.record(db, job_id, "options_saved", "Đã lưu tùy chọn phụ đề",
                        f"Cỡ chữ {body.font_size} · Vị trí {body.subtitle_bottom_pct}% từ đáy"
                        + (" · Đã đổi logo chữ" if changed_logo else ""))
        (request.app.state.settings.data_dir / job_id / "output.mp4").unlink(missing_ok=True)
        if job.status == "done":
            job.status = "review"
    job.options = options
    db.commit()
    db.refresh(job)
    return _editor_job(job, request, db)


@router.get("/jobs/{job_id}/tracking")
def get_tracking(job_id: str, request: Request, db: Session = Depends(get_db)):
    job = get_job_or_404(db, job_id)
    if job.options.get("subtitle_source") != "ocr" or not can_render(job):
        raise AppError("BAD_STATE", "Không có vị trí OCR để xem trước.", 409)
    try:
        directory = steps.recognition_dir(request.app.state.settings.data_dir / job_id,
                                          job.options.get("recognition_generation"))
        positions = steps.load_subtitle_tracking(directory)
    except FileNotFoundError as e:
        raise AppError("NO_TRACKING", "Không tìm thấy vị trí OCR. Hãy chọn Chèn bình thường.", 404) from e
    return [{"start_ms": a, "end_ms": b, "box": box} for a, b, box in positions]


@router.get("/jobs/{job_id}/sources", response_model=dict[str, list[SegmentIO]])
def list_sources(job_id: str, request: Request, db: Session = Depends(get_db)):
    job = get_job_or_404(db, job_id)
    if job.status != "source_review":
        raise AppError("BAD_STATE", "Công việc không ở bước chọn nguồn.", 409)
    pending = job.options.get("recognition_pending")
    d = steps.recognition_dir(request.app.state.settings.data_dir / job_id,
                              pending["generation"] if pending else job.options.get("recognition_generation"))
    return {source: steps.load_segments(d / filename) for source, filename in TRANSCRIPTS.items()}


@router.post("/jobs/{job_id}/sources", response_model=JobOut, status_code=202)
def choose_source(job_id: str, body: SourceChoice, request: Request, db: Session = Depends(get_db)):
    job = get_job_or_404(db, job_id)
    if job.status != "source_review":
        raise AppError("BAD_STATE", "Công việc không ở bước chọn nguồn.", 409)
    pending = job.options.get("recognition_pending")
    d = steps.recognition_dir(request.app.state.settings.data_dir / job_id,
                              pending["generation"] if pending else job.options.get("recognition_generation"))
    if not steps.load_segments(d / TRANSCRIPTS[body.source]):
        raise AppError("EMPTY_SOURCE", "Nguồn này không có lời thoại để dịch.", 422)
    options = dict(job.options)
    if pending:
        options["recognition_pending"] = {**pending, "source": body.source}
    else:
        options.update(subtitle_source=body.source, translation_mode=body.translation_mode)
    result = db.execute(update(Job).where(Job.id == job_id, Job.status == "source_review").values(
        options=options, status="queued", progress=0,
    ))
    if result.rowcount != 1:
        raise AppError("BAD_STATE", "Nguồn phụ đề đã được chọn.", 409)
    activity.record(db, job_id, "source_selected", "Đã chọn nguồn phụ đề", activity.SOURCE_LABEL[body.source])
    db.commit()
    db.refresh(job)
    request.app.state.worker.notify()
    return job


@router.post("/jobs/{job_id}/recognize", response_model=JobOut, status_code=202)
def recognize_again(job_id: str, body: RecognitionChoice, request: Request, db: Session = Depends(get_db)):
    job = get_job_or_404(db, job_id)
    if not can_render(job):
        raise AppError("BAD_STATE", "Chỉ nhận dạng lại khi video đã sẵn sàng chỉnh sửa.", 409)
    try:
        steps.find_input(request.app.state.settings.data_dir / job_id)
    except FileNotFoundError as exc:
        raise AppError("NOT_FOUND", "Không tìm thấy video gốc.", 404) from exc
    models = snapshot(db, request.app.state.settings)
    options = {**job.options, "recognition_pending": {
        "generation": uuid.uuid4().hex, "source": body.source, "previous_status": job.status,
        "previous_error": job.error, "previous_failed_step": job.failed_step,
        "models": {key: value for key, value in models.items() if key == "asr"},
    }}
    result = db.execute(update(Job).where(Job.id == job_id, Job.status == job.status).values(
        options=options, status="queued", progress=0, error=None, failed_step=None,
    ))
    if result.rowcount != 1:
        raise AppError("JOB_BUSY", "Công việc đã thay đổi. Hãy tải lại trang.", 409)
    activity.record(db, job_id, "recognition_queued", "Đã yêu cầu nhận dạng lại", activity.SOURCE_LABEL[body.source])
    db.commit()
    db.refresh(job)
    request.app.state.worker.notify()
    return _editor_job(job, request, db)


@router.post("/jobs/{job_id}/recognize/cancel", response_model=JobOut)
def cancel_recognition(job_id: str, request: Request, db: Session = Depends(get_db)):
    job = get_job_or_404(db, job_id)
    pending = job.options.get("recognition_pending")
    if not pending or job.status not in ("failed", "source_review"):
        raise AppError("BAD_STATE", "Chỉ hủy được nhận dạng lại khi lỗi hoặc đang chọn nguồn.", 409)
    options = dict(job.options)
    del options["recognition_pending"]
    previous = pending["previous_status"]
    result = db.execute(update(Job).where(Job.id == job_id, Job.status == job.status).values(
        options=options, status=previous, progress=100, error=pending.get("previous_error"),
        failed_step=pending.get("previous_failed_step"),
    ))
    if result.rowcount != 1:
        raise AppError("JOB_BUSY", "Công việc đã thay đổi. Hãy tải lại trang.", 409)
    activity.record(db, job_id, "recognition_cancelled", "Đã hủy nhận dạng lại, giữ nguyên phụ đề cũ")
    db.commit()
    db.refresh(job)
    return _editor_job(job, request, db)


@router.post("/jobs/{job_id}/render", response_model=JobOut, status_code=202)
def render_job(job_id: str, request: Request, mode: Literal["subtitle", "dub"] = "subtitle",
               cloud: bool = False, srt: bool = True, subtitles: bool | None = None, logo: bool | None = None,
               voice: str | None = None, background: Literal["separate", "duck", "none"] | None = None,
               background_volume: int | None = Query(None, ge=0, le=100), db: Session = Depends(get_db)):
    job = get_job_or_404(db, job_id)
    if not can_render(job):
        raise AppError("BAD_STATE", "Chỉ xuất video khi đã dịch xong.", 409)
    selected_voice = voice if voice is not None else job.options.get("dub_voice", dub.DEFAULT_VOICE)
    options = {**job.options, "render_mode": mode}
    include_subtitles = mode == "subtitle" if subtitles is None else subtitles
    if (include_subtitles or mode == "dub") and not _has_translation(db, job_id):
        raise AppError("NO_TRANSLATION", "Hãy dịch hoặc nhập phụ đề tiếng Việt trước khi xuất.", 422)
    has_logo = bool(options.get("watermark", DEFAULT_WATERMARK).strip())
    if logo and not has_logo:
        raise AppError("EMPTY_LOGO", "Hãy nhập nội dung logo hoặc bỏ chọn Thêm logo.", 422)
    include_logo = has_logo if logo is None else logo
    if mode != "dub" and not include_subtitles and not include_logo:
        raise AppError("EMPTY_EXPORT", "Hãy chọn ít nhất một thành phần để xuất video.", 422)
    options["render_layers"] = {"subtitles": include_subtitles, "logo": include_logo}
    if mode == "dub":
        if cloud != cloud_enabled(db):
            raise AppError("TTS_CHANGED", "Nguồn giọng đã đổi. Hãy tải lại trang và chọn lại giọng.", 409)
        available = dub_voices(request, db)
        if selected_voice not in available:
            raise AppError("BAD_VOICE", "Hãy chọn lại giọng lồng tiếng phù hợp.", 422)
        options["models"] = {**options.get("models", {}), "tts": vieneu_cloud.MODEL_ID if cloud else "vieneu-turbo"}
        options["dub_voice"] = selected_voice
        options["dub_srt_voice"] = (
            request.app.state.model_manager.cloud.srt_voice_id(selected_voice) if cloud and srt else None
        )
        if background is not None:
            options["dub_background"] = background
        if background_volume is not None:
            options["dub_background_volume"] = background_volume
    result = db.execute(update(Job).where(Job.id == job_id, Job.status == job.status).values(
        options=options, status="render_queued", progress=0, error=None, failed_step=None,
    ))
    if result.rowcount != 1:
        raise AppError("BAD_STATE", "Công việc đã được đưa vào hàng đợi.", 409)
    activity.record(db, job_id, "export_queued", "Đã yêu cầu xuất video", activity.export_label(options))
    db.commit()
    db.refresh(job)
    request.app.state.worker.notify()
    return job


@router.post("/jobs/{job_id}/retry", response_model=JobOut, status_code=202)
def retry_job(job_id: str, request: Request, db: Session = Depends(get_db)):
    job = get_job_or_404(db, job_id)
    if job.status != "failed":
        raise AppError("BAD_STATE", "Chỉ thử lại được công việc bị lỗi.", 409)
    if (job.failed_step == "rendering" and job.options.get("render_mode") == "dub"
            and (job.options.get("models", {}).get("tts") == vieneu_cloud.MODEL_ID) != cloud_enabled(db)):
        raise AppError("TTS_CHANGED", "Nguồn giọng đã đổi. Hãy mở video và tạo bản lồng tiếng mới.", 409)
    job.status = "render_queued" if job.failed_step == "rendering" else "queued"
    job.progress = 0
    detail = activity.export_label(job.options) if job.status == "render_queued" else None
    activity.record(db, job_id, "retried", "Đã yêu cầu thử lại", detail)
    db.commit()
    db.refresh(job)
    request.app.state.worker.notify()
    return job


@router.get("/jobs/{job_id}/video")
def get_video(job_id: str, request: Request, db: Session = Depends(get_db)):
    get_job_or_404(db, job_id)
    try:
        src = steps.find_input(request.app.state.settings.data_dir / job_id)
    except FileNotFoundError as e:
        raise AppError("NOT_FOUND", "Không thấy video.", 404) from e
    return FileResponse(src)


@router.get("/jobs/{job_id}/download")
def download(job_id: str, request: Request, type: str = "mp4", db: Session = Depends(get_db)):
    job = get_job_or_404(db, job_id)
    settings = request.app.state.settings
    stem = Path(job.filename).stem or "video"
    if type in ("mp4", "dub"):
        if type in job.options.get("invalid_outputs", []):
            raise AppError("NOT_FOUND", "Bản MP4 cũ không còn phù hợp sau khi nhận dạng lại. Hãy xuất lại.", 404)
        path = settings.data_dir / job_id / ("output.mp4" if type == "mp4" else dub.DUB_OUTPUT)
        label = "đã chèn phụ đề" if type == "mp4" else "lồng tiếng"
        if not path.is_file():
            raise AppError("NOT_FOUND", f"Chưa có video {label}.", 404)
        suffix = ".vi.mp4" if type == "mp4" else ".vi.dub.mp4"
        return FileResponse(path, media_type="video/mp4", filename=f"{stem}{suffix}")
    if type == "srt":
        rows = db.scalars(select(SegmentRow).where(SegmentRow.job_id == job_id).order_by(SegmentRow.idx)).all()
        if not any(r.vi.strip() and not r.excluded for r in rows):
            raise AppError("NOT_FOUND", "Chưa có phụ đề tiếng Việt.", 404)
        segs = [steps.Segment(r.idx, r.start_ms, r.end_ms, r.zh, r.vi, r.excluded) for r in rows]
        body = subtitle.to_srt(segs, settings.max_line_chars)
        return Response(body, media_type="application/x-subrip; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{job_id}.vi.srt"'})
    raise AppError("VALIDATION", "type phải là mp4, dub hoặc srt.", 422)
