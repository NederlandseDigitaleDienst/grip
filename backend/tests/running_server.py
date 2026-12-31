"""A real server for the tests of what stays open: the stream of signals and the texts that people write together."""

import time
import uuid
from collections.abc import Generator
from contextlib import contextmanager
from threading import Thread
from typing import Any, Literal

import httpx2
import regelhet_client
import uvicorn
from everyone import TESS
from fastapi import FastAPI
from fastapi.testclient import TestClient
from recorder import Recorder
from scratch_database import scratch_database
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from grip.app import create_app
from grip.settings import Settings


class Server:
    """A running example instance."""

    def __init__(self, app: FastAPI, address: str) -> None:
        self.app, self.address = app, address
        # In the process itself, so what is recorded here has to reach the streams of the running server.
        self.recorder = Recorder(TestClient(app, base_url="https://grip.example"))
        self.recorder.sign_in()

    def browser(self, person: uuid.UUID = TESS) -> httpx2.Client:
        client = httpx2.Client(base_url=self.address, timeout=10)
        assert client.post("/api/v1/sessie", json={"persoon": str(person)}).status_code == 201
        return client

    def alter(self, *changes: Any) -> None:
        engine = create_engine(self.app.state.settings.database_url)
        with Session(engine) as database, database.begin():
            for change in changes:
                database.execute(change)
        engine.dispose()

    def open_streams(self) -> int:
        return len(self.app.state.streams.open)

    def wait_for_streams(self, number: int) -> None:
        deadline = time.monotonic() + 10
        while self.open_streams() != number:
            assert time.monotonic() < deadline, f"{self.open_streams()} streams are open"
            time.sleep(0.01)


@contextmanager
def running(app: FastAPI, lifespan: Literal["auto", "off"] = "auto") -> Generator[Server]:
    """Without a lifespan for an app that something else started already."""
    config = uvicorn.Config(app, port=0, log_level="warning", timeout_graceful_shutdown=1, lifespan=lifespan)
    server = uvicorn.Server(config)
    thread = Thread(target=server.run)
    thread.start()
    while not server.started:
        assert thread.is_alive()
        time.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        yield Server(app, f"http://127.0.0.1:{port}")
    finally:
        server.should_exit = True
        thread.join()


@contextmanager
def example_server() -> Generator[Server]:
    with scratch_database() as url:
        settings = Settings(
            database_url=url,
            example_instance=True,
            secure_cookie=False,
            regelhet_url=regelhet_client.empty_regelhet(),
        )
        with running(create_app(settings)) as server:
            yield server
