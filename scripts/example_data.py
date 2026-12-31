"""Fill an example instance with invented data, through its API: just voorbeeld.

Every amount, text and name here is invented. Amounts are whole cents, written out one by one: nothing here adds
them up. Each request has a key that follows from its name, so a second run records nothing.
"""

import argparse
import os
import sys
import uuid
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from zoneinfo import ZoneInfo

import httpx2

from grip_client import Grip, RefusedError, Someone

# The day where the administration is, as the server takes it.
HERE = ZoneInfo("Europe/Amsterdam")
NAMESPACE = uuid.UUID("6f9d8b0a-52c4-4a0e-9d0f-2b7f6a1c9e11")


def key(name: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, name)


class Example:
    def __init__(self, grip: Grip, people: dict[str, Someone], previous: int, year: int) -> None:
        self.grip = grip
        # The year that the data is about.
        self.year = year
        # Fixed days, because another day in the same request would be another fact under the same key. They are in
        # the year before, because Grip refuses a day that has not come.
        self.promised, self.recorded = f"{previous}-11-16", f"{previous}-12-01"
        self.since = f"{previous}-01-01"
        # Who records and holds the budget, who asks, and the organisation above the programme.
        self.holder, self.requester, self.ministry = people["beheerder"], people["team"], people["meelezer"]

    def text(self, kind: str, content: str) -> str:
        return self.grip.record("/teksten", {"soort": kind, "inhoud": content}, key(f"tekst {kind} {content}"))

    def record(self, name: str, path: str, body: Mapping[str, object]) -> str:
        return self.grip.record(path, body, key(name))

    def grant(self, name: str, years: Sequence[tuple[int, int, bool]], ends: str | None = None) -> None:
        body = {
            "toekenning": self.text("toekenning", name),
            "basis": "brief",
            "incidenteel": ends is not None,
            "einddatum": ends,
            "jaren": [{"jaar": year, "bedrag": amount, "indicatief": guess} for year, amount, guess in years],
            "bron": self.text("bron", "Verzonnen toekenningsbrief"),
        }
        self.record(f"toekenning {name}", "/toekenningen", body)

    def line(self, name: str, activity: str, amount: int, *, function: bool = False) -> str:
        identifier = self.text("begrotingsregel", name)
        body = {
            "begrotingsregel": identifier,
            "activiteit": self.text("activiteit", activity),
            "functie": function,
            "jaren": [{"jaar": self.year, "bedrag": amount}],
            "bron": self.text("bron", "Verzonnen begrotingsvoorstel"),
        }
        self.record(f"regel {name}", "/begrotingsregels", body)
        return identifier

    def change_line(self, line: str, amount: int, reason: str) -> None:
        body = {
            "reden": self.text("reden", reason),
            "jaren": [{"jaar": self.year, "bedrag": amount}],
            "bron": self.text("bron", "Verzonnen verslag van een teamoverleg"),
        }
        self.record(f"wijziging {line}", f"/begrotingsregels/{line}/wijzigingen", body)

    def claim(
        self,
        name: str,
        kind: str,
        estimate: int,
        *,
        year: int | None = None,
        line: str | None = None,
        paid_from: str | None = None,
    ) -> str:
        identifier = self.text("claim", name)
        body = {
            "claim": identifier,
            "soort": kind,
            "begrotingsjaar": year or self.year,
            "schatting": estimate,
            "aanvrager": self.requester.person,
            "opdrachtnemer": (self.ministry if kind == "opdracht" else self.holder).organisation,
            "budgethouder": self.holder.person,
            "begrotingsregel": line,
            "betaald_uit": paid_from,
            "bron": self.text("bron", "Verzonnen notitie van het team"),
        }
        self.record(f"claim {name}", "/claims", body)
        return identifier

    def basis(self, claim: str, kind: str, amount: int, source: str) -> str:
        body: dict[str, object] = {"soort": kind, "bedrag": amount, "bron": self.text("bron", source)}
        if kind == "toezegging":
            body |= {"dag_van_toezegging": self.promised, "dag_van_vastlegging": None}
        elif kind != "uitgebrachte_offerte":
            body |= {"dag_van_vastlegging": self.recorded}
        return self.record(f"{kind} {claim}", f"/claims/{claim}/grondslagen", body)

    def addendum(self, claim: str, letter: str, difference: int) -> None:
        body = {
            "verwijst_naar": letter,
            "verschil": difference,
            "dag_van_vastlegging": self.recorded,
            "bron": self.text("bron", "Verzonnen addendum"),
        }
        self.record(f"addendum {claim}", f"/claims/{claim}/addenda", body)

    def periods(self, claim: str, parts: Sequence[tuple[str, str, int]]) -> None:
        body = {
            "perioden": [{"begin": begin, "eind": end, "bedrag": amount} for begin, end, amount in parts],
            "bron": self.text("bron", "Verzonnen betaalafspraak"),
        }
        self.record(f"betaalperioden {claim}", f"/claims/{claim}/betaalperioden", body)

    def reason(self, claim: str, year: int, reason: str) -> None:
        body = {
            "begrotingsjaar": year,
            "reden": self.text("reden", reason),
            "bron": self.text("bron", "Verzonnen besluitenlijst"),
        }
        self.record(f"tekort {claim}", f"/claims/{claim}/redenen", body)

    def mandate(self, function: str, holder: Someone, maximum: int | None, *, own_requests: bool) -> str:
        """Give a function a mandate, with one person in it."""
        name = self.text("functie", function)
        shared = {"functie": name, "vanaf": self.since, "bron": self.text("bron", "Verzonnen mandaatbesluit")}
        body = {**shared, "organisatie": holder.organisation, "maximum": maximum, "zelf_beslissen": own_requests}
        self.record(f"mandaat {function}", "/mandaten", body)
        self.record(f"functievervulling {function}", "/functievervullingen", {**shared, "persoon": holder.person})
        # A mandate is known by the key that it was recorded with.
        return str(key(f"mandaat {function}"))

    def draft(self, description: str, explanation: str) -> str:
        return self.grip.draft(description, explanation, key(f"concept {description}"))

    def request(
        self, description: str, explanation: str, estimate: int, line: str, benefits: Someone | None = None
    ) -> str:
        """Ask for an expense, as whoever is signed in."""
        draft = self.draft(description, explanation)
        body = {
            "concept": draft,
            "begrotingsjaar": self.year,
            "schatting": estimate,
            "opdrachtnemer": None,
            "begrotingsregel": line,
            "betaald_uit": None,
            "ten_gunste_van": benefits and benefits.person,
        }
        self.record(f"aanvraag {description}", "/aanvragen", body)
        return draft

    def assign(self, request: str, someone: Someone) -> None:
        self.record(f"toewijzing {request}", f"/aanvragen/{request}/toewijzingen", {"beslisser": someone.person})

    def approve(self, request: str, mandate: str, amount: int, reason: str) -> None:
        body = {"mandaat": mandate, "bedrag": amount, "reden_tekst": reason}
        self.record(f"goedkeuring {request}", f"/aanvragen/{request}/goedkeuringen", body)

    def reject(self, request: str, mandate: str, reason: str) -> None:
        body = {"mandaat": mandate, "reden_tekst": reason}
        self.record(f"afwijzing {request}", f"/aanvragen/{request}/afwijzingen", body)


