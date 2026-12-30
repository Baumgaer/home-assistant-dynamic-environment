// Headless render check for the editor panel (round 21).
//
// `node --check` only proves the file parses — the round-21 bug (a
// function passed where selectBox expected an array) was a runtime
// crash that blanked the whole room list. This harness stubs the DOM
// just enough to render one cover row with the real panel code and
// fail loudly when a row throws. Run: node scripts/check_panel_render.js
"use strict";
const path = require("path");

class El {
    constructor(tag) {
        this.tagName = String(tag).toUpperCase();
        this.children = [];
        this.attrs = {};
        this.style = {};
        this.dataset = {};
        this._classes = new Set();
        this.classList = {
            add: (...c) => c.forEach((x) => this._classes.add(x)),
            remove: (...c) => c.forEach((x) => this._classes.delete(x)),
            toggle: (c, on) => (on ? this._classes.add(c) : this._classes.delete(c)),
            contains: (c) => this._classes.has(c),
        };
    }
    get className() {
        return [...this._classes].join(" ");
    }
    set className(v) {
        this._classes = new Set(String(v).split(/\s+/).filter(Boolean));
    }
    set textContent(v) {
        this._text = v;
        this.children = [];
    }
    get textContent() {
        return this._text ?? this.children.map((c) => c.textContent).join("");
    }
    append(...kids) {
        for (const k of kids) k.parentNode = this;
        this.children.push(...kids);
    }
    appendChild(kid) {
        kid.parentNode = this;
        this.children.push(kid);
        return kid;
    }
    prepend(kid) {
        kid.parentNode = this;
        this.children.unshift(kid);
    }
    replaceChildren(...kids) {
        for (const k of this.children) if (k) k.parentNode = null;
        for (const k of kids) k.parentNode = this;
        this.children = kids;
    }
    removeChild(kid) {
        this.children = this.children.filter((c) => c !== kid);
        if (kid) kid.parentNode = null;
    }
    insertBefore(kid, ref) {
        kid.parentNode = this;
        const i = ref ? this.children.indexOf(ref) : -1;
        if (i < 0) this.children.push(kid);
        else this.children.splice(i, 0, kid);
        return kid;
    }
    replaceWith(...nodes) {
        const p = this.parentNode;
        if (!p) return;
        const i = p.children.indexOf(this);
        this.parentNode = null;
        for (const n of nodes) n.parentNode = p;
        p.children.splice(i, 1, ...nodes);
    }
    remove() {
        const p = this.parentNode;
        if (p) p.children = p.children.filter((c) => c !== this);
        this.parentNode = null;
    }
    addEventListener() {}
    removeEventListener() {}
    setAttribute(k, v) {
        this.attrs[k] = v;
        // like the real DOM: the class attribute and className are one thing
        if (k === "class") this.className = v;
    }
    getAttribute(k) {
        return this.attrs[k];
    }
    querySelector(sel) {
        const want = String(sel || "");
        const match = (node) => {
            if (want.startsWith(".")) return node._classes && node._classes.has(want.slice(1));
            return node.tagName === want.toUpperCase();
        };
        const walk = (node) => {
            for (const c of node.children || []) {
                if (match(c)) return c;
                const found = walk(c);
                if (found) return found;
            }
            return null;
        };
        return walk(this);
    }
    querySelectorAll() {
        return [];
    }
    closest() {
        return null;
    }
    focus() {}
    blur() {}
    scrollIntoView() {}
    getBoundingClientRect() {
        return { top: 0, left: 0, width: 100, height: 20, bottom: 20, right: 100 };
    }
    setCustomStyles() {}
    updateComplete = Promise.resolve();
}

const registry = {};
global.HTMLElement = class {
    attachShadow() {
        const root = new El("shadow-root");
        this.shadowRoot = root;
        return root;
    }
};
global.customElements = {
    define: (name, cls) => {
        cls.tag = name;
        registry[name] = cls;
    },
    get: (name) => registry[name],
};
global.Option = class extends El {
    constructor(label, value) {
        super("option");
        this.label = label;
        this.value = value;
        this._text = label; // so option labels are readable in textContent too
    }
};
global.document = {
    createElement: (tag) => new El(tag),
    createElementNS: (ns, tag) => {
        const e = new El(tag);
        e.setAttributeNS = (_ns, k, v) => {
            e.attrs[k] = v;
        };
        return e;
    },
    createDocumentFragment: () => new El("#fragment"),
    createTextNode: (t) => ({ textContent: t }),
    getElementById: () => null,
    querySelector: () => null,
    addEventListener: () => {},
    head: new El("head"),
    body: new El("body"),
    documentElement: new El("html"),
};
global.window = {
    addEventListener: () => {},
    location: { path: "/lovelace/dynamic-environment-editor", search: "" },
    history: { pushState: () => {} },
    matchMedia: () => ({ matches: false, addListener: () => {}, addEventListener: () => {} }),
    customElements: global.customElements,
    __dePanel: {},
};
global.location = global.window.location;
global.history = global.window.history;
Object.defineProperty(globalThis, "navigator", {
    value: { language: "en" },
    configurable: true,
});
global.localStorage = {
    getItem: () => null,
    setItem: () => {},
    removeItem: () => {},
};
global.fetch = async () => ({ status: 200, json: async () => ({}) });
global.matchMedia = global.window.matchMedia;
global.requestAnimationFrame = (cb) => cb();

const PANEL = path.join(
    __dirname,
    "..",
    "custom_components",
    "dynamic_environment",
    "editor_panel"
);
require(path.join(PANEL, "compass.js"));
require(path.join(PANEL, "panel.js"));

const Cls = registry["dynamic-environment-editor"];
if (!Cls) {
    console.error("FAIL: panel did not register dynamic-environment-editor");
    process.exit(1);
}
const view = new Cls();
view._cfgDirty = () => {};
view._cfgEdited = () => {};
view._hass = {
    states: {
        "cover.kitchen_west": {
            entity_id: "cover.kitchen_west",
            attributes: { friendly_name: "Kitchen West" },
        },
        "binary_sensor.kitchen_window": {
            entity_id: "binary_sensor.kitchen_window",
            attributes: {},
        },
    },
};

// one cover's sheet body exactly as the device sheet renders it: an
// active opening with the night schedule and the counting-direction
// select of D-2026-66 (D-2026-79: the inline row moved into the sheet)
const window_ = {
    id: "west",
    cover: "cover.kitchen_west",
    kind: "window",
    shading: true,
    night: true,
    down_at: "time",
    down_time: "22:00",
    up_at: "dawn",
    up_time: "07:00",
    cover_position_mode: "auto",
    contact: "binary_sensor.kitchen_window",
    azimuth: 270,
    sector: 90,
    position: 40,
    pos_min: 10,
    pos_max: 90,
    elev_min: null,
    elev_max: null,
};
const area = {
    class: "living",
    domains: { shading: true },
    membership: [],
    roles: {},
    windows: [window_],
    bounds: {},
    zones: {},
};
const byCover = new Map([[window_.cover, window_]]);

let row;
try {
    row = { children: view._coverControls("kitchen", area, window_) };
} catch (err) {
    console.error("FAIL: _coverControls threw:", err);
    process.exit(1);
}
function walk(node, out) {
    if (!node || typeof node !== "object") return out;
    if (node.tagName === "SELECT") out.push(node);
    (node.children || []).forEach((c) => walk(c, out));
    return out;
}
const selects = walk(row, []);
const dirSelect = selects.find((s) =>
    (s.children || []).some((o) => o.value === "closed_zero")
);
if (!dirSelect) {
    console.error(
        `FAIL: cover row has no position-direction select (${selects.length} selects rendered)`
    );
    process.exit(1);
}
console.log(
    `PANEL RENDER OK: cover row with ${selects.length} selects, direction options ` +
    JSON.stringify((dirSelect.children || []).map((o) => o.value))
);

// the row's mini compass is a live reading of the same face: applying a
// new face on the big dial must hand the old dial's place to a fresh one
// (it used to keep pointing at the previous direction inside the sheet)
function wedgePath(node) {
    let found = null;
    (function walkDial(n) {
        for (const c of n.children || []) {
            const cls = String((c.attrs && c.attrs.class) || "") + " " + c.className;
            if (/(^|\s)de-wedge(\s|$)/.test(cls.trim())) {
                found = c;
                return;
            }
            walkDial(c);
            if (found) return;
        }
    })(node);
    return found ? String(found.attrs.d || "") : null;
}
const dialWin = { ...window_, azimuth: 90, sector: 90 };
const oldDial = view._miniCompass(dialWin, null);
const sheet = new El("div");
sheet.appendChild(oldDial);
const wedgeBefore = wedgePath(oldDial);
if (!oldDial || !wedgeBefore) {
    console.error("FAIL: _miniCompass rendered no wedge to compare");
    process.exit(1);
}
dialWin.azimuth = 45; // what the dialog's apply does before replacing
oldDial.replaceWith(view._miniCompass(dialWin, null));
const newDial = sheet.children[0];
if (newDial === oldDial || !newDial || wedgePath(newDial) === wedgeBefore) {
    console.error("FAIL: mini compass kept pointing at the old face");
    process.exit(1);
}
console.log("PANEL RENDER OK: mini compass follows the big dial (90° → 45°)");

