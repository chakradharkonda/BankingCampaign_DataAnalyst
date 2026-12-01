// Main Application Controller: Direct Entry into Data Analyst Workspace + Stakeholder Switcher

import { apiFetch, getToken, setToken, setUnauthorizedHandler } from "./api.js";
import { showToast } from "./ui.js";
import {
  renderAnalystCustomers,
  renderAnalystDatasets,
  renderAnalystOverview,
  renderAnalystPredictions,
  renderAnalystPrioritization,
  renderReportsView,
} from "./views/analyst.js";
import {
  renderAdminBackupsAndSettings,
  renderAdminDashboard,
  renderAdminDatasets,
  renderAdminLogs,
  renderAdminModels,
  renderAdminRoles,
  renderAdminUsers,
  renderAdminMonitoring,
} from "./views/admin.js";
import {
  renderAgentCalls,
  renderAgentCustomers,
  renderAgentDashboard,
  renderAgentFollowups,
} from "./views/agent.js";

const NAV_ITEMS = [
  // Stakeholder 1: Data Analyst (Default Landing)
  {
    id: "analyst-overview",
    stakeholder: "Data Analyst",
    label: "Analyst Dashboard",
    desc: "Campaign overview, prediction summary, and priority breakdown",
    perm: "analytics.read",
    render: renderAnalystOverview,
  },
  {
    id: "analyst-datasets",
    stakeholder: "Data Analyst",
    label: "Dataset Management",
    desc: "Upload, validate, preview, version, and import datasets into MySQL",
    perm: "datasets.read",
    render: renderAnalystDatasets,
  },
  {
    id: "analyst-customers",
    stakeholder: "Data Analyst",
    label: "Customers & Analytics",
    desc: "Explore customers, segment distributions, and campaign charts",
    perm: "customers.read",
    render: renderAnalystCustomers,
  },
  {
    id: "analyst-predictions",
    stakeholder: "Data Analyst",
    label: "Batch ML Prediction",
    desc: "Select a dataset, preview eligible records, and run Tuned Random Forest predictions",
    perm: "predictions.read",
    render: renderAnalystPredictions,
  },
  {
    id: "analyst-prioritization",
    stakeholder: "Data Analyst",
    label: "Contact Prioritization",
    desc: "High/Medium/Low priority rankings and Call Agent assignments",
    perm: "prioritization.read",
    render: renderAnalystPrioritization,
  },
  {
    id: "analyst-reports",
    stakeholder: "Data Analyst",
    label: "Reports & Exports",
    desc: "Generate campaign reports, view export history, and download CSV/PDF",
    perm: "reports.export",
    render: renderReportsView,
  },

  // Stakeholder 2: System Administrator
  {
    id: "admin-dashboard",
    stakeholder: "System Administrator",
    label: "Admin Dashboard",
    desc: "Registered users, datasets, ML models, database status, and recent activity",
    perm: "monitoring.read",
    render: renderAdminDashboard,
  },
  {
    id: "admin-users",
    stakeholder: "System Administrator",
    label: "User Management",
    desc: "Manage accounts, roles, status, and password resets",
    perm: "users.read",
    render: renderAdminUsers,
  },
  {
    id: "admin-roles",
    stakeholder: "System Administrator",
    label: "Roles & Permissions",
    desc: "Configure role-permission mappings across the 29 permissions",
    perm: "roles.manage",
    render: renderAdminRoles,
  },
  {
    id: "admin-datasets",
    stakeholder: "System Administrator",
    label: "Dataset Administration",
    desc: "Monitor dataset versions, import counts, and safe deletion checks",
    perm: "datasets.read",
    render: renderAdminDatasets,
  },
  {
    id: "admin-models",
    stakeholder: "System Administrator",
    label: "ML Model Management",
    desc: "Inspect model versions, evaluation metrics, and active model status",
    perm: "models.manage",
    render: renderAdminModels,
  },
  {
    id: "admin-assignments",
    stakeholder: "System Administrator",
    label: "Customer Assignments",
    desc: "Assign or reassign prioritized customers to Call Agents",
    perm: "assignments.manage",
    render: renderAnalystPrioritization,
  },
  {
    id: "admin-monitoring",
    stakeholder: "System Administrator",
    label: "System Monitoring",
    desc: "API health, MySQL connectivity, and psutil resource usage",
    perm: "monitoring.read",
    render: renderAdminMonitoring,
  },
  {
    id: "admin-logs",
    stakeholder: "System Administrator",
    label: "Activity Logs",
    desc: "Search and filter immutable audit logs",
    perm: "logs.read",
    render: renderAdminLogs,
  },
  {
    id: "admin-backups",
    stakeholder: "System Administrator",
    label: "Backups & Settings",
    desc: "Create/restore verified backups and manage system thresholds",
    perm: "backups.manage",
    render: renderAdminBackupsAndSettings,
  },
  {
    id: "admin-reports",
    stakeholder: "System Administrator",
    label: "System & Campaign Reports",
    desc: "Authorized system and campaign reports with CSV/PDF export",
    perm: "reports.export",
    render: renderReportsView,
  },

  // Stakeholder 3: Call Agent
  {
    id: "agent-dashboard",
    stakeholder: "Call Agent",
    label: "Agent Dashboard",
    desc: "Assigned customers, follow-up alerts, and recent outreach activity",
    perm: "customers.read_assigned",
    render: renderAgentDashboard,
  },
  {
    id: "agent-customers",
    stakeholder: "Call Agent",
    label: "Assigned Customers",
    desc: "View assigned customers, prediction probabilities, and record call outcomes",
    perm: "customers.read_assigned",
    render: renderAgentCustomers,
  },
  {
    id: "agent-calls",
    stakeholder: "Call Agent",
    label: "Call History & Notes",
    desc: "Review and edit your call interaction notes",
    perm: "calls.read_followups",
    render: renderAgentCalls,
  },
  {
    id: "agent-followups",
    stakeholder: "Call Agent",
    label: "Follow-up Schedule",
    desc: "Filter follow-ups by status or date and mark them completed",
    perm: "calls.read_followups",
    render: renderAgentFollowups,
  },
  {
    id: "agent-reports",
    stakeholder: "Call Agent",
    label: "My Agent Reports",
    desc: "Agent-scoped prioritization, predictions, and performance exports",
    perm: "customers.read_assigned",
    render: renderReportsView,
  },
];

