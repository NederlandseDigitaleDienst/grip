"""Plays the worked examples of the payment periods against the pinned RegelHet."""

import re

from pytest_bdd import given, parsers, scenarios, then, when
from regelhet_client import AMOUNT, CLAIM, DAYS, FEATURES, Fields, Records, Regelhet, cents

scenarios(str(FEATURES / "betaalperioden.feature"))

PART = rf"({AMOUNT}) euro van ([\d-]+) tot en met ([\d-]+)"


def parts(text: str) -> list[Fields]:
    return [{"begin": begin, "eind": end, "bedrag": cents(amount)} for amount, begin, end in re.findall(PART, text)]


@given(parsers.re(r'de betaalperioden bij "(?P<claim>[^"]+)": (?P<table>.+)'))
def periods_recorded(claims: Records, claim: str, table: str) -> None:
    claims.record(f"betaalperioden {claim}", "21#BETAALPERIODEN", {"perioden": parts(table)}, claim)


@given(parsers.re(r'de (?P<kind>wijziging|correctie) van de betaalperioden bij "(?P<claim>[^"]+)": (?P<table>.+)'))
def periods_replaced(claims: Records, kind: str, claim: str, table: str) -> None:
    claims.change(f"betaalperioden {claim}", f"21#{kind.upper()}", {"perioden": parts(table)})


@given(parsers.parse('de intrekking van de betaalperioden bij "{claim}"'))
def periods_withdrawn(claims: Records, claim: str) -> None:
    claims.change(f"betaalperioden {claim}", "8#INTREKKING", {})


@when(parsers.parse("MOZa betaalperioden vastlegt met deze fout: {fault}"))
def record_fault(regelhet: Regelhet, claims: Records, fault: str) -> None:
    part: Fields = {"begin": "2027-04-01", "eind": "2027-04-30", "bedrag": 10000}
    highest = 10**12

    # C-1 has periods, C-2 has none, C-3 was withdrawn after it got them, C-4 has periods that were withdrawn.
    for number in range(1, 5):
        claims.record(f"C-{number}", "1#CLAIM", CLAIM | {"claim": f"C-{number}", "soort": "opdracht"})
        if number != 2:
            claims.record(f"perioden C-{number}", "21#BETAALPERIODEN", {"perioden": [part]}, f"C-{number}")
    claims.record("grondslag C-2", "4#GRONDSLAG", {"bedrag": 10000} | DAYS[4], "C-2")
    claims.change("C-3", "8#INTREKKING", {})
    claims.change("perioden C-4", "8#INTREKKING", {})
    # C-5 has periods that replaced others.
    claims.record("C-5", "1#CLAIM", CLAIM | {"claim": "C-5", "soort": "opdracht"})
    claims.record("vervangen perioden", "21#BETAALPERIODEN", {"perioden": [part]}, "C-5")
    claims.change("vervangen perioden", "8#INTREKKING", {})
    claims.record("perioden C-5", "21#BETAALPERIODEN", {"perioden": [part]}, "C-5")

    type Named = tuple[str, Fields, str | None]

    def recorded(about: str | None = "C-2", **fields: object) -> Named:
        return "21#BETAALPERIODEN", {"perioden": [part]} | fields, about

    def recorded_with(**column: object) -> Named:
        return recorded(perioden=[part | column])

    def replaced(kind: str, about: str | None = "perioden C-1", **fields: object) -> Named:
        return f"21#{kind}", {"perioden": [part]} | fields, about

    faults: dict[str, tuple[Named, Named]] = {
        "zonder bron": (recorded(bron=""), recorded()),
        "met een naam in een deel": (recorded_with(naam="Voorbeeld"), recorded()),
        "zonder verwijzing": (recorded(None), recorded()),
        "met een verwijzing naar een grondslag": (recorded("grondslag C-2"), recorded()),
        "bij een ingetrokken claim": (recorded("C-3"), recorded()),
        "bij een claim die ze al heeft": (recorded("C-1"), recorded("C-4")),
        "zonder tabel": (recorded(perioden=None), recorded()),
        "met een lege tabel": (recorded(perioden=[]), recorded()),
        "zonder begindag": (recorded_with(begin=None), recorded()),
        "zonder einddag": (recorded_with(eind=None), recorded()),
        "met een einddag die niet bestaat": (recorded_with(eind="2027-04-31"), recorded()),
        "met een einddag voor de begindag": (recorded_with(eind="2027-03-31"), recorded_with(eind="2027-04-01")),
        "met een begindag voor 2000": (recorded_with(begin="1999-12-31"), recorded_with(begin="2000-01-01")),
        "met een einddag na 2100": (recorded_with(eind="2101-01-01"), recorded_with(eind="2100-12-31")),
        "zonder bedrag": (recorded_with(bedrag=None), recorded()),
        "met een bedrag van nul": (recorded_with(bedrag=0), recorded_with(bedrag=1)),
        "met een halve cent": (recorded_with(bedrag=1.5), recorded()),
        "boven tien miljard euro": (recorded_with(bedrag=highest + 1), recorded_with(bedrag=highest)),
        "met een tweede deel dat niet klopt": (
            recorded(perioden=[part, part | {"bedrag": -1}]),
            recorded(perioden=[part, part]),
        ),
        "een wijziging zonder verwijzing": (replaced("WIJZIGING", None), replaced("WIJZIGING")),
        "een wijziging die naar de claim verwijst": (replaced("WIJZIGING", "C-1"), replaced("WIJZIGING")),
        "een wijziging met een lege tabel": (replaced("WIJZIGING", perioden=[]), replaced("WIJZIGING")),
        "een wijziging bij een ingetrokken claim": (replaced("WIJZIGING", "perioden C-3"), replaced("WIJZIGING")),
        "een correctie met een lege tabel": (replaced("CORRECTIE", perioden=[]), replaced("CORRECTIE")),
        "een correctie van een ingetrokken tabel": (replaced("CORRECTIE", "perioden C-4"), replaced("CORRECTIE")),
        "een correctie van een tabel die is vervangen": (
            replaced("CORRECTIE", "vervangen perioden"),
            replaced("CORRECTIE", "perioden C-5"),
        ),
    }
    wrong, right = faults[fault]
    regelhet.correct = claims.in_full(*right)
    regelhet.response = regelhet.try_record(*claims.in_full(*wrong))


