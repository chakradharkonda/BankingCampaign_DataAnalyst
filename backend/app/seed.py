"""Idempotent database seed script for roles, permissions, settings, and admin CLI."""

import argparse
import getpass
import os
import secrets
import sys
from sqlalchemy.orm import Session

from app.config import DATASET_PATH, MODEL_PATH
from app.core.permissions import (
    PERMISSION_CATALOG,
    ROLE_CALL_AGENT,
    ROLE_DATA_ANALYST,
    ROLE_DESCRIPTIONS,
    ROLE_PERMISSION_MATRIX,
    ROLE_SYSTEM_ADMIN,
)
from app.core.security import hash_password
from app.database import SessionLocal
from app.models.dataset import Dataset, DatasetVersion
from app.models.governance import SystemSetting
from app.models.ml_model import MLModel, ModelVersion
from app.models.role import Permission, Role, RolePermission
from app.models.user import User

DEFAULT_SETTINGS = [
    ("prediction_threshold", "0.50", "float", "Classification probability threshold for Likely to Subscribe"),
    ("high_priority_threshold", "0.70", "float", "Minimum probability for High Priority contact tier"),
    ("medium_priority_threshold", "0.40", "float", "Minimum probability for Medium Priority contact tier"),
]


def seed_roles_and_permissions(db: Session) -> dict:
    """Idempotently seed the 3 roles, 29 permissions, role_permissions, and default settings."""
    # 1. Seed permissions
    perm_map = {p.code: p for p in db.query(Permission).all()}
    created_perms = 0
    for code, module, desc in PERMISSION_CATALOG:
        if code not in perm_map:
            perm = Permission(code=code, module=module, description=desc)
            db.add(perm)
            db.flush()
            perm_map[code] = perm
            created_perms += 1

    # 2. Seed roles
    role_map = {r.name: r for r in db.query(Role).all()}
    created_roles = 0
    for role_name, perm_codes in ROLE_PERMISSION_MATRIX.items():
        if role_name not in role_map:
            role = Role(
                name=role_name,
                description=ROLE_DESCRIPTIONS.get(role_name, ""),
                is_system_role=True,
            )
            db.add(role)
            db.flush()
            role_map[role_name] = role
            created_roles += 1

        role = role_map[role_name]
        existing_perm_ids = {
            rp.permission_id
            for rp in db.query(RolePermission).filter(RolePermission.role_id == role.id).all()
        }
        for code in perm_codes:
            perm = perm_map[code]
            if perm.id not in existing_perm_ids:
                db.add(RolePermission(role_id=role.id, permission_id=perm.id))

    # 3. Seed default system settings
    existing_keys = {s.setting_key for s in db.query(SystemSetting).all()}
    for key, val, val_type, desc in DEFAULT_SETTINGS:
        if key not in existing_keys:
            db.add(
                SystemSetting(
                    setting_key=key,
                    setting_value=val,
                    value_type=val_type,
                    description=desc,
                )
            )

    db.commit()
    seed_initial_ml_and_dataset(db)
    return {"roles_created": created_roles, "permissions_created": created_perms}


def seed_initial_ml_and_dataset(db: Session) -> None:
    """Idempotently register the preserved Tuned Random Forest model and original CSV dataset."""
    # 1. Register initial ML Model & Version
    ml_model = db.query(MLModel).filter(MLModel.name == "BankReach Tuned Random Forest").first()
    if not ml_model:
        ml_model = MLModel(
            name="BankReach Tuned Random Forest",
            algorithm="RandomForestClassifier",
            description="Existing Tuned Random Forest trained on bank-additional-full.csv (62 features, duration excluded).",
            is_active=True,
        )
        db.add(ml_model)
        db.flush()

        mv = ModelVersion(
            ml_model_id=ml_model.id,
            version_tag="v1.0.0",
            file_path=MODEL_PATH.name,
            feature_count=62,
            accuracy=0.8686,
            precision_score=0.4380,
            recall_score=0.5862,
            f1_score=0.5014,
            roc_auc=0.8047,
            status="active",
            notes="Preserved baseline model from BankReach_AI_reviewed.ipynb",
        )
        db.add(mv)
        db.flush()
        ml_model.active_version_id = mv.id
    else:
        baseline_mv = (
            db.query(ModelVersion)
            .filter(
                ModelVersion.ml_model_id == ml_model.id,
                ModelVersion.version_tag == "v1.0.0",
            )
            .first()
        )
        if (
            baseline_mv
            and baseline_mv.accuracy is None
            and baseline_mv.precision_score is None
            and baseline_mv.recall_score is None
            and baseline_mv.f1_score is None
            and baseline_mv.roc_auc is None
        ):
            baseline_mv.accuracy = 0.8686
            baseline_mv.precision_score = 0.4380
            baseline_mv.recall_score = 0.5862
            baseline_mv.f1_score = 0.5014
            baseline_mv.roc_auc = 0.8047

    # 2. Register initial Dataset & Version
    ds = db.query(Dataset).filter(Dataset.name == "Bank Marketing Full").first()
    if not ds and DATASET_PATH.exists():
        ds = Dataset(
            name="Bank Marketing Full",
            description="Original UCI Banking Campaign dataset (bank-additional-full.csv, 41,188 records).",
            is_active=True,
        )
        db.add(ds)
        db.flush()

        dsv = DatasetVersion(
            dataset_id=ds.id,
            version_number=1,
            original_filename=DATASET_PATH.name,
            file_path=DATASET_PATH.name,
            file_size_bytes=DATASET_PATH.stat().st_size,
            total_records=41188,
            total_columns=21,
            missing_values_count=0,
            duplicate_records_count=12,
            status="active",
        )
        db.add(dsv)
        db.flush()
        ds.active_version_id = dsv.id

    db.commit()


