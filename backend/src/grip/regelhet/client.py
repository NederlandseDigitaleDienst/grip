"""The one way in which Grip talks to RegelHet (GDR 0024).

Amounts are whole cents. They go to RegelHet and come back as they are: nothing here adds up, rounds or stores one.
"""

import random
import re
import secrets
import time
import uuid
from collections.abc import Generator, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from http.cookiejar import CookieJar, DefaultCookiePolicy
from threading import BoundedSemaphore, Lock
from typing import Any, NoReturn
from zoneinfo import ZoneInfo

import httpx2

from grip.regelhet.errors import (
    BusyError,
    KeyReusedError,
    OccupiedError,
    RefusedError,
    UnavailableError,
    UnexpectedAnswerError,
)

type Value = str | int | bool | None
type Fields = Mapping[str, Value | Sequence[Mapping[str, Value]]]

OF_THE_INSTANCE = {"claim_op_budget", "mandaatregister", "planning_budget", "roltoekenning"}
# The granter has no instance of its own here, so an administrator records its facts.
OF_THE_GRANTER = {"toekenning_budget"}
RECORDS = "/api/backoffice/vastleggingen"
RECORDS_FOR_THE_GRANTER = "/api/backoffice/beheer/vastleggingen"

# RegelHet writes an unknown value as null too, so a null in any other field is an error.
MAY_BE_EMPTY = {
    "toekenningen.einddatum",
    "claims.opdrachtnemer",
    "claims.budgethouder",
    "claims.begrotingsregel",
    "claims.betaald_uit",
    "claims.dag_van_toezegging",
    "claims.dag_van_vastlegging",
    "planning.regels.reden",
    "mandaten.maximum",
    "mandaten.laatste_dag",
    "functievervullingen.laatste_dag",
    "aanvragen.ten_gunste_van",
    "aanvragen.begrotingsregel",
    "aanvragen.opdrachtnemer",
    "aanvragen.betaald_uit",
    "aanvragen.beslisser",
    "aanvragen.besluit",
    "aanvragen.besluit.reden",
}

# The account for what no person does: asking for the overview, setting the clock and recording the roles of an example.
SERVER = "grip"
# The highest role, because only that one records facts of the granter and sets the clock. Who may do what is up to
# grip.access: RegelHet lets anyone who reaches it be anyone.
ROLE = "regelhet-admin"
READER = "regelhet-burger"

# In seconds. An overview of a large year takes up to ten.
TIMEOUT = httpx2.Timeout(60, connect=5)
# How long a write waits for the ones before it, and between two attempts.
TURN = 30
PAUSES = (0.1, 0.2, 0.4, 0.8, 1.6, 3.2, 3.2)
# RegelHet needs up to more than half of its memory to compute a year, so it gets one such question at a time. This
# is how long one waits for the ones before it, and how many are computing or waiting at once. Each of those holds a
# thread and a database connection of the server, so keep it well below what the pool of the server has.
QUESTION_TURN = 30
QUESTIONS_AT_ONCE = 8

# How RegelHet says that a check of a regulation gave no value, which is how a regulation refuses.
FAILED_CHECK = re.compile(r"output '(\w+)' of \w+ evaluated to null")
# What an answer about a new claim says of the claim itself, by the names that the regulation of claims gives them.
CHECKS_OF_A_CLAIM = ("gegevens_kloppen", "betaling_klopt")


HERE = ZoneInfo("Europe/Amsterdam")


def today() -> date:
    return datetime.now(HERE).date()


