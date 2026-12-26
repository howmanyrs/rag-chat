from pathlib import Path

from pydantic import AnyHttpUrl, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    docs_dir: Path = BACKEND_DIR.parent / "docs"
    qdrant_path: Path = BACKEND_DIR / "qdrant_data"
    fastembed_cache_path: Path = BACKEND_DIR / ".cache" / "fastembed"
    score_threshold: float = Field(default=0.81, ge=0, le=1)
    openai_api_key: SecretStr | None = None
    openai_base_url: AnyHttpUrl | None = Field(default=None, strict=True)
    openai_model: str = "gpt-4.1-mini"
