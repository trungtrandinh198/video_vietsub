import subprocess

import pytest

from app.config import reset_settings_cache
from tests.auth_helpers import TEST_PASSWORD, TEST_USERNAME


@pytest.fixture(scope="session")
def media(tmp_path_factory):
    d = tmp_path_factory.mktemp("media")
    sample, silent = d / "sample.mp4", d / "silent.mp4"
    base = ["ffmpeg", "-y", "-v", "error"]
    subprocess.run(base + ["-f", "lavfi", "-i", "testsrc=size=320x240:rate=25", "-f", "lavfi", "-i",
                           "sine=frequency=440", "-t", "6", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                           "-c:a", "aac", str(sample)], check=True)
    subprocess.run(base + ["-f", "lavfi", "-i", "testsrc=size=320x240:rate=25", "-t", "3", "-c:v",
                           "libx264", "-pix_fmt", "yuv420p", str(silent)], check=True)
    return {"sample": sample, "silent": silent}


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    d = tmp_path / "data"
    d.mkdir()
    monkeypatch.setenv("DATA_DIR", str(d))
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{d / 'app.db'}")
    monkeypatch.setenv("ASR_BACKEND", "fake")
    monkeypatch.setenv("TRANSLATE_BACKEND", "fake")
    monkeypatch.setenv("ADMIN", TEST_USERNAME)
    monkeypatch.setenv("PASSWORD", TEST_PASSWORD)
    reset_settings_cache()
    yield d
    reset_settings_cache()
