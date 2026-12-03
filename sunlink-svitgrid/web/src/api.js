import { parseBaseUrl } from "./config.js";

export function toWsUrl(baseUrl) {
  const normalized = parseBaseUrl(baseUrl);
  if (!normalized) throw new Error("Invalid backend URL");
  const url = new URL(normalized);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  url.pathname = "/ws";
  url.search = "";
  url.hash = "";
  return url.toString();
}

export class ApiClient {
  constructor(baseUrl, options = {}) {
    this.baseUrl = parseBaseUrl(baseUrl) || "";
    this.apiKey = options.apiKey || "";
    const has = (key) => Object.prototype.hasOwnProperty.call(options, key);
    this.fetchImpl = has("fetchImpl")
      ? options.fetchImpl
      : (typeof fetch === "function" ? fetch : null);
    this.WebSocketImpl = has("websocketImpl")
      ? options.websocketImpl
      : (typeof WebSocket === "function" ? WebSocket : null);
    this.socket = null;
    this.reconnectTimer = null;
    this.reconnectDelayMs = 1000;
    this.stopped = false;
  }

  setBaseUrl(baseUrl) {
    this.baseUrl = parseBaseUrl(baseUrl) || "";
  }

  headers() {
    const headers = { Accept: "application/json" };
    if (this.apiKey) headers["X-API-Key"] = this.apiKey;
    return headers;
  }

  async request(path, signal) {
    if (!this.baseUrl) throw new Error("Backend URL is not configured");
    if (!this.fetchImpl) throw new Error("fetch is not available");
    const response = await this.fetchImpl(`${this.baseUrl}${path}`, {
      headers: this.headers(),
      signal,
    });
    if (!response.ok) {
      let detail = "";
      try {
        const body = await response.json();
        if (body && typeof body.detail === "string") detail = `: ${body.detail}`;
      } catch { /* non-JSON error body */ }
      throw new Error(`HTTP ${response.status} for ${path}${detail}`);
    }
    return response.json();
  }

  getHealth(signal) { return this.request("/api/health", signal); }
  getFull(signal) { return this.request("/api/telemetry/full", signal); }
  getQuality(signal) { return this.request("/api/telemetry/quality", signal); }
  getCatalog(signal) { return this.request("/api/telemetry/catalog", signal); }
  getStatus(signal) { return this.request("/status", signal); }

  getHistory(parameter, period = "24h", signal) {
    const query = new URLSearchParams({ parameter, period });
    return this.request(`/api/history/series?${query.toString()}`, signal);
  }

  connect(onMessage, onState) {
    this.stop();
    this.stopped = false;
    this.reconnectDelayMs = 1000;
    if (!this.baseUrl) {
      onState?.({ state: "unavailable", detail: "Backend URL не налаштовано" });
      return;
    }
    if (!this.WebSocketImpl) {
      onState?.({ state: "unavailable", detail: "WebSocket недоступний у цьому середовищі" });
      return;
    }
    const open = () => {
      if (this.stopped) return;
      onState?.({ state: "connecting" });
      let socket;
      try {
        socket = new this.WebSocketImpl(toWsUrl(this.baseUrl));
      } catch (error) {
        onState?.({ state: "unavailable", detail: error.message });
        return;
      }
      this.socket = socket;
      socket.onopen = () => {
        this.reconnectDelayMs = 1000;
        onState?.({ state: "open" });
      };
      socket.onmessage = (event) => {
        try {
          onMessage?.(JSON.parse(event.data));
        } catch (error) {
          onState?.({ state: "error", detail: `Invalid frame: ${error.message}` });
        }
      };
      socket.onerror = () => onState?.({ state: "error", detail: "WebSocket error" });
      socket.onclose = () => {
        this.socket = null;
        if (this.stopped) return;
        onState?.({ state: "reconnecting", detail: `Дані застаріли · повтор через ${Math.round(this.reconnectDelayMs / 1000)} с` });
        this.reconnectTimer = setTimeout(() => {
          this.reconnectTimer = null;
          open();
        }, this.reconnectDelayMs);
        this.reconnectDelayMs = Math.min(this.reconnectDelayMs * 2, 30000);
      };
    };
    open();
  }

  stop() {
    this.stopped = true;
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer);
    this.reconnectTimer = null;
    if (this.socket) {
      this.socket.onclose = null;
      this.socket.close();
      this.socket = null;
    }
  }
}
