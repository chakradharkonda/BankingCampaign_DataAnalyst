"""Database-backed Dataset Management service with controlled CSV storage."""

import hashlib
import json
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
import pandas as pd
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.config import BACKEND_DIR, PROJECT_ROOT
from app.models.customer import Customer
from app.models.dataset import Dataset, DatasetVersion
from app.models.governance import ActivityLog
from app.models.prediction import Prediction
from app.schemas.customer import CustomerCreate
from app.services.activity_service import log_activity
from app.utils.file_validation import (
    read_and_validate_csv,
    sanitize_filename,
    validate_csv_extension_and_size,
)

DATASET_STORAGE_DIR = BACKEND_DIR / "storage" / "datasets"
PROTECTED_DATASET_NAME = "Bank Marketing Full"


def _resolve_csv_path(raw_path: str) -> Path:
    """Resolve stored relative or absolute CSV path safely."""
    p = Path(raw_path)
    if p.is_absolute():
        return p
    if (PROJECT_ROOT / p).exists():
        return PROJECT_ROOT / p
    return BACKEND_DIR / p


def _serialize_version(v: DatasetVersion) -> Dict[str, Any]:
    return {
        "id": v.id,
        "dataset_id": v.dataset_id,
        "version_number": v.version_number,
        "original_filename": v.original_filename,
        "file_size_bytes": v.file_size_bytes,
        "total_records": v.total_records,
        "total_columns": v.total_columns,
        "missing_values_count": v.missing_values_count,
        "duplicate_records_count": v.duplicate_records_count,
        "status": v.status,
        "uploaded_by": v.uploaded_by,
        "created_at": v.created_at,
    }


def _dataset_dependency_counts(db: Session, dataset_ids: List[int]) -> Dict[int, Dict[str, int]]:
    """Return imported customer and dependent prediction counts per dataset_id via SQL."""
    if not dataset_ids:
        return {}
    cust_rows = (
        db.query(DatasetVersion.dataset_id, func.count(Customer.id))
        .join(Customer, Customer.dataset_version_id == DatasetVersion.id)
        .filter(DatasetVersion.dataset_id.in_(dataset_ids))
        .group_by(DatasetVersion.dataset_id)
        .all()
    )
    pred_rows = (
        db.query(DatasetVersion.dataset_id, func.count(Prediction.id))
        .join(Customer, Customer.dataset_version_id == DatasetVersion.id)
        .join(Prediction, Prediction.customer_id == Customer.id)
        .filter(DatasetVersion.dataset_id.in_(dataset_ids))
        .group_by(DatasetVersion.dataset_id)
        .all()
    )
    counts: Dict[int, Dict[str, int]] = {
        ds_id: {"imported_customers_count": 0, "dependent_predictions_count": 0}
        for ds_id in dataset_ids
    }
    for ds_id, cnt in cust_rows:
        counts[ds_id]["imported_customers_count"] = int(cnt or 0)
    for ds_id, cnt in pred_rows:
        counts[ds_id]["dependent_predictions_count"] = int(cnt or 0)
    return counts


def _serialize_dataset(ds: Dataset, dep_counts: Optional[Dict[str, int]] = None) -> Dict[str, Any]:
    active_ver = None
    if ds.active_version_id and ds.versions:
        for v in ds.versions:
            if v.id == ds.active_version_id:
                active_ver = _serialize_version(v)
                break
    deps = dep_counts or {}
    return {
        "id": ds.id,
        "name": ds.name,
        "description": ds.description,
        "active_version_id": ds.active_version_id,
        "is_active": ds.is_active,
        "created_at": ds.created_at,
        "updated_at": ds.updated_at,
        "active_version": active_ver,
        "imported_customers_count": deps.get("imported_customers_count", 0),
        "dependent_predictions_count": deps.get("dependent_predictions_count", 0),
    }


