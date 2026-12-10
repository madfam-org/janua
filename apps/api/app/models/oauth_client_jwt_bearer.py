"""The jwt-bearer binding of an OAuth client: its public keys and its one principal.

A client whose only grant is ``urn:ietf:params:oauth:grant-type:jwt-bearer``
(RFC 7523) holds no secret. It proves itself with an assertion signed by a
private key that never reaches Janua, and receives a person-shaped access token
for exactly ONE technical account. This table is that pairing: the client, the
account, and the public keys an assertion may be signed with. See
``services/jwt_bearer_grant.py`` and ``docs/jwt-bearer-grant.md``.

Why a table and not columns on ``oauth_clients``
------------------------------------------------
``OAuthClient`` is read on every token request. Columns there would make an
image that carries them fail every token request on a database where the
migration has not run (promotion runs no migrations). This table is read only
by the jwt-bearer grant and its admin routes, and a missing table refuses the
grant (fail closed) without touching any other flow. Same reasoning as
``user_primary_organizations`` (migration 022).

Shape
-----
- ``client_id`` is the primary key: one binding per client. CASCADE: a deleted
  client takes its binding with it.
- ``principal_user_id`` is UNIQUE: an account is the principal of at most one
  client. RESTRICT: the account cannot be deleted while a client still speaks
  for it; remove the binding (or the client) first.
- ``jwks`` is a JSON array of PUBLIC P-256 JWKs (at most two, so a rotation can
  overlap), each with a ``kid`` equal to its RFC 7638 thumbprint. Removing a key
  from the array revokes it at once. An empty array issues nothing.
- ``created_by`` is the platform admin who created the binding.

Kept in its own module, outside ``app/models/__init__.py``, so the hot model
file is untouched. It registers on ``Base.metadata`` wherever it is imported.
"""

from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import Column, DateTime, ForeignKey

from app.models import Base
from app.models.types import GUID as UUID
from app.models.types import JSON as JSONB

TABLE = "oauth_client_jwt_bearer_bindings"
PRINCIPAL_CONSTRAINT = "uq_oauth_client_jwt_bearer_bindings_principal_user_id"


class OAuthClientJwtBearerBinding(Base):
    """One jwt-bearer client, its technical principal and its public keys."""

    __tablename__ = TABLE
    __table_args__ = (
        sa.PrimaryKeyConstraint("client_id", name="pk_oauth_client_jwt_bearer_bindings"),
        sa.UniqueConstraint("principal_user_id", name=PRINCIPAL_CONSTRAINT),
    )

    client_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "oauth_clients.id",
            ondelete="CASCADE",
            name="fk_oauth_client_jwt_bearer_bindings_client_id_oauth_clients",
        ),
        nullable=False,
    )
    principal_user_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "users.id",
            ondelete="RESTRICT",
            name="fk_oauth_client_jwt_bearer_bindings_principal_user_id_users",
        ),
        nullable=False,
    )
    jwks = Column(JSONB, nullable=False, default=list)
    created_by = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "users.id",
            ondelete="RESTRICT",
            name="fk_oauth_client_jwt_bearer_bindings_created_by_users",
        ),
        nullable=False,
    )
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)


__all__ = ["PRINCIPAL_CONSTRAINT", "TABLE", "OAuthClientJwtBearerBinding"]
