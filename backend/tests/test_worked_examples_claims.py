"""Plays the worked examples of the claims against the pinned RegelHet."""

from pytest_bdd import given, parsers, scenarios, then, when
from regelhet_client import (
    AMOUNT,
    BASES,
    BASIS,
    CLAIM,
    DAYS,
    FEATURES,
    Fields,
    Records,
    Regelhet,
    accepted,
    cents,
    without,
)

scenarios(str(FEATURES / "claims.feature"))

# What RegelHet calls them.
COUNTING_BASES = {"toezegging": 2, "offerte_uitgebracht": 3, "offerte_aanvaard": 4, "opdrachtbrief": 5}

# A change and a correction name everything again, so these differ from what they replace.
OTHER_PARTIES: Fields = {"aanvrager": "persoon-3", "opdrachtnemer": "partij-2", "budgethouder": "persoon-4"}
OTHER_DAYS: dict[int, Fields] = {
    2: {"dag_van_toezegging": "2027-02-02", "dag_van_vastlegging": "2027-02-16"},
    3: {},
    4: {"dag_van_vastlegging": "2027-02-16"},
    5: {"dag_van_vastlegging": "2027-02-16"},
}


@given(
    parsers.re(
        rf'de (?P<kind>wijziging|correctie) van de claim "(?P<claim>[^"]+)" naar (?P<amount>{AMOUNT}) euro '
        r"voor (?P<year>\d+)"
    )
)
def claim_changed(claims: Records, kind: str, claim: str, amount: str, year: str) -> None:
    fields = CLAIM | OTHER_PARTIES | {"begrotingsjaar": int(year), "schatting": cents(amount)}
    claims.change(claim, f"1#{kind.upper()}", fields)


@given(
    parsers.re(
        rf"de (?P<kind>wijziging|correctie) van de (?P<changed>gewijzigde )?(?P<basis>{BASIS}) "
        rf'bij "(?P<claim>[^"]+)" naar (?P<amount>{AMOUNT}) euro'
    )
)
def basis_changed(claims: Records, kind: str, changed: str | None, basis: str, claim: str, amount: str) -> None:
    article = BASES[basis]
    name = f"laatste vastlegging {basis} {claim}" if changed else f"{basis} {claim}"
    claims.change(name, f"{article}#{kind.upper()}", {"bedrag": cents(amount)} | OTHER_DAYS[article])


@given(
    parsers.re(
        rf'het addendum "(?P<addendum>[^"]+)" bij de (?P<changed>herstelde )?(?P<basis>{BASIS}) van "(?P<claim>[^"]+)" '
        rf"van (?P<amount>{AMOUNT}) euro(?:, vastgelegd op (?P<day>[\d-]+))?"
    )
)
def addendum_recorded(
    claims: Records, addendum: str, changed: str | None, basis: str, claim: str, amount: str, day: str | None
) -> None:
    fields: Fields = {"addendum": addendum, "verschil": cents(amount), "dag_van_vastlegging": day or "2027-02-20"}
    about = f"laatste vastlegging {basis} {claim}" if changed else f"{basis} {claim}"
    claims.record(f"addendum {addendum}", "6#ADDENDUM", fields, about)


@given(
    parsers.re(
        rf'de correctie van het addendum "(?P<addendum>[^"]+)" naar (?P<amount>{AMOUNT}) euro, '
        r"vastgelegd op (?P<day>[\d-]+)"
    )
)
def addendum_corrected(claims: Records, addendum: str, amount: str, day: str) -> None:
    fields: Fields = {"verschil": cents(amount), "dag_van_vastlegging": day}
    claims.change(f"addendum {addendum}", "6#CORRECTIE", fields)


@given(parsers.parse('de reden "{reason}" van het tekort van {year:d} bij "{claim}"'))
def reason_recorded(claims: Records, reason: str, year: int, claim: str) -> None:
    claims.record(f"reden {claim}", "7#REDEN_TEKORT", {"reden": reason, "begrotingsjaar": year}, claim)


@given(parsers.parse('de correctie van de reden bij "{claim}" naar "{reason}"'))
def reason_corrected(claims: Records, claim: str, reason: str) -> None:
    claims.change(f"reden {claim}", "7#CORRECTIE", {"reden": reason})


