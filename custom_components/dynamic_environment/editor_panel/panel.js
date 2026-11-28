// Dynamic Environment — Environment editor panel (areas, people, rules).
//
// Vanilla ES-module custom element, registered through panel_custom
// (webcomponent tag = panel url path). No build step, no dependencies.
// Talks to the integration's REST API (/api/dynamic_environment_editor):
// the whole house configuration (D-2026-23), per-area windows
// (D-2026-20) and user rulesets. UI strings come from the integration
// translations (GET .../strings?lang=) so the editor follows the user's
// HA language; English is the source language.

import { el, sunDialog } from "./compass.js";

const STYLE = `
:host { display:block; padding:16px; box-sizing:border-box; min-height:100%;
  color:var(--primary-text-color); background:var(--background-color);
  font-family:var(--font-family, Roboto, sans-serif); }
* { box-sizing:border-box; }
.de-wrapper { max-width:880px; margin:0 auto; }
.de-head { display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin-bottom:8px; }
.de-head h2 { margin:0 auto 0 0; font-size:1.4em; font-weight:500; }
.de-file { display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin-bottom:10px; }
.de-file select { min-width:220px; }
select,input[type=text],input[type=number],textarea {
  background:var(--card-background-color); color:var(--primary-text-color);
  border:1px solid var(--divider-color); border-radius:8px; padding:8px 10px;
  font:inherit; }
input[type=text] { flex:1 1 200px; min-width:120px; max-width:380px; }
textarea { width:100%; min-height:320px; font-family:monospace; }
button { background:var(--card-background-color); color:var(--primary-text-color);
  border:1px solid var(--divider-color); border-radius:999px; padding:7px 14px;
  font:inherit; cursor:pointer; }
button:hover { filter:brightness(1.08); }
button.de-primary { background:var(--primary-color); border-color:var(--primary-color);
  color:var(--text-primary-color,#fff); font-weight:500; }
button.de-danger { color:var(--error-color); border-color:var(--error-color); }
button.de-iconButton { border:none; background:transparent; padding:4px 7px; font-size:15px; }
.de-hint { font-size:.85em; color:var(--secondary-text-color); margin:0 0 12px; }
.de-card { background:var(--card-background-color); border:1px solid var(--divider-color);
  border-radius:14px; padding:12px 14px; margin-bottom:12px; }
.de-card-collapsed .de-rule-body { display:none; }
.de-rule-head { display:flex; align-items:center; gap:8px; }
.de-rule-head .de-titleEl { font-weight:500; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.de-chip-status { font-size:.75em; border-radius:6px; padding:2px 7px; margin-left:6px;
  background:var(--secondary-background-color); color:var(--secondary-text-color); }
.de-actions { margin-left:auto; display:flex; gap:2px; }
.de-rule-body { margin-top:10px; display:grid; gap:10px; }
.de-row { display:flex; gap:8px; align-items:center; flex-wrap:wrap; }
.de-row label { font-size:.85em; color:var(--secondary-text-color); }
.de-group { border:1px dashed var(--divider-color); border-radius:10px; padding:8px 10px; display:grid; gap:6px; }
.de-group-head { display:flex; align-items:center; gap:8px; font-size:.85em; color:var(--secondary-text-color); }
.de-group-head button { margin-left:auto; }
.de-sectionLabel { font-size:.8em; text-transform:uppercase; letter-spacing:.06em;
  color:var(--secondary-text-color); margin-top:4px; }
.de-status { padding:8px 12px; border-radius:10px; margin:10px 0; font-size:.9em;
  background:var(--secondary-background-color); }
.de-status.errors { color:var(--error-color); }
.de-status.ok { color:var(--success-color,#4caf50); }
.de-empty { text-align:center; color:var(--secondary-text-color); padding:40px 0; }
input[type=checkbox] { accent-color:var(--primary-color); }
.de-neg { display:flex; gap:4px; align-items:center; font-size:.85em; }
.de-chips { display:flex; flex-wrap:wrap; gap:5px; }
.de-chips label { border:1px solid var(--divider-color); border-radius:999px;
  padding:3px 10px; font-size:.85em; cursor:pointer; display:flex; gap:5px; align-items:center; }
.de-chips label.isSet { background:var(--primary-color); color:var(--text-primary-color,#fff);
  border-color:var(--primary-color); }
.de-chips input { display:none; }
.de-ent-chip { border:1px solid var(--divider-color); border-radius:999px; padding:2px 10px;
  font-size:.82em; display:inline-flex; align-items:center; gap:4px; }
.de-ent-chip.isSet { background:var(--primary-color); color:var(--text-primary-color,#fff); }
.de-ent-x { border:none; background:transparent; color:inherit; cursor:pointer;
  padding:0 2px; font-size:1.05em; line-height:1; }
.de-ent-add { display:inline-block !important; width:180px; font-size:.85em;
  border:1px dashed var(--divider-color); border-radius:999px; padding:3px 10px;
  background:transparent; color:var(--primary-text-color); }
.de-footer { position:sticky; bottom:0; background:var(--background-color);
  padding:10px 0 14px; display:flex; gap:8px; align-items:center; }
.de-dirty { font-size:.85em; color:var(--secondary-text-color); }
.de-dialog-helper { color:var(--primary-color); font-size:.85em; }

.de-overlay { position:fixed; inset:0; background:rgba(0,0,0,.45); z-index:1000;
  display:flex; align-items:center; justify-content:center; padding:16px; }
.de-dialog { background:var(--card-background-color); color:var(--primary-text-color);
  border-radius:16px; padding:18px 20px; max-width:760px; width:100%;
  max-height:92vh; overflow:auto; box-shadow:0 12px 40px rgba(0,0,0,.4); }
.de-dialog-head h3 { margin:0 0 4px; }
.de-dialog-head small { color:var(--secondary-text-color); }
.de-compass-row { display:flex; gap:16px; flex-wrap:wrap; margin-top:10px; }
.de-compass { width:320px; height:320px; flex:0 0 auto; touch-action:none; cursor:crosshair; }
.de-side { flex:1 1 260px; display:grid; gap:10px; align-content:start; }
.de-plate { fill:var(--secondary-background-color); stroke:var(--divider-color); }
.de-tick { stroke:var(--divider-color); stroke-width:1; }
.de-tick-major { stroke:var(--primary-text-color); stroke-width:1.4; }
.de-cardinal { fill:var(--primary-text-color); font-size:13px; font-weight:600; }
.de-sun-path { fill:none; stroke:#f9ab00; stroke-width:2.5; stroke-dasharray:4 3; }
.de-hour-dot { fill:#f9ab00; }
.de-wedge { fill:rgba(249,171,0,.18); stroke:none; }
.de-needle { stroke:var(--primary-color); stroke-width:3; }
.de-handle { fill:var(--primary-color); cursor:grab; }
.de-sun { fill:#ff9800; stroke:#fff59d; stroke-width:2; }
.de-sun-label { fill:var(--primary-text-color); font-size:11px; }
.de-info { font-size:.9em; min-height:44px; }
.de-presets { display:flex; flex-wrap:wrap; gap:6px; }
.de-chip { font-size:.82em; padding:5px 10px; }
.de-radio { font-size:.85em; display:flex; gap:5px; align-items:center; }
.de-dialog-footer { display:flex; justify-content:flex-end; gap:8px; margin-top:16px; }
.de-ok { background:var(--primary-color) !important; color:#fff !important;
  border-color:var(--primary-color) !important; }
.de-win-dialog { max-width:820px; max-height:82vh; overflow:auto; }
.de-win-area { margin-bottom:16px; }
.de-win-area h4 { margin:0 0 6px; }
.de-win-off { color:var(--secondary-text-color); font-size:.85em; margin:0 0 6px; }
.de-win-row { display:flex; flex-wrap:wrap; gap:6px; align-items:center;
  margin-bottom:6px; font-size:.9em; }
.de-win-row input[type=text] { width:150px; }
.de-win-row input[type=number] { width:72px; }
.de-win-del { padding:2px 8px; }

.de-tabs { display:flex; gap:4px; margin:6px 0 14px; border-bottom:1px solid var(--divider-color); }
.de-tab { border:none; background:transparent; border-radius:8px 8px 0 0; padding:8px 16px;
  font:inherit; font-weight:500; color:var(--secondary-text-color); cursor:pointer; }
.de-tab.is-active { color:var(--primary-color); box-shadow:inset 0 -2px 0 var(--primary-color); }
.de-area-head { display:flex; align-items:center; gap:10px; flex-wrap:wrap; margin-bottom:6px; }
.de-area-head h3 { margin:0; font-size:1.1em; font-weight:500; }
.de-ghost { color:var(--error-color); font-size:.82em; }
.de-fieldRow { display:grid; grid-template-columns:190px minmax(120px,240px) 1fr;
  gap:6px 12px; align-items:start; padding:5px 0; }
.de-fieldRow > label { padding-top:5px; }
.de-fieldRow .de-fieldHelp { font-size:.82em; color:var(--secondary-text-color); padding-top:5px; }
.de-fieldRow.chipsRow { grid-template-columns:190px 1fr; }
@media (max-width:760px) {
  .de-fieldRow { grid-template-columns:1fr; gap:2px; }
  .de-fieldRow > label { padding-top:0; }
}
.de-subCard { border:1px solid var(--divider-color); border-radius:10px;
  padding:8px 10px; margin:6px 0; }
.de-inputCell { display:flex; gap:6px; align-items:center; }
.de-unit { font-size:.85em; color:var(--secondary-text-color); align-self:center; }
.de-timeRow { display:flex; gap:6px; align-items:center; }
.de-phone { display:flex; gap:8px; align-items:center; flex-wrap:wrap;
  border:1px dashed var(--divider-color); border-radius:10px; padding:6px 8px; margin-bottom:8px; }
.de-phone-needle { display:inline-block; font-size:18px; color:var(--primary-color);
  transition:transform .15s ease-out; }
.de-phone-read { font-size:.85em; color:var(--secondary-text-color); }
`;
if (!document.getElementById("de-editor-styleEl")) {
  const styleEl = document.createElement("style");
  styleEl.id = "de-editor-styleEl";
  styleEl.textContent = STYLE;
  document.head.appendChild(styleEl);
}

