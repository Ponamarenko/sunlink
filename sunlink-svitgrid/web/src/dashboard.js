import { formatNumber, formatTimestamp, fieldStatus } from "./format.js";
import { field, numeric, deriveStatus, buildDiagram, flowState } from "./telemetry.js";
import {
  buildSparkline, HISTORY_PARAMETERS, historySummary,
  historyStatus, historyAxisLabels,
} from "./history.js";
import {
  PARAMETER_GROUPS, GROUP_LABELS, catalogRows, filterRows,
} from "./parameters.js";
import {
  CONTROL_CAPABILITIES, CONTROL_CONFIDENCE_LEVELS, confidenceCounts,
} from "./control.js";

const PANELS = {
  solar: {
    title: "Solar", subtitle: "PV strings та генерація", category: "pv", icon: "☀",
    fields: [
      ["pv1_voltage", "PV1 напруга", "V"], ["pv1_current", "PV1 струм", "A"],
      ["pv1_power", "PV1 потужність", "W"], ["pv2_voltage", "PV2 напруга", "V"],
      ["pv2_current", "PV2 струм", "A"], ["pv2_power", "PV2 потужність", "W"],
      ["pv3_voltage", "PV3 напруга", "V"], ["pv3_current", "PV3 струм", "A"],
      ["pv3_power", "PV3 потужність", "W"], ["total_power", "Сумарна PV", "W"],
      ["daily_energy", "Генерація за добу", "kWh"], ["total_energy", "Генерація всього", "kWh"],
    ],
  },
  battery: {
    title: "Battery", subtitle: "Акумулятор та щоденний баланс", category: "battery", icon: "▣",
    fields: [
      ["soc", "SOC", "%"], ["voltage", "Напруга", "V"], ["current", "Струм", "A"],
      ["power", "Потужність", "W"], ["temperature", "Температура", "°C"],
      ["daily_charge_energy", "Заряд за добу", "kWh"],
      ["daily_discharge_energy", "Розряд за добу", "kWh"],
      ["total_charge_energy", "Заряд всього", "kWh"],
      ["total_discharge_energy", "Розряд всього", "kWh"],
    ],
  },
  grid: {
    title: "Grid", subtitle: "Мережа та обмін енергією", category: "grid", icon: "⌁",
    fields: [
      ["voltage_l1", "Напруга L1", "V"], ["frequency", "Частота", "Hz"],
      ["power", "Потужність мережі", "W"], ["current_l1", "Струм L1", "A"],
      ["import_energy", "Імпорт за добу", "kWh"], ["export_energy", "Експорт за добу", "kWh"],
    ],
  },
  load: {
    title: "Load", subtitle: "Споживання будинку", category: "load", icon: "⌂",
    fields: [["power", "Потужність навантаження", "W"], ["voltage", "Напруга", "V"], ["frequency", "Частота", "Hz"]],
  },
  inverter: {
    title: "Inverter", subtitle: "Стан інвертора", category: "inverter", icon: "◈",
    fields: [
      ["dc_temperature", "Температура DC", "°C"], ["ac_temperature", "Температура AC", "°C"],
      ["active_power", "Активна потужність", "W"], ["operating_state", "Стан", ""],
    ],
  },
};

const TABS = [
  ["overview", "Огляд"], ["flow", "Energy Flow"], ["solar", "Solar"], ["battery", "Battery"],
  ["grid", "Grid"], ["load", "Load"], ["analytics", "Analytics"],
  ["diagnostics", "Diagnostics"], ["parameters", "All Parameters"],
  ["control", "Control"],
];

export function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
}
const esc = escapeHtml;

export function nextTabIndex(key, current, count) {
  if (key === "ArrowRight") return (current + 1) % count;
  if (key === "ArrowLeft") return (current - 1 + count) % count;
  if (key === "Home") return 0;
  if (key === "End") return count - 1;
  return current;
}

function badge(status) {
  return `<span class="badge badge-${esc(status.tone)}" data-live="status-badge">${esc(status.label)}</span>`;
}

function show(value, digits = 1) {
  return value === null || value === undefined || !Number.isFinite(Number(value)) ? "—" : formatNumber(value, digits);
}

/* Reusable components -------------------------------------------------- */

