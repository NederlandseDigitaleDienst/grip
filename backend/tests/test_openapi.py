"""The description of the API. Whether it follows the API Design Rules is checked by scripts/lint_api.py."""

from typing import Any

from fastapi.testclient import TestClient

from grip.app import create_app
from grip.settings import Settings


def description() -> tuple[dict[str, Any], str]:
    settings = Settings(database_url="postgresql://grip@127.0.0.1:1/grip", example_instance=True)
    response = TestClient(create_app(settings)).get("/api/v1/openapi.json")
    return response.json(), response.headers["access-control-allow-origin"]


def test_the_server_url_carries_the_major_version_and_the_paths_do_not() -> None:
    described, origin = description()
    assert described["servers"] == [{"url": "/api/v1"}]
    assert not any(path.startswith("/api") for path in described["paths"])
    assert "/begrotingen/{jaar}" in described["paths"]
    assert origin == "*"


def test_every_answer_names_the_version_and_every_error_is_a_problem() -> None:
    described, _ = description()
    for path, item in described["paths"].items():
        for method, operation in item.items():
            assert "default" in operation["responses"]
            assert "422" not in operation["responses"]
            for status, response in operation["responses"].items():
                assert "API-Version" in response["headers"], (method, path, status)
                if status == "default" or int(status) >= 400:
                    assert list(response["content"]) == ["application/problem+json"], (method, path, status)


def test_a_route_lists_the_problems_that_it_can_give() -> None:
    described, _ = description()
    statuses = {path: sorted(item.get("get", {}).get("responses", {})) for path, item in described["paths"].items()}
    assert statuses["/gezondheid"] == ["200", "default"]
    assert statuses["/ik"] == ["200", "401", "default"]
    assert statuses["/claims/{id}"] == ["200", "400", "401", "403", "404", "default"]


def test_a_stream_is_described_in_the_version_of_the_description() -> None:
    described, _ = description()
    assert described["openapi"].startswith("3.1.")
    content = described["paths"]["/gebeurtenissen"]["get"]["responses"]["200"]["content"]
    assert content.keys() == {"text/event-stream"}
    assert content["text/event-stream"].keys() == {"schema", "x-itemSchema"}


def test_a_write_that_records_asks_for_a_key_and_a_preview_does_not() -> None:
    described, _ = description()
    writes = {
        path: item["post"] for path, item in described["paths"].items() if "post" in item and "/sessie" not in path
    }
    assert len(writes) == 26
    # Grip gives each role an identifier itself, and what someone has already is not given again.
    for path in ("/rolverschillen/herstel", "/personen/{persoon}/rollen"):
        change = writes.pop(path)
        headers = [entry for entry in change.get("parameters", []) if entry["in"] == "header"]
        assert (headers, "200" in change["responses"]) == ([], True)
    for path, operation in writes.items():
        [key] = [entry for entry in operation.get("parameters", []) if entry["in"] == "header"] or [None]
        if path == "/claims/voorvertoning":
            assert (key, "409" in operation["responses"], "200" in operation["responses"]) == (None, False, True)
        else:
            assert (key["name"], key["required"], key["schema"]["format"]) == ("Idempotency-Key", True, "uuid"), path
            assert {"201", "400", "401", "403", "409"} <= operation["responses"].keys()


def test_a_field_that_can_be_withheld_is_optional_and_never_null() -> None:
    described, _ = description()
    budget = described["components"]["schemas"]["Budget"]
    assert budget["properties"]["beschikbaar"] == {"type": "integer", "title": "Beschikbaar"}
    assert "beschikbaar" not in budget["required"]
    end = described["components"]["schemas"]["Grant"]["properties"]["einddatum"]
    assert {"type": "null"} in end["anyOf"]
    assert end["format"] == "date"