const COMPARISON_OPS = [
  "above", "at_least", "below", "at_most", "between", "equals", "not_equals",
];

// ---------------------------------------------------------------------------
// DSL raw <-> builder model (conditions)
// ---------------------------------------------------------------------------
function isNumber(w) {
  return typeof w === "number" || (typeof w === "string" && w.trim() !== "" && !Number.isNaN(Number(w)));
}

function conditionFromEntry(key, value) {
  let neg = false;
  if (value && typeof value === "object" && !Array.isArray(value) && "!not" in value) {
    neg = true;
    value = value["!not"];
  }
  if (Array.isArray(value)) {
    if (value.length === 2 && value.every(isNumber)) {
      return { key, neg, kind: "range", values: value.map(Number) };
    }
    return { key, neg, kind: "list", values: value };
  }
  if (value && typeof value === "object") {
    const op = Object.keys(value)[0];
    const operand = value[op];
    if (!COMPARISON_OPS.includes(op)) return { key, raw: { [key]: neg ? { "!not": value } : value } };
    if (op === "between" && Array.isArray(operand) && operand.length === 2) {
      return { key, neg, kind: "range", values: operand.map(Number) };
    }
    const bound = typeof operand === "string" && Number.isNaN(Number(operand));
    return { key, neg, kind: "compare", op, value: operand, bound };
  }
  if (typeof value === "boolean" || isNumber(value) || typeof value === "string") {
    return { key, neg, kind: "is", value };
  }
  return { key, raw: { [key]: neg ? { "!not": value } : value } };
}

function entryFromCondition(b) {
  let matcher;
  if (b.raw) return Object.entries(b.raw)[0];
  switch (b.kind) {
    case "range":
      matcher = { between: b.values.map(Number) };
      break;
    case "list":
      matcher = b.values.length === 1 ? b.values[0] : b.values;
      break;
    case "compare":
      matcher = { [b.op]: b.bound ? String(b.value) : Number(b.value) };
      break;
    default:
      matcher = b.value;
  }
  if (b.neg) matcher = { "!not": matcher };
  return [b.key, matcher];
}

function whenFromRule(when) {
  const conditions = [];
  const or = [];
  for (const [key, value] of Object.entries(when || {})) {
    if (key === "or" && Array.isArray(value)) {
      for (const sub of value) {
        const group = whenFromRule(sub);
        or.push(group);
      }
    } else if (key === "and" && Array.isArray(value)) {
      for (const sub of value) {
        const group = whenFromRule(sub);
        if (group.or.length) or.push(group);
        else conditions.push(...group.conditions);
      }
    } else {
      conditions.push(conditionFromEntry(key, value));
    }
  }
  return { conditions, or };
}

function whenToRule(model) {
  const when = {};
  for (const b of model.conditions) {
    const [key, matcher] = entryFromCondition(b);
    when[key] = matcher;
  }
  if (model.or.length) {
    when.or = model.or.map((group) => whenToRule(group));
  }
  return when;
}

function ruleFromRaw(raw) {
  const { conditions, or } = whenFromRule(raw.when);
  const intent = { ...(raw.then || {}) };
  const reason = intent.reason ?? "";
  delete intent.reason;
  const extra = {};
  for (const key of Object.keys(raw)) {
    if (!["id", "domain", "scope", "when", "then", "release"].includes(key)) extra[key] = raw[key];
  }
  return {
    id: raw.id ?? "",
    domain: raw.domain ?? "lighting",
    scope: raw.scope ?? "area",
    conditions,
    or,
    intent,
    reason,
    release: raw.release ?? null,
    extra,
  };
}

function rawFromRule(rule) {
  const raw = { id: String(rule.id || "rule"), domain: rule.domain, scope: rule.scope };
  raw.when = whenToRule(rule);
  raw.then = { ...rule.intent };
  if (rule.reason) raw.then.reason = String(rule.reason);
  if (rule.release && (rule.release.groups ?? rule.release.when ?? []).length) {
    const groups = (rule.release.groups ?? (rule.release.when ?? []).map(whenFromRule))
      .filter((g) => (g.conditions ?? []).length)
      .map(whenToRule);
    raw.release = { when: groups, return: rule.release.return ?? "open" };
  }
  Object.assign(raw, rule.extra || {});
  return raw;
}

