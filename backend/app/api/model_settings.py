import logging
import platform
from contextlib import ExitStack

import httpx
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import AppError
from ..model_manager import CATALOG, CLOUD_TRANSLATORS, ModelManager, fast_export, snapshot
from ..models import Job, ModelDefault, ModelVerification
from ..pipeline import gemini_quota, vieneu_cloud
from ..pipeline.translate.deepl import DeepLTranslator, DeepLUsage
from ..worker import RUNNING
from .deps import get_db

router = APIRouter(prefix="/model-settings")
log = logging.getLogger(__name__)
CLOUD_MODELS = {*CLOUD_TRANSLATORS, vieneu_cloud.MODEL_ID}
PROTECTED = {"whisper-small", "gemma-4b", "vieneu-turbo", *CLOUD_MODELS}


class ModelInput(BaseModel):
    value: str = Field(min_length=1, max_length=180)


class DefaultsInput(BaseModel):
    models: list[str] = Field(min_length=1, max_length=3)


class ExportInput(BaseModel):
    fast: bool = Field(strict=True)


@router.get("/usage/deepl")
def deepl_usage(request: Request) -> DeepLUsage:
    manager: ModelManager = request.app.state.model_manager
    return DeepLTranslator.usage(manager.settings.deepl_api_key)


@router.get("/usage/vieneu")
def vieneu_usage(request: Request) -> vieneu_cloud.VieNeuBalance:
    manager: ModelManager = request.app.state.model_manager
    return manager.cloud.balance()


@router.get("/usage/gemini")
def gemini_usage(request: Request) -> dict:
    manager: ModelManager = request.app.state.model_manager
    return gemini_quota.gemini_quota(manager.settings.gemini_quota_project_id)


@router.put("/export")
def set_export(body: ExportInput, db: Session = Depends(get_db)):
    db.merge(ModelDefault(stage="encoder", model_id="fast" if body.fast else "cpu"))
    db.commit()
    return {"message": "Đã lưu chế độ xuất cho lượt tiếp theo."}


@router.get("")
def model_settings(request: Request, db: Session = Depends(get_db)):
    manager: ModelManager = request.app.state.model_manager
    active = snapshot(db, manager.settings)
    tests = {row.model_id: row for row in db.scalars(select(ModelVerification))}
    tags, error = manager.tags()
    entries = []
    for model in CATALOG.values():
        fingerprint = manager.fingerprint(model, tags)
        test = tests.get(model.id)
        entries.append({
            "id": model.id, "stage": model.stage, "label": model.label, "note": model.note,
            "tag": model.tag or None, "size_bytes": model.size or tags.get(model.tag, {}).get("size"),
            "installed": bool(fingerprint), "active": active.get(model.stage) == model.id,
            "check": test.result if fingerprint and test and test.fingerprint == fingerprint else None,
            "runtime_error": manager.runtime_error(model, error),
            "removable": model.id not in PROTECTED,
        })
    progress = manager.progress_list()
    return {
        "entries": entries, "progress": progress[0] if progress else None, "operations": progress,
        "platform": platform.system(),
        "fast_export": fast_export(db),
        "architecture": platform.machine(), "ocr_available": platform.system() == "Darwin",
    }


def _lock(lock, message: str) -> None:
    if not lock.acquire(blocking=False):
        raise AppError("MODEL_BUSY", message, 409)


def _operation(request: Request, value: str, db: Session, *, install: bool) -> dict:
    manager: ModelManager = request.app.state.model_manager
    worker = request.app.state.worker
    model = manager.get(value)
    if install and model.id in CLOUD_MODELS:
        raise AppError("MODEL_NOT_INSTALLABLE", "Dịch vụ API không cần cài model.", 422)
    operation_lock = manager.operation_lock(model.id)
    operation_lock.acquire()
    execution_locked = False
    execution_lock = worker.model_lock(model.id)
    try:
        tags, error = manager.tags() if model.tag else ({}, None)
        if problem := manager.runtime_error(model, error):
            raise AppError("MODEL_RUNTIME_MISSING", problem, 422)
        before = manager.fingerprint(model, tags)
        if install and before:
            return {"message": "Model đã có sẵn; không tải lại."}
        if not install and model.stage != "tts" and not before:
            raise AppError("MODEL_NOT_INSTALLED", "Cần cài model trước khi chạy thử.", 422)
        execution_lock.acquire()
        execution_locked = True
        manager.update_progress(model, "Đang chuẩn bị")
        if install and model.stage != "tts":
            manager.install(model)
            return {"message": "Đã cài đặt. Bấm Chạy thử trước khi đặt mặc định."}
        result = manager.test(model)
        tags = manager.tags()[0] if model.tag else {}
        fingerprint = manager.fingerprint(model, tags)
        if not fingerprint:
            raise AppError("MODEL_TEST_FAILED", "Không xác nhận được phiên bản model vừa chạy thử.", 502)
        if before and before != fingerprint:
            raise AppError("MODEL_CHANGED", "Phiên bản model thay đổi khi chạy thử. Hãy chạy thử lại.", 409)
        db.merge(ModelVerification(model_id=model.id, fingerprint=fingerprint, result=result))
        db.commit()
        return {"message": result}
    except (httpx.HTTPError, OSError, ValueError) as e:
        log.exception("Model operation failed for %s", model.id)
        raise AppError("MODEL_OPERATION_FAILED", f"Thao tác với model thất bại: {e}", 502) from e
    finally:
        manager.clear_progress(model.id)
        if execution_locked:
            execution_lock.release()
        operation_lock.release()


