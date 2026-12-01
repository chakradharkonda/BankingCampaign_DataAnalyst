// Pure-SVG offline chart renderers (no external CDN dependencies)

import { esc } from "./ui.js";

const PALETTE = ["#2563eb", "#0ea5e9", "#10b981", "#f59e0b", "#ef4444", "#8b5cf6", "#64748b"];

export function renderHorizontalBarChart(container, items, options = {}) {
  if (!container) return;
  if (!items || !items.length) {
    container.innerHTML = `<div class="empty-chart">No data available for chart.</div>`;
    return;
  }

  const valueKey = options.valueKey || "value";
  const labelKey = options.labelKey || "label";
  const suffix = options.suffix || "";
  const subKey = options.subKey || null;
  const maxVal = options.maxVal || Math.max(...items.map((i) => Number(i[valueKey]) || 0), 1);

  container.innerHTML = `
    <div class="bar-chart">
      ${items
        .slice(0, options.limit || 12)
        .map((item, idx) => {
          const val = Number(item[valueKey]) || 0;
          const pct = Math.min(100, Math.max(0, (val / maxVal) * 100));
          const color = item.color || PALETTE[idx % PALETTE.length];
          const sub = subKey && item[subKey] !== undefined ? `<span class="bar-sub">${esc(item[subKey])}</span>` : "";
          return `
            <div class="bar-row">
              <div class="bar-label" title="${esc(item[labelKey])}">${esc(item[labelKey])}</div>
              <div class="bar-track">
                <div class="bar-fill" style="width:${pct.toFixed(1)}%;background:${color};"></div>
              </div>
              <div class="bar-val">${esc(val)}${esc(suffix)} ${sub}</div>
            </div>
          `;
        })
        .join("")}
    </div>
  `;
}

export function renderDonutChart(container, slices, centerLabel = "") {
  if (!container) return;
  const total = (slices || []).reduce((acc, s) => acc + (Number(s.value) || 0), 0);
  if (!total) {
    container.innerHTML = `<div class="empty-chart">No records to visualize.</div>`;
    return;
  }

  const size = 156;
  const cx = size / 2;
  const cy = size / 2;
  const r = 54;
  const circumference = 2 * Math.PI * r;
  let offset = 0;

  const circles = slices
    .map((s, idx) => {
      const val = Number(s.value) || 0;
      const frac = val / total;
      const dash = frac * circumference;
      const color = s.color || PALETTE[idx % PALETTE.length];
      const seg = `<circle cx="${cx}" cy="${cy}" r="${r}" fill="transparent"
        stroke="${color}" stroke-width="22"
        stroke-dasharray="${dash.toFixed(2)} ${(circumference - dash).toFixed(2)}"
        stroke-dashoffset="${(-offset).toFixed(2)}"
        transform="rotate(-90 ${cx} ${cy})" />`;
      offset += dash;
      return seg;
    })
    .join("");

  const legend = slices
    .map((s, idx) => {
      const val = Number(s.value) || 0;
      const pct = ((val / total) * 100).toFixed(1);
      const color = s.color || PALETTE[idx % PALETTE.length];
      return `
        <div class="legend-item">
          <span class="legend-dot" style="background:${color};"></span>
          <span class="legend-name">${esc(s.label)}</span>
          <strong class="legend-val">${val.toLocaleString()} (${pct}%)</strong>
        </div>
      `;
    })
    .join("");

  container.innerHTML = `
    <div class="donut-wrap">
      <svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" aria-label="Distribution chart">
        <circle cx="${cx}" cy="${cy}" r="${r}" fill="transparent" stroke="#e2e8f0" stroke-width="22" />
        ${circles}
        <text x="${cx}" y="${cy - 4}" text-anchor="middle" class="donut-total">${total.toLocaleString()}</text>
        <text x="${cx}" y="${cy + 14}" text-anchor="middle" class="donut-sub">${esc(centerLabel || "Total")}</text>
      </svg>
      <div class="donut-legend">${legend}</div>
    </div>
  `;
}

export function renderTrendLineChart(container, points) {
  if (!container) return;
  if (!points || !points.length) {
    container.innerHTML = `<div class="empty-chart">No time-series prediction data yet.</div>`;
    return;
  }

  const w = 520;
  const h = 190;
  const padL = 38;
  const padR = 16;
  const padT = 18;
  const padB = 30;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  const maxY = Math.max(...points.map((p) => Number(p.total_predictions) || 0), 1);

  const coords = points.map((p, idx) => {
    const x = points.length === 1 ? padL + plotW / 2 : padL + (idx / (points.length - 1)) * plotW;
    const y = padT + plotH - ((Number(p.total_predictions) || 0) / maxY) * plotH;
    const ySub = padT + plotH - ((Number(p.predicted_subscribers) || 0) / maxY) * plotH;
    return { x, y, ySub, ...p };
  });

  const lineTotal = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ");
  const lineSub = coords.map((c) => `${c.x.toFixed(1)},${c.ySub.toFixed(1)}`).join(" ");

  container.innerHTML = `
    <svg viewBox="0 0 ${w} ${h}" class="trend-svg" preserveAspectRatio="xMidYMid meet">
      <line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + plotH}" stroke="#cbd5e1" />
      <line x1="${padL}" y1="${padT + plotH}" x2="${w - padR}" y2="${padT + plotH}" stroke="#cbd5e1" />
      <text x="${padL - 6}" y="${padT + 8}" text-anchor="end" class="svg-axis">${maxY}</text>
      <text x="${padL - 6}" y="${padT + plotH}" text-anchor="end" class="svg-axis">0</text>
      ${
        coords.length > 1
          ? `<polyline fill="none" stroke="#2563eb" stroke-width="2.5" points="${lineTotal}" />
             <polyline fill="none" stroke="#10b981" stroke-width="2.5" points="${lineSub}" />`
          : ""
      }
      ${coords
        .map(
          (c) => `
          <circle cx="${c.x}" cy="${c.y}" r="4.5" fill="#2563eb">
            <title>${esc(c.date)}: ${c.total_predictions} predictions</title>
          </circle>
          <circle cx="${c.x}" cy="${c.ySub}" r="4" fill="#10b981">
            <title>${esc(c.date)}: ${c.predicted_subscribers} likely subscribers</title>
          </circle>
          <text x="${c.x}" y="${h - 8}" text-anchor="middle" class="svg-axis">${esc(c.date.slice(5))}</text>
        `
        )
        .join("")}
    </svg>
    <div class="trend-legend">
      <span><i style="background:#2563eb;"></i> Total Predictions</span>
      <span><i style="background:#10b981;"></i> Predicted Subscribers</span>
    </div>
  `;
}
