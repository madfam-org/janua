"""PostgreSQL parity for 023: reviewed operator SQL vs alembic, replay, foreign keys.

`docs/ops/sql/023_oauth_client_jwt_bearer.sql` is what an operator applies by
hand (promote runs no migrations). It must produce the same catalog as
`alembic upgrade` of revision 023, be safe to run twice, refuse a database at
the wrong revision, grant the app role no DELETE, cascade when a client is
deleted, and refuse deleting an account a client still speaks for.

The availability half (an image with this code on a database WITHOUT the table
refuses the jwt-bearer grant and nothing else) is pinned against SQLite in
tests/unit/routers/test_oauth_jwt_bearer_grant.py.
"""

import os
import uuid
from pathlib import Path

import pytest

from tests.unit.test_migration_reentrancy import (
    URL_ENV_VAR,
    _alembic,
    _postgres_url,
    _psql,
    _with_database,
)

pytestmark = pytest.mark.database
PARENT = "022_user_primary_organization"
HEAD = "023_oauth_client_jwt_bearer"
SQL = Path(__file__).resolve().parents[4] / "docs/ops/sql/023_oauth_client_jwt_bearer.sql"


def ok(result):
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
    return result.stdout.strip()


def operator_sql() -> str:
    # psql meta-commands (`\set ON_ERROR_STOP on`) are not SQL; the driver
    # stops on the first error anyway.
    return "\n".join(
        line for line in SQL.read_text().splitlines() if not line.lstrip().startswith("\\")
    )


@pytest.fixture(scope="module")
def databases():
    base = _postgres_url()
    if base is None:
        if os.environ.get("CI") or os.environ.get("JANUA_REQUIRE_LOCAL_PG_TESTS"):
            pytest.fail(f"{URL_ENV_VAR} must reach the isolated PostgreSQL service")
        pytest.skip(f"{URL_ENV_VAR} is not configured locally")
    ok(
        _psql(
            "DO $$ BEGIN "
            "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'enclii') "
            "THEN CREATE ROLE enclii NOLOGIN; END IF; "
            "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'janua') "
            "THEN CREATE ROLE janua NOLOGIN; END IF; "
            "END $$",
            base,
            autocommit=True,
        )
    )
    names = {key: f"janua_jwt_bearer_{key}_{uuid.uuid4().hex[:10]}" for key in ["head", "hand"]}
    created = []
    try:
        for name in names.values():
            ok(_psql(f'CREATE DATABASE "{name}"', base, autocommit=True))
            created.append(name)
        urls = {key: _with_database(base, name) for key, name in names.items()}
        for url in urls.values():
            ok(_alembic(["upgrade", PARENT], url))
        # Production shape for the hand-applied side: the migration role runs
        # the DDL under SET LOCAL ROLE and owns what it creates.
        ok(
            _psql(
                "GRANT CREATE, USAGE ON SCHEMA public TO enclii; "
                "GRANT SELECT, UPDATE ON alembic_version TO enclii; "
                "GRANT REFERENCES ON oauth_clients, users TO enclii",
                urls["hand"],
            )
        )
        yield urls
    finally:
        for name in created:
            _psql(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)', base, autocommit=True)


def catalog(url):
    table = "oauth_client_jwt_bearer_bindings"
    return {
        "columns": ok(
            _psql(
                "SELECT column_name, data_type, character_maximum_length, is_nullable, "
                "coalesce(column_default, '') FROM information_schema.columns "
                f"WHERE table_schema = 'public' AND table_name = '{table}' ORDER BY column_name",
                url,
            )
        ),
        "constraints": ok(
            _psql(
                "SELECT conname, contype, convalidated, pg_get_constraintdef(oid) "
                f"FROM pg_constraint WHERE conrelid = 'public.{table}'::regclass "
                "ORDER BY conname",
                url,
            )
        ),
        "indexes": ok(
            _psql(
                "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' "
                f"AND tablename = '{table}' ORDER BY indexname",
                url,
            )
        ),
    }


