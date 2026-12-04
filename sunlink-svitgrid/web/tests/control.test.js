import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  CONTROL_CAPABILITIES, CONTROL_CONFIDENCE_LEVELS, confidenceCounts, canExecute,
} from "../src/control.js";
import { Dashboard } from "../src/dashboard.js";

const root = () => ({ innerHTML: "", querySelectorAll: () => [], querySelector: () => null });

test("Stage 93: 11 capabilities, zero confirmed for AM3", () => {
  assert.equal(CONTROL_CAPABILITIES.length, 11);
  const counts = confidenceCounts();
  assert.equal(counts.CONFIRMED_MODEL, 0);
  assert.equal(counts.CONFIRMED_FAMILY, 0);
  assert.equal(counts.INDEPENDENT_SOURCE, 3);
  assert.equal(counts.CONFLICT, 5);
  assert.equal(counts.UNKNOWN, 3);
  assert.equal(CONTROL_CONFIDENCE_LEVELS.length, 5);
  assert.equal(canExecute(), false);
});

test("Stage 93: SOC@256 vs SOC@268 conflict is preserved", () => {
  const a = CONTROL_CAPABILITIES.find((c) => c.id === "tou.power_1_or_soc_legacy");
  const b = CONTROL_CAPABILITIES.find((c) => c.id === "tou.soc_1");
  assert.equal(a.address, 256);
  assert.equal(b.address, 268);
  assert.equal(a.confidence, "CONFLICT");
  assert.equal(a.risk, "critical");
  assert.equal(b.confidence, "INDEPENDENT_SOURCE");
});

test("Stage 93: Web Control tab is view-only", () => {
  const element = root();
  const dashboard = new Dashboard(element, {});
  dashboard.setState({ tab: "control" });
  const html = element.innerHTML;
  assert.match(html, /Control/);
  assert.match(html, /Запис заборонено/);
  assert.match(html, /FC06/);
  assert.match(html, /CONFLICT/);
  assert.doesNotMatch(html, /data-action="execute"|onclick|disabled=false/i);
});

test("Stage 93: Web and Android capability matrix is identical", () => {
  const kotlin = readFileSync(new URL("../../app/src/main/java/com/sunlink/svitgrid/ui/redesign/ControlCatalog.kt", import.meta.url), "utf8");
  for (const cap of CONTROL_CAPABILITIES) {
    assert.ok(kotlin.includes(`"${cap.id}"`), `missing Android capability ${cap.id}`);
    assert.ok(kotlin.includes(cap.confidence), `missing confidence ${cap.confidence}`);
    assert.ok(kotlin.includes(cap.address.toString()), `missing address ${cap.address}`);
  }
});

test("Stage 93: no write API call in web bundle sources", () => {
  for (const file of ["src/control.js", "src/dashboard.js", "src/api.js"]) {
    const source = readFileSync(new URL(`../${file}`, import.meta.url), "utf8");
    assert.doesNotMatch(source, /FC06\s*\(|write_register|\/api\/control\/execute/i, file);
  }
});
