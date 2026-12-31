"""A text that several people type in at the same time, as Yjs keeps it (GDR 0035).

An update is checked here byte by byte before pycrdt reads it. One of five bytes makes pycrdt take 8 GB of memory. An
update can also carry things that are not text.

This file is also a program of its own, which does the work with pycrdt for the server. See workers.py.
"""

import resource
import signal
import sys
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from typing import IO

from pycrdt import Doc, Text, get_update, write_var_uint

NAME = "toelichting"
# In characters, which is about 25 pages.
LONGEST_TEXT = 50_000
# In bytes. A document also holds where something was removed, so it grows with every change.
LARGEST_DOCUMENT = 1024 * 1024
# In how many pieces a document is, or the changes in one update. Each change in the middle of the text adds a few.
MOST_PARTS = 25_000
# In seconds of the processor. How long pycrdt takes to open a document, or to add an update. Yjs in a browser takes
# up to five times as long, and nothing else on that page works meanwhile. 25,000 parts of real typing take 0.05.
LONGEST_WORK = 0.25
# For one question to a worker, which ends when it takes more: seconds of the processor, seconds and bytes.
MOST_WORK = 1.5
DEADLINE = 2.0
MEMORY = 160 * 1024 * 1024
# How much one browser tab types in one document, also when it is removed again. Every tab starts at zero.
MOST_OF_ONE_TAB = 10_000_000
# Yjs numbers a tab with a whole number that JavaScript can hold.
HIGHEST_NUMBER = 2**53 - 1

# The only parts that plain text consists of, by their number in the format of Yjs.
FORGOTTEN, REMOVED, STRING = 0, 1, 4
HAS_LEFT, HAS_RIGHT, HAS_KEY, KIND = 0x80, 0x40, 0x20, 0x1F


class MalformedError(Exception):
    """These bytes are not what Yjs sends for a plain text."""


class IncompleteError(Exception):
    """This update builds on something that is not in the document yet."""


class TooLargeError(Exception):
    """With this update the text or its document would be larger than Grip keeps."""


class Reader:
    """Reads what lib0, the library under Yjs, writes, and never past the end."""

    def __init__(self, data: bytes) -> None:
        self.data, self.place = data, 0

    def byte(self) -> int:
        if self.place >= len(self.data):
            raise MalformedError
        self.place += 1
        return self.data[self.place - 1]

    def number(self, highest: int = HIGHEST_NUMBER) -> int:
        found = 0
        # Eight bytes of seven bits hold the highest number.
        for shift in range(0, 56, 7):
            byte = self.byte()
            found |= (byte & 0x7F) << shift
            if byte < 0x80:
                break
        else:
            raise MalformedError
        if found > highest:
            raise MalformedError
        return found

    def count(self) -> int:
        """How many follow. Each takes at least one byte."""
        return self.number(len(self.data) - self.place)

    def content(self) -> bytes:
        length = self.count()
        self.place += length
        if self.place > len(self.data):
            raise MalformedError
        return self.data[self.place - length : self.place]

    def string(self) -> str:
        try:
            return self.content().decode()
        except UnicodeDecodeError:
            raise MalformedError from None

    def end(self) -> None:
        if self.place != len(self.data):
            raise MalformedError


def read_vector(data: bytes) -> dict[int, int]:
    """What someone says to have: up to where, for each tab."""
    reader = Reader(data)
    vector = {reader.number(): reader.number(MOST_OF_ONE_TAB) for _ in range(reader.count())}
    reader.end()
    return vector


type Place = tuple[int, int]


@dataclass
class Part:
    """Something that one tab typed or removed in one go, and the letters next to it at that moment."""

    info: int
    left: Place | None
    right: Place | None
    length: int
    letters: bytes = b""

    def follows(self, previous: Part, end: Place) -> bool:
        """Whether Yjs makes one part of these two. It does so itself, for what someone types or removes in a row."""
        if self.info == FORGOTTEN or previous.info == FORGOTTEN:
            return self.info == previous.info
        same_kind = self.info & KIND == previous.info & KIND
        return same_kind and self.left == (end[0], end[1] - 1) and self.right == previous.right

    def written(self, letters: bytes) -> bytes:
        if self.info == FORGOTTEN:
            return bytes([self.info]) + write_var_uint(self.length)
        places = [write_var_uint(number) for place in (self.left, self.right) if place for number in place]
        where = b"".join(places) or b"\x01" + _string(NAME.encode())
        return bytes([self.info]) + where + (_string(letters) if letters else write_var_uint(self.length))


