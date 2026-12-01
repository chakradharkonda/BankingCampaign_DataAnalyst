"""Database Backup, Recovery & System Settings endpoints (/api/backups/*)."""

from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.dependencies import require_permission
from app.database import get_db
from app.models.governance import SystemSetting
from app.models.user import User
from app.schemas.admin import BackupOut, BackupRestoreRequest, SystemSettingUpdate
from app.services.activity_service import log_activity
from app.services.backup_service import (
    create_backup,
    delete_backup,
    get_backup,
    list_backups,
    resolve_backup_path,
    validate_and_restore_backup,
)

router = APIRouter(prefix="/api/backups", tags=["Backups"])


@router.post("", response_model=BackupOut, status_code=status.HTTP_201_CREATED, summary="Create a database backup")
def create_db_backup(
    current_user: User = Depends(require_permission("backups.manage")),
    db: Session = Depends(get_db),
):
    return create_backup(db, admin_id=current_user.id)


@router.get("", response_model=List[BackupOut], summary="List database backup history")
def get_backups(
    current_user: User = Depends(require_permission("backups.manage")),
    db: Session = Depends(get_db),
):
    return list_backups(db)


@router.get("/{backup_id}/download", summary="Download an authorized backup archive")
def download_backup(
    backup_id: int,
    current_user: User = Depends(require_permission("backups.manage")),
    db: Session = Depends(get_db),
):
    backup = get_backup(db, backup_id)
    if not backup:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Backup not found.")
    path = resolve_backup_path(backup.file_path)
    if not path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Backup file not found on disk.")
    return FileResponse(path=str(path), filename=backup.backup_name, media_type="application/json")


@router.post("/{backup_id}/restore", response_model=BackupOut, summary="Validate and restore a backup")
def restore_backup(
    backup_id: int,
    payload: BackupRestoreRequest,
    current_user: User = Depends(require_permission("backups.manage")),
    db: Session = Depends(get_db),
):
    try:
        return validate_and_restore_backup(db, backup_id, confirm=payload.confirm, admin_id=current_user.id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete("/{backup_id}", summary="Delete an obsolete backup")
def remove_backup(
    backup_id: int,
    current_user: User = Depends(require_permission("backups.manage")),
    db: Session = Depends(get_db),
):
    if not delete_backup(db, backup_id, admin_id=current_user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Backup not found.")
    return {"status": "success", "message": f"Backup {backup_id} deleted."}


@router.get("/settings/all", summary="List configurable system settings")
def list_settings(
    current_user: User = Depends(require_permission("settings.manage")),
    db: Session = Depends(get_db),
):
    items = db.query(SystemSetting).order_by(SystemSetting.setting_key.asc()).all()
    return [
        {
            "setting_key": s.setting_key,
            "setting_value": s.setting_value,
            "value_type": s.value_type,
            "description": s.description,
        }
        for s in items
    ]


@router.put("/settings/{setting_key}", summary="Update a configurable system setting")
def update_setting(
    setting_key: str,
    payload: SystemSettingUpdate,
    current_user: User = Depends(require_permission("settings.manage")),
    db: Session = Depends(get_db),
):
    setting = db.query(SystemSetting).filter(SystemSetting.setting_key == setting_key).first()
    if not setting:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Setting not found.")
    setting.setting_value = payload.setting_value
    setting.updated_by = current_user.id
    db.commit()
    log_activity(
        db,
        user_id=current_user.id,
        action="SETTING_UPDATE",
        module="settings",
        description=f"Updated '{setting_key}' to '{payload.setting_value}'.",
    )
    return {"status": "success", "setting_key": setting_key, "setting_value": payload.setting_value}