function metricCard(label, item, unit, digits = 1, accent = "", liveKey = null) {
  const status = fieldStatus(item);
  const live = liveKey ? ` data-live="${esc(liveKey)}" data-unit="${esc(unit)}" data-digits="${digits}"` : "";
  return `<article class="metric-card${accent ? " accent-" + esc(accent) : ""}">
    <div class="metric-label">${esc(label)}</div>
    <div class="metric-value"${live}>${show(numeric(item), digits)}<small>${esc(unit)}</small></div>
    <div class="metric-foot"><span class="badge badge-${esc(status.tone)}">${esc(status.label)}</span></div>
  </article>`;
}

function quickMetric(label, value, unit, tone = "muted", liveKey = null) {
  const live = liveKey ? ` data-live="${esc(liveKey)}" data-unit="${esc(unit)}" data-digits="0"` : "";
  return `<div class="quick"><span class="quick-label">${esc(label)}</span>
    <span class="quick-value"${live}>${show(value, 0)}<small>${esc(unit)}</small></span>
    <span class="quick-tone tone-${esc(tone)}"></span></div>`;
}

function valueCell(item, unit, path = "") {
  const status = fieldStatus(item, false, path);
  return `<td>${formatNumber(numeric(item), unit === "%" || unit === "W" ? 0 : 1)} ${esc(unit)}</td><td>${badge(status)}</td>`;
}

function panel(full, key) {
  const spec = PANELS[key];
  const rows = spec.fields.map(([name, label, unit]) => {
    const item = field(full, `${spec.category}.${name}`);
    return `<tr><td>${esc(label)}</td>${valueCell(item, unit, `${spec.category}.${name}`)}</tr>`;
  }).join("");
  return `<section class="panel"><div class="panel-head"><div><h2>${esc(spec.icon)} ${esc(spec.title)}</h2>
    <p class="muted">${esc(spec.subtitle)}</p></div></div>
    <div class="table-scroll"><table><thead><tr><th>Параметр</th><th>Значення</th><th>Якість</th></tr></thead><tbody>${rows}</tbody></table></div></section>`;
}

function flowDiagram(full, globalStale = false) {
  const d = buildDiagram(full);
  const flows = {
    pv: flowState(full, "pv", globalStale), grid: flowState(full, "grid", globalStale),
    load: flowState(full, "load", globalStale), battery: flowState(full, "battery", globalStale),
  };
  const box = (label, value, unit, x, y, tone) => `<g transform="translate(${x} ${y})">
    <rect class="node-box node-${esc(tone)}" width="176" height="78" rx="16"></rect>
    <text class="node-label" x="14" y="26">${esc(label)}</text>
    <text class="node-value" x="14" y="58" data-live="diagram-${esc(tone)}">${show(value, 0)} ${esc(unit)}</text>
  </g>`;
  const edge = (path, state, x, y) => `<path class="flow-line ${state.active ? "flow-active" : "flow-neutral"}"
      ${state.active ? 'marker-end="url(#flow-arrow)"' : ""} d="${path}"></path>
    <text class="flow-caption" x="${x}" y="${y}">${esc(state.label)}</text>`;
  return `<svg class="flow" viewBox="0 0 900 280" role="img" aria-label="Схема потоків енергії">
    <title>Схема потоків енергії</title>
    <desc>${esc(flows.pv.label)}. Інші напрямки не підтверджені контрактами.</desc>
    <defs><marker id="flow-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path class="arrow-head" d="M 0 0 L 10 5 L 0 10 z"></path></marker></defs>
    ${edge("M196 130 L300 130", flows.pv, 208, 118)}
    ${edge("M476 130 L590 70", flows.battery, 486, 96)}
    ${edge("M476 130 L590 190", flows.load, 486, 178)}
    ${edge("M476 130 L720 130", flows.grid, 600, 118)}
    ${box("PV", d.pv, "W", 20, 92, "solar")}
    ${box("Інвертор", flows.pv.active ? d.pv : null, "W", 300, 92, "inverter")}
    ${box("Батарея", d.batterySoc, "%", 590, 30, "battery")}
    ${box("Дім", d.load, "W", 590, 152, "load")}
    ${box("Мережа", d.gridImportEnergy, "kWh", 720, 92, "grid")}
  </svg>`;
}

