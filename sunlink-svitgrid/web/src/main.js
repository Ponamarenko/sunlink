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

const dashboard = new Dashboard(root, {
  baseUrl,
  onPeriodChange(period) {
    currentPeriod = period;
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
  dashboard.setState({ history: null });
  try {
    const history = await client.getHistory("pv_total_power", currentPeriod);
    dashboard.setState({ history });
  } catch (error) {
    dashboard.setState({ history: null, error: `Історія недоступна: ${error.message}` });
  }
}

async function initialize() {
  client.stop();
  dashboard.setState({ full: null, quality: null, history: null, transport: { state: "connecting" }, error: null });
  try {
    [full, quality] = await Promise.all([client.getFull(), client.getQuality()]);
    dashboard.setState({ full, quality });
  } catch (error) {
    dashboard.setState({ error: `REST недоступний: ${error.message}` });
  }
  loadHistory();
  client.connect(
    (frame) => {
      full = applyWsFrame(full, frame);
      dashboard.setState({ full, error: null });
    },
    (state) => dashboard.setState({ transport: state }),
  );
}

initialize();

window.addEventListener("beforeunload", () => client.stop());
