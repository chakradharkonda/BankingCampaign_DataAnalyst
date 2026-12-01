"""Phase 7 tests: Campaign Analytics, Model Performance, CSV/PDF Reports, RBAC, and Agent Isolation."""

import csv
import io
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import joblib
import pytest
from fastapi.testclient import TestClient
from sklearn.dummy import DummyClassifier
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.services.dataset_service_db as ds_service  # noqa: E402
import app.services.model_service as model_svc  # noqa: E402
from app.database import create_db_engine, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.customer import Customer  # noqa: E402
from app.models.prediction import Prediction  # noqa: E402
from app.seed import create_initial_admin, seed_roles_and_permissions  # noqa: E402

SAMPLE_CSV = (
    "age;job;marital;education;default;housing;loan;contact;month;day_of_week;"
    "duration;campaign;pdays;previous;poutcome;emp.var.rate;cons.price.idx;cons.conf.idx;euribor3m;nr.employed;y\n"
    "70;retired;married;university.degree;no;yes;no;cellular;oct;thu;300;1;3;2;success;-1.1;94.601;-49.5;0.985;4963.6;yes\n"
    "56;housemaid;married;basic.4y;no;no;no;telephone;may;mon;261;1;999;0;nonexistent;1.1;93.994;-36.4;4.857;5191.0;no\n"
    "35;technician;single;university.degree;no;yes;no;cellular;may;tue;120;2;999;0;nonexistent;-1.8;92.893;-46.2;1.299;5099.1;no\n"
    "62;retired;divorced;high.school;no;yes;no;cellular;nov;fri;240;1;6;1;success;-1.1;94.767;-50.8;1.031;4963.6;yes\n"
)


@pytest.fixture()
def phase7_empty_env(tmp_path, monkeypatch):
    """Isolated migrated & seeded DB with 0 customers and 0 predictions."""
    monkeypatch.setattr(ds_service, "DATASET_STORAGE_DIR", tmp_path / "datasets_storage")
    monkeypatch.setattr(model_svc, "MODEL_STORAGE_DIR", tmp_path / "models_storage")

    db_file = tmp_path / "phase7_empty.db"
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
        email="admin7@bankreach.ai",
        full_name="Admin Seven",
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
                "full_name": "Analyst Seven",
                "email": "analyst7@bankreach.ai",
                "password": "AnalystPassword123!",
                "role_name": "Data Analyst",
            },
        )
        a1 = client.post(
            "/api/auth/register",
            json={
                "full_name": "Agent Alpha",
                "email": "agent7_a@bankreach.ai",
                "password": "AgentPassword123!",
                "role_name": "Call Agent",
            },
        ).json()
        a2 = client.post(
            "/api/auth/register",
            json={
                "full_name": "Agent Beta",
                "email": "agent7_b@bankreach.ai",
                "password": "AgentPassword123!",
                "role_name": "Call Agent",
            },
        ).json()

        admin_token = client.post(
            "/api/auth/login",
            json={"email": "admin7@bankreach.ai", "password": "AdminPassword123!"},
        ).json()["access_token"]
        analyst_token = client.post(
            "/api/auth/login",
            json={"email": "analyst7@bankreach.ai", "password": "AnalystPassword123!"},
        ).json()["access_token"]
        agent1_token = client.post(
            "/api/auth/login",
            json={"email": "agent7_a@bankreach.ai", "password": "AgentPassword123!"},
        ).json()["access_token"]
        agent2_token = client.post(
            "/api/auth/login",
            json={"email": "agent7_b@bankreach.ai", "password": "AgentPassword123!"},
        ).json()["access_token"]

        yield {
            "client": client,
            "tmp_path": tmp_path,
            "SessionMaker": TestingSessionLocal,
            "admin_headers": {"Authorization": f"Bearer {admin_token}"},
            "analyst_headers": {"Authorization": f"Bearer {analyst_token}"},
            "agent1_id": a1["id"],
            "agent2_id": a2["id"],
            "agent1_headers": {"Authorization": f"Bearer {agent1_token}"},
            "agent2_headers": {"Authorization": f"Bearer {agent2_token}"},
        }
    app.dependency_overrides.clear()
    test_engine.dispose()


