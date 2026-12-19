import shutil

import httpx
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..model_manager import snapshot
from .deps import get_db

router = APIRouter()


@router.get("/health")
def health(request: Request, db: Session = Depends(get_db)):
    s = request.app.state.settings
    models = snapshot(db, s)
    db.rollback()
    asr = "whisper" if models.get("asr") else s.asr_backend
    translation = models.get("translate")
    backend = ("ollama" if translation == "qwen-1.5b" else "translategemma") if translation else s.translate_backend
    reachable = None
    if backend == "ollama" or (translation and s.translate_backend != "translategemma"):
        reachable = request.app.state.model_manager.tags()[1] is None
    elif backend in ("llama", "translategemma"):
        try:
            reachable = httpx.get(s.llm_base_url.rstrip("/") + "/models", timeout=2).status_code < 500
        except httpx.HTTPError:
            reachable = False
    return {
        "ffmpeg": bool(shutil.which("ffmpeg") and shutil.which("ffprobe")),
        "asr_backend": asr,
        "translate_backend": backend,
        "llm_reachable": reachable,
    }
