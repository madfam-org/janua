"""Create oauth_client_jwt_bearer_bindings — keys and principal of a jwt-bearer client.

WHY. The RFC 7523 ``urn:ietf:params:oauth:grant-type:jwt-bearer`` grant
(`app/services/jwt_bearer_grant.py`, `docs/jwt-bearer-grant.md`) lets one
machine holding a P-256 private key obtain, with no browser and no secret, a
short-lived person-shaped token for exactly one technical account. The grant
needs to know, per client, which public keys may sign an assertion and which
account the client speaks for.

WHY A TABLE, NOT COLUMNS ON `oauth_clients`. `OAuthClient` is read on every
token request, so a column there would make any image that carries it fail
every token request on a database without the migration. This table is read
only by the jwt-bearer grant and its admin routes. Without it the grant refuses
(fail closed) and every other flow is unchanged, so the image and this
migration can ship in either order. Same reasoning as 022.

SHAPE. `client_id` PK -> oauth_clients ON DELETE CASCADE (one binding per
client); `principal_user_id` UNIQUE -> users ON DELETE RESTRICT (an account is
the principal of at most one client and cannot be deleted while bound);
`jwks` JSONB NOT NULL (an array of at most two PUBLIC P-256 JWKs);
`created_by` -> users ON DELETE RESTRICT; `created_at` / `updated_at`.

ADDITIVE. A new, empty table. No existing table, column, index or grant
changes.

DEPLOY NOTE (operator step, not automatic): promote runs no migrations. The
reviewed operator SQL is `docs/ops/sql/023_oauth_client_jwt_bearer.sql`,
object-for-object the same as this file (parity tested in
`tests/unit/test_oauth_client_jwt_bearer_postgres.py`).

RE-ENTRANT ON PURPOSE, like 016, 021 and 022: environments built with
`Base.metadata.create_all` already carry the table while `alembic_version`
reads an older revision.

Revision ID: 023_oauth_client_jwt_bearer
Revises: 022_user_primary_organization
Create Date: 2026-12-10
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# Keep revision ids <= 32 characters: `alembic_version.version_num` is
# VARCHAR(32). Enforced by tests/unit/test_alembic_revision_graph.py.
revision = "023_oauth_client_jwt_bearer"
down_revision = "022_user_primary_organization"
branch_labels = None
depends_on = None

TABLE = "oauth_client_jwt_bearer_bindings"


def upgrade() -> None:
    bind = op.get_bind()
    if TABLE in sa.inspect(bind).get_table_names():
        return
    op.create_table(
        TABLE,
        sa.Column(
            "client_id",
            sa.Uuid(),
            sa.ForeignKey(
                "oauth_clients.id",
                ondelete="CASCADE",
                name="fk_oauth_client_jwt_bearer_bindings_client_id_oauth_clients",
            ),
            nullable=False,
        ),
        sa.Column(
            "principal_user_id",
            sa.Uuid(),
            sa.ForeignKey(
                "users.id",
                ondelete="RESTRICT",
                name="fk_oauth_client_jwt_bearer_bindings_principal_user_id_users",
            ),
            nullable=False,
        ),
        sa.Column("jwks", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False),
        sa.Column(
            "created_by",
            sa.Uuid(),
            sa.ForeignKey(
                "users.id",
                ondelete="RESTRICT",
                name="fk_oauth_client_jwt_bearer_bindings_created_by_users",
            ),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("client_id", name="pk_oauth_client_jwt_bearer_bindings"),
        sa.UniqueConstraint(
            "principal_user_id", name="uq_oauth_client_jwt_bearer_bindings_principal_user_id"
        ),
    )


def downgrade() -> None:
    # Dropping the table removes every registered public key and principal
    # binding: every jwt-bearer client stops receiving tokens. The principal
    # accounts and the clients themselves stay.
    bind = op.get_bind()
    if TABLE in sa.inspect(bind).get_table_names():
        op.drop_table(TABLE)
