// Dynamic Environment editor — floor and room cards, room sections, the device row that opens a sheet (D-2026-26).
//
// A feature mixin of the one custom element: panel.js folds all mixins back
// into DynamicEnvironmentEditor, so every `this` below is the live editor.
// Split mechanically from panel.js — no method body was rewritten.

import { el, icon } from "./compass.js";
import { registryIcon, DOMAIN_MDI, DEVCLASS_MDI } from "./icons.js";
import { FLOOR_DEFAULTS, AREA_NIGHT_DEFAULTS } from "./consts.js";
import { labelOf } from "./util.js";
import { numberField, hint, button, textInput, selectBox } from "./controls.js";

export const RoomsMixin = (Base) => class extends Base {

    // ------------------------------------------------------------ room card --
    _roomCard(areaId) {
        const z = this._state;
        const area = this._areaEntry(areaId);
        const meta = z.cfg.meta;
        const ha = (z.cfg.ha_areas || []).find((a) => a.id === areaId);
        const enabled = area.enabled !== false;
        const cls = area.class || "inhabited";
        const summary = [];
        if (ha?.ghost) {
            summary.push(this._t("editor.not_in_area_registry", "This area no longer exists in Home Assistant. Remove it to clean up."));
        } else if (!enabled) {
            summary.push(this._t("editor.deactivated", "deactivated"));
        } else {
            if (ha && ha.configured === false)
                summary.push(this._t("editor.room_new", "new"));
            const doms = meta.domains.filter((d) => area.domains?.[d] !== false);
            summary.push(
                this._t(`editor.class_names.${cls}`, cls) +
          (doms.length
              ? " · " +
              doms.map((d) => this._t(`editor.domain_names.${d}`, d)).join(", ")
              : "")
            );
        }
        const removeGhost = () => {
            const name = this._areaName(areaId);
            if (
                !window.confirm(
                    this._tf("editor.remove_area_confirm", { area: name }, `Remove ${name}?`)
                )
            )
                return;
            delete z.cfg.config.areas[areaId];
            z.cfg.config.graph = z.cfg.config.graph || { edges: [] };
            z.cfg.config.graph.edges = (z.cfg.config.graph.edges || []).filter(
                (e) => (e.between || []).every((a) => a !== areaId)
            );
            for (const p of z.cfg.config.global.persons || []) {
                if (p.bedroom === areaId) p.bedroom = "";
            }
            // zones reach across rooms (D-2026-74) — the removed one is out
            for (const zone of Object.values(z.cfg.config.global.zones || {}))
                zone.rooms = (zone.rooms || []).filter((r) => r !== areaId);
            this._showStatus({
                kind: "ok",
                text: this._t("editor.deleted_area", "Room removed — saving applies this."),
            });
            this._cfgDirty();
            this._render();
        };
        return this._expandable(`room:${areaId}`, {
            icon: registryIcon(ha?.icon) || "mdi:home-variant-outline",
            sticky: 2,
            title: this._areaName(areaId),
            summary,
            off: !enabled,
            // the power switch is the room's opt-out (D-2026-77) — settings
            // survive, the runtime lets go; the trash stays for ghost areas
            power: ha?.ghost
                ? null
                : {
                    on: enabled,
                    title: enabled
                        ? this._t("editor.room_power_on", "Active — click to deactivate")
                        : this._t(
                            "editor.room_power_off",
                            "Deactivated — click to activate again"
                        ),
                    onclick: () => {
                        area.enabled = !enabled;
                        this._cfgDirty();
                        this._render();
                    },
                },
            remove: ha?.ghost
                ? {
                    title: this._t("editor.remove_area", "Remove room"),
                    onclick: removeGhost,
                }
                : null,
            build: (body) => {
                // the room's own settings under one reading, heading styled like
                // the controllers' — the cards below are what folds (D-2026-111)
                body.appendChild(
                    this._section(
                        "mdi:sofa",
                        this._t("editor.room_config", "Room-specific configuration"),
                        this._t(
                            "editor.room_config_help",
                            "Everything this room decides for itself: its type, its own mode scripts, its night. Device-specific settings are one level below, in the controllers."
                        )
                    )
                );
                body.appendChild(this._roomBasicsCard(areaId, area));
                body.appendChild(this._roomScenesCard(areaId, area));
                body.appendChild(this._roomNightCard(areaId, area));
                // what the room senses is the room's own reading too — it belongs
                // to the room's settings, not to the controllers below
                body.appendChild(this._factsSection(areaId, area));
                // the controllers are a chapter of their own below the room's
                // own settings — heading with a short reading, like the floors
                body.appendChild(
                    this._section(
                        "mdi:cog-outline",
                        this._t("editor.controllers", "Controllers"),
                        this._t(
                            "editor.controllers_help",
                            "Each controller looks after its own devices and comfort ranges for this room. Open one for details; its switch turns it off for this room."
                        )
                    )
                );
                // every device lives inside the controller that drives it
                // (D-2026-78) — the room shows its devices domain by domain
                body.appendChild(this._domainSections(areaId, area, cls));
                body.appendChild(this._advancedSection(areaId, area));
            },
        });
    }

    // the room's own settings as collapsible cards, in the global
    // configuration's visual language (D-2026-111): the head summarizes,
    // the body edits — scenes of its own, and the gate that rules when
    // the room's night begins

    _roomBasicsCard(areaId, area) {
        const z = this._state;
        const meta = z.cfg.meta;
        const cls = area.class || "inhabited";
        const card = this._card(
            `room:${areaId}:basics`,
            "mdi:sofa",
            this._t("editor.basics", "Basics"),
            [document.createTextNode(this._t(`editor.class_names.${cls}`, cls))]
        );
        card.body.appendChild(
            el("p", {
                class: "de-sectionHelp",
                text: this._t(
                    "editor.basics_help",
                    "The type of this room and how it detects presence. Everything else is handled by the controllers below."
                ),
            })
        );
        area.domains = area.domains || {};
        card.body.appendChild(
            this._fieldRow(
                this._t("editor.class", "Room type"),
                this._t("editor.class_help", "The room type determines how strongly the integration reacts. Inhabited = a room for longer stays (living room, bedroom, office) — the full program. Mixed = a room for quick visits (kitchen, bathroom) — it is only considered while in use. Transit = hallway, staircase — here only the lighting follows people passing through."),
                selectBox(
                    meta.classes.map((c) => ({ id: c, label: this._t(`editor.class_names.${c}`, c) })),
                    area.class || "inhabited",
                    (v) => {
                        area.class = v;
                        this._cfgDirty();
                        this._cfgEdited();
                    }
                )
            )
        );
        // controllers are switched where they are read and folded open —
        // every domain section head carries its own power switch (D-2026-78)
        if ((area.class || "") === "mixed") {
            card.body.appendChild(
                numberField(
                    this._t("editor.promote_after", "Count as live after (min)"),
                    this._t("editor.promote_after_help", "How long someone must be in a mixed room (kitchen, bathroom) before it is treated like a fully equipped living room — with full lighting and heating."),
                    area.promote_after_min ?? meta.promote_after_min,
                    (v) => {
                        area.promote_after_min = v;
                        this._cfgEdited();
                    },
                    { min: 0, max: 240, step: 1 }
                )
            );
            card.body.appendChild(
                numberField(
                    this._t("editor.demote_after", "Fall back after (min)"),
                    this._t("editor.demote_after_help", "How long after the last movement the room counts as empty again and the lighting switches off."),
                    area.demote_after_min ?? meta.demote_after_min,
                    (v) => {
                        area.demote_after_min = v;
                        this._cfgEdited();
                    },
                    { min: 0, max: 240, step: 1 }
                )
            );
        }
        return card;
    }

    _roomScenesCard(areaId, area) {
    // the room's own mode scripts (D-2026-111/118): the children's
    // night light fires when *this room* becomes Sleep, whatever the
    // house is doing — one script per mode, same rows as the house card
        area.mode_scripts = area.mode_scripts || [];
        const card = this._card(
            `room:${areaId}:scenes`,
            // the house's scripts and the room's are one kind — one icon
            "mdi:script-text-outline",
            // the room's scripts wear the house's word — they are the same
            // kind of script, only bound to this room (D-2026-111)
            this._t("editor.mode_scripts", "Mode scripts"),
            [
                document.createTextNode(
                    this._tf(
                        "editor.count_scripts",
                        { n: area.mode_scripts.length },
                        `${area.mode_scripts.length} scripts`
                    )
                ),
            ]
        );
        card.body.appendChild(
            el("p", {
                class: "de-sectionHelp",
                text: this._t(
                    "editor.room_scripts_help",
                    "A room can have its own scripts when it enters a mode — independently of the rest of the house. One script per mode; what it does is the script's own decision."
                ),
            })
        );
        let addBtn = null;
        const scripts = this._modeScriptRows(area.mode_scripts, () => {
            if (addBtn) addBtn.style.display = scripts.isFull() ? "none" : "";
        });
        card.body.appendChild(scripts.box);
        addBtn = button(
            "mdi:plus " + this._t("editor.room_scripts_add", "Add room script"),
            {
                class: "de-text",
                onclick: () => scripts.add(),
            }
        );
        card.body.appendChild(addBtn);
        addBtn.style.display = scripts.isFull() ? "none" : "";
        return card;
    }

    _roomNightCard(areaId, area) {
    // the room's night rest gate (D-2026-111): it rules the whole room,
    // every controller — while one of these holds, the room's night has
    // not begun; lying in bed with music running is not sleeping yet
        area.sleep_gate = area.sleep_gate || [];
        for (const node of area.sleep_gate) this._condNormalize(node);
        const card = this._card(
            `room:${areaId}:night`,
            // the room's night wears the house's moon (D-2026-111)
            "mdi:weather-night",
            // the room's night under the house's word for night (D-2026-111)
            this._t("editor.night_title", "Night & quiet"),
            [
                document.createTextNode(
                    area.sleep_gate.length
                        ? this._tf(
                            "editor.count_conditions",
                            { n: area.sleep_gate.length },
                            `${area.sleep_gate.length} conditions`
                        )
                        : this._t("editor.room_gate_open", "no conditions")
                ),
            ]
        );
        card.body.appendChild(
            el("p", {
                class: "de-sectionHelp",
                text: this._t(
                    "editor.room_night_help",
                    "When this room sleeps and wakes: the automatic sleep, how long the bed must be occupied or empty for it, and what can delay the night."
                ),
            })
        );
        const roomGate = this._section(
            "mdi:power-sleep",
            this._t("editor.room_gate", "Conditions that delay this room's night"),
            this._t(
                "editor.room_gate_help",
                "A veto, nothing more: as long as one of these conditions applies, the night rest of this room does not begin. Every opening and closing that follows the night rest waits, including the blackout. The night itself starts on its own — with the automatic sleep of this room or a time profile of the house."
            )
        );
        roomGate.appendChild(
            this._condList(area.sleep_gate, {
                addLabel: this._t("editor.room_gate_add", "Add night condition"),
            })
        );
        card.body.appendChild(roomGate);
        // the room goes to bed on its own (D-2026-131): a measured bed or
        // the room's plain silence tucks it in; the gate above is the veto
        const autoRow = document.createElement("label");
        autoRow.className = "de-neg";
        const autoBox = document.createElement("input");
        autoBox.type = "checkbox";
        autoBox.checked = !!area.auto_sleep;
        autoBox.addEventListener("change", () => {
            if (autoBox.checked) area.auto_sleep = true;
            else delete area.auto_sleep;
            this._cfgDirty();
        });
        autoRow.append(
            autoBox,
            document.createTextNode(
                " " + this._t("editor.auto_sleep", "This room goes to bed on its own")
            )
        );
        card.body.appendChild(autoRow);
        card.body.appendChild(
            el("div", {
                class: "de-fieldHelp",
                text: this._t(
                    "editor.auto_sleep_help",
                    "Within the night window the room falls asleep on its own: as soon as a bed has been recognised as occupied for a few minutes, or after half an hour of quiet with nothing playing and nothing blocking. When the bed is empty again for long enough, the room wakes up."
                ),
            })
        );
        const setNight = (key, value) => {
            if (value === AREA_NIGHT_DEFAULTS[key]) delete area[key];
            else area[key] = value;
            this._cfgDirty();
        };
        const nightNum = (key, min, max) => {
            const f = document.createElement("input");
            f.type = "number";
            f.min = min;
            f.max = max;
            f.step = 1;
            f.value = area[key] ?? "";
            f.placeholder = `${AREA_NIGHT_DEFAULTS[key]}`;
            f.title = this._tf(
                "editor.default_hint",
                { value: `${AREA_NIGHT_DEFAULTS[key]}` },
                `default: ${AREA_NIGHT_DEFAULTS[key]}`
            );
            f.addEventListener("change", () =>
                setNight(key, f.value === "" ? AREA_NIGHT_DEFAULTS[key] : Number(f.value))
            );
            return f;
        };
        card.body.appendChild(
            this._fieldRow(
                this._t("editor.sleep_confirm", "Bed occupied before sleep (min)"),
                this._t(
                    "editor.sleep_confirm_help",
                    "How long the bed must be continuously recognised as occupied before the room goes to sleep — briefly picking something up does not count."
                ),
                nightNum("sleep_confirm_min", 1, 120)
            )
        );
        card.body.appendChild(
            this._fieldRow(
                this._t("editor.sleep_fallback", "Quiet before sleep (min)"),
                this._t(
                    "editor.sleep_fallback_help",
                    "How long the room must be quiet (no speaker playing, no condition blocking) before it goes to sleep without bed sensor. 0 = immediately when the night window begins."
                ),
                nightNum("sleep_fallback_min", 0, 720)
            )
        );
        card.body.appendChild(
            this._fieldRow(
                this._t("editor.sleep_release", "Bed empty before waking (min)"),
                this._t(
                    "editor.sleep_release_help",
                    "How long the bed must be recognised as empty before the room wakes up again — long enough for a trip to the bathroom at night."
                ),
                nightNum("sleep_release_min", 5, 240)
            )
        );
        return card;
    }

    // the room's own preparation announcement (D-2026-94): what the robot
    // asks before an attempt, how loudly and how far ahead — a room with
    // no message says nothing and leaves at once
    _announceBody(area) {
        const box = this._section(
            "mdi:bullhorn-outline",
            this._t("editor.cleaning_announce", "Before each attempt"),
            this._t(
                "editor.cleaning_announce_help",
                "What the house announces before it takes on this room — a room without a message stays silent and the robot starts at once."
            )
        );
        // defaults are not written — an untouched room stays silent in
        // entry.data, and an empty message is the whole announcement
        const setPrep = (key, value, fallback) => {
            if (value === "" || value === fallback) delete area[key];
            else area[key] = value;
            this._cfgDirty();
        };
        box.appendChild(
            this._fieldRow(
                this._t("editor.prep_message", "Announcement"),
                this._t(
                    "editor.prep_message_help",
                    "Notification sent before each attempt. {room} is replaced by the room name. No message is sent if this is empty."
                ),
                el(
                    "div",
                    { class: "de-inputCell" },
                    textInput(
                        area.prep_message || "",
                        (v) => setPrep("prep_message", v.trim(), ""),
                        this._t(
                            "editor.prep_message_ph",
                            "The robot wants to clean {room} — please clear the way"
                        )
                    )
                )
            )
        );
        box.appendChild(
            this._fieldRow(
                this._t("editor.prep_urgency", "Urgency"),
                this._t(
                    "editor.prep_urgency_help",
                    "The urgency of the notification; which channels receive it follows the notification settings of the active mode."
                ),
                el(
                    "div",
                    { class: "de-inputCell" },
                    selectBox(
                        [
                            { id: "info", label: this._t("editor.urgency_info", "info") },
                            { id: "warning", label: this._t("editor.urgency_warning", "warning") },
                            {
                                id: "critical",
                                label: this._t("editor.urgency_critical", "critical"),
                            },
                        ],
                        area.prep_urgency || "info",
                        (v) => setPrep("prep_urgency", v, "info")
                    )
                )
            )
        );
        const lead = document.createElement("input");
        lead.type = "number";
        lead.min = 0;
        lead.max = 120;
        lead.step = 1;
        lead.value = Number.isFinite(area.prep_lead_min) ? area.prep_lead_min : "";
        lead.placeholder = "0";
        lead.addEventListener("change", () =>
            setPrep("prep_lead_min", lead.value === "" ? 0 : Number(lead.value), 0)
        );
        box.appendChild(
            this._fieldRow(
                this._t("editor.prep_lead", "Preparation lead (min)"),
                this._t(
                    "editor.prep_lead_help",
                    "Minutes between notification and start of cleaning — time to clear the floor. 0 starts immediately after the notification."
                ),
                lead
            )
        );
        box.appendChild(
            this._fieldRow(
                this._t("editor.blocked_message", "Announcement when unreachable"),
                this._t(
                    "editor.blocked_message_help",
                    "Notification for when the robot cannot reach a room because access is blocked - for booked rooms and hand-queued rooms alike. It is sent once per waiting episode at warning urgency; {room} is replaced by the room name. Failed attempts and giving up are never announced."
                ),
                el(
                    "div",
                    { class: "de-inputCell" },
                    textInput(
                        area.blocked_message || "",
                        (v) => setPrep("blocked_message", v.trim(), ""),
                        this._t(
                            "editor.blocked_message_ph",
                            "The robot cannot get into {room} — please open the way"
                        )
                    )
                )
            )
        );
        return box;
    }

    // the dirt witnesses (D-2026-174): what no robot map reliably
    // tells, the household knows — carpet holds dust, the pet's
    // corner sheds; both weigh the room's use when the scheduler
    // asks how dirty it is
    _dirtBody(area) {
        const box = this._section(
            "mdi:blur",
            this._t("editor.dirt_sources", "Dirt sources"),
            this._t(
                "editor.dirt_sources_help",
                "Everything that makes this room dirtier than its use alone suggests — the dirt sensor weighs these witnesses when it decides whether the robot is worth sending."
            )
        );
        box.appendChild(
            this._fieldRow(
                this._t("editor.meal_area", "Meal area"),
                this._t(
                    "editor.meal_area_help",
                    "Where the household cooks or eats, the floor soils beyond its people alone — a cooking area weighs the room's use twice as heavy, a dining area noticeably more."
                ),
                selectBox(
                    [
                        { id: "", label: this._t("editor.meal_none", "not a meal area") },
                        { id: "eat", label: this._t("editor.meal_eat", "dining area (eaten here)") },
                        { id: "cook", label: this._t("editor.meal_cook", "cooking area (cooked here)") },
                    ],
                    area.meal_area || "",
                    (v) => {
                        if (v) area.meal_area = v;
                        else delete area.meal_area;
                        this._cfgDirty();
                        this._cfgEdited();
                    }
                )
            )
        );
        for (const [key, label, help] of [
            [
                "carpet",
                "Carpeted room",
                "Textile floors hold fine dust far longer than hard ones — a carpeted room is worth a pass earlier than its use alone suggests.",
            ],
            [
                "pet_area",
                "Pet's corner (bed or feeding spot)",
                "The pet's bed or feeding spot: hair and fluff gather here — the room's use weighs twice as heavy.",
            ],
        ]) {
            const row = document.createElement("label");
            row.className = "de-neg";
            const check = document.createElement("input");
            check.type = "checkbox";
            check.checked = area[key] === true;
            check.addEventListener("change", () => {
                if (check.checked) area[key] = true;
                else delete area[key];
                this._cfgDirty();
            });
            row.append(
                check,
                document.createTextNode(" " + this._t(`editor.${key}`, label))
            );
            box.appendChild(row);
            box.appendChild(
                el("div", {
                    class: "de-fieldHelp",
                    text: this._t(`editor.${key}_help`, help),
                })
            );
        }
        return box;
    }

    // ---------------------------------------------------------------- floors --
    // One collapsible card per HA floor (D-2026-76): the floor's robot is
    // declared once here, the room cards live inside.
    _floorCard(floor, rooms) {
        const z = this._state;
        const g = z.cfg.config.global;
        g.floors = g.floors || {};
        const conf = g.floors[floor.id] || {};
        const areas = z.cfg.config.areas;
        // the floor power switch is a bulk operation over its rooms
        // (D-2026-77) — the model knows no floor flag of its own. The floor
        // counts three states though: every room on, some on, all off — a
        // single switched-off room must not make the whole floor read as
        // deactivated (field report), and rooms that are only an HA area
        // (no entry yet) default to managed
        const offCount = rooms.filter((id) => areas[id]?.enabled === false).length;
        const on = rooms.length > 0 && offCount === 0;
        const allOff = rooms.length > 0 && offCount === rooms.length;
        const summary = [
            this._tf("editor.count_rooms", { n: rooms.length }, `${rooms.length} rooms`),
        ];
        // the robot reads on the cleaning card's head, not twice in the floor
        if (allOff) summary.push(this._t("editor.deactivated", "deactivated"));
        else if (offCount)
            summary.push(
                this._tf(
                    "editor.floor_rooms_off",
                    { n: offCount },
                    `${offCount} switched off`
                )
            );
        // floors are written lazily — a floor nobody configured for cleaning
        // never lands in entry.data
        const setFloor = (key, value) => {
            const cur = g.floors[floor.id] || { cleaner: "", cleaning_calendar: "" };
            g.floors[floor.id] = { ...cur, [key]: value };
            this._cfgDirty();
        };
        return this._expandable(`floor:${floor.id}`, {
            icon: registryIcon(floor.icon) || "mdi:office-building",
            sticky: 1,
            title: floor.name,
            summary,
            off: allOff,
            power: rooms.length
                ? {
                    // a mixed floor still *works* — the icon stays lit, only a
                    // fully deactivated floor goes grey
                    on: !allOff,
                    title: on
                        ? this._t(
                            "editor.floor_power_on",
                            "All rooms on this floor are active — click to deactivate the floor"
                        )
                        : allOff
                            ? this._t(
                                "editor.floor_power_off",
                                "Deactivated — click to activate all rooms again"
                            )
                            : this._t(
                                "editor.floor_power_mixed",
                                "Some rooms on this floor are deactivated — click to activate all of them"
                            ),
                    onclick: () => {
                        for (const id of rooms) {
                            if (on) {
                                // switching off — rooms that are only an HA area get a
                                // real entry, or the decision would not persist
                                this._areaEntry(id).enabled = false;
                            } else if (areas[id]) {
                                // back on — a ghost room is managed by default and
                                // needs no entry of its own
                                areas[id].enabled = true;
                            }
                        }
                        this._cfgDirty();
                        this._render();
                    },
                }
                : null,
            build: (body) => {
                // floor-wide topics sit under one heading (D-2026-139), each as
                // its own collapsible card — cleaning is the first and grows
                const confSec = this._section(
                    "mdi:cog-outline",
                    this._t(
                        "editor.floor_config_section",
                        "Floor-specific configuration"
                    ),
                    this._t(
                        "editor.floor_config_section_help",
                        "Everything that concerns this floor as a whole — currently the shared cleaning; further topics will join here."
                    )
                );
                const cleanSummary = [];
                if (conf.cleaner)
                    cleanSummary.push(labelOf(this._hass, conf.cleaner) || conf.cleaner);
                if (conf.cleaning_calendar)
                    cleanSummary.push(
                        labelOf(this._hass, conf.cleaning_calendar) || conf.cleaning_calendar
                    );
                confSec.appendChild(
                    this._expandable(`floorclean:${floor.id}`, {
                        icon: "mdi:broom",
                        sticky: 2,
                        title: this._t("editor.floor_cleaning", "Cleaning"),
                        summary: cleanSummary,
                        build: (cbody) => {
                            cbody.appendChild(
                                el("p", {
                                    class: "de-sectionHelp",
                                    text: this._t(
                                        "editor.floor_cleaning_help",
                                        "Cleaning is organised per floor: one robot serves all rooms of a floor, while the times are scheduled per room."
                                    ),
                                })
                            );
                            cbody.appendChild(
                                this._fieldRow(
                                    this._t("editor.floor_cleaner", "Vacuum robot for this floor"),
                                    this._t(
                                        "editor.floor_cleaner_help",
                                        "The vacuum robot that services this floor. If empty, the robot found on the floor is used automatically. A robot assigned to an individual room in older versions keeps serving only that room while the floor has no robot of its own."
                                    ),
                                    this._entityPicker({
                                        value: conf.cleaner || "",
                                        domains: ["vacuum"],
                                        ph: "vacuum.roomba",
                                        onChange: (v) => setFloor("cleaner", v || ""),
                                    })
                                )
                            );
                            cbody.appendChild(
                                this._fieldRow(
                                    this._t("editor.floor_calendar", "Cleaning calendar"),
                                    this._t(
                                        "editor.floor_calendar_help",
                                        "Cleaning runs while this calendar has an active event. A room with its own calendar follows that calendar instead."
                                    ),
                                    this._entityPicker({
                                        value: conf.cleaning_calendar || "",
                                        domains: ["calendar"],
                                        ph: "calendar.cleaning",
                                        onChange: (v) => setFloor("cleaning_calendar", v || ""),
                                    })
                                )
                            );
                            // the attempt machinery (D-2026-94): what happens when a run
                            // fails — how the robot decides to clean is its own business
                            const retries = this._section(
                                "mdi:restart",
                                this._t("editor.floor_retries", "Failed attempts"),
                                this._t("editor.floor_retries_help", "An attempt that produced no cleaning — blocked door, stuck robot — is repeated after a delay, up to the limit per booking.")
                            );
                            const numInput = (key, min, max) => {
                                const f = document.createElement("input");
                                f.type = "number";
                                f.min = min;
                                f.max = max;
                                f.step = 1;
                                f.value = conf[key] ?? "";
                                f.placeholder = `${FLOOR_DEFAULTS[key]}`;
                                f.title = this._tf(
                                    "editor.default_hint",
                                    { value: `${FLOOR_DEFAULTS[key]}` },
                                    `default: ${FLOOR_DEFAULTS[key]}`
                                );
                                f.addEventListener("change", () =>
                                    setFloor(key, f.value === "" ? FLOOR_DEFAULTS[key] : Number(f.value))
                                );
                                return f;
                            };
                            retries.appendChild(
                                this._fieldRow(
                                    this._t("editor.floor_retry", "Retry after"),
                                    this._t(
                                        "editor.floor_retry_help",
                                        "Minutes before a failed attempt is repeated — for example when the robot could not enter the room and returned to its dock."
                                    ),
                                    numInput("retry_min", 1, 720)
                                )
                            );
                            retries.appendChild(
                                this._fieldRow(
                                    this._t("editor.floor_attempts", "Attempts per booking"),
                                    this._t(
                                        "editor.floor_attempts_help",
                                        "How often the robot may be sent per calendar event before the room waits for the next event. 1 disables repetition."
                                    ),
                                    numInput("attempts", 1, 10)
                                )
                            );
                            retries.appendChild(
                                this._fieldRow(
                                    this._t("editor.floor_ready", "Rest after a run"),
                                    this._t("editor.floor_ready_help", "Minutes of rest a silent robot is granted after a run before the next order goes out. Robots that report their busy state on the device ignore this value: their next order goes out as soon as they report ready."),
                                    numInput("ready_min", 0, 60)
                                )
                            );
                            cbody.appendChild(retries);
                        },
                    })
                );
                body.appendChild(confSec);
                if (!rooms.length) {
                    body.appendChild(
                        hint(
                            this._t(
                                "editor.floor_no_rooms",
                                "No rooms are assigned to this floor yet. Assign them in Home Assistant under Settings → Areas, Labels & Floors."
                            )
                        )
                    );
                }
                const roomsBox = this._section(
                    "mdi:sofa-outline",
                    this._t("editor.floor_rooms", "Rooms"),
                    this._t("editor.floor_rooms_help", "All rooms of this floor — each card holds the room's complete settings: type and presence detection, mode scripts, night and the controllers with their devices, including the cleaning preparation.")
                );
                for (const areaId of rooms) roomsBox.appendChild(this._roomCard(areaId));
                body.appendChild(roomsBox);
            },
        });
    }

    // --------------------------------------------------------------- devices --
    // D-2026-78: a device lives inside the controller section that drives
    // it. The row's checkbox is the room's opt-out (D-2026-75); clicking
    // the row opens the device's settings sheet (D-2026-79).
    _deviceRow(areaId, area, ent, kind) {
        const z = this._state;
        const row = el("div", { class: "de-devRow" });
        const check = document.createElement("input");
        check.type = "checkbox";
        const setOn = (on) => {
            check.checked = on;
            check.title = on
                ? this._t("editor.entity_take_part", "Active — uncheck to exclude this device")
                : this._t("editor.entity_out", "This device is excluded — check to include it");
            row.classList.toggle("de-entityOff", !on);
        };
        // participation is opt-out, never openings-list membership (D-2026-75):
        // a fresh cover with no opening configured still follows the night's
        // rest, so it reads active — the list only holds what was configured
        const isOn = () => !(area.opt_out || []).includes(ent.id);
        setOn(isOn());
        check.addEventListener("click", (ev) => ev.stopPropagation());
        check.addEventListener("change", () => {
            area.opt_out = area.opt_out || [];
            if (kind === "cover") {
                area.windows = area.windows || [];
                if (check.checked) {
                    area.opt_out = area.opt_out.filter((o) => o !== ent.id);
                    if (!area.windows.some((w) => w.cover === ent.id))
                        area.windows.push(this._newWindow(area, ent.id));
                } else {
                    const i = area.windows.findIndex((w) => w.cover === ent.id);
                    if (i >= 0) area.windows.splice(i, 1);
                    if (!area.opt_out.includes(ent.id)) area.opt_out.push(ent.id);
                }
                this._cfgDirty();
                this._render(); // window badges and the openings list follow
                return;
            }
            if (check.checked) area.opt_out = area.opt_out.filter((o) => o !== ent.id);
            else if (!area.opt_out.includes(ent.id)) area.opt_out.push(ent.id);
            this._cfgDirty();
            setOn(check.checked);
        });
        row.append(
            check,
            icon(
                DEVCLASS_MDI[ent.device_class] || DOMAIN_MDI[ent.domain] || "mdi:devices",
                "de-ent-icon"
            ),
            el("span", { class: "de-ent-label", text: ent.name }),
            el("span", {
                class: "de-domainCount",
                text: this._entityBadge(area, ent),
            })
        );
        if (isOn()) {
            row.appendChild(icon("mdi:chevron-right", "de-devChev"));
            row.addEventListener("click", () => this._deviceSheet(areaId, area, ent));
        } else {
            row.classList.add("de-entityOff");
        }
        return row;
    }
};
