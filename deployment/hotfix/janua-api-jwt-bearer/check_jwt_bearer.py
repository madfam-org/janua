"""Run inside a janua-api image by the row 19 hotfix workflow (stdin of `python -`).

Prints one line, ``SNAPSHOT={json}``, that the workflow takes from the base
(row 18) and from the hotfix and then compares on the runner with
``python3 check_jwt_bearer.py --compare base.txt new.txt`` (standard library
only, so the compare needs no image):

- ``grants``: discovery's ``grant_types_supported`` (the document both
  well-known paths serve, ``core/oauth_metadata.authorization_server_metadata``);
- ``discovery_rest``: a digest of every other discovery field;
- ``routes``: every registered route as ``METHOD path``;
- ``unknown_grant``: what the token endpoint answers an unsupported grant type
  with no credentials, and whether it touched the database or Redis;
- ``garbage_assertion``: on an image that serves the jwt-bearer grant, what
  the token endpoint answers a garbage assertion, and whether it touched the
  database or Redis (it must not: no audit row, no rate-limit counter);
- ``missing_table``: on that image, what the grant's binding read does when the
  database has no ``oauth_client_jwt_bearer_bindings`` table (migration 023
  not applied): it must refuse, never raise past the grant.

Importing ``app.main`` imports the whole application, so a snapshot also
proves the image starts its Python side: an import error fails the run.
Nothing listens on the database or Redis URLs the workflow passes, and every
probe here replaces both with sentinels.
"""

from __future__ import annotations

import hashlib
import json
import sys

JWT_BEARER = "urn:ietf:params:oauth:grant-type:jwt-bearer"
#: The routes the row adds (routers/v1/oauth_client_jwt_bearer.py), and no other.
ADDED_ROUTES = {
    "GET /api/v1/oauth/clients/{client_id}/jwt-bearer",
    "PUT /api/v1/oauth/clients/{client_id}/jwt-bearer",
    "DELETE /api/v1/oauth/clients/{client_id}/jwt-bearer/keys/{kid}",
}
REFUSED = "invalid_grant: assertion refused"


class _Sentinel:
    """Stands in for the database session or Redis; records any use and fails it."""

    def __init__(self, uses: list, name: str):
        self._uses = uses
        self._name = name

    def __getattr__(self, attribute):
        self._uses.append(f"{self._name}.{attribute}")
        raise RuntimeError(f"{self._name} touched: {attribute}")


def _routes(app) -> list:
    """Every registered route as `METHOD path` (row 14's walker: FastAPI 0.16x
    keeps included routers as lazy entries without a path)."""
    routes = set()

    def walk(entries, prefix=""):
        for route in entries:
            path = getattr(route, "path", None)
            context = getattr(route, "include_context", None)
            if path is None and context is not None:
                walk(context.included_router.routes, prefix + context.prefix)
                continue
            if path is None:
                routes.add(f"? {type(route).__name__}")
                continue
            for method in sorted(getattr(route, "methods", None) or ()) or (
                type(route).__name__,
            ):
                routes.add(f"{method} {prefix}{path}")

    walk(app.routes)
    return sorted(routes)


async def _post_token(form: dict) -> dict:
    import httpx
    from fastapi import FastAPI

    from app.core.database import get_db
    from app.routers.v1 import oauth_provider_shared
    from app.routers.v1.oauth_provider import router

    uses: list = []
    probe = FastAPI()
    probe.include_router(router, prefix="/api/v1")
    probe.dependency_overrides[get_db] = lambda: _Sentinel(uses, "db")
    probe.dependency_overrides[oauth_provider_shared.get_redis] = lambda: _Sentinel(
        uses, "redis"
    )
    transport = httpx.ASGITransport(app=probe, raise_app_exceptions=False)
    async with httpx.AsyncClient(
        transport=transport, base_url="https://fixture.invalid"
    ) as http:
        reply = await http.post("/api/v1/oauth/token", data=form)
    try:
        body = reply.json()
    except ValueError:
        body = {"text": reply.text[:200]}
    detail = body.get("detail") if isinstance(body, dict) else None
    return {"status": reply.status_code, "detail": detail, "touched": sorted(set(uses))}