// ---------------------------------------------------------------------------
// The panel element
// ---------------------------------------------------------------------------
class DynamicEnvironmentEditor extends HTMLElement {
  constructor() {
    super();
    this._state = {
      tab: "areas", // areas | people | rules
      strings: {},
      cfg: null, // {config, ha_areas, proposals, meta}
      cfgDirty: false,
      schema: null,
      files: { user: [] },
      file: null, // { name, rules[], errors[], isNew }
      dirty: false,
      expert: false,
      expertText: "",
      status: null, // {kind:'ok'|'error', text}
      collapsed: new Set(),
      loaded: false,
    };
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._gebaut) {
      this._gebaut = true;
      this._buildScaffold();
      this._start();
    } else if (this._state.loaded && this._state.tab === "rules") {
      this._render(); // sun marker / live bits may re-render
    }
  }

  get hass() {
    return this._hass;
  }

  // editor.<a>.<b> from the fetched translation catalogue, English fallback
  _t(path, fallback = "") {
    let node = this._state.strings;
    for (const part of path.split(".")) {
      if (node == null || typeof node !== "object") return fallback;
      node = node[part];
    }
    if (node == null || typeof node !== "string") return fallback;
    return node;
  }

  _tf(path, params, fallback = "") {
    let text = this._t(path, fallback);
    for (const [k, v] of Object.entries(params || {})) {
      text = text.replaceAll(`{${k}}`, String(v));
    }
    return text;
  }

  async _api(path, opts = {}) {
    const resp = await fetch(`/api/dynamic_environment_editor/${path}`, {
      ...opts,
      headers: {
        Authorization: `Bearer ${this._hass.auth.data.access_token}`,
        "Content-Type": "application/json",
        ...(opts.headers || {}),
      },
    });
    let data = {};
    try {
      data = await resp.json();
    } catch {
      /* non-JSON error body */
    }
    if (resp.status === 401) {
      data = { message: "Not signed in / not an admin." };
    }
    return { ok: resp.ok, status: resp.status, data };
  }

  async _start() {
    const lang = (this._hass.language || "en").slice(0, 2);
    const strings = await this._api(`strings?lang=${encodeURIComponent(lang)}`);
    if (strings.ok) this._state.strings = strings.data;
    const schema = await this._api("schema");
    if (!schema.ok) {
      this._showStatus({
        kind: "error",
        text: schema.data?.message || this._t("editor.err_schema", "Failed to load schema."),
      });
      return;
    }
    this._state.schema = schema.data;
    await this._filesLaden();
    this._state.loaded = true;
    this._render();
    this._ensureCfg(); // warm the config cache for the default tab
  }

  async _ensureCfg() {
    if (this._state.cfg || this._state.cfgLoading) return;
    this._state.cfgLoading = true;
    const resp = await this._api("config");
    this._state.cfgLoading = false;
    if (!resp.ok) {
      this._showStatus({
        kind: "error",
        text:
          resp.data?.message ||
          this._t("editor.err_config_load", "Failed to load the configuration."),
      });
      this._render();
      return;
    }
    this._state.cfg = resp.data;
    this._render();
  }

  async _filesLaden() {
    const resp = await this._api("rulesets");
    if (resp.ok) this._state.files = resp.data;
  }

  // ----------------------------------------------------------------- UI ---
  _buildScaffold() {
    const shadow = this.attachShadow({ mode: "open" });
    const styleEl = document.createElement("style");
    styleEl.textContent = STYLE;
    shadow.appendChild(styleEl);
    const scaffold = document.createElement("div");
    scaffold.innerHTML = `<div class="de-wrapper">
      <div class="de-head"><h2>⛅ <span id="panelTitle">Dynamic Environment</span></h2></div>
      <div class="de-tabs"></div>
      <div class="de-file"></div>
      <div class="de-status" style="display:none"></div>
      <div class="de-content"></div>
      <div class="de-footer">
        <button class="de-primary" id="save" style="display:none">Save &amp; activate</button>
        <button class="de-primary" id="saveCfg" style="display:none">Save configuration</button>
        <button id="expert" style="display:none">YAML expert mode</button>
        <button id="windows" title="Per-window shading: cover, facing direction, sector">
          Windows …</button>
        <span class="de-dirty"></span>
      </div>
    </div>`;
    shadow.appendChild(scaffold);
    this._$ = (id) => shadow.getElementById(id);
    this._$content = scaffold.querySelector(".de-content");
    this._$file = scaffold.querySelector(".de-file");
    this._$tabs = scaffold.querySelector(".de-tabs");
    this._$status = scaffold.querySelector(".de-status");
    this._$dirty = scaffold.querySelector(".de-dirty");
    this._$("save").addEventListener("click", () => this._save());
    this._$("saveCfg").addEventListener("click", () => this._saveConfig());
    this._$("expert").addEventListener("click", () => this._toggleExpert());
    this._$("windows").addEventListener("click", () => this._openWindows());
  }

  _switchTab(tab) {
    this._state.tab = tab;
    this._render();
    if (tab === "areas" || tab === "people") this._ensureCfg();
    if (tab === "rules")
      this._filesLaden().then(() => {
        if (this._state.tab === "rules") this._render();
      });
  }

  _renderTabs() {
    this._$file.replaceChildren(); // rules-only file row lives in the rules tab
    this._$("panelTitle").textContent = this._t("editor.title", "Environment editor");
    // footer chrome follows the language too (the scaffold starts English)
    this._$("save").textContent = this._t("editor.save_rules", "Save & activate");
    this._$("saveCfg").textContent = this._t(
      "editor.save_config",
      "Save configuration"
    );
    this._$("expert").textContent = this._t("editor.expert_yaml", "YAML expert mode");
    this._$("windows").textContent = this._t("editor.windows_button", "Windows …");
    const tabs = [
      ["areas", this._t("editor.tab_areas", "Areas")],
      ["people", this._t("editor.tab_people", "People & sleep")],
      ["rules", this._t("editor.tab_rules", "Rules")],
    ];
    this._$tabs.replaceChildren(
      ...tabs.map(([id, label]) =>
        button(label, {
          class: "de-tab" + (this._state.tab === id ? " is-active" : ""),
          onclick: () => this._switchTab(id),
        })
      )
    );
  }

  _showStatus(status) {
    this._state.status = status;
  }

  _markDirty() {
    this._state.dirty = true;
    this._render();
  }

  _toggleExpert() {
    this._state.expert = !this._state.expert;
    if (this._state.expert && this._state.file) {
      this._state.expertText = this._state.file.text ?? "";
    }
    this._render();
  }

  // ----------------------------------------------------- windows (D-2026-20)
  async _openWindows() {
    const resp = await this._api("windows");
    if (!resp.ok) {
      this._showStatus({
        kind: "error",
        text: resp.data?.message || this._t("editor.err_windows_load", "Failed to load windows."),
      });
      this._render();
      return;
    }
    const overlay = document.createElement("div");
    overlay.className = "de-overlay";
    const card = document.createElement("div");
    card.className = "de-dialog de-win-dialog";
    card.appendChild(el("div", { class: "de-dialog-head" },
      el("h3", { text: this._t("editor.windows.title", "Windows · auto shading") }),
      el("small", { text: this._t("editor.windows.sub", "A window engages when the sun hits its glass. Direction: 0° north, clockwise — use the compass if you have no idea.") })));

    const win = (v = {}) => ({
      id: v.id ?? "", cover: v.cover ?? "", azimuth: v.azimuth ?? 180,
      sector: v.sector ?? 90, position: v.position ?? "",
      pos_min: v.pos_min ?? 0, pos_max: v.pos_max ?? 100,
    });

    for (const area of resp.data.areas) {
      const section = document.createElement("div");
      section.className = "de-win-area";
      section.appendChild(el("h4", { text: area.name }));
      if (!area.shading) {
        section.appendChild(el("p", { class: "de-win-off", text: this._t("editor.windows.domain_off", "Shading domain off for this area — windows stay inactive.") }));
      }
      const rows = document.createElement("div");
      section.appendChild(rows);
      const model = area.windows.map((w) => win(w));
      const paint = () => {
        rows.replaceChildren();
        model.forEach((w, index) => rows.appendChild(this._windowRow(w, model, () => {
          model.splice(index, 1);
          paint();
        })));
        rows.appendChild(el("button", {
          class: "de-chip", text: "＋ " + this._t("editor.windows.add", "Window"),
          onclick: () => { model.push(win({ id: `window_${model.length + 1}` })); paint(); },
        }));
        rows.appendChild(el("span", { style: "flex:1" }));
        rows.appendChild(el("button", {
          class: "de-chip",
          text: this._tf("editor.windows.save", { area: area.name }, `Save ${area.name}`),
          onclick: async () => {
            const bad = model.find((w) => !w.cover || w.azimuth === "" || w.azimuth === null);
            if (bad) {
              this._showStatus({ kind: "error", text: this._tf("editor.windows.err_required", { id: bad.id || "?" }, `Window "${bad.id || "?"}": cover and direction are required.`) });
              this._render();
              return;
            }
            const body = model.map((w) => ({
              ...w,
              azimuth: Number(w.azimuth), sector: Number(w.sector),
              position: w.position === "" ? null : Number(w.position),
              pos_min: Number(w.pos_min || 0), pos_max: Number(w.pos_max === "" ? 100 : w.pos_max),
            }));
            const r = await this._api(`windows/${encodeURIComponent(area.area_id)}`,
              { method: "POST", body: JSON.stringify({ windows: body }) });
            this._showStatus(r.ok
              ? { kind: "ok", text: this._tf("editor.windows.saved", { area: area.name }, `Windows for ${area.name} saved — shading recomputed.`) }
              : {
                  kind: "error",
                  text: r.data?.message || this._t("editor.save_failed", "Save failed."),
                });
            this._render();
          },
        }));
      };
      paint();
      card.appendChild(section);
    }
    card.appendChild(el("div", { class: "de-dialog-footer" },
      el("button", { class: "de-ok", text: this._t("editor.dialog_close", "Close"), onclick: () => overlay.remove() })));
    overlay.appendChild(card);
    overlay.addEventListener("pointerdown", (ev) => {
      if (ev.target === overlay) overlay.remove();
    });
    document.body.appendChild(overlay);
  }

  _windowRow(w, model, onDelete) {
    const input = (type, value, set, extra = {}) => {
      const node = el("input", { type, ...extra });
      node.value = value ?? "";
      node.addEventListener("input", () => set(node.value));
      return node;
    };
    const azInput = input("number", w.azimuth, (v) => (w.azimuth = v),
      { min: "0", max: "359", step: "5", title: this._t("editor.windows.dir_title", "Direction the glass faces (°)") });
    const sectorSel = el("select", { title: this._t("editor.windows.sector_title", "Azimuth band that counts as sun on this glass") });
    for (const s of ["45", "90", "135", "180"]) {
      sectorSel.appendChild(new Option(`${s}°`, s));
    }
    sectorSel.value = String(w.sector);
    sectorSel.addEventListener("change", () => (w.sector = Number(sectorSel.value)));
    sectorSel.disabled = true; // the compass sets it with the sector it measured
    const compassBtn = el("button", {
      class: "de-dialog-helper", text: this._t("editor.windows.compass", "Compass…"),
      onclick: () => sunDialog(this._hass, {
        kind: "azimuth",
        current: undefined,
        t: (key, fb) => this._t(key, fb),
        onApply: (result) => {
          const az = this._azimuthFromSector(result);
          if (!az) return;
          w.azimuth = az.azimuth;
          w.sector = az.sector;
          azInput.value = az.azimuth;
          sectorSel.value = String(az.sector);
        },
      }),
    });
    const row = el("div", { class: "de-win-row" },
      input("text", w.id, (v) => (w.id = v), { placeholder: "id", title: this._t("editor.windows.id_title", "Window id") }),
      input("text", w.cover, (v) => (w.cover = v), { placeholder: "cover.kitchen_blind", title: this._t("editor.windows.cover_title", "Blind cover entity") }),
      azInput, compassBtn, sectorSel,
      input("number", w.position, (v) => (w.position = v),
        { min: "0", max: "100", step: "5", placeholder: "auto", title: this._t("editor.windows.pos_title", "Closing target % (empty = area bound shade_position)") }),
      input("number", w.pos_min, (v) => (w.pos_min = v), { min: "0", max: "100", step: "5", placeholder: "0", title: this._t("editor.windows.min_title", "Never more open than") }),
      input("number", w.pos_max, (v) => (w.pos_max = v), { min: "0", max: "100", step: "5", placeholder: "100", title: this._t("editor.windows.max_title", "Never more closed than") }),
      el("button", { class: "de-win-del", text: "✕", onclick: onDelete }),
    );
    return row;
  }

  _azimuthFromSector(result) {
    // the compass hands back a between-range or the north-crossing OR pair —
    // for a window we want its centre direction and its width
    if (!result || typeof result !== "object") return null;
    if (result.kind === "between") {
      const [lo, hi] = result.values;
      const width = ((hi - lo) % 360 + 360) % 360;
      return { azimuth: Math.round(((lo + hi) / 2) * 10) / 10, sector: width };
    }
    if (result.kind === "or" && result.groups?.length === 2) {
      const a = Number(result.groups[0][0].value); // azimuth >= a
      const b = Number(result.groups[1][0].value); // azimuth <= b
      const width = 360 - a + b;
      return {
        azimuth: Math.round((((a + width / 2) % 360) + 360) % 360 * 10) / 10,
        sector: Math.min(180, width),
      };
    }
    return null;
  }

  _render() {
    const z = this._state;
    // status bar
    if (z.status) {
      this._$status.style.display = "";
      this._$status.className = `de-status ${z.status.kind}`;
      this._$status.textContent = z.status.text;
    } else {
      this._$status.style.display = "none";
    }
    this._renderTabs();
    if (z.tab === "rules") {
      this._$dirty.textContent = z.dirty ? "· unsaved changes" : "";
      const editable = Boolean(z.file);
      this._$("save").style.display = editable ? "" : "none";
      this._$("saveCfg").style.display = "none";
      this._$("windows").style.display = "none";
      this._$("expert").style.display = z.file ? "" : "none";
      this._buildFileRow();
      this._buildContent();
      return;
    }
    const showCfgSave = z.tab === "areas" || z.tab === "people";
    this._$("save").style.display = "none";
    this._$("expert").style.display = "none";
    this._$("saveCfg").style.display = showCfgSave ? "" : "none";
    this._$("windows").style.display = z.tab === "areas" ? "" : "none";
    this._$dirty.textContent = z.cfgDirty ? this._t("editor.cfg_dirty", "· unsaved settings") : "";
    if (z.tab === "areas") this._renderAreas();
    else this._renderPeople();
  }

  _buildFileRow() {
    const z = this._state;
    const el = this._$file;
    el.replaceChildren();
    const picker = document.createElement("select");
    const groupA = document.createElement("optgroup");
    groupA.label = this._t("editor.group_my_rulesets", "My rulesets");
    for (const d of z.files.user) {
      const opt = new Option(`${d.file}${d.errors.length ? " ⚠" : ""}`, d.file);
      groupA.appendChild(opt);
    }
    const noneOpt = new Option(this._t("editor.none_option", "— none —"), "");
    if (!z.files.user.length) groupA.appendChild(noneOpt);
    picker.appendChild(groupA);
    if (z.file) {
      const value = z.file.name;
      if (![...picker.options].some((o) => o.value === value)) {
        // unsaved or just-created file — show it in the picker anyway
        groupA.insertBefore(
          new Option(this._tf("editor.file_new_suffix", { name: z.file.name }, `${z.file.name} (new)`), value),
          groupA.firstChild,
        );
      }
      picker.value = value;
    }
    picker.addEventListener("change", () => this._pickFile(picker.value));
    el.appendChild(picker);

    el.appendChild(
      button(this._t("editor.new_file", "＋ New file"), { onclick: () => this._newFile() }),
      button("🗑 " + this._t("editor.delete", "Delete"), { class: "de-danger", onclick: () => this._deleteFile() }),
    );
  }

  _buildContent() {
    const z = this._state;
    const content = this._$content;
    content.replaceChildren();
    if (!z.file) {
      const d = document.createElement("div");
      d.className = "de-empty";
      d.append(
        el("p", { text: this._t("editor.rules_empty", "No ruleset of your own yet.") }),
        el("p", {
          text: this._t(
            "editor.rules_empty_hint",
            "Create a file — rules are built comfortably here; the integration writes the YAML."
          ),
        }),
      );
      content.appendChild(d);
      return;
    }
    content.appendChild(
      hint(this._t("editor.schema_hint", z.schema.hint)),
    );

    if (z.expert) {
      const el = document.createElement("textarea");
      el.value = z.expertText;
      el.addEventListener("input", () => {
        z.expertText = el.value;
        z.dirty = true;
        this._renderDirtyOnly();
      });
      content.appendChild(el);
      return;
    }

    if (!z.file.rules.length) {
      const d = document.createElement("div");
      d.className = "de-empty";
      d.appendChild(el("p", { text: this._t("editor.file_empty", "This file is still empty.") }));
      content.appendChild(d);
    }

    z.file.rules.forEach((rule, index) => {
      content.appendChild(this._ruleCard(rule, index));
    });

    content.appendChild(button(this._t("editor.new_rule", "＋ New rule"), { class: "de-primary", onclick: () => this._addRule() }));
  }

    _renderDirtyOnly() {
    const z = this._state;
    this._$dirty.textContent = z.dirty ? "· unsaved changes" : "";
  }

  _ruleCard(rule, index) {
    const z = this._state;
    const card = document.createElement("div");
    card.className = "de-card" + (z.collapsed.has(index) ? " de-card-collapsed" : "");
    const head = document.createElement("div");
    head.className = "de-rule-head";
    const titleEl = document.createElement("span");
    titleEl.className = "de-titleEl";
    const dom = z.schema.domains.find((d) => d.id === rule.domain);
    titleEl.textContent = `${index + 1}. ${rule.id || this._t("editor.unnamed_rule", "(unnamed)")} — ${this._t("editor.domain_names." + rule.domain, dom ? dom.label : rule.domain)}`;
    titleEl.style.cursor = "pointer";
    titleEl.addEventListener("click", () => {
      z.collapsed.has(index) ? z.collapsed.delete(index) : z.collapsed.add(index);
      this._render();
    });
    head.appendChild(titleEl);
    head.appendChild(chip(rule.scope === "house" ? "House" : "Per room"));
    head.appendChild(chip("Priority: " + (z.file.rules.length - index) + (index === z.file.rules.length - 1 ? " (highest)" : "")));

    const actions = document.createElement("div");
    actions.className = "de-actions";
    actions.append(
      iconButton("↑", index > 0 ? () => this._moveRule(index, -1) : null, "up"),
      iconButton("↓", index < z.file.rules.length - 1 ? () => this._moveRule(index, 1) : null, "down"),
      iconButton("⧉", () => this._copyRule(index), "duplicate"),
      iconButton("🗑", () => {
        z.file.rules.splice(index, 1);
        this._markDirty();
      }, "delete"),
    );
    head.appendChild(actions);
    card.appendChild(head);
    if (z.collapsed.has(index)) return card;

    const body = document.createElement("div");
    body.className = "de-rule-body";

    // id + domain + scope
    const row = document.createElement("div");
    row.className = "de-row";
    row.append(
      field(this._t("editor.rule_name", "Rule name"), textInput(rule.id, (v) => {
        rule.id = v;
        this._markDirty();
      }, this._t("editor.rule_id_ph", "e.g. evening_dusk"))),
      field(this._t("editor.scope", "Scope"), selectBox([
        { id: "area", label: this._t("editor.scope_area", "Per room") },
        { id: "house", label: this._t("editor.scope_house", "Whole house") },
      ], rule.scope, (v) => {
        rule.scope = v;
        this._markDirty();
      })),
      field(this._t("editor.domain", "Domain"), selectBox(
        z.schema.domains.map((d) => ({ ...d, label: this._t("editor.domain_names." + d.id, d.label) })),
        rule.domain, (v) => {
        rule.domain = v;
        this._markDirty();
      })),
    );
    body.appendChild(row);

    // conditions
    body.appendChild(sectionLabel(this._t("editor.when_all", "When — all conditions must match")));
    rule.conditions.forEach((b, i) => body.appendChild(this._conditionRow(rule.conditions, i, rule)));
    const condBtnRow = document.createElement("div");
    condBtnRow.className = "de-row";
    condBtnRow.append(
      button(this._t("editor.add_condition", "+ Condition"), { onclick: () => { rule.conditions.push({ key: "area.occupied", neg: false, kind: "is", value: true }); this._markDirty(); } }),
      button(this._t("editor.add_or_group", "+ OR group"), { onclick: () => { rule.or.push({ conditions: [{ key: "house.at_home", neg: false, kind: "is", value: true }], or: [] }); this._markDirty(); } }),
    );
    body.appendChild(condBtnRow);

    // or groups
    rule.or.forEach((group, gi) => {
      const box = document.createElement("div");
      box.className = "de-group";
      const boxHead = document.createElement("div");
      boxHead.className = "de-group-head";
      boxHead.appendChild(document.createTextNode(this._tf("editor.or_group_head", { n: gi + 1 }, `Additionally: at least one condition from OR group ${gi + 1}`)));
      boxHead.appendChild(button("–", { onclick: () => { rule.or.splice(gi, 1); this._markDirty(); } }));
      box.appendChild(boxHead);
      group.conditions.forEach((b, i) => box.appendChild(this._conditionRow(group.conditions, i, group)));
      box.appendChild(button(this._t("editor.add_condition_group", "+ Condition in group"), { onclick: () => { group.conditions.push({ key: "area.lux", neg: false, kind: "is", value: 50 }); this._markDirty(); } }));
      body.appendChild(box);
    });

    // actions (then)
    body.appendChild(sectionLabel(this._t("editor.then_intent", "Then — the intent")));
    const domSchema = z.schema.domains.find((d) => d.id === rule.domain);
    if (domSchema) {
      for (const fieldSchema of domSchema.actions) {
        body.appendChild(this._actionRow(rule, fieldSchema));
      }
    }
    body.appendChild(
      field(this._t("editor.reason", "Reason (free text, shown in diagnostics)"), textInput(rule.reason, (v) => { rule.reason = v; this._markDirty(); }, this._t("editor.reason_ph", "e.g. dusk"))),
    );

    // release
    const tokens = (z.schema.release[rule.domain] || [])[0];
    if (tokens || rule.release) {
      body.appendChild(sectionLabel(this._t("editor.release_optional", "Release — optional return")));
      if (!rule.release) {
        body.appendChild(button(this._t("editor.add_release", "+ Add release"), { onclick: () => {
          rule.release = { when: [], return: z.schema.release[rule.domain]?.[0] ?? "open" };
          this._markDirty();
        } }));
      } else {
        // build the builder-groups once from the raw `when`; edits live on
        // the group models themselves so re-renders must not rebuild them
        if (!rule.release.groups) {
          rule.release.groups = (rule.release.when ?? []).map((u) => whenFromRule(u));
          if (!rule.release.groups.length) rule.release.groups = [{ conditions: [], or: [] }];
        }
        for (const [gi, group] of rule.release.groups.entries()) {
          const box = document.createElement("div");
          box.className = "de-group";
          const boxHead = document.createElement("div");
          boxHead.className = "de-group-head";
          boxHead.appendChild(document.createTextNode(
            gi === 0
              ? this._t("editor.release_when", "Release, when:")
              : this._t("editor.release_or_when", "… or when:")
          ));
          boxHead.appendChild(button("–", { onclick: () => { group.conditions.length = 0; this._markDirty(); } }));
          box.appendChild(boxHead);
          group.conditions.forEach((b, i) => box.appendChild(this._conditionRow(group.conditions, i, group)));
          box.appendChild(button(this._t("editor.add_condition", "+ Condition"), { onclick: () => { group.conditions.push({ key: "sun.elevation", neg: false, kind: "range", values: [0, 5] }); this._markDirty(); } }));
          body.appendChild(box);
        }
        const retRow = document.createElement("div");
        retRow.className = "de-row";
        retRow.append(
          field(this._t("editor.return", "Return"), selectBox((z.schema.release[rule.domain] || ["open", "closed"]).map((t) => ({ id: t, label: t })), rule.release.return, (v) => {
            rule.release.return = v;
            this._markDirty();
          })),
        );
        retRow.appendChild(button(this._t("editor.remove_release", "Remove release"), { class: "de-danger", onclick: () => { rule.release = null; this._markDirty(); } }));
        body.appendChild(retRow);
      }
    }

    card.appendChild(body);
    return card;
  }

  _conditionRow(list, index, owner) {
    const z = this._state;
    const b = list[index];
    const row = document.createElement("div");
    row.className = "de-row";
    if (b.raw) {
      const chip2 = document.createElement("span");
      chip2.className = "de-chip-status";
      chip2.textContent = this._t("editor.raw_condition", "advanced condition (raw YAML):") + " " + JSON.stringify(b.raw);
      row.appendChild(chip2);
      row.appendChild(iconButton("🗑", () => { list.splice(index, 1); this._markDirty(); }));
      return row;
    }
    const factList = z.schema.facts;
    const faktSel = document.createElement("select");
    for (const scope of ["area", "house"]) {
      const og = document.createElement("optgroup");
      og.label = scope === "area"
        ? this._t("editor.fact_group_area", "Room")
        : this._t("editor.fact_group_house", "House / Sun / Weather");
      for (const f of factList.filter((x) => x.scope === scope))
        og.appendChild(new Option(this._t("editor.fact_labels." + f.key.replaceAll(".", "_"), f.label), f.key));
      faktSel.appendChild(og);
    }
    faktSel.value = b.key;
    if (!faktSel.value) faktSel.value = "area.occupied";
    faktSel.addEventListener("change", () => {
      const schema = schemaFor(b.key = faktSel.value, z.schema);
      b.neg = false;
      delete b.value; delete b.values; delete b.op; delete b.bound;
      this._sensibleDefault(b, schema);
      this._markDirty();
    });
    row.appendChild(faktSel);

    const schema = schemaFor(b.key, z.schema);
    if (!schema) return row;

    // operator selection depends on the fact type
    const ops = operatorsFor(schema);
    if (ops.length > 1 || ops[0] !== "is") {
      const opSel = document.createElement("select");
      for (const op of ops) opSel.appendChild(new Option(this._t("editor.operators." + op, OPERATOR_LABEL[op] ?? op), op));
      opSel.value = b.kind === "range" ? "between" : b.kind === "list" ? "in" : b.kind === "compare" ? b.op : "is";
      opSel.addEventListener("change", () => {
        const op = opSel.value;
        if (op === "between") { b.kind = "range"; b.values = b.values ?? [0, 10]; }
        else if (op === "in") { b.kind = "list"; b.values = []; }
        else if (op === "is") { b.kind = "is"; b.value = schemaFor(b.key, z.schema).type === "bool" ? true : ""; }
        else { b.kind = "compare"; b.op = op; b.value = b.value ?? (schemaFor(b.key, z.schema).type === "bool" ? true : 0); }
        this._markDirty();
      });
      row.appendChild(opSel);
    }

    row.appendChild(this._valueControl(b, schema));

    if (schema.helper) {
      row.appendChild(
        button(schema.helper === "azimuth"
          ? this._t("editor.helper_azimuth", "Sun compass")
          : this._t("editor.helper_elevation", "Sun elevation presets"), {
          class: "de-dialog-helper",
          onclick: () => this._sunHelper(b, schema),
        }),
      );
    }
    const neg = document.createElement("label");
    neg.className = "de-neg";
    const kbox = document.createElement("input");
    kbox.type = "checkbox";
    kbox.checked = !!b.neg;
    kbox.addEventListener("change", () => { b.neg = kbox.checked; this._markDirty(); });
    neg.append(kbox, document.createTextNode(this._t("editor.negation", " not")));
    row.appendChild(neg);
    row.appendChild(iconButton("🗑", () => { list.splice(index, 1); this._markDirty(); }));
    return row;
  }

  _valueControl(b, schema) {
    const wrap = document.createElement("span");
    wrap.className = "de-row";
    if (schema.type === "bool") {
      const sel = document.createElement("select");
      sel.append(new Option(this._t("editor.yes", "yes"), "1"), new Option(this._t("editor.no", "no"), "0"));
      sel.value = (b.kind === "is" ? b.value : true) ? "1" : "0";
      sel.addEventListener("change", () => { b.kind = "is"; b.value = sel.value === "1"; this._markDirty(); });
      wrap.appendChild(sel);
      return wrap;
    }
    if (schema.type === "mode" || schema.type === "class" || schema.type === "select") {
      const opts = schema.type === "mode" ? this._state.schema.modes : schema.opts || [];
      if (b.kind === "range" || b.kind === "compare") {
        // fact switched to an enum type — reset the matcher
        b.kind = "list"; b.values = [];
      }
      b.kind = "list";
      b.values = b.values ?? [];
      const chips = document.createElement("div");
      chips.className = "de-chips";
      for (const opt of opts) {
        const label = document.createElement("label");
        label.className = b.values.includes(opt) ? "isSet" : "";
        const box = document.createElement("input");
        box.type = "checkbox";
        box.checked = b.values.includes(opt);
        box.addEventListener("change", () => {
          if (box.checked) b.values.push(opt); else b.values = b.values.filter((x) => x !== opt);
          this._markDirty();
        });
        label.append(box, document.createTextNode(opt));
        chips.appendChild(label);
      }
      wrap.appendChild(chips);
      return wrap;
    }
    if (schema.type === "text") {
      const el = textInput(b.value ?? "", (v) => { b.kind = "is"; b.value = v; this._markDirty(); }, this._t("editor.value_ph", "value"));
      wrap.appendChild(el);
      return wrap;
    }
    // numeric (number / degrees)
    if (b.kind === "range") {
      const lo = numberInput(b.values[0], (v) => { b.values[0] = v; this._markDirty(); }, schema, false, this._t("editor.from_ph", "from"));
      const hi = numberInput(b.values[1], (v) => { b.values[1] = v; this._markDirty(); }, schema, false, this._t("editor.to_ph", "to"));
      wrap.append(lo, document.createTextNode("–"), hi);
      return wrap;
    }
    if (b.kind === "list") {
      b.kind = "is";
    }
    if (b.kind === "is") {
      if (schema.type === "degrees" || schema.type === "number") {
        wrap.append(numberInput(b.value ?? 0, (v) => { b.value = v; this._markDirty(); }, schema));
      } else {
        wrap.append(textInput(String(b.value ?? ""), (v) => { b.value = v; this._markDirty(); }, this._t("editor.value_ph", "value")));
      }
      return wrap;
    }
    // compare
    const boundBox = document.createElement("label");
    boundBox.className = "de-neg";
    const kbox = document.createElement("input");
    kbox.type = "checkbox";
    kbox.checked = !!b.bound;
    kbox.addEventListener("change", () => { b.bound = kbox.checked; this._markDirty(); });
    boundBox.append(kbox, document.createTextNode(this._t("editor.threshold_label", "threshold")));
    if (b.bound) {
      wrap.append(boundBox, textInput(String(b.value ?? ""), (v) => { b.value = v; this._markDirty(); }, "lux_min"));
    } else {
      wrap.append(boundBox, numberInput(b.value ?? 0, (v) => { b.value = v; this._markDirty(); }, schema));
    }
    return wrap;
  }

  _actionRow(rule, fieldSchema) {
    const z = this._state;
    const row = document.createElement("div");
    row.className = "de-row";
    const isSet = Object.prototype.hasOwnProperty.call(rule.intent, fieldSchema.key);
    if (fieldSchema.type !== "bool") {
      const box = document.createElement("input");
      box.type = "checkbox";
      box.checked = isSet;
      box.addEventListener("change", () => {
        if (box.checked) rule.intent[fieldSchema.key] = fieldSchema.opts ? fieldSchema.opts[0] : Number(fieldSchema.min ?? 0);
        else delete rule.intent[fieldSchema.key];
        this._markDirty();
      });
      row.appendChild(box);
    }
    row.appendChild(labelText(this._t(`editor.action_labels.${rule.domain}.${fieldSchema.key}`, fieldSchema.label)));
    if (!isSet && fieldSchema.type !== "bool") return row;
    if (fieldSchema.type === "bool") {
      const sel = document.createElement("select");
      sel.append(new Option(this._t("editor.on", "on"), "1"), new Option(this._t("editor.off", "off"), "0"));
      sel.value = rule.intent[fieldSchema.key] ? "1" : "0";
      sel.addEventListener("change", () => { rule.intent[fieldSchema.key] = sel.value === "1"; this._markDirty(); });
      row.appendChild(sel);
    } else if (fieldSchema.opts) {
      const sel = document.createElement("select");
      for (const opt of fieldSchema.opts) sel.appendChild(new Option(opt, opt));
      sel.value = rule.intent[fieldSchema.key];
      sel.addEventListener("change", () => { rule.intent[fieldSchema.key] = sel.value; this._markDirty(); });
      row.appendChild(sel);
    } else if (fieldSchema.type === "text") {
      row.appendChild(textInput(String(rule.intent[fieldSchema.key] ?? ""), (v) => { rule.intent[fieldSchema.key] = v; this._markDirty(); }, "…"));
    } else {
      row.appendChild(numberInput(Number(rule.intent[fieldSchema.key] ?? 0), (v) => { rule.intent[fieldSchema.key] = v; this._markDirty(); }, fieldSchema));
    }
    return row;
  }

  _sensibleDefault(b, schema) {
    if (!schema) return;
    if (schema.type === "bool") { b.kind = "is"; b.value = true; }
    else if (["mode", "class", "select"].includes(schema.type)) { b.kind = "list"; b.values = []; }
    else if (schema.helper === "azimuth") { b.kind = "range"; b.values = [90, 180]; }
    else if (schema.type === "degrees" || schema.type === "number") { b.kind = "range"; b.values = [0, 10]; }
    else { b.kind = "is"; b.value = ""; }
  }

  _sunHelper(b, schema) {
    const current = b.kind === "range" ? b.values : undefined;
    sunDialog(this._hass, {
      kind: schema.helper,
      current,
      t: (key, fb) => this._t(key, fb),
      onApply: (result) => {
        if (typeof result === "object" && result.kind === "or") {
          const rule = this._ruleFor(b);
          if (rule && rule.or.length) {
            this._showStatus({
              kind: "error",
              text: this._t(
                "editor.compass.or_conflict",
                "This rule already has OR groups — a sector crossing north needs a rule without OR groups."
              ),
            });
            return;
          }
          if (rule) {
            const i = rule.conditions.indexOf(b);
            if (i >= 0) rule.conditions.splice(i, 1);
            for (const group of result.groups) rule.or.push({ conditions: group.map((g) => ({ ...g, neg: false, kind: "compare" })), or: [] });
          }
        } else {
          b.kind = "range";
          b.values = Array.isArray(result) ? result : result.values;
        }
        this._markDirty();
      },
    });
  }

  _ruleFor(b) {
    for (const rule of this._state.file?.rules || []) {
      if (rule.conditions.includes(b)) return rule;
    }
    return null;
  }

  // ------------------------------------------------- config tabs (D-2026-23)
  _cfgDirty() {
    this._state.cfgDirty = true;
    this._render();
  }

  async _saveConfig() {
    const raw = this._state.cfg?.config;
    if (!raw) return;
    const resp = await this._api("config", {
      method: "POST",
      body: JSON.stringify(raw),
    });
    if (!resp.ok) {
      this._showStatus({ kind: "error", text: resp.data?.message || resp.data?.body?.message || this._t("editor.save_failed", "Save failed.") });
      this._render();
      return;
    }
    this._state.cfgDirty = false;
    this._showStatus({ kind: "ok", text: this._t("editor.saved_reloading", "Saved — reloading.") });
    this._render();
    setTimeout(async () => {
      this._state.cfg = null;
      await this._ensureCfg();
      this._render();
    }, 1600);
  }

  _areaName(areaId) {
    const found = this._state.cfg?.ha_areas?.find((a) => a.id === areaId);
    return found ? found.name : areaId;
  }

  // ---------------------------------------------------------------- areas --
  _renderAreas() {
    const z = this._state;
    const content = this._$content;
    content.replaceChildren();
    if (!z.cfg) {
      content.appendChild(hint(this._t("editor.loading", "Loading configuration …")));
      return;
    }
    const raw = z.cfg.config;
    raw.areas = raw.areas || {};
    raw.graph = raw.graph || { edges: [] };

    const unconfigured = (z.cfg.ha_areas || []).filter((a) => !a.configured);
    const addRow = document.createElement("div");
    addRow.className = "de-row";
    if (unconfigured.length) {
      const sel = selectBox(
        unconfigured.map((a) => ({ id: a.id, label: a.name })),
        unconfigured[0].id,
        () => {}
      );
      addRow.append(
        labelText(this._t("editor.add_area", "Add area")),
        sel,
        button("＋", {
          class: "de-primary",
          onclick: () => {
            raw.areas[sel.value] = {
              class: "inhabited",
              domains: { lighting: true },
              membership: [],
              roles: {},
              zones: {},
              bounds: {},
            };
            this._cfgDirty();
          },
        })
      );
    } else {
      addRow.appendChild(
        hint(this._t("editor.no_new_areas", "Every HA area is configured."))
      );
    }
    content.appendChild(addRow);

    for (const areaId of Object.keys(raw.areas)) {
      content.appendChild(this._areaCard(areaId));
    }
  }

  _areaCard(areaId) {
    const z = this._state;
    const raw = z.cfg.config;
    const area = raw.areas[areaId];
    const meta = z.cfg.meta;
    const ha = (z.cfg.ha_areas || []).find((a) => a.id === areaId);
    const card = document.createElement("div");
    card.className = "de-card";

    const head = document.createElement("div");
    head.className = "de-area-head";
    head.appendChild(el("h3", { text: this._areaName(areaId) }));
    if (ha?.ghost) {
      head.appendChild(
        el("span", {
          class: "de-ghost",
          text: this._t("editor.not_in_area_registry", "area no longer exists"),
        })
      );
    }
    const classSel = selectBox(
      meta.classes.map((c) => ({
        id: c,
        label: this._t(`editor.class_names.${c}`, c),
      })),
      area.class || "inhabited",
      (v) => {
        area.class = v;
        this._cfgDirty();
      }
    );
    classSel.title = this._t("editor.class_help");
    head.appendChild(field(this._t("editor.class", "Room type"), classSel));
    head.appendChild(
      button(this._t("editor.remove_area", "Remove area"), {
        class: "de-danger",
        onclick: () => {
          const name = this._areaName(areaId);
          if (!window.confirm(this._tf("editor.remove_area_confirm", { area: name }, `Remove ${name}?`))) return;
          delete raw.areas[areaId];
          raw.graph = raw.graph || { edges: [] };
          raw.graph.edges = (raw.graph.edges || []).filter(
            (e) => (e.between || []).every((a) => a !== areaId)
          );
          for (const p of raw.global?.persons || []) {
            if (p.bedroom === areaId) p.bedroom = "";
          }
          this._showStatus({ kind: "ok", text: this._t("editor.deleted_area", "Area removed — save to apply.") });
          this._cfgDirty();
        },
      })
    );
    card.appendChild(head);

    // domains -----------------------------------------------------------
    card.appendChild(sectionLabel(this._t("editor.domains", "Controllers")));
    card.appendChild(hint(this._t("editor.domains_help")));
    area.domains = area.domains || {};
    const domChips = document.createElement("div");
    domChips.className = "de-chips";
    for (const d of meta.domains) {
      domChips.appendChild(
        toggleChip(
          this._t(`editor.domain_names.${d}`, d),
          !!area.domains[d],
          (on) => {
            area.domains[d] = on;
            this._cfgDirty();
          }
        )
      );
    }
    card.appendChild(domChips);

    // roles --------------------------------------------------------------
    card.appendChild(sectionLabel(this._t("editor.roles", "Roles")));
    card.appendChild(hint(this._t("editor.roles_help")));
    area.roles = area.roles || {};
    const enabledDomains = meta.domains.filter((d) => area.domains[d]);
    for (const [role, spec] of Object.entries(meta.roles)) {
      const chosen = area.roles[role] || [];
      const relevant =
        chosen.length > 0 || spec.domains.some((d) => enabledDomains.includes(d));
      if (!relevant) continue;
      const candidates = dedupe([
        ...(z.cfg.proposals?.[areaId]?.[role] || []),
        ...chosen,
        ...areaEntities(this._hass, areaId, spec.prefixes, spec.device_classes),
      ]);
      card.appendChild(
        chipsRow(
          this._t(`editor.role_names.${role}`, role),
          this._t(`editor.role_helps.${role}`),
          entityChips(this._hass, chosen, candidates, (next) => {
            if (next.length) area.roles[role] = next;
            else delete area.roles[role];
            area.membership = dedupe(
              Object.values(area.roles).flat()
            ).sort();
            this._cfgDirty();
          })
        )
      );
    }

    // zones --------------------------------------------------------------
    if ((area.class || "inhabited") !== "transit") {
      card.appendChild(sectionLabel(this._t("editor.zones", "Zones")));
      card.appendChild(hint(this._t("editor.zones_help")));
      area.zones = area.zones || {};
      for (const [zoneName, zone] of Object.entries(area.zones)) {
        card.appendChild(this._zoneCard(areaId, zoneName, zone));
      }
      card.appendChild(
        button("＋ " + this._t("editor.add_zone", "Add zone"), {
          onclick: () => {
            let n = Object.keys(area.zones).length + 1;
            while (area.zones[`zone_${n}`]) n += 1;
            area.zones[`zone_${n}`] = { presence: [], lights: [], sleep: false };
            this._cfgDirty();
          },
        })
      );
    }

    // windows --------------------------------------------------------------
    const winRow = document.createElement("div");
    winRow.className = "de-row";
    winRow.append(
      button(this._t("editor.windows_button", "Windows …"), {
        onclick: () => this._openWindows(),
      }),
      labelText(this._t("editor.windows_help"))
    );
    card.appendChild(winRow);

    // bounds ------------------------------------------------------------
    card.appendChild(sectionLabel(this._t("editor.bounds_section", "Tuning")));
    card.appendChild(hint(this._t("editor.bounds_help")));
    area.bounds = area.bounds || {};
    for (const d of meta.domains) {
      if (!area.domains[d]) continue;
      for (const [name, spec] of Object.entries(meta.bounds)) {
        if (spec.domain !== d) continue;
        card.appendChild(this._boundRow(area, name, spec));
      }
    }

    // mixed hysteresis ------------------------------------------------------
    if ((area.class || "") === "mixed") {
      card.appendChild(sectionLabel(this._t("editor.hysteresis", "Mixed-room hysteresis")));
      card.appendChild(
        numberField(
          this._t("editor.promote_after", "Count as live after (min)"),
          this._t("editor.promote_after_help"),
          area.promote_after_min ?? meta.promote_after_min,
          (v) => {
            area.promote_after_min = v;
            this._cfgDirty();
          },
          { min: 0, max: 240, step: 1 }
        )
      );
      card.appendChild(
        numberField(
          this._t("editor.demote_after", "Fall back after (min)"),
          this._t("editor.demote_after_help"),
          area.demote_after_min ?? meta.demote_after_min,
          (v) => {
            area.demote_after_min = v;
            this._cfgDirty();
          },
          { min: 0, max: 240, step: 1 }
        )
      );
    }
    return card;
  }

  _boundRow(area, name, spec) {
    const row = document.createElement("div");
    row.className = "de-fieldRow";
    const input = document.createElement("input");
    input.type = "number";
    input.min = spec.min;
    input.max = spec.max;
    input.step = spec.step;
    const set = area.bounds?.[name];
    input.value = set ?? "";
    input.placeholder = `${spec.default}`;
    input.title = this._tf(
      "editor.default_hint",
      { value: `${spec.default}${spec.unit ? " " + spec.unit : ""}` },
      `default: ${spec.default}`
    );
    input.addEventListener("change", () => {
      if (input.value === "") delete area.bounds[name];
      else area.bounds[name] = Number(input.value);
      this._cfgDirty();
    });
    const label = labelText(this._t(`editor.bounds.${name}.label`, name));
    label.title = name;
    const help = el("div", { class: "de-fieldHelp", text: this._t(`editor.bounds.${name}.help`) });
    const cell = el("div", { class: "de-inputCell" }, input);
    if (spec.unit) cell.appendChild(el("span", { class: "de-unit", text: spec.unit }));
    row.append(label, cell, help);
    return row;
  }

  _zoneCard(areaId, zoneName, zone) {
    const z = this._state;
    const box = document.createElement("div");
    box.className = "de-subCard";

    const head = document.createElement("div");
    head.className = "de-row";
    const nameInput = textInput(zoneName, (v) => {
      const clean = v.trim().toLowerCase().replace(/[^a-z0-9_]/g, "_");
      if (!clean || clean === zoneName) return;
      const raw = z.cfg.config;
      if (raw.areas[areaId].zones[clean]) return;
      raw.areas[areaId].zones[clean] = zone;
      delete raw.areas[areaId].zones[zoneName];
      this._cfgDirty();
    }, "sofa_corner");
    head.append(labelText(this._t("editor.zone_name", "Name")), nameInput);
    const sleepBox = document.createElement("input");
    sleepBox.type = "checkbox";
    sleepBox.checked = !!zone.sleep;
    sleepBox.title = this._t("editor.zone_sleep_help");
    sleepBox.addEventListener("change", () => {
      zone.sleep = sleepBox.checked;
      this._cfgDirty();
    });
    const sleepLabel = document.createElement("label");
    sleepLabel.className = "de-neg";
    sleepLabel.append(sleepBox, document.createTextNode(" " + this._t("editor.zone_sleep", "Sleep zone")));
    head.append(
      sleepLabel,
      iconButton("🗑", () => {
        delete z.cfg.config.areas[areaId].zones[zoneName];
        this._cfgDirty();
      }, "delete")
    );
    box.appendChild(head);

    box.appendChild(
      chipsRow(
        this._t("editor.zone_presence", "Presence"),
        "",
        entityChips(
          this._hass,
          zone.presence || [],
          dedupe([
            ...(z.cfg.proposals?.[areaId]?.presence || []),
            ...(zone.presence || []),
            ...areaEntities(this._hass, areaId, ["binary_sensor", "sensor"], []),
          ]),
          (next) => {
            zone.presence = next;
            this._cfgDirty();
          }
        )
      )
    );
    box.appendChild(
      chipsRow(
        this._t("editor.zone_lights", "Lights"),
        "",
        entityChips(
          this._hass,
          zone.lights || [],
          dedupe([
            ...(zone.lights || []),
            ...areaEntities(this._hass, areaId, ["light", "switch", "fan"], []),
          ]),
          (next) => {
            zone.lights = next;
            this._cfgDirty();
          }
        )
      )
    );
    return box;
  }

  // ---------------------------------------------------------------- people --
  _renderPeople() {
    const z = this._state;
    const content = this._$content;
    content.replaceChildren();
    if (!z.cfg) {
      content.appendChild(hint(this._t("editor.loading", "Loading configuration …")));
      return;
    }
    const raw = z.cfg.config;
    raw.global = raw.global || {};
    const g = raw.global;

    // global card -----------------------------------------------------------
    const globalCard = document.createElement("div");
    globalCard.className = "de-card";
    globalCard.appendChild(el("h3", { text: this._t("editor.people_global", "House-wide"), style: "margin:0 0 8px" }));
    globalCard.appendChild(
      chipsRow(
        this._t("editor.weather", "Weather entity"),
        this._t("editor.weather_help"),
        entityChips(this._hass, g.weather_entity ? [g.weather_entity] : [], allEntityIds(this._hass, ["weather"], g.weather_entity), (next) => {
          g.weather_entity = next[0] || null;
          this._cfgDirty();
        }, { single: true })
      )
    );
    globalCard.appendChild(
      chipsRow(
        this._t("editor.security", "Alarm panel"),
        this._t("editor.security_help"),
        entityChips(this._hass, g.security_entity ? [g.security_entity] : [], allEntityIds(this._hass, ["alarm_control_panel", "binary_sensor"], g.security_entity), (next) => {
          g.security_entity = next[0] || null;
          this._cfgDirty();
        }, { single: true })
      )
    );
    g.night_rest = g.night_rest || ["22:30", "06:30"];
    const nightRow = document.createElement("div");
    nightRow.className = "de-fieldRow";
    const nrStart = timeInput(g.night_rest[0], (v) => { g.night_rest[0] = v; this._cfgDirty(); });
    const nrEnd = timeInput(g.night_rest[1], (v) => { g.night_rest[1] = v; this._cfgDirty(); });
    nightRow.append(
      labelText(this._t("editor.night_rest", "Night rest")),
      el("div", { class: "de-timeRow" }, nrStart, el("span", { text: "–" }), nrEnd),
      el("div", { class: "de-fieldHelp", text: this._t("editor.night_rest_help") })
    );
    globalCard.appendChild(nightRow);
    globalCard.appendChild(
      numberField(
        this._t("editor.consideration_max", "Consideration cap (min)"),
        this._t("editor.consideration_max_help"),
        g.consideration_max_min ?? 120,
        (v) => { g.consideration_max_min = v; this._cfgDirty(); },
        { min: 0, max: 600, step: 10 }
      )
    );
    content.appendChild(globalCard);

    // persons ------------------------------------------------------------
    const personCard = document.createElement("div");
    personCard.className = "de-card";
    personCard.appendChild(el("h3", { text: this._t("editor.persons", "People"), style: "margin:0 0 4px" }));
    personCard.appendChild(hint(this._t("editor.persons_help")));
    g.persons = g.persons || [];
    g.persons.forEach((p, i) => personCard.appendChild(this._personCard(p, i)));
    const used = new Set(g.persons.map((p) => p.person));
    const unusedPersons = allEntityIds(this._hass, ["person"], null).filter((e) => !used.has(e));
    if (unusedPersons.length) {
      const addSel = selectBox(unusedPersons.map((e) => ({ id: e, label: labelOf(this._hass, e) })), unusedPersons[0], () => {});
      personCard.appendChild(
        el("div", { class: "de-row" },
          button(this._t("editor.add_person", "Add person"), {
            class: "de-primary",
            onclick: () => {
              g.persons.push({ person: addSel.value, wake_time: "07:00", wake_time_weekend: "08:30", bed_sides: [], alarm: "", bedroom: "" });
              this._cfgDirty();
            },
          }),
          addSel)
      );
    }
    content.appendChild(personCard);
  }

  _personCard(p, index) {
    const z = this._state;
    const raw = z.cfg.config;
    const box = document.createElement("div");
    box.className = "de-subCard";
    const head = document.createElement("div");
    head.className = "de-row";
    head.append(
      el("strong", { text: labelOf(this._hass, p.person) || p.person }),
      el("span", { style: "flex:1" }),
      iconButton("🗑", () => {
        raw.global.persons.splice(index, 1);
        this._cfgDirty();
      }, "delete")
    );
    box.appendChild(head);

    box.appendChild(
      chipsRow(
        this._t("editor.person", "Person"),
        this._t("editor.person_help"),
        entityChips(
          this._hass,
          [p.person],
          allEntityIds(this._hass, ["person"], p.person),
          (next) => { p.person = next[0] || p.person; this._cfgDirty(); },
          { single: true }
        )
      )
    );
    box.appendChild(
      textField(this._t("editor.wake", "Wake time"), this._t("editor.wake_help"), p.wake_time || "07:00", (v) => { p.wake_time = v; this._cfgDirty(); })
    );
    box.appendChild(
      textField(this._t("editor.wake_weekend"), this._t("editor.wake_weekend_help"), p.wake_time_weekend || "08:30", (v) => { p.wake_time_weekend = v; this._cfgDirty(); })
    );
    box.appendChild(
      chipsRow(
        this._t("editor.alarm", "Alarm clock"),
        this._t("editor.alarm_help"),
        entityChips(
          this._hass,
          p.alarm ? [p.alarm] : [],
          allEntityIds(this._hass, ["binary_sensor", "alarm_control_panel", "timer", "input_boolean"], p.alarm),
          (next) => { p.alarm = next[0] || ""; this._cfgDirty(); },
          { single: true }
        )
      )
    );
    const bedroomRow = document.createElement("div");
    bedroomRow.className = "de-fieldRow";
    const bedroomSel = selectBox(
      [{ id: "", label: this._t("editor.none_option", "— none —") },
       ...Object.keys(raw.areas || {}).map((a) => ({ id: a, label: this._areaName(a) }))],
      p.bedroom || "",
      (v) => { p.bedroom = v; this._cfgDirty(); }
    );
    bedroomRow.append(
      labelText(this._t("editor.bedroom", "Bedroom")),
      bedroomSel,
      el("div", { class: "de-fieldHelp", text: this._t("editor.bedroom_help") })
    );
    box.appendChild(bedroomRow);

    // bed sides ----------------------------------------------------------
    box.appendChild(sectionLabel(this._t("editor.bed_sides", "Bed sides")));
    box.appendChild(hint(this._t("editor.bed_sides_help")));
    p.bed_sides = p.bed_sides || [];
    p.bed_sides.forEach((b, bi) => {
      const row = document.createElement("div");
      row.className = "de-subCard";
      row.appendChild(
        chipsRow(
          this._t("editor.bed_entity", "Occupancy sensor"),
          "",
          entityChips(
            this._hass,
            [b.entity],
            dedupe([b.entity, ...allEntityIds(this._hass, ["binary_sensor"], b.entity)]),
            (next) => { b.entity = next[0] || b.entity; this._cfgDirty(); },
            { single: true }
          )
        )
      );
      const metaRow = document.createElement("div");
      metaRow.className = "de-row";
      metaRow.append(
        labelText(this._t("editor.bed_name", "Label")),
        textInput(b.name, (v) => { b.name = v; this._cfgDirty(); }, "left"),
        labelText(this._t("editor.bed_side", "Side")),
        selectBox([{ id: "left", label: "left" }, { id: "right", label: "right" }], b.side, (v) => { b.side = v; this._cfgDirty(); }),
        iconButton("🗑", () => { p.bed_sides.splice(bi, 1); this._cfgDirty(); }, "delete")
      );
      row.appendChild(metaRow);
      box.appendChild(row);
    });
    box.appendChild(
      button("＋ " + this._t("editor.add_bed_side", "Add bed side"), {
        onclick: () => {
          p.bed_sides.push({ name: `side_${p.bed_sides.length + 1}`, side: "left", entity: "binary_sensor." });
          this._cfgDirty();
        },
      })
    );
    return box;
  }

  // ------------------------------------------------------------- actions ---
  _addRule() {
    const z = this._state;
    z.file.rules.push({
      id: `new-rule-${z.file.rules.length + 1}`,
      domain: "lighting",
      scope: "area",
      conditions: [{ key: "area.occupied", neg: false, kind: "is", value: true }],
      or: [],
      intent: {},
      reason: "",
      release: null,
      extra: {},
    });
    this._markDirty();
  }

  _moveRule(index, dir) {
    const rules = this._state.file.rules;
    const [rule] = rules.splice(index, 1);
    rules.splice(index + dir, 0, rule);
    this._markDirty();
  }

  _copyRule(index) {
    const rules = this._state.file.rules;
    const copy = JSON.parse(JSON.stringify(rules[index]));
    copy.id = `${copy.id}-copy`;
    rules.splice(index + 1, 0, copy);
    this._markDirty();
  }

  async _newFile() {
    const name = window.prompt(
      this._t("editor.new_file_prompt", "File name (ends in .yaml):"),
      "my-ruleset.yaml"
    );
    if (!name) return;
    this._state.file = { name, rules: [], errors: [], isNew: true, text: "" };
    this._state.expert = false;
    this._state.dirty = true;
    this._showStatus(null);
    this._render();
  }

  async _pickFile(value) {
    if (!value) { this._state.file = null; this._render(); return; }
    const name = value;
    const resp = await this._api(`ruleset/${encodeURIComponent(name)}`);
    if (!resp.ok) {
      this._showStatus({ kind: "error", text: resp.data?.message || this._t("editor.err_file_load", "Failed to load the file.") });
      return;
    }
    this._state.file = {
      name: resp.data.file,
      rules: (resp.data.rules || []).map(ruleFromRaw),
      errors: resp.data.errors || [],
      text: resp.data.text,
      isNew: false,
    };
    this._state.expert = false;
    this._state.dirty = false;
    this._showStatus(null);
    this._render();
  }

  async _deleteFile() {
    const z = this._state;
    if (!z.file) return;
    if (
      !window.confirm(
        this._tf("editor.delete_confirm", { name: z.file.name }, `${z.file.name} really delete?`)
      )
    )
      return;
    const resp = await this._api(`ruleset/${encodeURIComponent(z.file.name)}`, { method: "DELETE" });
    if (!resp.ok) {
      this._showStatus({ kind: "error", text: resp.data?.message || this._t("editor.delete_failed", "Delete failed.") });
      return;
    }
    z.file = null;
    z.dirty = false;
    await this._filesLaden();
    this._showStatus({ kind: "ok", text: this._t("editor.file_deleted", "File deleted — rules reloaded.") });
    this._render();
  }


  async _save() {
    const z = this._state;
    if (!z.file) return;
    let body;
    if (z.expert) body = { text: z.expertText };
    else body = { rules: z.file.rules.map(rawFromRule) };
    const resp = await this._api(`ruleset/${encodeURIComponent(z.file.name)}`, {
      method: "POST",
      body: JSON.stringify(body),
    });
    if (!resp.ok) {
      const errors =
        resp.data?.errors || [resp.data?.message || this._t("editor.unknown_error", "Unknown error")];
      this._showStatus({
        kind: "error",
        text: this._tf("editor.not_saved", { errors: errors.join(" · ") }, "Not saved — " + errors.join(" · ")),
      });
      this._render();
      return;
    }
    z.file.isNew = false;
    z.file.text = resp.data.text;
    z.dirty = false;
    if (z.expert) {
      // text mode saved — reparse into the builder model
      const refetch = await this._api(`ruleset/${encodeURIComponent(z.file.name)}`);
      if (refetch.ok) {
        z.file.rules = (refetch.data.rules || []).map(ruleFromRaw);
        z.file.text = refetch.data.text;
      }
    }
    await this._filesLaden();
    this._showStatus({ kind: "ok", text: this._t("editor.saved_active", "Saved and active.") });
    this._render();
  }
}

