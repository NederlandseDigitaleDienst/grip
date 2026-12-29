"""Every route declares the permission it requires. The server does not start with a route that has none."""

from dataclasses import dataclass

from fastapi import Depends, FastAPI, HTTPException
from fastapi.routing import APIRoute, iter_route_contexts

from grip.access import Permission, may_do
from grip.sessions import CurrentPerson, SignedIn


class UndeclaredRouteError(Exception):
    """A route does not say which permission it requires."""


@dataclass(frozen=True)
class Requires:
    permission: Permission

    def __call__(self, person: CurrentPerson) -> SignedIn:
        if self.permission is not Permission.OWN_SESSION and not may_do(person.role, self.permission):
            raise HTTPException(403, "Dit mag je niet zien of doen.")
        return person


@dataclass(frozen=True)
class Everyone:
    permission: Permission = Permission.PUBLIC

    def __call__(self) -> None:
        return None


PUBLIC = Depends(Everyone())


def declared_permissions(app: FastAPI) -> dict[tuple[str, str], Permission]:
    """The permission of every method and path, without the description of the API itself, which is public."""
    declared: dict[tuple[str, str], Permission] = {}
    for context in iter_route_contexts(app.routes):
        if context.path == app.openapi_url:
            continue
        route = context.original_route
        found = []
        if isinstance(route, APIRoute):
            calls = [dependency.call for dependency in route.dependant.dependencies]
            found = [call.permission for call in calls if isinstance(call, Requires | Everyone)]
        if len(found) != 1:
            raise UndeclaredRouteError(f"{context.path} declares {len(found)} permissions, and needs exactly one.")
        for method in context.methods or ():
            declared[(method, str(context.path))] = found[0]
    return declared