class RegelHet:
    """Safe to share between the threads of one server."""

    def __init__(self, url: str, instance: str, granter: str, transport: httpx2.BaseTransport | None = None) -> None:
        """The instance and the granter are the identifiers from the settings, which every fact holds (GDR 0034)."""
        self._instance = instance
        self._granter = granter
        self._http = httpx2.Client(
            base_url=url,
            timeout=TIMEOUT,
            transport=transport,
            # Every request names its own session. A cookie that the client kept could be of someone else.
            cookies=CookieJar(DefaultCookiePolicy(allowed_domains=[])),
            # No proxy from the environment, which would see every amount.
            trust_env=False,
        )
        self._sessions: dict[str, str] = {}
        self._signing_in = Lock()
        self._setting_the_clock = Lock()
        self._recording = Lock()
        self._asking = Lock()
        self._room_to_ask = BoundedSemaphore(QUESTIONS_AT_ONCE)
        self.changed()

    def close(self) -> None:
        self._http.close()

    def changed(self) -> None:
        """Let the open screens read again (GDR 0032). Call this after whatever they show has changed."""
        # Random, so nobody can count what was recorded.
        self.latest_change = secrets.token_urlsafe(8)

    def record(
        self, person: uuid.UUID | None, key: uuid.UUID | str, fact: str, fields: Fields, about: str | None = None
    ) -> str:
        """Record a fact, such as claim_op_budget#1#CLAIM, and return its identifier.

        The fact says that this person recorded it, and without a person that Grip itself did. A fact about a grant
        says that it was on behalf of the granter. Both whatever the fields say. The same key and the same fact again
        give the same identifier and record nothing.

        RegelHet has one set of keys for all facts. A key that someone sent is a UUID, so a key that Grip makes
        itself has to be something else. Otherwise someone can take it first.
        """
        account = SERVER if person is None else str(person)
        regulation = fact.split("#")[0]
        if regulation in OF_THE_INSTANCE:
            cell, path, ours = self._instance, RECORDS, {}
        elif regulation in OF_THE_GRANTER:
            cell, path, ours = self._granter, RECORDS_FOR_THE_GRANTER, {"namens": self._granter}
        else:
            raise RefusedError(f"{fact} is not of a regulation that Grip knows")
        body = {"cel": cell, "feit": fact, "velden": {**fields, **ours, "vastgelegd_door": account}}
        if about is not None:
            body["verwijst_naar"] = about
        # In turns, because RegelHet lets only one of several simultaneous writes through.
        if not self._recording.acquire(timeout=TURN):
            raise BusyError("others kept recording")
        try:
            response = self._send_until_let_through(account, path, body, key)
        except UnavailableError:
            # Perhaps recorded.
            self.changed()
            raise
        finally:
            self._recording.release()
        reason = _reason(response)
        # Without a reason the request itself was wrong, and not the fact.
        if response.status_code in (404, 422) and reason:
            failed = FAILED_CHECK.search(reason)
            raise RefusedError(reason, failed and failed[1])
        self.changed()
        # The fact is recorded by now, so whatever else is in the answer, its identifier comes first.
        answer = _answer(response, fractions=True)
        identifier = answer.get("id")
        if not isinstance(identifier, str):
            raise UnexpectedAnswerError(f"no identifier for {fact}")
        # RegelHet lets a check on an unknown value pass and says so only here.
        if _holds_unknown(answer):
            raise UnexpectedAnswerError(f"{fact} has a check on an unknown value", identifier)
        return identifier

    def used_before(self, person: uuid.UUID, key: uuid.UUID) -> bool:
        """Whether something was recorded with this key, by anyone. This records nothing.

        RegelHet looks at the key first, and refuses this fact of an article that does not exist after that.
        """
        body = {"cel": self._instance, "feit": "claim_op_budget#0#GEEN", "velden": {}}
        response = self._request(str(person), "POST", RECORDS, body, {"idempotency-key": str(key)})
        if response.status_code == 409 and "idempotency key" in _reason(response):
            return True
        if response.status_code == 422 and _reason(response):
            return False
        _answer(response)
        raise UnexpectedAnswerError("RegelHet recorded a fact that does not exist")

    def overview(self, year: int) -> dict[str, Any]:
        """Everything about a budget year, for the server only.

        It holds what some may not read, so give it to nobody without grip.access.overview.readable_overview.
        """
        return self._ask("budget#1", {"begrotingsjaar": year}, "overzicht")

    def preview_claim(self, year: int, kind: str, estimate: int, paid_from: str | None) -> dict[str, Any]:
        """What a new claim would do to the budget, for the server only. This records nothing.

        A claim that the regulation would refuse for what is asked here gives the same error as recording it. Give
        the answer to nobody without grip.access.overview.readable_preview.
        """
        claim: Fields = {"begrotingsjaar": year, "soort": kind, "schatting": estimate, "betaald_uit": paid_from}
        preview = self._ask("budget#13", claim, "voorvertoning")
        for check in CHECKS_OF_A_CLAIM:
            passed = preview.pop(check, None)
            if passed is False:
                raise RefusedError(f"{check} is false", check)
            if passed is not True:
                raise UnexpectedAnswerError(f"no {check} in the answer")
        return preview

    def mandates(self) -> dict[str, Any]:
        """Every mandate and who holds which function, for the server only. It holds the maximum of each mandate."""
        return self._ask("budget#16", {}, "mandaatregister")

    def requests(self) -> list[dict[str, Any]]:
        """Every request that counts or was rejected, of every year, for the server only.

        It holds amounts and who may decide, so give it to nobody without a check on the access.
        """
        requests: list[dict[str, Any]] = self._ask("budget#19", {}, "aanvragen", list)
        for request in requests:
            # RegelHet cannot make one list out of the lists of several people.
            request["bevoegden"] = [
                {"persoon": person["persoon"], "mandaat": mandate}
                for person in request["bevoegden"]
                for mandate in person["mandaten"]
            ]
        return requests

    def _ask(self, article: str, fields: Fields, name: str, shape: type[object] = dict) -> Any:
        self.check_the_names()
        self._set_the_clock()
        question = {"artikel": article, "velden": fields}
        with self._in_turn():
            response = self._request(SERVER, "POST", "/api/formulier/systeem", question)
        filled = _answer(response).get("systeem")
        given = filled.get(name) if isinstance(filled, dict) else None
        if not isinstance(given, shape):
            raise UnexpectedAnswerError(f"no {name} in the answer")
        unknown = sorted(set(unknown_fields(given, name if shape is list else "")))
        if unknown:
            raise UnexpectedAnswerError(f"unknown: {', '.join(unknown)}")
        return given

    def check_the_names(self) -> None:
        """A RegelHet that was started with other names reads other facts, and would answer with a budget of zero."""
        case = _answer(self._request(SERVER, "GET", "/api/casus", None), fractions=True)
        found = [case.get("cel"), *(other.get("cel") for other in case.get("andere_cellen") or [])]
        if found != [self._instance, self._granter]:
            raise UnexpectedAnswerError(f"RegelHet runs for {found}, and Grip for {[self._instance, self._granter]}")

    @contextmanager
    def _in_turn(self) -> Generator[None]:
        """Hold nothing of this client that another question or a write waits for."""
        if not self._room_to_ask.acquire(blocking=False):
            raise OccupiedError("too many wait to ask")
        try:
            if not self._asking.acquire(timeout=QUESTION_TURN):
                raise OccupiedError("waited too long to ask")
            try:
                yield
            finally:
                self._asking.release()
        finally:
            self._room_to_ask.release()

    def chronicle(self) -> list[dict[str, Any]]:
        """Every fact of the instance, in the order of recording, for the server only.

        It holds amounts that some may not read. RegelHet gives nobody the facts of the granter.
        """
        self._set_the_clock()
        answer = _answer(self._request(SERVER, "GET", f"/api/backoffice/cellen/{self._instance}/kroniek", None))
        facts = answer.get("grammen")
        if not isinstance(facts, list):
            raise UnexpectedAnswerError("no facts in the answer")
        return facts

    def _send_until_let_through(self, account: str, path: str, body: object, key: uuid.UUID | str) -> httpx2.Response:
        """Something else than this server can write to RegelHet too. Then RegelHet answers 409."""
        for pause in (*PAUSES, None):
            self._set_the_clock()
            response = self._request(account, "POST", path, body, {"idempotency-key": str(key)})
            if response.status_code != 409:
                return response
            reason = _reason(response)
            if "idempotency key" in reason:
                raise KeyReusedError(reason)
            if pause is not None:
                time.sleep(random.uniform(0, pause))  # noqa: S311
        raise BusyError(reason)

    def _set_the_clock(self) -> None:
        """Set the clock of RegelHet to today, and never back.

        RegelHet refuses a fact that is dated before the last one.
        """
        # The day is read while holding the lock, so around midnight yesterday never comes after today.
        with self._setting_the_clock:
            day = today()
            clock = str(_answer(self._request(SERVER, "GET", "/api/klok", None)).get("datum"))
            try:
                shown = date.fromisoformat(clock)
            except ValueError as error:
                raise UnexpectedAnswerError(f"the clock of RegelHet shows {clock}") from error
            if shown < day:
                _answer(self._request(SERVER, "PUT", "/api/backoffice/klok", {"datum": day.isoformat()}))
            # Around midnight another server can be a moment ahead. Further ahead, a fact would get a wrong day.
            if shown > day + timedelta(days=1):
                raise UnexpectedAnswerError(f"the clock of RegelHet is ahead, on {clock}")

    def _request(
        self, account: str, method: str, path: str, body: object, headers: Mapping[str, str] | None = None
    ) -> httpx2.Response:
        session = self._session(account)
        response = self._send(method, path, body, {**(headers or {}), "cookie": session})
        if response.status_code == 401:
            session = self._session(account, ended=session)
            response = self._send(method, path, body, {**(headers or {}), "cookie": session})
        return response

    def _session(self, account: str, ended: str | None = None) -> str:
        with self._signing_in:
            if self._sessions.get(account) in (None, ended):
                login: dict[str, object] = {"sub": account, "rollen": [ROLE]}
                if account == SERVER:
                    login |= {"rollen": [ROLE, READER], "claims": {"persoon": SERVER}}
                response = self._send("POST", "/auth/testlogin", login, {})
                _answer(response)
                # By hand: the cookie is marked Secure, so no client sends it over http by itself.
                cookie = response.headers.get("set-cookie", "").split(";")[0]
                if not cookie:
                    raise UnexpectedAnswerError("signing in gave no session")
                self._sessions[account] = cookie
            return self._sessions[account]

    def _send(self, method: str, path: str, body: object, headers: Mapping[str, str]) -> httpx2.Response:
        try:
            return self._http.request(method, path, json=body, headers=headers)
        except httpx2.RequestError as error:
            raise UnavailableError(f"{method} {path}: {type(error).__name__}") from error


