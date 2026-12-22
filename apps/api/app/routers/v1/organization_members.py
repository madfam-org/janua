"""
Organization Members API Routes
Complete member lifecycle management endpoints
"""

from datetime import datetime
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, EmailStr
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from ...dependencies import get_current_user, get_db, get_redis
from ...models import Organization, OrganizationMember, User
from ...services.organization_member_service import OrganizationMemberService
from ...services.rbac_service import RBACService
from ...services.service_principal import is_service_principal


# Pydantic schemas
class MemberAddRequest(BaseModel):
    user_id: UUID
    role: str = "member"
    metadata: Optional[dict] = None


class MemberUpdateRoleRequest(BaseModel):
    new_role: str


class InvitationCreateRequest(BaseModel):
    email: EmailStr
    role: str = "member"
    expires_in_days: int = 7


class InvitationAcceptRequest(BaseModel):
    token: str


class MemberResponse(BaseModel):
    id: UUID
    user_id: UUID
    organization_id: UUID
    role: str
    status: str
    # The column is a timestamp. Declared `str`, the response could never be
    # built from a membership row.
    joined_at: Optional[datetime] = None
    metadata: Optional[dict] = None
    # Is the member's identity a technical/service account rather than a
    # person? Sourced from `User.is_service_account`, not from the membership
    # row — being a service principal is a fact about the IDENTITY, true in
    # every org it belongs to, so one org cannot disagree with another about
    # it. Consuming apps use this to keep technical logins out of rosters and
    # assignee pickers. Optional so a caller reading a cached/older
    # serialization is unaffected.
    is_service_account: bool = False

    class Config:
        from_attributes = True


class InvitationResponse(BaseModel):
    id: UUID
    organization_id: UUID
    email: str
    role: str
    token: str
    status: str
    expires_at: str
    created_at: str

    class Config:
        from_attributes = True


# Create router
router = APIRouter(prefix="/organizations/{organization_id}/members", tags=["Organization Members"])


async def _require_org_read(db: Session, user: User, organization_id: UUID) -> None:
    """Admit a reader of an organization's member list, or raise 403.

    `org:read` is the permission every role carries, so the readers are the
    organization's owner, a member whose membership is active, and a platform
    admin. The check is made here, on the request's own async session, the way
    the organization routes do (`organizations/dependencies.py`).

    One answer for every refusal, an organization that does not exist included:
    a caller who may not read the list is not told whether there is one.
    """
    if getattr(user, "is_admin", False):
        return

    owner_id = (
        await db.execute(select(Organization.owner_id).where(Organization.id == organization_id))
    ).scalar_one_or_none()
    if owner_id is not None and owner_id == user.id:
        return

    membership = (
        await db.execute(
            select(OrganizationMember.id)
            .where(
                and_(
                    OrganizationMember.organization_id == organization_id,
                    OrganizationMember.user_id == user.id,
                    OrganizationMember.status == "active",
                )
            )
            .limit(1)
        )
    ).first()
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Permission denied: org:read"
        )