def _string(letters: bytes) -> bytes:
    return write_var_uint(len(letters)) + letters


@dataclass(frozen=True)
class Update:
    # Where it begins for each tab, and up to where it removes.
    starts: dict[int, int]
    removes: dict[int, int]
    # The same update in as few parts as it takes. pycrdt joins them one by one, and keeps every copy until the last.
    content: bytes


def read_update(update: bytes) -> Update:
    """Refuse anything but typing in the one text, and removing from it."""
    reader = Reader(update)
    starts: dict[int, int] = {}
    typed, count, letters = [], 0, 0
    for _ in range(reader.count()):
        parts = reader.count()
        tab, clock = reader.number(), reader.number(MOST_OF_ONE_TAB)
        if tab in starts:
            raise MalformedError
        starts[tab] = clock
        joined: list[tuple[Part, list[bytes]]] = []
        for _ in range(parts):
            part = _read_part(reader)
            if joined and part.follows(joined[-1][0], (tab, clock)):
                joined[-1][0].length += part.length
                joined[-1][1].append(part.letters)
            else:
                joined.append((part, [part.letters]))
            clock += part.length
        if clock > MOST_OF_ONE_TAB:
            raise MalformedError
        contents = [(part, b"".join(pieces)) for part, pieces in joined]
        count += len(joined)
        letters += sum(len(content.decode()) for _, content in contents)
        numbers = b"".join(write_var_uint(number) for number in (len(joined), tab, starts[tab]))
        typed.append(numbers + b"".join(part.written(content) for part, content in contents))
    removed: defaultdict[int, list[Place]] = defaultdict(list)
    for _ in range(reader.count()):
        tab = reader.number()
        for _ in range(reader.count()):
            start, length = reader.number(MOST_OF_ONE_TAB), reader.number(MOST_OF_ONE_TAB)
            if start + length > MOST_OF_ONE_TAB:
                raise MalformedError
            removed[tab].append((start, start + length))
    reader.end()
    gaps = {tab: _in_order(places) for tab, places in removed.items()}
    # Whoever sends more letters than this has a text that is too long already.
    if letters > LONGEST_TEXT or max(count, sum(map(len, gaps.values()))) > MOST_PARTS:
        raise TooLargeError
    content = write_var_uint(len(typed)) + b"".join(typed) + write_var_uint(len(gaps))
    for tab, places in gaps.items():
        numbers = (tab, len(places), *(number for start, end in places for number in (start, end - start)))
        content += b"".join(write_var_uint(number) for number in numbers)
    return Update(starts, {tab: places[-1][1] for tab, places in gaps.items()}, content)


def _in_order(places: list[Place]) -> list[Place]:
    """From front to back and without overlap, as Yjs sends them. Another order takes pycrdt minutes."""
    joined: list[Place] = []
    for start, end in sorted(places):
        if joined and start <= joined[-1][1]:
            joined[-1] = (joined[-1][0], max(end, joined[-1][1]))
        else:
            joined.append((start, end))
    return joined


def _read_part(reader: Reader) -> Part:
    info = reader.byte()
    left = right = None
    letters = b""
    if info != FORGOTTEN:
        if info & HAS_LEFT:
            left = (reader.number(), reader.number(MOST_OF_ONE_TAB))
        if info & HAS_RIGHT:
            right = (reader.number(), reader.number(MOST_OF_ONE_TAB))
        # Without a neighbour a part says which text it is in.
        if not left and not right and (reader.number() != 1 or reader.string() != NAME):
            raise MalformedError
    if info == FORGOTTEN or info & (HAS_KEY | KIND) == REMOVED:
        length = reader.number(MOST_OF_ONE_TAB)
    elif info & (HAS_KEY | KIND) == STRING:
        text = reader.string()
        letters = text.encode()
        # Yjs counts the way JavaScript does, where an emoji takes two.
        length = len(text.encode("utf-16-le")) // 2
    else:
        raise MalformedError
    if length == 0:
        raise MalformedError
    return Part(info, left, right, length, letters)


def _opened(state: bytes) -> Doc[Text]:
    document: Doc[Text] = Doc()
    document.apply_update(state)
    return document


