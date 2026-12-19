from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    data_dir: Path = Path("./data")
    database_url: str = "mysql+pymysql://video_sub:change-this-password@127.0.0.1:3306/video_sub"
    asr_backend: str = "fake"
    asr_device: str = "cpu"
    whisper_model_path: Path = Path("./data/models/ggml-small.bin")
    translate_backend: str = "fake"
    llm_base_url: str = "http://127.0.0.1:8081/v1"
    hf_token: SecretStr | None = None
    max_upload_mb: int = 2048
    max_line_chars: int = 42
    font_name: str = "Arial"
    admin: str = ""
    password: SecretStr | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()