// ---------------------------------------------------------------------------
// small DOM helpers
// ---------------------------------------------------------------------------
const OPERATOR_LABEL = {
  is: "is",
  in: "is one of",
  equals: "is",
  not_equals: "is not",
  above: "greater than",
  at_least: "greater/equal",
  below: "less than",
  at_most: "less/equal",
  between: "between",
};

function schemaFor(key, schema) {
  return schema.facts.find((f) => f.key === key);
}

function operatorsFor(schema) {
  if (schema.type === "bool" || ["mode", "class", "select"].includes(schema.type)) return ["is"];
  if (schema.type === "text") return ["is", "not_equals"];
  return ["is", "not_equals", "above", "at_least", "below", "at_most", "between"];
}

function button(text, { onclick, class: kls } = {}) {
  const b = document.createElement("button");
  b.textContent = text;
  if (kls) b.className = kls;
  if (onclick) b.addEventListener("click", onclick);
  return b;
}

// ------------------------------------------------- shared config-tab bits --
function dedupe(list) {
  return [...new Set(list.filter(Boolean))];
}

function labelOf(hass, entityId) {
  if (!entityId) return "";
  const st = hass.states?.[entityId];
  return st?.attributes?.friendly_name || entityId.replaceAll("_", " ");
}

// Entity ids of the given domains from the live states; `current` is always
// included so a configured-but-unknown id stays visible and fixable.
function allEntityIds(hass, domains, current) {
  const ids = Object.keys(hass.states || {}).filter((id) =>
    domains.includes(id.split(".", 1)[0]),
  );
  if (current && !ids.includes(current)) ids.push(current);
  return ids.sort();
}

