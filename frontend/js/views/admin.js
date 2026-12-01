// System Administrator Dashboard Views
// Covers: System Monitoring, User Management, Role & Permission Matrix,
// ML Model Management, Activity Logs, and Backups & System Settings.

import { apiDownload, apiFetch } from "../api.js";
import {
  buildQuery,
  closeModal,
  esc,
  formatDate,
  formatNum,
  openModal,
  showToast,
  statusBadge,
} from "../ui.js";

// ==================================================
// 0. ADMINISTRATOR DASHBOARD
// ==================================================
export async function renderAdminDashboard(container) {
  container.innerHTML = `
    <div class="page-head">
      <div>
        <h2>System Administrator Dashboard</h2>
        <p class="muted">Users, datasets, customers, predictions, ML models, database health, and recent system activity.</p>
      </div>
      <button class="btn secondary" id="admDashRefreshBtn">Refresh</button>
    </div>

    <section class="kpi-grid" id="admKpiGrid">
      <div class="card kpi"><span class="label">Loading...</span><strong>—</strong></div>
    </section>

    <div class="grid-2">
      <section class="card">
        <h3>Database &amp; Application Health</h3>
        <div id="admHealthBox" class="kv-list"></div>
      </section>
      <section class="card">
        <h3>Recent System Activity</h3>
        <div class="table-wrap" style="max-height:280px;">
          <table>
            <thead><tr><th>User</th><th>Module</th><th>Action</th><th>Description</th><th>Time</th></tr></thead>
            <tbody id="admRecentLogsBody"><tr><td colspan="5" class="muted">Loading...</td></tr></tbody>
          </table>
        </div>
      </section>
    </div>
  `;

  async function refresh() {
    try {
      const [health, ov, models, logs] = await Promise.all([
        apiFetch("/api/monitoring/health"),
        apiFetch("/api/monitoring/overview"),
        apiFetch("/api/models"),
        apiFetch("/api/activity-logs?limit=10"),
      ]);

      document.getElementById("admKpiGrid").innerHTML = `
        <div class="card kpi accent-blue">
          <span class="label">Registered Users</span>
          <strong>${formatNum(ov.total_users)}</strong>
          <span class="kpi-sub">${formatNum(ov.active_users)} active</span>
        </div>
        <div class="card kpi">
          <span class="label">Datasets</span>
          <strong>${formatNum(ov.total_datasets)}</strong>
          <span class="kpi-sub">Active: ${esc(ov.active_dataset || "None")}</span>
        </div>
        <div class="card kpi">
          <span class="label">Customers</span>
          <strong>${formatNum(ov.total_customers)}</strong>
          <span class="kpi-sub">Stored in MySQL</span>
        </div>
        <div class="card kpi">
          <span class="label">ML Predictions</span>
          <strong>${formatNum(ov.total_predictions)}</strong>
          <span class="kpi-sub">Persisted history</span>
        </div>
        <div class="card kpi accent-green">
          <span class="label">Available ML Models</span>
          <strong>${formatNum(models.length)}</strong>
          <span class="kpi-sub">${esc(ov.active_model || "None")}</span>
        </div>
      `;

      document.getElementById("admHealthBox").innerHTML = `
        <div><span>Application Status</span><strong>${statusBadge(health.status)}</strong></div>
        <div><span>Database Connected</span><strong>${health.database_connected ? "Connected (OK)" : "Disconnected"}</strong></div>
        <div><span>Database Connection</span><strong><code>${esc(health.database_url)}</code></strong></div>
        <div><span>ML Model Loaded</span><strong>${health.model_loaded ? `Yes (${esc(health.model_name)})` : "No"}</strong></div>
        <div><span>Backend Uptime</span><strong>${health.uptime_seconds}s</strong></div>
      `;

      const logList = logs.logs || [];
      document.getElementById("admRecentLogsBody").innerHTML = logList.length
        ? logList
            .map(
              (l) => `
              <tr>
                <td>${esc(l.user_email || "System")}</td>
                <td><span class="chip">${esc(l.module)}</span></td>
                <td><code>${esc(l.action)}</code></td>
                <td>${esc(l.description)}</td>
                <td>${formatDate(l.created_at)}</td>
              </tr>`
            )
            .join("")
        : `<tr><td colspan="5" class="muted">No activity logs yet.</td></tr>`;
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  document.getElementById("admDashRefreshBtn").addEventListener("click", refresh);
  await refresh();
}


// ==================================================
// 0B. DATASET ADMINISTRATION (ADMIN)
// ==================================================
export async function renderAdminDatasets(container) {
  container.innerHTML = `
    <div class="page-head">
      <div>
        <h2>Dataset Administration</h2>
        <p class="muted">Monitor uploaded datasets, version snapshots, imported customers, and dependent predictions before removal.</p>
      </div>
      <button class="btn secondary" id="admDsRefreshBtn">Refresh</button>
    </div>

    <section class="card">
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>Dataset</th>
              <th>Active Version</th>
              <th>CSV Rows</th>
              <th>Missing / Dupes</th>
              <th>Imported Customers</th>
              <th>Dependent Predictions</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody id="admDsBody"><tr><td colspan="8" class="muted">Loading datasets...</td></tr></tbody>
        </table>
      </div>
    </section>
  `;

  async function loadDatasets() {
    const tbody = document.getElementById("admDsBody");
    try {
      const data = await apiFetch("/api/datasets?limit=100");
      const list = data.datasets || [];
      tbody.innerHTML = list.length
        ? list
            .map((ds) => {
              const av = ds.active_version;
              return `
                <tr>
                  <td>#${ds.id}</td>
                  <td><strong>${esc(ds.name)}</strong><div class="muted small">${esc(ds.description || "")}</div></td>
                  <td>${av ? `v${av.version_number} (${esc(av.original_filename)})` : "—"}</td>
                  <td>${av ? formatNum(av.total_records) : "—"}</td>
                  <td>${av ? `${av.missing_values_count} / ${av.duplicate_records_count}` : "—"}</td>
                  <td>${formatNum(ds.imported_customers_count ?? 0)}</td>
                  <td>${formatNum(ds.dependent_predictions_count ?? 0)}</td>
                  <td class="actions-cell">
                    <button class="btn sm secondary" data-ds-act="inspect" data-id="${ds.id}">Inspect</button>
                    ${
                      ds.name !== "Bank Marketing Full"
                        ? `<button class="btn sm danger" data-ds-act="delete" data-id="${ds.id}" data-custs="${ds.imported_customers_count ?? 0}" data-preds="${ds.dependent_predictions_count ?? 0}">Delete</button>`
                        : '<span class="muted small">Protected</span>'
                    }
                  </td>
                </tr>
              `;
            })
            .join("")
        : `<tr><td colspan="8" class="muted">No datasets registered.</td></tr>`;
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="8" class="error-box">${esc(err.message)}</td></tr>`;
    }
  }

  document.getElementById("admDsRefreshBtn").addEventListener("click", loadDatasets);
  document.getElementById("admDsBody").addEventListener("click", async (e) => {
    const btn = e.target.closest("button[data-ds-act]");
    if (!btn) return;
    const id = btn.dataset.id;
    if (btn.dataset.dsAct === "inspect") {
      try {
        const d = await apiFetch(`/api/datasets/${id}`);
        openModal(
          `Dataset Details — ${d.name}`,
          `
            <div class="kv-list">
              <div><span>Imported Customers</span><strong>${formatNum(d.imported_customers_count ?? 0)}</strong></div>
              <div><span>Dependent Predictions</span><strong>${formatNum(d.dependent_predictions_count ?? 0)}</strong></div>
              <div><span>Total Versions</span><strong>${(d.versions || []).length}</strong></div>
            </div>
            <h4 style="margin-top:14px;">Versions</h4>
            <div class="table-wrap"><table>
              <thead><tr><th>Version</th><th>File</th><th>Rows</th><th>Status</th><th>Uploaded</th></tr></thead>
              <tbody>${(d.versions || [])
                .map(
                  (v) =>
                    `<tr><td>v${v.version_number}</td><td>${esc(v.original_filename)}</td><td>${formatNum(v.total_records)}</td><td>${statusBadge(v.status)}</td><td>${formatDate(v.created_at)}</td></tr>`
                )
                .join("")}</tbody>
            </table></div>
          `,
          "wide"
        );
      } catch (err) {
        showToast(err.message, "error");
      }
    } else if (btn.dataset.dsAct === "delete") {
      const custs = parseInt(btn.dataset.custs || "0", 10);
      const preds = parseInt(btn.dataset.preds || "0", 10);
      let qs = "";
      if (custs > 0 || preds > 0) {
        if (!window.confirm(`This dataset has ${custs} imported customers and ${preds} dependent predictions. Delete anyway (force)?`)) {
          return;
        }
        qs = "?force=true";
      } else if (!window.confirm("Delete this dataset?")) {
        return;
      }
      try {
        await apiFetch(`/api/datasets/${id}${qs}`, { method: "DELETE" });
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
// 1. SYSTEM MONITORING
// ==================================================
export async function renderAdminMonitoring(container) {
  container.innerHTML = `
    <div class="page-head">
      <div>
        <h2>System Health &amp; Resource Monitoring</h2>
        <p class="muted">Real-time backend health, MySQL/DB connectivity, ML model status, and psutil resource usage.</p>
      </div>
      <button class="btn secondary" id="monRefreshBtn">Refresh Metrics</button>
    </div>

    <section class="kpi-grid" id="monKpiGrid">
      <div class="card kpi"><span class="label">Loading...</span><strong>—</strong></div>
    </section>

    <div class="grid-2">
      <section class="card">
        <h3>Database &amp; Platform Overview</h3>
        <div id="monOverviewBox" class="kv-list"></div>
      </section>
      <section class="card">
        <h3>Recent Security Events</h3>
        <div class="table-wrap" style="max-height:260px;">
          <table>
            <thead><tr><th>Action</th><th>Description</th><th>Time</th></tr></thead>
            <tbody id="monSecEventsBody"><tr><td colspan="3" class="muted">Loading...</td></tr></tbody>
          </table>
        </div>
      </section>
    </div>
  `;

  async function refresh() {
    try {
      const [health, ov, perf] = await Promise.all([
        apiFetch("/api/monitoring/health"),
        apiFetch("/api/monitoring/overview"),
        apiFetch("/api/monitoring/performance"),
      ]);

      document.getElementById("monKpiGrid").innerHTML = `
        <div class="card kpi ${health.status === "healthy" ? "accent-green" : ""}">
          <span class="label">System Health</span>
          <strong>${esc(health.status.toUpperCase())}</strong>
          <span class="kpi-sub">DB: ${health.database_connected ? "Connected" : "Disconnected"}</span>
        </div>
        <div class="card kpi">
          <span class="label">ML Model Ready</span>
          <strong>${health.model_loaded ? "Loaded" : "Not Loaded"}</strong>
          <span class="kpi-sub">${esc(health.model_name)}</span>
        </div>
        <div class="card kpi">
          <span class="label">CPU Usage</span>
          <strong>${perf.cpu_percent}%</strong>
          <span class="kpi-sub">Python ${esc(perf.python_version)}</span>
        </div>
        <div class="card kpi">
          <span class="label">Process / System Memory</span>
          <strong>${perf.process_memory_mb} MB</strong>
          <span class="kpi-sub">Host RAM: ${perf.system_memory_percent}% • Uptime: ${perf.uptime_seconds}s</span>
        </div>
      `;

      document.getElementById("monOverviewBox").innerHTML = `
        <div><span>Total Users (Active)</span><strong>${formatNum(ov.total_users)} (${formatNum(ov.active_users)})</strong></div>
        <div><span>Total Customers</span><strong>${formatNum(ov.total_customers)}</strong></div>
        <div><span>Total Predictions</span><strong>${formatNum(ov.total_predictions)}</strong></div>
        <div><span>Total Datasets</span><strong>${formatNum(ov.total_datasets)}</strong></div>
        <div><span>Active Dataset</span><strong>${esc(ov.active_dataset || "None")}</strong></div>
        <div><span>Active ML Model</span><strong>${esc(ov.active_model || "None")}</strong></div>
        <div><span>Database Engine</span><strong><code>${esc(health.database_url)}</code></strong></div>
      `;

      const events = ov.recent_security_events || [];
      document.getElementById("monSecEventsBody").innerHTML = events.length
        ? events
            .map(
              (ev) => `
              <tr>
                <td>${statusBadge(ev.action)}</td>
                <td>${esc(ev.description)}</td>
                <td>${formatDate(ev.created_at)}</td>
              </tr>`
            )
            .join("")
        : `<tr><td colspan="3" class="muted">No failed login or security alerts recorded.</td></tr>`;
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  document.getElementById("monRefreshBtn").addEventListener("click", refresh);
  await refresh();
}

// ==================================================
// 2. USER MANAGEMENT
// ==================================================
export async function renderAdminUsers(container) {
  container.innerHTML = `
    <div class="page-head">
      <div>
        <h2>User Account Management</h2>
        <p class="muted">Create users, assign roles, activate/deactivate accounts, and reset passwords.</p>
      </div>
      <div class="filter-bar">
        <input type="text" id="usrSearch" placeholder="Search name or email..." />
        <button class="btn secondary" id="usrSearchBtn">Search</button>
        <button class="btn primary" id="usrAddBtn">+ Create User</button>
      </div>
    </div>

    <section class="card">
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>Full Name</th>
              <th>Email</th>
              <th>Role</th>
              <th>Status</th>
              <th>Last Login</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody id="usrTableBody"><tr><td colspan="7" class="muted">Loading users...</td></tr></tbody>
        </table>
      </div>
    </section>
  `;

  let rolesCache = [];

  async function loadUsers() {
    const search = document.getElementById("usrSearch").value.trim();
    const tbody = document.getElementById("usrTableBody");
    try {
      const [usersRes, rolesRes] = await Promise.all([
        apiFetch(`/api/users${buildQuery({ limit: 100, search })}`),
        rolesCache.length ? Promise.resolve(rolesCache) : apiFetch("/api/roles"),
      ]);
      rolesCache = rolesRes;
      const list = usersRes.users || [];
      if (!list.length) {
        tbody.innerHTML = `<tr><td colspan="7" class="muted">No users found.</td></tr>`;
        return;
      }
      tbody.innerHTML = list
        .map(
          (u) => `
          <tr>
            <td>#${u.id}</td>
            <td><strong>${esc(u.full_name)}</strong></td>
            <td>${esc(u.email)}</td>
            <td><span class="chip">${esc(u.role_name)}</span></td>
            <td>${statusBadge(u.is_active ? "Active" : "Inactive")}</td>
            <td>${formatDate(u.last_login)}</td>
            <td class="actions-cell">
              <button class="btn sm secondary" data-action="edit" data-id="${u.id}">Edit</button>
              <button class="btn sm secondary" data-action="toggle" data-id="${u.id}" data-active="${u.is_active}">${
            u.is_active ? "Deactivate" : "Activate"
          }</button>
              <button class="btn sm secondary" data-action="reset" data-id="${u.id}" data-email="${esc(u.email)}">Reset PW</button>
              <button class="btn sm danger" data-action="delete" data-id="${u.id}">Delete</button>
            </td>
          </tr>
        `
        )
        .join("");
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="7" class="error-box">${esc(err.message)}</td></tr>`;
    }
  }

  document.getElementById("usrSearchBtn").addEventListener("click", loadUsers);

  document.getElementById("usrAddBtn").addEventListener("click", () => {
    const roleOpts = rolesCache.map((r) => `<option value="${r.id}">${esc(r.name)}</option>`).join("");
    const body = openModal(
      "Create User Account",
      `
      <form id="createUserForm" class="form-grid">
        <label>Full Name<input name="full_name" required minlength="2" /></label>
        <label>Email<input type="email" name="email" required /></label>
        <label>Password (min 8 chars)<input type="password" name="password" required minlength="8" /></label>
        <label>Role<select name="role_id" required>${roleOpts}</select></label>
        <div class="form-actions"><button type="submit" class="btn primary">Create User</button></div>
      </form>
      `
    );
    body.querySelector("#createUserForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const payload = Object.fromEntries(new FormData(e.target).entries());
      payload.role_id = parseInt(payload.role_id, 10);
      payload.is_active = true;
      try {
        await apiFetch("/api/users", { method: "POST", body: JSON.stringify(payload) });
        showToast("User created successfully.", "success");
        closeModal();
        await loadUsers();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  document.getElementById("usrTableBody").addEventListener("click", async (e) => {
    const btn = e.target.closest("button[data-action]");
    if (!btn) return;
    const id = btn.dataset.id;
    const action = btn.dataset.action;

    if (action === "edit") {
      try {
        const u = await apiFetch(`/api/users/${id}`);
        const roleOpts = rolesCache
          .map((r) => `<option value="${r.id}" ${r.id === u.role_id ? "selected" : ""}>${esc(r.name)}</option>`)
          .join("");
        const body = openModal(
          `Edit User #${u.id}`,
          `
          <form id="editUserForm" class="form-grid">
            <label>Full Name<input name="full_name" value="${esc(u.full_name)}" required /></label>
            <label>Email<input type="email" name="email" value="${esc(u.email)}" required /></label>
            <label>Role<select name="role_id">${roleOpts}</select></label>
            <div class="form-actions"><button type="submit" class="btn primary">Save Changes</button></div>
          </form>
          `
        );
        body.querySelector("#editUserForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const payload = Object.fromEntries(new FormData(ev.target).entries());
          payload.role_id = parseInt(payload.role_id, 10);
          try {
            await apiFetch(`/api/users/${id}`, { method: "PUT", body: JSON.stringify(payload) });
            showToast("User updated.", "success");
            closeModal();
            await loadUsers();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      } catch (err) {
        showToast(err.message, "error");
      }
    } else if (action === "toggle") {
      const nextActive = btn.dataset.active !== "true";
      try {
        await apiFetch(`/api/users/${id}/status`, {
          method: "PATCH",
          body: JSON.stringify({ is_active: nextActive }),
        });
        showToast(`User ${nextActive ? "activated" : "deactivated"}.`, "success");
        await loadUsers();
      } catch (err) {
        showToast(err.message, "error");
      }
    } else if (action === "reset") {
      const body = openModal(
        `Reset Password for ${btn.dataset.email}`,
        `
        <form id="resetPwForm">
          <label>New Password (min 8 chars)
            <input type="password" name="new_password" required minlength="8" />
          </label>
          <button type="submit" class="btn primary" style="margin-top:12px;">Reset Password</button>
        </form>
        `
      );
      body.querySelector("#resetPwForm").addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const newPassword = new FormData(ev.target).get("new_password");
        try {
          await apiFetch(`/api/users/${id}/reset-password`, {
            method: "POST",
            body: JSON.stringify({ new_password: newPassword }),
          });
          showToast("Password reset.", "success");
          closeModal();
        } catch (err) {
          showToast(err.message, "error");
        }
      });
    } else if (action === "delete") {
      if (!window.confirm("Delete this user account?")) return;
      try {
        await apiFetch(`/api/users/${id}`, { method: "DELETE" });
        showToast("User deleted.", "success");
        await loadUsers();
      } catch (err) {
        showToast(err.message, "error");
      }
    }
  });

  await loadUsers();
}

// ==================================================
// 3. ROLE & PERMISSION MATRIX
// ==================================================
export async function renderAdminRoles(container) {
  container.innerHTML = `
    <div class="page-head">
      <div>
        <h2>Roles &amp; Permissions (RBAC)</h2>
        <p class="muted">Inspect and update granular permissions across the 3 system stakeholder roles.</p>
      </div>
    </div>
    <div id="rolesGrid" class="roles-grid"><div class="card muted">Loading roles &amp; 29 permissions...</div></div>
  `;

  async function loadRoles() {
    try {
      const [roles, perms] = await Promise.all([
        apiFetch("/api/roles"),
        apiFetch("/api/roles/permissions"),
      ]);

      const byModule = {};
      perms.forEach((p) => {
        byModule[p.module] = byModule[p.module] || [];
        byModule[p.module].push(p);
      });

      const grid = document.getElementById("rolesGrid");
      grid.innerHTML = roles
        .map((role) => {
          const granted = new Set(role.permissions || []);
          const modulesHtml = Object.entries(byModule)
            .map(
              ([mod, list]) => `
              <div class="perm-module">
                <strong>${esc(mod)}</strong>
                ${list
                  .map(
                    (p) => `
                  <label class="perm-check">
                    <input type="checkbox" class="role-perm-chk" data-role="${role.id}" value="${esc(p.code)}" ${
                      granted.has(p.code) ? "checked" : ""
                    } />
                    <span><code>${esc(p.code)}</code></span>
                  </label>
                `
                  )
                  .join("")}
              </div>
            `
            )
            .join("");

          return `
            <section class="card">
              <div class="section-header">
                <div>
                  <h3>${esc(role.name)}</h3>
                  <p class="muted small">${esc(role.description || "")}</p>
                </div>
                <button class="btn sm primary save-role-btn" data-role="${role.id}">Save Permissions</button>
              </div>
              <div class="perm-modules-wrap">${modulesHtml}</div>
            </section>
          `;
        })
        .join("");

      grid.querySelectorAll(".save-role-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const rid = btn.dataset.role;
          const codes = Array.from(grid.querySelectorAll(`.role-perm-chk[data-role="${rid}"]:checked`)).map(
            (c) => c.value
          );
          try {
            await apiFetch(`/api/roles/${rid}/permissions`, {
              method: "PUT",
              body: JSON.stringify({ permission_codes: codes }),
            });
            showToast("Role permissions updated.", "success");
            await loadRoles();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  await loadRoles();
}

// ==================================================
// 4. ML MODEL MANAGEMENT
// ==================================================
export async function renderAdminModels(container) {
  container.innerHTML = `
    <div class="page-head">
      <div>
        <h2>ML Model Registry &amp; Version Management</h2>
        <p class="muted">Inspect registered models, stored evaluation metrics, validate .joblib bundles, and switch active versions.</p>
      </div>
    </div>
    <div id="modelsContainer"><div class="card muted">Loading ML models...</div></div>
  `;

  async function loadModels() {
    try {
      const models = await apiFetch("/api/models");
      const box = document.getElementById("modelsContainer");
      if (!models.length) {
        box.innerHTML = `<div class="card muted">No ML models registered.</div>`;
        return;
      }

      box.innerHTML = models
        .map(
          (m) => `
          <section class="card" style="margin-bottom:20px;">
            <div class="section-header">
              <div>
                <h3>${esc(m.name)} <span class="chip">${esc(m.algorithm)}</span></h3>
                <p class="muted">${esc(m.description || "")}</p>
              </div>
              <button class="btn sm primary upload-mv-btn" data-model-id="${m.id}" data-model-name="${esc(m.name)}">+ Upload Version (.joblib)</button>
            </div>
            <div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Version</th>
                    <th>Features</th>
                    <th>Accuracy</th>
                    <th>Precision</th>
                    <th>Recall</th>
                    <th>F1</th>
                    <th>ROC-AUC</th>
                    <th>Status</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  ${(m.versions || [])
                    .map(
                      (v) => `
                    <tr>
                      <td><strong>${esc(v.version_tag)}</strong><div class="muted small">${esc(v.notes || "")}</div></td>
                      <td>${v.feature_count}</td>
                      <td>${v.accuracy !== null ? v.accuracy.toFixed(4) : "—"}</td>
                      <td>${v.precision_score !== null ? v.precision_score.toFixed(4) : "—"}</td>
                      <td>${v.recall_score !== null ? v.recall_score.toFixed(4) : "—"}</td>
                      <td>${v.f1_score !== null ? v.f1_score.toFixed(4) : "—"}</td>
                      <td>${v.roc_auc !== null ? v.roc_auc.toFixed(4) : "—"}</td>
                      <td>${statusBadge(v.status)}</td>
                      <td>
                        ${
                          v.id !== m.active_version_id
                            ? `<button class="btn sm secondary activate-mv-btn" data-model="${m.id}" data-ver="${v.id}">Activate</button>`
                            : '<span class="muted small">Active</span>'
                        }
                        ${
                          v.status !== "inactive" && v.id !== m.active_version_id
                            ? `<button class="btn sm secondary deactivate-mv-btn" data-model="${m.id}" data-ver="${v.id}">Deactivate</button>`
                            : ""
                        }
                      </td>
                    </tr>
                  `
                    )
                    .join("")}
                </tbody>
              </table>
            </div>
          </section>
        `
        )
        .join("");

      box.querySelectorAll(".activate-mv-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await apiFetch(`/api/models/${btn.dataset.model}/activate/${btn.dataset.ver}`, { method: "POST" });
            showToast("Model version activated.", "success");
            await loadModels();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });

      box.querySelectorAll(".deactivate-mv-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await apiFetch(`/api/models/${btn.dataset.model}/versions/${btn.dataset.ver}/status`, {
              method: "PATCH",
              body: JSON.stringify({ status: "inactive" }),
            });
            showToast("Model version set to inactive.", "success");
            await loadModels();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });

      box.querySelectorAll(".upload-mv-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          const mid = btn.dataset.modelId;
          const body = openModal(
            `Upload Version for ${btn.dataset.modelName}`,
            `
            <form id="uploadMvForm" class="form-grid">
              <label>Version Tag<input name="version_tag" placeholder="v1.1.0" required /></label>
              <label>Notes<input name="notes" placeholder="Evaluation notes" /></label>
              <label>Accuracy (0-1)<input type="number" step="0.0001" min="0" max="1" name="accuracy" /></label>
              <label>Precision (0-1)<input type="number" step="0.0001" min="0" max="1" name="precision_score" /></label>
              <label>Recall (0-1)<input type="number" step="0.0001" min="0" max="1" name="recall_score" /></label>
              <label>F1-Score (0-1)<input type="number" step="0.0001" min="0" max="1" name="f1_score" /></label>
              <label>ROC-AUC (0-1)<input type="number" step="0.0001" min="0" max="1" name="roc_auc" /></label>
              <label>Joblib Bundle (.joblib)<input type="file" name="file" accept=".joblib" required /></label>
              <label class="checkbox-inline"><input type="checkbox" name="activate" /> Activate immediately</label>
              <div class="form-actions"><button type="submit" class="btn primary">Validate &amp; Upload</button></div>
            </form>
            `,
            "wide"
          );
          body.querySelector("#uploadMvForm").addEventListener("submit", async (e) => {
            e.preventDefault();
            const fd = new FormData(e.target);
            fd.set("activate", e.target.activate.checked ? "true" : "false");
            for (const key of ["accuracy", "precision_score", "recall_score", "f1_score", "roc_auc"]) {
              if (!String(fd.get(key) || "").trim()) fd.delete(key);
            }
            try {
              await apiFetch(`/api/models/${mid}/versions`, { method: "POST", body: fd });
              showToast("Model version validated and registered.", "success");
              closeModal();
              await loadModels();
            } catch (err) {
              showToast(err.message, "error");
            }
          });
        });
      });
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  await loadModels();
}

// ==================================================
// 5. IMMUTABLE ACTIVITY LOGS
// ==================================================
export async function renderAdminLogs(container) {
  let offset = 0;
  const limit = 40;

  container.innerHTML = `
    <div class="page-head">
      <div>
        <h2>System Activity &amp; Audit Logs</h2>
        <p class="muted">Immutable audit trail of logins, dataset uploads, predictions, assignments, and admin actions.</p>
      </div>
      <div class="filter-bar wrap">
        <input type="text" id="logSearch" placeholder="Search description..." />
        <input type="text" id="logModule" placeholder="Module (auth, reports...)" />
        <input type="text" id="logAction" placeholder="Action (LOGIN_SUCCESS...)" />
        <button class="btn secondary" id="logFilterBtn">Filter</button>
      </div>
    </div>

    <section class="card">
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>ID</th><th>User</th><th>Module</th><th>Action</th><th>Description</th><th>IP</th><th>Timestamp</th></tr>
          </thead>
          <tbody id="logsTableBody"><tr><td colspan="7" class="muted">Loading logs...</td></tr></tbody>
        </table>
      </div>
      <div class="pagination-bar" id="logsPagination"></div>
    </section>
  `;

  async function loadLogs() {
    const qs = buildQuery({
      limit,
      offset,
      search: document.getElementById("logSearch").value,
      module: document.getElementById("logModule").value,
      action: document.getElementById("logAction").value,
    });
    const tbody = document.getElementById("logsTableBody");
    try {
      const data = await apiFetch(`/api/activity-logs${qs}`);
      const logs = data.logs || [];
      tbody.innerHTML = logs.length
        ? logs
            .map(
              (l) => `
              <tr>
                <td>#${l.id}</td>
                <td>${esc(l.user_email || "System")}</td>
                <td><span class="chip">${esc(l.module)}</span></td>
                <td><code>${esc(l.action)}</code></td>
                <td>${esc(l.description)}</td>
                <td>${esc(l.ip_address || "—")}</td>
                <td>${formatDate(l.created_at)}</td>
              </tr>
            `
            )
            .join("")
        : `<tr><td colspan="7" class="muted">No audit events match the filter.</td></tr>`;

      const total = data.total || 0;
      const end = Math.min(offset + limit, total);
      document.getElementById("logsPagination").innerHTML = `
        <span class="muted">Showing ${total === 0 ? 0 : offset + 1}–${end} of ${formatNum(total)}</span>
        <div class="btn-group">
          <button class="btn sm secondary" id="logPrev" ${offset === 0 ? "disabled" : ""}>Prev</button>
          <button class="btn sm secondary" id="logNext" ${end >= total ? "disabled" : ""}>Next</button>
        </div>
      `;
      document.getElementById("logPrev").addEventListener("click", () => {
        offset = Math.max(0, offset - limit);
        loadLogs();
      });
      document.getElementById("logNext").addEventListener("click", () => {
        offset += limit;
        loadLogs();
      });
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="7" class="error-box">${esc(err.message)}</td></tr>`;
    }
  }

  document.getElementById("logFilterBtn").addEventListener("click", () => {
    offset = 0;
    loadLogs();
  });
  await loadLogs();
}

// ==================================================
// 6. BACKUPS & SYSTEM SETTINGS
// ==================================================
export async function renderAdminBackupsAndSettings(container) {
  container.innerHTML = `
    <div class="page-head">
      <div>
        <h2>Backups, Recovery &amp; System Settings</h2>
        <p class="muted">Manage SHA-256 verified database backups and configurable ML classification/priority thresholds.</p>
      </div>
      <button class="btn primary" id="createBackupBtn">+ Create Backup Now</button>
    </div>

    <div class="grid-2">
      <section class="card">
        <h3>Database Backups</h3>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Name</th><th>Size</th><th>Status</th><th>Created</th><th>Actions</th></tr></thead>
            <tbody id="backupsBody"><tr><td colspan="5" class="muted">Loading...</td></tr></tbody>
          </table>
        </div>
      </section>

      <section class="card">
        <h3>System Settings &amp; Thresholds</h3>
        <p class="muted">Changes apply immediately to new predictions and prioritization.</p>
        <div id="settingsList">Loading settings...</div>
      </section>
    </div>
  `;

  async function loadAll() {
    try {
      const [backups, settings] = await Promise.all([
        apiFetch("/api/backups"),
        apiFetch("/api/backups/settings/all"),
      ]);

      const bBody = document.getElementById("backupsBody");
      bBody.innerHTML = backups.length
        ? backups
            .map(
              (b) => `
              <tr>
                <td><strong>${esc(b.backup_name)}</strong><div class="muted small">SHA256: ${esc((b.checksum || "").slice(0, 14))}...</div></td>
                <td>${formatNum(b.file_size_bytes)} B</td>
                <td>${statusBadge(b.status)}</td>
                <td>${formatDate(b.created_at)}</td>
                <td class="actions-cell">
                  <button class="btn sm secondary" data-b-action="download" data-id="${b.id}" data-name="${esc(b.backup_name)}">Download</button>
                  <button class="btn sm primary" data-b-action="restore" data-id="${b.id}">Restore</button>
                  <button class="btn sm danger" data-b-action="delete" data-id="${b.id}">Delete</button>
                </td>
              </tr>
            `
            )
            .join("")
        : `<tr><td colspan="5" class="muted">No backups created yet.</td></tr>`;

      const sBox = document.getElementById("settingsList");
      sBox.innerHTML = settings
        .map(
          (s) => `
          <form class="setting-row" data-key="${esc(s.setting_key)}">
            <div>
              <strong><code>${esc(s.setting_key)}</code></strong>
              <div class="muted small">${esc(s.description || "")}</div>
            </div>
            <div class="inline-form">
              <input type="text" name="setting_value" value="${esc(s.setting_value)}" required />
              <button type="submit" class="btn sm primary">Save</button>
            </div>
          </form>
        `
        )
        .join("");

      sBox.querySelectorAll(".setting-row").forEach((form) => {
        form.addEventListener("submit", async (e) => {
          e.preventDefault();
          const key = form.dataset.key;
          const val = new FormData(form).get("setting_value");
          try {
            await apiFetch(`/api/backups/settings/${encodeURIComponent(key)}`, {
              method: "PUT",
              body: JSON.stringify({ setting_value: val }),
            });
            showToast(`Updated '${key}' to '${val}'.`, "success");
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  document.getElementById("createBackupBtn").addEventListener("click", async () => {
    try {
      await apiFetch("/api/backups", { method: "POST" });
      showToast("Database backup created with SHA-256 checksum.", "success");
      await loadAll();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("backupsBody").addEventListener("click", async (e) => {
    const btn = e.target.closest("button[data-b-action]");
    if (!btn) return;
    const id = btn.dataset.id;
    const action = btn.dataset.bAction;

    if (action === "download") {
      try {
        await apiDownload(`/api/backups/${id}/download`, btn.dataset.name || "backup.json");
      } catch (err) {
        showToast(err.message, "error");
      }
    } else if (action === "restore") {
      if (!window.confirm("Validate SHA-256 integrity and restore this backup?")) return;
      try {
        await apiFetch(`/api/backups/${id}/restore`, {
          method: "POST",
          body: JSON.stringify({ confirm: true }),
        });
        showToast("Backup validated and marked restored.", "success");
        await loadAll();
      } catch (err) {
        showToast(err.message, "error");
      }
    } else if (action === "delete") {
      if (!window.confirm("Delete this backup permanently?")) return;
      try {
        await apiFetch(`/api/backups/${id}`, { method: "DELETE" });
        showToast("Backup deleted.", "success");
        await loadAll();
      } catch (err) {
        showToast(err.message, "error");
      }
    }
  });

  await loadAll();
}
