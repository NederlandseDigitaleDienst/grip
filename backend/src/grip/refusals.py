"""What a person reads when the regulation refuses something. RegelHet only says which check failed."""

NOTHING_RECORDED = "Er is niets vastgelegd."

# By the name of the check in the regulations. Never an amount: the highest one is up to the regulation.
SENTENCES = {
    "aanvraag_is_besloten": "Over deze aanvraag is nog niet beslist. Beslis eerst, of trek de aanvraag in.",
    "aanvraag_is_open": "Er is geen aanvraag waarover nog te beslissen is.",
    "aanvraag_klopt": "De toelichting bij de aanvraag ontbreekt.",
    "activiteit_klopt": "De activiteit ontbreekt.",
    "addendum_klopt": "Het verschil is nul of te groot, of dit addendum bestaat al.",
    "bedrag_klopt": "Het bedrag is lager dan nul of te hoog.",
    "bedragen_kloppen": "Een van de bedragen is lager dan nul of te hoog.",
    "beslisser_is_bevoegd": "Met dit mandaat mag deze persoon niet over deze aanvraag beslissen.",
    "beslisser_klopt": "Alleen wie de aanvraag kreeg toegewezen, beslist erover.",
    "betaling_klopt": "Alleen een uitgave wordt betaald uit een opdracht, en die opdracht geldt in hetzelfde jaar.",
    "claim_is_nieuw": "Deze opdracht of uitgave bestaat al, of is ingetrokken.",
    "claim_klopt": "Het kenmerk of de soort van de opdracht of uitgave klopt niet.",
    "dagen_kloppen": "Een van de dagen ligt in de toekomst of te ver terug.",
    "eerste_dag_klopt": "De eerste dag ligt te ver terug of te ver vooruit.",
    "functievervulling_is_nieuw": "Dit staat al in het mandaatregister, of is ingetrokken.",
    "functievervulling_klopt": "De functie of de persoon ontbreekt.",
    "gegevens_kloppen": "De schatting is lager dan nul of te hoog, of er ontbreekt iets.",
    "goedkeuring_klopt": "Het bedrag van de aanvraag is intussen veranderd. Kijk opnieuw naar de aanvraag.",
    "herkomst_klopt": "Er ontbreekt uit welke bron dit komt, wie het vastlegt of namens wie.",
    "intrekking_klopt": "Dit is niet in te trekken.",
    "is_aan_te_vragen": "Dit is niet aan te vragen. Misschien is het al aangevraagd, geclaimd of ingetrokken.",
    "is_af_te_wijzen": "Deze uitgave is al toegezegd of opgedragen. Trek dat eerst in.",
    "is_te_beeindigen": "Dit heeft al een laatste dag, of is ingetrokken.",
    "jaren_kloppen": "Noem elk jaar één keer, met een bedrag dat niet lager is dan nul en niet te hoog.",
    "kenmerk_is_nieuw": "Deze toekenning bestaat al.",
    "laatste_dag_klopt": "De laatste dag ligt voor de eerste dag, of te ver vooruit.",
    "mandaat_is_nieuw": "Dit mandaat bestaat al, of is ingetrokken.",
    "mandaat_klopt": "De functie of de organisatie bij het mandaat ontbreekt.",
    "maximum_klopt": "Het maximum is lager dan nul of te hoog.",
    "partijen_blijven_bekend": "De opdrachtnemer of de budgethouder is al bekend en kan niet meer leeg worden.",
    "past_bij_de_claim": (
        "Dit past niet bij de opdracht of uitgave. Misschien staat het er al, of geldt een deel niet meer."
    ),
    "perioden_kloppen": "Elke periode eindigt op of na het begin en heeft een bedrag boven nul dat niet te hoog is.",
    "reden_bij_tekort_klopt": "Er is een tekort in dit jaar. Geef een reden bij de goedkeuring.",
    "reden_klopt": "De reden ontbreekt.",
    "regel_klopt": "Deze begrotingsregel bestaat al, of is ingetrokken.",
    "rolbeeindiging_klopt": "Dit einde hoort niet bij een rol.",
    "roltoekenning_klopt": "De rol, de persoon, de organisatie of wat iemand van het budget ziet klopt niet.",
    "tekort_klopt": "Een reden hoort bij een jaar met een tekort waarin de opdracht of uitgave meetelt.",
    "toekenning_klopt": "Het kenmerk, de ontvanger of de basis van de toekenning klopt niet.",
    "vastlegger_klopt": "Er ontbreekt wie dit vastlegt of namens wie.",
    "verwijzing_klopt": "Dit verwijst naar iets van een andere soort.",
    "wijziging_klopt": "De reden ontbreekt, of deze wijziging is ingetrokken.",
}


def refusal(rule: str | None, outcome: str = NOTHING_RECORDED) -> str:
    return f"{SENTENCES.get(rule or '', 'Dit is geweigerd.')} {outcome}"
