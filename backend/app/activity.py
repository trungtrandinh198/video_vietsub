from sqlalchemy.orm import Session

from .models import JobEvent

SOURCE_LABEL = {"audio": "Lời thoại (ASR)", "ocr": "Chữ trên video (OCR)", "compare": "Cả lời thoại và chữ trên video"}
STEP_LABEL = {
    "extracting": "Tách âm thanh",
    "transcribing": "Nhận dạng tiếng Trung",
    "source_review": "Đã nhận dạng, chờ chọn nguồn",
    "translating": "Dịch sang tiếng Việt",
    "review": "Đã có nội dung, sẵn sàng chỉnh sửa",
}


def export_label(options: dict) -> str:
    layers = options.get("render_layers", {})
    if options.get("render_mode") == "dub":
        label = "MP4 phụ đề + lồng tiếng" if layers.get("subtitles") else "MP4 lồng tiếng"
        return f"{label} · {options['dub_voice']}"
    return "MP4 phụ đề" if layers.get("subtitles", True) else "MP4 logo"


def record(db: Session, job_id: str, kind: str, message: str, detail: str | None = None) -> None:
    db.add(JobEvent(job_id=job_id, kind=kind, message=message, detail=detail))
