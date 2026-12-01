"""Phase 3 tests: JWT auth, bcrypt hashing, RBAC permissions, and idempotent seeding."""

import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.security import create_access_token, hash_password, verify_password  # noqa: E402
from app.database import create_db_engine, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.governance import ActivityLog  # noqa: E402
from app.models.role import Permission, Role  # noqa: E402
from app.models.user import User  # noqa: E402
from app.seed import create_initial_admin, seed_roles_and_permissions  # noqa: E402


@pytest.fixture()
def auth_client(tmp_path):
    """Provide an isolated migrated SQLite DB, TestClient, and DB session factory."""
    db_file = tmp_path / "phase3_auth.db"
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

    # Seed roles & permissions once
    seed_db = TestingSessionLocal()
    seed_roles_and_permissions(seed_db)
    seed_db.close()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, TestingSessionLocal
    app.dependency_overrides.clear()
    test_engine.dispose()


def test_password_hashing_and_jwt_expiration():
    """Verify bcrypt hashing and JWT expiration rejection."""
    raw = "StrongAnalystPass!2026"
    hashed = hash_password(raw)
    assert hashed != raw
    assert hashed.startswith("$2")
    assert verify_password(raw, hashed) is True
    assert verify_password("WrongPass", hashed) is False

    expired_token = create_access_token(
        subject="1",
        role_name="Data Analyst",
        expires_delta=timedelta(seconds=-5),
    )
    with TestClient(app) as client:
        res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired_token}"})
        assert res.status_code == 401


def test_seed_idempotency(auth_client):
    """Verify running seed_roles_and_permissions repeatedly creates no duplicates."""
    _, SessionMaker = auth_client
    db = SessionMaker()
    try:
        seed_roles_and_permissions(db)
        seed_roles_and_permissions(db)
        roles = db.query(Role).all()
        perms = db.query(Permission).all()
        assert {r.name for r in roles} == {"Data Analyst", "System Administrator", "Call Agent"}
        assert len(perms) == 29
    finally:
        db.close()


def test_registration_login_logout_and_activity_logs(auth_client):
    """Verify registration, duplicate email, invalid login, logout revocation, and logs."""
    client, SessionMaker = auth_client

    # Cannot self-register as System Administrator
    admin_reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "Fake Admin",
            "email": "fakeadmin@bankreach.ai",
            "password": "Password123!",
            "role_name": "System Administrator",
        },
    )
    assert admin_reg.status_code == 403

    # Register Data Analyst
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "Ananya Rao",
            "email": "ananya@bankreach.ai",
            "password": "AnalystPassword123!",
            "role_name": "Data Analyst",
        },
    )
    assert reg.status_code == 201, reg.text
    assert reg.json()["role"] == "Data Analyst"

    # Duplicate email rejected
    dup = client.post(
        "/api/auth/register",
        json={
            "full_name": "Ananya Dup",
            "email": "ananya@bankreach.ai",
            "password": "AnalystPassword123!",
            "role_name": "Data Analyst",
        },
    )
    assert dup.status_code == 409

    # Invalid login
    bad_login = client.post(
        "/api/auth/login",
        json={"email": "ananya@bankreach.ai", "password": "WrongPassword"},
    )
    assert bad_login.status_code == 401

    # Valid login
    login_res = client.post(
        "/api/auth/login",
        json={"email": "ananya@bankreach.ai", "password": "AnalystPassword123!"},
    )
    assert login_res.status_code == 200, login_res.text
    token = login_res.json()["access_token"]

    # Token works on /me
    me_res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_res.status_code == 200
    assert me_res.json()["email"] == "ananya@bankreach.ai"

    # Logout revokes token
    logout_res = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert logout_res.status_code == 200

    after_logout = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert after_logout.status_code == 401

    # Verify activity logs captured events
    db = SessionMaker()
    try:
        actions = [a.action for a in db.query(ActivityLog).all()]
        assert "REGISTER" in actions
        assert "LOGIN_FAILED" in actions
        assert "LOGIN_SUCCESS" in actions
        assert "LOGOUT" in actions
    finally:
        db.close()


def test_rbac_role_restrictions(auth_client):
    """Verify backend RBAC enforcement for Data Analyst, Call Agent, and System Admin."""
    client, SessionMaker = auth_client

    # Unauthenticated request blocked
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/rbac/analyst-check").status_code == 401

    # Create Data Analyst & Call Agent via API, and Admin via CLI helper
    client.post(
        "/api/auth/register",
        json={
            "full_name": "Analyst User",
            "email": "analyst@bankreach.ai",
            "password": "AnalystPass123!",
            "role_name": "Data Analyst",
        },
    )
    client.post(
        "/api/auth/register",
        json={
            "full_name": "Agent User",
            "email": "agent@bankreach.ai",
            "password": "AgentPass123!",
            "role_name": "Call Agent",
        },
    )
    db = SessionMaker()
    try:
        create_initial_admin(
            db,
            email="admin@bankreach.ai",
            full_name="System Admin",
            password="AdminSecretPass123!",
        )
    finally:
        db.close()

    analyst_token = client.post(
        "/api/auth/login", json={"email": "analyst@bankreach.ai", "password": "AnalystPass123!"}
    ).json()["access_token"]
    agent_token = client.post(
        "/api/auth/login", json={"email": "agent@bankreach.ai", "password": "AgentPass123!"}
    ).json()["access_token"]
    admin_token = client.post(
        "/api/auth/login", json={"email": "admin@bankreach.ai", "password": "AdminSecretPass123!"}
    ).json()["access_token"]

    # Data Analyst: allowed analyst-check, forbidden admin-check & agent-check
    assert client.get("/api/auth/rbac/analyst-check", headers={"Authorization": f"Bearer {analyst_token}"}).status_code == 200
    assert client.get("/api/auth/rbac/admin-check", headers={"Authorization": f"Bearer {analyst_token}"}).status_code == 403
    assert client.get("/api/auth/rbac/agent-check", headers={"Authorization": f"Bearer {analyst_token}"}).status_code == 403

    # Call Agent: allowed agent-check, forbidden admin-check & analyst-check
    assert client.get("/api/auth/rbac/agent-check", headers={"Authorization": f"Bearer {agent_token}"}).status_code == 200
    assert client.get("/api/auth/rbac/admin-check", headers={"Authorization": f"Bearer {agent_token}"}).status_code == 403
    assert client.get("/api/auth/rbac/analyst-check", headers={"Authorization": f"Bearer {agent_token}"}).status_code == 403

    # System Administrator: allowed all
    assert client.get("/api/auth/rbac/admin-check", headers={"Authorization": f"Bearer {admin_token}"}).status_code == 200
    assert client.get("/api/auth/rbac/analyst-check", headers={"Authorization": f"Bearer {admin_token}"}).status_code == 200
    assert client.get("/api/auth/rbac/agent-check", headers={"Authorization": f"Bearer {admin_token}"}).status_code == 200