// ---------------------------------------------------------------------------
// Full page render (round 24): the floors redesign is exactly the class of
// change that blanked the page once — render the whole editor against a
// realistic payload and fail loudly when any card throws.
const ROLE_SPEC = (domains, prefixes) => ({
    prefixes,
    device_classes: [],
    domains,
    ui: false,
});
const fullCfg = {
    config: {
        version: 1,
        global: {
            persons: [
                {
                    person: "person.rene",
                    wake_times: [
                        { days: [0, 1, 2, 3, 4], start: "06:30", end: "07:30" },
                        { days: [5, 6], start: "08:00", end: "09:00" },
                    ],
                    bed_sides: [{ name: "left", side: "left", entity: "binary_sensor.bed_left" }],
                    alarm: "binary_sensor.alarm",
                    bedroom: "kitchen",
                },
            ],
            zones: { sofa: { presence: ["binary_sensor.lr_sofa"], rooms: ["kitchen"], sleep: false } },
            floors: { ground: { cleaner: "vacuum.roomba", cleaning_calendar: "calendar.clean" } },
            mode_scripts: [{ mode: "Sleep", entity: "script.goodnight" }],
            sleep_gate: [{ entity: "media_player.bedroom", state: "playing", for_min: 10 }],
        },
        areas: {
            kitchen: {
                class: "inhabited",
                domains: { lighting: true, shading: true, heating: true, tasks: true, notifications: true },
                membership: [],
                roles: {},
                windows: [window_],
                entities: {
                    "cover.kitchen_west": { role: "", light_type: "main", zone: "", kind: "window" },
                    "light.kitchen_ceiling": { role: "", light_type: "main", zone: "sofa", kind: "window" },
                },
                opt_out: ["light.kitchen_strip"],
                bounds: {},
                learned: {},
            },
            cellar: {
                class: "inhabited",
                domains: { lighting: true },
                membership: [],
                roles: {},
                windows: [],
                entities: {},
                opt_out: [],
                bounds: {},
                learned: {},
            },
        },
        graph: { edges: [{ sensor: "binary_sensor.hall", between: ["kitchen"] }] },
    },
    ha_areas: [
        { id: "kitchen", name: "Kitchen", floor_id: "ground", configured: true },
        { id: "cellar", name: "Cellar", floor_id: null, configured: true },
        { id: "attic", name: "Attic", floor_id: "ground", configured: false },
    ],
    ha_floors: [{ id: "ground", name: "Ground", level: 0 }],
    area_entities: {
        kitchen: [
            { id: "cover.kitchen_west", domain: "cover", name: "Kitchen West", device_class: "blind" },
            { id: "light.kitchen_ceiling", domain: "light", name: "Ceiling", device_class: null },
            { id: "light.kitchen_strip", domain: "light", name: "Strip", device_class: null },
            { id: "binary_sensor.kitchen_window", domain: "binary_sensor", name: "Window", device_class: "window" },
            { id: "binary_sensor.kitchen_motion", domain: "binary_sensor", name: "Motion", device_class: "motion" },
            { id: "sensor.kitchen_temperature", domain: "sensor", name: "Temp", device_class: "temperature" },
            { id: "switch.kitchen_plug", domain: "switch", name: "Plug", device_class: "outlet" },
            { id: "switch.kitchen_power", domain: "switch", name: "Power Strip", device_class: null },
            { id: "climate.kitchen_thermostat", domain: "climate", name: "Thermostat", device_class: null },
            { id: "media_player.kitchen_speaker", domain: "media_player", name: "Speaker", device_class: null },
        ],
    },
    proposals: {},
    meta: {
        classes: ["inhabited", "mixed", "transit"],
        domains: ["lighting", "shading", "heating", "tasks", "notifications"],
        modes: ["Auto", "Away", "Sleep"],
        light_types: ["main", "ambient", "task", "night"],
        promote_after_min: 10,
        demote_after_min: 15,
        roles: {
            main_light: ROLE_SPEC(["lighting"], ["light"]),
            ambient_light: ROLE_SPEC(["lighting"], ["light"]),
            task_light: ROLE_SPEC(["lighting"], ["light"]),
            night_light: ROLE_SPEC(["lighting"], ["light"]),
            presence: ROLE_SPEC(["lighting", "heating"], ["binary_sensor"]),
            motion: ROLE_SPEC(["lighting"], ["binary_sensor"]),
            bed: ROLE_SPEC(["lighting"], ["binary_sensor"]),
            illuminance: ROLE_SPEC(["lighting"], ["sensor"]),
            window_contact: ROLE_SPEC(["shading", "heating"], ["binary_sensor"]),
            door_contact: ROLE_SPEC(["shading", "heating"], ["binary_sensor"]),
            blinds: { prefixes: ["cover"], device_classes: [], domains: ["shading"], ui: true },
            thermostats: ROLE_SPEC(["heating"], ["climate"]),
            cleaner: ROLE_SPEC(["tasks"], ["vacuum"]),
            cleaning_calendar: ROLE_SPEC(["tasks"], ["calendar"]),
            speaker: ROLE_SPEC(["notifications"], ["media_player"]),
            push: ROLE_SPEC(["notifications"], ["notify"]),
        },
        bounds: {
            // grouped bounds (D-2026-139): the panel renders one titled
            // section per group; shade_position stays ungrouped on purpose
            // so the plain comfort-ranges section is covered as well
            lux_min: { domain: "lighting", default: 10, min: 0, max: 1000, step: 5, unit: "lx", ui: true, group: "daylight" },
            dim_min_pct: { domain: "lighting", default: 30, min: 0, max: 100, step: 1, unit: "%", ui: true, group: "brightness" },
            night_dim_cap: { domain: "lighting", default: 20, min: 0, max: 100, step: 1, unit: "%", ui: true, group: "night" },
            shade_position: { domain: "shading", default: 40, min: 0, max: 100, step: 1, unit: "%", ui: true, dash: true },
            comfort_temp: { domain: "heating", default: 21, min: 5, max: 30, step: 0.5, unit: "°C", temp: "abs", ui: true, group: "temps" },
            eco_delay_min: { domain: "heating", default: 30, min: 0, max: 240, step: 1, unit: "min", ui: true, group: "eco" },
            reheat_lead_min: { domain: "heating", default: 45, min: 0, max: 240, step: 1, unit: "min", ui: true, group: "reheat" },
        },
    },
};
// a mislabelled lamp retires to plain fact (D-2026-105): the fake lamp
// must not ride the lighting row — it rests among the facts alone
fullCfg.area_entities.kitchen.push({
    id: "light.kitchen_deco",
    domain: "light",
    name: "Deco Fake",
    device_class: null,
});
fullCfg.config.areas.kitchen.entities = {
    "light.kitchen_deco": { role: "none", light_type: "main", zone: "", kind: "window" },
    // a switch that says it is a socket (D-2026-109): a fact, never a device
    "switch.kitchen_power": { role: "outlet", light_type: "main", zone: "", kind: "window" },
};
view._state = {
    // production renders from the fetched catalogue, not the literals:
    // load the real strings so dynamic keys (domain_helps, class_names)
    // resolve exactly as they will in a browser
    strings: require(path.join(PANEL, "..", "strings.json")),
    expanded: new Set(),
    cfgDirty: false,
    status: null,
    cfg: fullCfg,
};
view._$ = () => new El("div");
view._$status = new El("div");
view._$dirty = new El("div");
view._$content = new El("div");
view._showStatus = () => {};
view._renderFooter = () => {};
try {
    view._render();
} catch (err) {
    console.error("FAIL: _render threw:", err);
    process.exit(1);
}

// the sky-witness switch (D-2026-160) sits under the room's covers, not
// above them: the head stays plain, the tail opens with the switch
{
    const head = view._shadingBody("kitchen", area, "head");
    const tail = view._shadingBody("kitchen", area, "tail");
    if (head.textContent.includes("partly cloudy")) {
        console.error("FAIL: the partly cloudy switch still sits above the covers");
        process.exit(1);
    }
    if (!tail.textContent.includes("partly cloudy")) {
        console.error("FAIL: the partly cloudy switch is not under the covers");
        process.exit(1);
    }
    const firstNeg = (tail.children || []).find((c) =>
        String(c.className || "").includes("de-neg")
    );
    if (!firstNeg || !firstNeg.textContent.includes("partly cloudy")) {
        console.error("FAIL: the partly cloudy switch does not lead the tail");
        process.exit(1);
    }
}
console.log("PANEL RENDER OK: partly cloudy switch leads the shading tail");

