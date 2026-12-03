import { ApiClient } from "./api.js";
import { loadBaseUrl, saveBaseUrl } from "./config.js";
import { Dashboard } from "./dashboard.js";
import { applyWsFrame } from "./telemetry.js";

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
  onBaseUrlChange(url, key) {
    const normalized = saveBaseUrl(url);
    sessionStorage.setItem("sunlink.web.apiKey", key);
    client.apiKey = key;
    client.setBaseUrl(normalized);
    dashboard.setState({ baseUrl: normalized, apiKey: key });
    initialize();
  },
});

async function loadHistory() {
  const mine = generation;
  dashboard.setState({ history: null });
  try {
    const history = await client.getHistory(currentHistoryParameter, currentPeriod);
    if (mine === generation) dashboard.setState({ history });
  } catch (error) {
    if (mine === generation) {
      dashboard.setState({ history: null, error: `Історія недоступна: ${error.message}` });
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
    full: null, quality: null, history: null,
    transport: { state: "connecting" }, error: null,
  });
  try {
    [full, quality] = await Promise.all([client.getFull(), client.getQuality()]);
    if (mine !== generation) return;
    for (const frame of pendingFrames) full = applyWsFrame(full, frame);
    pendingFrames = [];
    dashboard.setState({ full, quality });
  } catch (error) {
    if (mine === generation) dashboard.setState({ error: `REST недоступний: ${error.message}` });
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
      dashboard.setState({ transport: state });
      if (state.state === "open") refreshQuality();
    },
  );
}

initialize();

window.addEventListener("beforeunload", () => client.stop());
