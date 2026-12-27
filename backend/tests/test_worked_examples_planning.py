"""Plays the worked examples of the planning against the pinned RegelHet."""

import pytest
from pytest_bdd import given, parsers, scenarios, then, when
from regelhet_client import AMOUNT, CLAIM, FEATURES, YEARS, Fields, Records, Regelhet, cents, years

scenarios(str(FEATURES / "planning.feature"))


@pytest.fixture
def planning(regelhet: Regelhet) -> Records:
    return Records(regelhet, "planning_budget")


def per_year(text: str) -> list[Fields]:
    return [{"jaar": row["jaar"], "bedrag": row["bedrag"]} for row in years(text)]


@given(
    parsers.re(
        r'de (?P<kind>begrotingsregel|functieregel) "(?P<line>[^"]+)" bij activiteit "(?P<activity>[^"]+)" '
        rf"met (?P<amounts>{YEARS})"
    )
)
def line_recorded(planning: Records, kind: str, line: str, activity: str, amounts: str) -> None:
    fields: Fields = {"activiteit": activity, "functie": kind == "functieregel", "jaren": per_year(amounts)}
    planning.record(line, "1#BEGROTINGSREGEL", fields | {"begrotingsregel": line})


@given(
    parsers.re(
        r'de correctie van regel "(?P<line>[^"]+)" naar functieregel bij activiteit "(?P<activity>[^"]+)" '
        rf"met (?P<amounts>{YEARS})"
    )
)
def line_corrected(planning: Records, line: str, activity: str, amounts: str) -> None:
    planning.change(line, "1#CORRECTIE", {"activiteit": activity, "functie": True, "jaren": per_year(amounts)})


@given(
    parsers.re(
        rf'wijziging "(?P<change>[^"]+)" van regel "(?P<line>[^"]+)" naar (?P<amounts>{YEARS}), '
        r'om reden "(?P<reason>[^"]+)"'
    )
)
def change_recorded(planning: Records, change: str, line: str, amounts: str, reason: str) -> None:
    planning.record(change, "2#WIJZIGING", {"jaren": per_year(amounts), "reden": reason}, line)


@given(
    parsers.re(
        rf'de correctie van wijziging "(?P<change>[^"]+)" naar (?P<amounts>{YEARS}), om reden "(?P<reason>[^"]+)"'
    )
)
def change_corrected(planning: Records, change: str, amounts: str, reason: str) -> None:
    planning.change(change, "2#CORRECTIE", {"jaren": per_year(amounts), "reden": reason})


@given(parsers.re(r'de intrekking van (?:regel|wijziging) "(?P<name>[^"]+)"'))
def withdrawn(planning: Records, name: str) -> None:
    planning.change(name, "3#INTREKKING", {})