def fill(http: httpx2.Client, today: date | None = None) -> None:
    start = (today or datetime.now(HERE).date()).year
    # These are years, not amounts.
    previous, year, following, third = range(start - 1, start + 3)
    grip = Grip(http)
    people = grip.sign_in()
    example = Example(grip, people, previous, year)

    # Someone of the team who also reads along for the organisation above it.
    grip.give_role(people["team"].person, "meelezer", "zonder_functieregels", people["meelezer"].organisation)

    example.grant(
        "Structureel programmabudget",
        [(year, 1_250_000_00, False), (following, 1_200_000_00, False), (third, 1_100_000_00, True)],
    )
    example.grant("Eenmalig budget voor de start", [(year, 150_000_00, False)], ends=f"{year}-12-31")

    example.line("Productleider", "Regie", 180_000_00, function=True)
    developer = example.line("Ontwikkelaar", "Regie", 160_000_00, function=True)
    example.line("Onderzoeker", "Gebruikers", 150_000_00, function=True)
    example.line("Ontwerper", "Gebruikers", 140_000_00, function=True)
    research = example.line("Onderzoek met gebruikers", "Gebruikers", 220_000_00)
    hosting = example.line("Hosting en beheer", "Platform", 300_000_00)
    meetings = example.line("Bijeenkomsten", "Platform", 50_000_00)
    example.line("Stelpost voor onvoorzien", "Platform", 200_000_00)

    # The budget of the year stays the same, so the two changes move money from one line to the other.
    example.change_line(hosting, 260_000_00, "Het beheer is goedkoper uitgevallen")
    example.change_line(research, 260_000_00, "Er komt een extra ronde onderzoek")

    # Expected, and without a payment period.
    example.claim("Teamdagen in het voorjaar", "uitgave", 18_000_00, line=meetings)

    # A quote that is not accepted yet is expected too, and this one is on no line.
    advice = example.claim("Advies over toegankelijkheid", "opdracht", 30_000_00)
    example.basis(advice, "uitgebrachte_offerte", 32_500_00, "Verzonnen offerte voor het advies")

    # Claimed at another amount than was expected.
    study = example.claim("Onderzoek onder ondernemers", "opdracht", 200_000_00, line=research)
    example.basis(study, "aanvaarde_offerte", 215_000_00, "Verzonnen offerte voor het onderzoek")
    example.periods(
        study, [(f"{year}-01-01", f"{year}-06-30", 107_500_00), (f"{year}-07-01", f"{year}-12-31", 107_500_00)]
    )

    # A promise, later confirmed by an assignment letter at another amount, and raised with an addendum.
    platform = example.claim("Beheer van het platform", "opdracht", 250_000_00, line=hosting)
    example.basis(platform, "toezegging", 240_000_00, "Verzonnen mail met een toezegging")
    letter = example.basis(platform, "opdrachtbrief", 255_000_00, "Verzonnen opdrachtbrief voor het beheer")
    example.addendum(platform, letter, 10_000_00)
    example.periods(
        platform,
        [
            (f"{year}-01-01", f"{year}-03-31", 66_250_00),
            (f"{year}-04-01", f"{year}-06-30", 66_250_00),
            (f"{year}-07-01", f"{year}-09-30", 66_250_00),
            (f"{year}-10-01", f"{year}-12-31", 66_250_00),
        ],
    )

    # Paid from the assignment above, so it does not count again.
    example.claim("Zaalhuur voor een demodag", "uitgave", 4_000_00, paid_from=platform)

    # On a function line, and partly divided over periods.
    hired = example.claim("Inhuur van een ontwikkelaar", "opdracht", 160_000_00, line=developer)
    example.basis(hired, "opdrachtbrief", 158_000_00, "Verzonnen opdrachtbrief voor de inhuur")
    example.periods(hired, [(f"{year}-01-01", f"{year}-06-30", 79_000_00)])

    # More than the budget of next year, with the reason for it.
    renewal = example.claim("Vervanging van het platform", "opdracht", 1_250_000_00, year=following)
    example.basis(renewal, "toezegging", 1_260_000_00, "Verzonnen toezegging voor de vervanging")
    example.reason(renewal, following, "De vervanging kan niet wachten op het budget van een later jaar")

    ask(example, meetings)


