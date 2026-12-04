import test from "node:test";
import assert from "node:assert/strict";
import { ApiClient, toWsUrl } from "../src/api.js";
import { DEFAULT_BASE_URL, normalizeBaseUrl, loadBaseUrl, saveBaseUrl, sameOriginBaseUrl } from "../src/config.js";

test("https base becomes wss /ws", () => {
  assert.equal(toWsUrl("https://sunlink.pp.ua:9443"), "wss://sunlink.pp.ua:9443/ws");
  assert.equal(toWsUrl("http://127.0.0.1:8800"), "ws://127.0.0.1:8800/ws");
});

test("config normalizes and persists base URL without secrets", () => {
  const store = new Map();
  const storage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) };
  assert.equal(normalizeBaseUrl("sunlink.pp.ua:9443/"), "https://sunlink.pp.ua:9443");
  assert.equal(saveBaseUrl("http://127.0.0.1:8800", storage), "http://127.0.0.1:8800");
  assert.equal(loadBaseUrl(storage), "http://127.0.0.1:8800");
});

test("REST request uses existing endpoints and optional API key", async () => {
  const calls = [];
  const fetchImpl = async (url, options) => {
    calls.push({ url, headers: options.headers });
    return { ok: true, json: async () => ({ ok: true }) };
  };
  const client = new ApiClient("https://sunlink.pp.ua:9443", { fetchImpl, apiKey: "test-key" });
  await client.getFull();
  await client.getHistory("pv_total_power", "24h");
  assert.equal(calls[0].url, "https://sunlink.pp.ua:9443/api/telemetry/full");
  assert.equal(calls[1].url, "https://sunlink.pp.ua:9443/api/history/series?parameter=pv_total_power&period=24h");
  assert.equal(calls[0].headers["X-API-Key"], "test-key");
});

test("connect uses only the shared WebSocket endpoint", () => {
  const opened = [];
  class FakeSocket {
    constructor(url) { opened.push(url); this.closed = false; }
    close() { this.closed = true; }
  }
  const client = new ApiClient("https://sunlink.pp.ua:9443", { websocketImpl: FakeSocket });
  const states = [];
  client.connect(() => {}, (state) => states.push(state.state));
  assert.deepEqual(opened, ["wss://sunlink.pp.ua:9443/ws"]);
  assert.deepEqual(states, ["connecting"]);
  assert.equal(client.socket.closed, false);
  client.stop();
  assert.equal(client.socket, null);
  assert.equal(opened.length, 1);
});

test("missing WebSocket implementation is reported, not faked", () => {
  const states = [];
  const client = new ApiClient("https://sunlink.pp.ua:9443", { websocketImpl: null });
  client.connect(() => {}, (state) => states.push(state));
  assert.equal(states[0].state, "unavailable");
});

test("Stage 86: default backend is the page origin when served same-origin", () => {
  const https = { protocol: "https:", origin: "https://sunlink.pp.ua:9443" };
  const http = { protocol: "http:", origin: "http://192.168.25.20:8800" };
  assert.equal(loadBaseUrl(null, https), "https://sunlink.pp.ua:9443");
  assert.equal(loadBaseUrl(null, http), "http://192.168.25.20:8800");
  assert.equal(toWsUrl(loadBaseUrl(null, https)), "wss://sunlink.pp.ua:9443/ws");
  assert.equal(toWsUrl(loadBaseUrl(null, http)), "ws://192.168.25.20:8800/ws");
});

test("Stage 86: a saved backend URL wins over the page origin", () => {
  const store = new Map();
  const storage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) };
  saveBaseUrl("https://other.example:9443", storage);
  assert.equal(loadBaseUrl(storage, { protocol: "https:", origin: "https://sunlink.pp.ua:9443" }), "https://other.example:9443");
});

test("Stage 86: non-http origins (file://, opaque) fall back to the public default", () => {
  assert.equal(sameOriginBaseUrl({ protocol: "file:", origin: "null" }), null);
  assert.equal(sameOriginBaseUrl({ protocol: "https:", origin: "null" }), null);
  assert.equal(sameOriginBaseUrl(null), null);
  assert.equal(loadBaseUrl(null, { protocol: "file:", origin: "null" }), DEFAULT_BASE_URL);
});

test("Stage 88: browser fetch is bound to globalThis (no 'does not implement interface Window')", async () => {
  // Emulate browser semantics: fetch is a Window method that rejects any other `this`.
  // In a browser `window === globalThis`; fetch requires exactly that receiver.
  const original = globalThis.fetch;
  globalThis.fetch = function () {
    if (this !== globalThis && this !== undefined) {
      throw new TypeError("'fetch' called on an object that does not implement interface Window.");
    }
    return Promise.resolve({ ok: true, json: async () => ({ status: "ok", auth_enabled: false }) });
  };
  try {
    const client = new ApiClient("https://x.example", {});
    const health = await client.getHealth();
    assert.equal(health.status, "ok");
    assert.equal(health.auth_enabled, false);
    // The stored reference must not be the raw function (raw would throw above).
    assert.notEqual(client.fetchImpl, original === globalThis.fetch ? null : globalThis.fetch);
  } finally {
    globalThis.fetch = original;
  }
});

test("Stage 88: injected fetch mock is used as-is (not rebound)", async () => {
  let seenThis = "unset";
  const mock = async function (url) { seenThis = this; return { ok: true, json: async () => ({ ok: true, url }) }; };
  const client = new ApiClient("https://x.example", { fetchImpl: mock });
  assert.equal(client.fetchImpl, mock);
  const body = await client.getHealth();
  assert.equal(body.ok, true);
  // Existing tests call mocks as `this.fetchImpl(...)`, so `this` is the client; keep that contract.
  assert.equal(seenThis, client);
});
