"""Role & Permission Management endpoints (/api/roles/*)."""

from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_permission
from app.database import get_db
from app.models.user import User
from app.schemas.admin import PermissionOut, RoleOut, RolePermissionsUpdate
from app.services.role_service import (
    list_all_permissions,
    list_roles_with_permissions,
    update_role_permissions,
)

router = APIRouter(prefix="/api/roles", tags=["Roles"])


@router.get("", response_model=List[RoleOut], summary="List all roles and assigned permissions")
def get_roles(
    current_user: User = Depends(require_permission("roles.manage")),
    db: Session = Depends(get_db),
):
    return [RoleOut(**r) for r in list_roles_with_permissions(db)]


@router.get("/permissions", response_model=List[PermissionOut], summary="List all 29 available permissions")
def get_permissions(
    current_user: User = Depends(require_permission("roles.manage")),
    db: Session = Depends(get_db),
):
    perms = list_all_permissions(db)
    return [
        PermissionOut(id=p.id, code=p.code, module=p.module, description=p.description)
        for p in perms
    ]


@router.put("/{role_id}/permissions", response_model=RoleOut, summary="Update permissions for a role")
def set_role_permissions(
    role_id: int,
    payload: RolePermissionsUpdate,
    current_user: User = Depends(require_permission("roles.manage")),
    db: Session = Depends(get_db),
):
    try:
        updated = update_role_permissions(db, role_id, payload.permission_codes, admin_id=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Role not found.")
    return RoleOut(**updated)
