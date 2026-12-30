// Dynamic Environment editor — the device sheet, per-domain sections, live readings and facts (D-2026-26).
//
// A feature mixin of the one custom element: panel.js folds all mixins back
// into DynamicEnvironmentEditor, so every `this` below is the live editor.
// Split mechanically from panel.js — no method body was rewritten.

import { el, icon, grabIcon } from "./compass.js";
import { DEVICE_CLASS_BADGE } from "./icons.js";
import { DOMAIN_ICONS, DEVICE_DOMAINS, DEVICE_DOMAIN_SET } from "./consts.js";
import { dedupe, labelOf, tempToDisplay, tempToStored } from "./util.js";
import { iconButton, labelText, button, selectBox } from "./controls.js";

export const DevicesMixin = (Base) => class extends Base {

    // the room's fact providers (D-2026-78): every entity no controller
    // section owns — presence, lux, temperature, people — plus the shelf
    // for entries whose device moved out of the area
    _factsSection(areaId, area) {
        const z = this._state;
        const all = (z.cfg.area_entities || {})[areaId] || [];
        // what a controller steers is no fact — promoted devices (a plug
        // lamp, D-2026-104) live in their section alone; a retired entity
        // (role none, D-2026-105) and a switch labelled as the socket it
        // is (D-2026-109) are facts even where their type says otherwise
        const plainFact = (e) =>
            ["none", "outlet"].includes(((area.entities || {})[e.id] || {}).role);
        const listed = all.filter(
            (e) =>
                plainFact(e) ||
        (!DEVICE_DOMAIN_SET.has(e.domain) &&
          !this._promotedTo("lighting", area, e, z.cfg.meta))
        );
        const gone = this._goneDevices(areaId, area, all);
        if (!listed.length && !gone.length) return document.createDocumentFragment();
        const summary = [];
        if (listed.length)
            summary.push(
                this._tf("editor.count_entities", { n: listed.length }, `${listed.length} sensors`)
            );
        return this._expandable(`facts:${areaId}`, {
            icon: "mdi:gauge",
            title: this._t("editor.facts", "Sensors & facts"),
            summary,
            build: (body) => {
                body.appendChild(
                    el("p", {
                        class: "de-sectionHelp",
                        text: this._t(
                            "editor.facts_help",
                            "Sensors provide information to the integration — they are evaluated, not controlled: motion, brightness, temperature, window state. This shows which sensor is used for what; open a sensor to assign another role if it is being interpreted incorrectly."
                        ),
                    })
                );
                for (const ent of listed) body.appendChild(this._deviceRow(areaId, area, ent, "fact"));
                if (gone.length) {
                    const det = document.createElement("details");
                    det.className = "de-overrideGroup";
                    det.appendChild(
                        el("summary", {
                            text: this._tf(
                                "editor.gone_devices",
                                { n: gone.length },
                                `${gone.length} devices that moved away`
                            ),
                        })
                    );
                    det.appendChild(
                        el("p", {
                            class: "de-sectionHelp",
                            text: this._t(
                                "editor.gone_devices_help",
                                "These devices no longer belong to this room in Home Assistant. Remove them here, or assign them back to their original area in Home Assistant."
                            ),
                        })
                    );
                    for (const eid of gone) {
                        const row = el("div", { class: "de-row" });
                        row.append(
                            el("span", { class: "de-ent-label", text: labelOf(this._hass, eid) || eid }),
                            iconButton("mdi:delete-outline", () => {
                                area.opt_out = (area.opt_out || []).filter((o) => o !== eid);
                                delete (area.entities || {})[eid];
                                this._cfgDirty();
                                this._render();
                            }, this._t("editor.delete", "Delete"))
                        );
                        det.appendChild(row);
                    }
                    body.appendChild(det);
                }
            },
        });
    }

    // configured-but-gone leftovers: referenced by opt_out or entity
    // settings, owned by no opening and not living in the area any more
    _goneDevices(areaId, area, all) {
        const inUse = new Set((all || []).map((e) => e.id));
        const referenced = new Set([...(area.opt_out || [])]);
        for (const eid of Object.keys(area.entities || {})) referenced.add(eid);
        const kept = new Set();
        for (const list of Object.values(area.roles || {})) for (const e of list) kept.add(e);
        for (const w of area.windows || []) {
            if (w.cover) kept.add(w.cover);
            if (w.contact) kept.add(w.contact);
        }
        return [...referenced].filter((e) => !inUse.has(e) && !kept.has(e));
    }

    // short plain-language "what is this thing" for the row — mirrors what
    // auto-discovery will do, so the row tells the truth before saving.
    // Consistent with Home Assistant's own naming (D-2026-108): a switch
    // is only a plug where HA reports the outlet class, every sensor
    // class gets its household word, and no internal key ever leaks.
    _entityBadge(area, ent) {
        const t = (key, fb) => this._t(`editor.badges.${key}`, fb);
        const conf = (area.entities || {})[ent.id];
        if (conf && conf.role === "none")
            return this._t("editor.role_none", "no role — fact only");
        if (conf && conf.role === "outlet") return t("outlet", "plug");
        if (conf && conf.role) return this._t(`editor.role_names.${conf.role}`, conf.role);
        const dc = ent.device_class;
        switch (ent.domain) {
            case "light":
                return conf && conf.zone ? t("lamp_zone", "zone lamp") : t("lamp", "lamp");
            case "switch":
                // HA itself tells the two apart — only an outlet is a plug
                if (dc === "outlet") return t("outlet", "plug");
                if (conf && conf.zone) return t("lamp_zone", "zone lamp");
                return t("switch", "switch");
            case "fan":
                return t("fan", "fan");
            case "cover":
                return conf && conf.kind === "door"
                    ? t("cover_door", "door")
                    : t("cover_window", "window");
            case "climate":
                return t("thermostat", "thermostat");
            case "media_player":
                return t("speaker", "speaker");
            case "vacuum":
                return t("robot", "vacuum robot");
            default: {
                const word = DEVICE_CLASS_BADGE[dc];
                if (word) return t(word[0], word[1]);
                return ent.domain === "binary_sensor"
                    ? t("detector", "detector")
                    : t("sensor", "sensor");
            }
        }
    }

    // the settings sheet for one device (D-2026-79): a right drawer on
    // desktop, a bottom sheet on phones — everything the device decides
    _deviceSheet(areaId, area, ent) {
        const z = this._state;
        const meta = z.cfg.meta;
        const conf = this._entityConf(area, ent.id);
        let win = null; // the cover's opening editor, if this device is one
        const body = document.createElement("div");
        body.appendChild(
            el("p", {
                class: "de-sectionHelp",
                text: `${ent.id} · ${this._areaName(areaId)}`,
            })
        );
        // D-2026-105: the one type question, asked the same way on EVERY
        // sheet — what this device is for the house. auto reads it from
        // the device's type, a conversion hands it to a controller and
        // "no role" keeps it a plain fact, HA's mislabelled entities
        // included: a "lamp" that is really only a socket retires here.
        // A device that became a lamp stores its kind AS its role, so the
        // kind picker below writes the role (D-2026-104).
        const typeToRole = (tp) =>
            (meta.roles || {})[`${tp}_light`] ? `${tp}_light` : "main_light";
        const roleToType = (role) => (role || "").replace(/_light$/, "") || "main";
        const asLamp = (conf.role || "").endsWith("_light") || !!(conf.zone || "");
        const deviceLike = ["light", "switch", "fan"].includes(ent.domain);
        const sensorLike = ["binary_sensor", "sensor"].includes(ent.domain);
        const roleOpts = [
            { id: "", label: this._t("editor.role_auto", "auto (by device type)") },
        ];
        if (deviceLike)
            roleOpts.push({ id: "leuchte", label: this._t("editor.role_as_lamp", "lamp") });
        if (ent.domain === "switch")
        // a switch may state the truth Home Assistant could not read
        // from its missing outlet class — a plug is informed about,
        // never driven, so this labels rather than converts (D-2026-109)
            roleOpts.push({ id: "outlet", label: this._t("editor.role_outlet", "plug") });
        if (ent.domain === "switch")
        // and a switch may admit it only senses: relay modules and
        // Zigbee relays in sensor mode arrive as switches though they
        // report doors, openings and people — the reading roles ask
        // nothing an on/off state cannot tell (D-2026-110)
            roleOpts.push(
                ...["presence", "window_contact", "door_contact"]
                    .filter((role) => ((meta.roles || {})[role] || {}).domains?.length)
                    .map((role) => ({
                        id: role,
                        label: this._t(`editor.role_names.${role}`, role),
                    }))
            );
        if (sensorLike)
            roleOpts.push(
                ...Object.entries(meta.roles || {})
                // a role no controller consumes (the dead legacy ones) is no
                // conversion — offering it would be offering nothing (D-2026-46)
                    .filter(
                        ([, spec]) =>
                            (spec.domains || []).length &&
              (spec.prefixes || []).includes(ent.domain)
                    )
                    .map(([role]) => ({
                        id: role,
                        label: this._t(`editor.role_names.${role}`, role),
                    }))
            );
        roleOpts.push({
            id: "none",
            label: this._t("editor.role_none", "no role — fact only"),
        });
        body.appendChild(
            this._fieldRow(
                this._t("editor.entity_role", "Role"),
                sensorLike
                    ? this._t(
                        "editor.entity_role_help",
                        "The role this device takes on for the room. Roles are detected automatically from the device type (motion sensor → occupancy, brightness sensor → illuminance). Change this only if the automatic detection is wrong — for example a hallway motion sensor that should control the light instead of presence."
                    )
                    : this._t(
                        "editor.entity_role_type_help",
                        'What this device is for the house — auto reads it from its type. Choose "lamp" when a lamp hangs in this plug; "no role" keeps even a mislabelled lamp a plain fact.'
                    ),
                selectBox(roleOpts, asLamp ? "leuchte" : conf.role || "", (v) => {
                    // promoting keeps an already-chosen kind; anything demoting
                    // gives the zone back with it — the zone rode on the lamp
                    conf.role = v === "leuchte" ? (asLamp ? conf.role : "main_light") : v;
                    // only a lamp rides a zone — auto, the plug label and the
                    // reading roles give it back (D-2026-110)
                    if (!(conf.role || "").endsWith("_light")) conf.zone = "";
                    this._cfgDirty();
                })
            )
        );
        if (conf.role !== "none" && (ent.domain === "light" || asLamp)) {
            // a lamp is a lamp — kind and zone for every one of them
            body.appendChild(
                this._fieldRow(
                    this._t("editor.zone_light_type", "Light type"),
                    this._t("editor.light_type_help", "The lamp type determines when and how brightly the integration switches it: Main light = normal room light · Ambient light = soft indirect light · Task light = work light · Night light = small night light."),
                    selectBox(
                        (meta.light_types || ["main", "ambient", "task", "night"]).map(
                            (tp) => ({
                                id: tp,
                                label: this._t(`editor.light_types.${tp}`, tp),
                            })
                        ),
                        ent.domain === "light" ? conf.light_type || "main" : roleToType(conf.role),
                        (v) => {
                            if (ent.domain === "light") conf.light_type = v;
                            else conf.role = typeToRole(v);
                            this._cfgDirty();
                        }
                    )
                )
            );
            const zoneNames = Object.keys(z.cfg.config.global.zones || {}).filter(
                (n) => ((z.cfg.config.global.zones[n] || {}).rooms || []).includes(areaId)
            );
            body.appendChild(
                this._fieldRow(
                    this._t("editor.entity_zone", "Zone"),
                    this._t(
                        "editor.entity_zone_help",
                        "Select a zone if this lamp belongs to a specific spot in the room (sofa, desk). Zone lamps only light when someone is at that spot. Leave empty for normal room lighting."
                    ),
                    selectBox(
                        [
                            {
                                id: "",
                                label: this._t("editor.entity_zone_none", "no zone — room light"),
                            },
                            ...zoneNames.map((n) => ({ id: n, label: n })),
                        ],
                        conf.zone || "",
                        (v) => {
                            conf.zone = v;
                            this._cfgDirty();
                        }
                    )
                )
            );
        }
        if (ent.domain === "cover" && conf.role !== "none") {
            // a cover's whole opening editor lives in the sheet (D-2026-79);
            // a fact-only cover opens nothing (D-2026-105)
            win = (area.windows || []).find((x) => x.cover === ent.id) || null;
            if (win) body.append(...this._coverControls(areaId, area, win));
        } else if (ent.domain === "media_player") {
            body.appendChild(
                el("p", {
                    class: "de-sectionHelp",
                    text: this._t(
                        "editor.entity_speaker_hint",
                        "This speaker turns down for announcements in this room and can read messages aloud."
                    ),
                })
            );
            // white noise plays for sleep, not against it (D-2026-131):
            // a declared sleep aid never vetoes the auto night
            const aidLabel = el("label", { class: "de-neg" });
            const aidBox = document.createElement("input");
            aidBox.type = "checkbox";
            aidBox.checked = !!conf.sleep_aid;
            aidBox.addEventListener("change", () => {
                if (aidBox.checked) conf.sleep_aid = true;
                else delete conf.sleep_aid;
                this._cfgDirty();
            });
            aidLabel.append(
                aidBox,
                document.createTextNode(
                    " " +
            this._t(
                "editor.sleep_aid",
                "Sleep aid — playback is not activity"
            )
                )
            );
            body.appendChild(aidLabel);
            body.appendChild(
                el("div", {
                    class: "de-fieldHelp",
                    text: this._t(
                        "editor.sleep_aid_help",
                        "Marks this device as a sleep aid, for example a white-noise machine. While it plays, it does not prevent this room from falling asleep automatically. Announcements still follow the room's mode."
                    ),
                })
            );
        } else if (ent.domain === "vacuum") {
            body.appendChild(
                el("p", {
                    class: "de-sectionHelp",
                    text: this._t(
                        "editor.entity_vacuum_hint",
                        "Vacuum robots are configured per floor — use the floor card above, not this dialog."
                    ),
                })
            );
        } else if (ent.domain === "climate") {
            body.appendChild(
                el("p", {
                    class: "de-sectionHelp",
                    text: this._t(
                        "editor.entity_climate_hint",
                        "The thermostats of this room follow the room's heating settings. The temperatures themselves are set under Heating of the room."
                    ),
                })
            );
        }
        // the noise class (D-2026-152): how loud this device's return from
        // a hand is where people sleep - by default its kind decides
        if (
            ["light", "cover", "climate", "fan", "vacuum", "media_player"].includes(
                ent.domain
            ) &&
      conf.role !== "none"
        ) {
            body.appendChild(
                this._fieldRow(
                    this._t("editor.entity_noise", "Noise class"),
                    this._t(
                        "editor.entity_noise_help",
                        "How loudly this device moves when it returns from manual operation while the household sleeps. By default its kind decides: lamps are silent and always return, heating valves are quiet and return wherever nobody sleeps, blinds and cleaners are loud and wait until the automatic control moves their kind anyway. Override this for a single device — a blind with a silent motor may be quieter than its kind, a clicking valve louder."
                    ),
                    selectBox(
                        [
                            {
                                id: "",
                                label: this._t(
                                    "editor.entity_noise_auto",
                                    "auto (lamp: silent · valve: quiet · blind: loud)"
                                ),
                            },
                            ...["silent", "quiet", "loud"].map((lv) => ({
                                id: lv,
                                label: this._t(`editor.entity_noise_levels.${lv}`, lv),
                            })),
                        ],
                        conf.noise || "",
                        (v) => {
                            if (v === "") delete conf.noise;
                            else conf.noise = v;
                            this._cfgDirty();
                        }
                    )
                )
            );
        }
        // closing the sheet keeps everything (it edits live); the head's
        // discard button rewinds the entity settings and the cover's
        // opening to their state at open
        const clone = (o) => JSON.parse(JSON.stringify(o));
        const snapConf = clone(conf);
        const snapWin = win ? clone(win) : null;
        const rewind = (target, snapshot) => {
            for (const k of Object.keys(target)) delete target[k];
            Object.assign(target, snapshot);
        };
        this._sheet(
            this._t("editor.entity_settings_title", "Device settings"),
            ent.name,
            body,
            () => this._render(),
            {
                onDiscard: () => {
                    rewind(conf, snapConf);
                    if (win && snapWin) rewind(win, snapWin);
                    this._cfgDirty();
                },
                discardTitle: this._t(
                    "editor.sheet_discard",
                    "Discard the changes made here"
                ),
            }
        );
    }

    // mutable per-entity settings with the parse defaults baked in
    _entityConf(area, entityId) {
        area.entities = area.entities || {};
        if (!area.entities[entityId])
            area.entities[entityId] = { role: "", light_type: "main", zone: "", kind: "window" };
        const conf = area.entities[entityId];
        conf.role = conf.role || "";
        conf.light_type = conf.light_type || "main";
        conf.zone = conf.zone || "";
        conf.kind = conf.kind || "window";
        return conf;
    }

    _domainSections(areaId, area, cls) {
        const z = this._state;
        const meta = z.cfg.meta;
        const box = document.createDocumentFragment();
        area.bounds = area.bounds || {};
        const covers = cls === "transit" ? [] : this._areaCovers(areaId, area);
        const listed = (z.cfg.area_entities || {})[areaId] || [];
        for (const d of meta.domains) {
            const specs = Object.entries(meta.bounds).filter(
                ([, s]) => s.domain === d && s.ui !== false
            );
            const devices = listed.filter(
                (e) =>
                    ((area.entities || {})[e.id] || {}).role !== "none" && // retired (D-2026-105)
          (DEVICE_DOMAINS[d]?.includes(e.domain) ||
            this._promotedTo(d, area, e, meta))
            );
            const out = devices.filter((e) => (area.opt_out || []).includes(e.id)).length;
            const on = area.domains[d] !== false;
            const groupRoles = this._domainRoles(d, area, meta);
            const roleOverridden = groupRoles.filter(
                ([role]) => (area.roles?.[role] || []).length
            ).length;
            const summary = [];
            for (const badge of this._domainBadges(d, areaId, area, covers, specs))
                summary.push(badge);
            if (devices.length)
                summary.push(
                    out
                        ? this._tf(
                            "editor.count_devices_off",
                            { on: devices.length - out, n: devices.length },
                            `${devices.length - out}/${devices.length} on`
                        )
                        : this._tf(
                            "editor.count_devices",
                            { n: devices.length },
                            `${devices.length} devices`
                        )
                );
            if (roleOverridden === 1)
                summary.push(this._t("editor.count_roles_one", "1 overridden"));
            else if (roleOverridden)
                summary.push(
                    this._tf(
                        "editor.count_roles",
                        { n: roleOverridden },
                        `${roleOverridden} overridden`
                    )
                );
            box.appendChild(
                this._expandable(`domain:${areaId}:${d}`, {
                    icon: DOMAIN_ICONS[d] || "mdi:cog-outline",
                    sticky: 3,
                    title: this._t(`editor.domain_names.${d}`, d),
                    summary,
                    off: !on,
                    power: {
                        on,
                        title: on
                            ? this._t(
                                "editor.domain_power_on",
                                "On — click to turn off"
                            )
                            : this._t(
                                "editor.domain_power_off",
                                "Off — click to turn on"
                            ),
                        onclick: () => {
                            area.domains[d] = !on;
                            this._cfgDirty();
                            this._render();
                        },
                    },
                    build: (body) => {
                        // one plain sentence per controller: what it drives here
                        const dHelp = this._t(`editor.domain_helps.${d}`, "");
                        if (dHelp)
                            body.appendChild(
                                el("p", { class: "de-sectionHelp", text: dHelp })
                            );
                        // the devices this controller drives (D-2026-78) — shading
                        // frames them with help above and openings below
                        if (d === "shading") body.appendChild(this._shadingBody(areaId, area, "head"));
                        for (const ent of devices)
                            body.appendChild(
                                this._deviceRow(areaId, area, ent, d === "shading" ? "cover" : "device")
                            );
                        if (d === "shading") body.appendChild(this._shadingBody(areaId, area, "tail"));
                        if (d === "heating" && !area.domains?.shading) {
                            // no blind controller here — the heating still needs to
                            // know its windows and doors (D-2026-45)
                            area.windows = area.windows || [];
                            body.appendChild(
                                this._openingsBody(areaId, area, {
                                    heading: this._t("editor.openings_heading", "Windows & doors"),
                                    help: this._t(
                                        "editor.openings_help",
                                        "Every window and door of this room: while one reports open, sun shading pauses and the heating steps back."
                                    ),
                                })
                            );
                        }
                        // D-2026-40: roles live with their domain; D-2026-46: only
                        // first-class ones — pickers that duplicate the zones or the
                        // openings hide unless something overrides
                        const groupAll = this._domainRoles(d, area, meta);
                        const roleEntries = groupAll.filter(([, spec]) => spec.ui);
                        if (roleEntries.length) {
                            const rolesBox = this._section(
                                "mdi:tag-multiple-outline",
                                this._t("editor.roles_section", "Devices & roles"),
                                this._t(
                                    "editor.roles_section_help",
                                    "Which devices the controllers use for this room and which roles they take on."
                                )
                            );
                            for (const [role, spec] of roleEntries)
                                rolesBox.appendChild(this._roleRow(areaId, area, role, spec));
                            body.appendChild(rolesBox);
                        }
                        const overrideEntries = groupAll.filter(
                            ([role, spec]) => !spec.ui && (area.roles?.[role] || []).length
                        );
                        if (overrideEntries.length) {
                            const det = document.createElement("details");
                            det.className = "de-overrideGroup";
                            const ovrSum = el("summary", {
                                text: this._tf(
                                    "editor.overrides_section",
                                    { n: overrideEntries.length },
                                    `${overrideEntries.length} overrides`
                                ),
                            });
                            ovrSum.prepend(icon("mdi:chevron-down", "de-caret"));
                            det.appendChild(ovrSum);
                            det.appendChild(
                                el("p", {
                                    class: "de-sectionHelp",
                                    text: this._t(
                                        "editor.overrides_help",
                                        "These assignments are made elsewhere — for example on the person or the window — so the selection field is hidden here. An existing assignment remains active; deleting it here releases the assignment again."
                                    ),
                                })
                            );
                            for (const [role, spec] of overrideEntries)
                                det.appendChild(this._roleRow(areaId, area, role, spec));
                            body.appendChild(det);
                        }
                        if (specs.length) {
                            // controllers with many bounds cluster them into titled
                            // groups (D-2026-139); the rest keep one comfort section
                            const groups = new Map();
                            for (const [name, spec] of specs) {
                                const g = spec.group || "";
                                if (!groups.has(g)) groups.set(g, []);
                                groups.get(g).push([name, spec]);
                            }
                            const GROUP_ICONS = {
                                daylight: "mdi:weather-sunny",
                                brightness: "mdi:lightbulb-on-outline",
                                night: "mdi:weather-night",
                                temps: "mdi:thermometer",
                                eco: "mdi:leaf",
                                reheat: "mdi:thermometer-plus",
                            };
                            if (groups.size === 1 && groups.has("")) {
                                const boundsBox = this._section(
                                    "mdi:tune",
                                    this._t("editor.bounds_section", "Comfort ranges"),
                                    this._t(
                                        "editor.bounds_section_help",
                                        "The comfort ranges for lighting, shading, heating and cleaning of this room — each value overrides the global setting."
                                    )
                                );
                                for (const [name, spec] of specs)
                                    boundsBox.appendChild(this._boundRow(areaId, area, name, spec));
                                body.appendChild(boundsBox);
                            } else {
                                for (const [g, rows] of groups) {
                                    const boundsBox = this._section(
                                        GROUP_ICONS[g] || "mdi:tune",
                                        this._t(`editor.bound_groups.${g}`, ""),
                                        this._t(`editor.bound_group_helps.${g}`, "")
                                    );
                                    for (const [name, spec] of rows)
                                        boundsBox.appendChild(this._boundRow(areaId, area, name, spec));
                                    body.appendChild(boundsBox);
                                }
                            }
                        }
                        // cleaning asks the household before every attempt (D-2026-94)
                        if (d === "tasks") {
                            body.appendChild(this._announceBody(area));
                            // and names what makes its rooms dirty (D-2026-174)
                            body.appendChild(this._dirtBody(area));
                        }
                    },
                })
            );
        }
        return box;
    }

    // counts shown on a group heading: what is configured, and how much of it
    // deviates from the defaults
    _domainBadges(domain, areaId, area, covers, specs) {
        const out = [];
        if (domain === "lighting") {
            // zones are house-wide (D-2026-74) — count the ones reaching here
            const zones = this._state.cfg.config.global.zones || {};
            const n = Object.values(zones).filter((zt) =>
                (zt.rooms || []).includes(areaId)
            ).length;
            if (n === 1) out.push(this._t("editor.count_zone_one", "1 zone"));
            else if (n) out.push(this._tf("editor.count_zones", { n }, `${n} zones`));
        }
        if (domain === "shading") {
            const on = area.windows?.filter((w) => w.cover).length || 0;
            if (on === 1) out.push(this._t("editor.count_window_one", "1 window"));
            else if (on) out.push(this._tf("editor.count_windows", { n: on }, `${on} windows`));
            else if (covers.length)
                out.push(this._t("editor.shading_none_short", "no shading switched on"));
        }
        const custom = specs.filter(([name]) => area.bounds?.[name] != null).length;
        if (custom)
            out.push(this._tf("editor.bounds_custom", { n: custom }, `${custom} adjusted`));
        return out;
    }

    _dashOpen(cover) {
    // dashboard parity (D-2026-100): show the number the way this
    // device's card counts it — a cover that counts from the open end
    // already displays the stored number untouched, unknown devices
    // follow the documented HA convention (mirror)
        const dirs = this._state.cfg?.meta?.cover_from_open || {};
        return cover ? dirs[cover] !== true : true;
    }

    _roomDashOpen(area) {
        const covers = [
            ...((area.roles && area.roles.blinds) || []),
            ...((area.windows || []).map((w) => w.cover).filter(Boolean)),
        ];
        if (!covers.length) return true;
        return covers.some((c) => this._dashOpen(c));
    }

    _pctHint(mirror) {
    // one short line saying which counting the field speaks
        return mirror
            ? this._t(
                "editor.pct_open_hint",
                "Displayed like the dashboard card (100 % = fully open)."
            )
            : this._t(
                "editor.pct_mirror_hint",
                "This device counts from the open side — the value is shown as on the dashboard."
            );
    }

    _boundRow(areaId, area, name, spec) {
        const row = document.createElement("div");
        row.className = "de-fieldRow";
        // shading percents speak the room's counting (D-2026-100);
        // temperatures speak the instance's unit system (D-2026-101) —
        // the frame (default, min, max, step, unit) arrives converted,
        // only the figures themselves travel through these two
        const mirror = spec.dash && this._roomDashOpen(area);
        const kind = spec.temp || null;
        // a fraction bound speaks percent (D-2026-168): the frame arrives
        // converted, only the figures travel through shown/stored
        const pct = !!spec.pct;
        const shown = (v) => {
            if (mirror) return 100 - v;
            if (pct) return Math.round(v * 10000) / 100;
            return kind ? tempToDisplay(v, kind, spec.unit) : v;
        };
        const stored = (v) => {
            if (mirror) return 100 - v;
            if (pct) return Math.round(v * 100) / 10000;
            return kind ? tempToStored(v, kind, spec.unit) : v;
        };
        const input = document.createElement("input");
        input.type = "number";
        input.min = spec.min;
        input.max = spec.max;
        input.step = spec.step;
        const set = area.bounds?.[name];
        input.value = set == null ? "" : shown(set);
        const defShown = mirror ? 100 - spec.default : spec.default;
        input.placeholder = `${defShown}`;
        input.title = this._tf(
            "editor.default_hint",
            { value: `${defShown}${spec.unit ? " " + spec.unit : ""}` },
            `default: ${spec.default}`
        );
        input.addEventListener("change", () => {
            if (input.value === "") delete area.bounds[name];
            else area.bounds[name] = stored(Number(input.value));
            this._cfgEdited();
        });
        const label = labelText(this._t(`editor.bounds.${name}.label`, name));
        label.title = name;
        const baseHelp = this._t(`editor.bounds.${name}.help`);
        const helpText = spec.dash ? `${baseHelp} — ${this._pctHint(mirror)}` : baseHelp;
        const help = el("div", { class: "de-fieldHelp", text: helpText });
        const cell = el("div", { class: "de-inputCell" }, input);
        if (spec.unit) cell.appendChild(el("span", { class: "de-unit", text: spec.unit }));
        // the eyedropper (D-2026-164): fields whose number the house measures
        // right now may adopt it — brightness, blind position, temperature
        const live = this._liveForBound(areaId, name, area);
        if (live)
            cell.appendChild(
                this._grabButton(input, () => {
                    const stored = live();
                    return stored == null ? null : shown(stored);
                })
            );
        row.append(label, cell, help);
        return row;
    }

    _grabButton(input, getDisplay) {
    // the eyedropper (D-2026-164): adopt what the house measures just now.
    // The value arrives in the field's own counting and goes through the
    // field's own change handler — units, mirroring and dirty-marking
    // stay exactly where a typed number meets them, nothing is doubled.
    // D-2026-167: the button always shows so the feature is discoverable;
    // with nothing to take right now it only looks dormant (disabled),
    // and the click guard keeps it honest should a value vanish anyway.
        const b = button("", {
            class: "de-iconButton de-grab",
            onclick: () => {
                const v = getDisplay();
                if (v == null || !Number.isFinite(v)) return;
                input.value = String(Math.round(v * 100) / 100);
                input.dispatchEvent(new Event("change"));
            },
        });
        b.replaceChildren(grabIcon());
        const v = getDisplay();
        const live = v != null && Number.isFinite(v);
        b.disabled = !live;
        b.title = live
            ? this._t("editor.grab_value", "Take the value measured just now")
            : this._t(
                "editor.grab_value_none",
                "Nothing is measured here just now"
            );
        return b;
    }

    _grabbed(input, getDisplay) {
    // a bare number control plus its eyedropper, lined up like the cells
    // the field rows otherwise build
        const cell = el("div", { class: "de-inputCell" });
        cell.append(input, this._grabButton(input, getDisplay));
        return cell;
    }

    _liveNumber(entityId) {
        const st = this._hass?.states?.[entityId];
        if (!st) return null;
        const v = Number(st.state);
        return Number.isFinite(v) ? v : null;
    }

    _liveMedian(values) {
        const vals = values.filter((v) => v != null && Number.isFinite(v)).sort((a, b) => a - b);
        if (!vals.length) return null;
        const mid = Math.floor(vals.length / 2);
        return vals.length % 2 ? vals[mid] : (vals[mid - 1] + vals[mid]) / 2;
    }

    _areaEntities(areaId, domain, deviceClass) {
    // the catalogue's own words about the room (D-2026-135): only what
    // it names a real brightness/temperature sensor of this room counts
        return (this._state.cfg?.area_entities?.[areaId] || []).filter(
            (e) =>
                e.domain === domain && (!deviceClass || e.device_class === deviceClass)
        );
    }

    _liveClosing(cover, mode) {
    // the cover's reported position in the config's closing degrees
    // (D-2026-66 counting; "auto" reads as the standard counts)
        const raw = this._hass?.states?.[cover]?.attributes?.current_position;
        if (typeof raw !== "number") return null;
        return mode === "open_zero" ? raw : 100 - raw;
    }

    _liveBrightnessPct(areaId) {
    // median brightness of the room's lamps, HA's 0..255 spoken as percent
        return this._liveMedian(
            this._areaEntities(areaId, "light", null).map((e) => {
                const b = this._hass?.states?.[e.id]?.attributes?.brightness;
                return typeof b === "number" ? (b / 255) * 100 : null;
            })
        );
    }

    _liveAmbientDropPct(areaId, area) {
    // the ambient-light distance this very room lives right now: the
    // median main lamp over the median indirect one — both counted in
    // percent, both types from the room's own lamp assignments. A room
    // whose two lamp groups do not both shine has no distance to show
        const main = [];
        const ambient = [];
        for (const e of this._areaEntities(areaId, "light", null)) {
            const b = this._hass?.states?.[e.id]?.attributes?.brightness;
            if (typeof b !== "number") continue;
            const type = area?.entities?.[e.id]?.light_type || "main";
            if (type === "ambient") ambient.push((b / 255) * 100);
            else if (type === "main") main.push((b / 255) * 100);
        }
        if (!main.length || !ambient.length) return null;
        return Math.max(0, this._liveMedian(main) - this._liveMedian(ambient));
    }

    _liveVolumePct(areaId) {
    // median volume of the room's speakers, HA's 0..1 spoken as percent
        return this._liveMedian(
            this._areaEntities(areaId, "media_player", null).map((e) => {
                const v = this._hass?.states?.[e.id]?.attributes?.volume_level;
                return typeof v === "number" ? v * 100 : null;
            })
        );
    }

    _roomCover(area) {
    // the room's first blind, with the counting direction its opening
    // was configured to — its reported position is the proven value for
    // the room's position bounds (D-2026-66, D-2026-164)
        const first =
            (area.roles?.blinds || [])[0] ||
      (area.windows || []).map((w) => w.cover).find((c) => c) ||
      null;
        if (!first) return null;
        const win = (area.windows || []).find((x) => x.cover === first);
        return { cover: first, mode: win?.cover_position_mode || "auto" };
    }

    _liveForBound(areaId, name, area) {
    // where the eyedropper appears (D-2026-164): the measured comfort
    // values — brightness bounds read the room's lux sensors and lamps,
    // position bounds a blind's reported place, the comfort temperature
    // its thermometers. Every getter speaks the config's stored units.
        const build = () => {
            if (
                ["lux_min", "lux_max", "shade_lux_min", "shade_lux_max"].includes(name)
            ) {
                const ids = this._areaEntities(areaId, "sensor", "illuminance");
                return () => {
                    const m = ids.length
                        ? this._liveMedian(ids.map((e) => this._liveNumber(e.id)))
                        : null;
                    // where the room's own brightness sensors stay silent, the
                    // engine's reading of the room answers (its diagnostic sensor)
                    return m != null
                        ? m
                        : this._liveNumber(`sensor.dynamic_environment_${areaId}_lux`);
                };
            }
            if (
                ["shade_position", "night_blind_position", "vent_position"].includes(
                    name
                )
            ) {
                return () => {
                    const src = this._roomCover(area);
                    return src ? this._liveClosing(src.cover, src.mode) : null;
                };
            }
            if (
                [
                    "night_dim_cap",
                    "dim_min_pct",
                    "dim_max_pct",
                    "ducking_level",
                    "consideration_dim_pct",
                ].includes(name)
            ) {
                // the lamps as they shine now: their reported brightness is the
                // proven value for a cap, a floor, a duck and a sleeping room
                // alike — and HA reports it only while a lamp actually shines
                return () => this._liveBrightnessPct(areaId);
            }
            if (name === "ambient_drop_pct") {
                // the distance the room actually lives right now: main lamps
                // minus indirect lamps, as the room's own lamp types tell them
                return () => this._liveAmbientDropPct(areaId, area);
            }
            if (name === "transit_dim_frac") {
                // the walk-through workflow (D-2026-168): tune the lamps while
                // passing until it feels right, then adopt what they shine at —
                // the getter speaks the stored dialect, a factor, not percent
                return () => {
                    const p = this._liveBrightnessPct(areaId);
                    return p == null ? null : p / 100;
                };
            }
            if (name === "notify_volume_max_pct") {
                // the speaker as it plays now: its reported volume is the
                // proven ceiling for an announcement
                return () => this._liveVolumePct(areaId);
            }
            if (name === "comfort_temp") {
                const sensors = this._areaEntities(areaId, "sensor", "temperature");
                const climates = this._areaEntities(areaId, "climate", null);
                return () => {
                    const m = this._liveMedian([
                        ...sensors.map((e) => this._liveNumber(e.id)),
                        ...climates.map(
                            (e) =>
                                this._hass?.states?.[e.id]?.attributes?.current_temperature ??
                null
                        ),
                    ]);
                    // where the room's thermometers stay silent, the engine's own
                    // reading of the room answers (its diagnostic sensor)
                    return m != null
                        ? m
                        : this._liveNumber(
                            `sensor.dynamic_environment_${areaId}_temperature`
                        );
                };
            }
            return null;
        };
        // a getter for every measured comfort value (null otherwise). The
        // eyedropper is shown for all of them; D-2026-167 lets it go dormant
        // (disabled) rather than vanish when the getter finds nothing to take
        return build();
    }

    // ------------------------------------------------------- roles per domain
    // A role belongs to the first *enabled* domain of its spec, so every
    // device picker sits inside the controller that uses it (D-2026-40) —
    // the cleaner and the cleaning calendar live under Cleaning. The
    // speaker is no such row (D-2026-119): any media_player the room
    // carries is its own speaker by auto-discovery, and the room's
    // speakers are already chosen in the device list above — a separate
    // picker under Notifications only asked for the same entity twice.
    _domainRoles(domain, area, meta) {
        const enabled = meta.domains.filter((d) => area.domains?.[d]);
        const out = [];
        for (const [role, spec] of Object.entries(meta.roles)) {
            if (role === "speaker") continue;
            if (spec.domains.find((d) => enabled.includes(d)) !== domain) continue;
            out.push([role, spec]);
        }
        return out;
    }

    _roleRow(areaId, area, role, spec, after) {
        area.roles = area.roles || {};
        const chosen = area.roles[role] || [];
        return this._fieldRow(
            this._t(`editor.role_names.${role}`, role),
            this._t(`editor.role_helps.${role}`),
            this._entityPicker({
                value: chosen,
                multi: true,
                domains: spec.prefixes || [],
                areaId,
                ph: this._t("editor.pick_generic_ph", "search entities…"),
                onChange: (next) => {
                    if (next.length) area.roles[role] = next;
                    else delete area.roles[role];
                    area.membership = dedupe(Object.values(area.roles).flat()).sort();
                    this._cfgDirty();
                    if (after) after();
                },
            })
        );
    }
};