function chart(history, historyError = null, period = "24h") {
  const status = historyStatus(history, historyError);
  const axes = historyAxisLabels(history);
  const meta = `<div class="chart-meta muted">
    <span>${esc(status.label)}</span><span>${esc(axes.start)} — ${esc(axes.end)}</span></div>`;
  if (status.tone === "bad" || !history || !Number(history.available_points ?? 0)) {
    return `<div class="empty">${esc(status.label)}</div>${meta}`;
  }
  const svg = buildSparkline(history.points);
  if (!svg.available) return `<div class="empty">${esc(historySummary(history))}</div>${meta}`;
  const paths = svg.paths.map((p) => `<path class="chart-line" d="${esc(p)}"></path>`).join("");
  const dots = svg.dots.map((p) => `<circle class="chart-dot" cx="${p.cx.toFixed(1)}" cy="${p.cy.toFixed(1)}" r="2.5"><title>${esc(formatTimestamp(p.timestamp))}: ${formatNumber(p.value, 1)}</title></circle>`).join("");
  const labels = { min: svg.min, max: svg.max };
  return `<div class="chart-wrap"><svg class="chart" viewBox="0 0 640 180" role="img" aria-label="Графік ${esc(history.parameter || "")} за ${esc(period)}">
    <title>Історія ${esc(history.parameter || "")} за ${esc(period)}</title>
    <g class="chart-grid"><line x1="12" y1="40" x2="628" y2="40"/><line x1="12" y1="90" x2="628" y2="90"/><line x1="12" y1="140" x2="628" y2="140"/></g>
    ${paths}${dots}</svg>
    <div class="chart-axis"><span>${esc(axes.start)}</span><span>${esc(show(labels.max, 1))} … ${esc(show(labels.min, 1))}</span><span>${esc(axes.end)}</span></div>
  </div>${meta}<div class="muted">${esc(historySummary(history))}</div>`;
}

function qualityCard(quality, status) {
  if (!quality) return "";
  const rows = [
    ["Останній успіх", formatTimestamp(quality.last_success)],
    ["Останній цикл", quality.last_cycle_ms === null || quality.last_cycle_ms === undefined ? "—" : `${formatNumber(quality.last_cycle_ms, 0)} мс`],
    ["Цикли / помилки", `${formatNumber(quality.cycles ?? 0, 0)} / ${formatNumber(quality.failed_cycles ?? 0, 0)}`],
    ["Пропущені цикли", formatNumber(quality.missed_cycles ?? 0, 0)],
    ["Стан опитування", quality.polling_state || "—"],
  ];
  return `<section class="panel"><div class="panel-head"><h2>◈ Якість даних</h2><div>${badge(status)}</div></div>
    <table><tbody>${rows.map(([label, value]) => `<tr><td>${esc(label)}</td><td>${esc(value)}</td></tr>`).join("")}</tbody></table>
    ${quality.last_error ? `<div class="alert warn">${esc(quality.last_error)}</div>` : ""}</section>`;
}

function historyPanel(full, state) {
  const { period, historyParameter, history, historyError } = state;
  const periods = ["24h", "7d", "30d"].map((p) => `<button class="period ${p === period ? "active" : ""}" data-period="${p}" aria-pressed="${p === period}">${p}</button>`).join("");
  const series = HISTORY_PARAMETERS.map((p) => `<button class="series ${p.id === historyParameter ? "active" : ""}" data-series="${p.id}" aria-pressed="${p.id === historyParameter}">${esc(p.label)}</button>`).join("");
  return `<section class="panel history-panel"><div class="panel-head"><div><h2>▤ Історія телеметрії</h2>
    <p class="muted">Реальні архівні вимірювання — без інтерполяції пропусків</p></div>
    <div class="periods">${periods}</div></div>
    <div class="series-picker" role="group" aria-label="Параметр історії">${series}</div>
    ${chart(history, historyError, period)}
    <button class="ghost" data-action="export-csv" ${history ? "" : "disabled"}>Експорт CSV</button></section>`;
}