@when(parsers.parse("MOZa een planning vastlegt met deze fout: {fault}"))
def record_fault(regelhet: Regelhet, planning: Records, claims: Records, fault: str) -> None:
    amounts: list[Fields] = [{"jaar": 2027, "bedrag": 10000}]
    line: Fields = {"begrotingsregel": "R-0", "activiteit": "A-1", "functie": False, "jaren": amounts}
    correction: Fields = {"activiteit": "A-1", "functie": False, "jaren": amounts}
    change: Fields = {"jaren": amounts, "reden": "RE-1"}
    highest = 10**12

    # R-1 has a change that holds and one that was withdrawn, R-2 was withdrawn after its change,
    # R-3 has nothing else.
    for name in ("R-1", "R-2", "R-3"):
        planning.record(name, "1#BEGROTINGSREGEL", line | {"begrotingsregel": name})
    planning.record("W-1", "2#WIJZIGING", change, "R-1")
    planning.record("W-2", "2#WIJZIGING", change, "R-1")
    planning.record("W-3", "2#WIJZIGING", change, "R-2")
    planning.record("intrekking", "3#INTREKKING", {}, "W-2")
    planning.change("R-2", "3#INTREKKING", {})
    for name in ("claim", "ingetrokken claim"):
        claims.record(name, "1#CLAIM", CLAIM | {"claim": name, "soort": "opdracht"})
    claims.record("intrekking van een claim", "8#INTREKKING", {}, "ingetrokken claim")
    planning.facts |= claims.facts

    type Named = tuple[str, Fields, str | None]

    def line_with(**fields: object) -> Named:
        return "1#BEGROTINGSREGEL", line | fields, None

    def line_for(**year: object) -> Named:
        return line_with(jaren=[amounts[0] | year])

    def corrected(about: str | None = "R-1", **fields: object) -> Named:
        return "1#CORRECTIE", correction | fields, about

    def changed(about: str | None = "R-1", **fields: object) -> Named:
        return "2#WIJZIGING", change | fields, about

    def corrected_change(about: str | None = "W-1", **fields: object) -> Named:
        return "2#CORRECTIE", change | fields, about

    def withdrawal(about: str | None = "W-1", **fields: object) -> Named:
        return "3#INTREKKING", fields, about

    negative = [{"jaar": 2027, "bedrag": -1}]
    faults: dict[str, tuple[Named, Named]] = {
        "een regel zonder bron": (line_with(bron=None), line_with()),
        "een regel met een lege vastlegger": (line_with(vastgelegd_door=""), line_with()),
        "een regel met een lege rol": (line_with(rol=""), line_with()),
        "een regel met een leeg namens wie": (line_with(namens=""), line_with()),
        "een regel met een naam erbij": (line_with(naam="Voorbeeld"), line_with()),
        "een regel met een leeg kenmerk": (line_with(begrotingsregel=""), line_with()),
        "een regel met een kenmerk dat al geldt": (line_with(begrotingsregel="R-3"), line_with()),
        "een regel met het kenmerk van een ingetrokken regel": (line_with(begrotingsregel="R-2"), line_with()),
        "een regel zonder activiteit": (line_with(activiteit=None), line_with()),
        "een regel met een lege activiteit": (line_with(activiteit=""), line_with()),
        "een regel die niet zegt of het een functieregel is": (line_with(functie=None), line_with()),
        "een regel die naar een andere verwijst": (("1#BEGROTINGSREGEL", line, "R-1"), line_with()),
        "een regel zonder jaren": (line_with(jaren=None), line_with()),
        "een regel met een lege tabel": (line_with(jaren=[]), line_with()),
        "een regel met twee keer hetzelfde jaar": (line_with(jaren=amounts * 2), line_with()),
        "een regel met een half jaartal": (line_for(jaar=2027.5), line_for()),
        "een regel voor 1999": (line_for(jaar=1999), line_for(jaar=2000)),
        "een regel voor 2101": (line_for(jaar=2101), line_for(jaar=2100)),
        "een regel zonder jaartal": (line_for(jaar=None), line_for()),
        "een regel zonder bedrag": (line_for(bedrag=None), line_for()),
        "een regel met een negatief bedrag": (line_for(bedrag=-1), line_for(bedrag=0)),
        "een regel boven tien miljard euro": (line_for(bedrag=highest + 1), line_for(bedrag=highest)),
        "een regel met een tweede jaar dat niet klopt": (
            line_with(jaren=[*amounts, {"jaar": 2028, "bedrag": -1}]),
            line_with(jaren=[*amounts, {"jaar": 2028, "bedrag": 0}]),
        ),
        "een correctie van een regel zonder bron": (corrected(bron=""), corrected()),
        "een correctie van een regel zonder verwijzing": (corrected(None), corrected()),
        "een correctie van een regel met een lege activiteit": (corrected(activiteit=""), corrected()),
        "een correctie van een regel met een negatief bedrag": (corrected(jaren=negative), corrected()),
        "een correctie van een ingetrokken regel": (corrected("R-2"), corrected()),
        "een correctie van een regel die naar een wijziging verwijst": (corrected("W-1"), corrected()),
        "een wijziging zonder bron": (changed(bron=""), changed()),
        "een wijziging zonder reden": (changed(reden=None), changed()),
        "een wijziging met een lege reden": (changed(reden=""), changed()),
        "een wijziging zonder verwijzing": (changed(None), changed()),
        "een wijziging die naar een wijziging verwijst": (changed("W-1"), changed()),
        "een wijziging met een negatief bedrag": (changed(jaren=negative), changed()),
        "een wijziging van een ingetrokken regel": (changed("R-2"), changed()),
        "een correctie van een wijziging zonder reden": (corrected_change(reden=None), corrected_change()),
        "een correctie van een wijziging met een lege reden": (corrected_change(reden=""), corrected_change()),
        "een correctie van een wijziging die naar de regel verwijst": (corrected_change("R-1"), corrected_change()),
        "een correctie van een ingetrokken wijziging": (corrected_change("W-2"), corrected_change()),
        "een correctie van een wijziging bij een ingetrokken regel": (corrected_change("W-3"), corrected_change()),
        "een intrekking zonder bron": (withdrawal(bron=""), withdrawal()),
        "een intrekking zonder verwijzing": (withdrawal(None), withdrawal()),
        "een intrekking van een intrekking": (withdrawal("intrekking"), withdrawal()),
        "een intrekking van een claim": (withdrawal("claim"), withdrawal()),
        "een intrekking van een intrekking van een claim": (
            withdrawal("intrekking van een claim"),
            withdrawal(),
        ),
    }
    wrong, right = faults[fault]
    regelhet.correct = planning.in_full(*right)
    regelhet.response = regelhet.try_record(*planning.in_full(*wrong))