@router.get("", response_model=List[MemberResponse])
async def get_members(
    organization_id: UUID,
    include_removed: bool = Query(False, description="Include members who are not active"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get all organization members.

    Active memberships by default; `include_removed` adds every other state
    (suspended, removed). Oldest membership first, so the order is stable.

    Reads on the request's async session. It went through `RBACService` and
    `OrganizationMemberService` before, which are written for a synchronous
    session and raise on this one, so the route answered 500 to every caller.
    """
    await _require_org_read(db, current_user, organization_id)

    statement = select(OrganizationMember).where(
        OrganizationMember.organization_id == organization_id
    )
    if not include_removed:
        statement = statement.where(OrganizationMember.status == "active")
    statement = statement.order_by(OrganizationMember.joined_at, OrganizationMember.id)
    members = (await db.execute(statement)).scalars().all()

    # Enrich each membership with its identity's service-principal flag, read
    # from the `User` row on every request so an operator's change shows at once.
    return await _with_service_principal_flags(members, db)


async def _with_service_principal_flags(members, db) -> List[MemberResponse]:
    """Attach `is_service_account` to each membership from its `User` row.

    Tolerant by design: identities that cannot be resolved (a cached row whose
    user is gone) fall back to False — "person" — which is the pre-existing
    rendering, never a surprise disappearance from a roster.
    """
    # Built field by field. `from_attributes` would read `metadata` off the
    # model, and on a SQLAlchemy model that name is the table registry, not a
    # dictionary; a membership row carries no metadata of its own.
    responses = [
        MemberResponse(
            id=member.id,
            user_id=member.user_id,
            organization_id=member.organization_id,
            role=member.role,
            status=member.status,
            joined_at=member.joined_at,
        )
        for member in members
    ]
    user_ids = {r.user_id for r in responses}
    if not user_ids:
        return responses

    try:
        result = await db.execute(select(User).where(User.id.in_(user_ids)))
        by_id = {u.id: u for u in result.scalars().all()}
    except Exception:
        # Never fail a roster read on this enrichment; degrade to "person".
        return responses

    for response in responses:
        response.is_service_account = is_service_principal(by_id.get(response.user_id))
    return responses


@router.post("/add", response_model=MemberResponse)
async def add_member(
    organization_id: UUID,
    request: MemberAddRequest,
    db: Session = Depends(get_db),
    redis=Depends(get_redis),
    current_user: User = Depends(get_current_user),
):
    """Add a new member to organization"""
    # Check permissions
    rbac = RBACService(db, redis)
    await rbac.enforce_permission(current_user.id, organization_id, "users:create")

    service = OrganizationMemberService(db, redis)
    member = await service.add_member(
        organization_id=organization_id,
        user_id=request.user_id,
        role=request.role,
        invited_by=current_user.id,
        metadata=request.metadata,
    )

    return member


@router.delete("/{user_id}")
async def remove_member(
    organization_id: UUID,
    user_id: UUID,
    db: Session = Depends(get_db),
    redis=Depends(get_redis),
    current_user: User = Depends(get_current_user),
):
    """Remove member from organization"""
    # Check permissions
    rbac = RBACService(db, redis)
    await rbac.enforce_permission(current_user.id, organization_id, "users:delete")

    # Prevent self-removal
    if user_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot remove yourself from organization",
        )

    service = OrganizationMemberService(db, redis)
    await service.remove_member(
        organization_id=organization_id, user_id=user_id, removed_by=current_user.id
    )

    return {"message": "Member removed successfully"}


@router.patch("/{user_id}/role", response_model=MemberResponse)
async def update_member_role(
    organization_id: UUID,
    user_id: UUID,
    request: MemberUpdateRoleRequest,
    db: Session = Depends(get_db),
    redis=Depends(get_redis),
    current_user: User = Depends(get_current_user),
):
    """Update member's role"""
    # Check permissions
    rbac = RBACService(db, redis)
    await rbac.enforce_permission(current_user.id, organization_id, "users:update")

    # Check if user has permission to assign this role
    current_role = await rbac.get_user_role(current_user.id, organization_id)
    if not rbac.has_higher_role(current_role, request.new_role):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Cannot assign role higher than your own"
        )

    service = OrganizationMemberService(db, redis)
    member = await service.update_member_role(
        organization_id=organization_id,
        user_id=user_id,
        new_role=request.new_role,
        updated_by=current_user.id,
    )

    return member


@router.post("/invitations", response_model=InvitationResponse)
async def create_invitation(
    organization_id: UUID,
    request: InvitationCreateRequest,
    db: Session = Depends(get_db),
    redis=Depends(get_redis),
    current_user: User = Depends(get_current_user),
):
    """Create invitation for new member"""
    # Check permissions
    rbac = RBACService(db, redis)
    await rbac.enforce_permission(current_user.id, organization_id, "users:invite")

    # Check if user can invite with this role
    current_role = await rbac.get_user_role(current_user.id, organization_id)
    if not rbac.has_higher_role(current_role, request.role):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot invite with role higher than your own",
        )

    service = OrganizationMemberService(db, redis)
    invitation = await service.create_invitation(
        organization_id=organization_id,
        email=request.email,
        role=request.role,
        invited_by=current_user.id,
        expires_in_days=request.expires_in_days,
    )

    return invitation


@router.post("/invitations/accept", response_model=MemberResponse)
async def accept_invitation(
    request: InvitationAcceptRequest,
    db: Session = Depends(get_db),
    redis=Depends(get_redis),
    current_user: User = Depends(get_current_user),
):
    """Accept invitation and become member"""
    service = OrganizationMemberService(db, redis)
    member = await service.accept_invitation(token=request.token, user_id=current_user.id)

    return member


@router.get("/check-permission")
async def check_permission(
    organization_id: UUID,
    permission: str = Query(..., description="Permission to check"),
    db: Session = Depends(get_db),
    redis=Depends(get_redis),
    current_user: User = Depends(get_current_user),
):
    """Check if current user has specific permission"""
    service = OrganizationMemberService(db, redis)
    has_permission = await service.has_permission(
        user_id=current_user.id, organization_id=organization_id, required_role=permission
    )

    return {"has_permission": has_permission, "permission": permission}