@pytest.fixture()
def phase7_populated_env(phase7_empty_env):
    """Populates dataset, 4 imported customers + 1 manual customer, predictions, assignments, and calls."""
    client = phase7_empty_env["client"]
    ah = phase7_empty_env["analyst_headers"]
    g1 = phase7_empty_env["agent1_headers"]
    g2 = phase7_empty_env["agent2_headers"]
    a1_id = phase7_empty_env["agent1_id"]
    a2_id = phase7_empty_env["agent2_id"]
    SessionMaker = phase7_empty_env["SessionMaker"]

    up = client.post(
        "/api/datasets/upload",
        headers=ah,
        data={"name": "Phase7 Campaign"},
        files={"file": ("phase7.csv", SAMPLE_CSV.encode("utf-8"), "text/csv")},
    )
    assert up.status_code == 201, up.text
    ds_id = up.json()["id"]
    imp = client.post(f"/api/datasets/{ds_id}/import-customers", headers=ah)
    assert imp.status_code == 200
    assert imp.json()["imported_count"] == 4

    # Add 1 manual customer (unassigned to any dataset, no historical_y)
    manual = client.post(
        "/api/customers",
        headers=ah,
        json={
            "customer_code": "P7-MANUAL-001",
            "age": 41,
            "job": "admin.",
            "marital": "married",
            "education": "university.degree",
            "default": "no",
            "housing": "yes",
            "loan": "no",
            "contact": "cellular",
            "month": "may",
            "day_of_week": "wed",
            "campaign": 1,
            "pdays": 999,
            "previous": 0,
            "poutcome": "nonexistent",
            "emp_var_rate": -1.8,
            "cons_price_idx": 92.893,
            "cons_conf_idx": -46.2,
            "euribor3m": 1.299,
            "nr_employed": 5099.1,
        },
    ).json()

    customers = client.get("/api/customers?limit=20", headers=ah).json()["customers"]
    all_ids = [c["id"] for c in customers]
    batch = client.post("/api/predictions/batch", headers=ah, json={"customer_ids": all_ids})
    assert batch.status_code == 200

    # Re-predict manual customer once so we test latest-prediction deduplication for priority tiers
    p_extra = client.post("/api/predictions/single", headers=ah, json={"customer_id": manual["id"]})
    assert p_extra.status_code == 200

    # Backdate the very first prediction by 10 days for date-range filtering tests
    db = SessionMaker()
    try:
        first_pred = db.query(Prediction).order_by(Prediction.id.asc()).first()
        first_pred.created_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=10)
        db.commit()
        old_pred_id = first_pred.id
    finally:
        db.close()

    # Assign 1st customer to Agent 1 and 2nd customer to Agent 2 (leave others unassigned)
    c1_id = all_ids[0]
    c2_id = all_ids[1]
    assert client.post("/api/assignments", headers=ah, json={"customer_id": c1_id, "agent_id": a1_id}).status_code == 201
    assert client.post("/api/assignments", headers=ah, json={"customer_id": c2_id, "agent_id": a2_id}).status_code == 201

    # Record calls for Agent 1 and Agent 2
    assert client.post(
        "/api/agent/calls",
        headers=g1,
        json={
            "customer_id": c1_id,
            "contact_status": "Subscribed",
            "call_outcome": "Successfully Subscribed",
            "notes": "Confirmed subscription",
        },
    ).status_code == 201
    assert client.post(
        "/api/agent/calls",
        headers=g2,
        json={
            "customer_id": c2_id,
            "contact_status": "Contacted",
            "call_outcome": "No Response",
            "notes": "Left voicemail",
        },
    ).status_code == 201

    return {
        **phase7_empty_env,
        "dataset_id": ds_id,
        "all_customer_ids": all_ids,
        "c1_id": c1_id,
        "c2_id": c2_id,
        "old_pred_id": old_pred_id,
    }