@router.post("/install")
def install_model(body: ModelInput, request: Request, db: Session = Depends(get_db)):
    return _operation(request, body.value, db, install=True)


@router.post("/test")
def test_model(body: ModelInput, request: Request, db: Session = Depends(get_db)):
    return _operation(request, body.value, db, install=False)


@router.put("/defaults")
def set_defaults(body: DefaultsInput, request: Request, db: Session = Depends(get_db)):
    manager: ModelManager = request.app.state.model_manager
    models = [manager.get(value) for value in body.models]
    if len({model.stage for model in models}) != len(models):
        raise AppError("MODEL_DEFAULTS_INVALID", "Chỉ chọn một model mặc định cho mỗi công đoạn.", 422)
    with ExitStack() as stack:
        for model in sorted(models, key=lambda item: item.id):
            stack.enter_context(manager.operation_lock(model.id))
        tags, error = manager.tags() if any(model.tag for model in models) else ({}, None)
        for model in models:
            fingerprint = manager.fingerprint(model, tags)
            test = db.get(ModelVerification, model.id)
            if (not fingerprint or not test or test.fingerprint != fingerprint
                    or manager.runtime_error(model, error)):
                raise AppError("MODEL_NOT_VERIFIED", f"Hãy cài và chạy thử {model.label} trước khi dùng mặc định.", 422)
        with manager.selection:
            for model in models:
                db.merge(ModelDefault(stage=model.stage, model_id=model.id))
            db.commit()
        for model in models:
            if model.id in CLOUD_TRANSLATORS:
                return {"message": f"Đã chọn {model.label} cho lượt dịch tiếp theo, kể cả video cũ. Lượt đang chạy không đổi."}
        if any(model.stage == "tts" for model in models):
            return {"message": "Đã lưu nguồn giọng cho lần lồng tiếng tiếp theo, kể cả video cũ."}
        return {"message": "Đã lưu mặc định cho các video tải lên sau."}


@router.delete("/{model_id}")
def remove_model(model_id: str, request: Request, db: Session = Depends(get_db)):
    manager: ModelManager = request.app.state.model_manager
    model = manager.get(model_id)
    if model.id in PROTECTED:
        raise AppError("MODEL_PROTECTED", "Model dự phòng đi kèm dự án không thể gỡ ở đây.", 409)
    operation_lock = manager.operation_lock(model.id)
    operation_lock.acquire()
    execution_locked = False
    worker = request.app.state.worker
    execution_lock = worker.model_lock(model.id)
    try:
        _lock(execution_lock, "Model đang được sử dụng. Hãy gỡ model sau.")
        execution_locked = True
        with manager.selection:
            if snapshot(db, manager.settings).get(model.stage) == model.id:
                raise AppError("MODEL_IN_USE", "Hãy đổi model mặc định trước khi gỡ.", 409)
            statuses = [*RUNNING, "queued", "render_queued", "source_review"]
            options = db.scalars(select(Job.options).where(Job.status.in_(statuses)))
            if any(row.get("models", {}).get(model.stage) == model.id for row in options):
                raise AppError("MODEL_IN_USE", "Model đang được một video chờ hoặc đang chạy sử dụng.", 409)
            if model.stage == "asr":
                (manager.root / model.filename).unlink(missing_ok=True)
            else:
                with httpx.Client(timeout=30, trust_env=False) as client:
                    response = client.request("DELETE", f"{manager.ollama_url()}/api/delete", json={"model": model.tag})
                    if response.status_code != 404:
                        response.raise_for_status()
            test = db.get(ModelVerification, model.id)
            if test:
                db.delete(test)
            db.commit()
        return {"message": "Đã gỡ model. Video, bản dịch và các tệp xuất vẫn được giữ."}
    except (httpx.HTTPError, OSError) as e:
        log.exception("Failed removing model %s", model.id)
        raise AppError("MODEL_REMOVE_FAILED", f"Không gỡ được model: {e}", 502) from e
    finally:
        if execution_locked:
            execution_lock.release()
        operation_lock.release()