def unknown_fields(value: object, path: str = "") -> Iterator[str]:
    """The fields of an overview that are empty and may not be."""
    if isinstance(value, dict):
        for name, field in value.items():
            yield from unknown_fields(field, f"{path}.{name}" if path else name)
    elif isinstance(value, list):
        for entry in value:
            yield from unknown_fields(entry, path)
    elif value is None and path not in MAY_BE_EMPTY:
        yield path


def _holds_unknown(value: object) -> bool:
    if isinstance(value, dict):
        return "__unknown" in value or any(_holds_unknown(field) for field in value.values())
    return isinstance(value, list) and any(_holds_unknown(entry) for entry in value)


def _answer(response: httpx2.Response, fractions: bool = False) -> dict[str, Any]:
    if response.status_code >= 500:
        raise UnavailableError(f"{response.status_code}: {_reason(response)}")
    if not response.is_success:
        raise UnexpectedAnswerError(f"{response.status_code}: {_reason(response)}")
    try:
        # A number with a fraction would be an amount that is not in whole cents.
        answer = response.json() if fractions else response.json(parse_float=_refuse, parse_constant=_refuse)
    except ValueError as error:
        raise UnexpectedAnswerError(str(error)) from error
    if not isinstance(answer, dict):
        raise UnexpectedAnswerError("the answer is not an object")
    return answer


def _refuse(number: str) -> NoReturn:
    raise ValueError(f"{number} is not a whole number")


def _reason(response: httpx2.Response) -> str:
    """Why RegelHet refused, or nothing when it did not say so."""
    if response.is_success:
        return ""
    try:
        body = response.json()
    except ValueError:
        return ""
    return str(body.get("fout", "")) if isinstance(body, dict) else ""