def _add(document: Doc[Text], update: bytes) -> None:
    start = time.process_time()
    document.apply_update(update)
    if time.process_time() - start > LONGEST_WORK:
        raise TooLargeError


def _text(document: Doc[Text]) -> str:
    return str(document.get(NAME, type=Text))


def new_document() -> bytes:
    return Doc[Text]().get_update()


def text_of(state: bytes) -> str:
    return _text(_opened(state))


def vector_of(state: bytes) -> bytes:
    return _opened(state).get_state()


def missing(state: bytes, vector: bytes) -> bytes:
    """What is in this document and not in the one that this vector is of."""
    read_vector(vector)
    return _opened(state).get_update(vector)


def merged(state: bytes, update: bytes) -> tuple[bytes, bytes]:
    """The document with an update of anyone in it, and that update for the others.

    The order in which updates come makes no difference.
    """
    said = read_update(update)
    document = _opened(state)
    known = read_vector(document.get_state())
    # pycrdt keeps what comes too early apart, and leaves it out of the document that it gives.
    if any(start > known.get(tab, 0) for tab, start in said.starts.items()):
        raise IncompleteError
    try:
        _add(document, said.content)
        reached = read_vector(document.get_state())
        # The same for removing something that is not there yet.
        if any(end > reached.get(tab, 0) for tab, end in said.removes.items()):
            raise IncompleteError
        if read_update(get_update(said.content, document.get_state())).starts:
            raise IncompleteError
        after = read_update(document.get_update()).content
        # So whatever is stored can be opened again, here and in a browser.
        again: Doc[Text] = Doc()
        _add(again, after)
    # A panic of Rust, which is not an Exception.
    except BaseException as error:
        if type(error).__name__ != "PanicException":
            raise
        raise MalformedError from None
    text = _text(document)
    # Half an emoji and two letters in one place make a document that reads differently the next time.
    if (_text(again), read_vector(again.get_state())) != (text, reached):
        raise MalformedError
    if len(text) > LONGEST_TEXT or len(after) > LARGEST_DOCUMENT:
        raise TooLargeError
    return after, said.content


# What the server asks a worker, by name.
WORK: dict[str, Callable[..., tuple[bytes, ...]]] = {
    "merge": merged,
    "text": lambda state: (text_of(state).encode(),),
    "vector": lambda state: (vector_of(state),),
    "missing": lambda state, vector: (missing(state, vector),),
    "newer": lambda state, known: (missing(state, vector_of(known)),),
}


def write_fields(stream: IO[bytes], *fields: bytes) -> None:
    stream.write(b"".join(len(field).to_bytes(4) + field for field in (b"%d" % len(fields), *fields)))
    stream.flush()


def read_fields(stream: IO[bytes]) -> list[bytes]:
    """What the other side wrote, or nothing when it is gone, also halfway."""

    def exactly(length: int) -> bytes:
        found = stream.read(length)
        if len(found) < length:
            raise EOFError
        return found

    def field() -> bytes:
        return exactly(int.from_bytes(exactly(4)))

    try:
        return [field() for _ in range(int(field()))]
    except EOFError:
        return []


def _work() -> None:
    """Answer the server until it is gone."""
    # Ctrl+C reaches this process too, and then the server still ends in its own way.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    # macOS does not keep to a limit on memory. There the deadline counts, and what it took is looked at afterwards.
    if sys.platform == "linux":
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    write_fields(sys.stdout.buffer, b"ready")
    while question := read_fields(sys.stdin.buffer):
        # The system itself ends the process then. Python could not, because pycrdt lets nothing else run.
        signal.setitimer(signal.ITIMER_PROF, MOST_WORK)
        signal.setitimer(signal.ITIMER_REAL, DEADLINE)
        try:
            answer = (b"", *WORK[question[0].decode()](*question[1:]))
        except (IncompleteError, MalformedError, TooLargeError) as error:
            answer = (type(error).__name__.encode(),)
        signal.setitimer(signal.ITIMER_PROF, 0)
        signal.setitimer(signal.ITIMER_REAL, 0)
        write_fields(sys.stdout.buffer, *answer)
        # What was freed stays with the process, so a new one takes the next question. This is the most it ever had, in
        # bytes. Linux keeps to the limit itself, and can count what the server had when it started this process.
        if sys.platform == "darwin" and resource.getrusage(resource.RUSAGE_SELF).ru_maxrss > MEMORY:
            break


if __name__ == "__main__":
    _work()
