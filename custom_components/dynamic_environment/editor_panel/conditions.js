// Dynamic Environment editor — the condition editor — palette, stack cards, forms, summaries (D-2026-26).
//
// A feature mixin of the one custom element: panel.js folds all mixins back
// into DynamicEnvironmentEditor, so every `this` below is the live editor.
// Split mechanically from panel.js — no method body was rewritten.

import { el, icon } from "./compass.js";
import { entityIcon, registryIcon } from "./icons.js";
import { labelOf, areaEntities } from "./util.js";
import { timeInput, iconButton, button, selectBox } from "./controls.js";

export const ConditionsMixin = (Base) => class extends Base {

    // ------------------------------------------------- condition stacks (D-2026-111)
    // the automation editor's own way: the palette is a popup, every
    // condition is edited in a popup, and inside the popup nested groups
    // stack as cards the way floors, rooms and controllers do — collapsed
    // until opened. The stack itself rests in the page as quiet rows.

    _condNormalize(node) {
    // the legacy gate row spoke {entity, state} — the stack speaks "is"
        if (!node || typeof node !== "object") return;
        for (const g of ["and", "or", "not"])
            if (Array.isArray(node[g])) node[g].forEach((c) => this._condNormalize(c));
        if (node.is === undefined && node.state !== undefined) {
            node.is = node.state;
            delete node.state;
        }
    }

    _condKind(node) {
        for (const g of ["and", "or", "not"]) if (Array.isArray(node[g])) return g;
        if (node.time) return "time";
        if (node.scope) return "scope";
        if (node.is !== undefined || node.state !== undefined) return "state";
        return "value";
    }

    _condWords() {
        return {
            and: this._t("editor.cond_and", "And"),
            or: this._t("editor.cond_or", "Or"),
            not: this._t("editor.cond_not", "Not"),
            time: this._t("editor.cond_time", "Time"),
            state: this._t("editor.cond_state", "State"),
            value: this._t("editor.cond_value", "Value"),
            scope: this._t("editor.cond_group", "Group state"),
        };
    }

    _condIcon(kind) {
        return (
            {
                and: "mdi:alpha-a-circle-outline",
                or: "mdi:alpha-o-circle-outline",
                not: "mdi:alpha-n-circle-outline",
                state: "mdi:eye-check-outline",
                value: "mdi:numeric",
                time: "mdi:clock-outline",
                scope: "mdi:circle-multiple-outline",
            }[kind] || "mdi:help-circle-outline"
        );
    }

    /// where a scope leaf points — the corner of the house and the kind
    /// of entity it asks
    _scopeLabel(scope) {
        const s = scope || {};
        const where =
            s.kind === "area"
                ? this._areaName(s.id)
                : s.kind === "floor"
                    ? (this._state.cfg?.ha_floors || []).find((f) => f.id === s.id)?.name ||
            s.id
                    : s.kind === "device"
                        ? this._state.deviceNames?.[s.id] || s.id
                        : this._state.labelReg?.[s.id]?.name || s.id;
        const what = [...(s.domains || []), ...(s.device_class || [])].join(" · ");
        return [where, what].filter(Boolean).join(" · ");
    }

    /// one line that says what a node asks — the row's text, the card's
    /// summary, the popup's subtitle
    _condSummary(node) {
        const kind = this._condKind(node);
        const words = this._condWords();
        if (kind === "and" || kind === "or" || kind === "not")
            return `${words[kind]} · ${node[kind].length}`;
        if (kind === "time") {
            const t = node.time || {};
            const span = t.from || t.to ? `${t.from || "…"}–${t.to || "…"}` : "";
            const days = (t.days || []).map((d) => this._dayName(d)).join(" ");
            return [span, days].filter(Boolean).join(" · ");
        }
        if (kind === "scope") {
            const wanted = Array.isArray(node.is) ? node.is.join(", ") : node.is || "";
            const match =
                node.match === "any"
                    ? this._t("editor.cond_match_any", "any of them")
                    : this._t("editor.cond_match_all", "all of them");
            return `${this._scopeLabel(node.scope)} = ${wanted} · ${match}${
                node.for_min ? ` · ${node.for_min} min` : ""
            }`;
        }
        const label = labelOf(this._hass, node.entity) || "?";
        if (kind === "state") {
            const wanted = Array.isArray(node.is) ? node.is.join(", ") : node.is || "";
            return `${label} = ${wanted}${node.for_min ? ` · ${node.for_min} min` : ""}`;
        }
        return `${label}${node.attribute ? `[${node.attribute}]` : ""} ${
            node.op || "?"
        } ${node.value ?? ""}`;
    }

    /// the states a domain commonly reports — the combo offers them next
    /// to whatever the entity currently shows (HA suggests the same way)
    _stateOptions(entityId) {
        const curated = {
            binary_sensor: ["on", "off"],
            climate: ["off", "heat", "cool", "heat_cool", "auto", "dry", "fan_only"],
            cover: ["open", "closed", "opening", "closing"],
            fan: ["on", "off"],
            input_boolean: ["on", "off"],
            light: ["on", "off"],
            lock: ["locked", "unlocked", "jamming", "locked_jammed"],
            media_player: ["idle", "playing", "paused", "off"],
            person: ["home", "not_home"],
            scene: ["scening"],
            script: ["running", "idle"],
            switch: ["on", "off"],
            vacuum: ["docked", "cleaning", "paused", "idle", "returning", "error"],
        }[(entityId || "").split(".", 1)[0]] || [];
        const observed = this._hass?.states?.[entityId]?.state;
        return [...new Set([...curated, ...(observed ? [observed] : [])])];
    }

    _valueOptions(entityId, attribute) {
        const state = this._hass?.states?.[entityId];
        if (!attribute) return this._stateOptions(entityId);
        const curated = {
            hvac_mode: ["off", "heat", "cool", "heat_cool", "auto", "dry", "fan_only"],
            hvac_action: ["off", "heating", "cooling", "idle"],
            source: [],
        }[attribute];
        const current = state?.attributes?.[attribute];
        const scalars =
            typeof current === "string" || typeof current === "number"
                ? [String(current)]
                : [];
        return [...new Set([...(curated || []), ...scalars])];
    }

    /// a free text field with selectable suggestions — HA's own combo
    /// doctrine: pick when the world offers choices, type when it does not
    _comboInput(value, onChange, options, ph) {
        this._dlSeq = (this._dlSeq || 0) + 1;
        const id = `de-dl-${this._dlSeq}`;
        const input = document.createElement("input");
        input.type = "text";
        input.value = value ?? "";
        input.placeholder = ph || "";
        input.setAttribute("list", id);
        input.addEventListener("change", () => onChange(input.value));
        const dl = document.createElement("datalist");
        dl.id = id;
        for (const o of options) dl.appendChild(new Option(String(o), String(o)));
        return el("span", { class: "de-combo" }, input, dl);
    }

    /// the stack as quiet cards in the page — every row unfolds to show
    /// what the condition asks, the pencil opens the editor popup, the
    /// plus opens the palette popup (D-2026-111)
    _condList(list, opts = {}) {
        const box = el("div", { class: "de-condList" });
        const draw = () => {
            box.replaceChildren();
            list.forEach((node, i) => {
                this._condNormalize(node);
                box.appendChild(
                    this._condCard(node, () => {
                        list.splice(i, 1);
                        this._cfgDirty();
                        draw();
                    }, () => this._condEditSheet(node, draw))
                );
            });
            box.appendChild(
                button(
                    "mdi:plus " +
            (opts.addLabel || this._t("editor.cond_add", "Add condition")),
                    {
                        class: "de-text",
                        onclick: () =>
                            this._condPickSheet((node) => {
                                list.push(node);
                                this._cfgDirty();
                                draw();
                                this._condEditSheet(node, draw);
                            }),
                    }
                )
            );
        };
        draw();
        return box;
    }

    /// the palette as a popup — the automation editor's target dialog
    /// rebuilt in our language's shape (D-2026-111): *Home* lays the floors
    /// and their rooms out, a room unfolds into devices and entities under
    /// state headings; *Other* holds the clock, the persons, the free
    /// entities and the blocks; *Unassigned* holds what has no area;
    /// *Labels* holds the label registry. The search runs across all of it
    /// at once, and every choice walks on into the edit popup.
    _condPickSheet(onPick) {
        const z = this._state;
        const hass = this._hass;
        const addTitle = this._t("editor.cond_add", "Add condition");
        const body = el("div", { class: "de-condPick" });
        const search = document.createElement("input");
        search.type = "search";
        search.placeholder = this._t("editor.cond_search", "Search");
        search.className = "de-condPickSearch";
        let query = "";
        let path = []; // [{k, id, label}] — where in the house one stands
        let titleEl = null;
        const folds = new Map(); // which category bands are open (default: open)
        const list = el("div", { class: "de-condPickList" });
        const crumb = el("div", { class: "de-condCrumb" });
        const pane = el("div", { class: "de-condPickPane" });
        pane.append(
            el("div", { text: this._t("editor.cond_pick_target", "Pick a target") }),
            el("p", {
                class: "de-condPickPaneHelp",
                text: this._t(
                    "editor.cond_pick_target_help",
                    "Rooms follow the floors in Home Assistant. \"Other\" provides a free entity and the clock."
                ),
            })
        );
        search.addEventListener("input", () => {
            query = search.value;
            draw();
        });
        // a band that divides the list — the sections of the drill and of
        // the search all wear one
        const pickSection = (ic, label) => {
            const s = el("div", { class: "de-condPickSection" });
            s.appendChild(icon(ic));
            s.appendChild(el("span", { text: label }));
            list.appendChild(s);
        };

        // -- what the house consists of: states, registries, floors, areas --
        const areas = () => (z.cfg?.ha_areas || []).filter((a) => !a.ghost);
        const floors = () => z.cfg?.ha_floors || [];
        const areasOnFloor = (fid) => areas().filter((a) => a.floor_id === fid);
        const states = () =>
            Object.keys(hass.states || {}).filter(
                (e) => !(z.cfg?.owned_entities || []).includes(e)
            ); // the house's own helper groups mirror decisions, they are
        // nothing to build a condition on (D-2026-135)
        const areaOf = (eid) => this._entityArea(eid);
        const areaName = (id) =>
            id
                ? this._areaName(id)
                : this._t("editor.cond_no_area", "No area");
        const areaEntities = (aid) => states().filter((e) => areaOf(e) === aid);
        const floorEntities = (fid) => {
            const ids = new Set(areasOnFloor(fid).map((a) => a.id));
            return states().filter((e) => ids.has(areaOf(e)));
        };
        const deviceEntities = (id) =>
            states().filter((e) => z.entityDevices?.[e] === id);
        const deviceName = (id) => z.deviceNames?.[id] || id;
        const devicesIn = (areaIds) => {
            const set = new Set(areaIds);
            return Object.keys(z.deviceNames || {}).filter(
                (id) => set.has(z.deviceAreas?.[id]) && deviceEntities(id).length
            );
        };
        const homelessDevices = () =>
            Object.keys(z.deviceNames || {}).filter(
                (id) => !z.deviceAreas?.[id] && deviceEntities(id).length
            );
        const labelEntities = (lid) =>
            states().filter((e) => (z.entityLabels?.[e] || []).includes(lid));
        const homelessEntities = () => states().filter((e) => !areaOf(e));

        // -- the state categories: the headings a scope's entities stand
        // under. Each one names the shape its picked entity takes — the
        // automation editor's quick states in our leaf's clothes
        const CATS = [
            [
                "mdi:motion-sensor",
                "editor.cond_cat_occupancy",
                "Occupancy",
                (d, c) => d === "binary_sensor" && ["occupancy", "motion"].includes(c),
                () => ({ is: "on" }),
            ],
            [
                "mdi:window-open-variant",
                "editor.cond_cat_windows",
                "Windows & doors",
                (d, c) =>
                    d === "binary_sensor" &&
          ["window", "door", "garage_door", "opening"].includes(c),
                () => ({ is: "open" }),
            ],
            [
                "mdi:water",
                "editor.cond_cat_moisture",
                "Moisture",
                (d, c) => d === "binary_sensor" && ["moisture", "leak"].includes(c),
                () => ({ is: "on" }),
            ],
            [
                "mdi:alert-circle-outline",
                "editor.cond_cat_problem",
                "Problems",
                (d, c) =>
                    d === "binary_sensor" &&
          ["problem", "safety", "smoke", "gas", "carbon_monoxide"].includes(c),
                () => ({ is: "on" }),
            ],
            [
                "mdi:battery-alert-variant-outline",
                "editor.cond_cat_battery",
                "Battery",
                (d, c) => d === "binary_sensor" && c === "battery",
                () => ({ is: "on" }),
            ],
            [
                "mdi:window-shutter",
                "editor.cond_cat_covers",
                "Covers",
                (d) => d === "cover",
                () => ({ is: "open" }),
            ],
            [
                "mdi:lightbulb-on-outline",
                "editor.cond_cat_lights",
                "Lights",
                (d) => d === "light",
                () => ({ is: "on" }),
            ],
            [
                "mdi:toggle-switch-variant",
                "editor.cond_cat_switches",
                "Switches",
                (d) => d === "switch" || d === "input_boolean",
                () => ({ is: "on" }),
            ],
            [
                "mdi:fan",
                "editor.cond_cat_fans",
                "Fans",
                (d) => d === "fan",
                () => ({ is: "on" }),
            ],
            [
                "mdi:play-circle-outline",
                "editor.cond_cat_media",
                "Media",
                (d) => d === "media_player",
                () => ({ is: "playing" }),
            ],
            [
                "mdi:account-outline",
                "editor.cond_persons",
                "Persons",
                (d) => d === "person",
                () => ({ is: "home" }),
            ],
            [
                "mdi:form-select",
                "editor.cond_cat_selects",
                "Selections",
                (d) => d === "select" || d === "input_select",
                () => ({ is: "" }),
            ],
            [
                "mdi:thermometer",
                "editor.cond_cat_temperature",
                "Temperature",
                (d, c) => (d === "sensor" || d === "number") && c === "temperature",
                () => ({ op: ">", value: "" }),
            ],
            [
                "mdi:brightness-7",
                "editor.cond_cat_illuminance",
                "Illuminance",
                (d, c) => d === "sensor" && c === "illuminance",
                () => ({ op: ">", value: "" }),
            ],
            [
                "mdi:water-percent",
                "editor.cond_cat_humidity",
                "Humidity",
                (d, c) => d === "sensor" && c === "humidity",
                () => ({ op: ">", value: "" }),
            ],
            [
                "mdi:chart-line",
                "editor.cond_cat_measurements",
                "Measurements",
                (d) => ["sensor", "number", "input_number"].includes(d),
                () => ({ op: ">", value: "" }),
            ],
            [
                "mdi:check-circle-outline",
                "editor.cond_cat_binary",
                "Sensors",
                (d) => d === "binary_sensor",
                () => ({ is: "on" }),
            ],
            [
                "mdi:help-rhombus-outline",
                "editor.cond_cat_rest",
                "Other states",
                () => true,
                () => ({ is: "" }),
            ],
        ];
        const categoryOf = (eid) => {
            const d = eid.split(".")[0];
            const a = hass.states?.[eid]?.attributes || {};
            const c = a.device_class || a.original_device_class || "";
            return CATS.find((cat) => cat[3](d, c));
        };
        // which entities of a scope a category's group question covers —
        // the engine reads these words straight out of the stored leaf
        const SCOPE_FILTER = {
            "editor.cond_cat_occupancy": {
                domains: ["binary_sensor"],
                device_class: ["occupancy", "motion"],
            },
            "editor.cond_cat_windows": {
                domains: ["binary_sensor"],
                device_class: ["window", "door", "garage_door", "opening"],
            },
            "editor.cond_cat_moisture": {
                domains: ["binary_sensor"],
                device_class: ["moisture", "leak"],
            },
            "editor.cond_cat_problem": {
                domains: ["binary_sensor"],
                device_class: ["problem", "safety", "smoke", "gas", "carbon_monoxide"],
            },
            "editor.cond_cat_battery": {
                domains: ["binary_sensor"],
                device_class: ["battery"],
            },
            "editor.cond_cat_covers": { domains: ["cover"] },
            "editor.cond_cat_lights": { domains: ["light"] },
            "editor.cond_cat_switches": { domains: ["switch", "input_boolean"] },
            "editor.cond_cat_fans": { domains: ["fan"] },
            "editor.cond_cat_media": { domains: ["media_player"] },
            "editor.cond_persons": { domains: ["person"] },
            "editor.cond_cat_selects": { domains: ["select", "input_select"] },
            "editor.cond_cat_binary": { domains: ["binary_sensor"] },
        };

        const typeEntries = () => [
            {
                label: this._t("editor.cond_state", "State"),
                icon: this._condIcon("state"),
                desc: this._t(
                    "editor.cond_state_help",
                    "An entity reports one of these states."
                ),
                make: () => ({ entity: "", is: "" }),
            },
            {
                label: this._t("editor.cond_state_for", "State for a while"),
                icon: "mdi:timer-outline",
                desc: this._t(
                    "editor.cond_state_for_help",
                    "A state that must persist for a certain duration before it counts."
                ),
                make: () => ({ entity: "", is: "", for_min: 10 }),
            },
            {
                label: this._t("editor.cond_value", "Value"),
                icon: this._condIcon("value"),
                desc: this._t(
                    "editor.cond_value_help",
                    "Compares a state or attribute with a number or text."
                ),
                make: () => ({ entity: "", op: ">", value: "" }),
            },
            {
                label: this._t("editor.cond_attr", "Attribute value"),
                icon: "mdi:format-list-text",
                desc: this._t(
                    "editor.cond_attr_help",
                    "Compares an attribute of an entity with a number or text."
                ),
                make: () => ({ entity: "", attribute: "", op: ">", value: "" }),
            },
            {
                label: this._t("editor.cond_time", "Time"),
                icon: this._condIcon("time"),
                desc: this._t(
                    "editor.cond_time_block_help",
                    "The time is within a selected window on selected weekdays."
                ),
                make: () => ({ time: { from: "22:00", to: "06:00" } }),
            },
        ];
        const blockEntries = () => [
            {
                label: this._t("editor.cond_and", "And"),
                icon: this._condIcon("and"),
                desc: this._t(
                    "editor.cond_and_help",
                    "Applies while every contained condition applies."
                ),
                make: () => ({ and: [{ entity: "", is: "" }] }),
            },
            {
                label: this._t("editor.cond_or", "Or"),
                icon: this._condIcon("or"),
                desc: this._t(
                    "editor.cond_or_help",
                    "Applies while at least one contained condition applies."
                ),
                make: () => ({ or: [{ entity: "", is: "" }] }),
            },
            {
                label: this._t("editor.cond_not", "Not"),
                icon: this._condIcon("not"),
                desc: this._t("editor.cond_not_help", "Applies while no contained condition applies."),
                make: () => ({ not: [{ entity: "", is: "" }] }),
            },
        ];
        // the states the house reports most — the search answers state
        // words with them, entity left free for the edit popup
        const stateEntries = () =>
            [
                ["on", "mdi:toggle-switch-outline", "On"],
                ["off", "mdi:toggle-switch-off-outline", "Off"],
                ["home", "mdi:home", "Home"],
                ["not_home", "mdi:home-export-outline", "Not home"],
                ["open", "mdi:arrow-up-bold-box-outline", "Open"],
                ["closed", "mdi:arrow-down-bold-box-outline", "Closed"],
                ["locked", "mdi:lock", "Locked"],
                ["unlocked", "mdi:lock-open-outline", "Unlocked"],
                ["playing", "mdi:play", "Playing"],
                ["paused", "mdi:pause", "Paused"],
                ["idle", "mdi:pause-circle-outline", "Idle"],
            ].map(([st, ic, fb]) => ({
                label: this._t(`editor.state_words.${st}`, fb),
                id: st,
                icon: ic,
                make: () => ({ entity: "", is: st }),
            }));

        // -- rows -------------------------------------------------------------
        const row = (it) => {
            const b = el("button", { class: "de-condPickItem" });
            b.appendChild(icon(it.icon || "mdi:circle-outline"));
            b.appendChild(
                el(
                    "span",
                    { class: "de-condPickItemText" },
                    el("strong", { text: it.label }),
                    it.small ? el("small", { text: it.small }) : null
                )
            );
            if (it.drill)
                b.appendChild(icon("mdi:chevron-right", "de-condPickChevron"));
            b.addEventListener("click", () => {
                if (it.drill) {
                    path.push(it.drill);
                    query = "";
                    search.value = "";
                    draw();
                    return;
                }
                dlg.close();
                onPick(it.make());
            });
            return b;
        };
        const entityRows = (eids, step) => {
            const sorted = [...new Set(eids)].sort((a, b) =>
                labelOf(hass, a).localeCompare(labelOf(hass, b))
            );
            const groups = [];
            for (const eid of sorted) {
                const cat = categoryOf(eid);
                let g = groups.find((x) => x[0] === cat);
                if (!g) groups.push((g = [cat, []]));
                g[1].push(eid);
            }
            for (const [cat, ids] of groups) {
                const box = catBand(
                    cat[0],
                    this._t(cat[1], cat[2]),
                    step && `cats/${step.k}:${step.id}/${cat[1]}`
                );
                // the scope's own question first: all or any of this category
                const flt = step && SCOPE_FILTER[cat[1]];
                if (flt) {
                    const shape = cat[4]();
                    box.appendChild(
                        row({
                            label: this._t(cat[1], cat[2]),
                            small: this._t(
                                "editor.cond_group_hint",
                                "Whether all or at least one entity applies"
                            ),
                            icon: "mdi:circle-multiple-outline",
                            make: () => ({
                                scope: { kind: step.k, id: step.id, ...flt },
                                is: shape.is ?? "",
                                match: "all",
                            }),
                        })
                    );
                }
                for (const eid of ids.slice(0, 80))
                    box.appendChild(
                        row({
                            label: labelOf(hass, eid) || eid,
                            small: eid,
                            icon: entityIcon(hass, eid),
                            make: () => ({ entity: eid, ...cat[4]() }),
                        })
                    );
                if (ids.length > 80)
                    box.appendChild(
                        el("div", {
                            class: "de-condPickNone",
                            text: `… +${ids.length - 80}`,
                        })
                    );
            }
        };
        const deviceRows = (ids, step) => {
            if (!ids.length) return;
            const box = catBand(
                "mdi:memory",
                this._t("editor.cond_devices", "Devices"),
                step && `devices/${step.k}:${step.id}`
            );
            for (const id of ids)
                box.appendChild(
                    row({
                        label: deviceName(id),
                        small: String(deviceEntities(id).length),
                        icon: "mdi:chip",
                        drill: { k: "device", id, label: deviceName(id) },
                    })
                );
        };
        const areaRowData = (a) => ({
            label: this._areaName(a.id),
            icon: registryIcon(a.icon) || "mdi:home-variant-outline",
            drill: { k: "area", id: a.id, label: this._areaName(a.id) },
        });
        // a category band; with a fold key it opens and closes its box of
        // rows — long rooms should not force long scrolls
        const catBand = (ic, label, foldKey) => {
            if (!foldKey) {
                pickSection(ic, label);
                return list;
            }
            const open = folds.get(foldKey) !== false;
            const band = el("div", { class: "de-condPickSection de-condPickFold" });
            band.appendChild(icon(ic));
            band.appendChild(el("span", { text: label }));
            band.appendChild(
                icon(open ? "mdi:chevron-up" : "mdi:chevron-down", "de-condPickCaret")
            );
            band.addEventListener("click", () => {
                folds.set(foldKey, !open);
                draw();
            });
            list.appendChild(band);
            const box = el("div", { class: "de-condPickFoldBox" });
            list.appendChild(box);
            if (!open) box.style.display = "none";
            return box;
        };

        // -- the levels ---------------------------------------------------------
        const scopeEntities = (step) =>
            step.k === "area"
                ? areaEntities(step.id)
                : step.k === "floor"
                    ? floorEntities(step.id)
                    : step.k === "device"
                        ? deviceEntities(step.id)
                        : step.k === "label"
                            ? labelEntities(step.id)
                            : step.k === "persons"
                                ? states().filter((e) => e.startsWith("person."))
                                : homelessEntities();
        const drawRoot = () => {
            const fl = floors();
            const live = areas().filter((a) => areaEntities(a.id).length);
            pickSection("mdi:home", this._t("editor.cond_home", "Home"));
            if (fl.length) {
                for (const f of fl) {
                    const rooms = areasOnFloor(f.id).filter(
                        (a) => areaEntities(a.id).length
                    );
                    if (!rooms.length) continue;
                    list.appendChild(
                        row({
                            label: f.name || f.id,
                            small: String(rooms.length),
                            icon: registryIcon(f.icon) || "mdi:office-building",
                            drill: { k: "floor", id: f.id, label: f.name || f.id },
                        })
                    );
                }
                for (const a of live)
                    if (!a.floor_id) list.appendChild(row(areaRowData(a)));
            } else for (const a of live) list.appendChild(row(areaRowData(a)));
            // areas the entities know but the registry no longer names
            const known = new Set(areas().map((a) => a.id));
            for (const id of new Set(
                states().map(areaOf).filter((a) => a && !known.has(a))
            ))
                list.appendChild(
                    row({
                        label: this._areaName(id),
                        icon: "mdi:home-variant-outline",
                        drill: { k: "area", id, label: this._areaName(id) },
                    })
                );
            // a house whose registries have not arrived still lists its states
            if (!z.registries && !hass.entities?.entities && !live.length && !fl.length)
                entityRows(states());

            pickSection(
                "mdi:dots-horizontal",
                this._t("editor.cond_other", "Other")
            );
            if (states().some((e) => e.startsWith("person.")))
                list.appendChild(
                    row({
                        label: this._t("editor.cond_persons", "Persons"),
                        icon: "mdi:account-group-outline",
                        drill: {
                            k: "persons",
                            id: "persons",
                            label: this._t("editor.cond_persons", "Persons"),
                        },
                    })
                );
            for (const it of typeEntries())
                list.appendChild(
                    row({ label: it.label, small: it.desc, icon: it.icon, make: it.make })
                );
            for (const it of blockEntries())
                list.appendChild(
                    row({ label: it.label, small: it.desc, icon: it.icon, make: it.make })
                );

            const homeless = homelessEntities();
            const hdevs = homelessDevices();
            if (homeless.length || hdevs.length) {
                pickSection(
                    "mdi:help-box-outline",
                    this._t("editor.cond_unassigned", "Unassigned")
                );
                if (homeless.length)
                    list.appendChild(
                        row({
                            label: this._t("editor.cond_entities", "Entities"),
                            small: String(homeless.length),
                            icon: "mdi:format-list-bulleted",
                            drill: {
                                k: "ents",
                                id: "",
                                label: this._t("editor.cond_unassigned", "Unassigned"),
                            },
                        })
                    );
                if (hdevs.length)
                    list.appendChild(
                        row({
                            label: this._t("editor.cond_devices", "Devices"),
                            small: String(hdevs.length),
                            icon: "mdi:memory",
                            drill: {
                                k: "devices",
                                id: "",
                                label: this._t("editor.cond_devices", "Devices"),
                            },
                        })
                    );
            }
            const labels = Object.entries(z.labelReg || {});
            if (labels.length) {
                pickSection("mdi:label-outline", this._t("editor.cond_labels", "Labels"));
                for (const [id, l] of labels) {
                    const n = labelEntities(id).length;
                    if (!n) continue;
                    list.appendChild(
                        row({
                            label: l.name || id,
                            small: String(n),
                            icon: registryIcon(l.icon) || "mdi:label-outline",
                            drill: { k: "label", id, label: l.name || id },
                        })
                    );
                }
            }
        };
        const drawSearch = (hit) => {
            const match = (it) =>
                hit(it.label) || hit(it.desc) || hit(it.small) || hit(it.id);
            const targets = [];
            for (const f of floors())
                if (hit(f.name) || hit(f.id))
                    targets.push({
                        label: f.name || f.id,
                        icon: registryIcon(f.icon) || "mdi:office-building",
                        drill: { k: "floor", id: f.id, label: f.name || f.id },
                    });
            for (const a of areas())
                if (hit(this._areaName(a.id)) || hit(a.id)) targets.push(areaRowData(a));
            for (const [id, l] of Object.entries(z.labelReg || {}))
                if (hit(l.name) || hit(id))
                    targets.push({
                        label: l.name || id,
                        icon: registryIcon(l.icon) || "mdi:label-outline",
                        drill: { k: "label", id, label: l.name || id },
                    });
            const ents = [];
            for (const eid of states()) {
                if (!hit(labelOf(hass, eid)) && !hit(eid)) continue;
                ents.push({
                    label: labelOf(hass, eid) || eid,
                    small: `${eid} · ${areaName(areaOf(eid))}`,
                    icon: entityIcon(hass, eid),
                    make: () => ({ entity: eid, ...categoryOf(eid)[4]() }),
                });
                if (ents.length >= 40) break;
            }
            for (const [ic, label, items] of [
                [
                    "mdi:eye-check-outline",
                    this._t("editor.cond_tab_state", "By state"),
                    stateEntries().filter(match),
                ],
                [
                    "mdi:map-marker-outline",
                    this._t("editor.cond_tab_target", "By target"),
                    targets.filter(match),
                ],
                [
                    "mdi:format-list-bulleted",
                    this._t("editor.cond_entities", "Entities"),
                    ents,
                ],
                [
                    "mdi:tools",
                    this._t("editor.cond_tab_type", "By type"),
                    typeEntries().filter(match),
                ],
                [
                    "mdi:call-split",
                    this._t("editor.cond_tab_block", "By block"),
                    blockEntries().filter(match),
                ],
            ]) {
                if (!items.length) continue;
                pickSection(ic, label);
                for (const it of items) list.appendChild(row(it));
            }
        };
        const draw = () => {
            list.replaceChildren();
            crumb.replaceChildren();
            const q = query.trim().toLowerCase();
            if (titleEl)
                titleEl.textContent = path.length ? path[path.length - 1].label : addTitle;
            const empty = el("div", {
                class: "de-condPickNone",
                text: this._t("editor.cond_none_found", "No match"),
            });
            if (q) {
                const hit = (s) => !!s && String(s).toLowerCase().includes(q);
                drawSearch(hit);
                if (!list.children.length) list.appendChild(empty);
                return;
            }
            if (path.length) {
                crumb.appendChild(
                    button("mdi:arrow-left " + this._t("editor.cond_back", "Back"), {
                        class: "de-text",
                        onclick: () => {
                            path.pop();
                            draw();
                        },
                    })
                );
                crumb.appendChild(el("span", { text: path[path.length - 1].label }));
            }
            const step = path[path.length - 1];
            if (!step) drawRoot();
            else if (step.k === "devices") deviceRows(homelessDevices(), step);
            else {
                // on a floor the rooms come first — one taps through to the
                // scope one wants, the way HA's target dialog reads
                if (step.k === "floor") {
                    const rooms = areasOnFloor(step.id).filter(
                        (a) => areaEntities(a.id).length
                    );
                    if (rooms.length) {
                        pickSection(
                            "mdi:home-variant-outline",
                            this._t("editor.cond_rooms", "Rooms")
                        );
                        for (const a of rooms) list.appendChild(row(areaRowData(a)));
                    }
                    deviceRows(devicesIn(areasOnFloor(step.id).map((a) => a.id)), step);
                } else if (step.k === "area")
                    deviceRows(devicesIn([step.id]), step);
                entityRows(
                    scopeEntities(step),
                    ["area", "floor", "device", "label"].includes(step.k) ? step : null
                );
            }
            if (!list.children.length) list.appendChild(empty);
        };
        body.append(crumb, search, el("div", { class: "de-condPickCols" }, list, pane));
        // the areas arrive with the entity registry — redraw once they are in
        if (!z.registries && !hass.entities?.entities && hass.callWS)
            this._loadEntityAreas().then(() => {
                if (list.isConnected) draw();
            });
        const dlg = this._sheet(
            addTitle,
            this._t(
                "editor.cond_add_help",
                "Blocks group conditions; a condition checks the state of an entity."
            ),
            body,
            null,
            { wide: true, fixed: true }
        );
        // drilling retitles the dialog the way HA's does; the crumb above the
        // search carries the way back
        titleEl = dlg.sheet?.querySelector?.(".de-dialog-head h3") || null;
        draw();
    }

    /// one condition edited in a popup — live like the device sheet, the
    /// head's discard button rewinds everything this popup touched
    /// (D-2026-111)
    _condEditSheet(node, refresh) {
        this._condNormalize(node);
        const snap = JSON.parse(JSON.stringify(node));
        this._sheet(
            this._condWords()[this._condKind(node)],
            this._condSummary(node) ||
        this._t("editor.cond_untyped", "Nothing selected yet — tap to edit"),
            this._condEditBody(node),
            () => refresh(),
            {
                fixed: true,
                onDiscard: () => {
                    for (const k of Object.keys(node)) delete node[k];
                    Object.assign(node, snap);
                    this._cfgDirty();
                },
            }
        );
    }

    /// the popup's body — groups stack their children as cards in the
    /// floors' visual language; leaves show their form. Children open
    /// their own popups; the optional refreshHead keeps the group's own
    /// summary honest while its body edits
    _condEditBody(node, refreshHead) {
        const kind = this._condKind(node);
        if (kind === "time") return this._condTimeForm(node);
        if (kind !== "and" && kind !== "or" && kind !== "not")
            return this._condLeafForm(node, kind);
        const box = el("div", { class: "de-condKids" });
        const redraw = () => {
            draw();
            if (refreshHead) refreshHead();
        };
        const draw = () => {
            box.replaceChildren();
            node[kind].forEach((child, i) =>
                box.appendChild(
                    this._condCard(
                        child,
                        () => {
                            node[kind].splice(i, 1);
                            this._cfgDirty();
                            redraw();
                        },
                        () => this._condEditSheet(child, redraw)
                    )
                )
            );
            box.appendChild(
                button("mdi:plus " + this._t("editor.cond_add", "Add condition"), {
                    class: "de-text",
                    onclick: () =>
                        this._condPickSheet((made) => {
                            node[kind].push(made);
                            this._cfgDirty();
                            redraw();
                            this._condEditSheet(made, redraw);
                        }),
                })
            );
        };
        draw();
        return box;
    }

    /// a condition as a card — the head, caret and body the floors, rooms
    /// and controllers wear. Blocks fold open to their children, built on
    /// first opening; a leaf never folds — the entity level is edited in
    /// the popup, and the head itself opens it (D-2026-111)
    _condCard(node, remove, edit) {
        this._condNormalize(node);
        const kind = this._condKind(node);
        const group = kind === "and" || kind === "or" || kind === "not";
        const root = el(
            "div",
            { class: "de-exp de-condCard" + (group ? "" : " de-condLeaf") }
        );
        const head = el("div", { class: "de-expHead" });
        head.appendChild(icon("mdi:chevron-down", "de-expCaret"));
        head.appendChild(icon(this._condIcon(kind), "de-cardIcon"));
        head.appendChild(
            el("h3", { class: "de-expTitle", text: this._condWords()[kind] })
        );
        const sum = el("span", { class: "de-expSummary" });
        head.appendChild(sum);
        const refresh = () => {
            const text = this._condSummary(node);
            sum.textContent =
                text || this._t("editor.cond_untyped", "Nothing selected yet — tap to edit");
            sum.classList.toggle("de-condEmpty", !text);
        };
        refresh();
        if (edit) {
            const pen = iconButton(
                "mdi:pencil-outline",
                () => edit(),
                this._t("editor.cond_edit", "Edit condition")
            );
            pen.addEventListener("click", (ev) => ev.stopPropagation());
            head.appendChild(pen);
        }
        const del = iconButton(
            "mdi:delete-outline",
            () => remove(),
            this._t("editor.cond_remove", "Remove condition")
        );
        del.classList.add("de-expDel");
        del.addEventListener("click", (ev) => ev.stopPropagation());
        head.appendChild(del);
        if (!group && edit) {
            // a leaf's whole life is the popup — the head goes straight there
            root.appendChild(head);
            head.addEventListener("click", () => edit());
            return root;
        }
        const body = el("div", { class: "de-expBody" });
        root.append(head, el("div", { class: "de-expAnim" }, body));
        body.style.display = "none";
        let built = false;
        head.addEventListener("click", () => {
            const open = root.classList.toggle("de-expOpen");
            body.style.display = open ? "" : "none";
            if (open && !built) {
                built = true;
                body.appendChild(this._condEditBody(node, refresh));
            }
        });
        return root;
    }

    /// a time leaf — the window and the weekday chips; no day ticked is
    /// every day, the window may wrap past midnight
    _condTimeForm(node) {
        node.time = node.time || {};
        const t = node.time;
        const line = el("div", { class: "de-gateRow" });
        line.appendChild(
            el("span", { class: "de-gateWord", text: this._t("editor.cond_from", "from") })
        );
        line.appendChild(
            timeInput(t.from || "22:00", (v) => {
                t.from = v;
                this._cfgDirty();
            })
        );
        line.appendChild(
            el("span", { class: "de-gateWord", text: this._t("editor.cond_to", "to") })
        );
        line.appendChild(
            timeInput(t.to || "06:00", (v) => {
                t.to = v;
                this._cfgDirty();
            })
        );
        const days = new Set(t.days || []);
        for (let d = 0; d < 7; d++) {
            const chip = el("label", { class: "de-dayChip" });
            const cb = document.createElement("input");
            cb.type = "checkbox";
            cb.checked = days.has(d);
            cb.addEventListener("change", () => {
                if (cb.checked) days.add(d);
                else days.delete(d);
                t.days = [...days].sort((a, b) => a - b);
                this._cfgDirty();
            });
            chip.append(cb, document.createTextNode(" " + this._dayName(d)));
            line.appendChild(chip);
        }
        line.appendChild(
            el("div", {
                class: "de-fieldHelp",
                text: this._t(
                    "editor.cond_time_help",
                    "The time window may cross midnight. Without selected weekdays it applies every day."
                ),
            })
        );
        return line;
    }

    /// a leaf's form — entity, states, comparison; the fields rebuild
    /// themselves when the entity changes, their suggestions follow it
    /// a scope leaf's form — where the question points, whether all or
    /// any of them must answer, the states and the stretch (D-2026-111)
    _condScopeForm(node) {
        const form = el("div", { class: "de-gateRow" });
        form.appendChild(
            el("div", {
                class: "de-condScopeNote",
                text: this._scopeLabel(node.scope),
            })
        );
        form.appendChild(
            selectBox(
                [
                    ["any", "cond_match_any", "any of them"],
                    ["all", "cond_match_all", "all of them"],
                ].map(([id, k, fb]) => ({
                    id,
                    label: this._t(`editor.${k}`, fb),
                })),
                node.match || "all",
                (v) => {
                    node.match = v;
                    this._cfgDirty();
                }
            )
        );
        form.appendChild(
            this._comboInput(
                Array.isArray(node.is) ? node.is.join(",") : node.is || "",
                (v) => {
                    node.is = v;
                    this._cfgDirty();
                },
                [
                    "on",
                    "off",
                    "open",
                    "closed",
                    "home",
                    "not_home",
                    "locked",
                    "unlocked",
                    "playing",
                    "paused",
                    "idle",
                ],
                "closed"
            )
        );
        form.appendChild(
            el("span", {
                class: "de-gateWord",
                text: this._t("editor.cond_for", "for"),
            })
        );
        const forMin = document.createElement("input");
        forMin.type = "number";
        forMin.min = "0";
        forMin.max = "720";
        forMin.step = "5";
        forMin.className = "de-gateFor";
        forMin.value = String(node.for_min ?? 0);
        forMin.title = this._t(
            "editor.sleep_gate_for_help",
            "How long the state must persist before it delays Sleep — 0 = immediately."
        );
        forMin.addEventListener("change", () => {
            node.for_min = Number(forMin.value) || 0;
            this._cfgDirty();
        });
        form.append(forMin);
        form.appendChild(
            el("span", {
                class: "de-gateWord",
                text: this._t("editor.cond_min", "min"),
            })
        );
        return form;
    }

    _condLeafForm(node, kind) {
        if (kind === "scope") return this._condScopeForm(node);
        const form = el("div", { class: "de-gateRow" });
        const redraw = () => form.replaceChildren(...build());
        const build = () => {
            const parts = [];
            parts.push(
                this._entityPicker({
                    value: node.entity || "",
                    noClear: true, // the leaf's entity is what it asks — no ×
                    ph:
                        kind === "state"
                            ? "media_player.bedroom"
                            : "sensor.bedroom_temperature",
                    onChange: (v) => {
                        node.entity = v;
                        this._cfgDirty();
                        redraw(); // the suggestions follow the picked entity
                    },
                })
            );
            if (kind === "state") {
                parts.push(
                    this._comboInput(
                        Array.isArray(node.is) ? node.is.join(",") : node.is || "",
                        (v) => {
                            node.is = v;
                            this._cfgDirty();
                        },
                        this._stateOptions(node.entity),
                        "playing"
                    )
                );
                parts.push(
                    el("span", {
                        class: "de-gateWord",
                        text: this._t("editor.cond_for", "for"),
                    })
                );
                const forMin = document.createElement("input");
                forMin.type = "number";
                forMin.min = "0";
                forMin.max = "720";
                forMin.step = "5";
                forMin.className = "de-gateFor";
                forMin.value = String(node.for_min ?? 0);
                forMin.title = this._t(
                    "editor.sleep_gate_for_help",
                    "How long the state must persist before it delays Sleep — 0 = immediately."
                );
                forMin.addEventListener("change", () => {
                    node.for_min = Number(forMin.value) || 0;
                    this._cfgDirty();
                });
                parts.push(forMin);
                parts.push(
                    el("span", {
                        class: "de-gateWord",
                        text: this._t("editor.cond_min", "min"),
                    })
                );
            } else {
                const attrs = Object.keys(
                    this._hass?.states?.[node.entity]?.attributes || {}
                );
                parts.push(
                    this._comboInput(
                        node.attribute || "",
                        (v) => {
                            node.attribute = v.trim();
                            this._cfgDirty();
                            redraw(); // the value suggestions follow the attribute
                        },
                        attrs.sort(),
                        this._t("editor.cond_attribute_ph", "attribute — empty: the state")
                    )
                );
                parts.push(
                    selectBox(
                        [
                            ["==", "eq", "is"],
                            ["!=", "ne", "is not"],
                            ["<", "lt", "below"],
                            ["<=", "le", "at or below"],
                            [">", "gt", "above"],
                            [">=", "ge", "at or above"],
                        ].map(([id, k, fb]) => ({
                            id,
                            label: this._t(`editor.cond_op_${k}`, fb),
                        })),
                        node.op || ">",
                        (v) => {
                            node.op = v;
                            this._cfgDirty();
                        }
                    )
                );
                const valueCtl = this._comboInput(
                    node.value ?? "",
                    (v) => {
                        node.value = v;
                        this._cfgDirty();
                    },
                    this._valueOptions(node.entity, node.attribute),
                    "21"
                );
                parts.push(valueCtl);
                // the leaf's own eyedropper (D-2026-164): whatever the picked
                // entity reports right now — its state or the named attribute —
                // is the proven number for this very threshold. Only numbers:
                // state words stay a typed, suggested choice. It shows even
                // before an entity is picked, then dormant (D-2026-167)
                const liveValue = () => {
                    const s = this._hass?.states?.[node.entity];
                    if (!s) return null;
                    const raw = node.attribute ? s.attributes?.[node.attribute] : s.state;
                    if (raw == null || raw === "") return null;
                    const n = Number(raw);
                    return Number.isFinite(n) ? n : null;
                };
                parts.push(this._grabButton(valueCtl.children[0], liveValue));
            }
            return parts;
        };
        form.append(...build());
        return form;
    }

    _dayName(d) {
        try {
            return new Intl.DateTimeFormat(this._hass?.language || "en", {
                weekday: "short",
            }).format(new Date(2026, 10, 2 + d)); // 2026-11-02 was a Monday
        } catch {
            return ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"][d];
        }
    }
};
