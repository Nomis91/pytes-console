/* Pytes E-BOX Monitor · bundled Home Assistant dashboard card. */
if (!customElements.get("pytes-battery-card")) {
  const registryCache = new WeakMap();
  const scale = new Map([
    ["mV", 0.001], ["kV", 1000], ["mA", 0.001], ["kA", 1000],
    ["mW", 0.001], ["kW", 1000], ["MW", 1000000],
    ["Wh", 0.001], ["MWh", 1000], ["h", 60], ["s", 1/60], ["d", 1440],
  ]);
  const escapeText = (value) => String(value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);

  // The display registry omits unique IDs. Fetch the full registry once per
  // revision and keep only the mapping needed by the Pytes cards on this page.
  function registryFor(hass) {
    const revision = hass.entities || hass.connection;
    if (!registryCache.has(revision)) {
      const request = hass.callWS({ type: "config/entity_registry/list" }).then((entries) => {
        const consoles = new Map();
        for (const { platform, config_entry_id: id, unique_id, entity_id, disabled_by } of entries) {
          if (platform !== "pytes_console" || disabled_by || !id ||
              !entity_id.startsWith("sensor.") || !unique_id?.startsWith(id + "_")) continue;
          if (!consoles.has(id)) consoles.set(id, { sensors: {}, modules: new Map() });
          const group = consoles.get(id);
          const key = unique_id.slice(id.length + 1);
          const match = /^(\d+)_(.+)$/.exec(key);
          if (!match) {
            group.sensors[key] = entity_id;
            continue;
          }
          const number = Number(match[1]);
          if (!group.modules.has(number)) group.modules.set(number, {});
          group.modules.get(number)[match[2]] = entity_id;
        }
        return consoles;
      }).catch((error) => {
        registryCache.delete(revision);
        throw error;
      });
      registryCache.set(revision, request);
    }
    return registryCache.get(revision);
  }

  const styles = `
    :host {display:block; min-width:0; color:var(--primary-text-color)}
    ha-card {padding:18px 20px; container-type:inline-size; overflow:hidden}
    * {box-sizing:border-box}
    button {font:inherit; color:inherit; background:none; border:0; padding:0; cursor:pointer}
    button:focus-visible {outline:2px solid var(--primary-color); outline-offset:2px}
    .head,.line,.foot,.axis,.label {display:flex; align-items:center; justify-content:space-between; gap:8px}
    .head {font-size:16px; font-weight:600; flex-wrap:wrap}
    .muted,.label,.axis {color:var(--secondary-text-color); font-size:13px}
    .stack {margin:5px 0 14px; line-height:1.55}
    .overview {display:grid; grid-template-columns:repeat(auto-fit,minmax(min(118px,100%),1fr));
        gap:10px; padding:12px; border-radius:12px; background:var(--secondary-background-color)}
    .overview strong {display:block; font-size:17px; font-variant-numeric:tabular-nums}
    .comparison {display:grid; grid-template-columns:auto 1fr 1fr 1fr; gap:6px; align-items:center;
        width:100%; min-height:36px; text-align:right; font-size:13px; font-variant-numeric:tabular-nums}
    .comparison span:first-child {text-align:left}
    .comparison[aria-pressed=true] {color:var(--primary-color); font-weight:700}
    .comparison .track {margin:4px 0; height:4px}
    .messages {overflow-wrap:anywhere; margin:8px 0; padding-left:20px}
    nav {display:flex; gap:5px; background:var(--secondary-background-color); padding:4px;
         border-radius:13px; overflow-x:auto; margin:0 0 16px}
    nav button {flex:1 0 auto; border-radius:10px; padding:9px 10px; font-size:13px; font-weight:500}
    nav button[aria-pressed=true] {background:var(--ha-card-background,var(--card-background-color));
        box-shadow:0 1px 5px #0002; color:var(--primary-text-color); font-weight:700}
    .metrics {display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:15px 20px}
    .value {display:block; text-align:left; font-size:clamp(21px,7cqw,30px); line-height:1.35;
        font-weight:600; font-variant-numeric:tabular-nums; margin-top:4px}
    .track {height:6px; border-radius:8px; overflow:hidden; background:var(--divider-color);
        margin:10px 0 2px}
    .track div {height:100%; background:currentColor; border-radius:inherit}
    .power {margin-top:7px; color:var(--secondary-text-color); font-size:14px}
    .good {color:var(--success-color,#169b62)}
    .warn {color:var(--warning-color,#dc8b16)}
    .bad {color:var(--error-color,#d64242)}
    .line {border-top:1px solid var(--divider-color); padding-top:16px; margin:16px 0 12px;
        font-size:16px; font-weight:600; flex-wrap:wrap}
    .chip {border-radius:16px; padding:4px 9px; font-size:12px; font-weight:500;
        background:color-mix(in srgb,currentColor 11%,transparent)}
    .plot {display:grid; grid-template-columns:repeat(var(--count),minmax(0,1fr)); gap:3px;
        align-items:end; height:98px; background:repeating-linear-gradient(to top,
        var(--divider-color) 0 1px, transparent 1px 25%); margin:0 0 6px}
    .cell {display:flex; height:100%; min-width:0; align-items:end; justify-content:center;
        border-bottom:2px solid transparent; position:relative}
    .cell i {display:block; width:82%; max-width:32px; border-radius:3px 3px 0 0;
        background:var(--pytes-bar,#169b79)}
    .cell.high i {background:var(--warning-color,#d99a25)}
    .cell.low i {background:var(--info-color,#438fce)}
    .cell[aria-pressed=true] {border-bottom-color:currentColor}
    .cell:hover i,.cell[aria-pressed=true] i {box-shadow:inset 0 0 0 2px currentColor}
    .indices {display:grid; grid-template-columns:repeat(var(--count),minmax(0,1fr));
        gap:3px; text-align:center; font-size:11px; color:var(--secondary-text-color)}
    .axis {margin:10px 0 6px; flex-wrap:wrap; font-variant-numeric:tabular-nums}
    .detail {font-size:14px; font-weight:600; margin:8px 0 0}
    .foot {justify-content:flex-start; flex-wrap:wrap; gap:6px; margin-top:15px}
    .notice {padding:12px 0; color:var(--secondary-text-color)}
    @container (max-width:330px) {
      nav button {padding:8px 6px; font-size:12px}
      .metrics {column-gap:10px}
      .label,.axis {font-size:12px}
      .line {font-size:15px}
      .indices {font-size:10px}
    }
  `;

  class PytesBatteryCard extends HTMLElement {
    static getStubConfig() { return { type: "custom:pytes-battery-card" }; }
    static getConfigForm() {
      return { schema: [
        { name: "title", selector: { text: {} } },
        { name: "entity", selector: { entity: { filter: { integration: "pytes_console", domain: "sensor" } } } },
        { name: "module", selector: { number: { min: 1, max: 16, mode: "box", step: 1 } } },
      ] };
    }

    constructor() {
      super();
      this.attachShadow({ mode: "open" });
      this.shadowRoot.innerHTML = `<style>${styles}</style><ha-card><main></main></ha-card>`;
      this.body = this.shadowRoot.querySelector("main");
      this.body.addEventListener("click", (event) => {
        const target = event.target.closest("button");
        if (!target) return;
        if (target.dataset.entity) {
          this.dispatchEvent(new CustomEvent("hass-more-info", {
            bubbles: true, composed: true, detail: { entityId: target.dataset.entity },
          }));
          return;
        }
        if (target.dataset.module) {
          this.module = Number(target.dataset.module);
          this.cell = null;
        } else if (target.dataset.cell) {
          this.cell = Number(target.dataset.cell);
        } else if (target.dataset.retry) {
          this.lookup = null;
          this.hass = this.current;
          return;
        }
        this.render();
      });
    }

    setConfig(config) {
      if (config.module != null && (!Number.isInteger(config.module) ||
          config.module < 1 || config.module > 16)) throw new Error("Modul / Module: 1–16");
      this.config = config;
      this.module = config.module;
      this.cell = null;
      this.render();
    }

    getCardSize() { return 14 + (this.moduleCount || 0); }
    getGridOptions() { return { columns: 12, rows: "auto", min_columns: 6 }; }

    set hass(hass) {
      const before = this.current;
      this.current = hass;
      const lookup = registryFor(hass);
      if (this.lookup !== lookup) {
        this.lookup = lookup;
        lookup.then((groups) => {
          if (this.lookup !== lookup) return;
          this.groups = groups;
          this.render();
        }).catch(() => {
          if (this.lookup === lookup) {
            this.body.innerHTML = `<button data-retry="1" class="notice">${this.de
              ? "Pytes-Sensoren erneut laden" : "Reload Pytes sensors"}</button>`;
          }
        });
        return;
      }
      if (!before || before.language !== hass.language || before.locale !== hass.locale ||
          this.sources?.some((id) => hass.states[id] !== before.states[id])) {
        if (this.frame == null) {
          this.frame = requestAnimationFrame(() => {
            this.frame = null;
            this.render();
          });
        }
      }
    }

    get de() { return this.current?.language?.startsWith("de"); }

    render() {
      if (!this.config || !this.current || !this.groups) return;
      const hass = this.current;
      const config = this.config;
      const t = (de, en) => this.de ? de : en;
      const group = config.entity
        ? [...this.groups.values()].find((g) =>
            [g.sensors, ...g.modules.values()].some((obj) => Object.values(obj).includes(config.entity)))
        : [...this.groups.values()].find((g) => Object.values(g.sensors).some((id) => hass.states[id]));
      if (!group) {
        this.body.textContent = t("Keine passende Pytes-Konsole gefunden.", "No matching Pytes console found.");
        this.sources = [...this.groups.values()].flatMap((g) => Object.values(g.sensors));
        return;
      }
      const stack = group.sensors;
      const numbers = [...group.modules.keys()].sort((a,b) => a-b);
      this.moduleCount = numbers.length;
      this.sources = [...Object.values(stack), ...numbers.flatMap((n) => {
        const module = group.modules.get(n);
        return [module.voltage, module.soc, module.temperature, module.current, module.status];
      })];
      const state = (id) => hass.states[id]?.state;
      const number = (id) => {
        const raw = state(id);
        if (raw == null || !raw.trim() || !Number.isFinite(Number(raw))) return null;
        const unit = hass.states[id].attributes.unit_of_measurement;
        if (unit === "°F") return (Number(raw) - 32) / 1.8;
        if (unit === "K") return Number(raw) - 273.15;
        return Number(raw) * (scale.get(unit) ?? 1);
      };
      if (this.module == null) this.module = numbers.find((n) =>
        number(group.modules.get(n).voltage) !== null) ?? numbers[0];
      const fields = group.modules.get(this.module);
      const format = (value, digits, unit) => value == null ? "—" :
        value.toLocaleString(hass.locale?.language || hass.language, {
          minimumFractionDigits: digits, maximumFractionDigits: digits,
        }) + " " + unit;
      const chip = (label, tone = "") => `<span class="chip ${tone}">${escapeText(label)}</span>`;
      const communication = state(stack.communication_status);
      const connected = communication === "connected";
      const { phase, cached, sample_time } = hass.states[stack.communication_status]?.attributes ?? {};
      const date = (iso) => {
        const stamp = new Date(iso);
        return iso && Number.isFinite(stamp.getTime()) ? stamp.toLocaleString(hass.language) : "";
      };
      const heading = `<div class="head"><span>${escapeText(config.title || "Pytes E-BOX")}</span>
        ${chip(connected ? t("Verbunden","Connected") : communication === "degraded"
          ? t("Eingeschränkt","Degraded") : t("Offline","Offline"),
          connected ? "good" : communication === "degraded" ? "warn" : "bad")}</div>`;
      const item = (label, value) => `<div><span class="muted">${label}</span><strong>${escapeText(value)}</strong></div>`;
      const alerts = hass.states[stack.alerts];
      const messages = alerts?.attributes.messages;
      const tone = alerts?.state === "critical" ? "bad" : alerts?.state === "warning" ? "warn" : "";
      const notices = Array.isArray(messages) && messages.length ? `<ul class="messages ${tone}">${messages.map(message => `<li>${escapeText(message)}</li>`).join("")}</ul>`
          : tone ? chip(t("Warnung","Warning"),tone) : "";
      if (phase === "offline" || (!connected && communication !== "degraded")) {
        this.body.innerHTML = heading + (date(cached?.timestamp) ? `<div class="stack warn">${t("Letzte bekannte Werte","Last known readings")} · ${date(cached.timestamp)}</div>
          <div class="overview">${item("SOC",format(cached.soc,1,"%"))}
          ${item(t("Spannung","Voltage"),format(cached.voltage,2,"V"))}
          ${item(t("Leistung","Power"),format(cached.power,0,"W"))}
          ${item(t("Module","Modules"),cached.modules ?? "—")}</div>`
          : `<div class="notice">${t("Keine aktuellen Werte.", "No current readings.")}</div>`) + notices;
        return;
      }
      const phaseLabel = {overview:t("Übersicht","Overview"),complete:t("Vollständig","Complete"),
        partial:t("Unvollständig","Partial"),fallback:t("Ersatzabfrage","Fallback"),offline:"Offline"}[phase];
      const header = heading + `
        <div class="stack muted">${[phaseLabel, date(sample_time)].filter(Boolean).join(" · ")}</div>
        <div class="overview">
          ${item("SOC",format(number(stack.average_soc),1,"%"))}
          ${item("SOH",format(number(stack.average_soh),1,"%"))}
          ${item(t("Spannung","Voltage"),format(number(stack.average_voltage),2,"V"))}
          ${item(t("Gesamtstrom","Total current"),format(number(stack.total_current),2,"A"))}
          ${item(t("Leistung","Power"),format(number(stack.total_power),0,"W"))}
          ${item(t("Nutzbar","Usable"),format(number(stack.usable_energy),2,"kWh"))}
          ${item(t("Frei","Free"),format(number(stack.free_energy),2,"kWh"))}
          ${item(t("Bis zur Grenze","Time to limit"),format(number(stack.time_to_limit),0,"min"))}
          ${item(t("Zustand","Health"),format(number(stack.health_score),0,"%"))}
          ${item(t("Verbindung","Link quality"),format(number(stack.link_quality),0,"%"))}
        </div>
        ${notices}
        ${numbers.length > 1 ? this.comparison(group.modules, numbers, number, format, t) : ""}
        <nav aria-label="${t("Modulauswahl","Choose module")}">${numbers.map((n) =>
          `<button data-module="${n}" aria-pressed="${this.module===n}">${t("Modul","Module")} ${n}</button>`
        ).join("")}</nav>`;
      if (!fields || number(fields.voltage) == null) {
        this.body.innerHTML = header + `<div class="notice">${t("Keine aktuellen Modulwerte.", "No current module readings.")}</div>`;
        return;
      }
      this.sources.push(...Object.values(fields));
      const soc = number(fields.soc);
      const amps = number(fields.current);
      const metric = (label, key, digits, unit, tone = "") => `<div>
        <div class="label">${label}</div>
        <button class="value ${tone}" data-entity="${escapeText(fields[key] || "")}">${escapeText(format(number(fields[key]),digits,unit))}</button>
        ${key === "soc" && soc !== null ? `<div class="track ${tone}"><div style="width:${Math.min(100,Math.max(0,soc))}%"></div></div>` : ""}
      </div>`;
      const flag = (key, name) => {
        const raw = state(fields[key])?.trim().toUpperCase();
        if (raw === "ON") return chip(name + t(" freigegeben"," enabled"),"good");
        if (raw === "OFF") return chip(name + t(" gesperrt"," disabled"),"warn");
        return "";
      };
      const mode = {charge:t("Lädt","Charging"),dischg:t("Entlädt","Discharging"),
        discharge:t("Entlädt","Discharging"),idle:t("Ruht","Idle"),standby:"Standby",sleep:t("Ruht","Sleep")};
      const status = state(fields.status);
      const focus = this.shadowRoot.activeElement?.dataset;
      const selected = focus && Object.entries(focus)[0];
      this.body.innerHTML = header + `
        <div class="metrics">
          ${metric(t("Ladezustand","Charge level"),"soc",1,"%",soc == null ? "" : soc < 10 ? "warn" : "good")}
          ${metric(t("Modulspannung","Module voltage"),"voltage",2,"V")}
          ${metric(amps < 0 ? t("Entladestrom","Discharge current") : amps > 0 ? t("Ladestrom","Charge current") : t("Strom","Current"),"current",2,"A",amps > 0 ? "good" : "")}
          ${metric(t("Temperatur","Temperature"),"temperature",1,"°C")}
        </div>
        <div class="power">${format(number(fields.power),0,"W")}</div>
        ${this.chart(fields, number, format, t, chip)}
        <div class="foot">
          ${status && !["unknown","unavailable"].includes(status)
            ? chip(mode[status.toLowerCase()] ?? status, status.toLowerCase() === "syserror" ? "bad" : "") : ""}
          ${flag("charge_mos_status",t("Laden","Charge"))}
          ${flag("discharge_mos_status",t("Entladen","Discharge"))}
          ${state(stack.module_deviations)==="deviation" ? chip(t("Modulabweichung","Module deviation"),"warn") : ""}
        </div>`;
      if (selected) {
        const [key, value] = selected;
        const target = [...this.body.querySelectorAll("button")].find((button) => button.dataset[key] === value);
        target?.focus({preventScroll:true});
      }
    }

    comparison(modules, numbers, number, format, t) {
      const unit = "°C";
      const values = numbers.map(n => number(modules.get(n).temperature)).filter(v => v !== null);
      const low = Math.min(...values);
      const high = Math.max(...values);
      return `<div class="line">${t("Modulvergleich","Module comparison")}
          ${values.length > 1 ? `<span class="muted">Δ ${escapeText(format(high-low,1,unit))}</span>` : ""}</div>
        <div class="comparison muted"><span>${t("Modul","Module")}</span><span>SOC</span>
          <span>${t("Strom","Current")}</span><span>Temp.</span></div>
        ${numbers.map(n => {
          const module = modules.get(n);
          const temp = number(module.temperature);
          const position = temp === null ? 0 : high === low ? 50 : 5 + 95*(temp-low)/(high-low);
          const warning = this.current.states[module.status]?.state.toLowerCase() === "syserror";
          return `<button class="comparison" data-module="${n}" aria-pressed="${this.module===n}">
            <span>${n}${warning ? '<b class="bad"> !</b>' : ""}</span>
            <span>${format(number(module.soc),1,"%")}</span><span>${format(number(module.current),2,"A")}</span>
            <span>${escapeText(format(temp,1,unit))}<div class="track"><div style="width:${position}%"></div></div></span>
          </button>`;
        }).join("")}`;
    }

    chart(fields, number, format, t, chip) {
      const indices = Object.keys(fields).filter((key) => /^cell_\d{2}_voltage$/.test(key))
        .map((key) => Number(key.slice(5,7)));
      const count = Math.max(16, ...indices);
      const cells = Array.from({length:count}, (_,i) =>
        number(fields["cell_" + String(i+1).padStart(2,"0") + "_voltage"]));
      const volts = cells.filter((v) => v !== null);
      const title = t("Zellspannungen","Cell voltages");
      if (!volts.length) return `<div class="line">${title}</div>
        <div class="notice">${t("Keine Zellwerte verfügbar","No cell data available")}</div>`;
      const low = Math.min(...volts);
      const high = Math.max(...volts);
      const spread = Math.round((high-low)*1000);
      const floor = Math.floor(low*1000)-2;
      const ceiling = Math.ceil(high*1000)+2;
      const complete = volts.length === count;
      const label = (i) => t("Zelle ","Cell ") + (i+1) + " · " + format(cells[i],3,"V");
      const bars = cells.map((v,i) => {
        const position = v === null ? 0 : (v*1000-floor)/(ceiling-floor)*100;
        const tone = v === null || high === low ? "" : v === high ? "high" : v === low ? "low" : "";
        return `<button data-cell="${i}" class="cell ${tone}" aria-pressed="${this.cell===i}"
          title="${label(i)}" aria-label="${label(i)}"><i style="height:${position}%"></i></button>`;
      }).join("");
      return `<div class="line">${title}${complete ? chip("Δ " + spread + " mV")
        : chip(volts.length + "/" + count + t(" Zellen"," cells"),"warn")}</div>
        <div style="--count:${count}">
          <div class="plot">${bars}</div>
          <div class="indices">${cells.map((_,i) => `<span>${i+1}</span>`).join("")}</div>
        </div>
        <div class="axis"><span>Min ${format(low,3,"V")}</span><span>Max ${format(high,3,"V")}</span></div>
        ${this.cell != null && this.cell < count ? `<div class="detail">${label(this.cell)}</div>` : ""}`;
    }
  }

  customElements.define("pytes-battery-card", PytesBatteryCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "pytes-battery-card",
    name: "Pytes E-BOX Monitor",
    description: "Pytes · SOC, SOH, Spannung, Strom, Temperatur und Zellvergleich",
    preview: true,
  });
}
