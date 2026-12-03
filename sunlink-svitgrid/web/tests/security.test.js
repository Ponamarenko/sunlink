import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { parseBaseUrl, isValidBaseUrl } from "../src/config.js";
import { ApiClient, toWsUrl } from "../src/api.js";
import { Dashboard, escapeHtml, nextTabIndex } from "../src/dashboard.js";

const evil = '<script>alert("x")</script><img src=x onerror=alert(1)>';

function fakeRoot() {
  return { innerHTML: "", querySelectorAll: () => [], querySelector: () => null };
}

test("external strings are escaped before entering DOM", () => {
  assert.ok(!escapeHtml(evil).includes("<script>"));
  assert.ok(escapeHtml(evil).includes("&lt;script&gt;"));

  const root = fakeRoot();
  const dashboard = new Dashboard(root, { baseUrl: "https://sunlink.pp.ua:9443" });
  dashboard.setState({
    full: {
      source: evil, timestamp: "2026-12-03T10:00:00Z", sequence: 2,
      categories: { pv: { total_power: { normalized_value: 100, confidence: "calculated" } } },
    },
    quality: { last_error: evil, stale: false },
    history: { parameter: evil, period: "24h", points: [], available_points: 0 },
    historyError: evil,
  });
  assert.ok(!root.innerHTML.includes("<script>"));
  assert.ok(!root.innerHTML.includes("<img"));
  assert.ok(root.innerHTML.includes("&lt;script&gt;"));
});

test("backend URL rejects credentials, query, hash and non-http schemes", () => {
  assert.equal(parseBaseUrl(""), null);
  assert.equal(parseBaseUrl("ftp://host:9443"), null);
  assert.equal(parseBaseUrl("https://user:pass@host:9443"), null);
  assert.equal(parseBaseUrl("https://host:9443/api?x=1"), null);
  assert.equal(parseBaseUrl("https://host:9443/#frag"), null);
  assert.equal(parseBaseUrl("https://host:9443/api"), null);
  assert.equal(parseBaseUrl("sunlink.pp.ua:9443"), "https://sunlink.pp.ua:9443");
  assert.equal(isValidBaseUrl("http://127.0.0.1:8800"), true);
  assert.equal(toWsUrl("http://127.0.0.1:8800"), "ws://127.0.0.1:8800/ws");
});

test("api key stays in header, never in URL or error text", async () => {
  const seen = [];
  const fetchImpl = async (url, options) => {
    seen.push({ url, headers: options.headers });
    return { ok: false, status: 500, json: async () => ({}) };
  };
  const client = new ApiClient("https://sunlink.pp.ua:9443", { fetchImpl, apiKey: "SECRET_KEY" });
  await assert.rejects(() => client.getFull(), (error) => !error.message.includes("SECRET_KEY"));
  assert.ok(!seen[0].url.includes("SECRET_KEY"));
  assert.equal(seen[0].headers["X-API-Key"], "SECRET_KEY");

  client.apiKey = "";
  await assert.rejects(() => client.getFull());
  assert.equal(seen[1].headers["X-API-Key"], undefined);
});

test("static build includes only app shell, styles and modules", () => {
  const html = readFileSync(new URL("../index.html", import.meta.url), "utf8");
  assert.ok(!/<script[^>]+src=["']https?:/i.test(html));
  assert.ok(!/<link[^>]+href=["']https?:/i.test(html));
  assert.ok(!/analytics|gtag|googletagmanager/i.test(html));
  const build = readFileSync(new URL("../scripts/build.js", import.meta.url), "utf8");
  assert.match(build, /index\.html/);
  assert.match(build, /styles\.css/);
  assert.match(build, /"src"/);
  assert.ok(!build.includes('"tests"'));
});

test("keyboard tab navigation cycles deterministically", () => {
  assert.equal(nextTabIndex("ArrowRight", 0, 4), 1);
  assert.equal(nextTabIndex("ArrowLeft", 0, 4), 3);
  assert.equal(nextTabIndex("Home", 2, 4), 0);
  assert.equal(nextTabIndex("End", 2, 4), 3);
  assert.equal(nextTabIndex("Enter", 2, 4), 2);
});