let currentUser = null;
let activeViewId = null;

function allowedNavForStakeholder(user) {
  const perms = new Set(user.permissions || []);
  return NAV_ITEMS.filter(
    (item) => item.stakeholder === user.role && (!item.perm || perms.has(item.perm))
  );
}

function renderSidebar(items) {
  const nav = document.getElementById("sidebarNav");
  nav.innerHTML = `
    <div class="nav-section">${currentUser ? currentUser.role : "Workspace"}</div>
    ${items
      .map(
        (item) =>
          `<button type="button" class="nav-item ${item.id === activeViewId ? "active" : ""}" data-view="${item.id}">${item.label}</button>`
      )
      .join("")}
  `;

  nav.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = items.find((i) => i.id === btn.dataset.view);
      if (target) navigateTo(target, items);
      document.getElementById("sidebar").classList.remove("open");
    });
  });
}

async function navigateTo(item, items) {
  activeViewId = item.id;
  renderSidebar(items);
  document.getElementById("topbarTitle").textContent = item.label;
  document.getElementById("topbarDesc").textContent = item.desc || "";
  const container = document.getElementById("viewContainer");
  container.innerHTML = `<div class="card muted">Loading ${item.label}...</div>`;
  await item.render(container, currentUser);
}

function enterWorkspace(user) {
  currentUser = user;
  document.getElementById("sidebarRoleLabel").textContent = user.role;
  document.getElementById("sidebarUserName").textContent = user.full_name;
  document.getElementById("sidebarUserEmail").textContent = user.email;
  document.getElementById("stakeholderSwitcher").value = user.role;

  const items = allowedNavForStakeholder(user);
  if (!items.length) {
    document.getElementById("sidebarNav").innerHTML = "";
    document.getElementById("viewContainer").innerHTML =
      `<div class="error-box">No permitted modules are enabled for ${user.role}.</div>`;
    return;
  }
  navigateTo(items[0], items);
}

