"""Records in Grip through its public API, the way a screen does (GDR 0008).

Only an example instance lets a script sign in, so nothing here works anywhere else (GDR 0022).
"""

import uuid
from dataclasses import dataclass
from typing import Any

import httpx2
from pycrdt import (
    Doc,
    Text,
    YMessageType,
    YSyncMessageType,
    create_sync_message,
    create_update_message,
    handle_sync_message,
)
from websockets.sync.client import connect
from websockets.sync.connection import Connection

API = "/api/v1"
COOKIE = "grip_sessie"
# How many seconds a server may take to say something about a text.
PATIENCE = 30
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
        self.become(people["beheerder"].person)
        return people

    def become(self, person: str) -> None:
        """Go on as this person."""
        response = self.http.post(f"{API}/sessie", json={"persoon": person})
        answer(response)
        # By hand: the cookie is marked Secure on a preview, so no client sends it over http by itself.
        self.http.headers["Cookie"] = f"{COOKIE}={response.cookies[COOKIE]}"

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

    def draft(self, description: str, explanation: str, key: uuid.UUID) -> str:
        """Begin a request and type its explanation. A text that is there already stays as it is."""
        draft = self.record("/concepten", {"omschrijving": description}, key)
        # One that was sent is not in this list any more, and the text of a fixed one does not change.
        if any(one["id"] == draft and not one["vastgezet"] for one in self.get("/concepten")):
            self._type(draft, explanation)
        return draft

    def _type(self, draft: str, explanation: str) -> None:
        """The way a browser does, because the API takes this text over a WebSocket only."""
        server = self.http.base_url
        address = f"{server.scheme.replace('http', 'ws', 1)}://{server.netloc.decode()}{API}/concepten/{draft}/document"
        # A preview takes only a page over https for its own, and this script has no page.
        headers = {"Cookie": self.http.headers["Cookie"], "Origin": f"https://{server.netloc.decode()}"}
        document: Doc[Text] = Doc()
        text = document.get("toelichting", type=Text)
        # No proxy from the environment, as for the other requests.
        with connect(address, additional_headers=headers, proxy=None, open_timeout=PATIENCE) as socket:
            _catch_up(socket, document)
            if not str(text):
                text.insert(0, explanation)
                socket.send(create_update_message(document.get_update()))
                # The server answers in order, so after this it has stored the text.
                _catch_up(socket, document)


def _catch_up(socket: Connection, document: Doc[Text]) -> None:
    """Ask for what is missing here, and wait for the answer."""
    socket.send(create_sync_message(document))
    step = None
    while step != YSyncMessageType.SYNC_STEP2:
        message = socket.recv(PATIENCE)
        if not isinstance(message, bytes) or message[0] != YMessageType.SYNC:
            continue
        step = message[1]
        reply = handle_sync_message(message[1:], document)
        if reply is not None:
            socket.send(reply)
