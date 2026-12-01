"""Phase 5 tests: All 7 System Administrator modules, RBAC, audit logs, and backups."""

import os
import subprocess
import sys
from pathlib import Path

import joblib
import pytest
from fastapi.testclient import TestClient
from sklearn.dummy import DummyClassifier
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.services.backup_service as backup_svc  # noqa: E402
import app.services.model_service as model_svc  # noqa: E402
from app.database import create_db_engine, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import create_initial_admin, seed_roles_and_permissions  # noqa: E402


@pytest.fixture()
def admin_env(tmp_path, monkeypatch):
    """Isolated migrated DB + temp backup/model storage + admin/analyst/agent tokens."""
    monkeypatch.setattr(backup_svc, "BACKUP_STORAGE_DIR", tmp_path / "backups_storage")
    monkeypatch.setattr(model_svc, "MODEL_STORAGE_DIR", tmp_path / "models_storage")

    db_file = tmp_path / "phase5.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    env = os.environ.copy()
    env["DATABASE_URL"] = db_url
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )

    test_engine = create_db_engine(db_url)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    seed_db = TestingSessionLocal()
    seed_roles_and_permissions(seed_db)
    create_initial_admin(
        seed_db,
        email="sysadmin@bankreach.ai",
        full_name="Root Admin",
        password="AdminPassword123!",
    )
    seed_db.close()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        client.post(
            "/api/auth/register",
            json={
                "full_name": "Analyst Five",
                "email": "analyst5@bankreach.ai",
                "password": "AnalystPassword123!",
                "role_name": "Data Analyst",
            },
        )
        client.post(
            "/api/auth/register",
            json={
                "full_name": "Agent Five",
                "email": "agent5@bankreach.ai",
                "password": "AgentPassword123!",
                "role_name": "Call Agent",
            },
        )
        admin_token = client.post(
            "/api/auth/login",
            json={"email": "sysadmin@bankreach.ai", "password": "AdminPassword123!"},
        ).json()["access_token"]
        analyst_token = client.post(
            "/api/auth/login",
            json={"email": "analyst5@bankreach.ai", "password": "AnalystPassword123!"},
        ).json()["access_token"]
        agent_token = client.post(
            "/api/auth/login",
            json={"email": "agent5@bankreach.ai", "password": "AgentPassword123!"},
        ).json()["access_token"]

        yield {
            "client": client,
            "tmp_path": tmp_path,
            "admin_headers": {"Authorization": f"Bearer {admin_token}"},
            "analyst_headers": {"Authorization": f"Bearer {analyst_token}"},
            "agent_headers": {"Authorization": f"Bearer {agent_token}"},
        }
    app.dependency_overrides.clear()
    test_engine.dispose()


def test_user_and_role_permission_management(admin_env):
    """Verify user CRUD, password reset, self-protection, and live RBAC updates."""
    client = admin_env["client"]
    adm = admin_env["admin_headers"]
    ah = admin_env["analyst_headers"]
    gh = admin_env["agent_headers"]

    # Non-admins cannot access /api/users or /api/roles
    assert client.get("/api/users", headers=ah).status_code == 403
    assert client.get("/api/roles", headers=gh).status_code == 403

    # List roles & 29 permissions
    roles = client.get("/api/roles", headers=adm).json()
    assert len(roles) == 3
    perms = client.get("/api/roles/permissions", headers=adm).json()
    assert len(perms) == 29

    analyst_role = next(r for r in roles if r["name"] == "Data Analyst")
    agent_role = next(r for r in roles if r["name"] == "Call Agent")
    admin_role = next(r for r in roles if r["name"] == "System Administrator")

    # Create a new user as Admin
    created = client.post(
        "/api/users",
        headers=adm,
        json={
            "full_name": "New Agent",
            "email": "newagent@bankreach.ai",
            "password": "AgentPass123!",
            "role_id": agent_role["id"],
        },
    )
    assert created.status_code == 201, created.text
    uid = created.json()["id"]

    # Edit & reset password
    assert client.put(f"/api/users/{uid}", headers=adm, json={"full_name": "Updated Agent"}).status_code == 200
    assert client.post(
        f"/api/users/{uid}/reset-password",
        headers=adm,
        json={"new_password": "ResetPass123!"},
    ).status_code == 200

    # Login with new password succeeds
    login_new = client.post(
        "/api/auth/login",
        json={"email": "newagent@bankreach.ai", "password": "ResetPass123!"},
    )
    assert login_new.status_code == 200

    # Deactivate & delete user
    assert client.patch(f"/api/users/{uid}/status", headers=adm, json={"is_active": False}).status_code == 200
    assert client.delete(f"/api/users/{uid}", headers=adm).status_code == 200

    # Cannot remove roles.manage from System Administrator
    bad_role_upd = client.put(
        f"/api/roles/{admin_role['id']}/permissions",
        headers=adm,
        json={"permission_codes": ["users.read"]},
    )
    assert bad_role_upd.status_code == 400

    # Dynamically remove 'datasets.read' from Data Analyst -> takes effect immediately
    orig_perms = analyst_role["permissions"]
    reduced_perms = [p for p in orig_perms if p != "datasets.read"]
    assert client.put(
        f"/api/roles/{analyst_role['id']}/permissions",
        headers=adm,
        json={"permission_codes": reduced_perms},
    ).status_code == 200
    assert client.get("/api/datasets", headers=ah).status_code == 403

    # Restore Data Analyst permissions -> access returns immediately
    assert client.put(
        f"/api/roles/{analyst_role['id']}/permissions",
        headers=adm,
        json={"permission_codes": orig_perms},
    ).status_code == 200
    assert client.get("/api/datasets", headers=ah).status_code == 200


