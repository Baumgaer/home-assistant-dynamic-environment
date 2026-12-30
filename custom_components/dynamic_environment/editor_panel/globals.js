// Dynamic Environment editor — the global card: sources, night, manual, scripts, passages, zones (D-2026-26).
//
// A feature mixin of the one custom element: panel.js folds all mixins back
// into DynamicEnvironmentEditor, so every `this` below is the live editor.
// Split mechanically from panel.js — no method body was rewritten.

import { el } from "./compass.js";
import { toggleChip, numberField, timeInput, iconButton, hint, sectionTitle, labelText, button, textInput, selectBox } from "./controls.js";

export const GlobalsMixin = (Base) => class extends Base {

    // --------------------------------------------------------- global config --
    // Round-24 feedback: the house-wide settings are a heading like the
    // floors below, each topic its own small collapsible card — nothing is
    // buried in one scroll wall anymore. Global exceptions have no UI on
    // purpose: devices are opted out per room from now on (D-2026-75);
    // the backend key keeps working for hand-edited configs.
    _globalSection() {
        const frag = document.createDocumentFragment();
        frag.appendChild(
            sectionTitle(
                "mdi:cog-outline",
                this._t("editor.global_title", "Global configuration")
            )
        );
        frag.appendChild(
            hint(
                this._t(
                    "editor.global_help",
                    "These settings apply throughout the house unless a room overrides them."
                )
            )
        );
        frag.appendChild(this._globalSourcesCard());
        frag.appendChild(this._globalNightCard());
        frag.appendChild(this._globalHandCard());
        frag.appendChild(this._globalScriptsCard());
        frag.appendChild(this._globalPassagesCard());
        frag.appendChild(this._globalZonesCard());
        return frag;
    }

    _globalSourcesCard() {
        const z = this._state;
        const g = z.cfg.config.global;
        const card = this._card(
            "global.sources",
            "mdi:weather-partly-cloudy",
            this._t("editor.sources", "Environment sources"),
            [
                document.createTextNode(
                    this._t(
                        "editor.sources_help_short",
                        "Sun, weather, alarm system"
                    )
                ),
            ]
        );
        const body = card.body;
        body.appendChild(
            el("p", {
                class: "de-sectionHelp",
                text: this._t(
                    "editor.sources_help",
                    "Basic data the integration always observes: sun position and weather — blinds only react to real sunshine — and, if configured, the alarm system: while armed, the house counts as empty."
                ),
            })
        );
        body.appendChild(
            this._fieldRow(
                this._t("editor.weather", "Weather entity"),
                this._t("editor.weather_help", "The weather determines whether sun shading makes sense: blinds do not lower when the sun is hidden behind clouds. The entity is found under Settings → Devices & Services."),
                this._entityPicker({
                    value: g.weather_entity || "",
                    domains: ["weather"],
                    ph: "weather.forecast_home",
                    onChange: (v) => {
                        g.weather_entity = v || null;
                        this._cfgDirty();
                    },
                })
            )
        );
        body.appendChild(
            this._fieldRow(
                this._t("editor.outdoor_lux", "Outdoor brightness"),
                this._t("editor.outdoor_lux_help", "Optional. How bright the sun really is outside — a light sensor, or a weather entity that reports brightness. Some weather services (e.g. weather.com) never do; naming one here keeps outdoor brightness — and any rule built on it — alive while the sky entity above stays the more accurate one."),
                this._entityPicker({
                    value: g.outdoor_lux_entity || "",
                    domains: ["sensor", "weather"],
                    ph: "sensor.outdoor_lux",
                    onChange: (v) => {
                        g.outdoor_lux_entity = v || null;
                        this._cfgDirty();
                    },
                })
            )
        );
        body.appendChild(
            this._fieldRow(
                this._t("editor.security", "Alarm panel"),
                this._t("editor.security_help", "If an alarm system is available, state its status here: while armed, the house behaves as if nobody is there — even without presence sensors."),
                this._entityPicker({
                    value: g.security_entity || "",
                    domains: ["alarm_control_panel", "binary_sensor", "input_select"],
                    ph: "alarm_control_panel.home",
                    onChange: (v) => {
                        g.security_entity = v || null;
                        this._cfgDirty();
                    },
                })
            )
        );
        body.appendChild(
            this._fieldRow(
                this._t("editor.security_armed", "Armed-away state"),
                this._t("editor.security_armed_help", "The alarm state that means the house is empty — usually armed_away. While it is active, the integration switches to Away or Sleep."),
                textInput(g.security_armed_state || "armed_away", (v) => {
                    g.security_armed_state = v;
                    this._cfgEdited();
                }, "armed_away")
            )
        );
        return card;
    }

    _globalNightCard() {
        const z = this._state;
        const g = z.cfg.config.global;
        g.night_rest = g.night_rest || ["22:30", "06:30"];
        const card = this._card(
            "global.night",
            "mdi:weather-night",
            this._t("editor.night_title", "Night & quiet"),
            [document.createTextNode(`${g.night_rest[0]}–${g.night_rest[1]}`)]
        );
        const body = card.body;
        body.appendChild(
            el("p", {
                class: "de-sectionHelp",
                text: this._t(
                    "editor.night_help",
                    "The evening and night of the house: the night rest window, the shared night of all bedrooms and the conditions that delay the automatic Sleep mode."
                ),
            })
        );
        const nightRow = document.createElement("div");
        nightRow.className = "de-fieldRow";
        nightRow.append(
            labelText(this._t("editor.night_rest", "Night rest")),
            el(
                "div",
                { class: "de-timeRow" },
                timeInput(g.night_rest[0], (v) => {
                    g.night_rest[0] = v;
                    this._cfgEdited();
                }),
                el("span", { text: "–" }),
                timeInput(g.night_rest[1], (v) => {
                    g.night_rest[1] = v;
                    this._cfgEdited();
                })
            ),
            el(
                "div",
                {
                    class: "de-fieldHelp",
                    text: this._t(
                        "editor.night_rest_help",
                        "The time frame the house counts as night: within it rooms fall asleep automatically, blinds close for the night and speakers and messages turn quiet."
                    ),
                }
            )
        );
        body.appendChild(nightRow);
        // the house goes to bed with its bedrooms (D-2026-134): once only
        // sleeping bedrooms are occupied, the whole house turns in - a
        // player in a room counts as a person, a sleep aid never does
        const houseNightRow = document.createElement("label");
        houseNightRow.className = "de-neg";
        const houseNightBox = document.createElement("input");
        houseNightBox.type = "checkbox";
        houseNightBox.checked = !!g.house_night;
        houseNightBox.addEventListener("change", () => {
            if (houseNightBox.checked) g.house_night = true;
            else delete g.house_night;
            this._cfgEdited();
        });
        houseNightRow.append(
            houseNightBox,
            document.createTextNode(
                " " +
          this._t("editor.house_night", "Collective night")
            )
        );
        body.appendChild(houseNightRow);
        body.appendChild(
            el("div", {
                class: "de-fieldHelp",
                text: this._t(
                    "editor.house_night_help",
                    "Switches the entire house to Sleep when its bedrooms have gone to sleep: blackout, temperature setback and quiet. A running player counts as a person in its room; sleep aids such as white noise do not. The house sleeps until the last sleeper gets up — and whoever is up elsewhere never wakes the household: their own room wakes, living the hour, while the rest of the house keeps sleeping."
                ),
            })
        );
        // the wake timer (D-2026-134) retired with D-2026-149: the room
        // classes say who may wake the house - transit never, mixed only
        // while promoted - so no grace minute is needed any more
        // the consideration cap setting died with D-2026-136: consideration
        // is derived from the wake logic now - no knob, no clock
        // sleep gate (D-2026-42): conditions that must clear before Sleep —
        // the user's "Bedingungskonfigurator", since D-2026-111 the full
        // automation stack: And/Or/Not nest freely, State/Value/Time ask
        g.sleep_gate = g.sleep_gate || [];
        const gateBox = this._section(
            "mdi:power-sleep",
            this._t("editor.sleep_gate", "Conditions that delay Sleep mode"),
            this._t(
                "editor.sleep_gate_help",
                "Conditions that delay the automatic switch to Sleep mode — for example \"bedroom speaker = playing\" postpones Sleep until the playback ends. Conditions are combined with And, Or and Not; a manually chosen Sleep starts immediately."
            )
        );
        gateBox.appendChild(
            this._condList(g.sleep_gate, {
                addLabel: this._t("editor.sleep_gate_add", "Add condition"),
            })
        );
        body.appendChild(gateBox);
        return card;
    }

    _globalHandCard() {
        const z = this._state;
        const g = z.cfg.config.global;
        // auto-release of hand-held devices (D-2026-62): how long the house
        // keeps its hands off a device a human operated — global on purpose,
        // one promise for the whole house
        const card = this._card(
            "global.hand",
            "mdi:hand-back-right",
            this._t("editor.manual_title", "Manual operation"),
            [
                document.createTextNode(
                    this._tf(
                        "editor.manual_release_hours",
                        { n: `${g.manual_release_h ?? 12}` },
                        `${g.manual_release_h ?? 12} h`
                    )
                ),
            ]
        );
        card.body.appendChild(
            el("p", {
                class: "de-sectionHelp",
                text: this._t(
                    "editor.manual_help",
                    "When a lamp, thermostat or blind is operated by hand, the automatic control pauses for that device — for as long as set below. Everything else continues as usual."
                ),
            })
        );
        card.body.appendChild(
            numberField(
                this._t("editor.manual_release", "Hand-held devices return after (h)"),
                this._t("editor.manual_release_help", "How long a manually operated device remains under manual control at most. Usually it returns sooner: as soon as the automatic control would set the value the device already has, when the room's mode changes, or when the room becomes empty. 0 = the timer never returns devices on its own."),
                g.manual_release_h ?? 12,
                (v) => {
                    g.manual_release_h = v;
                    this._cfgEdited();
                },
                { min: 0, max: 720, step: 1 }
            )
        );
        // the night's hand-back list (D-2026-144) retired with D-2026-149:
        // no hand-held device ever returns alone any more - it rides the
        // automation's next movement of its kind, so no controller needs
        // a night exemption. The noise classes (D-2026-152) know every
        // kind, and the device sheet can name a louder or quieter one.
        // the calm release (D-2026-149/152): while the house sleeps, a due
        // return waits as quietly as its class allows - off hands every
        // device back at its due moment
        const calmRow = document.createElement("label");
        calmRow.className = "de-neg";
        const calmBox = document.createElement("input");
        calmBox.type = "checkbox";
        calmBox.checked = g.calm_release !== false;
        calmBox.addEventListener("change", () => {
            if (calmBox.checked) delete g.calm_release;
            else g.calm_release = false;
            this._cfgEdited();
        });
        calmRow.append(
            calmBox,
            document.createTextNode(
                " " + this._t("editor.calm_release", "Quiet return by night")
            )
        );
        card.body.appendChild(calmRow);
        card.body.appendChild(
            el("div", {
                class: "de-fieldHelp",
                text: this._t(
                    "editor.calm_release_help",
                    "While the household sleeps, a device that becomes free does not move alone: lamps return at once (a lamp that is already off makes no noise), heating valves return in rooms where nobody sleeps, and anything that can be heard — blinds, the cleaner — waits until the automatic control moves its kind anyway or the awake house turns the page. Switch this off to return every device at the moment it becomes free, day and night."
                ),
            })
        );
        // the room-health floor (D-2026-152): below it a cold room
        // outranks the night's quiet and a waiting valve comes back on its
        // own - how cold a house may fall is the building's nature, so the
        // house may name its own floor
        card.body.appendChild(
            numberField(
                this._t("editor.night_floor", "Night floor (°C)"),
                this._t(
                    "editor.night_floor_help",
                    "How warm a room must stay through the night. Below this temperature the house fetches a waiting heating valve back by itself — the risk of mould in a cold room outweighs the soft click of a valve; the automatic control only heats when its own target is above the measured temperature. Old buildings may want a warmer floor than 16 °C."
                ),
                g.night_floor ?? 16,
                (v) => {
                    g.night_floor = v;
                    this._cfgEdited();
                },
                { min: 5, max: 25, step: 0.5 }
            )
        );
        return card;
    }

    /// mode-script rows — one list builder for the house and every room
    /// (D-2026-41, per-room D-2026-111); each row may grow a condition
    /// that refines when the script runs, edited in the same popups
    _modeScriptRows(list, afterDraw) {
    // one script per mode (D-2026-118): entering a mode is the whole
    // trigger and the mode's *when* is the integration's own call, so a
    // row carries no condition — and a mode already bound to another
    // row leaves the choice, so the same mode can never be picked twice.
        const meta = this._state.cfg.meta;
        const box = document.createElement("div");
        box.classList.add("de-scriptList");
        const modeLabel = (m) => this._t(`entity.select.house_mode.state.${m}`, m);
        const freeMode = () => meta.modes.find((m) => !list.some((r) => r.mode === m));
        const draw = () => {
            box.replaceChildren();
            list.forEach((row, i) => {
                const line = el("div", { class: "de-scriptRow" });
                const taken = new Set(list.filter((_, j) => j !== i).map((r) => r.mode));
                const sel = selectBox(
                    meta.modes
                        .filter((m) => !taken.has(m))
                        .map((m) => ({ id: m, label: modeLabel(m) })),
                    row.mode || "Sleep",
                    (v) => {
                        row.mode = v;
                        this._cfgDirty();
                        draw();
                    }
                );
                sel.classList.add("de-scriptMode");
                line.appendChild(sel);
                line.appendChild(
                    this._entityPicker({
                        value: row.entity || "",
                        domains: ["script", "scene"],
                        ph: "script.goodnight",
                        onChange: (v) => {
                            row.entity = v;
                            this._cfgDirty();
                        },
                    })
                );
                line.appendChild(
                    iconButton(
                        "mdi:delete-outline",
                        () => {
                            list.splice(i, 1);
                            this._cfgDirty();
                            draw();
                        },
                        this._t("editor.delete", "Delete")
                    )
                );
                box.appendChild(line);
            });
            if (afterDraw) afterDraw();
        };
        draw();
        return {
            box,
            draw,
            // the add button hands out a free mode and bows out once every
            // mode has its one script (D-2026-118)
            add: () => {
                const mode = freeMode();
                if (mode === undefined) return;
                list.push({ mode, entity: "" });
                this._cfgDirty();
                draw();
            },
            isFull: () => freeMode() === undefined,
        };
    }

    _globalScriptsCard() {
        const z = this._state;
        const g = z.cfg.config.global;
        // mode scripts (D-2026-41/118): one script per mode, fired the
        // moment the house enters it — including the modes Auto walks
        // into on its own; what happens then is the script's decision
        const card = this._card(
            "global.scripts",
            "mdi:script-text-outline",
            this._t("editor.mode_scripts", "Mode scripts"),
            [
                document.createTextNode(
                    this._tf(
                        "editor.count_scripts",
                        { n: (g.mode_scripts || []).length },
                        `${(g.mode_scripts || []).length} scripts`
                    )
                ),
            ]
        );
        const body = card.body;
        body.appendChild(
            el("p", {
                class: "de-sectionHelp",
                text: this._t(
                    "editor.mode_scripts_help",
                    "A script or scene per house mode, started as soon as the house enters that mode — for example a \"Good night\" scene when Sleep begins. Runs whether the change happened automatically or manually; what it does is the script's own decision."
                ),
            })
        );
        g.mode_scripts = g.mode_scripts || [];
        let addBtn = null;
        const scripts = this._modeScriptRows(g.mode_scripts, () => {
            if (addBtn) addBtn.style.display = scripts.isFull() ? "none" : "";
        });
        body.appendChild(scripts.box);
        addBtn = button("mdi:plus " + this._t("editor.mode_scripts_add", "Add script"), {
            class: "de-text",
            onclick: () => scripts.add(),
        });
        body.appendChild(addBtn);
        addBtn.style.display = scripts.isFull() ? "none" : "";
        return card;
    }

    _globalPassagesCard() {
        const z = this._state;
        // passages (D-2026-48): graph edges between rooms. The cleaning
        // scheduler respects them — a robot only starts where a passage is
        // free, and it never drives through an occupied neighbour room.
        z.cfg.config.graph = z.cfg.config.graph || { edges: [] };
        const graph = z.cfg.config.graph;
        graph.edges = graph.edges || [];
        const card = this._card(
            "global.passages",
            "mdi:door",
            this._t("editor.passages", "Room transitions"),
            [
                document.createTextNode(
                    graph.edges.length
                        ? this._tf("editor.count_passages", { n: graph.edges.length }, `${graph.edges.length} transitions`)
                        : this._t("editor.passages_none_short", "all freely reachable")
                ),
            ]
        );
        const body = card.body;
        body.appendChild(
            el("p", {
                class: "de-sectionHelp",
                text: this._t("editor.passages_help", "Doorways and passages between rooms, optionally watched by a sensor: with one, the vacuum robot only starts when its way is measurably clear. A passage without a sensor always counts as passable — and rooms on both sides of it always count as audible neighbours. Rooms not listed here always count as reachable."),
            })
        );
        for (const e of graph.edges) body.appendChild(this._passageRow(e));
        body.appendChild(
            button("mdi:plus " + this._t("editor.passages_add", "Add transition"), {
                class: "de-text",
                onclick: () => {
                    graph.edges.push({ sensor: "", between: [] });
                    this._cfgDirty();
                },
            })
        );
        return card;
    }

    // zones are house-wide since D-2026-74: defined once here, ticking in
    // the rooms they span; a lamp joins a zone through its room settings
    _globalZonesCard() {
        const z = this._state;
        const g = z.cfg.config.global;
        g.zones = g.zones || {};
        const names = Object.keys(g.zones);
        const card = this._card(
            "global.zones",
            "mdi:map-marker-radius-outline",
            this._t("editor.zones_title", "Zones"),
            names.length
                ? [
                    document.createTextNode(
                        this._tf("editor.count_zones", { n: names.length }, `${names.length} zones`)
                    ),
                ]
                : []
        );
        const body = card.body;
        body.appendChild(
            el("p", {
                class: "de-sectionHelp",
                text: this._t(
                    "editor.zones_global_help",
                    "A zone is a spot in one or more rooms where people spend time: the sofa, the desk, the dining table. Create a zone here and choose which rooms it covers. Lamps assigned to a zone only light where someone is present. Assign lamps to a zone in the device settings of a room."
                ),
            })
        );
        for (const name of names) body.appendChild(this._globalZoneRow(name, g.zones[name]));
        body.appendChild(
            button("mdi:plus " + this._t("editor.add_zone", "Add zone"), {
                class: "de-text",
                onclick: () => {
                    let n = Object.keys(g.zones).length + 1;
                    while (g.zones[`zone_${n}`]) n += 1;
                    g.zones[`zone_${n}`] = { presence: [], rooms: [], sleep: false };
                    this._cfgDirty();
                    this._render();
                },
            })
        );
        return card;
    }

    _globalZoneRow(name, zone) {
        const z = this._state;
        const g = z.cfg.config.global;
        zone.presence = zone.presence || [];
        zone.rooms = zone.rooms || [];
        const box = document.createElement("div");
        box.className = "de-subCard";
        const head = document.createElement("div");
        head.className = "de-subHead";
        head.append(
            labelText(this._t("editor.zone_name", "Name")),
            textInput(
                name,
                (v) => {
                    const clean = v.trim().toLowerCase().replace(/[^a-z0-9_]/g, "_");
                    if (!clean || clean === name || g.zones[clean]) return;
                    // lamps name their zone by string — they follow the rename
                    for (const area of Object.values(z.cfg.config.areas))
                        for (const conf of Object.values(area.entities || {}))
                            if (conf.zone === name) conf.zone = clean;
                    const next = {};
                    for (const k of Object.keys(g.zones)) next[k === name ? clean : k] = g.zones[k];
                    g.zones = next;
                    this._cfgDirty();
                },
                this._t("editor.zone_name_ph", "sofa_corner")
            )
        );
        const sleepLabel = document.createElement("label");
        sleepLabel.className = "de-neg";
        const sleepBox = document.createElement("input");
        sleepBox.type = "checkbox";
        sleepBox.checked = !!zone.sleep;
        sleepBox.addEventListener("change", () => {
            zone.sleep = sleepBox.checked;
            this._cfgDirty();
        });
        sleepLabel.append(
            sleepBox,
            document.createTextNode(" " + this._t("editor.zone_sleep", "Sleep zone"))
        );
        head.append(
            iconButton("mdi:delete-outline", () => {
                for (const area of Object.values(z.cfg.config.areas))
                    for (const conf of Object.values(area.entities || {}))
                        if (conf.zone === name) conf.zone = "";
                delete g.zones[name];
                this._cfgDirty();
                this._render();
            }, this._t("editor.delete", "Delete"))
        );
        box.appendChild(head);
        // the name line belongs to the name and its trash (D-2026-74,
        // a mobile wish): the sleep flag lives below the name instead,
        // directly over its help text
        box.appendChild(el("div", { class: "de-row" }, sleepLabel));
        box.appendChild(
            el("div", {
                class: "de-fieldHelp",
                text: this._t(
                    "editor.zone_sleep_help",
                    "Someone sleeps at this spot (sofa bed, for example). While the zone is occupied, the rest of the house stays as quiet and dim as at night."
                ),
            })
        );
        box.appendChild(
            this._fieldRow(
                this._t("editor.zone_presence", "Presence"),
                this._t(
                    "editor.zone_presence_help",
                    "Sensors that report presence at this spot — for example a pressure mat in a chair or a motion sensor aimed at the sofa."
                ),
                this._entityPicker({
                    value: zone.presence,
                    multi: true,
                    domains: ["binary_sensor", "sensor"],
                    ph: this._t("editor.pick_presence_ph", "motion or occupancy sensor…"),
                    onChange: (next) => {
                        zone.presence = next;
                        this._cfgDirty();
                    },
                })
            )
        );
        const roomsBlock = document.createElement("div");
        roomsBlock.className = "de-blockField";
        const roomChips = document.createElement("div");
        roomChips.className = "de-chips";
        for (const [areaId, area] of Object.entries(z.cfg.config.areas)) {
            if ((area.class || "") === "transit") continue; // zones live in rooms
            roomChips.appendChild(
                toggleChip(this._areaName(areaId), zone.rooms.includes(areaId), (on) => {
                    zone.rooms = on
                        ? [...zone.rooms, areaId]
                        : zone.rooms.filter((r) => r !== areaId);
                    this._cfgDirty();
                })
            );
        }
        roomsBlock.append(
            labelText(this._t("editor.zone_rooms", "Rooms")),
            roomChips,
            el("div", {
                class: "de-fieldHelp",
                text: this._t(
                    "editor.zone_rooms_help",
                    "The rooms this zone belongs to. The zone appears in each selected room — for example a counter between kitchen and living room."
                ),
            })
        );
        box.appendChild(roomsBlock);
        return box;
    }
    _passageRow(edge) {
        const z = this._state;
        const graph = z.cfg.config.graph;
        const areaIds = Object.keys(z.cfg.config.areas);
        const row = document.createElement("div");
        // a passage is one household item like a zone — the same card
        // gathers picker, trash and room chips together (D-2026-171)
        row.className = "de-subCard";
        const picker = this._entityPicker({
            value: edge.sensor || "",
            domains: ["binary_sensor", "sensor", "input_boolean"],
            ph: "binary_sensor.door_hallway_kitchen",
            onChange: (v) => {
                edge.sensor = v || "";
                this._cfgEdited();
            },
        });
        picker.style.flex = "1 1 240px";
        const del = iconButton(
            "mdi:delete-outline",
            () => {
                graph.edges.splice(graph.edges.indexOf(edge), 1);
                this._cfgDirty();
            },
            this._t("editor.passages_remove", "Remove transition")
        );
        del.style.flex = "none";
        const top = document.createElement("div");
        top.className = "de-row";
        top.append(picker, del);
        const chips = document.createElement("div");
        chips.className = "de-chips";
        for (const a of areaIds) {
            chips.appendChild(
                toggleChip(this._areaName(a), (edge.between || []).includes(a), (on) => {
                    edge.between = edge.between || [];
                    const i = edge.between.indexOf(a);
                    if (on && i < 0) edge.between.push(a);
                    else if (!on && i >= 0) edge.between.splice(i, 1);
                    this._cfgDirty();
                })
            );
        }
        row.append(top, chips);
        if ((edge.between || []).length < 2) {
            row.appendChild(
                el("div", {
                    class: "de-fieldHelp",
                    text: this._t(
                        "editor.passages_incomplete",
                        "Select at least two rooms."
                    ),
                })
            );
        }
        return row;
    }
};
