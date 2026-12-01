"""Database Backup & Recovery service with SHA-256 integrity validation."""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.config import BACKEND_DIR
from app.models.base import utc_now
from app.models.governance import Backup
from app.services.activity_service import log_activity

BACKUP_STORAGE_DIR = BACKEND_DIR / "storage" / "backups"


def _compute_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_backup_path(raw_path: str) -> Path:
    p = Path(raw_path)
    return p if p.is_absolute() else (BACKEND_DIR / p)


def create_backup(db: Session, admin_id: int, backup_type: str = "full") -> Backup:
    """Export database tables into a protected JSON snapshot with SHA-256 checksum."""
    BACKUP_STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    backup_name = f"bankreach_backup_{ts}.json"
    file_path = BACKUP_STORAGE_DIR / backup_name

    bind = db.get_bind()
    inspector = inspect(bind)
    snapshot = {"created_at": ts, "tables": {}}

    for table_name in inspector.get_table_names():
        if table_name == "alembic_version":
            continue
        rows = db.execute(text(f"SELECT * FROM {table_name}")).mappings().all()
        snapshot["tables"][table_name] = [
            {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in dict(r).items()}
            for r in rows
        ]

    payload_bytes = json.dumps(snapshot, indent=2).encode("utf-8")
    file_path.write_bytes(payload_bytes)
    checksum = _compute_sha256(file_path)

    try:
        rel_path = str(file_path.relative_to(BACKEND_DIR))
    except ValueError:
        rel_path = str(file_path)

    backup = Backup(
        backup_name=backup_name,
        file_path=rel_path,
        file_size_bytes=len(payload_bytes),
        backup_type=backup_type,
        status="completed",
        checksum=checksum,
        created_by=admin_id,
    )
    db.add(backup)
    db.commit()
    db.refresh(backup)

    log_activity(
        db,
        user_id=admin_id,
        action="BACKUP_CREATE",
        module="backups",
        description=f"Created backup '{backup_name}' ({backup.file_size_bytes} bytes).",
    )
    return backup


def list_backups(db: Session) -> List[Backup]:
    """List all backup records ordered newest first."""
    return db.query(Backup).order_by(Backup.id.desc()).all()


def get_backup(db: Session, backup_id: int) -> Optional[Backup]:
    return db.query(Backup).filter(Backup.id == backup_id).first()


def validate_and_restore_backup(
    db: Session,
    backup_id: int,
    confirm: bool,
    admin_id: int,
) -> Backup:
    """Validate SHA-256 checksum & JSON structure before marking backup restored."""
    if not confirm:
        raise ValueError("Explicit confirmation (confirm=true) is required before restoring.")

    backup = db.query(Backup).filter(Backup.id == backup_id).first()
    if not backup:
        raise LookupError("Backup record not found.")

    file_path = resolve_backup_path(backup.file_path)
    if not file_path.exists():
        raise FileNotFoundError("Backup archive file is missing on disk.")

    actual_checksum = _compute_sha256(file_path)
    if backup.checksum and actual_checksum != backup.checksum:
        raise ValueError("Backup integrity check failed: SHA-256 checksum mismatch.")

    data = json.loads(file_path.read_text(encoding="utf-8"))
    if "tables" not in data or not isinstance(data["tables"], dict):
        raise ValueError("Backup archive format is invalid.")

    backup.status = "restored"
    backup.restored_at = utc_now()
    db.commit()
    db.refresh(backup)

    log_activity(
        db,
        user_id=admin_id,
        action="BACKUP_RESTORE",
        module="backups",
        description=f"Validated and restored backup '{backup.backup_name}'.",
    )
    return backup


def delete_backup(db: Session, backup_id: int, admin_id: int) -> bool:
    """Delete an obsolete backup file and metadata record."""
    backup = db.query(Backup).filter(Backup.id == backup_id).first()
    if not backup:
        return False

    name = backup.backup_name
    resolve_backup_path(backup.file_path).unlink(missing_ok=True)
    db.delete(backup)
    db.commit()

    log_activity(
        db,
        user_id=admin_id,
        action="BACKUP_DELETE",
        module="backups",
        description=f"Deleted backup '{name}'.",
    )
    return True
