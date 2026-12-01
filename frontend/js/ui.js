// Shared UI helpers: XSS-safe escaping, toasts, modals, badges, and formatting

export function esc(val) {
  if (val === null || val === undefined) return "";
  return String(val)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function formatNum(n, fallback = "0") {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return fallback;
  return Number(n).toLocaleString();
}

export function formatPct(n, fallback = "—") {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return fallback;
  return `${Number(n).toFixed(2)}%`;
}

export function formatDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return esc(iso);
  return d.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function priorityBadge(priority) {
  if (!priority) return `<span class="badge neutral">Unscored</span>`;
  const p = priority.toLowerCase();
  if (p.includes("high")) return `<span class="badge high">${esc(priority)}</span>`;
  if (p.includes("medium")) return `<span class="badge medium">${esc(priority)}</span>`;
  return `<span class="badge low">${esc(priority)}</span>`;
}

export function statusBadge(status) {
  if (!status) return `<span class="badge neutral">—</span>`;
  const s = status.toLowerCase();
  if (["active", "subscribed", "completed", "healthy", "restored"].includes(s)) {
    return `<span class="badge high">${esc(status)}</span>`;
  }
  if (["in progress", "follow-up required", "interested", "assigned"].includes(s)) {
    return `<span class="badge info">${esc(status)}</span>`;
  }
  if (["archived", "inactive", "not contacted", "contacted"].includes(s)) {
    return `<span class="badge neutral">${esc(status)}</span>`;
  }
  return `<span class="badge danger">${esc(status)}</span>`;
}

export function showToast(message, type = "info") {
  const container = document.getElementById("toastContainer");
  if (!container) return;
  const toast = document.createElement("div");
  toast.className = `toast ${type}`;
  toast.textContent = message;
  container.appendChild(toast);
  setTimeout(() => {
    toast.classList.add("fade-out");
    setTimeout(() => toast.remove(), 300);
  }, 3800);
}

export function openModal(title, bodyHtml, widthClass = "") {
  const backdrop = document.getElementById("modalBackdrop");
  const dialog = document.getElementById("modalDialog");
  const titleEl = document.getElementById("modalTitle");
  const bodyEl = document.getElementById("modalBody");
  if (!backdrop || !dialog || !titleEl || !bodyEl) return;

  dialog.className = `modal-dialog ${widthClass}`.trim();
  titleEl.textContent = title;
  bodyEl.innerHTML = bodyHtml;
  backdrop.classList.remove("hidden");
  return bodyEl;
}

export function closeModal() {
  const backdrop = document.getElementById("modalBackdrop");
  if (backdrop) backdrop.classList.add("hidden");
}

export function buildQuery(params) {
  const qs = new URLSearchParams();
  Object.entries(params || {}).forEach(([k, v]) => {
    if (v !== null && v !== undefined && String(v).trim() !== "") {
      qs.set(k, String(v).trim());
    }
  });
  const str = qs.toString();
  return str ? `?${str}` : "";
}
