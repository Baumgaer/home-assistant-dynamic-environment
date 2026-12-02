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
    this.children.push(...kids);
  }
  appendChild(kid) {
    this.children.push(kid);
    return kid;
  }
  prepend(kid) {
    this.children.unshift(kid);
  }
  replaceChildren(...kids) {
    this.children = kids;
  }
  removeChild(kid) {
    this.children = this.children.filter((c) => c !== kid);
  }
  remove() {}
  addEventListener() {}
  removeEventListener() {}
  setAttribute(k, v) {
    this.attrs[k] = v;
  }
  getAttribute(k) {
    return this.attrs[k];
  }
  querySelector() {
    return null;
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
view._t = (key, fallback) => fallback;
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

// one cover row exactly as the room card renders it: an active opening
// with the night schedule and the counting-direction select of D-2026-66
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
  row = view._coverRow("kitchen", area, byCover, window_.cover);
} catch (err) {
  console.error("FAIL: _coverRow threw:", err);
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
// the panel code arms heartbeat timers — leave no dangling process
process.exit(0);
