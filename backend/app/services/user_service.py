"""System Administrator User Management service."""

from typing import Any, Dict, Optional
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.core.security import hash_password
from app.models.role import Role
from app.models.user import User
from app.schemas.admin import AdminUserCreate, AdminUserUpdate
from app.services.activity_service import log_activity


def _serialize_user(u: User) -> Dict[str, Any]:
    return {
        "id": u.id,
        "full_name": u.full_name,
        "email": u.email,
        "role_id": u.role_id,
        "role_name": u.role.name if u.role else "Unknown",
        "is_active": u.is_active,
        "last_login": u.last_login,
        "created_at": u.created_at,
        "updated_at": u.updated_at,
    }


def list_users_admin(
    db: Session,
    limit: int = 50,
    offset: int = 0,
    search: Optional[str] = None,
    role_id: Optional[int] = None,
    is_active: Optional[bool] = None,
) -> Dict[str, Any]:
    """List users with search and role/status filters."""
    query = db.query(User).options(joinedload(User.role))
    if search:
        q = f"%{search.strip()}%"
        query = query.filter(or_(User.full_name.ilike(q), User.email.ilike(q)))
    if role_id is not None:
        query = query.filter(User.role_id == role_id)
    if is_active is not None:
        query = query.filter(User.is_active == is_active)

    total = query.count()
    items = query.order_by(User.id.desc()).offset(offset).limit(limit).all()
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "users": [_serialize_user(u) for u in items],
    }


def get_user_admin(db: Session, user_id: int) -> Optional[Dict[str, Any]]:
    """Retrieve a single user by ID."""
    u = db.query(User).options(joinedload(User.role)).filter(User.id == user_id).first()
    return _serialize_user(u) if u else None


def create_user_admin(
    db: Session,
    payload: AdminUserCreate,
    admin_id: int,
) -> Dict[str, Any]:
    """Create a user account as System Administrator."""
    email = payload.email.strip().lower()
    if db.query(User).filter(User.email == email).first():
        raise ValueError(f"Email '{email}' is already registered.")

    role = db.query(Role).filter(Role.id == payload.role_id).first()
    if not role:
        raise LookupError(f"Role id={payload.role_id} not found.")

    user = User(
        full_name=payload.full_name.strip(),
        email=email,
        hashed_password=hash_password(payload.password),
        role_id=role.id,
        is_active=payload.is_active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    log_activity(
        db,
        user_id=admin_id,
        action="USER_CREATE",
        module="users",
        description=f"Admin created user '{user.email}' with role '{role.name}'.",
    )
    return get_user_admin(db, user.id)  # type: ignore[return-value]


def update_user_admin(
    db: Session,
    user_id: int,
    payload: AdminUserUpdate,
    admin_id: int,
) -> Optional[Dict[str, Any]]:
    """Update user profile or role assignment."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        return None

    updates = payload.model_dump(exclude_unset=True)
    if "email" in updates and updates["email"]:
        new_email = updates["email"].strip().lower()
        conflict = db.query(User).filter(User.email == new_email, User.id != user_id).first()
        if conflict:
            raise ValueError(f"Email '{new_email}' is already used by another user.")
        updates["email"] = new_email

    if "role_id" in updates and updates["role_id"] is not None:
        role = db.query(Role).filter(Role.id == updates["role_id"]).first()
        if not role:
            raise LookupError(f"Role id={updates['role_id']} not found.")

    for field, val in updates.items():
        setattr(user, field, val)

    db.commit()
    log_activity(
        db,
        user_id=admin_id,
        action="USER_UPDATE",
        module="users",
        description=f"Admin updated user id={user_id} ({', '.join(updates.keys())}).",
    )
    return get_user_admin(db, user_id)


def set_user_status_admin(
    db: Session,
    user_id: int,
    is_active: bool,
    admin_id: int,
) -> Optional[Dict[str, Any]]:
    """Activate or deactivate a user account (prevents self-deactivation)."""
    if user_id == admin_id and not is_active:
        raise ValueError("Administrators cannot deactivate their own account.")

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        return None

    user.is_active = is_active
    db.commit()
    action = "USER_ACTIVATE" if is_active else "USER_DEACTIVATE"
    log_activity(
        db,
        user_id=admin_id,
        action=action,
        module="users",
        description=f"Admin set user '{user.email}' is_active={is_active}.",
    )
    return get_user_admin(db, user_id)


def reset_user_password_admin(
    db: Session,
    user_id: int,
    new_password: str,
    admin_id: int,
) -> bool:
    """Securely reset a user's password using bcrypt."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        return False

    user.hashed_password = hash_password(new_password)
    db.commit()
    log_activity(
        db,
        user_id=admin_id,
        action="USER_PASSWORD_RESET",
        module="users",
        description=f"Admin reset password for user '{user.email}'.",
    )
    return True


def delete_user_admin(db: Session, user_id: int, admin_id: int) -> bool:
    """Delete a user account (prevents self-deletion)."""
    if user_id == admin_id:
        raise ValueError("Administrators cannot delete their own account.")

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        return False

    email = user.email
    db.delete(user)
    db.commit()
    log_activity(
        db,
        user_id=admin_id,
        action="USER_DELETE",
        module="users",
        description=f"Admin deleted user '{email}' (id={user_id}).",
    )
    return True
