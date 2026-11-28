// Dynamic Environment — graphical rule editor panel.
//
// Vanilla ES-module custom element, registered through panel_custom
// (webcomponent tag = panel url path). No build step, no dependencies.
// Talks to the integration's REST API (/api/dynamic_environment_editor),
// edits rules as structured JSON and lets the server do the YAML
// serialization — the user never has to write YAML unless they opt into
// the expert text mode. English-first UI strings.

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
      schema: null,
      files: { nutzer: [], hausintern: [] },
      file: null, // { name, rules[], errors[], isNew, readOnly }
      dirty: false,
      expert: false,
      expertText: "",
      status: null, // {kind:'ok'|'fehler', text}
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
    } else if (this._state.loaded) {
      this._render(); // sun marker / live bits may re-render
    }
  }

  get hass() {
    return this._hass;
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
    const schema = await this._api("schema");
    if (!schema.ok) {
      this._showStatus({ kind: "error", text: schema.data?.message || "Failed to load schema." });
      return;
    }
    this._state.schema = schema.data;
    await this._filesLaden();
    this._state.loaded = true;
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
      <div class="de-head"><h2>⛅ Dynamic Environment · Rule-Editor</h2></div>
      <div class="de-file"></div>
      <div class="de-status" style="display:none"></div>
      <div class="de-content"></div>
      <div class="de-footer">
        <button class="de-primary" id="save">Save &amp; activate</button>
        <button id="expert">YAML expert mode</button>
        <button id="windows" title="Per-window shading: cover, facing direction, sector">
          Windows …</button>
        <span class="de-dirty"></span>
      </div>
    </div>`;
    shadow.appendChild(scaffold);
    this._$ = (id) => shadow.getElementById(id);
    this._$content = scaffold.querySelector(".de-content");
    this._$file = scaffold.querySelector(".de-file");
    this._$status = scaffold.querySelector(".de-status");
    this._$dirty = scaffold.querySelector(".de-dirty");
    this._$("save").addEventListener("click", () => this._save());
    this._$("expert").addEventListener("click", () => this._toggleExpert());
    this._$("windows").addEventListener("click", () => this._openWindows());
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
      this._showStatus({ kind: "error", text: resp.data?.message || "Failed to load windows." });
      this._render();
      return;
    }
    const overlay = document.createElement("div");
    overlay.className = "de-overlay";
    const card = document.createElement("div");
    card.className = "de-dialog de-win-dialog";
    card.appendChild(el("div", { class: "de-dialog-head" },
      el("h3", { text: "Windows · auto shading" }),
      el("small", { text: "A window engages when the sun hits its glass. Direction: 0° north, clockwise — use the compass if you have no idea." })));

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
        section.appendChild(el("p", { class: "de-win-off", text: "Shading domain off for this area — windows stay inactive." }));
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
          class: "de-chip", text: "＋ Window",
          onclick: () => { model.push(win({ id: `window_${model.length + 1}` })); paint(); },
        }));
        rows.appendChild(el("span", { style: "flex:1" }));
        rows.appendChild(el("button", {
          class: "de-chip", text: `Save ${area.name}`,
          onclick: async () => {
            const bad = model.find((w) => !w.cover || w.azimuth === "" || w.azimuth === null);
            if (bad) {
              this._showStatus({ kind: "error", text: `Window "${bad.id || "?"}": cover and direction are required.` });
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
              ? { kind: "ok", text: `Windows for ${area.name} saved — shading recomputed.` }
              : { kind: "error", text: r.data?.message || "Save failed." });
            this._render();
          },
        }));
      };
      paint();
      card.appendChild(section);
    }
    card.appendChild(el("div", { class: "de-dialog-footer" },
      el("button", { class: "de-ok", text: "Close", onclick: () => overlay.remove() })));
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
      { min: "0", max: "359", step: "5", title: "Direction the glass faces (°)" });
    const sectorSel = el("select", { title: "Azimuth band that counts as sun on this glass" });
    for (const s of ["45", "90", "135", "180"]) {
      sectorSel.appendChild(new Option(`${s}°`, s));
    }
    sectorSel.value = String(w.sector);
    sectorSel.addEventListener("change", () => (w.sector = Number(sectorSel.value)));
    sectorSel.disabled = true; // the compass sets it with the sector it measured
    const compassBtn = el("button", {
      class: "de-dialog-helper", text: "Compass…",
      onclick: () => sunDialog(this._hass, {
        kind: "azimuth",
        current: undefined,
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
      input("text", w.id, (v) => (w.id = v), { placeholder: "id", title: "Window id" }),
      input("text", w.cover, (v) => (w.cover = v), { placeholder: "cover.kitchen_blind", title: "Blind cover entity" }),
      azInput, compassBtn, sectorSel,
      input("number", w.position, (v) => (w.position = v),
        { min: "0", max: "100", step: "5", placeholder: "auto", title: "Closing target % (empty = area bound shade_position)" }),
      input("number", w.pos_min, (v) => (w.pos_min = v), { min: "0", max: "100", step: "5", placeholder: "0", title: "Never more open than" }),
      input("number", w.pos_max, (v) => (w.pos_max = v), { min: "0", max: "100", step: "5", placeholder: "100", title: "Never more closed than" }),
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
    this._$dirty.textContent = z.dirty ? "· unsaved changes" : "";
    const editable = Boolean(z.file) && !z.file.readOnly;
    this._$("save").style.display = editable ? "" : "none";
    this._$("expert").style.display = z.file ? "" : "none";
    this._buildFileRow();
    this._buildContent();
  }

  _buildFileRow() {
    const z = this._state;
    const el = this._$file;
    el.replaceChildren();
    const picker = document.createElement("select");
    const groupA = document.createElement("optgroup");
    groupA.label = "My rulesets";
    for (const d of z.files.user) {
      const opt = new Option(`${d.file}${d.errors.length ? " ⚠" : ""}`, d.file);
      groupA.appendChild(opt);
    }
    const noneOpt = new Option("— none —", "");
    if (!z.files.user.length) groupA.appendChild(noneOpt);
    picker.appendChild(groupA);
    const groupB = document.createElement("optgroup");
    groupB.label = "Built-in (read-only)";
    for (const d of z.files.builtin) {
      groupB.appendChild(new Option(d.file, `!${d.file}`));
    }
    picker.appendChild(groupB);
    if (z.file) {
      const value = (z.file.readOnly ? "!" : "") + z.file.name;
      if (![...picker.options].some((o) => o.value === value)) {
        // unsaved or just-created file — show it in the picker anyway
        groupA.insertBefore(new Option(`${z.file.name} (new)`, value), groupA.firstChild);
      }
      picker.value = value;
    }
    picker.addEventListener("change", () => this._pickFile(picker.value));
    el.appendChild(picker);

    el.appendChild(
      button("＋ New file", { onclick: () => this._newFile() }),
      button("🗑 Delete", { class: "de-danger", onclick: () => this._deleteFile() }),
      button("📋 Copy built-in …", { onclick: () => this._copy() }),
    );
  }

  _buildContent() {
    const z = this._state;
    const content = this._$content;
    content.replaceChildren();
    if (!z.file) {
      const d = document.createElement("div");
      d.className = "de-empty";
      d.innerHTML =
        "<p>No ruleset of your own yet.</p><p>Create a file — rules are built comfortably here; the integration writes the YAML.</p>";
      content.appendChild(d);
      return;
    }
    content.appendChild(
      hint(z.schema.hint + (z.file.readOnly ? " · Built-in files are read-only — use “copy”." : "")),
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
      d.innerHTML = "<p>This file is still empty.</p>";
      content.appendChild(d);
    }

    z.file.rules.forEach((rule, index) => {
      content.appendChild(this._ruleCard(rule, index));
    });

    if (!z.file.readOnly) {
      content.appendChild(button("＋ New rule", { class: "de-primary", onclick: () => this._addRule() }));
    }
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
    titleEl.textContent = `${index + 1}. ${rule.id || "(unnamed)"} — ${dom ? dom.label : rule.domain}`;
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
    if (!z.file.readOnly) {
      actions.append(
        iconButton("↑", index > 0 ? () => this._moveRule(index, -1) : null, "up"),
        iconButton("↓", index < z.file.rules.length - 1 ? () => this._moveRule(index, 1) : null, "down"),
        iconButton("⧉", () => this._copyRule(index), "duplicate"),
        iconButton("🗑", () => {
          z.file.rules.splice(index, 1);
          this._markDirty();
        }, "delete"),
      );
    }
    head.appendChild(actions);
    card.appendChild(head);
    if (z.collapsed.has(index)) return card;

    const body = document.createElement("div");
    body.className = "de-rule-body";

    // id + domain + scope
    const row = document.createElement("div");
    row.className = "de-row";
    row.append(
      field("Rule name", textInput(rule.id, (v) => {
        rule.id = v;
        this._markDirty();
      }, "e.g. evening_dusk", z.file.readOnly)),
      field("Scope", selectBox([{ id: "area", label: "Per room" }, { id: "house", label: "Whole house" }], rule.scope, (v) => {
        rule.scope = v;
        this._markDirty();
      }, z.file.readOnly)),
      field("Domain", selectBox(z.schema.domains, rule.domain, (v) => {
        rule.domain = v;
        this._markDirty();
      }, z.file.readOnly)),
    );
    body.appendChild(row);

    // conditions
    body.appendChild(sectionLabel("When — all conditions must match"));
    rule.conditions.forEach((b, i) => body.appendChild(this._conditionRow(rule.conditions, i, rule)));
    const oderBox = document.createElement("div");
    oderBox.className = "de-row";
    if (!z.file.readOnly) {
      oderBox.append(
        button("+ Condition", { onclick: () => { rule.conditions.push({ key: "area.occupied", neg: false, kind: "is", value: true }); this._markDirty(); } }),
        button("+ OR group", { onclick: () => { rule.or.push({ conditions: [{ key: "house.at_home", neg: false, kind: "is", value: true }], or: [] }); this._markDirty(); } }),
      );
    }
    body.appendChild(oderBox);

    // or groups
    rule.or.forEach((group, gi) => {
      const box = document.createElement("div");
      box.className = "de-group";
      const boxHead = document.createElement("div");
      boxHead.className = "de-group-head";
      boxHead.appendChild(document.createTextNode(`Additionally: at least one condition from OR group ${gi + 1}`));
      if (!z.file.readOnly) {
        boxHead.appendChild(button("–", { onclick: () => { rule.or.splice(gi, 1); this._markDirty(); } }));
      }
      box.appendChild(boxHead);
      group.conditions.forEach((b, i) => box.appendChild(this._conditionRow(group.conditions, i, group)));
      if (!z.file.readOnly) {
        box.appendChild(button("+ Condition in group", { onclick: () => { group.conditions.push({ key: "area.lux", neg: false, kind: "is", value: 50 }); this._markDirty(); } }));
      }
      body.appendChild(box);
    });

    // actions (then)
    body.appendChild(sectionLabel("Then — the intent"));
    const domSchema = z.schema.domains.find((d) => d.id === rule.domain);
    if (domSchema) {
      for (const fieldSchema of domSchema.actions) {
        body.appendChild(this._actionRow(rule, fieldSchema));
      }
    }
    body.appendChild(
      field("Reason (free text, shown in diagnostics)", textInput(rule.reason, (v) => { rule.reason = v; this._markDirty(); }, "e.g. dusk", z.file.readOnly)),
    );

    // release
    const tokens = (z.schema.release[rule.domain] || [])[0];
    if (tokens || rule.release) {
      body.appendChild(sectionLabel("Release — optional return"));
      if (!rule.release) {
        if (!z.file.readOnly) {
          body.appendChild(button("+ Add release", { onclick: () => {
            rule.release = { when: [], return: z.schema.release[rule.domain]?.[0] ?? "open" };
            this._markDirty();
          } }));
        }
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
          boxHead.appendChild(document.createTextNode(gi === 0 ? "Release, when:" : "… or when:"));
          if (!z.file.readOnly) boxHead.appendChild(button("–", { onclick: () => { group.conditions.length = 0; this._markDirty(); } }));
          box.appendChild(boxHead);
          group.conditions.forEach((b, i) => box.appendChild(this._conditionRow(group.conditions, i, group)));
          if (!z.file.readOnly) box.appendChild(button("+ Condition", { onclick: () => { group.conditions.push({ key: "sun.elevation", neg: false, kind: "range", values: [0, 5] }); this._markDirty(); } }));
          body.appendChild(box);
        }
        const retRow = document.createElement("div");
        retRow.className = "de-row";
        retRow.append(
          field("Return", selectBox((z.schema.release[rule.domain] || ["open", "closed"]).map((t) => ({ id: t, label: t })), rule.release.return, (v) => {
            rule.release.return = v;
            this._markDirty();
          }, z.file.readOnly)),
        );
        if (!z.file.readOnly) {
          retRow.appendChild(button("Remove release", { class: "de-danger", onclick: () => { rule.release = null; this._markDirty(); } }));
        }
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
      chip2.textContent = "erweiterte Condition (YAML): " + JSON.stringify(b.raw);
      row.appendChild(chip2);
      if (!z.file.readOnly) row.appendChild(iconButton("🗑", () => { list.splice(index, 1); this._markDirty(); }));
      return row;
    }
    const factList = z.schema.facts;
    const faktSel = document.createElement("select");
    for (const scope of ["area", "house"]) {
      const og = document.createElement("optgroup");
      og.label = scope === "area" ? "Raum" : "House / Sun / Wetter";
      for (const f of factList.filter((x) => x.scope === scope)) og.appendChild(new Option(f.label, f.key));
      faktSel.appendChild(og);
    }
    faktSel.value = b.key;
    if (!faktSel.value) faktSel.value = "area.occupied";
    faktSel.disabled = !!z.file.readOnly;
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
      for (const op of ops) opSel.appendChild(new Option(OPERATOR_LABEL[op] ?? op, op));
      opSel.value = b.kind === "range" ? "between" : b.kind === "list" ? "in" : b.kind === "compare" ? b.op : "is";
      opSel.disabled = !!z.file.readOnly;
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

    if (schema.helper && !z.file.readOnly) {
      row.appendChild(
        button(schema.helper === "azimuth" ? "Sun compass" : "Sun elevation presets", {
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
    kbox.disabled = !!z.file.readOnly;
    kbox.addEventListener("change", () => { b.neg = kbox.checked; this._markDirty(); });
    neg.append(kbox, document.createTextNode(" not"));
    row.appendChild(neg);
    if (!z.file.readOnly) row.appendChild(iconButton("🗑", () => { list.splice(index, 1); this._markDirty(); }));
    return row;
  }

  _valueControl(b, schema) {
    const wrap = document.createElement("span");
    wrap.className = "de-row";
    const readOnly = !!this._state.file.readOnly;
    if (schema.type === "bool") {
      const sel = document.createElement("select");
      sel.append(new Option("yes", "1"), new Option("no", "0"));
      sel.value = (b.kind === "is" ? b.value : true) ? "1" : "0";
      sel.disabled = readOnly;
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
        box.disabled = readOnly;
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
      const el = textInput(b.value ?? "", (v) => { b.kind = "is"; b.value = v; this._markDirty(); }, "value", readOnly);
      wrap.appendChild(el);
      return wrap;
    }
    // numeric (number / degrees)
    if (b.kind === "range") {
      const lo = numberInput(b.values[0], (v) => { b.values[0] = v; this._markDirty(); }, schema, readOnly, "from");
      const hi = numberInput(b.values[1], (v) => { b.values[1] = v; this._markDirty(); }, schema, readOnly, "to");
      wrap.append(lo, document.createTextNode("–"), hi);
      return wrap;
    }
    if (b.kind === "list") {
      b.kind = "is";
    }
    if (b.kind === "is") {
      if (schema.type === "degrees" || schema.type === "number") {
        wrap.append(numberInput(b.value ?? 0, (v) => { b.value = v; this._markDirty(); }, schema, readOnly));
      } else {
        wrap.append(textInput(String(b.value ?? ""), (v) => { b.value = v; this._markDirty(); }, "value", readOnly));
      }
      return wrap;
    }
    // compare
    const boundBox = document.createElement("label");
    boundBox.className = "de-neg";
    const kbox = document.createElement("input");
    kbox.type = "checkbox";
    kbox.checked = !!b.bound;
    kbox.disabled = readOnly;
    kbox.addEventListener("change", () => { b.bound = kbox.checked; this._markDirty(); });
    boundBox.append(kbox, document.createTextNode("threshold"));
    if (b.bound) {
      wrap.append(boundBox, textInput(String(b.value ?? ""), (v) => { b.value = v; this._markDirty(); }, "lux_min", readOnly));
    } else {
      wrap.append(boundBox, numberInput(b.value ?? 0, (v) => { b.value = v; this._markDirty(); }, schema, readOnly));
    }
    return wrap;
  }

  _actionRow(rule, fieldSchema) {
    const z = this._state;
    const readOnly = !!z.file.readOnly;
    const row = document.createElement("div");
    row.className = "de-row";
    const isSet = Object.prototype.hasOwnProperty.call(rule.intent, fieldSchema.key);
    if (fieldSchema.type !== "bool") {
      const box = document.createElement("input");
      box.type = "checkbox";
      box.checked = isSet;
      box.disabled = readOnly;
      box.addEventListener("change", () => {
        if (box.checked) rule.intent[fieldSchema.key] = fieldSchema.opts ? fieldSchema.opts[0] : Number(fieldSchema.min ?? 0);
        else delete rule.intent[fieldSchema.key];
        this._markDirty();
      });
      row.appendChild(box);
    }
    row.appendChild(labelText(fieldSchema.label));
    if (!isSet && fieldSchema.type !== "bool") return row;
    if (fieldSchema.type === "bool") {
      const sel = document.createElement("select");
      sel.append(new Option("on", "1"), new Option("off", "0"));
      sel.value = rule.intent[fieldSchema.key] ? "1" : "0";
      sel.disabled = readOnly;
      sel.addEventListener("change", () => { rule.intent[fieldSchema.key] = sel.value === "1"; this._markDirty(); });
      row.appendChild(sel);
    } else if (fieldSchema.opts) {
      const sel = document.createElement("select");
      for (const opt of fieldSchema.opts) sel.appendChild(new Option(opt, opt));
      sel.value = rule.intent[fieldSchema.key];
      sel.disabled = readOnly;
      sel.addEventListener("change", () => { rule.intent[fieldSchema.key] = sel.value; this._markDirty(); });
      row.appendChild(sel);
    } else if (fieldSchema.type === "text") {
      row.appendChild(textInput(String(rule.intent[fieldSchema.key] ?? ""), (v) => { rule.intent[fieldSchema.key] = v; this._markDirty(); }, "…", readOnly));
    } else {
      row.appendChild(numberInput(Number(rule.intent[fieldSchema.key] ?? 0), (v) => { rule.intent[fieldSchema.key] = v; this._markDirty(); }, fieldSchema, readOnly));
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
      onApply: (result) => {
        if (typeof result === "object" && result.kind === "or") {
          const rule = this._ruleFor(b);
          if (rule && rule.or.length) {
            this._showStatus({ kind: "error", text: "This rule already has OR groups — a sector crossing north needs a rule without OR groups." });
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
    const name = window.prompt("File name (ends in .yaml):", "my-ruleset.yaml");
    if (!name) return;
    this._state.file = { name, rules: [], errors: [], isNew: true, readOnly: false, text: "" };
    this._state.expert = false;
    this._state.dirty = true;
    this._showStatus(null);
    this._render();
  }

  async _pickFile(value) {
    if (!value) { this._state.file = null; this._render(); return; }
    const readOnly = value.startsWith("!");
    const name = readOnly ? value.slice(1) : value;
    const resp = await this._api(`ruleset/${encodeURIComponent(name)}`);
    if (!resp.ok) {
      this._showStatus({ kind: "error", text: resp.data?.message || "Failed to load the file." });
      return;
    }
    this._state.file = {
      name: resp.data.file,
      rules: (resp.data.rules || []).map(ruleFromRaw),
      fehler: resp.data.errors || [],
      text: resp.data.text,
      isNew: false,
      readOnly: readOnly || resp.data.read_only,
    };
    this._state.expert = false;
    this._state.dirty = false;
    this._showStatus(null);
    this._render();
  }

  async _deleteFile() {
    const z = this._state;
    if (!z.file || z.file.readOnly) return;
    if (!window.confirm(`${z.file.name}  really delete?`)) return;
    const resp = await this._api(`ruleset/${encodeURIComponent(z.file.name)}`, { method: "DELETE" });
    if (!resp.ok) {
      this._showStatus({ kind: "error", text: resp.data?.message || "Delete failed." });
      return;
    }
    z.file = null;
    z.dirty = false;
    await this._filesLaden();
    this._showStatus({ kind: "ok", text: "File deleted — rules reloaded." });
    this._render();
  }

  async _copy() {
    const z = this._state;
    const names = z.files.builtin.map((d) => d.file);
    if (!names.length) return;
    const src = window.prompt(`Which built-in ruleset to copy?\n${names.join("\n")}`, names[0]);
    if (!src) return;
    const resp = await this._api(`ruleset/${encodeURIComponent(src)}`);
    if (!resp.ok) return;
    const dst = (window.prompt("Save as new file named:", "copy-" + src) || "").trim();
    if (!dst) return;
    z.file = {
      name: dst.endsWith(".yaml") ? dst : `${dst}.yaml`,
      rules: (resp.data.rules || []).map(ruleFromRaw),
      errors: [],
      text: "",
      isNew: true,
      readOnly: false,
    };
    z.dirty = true;
    this._showStatus(null);
    this._render();
  }

  async _save() {
    const z = this._state;
    if (!z.file || z.file.readOnly) return;
    let body;
    if (z.expert) body = { text: z.expertText };
    else body = { rules: z.file.rules.map(rawFromRule) };
    const resp = await this._api(`ruleset/${encodeURIComponent(z.file.name)}`, {
      method: "POST",
      body: JSON.stringify(body),
    });
    if (!resp.ok) {
      const fehler = resp.data?.errors || [resp.data?.message || "Unknown error"];
      this._showStatus({ kind: "error", text: "Not saved — " + fehler.join(" · ") });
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
    this._showStatus({ kind: "ok", text: "Saved and active." });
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