def upload_dataset(
    db: Session,
    name: str,
    description: Optional[str],
    filename: str,
    content: bytes,
    user_id: int,
    activate: bool = True,
) -> Dict[str, Any]:
    """Validate an uploaded CSV, store it in controlled storage, and record a new DatasetVersion."""
    validate_csv_extension_and_size(filename, content)
    safe_name = sanitize_filename(filename)

    DATASET_STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    stored_filename = f"{uuid.uuid4().hex[:12]}_{safe_name}"
    stored_path = DATASET_STORAGE_DIR / stored_filename
    stored_path.write_bytes(content)

    try:
        _, meta = read_and_validate_csv(stored_path)
    except Exception:
        stored_path.unlink(missing_ok=True)
        raise

    clean_name = name.strip()
    ds = db.query(Dataset).filter(Dataset.name == clean_name).first()
    if not ds:
        ds = Dataset(
            name=clean_name,
            description=description,
            created_by=user_id,
            is_active=True,
        )
        db.add(ds)
        db.flush()
        next_version = 1
    else:
        max_ver = (
            db.query(func.max(DatasetVersion.version_number))
            .filter(DatasetVersion.dataset_id == ds.id)
            .scalar()
        )
        next_version = (max_ver or 0) + 1
        if description:
            ds.description = description

    if activate:
        db.query(DatasetVersion).filter(
            DatasetVersion.dataset_id == ds.id,
            DatasetVersion.status == "active",
        ).update({"status": "archived"})

    try:
        rel_path = str(stored_path.relative_to(BACKEND_DIR))
    except ValueError:
        rel_path = str(stored_path)
    version = DatasetVersion(
        dataset_id=ds.id,
        version_number=next_version,
        original_filename=safe_name,
        file_path=rel_path,
        file_size_bytes=len(content),
        total_records=meta["total_records"],
        total_columns=meta["total_columns"],
        missing_values_count=meta["missing_values_count"],
        duplicate_records_count=meta["duplicate_records_count"],
        columns_metadata_json=meta["columns_metadata_json"],
        status="active" if activate else "archived",
        uploaded_by=user_id,
    )
    db.add(version)
    db.flush()

    if activate or not ds.active_version_id:
        ds.active_version_id = version.id

    db.commit()
    log_activity(
        db,
        user_id=user_id,
        action="DATASET_UPLOAD",
        module="datasets",
        description=f"Uploaded dataset '{ds.name}' v{next_version} ({meta['total_records']} rows).",
    )
    return get_dataset_detail(db, ds.id)


def list_datasets(
    db: Session,
    limit: int = 20,
    offset: int = 0,
    search: Optional[str] = None,
) -> Dict[str, Any]:
    """List datasets with pagination and optional name search."""
    query = db.query(Dataset).options(joinedload(Dataset.versions))
    if search:
        q = f"%{search.strip()}%"
        query = query.filter(Dataset.name.ilike(q))

    total = query.count()
    items = query.order_by(Dataset.updated_at.desc()).offset(offset).limit(limit).all()
    dep_map = _dataset_dependency_counts(db, [ds.id for ds in items])
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "datasets": [_serialize_dataset(ds, dep_map.get(ds.id)) for ds in items],
    }


def get_dataset_detail(db: Session, dataset_id: int) -> Optional[Dict[str, Any]]:
    """Retrieve full dataset metadata, column schema, and version history."""
    ds = (
        db.query(Dataset)
        .options(joinedload(Dataset.versions))
        .filter(Dataset.id == dataset_id)
        .first()
    )
    if not ds:
        return None

    dep_map = _dataset_dependency_counts(db, [ds.id])
    data = _serialize_dataset(ds, dep_map.get(ds.id))
    versions_sorted = sorted(ds.versions, key=lambda v: v.version_number, reverse=True)
    data["versions"] = [_serialize_version(v) for v in versions_sorted]

    cols_meta: List[Dict[str, Any]] = []
    target_ver = next((v for v in versions_sorted if v.id == ds.active_version_id), None)
    if not target_ver and versions_sorted:
        target_ver = versions_sorted[0]
    if target_ver and target_ver.columns_metadata_json:
        cols_meta = json.loads(target_ver.columns_metadata_json)
    data["columns_metadata"] = cols_meta
    return data


