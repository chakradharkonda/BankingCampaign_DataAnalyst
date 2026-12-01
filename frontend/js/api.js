// Centralized API client for BankReach AI FastAPI backend

const TOKEN_KEY = "bankreach_jwt_token";
const API_BASE_KEY = "bankreach_api_base";

export function getApiBase() {
  const custom = localStorage.getItem(API_BASE_KEY);
  if (custom) return custom.replace(/\/+$/, "");
  if (window.location.protocol.startsWith("http") && window.location.pathname.startsWith("/ui")) {
    return window.location.origin;
  }
  return "http://127.0.0.1:8000";
}

export function setApiBase(url) {
  if (!url || !url.trim()) {
    localStorage.removeItem(API_BASE_KEY);
  } else {
    localStorage.setItem(API_BASE_KEY, url.trim().replace(/\/+$/, ""));
  }
}

export function getToken() {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token) {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

let onUnauthorizedHandler = null;
export function setUnauthorizedHandler(fn) {
  onUnauthorizedHandler = fn;
}

function extractErrorMessage(data, fallbackStatus) {
  if (!data) return `Request failed (HTTP ${fallbackStatus})`;
  if (typeof data.detail === "string") return data.detail;
  if (Array.isArray(data.detail)) {
    return data.detail
      .map((err) => `${(err.loc || []).slice(-1)[0] || "field"}: ${err.msg}`)
      .join("; ");
  }
  if (typeof data.message === "string") return data.message;
  return `Request failed (HTTP ${fallbackStatus})`;
}

export async function apiFetch(path, options = {}) {
  const token = getToken();
  const isFormData = options.body instanceof FormData;
  const headers = { ...(options.headers || {}) };
  if (!isFormData && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  if (token && !headers.Authorization) {
    headers.Authorization = `Bearer ${token}`;
  }

  const res = await fetch(`${getApiBase()}${path}`, {
    ...options,
    headers,
  });

  if (res.status === 401 && !options.skipAuthRedirect && onUnauthorizedHandler) {
    onUnauthorizedHandler();
  }

  const contentType = res.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(extractErrorMessage(data, res.status));
    }
    return data;
  }

  const text = await res.text().catch(() => "");
  if (!res.ok) {
    throw new Error(text || `Request failed (HTTP ${res.status})`);
  }
  return text;
}

export async function apiDownload(path, fallbackFilename) {
  const token = getToken();
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;

  const res = await fetch(`${getApiBase()}${path}`, { headers });
  if (res.status === 401 && onUnauthorizedHandler) {
    onUnauthorizedHandler();
  }
  if (!res.ok) {
    let errText = `Download failed (HTTP ${res.status})`;
    try {
      const data = await res.json();
      errText = extractErrorMessage(data, res.status);
    } catch {
      const t = await res.text().catch(() => "");
      if (t) errText = t;
    }
    throw new Error(errText);
  }

  const blob = await res.blob();
  const cd = res.headers.get("content-disposition") || "";
  const match = cd.match(/filename=([^;]+)/i);
  const filename = match ? match[1].replace(/["']/g, "").trim() : fallbackFilename;

  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
