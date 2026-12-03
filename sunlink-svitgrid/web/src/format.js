export function formatNumber(value, digits = 1) {
  if (value === null || value === undefined) return "—";
  const number = Number(value);
  if (!Number.isFinite(number)) return "—";
  return number.toLocaleString("uk-UA", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function isUnverifiedField(path) {
  return path === "grid.voltage_l1"; // reg 150: 75.8 V vs ~231.7 V in model table
}

export function fieldStatus(item, globalStale = false, path = "") {
  if (isUnverifiedField(path)) return { label: "Перевіряється", tone: "warn" };
  if (!item || item.normalized_value === null || item.normalized_value === undefined) {
    return { label: "Недоступно", tone: "muted" };
  }
  if (globalStale || item.quality === "stale" || item.quality === "unavailable") {
    return { label: "Дані застаріли", tone: "warn" };
  }
  const confidence = String(item.confidence || "").toLowerCase();
  const trusted = ["verified", "physically_verified", "corroborated", "calculated"].includes(confidence);
  if (item.carried_over) {
    return { label: trusted ? "Оновлюється" : "Дані застаріли", tone: trusted ? "warn" : "muted" };
  }
  if (trusted) return { label: "Підтверджено", tone: "ok" };
  return { label: "Сумісне з моделлю", tone: "muted" };
}

export function formatTimestamp(iso) {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return String(iso).slice(0, 19).replace("T", " ");
  return date.toLocaleString("uk-UA", {
    day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit",
  });
}
