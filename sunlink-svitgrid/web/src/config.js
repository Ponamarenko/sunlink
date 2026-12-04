export const DEFAULT_BASE_URL = "https://sunlink.pp.ua:9443";
const STORAGE_KEY = "sunlink.web.baseUrl";

/**
 * Stage 86: the Web UI is served by the backend itself at /app, so the
 * default backend is the page's own origin. A URL saved by the user in
 * Settings still wins. Falls back to DEFAULT_BASE_URL only when there is no
 * usable location (file://, tests, non-http scheme).
 */
export function sameOriginBaseUrl(locationLike) {
  const loc = locationLike === undefined
    ? (typeof location === "undefined" ? null : location)
    : locationLike;
  if (!loc || typeof loc.origin !== "string") return null;
  if (loc.protocol !== "http:" && loc.protocol !== "https:") return null;
  // Opaque origins serialize as the string "null"; parseBaseUrl would happily
  // turn that into https://null, so reject it explicitly.
  if (!loc.origin || loc.origin === "null") return null;
  return parseBaseUrl(loc.origin);
}

export function defaultBaseUrl(locationLike) {
  return sameOriginBaseUrl(locationLike) || DEFAULT_BASE_URL;
}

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

export function loadBaseUrl(storage, locationLike) {
  const store = storage || (typeof localStorage === "undefined" ? null : localStorage);
  const saved = store?.getItem(STORAGE_KEY);
  return normalizeBaseUrl(saved) || defaultBaseUrl(locationLike);
}

export function saveBaseUrl(value, storage) {
  const normalized = normalizeBaseUrl(value);
  if (!normalized) throw new Error("Invalid backend URL");
  const store = storage || (typeof localStorage === "undefined" ? null : localStorage);
  store?.setItem(STORAGE_KEY, normalized);
  return normalized;
}