DEMO_STAKEHOLDER_SPECS = {
    ROLE_DATA_ANALYST: ("demo.analyst@bankreach.ai", "Maya Nair (Data Analyst)"),
    ROLE_SYSTEM_ADMIN: ("demo.admin@bankreach.ai", "Arjun Mehta (System Admin)"),
    ROLE_CALL_AGENT: ("demo.agent@bankreach.ai", "Rohan Kapoor (Call Agent)"),
}


def ensure_demo_stakeholder_users(db: Session) -> dict:
    """Idempotently ensure demo stakeholder accounts exist (uses random unguessable password hashes)."""
    seed_roles_and_permissions(db)
    role_map = {r.name: r for r in db.query(Role).all()}
    created = 0
    for role_name, (email, full_name) in DEMO_STAKEHOLDER_SPECS.items():
        existing = db.query(User).filter(User.email == email).first()
        if not existing and role_name in role_map:
            user = User(
                full_name=full_name,
                email=email,
                hashed_password=hash_password(secrets.token_urlsafe(32)),
                role_id=role_map[role_name].id,
                is_active=True,
            )
            db.add(user)
            created += 1
    if created:
        db.commit()
    return {"demo_users_created": created}


def create_initial_admin(
    db: Session,
    email: str,
    full_name: str,
    password: str,
) -> User:
    """Create an initial System Administrator without hardcoding any password."""
    seed_roles_and_permissions(db)
    normalized_email = email.strip().lower()
    existing = db.query(User).filter(User.email == normalized_email).first()
    if existing:
        raise ValueError(f"User with email '{normalized_email}' already exists.")

    if len(password) < 8:
        raise ValueError("Administrator password must be at least 8 characters long.")

    admin_role = db.query(Role).filter(Role.name == ROLE_SYSTEM_ADMIN).first()
    admin_user = User(
        full_name=full_name.strip(),
        email=normalized_email,
        hashed_password=hash_password(password),
        role_id=admin_role.id,
        is_active=True,
    )
    db.add(admin_user)
    db.commit()
    db.refresh(admin_user)
    return admin_user


def import_baseline_dataset_to_db(
    db: Session,
    dataset_name: str = "Bank Marketing Full",
    limit: int | None = None,
) -> dict:
    """Validate and idempotently import the project CSV dataset into MySQL customers."""
    from app.services.dataset_service_db import import_dataset_customers
    from app.utils.file_validation import read_and_validate_csv

    if not DATASET_PATH.exists():
        raise FileNotFoundError(f"Expected dataset file not found at: {DATASET_PATH}")

    seed_roles_and_permissions(db)
    ds = db.query(Dataset).filter(Dataset.name == dataset_name).first()
    if not ds:
        raise LookupError(f"Dataset '{dataset_name}' is not registered in datasets table.")

    if ds.active_version_id:
        ver = db.query(DatasetVersion).filter(DatasetVersion.id == ds.active_version_id).first()
        if ver and not ver.columns_metadata_json:
            _, meta = read_and_validate_csv(DATASET_PATH)
            ver.total_records = meta["total_records"]
            ver.total_columns = meta["total_columns"]
            ver.missing_values_count = meta["missing_values_count"]
            ver.duplicate_records_count = meta["duplicate_records_count"]
            ver.columns_metadata_json = meta["columns_metadata_json"]
            db.commit()

    return import_dataset_customers(
        db=db,
        dataset_id=ds.id,
        user_id=None,
        limit=limit,
        deduplicate_by_fingerprint=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="BankReach AI Database Seed & Admin CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("init-rbac", help="Idempotently seed roles, permissions, and default settings")

    import_parser = subparsers.add_parser(
        "import-dataset",
        help="Validate and idempotently import the project bank marketing CSV into MySQL",
    )
    import_parser.add_argument("--dataset-name", default="Bank Marketing Full")
    import_parser.add_argument("--limit", type=int, default=None)

    admin_parser = subparsers.add_parser("create-admin", help="Create an initial System Administrator")
    admin_parser.add_argument("--email", required=True, help="Administrator email address")
    admin_parser.add_argument("--name", required=True, help="Administrator full name")

    args = parser.parse_args()
    db = SessionLocal()
    try:
        if args.command == "init-rbac":
            res = seed_roles_and_permissions(db)
            print(f"RBAC seed complete: {res}")
        elif args.command == "import-dataset":
            res = import_baseline_dataset_to_db(
                db,
                dataset_name=args.dataset_name,
                limit=args.limit,
            )
            print(f"Dataset import summary: {res}")
        elif args.command == "create-admin":
            password = os.getenv("ADMIN_INITIAL_PASSWORD")
            if not password:
                password = getpass.getpass("Enter administrator password (min 8 chars): ")
                confirm = getpass.getpass("Confirm administrator password: ")
                if password != confirm:
                    print("Error: Passwords do not match.", file=sys.stderr)
                    sys.exit(1)
            user = create_initial_admin(db, email=args.email, full_name=args.name, password=password)
            print(f"System Administrator created: {user.email} (id={user.id})")
    finally:
        db.close()


if __name__ == "__main__":
    main()
