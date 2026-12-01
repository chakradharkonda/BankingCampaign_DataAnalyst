"""System Administrator Role & Permission Management service."""

from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session, joinedload

from app.core.permissions import ROLE_SYSTEM_ADMIN
from app.models.role import Permission, Role, RolePermission
from app.services.activity_service import log_activity


def list_roles_with_permissions(db: Session) -> List[Dict[str, Any]]:
    """Return all roles and their assigned permission codes."""
    roles = (
        db.query(Role)
        .options(joinedload(Role.role_permissions).joinedload(RolePermission.permission))
        .order_by(Role.id.asc())
        .all()
    )
    return [
        {
            "id": r.id,
            "name": r.name,
            "description": r.description,
            "is_system_role": r.is_system_role,
            "permissions": sorted(
                rp.permission.code for rp in r.role_permissions if rp.permission is not None
            ),
        }
        for r in roles
    ]


def list_all_permissions(db: Session) -> List[Permission]:
    """Return all 29 canonical permissions."""
    return db.query(Permission).order_by(Permission.module.asc(), Permission.code.asc()).all()


def update_role_permissions(
    db: Session,
    role_id: int,
    permission_codes: List[str],
    admin_id: int,
) -> Optional[Dict[str, Any]]:
    """Replace permissions assigned to a role; changes apply immediately on next request."""
    role = db.query(Role).filter(Role.id == role_id).first()
    if not role:
        return None

    requested = set(permission_codes)
    if role.name == ROLE_SYSTEM_ADMIN and "roles.manage" not in requested:
        raise ValueError("Cannot remove 'roles.manage' from System Administrator.")

    perms = db.query(Permission).filter(Permission.code.in_(requested)).all()
    found_codes = {p.code for p in perms}
    unknown = sorted(requested - found_codes)
    if unknown:
        raise ValueError(f"Unknown permission codes: {', '.join(unknown)}")

    db.query(RolePermission).filter(RolePermission.role_id == role.id).delete()
    for perm in perms:
        db.add(RolePermission(role_id=role.id, permission_id=perm.id))

    db.commit()
    log_activity(
        db,
        user_id=admin_id,
        action="ROLE_PERMISSIONS_UPDATE",
        module="roles",
        description=f"Updated permissions for role '{role.name}' ({len(perms)} permissions).",
    )
    roles = list_roles_with_permissions(db)
    return next((r for r in roles if r["id"] == role.id), None)
