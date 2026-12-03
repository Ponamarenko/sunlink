import { ApiClient } from "./api.js";
import { loadBaseUrl, saveBaseUrl, parseBaseUrl } from "./config.js";
import { Dashboard } from "./dashboard.js";
import { applyWsFrame } from "./telemetry.js";
import { toCsv } from "./history.js";

const root = document.getElementById("app");
const baseUrl = loadBaseUrl();
const apiKey = sessionStorage.getItem("sunlink.web.apiKey") || "";
const client = new ApiClient(baseUrl, { apiKey });

let full = null;
let quality = null;
let currentPeriod = "24h";
let currentHistoryParameter = "pv_total_power";
let pendingFrames = [];
let generation = 0;

const dashboard = new Dashboard(root, {
  baseUrl,
  onPeriodChange(period) {
    currentPeriod = period;
    loadHistory();
  },
  onHistoryParameterChange(parameter) {
    currentHistoryParameter = parameter;
    loadHistory();
  },
  async onTestConnection(url, key) {
    const normalized = parseBaseUrl(url);
    if (!normalized) {
      dashboard.setState({ error: "Некоректна backend URL" });
      return;
    }
    const probe = new ApiClient(normalized, { apiKey: key });
    try {
      const health = await probe.getHealth();
      dashboard.setState({
        error: health.auth_enabled && !key ? "Backend вимагає API key" : null,
        quality: { ...(dashboard.state.quality || {}), connection_status: health.connection_status },
      });
      probe.stop();
    } catch (error) {
      probe.stop();
      dashboard.setState({
        error: error.status === 401 || error.status === 403
          ? "Неправильний API key"
          : `Перевірка не вдалася: ${error.message}`,
      });
    }
  },
  onExportCsv(history, parameter, period) {
    if (!history) return;
    const blob = new Blob([toCsv(history)], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `sunlink-${parameter}-${period}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  },
  onBaseUrlChange(url, key) {
    let normalized;
    try {
      normalized = saveBaseUrl(url);
    } catch (error) {
      dashboard.setState({ error: error.message });
      return;
    }
    if (key) sessionStorage.setItem("sunlink.web.apiKey", key);
    else sessionStorage.removeItem("sunlink.web.apiKey");
    client.apiKey = key || "";
    client.setBaseUrl(normalized);
    dashboard.setState({ baseUrl: normalized, apiKey: client.apiKey, error: null });
    initialize();
  },
});

async function loadHistory() {
  const mine = generation;
  dashboard.setState({ history: null, historyError: null });
  try {
    const history = await client.getHistory(currentHistoryParameter, currentPeriod);
    if (mine === generation) dashboard.setState({ history, historyError: null });
  } catch (error) {
    if (mine === generation) {
      dashboard.setState({ history: null, historyError: error.message });
    }
  }
}

async function refreshQuality() {
  try {
    const fresh = await client.getQuality();
    quality = fresh;
    dashboard.setState({ quality });
  } catch {
    // Quality is diagnostic-only; keep the previous snapshot.
  }
}

async function initialize() {
  generation += 1;
  const mine = generation;
  client.stop();
  pendingFrames = [];
  full = null;
  quality = null;
  dashboard.setState({
    full: null, quality: null, history: null, historyError: null,
    transport: { state: "connecting" }, error: null,
  });
  try {
    [full, quality] = await Promise.all([client.getFull(), client.getQuality()]);
    if (mine !== generation) return;
    for (const frame of pendingFrames) full = applyWsFrame(full, frame);
    pendingFrames = [];
    dashboard.setState({ full, quality });
  } catch (error) {
    if (mine !== generation) return;
    const authError = error.status === 401 || error.status === 403;
    dashboard.setState({
      error: authError ? "Неправильний API key" : `REST недоступний: ${error.message}`,
    });
    return; // do not open a WS without a successful authenticated REST load
  }
  loadHistory();
  client.connect(
    (frame) => {
      if (mine !== generation) return;
      if (!full) {
        pendingFrames.push(frame);
        return;
      }
      full = applyWsFrame(full, frame);
      dashboard.setState({ full, error: null });
    },
    (state) => {
      if (mine !== generation) return;
      dashboard.setState({
        transport: state,
        error: state.state === "unauthorized" ? state.detail : dashboard.state.error,
      });
      if (state.state === "open") refreshQuality();
    },
  );
}

initialize();

window.addEventListener("beforeunload", () => client.stop());