def preview_dataset(
    db: Session,
    dataset_id: int,
    version_id: Optional[int] = None,
    limit: int = 25,
    offset: int = 0,
) -> Optional[Dict[str, Any]]:
    """Return a paginated row preview of a dataset version."""
    ds = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not ds:
        return None

    target_vid = version_id or ds.active_version_id
    version = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.id == target_vid, DatasetVersion.dataset_id == dataset_id)
        .first()
    )
    if not version:
        return None

    csv_path = _resolve_csv_path(version.file_path)
    df = pd.read_csv(csv_path, sep=None, engine="python")
    total_records = len(df)
    slice_df = df.iloc[offset : offset + limit].where(pd.notnull(df), None)

    return {
        "dataset_id": dataset_id,
        "version_id": version.id,
        "total_records": int(total_records),
        "limit": limit,
        "offset": offset,
        "columns": [str(c) for c in df.columns],
        "rows": slice_df.to_dict(orient="records"),
    }


def activate_dataset_version(
    db: Session,
    dataset_id: int,
    version_id: int,
    user_id: int,
) -> Optional[Dict[str, Any]]:
    """Switch the active version of a dataset."""
    ds = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not ds:
        return None

    version = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.id == version_id, DatasetVersion.dataset_id == dataset_id)
        .first()
    )
    if not version:
        return None

    db.query(DatasetVersion).filter(DatasetVersion.dataset_id == dataset_id).update(
        {"status": "archived"}
    )
    version.status = "active"
    ds.active_version_id = version.id
    db.commit()

    log_activity(
        db,
        user_id=user_id,
        action="DATASET_ACTIVATE",
        module="datasets",
        description=f"Activated dataset '{ds.name}' version v{version.version_number}.",
    )
    return get_dataset_detail(db, dataset_id)