// Candidates for a role inside one HA area. The entity registry is not part
// of `hass` on older frontends, so this is best-effort enrichment on top of
// the server-side proposals (which use the real registry).
function areaEntities(hass, areaId, prefixes, deviceClasses) {
  const registry = hass.entities?.entities;
  if (!registry) return [];
  const out = [];
  for (const [entityId, info] of Object.entries(registry)) {
    if (info.area_id !== areaId || info.disabled_by) continue;
    const prefixOk = !prefixes?.length || prefixes.includes(entityId.split(".", 1)[0]);
    if (!prefixOk) continue;
    if (deviceClasses?.length) {
      const dc = hass.states?.[entityId]?.attributes?.device_class;
      if (!deviceClasses.includes(dc)) continue;
    }
    out.push(entityId);
  }
  return out;
}

function toggleChip(text, on, onChange) {
  const label = document.createElement("label");
  label.className = on ? "isSet" : "";
  const input = document.createElement("input");
  input.type = "checkbox";
  input.checked = !!on;
  input.addEventListener("change", () => onChange(input.checked));
  label.append(input, document.createTextNode(text));
  return label;
}

// Multi/single entity picker: chosen entities as removable chips plus a
// datalist-backed text field for candidates.
let entityChipsSeq = 0;
function entityChips(hass, chosen, candidates, onChange, opts = {}) {
  const wrap = document.createElement("div");
  wrap.className = "de-chips";
  const value = (chosen || []).filter(Boolean);
  for (const entityId of value) {
    const chipEl = document.createElement("span");
    chipEl.className = "de-ent-chip isSet";
    chipEl.title = entityId;
    chipEl.textContent = labelOf(hass, entityId);
    const x = document.createElement("button");
    x.className = "de-ent-x";
    x.textContent = "×";
    x.title = entityId;
    x.addEventListener("click", () => {
      const next = value.filter((e) => e !== entityId);
      onChange(opts.single ? [] : next);
    });
    chipEl.appendChild(x);
    wrap.appendChild(chipEl);
  }
  if (opts.single && value.length) return wrap;

  const listId = `de-dl-${(entityChipsSeq += 1)}`;
  const input = document.createElement("input");
  input.className = "de-ent-add";
  input.type = "text";
  input.setAttribute("list", listId);
  input.placeholder = opts.single ? "entity_id …" : "＋ entity_id …";
  const dl = document.createElement("datalist");
  dl.id = listId;
  for (const cand of dedupe(candidates)) {
    if (value.includes(cand)) continue;
    const o = document.createElement("option");
    o.value = cand;
    o.label = labelOf(hass, cand);
    dl.appendChild(o);
  }
  const add = () => {
    const v = input.value.trim();
    if (!v || !v.includes(".")) return;
    input.value = "";
    onChange(opts.single ? [v] : [...value, v]);
  };
  input.addEventListener("change", add);
  input.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") {
      ev.preventDefault();
      add();
    }
  });
  wrap.append(input, dl);
  return wrap;
}

