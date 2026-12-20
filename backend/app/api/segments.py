from typing import Literal

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import activity
from ..errors import AppError
from ..model_manager import snapshot, translation_models
from ..models import GlossaryRow, SegmentRow
from ..pipeline import audio, dub, steps
from ..pipeline.dub import DUB_OUTPUT
from ..pipeline.translate.base import context_for
from ..pipeline.translate.gemini import MODELS as GEMINI_MODELS
from ..pipeline.translate.gemini import GeminiTranslator
from ..pipeline.types import Segment
from ..schemas import SegmentIO, TranslationBatchOut, TranslationOut, TranslationRequest
from ..worker import can_render
from .deps import get_db, get_job_or_404

router = APIRouter()


def _rows(db: Session, job_id: str) -> list[SegmentRow]:
    return list(db.scalars(select(SegmentRow).where(SegmentRow.job_id == job_id).order_by(SegmentRow.idx)))


@router.get("/jobs/{job_id}/segments", response_model=list[SegmentIO])
def get_segments(job_id: str, db: Session = Depends(get_db)):
    get_job_or_404(db, job_id)
    return _rows(db, job_id)


def _checked_text(idx: int, vi: str) -> str:
    vi = vi.strip()
    if not vi:
        raise AppError("INCOMPLETE_TRANSLATION", f"Dòng {idx + 1} không có kết quả dịch.", 422)
    return vi


@router.post("/jobs/{job_id}/segments/translate-all", response_model=TranslationBatchOut)
def translate_all_segments(job_id: str, request: Request,
                           translation_mode: Literal["separate", "joint", "full"] = "separate",
                           body: TranslationRequest | None = None,
                           db: Session = Depends(get_db)):
    job = get_job_or_404(db, job_id)
    if not can_render(job):
        raise AppError("BAD_STATE", "Chỉ dịch khi đã có nội dung gốc và video không đang xuất.", 409)
    lines = [Segment(r.idx, r.start_ms, r.end_ms, r.zh.strip())
             for r in _rows(db, job_id) if r.zh.strip()]
    if not lines:
        raise AppError("NO_SOURCE_TEXT", "Không có câu gốc để dịch lại.", 422)
    glossary = {g.zh: g.vi for g in db.scalars(select(GlossaryRow))}
    models = snapshot(db, request.app.state.settings)
    instructions = body.instructions.strip() if body else ""
    if instructions and models.get("translate") not in GEMINI_MODELS:
        raise AppError("INSTRUCTIONS_NOT_SUPPORTED", "Hướng dẫn thêm chỉ hỗ trợ Google Gemini. "
                       "Hãy chọn Gemini trong Cài đặt hoặc để trống hướng dẫn.", 422)
    if translation_mode == "full" and models.get("translate") not in GEMINI_MODELS:
        raise AppError("FULL_TRANSLATION_MODEL", "Dịch toàn bộ video cần Google Gemini làm bộ dịch mặc định. "
                       "Hãy chọn Gemini trong Cài đặt hoặc chọn cách dịch khác.", 422)
    db.rollback()
    result = TranslationBatchOut(translations={}, errors={})
    with request.app.state.worker.manual_translator(models, instructions=instructions) as translator:
        if translation_mode == "full":
            if not isinstance(translator, GeminiTranslator):
                raise AppError("FULL_TRANSLATION_MODEL", "Không khởi tạo được Google Gemini cho chế độ toàn bộ.", 422)
            texts = translator.translate_full(lines, glossary)
            if len(texts) != len(lines):
                raise AppError("INCOMPLETE_TRANSLATION", "Gemini trả thiếu dòng. Bản nháp được giữ nguyên.", 502)
            return TranslationBatchOut(
                translations={line.idx: _checked_text(line.idx, text) for line, text in zip(lines, texts, strict=True)},
                errors={},
            )
        if translation_mode == "joint":
            steps.translate_joint_chunks(lines, translator, glossary)
        for pos, line in enumerate(lines):
            try:
                text = line.vi or translator.translate(line.zh, glossary, context_for(lines, pos))
                line.vi = _checked_text(line.idx, text)
            except AppError as exc:
                result.errors[line.idx] = exc.message
                continue
            result.translations[line.idx] = line.vi
    return result


