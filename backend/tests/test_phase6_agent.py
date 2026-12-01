"""Phase 6 tests: Call Agent dashboard, assigned customer isolation, calls, follow-ups, and assignments."""

import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import create_db_engine, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import create_initial_admin, seed_roles_and_permissions  # noqa: E402


@pytest.fixture()
def agent_env(tmp_path):
    """Isolated migrated DB with 1 analyst, 1 admin, 2 Call Agents, and 2 scored customers."""
    db_file = tmp_path / "phase6.db"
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
    create_initial_admin(seed_db, email="admin6@bankreach.ai", full_name="Admin Six", password="AdminPassword123!")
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
            json={"full_name": "Analyst Six", "email": "analyst6@bankreach.ai", "password": "AnalystPassword123!", "role_name": "Data Analyst"},
        )
        a1_reg = client.post(
            "/api/auth/register",
            json={"full_name": "Agent Alpha", "email": "agent_a@bankreach.ai", "password": "AgentPassword123!", "role_name": "Call Agent"},
        )
        a2_reg = client.post(
            "/api/auth/register",
            json={"full_name": "Agent Beta", "email": "agent_b@bankreach.ai", "password": "AgentPassword123!", "role_name": "Call Agent"},
        )

        analyst_token = client.post("/api/auth/login", json={"email": "analyst6@bankreach.ai", "password": "AnalystPassword123!"}).json()["access_token"]
        a1_token = client.post("/api/auth/login", json={"email": "agent_a@bankreach.ai", "password": "AgentPassword123!"}).json()["access_token"]
        a2_token = client.post("/api/auth/login", json={"email": "agent_b@bankreach.ai", "password": "AgentPassword123!"}).json()["access_token"]

        ah = {"Authorization": f"Bearer {analyst_token}"}
        c1 = client.post(
            "/api/customers",
            headers=ah,
            json={
                "customer_code": "AG-001", "age": 70, "job": "retired", "marital": "married",
                "education": "university.degree", "default": "no", "housing": "yes", "loan": "no",
                "contact": "cellular", "month": "oct", "day_of_week": "thu", "campaign": 1,
                "pdays": 3, "previous": 2, "poutcome": "success", "emp_var_rate": -1.1,
                "cons_price_idx": 94.601, "cons_conf_idx": -49.5, "euribor3m": 0.985, "nr_employed": 4963.6,
            },
        ).json()["id"]
        c2 = client.post(
            "/api/customers",
            headers=ah,
            json={
                "customer_code": "AG-002", "age": 35, "job": "technician", "marital": "single",
                "education": "university.degree", "default": "no", "housing": "no", "loan": "no",
                "contact": "telephone", "month": "may", "day_of_week": "mon", "campaign": 2,
                "pdays": 999, "previous": 0, "poutcome": "nonexistent", "emp_var_rate": 1.1,
                "cons_price_idx": 93.994, "cons_conf_idx": -36.4, "euribor3m": 4.857, "nr_employed": 5191.0,
            },
        ).json()["id"]
        client.post("/api/predictions/batch", headers=ah, json={"customer_ids": [c1, c2]})

        yield {
            "client": client,
            "analyst_headers": ah,
            "agent1_id": a1_reg.json()["id"],
            "agent2_id": a2_reg.json()["id"],
            "agent1_headers": {"Authorization": f"Bearer {a1_token}"},
            "agent2_headers": {"Authorization": f"Bearer {a2_token}"},
            "c1": c1,
            "c2": c2,
        }
    app.dependency_overrides.clear()
    test_engine.dispose()