def test_empty_dataset_and_empty_predictions_scenarios(phase7_empty_env):
    """Analytics and CSV/PDF reports handle 0 customers and 0 predictions gracefully."""
    client = phase7_empty_env["client"]
    ah = phase7_empty_env["analyst_headers"]

    ov = client.get("/api/analytics/overview", headers=ah)
    assert ov.status_code == 200, ov.text
    ov_data = ov.json()
    assert ov_data["total_customers"] == 0
    assert ov_data["total_predictions"] == 0
    assert ov_data["predicted_subscription_percentage"] == 0.0
    assert ov_data["historical_outcomes"]["customers_with_historical_label"] == 0
    assert ov_data["historical_outcomes"]["historical_subscription_rate_percent"] is None

    seg = client.get("/api/analytics/segments", headers=ah)
    assert seg.status_code == 200
    assert seg.json()["total_customers"] == 0
    assert seg.json()["by_job"] == []

    preds = client.get("/api/analytics/predictions", headers=ah)
    assert preds.status_code == 200
    assert preds.json()["total_predictions"] == 0
    assert len(preds.json()["probability_distribution"]) == 10
    assert all(b["count"] == 0 for b in preds.json()["probability_distribution"])

    mp = client.get("/api/analytics/model-performance", headers=ah)
    assert mp.status_code == 200
    assert mp.json()["active_model"]["version_tag"] == "v1.0.0"
    assert mp.json()["active_model"]["prediction_count"] == 0

    for rtype in [
        "campaign_summary",
        "customer_segmentation",
        "prediction_results",
        "contact_prioritization",
        "call_agent_performance",
        "historical_outcomes",
    ]:
        csv_res = client.get(f"/api/reports/export/csv?report_type={rtype}", headers=ah)
        assert csv_res.status_code == 200, f"Empty CSV failed for {rtype}: {csv_res.text}"
        assert "text/csv" in csv_res.headers["content-type"]

        pdf_res = client.get(f"/api/reports/export/pdf?report_type={rtype}", headers=ah)
        assert pdf_res.status_code == 200, f"Empty PDF failed for {rtype}"
        assert pdf_res.headers["content-type"] == "application/pdf"
        assert pdf_res.content.startswith(b"%PDF-")


def test_analytics_overview_segments_predictions_and_model_performance(phase7_populated_env):
    """Verify KPI accuracy, 7-dimension segmentation, prediction distributions, and model metrics."""
    client = phase7_populated_env["client"]
    ah = phase7_populated_env["analyst_headers"]
    adm = phase7_populated_env["admin_headers"]
    ds_id = phase7_populated_env["dataset_id"]
    tmp_path = phase7_populated_env["tmp_path"]
    SessionMaker = phase7_populated_env["SessionMaker"]

    # 1. Dashboard Overview KPI accuracy
    ov = client.get("/api/analytics/overview", headers=ah)
    assert ov.status_code == 200, ov.text
    ov_data = ov.json()
    assert ov_data["total_customers"] == 5
    assert ov_data["total_scored_customers"] == 5
    assert ov_data["total_predictions"] == 6  # 5 batch + 1 extra
    assert ov_data["predicted_subscribers"] + ov_data["predicted_non_subscribers"] == 6
    # Priority customer counts come from latest prediction per customer (sum == 5)
    prio_sum = (
        ov_data["high_priority_customers"]
        + ov_data["medium_priority_customers"]
        + ov_data["low_priority_customers"]
    )
    assert prio_sum == 5
    # Historical outcomes strictly separated from ML predictions (only 4 imported CSV customers have historical_y)
    hist = ov_data["historical_outcomes"]
    assert hist["customers_with_historical_label"] == 4
    assert hist["historical_subscribers"] == 2
    assert hist["historical_non_subscribers"] == 2
    assert hist["historical_subscription_rate_percent"] == 50.0
    # Outreach summary
    camp = ov_data["campaign_performance"]
    assert camp["assigned_customers"] == 2
    assert camp["total_calls_logged"] == 2
    assert camp["outreach_subscribed_count"] == 1

    # Dataset filter narrows to the 4 imported CSV customers
    ov_ds = client.get(f"/api/analytics/overview?dataset_id={ds_id}", headers=ah).json()
    assert ov_ds["total_customers"] == 4
    assert ov_ds["total_predictions"] == 4

    # 2. Segmentation across all 7 dimensions + filtering + cross-comparison
    seg = client.get(
        "/api/analytics/segments?compare_primary=job&compare_secondary=contact",
        headers=ah,
    )
    assert seg.status_code == 200, seg.text
    sdata = seg.json()
    assert sdata["total_customers"] == 5
    for key in ["by_job", "by_education", "by_marital", "by_contact", "by_month", "by_poutcome", "by_contact_status"]:
        assert sum(item["total_customers"] for item in sdata[key]) == 5
    assert len(sdata["cross_comparison"]) >= 1
    assert sum(c["total_customers"] for c in sdata["cross_comparison"]) == 5

    # Segment filtering
    seg_retired = client.get("/api/analytics/segments?job=retired", headers=ah).json()
    assert seg_retired["total_customers"] == 2
    assert len(seg_retired["by_job"]) == 1 and seg_retired["by_job"][0]["segment"] == "retired"

    # Invalid compare dimension -> 400
    assert client.get("/api/analytics/segments?compare_primary=invalid_col", headers=ah).status_code == 400

    # 3. Prediction distribution, histogram, trends, dataset & campaign counts, date-range filtering
    pred_an = client.get("/api/analytics/predictions", headers=ah)
    assert pred_an.status_code == 200, pred_an.text
    pdata = pred_an.json()
    assert pdata["total_predictions"] == 6
    assert sum(pdata["prediction_distribution"].values()) == 6
    assert sum(pdata["priority_distribution"].values()) == 6
    assert sum(b["count"] for b in pdata["probability_distribution"]) == 6
    assert len(pdata["trends_over_time"]) == 2  # today + 10 days ago
    assert len(pdata["model_version_comparisons"]) >= 1
    assert sum(d["prediction_count"] for d in pdata["by_dataset"]) == 6
    assert sum(c["prediction_count"] for c in pdata["by_campaign_month"]) == 6

    # Date-range filtering excludes the backdated prediction
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    pred_recent = client.get(
        f"/api/analytics/predictions?date_from={today_str}&date_to={today_str}",
        headers=ah,
    ).json()
    assert pred_recent["total_predictions"] == 5

    # 4. Model performance metrics retrieved from model_versions (never inferred)
    mp = client.get("/api/analytics/model-performance", headers=ah)
    assert mp.status_code == 200
    active_m = mp.json()["active_model"]
    assert active_m["accuracy"] == 0.8686
    assert active_m["precision_score"] == 0.4380
    assert active_m["recall_score"] == 0.5862
    assert active_m["f1_score"] == 0.5014
    assert active_m["roc_auc"] == 0.8047
    assert active_m["prediction_count"] == 6

    # Upload an un-evaluated candidate model with None metrics -> verify None stays None
    rf_id = mp.json()["models"][0]["id"]
    dummy_path = tmp_path / "dummy_p7.joblib"
    joblib.dump({"model": DummyClassifier(), "feature_columns": ["age"]}, dummy_path)
    up_mv = client.post(
        f"/api/models/{rf_id}/versions",
        headers=adm,
        data={"version_tag": "v7.0.0-unscored", "activate": "false"},
        files={"file": ("dummy_p7.joblib", dummy_path.read_bytes(), "application/octet-stream")},
    )
    assert up_mv.status_code == 201
    mp2 = client.get("/api/analytics/model-performance", headers=ah).json()
    unscored = next(v for v in mp2["models"][0]["versions"] if v["version_tag"] == "v7.0.0-unscored")
    assert unscored["accuracy"] is None
    assert unscored["roc_auc"] is None
    assert unscored["prediction_count"] == 0

    # Verify DB rows remain consistent
    db = SessionMaker()
    try:
        assert db.query(Customer).count() == 5
    finally:
        db.close()


