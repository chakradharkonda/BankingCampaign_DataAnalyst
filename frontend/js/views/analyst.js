// Data Analyst Dashboard Views (Primary Stakeholder)
// Simple light-mode, MySQL-backed workflows:
// 1. Analyst Dashboard  2. Dataset Management  3. Customers & Analytics
// 4. Dataset-Based Batch ML Prediction  5. Contact Prioritization  6. Reports & History

import { apiDownload, apiFetch } from "../api.js";
import { renderDonutChart, renderHorizontalBarChart, renderTrendLineChart } from "../charts.js";
import {
  buildQuery,
  closeModal,
  esc,
  formatDate,
  formatNum,
  formatPct,
  openModal,
  priorityBadge,
  showToast,
  statusBadge,
} from "../ui.js";

const JOB_OPTIONS = [
  "admin.", "blue-collar", "technician", "services", "management",
  "retired", "entrepreneur", "self-employed", "housemaid", "unemployed", "student", "unknown",
];
const EDUCATION_OPTIONS = [
  "university.degree", "high.school", "professional.course",
  "basic.9y", "basic.6y", "basic.4y", "illiterate", "unknown",
];
const MARITAL_OPTIONS = ["married", "single", "divorced", "unknown"];
const CONTACT_OPTIONS = ["cellular", "telephone"];
const MONTH_OPTIONS = ["mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];
const DAY_OPTIONS = ["mon", "tue", "wed", "thu", "fri"];
const POUTCOME_OPTIONS = ["nonexistent", "failure", "success"];
const STATUS_OPTIONS = ["Not Contacted", "Contacted", "Interested", "Not Interested", "Follow-up Required", "Subscribed"];

function optionTags(list, selected = "") {
  return list
    .map((v) => `<option value="${esc(v)}" ${v === selected ? "selected" : ""}>${esc(v)}</option>`)
    .join("");
}

// ==================================================
// 1. ANALYST DASHBOARD (DEFAULT LANDING PAGE)
// ==================================================
export async function renderAnalystOverview(container) {
  container.innerHTML = `
    <div class="page-head">
      <div>
        <h2>Data Analyst Dashboard</h2>
        <p class="muted">Real-time MySQL campaign overview, ML prediction summaries, and recent activity.</p>
      </div>
      <div class="filter-bar">
        <select id="ovDatasetFilter"><option value="">All Datasets</option></select>
        <input type="date" id="ovDateFrom" title="Date From" />
        <input type="date" id="ovDateTo" title="Date To" />
        <button class="btn primary" id="ovApplyBtn">Apply</button>
      </div>
    </div>

    <div id="ovEmptyBanner" class="card hidden" style="margin-bottom:18px;border-left:3px solid var(--primary);">
      <strong>Getting Started</strong>
      <p class="muted" style="margin:4px 0 0;">No customers or predictions are in MySQL yet. Go to <strong>Dataset Management</strong> to import records from <code>bank-additional-full.csv</code> or upload a new CSV dataset, then run <strong>Batch ML Prediction</strong>.</p>
    </div>

    <section class="kpi-grid" id="ovKpiGrid">
      <div class="card kpi"><span class="label">Loading...</span><strong>—</strong></div>
    </section>

    <div class="grid-2">
      <section class="card">
        <h3>Priority Tier Breakdown</h3>
        <p class="muted">Latest ML prediction per customer</p>
        <div id="ovPriorityChart" class="chart-box"></div>
      </section>
      <section class="card">
        <h3>Prediction Probability Distribution</h3>
        <p class="muted">Probability buckets across scored customers</p>
        <div id="ovProbHistChart" class="chart-box"></div>
      </section>
    </div>

    <div class="grid-2" style="margin-top:18px;">
      <section class="card">
        <h3>Campaign Response Summary</h3>
        <p class="muted">ML predictions vs. historical dataset labels and live outreach</p>
        <div id="ovResponseBox"></div>
      </section>
      <section class="card">
        <h3>Active ML Model Performance</h3>
        <p class="muted">Stored evaluation metrics from <code>model_versions</code></p>
        <div id="ovModelPerf"></div>
      </section>
    </div>

    <section class="card" style="margin-top:18px;">
      <h3>Recent Prediction Activity</h3>
      <div class="table-wrap" style="max-height:280px;">
        <table>
          <thead>
            <tr>
              <th>Customer</th>
              <th>Outcome</th>
              <th>Probability</th>
              <th>Priority</th>
              <th>Model Version</th>
              <th>Timestamp</th>
            </tr>
          </thead>
          <tbody id="ovRecentPredBody"><tr><td colspan="6" class="muted">Loading...</td></tr></tbody>
        </table>
      </div>
    </section>
  `;

  let totalDatasets = 0;
  try {
    const dsData = await apiFetch("/api/datasets?limit=100");
    totalDatasets = dsData.total || (dsData.datasets || []).length;
    const dsSelect = document.getElementById("ovDatasetFilter");
    (dsData.datasets || []).forEach((ds) => {
      const opt = document.createElement("option");
      opt.value = ds.id;
      opt.textContent = ds.name;
      dsSelect.appendChild(opt);
    });
  } catch {
    // Non-blocking
  }

  async function refresh() {
    const qs = buildQuery({
      dataset_id: document.getElementById("ovDatasetFilter").value,
      date_from: document.getElementById("ovDateFrom").value,
      date_to: document.getElementById("ovDateTo").value,
    });

    try {
      const [ov, predAn, mp, histRes] = await Promise.all([
        apiFetch(`/api/analytics/overview${qs}`),
        apiFetch(`/api/analytics/predictions${qs}`),
        apiFetch("/api/analytics/model-performance"),
        apiFetch("/api/predictions/history?limit=8"),
      ]);

      const banner = document.getElementById("ovEmptyBanner");
      if (ov.total_customers === 0 && ov.total_predictions === 0) {
        banner.classList.remove("hidden");
      } else {
        banner.classList.add("hidden");
      }

      document.getElementById("ovKpiGrid").innerHTML = `
        <div class="card kpi accent-blue">
          <span class="label">Total Customers</span>
          <strong>${formatNum(ov.total_customers)}</strong>
          <span class="kpi-sub">${formatNum(ov.total_scored_customers)} scored</span>
        </div>
        <div class="card kpi">
          <span class="label">Total Datasets</span>
          <strong>${formatNum(totalDatasets)}</strong>
          <span class="kpi-sub">Registered in MySQL</span>
        </div>
        <div class="card kpi">
          <span class="label">Total Predictions</span>
          <strong>${formatNum(ov.total_predictions)}</strong>
          <span class="kpi-sub">Avg prob: ${ov.average_subscription_probability !== null ? (ov.average_subscription_probability * 100).toFixed(1) + "%" : "—"}</span>
        </div>
        <div class="card kpi accent-green">
          <span class="label">Predicted Subscribers</span>
          <strong>${formatNum(ov.predicted_subscribers)}</strong>
          <span class="kpi-sub">${formatPct(ov.predicted_subscription_percentage)} subscription rate</span>
        </div>
        <div class="card kpi accent-green">
          <span class="label">High / Med / Low Priority</span>
          <strong>${formatNum(ov.high_priority_customers)} / ${formatNum(ov.medium_priority_customers)} / ${formatNum(ov.low_priority_customers)}</strong>
          <span class="kpi-sub">High &ge; ${((ov.priority_thresholds?.high_priority_min ?? 0.7) * 100).toFixed(0)}%</span>
        </div>
      `;

      renderDonutChart(
        document.getElementById("ovPriorityChart"),
        [
          { label: "High Priority", value: ov.high_priority_customers, color: "#15803d" },
          { label: "Medium Priority", value: ov.medium_priority_customers, color: "#b45309" },
          { label: "Low Priority", value: ov.low_priority_customers, color: "#6b7280" },
        ],
        "Customers"
      );

      renderHorizontalBarChart(
        document.getElementById("ovProbHistChart"),
        (predAn.probability_distribution || []).map((b) => ({
          label: b.bucket,
          value: b.count,
          sub: `(${b.percentage}%)`,
          color: b.min_prob >= 0.7 ? "#15803d" : b.min_prob >= 0.4 ? "#b45309" : "#2563eb",
        })),
        { labelKey: "label", valueKey: "value", subKey: "sub" }
      );

      const hist = ov.historical_outcomes || {};
      const camp = ov.campaign_performance || {};
      document.getElementById("ovResponseBox").innerHTML = `
        <div class="kv-list">
          <div><span>ML Predicted Subscribers / Non-Subscribers</span><strong>${formatNum(ov.predicted_subscribers)} / ${formatNum(ov.predicted_non_subscribers)}</strong></div>
          <div><span>Historical Subscribers (Dataset y=yes)</span><strong>${formatNum(hist.historical_subscribers)} / ${formatNum(hist.customers_with_historical_label)} (${hist.historical_subscription_rate_percent !== null ? formatPct(hist.historical_subscription_rate_percent) : "N/A"})</strong></div>
          <div><span>Call Agent Assigned Customers</span><strong>${formatNum(camp.assigned_customers)} (${formatNum(camp.completed_assignments)} completed)</strong></div>
          <div><span>Calls Logged / Outreach Subscribed</span><strong>${formatNum(camp.total_calls_logged)} / ${formatNum(camp.outreach_subscribed_count)}</strong></div>
        </div>
      `;

      const active = mp.active_model;
      document.getElementById("ovModelPerf").innerHTML = active
        ? `
          <div class="meta-strip">
            <span><strong>Model:</strong> ${esc(active.model_name)}</span>
            <span><strong>Version:</strong> ${esc(active.version_tag)}</span>
            <span><strong>Features:</strong> ${active.feature_count}</span>
          </div>
          <div class="metrics-grid">
            <div class="metric-tile"><span>Accuracy</span><strong>${active.accuracy !== null ? (active.accuracy * 100).toFixed(2) + "%" : "N/A"}</strong></div>
            <div class="metric-tile"><span>Precision</span><strong>${active.precision_score !== null ? (active.precision_score * 100).toFixed(2) + "%" : "N/A"}</strong></div>
            <div class="metric-tile"><span>Recall</span><strong>${active.recall_score !== null ? (active.recall_score * 100).toFixed(2) + "%" : "N/A"}</strong></div>
            <div class="metric-tile"><span>F1-Score</span><strong>${active.f1_score !== null ? (active.f1_score * 100).toFixed(2) + "%" : "N/A"}</strong></div>
            <div class="metric-tile"><span>ROC-AUC</span><strong>${active.roc_auc !== null ? active.roc_auc.toFixed(4) : "N/A"}</strong></div>
          </div>
        `
        : `<p class="muted">No active model version found.</p>`;

      const recent = histRes.predictions || [];
      document.getElementById("ovRecentPredBody").innerHTML = recent.length
        ? recent
            .map(
              (p) => `
              <tr>
                <td><strong>${esc(p.customer_code || p.customer_id)}</strong></td>
                <td>${esc(p.predicted_label)}</td>
                <td><strong>${p.subscription_percentage}%</strong></td>
                <td>${priorityBadge(p.priority_category)}</td>
                <td>${esc(p.model_version)}</td>
                <td>${formatDate(p.created_at)}</td>
              </tr>`
            )
            .join("")
        : `<tr><td colspan="6" class="muted">No predictions generated yet.</td></tr>`;
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  document.getElementById("ovApplyBtn").addEventListener("click", refresh);
  await refresh();
}

// ==================================================
// 2. DATASET MANAGEMENT
// ==================================================
export async function renderAnalystDatasets(container, user) {
  const canUpload = (user.permissions || []).includes("datasets.upload");
  const canActivate = (user.permissions || []).includes("datasets.activate");
  const canDelete = (user.permissions || []).includes("datasets.delete");

  container.innerHTML = `
    <div class="page-head">
      <div>
        <h2>Dataset Management</h2>
        <p class="muted">Upload CSV datasets, validate columns &amp; missing values, preview rows, manage versions, and import into MySQL.</p>
      </div>
      <div class="filter-bar">
        <input type="text" id="dsSearchInput" placeholder="Search dataset name..." />
        <button class="btn secondary" id="dsSearchBtn">Search</button>
      </div>
    </div>

    ${
      canUpload
        ? `
      <section class="card" style="margin-bottom:18px;">
        <h3>Upload CSV Dataset or New Version</h3>
        <form id="dsUploadForm" class="inline-form">
          <input type="text" name="name" placeholder="Dataset name (reusing creates new version)" required />
          <input type="text" name="description" placeholder="Optional description" />
          <input type="file" name="file" accept=".csv" required />
          <label class="checkbox-inline"><input type="checkbox" name="activate" checked /> Activate version</label>
          <button type="submit" class="btn primary" id="dsUploadBtn">Upload &amp; Validate</button>
        </form>
      </section>
    `
        : ""
    }

    <section class="card">
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>Dataset Name</th>
              <th>Active Version</th>
              <th>Records / Cols</th>
              <th>Missing / Dupes</th>
              <th>Imported Customers</th>
              <th>Updated</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody id="dsTableBody">
            <tr><td colspan="8" class="muted">Loading datasets...</td></tr>
          </tbody>
        </table>
      </div>
    </section>
  `;

  async function loadDatasets() {
    const search = document.getElementById("dsSearchInput").value.trim();
    const tbody = document.getElementById("dsTableBody");
    try {
      const data = await apiFetch(`/api/datasets${buildQuery({ limit: 50, search })}`);
      const list = data.datasets || [];
      if (!list.length) {
        tbody.innerHTML = `<tr><td colspan="8" class="muted">No datasets found.</td></tr>`;
        return;
      }
      tbody.innerHTML = list
        .map((ds) => {
          const av = ds.active_version;
          return `
            <tr>
              <td>#${ds.id}</td>
              <td><strong>${esc(ds.name)}</strong><div class="muted small">${esc(ds.description || "")}</div></td>
              <td>${av ? `v${av.version_number} (${esc(av.original_filename)})` : "—"}</td>
              <td>${av ? `${formatNum(av.total_records)} rows • ${av.total_columns} cols` : "—"}</td>
              <td>${av ? `${av.missing_values_count} missing / ${av.duplicate_records_count} dupes` : "—"}</td>
              <td>${formatNum(ds.imported_customers_count ?? 0)} in DB</td>
              <td>${formatDate(ds.updated_at)}</td>
              <td class="actions-cell">
                <button class="btn sm secondary" data-action="inspect" data-id="${ds.id}">Inspect</button>
                <button class="btn sm secondary" data-action="preview" data-id="${ds.id}">Preview</button>
                ${
                  canActivate
                    ? `<button class="btn sm primary" data-action="import" data-id="${ds.id}">Import to MySQL</button>`
                    : ""
                }
                ${
                  canDelete && ds.name !== "Bank Marketing Full"
                    ? `<button class="btn sm danger" data-action="delete" data-id="${ds.id}">Delete</button>`
                    : ""
                }
              </td>
            </tr>
          `;
        })
        .join("");
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="8" class="error-box">${esc(err.message)}</td></tr>`;
    }
  }

  if (canUpload) {
    document.getElementById("dsUploadForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = document.getElementById("dsUploadBtn");
      btn.disabled = true;
      btn.textContent = "Uploading...";
      try {
        const fd = new FormData(e.target);
        fd.set("activate", e.target.activate.checked ? "true" : "false");
        await apiFetch("/api/datasets/upload", { method: "POST", body: fd });
        showToast("Dataset uploaded and validated successfully.", "success");
        e.target.reset();
        await loadDatasets();
      } catch (err) {
        showToast(err.message, "error");
      } finally {
        btn.disabled = false;
        btn.textContent = "Upload & Validate";
      }
    });
  }

  document.getElementById("dsSearchBtn").addEventListener("click", loadDatasets);

  document.getElementById("dsTableBody").addEventListener("click", async (e) => {
    const btn = e.target.closest("button[data-action]");
    if (!btn) return;
    const id = btn.dataset.id;
    const action = btn.dataset.action;

    if (action === "inspect") {
      try {
        const detail = await apiFetch(`/api/datasets/${id}`);
        const versionsHtml = (detail.versions || [])
          .map(
            (v) => `
            <tr>
              <td>v${v.version_number}</td>
              <td>${esc(v.original_filename)}</td>
              <td>${formatNum(v.total_records)}</td>
              <td>${v.missing_values_count} / ${v.duplicate_records_count}</td>
              <td>${statusBadge(v.status)}</td>
              <td>
                ${
                  canActivate && v.id !== detail.active_version_id
                    ? `<button class="btn sm primary ds-activate-ver" data-ds="${id}" data-ver="${v.id}">Activate</button>`
                    : v.id === detail.active_version_id
                    ? '<span class="muted small">Active</span>'
                    : ""
                }
              </td>
            </tr>`
          )
          .join("");
        const colsHtml = (detail.columns_metadata || [])
          .map((c) => `<tr><td><code>${esc(c.name)}</code></td><td>${esc(c.dtype)}</td><td>${c.missing_count}</td></tr>`)
          .join("");
        const modalBody = openModal(
          `Dataset: ${detail.name}`,
          `
            <div class="meta-strip">
              <span><strong>Imported Customers:</strong> ${formatNum(detail.imported_customers_count ?? 0)}</span>
              <span><strong>Dependent Predictions:</strong> ${formatNum(detail.dependent_predictions_count ?? 0)}</span>
            </div>
            <h4>Version History</h4>
            <div class="table-wrap"><table>
              <thead><tr><th>Version</th><th>File</th><th>Rows</th><th>Missing/Dupes</th><th>Status</th><th>Action</th></tr></thead>
              <tbody>${versionsHtml}</tbody>
            </table></div>
            <h4 style="margin-top:14px;">Column Validation &amp; Quality</h4>
            <div class="table-wrap" style="max-height:240px;"><table>
              <thead><tr><th>Column</th><th>Type</th><th>Missing Count</th></tr></thead>
              <tbody>${colsHtml || '<tr><td colspan="3" class="muted">No column schema metadata stored.</td></tr>'}</tbody>
            </table></div>
          `,
          "wide"
        );
        modalBody.querySelectorAll(".ds-activate-ver").forEach((b) => {
          b.addEventListener("click", async () => {
            try {
              await apiFetch(`/api/datasets/${b.dataset.ds}/activate/${b.dataset.ver}`, { method: "POST" });
              showToast("Dataset version activated.", "success");
              closeModal();
              await loadDatasets();
            } catch (err) {
              showToast(err.message, "error");
            }
          });
        });
      } catch (err) {
        showToast(err.message, "error");
      }
    } else if (action === "preview") {
      try {
        const prev = await apiFetch(`/api/datasets/${id}/preview?limit=15&offset=0`);
        const cols = prev.columns || [];
        const rowsHtml = (prev.rows || [])
          .map((r) => `<tr>${cols.map((c) => `<td>${esc(r[c])}</td>`).join("")}</tr>`)
          .join("");
        openModal(
          `Dataset Preview (${formatNum(prev.total_records)} rows, showing ${prev.rows.length})`,
          `
            <div class="table-wrap" style="max-height:420px;">
              <table>
                <thead><tr>${cols.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead>
                <tbody>${rowsHtml}</tbody>
              </table>
            </div>
          `,
          "wide"
        );
      } catch (err) {
        showToast(err.message, "error");
      }
    } else if (action === "import") {
      const limitStr = window.prompt("How many rows to import into MySQL? (e.g. 500, or leave blank for all rows):", "500");
      if (limitStr === null) return;
      const qs = limitStr.trim() ? `?limit=${encodeURIComponent(limitStr.trim())}` : "";
      btn.disabled = true;
      btn.textContent = "Importing...";
      try {
        const res = await apiFetch(`/api/datasets/${id}/import-customers${qs}`, { method: "POST" });
        showToast(`Imported ${res.imported_count} customers into MySQL.`, "success");
        await loadDatasets();
      } catch (err) {
        showToast(err.message, "error");
      } finally {
        btn.disabled = false;
        btn.textContent = "Import to MySQL";
      }
    } else if (action === "delete") {
      if (!window.confirm("Delete this dataset?")) return;
      try {
        await apiFetch(`/api/datasets/${id}`, { method: "DELETE" });
        showToast("Dataset deleted.", "success");
        await loadDatasets();
      } catch (err) {
        showToast(err.message, "error");
      }
    }
  });

  await loadDatasets();
}

// ==================================================
// 3. CUSTOMERS & CAMPAIGN ANALYTICS
// ==================================================
export async function renderAnalystCustomers(container, user) {
  const canCreate = (user.permissions || []).includes("customers.create");
  const canUpdate = (user.permissions || []).includes("customers.update");
  const canExport = (user.permissions || []).includes("reports.export");
  let offset = 0;
  const limit = 20;

  container.innerHTML = `
    <div class="page-head">
      <div>
        <h2>Customers &amp; Campaign Analytics</h2>
        <p class="muted">Explore MySQL customers with prediction status and view database-driven segmentation charts.</p>
      </div>
      <div class="filter-bar">
        ${canExport ? `<button class="btn secondary" id="custExportCsvBtn">Export Customers CSV</button>` : ""}
        ${canCreate ? `<button class="btn primary" id="custAddBtn">+ Add Customer</button>` : ""}
      </div>
    </div>

    <section class="card" style="margin-bottom:18px;">
      <div class="filter-bar wrap">
        <input type="text" id="custSearch" placeholder="Search code, job, education..." />
        <select id="custDatasetFilter"><option value="">All Datasets</option></select>
        <select id="custPredStatusFilter">
          <option value="">All Prediction Status</option>
          <option value="scored">Scored</option>
          <option value="unscored">Unscored</option>
        </select>
        <select id="custJobFilter"><option value="">All Jobs</option>${optionTags(JOB_OPTIONS)}</select>
        <select id="custContactFilter"><option value="">All Contacts</option>${optionTags(CONTACT_OPTIONS)}</select>
        <select id="custStatusFilter"><option value="">All Outreach Status</option>${optionTags(STATUS_OPTIONS)}</select>
        <button class="btn secondary" id="custFilterBtn">Filter</button>
      </div>

      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Code</th>
              <th>Age / Job</th>
              <th>Education / Marital</th>
              <th>Contact / Month</th>
              <th>Latest Prediction</th>
              <th>Priority</th>
              <th>Outreach</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody id="custTableBody">
            <tr><td colspan="8" class="muted">Loading customers...</td></tr>
          </tbody>
        </table>
      </div>
      <div class="pagination-bar" id="custPagination"></div>
    </section>

    <div class="grid-2">
      <section class="card">
        <div class="section-header">
          <div>
            <h3>Customer Segmentation Analytics</h3>
            <p class="muted">Distribution and predicted subscription rate from MySQL</p>
          </div>
          <select id="segDimensionSelect">
            <option value="by_age_group">Age Groups</option>
            <option value="by_job">Job</option>
            <option value="by_education">Education</option>
            <option value="by_contact">Contact Method</option>
            <option value="by_month">Monthly Campaign</option>
            <option value="by_marital">Marital Status</option>
            <option value="by_poutcome">Previous Outcome</option>
            <option value="by_contact_status">Outreach Status</option>
          </select>
        </div>
        <div id="segChartBox" class="chart-box"></div>
      </section>

      <section class="card">
        <h3>Subscription vs. Non-Subscription &amp; Trends</h3>
        <p class="muted">ML prediction split and daily prediction activity</p>
        <div id="custSubDonut" class="chart-box" style="margin-bottom:14px;"></div>
        <div id="custTrendBox" class="chart-box"></div>
      </section>
    </div>
  `;

  let segCache = null;

  try {
    const dsData = await apiFetch("/api/datasets?limit=100");
    const sel = document.getElementById("custDatasetFilter");
    (dsData.datasets || []).forEach((d) => {
      const opt = document.createElement("option");
      opt.value = d.id;
      opt.textContent = d.name;
      sel.appendChild(opt);
    });
  } catch {
    // Non-blocking
  }

  function currentCustomerFilters(includePagination = false) {
    return buildQuery({
      ...(includePagination ? { limit, offset } : {}),
      search: document.getElementById("custSearch").value,
      dataset_id: document.getElementById("custDatasetFilter").value,
      prediction_status: document.getElementById("custPredStatusFilter").value,
      job: document.getElementById("custJobFilter").value,
      contact: document.getElementById("custContactFilter").value,
      contact_status: document.getElementById("custStatusFilter").value,
    });
  }

  async function loadCustomers() {
    const tbody = document.getElementById("custTableBody");
    try {
      const data = await apiFetch(`/api/customers${currentCustomerFilters(true)}`);
      const list = data.customers || [];
      if (!list.length) {
        tbody.innerHTML = `<tr><td colspan="8" class="muted">No customers matched the current filters.</td></tr>`;
      } else {
        tbody.innerHTML = list
          .map(
            (c) => `
            <tr>
              <td><strong>${esc(c.customer_code)}</strong></td>
              <td>${c.age} • ${esc(c.job)}</td>
              <td>${esc(c.education)}<div class="muted small">${esc(c.marital)}</div></td>
              <td>${esc(c.contact)} • ${esc(c.month)}</td>
              <td>${
                c.latest_subscription_percentage !== null && c.latest_subscription_percentage !== undefined
                  ? `<strong>${c.latest_subscription_percentage}%</strong> <span class="muted small">(${esc(c.latest_prediction_label)})</span>`
                  : `<span class="muted small">Not scored</span>`
              }</td>
              <td>${priorityBadge(c.latest_priority_category)}</td>
              <td>${statusBadge(c.contact_status)}</td>
              <td class="actions-cell">
                <button class="btn sm secondary" data-action="view" data-id="${c.id}">View</button>
                ${canUpdate ? `<button class="btn sm secondary" data-action="edit" data-id="${c.id}">Edit</button>` : ""}
              </td>
            </tr>
          `
          )
          .join("");
      }

      const total = data.total || 0;
      const start = total === 0 ? 0 : offset + 1;
      const end = Math.min(offset + limit, total);
      document.getElementById("custPagination").innerHTML = `
        <span class="muted">Showing ${start}–${end} of ${formatNum(total)}</span>
        <div class="btn-group">
          <button class="btn sm secondary" id="custPrevBtn" ${offset === 0 ? "disabled" : ""}>Prev</button>
          <button class="btn sm secondary" id="custNextBtn" ${end >= total ? "disabled" : ""}>Next</button>
        </div>
      `;
      document.getElementById("custPrevBtn").addEventListener("click", () => {
        offset = Math.max(0, offset - limit);
        loadCustomers();
      });
      document.getElementById("custNextBtn").addEventListener("click", () => {
        offset += limit;
        loadCustomers();
      });
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="8" class="error-box">${esc(err.message)}</td></tr>`;
    }
  }

  function renderSelectedSegment() {
    if (!segCache) return;
    const key = document.getElementById("segDimensionSelect").value;
    const rows = segCache[key] || [];
    renderHorizontalBarChart(
      document.getElementById("segChartBox"),
      rows.map((r) => ({
        label: r.segment,
        value: r.total_customers,
        sub: `(${r.predicted_subscription_rate_percent}% pred.)`,
      })),
      { labelKey: "label", valueKey: "value", subKey: "sub", limit: 12 }
    );
  }

  async function loadAnalyticsCharts() {
    const dsId = document.getElementById("custDatasetFilter").value;
    const qs = buildQuery({ dataset_id: dsId });
    try {
      const [segs, predAn] = await Promise.all([
        apiFetch(`/api/analytics/segments${qs}`),
        apiFetch(`/api/analytics/predictions${qs}`),
      ]);
      segCache = segs;
      renderSelectedSegment();

      const dist = predAn.prediction_distribution || {};
      renderDonutChart(
        document.getElementById("custSubDonut"),
        [
          { label: "Likely to Subscribe", value: dist["Likely to Subscribe"] || 0, color: "#15803d" },
          { label: "Unlikely to Subscribe", value: dist["Unlikely to Subscribe"] || 0, color: "#6b7280" },
        ],
        "Predictions"
      );
      renderTrendLineChart(document.getElementById("custTrendBox"), predAn.trends_over_time || []);
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  document.getElementById("custFilterBtn").addEventListener("click", () => {
    offset = 0;
    loadCustomers();
    loadAnalyticsCharts();
  });
  document.getElementById("segDimensionSelect").addEventListener("change", renderSelectedSegment);

  if (canExport) {
    document.getElementById("custExportCsvBtn").addEventListener("click", async () => {
      try {
        await apiDownload(`/api/customers/export${currentCustomerFilters(false)}`, "customers_export.csv");
        showToast("Customers CSV downloaded.", "success");
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  }

  if (canCreate) {
    document.getElementById("custAddBtn").addEventListener("click", () => {
      const body = openModal(
        "Add Customer Record",
        `
        <form id="addCustomerForm" class="form-grid">
          <label>Customer Code (optional)<input name="customer_code" placeholder="CUST-10001" /></label>
          <label>Age<input type="number" name="age" value="42" min="17" max="100" required /></label>
          <label>Job<select name="job">${optionTags(JOB_OPTIONS, "admin.")}</select></label>
          <label>Marital<select name="marital">${optionTags(MARITAL_OPTIONS, "married")}</select></label>
          <label>Education<select name="education">${optionTags(EDUCATION_OPTIONS, "university.degree")}</select></label>
          <label>Credit Default<select name="credit_default">${optionTags(["no", "unknown", "yes"], "no")}</select></label>
          <label>Housing<select name="housing">${optionTags(["yes", "no", "unknown"], "yes")}</select></label>
          <label>Loan<select name="loan">${optionTags(["no", "yes", "unknown"], "no")}</select></label>
          <label>Contact<select name="contact">${optionTags(CONTACT_OPTIONS, "cellular")}</select></label>
          <label>Month<select name="month">${optionTags(MONTH_OPTIONS, "may")}</select></label>
          <label>Day<select name="day_of_week">${optionTags(DAY_OPTIONS, "mon")}</select></label>
          <label>Campaign<input type="number" name="campaign" value="1" min="1" required /></label>
          <label>Pdays<input type="number" name="pdays" value="999" min="0" required /></label>
          <label>Previous<input type="number" name="previous" value="0" min="0" required /></label>
          <label>Previous Outcome<select name="poutcome">${optionTags(POUTCOME_OPTIONS, "nonexistent")}</select></label>
          <label>Emp. Var. Rate<input type="number" step="0.1" name="emp_var_rate" value="-1.8" required /></label>
          <label>Cons. Price Idx<input type="number" step="0.001" name="cons_price_idx" value="92.893" required /></label>
          <label>Cons. Conf. Idx<input type="number" step="0.1" name="cons_conf_idx" value="-46.2" required /></label>
          <label>Euribor 3m<input type="number" step="0.001" name="euribor3m" value="1.299" required /></label>
          <label>Nr. Employed<input type="number" step="0.1" name="nr_employed" value="5099.1" required /></label>
          <div class="form-actions"><button type="submit" class="btn primary">Save Customer</button></div>
        </form>
        `,
        "wide"
      );
      body.querySelector("#addCustomerForm").addEventListener("submit", async (e) => {
        e.preventDefault();
        const raw = Object.fromEntries(new FormData(e.target).entries());
        if (!raw.customer_code.trim()) delete raw.customer_code;
        ["age", "campaign", "pdays", "previous"].forEach((k) => (raw[k] = parseInt(raw[k], 10)));
        ["emp_var_rate", "cons_price_idx", "cons_conf_idx", "euribor3m", "nr_employed"].forEach(
          (k) => (raw[k] = parseFloat(raw[k]))
        );
        try {
          await apiFetch("/api/customers", { method: "POST", body: JSON.stringify(raw) });
          showToast("Customer created.", "success");
          closeModal();
          await Promise.all([loadCustomers(), loadAnalyticsCharts()]);
        } catch (err) {
          showToast(err.message, "error");
        }
      });
    });
  }

  document.getElementById("custTableBody").addEventListener("click", async (e) => {
    const btn = e.target.closest("button[data-action]");
    if (!btn) return;
    const id = btn.dataset.id;
    const action = btn.dataset.action;

    if (action === "view") {
      try {
        const c = await apiFetch(`/api/customers/${id}`);
        openModal(
          `Customer Profile — ${c.customer_code}`,
          `
            <div class="kv-list">
              <div><span>Age / Job</span><strong>${c.age} • ${esc(c.job)}</strong></div>
              <div><span>Marital / Education</span><strong>${esc(c.marital)} • ${esc(c.education)}</strong></div>
              <div><span>Default / Housing / Loan</span><strong>${esc(c.credit_default)} / ${esc(c.housing)} / ${esc(c.loan)}</strong></div>
              <div><span>Contact / Month / Day</span><strong>${esc(c.contact)} / ${esc(c.month)} / ${esc(c.day_of_week)}</strong></div>
              <div><span>Campaign / Pdays / Previous</span><strong>${c.campaign} / ${c.pdays} / ${c.previous}</strong></div>
              <div><span>Previous Outcome</span><strong>${esc(c.poutcome)}</strong></div>
              <div><span>Outreach Status</span><strong>${esc(c.contact_status)}</strong></div>
              <div><span>Latest ML Prediction</span><strong>${
                c.latest_subscription_percentage !== null && c.latest_subscription_percentage !== undefined
                  ? `${esc(c.latest_prediction_label)} (${c.latest_subscription_percentage}%, ${esc(c.latest_priority_category)})`
                  : "Not scored yet"
              }</strong></div>
              <div><span>Historical Dataset Label (y)</span><strong>${esc(c.historical_y || "Not available")}</strong></div>
            </div>
          `
        );
      } catch (err) {
        showToast(err.message, "error");
      }
    } else if (action === "edit") {
      try {
        const c = await apiFetch(`/api/customers/${id}`);
        const body = openModal(
          `Edit ${c.customer_code}`,
          `
          <form id="editCustomerForm" class="form-grid">
            <label>Age<input type="number" name="age" value="${c.age}" min="17" max="100" required /></label>
            <label>Job<select name="job">${optionTags(JOB_OPTIONS, c.job)}</select></label>
            <label>Marital<select name="marital">${optionTags(MARITAL_OPTIONS, c.marital)}</select></label>
            <label>Education<select name="education">${optionTags(EDUCATION_OPTIONS, c.education)}</select></label>
            <label>Contact<select name="contact">${optionTags(CONTACT_OPTIONS, c.contact)}</select></label>
            <label>Outreach Status<select name="contact_status">${optionTags(STATUS_OPTIONS, c.contact_status)}</select></label>
            <div class="form-actions"><button type="submit" class="btn primary">Save Changes</button></div>
          </form>
          `
        );
        body.querySelector("#editCustomerForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const payload = Object.fromEntries(new FormData(ev.target).entries());
          payload.age = parseInt(payload.age, 10);
          try {
            await apiFetch(`/api/customers/${id}`, { method: "PUT", body: JSON.stringify(payload) });
            showToast("Customer updated.", "success");
            closeModal();
            await loadCustomers();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      } catch (err) {
        showToast(err.message, "error");
      }
    }
  });

  await Promise.all([loadCustomers(), loadAnalyticsCharts()]);
}

// ==================================================
// 4. DATASET-BASED BATCH ML PREDICTION
// ==================================================
export async function renderAnalystPredictions(container) {
  container.innerHTML = `
    <div class="page-head">
      <div>
        <h2>Dataset-Based ML Predictions</h2>
        <p class="muted">Select a dataset, preview eligible customer records, and score them with the 62-feature Tuned Random Forest (excluding <code>duration</code> &amp; <code>y</code>).</p>
      </div>
      <div id="predModelBadge" class="info-pill">Loading model info...</div>
    </div>

    <!-- Step 1 & 2: Select Dataset + Preview Eligible Records -->
    <section class="card" style="margin-bottom:18px;">
      <h3>Step 1: Select Dataset &amp; Eligible Customer Records</h3>
      <div class="filter-bar wrap" style="margin-top:10px;">
        <select id="predDatasetSelect"><option value="">All MySQL Customers</option></select>
        <select id="predEligibilityFilter">
          <option value="unscored">Unscored Customers Only</option>
          <option value="">All Customers (Re-score allowed)</option>
        </select>
        <input type="number" id="predBatchLimit" value="250" min="1" max="5000" style="width:120px;" title="Max records for dataset batch" />
        <button type="button" class="btn secondary" id="predLoadEligibleBtn">Load Preview</button>
        <button type="button" class="btn primary" id="predRunSelectedBtn">Score Selected Rows</button>
        <button type="button" class="btn primary" id="predRunDatasetBtn">Score Dataset Batch</button>
      </div>

      <div class="table-wrap" style="max-height:290px;margin-top:12px;">
        <table>
          <thead>
            <tr>
              <th><input type="checkbox" id="predSelectAllChk" title="Select/Deselect All" /></th>
              <th>Customer Code</th>
              <th>Age / Job</th>
              <th>Education</th>
              <th>Contact / Month</th>
              <th>Prev Outcome</th>
              <th>Current Prediction</th>
            </tr>
          </thead>
          <tbody id="predEligibleBody">
            <tr><td colspan="7" class="muted">Loading eligible customers...</td></tr>
          </tbody>
        </table>
      </div>
      <div id="batchPredResult" class="result-box hidden"></div>
    </section>

    <!-- Step 3: Prediction Results & History -->
    <section class="card">
      <div class="section-header">
        <div>
          <h3>Prediction Results &amp; History (Persisted in MySQL)</h3>
          <p class="muted">Stored outcomes, probabilities, priority tiers, timestamps, and model versions</p>
        </div>
        <select id="histPriorityFilter">
          <option value="">All Priorities</option>
          <option value="High Priority">High Priority</option>
          <option value="Medium Priority">Medium Priority</option>
          <option value="Low Priority">Low Priority</option>
        </select>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>Customer</th>
              <th>Predicted Outcome</th>
              <th>Probability</th>
              <th>Priority</th>
              <th>Model Version</th>
              <th>Batch ID</th>
              <th>Predicted At</th>
            </tr>
          </thead>
          <tbody id="predHistoryBody"><tr><td colspan="8" class="muted">Loading prediction history...</td></tr></tbody>
        </table>
      </div>
    </section>
  `;

  async function loadMeta() {
    try {
      const [info, dsData] = await Promise.all([
        apiFetch("/api/predictions/model-info"),
        apiFetch("/api/datasets?limit=100"),
      ]);
      document.getElementById("predModelBadge").textContent =
        `${info.model_name} • ${info.feature_count} features • High ≥ ${info.thresholds.high_priority_min}`;

      const sel = document.getElementById("predDatasetSelect");
      (dsData.datasets || []).forEach((d) => {
        const opt = document.createElement("option");
        opt.value = d.id;
        opt.textContent = `${d.name} (${formatNum(d.imported_customers_count ?? 0)} imported)`;
        sel.appendChild(opt);
      });
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function loadEligiblePreview() {
    const dsId = document.getElementById("predDatasetSelect").value;
    const statusFilter = document.getElementById("predEligibilityFilter").value;
    const tbody = document.getElementById("predEligibleBody");
    try {
      const data = await apiFetch(
        `/api/customers${buildQuery({ limit: 50, dataset_id: dsId, prediction_status: statusFilter })}`
      );
      const list = data.customers || [];
      if (!list.length) {
        tbody.innerHTML = `<tr><td colspan="7" class="muted">No matching customers found. Import rows in <strong>Dataset Management</strong> or switch filter to All Customers.</td></tr>`;
        return;
      }
      tbody.innerHTML = list
        .map(
          (c) => `
          <tr>
            <td><input type="checkbox" class="pred-row-chk" value="${c.id}" /></td>
            <td><strong>${esc(c.customer_code)}</strong></td>
            <td>${c.age} • ${esc(c.job)}</td>
            <td>${esc(c.education)}</td>
            <td>${esc(c.contact)} • ${esc(c.month)}</td>
            <td>${esc(c.poutcome)}</td>
            <td>${
              c.latest_subscription_percentage !== null && c.latest_subscription_percentage !== undefined
                ? `${c.latest_subscription_percentage}% (${esc(c.latest_priority_category)})`
                : '<span class="muted small">Unscored</span>'
            }</td>
          </tr>
        `
        )
        .join("");
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="7" class="error-box">${esc(err.message)}</td></tr>`;
    }
  }

  async function loadHistory() {
    const priority = document.getElementById("histPriorityFilter").value;
    const tbody = document.getElementById("predHistoryBody");
    try {
      const data = await apiFetch(`/api/predictions/history${buildQuery({ limit: 50, priority })}`);
      const list = data.predictions || [];
      tbody.innerHTML = list.length
        ? list
            .map(
              (p) => `
              <tr>
                <td>#${p.id}</td>
                <td><strong>${esc(p.customer_code || p.customer_id)}</strong></td>
                <td>${esc(p.predicted_label)}</td>
                <td><strong>${p.subscription_percentage}%</strong></td>
                <td>${priorityBadge(p.priority_category)}</td>
                <td>${esc(p.model_version)}</td>
                <td><code>${esc(p.batch_id || "—")}</code></td>
                <td>${formatDate(p.created_at)}</td>
              </tr>
            `
            )
            .join("")
        : `<tr><td colspan="8" class="muted">No prediction records persisted yet.</td></tr>`;
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="8" class="error-box">${esc(err.message)}</td></tr>`;
    }
  }

  function showBatchSummary(res) {
    const box = document.getElementById("batchPredResult");
    box.innerHTML = `
      <strong>Batch ${esc(res.batch_id)} Completed</strong>: Scored <strong>${res.total_predicted}</strong> customers —
      ${res.likely_subscribers} likely subscribers
      (High: ${res.high_priority_count}, Medium: ${res.medium_priority_count}, Low: ${res.low_priority_count}).
    `;
    box.classList.remove("hidden");
  }

  document.getElementById("predSelectAllChk").addEventListener("change", (e) => {
    document.querySelectorAll(".pred-row-chk").forEach((c) => (c.checked = e.target.checked));
  });

  document.getElementById("predLoadEligibleBtn").addEventListener("click", loadEligiblePreview);
  document.getElementById("predDatasetSelect").addEventListener("change", loadEligiblePreview);
  document.getElementById("predEligibilityFilter").addEventListener("change", loadEligiblePreview);

  document.getElementById("predRunSelectedBtn").addEventListener("click", async () => {
    const ids = Array.from(document.querySelectorAll(".pred-row-chk:checked")).map((c) => parseInt(c.value, 10));
    if (!ids.length) return showToast("Select at least one customer row, or click 'Score Dataset Batch'.", "error");
    try {
      const res = await apiFetch("/api/predictions/batch", {
        method: "POST",
        body: JSON.stringify({ customer_ids: ids }),
      });
      showBatchSummary(res);
      showToast(`Scored ${res.total_predicted} selected customers.`, "success");
      await Promise.all([loadEligiblePreview(), loadHistory()]);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("predRunDatasetBtn").addEventListener("click", async () => {
    const dsIdRaw = document.getElementById("predDatasetSelect").value;
    const onlyUnscored = document.getElementById("predEligibilityFilter").value === "unscored";
    const batchLimit = parseInt(document.getElementById("predBatchLimit").value, 10) || 250;

    if (!dsIdRaw) {
      const ids = Array.from(document.querySelectorAll(".pred-row-chk")).map((c) => parseInt(c.value, 10));
      if (!ids.length) return showToast("Select a dataset or load eligible customers first.", "error");
      try {
        const res = await apiFetch("/api/predictions/batch", {
          method: "POST",
          body: JSON.stringify({ customer_ids: ids }),
        });
        showBatchSummary(res);
        showToast(`Scored ${res.total_predicted} customers.`, "success");
        await Promise.all([loadEligiblePreview(), loadHistory()]);
      } catch (err) {
        showToast(err.message, "error");
      }
      return;
    }

    try {
      const res = await apiFetch("/api/predictions/batch", {
        method: "POST",
        body: JSON.stringify({
          dataset_id: parseInt(dsIdRaw, 10),
          only_unscored: onlyUnscored,
          limit: batchLimit,
        }),
      });
      showBatchSummary(res);
      showToast(`Dataset batch prediction completed (${res.total_predicted} customers).`, "success");
      await Promise.all([loadEligiblePreview(), loadHistory()]);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("histPriorityFilter").addEventListener("change", loadHistory);
  await loadMeta();
  await Promise.all([loadEligiblePreview(), loadHistory()]);
}

// ==================================================
// 5. CONTACT PRIORITIZATION & ASSIGNMENTS
// ==================================================
export async function renderAnalystPrioritization(container) {
  container.innerHTML = `
    <div class="page-head">
      <div>
        <h2>Contact Prioritization &amp; Assignments</h2>
        <p class="muted">Customers ranked by latest probability using configurable thresholds, ready for Call Agent assignment.</p>
      </div>
      <div class="filter-bar">
        <select id="prioTierFilter">
          <option value="">All Priorities</option>
          <option value="High Priority">High Priority</option>
          <option value="Medium Priority">Medium Priority</option>
          <option value="Low Priority">Low Priority</option>
        </select>
        <button class="btn secondary" id="prioExportCsvBtn">Export CSV</button>
      </div>
    </div>

    <div id="prioThresholdsBar" class="meta-strip">Loading thresholds...</div>

    <div class="grid-2">
      <section class="card">
        <h3>Prioritized Customers</h3>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Rank</th>
                <th>Customer</th>
                <th>Age / Job</th>
                <th>Probability</th>
                <th>Priority</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody id="prioTableBody"><tr><td colspan="6" class="muted">Loading...</td></tr></tbody>
          </table>
        </div>
      </section>

      <section class="card">
        <h3>Call Agent Workload &amp; Assignments</h3>
        <div id="agentWorkloadStrip" class="chip-wrap" style="margin-bottom:10px;"></div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Customer</th>
                <th>Agent</th>
                <th>Priority</th>
                <th>Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody id="assignmentsBody"><tr><td colspan="5" class="muted">Loading...</td></tr></tbody>
          </table>
        </div>
      </section>
    </div>
  `;

  let agentsCache = [];

  async function loadAll() {
    const priority = document.getElementById("prioTierFilter").value;
    try {
      const [prio, wl, assigns] = await Promise.all([
        apiFetch(`/api/prioritization${buildQuery({ limit: 100, priority })}`),
        apiFetch("/api/assignments/agent-workload"),
        apiFetch("/api/assignments?limit=50"),
      ]);

      const th = prio.thresholds || {};
      document.getElementById("prioThresholdsBar").innerHTML = `
        <span><strong>High Priority:</strong> &ge; ${th.high_priority_min ?? 0.7}</span>
        <span><strong>Medium Priority:</strong> ${th.medium_priority_min ?? 0.4} to &lt; ${th.high_priority_min ?? 0.7}</span>
        <span><strong>Low Priority:</strong> &lt; ${th.medium_priority_min ?? 0.4}</span>
        <span><strong>Total Ranked:</strong> ${formatNum(prio.total)}</span>
      `;

      agentsCache = wl || [];
      document.getElementById("agentWorkloadStrip").innerHTML = agentsCache.length
        ? agentsCache
            .map((a) => `<span class="chip">${esc(a.full_name)}: <strong>${a.active_assignments} active</strong></span>`)
            .join("")
        : `<span class="muted">No active Call Agents found.</span>`;

      const pBody = document.getElementById("prioTableBody");
      const custs = prio.customers || [];
      pBody.innerHTML = custs.length
        ? custs
            .map(
              (c) => `
              <tr>
                <td>#${c.priority_rank}</td>
                <td><strong>${esc(c.customer_code)}</strong><div class="muted small">${esc(c.contact_status)}</div></td>
                <td>${c.age} • ${esc(c.job)}</td>
                <td><strong>${c.subscription_percentage}%</strong></td>
                <td>${priorityBadge(c.priority_category)}</td>
                <td>
                  <button class="btn sm primary" data-assign-cust="${c.customer_id}" data-cust-code="${esc(c.customer_code)}">Assign</button>
                </td>
              </tr>
            `
            )
            .join("")
        : `<tr><td colspan="6" class="muted">No scored customers match this priority filter.</td></tr>`;

      const aBody = document.getElementById("assignmentsBody");
      const aList = assigns.assignments || [];
      aBody.innerHTML = aList.length
        ? aList
            .map(
              (a) => `
              <tr>
                <td><strong>${esc(a.customer_code || a.customer_id)}</strong></td>
                <td>${esc(a.agent_name || a.agent_id)}</td>
                <td>${priorityBadge(a.priority_at_assignment)}</td>
                <td>${statusBadge(a.status)}</td>
                <td>
                  ${
                    a.status !== "Reassigned"
                      ? `<button class="btn sm secondary" data-reassign-id="${a.id}">Reassign</button>`
                      : '<span class="muted small">—</span>'
                  }
                </td>
              </tr>
            `
            )
            .join("")
        : `<tr><td colspan="5" class="muted">No customer assignments yet.</td></tr>`;
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  document.getElementById("prioTierFilter").addEventListener("change", loadAll);
  document.getElementById("prioExportCsvBtn").addEventListener("click", async () => {
    const priority = document.getElementById("prioTierFilter").value;
    try {
      await apiDownload(`/api/prioritization/export${buildQuery({ priority })}`, "prioritized_customers.csv");
      showToast("Prioritized CSV downloaded.", "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("prioTableBody").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-assign-cust]");
    if (!btn) return;
    if (!agentsCache.length) return showToast("No active Call Agents available.", "error");
    const cid = parseInt(btn.dataset.assignCust, 10);
    const body = openModal(
      `Assign ${btn.dataset.custCode} to Call Agent`,
      `
      <form id="assignForm">
        <label>Select Call Agent
          <select name="agent_id" required>
            ${agentsCache.map((a) => `<option value="${a.agent_id}">${esc(a.full_name)} (${a.active_assignments} active)</option>`).join("")}
          </select>
        </label>
        <button type="submit" class="btn primary" style="margin-top:12px;">Confirm Assignment</button>
      </form>
      `
    );
    body.querySelector("#assignForm").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const agentId = parseInt(new FormData(ev.target).get("agent_id"), 10);
      try {
        await apiFetch("/api/assignments", {
          method: "POST",
          body: JSON.stringify({ customer_id: cid, agent_id: agentId }),
        });
        showToast("Customer assigned.", "success");
        closeModal();
        await loadAll();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  document.getElementById("assignmentsBody").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-reassign-id]");
    if (!btn) return;
    if (!agentsCache.length) return showToast("No active Call Agents available.", "error");
    const assignId = parseInt(btn.dataset.reassignId, 10);
    const body = openModal(
      `Reassign Customer (Assignment #${assignId})`,
      `
      <form id="reassignForm">
        <label>New Call Agent
          <select name="new_agent_id" required>
            ${agentsCache.map((a) => `<option value="${a.agent_id}">${esc(a.full_name)} (${a.active_assignments} active)</option>`).join("")}
          </select>
        </label>
        <button type="submit" class="btn primary" style="margin-top:12px;">Confirm Reassignment</button>
      </form>
      `
    );
    body.querySelector("#reassignForm").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const newAgentId = parseInt(new FormData(ev.target).get("new_agent_id"), 10);
      try {
        await apiFetch(`/api/assignments/${assignId}/reassign`, {
          method: "POST",
          body: JSON.stringify({ new_agent_id: newAgentId }),
        });
        showToast("Customer reassigned.", "success");
        closeModal();
        await loadAll();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  await loadAll();
}

// ==================================================
// 6. REPORTS, EXPORTS & REPORT GENERATION HISTORY
// ==================================================
export async function renderReportsView(container) {
  container.innerHTML = `
    <div class="page-head">
      <div>
        <h2>Campaign Reports &amp; Exports</h2>
        <p class="muted">Generate authorized reports, export CSV or PDF files, and view previous export history.</p>
      </div>
    </div>

    <section class="card" style="margin-bottom:18px;">
      <div class="filter-bar wrap">
        <select id="repTypeSelect"><option value="">Loading authorized reports...</option></select>
        <select id="repDatasetFilter"><option value="">All Datasets</option></select>
        <select id="repPriorityFilter">
          <option value="">All Priorities</option>
          <option value="High Priority">High Priority</option>
          <option value="Medium Priority">Medium Priority</option>
          <option value="Low Priority">Low Priority</option>
        </select>
        <input type="date" id="repDateFrom" title="Date From" />
        <input type="date" id="repDateTo" title="Date To" />
        <button class="btn primary" id="repPreviewBtn">Generate Preview</button>
        <button class="btn secondary" id="repCsvBtn">Export CSV</button>
        <button class="btn secondary" id="repPdfBtn">Export PDF</button>
      </div>
      <div id="repMetaStrip" class="meta-strip" style="margin-top:12px;margin-bottom:0;"></div>
    </section>

    <section class="card" style="margin-bottom:18px;">
      <div id="repSummaryCards" class="chip-wrap" style="margin-bottom:10px;"></div>
      <div class="table-wrap">
        <table id="repPreviewTable">
          <thead><tr><th class="muted">Select a report type and click Generate Preview</th></tr></thead>
          <tbody></tbody>
        </table>
      </div>
    </section>

    <section class="card">
      <h3>Previous Report Generation History</h3>
      <div class="table-wrap" style="max-height:240px;">
        <table>
          <thead><tr><th>Format</th><th>Details</th><th>Generated By</th><th>Timestamp</th></tr></thead>
          <tbody id="repHistoryBody"><tr><td colspan="4" class="muted">Loading history...</td></tr></tbody>
        </table>
      </div>
    </section>
  `;

  try {
    const [catalog, dsRes] = await Promise.all([
      apiFetch("/api/reports"),
      apiFetch("/api/datasets?limit=100").catch(() => ({ datasets: [] })),
    ]);

    const sel = document.getElementById("repTypeSelect");
    const reports = catalog.available_reports || [];
    sel.innerHTML = reports
      .map((r) => `<option value="${esc(r.report_type)}">${esc(r.title)} (${esc(r.scope)})</option>`)
      .join("");

    const dsSel = document.getElementById("repDatasetFilter");
    (dsRes.datasets || []).forEach((d) => {
      const opt = document.createElement("option");
      opt.value = d.id;
      opt.textContent = d.name;
      dsSel.appendChild(opt);
    });

    const mv = catalog.active_model_version || {};
    document.getElementById("repMetaStrip").innerHTML = `
      <span><strong>Role:</strong> ${esc(catalog.role)}</span>
      <span><strong>Active Model:</strong> ${esc(mv.label || "N/A")}</span>
      <span><strong>Formats:</strong> CSV, PDF, JSON</span>
    `;
  } catch (err) {
    showToast(err.message, "error");
    return;
  }

  function currentQuery() {
    return buildQuery({
      report_type: document.getElementById("repTypeSelect").value,
      dataset_id: document.getElementById("repDatasetFilter").value,
      priority: document.getElementById("repPriorityFilter").value,
      date_from: document.getElementById("repDateFrom").value,
      date_to: document.getElementById("repDateTo").value,
    });
  }

  async function loadHistory() {
    const tbody = document.getElementById("repHistoryBody");
    try {
      const res = await apiFetch("/api/reports/history?limit=15");
      const list = res.history || [];
      tbody.innerHTML = list.length
        ? list
            .map(
              (h) => `
              <tr>
                <td><code>${esc(h.action)}</code></td>
                <td>${esc(h.description)}</td>
                <td>${esc(h.generated_by)}</td>
                <td>${formatDate(h.created_at)}</td>
              </tr>
            `
            )
            .join("")
        : `<tr><td colspan="4" class="muted">No CSV/PDF reports exported yet.</td></tr>`;
    } catch {
      tbody.innerHTML = `<tr><td colspan="4" class="muted">Report history unavailable.</td></tr>`;
    }
  }

  async function previewReport() {
    const table = document.getElementById("repPreviewTable");
    try {
      const data = await apiFetch(`/api/reports${currentQuery()}`);
      document.getElementById("repSummaryCards").innerHTML = Object.entries(data.summary || {})
        .map(([k, v]) => `<span class="chip">${esc(k.replace(/_/g, " "))}: <strong>${esc(v)}</strong></span>`)
        .join("");

      const cols = data.columns || [];
      const rows = data.rows || [];
      table.querySelector("thead").innerHTML = `<tr>${cols.map((c) => `<th>${esc(c.replace(/_/g, " "))}</th>`).join("")}</tr>`;
      table.querySelector("tbody").innerHTML = rows.length
        ? rows
            .slice(0, 100)
            .map((r) => `<tr>${cols.map((c) => `<td>${esc(r[c])}</td>`).join("")}</tr>`)
            .join("")
        : `<tr><td colspan="${Math.max(cols.length, 1)}" class="muted">No records matched the selected filters.</td></tr>`;
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  document.getElementById("repPreviewBtn").addEventListener("click", previewReport);
  document.getElementById("repCsvBtn").addEventListener("click", async () => {
    const rtype = document.getElementById("repTypeSelect").value;
    try {
      await apiDownload(`/api/reports/export/csv${currentQuery()}`, `${rtype}_report.csv`);
      showToast("CSV report downloaded.", "success");
      await loadHistory();
    } catch (err) {
      showToast(err.message, "error");
    }
  });
  document.getElementById("repPdfBtn").addEventListener("click", async () => {
    const rtype = document.getElementById("repTypeSelect").value;
    try {
      await apiDownload(`/api/reports/export/pdf${currentQuery()}`, `${rtype}_report.pdf`);
      showToast("PDF report downloaded.", "success");
      await loadHistory();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  await Promise.all([previewReport(), loadHistory()]);
}
