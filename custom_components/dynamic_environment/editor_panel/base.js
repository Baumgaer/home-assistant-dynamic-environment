// Dynamic Environment editor — core lifecycle: hass, translations, API calls, scaffold, render, save (D-2026-26).
//
// A feature mixin of the one custom element: panel.js folds all mixins back
// into DynamicEnvironmentEditor, so every `this` below is the live editor.
// Split mechanically from panel.js — no method body was rewritten.

import { el, icon } from "./compass.js";
import { STYLE } from "./styles.js";
import { COLLAPSE_KEY, GROUPS_KEY, FLOOR_DEFAULTS, FLOOR_KEYS } from "./consts.js";
import { readExpanded } from "./util.js";
import { iconButton, hint, sectionTitle, labelText, button } from "./controls.js";
import { pruneEdges, pruneConds, pruneScriptRows } from "./prune.js";

export const BaseMixin = (Base) => class extends Base {
    constructor() {
        super();
        this._state = {
            strings: {},
            cfg: null, // {config, ha_areas, proposals, meta}
            cfgDirty: false,
            status: null, // {kind:'ok'|'error', text}
            expanded: readExpanded(),
            loaded: false,
        };
    }

    set hass(hass) {
        this._hass = hass;
        if (this._$headerMenu) this._$headerMenu.hass = hass;
        if (!this._gebaut) {
            this._gebaut = true;
            this._buildScaffold();
            this._start();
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
    // hass.callApi is the supported frontend transport: it signs every
    // request with a *current* token and refreshes it when needed. The
    // old raw fetch baked one Bearer header in and 401ed once the
    // token's hour passed (field report: "kein Login"); the first fix
    // tried hass.auth.asyncFetch, which the 2026 frontend no longer
    // exposes — it threw before any request went out ("Network error").
        let payload;
        if (typeof opts.body === "string") {
            try {
                payload = JSON.parse(opts.body);
            } catch {
                payload = undefined;
            }
        }
        try {
            const data = await this._hass.callApi(
                opts.method || "GET",
                `dynamic_environment_editor/${path}`,
                payload
            );
            return { ok: true, status: 200, data: data ?? {} };
        } catch (e) {
            const status = e?.statusCode ?? e?.status ?? 0;
            const data =
                e?.body && typeof e.body === "object" && e.body.message
                    ? { ...e.body }
                    : { message: e?.message || "Request failed." };
            if (status === 401) {
                data.message = "Session expired — reload the page to sign in again.";
            } else if (status === 403) {
                data.message = "Admin rights required for the editor.";
            }
            return { ok: false, status, data };
        }
    }

    async _start() {
        const lang = (this._hass.language || "en").slice(0, 2);
        const strings = await this._api(`strings?lang=${encodeURIComponent(lang)}`);
        if (strings.ok) this._state.strings = strings.data;
        this._$("panelTitle").textContent = this._t(
            "editor.title",
            "Environment editor"
        );
        this._state.loaded = true;
        this._render();
        this._ensureCfg();
        this._loadEntityAreas();
    }

    /// which area an entity stands in — the frontend's own registries when
    /// the panel was handed them, the fetched ones as a fallback (a custom
    /// panel does not subscribe to the entity registry by itself)
    _entityArea(eid) {
        const h = this._hass;
        const entry = h.entities?.entities?.[eid];
        if (entry) {
            if (entry.area_id) return entry.area_id;
            const dev = entry.device_id && h.devices?.[entry.device_id];
            return dev?.area_id ?? null;
        }
        return this._state.entityAreas?.[eid] ?? null;
    }

    /// the helper groups this house created (D-2026-125): they mirror its
    /// own decisions, so they are no device to wire and no entity to build
    /// a condition on — the pickers hide them by this id set (D-2026-135)
    _ownedSet() {
        return new Set(this._state.cfg?.owned_entities || []);
    }

    /// the registries the palette and the pickers live from: entity and
    /// device registry (areas, devices, labels per entity) and the label
    /// registry — a custom panel is handed none of them and fetches them
    /// itself over the frontend connection
    async _loadEntityAreas() {
        const z = this._state;
        if (z.registries || !this._hass.callWS) return;
        try {
            const [entries, devices, labels] = await Promise.all([
                this._hass.callWS({ type: "config/entity_registry/list" }),
                this._hass.callWS({ type: "config/device_registry/list" }),
                this._hass.callWS({ type: "config/label_registry/list" }).catch(() => []),
            ]);
            const devArea = {};
            const devName = {};
            for (const d of devices || []) {
                devArea[d.id] = d.area_id || "";
                devName[d.id] = d.name_by_user || d.name || d.id;
            }
            const areas = {};
            const devs = {};
            const labelsByEntity = {};
            for (const e of entries || []) {
                const a = e.area_id || devArea[e.device_id];
                if (a) areas[e.entity_id] = a;
                if (e.device_id) devs[e.entity_id] = e.device_id;
                if (Array.isArray(e.labels) && e.labels.length)
                    labelsByEntity[e.entity_id] = e.labels;
            }
            const labelReg = {};
            for (const l of labels || []) labelReg[l.label_id] = l;
            z.entityAreas = areas;
            z.entityDevices = devs;
            z.entityLabels = labelsByEntity;
            z.deviceAreas = devArea;
            z.deviceNames = devName;
            z.labelReg = labelReg;
        } catch {
            z.entityAreas = {}; // without a registry everything counts as homeless
        }
        z.registries = true;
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
        const raw = resp.data.config;
        raw.areas = raw.areas || {};
        raw.global = raw.global || {};
        raw.graph = raw.graph || { edges: [] };
        this._state.cfg = resp.data;
        // first impression of the tree (round-7 wish): everything folded
        // until one has opened it — the memory keeps only the open ones
        let stored = null;
        try {
            stored = localStorage.getItem(COLLAPSE_KEY);
        } catch {
            stored = "[]"; // private mode — folded for this visit only
        }
        if (!stored) {
            this._state.expanded = new Set();
        }
        this._render();
    }

    // ----------------------------------------------------------------- UI ---
    _buildScaffold() {
        const shadow = this.attachShadow({ mode: "open" });
        const styleEl = document.createElement("style");
        styleEl.textContent = STYLE;
        shadow.appendChild(styleEl);
        const scaffold = document.createElement("div");
        scaffold.innerHTML = `<div class="de-header">
      <ha-menu-button></ha-menu-button>
      <ha-icon class="de-headerIcon" icon="mdi:weather-partly-cloudy"></ha-icon>
      <span class="de-headerTitle" id="panelTitle">Dynamic Environment</span>
    </div>
    <div class="de-wrapper">
      <div class="de-status" style="display:none"></div>
      <div class="de-content"></div>
      <div class="de-footer">
        <button class="de-primary" id="saveCfg" style="display:none">Save configuration</button>
        <span class="de-dirty"></span>
      </div>
    </div>`;
        shadow.appendChild(scaffold);
        this._$headerMenu = scaffold.querySelector("ha-menu-button");
        // the real HA sidebar opener: it shows itself exactly when the
        // sidebar is not docked (mobile, undocked desktop) — same as every
        // native panel header
        this._$headerMenu.hass = this._hass;
        this._$ = (id) => shadow.getElementById(id);
        this._$content = scaffold.querySelector(".de-content");
        this._$status = scaffold.querySelector(".de-status");
        this._$dirty = scaffold.querySelector(".de-dirty");
        this._$("saveCfg").addEventListener("click", () => this._saveConfig());
    }

    _showStatus(status) {
        this._state.status = status;
    }

    // Structural change: redraw everything (keep the user's scroll position —
    // the shadow root lives in the page scroller, so it survives anyway).
    _cfgDirty() {
        this._state.cfgDirty = true;
        this._render();
    }

    // Plain input edit: only the footer changes, the DOM stays put (a full
    // redraw would close <details> the user is typing in).
    _cfgEdited() {
        this._state.cfgDirty = true;
        this._renderFooter();
    }

    _renderFooter() {
        const z = this._state;
        this._$("saveCfg").style.display = z.cfgDirty || z.cfg ? "" : "none";
        this._$dirty.textContent = z.cfgDirty ? this._t("editor.cfg_dirty", "· unsaved settings") : "";
    }

    // collapsed state of the comfort-range groups (per room and controller)
    _groupCollapsed(id) {
        try {
            return new Set(JSON.parse(localStorage.getItem(GROUPS_KEY) || "[]")).has(id);
        } catch {
            return false;
        }
    }

    _setGroupCollapsed(id, collapsed) {
        let set;
        try {
            set = new Set(JSON.parse(localStorage.getItem(GROUPS_KEY) || "[]"));
        } catch {
            set = new Set();
        }
        if (collapsed) set.add(id);
        else set.delete(id);
        try {
            localStorage.setItem(GROUPS_KEY, JSON.stringify([...set]));
        } catch {
            /* private mode — collapse just won't persist */
        }
    }

    _render() {
        const z = this._state;
        if (z.status) {
            this._$status.style.display = "";
            this._$status.className = `de-status ${z.status.kind}`;
            this._$status.textContent = z.status.text;
        } else {
            this._$status.style.display = "none";
        }
        this._$("panelTitle").textContent = this._t("editor.title", "Environment editor");
        this._$("saveCfg").textContent = this._t("editor.save_config", "Save configuration");
        this._renderFooter();
        const content = this._$content;
        content.replaceChildren();
        if (!z.cfg) {
            content.appendChild(hint(this._t("editor.loading", "Loading configuration …")));
            return;
        }
        content.appendChild(this._globalSection());
        content.appendChild(
            sectionTitle("mdi:office-building", this._t("editor.floors", "Floors"))
        );
        content.appendChild(
            hint(this._t("editor.floors_help", "Rooms follow the floors assigned in Home Assistant (Settings → Areas, Labels & Floors). Each floor holds its floor-specific configuration — beginning with the shared cleaning — and the rooms on it."))
        );
        // floors group the rooms by their HA floor registry entry (D-2026-76);
        // every registry area is a room by default (D-2026-77) — rooms
        // without a floor wait in the "no floor" shelf below
        for (const a of z.cfg.ha_areas || []) this._areaEntry(a.id);
        const areas = z.cfg.config.areas;
        const floorOfArea = {};
        for (const a of z.cfg.ha_areas || []) floorOfArea[a.id] = a.floor_id;
        const floors = z.cfg.ha_floors || [];
        const placed = new Set();
        for (const f of floors) {
            const rooms = Object.keys(areas).filter((id) => floorOfArea[id] === f.id);
            rooms.forEach((id) => placed.add(id));
            content.appendChild(this._floorCard(f, rooms));
        }
        const rest = Object.keys(areas).filter((id) => !placed.has(id));
        if (rest.length) {
            const shelf = this._expandable("shelf:nofloor", {
                icon: "mdi:map-marker-question-outline",
                sticky: 1,
                title: this._t("editor.floor_none", "Rooms without a floor"),
                build: (body) => {
                    for (const areaId of rest) body.appendChild(this._roomCard(areaId));
                },
            });
            content.appendChild(shelf);
        }
        content.appendChild(this._personsSection());
        this._measureSticky();
    }

    // sticky heads stack by the real head heights (D-2026-175): every
    // card measures its own head onto itself, so the juniors inside it
    // stick to that card's head — a shelf's rooms stack by the plain
    // shelf head, a floor's by the full floor head — and the aprons
    // close exactly those seams too. Cards that are still folded build
    // lazily (offsetHeight 0) and get measured the moment they open.
    _measureSticky() {
        const content = this._$content;
        if (!content?.querySelectorAll) return;
        for (const [prop, sel] of [
            ["--de-h1", ".de-sticky1"],
            ["--de-h2", ".de-sticky2"],
        ]) {
            for (const head of content.querySelectorAll(sel)) {
                const h = head.offsetHeight;
                if (h && head.parentNode)
                    head.parentNode.style.setProperty(prop, `${h}px`);
            }
        }
    }

    async _saveConfig() {
        const raw = this._state.cfg?.config;
        if (!raw) return;
        // half-filled mode script / sleep gate rows never leave the browser
        // (D-2026-41, D-2026-42) — filtered on a copy so the editor keeps what
        // the user just typed
        const payload = structuredClone(raw);
        if (payload.global) {
            payload.global.mode_scripts = pruneScriptRows(payload.global.mode_scripts);
            payload.global.sleep_gate = pruneConds(payload.global.sleep_gate);
            // half-open floor rows never leave the browser (D-2026-76) — an
            // empty floor object only clutters entry.data; a floor counts as
            // set once anything deviates from the defaults (D-2026-94)
            const floors = {};
            for (const [fid, f] of Object.entries(payload.global.floors || {}))
                if (
                    f &&
          FLOOR_KEYS.some((k) => f[k] !== undefined && f[k] !== FLOOR_DEFAULTS[k])
                )
                    floors[fid] = f;
            payload.global.floors = floors;
        }
        for (const area of Object.values(payload.areas || {})) {
            if (Array.isArray(area.windows))
                area.windows = area.windows.filter((w) => w.cover || w.contact);
            // the room's own scripts and night gate ride the same prune (D-2026-111)
            if (area.mode_scripts !== undefined)
                area.mode_scripts = pruneScriptRows(area.mode_scripts);
            if (area.sleep_gate !== undefined)
                area.sleep_gate = pruneConds(area.sleep_gate);
        }
        // half-typed passages never leave the browser either (D-2026-171):
        // an edge needs its two rooms, and an empty watcher speaks null to
        // the schema instead of the empty string that refused the save
        if (payload.graph) payload.graph.edges = pruneEdges(payload.graph.edges);
        const resp = await this._api("config", {
            method: "POST",
            body: JSON.stringify(payload),
        });
        if (!resp.ok) {
            this._showStatus({
                kind: "error",
                text:
                    resp.data?.message || resp.data?.body?.message ||
          this._t("editor.save_failed", "Save failed."),
            });
            this._render();
            return;
        }
        this._state.cfgDirty = false;
        this._showStatus({ kind: "ok", text: this._t("editor.saved_reloading", "Saved — the integration is reloading.") });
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

    // ---------------------------------------------------------- collapsible --
    // the one expandable of the panel (D-2026-80) — built like the block
    // cards of the automation editor: caret at the head's left, click
    // anywhere to toggle with an animated height, body content indented
    // behind a rule, and a power toggle plus delete at the head's right.
    // Toggling never re-renders the panel; only power/delete actions do.
    _expandable(id, opts = {}) {
        const z = this._state;
        // sections start folded (round-7 wish) — only what one has opened
        // before comes back open
        const collapsed = !z.expanded.has(id);
        const off = !!opts.off;
        const root = el(
            "div",
            {
                class:
                    `de-exp ${opts.cls || ""}` +
          (collapsed || off ? "" : " de-expOpen") +
          (off ? " de-expOff" : ""),
            }
        );
        const head = el("div", { class: "de-expHead" });
        // sticky level (D-2026-175): floors and shelves pin at 1, rooms at
        // 2, controllers at 3 — only the house cards ask for it
        if (opts.sticky) head.classList.add(`de-sticky${opts.sticky}`);
        head.appendChild(icon("mdi:chevron-down", "de-expCaret"));
        // an iconNode (a person's avatar) wins over the plain icon name
        if (opts.iconNode) head.appendChild(opts.iconNode);
        else if (opts.icon) head.appendChild(icon(opts.icon, "de-cardIcon"));
        head.appendChild(el("h3", { class: "de-expTitle", text: opts.title || "" }));
        const sums = (opts.summary || []).filter(Boolean);
        // the summary always takes the flex space — power and delete sit
        // hard right even on a head with nothing to summarise
        const s = el("span", { class: "de-expSummary" });
        sums.forEach((x, i) => {
            if (i) s.appendChild(document.createTextNode("·"));
            s.appendChild(typeof x === "string" ? document.createTextNode(x) : x);
        });
        head.appendChild(s);
        if (opts.power) {
            const p = el("button", {
                class: "de-expPower" + (opts.power.on ? " is-on" : ""),
                title: opts.power.title,
            });
            p.appendChild(icon("mdi:power"));
            p.addEventListener("click", (ev) => {
                ev.stopPropagation();
                opts.power.onclick();
            });
            head.appendChild(p);
        }
        if (opts.remove) {
            const d = iconButton("mdi:delete-outline", () => opts.remove.onclick(), opts.remove.title);
            d.classList.add("de-expDel");
            d.addEventListener("click", (ev) => ev.stopPropagation());
            head.appendChild(d);
        }
        const anim = el("div", { class: "de-expAnim" });
        const body = el("div", { class: "de-expBody" });
        anim.appendChild(body);
        root.append(head, anim);
        root.body = body;
        // bodies build lazily (the heavy ones carry timers and mini-compasses):
        // a collapsed, switched-off block never builds its content
        root._built = false;
        const ensureBuilt = () => {
            if (root._built) return;
            root._built = true;
            if (opts.build) opts.build(body);
        };
        const isOpen = () => root.classList.contains("de-expOpen");
        const persist = () => {
            try {
                localStorage.setItem(COLLAPSE_KEY, JSON.stringify([...z.expanded]));
            } catch {
                /* private mode — collapse just won't persist */
            }
        };
        const animate = (from, to, done) => {
            if (typeof anim.animate !== "function") {
                done();
                return;
            }
            const a = anim.animate([{ height: from }, { height: to }], {
                duration: 160,
                easing: "ease",
            });
            if (a && a.finished) a.finished.then(done).catch(() => {});
            else done();
        };
        root.setOpen = (open) => {
            if (open) {
                z.expanded.add(id);
                root.classList.add("de-expOpen");
                anim.style.display = "";
                anim.style.overflow = "hidden";
                ensureBuilt();
                // the heads just built stack under the ones above them (D-2026-175)
                this._measureSticky();
                const h = anim.scrollHeight || 400;
                animate("0px", `${h}px`, () => {
                    if (anim.isConnected !== false) {
                        anim.style.height = "";
                        anim.style.overflow = "";
                    }
                });
            } else {
                z.expanded.delete(id);
                root.classList.remove("de-expOpen");
                anim.style.overflow = "hidden";
                animate(`${anim.offsetHeight || anim.scrollHeight || 400}px`, "0px", () => {
                    if (anim.isConnected !== false) {
                        anim.style.display = "none";
                        anim.style.height = "";
                        anim.style.overflow = "";
                    }
                });
            }
            persist();
        };
        head.addEventListener("click", () => {
            // a switched-off block opens again through its power toggle alone
            if (off) return;
            root.setOpen(!isOpen());
        });
        if (collapsed || off) anim.style.display = "none";
        else ensureBuilt();
        return root;
    }

    // global-card shorthand: same block without power/delete affordances.
    // The id names the card's rank (D-2026-175): house-wide cards
    // (`global.`) stick like a floor's head, the room's own cards
    // (`room:…`) like a controller's; everything else rides along
    // unfastened.
    _card(id, iconName, title, summaryEls = []) {
        return this._expandable(id, {
            icon: iconName,
            title,
            summary: summaryEls,
            sticky: id.startsWith("global.") ? 1 : id.startsWith("room:") ? 3 : undefined,
        });
    }

    // every HA area is a room (D-2026-77): the editor materialises the
    // default room the moment anything in it is touched — every domain
    // on, every device in; the room's power switch is the opt-out
    _areaEntry(areaId) {
        const raw = this._state.cfg.config;
        if (!raw.areas[areaId]) {
            const domains = {};
            for (const d of this._state.cfg.meta.domains) domains[d] = true;
            raw.areas[areaId] = {
                class: "inhabited",
                enabled: true,
                domains,
                membership: [],
                roles: {},
                windows: [],
                entities: {},
                opt_out: [],
                bounds: {},
            };
        }
        raw.areas[areaId].domains = raw.areas[areaId].domains || {};
        return raw.areas[areaId];
    }

    _section(icon, title, help = "") {
        const box = document.createElement("div");
        box.className = "de-section";
        box.appendChild(sectionTitle(icon, title));
        if (help) box.appendChild(el("p", { class: "de-sectionHelp", text: help }));
        return box;
    }

    // ---------------------------------------------------------- field bits --
    _fieldRow(label, help, control) {
        const row = document.createElement("div");
        row.className = "de-fieldRow";
        row.append(labelText(label), control);
        if (help) row.appendChild(el("div", { class: "de-fieldHelp", text: help }));
        return row;
    }
};
