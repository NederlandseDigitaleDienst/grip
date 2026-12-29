from pathlib import Path
from typing import Annotated, Self

from pydantic import AfterValidator, StringConstraints, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def not_a_folder_of_regelhet(identifier: str) -> str:
    if identifier == "reductions":
        raise ValueError("RegelHet uses the folder reductions itself.")
    return identifier


# The place of its facts in RegelHet, and a part of paths and file names there. start.sh refuses the same ones.
type Identifier = Annotated[
    str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,62}$"), AfterValidator(not_a_folder_of_regelhet)
]
# One line, because RegelHet reads it from a file.
type Name = Annotated[
    str, StringConstraints(pattern=r"^[^\s\p{C}](?:[^\p{C}\p{Zl}\p{Zp}]*[^\s\p{C}])?$", max_length=200)
]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GRIP_")

    database_url: str
    # The RegelHet server. It listens on a network of its own, because anyone who reaches it can be anyone.
    regelhet_url: str
    # Whose administration this is, and who grants its budget. The identifiers are chosen once, because every fact holds
    # them (GDR 0034).
    instance_id: Identifier
    instance_name: Name
    granter_id: Identifier
    granter_name: Name
    # The built screens. Empty during development, where Vite serves them.
    frontend_dir: Path | None = None
    # Fictional people and signing in as one of them. Never for an instance with real people.
    example_instance: bool = False
    # Off only during development, where the screens are served without https.
    secure_cookie: bool = True

    @model_validator(mode="after")
    def the_granter_is_someone_else(self) -> Self:
        if self.instance_id == self.granter_id:
            raise ValueError("GRIP_INSTANCE_ID and GRIP_GRANTER_ID must differ.")
        return self

    @model_validator(mode="after")
    def only_an_example_goes_without_https(self) -> Self:
        if not self.secure_cookie and not self.example_instance:
            raise ValueError("GRIP_SECURE_COOKIE can only be off on an example instance.")
        return self