@then("zijn er geen begrotingsregels")
def no_lines(regelhet: Regelhet) -> None:
    assert regelhet.answer["regels"] == []


@then(parsers.parse('bestaan de begrotingsregels uit "{names}"'))
def lines_are(regelhet: Regelhet, names: str) -> None:
    assert sorted(row["begrotingsregel"] for row in regelhet.answer["regels"]) == names.split(", ")


@then(
    parsers.re(
        rf'heeft regel "(?P<line>[^"]+)" (?P<submitted>{AMOUNT}) euro ingediend en (?P<current>{AMOUNT}) euro huidig, '
        r'(?:zonder reden|om reden "(?P<reason>[^"]+)")'
    )
)
def line_amounts(regelhet: Regelhet, line: str, submitted: str, current: str, reason: str | None) -> None:
    row = regelhet.row("regels", "begrotingsregel", line)
    assert (row["ingediend"], row["huidig"], row["reden"]) == (cents(submitted), cents(current), reason)


@then(
    parsers.re(
        rf'heeft activiteit "(?P<activity>[^"]+)" (?P<submitted>{AMOUNT}) euro ingediend '
        rf"en (?P<current>{AMOUNT}) euro huidig"
    )
)
def activity_amounts(regelhet: Regelhet, activity: str, submitted: str, current: str) -> None:
    row = regelhet.row("activiteiten", "activiteit", activity)
    assert (row["ingediend"], row["huidig"]) == (cents(submitted), cents(current))


@then(
    parsers.re(
        r'is van (?P<what>regel|activiteit) "(?P<name>[^"]+)" (?P<claimed>[\d.,]+) euro geclaimd '
        r"en (?P<expected>[\d.,]+) euro voorzien"
    )
)
def spent(regelhet: Regelhet, what: str, name: str, claimed: str, expected: str) -> None:
    table, column = {"regel": ("regels", "begrotingsregel"), "activiteit": ("activiteiten", "activiteit")}[what]
    row = regelhet.row(table, column, name)
    assert (row["geclaimd"], row["voorzien"]) == (cents(claimed), cents(expected))


@then(parsers.parse('staat voor "{activities}" samen {amount} euro aan functieregels'))
def function_lines_together(regelhet: Regelhet, activities: str, amount: str) -> None:
    totals: dict[str, int] = {
        ", ".join(sorted(row["activiteiten"])): row["bedrag"] for row in regelhet.answer["functieregels_totaal"]
    }
    assert totals[activities] == cents(amount)


@then("is het totaal van de functieregels afgeschermd")
def function_lines_hidden(regelhet: Regelhet) -> None:
    assert regelhet.answer["functieregels_afgeschermd"] is True
