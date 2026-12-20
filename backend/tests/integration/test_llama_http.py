"""Chạy backend với TRANSLATE_BACKEND=llama trỏ vào một llama-server giả qua HTTP thật."""
import socket
import threading
import time

import pytest
import uvicorn
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.auth_helpers import login

PROMPTS: list[str] = []


def _fake_llama() -> FastAPI:
    app = FastAPI()

    @app.post("/v1/chat/completions")
    async def chat(req: Request):
        body = await req.json()
        PROMPTS.append(body["messages"][0]["content"])
        text = PROMPTS[-1].split("\n\n")[-1]
        return {"choices": [{"message": {"content": f"VI({text})"}}]}

    @app.post("/api/generate")
    async def completion(req: Request):
        body = await req.json()
        PROMPTS.append(body["prompt"])
        text = body["prompt"].split("\n\n\n", 1)[1].split("<end_of_turn>", 1)[0]
        assert body["model"] == "translategemma:4b-it-q4_K_M"
        assert body["raw"] and not body["stream"] and body["options"]["stop"] == ["<end_of_turn>"]
        if text == "大家好":
            return {"response": "Chào mọi người" if "Không chép lại chữ Hán" in body["prompt"] else text}
        return {"response": {"欢迎收看": "Chào mừng", "我们开始吧": "Bắt đầu thôi"}.get(text, "Bản dịch khác")}

    @app.get("/v1/models")
    async def models():
        return {"data": []}

    return app


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.mark.parametrize("backend", ["llama", "translategemma"])
def test_llama_backend_end_to_end(data_dir, media, monkeypatch, backend):
    PROMPTS.clear()
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(_fake_llama(), host="127.0.0.1", port=port, log_level="error"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(50):
        if server.started:
            break
        time.sleep(0.1)
    try:
        monkeypatch.setenv("TRANSLATE_BACKEND", backend)
        monkeypatch.setenv("LLM_BASE_URL", f"http://127.0.0.1:{port}/v1")
        app = create_app(Settings(), start_worker=False)
        with TestClient(app) as c:
            login(c)
            c.post("/api/glossary", json={"zh": "大家", "vi": "mọi người"})
            with open(media["sample"], "rb") as f:
                jid = c.post("/api/jobs", files={"file": ("a.mp4", f, "video/mp4")},
                             data={"options": '{"translation_mode":"separate"}'}).json()["id"]
            while app.state.worker.run_once():
                pass
            segs = c.get(f"/api/jobs/{jid}/segments").json()
            if backend == "translategemma":
                assert segs[0]["vi"] == "Chào mọi người"
                assert "Chinese (zh-Hans) to Vietnamese (vi)" in PROMPTS[0]
                assert "大家 = mọi người" in PROMPTS[0]
                assert PROMPTS[0].endswith("大家好<end_of_turn>\n<start_of_turn>model\n")
                assert "Không chép lại chữ Hán" in PROMPTS[1]
                assert "大家 = mọi người" in PROMPTS[1]
                assert len(PROMPTS) == len(segs) + 1
            else:
                assert segs[0]["vi"] == "VI(大家好)"
                assert any("大家 翻译成 mọi người" in p for p in PROMPTS)
            assert c.get("/api/health").json()["llm_reachable"] is True
    finally:
        server.should_exit = True
        t.join(timeout=5)
