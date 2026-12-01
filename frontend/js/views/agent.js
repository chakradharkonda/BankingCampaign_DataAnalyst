// Call Agent Dashboard Views
// Covers: Agent Overview Dashboard, Assigned Customers & Call Recording,
// Call History & Notes, and Follow-up Scheduler.

import { apiFetch } from "../api.js";
import {
  buildQuery,
  closeModal,
  esc,
  formatDate,
  formatNum,
  openModal,
  priorityBadge,
  showToast,
  statusBadge,
} from "../ui.js";

const AGENT_STATUSES = [
  "Not Contacted",
  "Contacted",
  "Interested",
  "Not Interested",
  "Follow-up Required",
  "Subscribed",
];
const CALL_OUTCOMES = [
  "Interested",
  "Not Interested",
  "Requested Callback",
  "No Response",
  "Successfully Subscribed",
];

function opts(list, sel = "") {
  return list.map((x) => `<option value="${esc(x)}" ${x === sel ? "selected" : ""}>${esc(x)}</option>`).join("");
}

// ==================================================
// 1. AGENT DASHBOARD
// ==================================================
export async function renderAgentDashboard(container) {
  container.innerHTML = `
    <div class="page-head">
      <div>
        <h2>Call Agent Workspace</h2>
        <p class="muted">Your assigned prioritized customers, follow-up alerts, and recent outreach activity.</p>
      </div>
      <button class="btn secondary" id="agDashRefreshBtn">Refresh</button>
    </div>

    <section class="kpi-grid" id="agKpiGrid">
      <div class="card kpi"><span class="label">Loading...</span><strong>—</strong></div>
    </section>

    <section class="card">
      <h3>Recent Call Activities</h3>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Customer</th><th>Outcome</th><th>Contact Status</th><th>Notes</th><th>Follow-up</th><th>Recorded At</th></tr></thead>
          <tbody id="agRecentBody"><tr><td colspan="6" class="muted">Loading...</td></tr></tbody>
        </table>
      </div>
    </section>
  `;

  async function refresh() {
    try {
      const d = await apiFetch("/api/agent/dashboard");
      document.getElementById("agKpiGrid").innerHTML = `
        <div class="card kpi"><span class="label">Assigned Customers</span><strong>${formatNum(d.total_assigned_customers)}</strong></div>
        <div class="card kpi accent-green"><span class="label">High Priority</span><strong>${formatNum(d.high_priority_count)}</strong><span class="kpi-sub">Med: ${d.medium_priority_count} • Low: ${d.low_priority_count}</span></div>
        <div class="card kpi accent-amber"><span class="label">Pending Contacts</span><strong>${formatNum(d.pending_contacts)}</strong><span class="kpi-sub">Completed: ${d.completed_contacts}</span></div>
        <div class="card kpi"><span class="label">Upcoming / Overdue Follow-ups</span><strong>${formatNum(d.upcoming_followups)} / ${formatNum(d.overdue_followups)}</strong></div>
      `;

      const acts = d.recent_activities || [];
      document.getElementById("agRecentBody").innerHTML = acts.length
        ? acts
            .map(
              (n) => `
              <tr>
                <td><strong>${esc(n.customer_code || n.customer_id)}</strong></td>
                <td>${esc(n.call_outcome)}</td>
                <td>${statusBadge(n.contact_status)}</td>
                <td>${esc(n.notes || "—")}</td>
                <td>${formatDate(n.follow_up_date)}</td>
                <td>${formatDate(n.created_at)}</td>
              </tr>`
            )
            .join("")
        : `<tr><td colspan="6" class="muted">No call outcomes recorded yet.</td></tr>`;
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  document.getElementById("agDashRefreshBtn").addEventListener("click", refresh);
  await refresh();
}

// ==================================================
// 2. ASSIGNED CUSTOMERS & RECORD CALL OUTCOME
// ==================================================
export async function renderAgentCustomers(container) {
  container.innerHTML = `
    <div class="page-head">
      <div>
        <h2>Assigned Customers Queue</h2>
        <p class="muted">Sorted by ML subscription probability descending. Access is strictly limited to your assigned customers.</p>
      </div>
      <div class="filter-bar wrap">
        <input type="text" id="agSearch" placeholder="Search code, job..." />
        <select id="agPrioFilter">
          <option value="">All Priorities</option>
          <option value="High Priority">High Priority</option>
          <option value="Medium Priority">Medium Priority</option>
          <option value="Low Priority">Low Priority</option>
        </select>
        <select id="agStatusFilter"><option value="">All Statuses</option>${opts(AGENT_STATUSES)}</select>
        <button class="btn secondary" id="agFilterBtn">Filter</button>
      </div>
    </div>

    <section class="card">
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Customer</th>
              <th>Age / Job</th>
              <th>Contact</th>
              <th>ML Probability</th>
              <th>Priority</th>
              <th>Contact Status</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody id="agCustBody"><tr><td colspan="7" class="muted">Loading assigned customers...</td></tr></tbody>
        </table>
      </div>
    </section>
  `;

  async function loadCustomers() {
    const qs = buildQuery({
      limit: 100,
      search: document.getElementById("agSearch").value,
      priority: document.getElementById("agPrioFilter").value,
      contact_status: document.getElementById("agStatusFilter").value,
    });
    const tbody = document.getElementById("agCustBody");
    try {
      const data = await apiFetch(`/api/agent/customers${qs}`);
      const list = data.customers || [];
      tbody.innerHTML = list.length
        ? list
            .map(
              (c) => `
              <tr>
                <td><strong>${esc(c.customer_code)}</strong><div class="muted small">Assign: ${esc(c.assignment_status)}</div></td>
                <td>${c.age} • ${esc(c.job)}</td>
                <td>${esc(c.contact)}</td>
                <td><strong>${c.subscription_percentage !== null ? c.subscription_percentage + "%" : "—"}</strong></td>
                <td>${priorityBadge(c.priority_category)}</td>
                <td>${statusBadge(c.contact_status)}</td>
                <td class="actions-cell">
                  <button class="btn sm secondary" data-ag-action="detail" data-id="${c.customer_id}">Details</button>
                  <button class="btn sm primary" data-ag-action="call" data-id="${c.customer_id}" data-code="${esc(c.customer_code)}">Log Call</button>
                </td>
              </tr>`
            )
            .join("")
        : `<tr><td colspan="7" class="muted">No assigned customers match your filters.</td></tr>`;
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="7" class="error-box">${esc(err.message)}</td></tr>`;
    }
  }

  function openCallModal(customerId, customerCode) {
    const body = openModal(
      `Log Call Outcome — ${customerCode}`,
      `
      <form id="agCallForm" class="form-grid">
        <label>Contact Status<select name="contact_status">${opts(AGENT_STATUSES, "Contacted")}</select></label>
        <label>Call Outcome<select name="call_outcome">${opts(CALL_OUTCOMES, "Interested")}</select></label>
        <label style="grid-column:1/-1;">Follow-up Date/Time (optional, must be in future)
          <input type="datetime-local" name="follow_up_date" />
        </label>
        <label style="grid-column:1/-1;">Notes
          <textarea name="notes" rows="3" placeholder="Conversation summary..."></textarea>
        </label>
        <div class="form-actions"><button type="submit" class="btn primary">Save Call Outcome</button></div>
      </form>
      `
    );
    body.querySelector("#agCallForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const payload = {
        customer_id: customerId,
        contact_status: fd.get("contact_status"),
        call_outcome: fd.get("call_outcome"),
        notes: fd.get("notes") || null,
        follow_up_date: fd.get("follow_up_date") ? new Date(fd.get("follow_up_date")).toISOString() : null,
      };
      try {
        await apiFetch("/api/agent/calls", { method: "POST", body: JSON.stringify(payload) });
        showToast("Call outcome recorded.", "success");
        closeModal();
        await loadCustomers();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  }

  document.getElementById("agFilterBtn").addEventListener("click", loadCustomers);
  document.getElementById("agCustBody").addEventListener("click", async (e) => {
    const btn = e.target.closest("button[data-ag-action]");
    if (!btn) return;
    const cid = parseInt(btn.dataset.id, 10);
    if (btn.dataset.agAction === "call") {
      openCallModal(cid, btn.dataset.code);
    } else if (btn.dataset.agAction === "detail") {
      try {
        const detail = await apiFetch(`/api/agent/customers/${cid}`);
        const c = detail.customer;
        const pred = detail.latest_prediction;
        const calls = detail.call_history || [];
        openModal(
          `Customer ${c.customer_code}`,
          `
          <div class="grid-2">
            <div>
              <h4>Customer Profile</h4>
              <div class="kv-list">
                <div><span>Age / Job</span><strong>${c.age} • ${esc(c.job)}</strong></div>
                <div><span>Marital / Education</span><strong>${esc(c.marital)} • ${esc(c.education)}</strong></div>
                <div><span>Contact / Month</span><strong>${esc(c.contact)} • ${esc(c.month)}</strong></div>
                <div><span>Previous Outcome</span><strong>${esc(c.poutcome)}</strong></div>
                <div><span>Current Status</span><strong>${esc(c.contact_status)}</strong></div>
              </div>
            </div>
            <div>
              <h4>ML Prediction (Advisory Only)</h4>
              ${
                pred
                  ? `<div class="kv-list">
                      <div><span>Predicted Label</span><strong>${esc(pred.predicted_label)}</strong></div>
                      <div><span>Probability</span><strong>${pred.subscription_percentage}%</strong></div>
                      <div><span>Priority</span><strong>${esc(pred.priority_category)}</strong></div>
                    </div>`
                  : `<p class="muted">Not scored yet.</p>`
              }
            </div>
          </div>
          <h4 style="margin-top:16px;">Your Call History</h4>
          <div class="table-wrap" style="max-height:200px;">
            <table>
              <thead><tr><th>Outcome</th><th>Status</th><th>Notes</th><th>Follow-up</th><th>Time</th></tr></thead>
              <tbody>
                ${
                  calls.length
                    ? calls
                        .map(
                          (n) =>
                            `<tr><td>${esc(n.call_outcome)}</td><td>${statusBadge(n.contact_status)}</td><td>${esc(n.notes || "—")}</td><td>${formatDate(n.follow_up_date)}</td><td>${formatDate(n.created_at)}</td></tr>`
                        )
                        .join("")
                    : `<tr><td colspan="5" class="muted">No calls recorded for this customer yet.</td></tr>`
                }
              </tbody>
            </table>
          </div>
          `,
          "wide"
        );
      } catch (err) {
        showToast(err.message, "error");
      }
    }
  });

  await loadCustomers();
}

// ==================================================
// 3. CALL HISTORY & EDIT OWN NOTES
// ==================================================
export async function renderAgentCalls(container) {
  container.innerHTML = `
    <div class="page-head">
      <div>
        <h2>My Call History</h2>
        <p class="muted">View and edit call notes you have recorded.</p>
      </div>
    </div>
    <section class="card">
      <div class="table-wrap">
        <table>
          <thead><tr><th>Customer</th><th>Outcome</th><th>Status</th><th>Notes</th><th>Follow-up</th><th>Recorded</th><th>Action</th></tr></thead>
          <tbody id="agCallsBody"><tr><td colspan="7" class="muted">Loading...</td></tr></tbody>
        </table>
      </div>
    </section>
  `;

  async function loadCalls() {
    const tbody = document.getElementById("agCallsBody");
    try {
      const data = await apiFetch("/api/agent/calls?limit=100");
      const list = data.calls || [];
      tbody.innerHTML = list.length
        ? list
            .map(
              (n) => `
              <tr>
                <td><strong>${esc(n.customer_code || n.customer_id)}</strong></td>
                <td>${esc(n.call_outcome)}</td>
                <td>${statusBadge(n.contact_status)}</td>
                <td>${esc(n.notes || "—")}</td>
                <td>${formatDate(n.follow_up_date)}</td>
                <td>${formatDate(n.created_at)}</td>
                <td><button class="btn sm secondary edit-note-btn" data-id="${n.id}" data-status="${esc(n.contact_status)}" data-outcome="${esc(n.call_outcome)}" data-notes="${esc(n.notes || "")}">Edit</button></td>
              </tr>`
            )
            .join("")
        : `<tr><td colspan="7" class="muted">No call notes recorded yet.</td></tr>`;

      tbody.querySelectorAll(".edit-note-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          const nid = btn.dataset.id;
          const body = openModal(
            `Edit Call Note #${nid}`,
            `
            <form id="editNoteForm" class="form-grid">
              <label>Contact Status<select name="contact_status">${opts(AGENT_STATUSES, btn.dataset.status)}</select></label>
              <label>Call Outcome<select name="call_outcome">${opts(CALL_OUTCOMES, btn.dataset.outcome)}</select></label>
              <label style="grid-column:1/-1;">Notes<textarea name="notes" rows="3">${esc(btn.dataset.notes)}</textarea></label>
              <div class="form-actions"><button type="submit" class="btn primary">Update Note</button></div>
            </form>
            `
          );
          body.querySelector("#editNoteForm").addEventListener("submit", async (e) => {
            e.preventDefault();
            const payload = Object.fromEntries(new FormData(e.target).entries());
            try {
              await apiFetch(`/api/agent/calls/${nid}`, { method: "PUT", body: JSON.stringify(payload) });
              showToast("Call note updated.", "success");
              closeModal();
              await loadCalls();
            } catch (err) {
              showToast(err.message, "error");
            }
          });
        });
      });
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="7" class="error-box">${esc(err.message)}</td></tr>`;
    }
  }

  await loadCalls();
}

// ==================================================
// 4. FOLLOW-UP SCHEDULER
// ==================================================
export async function renderAgentFollowups(container) {
  container.innerHTML = `
    <div class="page-head">
      <div>
        <h2>Follow-up Schedule</h2>
        <p class="muted">Manage upcoming, overdue, and completed follow-ups with date filtering and rescheduling.</p>
      </div>
      <div class="filter-bar wrap">
        <select id="fuStatusFilter">
          <option value="all">All Follow-ups</option>
          <option value="upcoming">Upcoming</option>
          <option value="overdue">Overdue</option>
          <option value="completed">Completed</option>
        </select>
        <input type="date" id="fuDateFrom" title="Follow-up From" />
        <input type="date" id="fuDateTo" title="Follow-up To" />
        <button class="btn secondary" id="fuApplyBtn">Filter</button>
      </div>
    </div>

    <section class="card">
      <div class="table-wrap">
        <table>
          <thead><tr><th>Customer</th><th>Follow-up Date</th><th>State</th><th>Contact Status</th><th>Notes</th><th>Actions</th></tr></thead>
          <tbody id="fuTableBody"><tr><td colspan="6" class="muted">Loading...</td></tr></tbody>
        </table>
      </div>
    </section>
  `;

  async function loadFollowups() {
    const qs = buildQuery({
      status_filter: document.getElementById("fuStatusFilter").value,
      date_from: document.getElementById("fuDateFrom").value,
      date_to: document.getElementById("fuDateTo").value,
    });
    const tbody = document.getElementById("fuTableBody");
    try {
      const data = await apiFetch(`/api/agent/followups${qs}`);
      const list = data.followups || [];
      tbody.innerHTML = list.length
        ? list
            .map(
              (f) => `
              <tr>
                <td><strong>${esc(f.customer_code || f.customer_id)}</strong></td>
                <td>${formatDate(f.follow_up_date)}</td>
                <td>${statusBadge(f.followup_state || "upcoming")}</td>
                <td>${statusBadge(f.contact_status)}</td>
                <td>${esc(f.notes || "—")}</td>
                <td class="actions-cell">
                  ${
                    f.followup_state !== "completed"
                      ? `<button class="btn sm secondary reschedule-fu-btn" data-id="${f.id}" data-status="${esc(f.contact_status)}">Reschedule</button>
                         <button class="btn sm primary complete-fu-btn" data-id="${f.id}">Mark Completed</button>`
                      : '<span class="muted small">Done</span>'
                  }
                </td>
              </tr>`
            )
            .join("")
        : `<tr><td colspan="6" class="muted">No follow-ups match these filters.</td></tr>`;

      tbody.querySelectorAll(".complete-fu-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await apiFetch(`/api/agent/followups/${btn.dataset.id}`, {
              method: "PATCH",
              body: JSON.stringify({ mark_completed: true }),
            });
            showToast("Follow-up marked completed.", "success");
            await loadFollowups();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });

      tbody.querySelectorAll(".reschedule-fu-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          const fid = btn.dataset.id;
          const body = openModal(
            `Update Follow-up #${fid}`,
            `
            <form id="rescheduleFuForm" class="stack-form">
              <label>New Follow-up Date/Time (must be in future)
                <input type="datetime-local" name="follow_up_date" required />
              </label>
              <label>Contact Status
                <select name="contact_status">${opts(AGENT_STATUSES, btn.dataset.status)}</select>
              </label>
              <button type="submit" class="btn primary">Save Schedule</button>
            </form>
            `
          );
          body.querySelector("#rescheduleFuForm").addEventListener("submit", async (e) => {
            e.preventDefault();
            const fd = new FormData(e.target);
            try {
              await apiFetch(`/api/agent/followups/${fid}`, {
                method: "PATCH",
                body: JSON.stringify({
                  follow_up_date: new Date(fd.get("follow_up_date")).toISOString(),
                  contact_status: fd.get("contact_status"),
                }),
              });
              showToast("Follow-up rescheduled.", "success");
              closeModal();
              await loadFollowups();
            } catch (err) {
              showToast(err.message, "error");
            }
          });
        });
      });
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="6" class="error-box">${esc(err.message)}</td></tr>`;
    }
  }

  document.getElementById("fuStatusFilter").addEventListener("change", loadFollowups);
  document.getElementById("fuApplyBtn").addEventListener("click", loadFollowups);
  await loadFollowups();
}