@then(parsers.parse("wordt in het jaar {paid} euro betaald en blijft {left} euro over"))
def paid_in_the_year(regelhet: Regelhet, paid: str, left: str) -> None:
    assert (regelhet.answer["betaald_in_het_jaar"], regelhet.answer["blijft_over"]) == (cents(paid), cents(left))


@then(parsers.parse("wordt in een ander jaar {amount} euro betaald"))
def paid_in_another_year(regelhet: Regelhet, amount: str) -> None:
    assert regelhet.answer["betaald_in_een_ander_jaar"] == cents(amount)


@then(parsers.re(rf"is (?P<rest>{AMOUNT}) euro niet en (?P<excess>{AMOUNT}) euro te veel ingedeeld"))
def not_divided(regelhet: Regelhet, rest: str, excess: str) -> None:
    assert (regelhet.answer["niet_ingedeeld"], regelhet.answer["te_veel_ingedeeld"]) == (cents(rest), cents(excess))


@then("zijn er geen claims zonder periode")
def all_have_a_period(regelhet: Regelhet) -> None:
    assert regelhet.answer["claims_zonder_periode"] == []


@then(parsers.parse('zijn de claims zonder periode "{names}", samen {amount} euro'))
def without_a_period(regelhet: Regelhet, names: str, amount: str) -> None:
    assert sorted(row["claim"] for row in regelhet.answer["claims_zonder_periode"]) == names.split(", ")
    assert regelhet.answer["bedrag_zonder_periode"] == cents(amount)


@then("wordt niets betaald op het budget van een ander jaar")
def nothing_on_another_budget(regelhet: Regelhet) -> None:
    assert regelhet.answer["claims_op_ander_budget"] == []


@then(parsers.parse('wordt {amount} euro betaald op het budget van een ander jaar, uit "{names}"'))
def paid_on_another_budget(regelhet: Regelhet, amount: str, names: str) -> None:
    assert regelhet.answer["bedrag_op_ander_budget"] == cents(amount)
    rows = regelhet.answer["claims_op_ander_budget"]
    assert sorted(row["claim"] for row in rows) == names.split(", ")
    assert all(row["begrotingsjaar"] != regelhet.year for row in rows)


@then(
    parsers.re(
        rf'wordt van "(?P<claim>[^"]+)" (?P<paid>{AMOUNT}) euro in het jaar betaald, '
        rf"(?P<other>{AMOUNT}) euro in een ander jaar en is (?P<rest>{AMOUNT}) euro niet "
        rf"en (?P<excess>{AMOUNT}) euro te veel ingedeeld"
    )
)
def forecast_of_claim(regelhet: Regelhet, claim: str, paid: str, other: str, rest: str, excess: str) -> None:
    row = regelhet.row("claims_met_periode", "claim", claim)
    columns = ("in_het_jaar", "in_een_ander_jaar", "niet_ingedeeld", "te_veel_ingedeeld")
    assert [row[name] for name in columns] == [cents(amount) for amount in (paid, other, rest, excess)]
