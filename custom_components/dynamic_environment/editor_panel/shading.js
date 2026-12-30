// Dynamic Environment editor — covers and openings: shading body, opening rows, the compass of a wall (D-2026-26).
//
// A feature mixin of the one custom element: panel.js folds all mixins back
// into DynamicEnvironmentEditor, so every `this` below is the live editor.
// Split mechanically from panel.js — no method body was rewritten.

import { el, icon, sunDialog, miniCompass } from "./compass.js";
import { dedupe, areaEntities, autoOpeningId, autoWindowId, directionOf, fmtDeg } from "./util.js";
import { optionalNumber, timeInput, iconButton, button, textInput, selectBox } from "./controls.js";

export const ShadingMixin = (Base) => class extends Base {

    // the default opening a freshly switched-on cover gets (D-2026-51:
    // blackout by default, sun shading on, direction to be edited)
    _newWindow(area, cover) {
        return {
            id: autoWindowId(cover, area.windows || []),
            cover,
            kind: "window",
            shading: true,
            night: true,
            contact: null,
            azimuth: 180,
            sector: 90,
            position: null,
            pos_min: 0,
            pos_max: 100,
            elev_min: null,
            elev_max: null,
        };
    }

    // -------------------------------------------------------------- shading --
    // the room's covers: proposed blinds, live covers of the HA area, plus
    // anything configured earlier (a moved-away cover stays editable)
    _areaCovers(areaId, area) {
        const z = this._state;
        area.windows = area.windows || [];
        return dedupe([
            ...(z.cfg.proposals?.[areaId]?.blinds || []),
            ...areaEntities(this._hass, areaId, ["cover"], [], this._ownedSet()),
            ...area.windows.map((w) => w.cover),
        ]);
    }

    _shadingBody(areaId, area, stage) {
    // the 🪟 shading group (D-2026-78): "head" is the help above the
    // cover device rows, "tail" the coverless openings and the night-rest
    // note below them — the rows themselves are the generic device rows,
    // their opening editor lives in the cover's sheet (D-2026-79)
        const box = document.createDocumentFragment();
        if (stage === "head") {
            box.appendChild(
                el("p", {
                    class: "de-sectionHelp",
                    text: this._t("editor.shading_help", "All blinds of this room appear here automatically. Enable sun shading for blinds that should lower in direct sun; enable Night rest to close them at night. Open a blind to set its window, orientation and opening and closing times."),
                })
            );
            if (!this._areaCovers(areaId, area).length) {
                box.appendChild(
                    el("p", {
                        class: "de-sectionHelp",
                        text: this._t("editor.shading_none", "This room has no blinds yet. Assign them to the room in Home Assistant first."),
                    })
                );
            }
            return box;
        }
        // the shading's sky witness (D-2026-160): a daytime comfort value for
        // a room without a lux sensor — the clear sky alone shades; this lets
        // "partly cloudy" bear witness too. It sits under the room's covers,
        // where the shading the switch softens has just been listed.
        const pcRow = document.createElement("label");
        pcRow.className = "de-neg";
        const pcBox = document.createElement("input");
        pcBox.type = "checkbox";
        pcBox.checked = area.shade_partlycloudy === true;
        pcBox.addEventListener("change", () => {
            if (pcBox.checked) area.shade_partlycloudy = true;
            else delete area.shade_partlycloudy;
            this._cfgDirty();
        });
        pcRow.append(
            pcBox,
            document.createTextNode(
                " " +
          this._t(
              "editor.shade_partlycloudy",
              "Shade under a partly cloudy sky too"
          )
            )
        );
        box.appendChild(pcRow);
        box.appendChild(
            el("div", {
                class: "de-fieldHelp",
                text: this._t(
                    "editor.shade_partlycloudy_help",
                    "Without a brightness sensor measuring this room, the sky alone decides whether the sun counts as strong enough to lower the blinds. By default only a clear sky is trusted; this lets partly cloudy count as well, so blinds also lower when the sun keeps breaking through the clouds."
                ),
            })
        );
        const coverless = this._openingsBody(areaId, area, { onlyCoverless: true });
        if (area.windows.some((w) => !w.cover)) box.appendChild(coverless);
        // the room's own night rhythm (D-2026-89): the pick every blinds-role
        // cover obeys and every opening may follow. "At time" reads the
        // room's own night hours (D-2026-92).
        area.night_down_at = area.night_down_at || "dusk";
        area.night_up_at = area.night_up_at || "dawn";
        area.night_down_time = area.night_down_time || "22:00";
        area.night_up_time = area.night_up_time || "07:00";
        const rhythm = this._section(
            "mdi:weather-night",
            this._t("editor.night_rhythm_heading", "Night rhythm"),
            this._t(
                "editor.night_rhythm_help",
                "The times that define the night for this room. Blinds without their own schedule follow it; each window optionally does too."
            )
        );
        box.appendChild(rhythm);
        const rhythmBox = el("div");
        const drawRhythm = () => {
            rhythmBox.replaceChildren();
            const rowFor = (label, help, opts, val, onCh, timeVal, onTime) => {
                const ctl = el("div", { class: "de-inputCell" }, selectBox(opts, val, onCh));
                if (val === "time") ctl.appendChild(timeInput(timeVal, onTime));
                return this._fieldRow(label, help, ctl);
            };
            rhythmBox.append(
                rowFor(
                    this._t("editor.sched_down", "Close"),
                    this._t("editor.night_down_help", "\"At dusk\" closes at the first twilight, \"When dark\" at the last daylight, \"Night rest start\" when this room goes to sleep (mode Sleep, night gate clear), \"At time\" at the time entered beside it."),
                    [
                        { id: "dusk", label: this._t("editor.sched_dusk", "At dusk") },
                        { id: "dark", label: this._t("editor.sched_dark", "When dark") },
                        {
                            id: "night_rest",
                            label: this._t("editor.sched_night_rest", "Night rest start"),
                        },
                        { id: "time", label: this._t("editor.sched_time", "At time") },
                    ],
                    area.night_down_at,
                    (v) => {
                        area.night_down_at = v;
                        this._cfgDirty();
                        drawRhythm();
                    },
                    area.night_down_time,
                    (v) => {
                        area.night_down_time = v;
                        this._cfgDirty();
                    }
                ),
                rowFor(
                    this._t("editor.sched_up", "Open"),
                    this._t("editor.night_up_help", "\"At dawn\" opens at the first daylight, \"In the morning\" at real daylight, \"Night rest end\" when this room wakes up, \"At time\" at the time entered beside it."),
                    [
                        { id: "dawn", label: this._t("editor.sched_dawn", "At dawn") },
                        {
                            id: "morning",
                            label: this._t("editor.sched_morning", "In the morning"),
                        },
                        {
                            id: "night_rest",
                            label: this._t("editor.sched_night_rest_end", "Night rest end"),
                        },
                        { id: "time", label: this._t("editor.sched_time", "At time") },
                    ],
                    area.night_up_at,
                    (v) => {
                        area.night_up_at = v;
                        this._cfgDirty();
                        drawRhythm();
                    },
                    area.night_up_time,
                    (v) => {
                        area.night_up_time = v;
                        this._cfgDirty();
                    }
                )
            );
        };
        drawRhythm();
        rhythm.appendChild(rhythmBox);
        box.appendChild(
            el("p", {
                class: "de-sectionHelp",
                text: this._t("editor.shade_rest_note", "At night, every blind enabled for Night rest follows its own schedule; sun shading is not required for that. In bedrooms, the morning opening waits for sleepers to wake."),
            })
        );
        return box;
    }

    // Contact-only openings: rows without a shading cover. Under Blinds
    // they complete the auto-listed covers; under Heating (no shading in
    // the room) they are the whole opening editor (D-2026-45).
    _openingsBody(areaId, area, { onlyCoverless = false, heading = null, help = null }) {
        const box = document.createElement("div");
        const draw = () => {
            box.replaceChildren();
            // headed openings get the same section look as every other block
            let host = box;
            if (heading) {
                host = this._section("mdi:window-open-variant", heading, help || "");
                box.appendChild(host);
            }
            const list = area.windows.filter((w) => (onlyCoverless ? !w.cover : true));
            for (const w of list)
                host.appendChild(this._openingRow(areaId, area, w, { withCover: onlyCoverless }));
            host.appendChild(
                button("mdi:plus " + this._t("editor.opening_add", "Add opening"), {
                    class: "de-text",
                    onclick: () => {
                        area.windows.push({
                            id: autoOpeningId(area.windows),
                            cover: null,
                            kind: "window",
                            contact: null,
                            azimuth: 180,
                            sector: 90,
                            position: null,
                            pos_min: 0,
                            pos_max: 100,
                            elev_min: null,
                            elev_max: null,
                        });
                        this._cfgDirty();
                        draw();
                    },
                })
            );
        };
        draw();
        return box;
    }

    _openingRow(areaId, area, w, { withCover }) {
        const line = el("div", { class: "de-openingRow" });
        line.appendChild(
            textInput(w.id, (v) => {
                w.id = v;
                this._cfgEdited();  // no redraw while typing — keeps focus (D-2026-45)
            }, "west")
        );
        line.appendChild(
            selectBox(
                [
                    { id: "window", label: this._t("editor.kind_window", "Window") },
                    { id: "door", label: this._t("editor.kind_door", "Door") },
                ],
                w.kind || "window",
                (v) => {
                    w.kind = v;
                    this._cfgDirty();
                }
            )
        );
        if (withCover)
            line.appendChild(
                this._entityPicker({
                    value: w.cover || "",
                    domains: ["cover"],
                    areaId,
                    ph: this._t("editor.opening_cover_ph", "its blind…"),
                    onChange: (v) => {
                        w.cover = v || null;
                        this._cfgDirty();
                        this._render();
                    },
                })
            );
        line.appendChild(
            this._entityPicker({
                value: w.contact || "",
                domains: ["binary_sensor"],
                areaId,
                ph: this._t("editor.opening_contact_ph", "this opening's sensor…"),
                onChange: (v) => {
                    w.contact = v || null;
                    this._cfgDirty();
                },
            })
        );
        line.appendChild(
            button("mdi:close", {
                class: "de-text",
                onclick: () => {
                    const i = area.windows.findIndex((x) => x.id === w.id);
                    if (i >= 0) area.windows.splice(i, 1);
                    this._cfgDirty();
                    this._render();
                },
            })
        );
        return line;
    }

    // the whole opening editor for one window entry — everything that was
    // the inline cover row, now as the body of the cover's sheet
    // (D-2026-79). The participation checkbox lives on the device row.
    _coverControls(areaId, area, w) {
        const parts = [];
        w.kind = w.kind || "window";
        w.shading = w.shading ?? true;
        w.night = w.night ?? true;
        w.down_at = w.down_at || "follow";
        w.down_time = w.down_time || "22:00";
        w.up_at = w.up_at || "follow";
        w.up_time = w.up_time || "07:00";
        w.cover_position_mode = w.cover_position_mode || "auto";

        // blackout schedule (D-2026-60): when this opening closes and what
        // dares to open it again — bedroom mornings wait for the wake-up
        const sched = el("div", { class: "de-sched" });
        const tDown = timeInput(w.down_time, (v) => {
            w.down_time = v;
            this._cfgDirty();
        });
        const tUp = timeInput(w.up_time, (v) => {
            w.up_time = v;
            this._cfgDirty();
        });
        const downOpts = () => [
            { id: "follow", label: this._t("editor.sched_follow", "Follow the room") },
            { id: "dusk", label: this._t("editor.sched_dusk", "At dusk") },
            { id: "dark", label: this._t("editor.sched_dark", "When dark") },
            {
                id: "night_rest",
                label: this._t("editor.sched_night_rest", "Night rest start"),
            },
            { id: "time", label: this._t("editor.sched_time", "At time") },
        ];
        const upOpts = () => [
            { id: "follow", label: this._t("editor.sched_follow", "Follow the room") },
            { id: "dawn", label: this._t("editor.sched_dawn", "At dawn") },
            { id: "morning", label: this._t("editor.sched_morning", "In the morning") },
            {
                id: "night_rest",
                label: this._t("editor.sched_night_rest_end", "Night rest end"),
            },
            { id: "time", label: this._t("editor.sched_time", "At time") },
        ];
        const drawSched = () => {
            sched.replaceChildren();
            if (!w.night) return;
            const rowFor = (label, help, opts, val, onCh, timeCtl, showTime) => {
                const ctl = el("div", { class: "de-inputCell" }, selectBox(opts, val, onCh));
                if (showTime) ctl.appendChild(timeCtl);
                return this._fieldRow(label, help, ctl);
            };
            sched.append(
                rowFor(
                    this._t("editor.sched_down", "Close"),
                    this._t(
                        "editor.sched_down_help",
                        "When the blind closes at night. \"Follow the room\" uses the room's schedule; \"At time\" uses the time entered next to it."
                    ),
                    downOpts(),
                    w.down_at,
                    (v) => {
                        w.down_at = v;
                        this._cfgDirty();
                        drawSched();
                    },
                    tDown,
                    w.down_at === "time"
                ),
                rowFor(
                    this._t("editor.sched_up", "Open"),
                    this._t(
                        "editor.sched_wake_help",
                        "Bedroom mornings wait: the blind does not open while someone might still be asleep. It opens when the alarm ends, the bed is empty, or the wake-up time has passed."
                    ),
                    upOpts(),
                    w.up_at,
                    (v) => {
                        w.up_at = v;
                        this._cfgDirty();
                        drawSched();
                    },
                    tUp,
                    w.up_at === "time"
                )
            );
        };
        drawSched();

        // what the integration may do with it — two explicit decisions
        const flag = (key, fb, value, on) => {
            const l = el("label", { class: "de-neg" });
            const b = document.createElement("input");
            b.type = "checkbox";
            b.checked = value;
            b.addEventListener("change", () => {
                on(b.checked);
                this._cfgDirty();
            });
            l.append(b, document.createTextNode(" " + this._t(key, fb)));
            return l;
        };
        parts.push(
            el(
                "div",
                { class: "de-openMode" },
                flag("editor.shade_flag", "Sun shading", w.shading, (v) => (w.shading = v)),
                flag("editor.night_flag", "Night rest", w.night, (v) => {
                    w.night = v;
                    drawSched();
                }),
                el(
                    "span",
                    { class: "de-openKind" },
                    el("span", {
                        class: "de-coverRead",
                        text: this._t("editor.opening_kind", "Type"),
                    }),
                    selectBox(
                        [
                            { id: "window", label: this._t("editor.kind_window", "Window") },
                            { id: "door", label: this._t("editor.kind_door", "Door") },
                        ],
                        w.kind,
                        (v) => {
                            w.kind = v;
                            this._cfgDirty();
                        }
                    )
                )
            )
        );
        parts.push(sched);

        // position counting direction (D-2026-66): auto learns from the end
        // stops the cover reports; a legacy bridge that counts from the open
        // end (0 % = open) can be stated here outright
        parts.push(
            this._fieldRow(
                this._t("editor.cover_dir_label", "Position counts"),
                this._t(
                    "editor.cover_dir_help",
                    "Some blinds count positions the other way round. Choose how this device reports its position if it moves in the wrong direction. \"Auto\" derives it from the drive's reports — keep it there if unsure. (Home Assistant standard: 0 % = fully closed.)"
                ),
                selectBox(
                    [
                        {
                            id: "auto",
                            label: this._t("editor.cover_dir_auto", "Auto (learned)"),
                        },
                        {
                            id: "open_zero",
                            label: this._t("editor.cover_dir_open", "0 % = open (legacy)"),
                        },
                        {
                            id: "closed_zero",
                            label: this._t(
                                "editor.cover_dir_closed",
                                "0 % = closed (Home Assistant)"
                            ),
                        },
                    ],
                    w.cover_position_mode,
                    (v) => {
                        w.cover_position_mode = v;
                        this._cfgDirty();
                    }
                )
            )
        );

        // the compass belongs to the opening itself (round 15): every
        // opening — window or door, shading or not — shows which way its
        // face points, and it is editable right from here. The sun reading
        // and the sun-height band follow the shading checkbox, exactly like
        // the backend, which shades any opening that opted in regardless of
        // its kind (D-2026-51)
        const shades = w.shading;
        const dirRead = el("span", {
            class: "de-coverRead",
            text: this._dirReading(w.azimuth, w.sector),
        });
        const compassCol = el(
            "div",
            { class: "de-openCompassCol" },
            el(
                "div",
                { class: "de-row" },
                dirRead,
                button(this._t("editor.shade_change", "Change"), {
                    class: "de-text",
                    onclick: () => this._azimuthDialog(w, dirRead, mini),
                })
            )
        );
        if (shades) {
            // the live verdict for exactly this glass (D-2026-51): today's
            // sun path on the dial plus a plain-language reading, refreshed
            const sunNow = el("div", { class: "de-sunNow" });
            const paint = () => {
                sunNow.textContent = this._sunNowText(w);
            };
            paint();
            const timer = setInterval(() => {
                if (!sunNow.isConnected) clearInterval(timer);
                else paint();
            }, 60000);
            compassCol.append(sunNow);
        }
        // the mini dial is a live reading of the same face — the dialog
        // keeps it in step (it lives in the device sheet, whose DOM the
        // page render below never rebuilds)
        const mini = this._miniCompass(w, dirRead);
        parts.push(el("div", { class: "de-openCompass" }, mini, compassCol));

        if (shades) {
            // sun-height band — only while shading is on (item 9)
            const bandRead = el("span", {
                class: "de-coverRead",
                text:
                    w.elev_min == null && w.elev_max == null
                        ? this._t("editor.shade_anytime", "any sun height")
                        : `${fmtDeg(w.elev_min)}–${fmtDeg(w.elev_max)}°`,
            });
            const bandCtl = el("div", { class: "de-row" });
            bandCtl.append(
                button(
                    w.elev_min == null && w.elev_max == null
                        ? this._t("editor.shade_set", "Compass…")
                        : this._t("editor.shade_change", "Change"),
                    {
                        class: "de-text",
                        onclick: () =>
                            sunDialog(this._hass, {
                                kind: "sun_elevation",
                                current:
                                    w.elev_min == null && w.elev_max == null
                                        ? undefined
                                        : [w.elev_min ?? -20, w.elev_max ?? 90],
                                t: (key, fb) => this._t(key, fb),
                                onApply: (values) => {
                                    const [lo, hi] = Array.isArray(values) ? values : values.values;
                                    w.elev_min = Number(lo);
                                    w.elev_max = Number(hi);
                                    bandRead.textContent = `${fmtDeg(w.elev_min)}–${fmtDeg(w.elev_max)}°`;
                                    this._cfgDirty();
                                },
                            }),
                    }
                ),
                bandRead
            );
            if (w.elev_min != null || w.elev_max != null) {
                bandCtl.append(
                    button("mdi:close", {
                        class: "de-iconButton",
                        title: this._t("editor.shade_anytime", "any sun height"),
                        onclick: () => {
                            w.elev_min = null;
                            w.elev_max = null;
                            this._cfgDirty();
                            this._render();
                        },
                    })
                );
            }
            parts.push(
                this._fieldRow(
                    this._t("editor.shade_band", "Sun elevation"),
                    this._t(
                        "editor.shade_band_help",
                        "Shading only starts when the sun stands high enough to glare into the room. Set the limits here — the presets contain proven values."
                    ),
                    bandCtl
                )
            );
        }

        // the opening's own contact — a properly aligned field row (D-2026-51)
        parts.push(
            this._fieldRow(
                this._t("editor.opening_contact", "Contact sensor"),
                this._t(
                    "editor.opening_contact_help",
                    "The window or door sensor belonging to this opening: while it reports open, sun shading at this window pauses and the room's heating steps back."
                ),
                this._entityPicker({
                    value: w.contact || "",
                    domains: ["binary_sensor"],
                    areaId,
                    ph: this._t("editor.opening_contact_ph", "this opening's sensor…"),
                    onChange: (v) => {
                        w.contact = v || null;
                        this._cfgDirty();
                    },
                })
            )
        );

        // the opening's own facade witness (D-2026-163): while it reports,
        // its reading alone decides whether the sun hits this window
        parts.push(
            this._fieldRow(
                this._t("editor.sun_sensor", "Direct sun sensor"),
                this._t(
                    "editor.sun_sensor_help",
                    "An outdoor brightness sensor mounted on this window's wall, facing its direction. While it reports, it alone decides whether the sun shines on this window: bright means full shading, dim means no shading — whatever the sky forecast says. Without a reading the sky report decides as before."
                ),
                this._entityPicker({
                    value: w.sun_sensor || "",
                    domains: ["sensor"],
                    areaId,
                    ph: this._t("editor.sun_sensor_ph", "this wall's brightness…"),
                    onChange: (v) => {
                        w.sun_sensor = v || null;
                        this._cfgDirty();
                    },
                })
            )
        );

        // details — the fine numbers, collapsed away
        const extras = document.createElement("details");
        extras.className = "de-extras";
        const extrasSum = el("summary", {
            text: this._t("editor.shade_details", "Details"),
        });
        extrasSum.prepend(icon("mdi:chevron-down", "de-caret"));
        extras.appendChild(extrasSum);
        const extrasBody = document.createElement("div");
        extrasBody.className = "de-extrasBody";
        // shading percents mirror to this opening's cover counting when the
        // dashboard card will show the complement (D-2026-100)
        const wMirror = this._dashOpen(w.cover);
        const wHint = ` — ${this._pctHint(wMirror)}`;
        // an eyedropper on every position field: this blind's current position
        // is a proven value — for its depth, its vent pin and both travel
        // limits alike (D-2026-164)
        const wLive = () => {
            const c = this._liveClosing(w.cover, w.cover_position_mode);
            return c == null ? null : wMirror ? 100 - c : c;
        };
        const wGrab = (input) => this._grabbed(input, wLive);
        extrasBody.append(
            this._fieldRow(
                this._t("editor.shade_pos", "Shading position (%)"),
                this._t(
                    "editor.shade_pos_help",
                    "The position this blind takes in full sun. Empty = the room's value."
                ) +
          wHint,
                wGrab(
                    optionalNumber(
                        w.position,
                        (v) => {
                            w.position = v;
                            this._cfgEdited();
                        },
                        0,
                        100,
                        5,
                        wMirror
                    )
                )
            ),
            this._fieldRow(
                this._t("editor.shade_vent", "Ventilation position (%)"),
                this._t(
                    "editor.shade_vent_help",
                    "The position while the window is being ventilated. Empty = the room's ventilation position."
                ) +
          wHint,
                wGrab(
                    optionalNumber(
                        w.vent_position,
                        (v) => {
                            w.vent_position = v;
                            this._cfgEdited();
                        },
                        0,
                        100,
                        5,
                        wMirror
                    )
                )
            ),
            this._fieldRow(
                this._t("editor.shade_min", "Never more open than (%)"),
                this._t(
                    "editor.shade_min_help",
                    "The blind never opens beyond this value — applies to sun shading, night rest and rules alike."
                ) +
          wHint,
                wGrab(
                    optionalNumber(
                        w.pos_min,
                        (v) => {
                            w.pos_min = v ?? 0;
                            this._cfgEdited();
                        },
                        0,
                        100,
                        5,
                        wMirror
                    )
                )
            ),
            this._fieldRow(
                this._t("editor.shade_max", "Never more closed than (%)"),
                this._t(
                    "editor.shade_max_help",
                    "The blind never closes beyond this value — applies to sun shading, night rest and rules alike."
                ) +
          wHint,
                wGrab(
                    optionalNumber(
                        w.pos_max,
                        (v) => {
                            w.pos_max = v ?? 100;
                            this._cfgEdited();
                        },
                        0,
                        100,
                        5,
                        wMirror
                    )
                )
            ),
            this._fieldRow(
                this._t("editor.shade_id", "Window id"),
                this._t(
                    "editor.shade_id_help",
                    "The technical name of this window (for automations, for example). Normally nothing is changed here."
                ),
                textInput(w.id, (v) => {
                    w.id = v;
                    this._cfgEdited();
                }, "west")
            )
        );
        extras.appendChild(extrasBody);
        parts.push(extras);
        return parts;
    }

    // the row's small dial: a live reading of the opening's face. It is
    // built in one place so the dialog can hand it a fresh one whenever
    // the big dial moved the face it shows
    _miniCompass(w, dirRead) {
        const mini = miniCompass(this._hass, {
            azimuth: w.azimuth,
            sector: w.sector ?? 90,
            t: (key, fb) => this._t(key, fb),
            onclick: () => this._azimuthDialog(w, dirRead, mini),
        });
        return mini;
    }

    // compass dialog shared by the inline dial and the Change button
    _azimuthDialog(w, dirRead, mini) {
        sunDialog(this._hass, {
            kind: "azimuth",
            current: [w.azimuth - w.sector / 2, w.azimuth + w.sector / 2],
            t: (key, fb) => this._t(key, fb),
            onApply: (result) => {
                const az = this._azimuthFromSector(result);
                if (!az) return;
                w.azimuth = az.azimuth;
                w.sector = az.sector;
                if (dirRead) dirRead.textContent = this._dirReading(w.azimuth, w.sector);
                if (mini) {
                    // the little dial shows the very face the big one just set —
                    // build it anew and hand it the old one's place; it used to
                    // keep pointing at the previous direction, because the sheet
                    // that carries it is no part of the page render below
                    mini.replaceWith(this._miniCompass(w, dirRead));
                }
                this._cfgDirty();
                this._render(); // redraw the inline wedge around the new reading
            },
        });
    }

    // plain-language verdict: where the sun stands and whether this glass
    // is in it right now (D-2026-51)
    _sunNowText(w) {
        const s = this._hass?.states?.["sun.sun"];
        const a = s && s.attributes;
        const elv = a ? Number(a.elevation) : NaN;
        const az = a ? Number(a.azimuth) : NaN;
        if (Number.isNaN(elv) || Number.isNaN(az))
            return this._t("editor.sun_none", "No sun position available");
        if (elv <= 0) return this._t("editor.sun_down", "Sun below the horizon");
        const off = Math.abs(((az - w.azimuth + 540) % 360) - 180);
        const lo = w.elev_min ?? 0;
        const hi = w.elev_max ?? 90;
        const here = off <= (w.sector ?? 90) / 2 && elv >= lo && elv <= hi;
        return (
            `${Math.round(elv)}° · ${this._t("editor.sun_az", "az")} ${Math.round(az)}° · ` +
      (here
          ? this._t("editor.sun_here", "directly sunlit")
          : this._t("editor.sun_away", "not directly sunlit"))
        );
    }
    _dirReading(azimuth, sector) {
        const name = directionOf(azimuth);
        return `${Math.round(azimuth)}° · ${this._t("editor.dir." + name, name)} · ±${Math.round(sector / 2)}°`;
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
                azimuth: Math.round(((((a + width / 2) % 360) + 360) % 360) * 10) / 10,
                sector: Math.min(180, width),
            };
        }
        return null;
    }

    // --------------------------------------------------------------- bounds --
    // One collapsible group per controller that this room switched on: what the
    // controller owns (zones, covers) plus the ranges it may move within.
    // One expandable block per controller (D-2026-78): every domain shows,
    // the header's power switch turns the controller on and off, and the
    // devices it drives sit inside it. New rooms start with all domains on.
    // a device the household explicitly told what it is shows up in that
    // controller's section even where its domain alone would not put it
    // (D-2026-102: a lamp on a plug, promoted to a light role or a zone)
    _promotedTo(domain, area, ent, meta) {
        if (domain === "shading") return false; // openings frame their own rows
        const conf = (area.entities || {})[ent.id];
        if (!conf || conf.role === "none") return false; // retired (D-2026-105)
        // Only the lamp ever drives a foreign domain (the promoted plug,
        // D-2026-104); every other controller's devices are listed by
        // their own domain. A role therefore joins a device list only
        // where that controller can drive the thing — a switch told to
        // sense parades no section, it informs from the facts shelf
        // (D-2026-110).
        if (domain !== "lighting") return false;
        if (conf.zone) return true;
        const spec = (meta.roles || {})[conf.role];
        return (
            !!spec &&
      (spec.domains || []).includes("lighting") &&
      ["light", "switch", "fan"].includes(ent.domain)
        );
    }
};
