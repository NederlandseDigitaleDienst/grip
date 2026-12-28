from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GRIP_")

    database_url: str
    # The built screens. Empty during development, where Vite serves them.
    frontend_dir: Path | None = None
