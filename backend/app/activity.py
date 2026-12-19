from sqlalchemy.orm import Session

from .models import JobEvent

SOURCE_LABEL = {"audio": "Lời thoại (ASR)", "ocr": "Chữ trên video (OCR)", "compare": "Cả lời thoại và chữ trên video"}
STEP_LABEL = {
    "extracting": "Tách âm thanh",
    "transcribing": "Nhận dạng tiếng Trung",
    "source_review": "Đã nhận dạng, chờ chọn nguồn",
    "translating": "Dịch sang tiếng Việt",
    "review": "Đã dịch xong, chờ duyệt",
}


def export_label(options: dict) -> str:
    if options.get("render_mode") == "dub":
        return f"MP4 lồng tiếng · {options['dub_voice']}"
    return "MP4 phụ đề"


def record(db: Session, job_id: str, kind: str, message: str, detail: str | None = None) -> None:
    db.add(JobEvent(job_id=job_id, kind=kind, message=message, detail=detail))