@given(parsers.parse('de intrekking van de claim "{claim}"'))
def claim_withdrawn(claims: Records, claim: str) -> None:
    claims.change(claim, "8#INTREKKING", {})


@given(parsers.re(rf'de intrekking van de (?P<name>{BASIS}|reden) bij "(?P<claim>[^"]+)"'))
def part_withdrawn(claims: Records, name: str, claim: str) -> None:
    claims.change(f"{name} {claim}", "8#INTREKKING", {})


@given(parsers.parse('de intrekking van het addendum "{addendum}"'))
def addendum_withdrawn(claims: Records, addendum: str) -> None:
    claims.change(f"addendum {addendum}", "8#INTREKKING", {})


@given("hetzelfde verzoek nog eens")
def sent_again(regelhet: Regelhet) -> None:
    accepted(regelhet.send_last())


@when(parsers.parse("MOZa een feit vastlegt met deze fout: {fault}"))
def record_fault(regelhet: Regelhet, claims: Records, fault: str) -> None:
    claim = CLAIM | {"claim": "C-0", "soort": "opdracht"}
    expense = claim | {"soort": "uitgave"}
    amount: Fields = {"bedrag": 10000}
    promise, quote = amount | DAYS[2], amount
    letter = amount | DAYS[5]
    addendum: Fields = {"addendum": "A-0", "verschil": 100, "dag_van_vastlegging": "2027-02-20"}
    corrected_addendum = without(addendum, "addendum")
    reason: Fields = {"reden": "R-0", "begrotingsjaar": 2027}
    highest = 10**12

    # C-1 has every basis, C-2 a promise, C-3 an accepted quote, C-4 nothing, C-5 every basis for the second time.
    for number in range(1, 6):
        claims.record(f"C-{number}", "1#CLAIM", claim | {"claim": f"C-{number}"})
    claims.record("C-6", "1#CLAIM", expense | {"claim": "C-6"})
    claims.record("C-7", "1#CLAIM", claim | {"claim": "C-7", "begrotingsjaar": 2028})
    claims.record("C-8", "1#CLAIM", claim | {"claim": "C-8"})
    # The first ones of all, so that a number that starts at the number of a claim is noticed.
    for name, article in BASES.items():
        claims.record(f"vervangen {name}", f"{article}#GRONDSLAG", amount | DAYS[article], "C-5")
        claims.change(f"vervangen {name}", "8#INTREKKING", {})
        claims.record(f"{name} C-5", f"{article}#GRONDSLAG", amount | DAYS[article], "C-5")
    claims.record("opdrachtbrief C-8", "5#GRONDSLAG", letter, "C-8")
    claims.change("C-8", "8#INTREKKING", {})
    for name, article in BASES.items():
        claims.record(f"{name} C-1", f"{article}#GRONDSLAG", amount | DAYS[article], "C-1")
    claims.record("toezegging C-2", "2#GRONDSLAG", promise, "C-2")
    claims.record("aanvaarde offerte C-3", "4#GRONDSLAG", letter, "C-3")
    claims.record("addendum A-1", "6#ADDENDUM", addendum | {"addendum": "A-1"}, "opdrachtbrief C-1")
    claims.record("addendum A-2", "6#ADDENDUM", addendum | {"addendum": "A-2"}, "opdrachtbrief C-1")
    claims.record("ingetrokken brief", "5#GRONDSLAG", letter, "C-4")
    claims.record("intrekking", "8#INTREKKING", {}, "ingetrokken brief")
    claims.change("addendum A-2", "8#INTREKKING", {})

    planning = Records(regelhet, "planning_budget")
    line: Fields = {"activiteit": "A-1", "functie": False, "jaren": [{"jaar": 2027, "bedrag": 10000}]}
    for name in ("regel", "ingetrokken regel"):
        planning.record(name, "1#BEGROTINGSREGEL", line | {"begrotingsregel": name})
    planning.record("intrekking van een regel", "3#INTREKKING", {}, "ingetrokken regel")
    claims.facts |= planning.facts

    type Named = tuple[str, Fields, str | None]

    def claim_with(**fields: object) -> Named:
        return "1#CLAIM", claim | fields, None

    def expense_from(paid_from: str) -> Named:
        return "1#CLAIM", expense | {"betaald_uit": paid_from}, None

    def changed_claim(**fields: object) -> Named:
        return "1#WIJZIGING", CLAIM | fields, "C-1"

    def promised(**fields: object) -> Named:
        return "2#GRONDSLAG", promise | fields, "C-4"

    def lettered(**fields: object) -> Named:
        return "5#GRONDSLAG", letter | fields, "C-4"

    def added(**fields: object) -> Named:
        return "6#ADDENDUM", addendum | fields, "opdrachtbrief C-1"

    def corrected(name: str, **fields: object) -> Named:
        article = BASES[name]
        return f"{article}#CORRECTIE", amount | DAYS[article] | fields, f"{name} C-1"

    right_change = changed_claim()
    right_changed_promise = ("2#WIJZIGING", promise, "toezegging C-1")
    right_added_correction = ("6#CORRECTIE", corrected_addendum, "addendum A-1")
    right_reason = ("7#REDEN_TEKORT", reason, "C-1")
    right_withdrawal = ("8#INTREKKING", dict[str, object](), "C-1")
    tomorrow, long_ago = "2027-03-02", "1999-12-31"

    faults: dict[str, tuple[Named, Named]] = {
        "een claim zonder bron": (claim_with(bron=None), claim_with()),
        "een claim met een lege vastlegger": (claim_with(vastgelegd_door=""), claim_with()),
        "een claim met een lege rol": (claim_with(rol=""), claim_with()),
        "een claim met een leeg namens wie": (claim_with(namens=""), claim_with()),
        "een claim met een naam erbij": (claim_with(naam="Voorbeeld"), claim_with()),
        "een claim met een leeg kenmerk": (claim_with(claim=""), claim_with()),
        "een claim met een kenmerk dat al geldt": (claim_with(claim="C-3"), claim_with()),
        "een claim met het kenmerk van een ingetrokken claim": (claim_with(claim="C-8"), claim_with()),
        "een claim van een onbekende soort": (claim_with(soort="lening"), claim_with()),
        "een claim die naar een andere verwijst": (("1#CLAIM", claim, "C-1"), claim_with()),
        "een claim zonder schatting": (claim_with(schatting=None), claim_with()),
        "een claim met een negatieve schatting": (claim_with(schatting=-1), claim_with(schatting=0)),
        "een claim boven tien miljard euro": (claim_with(schatting=highest + 1), claim_with(schatting=highest)),
        "een claim met een halve cent": (claim_with(schatting=0.5), claim_with()),
        "een claim zonder begrotingsjaar": (claim_with(begrotingsjaar=None), claim_with()),
        "een claim met een half jaartal": (claim_with(begrotingsjaar=2027.5), claim_with()),
        "een claim voor 1999": (claim_with(begrotingsjaar=1999), claim_with(begrotingsjaar=2000)),
        "een claim voor 2101": (claim_with(begrotingsjaar=2101), claim_with(begrotingsjaar=2100)),
        "een claim met een lege aanvrager": (claim_with(aanvrager=""), claim_with()),
        "een claim zonder opdrachtnemer": (claim_with(opdrachtnemer=None), claim_with()),
        "een claim met een lege opdrachtnemer": (claim_with(opdrachtnemer=""), claim_with()),
        "een claim met een lege budgethouder": (claim_with(budgethouder=""), claim_with()),
        "een claim met een lege regel": (claim_with(begrotingsregel=""), claim_with()),
        "een claim betaald uit een leeg kenmerk": (expense_from(""), expense_from("C-1")),
        "een opdracht betaald uit een opdracht": (claim_with(betaald_uit="C-1"), expense_from("C-1")),
        "een uitgave betaald uit een uitgave": (expense_from("C-6"), expense_from("C-1")),
        "een uitgave betaald uit een onbekende opdracht": (expense_from("C-9"), expense_from("C-1")),
        "een uitgave betaald uit een opdracht van een ander jaar": (expense_from("C-7"), expense_from("C-1")),
        "een uitgave betaald uit een ingetrokken opdracht": (expense_from("C-8"), expense_from("C-1")),
        "een wijziging van een claim zonder verwijzing": (("1#WIJZIGING", CLAIM, None), right_change),
        "een wijziging van een claim met een negatieve schatting": (changed_claim(schatting=-1), right_change),
        "een wijziging van een opdracht naar betaald uit": (
            changed_claim(betaald_uit="C-2"),
            ("1#WIJZIGING", CLAIM | {"betaald_uit": "C-2"}, "C-6"),
        ),
        "een wijziging van een ingetrokken claim": (("1#WIJZIGING", CLAIM, "C-8"), right_change),
        "een correctie van een claim met een lege aanvrager": (
            ("1#CORRECTIE", CLAIM | {"aanvrager": ""}, "C-1"),
            ("1#CORRECTIE", CLAIM, "C-1"),
        ),
        "een correctie van een claim die naar een grondslag verwijst": (
            ("1#CORRECTIE", CLAIM, "toezegging C-1"),
            ("1#CORRECTIE", CLAIM, "C-1"),
        ),
        "een grondslag zonder verwijzing": (("5#GRONDSLAG", letter, None), lettered()),
        "een grondslag die naar een grondslag verwijst": (("5#GRONDSLAG", letter, "toezegging C-2"), lettered()),
        "een grondslag bij een ingetrokken claim": (("5#GRONDSLAG", letter, "C-8"), lettered()),
        "een tweede opdrachtbrief": (("5#GRONDSLAG", letter, "C-1"), lettered()),
        "een tweede aanvaarde offerte": (("4#GRONDSLAG", letter, "C-1"), ("4#GRONDSLAG", letter, "C-4")),
        "een tweede uitgebrachte offerte": (("3#GRONDSLAG", quote, "C-1"), ("3#GRONDSLAG", quote, "C-4")),
        "een tweede toezegging": (("2#GRONDSLAG", promise, "C-1"), promised()),
        "een grondslag zonder bedrag": (lettered(bedrag=None), lettered()),
        "een grondslag met een negatief bedrag": (lettered(bedrag=-1), lettered(bedrag=0)),
        "een grondslag boven tien miljard euro": (lettered(bedrag=highest + 1), lettered(bedrag=highest)),
        "een toezegging zonder dag": (promised(dag_van_toezegging=None), promised()),
        "een toezegging in de toekomst": (
            promised(dag_van_toezegging=tomorrow),
            promised(dag_van_toezegging="2027-03-01"),
        ),
        "een toezegging voor 2000": (promised(dag_van_toezegging=long_ago), promised(dag_van_toezegging="2000-01-01")),
        "een toezegging die pas morgen vastligt": (promised(dag_van_vastlegging=tomorrow), promised()),
        "een opdrachtbrief zonder dag van vastlegging": (lettered(dag_van_vastlegging=None), lettered()),
        "een opdrachtbrief die pas morgen vastligt": (
            lettered(dag_van_vastlegging=tomorrow),
            lettered(dag_van_vastlegging="2027-03-01"),
        ),
        "een opdrachtbrief van voor 2000": (
            lettered(dag_van_vastlegging=long_ago),
            lettered(dag_van_vastlegging="2000-01-01"),
        ),
        "een aanvaarde offerte die pas morgen vastligt": (
            ("4#GRONDSLAG", letter | {"dag_van_vastlegging": tomorrow}, "C-4"),
            ("4#GRONDSLAG", letter, "C-4"),
        ),
        "een wijziging van een opdrachtbrief": (("5#WIJZIGING", letter, "opdrachtbrief C-1"), added()),
        "een wijziging van een toezegging in de toekomst": (
            ("2#WIJZIGING", promise | {"dag_van_toezegging": tomorrow}, "toezegging C-1"),
            right_changed_promise,
        ),
        "een wijziging van een toezegging met een negatief bedrag": (
            ("2#WIJZIGING", promise | {"bedrag": -1}, "toezegging C-1"),
            right_changed_promise,
        ),
        "een wijziging van een offerte met een negatief bedrag": (
            ("3#WIJZIGING", {"bedrag": -1}, "uitgebrachte offerte C-1"),
            ("3#WIJZIGING", quote, "uitgebrachte offerte C-1"),
        ),
        "een correctie van een toezegging in de toekomst": (
            corrected("toezegging", dag_van_toezegging=tomorrow),
            corrected("toezegging"),
        ),
        "een correctie van een toezegging met een negatief bedrag": (
            corrected("toezegging", bedrag=-1),
            corrected("toezegging"),
        ),
        "een correctie van een offerte met een negatief bedrag": (
            corrected("uitgebrachte offerte", bedrag=-1),
            corrected("uitgebrachte offerte"),
        ),
        "een correctie van een aanvaarde offerte met een negatief bedrag": (
            corrected("aanvaarde offerte", bedrag=-1),
            corrected("aanvaarde offerte"),
        ),
        "een correctie van een aanvaarde offerte in de toekomst": (
            corrected("aanvaarde offerte", dag_van_vastlegging=tomorrow),
            corrected("aanvaarde offerte"),
        ),
        "een correctie van een opdrachtbrief met een negatief bedrag": (
            corrected("opdrachtbrief", bedrag=-1),
            corrected("opdrachtbrief"),
        ),
        "een correctie van een opdrachtbrief in de toekomst": (
            corrected("opdrachtbrief", dag_van_vastlegging=tomorrow),
            corrected("opdrachtbrief"),
        ),
        "een correctie van een ingetrokken opdrachtbrief": (
            ("5#CORRECTIE", letter, "ingetrokken brief"),
            corrected("opdrachtbrief"),
        ),
        "een correctie van een toezegging die is vervangen": (
            ("2#CORRECTIE", promise, "vervangen toezegging"),
            ("2#CORRECTIE", promise, "toezegging C-5"),
        ),
        "een correctie van een offerte die is vervangen": (
            ("3#CORRECTIE", quote, "vervangen uitgebrachte offerte"),
            ("3#CORRECTIE", quote, "uitgebrachte offerte C-5"),
        ),
        "een correctie van een aanvaarde offerte die is vervangen": (
            ("4#CORRECTIE", letter, "vervangen aanvaarde offerte"),
            ("4#CORRECTIE", letter, "aanvaarde offerte C-5"),
        ),
        "een correctie van een brief die is vervangen": (
            ("5#CORRECTIE", letter, "vervangen opdrachtbrief"),
            ("5#CORRECTIE", letter, "opdrachtbrief C-5"),
        ),
        "een correctie van een brief bij een ingetrokken claim": (
            ("5#CORRECTIE", letter, "opdrachtbrief C-8"),
            ("5#CORRECTIE", letter, "opdrachtbrief C-5"),
        ),
        "een correctie van een andere soort grondslag": (
            ("5#CORRECTIE", letter, "aanvaarde offerte C-1"),
            corrected("opdrachtbrief"),
        ),
        "een addendum bij een claim": (("6#ADDENDUM", addendum, "C-1"), added()),
        "een addendum bij een toezegging": (("6#ADDENDUM", addendum, "toezegging C-2"), added()),
        "een addendum bij een ingetrokken opdrachtbrief": (("6#ADDENDUM", addendum, "ingetrokken brief"), added()),
        "een addendum bij een brief die is vervangen": (
            ("6#ADDENDUM", addendum, "vervangen opdrachtbrief"),
            ("6#ADDENDUM", addendum, "opdrachtbrief C-5"),
        ),
        "een addendum bij een offerte waarvoor een opdrachtbrief is": (
            ("6#ADDENDUM", addendum, "aanvaarde offerte C-1"),
            ("6#ADDENDUM", addendum, "aanvaarde offerte C-3"),
        ),
        "een addendum met een leeg kenmerk": (added(addendum=""), added()),
        "een addendum met een kenmerk dat al geldt": (added(addendum="A-1"), added()),
        "een addendum met het kenmerk van een ingetrokken addendum": (added(addendum="A-2"), added()),
        "een addendum van nul": (added(verschil=0), added(verschil=-1)),
        "een addendum boven tien miljard euro": (added(verschil=highest + 1), added(verschil=highest)),
        "een addendum onder min tien miljard euro": (added(verschil=-highest - 1), added(verschil=-highest)),
        "een addendum dat pas morgen vastligt": (added(dag_van_vastlegging=tomorrow), added()),
        "een correctie van een addendum van nul": (
            ("6#CORRECTIE", corrected_addendum | {"verschil": 0}, "addendum A-1"),
            right_added_correction,
        ),
        "een correctie van een addendum dat pas morgen vastligt": (
            ("6#CORRECTIE", corrected_addendum | {"dag_van_vastlegging": tomorrow}, "addendum A-1"),
            right_added_correction,
        ),
        "een correctie van een ingetrokken addendum": (
            ("6#CORRECTIE", corrected_addendum, "addendum A-2"),
            right_added_correction,
        ),
        "een intrekking zonder verwijzing": (("8#INTREKKING", {}, None), right_withdrawal),
        "een grondslag zonder bron": (lettered(bron=""), lettered()),
        "een addendum zonder bron": (added(bron=""), added()),
        "een wijziging zonder bron": (changed_claim(bron=""), right_change),
        "een correctie zonder bron": (corrected("opdrachtbrief", bron=""), corrected("opdrachtbrief")),
        "een intrekking zonder bron": (("8#INTREKKING", {"bron": ""}, "C-1"), right_withdrawal),
        "een intrekking van een intrekking": (("8#INTREKKING", {}, "intrekking"), right_withdrawal),
        "een intrekking van een begrotingsregel": (("8#INTREKKING", {}, "regel"), right_withdrawal),
        "een intrekking van een intrekking van een begrotingsregel": (
            ("8#INTREKKING", {}, "intrekking van een regel"),
            right_withdrawal,
        ),
    }
    if "reden" in fault:
        # 2027 has a budget of 1.000 euro and seven claims of 100 euro, 2028 a budget of 500 euro and one claim.
        faults["een reden zonder tekort"] = (("7#REDEN_TEKORT", reason | {"begrotingsjaar": 2028}, "C-7"), right_reason)
        claims.record("C-10", "1#CLAIM", expense | {"claim": "C-10", "schatting": 50000})
        claims.record("reden C-1", *right_reason)
        claims.record("reden C-2", "7#REDEN_TEKORT", reason, "C-2")
        claims.change("reden C-2", "8#INTREKKING", {})
        claims.record("vervangen reden", "7#REDEN_TEKORT", reason, "C-3")
        claims.change("vervangen reden", "8#INTREKKING", {})
        claims.record("reden C-3", "7#REDEN_TEKORT", reason, "C-3")
        claims.record("C-11", "1#CLAIM", expense | {"claim": "C-11", "betaald_uit": "C-1"})
        faults |= {
            "een reden bij een uitgave die niet meetelt": (("7#REDEN_TEKORT", reason, "C-11"), right_reason),
            "een correctie van een reden die is vervangen": (
                ("7#CORRECTIE", {"reden": "R-2"}, "vervangen reden"),
                ("7#CORRECTIE", {"reden": "R-2"}, "reden C-3"),
            ),
            "een reden zonder kenmerk": (("7#REDEN_TEKORT", reason | {"reden": ""}, "C-1"), right_reason),
            "een reden zonder bron": (("7#REDEN_TEKORT", reason | {"bron": ""}, "C-1"), right_reason),
            "een reden bij een claim van een ander jaar": (("7#REDEN_TEKORT", reason, "C-7"), right_reason),
            "een reden bij een ingetrokken claim": (("7#REDEN_TEKORT", reason, "C-8"), right_reason),
            "een correctie van een reden zonder kenmerk": (
                ("7#CORRECTIE", {"reden": ""}, "reden C-1"),
                ("7#CORRECTIE", {"reden": "R-2"}, "reden C-1"),
            ),
            "een correctie van een ingetrokken reden": (
                ("7#CORRECTIE", {"reden": "R-2"}, "reden C-2"),
                ("7#CORRECTIE", {"reden": "R-2"}, "reden C-1"),
            ),
        }

    wrong, right = faults[fault]
    regelhet.correct = claims.in_full(*right)
    regelhet.response = regelhet.try_record(*claims.in_full(*wrong))


