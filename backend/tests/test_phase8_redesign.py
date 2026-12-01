"""Stage 7-8 tests: Controlled Demo Mode, Dataset-based Batch ML, Age Segments, Report History, and Light-Mode UI."""

import json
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
PROJECT_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.services.dataset_service_db as ds_service  # noqa: E402
import app.services.model_service as model_svc  # noqa: E402
from app.database import create_db_engine, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import seed_roles_and_permissions  # noqa: E402
from app.utils.preprocessing import prepare_features_dataframe  # noqa: E402

SAMPLE_CSV = (
    "age;job;marital;education;default;housing;loan;contact;month;day_of_week;"
    "duration;campaign;pdays;previous;poutcome;emp.var.rate;cons.price.idx;cons.conf.idx;euribor3m;nr.employed;y\n"
    "25;student;single;university.degree;no;no;no;cellular;oct;thu;300;1;3;2;success;-1.1;94.601;-49.5;0.985;4963.6;yes\n"
    "45;technician;married;high.school;no;yes;no;telephone;may;mon;120;2;999;0;nonexistent;1.1;93.994;-36.4;4.857;5191.0;no\n"
    "68;retired;married;university.degree;no;yes;no;cellular;nov;fri;500;1;6;1;success;-1.1;94.767;-50.8;1.031;4963.6;yes\n"
)


@pytest.fixture()
def redesign_env(tmp_path, monkeypatch):
    """Isolated migrated DB for Stage 7-8 verification."""
    monkeypatch.setattr(ds_service, "DATASET_STORAGE_DIR", tmp_path / "datasets_storage")
    monkeypatch.setattr(model_svc, "MODEL_STORAGE_DIR", tmp_path / "models_storage")

    db_file = tmp_path / "phase8.db"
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
    seed_db.close()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield {"client": client, "tmp_path": tmp_path}
    app.dependency_overrides.clear()
    test_engine.dispose()


def test_controlled_demo_mode_security_and_rbac(redesign_env, monkeypatch):
    """Verify DEMO_MODE=false blocks demo-session, while DEMO_MODE=true enforces scoped RBAC."""
    client = redesign_env["client"]

    # 1. Production default (DEMO_MODE=false) blocks demo-session
    monkeypatch.setenv("DEMO_MODE", "false")
    assert client.get("/api/auth/mode").json()["demo_mode"] is False
    assert client.post("/api/auth/demo-session", json={"role_name": "Data Analyst"}).status_code == 403

    # 2. Controlled academic demo mode (DEMO_MODE=true) issues scoped JWTs
    monkeypatch.setenv("DEMO_MODE", "true")
    assert client.get("/api/auth/mode").json()["demo_mode"] is True

    analyst_tok = client.post("/api/auth/demo-session", json={"role_name": "Data Analyst"}).json()["access_token"]
    admin_tok = client.post("/api/auth/demo-session", json={"role_name": "System Administrator"}).json()["access_token"]
    agent_tok = client.post("/api/auth/demo-session", json={"role_name": "Call Agent"}).json()["access_token"]

    ah = {"Authorization": f"Bearer {analyst_tok}"}
    adm = {"Authorization": f"Bearer {admin_tok}"}
    gh = {"Authorization": f"Bearer {agent_tok}"}

    # RBAC still strictly enforced on demo JWTs
    assert client.get("/api/analytics/overview", headers=ah).status_code == 200
    assert client.get("/api/users", headers=ah).status_code == 403
    assert client.get("/api/users", headers=adm).status_code == 200
    assert client.get("/api/analytics/overview", headers=gh).status_code == 403
    assert client.get("/api/agent/dashboard", headers=gh).status_code == 200