def test_assignments_isolation_calls_and_followups(agent_env):
    """Verify two-agent isolation, assignment/reassignment, call notes, and follow-up validation."""
    client = agent_env["client"]
    ah = agent_env["analyst_headers"]
    g1 = agent_env["agent1_headers"]
    g2 = agent_env["agent2_headers"]
    a1_id = agent_env["agent1_id"]
    a2_id = agent_env["agent2_id"]
    c1, c2 = agent_env["c1"], agent_env["c2"]

    # Call Agents cannot assign customers
    assert client.post("/api/assignments", headers=g1, json={"customer_id": c1, "agent_id": a1_id}).status_code == 403

    # Analyst assigns c1 -> Agent 1 and c2 -> Agent 2
    as1 = client.post("/api/assignments", headers=ah, json={"customer_id": c1, "agent_id": a1_id})
    assert as1.status_code == 201, as1.text
    as2 = client.post("/api/assignments", headers=ah, json={"customer_id": c2, "agent_id": a2_id})
    assert as2.status_code == 201

    # Duplicate active assignment rejected with 409
    assert client.post("/api/assignments", headers=ah, json={"customer_id": c1, "agent_id": a2_id}).status_code == 409

    # Workload endpoint shows 1 each
    wl = client.get("/api/assignments/agent-workload", headers=ah).json()
    assert any(w["agent_id"] == a1_id and w["active_assignments"] == 1 for w in wl)

    # Agent 1 sees ONLY c1, blocked from c2 (403)
    list1 = client.get("/api/agent/customers", headers=g1).json()
    assert list1["total"] == 1 and list1["customers"][0]["customer_id"] == c1
    assert client.get(f"/api/agent/customers/{c1}", headers=g1).status_code == 200
    assert client.get(f"/api/agent/customers/{c2}", headers=g1).status_code == 403

    # Agent 2 sees ONLY c2, blocked from c1 (403)
    list2 = client.get("/api/agent/customers", headers=g2).json()
    assert list2["total"] == 1 and list2["customers"][0]["customer_id"] == c2
    assert client.get(f"/api/agent/customers/{c1}", headers=g2).status_code == 403

    # Past follow-up date rejected (400)
    past_dt = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    bad_call = client.post(
        "/api/agent/calls",
        headers=g1,
        json={
            "customer_id": c1,
            "contact_status": "Follow-up Required",
            "call_outcome": "Requested Callback",
            "notes": "Call back later",
            "follow_up_date": past_dt,
        },
    )
    assert bad_call.status_code == 400

    # Agent 1 blocked from recording call on c2 (403)
    assert client.post(
        "/api/agent/calls",
        headers=g1,
        json={"customer_id": c2, "contact_status": "Contacted", "call_outcome": "No Response"},
    ).status_code == 403

    # Valid call outcome + future follow-up by Agent 1 on c1
    future_dt = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    good_call = client.post(
        "/api/agent/calls",
        headers=g1,
        json={
            "customer_id": c1,
            "contact_status": "Follow-up Required",
            "call_outcome": "Requested Callback",
            "notes": "Interested in 12-month term deposit.",
            "follow_up_date": future_dt,
        },
    )
    assert good_call.status_code == 201, good_call.text
    note_id = good_call.json()["id"]

    # Agent 2 cannot edit Agent 1's call note (403)
    assert client.put(
        f"/api/agent/calls/{note_id}",
        headers=g2,
        json={"notes": "Tampered"},
    ).status_code == 403

    # Agent 1 updates own call note & views upcoming follow-ups
    assert client.put(
        f"/api/agent/calls/{note_id}",
        headers=g1,
        json={"notes": "Confirmed callback time."},
    ).status_code == 200

    fups = client.get("/api/agent/followups?status_filter=upcoming", headers=g1).json()
    assert fups["total"] == 1

    # Complete follow-up
    assert client.patch(
        f"/api/agent/followups/{note_id}",
        headers=g1,
        json={"mark_completed": True},
    ).status_code == 200

    # Dashboard reflects real counts
    dash = client.get("/api/agent/dashboard", headers=g1).json()
    assert dash["total_assigned_customers"] == 1
    assert dash["completed_contacts"] == 1

    # Reassign c2 from Agent 2 to Agent 1
    as2_id = as2.json()["id"]
    reas = client.post(f"/api/assignments/{as2_id}/reassign", headers=ah, json={"new_agent_id": a1_id})
    assert reas.status_code == 200 and reas.json()["agent_id"] == a1_id
    assert client.get("/api/agent/customers", headers=g1).json()["total"] == 2
    assert client.get("/api/agent/customers", headers=g2).json()["total"] == 0