def test_model_management_monitoring_logs_and_backups(admin_env):
    """Verify ML model validation, monitoring, immutable audit logs, and backup/restore."""
    client = admin_env["client"]
    adm = admin_env["admin_headers"]
    ah = admin_env["analyst_headers"]
    tmp_path = admin_env["tmp_path"]

    # 1. ML Model Management
    models = client.get("/api/models", headers=adm).json()
    assert len(models) >= 1
    rf_model = models[0]
    assert rf_model["name"] == "BankReach Tuned Random Forest"

    # Reject invalid model file
    bad_up = client.post(
        f"/api/models/{rf_model['id']}/versions",
        headers=adm,
        data={"version_tag": "v2.0.0-bad"},
        files={"file": ("bad.pkl", b"not-a-joblib", "application/octet-stream")},
    )
    assert bad_up.status_code == 400

    # Upload valid .joblib bundle (inactive so Tuned RF stays active)
    dummy_bundle_path = tmp_path / "dummy_bundle.joblib"
    joblib.dump({"model": DummyClassifier(), "feature_columns": ["age", "campaign"]}, dummy_bundle_path)
    good_up = client.post(
        f"/api/models/{rf_model['id']}/versions",
        headers=adm,
        data={"version_tag": "v2.0.0-candidate", "accuracy": "0.89", "activate": "false"},
        files={"file": ("candidate.joblib", dummy_bundle_path.read_bytes(), "application/octet-stream")},
    )
    assert good_up.status_code == 201, good_up.text
    assert good_up.json()["status"] == "inactive"

    # 2. System Monitoring (forbidden for analyst, allowed for admin)
    assert client.get("/api/monitoring/health", headers=ah).status_code == 403
    h = client.get("/api/monitoring/health", headers=adm)
    assert h.status_code == 200 and h.json()["database_connected"] is True
    ov = client.get("/api/monitoring/overview", headers=adm)
    assert ov.status_code == 200 and ov.json()["total_users"] >= 3
    perf = client.get("/api/monitoring/performance", headers=adm)
    assert perf.status_code == 200 and perf.json()["process_memory_mb"] > 0

    # 3. Activity Logs (immutable)
    logs = client.get("/api/activity-logs?module=auth", headers=adm)
    assert logs.status_code == 200 and logs.json()["total"] >= 1
    assert client.delete("/api/activity-logs", headers=adm).status_code == 405

    # 4. Backup & Recovery
    b_res = client.post("/api/backups", headers=adm)
    assert b_res.status_code == 201, b_res.text
    bid = b_res.json()["id"]
    assert b_res.json()["checksum"]

    # Download authorized backup
    dl = client.get(f"/api/backups/{bid}/download", headers=adm)
    assert dl.status_code == 200
    assert "tables" in dl.text

    # Restore requires confirm=true
    no_confirm = client.post(f"/api/backups/{bid}/restore", headers=adm, json={"confirm": False})
    assert no_confirm.status_code == 400

    restored = client.post(f"/api/backups/{bid}/restore", headers=adm, json={"confirm": True})
    assert restored.status_code == 200
    assert restored.json()["status"] == "restored"

    # Delete backup
    assert client.delete(f"/api/backups/{bid}", headers=adm).status_code == 200

    # Update configurable threshold setting
    s_upd = client.put(
        "/api/backups/settings/high_priority_threshold",
        headers=adm,
        json={"setting_value": "0.75"},
    )
    assert s_upd.status_code == 200
