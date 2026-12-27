"""People as the API shows them."""

import uuid

from pydantic import BaseModel

from grip.sessions import SignedIn


class OrganisationAnswer(BaseModel):
    id: uuid.UUID
    naam: str


class PersonAnswer(BaseModel):
    id: uuid.UUID
    # Empty after the name was removed.
    naam: str | None
    # Empty for someone who has no role yet.
    rol: str | None
    organisatie: OrganisationAnswer | None


def as_answer(person: SignedIn) -> PersonAnswer:
    organisation = None
    if person.organisation_id is not None and person.organisation is not None:
        organisation = OrganisationAnswer(id=person.organisation_id, naam=person.organisation)
    return PersonAnswer(id=person.person_id, naam=person.name, rol=person.role, organisatie=organisation)