async function startDemoSession(roleName) {
  const data = await apiFetch("/api/auth/demo-session", {
    method: "POST",
    body: JSON.stringify({ role_name: roleName }),
    skipAuthRedirect: true,
  });
  setToken(data.access_token);
  enterWorkspace(data.user);
}

async function checkHealth() {
  const pill = document.getElementById("appHealthPill");
  try {
    const data = await apiFetch("/health", { skipAuthRedirect: true });
    const ok = data.status === "healthy" && data.model_loaded;
    pill.textContent = ok ? `API Healthy • ${data.model_name}` : "API Degraded";
    pill.className = `health-pill ${ok ? "ok" : "err"}`;
  } catch {
    pill.textContent = "API Offline";
    pill.className = "health-pill err";
  }
}

function setupModalEvents() {
  const backdrop = document.getElementById("modalBackdrop");
  document.getElementById("modalCloseBtn").addEventListener("click", () => backdrop.classList.add("hidden"));
  backdrop.addEventListener("click", (e) => {
    if (e.target === backdrop) backdrop.classList.add("hidden");
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") backdrop.classList.add("hidden");
  });
}

async function bootstrap() {
  setupModalEvents();
  checkHealth();

  document.getElementById("menuToggleBtn").addEventListener("click", () => {
    document.getElementById("sidebar").classList.toggle("open");
  });

  const switcher = document.getElementById("stakeholderSwitcher");
  switcher.addEventListener("change", async () => {
    const role = switcher.value;
    try {
      await startDemoSession(role);
      showToast(`Switched to ${role} workspace.`, "info");
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  setUnauthorizedHandler(async () => {
    try {
      const mode = await apiFetch("/api/auth/mode", { skipAuthRedirect: true });
      if (mode.demo_mode) {
        await startDemoSession(currentUser ? currentUser.role : "Data Analyst");
        return;
      }
    } catch {
      // Ignore
    }
    setToken(null);
    document.getElementById("viewContainer").innerHTML =
      `<div class="error-box">Session expired and demo mode is disabled. Authenticate via <code>/api/auth/login</code> in production.</div>`;
  });

  try {
    const mode = await apiFetch("/api/auth/mode", { skipAuthRedirect: true });
    if (mode.demo_mode) {
      document.getElementById("demoModeBadge").classList.remove("hidden");
      if (getToken()) {
        try {
          const me = await apiFetch("/api/auth/me", { skipAuthRedirect: true });
          enterWorkspace(me);
          return;
        } catch {
          setToken(null);
        }
      }
      await startDemoSession(mode.default_role || "Data Analyst");
      return;
    }

    // Production mode (DEMO_MODE=false): require an existing valid JWT token
    if (getToken()) {
      const me = await apiFetch("/api/auth/me", { skipAuthRedirect: true });
      switcher.disabled = true;
      enterWorkspace(me);
      return;
    }

    switcher.disabled = true;
    document.getElementById("viewContainer").innerHTML = `
      <div class="card">
        <h3>Authentication Required (Production Mode)</h3>
        <p class="muted"><code>DEMO_MODE</code> is disabled. To open directly without login pages for local academic evaluation, set <code>DEMO_MODE=true</code> in <code>.env</code> and restart the backend.</p>
      </div>
    `;
  } catch (err) {
    document.getElementById("viewContainer").innerHTML = `
      <div class="error-box">Unable to connect to BankReach AI backend: ${err.message}</div>
    `;
  }
}

window.addEventListener("DOMContentLoaded", bootstrap);