@then("zijn er geen claims")
def no_claims(regelhet: Regelhet) -> None:
    assert regelhet.answer["claims"] == []


@then(parsers.parse('bestaan de claims uit "{names}"'))
def claims_are(regelhet: Regelhet, names: str) -> None:
    assert sorted(row["claim"] for row in regelhet.answer["claims"]) == names.split(", ")


@then(parsers.parse('heeft "{claim}" als grondslag "{basis}" en als bedrag {amount} euro'))
def basis_is(regelhet: Regelhet, claim: str, basis: str, amount: str) -> None:
    row = regelhet.row("claims", "claim", claim)
    assert (row["grondslag"], row["bedrag"]) == (basis, cents(amount))


@then(parsers.re(r'volgt de opdracht bij "(?P<claim>[^"]+)" (?P<follows>nog|niet meer)'))
def assignment_follows(regelhet: Regelhet, claim: str, follows: str) -> None:
    assert regelhet.row("claims", "claim", claim)["opdracht_volgt_nog"] is (follows == "nog")


@then(parsers.parse('is de toezegging bij "{claim}" van {day}'))
def promised_on(regelhet: Regelhet, claim: str, day: str) -> None:
    assert regelhet.row("claims", "claim", claim)["dag_van_toezegging"] == day


@then(parsers.parse('ligt "{claim}" nog niet controleerbaar vast'))
def not_verifiable(regelhet: Regelhet, claim: str) -> None:
    assert regelhet.row("claims", "claim", claim)["dag_van_vastlegging"] is None


