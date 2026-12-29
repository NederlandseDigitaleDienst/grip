"""just voorbeeld, against the real RegelHet. Everything in it is invented."""

import os
import sys
from collections.abc import Iterator
from datetime import date, datetime
from typing import Any
from unittest.mock import MagicMock

import httpx2
import pytest
import regelhet_client
from fastapi.testclient import TestClient
from regelhet_client import accepted
from scratch_database import scratch_database
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

import example_data
from grip.app import create_app
from grip.db import migrate
from grip.db.models import TypedText
from grip.regelhet import client as regelhet_module
from grip.settings import Settings
from grip_client import Grip, RefusedError

TODAY = date(2027, 3, 1)


def empty_regelhet(url: str) -> None:
    with httpx2.Client(base_url=url, timeout=30) as http:
        regelhet = regelhet_client.RegelHet(http)
        regelhet.administrator = regelhet.sign_in("regelhet-admin", {})
        accepted(regelhet.call("POST", "/api/backoffice/testomgeving/leegmaken", regelhet.administrator))


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    url = os.environ["GRIP_REGELHET_TEST_URL"]
    empty_regelhet(url)
    with pytest.MonkeyPatch.context() as patch, scratch_database() as database_url:
        patch.setattr(regelhet_module, "today", lambda: TODAY)
        app = create_app(Settings(database_url=database_url, example_instance=True, regelhet_url=url))
        with TestClient(app, raise_server_exceptions=False) as client:
            example_data.fill(client, TODAY)
            yield client


@pytest.fixture(scope="module")
def grip(client: TestClient) -> Grip:
    grip = Grip(client)
    grip.sign_in()
    return grip


def recorded(client: TestClient) -> tuple[list[dict[str, Any]], int | None]:
    app: Any = client.app
    with Session(app.state.engine) as database:
        return app.state.regelhet.chronicle(), database.scalar(select(func.count()).select_from(TypedText))


def test_a_second_run_records_nothing(client: TestClient, grip: Grip) -> None:
    before = recorded(client), grip.get("/begrotingen/2027")
    example_data.fill(client, TODAY)
    assert (recorded(client), grip.get("/begrotingen/2027")) == before


def test_someone_of_the_team_also_reads_along_for_another_organisation(grip: Grip) -> None:
    people = {person["naam"]: person["rollen"] for person in grip.get("/personen")}
    held = [(one["rol"], one["budgetinzage"], one["organisatie"]["naam"]) for one in people["Tess Team"]]
    assert held == [
        ("team", "alles", "Programma Voorbeeld"),
        ("meelezer", "zonder_functieregels", "Ministerie van Voorbeelden"),
    ]
    assert grip.get("/rolverschillen") == []


def test_without_a_day_the_data_is_about_this_year(monkeypatch: pytest.MonkeyPatch) -> None:
    grip = MagicMock()
    monkeypatch.setattr(example_data, "Grip", lambda _http: grip)
    example_data.fill(MagicMock())
    bodies = [call.args[1] for call in grip.record.call_args_list]
    years = {row["jaar"] for body in bodies for row in body.get("jaren", [])}
    this_year = datetime.now(example_data.HERE).year
    assert years == {this_year, this_year + 1, this_year + 2}


def test_the_grants_run_over_years_and_one_lapses(grip: Grip) -> None:
    this_year, later = grip.get("/begrotingen/2027"), grip.get("/begrotingen/2029")
    assert this_year["vervalt_na_dit_jaar"] == 150_000_00
    assert (later["budget"], later["indicatief_budget"]) == (0, 1_100_000_00)


def test_the_first_year_has_room_and_a_later_one_a_shortfall_with_its_reason(grip: Grip) -> None:
    this_year, next_year = grip.get("/begrotingen/2027"), grip.get("/begrotingen/2028")
    assert this_year["beschikbaar"] > 0
    assert this_year["tekort"] == 0
    assert next_year["tekort"] > 0
    assert next_year["reden_ontbreekt"] is False
    assert len(next_year["redenen"]) == 1


def test_the_planning_adds_up_and_shows_its_changes(grip: Grip) -> None:
    planning = grip.get("/begrotingen/2027/planning")
    assert planning["verschil_met_budget"] == 0
    changed = [line for line in planning["regels"] if line["reden"] is not None]
    assert len(changed) == 2
    assert all(line["huidig"] != line["ingediend"] for line in changed)
    assert planning["functieregels_afgeschermd"] is False


def test_the_claims_show_every_way_of_counting(grip: Grip) -> None:
    claims = grip.get("/begrotingen/2027/claims")
    assert {claim["grondslag"] for claim in claims} == {
        "schatting",
        "offerte_uitgebracht",
        "offerte_aanvaard",
        "opdrachtbrief",
    }
    # Claimed at another amount than the estimate.
    assert any(claim["geclaimd"] == 215_000_00 for claim in claims)
    # The promise and the letter count once, with the addendum.
    assert any(claim["geclaimd"] == 265_000_00 and claim["dag_van_toezegging"] for claim in claims)
    paid_from = [claim for claim in claims if claim["betaald_uit"] is not None]
    assert [(claim["geclaimd"], claim["voorzien"]) for claim in paid_from] == [(0, 0)]


def test_the_forecast_has_claims_with_and_without_a_period(grip: Grip) -> None:
    forecast = grip.get("/begrotingen/2027/prognose")
    assert len(forecast["claims_met_periode"]) == 3
    assert forecast["claims_zonder_periode"]
    assert forecast["te_veel_ingedeeld"] == 0


def test_it_does_nothing_where_nobody_can_sign_in_without_a_password() -> None:
    with scratch_database() as database_url:
        engine = create_engine(database_url)
        with engine.begin() as connection:
            migrate(connection)
        engine.dispose()
        app = create_app(Settings(database_url=database_url, regelhet_url=os.environ["GRIP_REGELHET_TEST_URL"]))
        with TestClient(app) as client, pytest.raises(RefusedError) as refused:
            example_data.fill(client)
    assert refused.value.status == 404


def test_it_says_when_nothing_answers(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(sys, "argv", ["example_data.py", "http://127.0.0.1:1"])
    assert example_data.main() == 1
    assert "just start" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("missing", "someone"), [("beheerder", "beheerder"), ("team", "teamlid"), ("meelezer", "meelezer")]
)
def test_it_says_which_invented_person_is_not_there(missing: str, someone: str) -> None:
    found = [
        {"id": role, "rollen": [{"rol": role, "organisatie": {"id": role}}]}
        for role in ("beheerder", "team", "meelezer")
        if role != missing
    ]
    transport = httpx2.MockTransport(lambda _request: httpx2.Response(200, json=found))
    with (
        httpx2.Client(transport=transport, base_url="http://grip") as client,
        pytest.raises(RefusedError) as refused,
    ):
        example_data.fill(client)
    assert refused.value.detail == f"Er is geen verzonnen {someone}."


@pytest.mark.parametrize("address", ["http://localhost:abc", "http://[", "localhost:8610"])
def test_it_says_when_the_address_is_no_address(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], address: str
) -> None:
    monkeypatch.setattr(sys, "argv", ["example_data.py", address])
    assert example_data.main() == 1
    assert address in capsys.readouterr().err
