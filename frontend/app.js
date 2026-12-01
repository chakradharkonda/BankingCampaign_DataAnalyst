const API_BASE = "http://127.0.0.1:8000";

function priorityBadgeClass(category) {
  if (category === "High Priority") return "high";
  if (category === "Medium Priority") return "medium";
  return "low";
}

async function fetchJson(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail || data);
    throw new Error(detail || `HTTP ${res.status}`);
  }
  return data;
}

async function loadHealth() {
  const el = document.getElementById("healthStatus");
  try {
    const data = await fetchJson("/health");
    if (data.status === "healthy" && data.model_loaded) {
      el.textContent = `API Healthy • ${data.model_name}`;
      el.className = "health-pill ok";
    } else {
      el.textContent = "API Degraded";
      el.className = "health-pill err";
    }
  } catch (err) {
    el.textContent = "API Offline";
    el.className = "health-pill err";
  }
}

async function loadOverview() {
  try {
    const [overview, predStats] = await Promise.all([
      fetchJson("/analytics/overview"),
      fetchJson("/analytics/predictions?sample_size=1000"),
    ]);
    document.getElementById("kpiTotal").textContent = overview.total_records.toLocaleString();
    document.getElementById("kpiRate").textContent = `${overview.overall_subscription_rate_percent}%`;
    document.getElementById("kpiPredRate").textContent = `${predStats.predicted_subscription_rate_percent}%`;
    document.getElementById("kpiHighPriority").textContent =
      predStats.priority_distribution["High Priority"].toLocaleString();
  } catch (err) {
    console.error("Failed to load analytics overview:", err);
  }
}

async function loadContactPriority() {
  const tbody = document.getElementById("priorityTableBody");
  const filter = document.getElementById("priorityFilter").value;
  tbody.innerHTML = `<tr><td colspan="6" class="muted">Loading prioritized customers...</td></tr>`;

  try {
    const query = new URLSearchParams({ limit: "30", sample_size: "1000" });
    if (filter) query.set("priority", filter);

    const data = await fetchJson(`/analytics/contact-priority?${query.toString()}`);
    if (!data.prioritized_customers.length) {
      tbody.innerHTML = `<tr><td colspan="6" class="muted">No customers match this filter.</td></tr>`;
      return;
    }

    tbody.innerHTML = data.prioritized_customers
      .map(
        (c) => `
        <tr>
          <td>#${c.priority_rank}</td>
          <td><strong>${c.customer_id}</strong></td>
          <td>${c.age} • ${c.job}</td>
          <td>${c.contact} (${c.poutcome})</td>
          <td><strong>${c.subscription_percentage}%</strong></td>
          <td><span class="badge ${priorityBadgeClass(c.priority_category)}">${c.priority_category}</span></td>
        </tr>`
      )
      .join("");
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="6" class="error-box">Failed to load priority list: ${err.message}</td></tr>`;
  }
}

document.getElementById("predictForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = document.getElementById("predictBtn");
  const resultBox = document.getElementById("predictResult");
  const errorBox = document.getElementById("predictError");

  resultBox.classList.add("hidden");
  errorBox.classList.add("hidden");
  btn.disabled = true;
  btn.textContent = "Scoring...";

  const formData = new FormData(e.target);
  const payload = Object.fromEntries(formData.entries());
  if (!payload.customer_id.trim()) delete payload.customer_id;

  // Convert numeric fields
  for (const key of ["age", "campaign", "pdays", "previous"]) {
    payload[key] = parseInt(payload[key], 10);
  }
  for (const key of ["emp_var_rate", "cons_price_idx", "cons_conf_idx", "euribor3m", "nr_employed"]) {
    payload[key] = parseFloat(payload[key]);
  }

  try {
    const data = await fetchJson("/predict", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    const badgeClass = priorityBadgeClass(data.priority_category);
    resultBox.innerHTML = `
      <div><strong>Result:</strong> ${data.result}</div>
      <div><strong>Subscription Probability:</strong> ${data.subscription_percentage}% (${data.subscription_probability})</div>
      <div><strong>Priority:</strong> <span class="badge ${badgeClass}">${data.priority_category}</span></div>
      <div class="muted" style="margin-top:6px;">Model: ${data.model_name} • Threshold: ${data.threshold_used}</div>
    `;
    resultBox.classList.remove("hidden");
  } catch (err) {
    errorBox.textContent = `Prediction Error: ${err.message}`;
    errorBox.classList.remove("hidden");
  } finally {
    btn.disabled = false;
    btn.textContent = "Predict Subscription";
  }
});

document.getElementById("priorityFilter").addEventListener("change", loadContactPriority);

window.addEventListener("DOMContentLoaded", () => {
  loadHealth();
  loadOverview();
  loadContactPriority();
});