async def _missing_table() -> str:
    """The grant's binding read on a database without migration 023."""
    from sqlalchemy.exc import ProgrammingError

    from app.routers.v1 import oauth_provider_jwt_bearer as grant
    from app.services import jwt_bearer_grant

    class _Nested:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False  # the savepoint rolls back; the exception propagates

    class _NoTable:
        def begin_nested(self):
            return _Nested()

        async def execute(self, *args, **kwargs):
            raise ProgrammingError(
                "SELECT ... FROM oauth_client_jwt_bearer_bindings",
                {},
                Exception('relation "oauth_client_jwt_bearer_bindings" does not exist'),
            )

    class _Client:
        id = "00000000-0000-0000-0000-000000000000"

    try:
        await grant._jwt_bearer_binding(_NoTable(), _Client())
    except jwt_bearer_grant.JwtBearerRefusal as refusal:
        return f"refused:{refusal.reason}"
    except Exception as exc:  # noqa: BLE001 - recorded, and the compare refuses it
        return f"raised:{type(exc).__name__}"
    return "returned"


def snapshot() -> dict:
    import asyncio

    import app.main as application  # the whole application imports
    from app.core.oauth_metadata import authorization_server_metadata

    metadata = authorization_server_metadata()
    grants = list(metadata.get("grant_types_supported") or [])
    rest = {k: v for k, v in metadata.items() if k != "grant_types_supported"}
    result = {
        "grants": grants,
        "discovery_rest": hashlib.sha256(
            json.dumps(rest, sort_keys=True, default=str).encode()
        ).hexdigest(),
        "routes": _routes(application.app),
        "unknown_grant": asyncio.run(
            _post_token({"grant_type": "urn:example:not-a-grant"})
        ),
        "garbage_assertion": None,
        "missing_table": None,
    }
    if JWT_BEARER in grants:
        result["garbage_assertion"] = asyncio.run(
            _post_token({"grant_type": JWT_BEARER, "assertion": "garbage"})
        )
        result["missing_table"] = asyncio.run(_missing_table())
    return result


def compare(base: dict, new: dict) -> list:
    """(ok, message) for every rule the hotfix must meet against its base."""
    results = []

    def rule(ok, message):
        results.append((bool(ok), message))

    rule(
        JWT_BEARER not in base["grants"], "the base does not serve the jwt-bearer grant"
    )
    rule(
        new["grants"] == base["grants"] + [JWT_BEARER],
        f"discovery gains exactly the jwt-bearer grant: {base['grants']} -> {new['grants']}",
    )
    rule(
        new["discovery_rest"] == base["discovery_rest"],
        "every other discovery field is unchanged",
    )
    base_routes, new_routes = set(base["routes"]), set(new["routes"])
    rule(
        len(base_routes) > 300,
        f"the base registers its full route table ({len(base_routes)})",
    )
    rule(
        not base_routes - new_routes,
        f"no route disappears: {sorted(base_routes - new_routes)}",
    )
    rule(
        new_routes - base_routes == ADDED_ROUTES,
        f"the routes added are exactly the jwt-bearer admin routes: {sorted(new_routes - base_routes)}",
    )
    rule(
        new["unknown_grant"] == base["unknown_grant"],
        f"an unsupported grant gets the base's answer: {base['unknown_grant']} -> {new['unknown_grant']}",
    )
    garbage = new.get("garbage_assertion") or {}
    rule(
        garbage.get("status") == 400 and garbage.get("detail") == REFUSED,
        f"a garbage assertion is refused with 400 {REFUSED!r}: {garbage}",
    )
    rule(
        garbage.get("touched") == [],
        f"a garbage assertion touches neither the database nor Redis: {garbage}",
    )
    rule(
        new.get("missing_table") == "refused:binding_unavailable",
        f"without migration 023 the grant refuses (binding_unavailable): {new.get('missing_table')}",
    )
    return results


def _load(path: str) -> dict:
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            if line.startswith("SNAPSHOT="):
                return json.loads(line[len("SNAPSHOT=") :])
    raise SystemExit(f"{path}: no SNAPSHOT= line")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--compare":
        outcomes = compare(_load(sys.argv[2]), _load(sys.argv[3]))
        for ok, message in outcomes:
            print(("ok   " if ok else "FAIL ") + message)
        raise SystemExit(0 if all(ok for ok, _ in outcomes) else 1)
    print("SNAPSHOT=" + json.dumps(snapshot(), sort_keys=True))
