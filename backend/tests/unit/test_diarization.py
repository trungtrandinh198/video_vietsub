import json
import subprocess

import pytest
from pydantic import SecretStr

from app.config import Settings
from app.errors import AppError
from app.pipeline import diarization


def test_diarization_runs_in_local_environment_and_validates_turns(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setattr(diarization.audio, "extract_audio", lambda src, wav: seen.update(src=src, wav=wav))

    def fake_run(command, **kwargs):
        seen.update(command=command, env=kwargs["env"])
        with open(command[-1], "w", encoding="utf-8") as output:
            json.dump([{"speaker": "A", "start_ms": 50, "end_ms": 500}], output)
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(diarization.subprocess, "run", fake_run)
    source = tmp_path / "input.mp4"
    result = diarization.analyze(source, hf_token=SecretStr("test-secret"))
    assert [(turn.speaker, turn.start_ms, turn.end_ms) for turn in result] == [("A", 50, 500)]
    assert seen["src"] == source
    assert seen["env"]["HF_HOME"].endswith("/backend/data/models/pyannote")
    assert seen["env"]["PYANNOTE_METRICS_ENABLED"] == "0"
    assert seen["env"]["HF_HUB_DISABLE_TELEMETRY"] == "1"
    assert seen["env"]["HF_TOKEN"] == "test-secret"
    assert not seen["wav"].exists()


def test_hf_token_in_env_file_is_loaded_as_a_secret(tmp_path, monkeypatch):
    monkeypatch.delenv("HF_TOKEN", raising=False)
    env_file = tmp_path / "settings.env"
    env_file.write_text("HF_TOKEN=test-secret\n", encoding="utf-8")
    settings = Settings(_env_file=env_file)
    assert settings.hf_token is not None
    assert settings.hf_token.get_secret_value() == "test-secret"
    assert "test-secret" not in repr(settings)

    monkeypatch.setenv("HF_TOKEN", "environment-secret")
    assert Settings(_env_file=env_file).hf_token.get_secret_value() == "environment-secret"


@pytest.mark.parametrize(("marker", "expected"), [
    ("access", "không có quyền"),
    ("network", "kết nối"),
    ("rate_limit", "giới hạn"),
    ("storage", "dung lượng"),
    ("other", "chưa xác định"),
])
def test_model_errors_are_specific_without_exposing_subprocess_output(tmp_path, monkeypatch, caplog, marker, expected):
    monkeypatch.setattr(diarization.audio, "extract_audio", lambda *_: None)
    monkeypatch.setattr(diarization.subprocess, "run", lambda command, **_: subprocess.CompletedProcess(
        command, 1, stdout="", stderr=f"DIARIZATION_STAGE:model\nDIARIZATION_ERROR:{marker}\nprivate-token-or-path\n",
    ))
    with pytest.raises(AppError) as error:
        diarization.analyze(tmp_path / "input.mp4")
    assert error.value.code == "DIARIZATION_FAILED"
    assert expected in error.value.message.lower()
    assert "private-token-or-path" not in error.value.message
    assert "private-token-or-path" not in caplog.text
