/**
 * Stage 91 — shared parameter semantics for the SunLink Web UI.
 *
 * The logical catalog mirrors Android `ParameterCatalog.kt` and the Stage 64
 * register catalog. It only classifies data that already exists in
 * `/api/telemetry/full`; it never invents values or upgrades a register's
 * confidence level (Stage 64 CONFLICT/UNKNOWN stays unavailable).
 */

export const PARAMETER_GROUPS = [
  ["inverter", "Інвертор"],
  ["solar", "Сонце (PV)"],
  ["battery", "Батарея"],
  ["grid", "Мережа"],
  ["load", "Навантаження"],
  ["energy", "Енергія"],
  ["temperature", "Температура"],
  ["status", "Стан"],
  ["system", "Система"],
];

export const GROUP_LABELS = Object.fromEntries(PARAMETER_GROUPS);

export const STATUS_LABELS = Object.freeze({
  unavailable: "Недоступно",
  unverified: "Перевіряється",
  stale: "Застаріло",
  carried: "Оновлюється",
  model: "Сумісне з моделлю",
  verified: "Підтверджено",
});

/** Known human labels; unknown fields fall back to a readable identifier. */
export const PARAM_LABELS = Object.freeze({
  "pv.total_power": "Загальна потужність PV",
  "pv.daily_energy": "Генерація за добу",
  "pv.total_energy": "Генерація всього",
  "pv.pv1_voltage": "Напруга PV1", "pv.pv1_current": "Струм PV1", "pv.pv1_power": "Потужність PV1",
  "pv.pv2_voltage": "Напруга PV2", "pv.pv2_current": "Струм PV2", "pv.pv2_power": "Потужність PV2",
  "pv.pv3_voltage": "Напруга PV3", "pv.pv3_current": "Струм PV3", "pv.pv3_power": "Потужність PV3",
  "battery.soc": "Рівень заряду (SOC)", "battery.voltage": "Напруга батареї",
  "battery.current": "Струм батареї", "battery.power": "Потужність батареї",
  "battery.temperature": "Температура батареї",
  "battery.daily_charge_energy": "Заряд батареї за добу",
  "battery.daily_discharge_energy": "Розряд батареї за добу",
  "battery.total_charge_energy": "Заряд батареї всього",
  "battery.total_discharge_energy": "Розряд батареї всього",
  "grid.power": "Активна потужність мережі", "grid.voltage_l1": "Напруга мережі (L1)",
  "grid.voltage_l2": "Напруга мережі (L2)", "grid.frequency": "Частота мережі",
  "grid.current_l1": "Струм мережі (L1)", "grid.current_l2": "Струм мережі (L2)",
  "grid.import_energy": "Імпорт за добу", "grid.export_energy": "Експорт за добу",
  "load.power": "Потужність навантаження", "load.voltage": "Напруга навантаження",
  "load.current": "Струм навантаження", "load.frequency": "Частота навантаження",
  "load.energy": "Споживання за добу", "load.total_energy": "Споживання всього",
  "inverter.dc_temperature": "Температура інвертора (DC)",
  "inverter.ac_temperature": "Температура інвертора (AC)",
  "inverter.dc_voltage": "Напруга DC", "inverter.ac_voltage": "Напруга AC",
  "inverter.active_power": "Активна потужність",
  "energy.daily_generation": "Генерація за добу", "energy.total_generation": "Генерація всього",
  "energy.daily_consumption": "Споживання за добу",
  "energy.daily_grid_import": "Імпорт з мережі за добу",
  "energy.daily_grid_export": "Експорт у мережу за добу",
});

const FIELD_LABELS = Object.freeze({
  power: "Потужність", voltage: "Напруга", current: "Струм", temperature: "Температура",
  dc_temperature: "Температура (DC)", ac_temperature: "Температура (AC)",
  frequency: "Частота", connected: "Підключення", status: "Статус", state: "Стан", energy: "Енергія",
});