@router.post("/jobs/{job_id}/segments/{idx}/translate", response_model=TranslationOut)
def translate_segment(job_id: str, idx: int, request: Request, db: Session = Depends(get_db)):
    job = get_job_or_404(db, job_id)
    if not can_render(job):
        raise AppError("BAD_STATE", "Chỉ dịch khi đã có nội dung gốc và video không đang xuất.", 409)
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
    models = (snapshot(db, request.app.state.settings) if job.options.get("translation_mode") is None
              else translation_models(db, job.options))
    db.rollback()
    with request.app.state.worker.manual_translator(models) as translator:
        vi = translator.translate(text, glossary, context)
    return TranslationOut(vi=_checked_text(idx, vi))


@router.put("/jobs/{job_id}/segments", response_model=list[SegmentIO])
def put_segments(job_id: str, body: list[SegmentIO], request: Request, db: Session = Depends(get_db)):
    job = get_job_or_404(db, job_id)
    if not can_render(job):
        raise AppError("BAD_STATE", "Chỉ sửa phụ đề khi đã dịch xong.", 409)
    if not body:
        raise AppError("VALIDATION", "Danh sách phụ đề không được rỗng.", 422)
    prev_end = 0
    for i, s in enumerate(body):
        if s.idx != i:
            raise AppError("VALIDATION", "idx phải liên tục từ 0.", 422)
        if s.end_ms <= s.start_ms:
            raise AppError("VALIDATION", f"Dòng {i + 1}: thời gian kết thúc phải sau bắt đầu.", 422)
        if s.start_ms < prev_end:
            raise AppError("VALIDATION", f"Dòng {i + 1}: bị chồng lấn với dòng trước.", 422)
        prev_end = s.end_ms
    existing = _rows(db, job_id)
    old_times = {r.idx: (r.start_ms, r.end_ms) for r in existing}
    if any(old_times.get(s.idx) != (s.start_ms, s.end_ms) for s in body):
        duration = audio.probe(steps.find_input(request.app.state.settings.data_dir / job_id))["duration_ms"]
        for s in body:
            if old_times.get(s.idx) != (s.start_ms, s.end_ms) and s.end_ms > duration:
                raise AppError("VALIDATION", f"Dòng {s.idx + 1}: thời gian vượt quá độ dài video.", 422)
    before = {r.idx: (r.start_ms, r.end_ms, r.zh, r.vi, r.dub_speed, r.excluded) for r in existing}
    after = {s.idx: (s.start_ms, s.end_ms, s.zh, s.vi, s.dub_speed, s.excluded) for s in body}
    changed = sum(before.get(idx) != after.get(idx) for idx in before.keys() | after.keys())
    if changed:
        activity.record(db, job_id, "subtitles_saved", "Đã lưu chỉnh sửa phụ đề", f"{changed} dòng thay đổi")
    if ([(r.start_ms, r.end_ms, r.vi, r.excluded) for r in existing]
            != [(s.start_ms, s.end_ms, s.vi, s.excluded) for s in body]):
        d = request.app.state.settings.data_dir / job_id
        (d / "output.mp4").unlink(missing_ok=True)
        (d / DUB_OUTPUT).unlink(missing_ok=True)
        if job.status == "done":
            job.status = "review"
    elif [r.dub_speed for r in existing] != [s.dub_speed for s in body]:
        (request.app.state.settings.data_dir / job_id / DUB_OUTPUT).unlink(missing_ok=True)
    old = {r.idx: r.vi for r in existing}
    db.query(SegmentRow).filter_by(job_id=job_id).delete()
    db.add_all(
        SegmentRow(job_id=job_id, idx=s.idx, start_ms=s.start_ms, end_ms=s.end_ms, zh=s.zh, vi=s.vi,
                   edited=s.edited or old.get(s.idx) != s.vi, dub_speed=s.dub_speed, excluded=s.excluded)
        for s in body
    )
    db.commit()
    return _rows(db, job_id)


@router.get("/jobs/{job_id}/dub-report")
def dub_report(job_id: str, request: Request, db: Session = Depends(get_db)):
    job = get_job_or_404(db, job_id)
    if "dub" in job.options.get("invalid_outputs", []):
        raise AppError("NOT_FOUND", "Báo cáo lồng tiếng cũ không còn phù hợp sau khi nhận dạng lại.", 404)
    return dub.load_report(request.app.state.settings.data_dir / job_id)
