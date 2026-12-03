import { formatNumber, formatTimestamp, fieldStatus } from "./format.js";
import { field, numeric, deriveStatus, buildDiagram } from "./telemetry.js";
import { buildSparkline, HISTORY_PARAMETERS, historySummary } from "./history.js";

const PANELS = {
  solar: {
    title: "Solar", subtitle: "PV strings та генерація", category: "pv",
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
    title: "Battery", subtitle: "Акумулятор та щоденний баланс", category: "battery",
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
    title: "Grid", subtitle: "Мережа та обмін енергією", category: "grid",
    fields: [
      ["voltage_l1", "Напруга L1", "V"], ["frequency", "Частота", "Hz"],
      ["power", "Потужність мережі", "W"], ["current_l1", "Струм L1", "A"],
      ["import_energy", "Імпорт за добу", "kWh"], ["export_energy", "Експорт за добу", "kWh"],
    ],
  },
  load: {
    title: "Load", subtitle: "Споживання будинку", category: "load",
    fields: [["power", "Потужність навантаження", "W"], ["voltage", "Напруга", "V"], ["frequency", "Частота", "Hz"]],
  },
  inverter: {
    title: "Inverter", subtitle: "Стан інвертора", category: "inverter",
    fields: [
      ["dc_temperature", "Температура DC", "°C"], ["ac_temperature", "Температура AC", "°C"],
      ["active_power", "Активна потужність", "W"], ["operating_state", "Стан", ""],
    ],
  },
};

const TABS = [
  ["overview", "Огляд"], ["solar", "Solar"], ["battery", "Battery"],
  ["grid", "Grid"], ["load", "Load"], ["inverter", "Inverter"],
];

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
}

function badge(status) {
  return `<span class="badge badge-${esc(status.tone)}">${esc(status.label)}</span>`;
}

function metricCard(label, item, unit, digits = 1) {
  const value = numeric(item);
  const status = fieldStatus(item);
  return `<div class="metric">
    <div class="metric-label">${esc(label)}</div>
    <div class="metric-value">${formatNumber(value, digits)} <small>${esc(unit)}</small></div>
    <div class="metric-status">${badge(status)}</div>
  </div>`;
}

function valueCell(item, unit) {
  const value = numeric(item);
  const status = fieldStatus(item);
  return `<td>${formatNumber(value, unit === "%" || unit === "W" ? 0 : 1)} ${esc(unit)}</td><td>${badge(status)}</td>`;
}

function panel(full, key) {
  const spec = PANELS[key];
  const rows = spec.fields.map(([name, label, unit]) => {
    const item = field(full, `${spec.category}.${name}`);
    return `<tr><td>${esc(label)}</td>${valueCell(item, unit)}</tr>`;
  }).join("");
  return `<section class="panel"><h2>${esc(spec.title)}</h2><p class="muted">${esc(spec.subtitle)}</p>
    <div class="table-scroll"><table><thead><tr><th>Параметр</th><th>Значення</th><th>Якість</th></tr></thead><tbody>${rows}</tbody></table></div></section>`;
}

function diagram(full) {
  const d = buildDiagram(full);
  const box = (label, value, unit, x, y) => `<g transform="translate(${x} ${y})">
    <rect class="node-box" width="180" height="74" rx="18"></rect>
    <text class="node-label" x="14" y="26">${esc(label)}</text>
    <text class="node-value" x="14" y="56">${esc(formatNumber(value, 0))} ${esc(unit)}</text>
  </g>`;
  return `<svg class="flow" viewBox="0 0 900 260" role="img" aria-label="Схема потоків енергії">
    <path class="flow-line" d="M190 130 L300 130"></path>
    <path class="flow-line" d="M480 130 L590 70"></path>
    <path class="flow-line" d="M480 130 L590 190"></path>
    <path class="flow-line" d="M480 130 L720 130"></path>
    ${box("PV", d.pv, "W", 20, 92)}
    ${box("Інвертор", d.pv, "W", 300, 92)}
    ${box("Батарея", d.batterySoc, "%", 590, 30)}
    ${box("Дім", d.load, "W", 590, 152)}
    ${box("Мережа", d.gridImportEnergy, "kWh", 720, 92)}
  </svg>`;
}

