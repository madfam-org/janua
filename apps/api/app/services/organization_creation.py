"""Creating an organization: the one writer both creation paths share.

`POST /api/v1/organizations` (`routers/v1/organizations/core.py`) and the hosted
page `GET|POST /api/v1/auth/organization/new` (`auth/hosted_organization.py`)
create an organization the same way: the organization row, then the creator's
ACTIVE ``admin`` membership, in ONE commit. Neither half can land without the
other. The hosted path also stages its ``org.create`` audit row on the same
session, so the audit record commits with the organization or not at all.

Only Janua creates organizations (owner ruling V14, 2026-11-15): products send a
person without one to the hosted page instead of creating their own.
"""

from __future__ import annotations

import re
import secrets
import unicodedata
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog, Organization, OrganizationMember, User

#: The role the creator holds in a new organization (unchanged since the router
#: wrote it inline).
CREATOR_ROLE = "admin"

#: Audit action for a created organization (matches AuditEventType.ORG_CREATE).
ORG_CREATE_ACTION = "org.create"

_SLUG_MAX = 100
_USER_AGENT_MAX = 512
_SLUG_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def slug_from_name(name: str) -> str:
    """A URL-safe slug for a display name, within the API's slug rules.

    Same shape as the dashboard's sign-up step (lowercase, runs of anything but
    ``a-z0-9`` become one ``-``, trimmed, at most 100 characters), with accents
    folded first so «Café Niño» is ``cafe-nino`` rather than ``caf-ni-o``.
    Returns ``""`` when nothing usable is left; the caller refuses that.
    """
    folded = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    slug = _SLUG_NON_ALNUM.sub("-", folded.lower()).strip("-")
    return slug[:_SLUG_MAX].strip("-")


async def slug_is_taken(db: AsyncSession, slug: str) -> bool:
    """True when an organization already uses ``slug`` (the same read as
    ``organizations.dependencies.validate_unique_slug``)."""
    result = await db.execute(select(Organization.id).where(Organization.slug == slug).limit(1))
    return result.scalar_one_or_none() is not None


async def available_slug(db: AsyncSession, base: str, *, attempts: int = 5) -> Optional[str]:
    """``base`` when free, else ``base-<4 hex>``; None after ``attempts`` collisions.

    The suffix keeps a common name («Acme») from blocking a buyer whose company
    shares it. Uniqueness is still enforced by the database at commit.
    """
    if not base:
        return None
    if not await slug_is_taken(db, base):
        return base
    stem = base[: _SLUG_MAX - 5].strip("-")
    for _ in range(max(0, attempts)):
        candidate = f"{stem}-{secrets.token_hex(2)}"
        if not await slug_is_taken(db, candidate):
            return candidate
    return None


class AlreadyHasOrganization(Exception):
    """The creator gained an active membership before this creation committed."""


async def create_organization_with_admin(
    db: AsyncSession,
    *,
    creator: User,
    name: str,
    slug: str,
    description: Optional[str] = None,
    billing_email: Optional[str] = None,
    audit_details: Optional[dict[str, Any]] = None,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
    require_no_membership: bool = False,
) -> Organization:
    """Create the organization and the creator's active admin membership.

    One commit; on any failure the session is rolled back and the error raised.
    ``audit_details`` (never secrets, never the person's email) stages an
    ``org.create`` row in ``audit_logs`` inside the same commit, with the
    request's ``ip_address`` and ``user_agent``.

    The creator's ``users`` row is locked (``SELECT … FOR UPDATE``) first, so
    two creations for one person, from either path, run one after the other.
    With ``require_no_membership`` (the hosted page) the membership check is
    repeated under that lock and ``AlreadyHasOrganization`` is raised, after a
    rollback, when one exists: a person never ends up with two memberships
    from two concurrent hosted submits.
    """
    try:
        await db.execute(select(User.id).where(User.id == creator.id).with_for_update())
        if require_no_membership and await has_active_membership(db, creator):
            raise AlreadyHasOrganization()
    except Exception:
        await db.rollback()
        raise
    org = Organization(
        name=name,
        slug=slug,
        description=description,
        owner_id=creator.id,
        billing_email=billing_email or creator.email,
        billing_plan="free",
        settings={},
        org_metadata={},
    )
    db.add(org)
    try:
        await db.flush()
        # Creation and the creator's active membership share one native commit.
        db.add(
            OrganizationMember(
                organization_id=org.id,
                user_id=creator.id,
                role=CREATOR_ROLE,
                status="active",
                joined_at=datetime.utcnow(),
            )
        )
        if audit_details is not None:
            db.add(
                AuditLog(
                    user_id=creator.id,
                    action=ORG_CREATE_ACTION,
                    resource_type="organization",
                    resource_id=org.id,
                    details={"organization_id": str(org.id), **audit_details},
                    ip_address=ip_address,
                    user_agent=(user_agent or None) and user_agent[:_USER_AGENT_MAX],
                )
            )
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    await db.refresh(org)
    return org


async def has_active_membership(db: AsyncSession, user: User) -> bool:
    """True when the person already holds an ACTIVE membership somewhere.

    The same membership set the token's organization claims are built from
    (`org_claims_service.get_user_org_claims`).
    """
    result = await db.execute(
        select(OrganizationMember.id)
        .where(
            OrganizationMember.user_id == user.id,
            OrganizationMember.status == "active",
        )
        .limit(1)
    )
    return result.scalar_one_or_none() is not None
