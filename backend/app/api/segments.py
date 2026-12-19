from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import activity
from ..errors import AppError
from ..models import GlossaryRow, SegmentRow
from ..pipeline import audio, diarization, dub, steps
from ..pipeline.dub import DUB_OUTPUT
from ..pipeline.translate.base import context_for
from ..pipeline.types import contains_han
from ..schemas import CharacterSegments, DubCharacter, SegmentIO, SpeakerTurn, TranslationOut
from ..worker import can_render
from .deps import get_db, get_job_or_404

router = APIRouter()


def _rows(db: Session, job_id: str) -> list[SegmentRow]:
    return list(db.scalars(select(SegmentRow).where(SegmentRow.job_id == job_id).order_by(SegmentRow.idx)))


@router.get("/jobs/{job_id}/segments", response_model=list[SegmentIO])
def get_segments(job_id: str, db: Session = Depends(get_db)):
    get_job_or_404(db, job_id)
    return _rows(db, job_id)


@router.post("/jobs/{job_id}/speaker-suggestions", response_model=list[SpeakerTurn])
def speaker_suggestions(job_id: str, request: Request, db: Session = Depends(get_db)):
    job = get_job_or_404(db, job_id)
    if not can_render(job):
        raise AppError("BAD_STATE", "Chỉ nhận diện người nói khi video đã dịch xong.", 409)
    worker = request.app.state.worker
    if not worker.model_execution.acquire(blocking=False):
        raise AppError("MODEL_BUSY", "Đang xử lý video hoặc model khác. Hãy thử lại sau.", 409)
    try:
        try:
            src = steps.find_input(request.app.state.settings.data_dir / job_id)
        except FileNotFoundError as exc:
            raise AppError("NO_VIDEO", "Không tìm thấy video gốc.", 404) from exc
        db.rollback()
        return diarization.analyze(src, hf_token=request.app.state.settings.hf_token)
    finally:
        worker.model_execution.release()


@router.post("/jobs/{job_id}/segments/{idx}/translate", response_model=TranslationOut)
def translate_segment(job_id: str, idx: int, request: Request, db: Session = Depends(get_db)):
    job = get_job_or_404(db, job_id)
    if not can_render(job):
        raise AppError("BAD_STATE", "Chỉ dịch lại từng dòng khi video đã dịch xong.", 409)
    rows = _rows(db, job_id)
    pos = next((i for i, r in enumerate(rows) if r.idx == idx), None)
    if pos is None:
        raise AppError("NOT_FOUND", "Không tìm thấy dòng phụ đề.", 404)
    row = rows[pos]
    text = row.zh.strip()
    if not text:
        raise AppError("NO_SOURCE_TEXT", "Dòng này không có câu gốc để dịch.", 422)
    glossary = {g.zh: g.vi for g in db.scalars(select(GlossaryRow))}
    context = context_for(rows, pos)
    models = job.options.get("models", {})
    db.rollback()
    vi = request.app.state.worker.translate_line(text, glossary, context, models=models).strip()
    if not vi or contains_han(vi):
        raise AppError("INCOMPLETE_TRANSLATION",
                       f"Chưa dịch được dòng {idx + 1} hoàn toàn sang tiếng Việt. Hãy thử lại hoặc sửa tay.", 422)
    return TranslationOut(vi=vi)


@router.put("/jobs/{job_id}/segments", response_model=list[SegmentIO])
def put_segments(job_id: str, body: list[SegmentIO], request: Request, db: Session = Depends(get_db)):
    return _save_segments(job_id, body, request, db)


@router.put("/jobs/{job_id}/character-segments", response_model=list[SegmentIO])
def put_character_segments(job_id: str, body: CharacterSegments, request: Request, db: Session = Depends(get_db)):
    return _save_segments(job_id, body.segments, request, db, body.characters)