def test_operator_sql_matches_alembic_and_replays_cleanly(databases):
    head, hand = databases["head"], databases["hand"]
    ok(_alembic(["upgrade", HEAD], head))

    ok(_psql(operator_sql(), hand, autocommit=True))
    assert catalog(head) == catalog(hand)

    before = catalog(hand)
    ok(_psql(operator_sql(), hand, autocommit=True))
    assert catalog(hand) == before
    assert ok(_psql("SELECT version_num FROM alembic_version", hand)) == HEAD
    assert (
        "FOREIGN KEY (client_id) REFERENCES oauth_clients(id) ON DELETE CASCADE"
        in before["constraints"]
    )
    assert (
        "FOREIGN KEY (principal_user_id) REFERENCES users(id) ON DELETE RESTRICT"
        in before["constraints"]
    )
    assert "UNIQUE (principal_user_id)" in before["constraints"]
    assert (
        ok(
            _psql(
                "SELECT tableowner FROM pg_tables WHERE tablename = 'oauth_client_jwt_bearer_bindings'",
                hand,
            )
        )
        == "enclii"
    )
    privileges = ok(
        _psql(
            "SELECT has_table_privilege('janua', 'oauth_client_jwt_bearer_bindings', 'SELECT'), "
            "has_table_privilege('janua', 'oauth_client_jwt_bearer_bindings', 'INSERT'), "
            "has_table_privilege('janua', 'oauth_client_jwt_bearer_bindings', 'UPDATE'), "
            "has_table_privilege('janua', 'oauth_client_jwt_bearer_bindings', 'DELETE')",
            hand,
        )
    )
    # `janua` is the CI service's superuser, so these read True there; the
    # grant itself is checked by name below, which a superuser does not mask.
    assert privileges.split("\t")[:3] == ["True", "True", "True"]
    grants = ok(
        _psql(
            "SELECT privilege_type FROM information_schema.role_table_grants "
            "WHERE table_name = 'oauth_client_jwt_bearer_bindings' AND grantee = 'janua' "
            "ORDER BY 1",
            hand,
        )
    )
    assert grants.splitlines() == ["INSERT", "SELECT", "UPDATE"]


def test_operator_sql_refuses_a_database_at_the_wrong_revision(databases):
    hand = databases["hand"]
    ok(_psql(operator_sql(), hand, autocommit=True))
    ok(_psql("UPDATE alembic_version SET version_num = '021_map_email_traceability'", hand))
    try:
        refused = _psql(operator_sql(), hand, autocommit=True)
        assert refused.returncode != 0
        assert "expected alembic_version" in refused.stderr
        assert (
            ok(_psql("SELECT version_num FROM alembic_version", hand))
            == "021_map_email_traceability"
        )
    finally:
        ok(_psql(f"UPDATE alembic_version SET version_num = '{HEAD}'", hand))


def _seed_binding(url) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    admin, principal, client = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    ok(
        _psql(
            "INSERT INTO users (id, email, is_service_account) VALUES "
            f"('{admin}', 'admin-{admin.hex[:8]}@example.com', false), "
            f"('{principal}', 'principal-{principal.hex[:8]}@example.invalid', true); "
            "INSERT INTO oauth_clients (id, created_by, client_id, client_secret_hash, "
            "client_secret_prefix, name) "
            f"VALUES ('{client}', '{admin}', 'jnc_{client.hex[:16]}', 'x', 'x', 'c-{client.hex[:8]}'); "
            "INSERT INTO oauth_client_jwt_bearer_bindings "
            "(client_id, principal_user_id, jwks, created_by, created_at, updated_at) "
            f"VALUES ('{client}', '{principal}', '[]'::jsonb, '{admin}', now(), now())",
            url,
        )
    )
    return admin, principal, client


def test_foreign_keys_cascade_from_the_client_and_protect_the_principal(databases):
    head = databases["head"]
    ok(_alembic(["upgrade", HEAD], head))
    admin, principal, client = _seed_binding(head)

    # An account is the principal of at most one client.
    other = uuid.uuid4()
    ok(
        _psql(
            "INSERT INTO oauth_clients (id, created_by, client_id, client_secret_hash, "
            "client_secret_prefix, name) "
            f"VALUES ('{other}', '{admin}', 'jnc_{other.hex[:16]}', 'x', 'x', 'c-{other.hex[:8]}')",
            head,
        )
    )
    second = _psql(
        "INSERT INTO oauth_client_jwt_bearer_bindings "
        "(client_id, principal_user_id, jwks, created_by, created_at, updated_at) "
        f"VALUES ('{other}', '{principal}', '[]'::jsonb, '{admin}', now(), now())",
        head,
    )
    assert second.returncode != 0 and "unique" in second.stderr.lower()

    # The principal cannot be deleted while a client speaks for it.
    bound = _psql(f"DELETE FROM users WHERE id = '{principal}'", head)
    assert bound.returncode != 0 and "foreign key" in bound.stderr.lower()

    # Deleting the client removes its binding; the account can then go.
    ok(_psql(f"DELETE FROM oauth_clients WHERE id = '{client}'", head))
    assert (
        ok(
            _psql(
                f"SELECT count(*) FROM oauth_client_jwt_bearer_bindings WHERE client_id = '{client}'",
                head,
            )
        )
        == "0"
    )
    ok(_psql(f"DELETE FROM users WHERE id = '{principal}'", head))


def test_downgrade_removes_it_and_upgrade_is_reentrant(databases):
    head = databases["head"]
    ok(_alembic(["upgrade", HEAD], head))
    ok(_alembic(["downgrade", PARENT], head))
    assert (
        ok(_psql("SELECT to_regclass('public.oauth_client_jwt_bearer_bindings') IS NULL", head))
        == "True"
    )
    ok(_alembic(["upgrade", HEAD], head))
    # Stamped back with the objects present: upgrade must skip, not collide.
    ok(_alembic(["stamp", PARENT], head))
    ok(_alembic(["upgrade", HEAD], head))
    assert ok(_psql("SELECT version_num FROM alembic_version", head)) == HEAD
