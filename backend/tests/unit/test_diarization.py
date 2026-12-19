import json
import subprocess

import pytest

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
    result = diarization.analyze(source)
    assert [(turn.speaker, turn.start_ms, turn.end_ms) for turn in result] == [("A", 50, 500)]
    assert seen["src"] == source
    assert seen["env"]["HF_HOME"].endswith("/backend/data/models/pyannote")
    assert seen["env"]["PYANNOTE_METRICS_ENABLED"] == "0"
    assert seen["env"]["HF_HUB_DISABLE_TELEMETRY"] == "1"
    assert not seen["wav"].exists()


def test_model_error_does_not_expose_subprocess_output(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(diarization.audio, "extract_audio", lambda *_: None)
    monkeypatch.setattr(diarization.subprocess, "run", lambda command, **_: subprocess.CompletedProcess(
        command, 1, stdout="", stderr="DIARIZATION_STAGE:model\nprivate-token-or-path\n",
    ))
    with pytest.raises(AppError) as error:
        diarization.analyze(tmp_path / "input.mp4")
    assert error.value.code == "DIARIZATION_FAILED"
    assert "Hugging Face" in error.value.message
    assert "private-token-or-path" not in error.value.message
    assert "private-token-or-path" not in caplog.text
