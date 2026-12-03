// Verified read-only against /api/history/series on 2026-12-03.
// load_power returns 0 available points, so it is intentionally absent.
export const HISTORY_PARAMETERS = [
  { id: "pv_total_power", label: "PV power", unit: "W" },
  { id: "battery_soc", label: "SOC", unit: "%" },
  { id: "daily_grid_import", label: "Імпорт", unit: "kWh" },
  { id: "daily_grid_export", label: "Експорт", unit: "kWh" },
  { id: "daily_battery_charge", label: "Заряд", unit: "kWh" },
  { id: "daily_battery_discharge", label: "Розряд", unit: "kWh" },
];

export function historySummary(history) {
  if (!history) return "Історія недоступна";
  const available = Number(history.available_points ?? 0);
  if (!available || !(history.points || []).some((point) => !point.gap && point.value !== null)) {
    return "У цьому періоді немає підтверджених точок";
  }
  return `Пропуски не з'єднуються лінією · доступно ${available} точок`;
}

export function formatInterval(seconds) {
  const value = Number(seconds);
  if (!Number.isFinite(value) || value <= 0) return "—";
  if (value < 60) return `${value} с`;
  if (value < 3600) return `${Math.round(value / 60)} хв`;
  return `${Math.round(value / 3600)} год`;
}

export function historyAxisLabels(history) {
  const points = (history?.points || []).filter((point) => point?.timestamp);
  if (!points.length) return { start: "—", end: "—" };
  const format = (iso) => {
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return String(iso).slice(0, 16).replace("T", " ");
    return date.toLocaleString("uk-UA", {
      day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit",
    });
  };
  return { start: format(points[0].timestamp), end: format(points[points.length - 1].timestamp) };
}

export function historyStatus(history, error = null) {
  if (error) return { label: "Помилка завантаження історії", tone: "bad" };
  if (!history) return { label: "Історія недоступна", tone: "warn" };
  const available = Number(history.available_points ?? 0);
  if (!available) return { label: "У цьому періоді немає підтверджених точок", tone: "warn" };
  return {
    label: `${history.period || "24h"} · інтервал ${formatInterval(history.interval_seconds)} · пропущено ${Number(history.missing_points ?? 0)}`,
    tone: "ok",
  };
}

export function toCsv(history) {
  const rows = ["timestamp,parameter,period,value,gap,samples"];
  const parameter = history?.parameter || "";
  const period = history?.period || "";
  const escape = (value) => `"${String(value ?? "").replace(/"/g, '""')}"`;
  for (const point of history?.points || []) {
    const value = point?.gap ? "" : (point?.value ?? "");
    rows.push([
      escape(point?.timestamp || ""),
      escape(parameter),
      escape(period),
      value === "" ? "" : String(value),
      point?.gap ? "true" : "false",
      point?.samples ?? "",
    ].join(","));
  }
  return `${rows.join("\n")}\n`;
}

export function seriesSegments(points) {
  const segments = [];
  let current = [];
  for (const point of points || []) {
    const value = point?.value;
    const numericValue = value === null || value === undefined ? NaN : Number(value);
    if (point?.gap || !Number.isFinite(numericValue)) {
      if (current.length) segments.push(current);
      current = [];
      continue;
    }
    current.push({ timestamp: point.timestamp, value: numericValue });
  }
  if (current.length) segments.push(current);
  return segments;
}

export function buildSparkline(points, width = 640, height = 180, padding = 12) {
  const segments = seriesSegments(points);
  const flat = segments.flat();
  if (!flat.length) return { paths: [], dots: [], available: false, min: null, max: null };

  const values = flat.map((point) => point.value);
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const n = Math.max(1, (points?.length || 1) - 1);
  const x = (index) => padding + (index / n) * (width - padding * 2);
  const y = (value) => height - padding - ((value - min) / span) * (height - padding * 2);

  const indexed = [];
  let cursor = 0;
  for (const segment of segments) {
    const withIndex = segment.map((point) => {
      const item = { ...point, index: cursor };
      cursor += 1;
      return item;
    });
    indexed.push(withIndex);
  }
  // Keep original indices including gaps so the horizontal spacing stays honest.
  const originalIndex = new Map();
  let scan = 0;
  for (const point of points || []) {
    const value = point?.value;
    const numericValue = value === null || value === undefined ? NaN : Number(value);
    if (!point?.gap && Number.isFinite(numericValue)) {
      originalIndex.set(`${point.timestamp}:${numericValue}`, scan);
    }
    scan += 1;
  }
  const paths = indexed
    .filter((segment) => segment.length > 1)
    .map((segment) => segment.map((point, i) => {
      const key = `${point.timestamp}:${point.value}`;
      const index = originalIndex.get(key) ?? point.index;
      return `${i === 0 ? "M" : "L"} ${x(index).toFixed(1)} ${y(point.value).toFixed(1)}`;
    }).join(" "));
  const dots = indexed.flat().map((point) => {
    const key = `${point.timestamp}:${point.value}`;
    const index = originalIndex.get(key) ?? point.index;
    return { cx: x(index), cy: y(point.value), value: point.value, timestamp: point.timestamp };
  });
  return { paths, dots, available: true, min, max };
}
