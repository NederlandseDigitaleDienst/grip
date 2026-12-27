"""Plays the worked examples of the grants against the pinned RegelHet."""

from pytest_bdd import given, parsers, scenarios, then, when
from regelhet_client import (
    FEATURES,
    GRANT,
    GRANT_ARTICLES,
    ORIGIN,
    YEARS,
    Fact,
    Fields,
    Regelhet,
    accepted,
    without,
    years,
)

scenarios(str(FEATURES / "budget.feature"))

CHANGE: Fields = ORIGIN | {"basis": "brief"}
YEAR: Fields = {"jaar": 2027, "bedrag": 100, "indicatief": False}


def in_full(fact: Fact) -> Fact:
    name, fields, about = fact
    return f"toekenning_budget#{name}", fields, about


@given(
    parsers.re(
        r'de (?P<kind>wijziging|correctie) van "(?P<grant>[^"]+)"(?: tot en met (?P<end>[\d-]+))?'
        rf' naar (?P<amounts>{YEARS})(?: op basis van "(?P<basis>[^"]+)")?'
        r"(?: gedateerd (?P<day>[\d-]+))?"
    )
)
def grant_changed(
    regelhet: Regelhet, kind: str, grant: str, end: str | None, amounts: str, basis: str | None, day: str | None
) -> None:
    changed = regelhet.grants[grant]
    fields: Fields = CHANGE | {"jaren": years(amounts)}
    dated = f"dag_van_{kind}"
    fields |= {name: value for name, value in [("einddatum", end), ("basis", basis), (dated, day)] if value}
    changed.last_change = regelhet.record(f"toekenning_budget#{changed.article}#{kind.upper()}", fields, changed.fact)


@given(parsers.parse('de intrekking van de toekenning "{grant}"'))
def grant_withdrawn(regelhet: Regelhet, grant: str) -> None:
    regelhet.record("toekenning_budget#4#INTREKKING", ORIGIN, regelhet.grants[grant].fact)


@given(parsers.parse('de intrekking van de laatste wijziging van "{grant}"'))
def change_withdrawn(regelhet: Regelhet, grant: str) -> None:
    regelhet.record("toekenning_budget#4#INTREKKING", ORIGIN, regelhet.grants[grant].last_change)


@when("BZK het laatste verzoek nog eens stuurt")
def send_again(regelhet: Regelhet) -> None:
    regelhet.response = regelhet.send_last()


@when(parsers.parse('BZK de {kind} toekenning "{grant}" nog eens vastlegt'))
def record_again(regelhet: Regelhet, kind: str, grant: str) -> None:
    fields = GRANT | {"toekenning": grant, "jaren": [YEAR]}
    if kind == "incidentele":
        fields["einddatum"] = "2027-12-31"
    regelhet.response = regelhet.try_record(f"toekenning_budget#{GRANT_ARTICLES[kind]}#TOEKENNING", fields)


