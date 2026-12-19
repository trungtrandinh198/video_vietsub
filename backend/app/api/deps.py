from fastapi import Request
from sqlalchemy.orm import Session

from ..errors import AppError
from ..models import Job


def get_db(request: Request):
    with request.app.state.db.session() as s:
        yield s


def get_job_or_404(db: Session, job_id: str) -> Job:
    job = db.get(Job, job_id)
    if not job:
        raise AppError("NOT_FOUND", "Không tìm thấy công việc.", 404)
    return job
