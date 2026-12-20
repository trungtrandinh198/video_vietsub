from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .api import auth, dialect, douyin, glossary, health, jobs, model_settings, segments, shortcuts
from .api.auth import get_current_user, initialize_default_account
from .config import Settings, get_settings
from .db import Database
from .douyin_download import DouyinDownloads
from .errors import AppError
from .model_manager import ModelManager
from .pipeline.factory import make_asr, make_translator
from .worker import Worker


class SPAStaticFiles(StaticFiles):
    """Trả index.html cho các đường dẫn của React Router (tải lại trang không bị 404)."""

    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as e:
            if e.status_code == 404:
                return await super().get_response("index.html", scope)
            raise


def _err(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


def create_app(
    settings: Settings | None = None, start_worker: bool = True, asr=None, translator=None, web_dir: Path | None = None
) -> FastAPI:
    settings = settings or get_settings()
    db = Database(settings.database_url)
    initialize_default_account(db, settings)
    model_manager = ModelManager(settings)
    worker = Worker(db, settings, asr or make_asr(settings), translator or make_translator(settings), model_manager)
    douyin_downloads = DouyinDownloads(settings.data_dir)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if start_worker:
            worker.start()
        yield
        douyin_downloads.stop()
        if start_worker:
            worker.stop()
        if worker.model_execution.acquire(blocking=False):
            try:
                model_manager.close()
            finally:
                worker.model_execution.release()

    app = FastAPI(title="video-sub", lifespan=lifespan)
    app.state.settings, app.state.db, app.state.worker = settings, db, worker
    app.state.model_manager = model_manager
    app.state.douyin = douyin_downloads

    @app.exception_handler(AppError)
    async def _app_error(_: Request, e: AppError):
        return _err(e.status, e.code, e.message)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, e: RequestValidationError):
        first = e.errors()[0] if e.errors() else {}
        return _err(422, "VALIDATION", f"Dữ liệu không hợp lệ: {first.get('msg', '')}")

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, e: StarletteHTTPException):
        return _err(e.status_code, "HTTP_ERROR", str(e.detail))

    app.include_router(auth.router, prefix="/api")
    app.include_router(health.router, prefix="/api")
    app.include_router(shortcuts.router, prefix="/api")
    for r in (jobs.router, segments.router, glossary.router, model_settings.router, dialect.router, douyin.router):
        app.include_router(r, prefix="/api", dependencies=[Depends(get_current_user)])

    dist = web_dir or Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if dist.exists():
        app.mount("/", SPAStaticFiles(directory=dist, html=True), name="web")
    return app


def app_factory() -> FastAPI:  # uvicorn app.main:app_factory --factory
    return create_app()