function chipsRow(label, help, control) {
  const row = document.createElement("div");
  row.className = "de-fieldRow chipsRow";
  row.appendChild(labelText(label));
  row.appendChild(control);
  if (help) row.appendChild(el("div", { class: "de-fieldHelp", text: help }));
  return row;
}

function numberField(label, help, value, onChange, { min, max, step } = {}) {
  const row = document.createElement("div");
  row.className = "de-fieldRow";
  const input = document.createElement("input");
  input.type = "number";
  input.value = Number.isFinite(value) ? value : "";
  if (min !== undefined) input.min = min;
  if (max !== undefined) input.max = max;
  if (step !== undefined) input.step = step;
  input.addEventListener("change", () => {
    if (input.value === "") return;
    onChange(Number(input.value));
  });
  row.append(labelText(label), input);
  if (help) row.appendChild(el("div", { class: "de-fieldHelp", text: help }));
  return row;
}

function textField(label, help, value, onChange, ph) {
  const row = document.createElement("div");
  row.className = "de-fieldRow";
  const input = textInput(value, onChange, ph);
  row.append(labelText(label), input);
  if (help) row.appendChild(el("div", { class: "de-fieldHelp", text: help }));
  return row;
}

function timeInput(value, onChange) {
  const input = document.createElement("input");
  input.type = "time";
  input.value = value || "";
  input.addEventListener("change", () => {
    if (input.value) onChange(input.value);
  });
  return input;
}


