export const DEFAULT_BASE_URL = "https://sunlink.pp.ua:9443";
const STORAGE_KEY = "sunlink.web.baseUrl";

/**
 * Accepts only an origin: http(s)://host[:port]. No credentials, query, hash,
 * path or scheme other than http/https. Returns null for anything else.
 */
export function parseBaseUrl(value) {
  let raw = String(value ?? "").trim();
  if (!raw) return null;
  if (!/^https?:\/\//i.test(raw)) raw = `https://${raw}`;
  let url;
  try {
    url = new URL(raw);
  } catch {
    return null;
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") return null;
  if (url.username || url.password) return null;
  if (url.search || url.hash) return null;
  const path = url.pathname.replace(/\/+$/, "");
  if (path) return null;
  return `${url.protocol}//${url.host}`;
}

export function normalizeBaseUrl(value) {
  return parseBaseUrl(value) || "";
}

export function isValidBaseUrl(value) {
  return parseBaseUrl(value) !== null;
}

export function loadBaseUrl(storage) {
  const store = storage || (typeof localStorage === "undefined" ? null : localStorage);
  const saved = store?.getItem(STORAGE_KEY);
  return normalizeBaseUrl(saved) || DEFAULT_BASE_URL;
}

export function saveBaseUrl(value, storage) {
  const normalized = normalizeBaseUrl(value);
  if (!normalized) throw new Error("Invalid backend URL");
  const store = storage || (typeof localStorage === "undefined" ? null : localStorage);
  store?.setItem(STORAGE_KEY, normalized);
  return normalized;
}
