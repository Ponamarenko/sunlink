/**
 * Stage 93 — read-only control capability matrix. Mirrors Android
 * `ControlCatalog.kt` and backend `control_capability.py`.
 *
 * NOTHING here can execute a command. No FC06/FC16 calls, no write UI.
 * A family register map is never treated as AM3 model confirmation.
 */

export const CONTROL_CONFIDENCE_LEVELS = Object.freeze([
  "CONFIRMED_MODEL", "CONFIRMED_FAMILY", "INDEPENDENT_SOURCE", "CONFLICT", "UNKNOWN",
]);

const SRC = "docs/stages/stage62-parameter-catalog.json; docs/modbus-register-map.md; third-party-deye-mqtt-mcp-projects.md";

export const CONTROL_CAPABILITIES = Object.freeze([
  { id: "config.max_solar_power_limit", name: "Обмеження PV потужності", group: "Config", address: 230, count: 1, fc: 6, type: "uint16", scale: 1, unit: "W", min: 0, max: 12000, confidence: "UNKNOWN", risk: "high", note: "CODE_ONLY у Stage 62; FC06 у legacy gateway. AM3 не підтверджено." },
  { id: "config.max_charge_current", name: "Макс. струм заряду", group: "Config", address: 232, count: 1, fc: 6, type: "uint16", scale: 1, unit: "A", min: 0, max: 200, confidence: "UNKNOWN", risk: "high", note: "CODE_ONLY; FC06 у legacy gateway. AM3 не підтверджено." },
  { id: "config.max_discharge_current", name: "Макс. струм розряду", group: "Config", address: 233, count: 1, fc: 6, type: "uint16", scale: 1, unit: "A", min: 0, max: 200, confidence: "UNKNOWN", risk: "high", note: "CODE_ONLY; FC06 у legacy gateway. AM3 не підтверджено." },
  { id: "tou.global_enable", name: "TOU: увімкнення", group: "TOU", address: 248, count: 1, fc: 6, type: "uint16", scale: 1, unit: "bitfield", min: 0, max: 255, confidence: "CONFLICT", risk: "high", note: "V118: bit0 on/off, bits1-7 weekdays; legacy: 0/1. AM3 не підтверджено." },
  { id: "tou.time_1", name: "TOU: час слоту 1", group: "TOU", address: 250, count: 1, fc: 6, type: "uint16", scale: 1, unit: "HHMM", min: 0, max: 2359, confidence: "CONFLICT", risk: "medium", note: "Слоти 250–255 HHMM; AM3 не підтверджено." },
  { id: "tou.power_1_or_soc_legacy", name: "TOU: потужність/SOC слоту 1", group: "TOU", address: 256, count: 1, fc: 6, type: "uint16", scale: 1, unit: "W or %", min: 0, max: 100, confidence: "CONFLICT", risk: "critical", note: "Legacy: SOC@256; kbialek/V118/MarkLabs: Power@256, SOC@268. ±1 не узгоджується." },
  { id: "tou.power_2_or_legacy", name: "TOU: потужність слоту 2", group: "TOU", address: 257, count: 1, fc: 6, type: "uint16", scale: 1, unit: "W", min: 0, max: 12000, confidence: "CONFLICT", risk: "critical", note: "Зсув індексів legacy vs незалежні карти. AM3 не підтверджено." },
  { id: "tou.power_3_or_grid_charge_legacy", name: "TOU: слот 3 / grid charge", group: "TOU", address: 258, count: 1, fc: 6, type: "uint16", scale: 1, unit: "W or flag", min: 0, max: 12000, confidence: "CONFLICT", risk: "critical", note: "Legacy: grid_charge_1; V118: power point 3. Семантика не підтверджена." },
  { id: "tou.voltage_1", name: "TOU: напруга слоту 1", group: "TOU", address: 262, count: 1, fc: 6, type: "uint16", scale: 0.01, unit: "V", min: 0, max: 300, confidence: "INDEPENDENT_SOURCE", risk: "high", note: "Слоти 262–267; у проєкті не читалося. AM3 не підтверджено." },
  { id: "tou.soc_1", name: "TOU: SOC слоту 1", group: "TOU", address: 268, count: 1, fc: 6, type: "uint16", scale: 1, unit: "%", min: 0, max: 100, confidence: "INDEPENDENT_SOURCE", risk: "high", note: "Слоти 268–273; незалежні джерела згодні, legacy використовував 256." },
  { id: "tou.enable_1", name: "TOU: увімкнення слоту 1", group: "TOU", address: 274, count: 1, fc: 6, type: "uint16", scale: 1, unit: "bitfield", min: 0, max: 255, confidence: "INDEPENDENT_SOURCE", risk: "high", note: "Слоти 274–279; V118 bit0 grid, bit1 gen. Ніколи не читалося." },
]);

export function confidenceCounts() {
  return Object.fromEntries(CONTROL_CONFIDENCE_LEVELS.map((level) =>
    [level, CONTROL_CAPABILITIES.filter((c) => c.confidence === level).length]));
}

export function canExecute() {
  return false; // no command implementation exists on Web or backend
}

export { SRC as CONTROL_SOURCE };
