"""Opt-in operator handoff for one reviewed Converge staff assignment."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.dependencies import require_human_platform_admin
from app.models import OrganizationMember, User, UserStatus
from app.models.app_role import format_app_role
from app.routers.v1.organization_app_roles import (
    get_live_member_app_role,
    grant_active_member_app_role,
)
from app.schemas.app_role import AppRoleGrantResponse

router = APIRouter(prefix="/converge/staff-bootstrap")
_APP = "converge"
_ROLE = "staff"


class BootstrapBinding(BaseModel):
    """The single exact tenant and principal approved for this operation."""

    model_config = ConfigDict(extra="forbid")

    organization_id: UUID
    user_id: UUID


class BootstrapReadback(AppRoleGrantResponse):
    granted_by: str | None = None


def _configured_binding() -> BootstrapBinding:
    try:
        return BootstrapBinding.model_validate_json(settings.CONVERGE_STAFF_BOOTSTRAP_BINDING or "")
    except ValidationError:
        raise HTTPException(
            status_code=404, detail="Converge staff bootstrap is unavailable"
        ) from None


async def _approved_membership(
    db: AsyncSession, binding: BootstrapBinding, *, lock: bool = False
) -> OrganizationMember:
    query = (
        select(OrganizationMember)
        .join(User, User.id == OrganizationMember.user_id)
        .where(
            OrganizationMember.organization_id == binding.organization_id,
            OrganizationMember.user_id == binding.user_id,
            OrganizationMember.status == "active",
            User.status == UserStatus.ACTIVE,
            User.email_verified.is_(True),
            User.is_service_account.is_(False),
        )
    )
    if lock:
        query = query.with_for_update(of=(OrganizationMember, User))
    membership = (await db.execute(query)).scalar_one_or_none()
    if membership is None:
        raise HTTPException(
            status_code=404, detail="Approved Converge staff membership is unavailable"
        )
    return membership


@router.get("", response_model=BootstrapReadback)
async def read_converge_staff_bootstrap(
    _operator: User = Depends(require_human_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> BootstrapReadback:
    binding = _configured_binding()
    target = await _approved_membership(db, binding)
    grant = await get_live_member_app_role(db, target.id, _APP, _ROLE)
    return BootstrapReadback(
        id=str(grant.id) if grant else None,
        organization_id=str(binding.organization_id),
        user_id=str(binding.user_id),
        app=_APP,
        role=_ROLE,
        claim_value=format_app_role(_APP, _ROLE),
        granted_at=grant.granted_at if grant else None,
        granted_by=grant.granted_by if grant else None,
        changed=False,
    )


@router.post("", response_model=AppRoleGrantResponse, status_code=status.HTTP_201_CREATED)
async def grant_converge_staff_bootstrap(
    confirmation: BootstrapBinding,
    response: Response,
    operator: User = Depends(require_human_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> AppRoleGrantResponse:
    binding = _configured_binding()
    if confirmation != binding:
        raise HTTPException(
            status_code=403, detail="Confirmation does not match the approved binding"
        )

    target = await _approved_membership(db, binding, lock=True)
    result = await grant_active_member_app_role(
        db, target, _APP, _ROLE, operator, via="admin.converge_staff_bootstrap.grant"
    )
    if not result.changed:
        response.status_code = status.HTTP_200_OK
    return result