function iconButton(text, onclick, titleEl = "") {
  const b = button(text, { onclick, class: "de-iconButton" });
  if (!onclick) { b.disabled = true; b.style.opacity = 0.35; }
  if (titleEl) b.title = titleEl;
  return b;
}

function chip(text) {
  const s = document.createElement("span");
  s.className = "de-chip-status";
  s.textContent = text;
  return s;
}

function hint(text) {
  const p = document.createElement("p");
  p.className = "de-hint";
  p.textContent = text;
  return p;
}

function sectionLabel(text) {
  const d = document.createElement("div");
  d.className = "de-sectionLabel";
  d.textContent = text;
  return d;
}

function labelText(text) {
  const l = document.createElement("label");
  l.textContent = text;
  return l;
}

function field(label, control, control2) {
  const wrap = document.createElement("div");
  wrap.className = "de-row";
  wrap.append(labelText(label), control);
  if (control2) wrap.appendChild(control2);
  return wrap;
}

function textInput(value, onChange, ph, dis) {
  const f = document.createElement("input");
  f.type = "text";
  f.value = value ?? "";
  f.placeholder = ph || "";
  f.disabled = !!dis;
  f.addEventListener("change", () => onChange(f.value));
  return f;
}

function numberInput(value, onChange, schema, dis) {
  const f = document.createElement("input");
  f.type = "number";
  f.value = Number.isFinite(value) ? value : 0;
  if (schema.min !== undefined) f.min = schema.min;
  if (schema.max !== undefined) f.max = schema.max;
  if (schema.step) f.step = schema.step;
  f.disabled = !!dis;
  f.addEventListener("change", () => onChange(Number(f.value)));
  return f;
}

function selectBox(opts, value, onChange, dis) {
  const sel = document.createElement("select");
  for (const o of opts) sel.appendChild(new Option(o.label ?? o.id, o.id));
  sel.value = value;
  sel.disabled = !!dis;
  sel.addEventListener("change", () => onChange(sel.value));
  return sel;
}

customElements.define("dynamic-environment-editor", DynamicEnvironmentEditor);