def _save_segments(
    job_id: str, body: list[SegmentIO], request: Request, db: Session,
    characters: list[DubCharacter] | None = None,
):
    job = get_job_or_404(db, job_id)
    if not can_render(job):
        raise AppError("BAD_STATE", "Chỉ sửa phụ đề khi đã dịch xong.", 409)
    if not body:
        raise AppError("VALIDATION", "Danh sách phụ đề không được rỗng.", 422)
    previous_characters = job.options.get("dub_characters", [])
    updated_characters = ([character.model_dump() for character in characters]
                          if characters is not None else previous_characters)
    character_voices = {character["id"]: character["voice"] for character in updated_characters}
    if len(character_voices) != len(updated_characters):
        raise AppError("VALIDATION", "Mã nhân vật không được trùng nhau.", 422)
    if any(not character["name"].strip() or character["voice"] not in dub.DUB_VOICES
           for character in updated_characters):
        raise AppError("VALIDATION", "Tên hoặc giọng nhân vật không hợp lệ.", 422)
    prev_end = 0
    for i, s in enumerate(body):
        if s.idx != i:
            raise AppError("VALIDATION", "idx phải liên tục từ 0.", 422)
        if s.end_ms <= s.start_ms:
            raise AppError("VALIDATION", f"Dòng {i + 1}: thời gian kết thúc phải sau bắt đầu.", 422)
        if s.start_ms < prev_end:
            raise AppError("VALIDATION", f"Dòng {i + 1}: bị chồng lấn với dòng trước.", 422)
        if s.dub_character is not None and s.dub_character not in character_voices:
            raise AppError("VALIDATION", f"Dòng {i + 1}: không tìm thấy nhân vật được chọn.", 422)
        prev_end = s.end_ms
    existing = _rows(db, job_id)
    old_times = {r.idx: (r.start_ms, r.end_ms) for r in existing}
    if any(old_times.get(s.idx) != (s.start_ms, s.end_ms) for s in body):
        duration = audio.probe(steps.find_input(request.app.state.settings.data_dir / job_id))["duration_ms"]
        for s in body:
            if old_times.get(s.idx) != (s.start_ms, s.end_ms) and s.end_ms > duration:
                raise AppError("VALIDATION", f"Dòng {s.idx + 1}: thời gian vượt quá độ dài video.", 422)
    before = {r.idx: (r.start_ms, r.end_ms, r.zh, r.vi, r.dub_speed, r.excluded, r.dub_character) for r in existing}
    after = {s.idx: (s.start_ms, s.end_ms, s.zh, s.vi, s.dub_speed, s.excluded, s.dub_character) for s in body}
    changed = sum(before.get(idx) != after.get(idx) for idx in before.keys() | after.keys())
    if changed:
        activity.record(db, job_id, "subtitles_saved", "Đã lưu chỉnh sửa phụ đề", f"{changed} dòng thay đổi")
    if characters is not None and updated_characters != previous_characters:
        activity.record(db, job_id, "options_saved", "Đã cập nhật nhân vật lồng tiếng",
                        f"{len(updated_characters)} nhân vật")
    if ([(r.start_ms, r.end_ms, r.vi, r.excluded) for r in existing]
            != [(s.start_ms, s.end_ms, s.vi, s.excluded) for s in body]):
        d = request.app.state.settings.data_dir / job_id
        (d / "output.mp4").unlink(missing_ok=True)
        (d / DUB_OUTPUT).unlink(missing_ok=True)
        if job.status == "done":
            job.status = "review"
    elif ([r.dub_speed for r in existing] != [s.dub_speed for s in body]
          or [(r.dub_character, next((c["voice"] for c in previous_characters if c["id"] == r.dub_character), None))
              for r in existing] != [(s.dub_character, character_voices.get(s.dub_character)) for s in body]):
        (request.app.state.settings.data_dir / job_id / DUB_OUTPUT).unlink(missing_ok=True)
    old = {r.idx: r.vi for r in existing}
    db.query(SegmentRow).filter_by(job_id=job_id).delete()
    db.add_all(
        SegmentRow(job_id=job_id, idx=s.idx, start_ms=s.start_ms, end_ms=s.end_ms, zh=s.zh, vi=s.vi,
                   edited=s.edited or old.get(s.idx) != s.vi, dub_speed=s.dub_speed, excluded=s.excluded,
                   dub_character=s.dub_character)
        for s in body
    )
    if characters is not None:
        job.options = {**job.options, "dub_characters": updated_characters}
    db.commit()
    return _rows(db, job_id)


@router.get("/jobs/{job_id}/dub-report")
def dub_report(job_id: str, request: Request, db: Session = Depends(get_db)):
    get_job_or_404(db, job_id)
    return dub.load_report(request.app.state.settings.data_dir / job_id)