export function labelOf(category, field) {
  const key = `${category}.${field}`;
  if (PARAM_LABELS[key]) return PARAM_LABELS[key];
  if (FIELD_LABELS[field]) return FIELD_LABELS[field];
  return String(field).replaceAll("_", " ").replace(/^\w/, (c) => c.toUpperCase());
}

/** Same grouping as Android `groupOf` — one logical catalog on both clients. */
export function groupOf(category, field) {
  const c = String(category).toLowerCase();
  const f = String(field).toLowerCase();
  if (f.includes("temp")) return "temperature";
  if (f.includes("energy") || f.startsWith("daily_")) return "energy";
  if (c === "battery") return "battery";
  if (c === "pv" || c === "solar") return "solar";
  if (c === "grid") return "grid";
  if (c === "load") return "load";
  if (c === "inverter") {
    if (f.includes("status") || f.includes("state") || f.includes("fault") || f.includes("warning")) return "status";
    return "inverter";
  }
  if (c === "status" || c === "warnings" || c === "errors") return "status";
  return "system";
}

/** reg 150: 75.8 V in responses vs ~231.7 V in the model table — never confirmed. */
export function isUnverifiedField(category, field) {
  return `${category}.${field}` === "grid.voltage_l1" || field === "voltage_l1" && category === "grid";
}

export function unitOf(item) {
  const unit = item?.unit;
  return typeof unit === "string" && unit.trim() ? unit.trim() : "";
}

export function availableOf(item) {
  if (!item || typeof item !== "object") return false;
  const value = item.normalized_value;
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return false;
  if (item.quality === "unavailable" || item.quality === "error") return false;
  return true;
}

/**
 * Status labels/tone shared with Android. Does not raise register confidence:
 * CONFLICT and UNKNOWN catalog entries stay "Недоступно" / "Перевіряється".
 */
export function statusOf(item, globalStale = false, category = "", field = "") {
  if (isUnverifiedField(category, field)) return { label: STATUS_LABELS.unverified, tone: "warn" };
  const value = item?.normalized_value;
  if (value === null || value === undefined || !Number.isFinite(Number(value)) || !item) {
    return { label: STATUS_LABELS.unavailable, tone: "muted" };
  }
  if (globalStale || item.quality === "stale" || item.quality === "unavailable") {
    return { label: STATUS_LABELS.stale, tone: "warn" };
  }
  if (item.carried_over) return { label: STATUS_LABELS.carried, tone: "warn" };
  const confidence = String(item.confidence || "").toLowerCase();
  if (["physically_verified", "corroborated", "verified"].includes(confidence)) {
    return { label: STATUS_LABELS.verified, tone: "ok" };
  }
  return { label: STATUS_LABELS.model, tone: "muted" };
}

/** Flatten a full snapshot into catalog rows (including unavailable values). */
export function catalogRows(full) {
  const rows = [];
  for (const [category, group] of Object.entries(full?.categories || {})) {
    if (!group || typeof group !== "object") continue;
    for (const [field, item] of Object.entries(group)) {
      if (!item || typeof item !== "object" || !("normalized_value" in item)) continue;
      const path = `${category}.${field}`;
      rows.push({
        path, category, field,
        label: labelOf(category, field),
        group: groupOf(category, field),
        value: item.normalized_value,
        unit: unitOf(item),
        status: statusOf(item, Boolean(full?.stale), category, field),
        available: availableOf(item) && !isUnverifiedField(category, field),
        source: item.origin || "—",
        timestamp: item.timestamp || item.last_updated || "—",
        quality: item.quality || "—",
      });
    }
  }
  return rows;
}

export function filterRows(rows, query = "", group = "all") {
  const needle = String(query || "").trim().toLowerCase();
  return rows.filter((row) =>
    (group === "all" || row.group === group) &&
    (!needle || [row.label, row.path, row.category, row.unit].some((v) => String(v).toLowerCase().includes(needle)))
  );
}
