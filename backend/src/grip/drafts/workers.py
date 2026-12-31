"""The processes in which Yjs reads what people send (GDR 0035).

A message of 40 kB can keep the library busy for 17 seconds and a larger one for minutes, and nothing else in a process
runs meanwhile. So that happens in a process of its own, which ends at a limit.
"""

import logging
import signal
import subprocess
import sys
from collections.abc import Generator
from contextlib import contextmanager, suppress
from queue import Empty, LifoQueue

from fastapi import HTTPException

from grip.drafts import document
from grip.drafts.document import IncompleteError, MalformedError, TooLargeError, read_fields, write_fields

# One draft holds up at most one of them. Each takes up to document.MEMORY.
AT_ONCE = 2
# In seconds, how long someone waits until one is free.
TURN = 10
BUSY = "Grip heeft het nu te druk. Probeer het straks opnieuw."
ERRORS = {error.__name__: error for error in (IncompleteError, MalformedError, TooLargeError)}

log = logging.getLogger(__name__)


class Worker:
    """One process, for one thread at a time. It is started again when it was stopped."""

    def __init__(self) -> None:
        self._process: subprocess.Popen[bytes] | None = None
        self._used = False

    def start(self) -> None:
        if self._process and self._process.poll() is not None and (code := self.stop()):
            log.warning("A process that reads drafts ended by itself: %s", code)
        if self._process is None:
            self._used = False
            # The file itself, because the rest of Grip takes three times as much memory.
            command = [sys.executable, "-I", document.__file__]
            self._process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)  # noqa: S603
            assert self._process.stdout  # noqa: S101
            if not read_fields(self._process.stdout):
                log.error("Reading drafts could not start: %s", self.stop())
                raise HTTPException(503, BUSY)

    def stop(self) -> int:
        process, self._process = self._process, None
        if process is None:
            return 0
        process.kill()
        code = process.wait()
        for stream in (process.stdin, process.stdout):
            # What was not sent yet cannot go anywhere now.
            with suppress(OSError):
                if stream:
                    stream.close()
        return code

    def ask(self, work: str, *fields: bytes, about: str = "") -> list[bytes]:
        """Let it do one of document.WORK. Going over a limit is a TooLargeError. The log says what it was about."""
        self.start()
        process, used = self._process, self._used
        self._used = True
        assert process and process.stdin and process.stdout  # noqa: S101
        try:
            write_fields(process.stdin, work.encode(), *fields)
            answer = read_fields(process.stdout)
        # The second when the server closed it from another thread.
        except OSError, ValueError:
            answer = []
        if answer:
            error = answer.pop(0).decode()
            if error:
                raise ERRORS[error]
            return answer
        code = process.wait()
        stopping = self._process is not process
        self.stop()
        log.warning("Reading a draft was stopped: %s, %s", code, about)
        # Something before this question can have ended it, so a new one gets the same question. A limit on time counts
        # for one question only.
        if used and not stopping and -code not in (signal.SIGPROF, signal.SIGALRM):
            return self.ask(work, *fields, about=about)
        # The machine is busy, or the system or the server itself ended the process. What is stored was read before, so
        # that is not too large either.
        if stopping or -code in (signal.SIGALRM, signal.SIGKILL, signal.SIGTERM) or work != "merge":
            raise HTTPException(503, BUSY)
        raise TooLargeError


class Workers:
    """Those of one server. They start when they are first needed, and end by themselves when the server is gone."""

    def __init__(self) -> None:
        self._all = [Worker() for _ in range(AT_ONCE)]
        self._free: LifoQueue[Worker] = LifoQueue()
        for worker in self._all:
            self._free.put(worker)

    @contextmanager
    def one(self) -> Generator[Worker]:
        """Take this before a lock in the database, so nobody holds a lock while waiting for a worker."""
        try:
            worker = self._free.get(timeout=TURN)
        except Empty:
            raise HTTPException(503, BUSY) from None
        try:
            worker.start()
            yield worker
        finally:
            self._free.put(worker)

    def ask(self, work: str, *fields: bytes, about: str = "") -> list[bytes]:
        with self.one() as worker:
            return worker.ask(work, *fields, about=about)

    def close(self) -> None:
        for worker in self._all:
            worker.stop()
