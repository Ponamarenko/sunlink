export const DEFAULT_BASE_URL = "https://sunlink.pp.ua:9443";
const STORAGE_KEY = "sunlink.web.baseUrl";

export function normalizeBaseUrl(value) {
  const trimmed = String(value || "").trim().replace(/\/+$/, "");
  if (!trimmed) return "";
  if (!/^https?:\/\//i.test(trimmed)) return `https://${trimmed}`;
  return trimmed;
}

export function loadBaseUrl(storage) {
  const store = storage || (typeof localStorage === "undefined" ? null : localStorage);
  return normalizeBaseUrl(store?.getItem(STORAGE_KEY) || DEFAULT_BASE_URL);
}

export function saveBaseUrl(value, storage) {
  const normalized = normalizeBaseUrl(value);
  const store = storage || (typeof localStorage === "undefined" ? null : localStorage);
  store?.setItem(STORAGE_KEY, normalized);
  return normalized;
}