function chart(history) {
  if (!history?.available) return `<div class="empty">Історія недоступна або немає підтверджених точок.</div>`;
  const svg = buildSparkline(history.points);
  if (!svg.available) return `<div class="empty">Історія недоступна або немає підтверджених точок.</div>`;
  const paths = svg.paths.map((d) => `<path class="chart-line" d="${esc(d)}"></path>`).join("");
  const dots = svg.dots.map((p) => `<circle class="chart-dot" cx="${p.cx.toFixed(1)}" cy="${p.cy.toFixed(1)}" r="2.5"><title>${esc(formatTimestamp(p.timestamp))}: ${formatNumber(p.value, 1)}</title></circle>`).join("");
  return `<svg class="chart" viewBox="0 0 640 180" role="img" aria-label="Графік історії ${esc(history.parameter || "")}">
    <title>Історія ${esc(history.parameter || "")} за ${esc(history.period || "")}</title>
    ${paths}${dots}
  </svg><div class="muted">${esc(historySummary(history))}</div>`;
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
  return `<section class="panel"><h2>Якість даних</h2>
    <div class="muted">${badge(status)}</div>
    <table><tbody>${rows.map(([label, value]) => `<tr><td>${esc(label)}</td><td>${esc(value)}</td></tr>`).join("")}</tbody></table>
    ${quality.last_error ? `<div class="alert warn">${esc(quality.last_error)}</div>` : ""}
  </section>`;
}

export class Dashboard {
  constructor(root, options = {}) {
    this.root = root;
    this.state = {
      full: null, quality: null, history: null, transport: { state: "connecting" },
      tab: "overview", error: null, period: "24h",
      historyParameter: "pv_total_power", baseUrl: options.baseUrl || "",
      apiKey: "",
    };
    this.onPeriodChange = options.onPeriodChange || (() => {});
    this.onHistoryParameterChange = options.onHistoryParameterChange || (() => {});
    this.onBaseUrlChange = options.onBaseUrlChange || (() => {});
    this.render();
  }

  setState(patch) {
    this.state = { ...this.state, ...patch };
    this.render();
  }

  render() {
    const { full, quality, transport, tab, error, period } = this.state;
    const status = deriveStatus(full, quality, transport.state);
    const tabs = TABS.map(([key, label]) =>
      `<button class="tab ${key === tab ? "active" : ""}" role="tab" aria-selected="${key === tab}" aria-controls="tab-panel" data-tab="${key}">${esc(label)}</button>`
    ).join("");
    const overview = `<div class="grid-flow">${diagram(full)}</div>
      <div class="metrics">
        ${metricCard("PV потужність", field(full, "pv.total_power"), "W", 0)}
        ${metricCard("SOC батареї", field(full, "battery.soc"), "%", 0)}
        ${metricCard("Навантаження", field(full, "load.power"), "W", 0)}
        ${metricCard("Імпорт за добу", field(full, "grid.import_energy"), "kWh")}
        ${metricCard("Експорт за добу", field(full, "grid.export_energy"), "kWh")}
        ${metricCard("Заряд батареї", field(full, "battery.daily_charge_energy"), "kWh")}
      </div>
      <section class="panel"><div class="panel-head"><h2>Історія телеметрії</h2>
        <div class="periods">${["24h", "7d", "30d"].map((p) => `<button class="period ${p === period ? "active" : ""}" data-period="${p}" aria-pressed="${p === period}">${p}</button>`).join("")}</div>
      </div>
      <div class="series-picker" role="group" aria-label="Параметр історії">
        ${HISTORY_PARAMETERS.map((p) => `<button class="series ${p.id === this.state.historyParameter ? "active" : ""}" data-series="${p.id}" aria-pressed="${p.id === this.state.historyParameter}">${esc(p.label)}</button>`).join("")}
      </div>${chart(this.state.history)}</section>
      ${qualityCard(quality, status)}`;
    const content = tab === "overview" ? overview : panel(full, tab);

    this.root.innerHTML = `<a class="skip-link" href="#tab-panel">Перейти до даних</a>
    <header class="app-header">
      <div><div class="brand">SUNLINK <span>WEB</span></div><div class="subtitle">Моніторинг у реальному часі · ${esc(full?.source || "—")}</div></div>
      <div class="header-status">${badge(status)}
        <div class="muted">Seq ${esc(status.sequence ?? "—")} · ${esc(formatTimestamp(full?.timestamp))}</div>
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
      <div class="dialog-actions"><button value="cancel" class="ghost">Скасувати</button><button value="save" id="save-settings">Зберегти</button></div>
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
    const dialog = this.root.querySelector("#settings-dialog");
    this.root.querySelector("[data-action='settings']")?.addEventListener("click", () => dialog?.showModal());
    dialog?.querySelector("#save-settings")?.addEventListener("click", () => {
      const baseUrl = dialog.querySelector("[name='baseUrl']").value;
      const apiKey = dialog.querySelector("[name='apiKey']").value;
      this.state = { ...this.state, baseUrl, apiKey };
      this.onBaseUrlChange(baseUrl, apiKey);
    });
  }
}
