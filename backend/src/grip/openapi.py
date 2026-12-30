"""The description of the API, as the Dutch API Design Rules ask for it.

FastAPI describes what a route takes and gives. What holds for every route is added here: the server URL with the
major version, who to contact, the version header and the problems that a request can end in.
"""

from collections.abc import Callable
from typing import Any

from fastapi import FastAPI

from grip.access import Permission
from grip.problems import MEDIA_TYPE, TITLES, Problem

BASE = "/api/v1"
CONTACT = {"name": "Grip maintainers", "url": "https://github.com/NederlandseDigitaleDienst/grip/issues"}
VERSION_HEADER = {"description": "De versie van de API", "schema": {"type": "string"}}
# What FastAPI describes for a request that does not fit. Grip answers 400.
REPLACED = ("HTTPValidationError", "ValidationError")


def _problem(description: str) -> dict[str, Any]:
    schema = {"$ref": "#/components/schemas/Problem"}
    return {"description": description, "content": {MEDIA_TYPE: {"schema": schema}}}


def _complete(operation: dict[str, Any], method: str, path: str, permission: Permission) -> None:
    responses = operation["responses"]
    responses.pop("422", None)
    statuses = []
    if method != "get" or operation.get("parameters"):
        statuses.append(400)
    if permission is not Permission.PUBLIC:
        statuses.append(401)
    if permission not in (Permission.PUBLIC, Permission.OWN_SESSION):
        statuses.append(403)
    if "{" in path:
        statuses.append(404)
    if any(parameter["name"] == "Idempotency-Key" for parameter in operation.get("parameters", [])):
        statuses.append(409)
    for status in statuses:
        responses[str(status)] = _problem(TITLES[status])
    responses["default"] = _problem("Een andere fout")
    for response in responses.values():
        response["headers"] = {"API-Version": VERSION_HEADER}
        for content in response.get("content", {}).values():
            # FastAPI describes one event of a stream with a word that OpenAPI has only from version 3.2.
            if "itemSchema" in content:
                content |= {"schema": {"type": "string"}, "x-itemSchema": content.pop("itemSchema")}


def describe(app: FastAPI, permissions: dict[tuple[str, str], Permission]) -> Callable[[], dict[str, Any]]:
    """The replacement for app.openapi."""
    generate = app.openapi
    described: dict[str, Any] = {}

    def openapi() -> dict[str, Any]:
        if described:
            return described
        schema = generate()
        paths = {}
        for path, item in schema["paths"].items():
            for method, operation in item.items():
                # A route that was added after the server was made has no known permission.
                _complete(operation, method, path, permissions.get((method.upper(), path), Permission.PUBLIC))
            paths[path.removeprefix(BASE)] = item
        components = schema.setdefault("components", {}).setdefault("schemas", {})
        for name in REPLACED:
            components.pop(name, None)
        components["Problem"] = Problem.model_json_schema()
        info = {**schema["info"], "contact": CONTACT}
        described.update({**schema, "info": info, "servers": [{"url": BASE}], "paths": paths})
        return described

    return openapi
