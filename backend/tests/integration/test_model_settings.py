import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.model_manager import CATALOG
from app.pipeline.translate.llama_backend import OllamaTranslator
from tests.auth_helpers import login

QWEN = CATALOG["qwen-1.5b"]


def test_install_test_and_activate_preserve_already_queued_video(data_dir, media, monkeypatch):
    settings = Settings()
    app = create_app(settings, start_worker=False)
    manager = app.state.model_manager
    installed = {}

    def install(model):
        assert model == QWEN
        installed[model.tag] = {"digest": "one-local-version"}

    def generate(req):
        assert req.url.path == "/api/chat"
        assert QWEN.tag.encode() in req.content
        return httpx.Response(200, json={"message": {"content": "Dịch bằng Qwen"}})

    monkeypatch.setattr(manager, "tags", lambda: (installed, None))
    monkeypatch.setattr(manager, "install", install)
    translator = OllamaTranslator("http://127.0.0.1:8081", model=QWEN.tag,
                                  client=httpx.Client(transport=httpx.MockTransport(generate)))
    monkeypatch.setattr(manager, "translator", lambda model: translator if model == QWEN else pytest.fail(str(model)))
    with translator.client, TestClient(app) as c:
        login(c)

        def upload():
            return c.post("/api/jobs", files={"file": ("sample.mp4", media["sample"].read_bytes(), "video/mp4")}).json()

        old = upload()
        defaults = {"models": [QWEN.id]}
        assert c.put("/api/model-settings/defaults", json=defaults).status_code == 422
        assert c.post("/api/model-settings/install", json={"value": "https://example.invalid/x.gguf"}).status_code == 422
        assert c.post("/api/model-settings/install", json={"value": f"https://ollama.com/library/{QWEN.tag}"}).status_code == 200
        assert c.put("/api/model-settings/defaults", json=defaults).status_code == 422
        assert c.post("/api/model-settings/test", json={"value": QWEN.id}).status_code == 200
        installed[QWEN.tag]["digest"] = "changed-outside-the-app"
        assert c.put("/api/model-settings/defaults", json=defaults).status_code == 422
        assert c.post("/api/model-settings/test", json={"value": QWEN.id}).status_code == 200
        assert c.put("/api/model-settings/defaults", json=defaults).status_code == 200
        assert c.delete(f"/api/model-settings/{QWEN.id}").status_code == 409
        new = upload()
        assert old["options"]["models"].get("translate") is None
        assert new["options"]["models"]["translate"] == QWEN.id
        while app.state.worker.run_once():
            pass
        assert c.get(f"/api/jobs/{old['id']}/segments").json()[0]["vi"] == "[VI] 大家好"
        assert c.get(f"/api/jobs/{new['id']}/segments").json()[0]["vi"] == "Dịch bằng Qwen"
        assert any(QWEN.label in (e["detail"] or "") for e in c.get(f"/api/jobs/{new['id']}/details").json()["events"])

    restarted = create_app(settings, start_worker=False)
    monkeypatch.setattr(restarted.state.model_manager, "tags", lambda: (installed, None))
    with TestClient(restarted) as client:
        login(client)
        row = next(m for m in client.get("/api/model-settings").json()["entries"] if m["id"] == QWEN.id)
        assert row["active"] and row["installed"] and "Dịch bằng Qwen" in row["check"]
