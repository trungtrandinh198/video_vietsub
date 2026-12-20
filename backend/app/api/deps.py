from fastapi import Request
from sqlalchemy.orm import Session

from ..errors import AppError
from ..models import Job, ModelDefault
from ..pipeline import dub, vieneu_cloud


def cloud_enabled(db: Session) -> bool:
    model = db.get(ModelDefault, "tts")
    return model is not None and model.model_id == vieneu_cloud.MODEL_ID


def dub_voices(request: Request, db: Session) -> dict[str, str]:
    if not cloud_enabled(db):
        return dub.DUB_VOICES
    voices = request.app.state.model_manager.cloud.voices()
    return {**{name: voices[name] for name in dub.DUB_VOICES if name in voices}, **voices}


def get_db(request: Request):
    with request.app.state.db.session() as s:
        yield s


def get_job_or_404(db: Session, job_id: str) -> Job:
    job = db.get(Job, job_id)
    if not job:
        raise AppError("NOT_FOUND", "Không tìm thấy công việc.", 404)
    return job
