export const FLAT_TO_FULL = {
  battery_soc: ["battery.soc"],
  battery_voltage: ["battery.voltage"],
  battery_current: ["battery.current"],
  battery_power: ["battery.power"],
  battery_temperature: ["battery.temperature"],
  battery_status: ["battery.status", "status.battery"],
  daily_battery_charge: ["battery.daily_charge_energy"],
  daily_battery_discharge: ["battery.daily_discharge_energy"],
  total_battery_charge_low: ["battery.total_charge_energy"],
  total_battery_discharge_low: ["battery.total_discharge_energy"],
  pv1_voltage: ["pv.pv1_voltage"], pv1_current: ["pv.pv1_current"], pv1_power: ["pv.pv1_power"],
  pv2_voltage: ["pv.pv2_voltage"], pv2_current: ["pv.pv2_current"], pv2_power: ["pv.pv2_power"],
  pv3_voltage: ["pv.pv3_voltage"], pv3_current: ["pv.pv3_current"], pv3_power: ["pv.pv3_power"],
  pv_total_power: ["pv.total_power"],
  daily_pv_energy: ["pv.daily_energy", "energy.daily_generation"],
  total_pv_energy_low: ["pv.total_energy", "energy.total_generation"],
  grid_voltage_l1: ["grid.voltage_l1"],
  grid_frequency: ["grid.frequency"],
  grid_power: ["grid.power"],
  daily_grid_import: ["grid.import_energy", "energy.daily_grid_import"],
  daily_grid_export: ["grid.export_energy", "energy.daily_grid_export"],
  load_power: ["load.power"],
};

export function numeric(item) {
  if (!item || item.normalized_value === null || item.normalized_value === undefined) return null;
  const value = Number(item.normalized_value);
  return Number.isFinite(value) ? value : null;
}

export function field(full, path) {
  if (!full?.categories) return null;
  const [category, name] = path.split(".");
  return full.categories[category]?.[name] ?? null;
}

export function applyWsFrame(full, frame) {
  if (!frame || frame.type !== "live_data") return full;
  const incoming = Number(frame.sequence);
  const current = Number(full?.sequence);
  if (Number.isFinite(incoming) && Number.isFinite(current) && incoming < current) {
    return full; // duplicate/late frame must not overwrite newer REST/WS state
  }
  const categories = {};
  for (const [category, fields] of Object.entries(full?.categories || {})) {
    categories[category] = { ...(fields || {}) };
  }
  for (const [parameter, measurement] of Object.entries(frame.data || {})) {
    for (const target of FLAT_TO_FULL[parameter] || []) {
      const [category, name] = target.split(".");
      categories[category] ||= {};
      categories[category][name] = {
        raw_value: measurement.raw_value ?? null,
        normalized_value: measurement.normalized_value ?? null,
        unit: measurement.unit ?? null,
        confidence: measurement.confidence ?? null,
        quality: measurement.quality ?? null,
        address: measurement.address ?? null,
        timestamp: measurement.last_updated || measurement.timestamp || null,
        verification: measurement.verification ?? null,
        last_updated: measurement.last_updated ?? null,
        origin: measurement.origin ?? null,
        carried_over: Boolean(measurement.carried_over),
      };
    }
  }
  const status = frame.status || {};
  return {
    ...(full || {}),
    source: status.source || full?.source || null,
    timestamp: status.last_update || frame.timestamp || full?.timestamp || null,
    connection_status: status.connection_status ?? full?.connection_status ?? null,
    stale: status.stale ?? full?.stale ?? false,
    inverter_id: status.inverter_id || full?.inverter_id || null,
    sequence: frame.sequence ?? full?.sequence ?? null,
    categories,
  };
}

export function deriveStatus(full, quality, transportState) {
  const stale = Boolean(full?.stale || quality?.stale);
  const offline = full?.connection_status === false || transportState === "unavailable";
  const reconnecting = transportState === "reconnecting" || transportState === "connecting";
  let label = "Дані актуальні";
  let tone = "ok";
  if (offline || transportState === "unavailable") {
    label = "Немає з'єднання"; tone = "bad";
  } else if (stale || reconnecting) {
    label = "Дані застаріли"; tone = "warn";
  }
  return {
    stale, offline, reconnecting, label, tone,
    sequence: full?.sequence ?? quality?.sequence ?? null,
    lastSuccess: quality?.last_success || null,
    lastError: quality?.last_error || null,
  };
}

// Evidence: domain/extended_register_map.py (186-188 PHYSICALLY_VERIFIED,
// 169/190/191 sign conflicts, 175 load semantics conflict) and Android
// TelemetryHelpers.pvFlowDirection/batteryFlowDirection.
export const FLOW_EVIDENCE = {
  pv: {
    field: "pv.total_power", unit: "W", direction: "to_hub",
    reason: "PV → інвертор підтверджено фізично верифікованими PV потужностями",
  },
  grid: {
    field: "grid.power", unit: "W", direction: null,
    reason: "Знак імпорт/експорт не підтверджено: конфлікт 169 та Android-хелперів",
  },
  load: {
    field: "load.power", unit: "W", direction: null,
    reason: "Семантика 175/178 конфліктує; напрямок не підтверджено",
  },
  battery: {
    field: "battery.power", unit: "W", direction: null,
    reason: "Масштаб/знак reg 190 не підтверджено",
  },
};

export function flowState(full, kind, globalStale = false) {
  const spec = FLOW_EVIDENCE[kind];
  if (!spec) return { active: false, value: null, direction: null, label: "Немає даних" };
  const item = field(full, spec.field);
  const value = numeric(item);
  const quality = String(item?.quality || "");
  const stale = Boolean(globalStale || full?.stale || ["stale", "unavailable", "error"].includes(quality));
  const carried = Boolean(item?.carried_over);
  const fresh = item !== null && value !== null && !stale && !carried;
  const active = Boolean(fresh && spec.direction && value > 1);
  return {
    active,
    direction: active ? spec.direction : null,
    value,
    unit: spec.unit,
    confidence: item?.confidence || null,
    quality: item?.quality || null,
    carried_over: carried,
    stale,
    label: active
      ? "PV → інвертор"
      : value !== null
        ? "Напрямок не підтверджено"
        : "Немає даних",
    reason: active ? spec.reason : (spec.reason || "Немає підтвердженого напрямку"),
  };
}

export function buildDiagram(full) {
  const n = (path) => numeric(field(full, path));
  return {
    pv: n("pv.total_power"),
    batterySoc: n("battery.soc"),
    batteryPower: n("battery.power"),
    load: n("load.power"),
    grid: n("grid.power"),
    gridImportEnergy: n("grid.import_energy"),
    gridExportEnergy: n("grid.export_energy"),
    chargeEnergy: n("battery.daily_charge_energy"),
    dischargeEnergy: n("battery.daily_discharge_energy"),
  };
}
