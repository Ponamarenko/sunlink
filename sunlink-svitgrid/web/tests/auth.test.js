import test from "node:test";
import assert from "node:assert/strict";
import { ApiClient } from "../src/api.js";

const ticketResponse = {
  ok: true,
  json: async () => ({
    ticket: "short-lived-ticket",
    subprotocol: "sunlink-ticket.short-lived-ticket",
    expires_in: 30,
    auth_enabled: true,
  }),
};

test("REST sends X-API-Key only as a header", async () => {
  const calls = [];
  const fetchImpl = async (url, options) => {
    calls.push({ url, headers: options.headers, method: options.method });
    return { ok: true, json: async () => ({ status: "ok" }) };
  };
  const client = new ApiClient("https://sunlink.pp.ua:9443", { fetchImpl, apiKey: "SECRET" });
  await client.getFull();
  assert.equal(calls[0].headers["X-API-Key"], "SECRET");
  assert.ok(!calls[0].url.includes("SECRET"));
  assert.equal(calls[0].method, "GET");
});

test("WS obtains a one-time ticket and passes it as a subprotocol, never in URL", () => {
  const calls = [];
  let socket;
  class FakeSocket {
    constructor(url, protocols) { this.url = url; this.protocols = protocols; socket = this; }
    close() {}
  }
  const fetchImpl = async (url, options) => {
    calls.push({ url, method: options.method });
    return ticketResponse;
  };
  const client = new ApiClient("https://sunlink.pp.ua:9443", {
    fetchImpl, websocketImpl: FakeSocket, apiKey: "SECRET",
  });
  client.connect(() => {}, () => {});
  return new Promise((resolve) => setImmediate(() => {
    assert.equal(calls[0].url, "https://sunlink.pp.ua:9443/api/auth/ws-ticket");
    assert.equal(calls[0].method, "POST");
    assert.equal(socket.url, "wss://sunlink.pp.ua:9443/ws");
    assert.deepEqual(socket.protocols, ["sunlink-ticket.short-lived-ticket"]);
    assert.ok(!socket.url.includes("SECRET"));
    assert.ok(!socket.url.includes("ticket"));
    client.stop();
    resolve();
  }));
});

test("401/403 produce a clear auth error with status, no secret in message", async () => {
  const fetchImpl = async () => ({
    ok: false, status: 401,
    json: async () => ({ detail: "Invalid or missing API key" }),
  });
  const client = new ApiClient("https://sunlink.pp.ua:9443", { fetchImpl, apiKey: "SECRET" });
  await assert.rejects(() => client.getFull(), (error) => {
    assert.equal(error.status, 401);
    assert.ok(!error.message.includes("SECRET"));
    return true;
  });
});

test("missing WS ticket reports unauthorized and does not open socket", () => {
  const fetchImpl = async () => ({
    ok: false, status: 403, json: async () => ({ detail: "Forbidden" }),
  });
  let opened = false;
  class FakeSocket { constructor() { opened = true; } close() {} }
  const states = [];
  const client = new ApiClient("https://sunlink.pp.ua:9443", {
    fetchImpl, websocketImpl: FakeSocket, apiKey: "SECRET",
  });
  client.connect(() => {}, (state) => states.push(state));
  return new Promise((resolve) => setImmediate(() => {
    assert.equal(opened, false);
    assert.ok(states.some((state) => state.state === "unauthorized"));
    client.stop();
    resolve();
  }));
});

test("clearing API key removes it from subsequent REST requests", async () => {
  const headers = [];
  const fetchImpl = async (url, options) => {
    headers.push(options.headers);
    return { ok: true, json: async () => ({}) };
  };
  const client = new ApiClient("https://sunlink.pp.ua:9443", { fetchImpl, apiKey: "SECRET" });
  await client.getFull();
  client.apiKey = "";
  await client.getFull();
  assert.equal(headers[0]["X-API-Key"], "SECRET");
  assert.equal(headers[1]["X-API-Key"], undefined);
});