@then(parsers.parse('ligt "{claim}" controleerbaar vast sinds {day}'))
def verifiable_since(regelhet: Regelhet, claim: str, day: str) -> None:
    assert regelhet.row("claims", "claim", claim)["dag_van_vastlegging"] == day


@then(parsers.re(r'ligt "(?P<claim>[^"]+)" (?P<late>pas na het begrotingsjaar|niet te laat) vast'))
def verifiable_late(regelhet: Regelhet, claim: str, late: str) -> None:
    assert regelhet.row("claims", "claim", claim)["vastgelegd_na_het_jaar"] is (late != "niet te laat")


@then(parsers.parse('komen de uitgaven uit "{claim}" {amount} euro boven die opdracht uit'))
def expenses_above_assignment(regelhet: Regelhet, claim: str, amount: str) -> None:
    assert regelhet.row("claims", "claim", claim)["uitgaven_boven_opdracht"] == cents(amount)


@then(parsers.re(r'telt de uitgave "(?P<claim>[^"]+)" (?P<ignored>niet )?mee'))
def counts(regelhet: Regelhet, claim: str, ignored: str | None) -> None:
    assert regelhet.row("claims", "claim", claim)["telt_mee"] is (ignored is None)


@then(parsers.parse('hoort "{claim}" bij regel "{line}" en bij opdracht "{paid_from}"'))
def belongs_to(regelhet: Regelhet, claim: str, line: str, paid_from: str) -> None:
    row = regelhet.row("claims", "claim", claim)
    assert (row["begrotingsregel"], row["betaald_uit"]) == (line, paid_from)