function overview(full, quality, status, state) {
  const d = buildDiagram(full);
  return `<section class="hero">
    <div class="hero-main">
      <div class="eyebrow">Поточна генерація</div>
      <div class="hero-value"><span data-live="hero-pv" data-digits="0">${show(d.pv, 0)}</span><small>W</small></div>
      <div class="hero-sub">${esc(quality?.source || full?.source || "—")} · Seq ${esc(status.sequence ?? "—")}</div>
      <div class="flow-badges">
        <span class="flow-chip chip-solar">PV → інвертор <b>${flowState(full, "pv", status.stale).active ? "активний" : "не підтверджено"}</b></span>
        <span class="flow-chip">Grid / Load / Battery: <b>напрямок не підтверджено</b></span>
      </div>
    </div>
    <div class="hero-side">
      <div class="soc-ring" role="img" aria-label="SOC батареї" data-soc-ring style="--soc:${Math.max(0, Math.min(100, Number(buildDiagram(full).batterySoc) || 0)) * 3.6}deg"><div class="soc-inner">
        <span class="soc-value" data-live="hero-soc" data-digits="0">${show(d.batterySoc, 0)}</span><small>%</small>
        <span class="soc-label">SOC батареї</span></div></div>
      <div class="hero-last">Оновлено <span data-live="hero-time">${esc(formatTimestamp(full?.timestamp))}</span></div>
    </div>
  </section>
  <section class="flow-section"><div class="section-head"><h2>⚡ Energy Flow</h2><span class="muted">PV → інвертор підтверджено; інші напрямки не підтверджені контрактами</span></div>
    <div class="grid-flow">${flowDiagram(full, status.stale)}</div></section>
  <section class="cards">
    ${metricCard("Solar · PV потужність", field(full, "pv.total_power"), "W", 0, "solar", "pv.total_power")}
    ${metricCard("Battery · SOC", field(full, "battery.soc"), "%", 0, "battery", "battery.soc")}
    ${metricCard("Grid · потужність", field(full, "grid.power"), "W", 0, "grid", "grid.power")}
    ${metricCard("Load · споживання", field(full, "load.power"), "W", 0, "load", "load.power")}
    ${metricCard("Daily Energy · генерація", field(full, "pv.daily_energy"), "kWh", 1, "solar", "pv.daily_energy")}
  </section>
  <section class="quick-grid">
    ${quickMetric("PV1", d.pv !== null ? numeric(field(full, "pv.pv1_power")) : null, "W", "solar", "pv.pv1_power")}
    ${quickMetric("PV2", numeric(field(full, "pv.pv2_power")), "W", "solar", "pv.pv2_power")}
    ${quickMetric("PV3", numeric(field(full, "pv.pv3_power")), "W", "solar", "pv.pv3_power")}
    ${quickMetric("Імпорт за добу", d.gridImportEnergy, "kWh", "grid", "grid.import_energy")}
    ${quickMetric("Експорт за добу", d.gridExportEnergy, "kWh", "grid", "grid.export_energy")}
    ${quickMetric("Заряд батареї", d.chargeEnergy, "kWh", "battery", "battery.daily_charge_energy")}
  </section>
  ${historyPanel(full, state)}${qualityCard(quality, status)}`;
}

function analytics(full, quality) {
  const rows = [];
  for (const [cat, label, unit] of [
    ["energy", "Енергія", "kWh"], ["pv", "PV", "W"], ["battery", "Батарея", "W"],
    ["grid", "Мережа", "W"], ["load", "Навантаження", "W"],
  ]) {
    const group = full?.categories?.[cat];
    if (!group || typeof group !== "object") continue;
    for (const [name, item] of Object.entries(group)) {
      if (!item || typeof item !== "object" || !("normalized_value" in item)) continue;
      rows.push([`${label} · ${name}`, numeric(item), item.unit || unit, fieldStatus(item, false, `${cat}.${name}`)]);
    }
  }
  const body = rows.map(([label, value, unit, status]) => `<tr><td>${esc(label)}</td>
    <td>${show(value, 1)} ${esc(unit)}</td><td>${badge(status)}</td></tr>`).join("");
  return `<section class="panel"><div class="panel-head"><div><h2>◫ Analytics</h2>
    <p class="muted">Усі доступні енергетичні показники з поточного snapshot</p></div></div>
    <div class="table-scroll"><table><thead><tr><th>Показник</th><th>Значення</th><th>Якість</th></tr></thead><tbody>${body || `<tr><td colspan="3" class="muted">Немає даних</td></tr>`}</tbody></table></div></section>
    ${qualityCard(quality, deriveStatus(full, quality, "open"))}`;
}

