import os

import pytest


@pytest.fixture(autouse=True)
def no_outer_repository(monkeypatch: pytest.MonkeyPatch) -> None:
    # In a hook or `git rebase --exec`, GIT_DIR points at the real repository and beats cwd.
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
