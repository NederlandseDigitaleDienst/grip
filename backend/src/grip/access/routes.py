"""Every route declares the permission it requires. The server does not start with a route that has none."""

from dataclasses import dataclass

from fastapi import Depends, FastAPI, WebSocket, WebSocketException
from fastapi.routing import APIRoute, APIWebSocketRoute, iter_route_contexts
from sqlalchemy.orm import Session

from grip.access import Permission
from grip.sessions import CurrentPerson, SignedIn, signed_in


class UndeclaredRouteError(Exception):
    """A route does not say which permission it requires."""


@dataclass(frozen=True)
class Requires:
    permission: Permission

    def __call__(self, person: CurrentPerson) -> SignedIn:
        if self.permission is not Permission.OWN_SESSION:
            person.acts_as(self.permission)
        return person


@dataclass(frozen=True)
class RequiresOnSocket:
    """The same for a WebSocket. It stays open, so it cannot keep the connection to the database of a request."""

    permission: Permission

    def __call__(self, socket: WebSocket) -> SignedIn:
        # A browser opens a WebSocket for any site and says for which. A client that says nothing is refused too.
        host = socket.headers.get("host")
        # Whoever is on the same network can make a page without https.
        schemes = ("https",) if socket.app.state.settings.secure_cookie else ("https", "http")
        if socket.headers.get("origin") not in [f"{scheme}://{host}" for scheme in schemes]:
            raise WebSocketException(1008)
        with Session(socket.app.state.engine) as database:
            return self.check(socket, database)

    def check(self, socket: WebSocket, database: Session) -> SignedIn:
        """Whether this person may still, for while it is open."""
        return Requires(self.permission)(signed_in(socket, database))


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
        if isinstance(route, APIRoute | APIWebSocketRoute):
            calls = [dependency.call for dependency in route.dependant.dependencies]
            kinds = Requires | Everyone if isinstance(route, APIRoute) else RequiresOnSocket
            found = [call.permission for call in calls if isinstance(call, kinds)]
        if len(found) != 1:
            raise UndeclaredRouteError(f"{context.path} declares {len(found)} permissions, and needs exactly one.")
        for method in ("WEBSOCKET",) if isinstance(route, APIWebSocketRoute) else context.methods or ():
            declared[(method, str(context.path))] = found[0]
    return declared
