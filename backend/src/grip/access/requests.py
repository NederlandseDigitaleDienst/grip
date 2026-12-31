"""Who may read what of a request for an expense (GDR 0037).

A request is a claim, so it never shows more than the overview of its year shows of that claim, and a text never more
than beside it.
"""

from collections.abc import Collection

from grip.access import Access, DataClass, may_read, texts
from grip.access.overview import (
    BASIC,
    DERIVABLE,
    NO_YEAR,
    STAFFING,
    Part,
    Row,
    Situation,
    of_one_claim,
    of_the_claim,
    readable,
    situation,
)
from grip.access.texts import NeverAboutAFunction

WHO_BENEFITS = ("ten_gunste_van", "ten_gunste_van_naam")
# Who is not in this list benefits, or has a maximum below the amount.
MAY_DECIDE = "bevoegden"


def requests_part(others: NeverAboutAFunction) -> Part:
    def about_it(now: Situation, row: Row) -> DataClass:
        """What says what the request is about, or who for."""
        return STAFFING if of_the_claim(now, row) is STAFFING else texts.of_the_claim(others, row)

    def about_the_assignment(_now: Situation, row: Row) -> DataClass:
        return BASIC if row["betaald_uit"] is None else texts.of_the_claim(others, {"claim": row["betaald_uit"]})

    def of_the_reason(now: Situation, row: Row) -> DataClass:
        text = BASIC if row["reden"] is None else texts.of_the_reason(others, row)
        return STAFFING if about_it(now, row) is STAFFING else text

    decision = Part(
        {
            "dag": BASIC,
            "beslisser": BASIC,
            "beslisser_naam": BASIC,
            "mandaat": BASIC,
            "reden": BASIC,
            "reden_tekst": of_the_reason,
            "eigen_aanvraag": BASIC,
            # Of an earlier moment, so next to that of today it shows what one claim changed.
            "beschikbaar": DERIVABLE,
        }
    )
    authorised = Part(dict.fromkeys(("persoon", "persoon_naam", "mandaat", "functie_naam", "organisatie_naam"), BASIC))
    return Part(
        {
            "claim": BASIC,
            "begrotingsjaar": BASIC,
            "bedrag": of_one_claim,
            "omschrijving": about_it,
            "aanvrager": BASIC,
            "aanvrager_naam": BASIC,
            # Also when it is nobody, or a missing field would say that there is someone.
            **dict.fromkeys(WHO_BENEFITS, STAFFING),
            "toelichting": BASIC,
            "toelichting_tekst": about_it,
            "begrotingsregel": about_it,
            "begrotingsregel_naam": about_it,
            "opdrachtnemer": about_it,
            "opdrachtnemer_naam": about_it,
            "betaald_uit": BASIC,
            "betaald_uit_naam": about_the_assignment,
            "dag_van_aanvraag": BASIC,
            "stand": BASIC,
            "beslisser": BASIC,
            "beslisser_naam": BASIC,
            MAY_DECIDE: authorised,
            "besluit": decision,
            "wacht_op_jou": BASIC,
        }
    )


def reads_every_class(held: Collection[Access]) -> bool:
    """Then nothing depends on the rest of the year, and RegelHet does not have to compute it."""
    return all(may_read(held, one) for one in DataClass if one is not DataClass.RATE)


def situation_with(overview: Row, claim: Row) -> Situation:
    """That of the year of a claim. A claim that was rejected is not in the overview any more."""
    claims = overview["claims"]
    if all(row["claim"] != claim["claim"] for row in claims):
        claims = [*claims, claim]
    return situation({**overview, "claims": claims})


def may_read_amount(held: Collection[Access], claim: Row, overview: Row) -> bool:
    return may_read(held, of_one_claim(situation_with(overview, claim), claim))


def readable_request(
    held: Collection[Access], request: Row, overview: Row | None, others: NeverAboutAFunction, *, judges: bool
) -> Row:
    """A request with its names, without what this reader may not read.

    Who benefits never decides. So whoever assigns the request or decides on it judges that, and reads who it is. Nobody
    else reads who may decide, whatever their level is, because the list would give it away.
    Without the overview of its year only for who reads every class.
    """
    now = NO_YEAR if overview is None else situation_with(overview, request)
    if overview is None and not reads_every_class(held):
        raise ValueError("The class of an amount depends on the rest of the year.")
    answer = readable(held, requests_part(others), request, now)
    if judges:
        return answer | {name: request[name] for name in WHO_BENEFITS}
    return {name: value for name, value in answer.items() if name != MAY_DECIDE}
