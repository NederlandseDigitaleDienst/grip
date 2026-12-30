"""Records in Grip through its public API, the way a screen does (GDR 0008).

Only an example instance lets a script sign in, so nothing here works anywhere else (GDR 0022).
"""

import uuid
from dataclasses import dataclass
from typing import Any

import httpx2

API = "/api/v1"
COOKIE = "grip_sessie"
# The roles the scripts record as or for, with the word for someone who has it.
NEEDED = {"beheerder": "beheerder", "team": "teamlid", "meelezer": "meelezer"}


class RefusedError(Exception):
    """Grip did not accept a request. The detail is the Dutch sentence of its answer."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(f"{status} {detail}")
        self.status, self.detail = status, detail


@dataclass(frozen=True)
class Someone:
    """An invented person of the example, and the organisation they act for."""

    person: str
    organisation: str


def answer(response: httpx2.Response) -> Any:
    if response.is_success:
        return response.json()
    try:
        detail = str(response.json()["detail"])
    except ValueError, KeyError, TypeError:
        detail = "Het antwoord komt niet van Grip."
    raise RefusedError(response.status_code, detail)


class Grip:
    def __init__(self, http: httpx2.Client) -> None:
        self.http = http

    def sign_in(self) -> dict[str, Someone]:
        """Sign in as the administrator, and give the invented people by their role: the first one by name."""
        people: dict[str, Someone] = {}
        for found in answer(self.http.get(f"{API}/personen/voorbeeld")):
            for held in found["rollen"]:
                people.setdefault(held["rol"], Someone(found["id"], held["organisatie"]["id"]))
        for role, someone in NEEDED.items():
            if role not in people:
                raise RefusedError(404, f"Er is geen verzonnen {someone}.")
        response = self.http.post(f"{API}/sessie", json={"persoon": people["beheerder"].person})
        answer(response)
        # By hand: the cookie is marked Secure on a preview, so no client sends it over http by itself.
        self.http.headers["Cookie"] = f"{COOKIE}={response.cookies[COOKIE]}"
        return people

    def get(self, path: str) -> Any:
        return answer(self.http.get(f"{API}{path}"))

    def give_role(self, person: str, role: str, level: str, organisation: str) -> None:
        """A role that the person has already is not given again."""
        body = {"rol": role, "budgetinzage": level, "organisatie": organisation}
        answer(self.http.post(f"{API}/personen/{person}/rollen", json=body))

    def record(self, path: str, body: object, key: uuid.UUID) -> str:
        """Record something and give its identifier. The same key and body again record nothing."""
        response = self.http.post(f"{API}{path}", json=body, headers={"Idempotency-Key": str(key)})
        return str(answer(response)["id"])
