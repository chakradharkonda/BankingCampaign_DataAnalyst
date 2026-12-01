"""System Administrator User Management endpoints (/api/users/*)."""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_permission
from app.database import get_db
from app.models.user import User
from app.schemas.admin import (
    AdminUserCreate,
    AdminUserListResponse,
    AdminUserOut,
    AdminUserUpdate,
    UserPasswordReset,
    UserStatusUpdate,
)
from app.services.user_service import (
    create_user_admin,
    delete_user_admin,
    get_user_admin,
    list_users_admin,
    reset_user_password_admin,
    set_user_status_admin,
    update_user_admin,
)

router = APIRouter(prefix="/api/users", tags=["Users"])


@router.get("", response_model=AdminUserListResponse, summary="List and search all users")
def list_users(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    search: Optional[str] = Query(default=None),
    role_id: Optional[int] = Query(default=None),
    is_active: Optional[bool] = Query(default=None),
    current_user: User = Depends(require_permission("users.read")),
    db: Session = Depends(get_db),
):
    data = list_users_admin(db, limit=limit, offset=offset, search=search, role_id=role_id, is_active=is_active)
    return AdminUserListResponse(**data)


@router.get("/{user_id}", response_model=AdminUserOut, summary="Get user details")
def get_user(
    user_id: int,
    current_user: User = Depends(require_permission("users.read")),
    db: Session = Depends(get_db),
):
    user = get_user_admin(db, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return AdminUserOut(**user)


@router.post("", response_model=AdminUserOut, status_code=status.HTTP_201_CREATED, summary="Create a user account")
def create_user(
    payload: AdminUserCreate,
    current_user: User = Depends(require_permission("users.create")),
    db: Session = Depends(get_db),
):
    try:
        user = create_user_admin(db, payload, admin_id=current_user.id)
        return AdminUserOut(**user)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.put("/{user_id}", response_model=AdminUserOut, summary="Edit user details or role")
def update_user(
    user_id: int,
    payload: AdminUserUpdate,
    current_user: User = Depends(require_permission("users.update")),
    db: Session = Depends(get_db),
):
    try:
        user = update_user_admin(db, user_id, payload, admin_id=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return AdminUserOut(**user)


@router.patch("/{user_id}/status", response_model=AdminUserOut, summary="Activate or deactivate a user")
def update_user_status(
    user_id: int,
    payload: UserStatusUpdate,
    current_user: User = Depends(require_permission("users.update")),
    db: Session = Depends(get_db),
):
    try:
        user = set_user_status_admin(db, user_id, payload.is_active, admin_id=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return AdminUserOut(**user)


@router.post("/{user_id}/reset-password", summary="Reset a user's password securely")
def reset_password(
    user_id: int,
    payload: UserPasswordReset,
    current_user: User = Depends(require_permission("users.update")),
    db: Session = Depends(get_db),
):
    if not reset_user_password_admin(db, user_id, payload.new_password, admin_id=current_user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return {"status": "success", "message": "Password reset successfully."}


@router.delete("/{user_id}", summary="Delete a user account")
def delete_user(
    user_id: int,
    current_user: User = Depends(require_permission("users.delete")),
    db: Session = Depends(get_db),
):
    try:
        deleted = delete_user_admin(db, user_id, admin_id=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return {"status": "success", "message": f"User {user_id} deleted."}