// sections start folded now — open them all so the dump still reads
// every body, exactly as a user who expands the page would
(() => {
    const openAll = (node) => {
        if (typeof node.setOpen === "function") node.setOpen(true);
        for (const c of node.children || []) openAll(c);
    };
    openAll(view._$content);
})();
// the redesign must actually be in the tree: floors card + global zones
// card + per-domain device rows (D-2026-78) + facts + person card +
// an auto-listed new room (D-2026-77)
const pageText = view._$content.textContent;
for (const needle of [
    "Global configuration",
    "Ground",
    "Rooms without a floor",
    "Vacuum robot for this floor",
    "Attic",
    "Lighting",
    "Sensors & facts",
    "Sleeps in",
    "Wake times",
    "Kitchen West",
    // every controller opens with its own sentence (D-2026-139)
    "Automatic lighting in this room",
    "Room heating: the thermostats follow",
    "Cleaning of this room: the floor's robot",
    "Messages in this room",
    // floors wrap their wide settings in a collapsible cleaning card (D-2026-139)
    "Floor-specific configuration",
    "Failed attempts",
    // sub-blocks read as full headed sections, like on the floors (D-2026-139)
    "Comfort ranges",
    "Devices & roles",
    "Before each attempt",
    // lighting and heating cluster their bounds into titled groups (D-2026-139)
    "Daylight thresholds",
    "Brightness range",
    "Night and transit",
    "Temperatures",
    "Eco behaviour",
    "Reheating & ventilation",
]) {
    if (!pageText.includes(needle)) {
        console.error(`FAIL: rendered page misses ${JSON.stringify(needle)}`);
        process.exit(1);
    }
}
// a free-standing field help must carry the help style itself - the
// per-row rules only apply inside a .de-fieldRow (D-2026-139)
const panelSource = require("fs").readFileSync(path.join(PANEL, "panel.js"), "utf8");
if (!/\.de-fieldHelp \{ font-size/.test(panelSource)) {
    console.error("FAIL: base .de-fieldHelp rule missing - checkbox help renders unstyled");
    process.exit(1);
}
// the device sheet: light (type + zone), cover (full opening editor)
// and sensor (role) all render without throwing
const kitchen = fullCfg.config.areas.kitchen;
for (const ent of fullCfg.area_entities.kitchen) {
    try {
        view._deviceSheet("kitchen", kitchen, ent);
    } catch (err) {
        console.error(`FAIL: _deviceSheet(${ent.id}) threw:`, err);
        process.exit(1);
    }
}
// the promoted plug lamp (D-2026-104): the sheet follows the lamp
// decision — role conversion before, kind and zone after promotion
const plug = fullCfg.area_entities.kitchen.find((e) => e.id === "switch.kitchen_plug");
kitchen.entities = kitchen.entities || {};
kitchen.entities["switch.kitchen_plug"] = {
    role: "ambient_light",
    light_type: "main",
    zone: "",
    kind: "window",
};
try {
    view._deviceSheet("kitchen", kitchen, plug);
} catch (err) {
    console.error("FAIL: promoted _deviceSheet(switch.kitchen_plug) threw:", err);
    process.exit(1);
}
// the retired fake lamp (D-2026-105): it never joins the lighting and
// is listed once only — among the facts
const deco = fullCfg.area_entities.kitchen.find((e) => e.id === "light.kitchen_deco");
if (view._promotedTo("lighting", kitchen, deco, fullCfg.meta)) {
    console.error("FAIL: a role-none entity is still promoted to the lighting");
    process.exit(1);
}
const mentions = pageText.split("Deco Fake").length - 1;
if (mentions !== 1) {
    console.error(`FAIL: retired lamp should rest in the facts alone, seen ${mentions}x`);
    process.exit(1);
}
if (!pageText.includes("Ceiling")) {
    console.error("FAIL: real lamps must still show in the lighting row");
    process.exit(1);
}
// the type words speak Home Assistant's own naming (D-2026-108): a
// switch is a switch, only the outlet class is a plug, and every
// common sensor class has a household word — no internal key leaks
const badgeCases = [
    [{ id: "switch.a", domain: "switch", device_class: null }, "switch"],
    [{ id: "switch.b", domain: "switch", device_class: "outlet" }, "plug"],
    [{ id: "binary_sensor.c", domain: "binary_sensor", device_class: "window" }, "contact"],
    [{ id: "binary_sensor.d", domain: "binary_sensor", device_class: "motion" }, "motion sensor"],
    [{ id: "binary_sensor.e", domain: "binary_sensor", device_class: "smoke" }, "smoke alarm"],
    [{ id: "binary_sensor.f", domain: "binary_sensor", device_class: "vibration" }, "detector"],
    [{ id: "sensor.g", domain: "sensor", device_class: "temperature" }, "temperature"],
    [{ id: "sensor.h", domain: "sensor", device_class: "carbon_dioxide" }, "air quality"],
    [{ id: "sensor.i", domain: "sensor", device_class: null }, "sensor"],
    [{ id: "fan.j", domain: "fan", device_class: null }, "fan"],
    [{ id: "cover.k", domain: "cover", device_class: "blind" }, "window"],
    [{ id: "light.l", domain: "light", device_class: null }, "lamp"],
];
for (const [ent, want] of badgeCases) {
    const got = view._entityBadge(kitchen, ent);
    if (got !== want) {
        console.error(
            `FAIL: badge(${ent.id}) says ${JSON.stringify(got)}, want ${JSON.stringify(want)}`
        );
        process.exit(1);
    }
}
// a retired entity shows its retirement, not the internal key "none"
kitchen.entities["light.retired_probe"] = { role: "none" };
const retiredBadge = view._entityBadge(
    kitchen,
    { id: "light.retired_probe", domain: "light", device_class: null },
);
if (retiredBadge !== "no role — fact only") {
    console.error(`FAIL: retired badge says ${JSON.stringify(retiredBadge)}`);
    process.exit(1);
}
delete kitchen.entities["light.retired_probe"];
// the socket truth (D-2026-109): a switch labelled as an outlet rests
// among the facts alone — never steered, never masquerading as a lamp
const socketMentions = pageText.split("Power Strip").length - 1;
if (socketMentions !== 1) {
    console.error(
        `FAIL: socket switch should rest in the facts alone, seen ${socketMentions}x`
    );
    process.exit(1);
}
kitchen.entities["switch.socket_probe"] = { role: "outlet" };
const socketBadge = view._entityBadge(kitchen, {
    id: "switch.socket_probe",
    domain: "switch",
    device_class: null,
});
if (socketBadge !== "plug") {
    console.error(`FAIL: socket badge says ${JSON.stringify(socketBadge)}`);
    process.exit(1);
}
delete kitchen.entities["switch.socket_probe"];
// the sheets' one type question, same everywhere: auto, conversion,
// retirement — details only where the device really is a lamp
const captureSheet = (fn) => {
    let body = null;
    const real = view._sheet;
    view._sheet = (title, subtitle, b, onDone) => {
        body = b;
    };
    try {
        fn();
    } finally {
        view._sheet = real;
    }
    return body ? body.textContent : "";
};
const sheetNeedles = (text, must, mustNot, who) => {
    for (const n of must)
        if (!text.includes(n)) {
            console.error(`FAIL: ${who} sheet misses ${JSON.stringify(n)}`);
            process.exit(1);
        }
    for (const n of mustNot)
        if (text.includes(n)) {
            console.error(`FAIL: ${who} sheet shows ${JSON.stringify(n)} against the rules`);
            process.exit(1);
        }
};
const AUTO = "auto (by device type)";
const NONE = "no role — fact only";
// read the type field's real option values out of the captured sheet:
// the select whose values include "none" is the one being asked here
const sheetOptionIds = (fn) => {
    let body = null;
    const real = view._sheet;
    view._sheet = (title, subtitle, b, onDone) => {
        body = b;
    };
    try {
        fn();
    } finally {
        view._sheet = real;
    }
    const selects = [];
    const walk = (n) => {
        for (const c of n.children || []) {
            if (String(c.tagName).toUpperCase() === "SELECT") selects.push(c);
            walk(c);
        }
    };
    if (body) walk(body);
    for (const sel of selects) {
        const vals = (sel.children || [])
            .filter((o) => String(o.tagName).toUpperCase() === "OPTION")
            .map((o) => o.value);
        if (vals.includes("none")) return vals;
    }
    return [];
};
const wantOptions = (got, want, who) => {
    if (JSON.stringify(got) !== JSON.stringify(want)) {
        console.error(`FAIL: ${who} type options are ${JSON.stringify(got)}, want ${JSON.stringify(want)}`);
        process.exit(1);
    }
};
// the type field per device family (D-2026-109): only a switch may
// state that it is really a plug; every sheet keeps auto and retirement
wantOptions(
    sheetOptionIds(() =>
        view._deviceSheet("kitchen", kitchen, {
            id: "switch.type_probe",
            domain: "switch",
            name: "Probe",
            device_class: null,
        })
    ),
    ["", "leuchte", "outlet", "presence", "window_contact", "door_contact", "none"],
    "switch"
);
// the plug is never a dead end (D-2026-109): a switch labelled as a
// socket can still be asked to become a lamp — the label states what
// hangs there today, the lamp is what it may light tomorrow. And a
// switch may admit it only senses (D-2026-110): the reading roles are
// on offer too, while light and fan keep the plain pair.
kitchen.entities["switch.type_probe"] = { role: "outlet" };
wantOptions(
    sheetOptionIds(() =>
        view._deviceSheet("kitchen", kitchen, {
            id: "switch.type_probe",
            domain: "switch",
            name: "Probe",
            device_class: null,
        })
    ),
    ["", "leuchte", "outlet", "presence", "window_contact", "door_contact", "none"],
    "outlet-labelled switch"
);
delete kitchen.entities["switch.type_probe"];
// a sensing switch informs — it never parades as a device of the
// controllers that read it; only the drivable lamp joins its section
kitchen.entities["binary_sensor.presence_probe"] = { role: "presence" };
kitchen.entities["switch.sensing_probe"] = { role: "window_contact" };
kitchen.entities["switch.lamp_probe"] = { role: "main_light" };
const probe = (id, domain) => ({ id, domain, name: id, device_class: null });
for (const bad of [
    ["binary_sensor.presence_probe", "binary_sensor"],
    ["switch.sensing_probe", "switch"],
]) {
    if (view._promotedTo("lighting", kitchen, probe(...bad), fullCfg.meta)) {
        console.error(`FAIL: ${bad[0]} with a reading role parades as a lamp`);
        process.exit(1);
    }
    if (view._promotedTo("heating", kitchen, probe(...bad), fullCfg.meta)) {
        console.error(`FAIL: ${bad[0]} with a reading role parades in heating`);
        process.exit(1);
    }
}
if (!view._promotedTo("lighting", kitchen, probe("switch.lamp_probe", "switch"), fullCfg.meta)) {
    console.error("FAIL: the promoted plug lamp no longer joins the lighting");
    process.exit(1);
}
delete kitchen.entities["binary_sensor.presence_probe"];
delete kitchen.entities["switch.sensing_probe"];
delete kitchen.entities["switch.lamp_probe"];
wantOptions(
    sheetOptionIds(() =>
        view._deviceSheet("kitchen", kitchen, {
            id: "light.type_probe",
            domain: "light",
            name: "Probe",
            device_class: null,
        })
    ),
    ["", "leuchte", "none"],
    "light"
);
wantOptions(
    sheetOptionIds(() =>
        view._deviceSheet("kitchen", kitchen, {
            id: "fan.type_probe",
            domain: "fan",
            name: "Probe",
            device_class: null,
        })
    ),
    ["", "leuchte", "none"],
    "fan"
);
sheetNeedles(
    captureSheet(() => view._deviceSheet("kitchen", kitchen, deco)),
    [AUTO, NONE],
    ["Light type", "Zone"],
    "retired fake lamp"
);
sheetNeedles(
    captureSheet(() =>
        view._deviceSheet(
            "kitchen",
            kitchen,
            fullCfg.area_entities.kitchen.find((e) => e.id === "light.kitchen_ceiling")
        )
    ),
    [AUTO, NONE, "lamp", "Light type", "Zone"],
    [],
    "real lamp"
);
sheetNeedles(
    captureSheet(() => view._deviceSheet("kitchen", kitchen, plug)),
    [AUTO, NONE, "lamp", "Light type", "Zone"],
    [],
    "promoted plug"
);
// ------------------------------------------------- condition stacks (D-2026-111)
// the legacy sleep-gate row renders inside the new stack and is
// normalised on the way — the old {state} shape never survives a render
const gate0 = fullCfg.config.global.sleep_gate[0];
if (gate0.state !== undefined || gate0.is !== "playing") {
    console.error(`FAIL: legacy gate row survived rendering as ${JSON.stringify(gate0)}`);
    process.exit(1);
}
for (const needle of [
    "Conditions that delay Sleep mode", // the house gate is a stack now
    "Mode scripts", // house and rooms speak one word for their scripts
    "Room-specific configuration", // the room's cards hide under one head
    "no conditions", // a room without a night gate says so
    "Add condition", // the palette stands ready
]) {
    if (!pageText.includes(needle)) {
        console.error(`FAIL: rendered page misses ${JSON.stringify(needle)}`);
        process.exit(1);
    }
}
// rows speak, popups edit: a nested stack reads as one summary line,
// the edit popup carries the children as stack cards, the palette
// offers blocks and conditions with their words
const captureSheetEl = (fn) => {
    let body = null;
    const real = view._sheet;
    view._sheet = (title, subtitle, b, onDone, o) => {
        body = b;
        return { close: () => {} };
    };
    try {
        fn();
    } finally {
        view._sheet = real;
    }
    return body;
};
const nested = {
    and: [
        { entity: "switch.a", is: "on" },
        { time: { from: "22:00", to: "06:00" } },
    ],
};
if (view._condSummary(nested) !== "And · 2") {
    console.error(`FAIL: group summary reads ${JSON.stringify(view._condSummary(nested))}`);
    process.exit(1);
}
const editBody = captureSheetEl(() => view._condEditSheet(nested, () => {}));
const editText = editBody ? editBody.textContent : "";
for (const needle of ["switch.a = on", "Add condition"]) {
    if (!editText.includes(needle)) {
        console.error(`FAIL: the edit popup misses ${JSON.stringify(needle)}`);
        process.exit(1);
    }
}
if (!editBody || !editBody.children.some((c) => (c.attrs?.class || "").includes("de-condCard"))) {
    console.error("FAIL: nested conditions do not stack as cards");
    process.exit(1);
}
// a leaf card is nothing but its head — the entity level never folds,
// it walks into the popup (head click or pencil)
const leafCard = view._condCard({ entity: "switch.a", is: "on" }, () => {}, () => {});
if (!(leafCard.attrs?.class || "").includes("de-condLeaf") || leafCard.children.length !== 1) {
    console.error("FAIL: a leaf card folds open or carries more than a head");
    process.exit(1);
}
if (!leafCard.textContent.includes("switch.a = on")) {
    console.error("FAIL: the leaf card's head lost its summary");
    process.exit(1);
}
const pickBody = captureSheetEl(() => view._condPickSheet(() => {}));
const pickText = pickBody ? pickBody.textContent : "";
for (const needle of [
    "Pick a target",
    "Rooms follow the floors in Home Assistant",
    "Time",
    "Attribute value",
    "Unassigned",
    "Entities",
    "Not",
]) {
    if (!pickText.includes(needle)) {
        console.error(`FAIL: the palette misses ${JSON.stringify(needle)}`);
        process.exit(1);
    }
}
// a leaf's form renders — the value leaf shows its comparison and the
// attribute combo without throwing
const leafForm = view._condLeafForm({ entity: "", op: ">", value: "" }, "value");
if (!leafForm.children.length) {
    console.error("FAIL: the value leaf renders no fields");
    process.exit(1);
}
// mode script rows: one script per mode, no conditions (D-2026-118)
const scriptList = [{ mode: "Sleep", entity: "script.goodnight" }];
const scriptRows = view._modeScriptRows(scriptList);
if (scriptRows.box.textContent.includes("Add condition")) {
    console.error("FAIL: a script row still offers a condition");
    process.exit(1);
}
if (scriptRows.isFull()) {
    console.error("FAIL: one bound mode reports the mode list full");
    process.exit(1);
}
scriptRows.add();
if (scriptList.length !== 2 || scriptList[1].mode === "Sleep") {
    console.error("FAIL: the add button did not hand out a free mode");
    process.exit(1);
}
// what never validates never leaves the browser (the save prune)
const hook = global.window.__dePanel;
const kept = hook.pruneConds([
    { entity: "", is: "" }, // half-typed — dropped
    { entity: "switch.a", is: "on", for_min: 5 },
    { and: [{ entity: "", is: "" }] }, // group with nothing whole inside
    { or: [{ entity: "switch.b", is: "off" }, { entity: "", op: ">", value: "" }] },
    { time: { from: "22:00", to: "", days: [] } }, // tidied to its half
    { entity: "sensor.t", op: ">", value: "21" }, // words that are numbers
]);
if (kept.length !== 4) {
    console.error(`FAIL: prune kept ${JSON.stringify(kept)}`);
    process.exit(1);
}
// a passage keeps its rooms, hands its empty watcher over as null and
// lets half-typed rows go (D-2026-171)
const keptPassages = hook.pruneEdges([
    { sensor: "", between: ["kitchen", "hall"] },
    { sensor: "binary_sensor.d", between: ["kitchen"] }, // one room — gone
    { between: [] }, // nothing of a passage — gone
    { between: ["kitchen", "hall", "bed"] },
]);
if (
    keptPassages.length !== 2 ||
  keptPassages.some((e) => e.sensor !== null)
) {
    console.error(`FAIL: passage prune kept ${JSON.stringify(keptPassages)}`);
    process.exit(1);
}
if (kept[0].for_min !== 5 || kept[1].or.length !== 1) {
    console.error("FAIL: prune mangled the survivors");
    process.exit(1);
}
if (kept[2].time.to !== undefined || kept[2].time.days !== undefined) {
    console.error("FAIL: the time window kept its empties");
    process.exit(1);
}
if (kept[3].value !== 21) {
    console.error("FAIL: the numeric word was not read as a number");
    process.exit(1);
}
const keptScripts = hook.pruneScriptRows([
    { mode: "Sleep", entity: "", when: { entity: "a.b", is: "on" } }, // rowless
    { mode: "Away", entity: "script.x", when: { entity: "", is: "" } }, // retired when
    { mode: "Away", entity: "script.newer" }, // the mode's newest row wins
    { mode: "Home", entity: "scene.gone" },
]);
if (
    keptScripts.length !== 2 ||
  keptScripts.some((s) => s.when !== undefined) ||
  keptScripts[0].entity !== "script.newer"
) {
    console.error(`FAIL: script prune says ${JSON.stringify(keptScripts)}`);
    process.exit(1);
}
// ------------------------------------------------------ palette drill-down ---
// the target dialog with registries over a fake socket: floors unfold into
// rooms, a room into devices and state-category entities, the search finds
// its way across scopes, and a pick hands the finished leaf back
El.prototype.addEventListener = function (type, fn) {
    if (!this._handlers) this._handlers = {};
    if (!this._handlers[type]) this._handlers[type] = [];
    this._handlers[type].push(fn);
};
El.prototype.dispatch = function (type, ev) {
    for (const h of (this._handlers || {})[type] || [])
        h({ target: this, stopPropagation: () => {}, touches: [], ...(ev || {}) });
};
// the browser's own event seam: panel code dispatches change events like
// any input does (the blossom of D-2026-164 writes a field and lets the
// field's own handler store it)
El.prototype.dispatchEvent = function (ev) {
    this.dispatch(ev.type, ev);
};
const hasCls = (n, cls) =>
    String((n.attrs && n.attrs.class) || "").includes(cls) ||
  !!(n._classes && n._classes.has(cls));
const findEl = (node, cls) => {
    if (hasCls(node, cls)) return node;
    for (const c of node.children || []) {
        const f = findEl(c, cls);
        if (f) return f;
    }
    return null;
};
const findPickRow = (node, label) => {
    if (hasCls(node, "de-condPickItem") && node.textContent.includes(label))
        return node;
    for (const c of node.children || []) {
        const f = findPickRow(c, label);
        if (f) return f;
    }
    return null;
};
const findFold = (node, label) => {
    if (hasCls(node, "de-condPickFold") && node.textContent.includes(label))
        return node;
    for (const c of node.children || []) {
        const f = findFold(c, label);
        if (f) return f;
    }
    return null;
};
const bad = (what) => {
    console.error(`FAIL: the palette ${what}`);
    process.exit(1);
};
const paletteDrill = async () => {
    view._state.cfg.ha_areas.push({
        id: "bath",
        name: "Bath",
        floor_id: "ground",
        configured: false,
    });
    view._hass.states["light.bath_light"] = {
        entity_id: "light.bath_light",
        attributes: { friendly_name: "Bath light" },
    };
    view._hass.states["sensor.orphan"] = {
        entity_id: "sensor.orphan",
        attributes: {},
    };
    view._hass.callWS = async (msg) => {
        if (msg.type === "config/entity_registry/list")
            return [
                { entity_id: "cover.kitchen_west", area_id: "kitchen", device_id: "dev1", labels: ["shades"] },
                { entity_id: "binary_sensor.kitchen_window", area_id: "kitchen", device_id: "dev1" },
                { entity_id: "light.bath_light", area_id: "bath" },
                { entity_id: "sensor.orphan", device_id: "dev9" },
            ];
        if (msg.type === "config/device_registry/list")
            return [
                { id: "dev1", name_by_user: "Window motor", area_id: "kitchen" },
                { id: "dev9", name: "Stray plug", area_id: null },
            ];
        return [{ label_id: "shades", name: "Shades" }];
    };
    await view._loadEntityAreas();
    if (!view._state.registries) bad("kept its registries unloaded");
    let picked = null;
    const sheet = captureSheetEl(() => view._condPickSheet((n) => (picked = n)));
    const list = findEl(sheet, "de-condPickList");
    if (!list.textContent.includes("Ground")) bad("root lost its floors");
    if (!list.textContent.includes("Shades")) bad("root lost the label registry");
    if (!list.textContent.includes("Unassigned")) bad("root lost the homeless");
    findPickRow(list, "Ground").dispatch("click");
    if (!list.textContent.includes("Kitchen") || !list.textContent.includes("Bath"))
        bad("a floor lost its rooms");
    if (!list.textContent.includes("Window motor")) bad("a floor lost its devices");
    if (!list.textContent.includes("Lights") || !list.textContent.includes("Covers"))
        bad("a floor lost the state categories");
    if (!findEl(sheet, "de-condCrumb").textContent.includes("Back"))
        bad("crumb lost its way back");
    findPickRow(list, "Kitchen").dispatch("click");
    if (!list.textContent.includes("Covers")) bad("a room lost its categories");
    if (!list.textContent.includes("Whether all or at least one entity applies"))
        bad("a category lost its group question");
    const foldBoxOf = () => {
        const b = findFold(list, "Covers");
        return list.children[list.children.indexOf(b) + 1];
    };
    findFold(list, "Covers").dispatch("click");
    if (foldBoxOf().style.display !== "none") bad("a category band did not fold shut");
    findFold(list, "Covers").dispatch("click");
    if (foldBoxOf().style.display === "none") bad("a category band did not open again");
    findPickRow(list, "Kitchen West").dispatch("click");
    if (!picked || picked.entity !== "cover.kitchen_west" || picked.is !== "open")
        bad("a picked cover did not come back as an open state leaf");
    let picked2 = null;
    const sheet2 = captureSheetEl(() => view._condPickSheet((n) => (picked2 = n)));
    const input = findEl(sheet2, "de-condPickSearch");
    input.value = "Bath";
    input.dispatch("input");
    const list2 = findEl(sheet2, "de-condPickList");
    if (!list2.textContent.includes("Bath light")) bad("the search lost the entity");
    if (!list2.textContent.includes("By target")) bad("the search lost the room");
    findPickRow(list2, "Bath light").dispatch("click");
    if (!picked2 || picked2.entity !== "light.bath_light" || picked2.is !== "on")
        bad("a picked light did not come back as an on state leaf");
    let picked3 = null;
    const sheet3 = captureSheetEl(() => view._condPickSheet((n) => (picked3 = n)));
    const list3 = findEl(sheet3, "de-condPickList");
    findPickRow(list3, "Ground").dispatch("click");
    findPickRow(list3, "Kitchen").dispatch("click");
    const coversBand = findFold(list3, "Covers");
    const coversBox = list3.children[list3.children.indexOf(coversBand) + 1];
    findPickRow(coversBox, "Whether all or at least one entity applies").dispatch("click");
    if (
        !picked3 ||
    picked3.scope?.kind !== "area" ||
    picked3.scope?.id !== "kitchen" ||
    !picked3.scope?.domains?.includes("cover") ||
    picked3.match !== "all" ||
    !picked3.is
    )
        bad("the group question came back wrong");
};

// a half-typed group question never leaves the browser either
const keptScope = global.window.__dePanel.pruneConds([
    { scope: { kind: "area", id: "k", domains: ["cover"] }, is: "closed", match: "all" },
    { scope: { kind: "area", id: "" }, is: "closed" }, // nowhere asked
    { scope: { kind: "area", id: "k" }, is: "" }, // no state wanted
]);
if (keptScope.length !== 1)
    bad(`save prune mishandles scope leaves: ${JSON.stringify(keptScope)}`);

// the cover sheet grew two new things (D-2026-163, D-2026-164): the
// facade witness picker and the blossoms that adopt measured values
{
    const findCls = (node, cls) => {
        if (String(node.className || "").includes(cls)) return node;
        for (const c of node.children || []) {
            const found = findCls(c, cls);
            if (found) return found;
        }
        return null;
    };
    const findInput = (node) => {
        if (node.tagName === "INPUT" && node.type === "number") return node;
        for (const c of node.children || []) {
            const found = findInput(c);
            if (found) return found;
        }
        return null;
    };

    // the direct-sun witness row (D-2026-163)
    const sheet = document.createElement("div");
    view._coverControls("kitchen", area, window_).forEach((p) =>
        sheet.appendChild(p)
    );
    if (!sheet.textContent.includes("Direct sun sensor"))
    {
        console.error("FAIL: the cover sheet has no direct sun sensor row");
        process.exit(1);
    }

    // the depth blossom (D-2026-164): the blind reports 30 % open, the
    // field adopts the measured closing degree (70) through its own handler
    view._hass.states["cover.kitchen_west"] = {
        entity_id: "cover.kitchen_west",
        state: "open",
        attributes: { friendly_name: "Kitchen West", current_position: 30 },
    };
    delete window_.position;
    const sheet2 = document.createElement("div");
    view._coverControls("kitchen", area, window_).forEach((p) =>
        sheet2.appendChild(p)
    );
    const depthFlower = findCls(sheet2, "de-grab");
    const depthInput = depthFlower ? findInput(depthFlower.parentNode) : null;
    if (!depthFlower || !depthInput) {
        console.error("FAIL: the shading depth field has no blossom");
        process.exit(1);
    }
    depthFlower.dispatch("click");
    if (window_.position !== 70) {
        console.error(
            `FAIL: the depth blossom stored ${window_.position}, expected 70`
        );
        process.exit(1);
    }

    // the comfort temperature blossom: the room thermometer reports
    // 22.4 °C and the bound adopts it
    view._hass.states["sensor.kitchen_temperature"] = {
        entity_id: "sensor.kitchen_temperature",
        state: "22.4",
        attributes: { device_class: "temperature" },
    };
    const tempArea = {
        class: "living",
        domains: {},
        membership: [],
        roles: {},
        windows: [],
        bounds: {},
        zones: {},
    };
    const tempRow = view._boundRow("kitchen", tempArea, "comfort_temp", fullCfg.meta.bounds.comfort_temp);
    const tempFlower = findCls(tempRow, "de-grab");
    if (!tempFlower) {
        console.error("FAIL: the comfort temperature bound has no blossom");
        process.exit(1);
    }
    tempFlower.dispatch("click");
    if (Number(tempArea.bounds.comfort_temp) !== 22.4) {
        console.error(
            `FAIL: the temperature blossom stored ${tempArea.bounds.comfort_temp}`
        );
        process.exit(1);
    }

    // and the room without a witness: the eyedropper stays visible so the
    // feature can be found — dormant, because nothing is measured
    // right now (D-2026-167)
    const bareRow = view._boundRow("bedroom", tempArea, "comfort_temp", fullCfg.meta.bounds.comfort_temp);
    const bareBtn = findCls(bareRow, "de-grab");
    if (!bareBtn) {
        console.error("FAIL: a witnessless room hides the eyedropper");
        process.exit(1);
    }
    if (!bareBtn.disabled) {
        console.error("FAIL: a witnessless room's eyedropper is not dormant");
        process.exit(1);
    }

    const findAllCls = (node, cls, out = []) => {
        if (String(node.className || "").includes(cls)) out.push(node);
        for (const c of node.children || []) findAllCls(c, cls, out);
        return out;
    };

    // four periwinkles on the position sheet (D-2026-164): the reported
    // place is a proven value for depth, vent pin and both travel limits
    const grabs = findAllCls(sheet2, "de-grab");
    if (grabs.length !== 4) {
        console.error(
            `FAIL: the position sheet has ${grabs.length} blossoms, expected 4`
        );
        process.exit(1);
    }
    grabs[1].dispatch("click"); // the ventilation pin
    if (window_.vent_position !== 70) {
        console.error(`FAIL: the vent blossom stored ${window_.vent_position}`);
        process.exit(1);
    }

    // the lamps bloom too: the ceiling light shines at half power and the
    // dimming floor adopts 50.2 % — median of the room's brightness
    view._hass.states["light.kitchen_ceiling"] = {
        entity_id: "light.kitchen_ceiling",
        state: "on",
        attributes: { friendly_name: "Ceiling", brightness: 128 },
    };
    const dimRow = view._boundRow(
        "kitchen",
        tempArea,
        "dim_min_pct",
        fullCfg.meta.bounds.dim_min_pct
    );
    const dimFlower = findCls(dimRow, "de-grab");
    if (!dimFlower) {
        console.error("FAIL: the dimming floor has no blossom");
        process.exit(1);
    }
    dimFlower.dispatch("click");
    if (Number(tempArea.bounds.dim_min_pct) !== 50.2) {
        console.error(
            `FAIL: the brightness blossom stored ${tempArea.bounds.dim_min_pct}`
        );
        process.exit(1);
    }

    // and measured brightness lends its reading to the lighting bound —
    // the sensor leaves the catalogue afterwards so later pins see the
    // fixture they know
    fullCfg.area_entities.kitchen.push({
        id: "sensor.kitchen_lux",
        domain: "sensor",
        name: "Lux",
        device_class: "illuminance",
    });
    view._hass.states["sensor.kitchen_lux"] = {
        entity_id: "sensor.kitchen_lux",
        state: "320",
        attributes: { friendly_name: "Kitchen Lux", unit_of_measurement: "lx" },
    };
    const luxRow = view._boundRow(
        "kitchen",
        tempArea,
        "lux_min",
        fullCfg.meta.bounds.lux_min
    );
    const luxFlower = findCls(luxRow, "de-grab");
    if (!luxFlower) {
        console.error("FAIL: the lighting bound has no blossom");
        process.exit(1);
    }
    luxFlower.dispatch("click");
    if (Number(tempArea.bounds.lux_min) !== 320) {
        console.error(`FAIL: the lux blossom stored ${tempArea.bounds.lux_min}`);
        process.exit(1);
    }
    fullCfg.area_entities.kitchen.pop();
    delete view._hass.states["sensor.kitchen_lux"];

    // the condition leaf gets the same gift (D-2026-164): its value field
    // adopts what its own picked entity reports — the attribute's number,
    // never a state word; those stay a typed, suggested choice
    const brightLeaf = {
        entity: "light.kitchen_ceiling",
        attribute: "brightness",
        op: ">",
        value: "",
    };
    const leafForm = view._condLeafForm(brightLeaf, "attribute");
    const leafFlower = findCls(leafForm, "de-grab");
    if (!leafFlower) {
        console.error("FAIL: the condition value has no blossom");
        process.exit(1);
    }
    leafFlower.dispatch("click");
    if (String(brightLeaf.value) !== "128") {
        console.error(`FAIL: the condition blossom stored ${brightLeaf.value}`);
        process.exit(1);
    }
    const bareLeaf = { entity: "binary_sensor.kitchen_window", op: ">", value: "" };
    const bareLeafBtn = findCls(
        view._condLeafForm(bareLeaf, "attribute"),
        "de-grab"
    );
    if (!bareLeafBtn || !bareLeafBtn.disabled) {
        console.error(
            "FAIL: a leaf with no number to read has no dormant eyedropper"
        );
        process.exit(1);
    }

    // and the speaker: it plays at 40 % and the announcement ceiling
    // adopts exactly that
    view._hass.states["media_player.kitchen_speaker"] = {
        entity_id: "media_player.kitchen_speaker",
        state: "playing",
        attributes: { friendly_name: "Speaker", volume_level: 0.4 },
    };
    const volRow = view._boundRow("kitchen", tempArea, "notify_volume_max_pct", {
        domain: "notifications",
        default: 60,
        min: 0,
        max: 100,
        step: 1,
        unit: "%",
        ui: true,
    });
    const volFlower = findCls(volRow, "de-grab");
    if (!volFlower) {
        console.error("FAIL: the announcement ceiling has no blossom");
        process.exit(1);
    }
    volFlower.dispatch("click");
    if (Number(tempArea.bounds.notify_volume_max_pct) !== 40) {
        console.error(
            `FAIL: the volume blossom stored ${tempArea.bounds.notify_volume_max_pct}`
        );
        process.exit(1);
    }
    delete view._hass.states["media_player.kitchen_speaker"];

    // a room that names its sensors to no one may still adopt the
    // engine's own reading of it: the controller's diagnostic sensors
    view._hass.states["sensor.dynamic_environment_bedroom_temperature"] = {
        entity_id: "sensor.dynamic_environment_bedroom_temperature",
        state: "19.5",
        attributes: { friendly_name: "Bedroom Temperature" },
    };
    const diagRow = view._boundRow(
        "bedroom",
        tempArea,
        "comfort_temp",
        fullCfg.meta.bounds.comfort_temp
    );
    const diagFlower = findCls(diagRow, "de-grab");
    if (!diagFlower) {
        console.error("FAIL: the room temperature diagnostic lends no button");
        process.exit(1);
    }
    diagFlower.dispatch("click");
    if (Number(tempArea.bounds.comfort_temp) !== 19.5) {
        console.error(
            `FAIL: the diagnostic button stored ${tempArea.bounds.comfort_temp}`
        );
        process.exit(1);
    }
    view._hass.states["sensor.dynamic_environment_bedroom_lux"] = {
        entity_id: "sensor.dynamic_environment_bedroom_lux",
        state: "240",
        attributes: { friendly_name: "Bedroom Lux" },
    };
    const diagLuxRow = view._boundRow("bedroom", tempArea, "shade_lux_min", {
        domain: "shading",
        default: 800,
        min: 0,
        max: 20000,
        step: 50,
        unit: "lx",
        ui: true,
    });
    const diagLux = findCls(diagLuxRow, "de-grab");
    if (!diagLux) {
        console.error("FAIL: the room lux diagnostic lends no button");
        process.exit(1);
    }
    diagLux.dispatch("click");
    if (Number(tempArea.bounds.shade_lux_min) !== 240) {
        console.error(
            `FAIL: the lux diagnostic stored ${tempArea.bounds.shade_lux_min}`
        );
        process.exit(1);
    }
    delete view._hass.states["sensor.dynamic_environment_bedroom_temperature"];
    delete view._hass.states["sensor.dynamic_environment_bedroom_lux"];

    // the sleeping-room floor adopts the lamps' brightness too (D-2026-168)
    const consRow = view._boundRow("kitchen", tempArea, "consideration_dim_pct", {
        domain: "lighting",
        default: 12,
        min: 0,
        max: 100,
        step: 1,
        unit: "%",
        ui: true,
        group: "night",
    });
    const consBtn = findCls(consRow, "de-grab");
    if (!consBtn || consBtn.disabled) {
        console.error("FAIL: the sleeping-room floor has no live eyedropper");
        process.exit(1);
    }
    consBtn.dispatch("click");
    if (Number(tempArea.bounds.consideration_dim_pct) !== 50.2) {
        console.error(
            `FAIL: the sleeping-room adopted ${tempArea.bounds.consideration_dim_pct}`
        );
        process.exit(1);
    }

    // and the ambient distance adopts what the room really lives: the
    // main shines at half power, its indirect light at a quarter — the
    // field adopts the 25.1 percentage points between them (D-2026-168)
    tempArea.entities = { "light.kitchen_strip": { light_type: "ambient" } };
    view._hass.states["light.kitchen_strip"] = {
        entity_id: "light.kitchen_strip",
        state: "on",
        attributes: { friendly_name: "Strip", brightness: 64 },
    };
    const dropRow = view._boundRow("kitchen", tempArea, "ambient_drop_pct", {
        domain: "lighting",
        default: 45,
        min: 0,
        max: 95,
        step: 5,
        unit: "%",
        ui: true,
        group: "brightness",
    });
    const dropBtn = findCls(dropRow, "de-grab");
    if (!dropBtn || dropBtn.disabled) {
        console.error("FAIL: the ambient distance has no live eyedropper");
        process.exit(1);
    }
    dropBtn.dispatch("click");
    if (Number(tempArea.bounds.ambient_drop_pct) !== 25.1) {
        console.error(
            `FAIL: the ambient distance adopted ${tempArea.bounds.ambient_drop_pct}`
        );
        process.exit(1);
    }
    delete tempArea.entities;
    delete view._hass.states["light.kitchen_strip"];

    // and the pass-through field speaks plain percent (D-2026-168): the
    // frame arrives in percent, a typed 35 stores the factor 0.35
    const transitRow = view._boundRow("kitchen", tempArea, "transit_dim_frac", {
        domain: "lighting",
        default: 90,
        min: 10,
        max: 100,
        step: 5,
        unit: "%",
        ui: true,
        group: "night",
        pct: true,
    });
    const transitInput = findInput(transitRow);
    if (!transitInput) {
        console.error("FAIL: the pass-through field is not a number field");
        process.exit(1);
    }
    if (transitInput.placeholder !== "90") {
        console.error(
            `FAIL: the pass-through default shows ${transitInput.placeholder}, expected 90`
        );
        process.exit(1);
    }
    transitInput.value = "35";
    transitInput.dispatch("change");
    if (Math.abs((tempArea.bounds.transit_dim_frac ?? 0) - 0.35) > 1e-9) {
        console.error(
            `FAIL: typing 35 % stored ${tempArea.bounds.transit_dim_frac}, expected 0.35`
        );
        process.exit(1);
    }
    // and the walk-through field adopts the tuning you just walked by:
    // the ceiling shines at half power, the field stores that as a factor
    const transitBtn = findCls(transitRow, "de-grab");
    if (!transitBtn || transitBtn.disabled) {
        console.error("FAIL: the pass-through field has no live eyedropper");
        process.exit(1);
    }
    transitBtn.dispatch("click");
    if (Math.abs((tempArea.bounds.transit_dim_frac ?? 0) - 0.502) > 1e-9) {
        console.error(
            `FAIL: the pass-through eyedropper stored ${tempArea.bounds.transit_dim_frac}, expected 0.502`
        );
        process.exit(1);
    }
}
console.log(
    "PANEL RENDER OK: sun witness row + value blossoms (adopt, respect, absence)"
);

// the periwinkle in the sun dialogs (D-2026-164): "shading from how high
// it stands right now" and "the wall faces where the sun sits" adopt live
{
    const compass = require(path.join(PANEL, "compass.js"));

    // the adoption button wears HA's own eyedropper (household request):
    // the native "take the value that is here" glyph
    const probe = compass.grabIcon();
    if (probe.tagName !== "HA-ICON" || probe.attrs.icon !== "mdi:eyedropper") {
        console.error(
            `FAIL: the adoption button is no eyedropper (${probe.attrs && probe.attrs.icon})`
        );
        process.exit(1);
    }

    const walkCls = (node, cls, out = []) => {
        if (String(node.className || "").includes(cls)) out.push(node);
        for (const c of node.children || []) walkCls(c, cls, out);
        return out;
    };
    const walkNumbers = (node, out = []) => {
        const type = node.type || (node.attrs && node.attrs.type);
        if (node.tagName === "INPUT" && type === "number") out.push(node);
        for (const c of node.children || []) walkNumbers(c, out);
        return out;
    };

    view._hass.states["sun.sun"] = {
        entity_id: "sun.sun",
        state: "above_horizon",
        attributes: { friendly_name: "Sun", elevation: 33.4, azimuth: 100 },
    };
    // the azimuth dialog draws today's sun arc — it wants a home on Earth
    view._hass.config = view._hass.config || { latitude: 52.5, longitude: 13.4 };
    // the overlay of the dialog just opened — the last thing on the body
    const topOverlay = () =>
        document.body.children[document.body.children.length - 1];

    // elevation dialog: both limits adopt the sun's height, Apply takes them
    let elevApplied = null;
    const closeElev = compass.sunDialog(view._hass, {
        kind: "sun_elevation",
        current: [10, 45],
        onApply: (v) => {
            elevApplied = v;
        },
    });
    const overlay = topOverlay();
    for (const g of walkCls(overlay, "de-grab")) g.dispatch("click");
    const elevNums = walkNumbers(overlay).map((i) => i.value);
    if (elevNums.join(",") !== "33,33") {
        console.error(`FAIL: the elevation fields show ${elevNums}`);
        process.exit(1);
    }
    walkCls(overlay, "de-ok")[0].dispatch("click");
    closeElev();
    if (!elevApplied || elevApplied.join(",") !== "33,33") {
        console.error("FAIL: Apply lost the adopted elevations");
        process.exit(1);
    }

    // azimuth dialog: the sun chip aims the wall at where the sun sits
    // this minute and Apply speaks the band around it (default ±45°)
    let azApplied = null;
    const closeAz = compass.sunDialog(view._hass, {
        kind: "azimuth",
        current: null,
        onApply: (v) => {
            azApplied = v;
        },
    });
    const azOverlay = topOverlay();
    const azChip = walkCls(azOverlay, "de-grab").find((b) =>
        b.textContent.includes("the sun")
    );
    if (!azChip) {
        console.error("FAIL: the azimuth dialog has no sun chip");
        process.exit(1);
    }
    azChip.dispatch("click");
    walkCls(azOverlay, "de-ok")[0].dispatch("click");
    closeAz();
    if (
        !azApplied ||
    azApplied.kind !== "between" ||
    azApplied.values.join(",") !== "55,145"
    ) {
        console.error(`FAIL: the sun chip applied ${JSON.stringify(azApplied)}`);
        process.exit(1);
    }

    // no sun report — the eyedroppers stay visible but dormant (D-2026-167):
    // the feature is legible even where the sky entity is silent
    delete view._hass.states["sun.sun"];
    const closeElev2 = compass.sunDialog(view._hass, {
        kind: "sun_elevation",
        current: [10, 45],
        onApply: () => {},
    });
    const offElev = walkCls(topOverlay(), "de-grab");
    if (offElev.length !== 2 || !offElev.every((b) => b.disabled)) {
        console.error("FAIL: without the sun, elevation eyedroppers are not dormant");
        process.exit(1);
    }
    closeElev2();
    const closeAz2 = compass.sunDialog(view._hass, {
        kind: "azimuth",
        current: null,
        onApply: () => {},
    });
    const offAz = walkCls(topOverlay(), "de-grab").find((b) =>
        b.textContent.includes("the sun")
    );
    if (!offAz || !offAz.disabled) {
        console.error("FAIL: without the sun, the azimuth chip is not dormant");
        process.exit(1);
    }
    closeAz2();
}
console.log("PANEL RENDER OK: sun dialogs adopt the sun's height and place");
// two skies, one brightness (D-2026-169): the sources card names the
// brightness apart from the sky, so a silent-but-accurate weather.com
// sky no longer kills the outdoor brightness fact
{
    const g = fullCfg.config.global;
    const wasWeather = g.weather_entity;
    delete g.outdoor_lux_entity;
    const card = view._globalSourcesCard();
    const inputs = [];
    const collect = (n) => {
        if (n.tagName && String(n.tagName).toLowerCase() === "input") inputs.push(n);
        (n.children || []).forEach(collect);
    };
    collect(card.body);
    const luxInput = inputs.find((i) => i.placeholder === "sensor.outdoor_lux");
    if (!luxInput) {
        console.error("FAIL: the sources card lost the outdoor brightness picker");
        process.exit(1);
    }
    // the picker's own seam: a typed entity id commits on Enter
    luxInput.value = "weather.forecast_home";
    luxInput.dispatch("keydown", { key: "Enter", preventDefault: () => {} });
    if (g.outdoor_lux_entity !== "weather.forecast_home") {
        console.error(
            `FAIL: the brightness picker stored ${JSON.stringify(g.outdoor_lux_entity)}`
        );
        process.exit(1);
    }
    delete g.outdoor_lux_entity;
    g.weather_entity = wasWeather;
}
console.log("PANEL RENDER OK: the sources card names sky and brightness apart");

// a passage without a watcher (D-2026-171): the passage row no longer
// demands a sensor — only the two rooms are its minimum
{
    const helpText = (n) => {
        let found = null;
        const walk = (x) => {
            if (found) return;
            if ((x.className || "").toString().includes("de-fieldHelp"))
                found = x.textContent;
            (x.children || []).forEach(walk);
        };
        walk(n);
        return found;
    };
    const wired = view._passageRow({ sensor: "", between: ["kitchen", "bedroom"] });
    // the card idiom: a zone-like background, and the trash button
    // beside the picker instead of stranded on a line below it
    if (!String(wired.className).includes("de-subCard")) {
        console.error("FAIL: the passage wears no card");
        process.exit(1);
    }
    const topLine = wired.children[0];
    const sideBySide = ["de-pick", "de-iconButton"].every((c) =>
        (topLine.children || []).some((k) => String(k.className || "").includes(c))
    );
    if (!sideBySide) {
        console.error("FAIL: passage picker and trash are not side by side");
        process.exit(1);
    }
    if (helpText(wired)) {
        console.error("FAIL: a sensorless passage between two rooms complains");
        process.exit(1);
    }
    const missing = view._passageRow({ sensor: "binary_sensor.hall", between: ["kitchen"] });
    if (!helpText(missing)) {
        console.error("FAIL: a one-room passage stays quiet");
        process.exit(1);
    }
}

// a zone on a phone (D-2026-74): the name line is name and trash,
// the sleep flag lives below it
{
    const zoneBox = view._globalZoneRow("sofa", { presence: [], rooms: [] });
    const zoneHead = zoneBox.children[0];
    const hasInput = (zoneHead.children || []).some((k) => k.tagName === "INPUT");
    const hasTrash = (zoneHead.children || []).some((k) =>
        String(k.className || "").includes("de-iconButton")
    );
    const flagBelow = (zoneBox.children[1]?.children || []).some((k) =>
        String(k.className || "").includes("de-neg")
    );
    const flagInHead = (zoneHead.children || []).some((k) =>
        String(k.className || "").includes("de-neg")
    );
    if (!hasInput || !hasTrash || !flagBelow || flagInHead) {
        console.error("FAIL: the zone name line carries the wrong crowd");
        process.exit(1);
    }
}
console.log("PANEL RENDER OK: passages may go unwatched");

// the dirt witnesses (D-2026-174): their own section, each flag with
// a word of its own
{
    const texts = [];
    const walk = (x) => {
        texts.push(x.textContent || "");
        (x.children || []).forEach(walk);
    };
    walk(view._dirtBody({ carpet: true }));
    const joined = texts.join("|");
    const wants = [
        "Dirt sources",
        "worth sending",
        "Carpeted room",
        "Textile floors",
        "Pet",
        "hair and fluff",
    ];
    if (wants.some((w) => !joined.includes(w))) {
        console.error("FAIL: the dirt witnesses miss title, flags or help");
        process.exit(1);
    }
}
console.log("PANEL RENDER OK: the room names its dirt witnesses");

// sticky heads (D-2026-175): the level pins its class on the card head
// so the stylesheet can stack it under the panel header
{
    const saved = view._state;
    view._state = { expanded: new Set(["room:pinned"]) };
    const card = view._expandable("room:pinned", { title: "Pinned", sticky: 2 });
    const head = card.children[0];
    if (
        !head.classList.contains("de-expHead") ||
    !head.classList.contains("de-sticky2")
    ) {
        console.error("FAIL: the sticky level never reached the card head");
        process.exit(1);
    }
    // the shorthand reads the rank off the id: global cards like a
    // floor, the room's own cards like a controller
    const glob = view._card("global.pinned", "mdi:cog-outline", "Glob");
    const sub = view._card("room:pinned:basics", "mdi:sofa", "Sub");
    if (
        !glob.children[0].classList.contains("de-sticky1") ||
    !sub.children[0].classList.contains("de-sticky3")
    ) {
        console.error("FAIL: the shorthand read its sticky rank wrong");
        process.exit(1);
    }
    view._state = saved;
}
console.log("PANEL RENDER OK: the card heads pin their level");

// HA themes never define --background-color — anything painted with it
// renders fully transparent (this is what made the aprons and the save
// bar leak the page through); only real theme tokens may be painted
{
    const src = require("fs").readFileSync(
        path.join(
            __dirname,
            "../custom_components/dynamic_environment/editor_panel/panel.js"
        ),
        "utf8"
    );
    if (src.includes("var(--background-color)")) {
        console.error(
            "FAIL: the panel paints with HA's phantom --background-color"
        );
        process.exit(1);
    }
}
console.log("PANEL RENDER OK: no phantom theme colours");

// the apron sits flush on its own head (+1px = the head's top border,
// absolute positioning measures the padding box) and tucks 2 px under
// the senior — 1 px let a hairline of house through on phones, where
// sticky layers snap to the device grid independently while scrolling
{
    const src = require("fs").readFileSync(
        path.join(
            __dirname,
            "../custom_components/dynamic_environment/editor_panel/panel.js"
        ),
        "utf8"
    );
    if (!src.includes("bottom:calc(100% + 1px); height:10px")) {
        console.error("FAIL: the sticky aprons lost their flush 2 px tuck");
        process.exit(1);
    }
}
console.log("PANEL RENDER OK: sticky aprons seal with a 2 px tuck");

paletteDrill().then(
    () => {
        console.log(
            "PANEL RENDER OK: condition popups (palette, stack cards, summaries) + save prune + room cards"
        );
        console.log("PANEL RENDER OK: full page (floors, device rows, facts, persons) + sheets + unified type picker");
        console.log("PANEL RENDER OK: palette drill-down (registries, floors, rooms, categories, search, pick)");
        // the panel code arms heartbeat timers — leave no dangling process
        process.exit(0);
    },
    (err) => {
        console.error(`FAIL: the palette drill crashed: ${err && err.stack}`);
        process.exit(1);
    }
);
