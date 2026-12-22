"""Xử lý hàng đợi video; run_once() chạy một job đồng bộ."""
import logging
import shutil
import threading
from _thread import LockType
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import select

from . import activity
from .config import Settings
from .db import Database
from .errors import AppError
from .model_manager import CATALOG, CLOUD_TRANSLATORS, ModelManager, describe, fast_export, translation_models
from .models import GlossaryRow, Job, SegmentRow
from .pipeline import dub, steps, vieneu_cloud
from .pipeline.asr.base import ASRBackend
from .pipeline.asr.whisper_backend import WhisperBackend
from .pipeline.translate.base import Translator

log = logging.getLogger("worker")
RUNNING = {"extracting": "queued", "transcribing": "queued", "translating": "queued", "rendering": "render_queued"}


def can_render(job: Job) -> bool:
    return job.status in ("review", "done") or (job.status == "failed" and job.failed_step == "rendering")


class Worker:
    def __init__(self, db: Database, settings: Settings, asr: ASRBackend, translator: Translator,
                 model_manager: ModelManager | None = None):
        self.db, self.settings, self.asr, self.translator = db, settings, asr, translator
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._threads: list[threading.Thread] = []
        self._claim_lock = threading.Lock()
        self._claimed: set[str] = set()
        self._model_locks_lock = threading.Lock()
        self._model_locks: dict[str, LockType] = {}
        self.model_manager = model_manager or ModelManager(settings)

    def model_lock(self, model_id: str):
        with self._model_locks_lock:
            return self._model_locks.setdefault(model_id, threading.Lock())

    def is_idle(self) -> bool:
        with self._claim_lock, self._model_locks_lock:
            return (not self._claimed and not any(thread.is_alive() for thread in self._threads)
                    and not any(lock.locked() for lock in self._model_locks.values()))

    def _translator_for(self, models: dict[str, str]) -> Translator:
        model = CATALOG.get(models.get("translate", ""))
        if model and not (model.id == "gemma-4b" and self.settings.translate_backend == "translategemma"):
            return self.model_manager.translator(model)
        return self.translator

    @contextmanager
    def manual_translator(self, models: dict[str, str], *, instructions: str = "") -> Generator[Translator, None, None]:
        if models.get("translate") in CLOUD_TRANSLATORS:
            translator = self.model_manager.cloud_translator(models["translate"], instructions=instructions)
            with translator.client:
                yield translator
            return
        model_id = models.get("translate") or f"translate:{self.settings.translate_backend}"
        with self.model_lock(model_id):
            yield self._translator_for(models)

    # ---- vòng đời ----
    def recover(self) -> None:
        with self.db.session() as s:
            for job in s.scalars(select(Job).where(Job.status.in_(list(RUNNING)))):
                activity.record(s, job.id, "recovered", "Đã đưa lại vào hàng đợi sau khi khởi động lại")
                job.status = RUNNING[job.status]
                job.progress = 0

    def start(self) -> None:
        self.recover()
        self._threads = [threading.Thread(target=self._loop, daemon=True, name=f"worker-{i}") for i in range(2)]
        for thread in self._threads:
            thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        for thread in self._threads:
            thread.join(timeout=5)

    def notify(self) -> None:
        self._wake.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                did = self.run_once()
            except Exception:
                log.exception("worker lỗi ngoài dự kiến")
                did = False
            if not did:
                self._wake.wait(timeout=1.0)
                self._wake.clear()

    # ---- xử lý ----
    def job_dir(self, job_id: str) -> Path:
        return self.settings.data_dir / job_id

    def _set(self, job_id: str, **kw) -> None:
        with self.db.session() as s:
            job = s.get(Job, job_id)
            if job:
                status = kw.get("status")
                if status and status != job.status:
                    if status in activity.STEP_LABEL:
                        models = kw.get("options", job.options).get("models", {})
                        detail = describe(models, "translate") if status == "translating" else None
                        if status == "translating" and models.get("translate") == "qwen-1.5b":
                            detail = f"{detail} · dịch từng câu"
                        if status == "transcribing" and job.options.get("subtitle_source") != "ocr":
                            detail = describe(models, "asr")
                        activity.record(s, job_id, status, activity.STEP_LABEL[status], detail)
                    elif status in ("rendering", "done"):
                        message = "Đang xuất video" if status == "rendering" else "Đã xuất video"
                        kind = "export_started" if status == "rendering" else "export_finished"
                        label = activity.export_label(job.options)
                        if job.options.get("render_mode") == "dub" and job.options.get("models", {}).get("tts"):
                            label += " · " + CATALOG[job.options["models"]["tts"]].label
                        activity.record(s, job_id, kind, message, label)
                for k, v in kw.items():
                    setattr(job, k, v)

    def _next(self) -> tuple[str, str] | None:
        with self._claim_lock, self.db.session() as s:
            query = select(Job).where(Job.status.in_(["queued", "render_queued"]))
            if self._claimed:
                query = query.where(Job.id.not_in(self._claimed))
            job = s.scalars(query.order_by(Job.created_at, Job.id).limit(1)).first()
            if job:
                self._claimed.add(job.id)
                return job.id, job.status
            return None

    def run_once(self) -> bool:
        nxt = self._next()
        if not nxt:
            return False
        job_id, status = nxt
        try:
            if status == "queued":
                self._run_pipeline(job_id)
            else:
                self._run_render(job_id)
        except AppError as e:
            self._fail(job_id, f"[{e.code}] {e.message}")
        except Exception as e:
            log.exception("job %s lỗi", job_id)
            self._fail(job_id, f"[INTERNAL] {e}")
        finally:
            with self._claim_lock:
                self._claimed.remove(job_id)
            self._wake.set()
        return True

    def _fail(self, job_id: str, msg: str) -> None:
        """Trạng thái đang chạy chính là tên bước bị lỗi."""
        with self.db.session() as s:
            job = s.get(Job, job_id)
            if job:
                job.failed_step = job.status if job.status in RUNNING else "extracting"
                job.status, job.error = "failed", msg
                label = (activity.export_label(job.options) if job.failed_step == "rendering"
                         else activity.STEP_LABEL[job.failed_step])
                activity.record(s, job_id, "failed", f"Lỗi: {label}", msg)

    def _run_pipeline(self, job_id: str) -> None:
        d = self.job_dir(job_id)
        with self.db.session() as s:
            options = s.get(Job, job_id).options
            source = options.get("subtitle_source", "audio")
            mode = options.get("translation_mode", "separate")
            models = options.get("models", {})
        if options.get("recognition_pending"):
            self._run_recognition(job_id, options)
            return
        if source != "ocr":
            self._set(job_id, status="extracting", progress=0, error=None, failed_step=None)
            try:
                steps.do_extract(d)
            except AppError as e:
                if source != "compare" or e.code != "NO_AUDIO":
                    raise
                steps.write_json(d / "asr.json", [])
            else:
                self._set(job_id, status="transcribing", progress=0)
                selected = CATALOG.get(models.get("asr", ""))
                asr = WhisperBackend(self.model_manager.whisper_path(selected)) if selected else self.asr
                with self.model_lock(selected.id if selected else f"asr:{self.settings.asr_backend}"):
                    steps.do_asr(d, asr)
        if source != "audio":
            self._set(job_id, status="transcribing", progress=0, error=None, failed_step=None)
            steps.do_ocr(d, allow_empty=source == "compare")
        if source == "compare":
            if not (steps.load_segments(d / "asr.json") or steps.load_segments(d / "ocr_transcript.json")):
                raise AppError("NO_SUBTITLES", "Không tìm thấy lời thoại hay phụ đề tiếng Trung trong video.", 422)
            self._set(job_id, status="source_review", progress=100)
            return
        if mode is None:
            segs = steps.load_segments(d / ("ocr_transcript.json" if source == "ocr" else "asr.json"))
        else:
            with self.db.session() as s:
                models = translation_models(s, options)
                glossary = {g.zh: g.vi for g in s.scalars(select(GlossaryRow))}
            self._set(job_id, status="translating", progress=0, options={**options, "models": models})
            model_id = models.get("translate") or f"translate:{self.settings.translate_backend}"
            if model_id in CLOUD_TRANSLATORS:
                segs = steps.do_translate(d, self._translator_for(models), glossary,
                                          lambda p: self._set(job_id, progress=p),
                                          use_ocr=source == "ocr", joint=mode == "joint")
            else:
                with self.model_lock(model_id):
                    segs = steps.do_translate(d, self._translator_for(models), glossary,
                                              lambda p: self._set(job_id, progress=p),
                                              use_ocr=source == "ocr", joint=mode == "joint")
        with self.db.session() as s:
            s.query(SegmentRow).filter_by(job_id=job_id).delete()
            s.add_all(SegmentRow(job_id=job_id, idx=x.idx, start_ms=x.start_ms, end_ms=x.end_ms, zh=x.zh, vi=x.vi)
                      for x in segs)
        self._set(job_id, status="review", progress=100)

    def _run_recognition(self, job_id: str, options: dict) -> None:
        pending = options["recognition_pending"]
        source = pending["source"]
        d = self.job_dir(job_id)
        work = steps.recognition_dir(d, pending["generation"])
        work.mkdir(parents=True, exist_ok=True)
        src = steps.find_input(d)
        target = work / src.name
        if not target.exists():
            target.symlink_to(src.resolve())
        if source != "ocr":
            self._set(job_id, status="extracting", progress=0, error=None, failed_step=None)
            try:
                steps.do_extract(work)
            except AppError as exc:
                if source != "compare" or exc.code != "NO_AUDIO":
                    raise
                steps.write_json(work / "asr.json", [])
            else:
                self._set(job_id, status="transcribing", progress=0)
                selected = CATALOG.get(pending["models"].get("asr", ""))
                asr = WhisperBackend(self.model_manager.whisper_path(selected)) if selected else self.asr
                with self.model_lock(selected.id if selected else f"asr:{self.settings.asr_backend}"):
                    steps.do_asr(work, asr)
        if source != "audio":
            self._set(job_id, status="transcribing", progress=0, error=None, failed_step=None)
            steps.do_ocr(work, allow_empty=source == "compare")
        if source == "compare":
            if not (steps.load_segments(work / "asr.json") or steps.load_segments(work / "ocr_transcript.json")):
                raise AppError("NO_SUBTITLES", "Không tìm thấy lời thoại hay phụ đề tiếng Trung trong video.", 422)
            self._set(job_id, status="source_review", progress=100)
            return
        segs = steps.load_segments(work / ("ocr_transcript.json" if source == "ocr" else "asr.json"))
        if not segs:
            raise AppError("NO_SUBTITLES", "Không tìm thấy nội dung để nhận dạng lại.", 422)
        with self.db.session() as s:
            job = s.get(Job, job_id)
            new_options = {**job.options, "subtitle_source": source, "translation_mode": None,
                           "recognition_generation": pending["generation"], "invalid_outputs": ["mp4", "dub"],
                           "models": {**job.options.get("models", {}), **pending["models"]}}
            del new_options["recognition_pending"]
            s.query(SegmentRow).filter_by(job_id=job_id).delete()
            s.add_all(SegmentRow(job_id=job_id, idx=x.idx, start_ms=x.start_ms, end_ms=x.end_ms, zh=x.zh, vi="")
                      for x in segs)
            job.options, job.status, job.progress = new_options, "review", 100
            job.error, job.failed_step = None, None
            activity.record(s, job_id, "recognition_completed", "Đã nhận dạng lại nội dung",
                            activity.SOURCE_LABEL[source])

    def _run_render(self, job_id: str) -> None:
        d = self.job_dir(job_id)
        with self.db.session() as s:
            job = s.get(Job, job_id)
            options = dict(job.options)
            rows = s.scalars(select(SegmentRow).where(SegmentRow.job_id == job_id).order_by(SegmentRow.idx)).all()
            segs = [steps.Segment(r.idx, r.start_ms, r.end_ms, r.zh, r.vi, r.excluded) for r in rows]
            speeds = {r.idx: r.dub_speed for r in rows if r.dub_speed}
            fast = fast_export(s)
        self._set(job_id, status="rendering", progress=0, error=None, failed_step=None)
        def progress(p: int) -> None:
            self._set(job_id, progress=p)

        if options.get("render_mode") == "dub":
            use_cloud = options.get("models", {}).get("tts") == vieneu_cloud.MODEL_ID
            def render_dub() -> None:
                dub.render_dub(steps.find_input(d), segs, options["dub_voice"], progress, speeds,
                               options.get("dub_background", dub.DEFAULT_BACKGROUND),
                               options.get("dub_background_volume", dub.DEFAULT_BACKGROUND_VOLUME),
                               options=options, settings=self.settings,
                               fast=fast, cloud=self.model_manager.cloud if use_cloud else None)
            if use_cloud:
                render_dub()
            else:
                with self.model_lock(options.get("models", {}).get("tts") or "vieneu-turbo"):
                    render_dub()
        else:
            steps.do_render(d, segs, options, self.settings, progress, fast=fast)
        if "render_layers" in options:
            kind = "dub" if options.get("render_mode") == "dub" else "mp4"
            options[f"{kind}_layers"] = options["render_layers"]
        kind = "dub" if options.get("render_mode") == "dub" else "mp4"
        if "invalid_outputs" in options:
            options["invalid_outputs"] = [item for item in options["invalid_outputs"] if item != kind]
        self._set(job_id, status="done", progress=100, options=options)

    def delete_files(self, job_id: str) -> None:
        shutil.rmtree(self.job_dir(job_id), ignore_errors=True)