def test_reports_csv_pdf_filtering_rbac_and_agent_isolation(phase7_populated_env):
    """Verify CSV/PDF exports, date/dataset/priority filters, RBAC, and Call Agent isolation."""
    client = phase7_populated_env["client"]
    ah = phase7_populated_env["analyst_headers"]
    adm = phase7_populated_env["admin_headers"]
    g1 = phase7_populated_env["agent1_headers"]
    g2 = phase7_populated_env["agent2_headers"]
    ds_id = phase7_populated_env["dataset_id"]

    # Unauthenticated blocked
    assert client.get("/api/analytics/overview").status_code == 401
    assert client.get("/api/reports").status_code == 401
    assert client.get("/api/reports/export/csv?report_type=campaign_summary").status_code == 401

    # Call Agent blocked from /api/analytics/*
    for ep in [
        "/api/analytics/overview",
        "/api/analytics/segments",
        "/api/analytics/predictions",
        "/api/analytics/model-performance",
    ]:
        assert client.get(ep, headers=g1).status_code == 403

    # Analyst report catalog & permissions (no system_summary)
    analyst_cat = client.get("/api/reports", headers=ah)
    assert analyst_cat.status_code == 200
    analyst_types = {r["report_type"] for r in analyst_cat.json()["available_reports"]}
    assert {
        "campaign_summary",
        "customer_segmentation",
        "prediction_results",
        "contact_prioritization",
        "call_agent_performance",
        "historical_outcomes",
    } == analyst_types
    assert client.get("/api/reports?report_type=system_summary", headers=ah).status_code == 403

    # Admin can access system_summary and it leaks no secrets/passwords/tokens
    sys_rep = client.get("/api/reports?report_type=system_summary", headers=adm)
    assert sys_rep.status_code == 200
    sys_text = sys_rep.text.lower()
    assert "hashed_password" not in sys_text
    assert "secret_key" not in sys_text
    assert "bearer" not in sys_text

    # Analyst JSON + CSV + PDF exports for campaign reports
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    csv_pred = client.get(
        f"/api/reports/export/csv?report_type=prediction_results&dataset_id={ds_id}&date_from={today_str}",
        headers=ah,
    )
    assert csv_pred.status_code == 200
    assert "text/csv" in csv_pred.headers["content-type"]
    assert csv_pred.headers.get("X-Report-Generated-At")
    assert "BankReach Tuned Random Forest" in csv_pred.headers.get("X-Model-Version", "")
    parsed_rows = list(csv.DictReader(io.StringIO(csv_pred.text)))
    # Dataset has 4 predictions, minus 1 backdated prediction = 3 rows
    assert len(parsed_rows) == 3
    assert all(r["Model_Version"].startswith("BankReach Tuned Random Forest") for r in parsed_rows)

    # Priority filter on prioritization CSV
    csv_prio = client.get(
        "/api/reports/export/csv?report_type=contact_prioritization&priority=High%20Priority",
        headers=ah,
    )
    assert csv_prio.status_code == 200
    prio_rows = list(csv.DictReader(io.StringIO(csv_prio.text)))
    assert all(r["Priority_Category"] == "High Priority" for r in prio_rows)

    # PDF export checks across multiple report types
    for rtype in ["campaign_summary", "customer_segmentation", "contact_prioritization", "historical_outcomes"]:
        pdf_res = client.get(f"/api/reports/export/pdf?report_type={rtype}", headers=ah)
        assert pdf_res.status_code == 200
        assert pdf_res.headers["content-type"] == "application/pdf"
        assert pdf_res.content.startswith(b"%PDF-")
        assert b"%%EOF" in pdf_res.content[-1024:]
        assert len(pdf_res.content) > 1000

    # Call Agent RBAC & strict data isolation
    g1_cat = client.get("/api/reports", headers=g1)
    assert g1_cat.status_code == 200
    g1_types = {r["report_type"] for r in g1_cat.json()["available_reports"]}
    assert g1_types == {"prediction_results", "contact_prioritization", "call_agent_performance"}

    # Call Agent blocked from global campaign/segmentation/historical/system reports
    for blocked_type in ["campaign_summary", "customer_segmentation", "historical_outcomes", "system_summary"]:
        assert client.get(f"/api/reports?report_type={blocked_type}", headers=g1).status_code == 403
        assert client.get(f"/api/reports/export/csv?report_type={blocked_type}", headers=g1).status_code == 403
        assert client.get(f"/api/reports/export/pdf?report_type={blocked_type}", headers=g1).status_code == 403

    # Agent 1 sees ONLY their 1 assigned customer in prioritization & prediction reports
    g1_prio = client.get("/api/reports?report_type=contact_prioritization", headers=g1)
    assert g1_prio.status_code == 200
    assert g1_prio.json()["scope"] == "assigned_only"
    assert g1_prio.json()["total_rows"] == 1
    g1_cust_code = g1_prio.json()["rows"][0]["Customer_Code"]

    g2_prio = client.get("/api/reports?report_type=contact_prioritization", headers=g2)
    assert g2_prio.status_code == 200
    assert g2_prio.json()["total_rows"] == 1
    g2_cust_code = g2_prio.json()["rows"][0]["Customer_Code"]
    assert g1_cust_code != g2_cust_code

    # Agent 1 CSV export is also isolated to g1_cust_code (2 predictions exist for P7-MANUAL-001)
    g1_csv = client.get("/api/reports/export/csv?report_type=prediction_results", headers=g1)
    assert g1_csv.status_code == 200
    g1_csv_rows = list(csv.DictReader(io.StringIO(g1_csv.text)))
    assert len(g1_csv_rows) == 2
    assert all(r["Customer_Code"] == g1_cust_code for r in g1_csv_rows)

    # Agent 1 call_agent_performance report shows ONLY Agent 1 (not Agent 2)
    g1_perf = client.get("/api/reports?report_type=call_agent_performance", headers=g1)
    assert g1_perf.status_code == 200
    assert g1_perf.json()["total_rows"] == 1
    assert g1_perf.json()["rows"][0]["Agent_ID"] == phase7_populated_env["agent1_id"]
    assert g1_perf.json()["rows"][0]["Subscribed_Outcomes"] == 1

    # Agent 1 PDF export succeeds for authorized report
    g1_pdf = client.get("/api/reports/export/pdf?report_type=contact_prioritization", headers=g1)
    assert g1_pdf.status_code == 200
    assert g1_pdf.content.startswith(b"%PDF-")