def _compute_file_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def import_dataset_customers(
    db: Session,
    dataset_id: int,
    user_id: Optional[int] = None,
    version_id: Optional[int] = None,
    limit: Optional[int] = None,
    deduplicate_by_fingerprint: bool = False,
) -> Dict[str, Any]:
    """Validate CSV rows against CustomerCreate and import valid records in MySQL transactions."""
    ds = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not ds:
        raise ValueError("Dataset not found.")

    target_vid = version_id or ds.active_version_id
    version = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.id == target_vid, DatasetVersion.dataset_id == dataset_id)
        .first()
    )
    if not version:
        raise ValueError("Dataset version not found.")

    csv_path = _resolve_csv_path(version.file_path)
    if not csv_path.exists():
        raise FileNotFoundError(f"Dataset CSV file not found at expected path: {csv_path}")

    file_sha256 = _compute_file_sha256(csv_path)

    # Optional fingerprint guard against importing an identical CSV file twice across versions
    if deduplicate_by_fingerprint:
        dup_log = (
            db.query(ActivityLog)
            .filter(
                ActivityLog.action == "DATASET_IMPORT_CUSTOMERS",
                ActivityLog.description.like(f"%sha256={file_sha256[:16]}%"),
            )
            .first()
        )
        existing_for_ver = db.query(func.count(Customer.id)).filter(Customer.dataset_version_id == version.id).scalar() or 0
        if dup_log and existing_for_ver > 0:
            return {
                "dataset_id": dataset_id,
                "version_id": version.id,
                "file_sha256": file_sha256,
                "total_rows_scanned": 0,
                "imported_count": 0,
                "skipped_existing_count": int(existing_for_ver),
                "skipped_invalid_count": 0,
                "invalid_rows": [],
                "message": "Dataset file fingerprint already imported; duplicate import prevented.",
            }

    df = pd.read_csv(csv_path, sep=None, engine="python", nrows=limit)

    existing_codes = {code for (code,) in db.query(Customer.customer_code).all()}
    prefix = f"DS{dataset_id}V{version.version_number}"

    valid_mappings: List[Dict[str, Any]] = []
    invalid_rows: List[Dict[str, Any]] = []
    skipped_existing = 0

    for idx, row in df.iterrows():
        row_num = int(idx) + 1
        code = f"{prefix}-{row_num:05d}"
        if code in existing_codes:
            skipped_existing += 1
            continue

        try:
            validated = CustomerCreate(
                customer_code=code,
                age=int(row["age"]),
                job=str(row["job"]),
                marital=str(row["marital"]),
                education=str(row["education"]),
                credit_default=str(row["default"]),
                housing=str(row["housing"]),
                loan=str(row["loan"]),
                contact=str(row["contact"]),
                month=str(row["month"]),
                day_of_week=str(row["day_of_week"]),
                campaign=int(row["campaign"]),
                pdays=int(row["pdays"]),
                previous=int(row["previous"]),
                poutcome=str(row["poutcome"]),
                emp_var_rate=float(row["emp.var.rate"]),
                cons_price_idx=float(row["cons.price.idx"]),
                cons_conf_idx=float(row["cons.conf.idx"]),
                euribor3m=float(row["euribor3m"]),
                nr_employed=float(row["nr.employed"]),
            )
        except Exception as exc:
            invalid_rows.append({"row_number": row_num, "reason": str(exc)})
            continue

        hist_y: Optional[str] = None
        if "y" in df.columns and pd.notnull(row["y"]):
            cand = str(row["y"]).strip().lower()
            if cand in {"yes", "no"}:
                hist_y = cand

        valid_mappings.append(
            {
                "customer_code": code,
                "dataset_version_id": version.id,
                "age": validated.age,
                "job": validated.job,
                "marital": validated.marital,
                "education": validated.education,
                "credit_default": validated.credit_default,
                "housing": validated.housing,
                "loan": validated.loan,
                "contact": validated.contact,
                "month": validated.month,
                "day_of_week": validated.day_of_week,
                "campaign": validated.campaign,
                "pdays": validated.pdays,
                "previous": validated.previous,
                "poutcome": validated.poutcome,
                "emp_var_rate": validated.emp_var_rate,
                "cons_price_idx": validated.cons_price_idx,
                "cons_conf_idx": validated.cons_conf_idx,
                "euribor3m": validated.euribor3m,
                "nr_employed": validated.nr_employed,
                "historical_y": hist_y,
                "contact_status": "Not Contacted",
            }
        )
        existing_codes.add(code)

    inserted = 0
    chunk_size = 2000
    try:
        for i in range(0, len(valid_mappings), chunk_size):
            chunk = valid_mappings[i : i + chunk_size]
            db.bulk_insert_mappings(Customer, chunk)
            inserted += len(chunk)
        db.commit()
    except Exception:
        db.rollback()
        raise

    log_activity(
        db,
        user_id=user_id,
        action="DATASET_IMPORT_CUSTOMERS",
        module="datasets",
        description=(
            f"Imported {inserted} customers from '{ds.name}' v{version.version_number} "
            f"(skipped_existing={skipped_existing}, skipped_invalid={len(invalid_rows)}, sha256={file_sha256[:16]})."
        ),
    )
    return {
        "dataset_id": dataset_id,
        "version_id": version.id,
        "file_sha256": file_sha256,
        "total_rows_scanned": int(len(df)),
        "imported_count": inserted,
        "skipped_existing_count": skipped_existing,
        "skipped_invalid_count": len(invalid_rows),
        "invalid_rows": invalid_rows[:25],
    }


def delete_dataset(db: Session, dataset_id: int, user_id: int, force: bool = False) -> bool:
    """Delete a dataset after checking protected status and dependent customer records."""
    ds = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not ds:
        return False
    if ds.name == PROTECTED_DATASET_NAME:
        raise ValueError(f"Protected baseline dataset '{PROTECTED_DATASET_NAME}' cannot be deleted.")

    deps = _dataset_dependency_counts(db, [dataset_id]).get(dataset_id, {})
    cust_cnt = deps.get("imported_customers_count", 0)
    pred_cnt = deps.get("dependent_predictions_count", 0)
    if (cust_cnt > 0 or pred_cnt > 0) and not force:
        raise ValueError(
            f"Dataset '{ds.name}' has {cust_cnt} imported customers and {pred_cnt} dependent predictions. "
            "Pass force=true to confirm deletion."
        )

    name = ds.name
    db.delete(ds)
    db.commit()
    log_activity(
        db,
        user_id=user_id,
        action="DATASET_DELETE",
        module="datasets",
        description=f"Deleted dataset '{name}' (id={dataset_id}, force={force}).",
    )
    return True