def test_dataset_based_batch_prediction_age_segments_report_history_and_deps(redesign_env, monkeypatch):
    """Verify dataset->import->batch ML, age segments, report history, dependency guard, and model status."""
    monkeypatch.setenv("DEMO_MODE", "true")
    client = redesign_env["client"]
    tmp_path = redesign_env["tmp_path"]

    ah = {"Authorization": f"Bearer {client.post('/api/auth/demo-session', json={'role_name': 'Data Analyst'}).json()['access_token']}"}
    adm = {"Authorization": f"Bearer {client.post('/api/auth/demo-session', json={'role_name': 'System Administrator'}).json()['access_token']}"}

    # Upload & import dataset
    up = client.post(
        "/api/datasets/upload",
        headers=ah,
        data={"name": "Redesign Test DS"},
        files={"file": ("redesign.csv", SAMPLE_CSV.encode("utf-8"), "text/csv")},
    )
    assert up.status_code == 201, up.text
    ds_id = up.json()["id"]
    imp = client.post(f"/api/datasets/{ds_id}/import-customers", headers=ah)
    assert imp.status_code == 200 and imp.json()["imported_count"] == 3

    # Customers endpoint filters by dataset_id & prediction_status='unscored'
    unscored = client.get(f"/api/customers?dataset_id={ds_id}&prediction_status=unscored", headers=ah).json()
    assert unscored["total"] == 3
    assert all(c["latest_subscription_probability"] is None for c in unscored["customers"])

    # Dataset-based batch prediction
    batch = client.post(
        "/api/predictions/batch",
        headers=ah,
        json={"dataset_id": ds_id, "only_unscored": True, "limit": 100},
    )
    assert batch.status_code == 200, batch.text
    assert batch.json()["total_predicted"] == 3

    # Re-running with only_unscored=True finds 0 remaining unscored customers
    batch2 = client.post(
        "/api/predictions/batch",
        headers=ah,
        json={"dataset_id": ds_id, "only_unscored": True},
    )
    assert batch2.status_code == 404

    # Customers now appear under prediction_status='scored' with latest prediction attached & CSV exportable
    scored = client.get(f"/api/customers?dataset_id={ds_id}&prediction_status=scored", headers=ah).json()
    assert scored["total"] == 3
    assert all(c["latest_subscription_probability"] is not None for c in scored["customers"])
    cust_csv = client.get(f"/api/customers/export?dataset_id={ds_id}", headers=ah)
    assert cust_csv.status_code == 200 and "Latest_Prediction" in cust_csv.text

    # Age-group segmentation present
    segs = client.get(f"/api/analytics/segments?dataset_id={ds_id}", headers=ah).json()
    age_labels = {item["segment"] for item in segs["by_age_group"]}
    assert age_labels == {"18-29", "40-49", "60+"}

    # Report export + report history
    assert client.get("/api/reports/export/csv?report_type=campaign_summary", headers=ah).status_code == 200
    rep_hist = client.get("/api/reports/history", headers=ah)
    assert rep_hist.status_code == 200 and rep_hist.json()["total"] >= 1

    # Dataset deletion blocked without force=true when dependent customers exist, allowed with force=true
    assert client.delete(f"/api/datasets/{ds_id}", headers=adm).status_code == 400
    assert client.delete(f"/api/datasets/{ds_id}?force=true", headers=adm).status_code == 200

    # Model version status update endpoint
    models = client.get("/api/models", headers=adm).json()
    rf_id = models[0]["id"]
    v1_id = models[0]["active_version_id"]
    # Cannot deactivate only active version
    assert client.patch(f"/api/models/{rf_id}/versions/{v1_id}/status", headers=adm, json={"status": "inactive"}).status_code == 400

    dummy_path = tmp_path / "dummy_p8.joblib"
    joblib.dump({"model": DummyClassifier(), "feature_columns": ["age"]}, dummy_path)
    up_mv = client.post(
        f"/api/models/{rf_id}/versions",
        headers=adm,
        data={"version_tag": "v8.0.0", "activate": "false"},
        files={"file": ("dummy_p8.joblib", dummy_path.read_bytes(), "application/octet-stream")},
    ).json()
    assert client.patch(
        f"/api/models/{rf_id}/versions/{up_mv['id']}/status",
        headers=adm,
        json={"status": "archived"},
    ).status_code == 200


def test_ml_62_features_leakage_exclusion_and_light_mode_ui(redesign_env):
    """Verify 62-feature preprocessing ignores duration/y and light-mode UI has no login/register pages."""
    with open(PROJECT_ROOT / "feature_columns.json", "r", encoding="utf-8") as f:
        feature_cols = json.load(f)
    assert len(feature_cols) == 62

    base = {
        "age": 42, "job": "admin.", "marital": "married", "education": "university.degree",
        "default": "no", "housing": "yes", "loan": "no", "contact": "cellular",
        "month": "may", "day_of_week": "mon", "campaign": 1, "pdays": 999,
        "previous": 0, "poutcome": "nonexistent", "emp_var_rate": -1.8,
        "cons_price_idx": 92.893, "cons_conf_idx": -46.2, "euribor3m": 1.299, "nr_employed": 5099.1,
    }
    leaked = {**base, "duration": 9999, "y": "yes"}
    df_base = prepare_features_dataframe([base], feature_cols)
    df_leaked = prepare_features_dataframe([leaked], feature_cols)
    assert list(df_base.columns) == feature_cols
    assert df_base.equals(df_leaked)

    client = redesign_env["client"]
    ui_html = client.get("/ui/").text
    assert "loginForm" not in ui_html
    assert "registerForm" not in ui_html
    assert "stakeholderSwitcher" in ui_html
    for asset in ["/ui/styles.css", "/ui/js/main.js", "/ui/js/views/analyst.js", "/ui/js/views/admin.js", "/ui/js/views/agent.js"]:
        assert client.get(asset).status_code == 200


def test_import_skips_invalid_rows_and_prevents_duplicates(redesign_env, monkeypatch):
    """Verify invalid CSV rows are skipped/reported and duplicate re-imports add zero duplicates."""
    monkeypatch.setenv("DEMO_MODE", "true")
    client = redesign_env["client"]
    ah = {"Authorization": f"Bearer {client.post('/api/auth/demo-session', json={'role_name': 'Data Analyst'}).json()['access_token']}"}

    csv_with_invalid = (
        "age;job;marital;education;default;housing;loan;contact;month;day_of_week;"
        "duration;campaign;pdays;previous;poutcome;emp.var.rate;cons.price.idx;cons.conf.idx;euribor3m;nr.employed;y\n"
        "42;admin.;married;university.degree;no;yes;no;cellular;may;mon;120;1;999;0;nonexistent;-1.8;92.893;-46.2;1.299;5099.1;no\n"
        "5;admin.;married;university.degree;no;yes;no;cellular;may;mon;120;1;999;0;nonexistent;-1.8;92.893;-46.2;1.299;5099.1;no\n"
    )
    up = client.post(
        "/api/datasets/upload",
        headers=ah,
        data={"name": "Invalid Row Check"},
        files={"file": ("mixed.csv", csv_with_invalid.encode("utf-8"), "text/csv")},
    )
    assert up.status_code == 201
    ds_id = up.json()["id"]

    imp1 = client.post(f"/api/datasets/{ds_id}/import-customers", headers=ah)
    assert imp1.status_code == 200
    d1 = imp1.json()
    assert d1["imported_count"] == 1
    assert d1["skipped_invalid_count"] == 1
    assert d1["invalid_rows"][0]["row_number"] == 2

    # Second import skips existing row cleanly
    imp2 = client.post(f"/api/datasets/{ds_id}/import-customers", headers=ah)
    assert imp2.status_code == 200
    assert imp2.json()["imported_count"] == 0
    assert imp2.json()["skipped_existing_count"] == 1
