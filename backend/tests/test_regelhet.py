import os
from pathlib import Path

import httpx2
from regelhet_client import FEATURES


def test_every_file_with_worked_examples_is_played() -> None:
    modules = [path.read_text() for path in Path(__file__).parent.glob("test_worked_examples*.py")]
    unplayed = [path.name for path in FEATURES.iterdir() if not any(path.name in module for module in modules)]
    assert unplayed == []


def test_regelhet_answers() -> None:
    response = httpx2.get(f"{os.environ['GRIP_REGELHET_TEST_URL']}/health")
    assert (response.status_code, response.text) == (200, "ok")


def test_what_is_only_asked_cannot_be_submitted() -> None:
    """RegelHet keeps what is submitted, so a submission would store what was only asked."""
    with httpx2.Client(base_url=os.environ["GRIP_REGELHET_TEST_URL"]) as client:
        login = {"sub": "lezer", "rollen": ["regelhet-burger"], "claims": {"persoon": "persoon-1"}}
        signed_in = client.post("/auth/testlogin", json=login)
        # The cookie is marked Secure, so a client does not send it over http by itself.
        cookie = {"cookie": signed_in.headers["set-cookie"].split(";")[0]}
        year = {"begrotingsjaar": 2027}
        asked = {"artikel": "budget#1", "velden": year}
        assert client.post("/api/formulier/systeem", json=asked, headers=cookie).status_code == 200
        refused = client.post("/api/indieningen", json={"velden": year}, headers=cookie)
        assert refused.status_code == 422
        assert "indienen_kan" in refused.text
        claim = year | {"soort": "uitgave", "schatting": 100}
        preview = {"artikel": "budget#13", "velden": claim}
        assert client.post("/api/formulier/systeem", json=preview, headers=cookie).status_code == 200
        assert client.post("/api/indieningen", json=preview, headers=cookie).status_code == 422
        register = {"artikel": "budget#16", "velden": {}}
        assert client.post("/api/formulier/systeem", json=register, headers=cookie).status_code == 200
        assert client.post("/api/indieningen", json=register, headers=cookie).status_code == 422
        assert client.get("/api/dossier", headers=cookie).json()["grammen"] == []