def ask(example: Example, line: str) -> None:
    """The mandates, and a request in every state. Each person does their own part."""
    administrator, requester, decider = example.holder, example.requester, example.ministry
    manager = example.mandate("Programmamanager", administrator, None, own_requests=True)
    director = example.mandate("Directeur", decider, 5_000_00, own_requests=False)

    example.grip.become(requester.person)
    example.draft(
        "Bezoek aan een congres",
        "Ik wil graag naar een congres over **digitale dienstverlening**. De prijs van een kaartje zoek ik nog uit.",
    )
    example.request(
        "Workshop over begrijpelijke taal",
        "Een workshop van een dag voor het hele team, zodat onze brieven duidelijker worden.",
        1_200_00,
        line,
    )
    course = example.request(
        "Cursus toegankelijk ontwerpen",
        "Met deze cursus kan ik onze schermen zelf toetsen:\n\n- drie dagen les\n- een examen",
        950_00,
        line,
        requester,
    )
    outing = example.request("Boottocht met het team", "Een boottocht als afsluiting van het jaar.", 2_400_00, line)

    example.grip.become(administrator.person)
    subscription = example.request("Abonnement op een vakblad", "Het hele team leest dit blad.", 240_00, line)
    for request, someone in ((course, decider), (outing, decider), (subscription, administrator)):
        example.assign(request, someone)
    example.approve(subscription, manager, 240_00, "Dit past binnen het budget voor bijeenkomsten en kennis")

    example.grip.become(decider.person)
    example.reject(outing, director, "Een goedkoper uitje kan ook. Doe gerust een nieuw voorstel.")
    example.grip.become(administrator.person)


def main() -> int:
    parser = argparse.ArgumentParser(description="Vul een voorbeeldomgeving met verzonnen gegevens.")
    local = f"http://127.0.0.1:{os.environ.get('GRIP_BACKEND_PORT', '8610')}"
    parser.add_argument("adres", nargs="?", default=local, help="het adres van de voorbeeldomgeving")
    address = parser.parse_args().adres
    try:
        # No proxy from the environment: the address is used as it is.
        with httpx2.Client(base_url=address, timeout=120, trust_env=False) as http:
            fill(http)
    except httpx2.TransportError, httpx2.InvalidURL:
        print(f"Geen antwoord van {address}. Draait de voorbeeldomgeving (just start)?", file=sys.stderr)
        return 1
    except RefusedError as error:
        print(f"Grip weigerde een verzoek ({error.status}): {error.detail}", file=sys.stderr)
        return 1
    print("De voorbeeldgegevens staan in Grip.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