function diagnostics(full, quality, status, transport) {
  const ws = {
    state: transport?.state || "—", detail: transport?.detail || "—",
  };
  const rows = [
    ["Backend", status.lastSuccess ? "мав успішний цикл" : "немає підтвердженого циклу"],
    ["Transport (WS)", ws.state],
    ["Sequence", status.sequence ?? "—"],
    ["Stale", status.stale ? "так" : "ні"],
    ["Останній успіх", formatTimestamp(status.lastSuccess)],
    ["Останній цикл", quality?.last_cycle_ms == null ? "—" : `${formatNumber(quality.last_cycle_ms, 0)} мс`],
    ["failed / missed", `${formatNumber(quality?.failed_cycles ?? 0, 0)} / ${formatNumber(quality?.missed_cycles ?? 0, 0)}`],
  ];
  return `<section class="panel"><div class="panel-head"><div><h2>◉ Diagnostics</h2>
    <p class="muted">Стан з'єднання та достовірність — без прихованих значень</p></div><div>${badge(status)}</div></div>
    <div class="diag-grid">${rows.map(([k, v]) => `<div class="diag-item"><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join("")}</div>
    ${quality?.last_error ? `<div class="alert warn">${esc(quality.last_error)}</div>` : ""}
    ${ws.detail && ws.detail !== "—" ? `<div class="alert">${esc(ws.detail)}</div>` : ""}</section>`;
}

function allParameters(full, state = {}) {
  const rows = catalogRows(full);
  const visible = filterRows(rows, state.paramQuery || "", state.paramGroup || "all");
  const chips = `<button class="series ${state.paramGroup === "all" ? "active" : ""}" data-param-group="all">Усі (${rows.length})</button>` +
    PARAMETER_GROUPS.map(([key, label]) =>
      `<button class="series ${state.paramGroup === key ? "active" : ""}" data-param-group="${esc(key)}">${esc(label)}</button>`).join("");
  const body = visible.map((row) => `<tr data-param-row="${esc(row.path)}">
    <td><b>${esc(row.label)}</b><br><span class="muted mono">${esc(row.path)}</span></td>
    <td data-live="param:${esc(row.path)}" data-unit="${esc(row.unit)}">${row.available ? `${show(row.value, 2)} ${esc(row.unit)}` : "Недоступно"}</td>
    <td><span class="badge badge-${esc(row.status.tone)}">${esc(row.status.label)}</span></td>
    <td>${esc(row.source)}</td><td>${esc(formatTimestamp(row.timestamp))}</td></tr>`).join("");
  return `<section class="panel"><div class="panel-head"><div><h2>☷ All Parameters</h2>
    <p class="muted">Єдиний каталог Web і Android · ${visible.length} з ${rows.length} параметрів · непідтверджені значення не показуються як реальні</p></div></div>
    <label class="param-search">Пошук<input id="param-query" type="search" placeholder="Назва, ідентифікатор, одиниця" value="${esc(state.paramQuery || "")}"></label>
    <div class="series-picker" role="group" aria-label="Категорія параметрів">${chips}</div>
    <div class="table-scroll"><table><thead><tr><th>Параметр</th><th>Значення</th><th>Статус</th><th>Джерело</th><th>Оновлено</th></tr></thead>
      <tbody>${body || `<tr><td colspan="5" class="muted">Параметрів не знайдено</td></tr>`}</tbody></table></div></section>`;
}

function controlPanel() {
  const counts = confidenceCounts();
  const rows = CONTROL_CAPABILITIES.map((cap) => `<tr>
    <td><b>${esc(cap.name)}</b><br><span class="muted mono">${esc(cap.id)}</span></td>
    <td class="mono">${cap.address}</td><td class="mono">FC0${cap.fc}</td>
    <td class="mono">${esc(cap.type)}</td><td class="mono">${esc(cap.unit)}</td>
    <td class="mono">${cap.scale}</td><td class="mono">${cap.min}–${cap.max}</td>
    <td><span class="badge badge-${cap.confidence === "CONFLICT" || cap.confidence === "UNKNOWN" ? "bad" : "warn"}">${esc(cap.confidence)}</span></td>
    <td><span class="badge badge-${cap.risk === "critical" ? "bad" : "warn"}">${esc(cap.risk)}</span></td>
    <td class="muted">${esc(cap.note)}</td></tr>`).join("");
  const summary = CONTROL_CONFIDENCE_LEVELS.map((level) =>
    `<div class="diag-item"><span>${esc(level)}</span><b>${counts[level]}</b></div>`).join("");
  return `<section class="panel"><div class="panel-head"><div><h2>◈ Control — режим перегляду</h2>
    <p class="muted">Команди запису не існують у SunLink. FC06/FC16 нижче — лише цільові функції каталогу, а не доступні дії.</p></div>
    <div class="badge badge-bad">Запис заборонено</div></div>
    <div class="alert warn">Жодна команда не підтверджена для SUN-12K-SG02LP1-EU-AM3. Сімейна карта не є підтвердженням моделі. Кнопок виконання навмисно немає.</div>
    <div class="diag-grid">${summary}</div>
    <div class="table-scroll"><table><thead><tr><th>Команда</th><th>Адреса</th><th>FC</th><th>Тип</th><th>Од.</th><th>Масштаб</th><th>Діапазон</th><th>Підтвердження</th><th>Ризик</th><th>Примітка</th></tr></thead><tbody>${rows}</tbody></table></div>
    <p class="muted">SOC@256 vs Power@256 / SOC@268 — конфлікт адресації не може бути вирішений без фізичної перевірки на цій моделі.</p></section>`;
}

export class Dashboard {
  constructor(root, options = {}) {
    this.root = root;
    this.state = {
      full: null, quality: null, history: null, historyError: null,
      transport: { state: "connecting" },
      tab: "overview", error: null, period: "24h",
      historyParameter: "pv_total_power", baseUrl: options.baseUrl || "",
      apiKey: "", paramQuery: "", paramGroup: "all",
    };
    this.onPeriodChange = options.onPeriodChange || (() => {});
    this.onHistoryParameterChange = options.onHistoryParameterChange || (() => {});
    this.onExportCsv = options.onExportCsv || (() => {});
    this.onTestConnection = options.onTestConnection || (() => {});
    this.onBaseUrlChange = options.onBaseUrlChange || (() => {});
    this.render();
  }

  setState(patch) {
    const previous = this.state;
    this.state = { ...this.state, ...patch };
    // Structural changes: tab, history series/period, error, connection state.
    const structural = ["tab", "history", "historyError", "period", "historyParameter", "error", "transport", "baseUrl", "quality", "paramGroup"]
      .some((key) => Object.prototype.hasOwnProperty.call(patch, key) && patch[key] !== previous[key]);
    if (structural) this.render();
    else this.updateLive();
  }

  updateLive() {
    const { full, quality, transport } = this.state;
    const status = deriveStatus(full, quality, transport.state);
    const set = (key, text) => {
      const nodes = this.root.querySelectorAll(`[data-live="${key}"]`) || [];
      nodes.forEach((n) => { if (n.textContent !== text) n.textContent = text; });
    };
    const paths = {
      "hero-pv": [full, "pv.total_power", 0], "hero-soc": [full, "battery.soc", 0],
      "pv.total_power": [full, "pv.total_power", 0], "battery.soc": [full, "battery.soc", 0],
      "grid.power": [full, "grid.power", 0], "load.power": [full, "load.power", 0],
      "pv.daily_energy": [full, "pv.daily_energy", 1], "pv.pv1_power": [full, "pv.pv1_power", 0],
      "pv.pv2_power": [full, "pv.pv2_power", 0], "pv.pv3_power": [full, "pv.pv3_power", 0],
      "grid.import_energy": [full, "grid.import_energy", 0], "grid.export_energy": [full, "grid.export_energy", 0],
      "battery.daily_charge_energy": [full, "battery.daily_charge_energy", 0],
      "diagram-solar": [full, "pv.total_power", 0], "diagram-battery": [full, "battery.soc", 0],
      "diagram-load": [full, "load.power", 0], "diagram-grid": [full, "grid.import_energy", 0],
    };
    for (const [key, [source, path, digits]] of Object.entries(paths)) {
      const node = (this.root.querySelectorAll(`[data-live="${key}"]`) || [])[0];
      const unit = node?.dataset?.unit || (key.startsWith("diagram-") ? (key === "diagram-battery" ? "%" : key === "diagram-grid" ? "kWh" : "W") : "");
      set(key, `${show(numeric(field(source, path)), digits)}${unit ? " " + unit : ""}`);
    }
    const ring = (this.root.querySelectorAll("[data-soc-ring]") || [])[0];
    if (ring) {
      const soc = Math.max(0, Math.min(100, Number(numeric(field(full, "battery.soc"))) || 0));
      ring.style.setProperty("--soc", `${soc * 3.6}deg`);
    }
    // All Parameters rows: same catalog semantics, updated in place on WS frames.
    (this.root.querySelectorAll("[data-live^='param:']") || []).forEach((node) => {
      const path = node.getAttribute("data-live").slice(6);
      const row = catalogRows(full).find((r) => r.path === path);
      if (!row) return;
      const text = row.available ? `${show(row.value, 2)} ${row.unit}`.trim() : "Недоступно";
      if (node.textContent !== text) node.textContent = text;
      const badge = node.parentElement?.querySelector(".badge");
      if (badge && badge.textContent !== row.status.label) {
        badge.textContent = row.status.label;
        badge.className = `badge badge-${row.status.tone}`;
      }
    });
    set("hero-time", formatTimestamp(full?.timestamp));
    const badgeNode = (this.root.querySelectorAll("[data-live='status-badge']") || [])[0];
    if (badgeNode && badgeNode.textContent !== status.label) {
      badgeNode.textContent = status.label;
      badgeNode.className = `badge badge-${status.tone}`;
    }
  }

  render() {
    const { full, quality, transport, tab, error, period } = this.state;
    const status = deriveStatus(full, quality, transport.state);
    const tabs = TABS.map(([key, label]) =>
      `<button class="tab ${key === tab ? "active" : ""}" role="tab" aria-selected="${key === tab}" aria-controls="tab-panel" data-tab="${key}">${esc(label)}</button>`).join("");
    let content;
    if (tab === "overview") content = overview(full, quality, status, this.state);
    else if (tab === "flow") content = `<section class="flow-section"><div class="section-head"><h2>⚡ Energy Flow</h2>
      <span class="muted">Підтверджено тільки PV → інвертор; знак Grid/Load/Battery не верифіковано</span></div>
      <div class="grid-flow">${flowDiagram(full, status.stale)}</div></section>
      <section class="cards">${metricCard("PV потужність", field(full, "pv.total_power"), "W", 0, "solar", "pv.total_power")}
      ${metricCard("SOC батареї", field(full, "battery.soc"), "%", 0, "battery", "battery.soc")}
      ${metricCard("Навантаження", field(full, "load.power"), "W", 0, "load", "load.power")}
      ${metricCard("Імпорт за добу", field(full, "grid.import_energy"), "kWh", 1, "grid", "grid.import_energy")}
      ${metricCard("Експорт за добу", field(full, "grid.export_energy"), "kWh", 1, "grid", "grid.export_energy")}
      ${metricCard("Заряд батареї", field(full, "battery.daily_charge_energy"), "kWh", 1, "battery", "battery.daily_charge_energy")}</section>`;
    else if (tab === "control") content = controlPanel();
    else if (tab === "analytics") content = analytics(full, quality);
    else if (tab === "diagnostics") content = diagnostics(full, quality, status, transport);
    else if (tab === "parameters") content = allParameters(full, this.state);
    else content = panel(full, tab);

    this.root.innerHTML = `<a class="skip-link" href="#tab-panel">Перейти до даних</a>
    <header class="app-header">
      <div class="brand-block"><div class="brand">SUNLINK <span>WEB</span></div>
        <div class="subtitle">Моніторинг у реальному часі · ${esc(full?.source || "—")}</div></div>
      <div class="header-status">
        <span class="seq">SEQ ${esc(status.sequence ?? "—")}</span>
        ${badge(status)}
        <div class="muted">${esc(formatTimestamp(full?.timestamp))}</div>
        <button class="ghost" data-action="settings" aria-label="Налаштування підключення">Налаштування</button>
      </div>
    </header>
    ${error ? `<div class="alert">${esc(error)}</div>` : ""}
    ${status.stale || status.offline ? `<div class="alert warn">Показані останні достовірні значення. Оновлення: ${esc(status.label)}.</div>` : ""}
    <nav class="tabs" role="tablist" aria-label="Розділи телеметрії">${tabs}</nav>
    <main id="tab-panel" role="tabpanel">${content}</main>
    <footer class="muted">${esc(this.state.baseUrl)} · REST initial load + WebSocket live updates · carry-over не приховується</footer>
    <dialog id="settings-dialog"><form method="dialog">
      <h2>Підключення</h2>
      <label for="cfg-base-url">Backend URL<input id="cfg-base-url" name="baseUrl" value="${esc(this.state.baseUrl)}"></label>
      <label for="cfg-api-key">API ключ (необов'язково)<input id="cfg-api-key" name="apiKey" type="password" value="${esc(this.state.apiKey)}"></label>
      <div class="dialog-actions">
        <button type="button" class="ghost" data-action="test-connection">Перевірити</button>
        <button type="button" class="ghost" data-action="clear-key">Очистити ключ</button>
        <button value="cancel" class="ghost">Скасувати</button>
        <button value="save" id="save-settings">Зберегти</button>
      </div>
    </form></dialog>`;

    this.root.querySelectorAll("[data-tab]").forEach((button) =>
      button.addEventListener("click", () => this.setState({ tab: button.dataset.tab })));
    this.root.querySelectorAll("[data-period]").forEach((button) =>
      button.addEventListener("click", () => {
        this.setState({ period: button.dataset.period });
        this.onPeriodChange(button.dataset.period);
      }));
    this.root.querySelectorAll("[data-series]").forEach((button) =>
      button.addEventListener("click", () => {
        this.setState({ historyParameter: button.dataset.series });
        this.onHistoryParameterChange(button.dataset.series);
      }));
    this.root.querySelectorAll("[data-param-group]").forEach((button) =>
      button.addEventListener("click", () => this.setState({ paramGroup: button.dataset.paramGroup })));
    this.root.querySelector("#param-query")?.addEventListener("input", (event) => {
      const needle = event.target.value;
      this.state = { ...this.state, paramQuery: needle };
      // Filter in place: no DOM rebuild while typing.
      this.root.querySelectorAll("[data-param-row]").forEach((tr) => {
        const row = catalogRows(this.state.full).find((r) => r.path === tr.dataset.paramRow);
        const visible = filterRows([row], needle, this.state.paramGroup).length > 0;
        tr.hidden = !visible;
      });
    });
    this.root.querySelector("[data-action='export-csv']")?.addEventListener("click", () =>
      this.onExportCsv(this.state.history, this.state.historyParameter, this.state.period));
    const dialog = this.root.querySelector("#settings-dialog");
    this.root.querySelector("[data-action='settings']")?.addEventListener("click", () => dialog?.showModal());
    dialog?.querySelector("#save-settings")?.addEventListener("click", () => {
      const baseUrl = dialog.querySelector("[name='baseUrl']").value;
      const apiKey = dialog.querySelector("[name='apiKey']").value;
      this.state = { ...this.state, baseUrl, apiKey };
      this.onBaseUrlChange(baseUrl, apiKey);
    });
    dialog?.querySelector("[data-action='test-connection']")?.addEventListener("click", () => {
      const baseUrl = dialog.querySelector("[name='baseUrl']").value;
      const apiKey = dialog.querySelector("[name='apiKey']").value;
      this.onTestConnection(baseUrl, apiKey);
    });
    dialog?.querySelector("[data-action='clear-key']")?.addEventListener("click", () => {
      const input = dialog.querySelector("[name='apiKey']");
      if (input) input.value = "";
      this.state = { ...this.state, apiKey: "" };
      this.onBaseUrlChange(this.state.baseUrl, "");
    });
    const tabButtons = [...this.root.querySelectorAll("[data-tab]")];
    tabButtons.forEach((button, index) => button.addEventListener("keydown", (event) => {
      const next = nextTabIndex(event.key, index, tabButtons.length);
      if (next === index) return;
      event.preventDefault();
      tabButtons[next].focus();
      tabButtons[next].click();
    }));
  }
}