@when(parsers.parse("BZK een feit vastlegt met deze fout: {fault}"))
def record_fault(regelhet: Regelhet, fault: str) -> None:
    grant: Fields = GRANT | {"jaren": [YEAR]}
    incidental = grant | {"einddatum": "2027-12-31"}
    change: Fields = CHANGE | {"jaren": [YEAR]}
    other = regelhet.record("toekenning_budget#1#TOEKENNING", grant | {"toekenning": "TK-0"})
    withdrawn = regelhet.record("toekenning_budget#1#TOEKENNING", grant | {"toekenning": "TK-9"})
    withdrawal = regelhet.record("toekenning_budget#4#INTREKKING", ORIGIN, withdrawn)

    def grant_with(**fields: object) -> Fact:
        return "1#TOEKENNING", grant | fields, None

    def row_with(**cells: object) -> Fact:
        return grant_with(jaren=[YEAR | cells])

    right_grant = ("1#TOEKENNING", grant, None)
    right_change = ("1#WIJZIGING", change, other)
    right_correction = ("1#CORRECTIE", change, other)
    right_withdrawal = ("4#INTREKKING", ORIGIN, other)
    faults: dict[str, tuple[Fact, Fact]] = {
        "geen einddatum bij incidenteel": (("2#TOEKENNING", grant, None), ("2#TOEKENNING", incidental, None)),
        "een einddatum bij structureel": (("1#TOEKENNING", incidental, None), right_grant),
        "geen bron": (("1#TOEKENNING", without(grant, "bron"), None), right_grant),
        "een lege bron": (grant_with(bron=""), right_grant),
        "een lege vastlegger": (grant_with(vastgelegd_door=""), right_grant),
        "een lege rol": (grant_with(rol=""), right_grant),
        "een leeg namens wie": (grant_with(namens=""), right_grant),
        "een leeg kenmerk": (grant_with(toekenning=""), right_grant),
        "een lege ontvanger": (grant_with(ontvanger=""), right_grant),
        "een lege basis": (grant_with(basis=""), right_grant),
        "een naam erbij": (grant_with(naam="Voorbeeld"), right_grant),
        "een dag in de toekomst": (grant_with(dag_van_toekenning="2026-12-02"), right_grant),
        "een halve cent": (row_with(bedrag=0.5), right_grant),
        "een bedrag als tekst": (row_with(bedrag="100"), right_grant),
        "een negatief bedrag": (row_with(bedrag=-1), right_grant),
        "een bedrag boven tien miljard euro": (row_with(bedrag=10**12 + 1), row_with(bedrag=10**12)),
        "een leeg bedrag": (row_with(bedrag=None), right_grant),
        "niet gezegd of het bedrag indicatief is": (grant_with(jaren=[without(YEAR, "indicatief")]), right_grant),
        "geen jaar bij het bedrag": (grant_with(jaren=[without(YEAR, "jaar")]), right_grant),
        "geen enkel jaar": (grant_with(jaren=[]), right_grant),
        "een half jaartal": (row_with(jaar=2027.5), right_grant),
        "een jaartal voor 2000": (row_with(jaar=1999), row_with(jaar=2000)),
        "een jaartal na 2100": (row_with(jaar=2101), row_with(jaar=2100)),
        "twee bedragen voor één jaar": (grant_with(jaren=[YEAR, YEAR | {"indicatief": True}]), right_grant),
        "een toekenning die naar een andere verwijst": (("1#TOEKENNING", grant, other), right_grant),
        "een wijziging zonder verwijzing": (("1#WIJZIGING", change, None), right_change),
        "een wijziging zonder basis": (("1#WIJZIGING", change | {"basis": ""}, other), right_change),
        "een wijziging met een negatief bedrag": (
            ("1#WIJZIGING", change | {"jaren": [YEAR | {"bedrag": -1}]}, other),
            right_change,
        ),
        "een correctie met twee bedragen voor één jaar": (
            ("1#CORRECTIE", change | {"jaren": [YEAR, YEAR]}, other),
            right_correction,
        ),
        "een wijziging van structureel naar incidenteel": (
            ("2#WIJZIGING", change | {"einddatum": "2027-12-31"}, other),
            right_change,
        ),
        "een intrekking zonder verwijzing": (("4#INTREKKING", ORIGIN, None), right_withdrawal),
        "een intrekking zonder bron": (("4#INTREKKING", ORIGIN | {"bron": ""}, other), right_withdrawal),
        "een intrekking van een intrekking": (("4#INTREKKING", ORIGIN, withdrawal), right_withdrawal),
    }
    wrong, right = faults[fault]
    regelhet.correct = in_full(right)
    regelhet.response = regelhet.try_record(*in_full(wrong))


@then(parsers.parse('bestaat de tabel uit "{grants}"'))
def table_holds(regelhet: Regelhet, grants: str) -> None:
    assert sorted(row["toekenning"] for row in regelhet.answer["toekenningen"]) == grants.split(", ")


@then("is de tabel leeg")
def table_is_empty(regelhet: Regelhet) -> None:
    assert regelhet.answer["toekenningen"] == []


@then(parsers.parse('telt "{grant}" niet mee'))
def does_not_count(regelhet: Regelhet, grant: str) -> None:
    assert regelhet.row("toekenningen", "toekenning", grant)["telt_mee"] is False


@then(parsers.re(r'vervalt "(?P<grant>[^"]+)" (?P<stays>niet )?na dit jaar'))
def lapses(regelhet: Regelhet, grant: str, stays: str | None) -> None:
    assert regelhet.row("toekenningen", "toekenning", grant)["vervalt_na_dit_jaar"] is (stays is None)


@then(parsers.parse('heeft "{grant}" als basis "{basis}"'))
def has_basis(regelhet: Regelhet, grant: str, basis: str) -> None:
    assert regelhet.row("toekenningen", "toekenning", grant)["basis"] == basis


@then("is het antwoord hetzelfde feit")
def same_fact(regelhet: Regelhet) -> None:
    assert regelhet.recorded is not None and regelhet.response is not None
    assert accepted(regelhet.response).json() == regelhet.recorded.json()


@then("heeft MOZa niets vastgelegd")
def nothing_recorded(regelhet: Regelhet) -> None:
    response = accepted(regelhet.call("GET", "/api/backoffice/cellen/moza/kroniek", regelhet.administrator))
    assert response.json()["kop"] == 0
