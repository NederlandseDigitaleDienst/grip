"""Someone who types in a draft, over a real WebSocket and the way y-websocket does. Everything in here is invented."""

import json
import time
import uuid
from collections.abc import Callable
from typing import Any

from pycrdt import Doc, Text, YMessageType, YSyncMessageType, write_message, write_var_uint
from running_server import Server
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import ClientConnection, connect

from grip.drafts.document import Reader

PATIENCE = 10
# Every connection that a test opened, for the end of that test.
OPENED: list[ClientConnection] = []


def sync(step: YSyncMessageType, content: bytes) -> bytes:
    return bytes([YMessageType.SYNC, step]) + write_message(content)


def presence(tab: int, clock: int, state: Any) -> bytes:
    said = json.dumps(state).encode()
    numbers = b"".join(write_var_uint(number) for number in (1, tab, clock, len(said)))
    return bytes([YMessageType.AWARENESS]) + write_message(numbers + said)


def open_socket(
    server: Server,
    draft: str,
    person: uuid.UUID | None,
    origin: str | None = "",
    page_of: uuid.UUID | None = None,
    **options: Any,
) -> ClientConnection:
    headers = {}
    if person is not None:
        headers["Cookie"] = f"grip_sessie={server.browser(person).cookies['grip_sessie']}"
    if origin is not None:
        headers["Origin"] = origin or server.address
    address = f"{server.address.replace('http', 'ws', 1)}/api/v1/concepten/{draft}/document"
    if page_of is not None:
        address += f"?persoon={page_of}"
    socket = connect(address, additional_headers=headers, max_size=None, proxy=None, close_timeout=1, **options)
    OPENED.append(socket)
    return socket


def close_everything() -> None:
    while OPENED:
        OPENED.pop().close()


def closing_code(socket: ClientConnection) -> int:
    """How the server ends a connection, whatever it still says before that."""
    try:
        while True:
            socket.recv(PATIENCE)
    except ConnectionClosed as closed:
        assert closed.rcvd is not None
        return closed.rcvd.code


class Typist:
    """A browser tab with its own copy of the text, which stays when the connection is gone."""

    def __init__(self, server: Server, draft: str, person: uuid.UUID) -> None:
        self.server, self.draft, self.person = server, draft, person
        self.document: Doc[Text] = Doc()
        self.text = self.document.get("toelichting", type=Text)
        self.tab, self.clock = self.document.client_id, 0
        self.others: dict[int, Any] = {}
        self.socket: ClientConnection | None = None
        self.document.observe(lambda event: self._typed.append(event.update))
        self._typed: list[bytes] = []
        self._unanswered, self._asked = 0, False

    def __str__(self) -> str:
        return str(self.text)

    def come(self, server: Server | None = None) -> Typist:
        self.server = server or self.server
        self._typed.clear()
        self.socket = open_socket(self.server, self.draft, self.person)
        self._unanswered, self._asked = 0, False
        # What was typed without a connection goes along with the answer to what the server misses.
        self.until(lambda: self._asked)
        self.clock += 1
        self.send(presence(self.tab, self.clock, {"naam": "Iemand Anders"}))
        self.settle()
        return self

    def go(self) -> None:
        assert self.socket is not None
        self.socket.close()
        self.socket = None

    def send(self, message: bytes) -> None:
        assert self.socket is not None
        self.socket.send(message)

    def type(self, words: str, place: int | None = None) -> None:
        self.text.insert(len(self.text) if place is None else place, words)
        self.pass_on()

    def remove(self, start: int, end: int) -> None:
        del self.text[start:end]
        self.pass_on()

    def pass_on(self) -> None:
        typed, self._typed = self._typed, []
        for update in typed if self.socket is not None else ():
            self.send(sync(YSyncMessageType.SYNC_UPDATE, update))

    def hear(self, patience: float = PATIENCE) -> tuple[int, int | None, bytes]:
        """Take in one message, and give what it was."""
        assert self.socket is not None
        message = self.socket.recv(patience)
        assert isinstance(message, bytes)
        reader = Reader(message)
        kind = reader.number()
        step = reader.number() if kind == YMessageType.SYNC else None
        content = reader.content()
        reader.end()
        if kind == YMessageType.AWARENESS:
            said = Reader(content)
            assert said.number() == 1
            tab, _clock = said.number(), said.number()
            self.others[tab] = json.loads(said.string())
        elif step == YSyncMessageType.SYNC_STEP1:
            self._asked = True
            self.send(sync(YSyncMessageType.SYNC_STEP2, self.document.get_update(content)))
        else:
            self._unanswered -= step == YSyncMessageType.SYNC_STEP2
            self.document.apply_update(content)
            self._typed.clear()
        return kind, step, content

    def until(self, reached: Callable[[], bool]) -> None:
        deadline = time.monotonic() + PATIENCE
        while not reached():
            assert time.monotonic() < deadline, f"stays at {str(self)[:200]!r}"
            self.hear()

    def settle(self) -> None:
        """Wait until the server stored everything that was sent, and until this tab has what is stored."""
        self.send(sync(YSyncMessageType.SYNC_STEP1, self.document.get_state()))
        self._unanswered += 1
        self.until(lambda: self._unanswered == 0)

    def looking(self) -> list[str]:
        return sorted(state["naam"] for state in self.others.values() if state is not None)
