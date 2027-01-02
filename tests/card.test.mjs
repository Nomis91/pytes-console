import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";

const source = readFileSync(new URL("../custom_components/pytes_console/www/pytes-battery-card.js", import.meta.url), "utf8");

test("dated cache gives way to live stack, comparison and selected module", async () => {
  let Card;
  const body = { addEventListener() {} };
  class HTMLElement {
    attachShadow() {
      this.shadowRoot = { querySelector: () => body };
    }
  }
  runInNewContext(source, {
    HTMLElement, window: {}, customElements: {
      get() {},
      define(name, constructor) { Card = constructor; },
    },
  });
  const card = new Card();
  const states = {};
  const entries = [];
  function sensor(key, state, attributes = {}) {
    const entity_id = "sensor.renamed_" + key;
    entries.push({ platform: "pytes_console", config_entry_id: "abc", unique_id: "abc_" + key, entity_id });
    states[entity_id] = { state, attributes };
  }
  sensor("communication_status", "disconnected", {
    cached: { timestamp: "2026-03-15T12:00:00Z", soc: 42, modules: 2 },
  });
  sensor("average_soc", "99");
  sensor("1_voltage", "unavailable");
  sensor("2_voltage", "unavailable");
  sensor("2_cell_01_voltage", "3333", { unit_of_measurement: "mV" });
  sensor("1_temperature", "19");
  sensor("2_temperature", "73.4", { unit_of_measurement: "°F" });
  sensor("usable_energy", "2450", { unit_of_measurement: "Wh" });
  sensor("time_to_limit", "2", { unit_of_measurement: "h" });
  sensor("alerts", "warning", { messages: ["<fault>"] });
  card.setConfig({ module: 2 });
  card.hass = { language: "en", entities: {}, states, callWS: async () => entries };
  await new Promise(resolve => setImmediate(resolve));
  assert.match(body.innerHTML, /Last known readings.*2026/);
  assert.match(body.innerHTML, /42.0 %/);
  assert.match(body.innerHTML, /&lt;fault&gt;/);
  assert.doesNotMatch(body.innerHTML, /99.0 %/);
  states["sensor.renamed_average_soc"].state = "61";
  states["sensor.renamed_2_voltage"].state = "52";
  states["sensor.renamed_communication_status"].state = "connected";
  card.render();
  assert.doesNotMatch(body.innerHTML, /Last known readings/);
  assert.match(body.innerHTML, /61.0 %/);
  assert.match(body.innerHTML, /2\.45 kWh/);
  assert.match(body.innerHTML, /120 min/);
  assert.match(body.innerHTML, /Δ 4.0 °C/);
  assert.match(body.innerHTML, /&lt;fault&gt;/);
  assert.match(body.innerHTML, /3\.333 V/);
});
