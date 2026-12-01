"""Authentication business logic: registration, login, JWT issuance, and logout."""

from typing import Optional
from sqlalchemy.orm import Session, joinedload

from app.core.dependencies import get_user_permissions
from app.core.permissions import ROLE_CALL_AGENT, ROLE_DATA_ANALYST
from app.core.security import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    create_access_token,
    hash_password,
    revoke_access_token,
    verify_password,
)
from app.models.base import utc_now
from app.models.role import Role, RolePermission
from app.models.user import User
from app.services.activity_service import log_activity

ALLOWED_SELF_REGISTER_ROLES = {ROLE_DATA_ANALYST, ROLE_CALL_AGENT}


def build_user_profile(user: User) -> dict:
    """Serialize a User ORM object with role and permission list."""
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role.name if user.role else "Unknown",
        "permissions": sorted(get_user_permissions(user)),
        "is_active": user.is_active,
        "last_login": user.last_login,
    }


def register_user(
    db: Session,
    full_name: str,
    email: str,
    password: str,
    role_name: str = ROLE_DATA_ANALYST,
    ip_address: Optional[str] = None,
) -> User:
    """Register a new Data Analyst or Call Agent (never System Administrator)."""
    if role_name not in ALLOWED_SELF_REGISTER_ROLES:
        raise ValueError(
            "Self-registration is only permitted for 'Data Analyst' or 'Call Agent'. "
            "System Administrators must be created by an existing admin or CLI."
        )

    normalized_email = email.strip().lower()
    existing = db.query(User).filter(User.email == normalized_email).first()
    if existing:
        raise ValueError(f"Email '{normalized_email}' is already registered.")

    role = db.query(Role).filter(Role.name == role_name).first()
    if not role:
        raise RuntimeError(f"Role '{role_name}' is not seeded in the database.")

    user = User(
        full_name=full_name.strip(),
        email=normalized_email,
        hashed_password=hash_password(password),
        role_id=role.id,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    log_activity(
        db,
        user_id=user.id,
        action="REGISTER",
        module="auth",
        description=f"User '{user.email}' registered with role '{role.name}'.",
        ip_address=ip_address,
    )
    return (
        db.query(User)
        .options(
            joinedload(User.role)
            .joinedload(Role.role_permissions)
            .joinedload(RolePermission.permission)
        )
        .filter(User.id == user.id)
        .first()
    )


def authenticate_user(
    db: Session,
    email: str,
    password: str,
    ip_address: Optional[str] = None,
) -> dict:
    """Verify credentials, update last_login, log activity, and return JWT + profile."""
    normalized_email = email.strip().lower()
    user = (
        db.query(User)
        .options(
            joinedload(User.role)
            .joinedload(Role.role_permissions)
            .joinedload(RolePermission.permission)
        )
        .filter(User.email == normalized_email)
        .first()
    )

    if not user or not verify_password(password, user.hashed_password):
        log_activity(
            db,
            user_id=user.id if user else None,
            action="LOGIN_FAILED",
            module="auth",
            description=f"Failed login attempt for email '{normalized_email}'.",
            ip_address=ip_address,
        )
        raise PermissionError("Invalid email or password.")

    if not user.is_active:
        log_activity(
            db,
            user_id=user.id,
            action="LOGIN_BLOCKED",
            module="auth",
            description=f"Deactivated user '{normalized_email}' attempted login.",
            ip_address=ip_address,
        )
        raise ValueError("User account is deactivated.")

    user.last_login = utc_now()
    db.commit()
    db.refresh(user)

    role_name = user.role.name if user.role else "Unknown"
    token = create_access_token(subject=str(user.id), role_name=role_name)

    log_activity(
        db,
        user_id=user.id,
        action="LOGIN_SUCCESS",
        module="auth",
        description=f"User '{user.email}' logged in ({role_name}).",
        ip_address=ip_address,
    )

    return {
        "status": "success",
        "access_token": token,
        "token_type": "bearer",
        "expires_in_minutes": ACCESS_TOKEN_EXPIRE_MINUTES,
        "user": build_user_profile(user),
    }


def logout_user(
    db: Session,
    token: str,
    user: User,
    ip_address: Optional[str] = None,
) -> None:
    """Revoke the current JWT and record logout in activity_logs."""
    revoke_access_token(token)
    log_activity(
        db,
        user_id=user.id,
        action="LOGOUT",
        module="auth",
        description=f"User '{user.email}' logged out.",
        ip_address=ip_address,
    )


def issue_demo_session(
    db: Session,
    role_name: str = ROLE_DATA_ANALYST,
    ip_address: Optional[str] = None,
) -> dict:
    """Issue a scoped JWT for a seeded demo stakeholder when DEMO_MODE=true."""
    from app.config import is_demo_mode_enabled
    from app.seed import DEMO_STAKEHOLDER_SPECS, ensure_demo_stakeholder_users

    if not is_demo_mode_enabled():
        raise PermissionError("Demo session access is disabled. Enable DEMO_MODE=true for academic demo.")

    if role_name not in DEMO_STAKEHOLDER_SPECS:
        raise ValueError(f"Unsupported demo role '{role_name}'.")

    ensure_demo_stakeholder_users(db)
    demo_email, _ = DEMO_STAKEHOLDER_SPECS[role_name]
    user = (
        db.query(User)
        .options(
            joinedload(User.role)
            .joinedload(Role.role_permissions)
            .joinedload(RolePermission.permission)
        )
        .filter(User.email == demo_email)
        .first()
    )
    if not user or not user.is_active:
        raise ValueError(f"Demo stakeholder account for '{role_name}' is unavailable or deactivated.")

    user.last_login = utc_now()
    db.commit()
    db.refresh(user)

    token = create_access_token(subject=str(user.id), role_name=role_name)
    log_activity(
        db,
        user_id=user.id,
        action="DEMO_SESSION_START",
        module="auth",
        description=f"Demo session issued for '{role_name}' ({user.email}).",
        ip_address=ip_address,
    )
    return {
        "status": "success",
        "access_token": token,
        "token_type": "bearer",
        "expires_in_minutes": ACCESS_TOKEN_EXPIRE_MINUTES,
        "user": build_user_profile(user),
    }
