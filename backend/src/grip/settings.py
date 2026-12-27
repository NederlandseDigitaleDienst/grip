from pathlib import Path
from typing import Self

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GRIP_")

    database_url: str
    # The built screens. Empty during development, where Vite serves them.
    frontend_dir: Path | None = None
    # Fictional people and signing in as one of them. Never for an instance with real people.
    example_instance: bool = False
    # Off only during development, where the screens are served without https.
    secure_cookie: bool = True

    @model_validator(mode="after")
    def only_an_example_goes_without_https(self) -> Self:
        if not self.secure_cookie and not self.example_instance:
            raise ValueError("GRIP_SECURE_COOKIE can only be off on an example instance.")
        return self
