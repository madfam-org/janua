"""
Organization Members API Routes
Complete member lifecycle management endpoints
"""

from datetime import datetime
from typing import List, Optional
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import AliasChoices, BaseModel, EmailStr, Field
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from ...dependencies import get_current_user, get_db, get_redis
from ...models import AuditLog, Organization, OrganizationMember, Role, User
from ...services.organization_member_service import OrganizationMemberService
from ...services.rbac_service import RBACService
from ...services.role_service import reject_application_role_shape
from ...services.service_principal import is_service_principal


# Pydantic schemas
class MemberAddRequest(BaseModel):
    user_id: UUID
    role: str = "member"
    metadata: Optional[dict] = None


class MemberUpdateRoleRequest(BaseModel):
    # The SDKs, the dashboard and the API guide send `role`.
    new_role: str = Field(validation_alias=AliasChoices("new_role", "role"))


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


# An organization's own roles, lowest first. A role that is not here (one the
# organization named, or a text left by an older release) ranks below them all.
_ROLE_RANK = {"viewer": 0, "member": 1, "admin": 2, "owner": 3}


def _rank(role: Optional[str]) -> int:
    return _ROLE_RANK.get(role or "", -1)


async def _check_role_exists(db: Session, organization_id: UUID, role: str) -> None:
    """400 unless `role` is one of Janua's or one this organization created."""
    try:
        reject_application_role_shape(role)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if role in _ROLE_RANK:
        return
    known = await db.execute(
        select(Role.id).where(Role.organization_id == organization_id, Role.name == role).limit(1)
    )
    if known.first() is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="This organization has no such role"
        )


@router.put("/{user_id}/role", response_model=MemberResponse)
@router.patch("/{user_id}/role", response_model=MemberResponse)
async def update_member_role(
    organization_id: UUID,
    user_id: UUID,
    request: MemberUpdateRoleRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Change an active member's role.

    For the organization's owner and its active admins, the people who can
    invite. Nobody gives a role above their own or changes a member who ranks
    above them, and the owner keeps theirs until ownership is transferred.
    Everyone else gets one answer, whether or not the organization exists.

    Works on the request's async session, like the member list, and records the
    change in the audit log in the same transaction. The organization's row is
    locked, so two changes at once are checked one after the other.
    """
    organization = (
        await db.execute(
            select(Organization).where(Organization.id == organization_id).with_for_update()
        )
    ).scalar_one_or_none()

    actor_role = None
    if organization is not None:
        if organization.owner_id is not None and organization.owner_id == current_user.id:
            actor_role = "owner"
        else:
            actor_role = (
                await db.execute(
                    select(OrganizationMember.role)
                    .where(
                        OrganizationMember.organization_id == organization_id,
                        OrganizationMember.user_id == current_user.id,
                        OrganizationMember.role.in_(["admin", "owner"]),
                        OrganizationMember.status == "active",
                    )
                    .limit(1)
                )
            ).scalar_one_or_none()
    if actor_role is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Permission denied: users:update"
        )

    new_role = request.new_role
    await _check_role_exists(db, organization_id, new_role)
    if _rank(new_role) > _rank(actor_role):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Cannot assign role higher than your own"
        )

    member = (
        await db.execute(
            select(OrganizationMember)
            .where(
                OrganizationMember.organization_id == organization_id,
                OrganizationMember.user_id == user_id,
                OrganizationMember.status == "active",
            )
            .limit(1)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if member is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active member not found")

    old_role = member.role
    if new_role != old_role:
        if organization.owner_id == user_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot change owner's role"
            )
        if _rank(old_role) > _rank(actor_role):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cannot change the role of a member above your own",
            )
        if old_role == "owner" and organization.owner_id is None:
            another_owner = await db.execute(
                select(OrganizationMember.id)
                .where(
                    OrganizationMember.organization_id == organization_id,
                    OrganizationMember.user_id != user_id,
                    OrganizationMember.role == "owner",
                    OrganizationMember.status == "active",
                )
                .limit(1)
            )
            if another_owner.first() is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot demote the last owner"
                )

        member.role = new_role
        member.updated_at = datetime.utcnow()
        db.add(
            AuditLog(
                id=uuid4(),
                user_id=current_user.id,
                action="member.role_change",
                resource_type="organization_member",
                resource_id=member.id,
                details={
                    "organization_id": str(organization_id),
                    "target_user_id": str(user_id),
                    "old_role": old_role,
                    "new_role": new_role,
                },
            )
        )
        await db.commit()

    return (await _with_service_principal_flags([member], db))[0]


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