@then(parsers.parse('heeft "{claim}" een nieuwe aanvrager, opdrachtnemer en budgethouder en geen regel'))
def parties_replaced(regelhet: Regelhet, claim: str) -> None:
    row = regelhet.row("claims", "claim", claim)
    assert {name: row[name] for name in OTHER_PARTIES} == OTHER_PARTIES
    assert row["begrotingsregel"] is None


@then(parsers.parse('heeft "{claim}" de dagen van de laatste vastlegging'))
def days_replaced(regelhet: Regelhet, claim: str) -> None:
    row = regelhet.row("claims", "claim", claim)
    days = OTHER_DAYS[COUNTING_BASES[row["grondslag"]]]
    for name in ("dag_van_toezegging", "dag_van_vastlegging"):
        assert row[name] == days.get(name)


@then("ontbreekt de reden van het tekort")
def reason_is_missing(regelhet: Regelhet) -> None:
    assert regelhet.answer["reden_ontbreekt"] is True


@then("is het tekort verklaard")
def reason_is_known(regelhet: Regelhet) -> None:
    assert regelhet.answer["reden_ontbreekt"] is False


@then(parsers.parse('staat bij de reden "{reason}" een tekort van {amount} euro'))
def shortfall_with_reason(regelhet: Regelhet, reason: str, amount: str) -> None:
    assert regelhet.row("redenen", "reden", reason)["tekort"] == cents(amount)


@then(parsers.parse('geldt de reden "{reason}" voor een tekort tot {amount} euro'))
def reason_covers(regelhet: Regelhet, reason: str, amount: str) -> None:
    assert regelhet.row("redenen", "reden", reason)["geldt_tot_tekort"] == cents(amount)
