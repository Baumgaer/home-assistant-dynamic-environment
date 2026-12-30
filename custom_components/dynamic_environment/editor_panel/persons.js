// Dynamic Environment editor — people: the persons section and the per-person cards (D-2026-26).
//
// A feature mixin of the one custom element: panel.js folds all mixins back
// into DynamicEnvironmentEditor, so every `this` below is the live editor.
// Split mechanically from panel.js — no method body was rewritten.

import { el, icon } from "./compass.js";
import { labelOf, allEntityIds, defaultWakeTimes } from "./util.js";
import { numberField, timeInput, iconButton, hint, sectionTitle, button, textInput, selectBox } from "./controls.js";

export const PersonsMixin = (Base) => class extends Base {

    // ---------------------------------------------------------------- people --
    // Round-24 feedback: people belong to the house, not to a room card —
    // one full card per person below the floors, bedroom chosen right there.
    _personsSection() {
        const z = this._state;
        const g = z.cfg.config.global;
        g.persons = g.persons || [];
        const frag = document.createDocumentFragment();
        frag.appendChild(
            sectionTitle("mdi:account-group", this._t("editor.persons", "Persons"))
        );
        frag.appendChild(
            hint(
                this._t(
                    "editor.persons_help",
                    "The people the integration should take into account: their wake-up times, whether the morning should wake them gently, and which bed-side sensors belong to them. From this it derives bedroom blinds, morning heating and quiet behaviour while others are still asleep."
                )
            )
        );
        if (!g.persons.length) {
            frag.appendChild(
                hint(this._t("editor.persons_none", "No people configured yet."))
            );
        }
        for (const p of g.persons) frag.appendChild(this._personCard(p));
        const usedIds = new Set(g.persons.map((p) => p.person));
        const candidates = allEntityIds(this._hass, ["person"], null)
            .filter((eid) => !usedIds.has(eid))
            .map((eid) => ({ id: eid, label: labelOf(this._hass, eid) || eid }));
        if (candidates.length) {
            const sel = selectBox(candidates, candidates[0].id, () => {});
            sel.style.minWidth = "200px";
            frag.appendChild(
                el(
                    "div",
                    { class: "de-addRow" },
                    button("mdi:plus " + this._t("editor.add_person", "Add person"), {
                        class: "de-primary",
                        onclick: () => {
                            g.persons.push({
                                person: sel.value,
                                wake_times: defaultWakeTimes(),
                                bed_sides: [],
                                alarm: "",
                                bedroom: "",
                            });
                            this._cfgDirty();
                            this._render();
                        },
                    }),
                    sel
                )
            );
        }
        return frag;
    }

    // the person's own avatar when HA has one (Settings → People → photo) —
    // the person entity carries it as entity_picture, relative to the host
    _personAvatar(entityId) {
        const st = this._hass?.states?.[entityId];
        const pic = st?.attributes?.entity_picture;
        if (typeof pic !== "string" || !pic) return null;
        const img = document.createElement("img");
        img.className = "de-avatar";
        img.src = pic.startsWith("/") ? `${location.origin}${pic}` : pic;
        img.alt = "";
        img.addEventListener("error", () => img.remove(), { once: true });
        return img;
    }

    _personCard(p) {
        const z = this._state;
        const g = z.cfg.config.global;
        return this._expandable(`person:${p.person}`, {
            iconNode: this._personAvatar(p.person),
            icon: "mdi:account-outline",
            sticky: 1,
            title: labelOf(this._hass, p.person) || p.person,
            remove: {
                title: this._t("editor.delete_person", "Remove person"),
                onclick: () => {
                    // the trash removes the whole person entry — no empty shell
                    // lingers; the person entity can be added again any time
                    g.persons.splice(g.persons.indexOf(p), 1);
                    this._cfgDirty();
                    this._render();
                },
            },
            build: (body) => {
                body.appendChild(
                    this._fieldRow(
                        this._t("editor.sleeps_in", "Sleeps in"),
                        this._t(
                            "editor.sleeps_in_help",
                            "The room this person sleeps in. Blinds there stay closed until their wake-up time; afterwards the room gradually warms up."
                        ),
                        selectBox(
                            [
                                { id: "", label: this._t("editor.no_room_option", "no room") },
                                ...Object.keys(z.cfg.config.areas)
                                    .filter((a) => z.cfg.config.areas[a].enabled !== false)
                                    .map((a) => ({ id: a, label: this._areaName(a) })),
                            ],
                            p.bedroom || "",
                            (v) => {
                                p.bedroom = v;
                                this._cfgDirty();
                            }
                        )
                    )
                );

                // wake times (D-2026-90): this person's mornings — one band per
                // row with weekday chips and a from–to span. Before "from" the
                // night still rules, by "to" it is over whatever still lies there.
                if (!Array.isArray(p.wake_times) || !p.wake_times.length) {
                    p.wake_times = defaultWakeTimes();
                }
                const wakeBox = el("div", { class: "de-sched" });
                const dayName = (d) => {
                    try {
                        return new Intl.DateTimeFormat(this._hass?.language || "en", {
                            weekday: "short",
                        }).format(new Date(2026, 10, 2 + d)); // 2026-11-02 was a Monday
                    } catch {
                        return ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"][d];
                    }
                };
                const drawWakes = () => {
                    wakeBox.replaceChildren();
                    p.wake_times.forEach((wt, wi) => {
                        const row = el("div", { class: "de-row" });
                        for (let d = 0; d < 7; d++) {
                            const chip = el("label", { class: "de-dayChip" });
                            const cb = document.createElement("input");
                            cb.type = "checkbox";
                            cb.checked = wt.days.includes(d);
                            cb.addEventListener("change", () => {
                                const days = new Set(wt.days);
                                if (cb.checked) days.add(d);
                                else days.delete(d);
                                if (!days.size) {
                                    cb.checked = true; // a band with no day is no band
                                    return;
                                }
                                wt.days = [...days].sort((a, b) => a - b);
                                this._cfgDirty();
                            });
                            chip.append(cb, document.createTextNode(" " + dayName(d)));
                            row.appendChild(chip);
                        }
                        // HH:MM compares lexically — the band may never cross itself.
                        // times and the trash form one unit — on a phone the row wraps
                        // by chips, and the trash must stay level with its times
                        row.append(
                            el(
                                "span",
                                { class: "de-timePair" },
                                timeInput(wt.start, (v) => {
                                    wt.start = v;
                                    if (wt.end < v) wt.end = v;
                                    this._cfgDirty();
                                    drawWakes();
                                }),
                                el("span", { text: "–" }),
                                timeInput(wt.end, (v) => {
                                    wt.end = v;
                                    if (v < wt.start) wt.start = v;
                                    this._cfgDirty();
                                    drawWakes();
                                }),
                                iconButton(
                                    "mdi:trash-can-outline",
                                    () => {
                                        p.wake_times.splice(wi, 1);
                                        this._cfgDirty();
                                        drawWakes();
                                    },
                                    this._t("editor.wake_remove", "Remove wake time")
                                )
                            )
                        );
                        wakeBox.appendChild(row);
                    });
                    wakeBox.appendChild(
                        el(
                            "div",
                            { class: "de-addRow" },
                            button("mdi:plus " + this._t("editor.wake_add", "Add wake time"), {
                                onclick: () => {
                                    p.wake_times.push({
                                        days: [0, 1, 2, 3, 4],
                                        start: "07:00",
                                        end: "08:00",
                                    });
                                    this._cfgDirty();
                                    drawWakes();
                                },
                            })
                        )
                    );
                };
                drawWakes();
                const wakeSec = this._section(
                    "mdi:sun-clock",
                    this._t("editor.wake_times", "Wake times"),
                    this._t(
                        "editor.wake_times_help",
                        "When this person's night ends — one entry per weekday group, each with a start and end time. Before the start time the night continues; after the end time it is definitively over. An alarm that has rung or an empty bed end the night earlier. The room warms up towards the end time."
                    )
                );
                wakeSec.appendChild(wakeBox);
                body.appendChild(wakeSec);

                body.appendChild(
                    this._fieldRow(
                        this._t("editor.alarm", "Alarm clock"),
                        this._t("editor.alarm_help", "If the alarm clock is available as an entity in Home Assistant — for example an app alarm — state it here: as soon as it rings, the night ends: blinds open and the heating increases."),
                        this._entityPicker({
                            value: p.alarm || "",
                            domains: ["binary_sensor", "sensor", "switch", "input_boolean", "alarm_control_panel", "timer"],
                            areaId: p.bedroom,
                            ph: this._t("editor.pick_alarm_ph", "alarm sensor…"),
                            onChange: (v) => {
                                p.alarm = v;
                                this._cfgDirty();
                            },
                        })
                    )
                );

                body.appendChild(
                    numberField(
                        this._t("editor.alarm_snooze", "Alarm snooze (min)"),
                        this._t("editor.alarm_snooze_help", "How long a ringing alarm is respected before the morning begins: the night lasts for these minutes from the first ring — possibly past the wake-up time — so the blinds do not open at the first alarm signal. 0 ends the night immediately with the alarm."),
                        p.alarm_snooze_min ?? 0,
                        (v) => {
                            p.alarm_snooze_min = v;
                            this._cfgDirty();
                        },
                        { min: 0, max: 240, step: 5 }
                    )
                );

                const bedSec = this._section(
                    "mdi:bed-outline",
                    this._t("editor.bed_sides", "Bed sides"),
                    this._t("editor.bed_sides_help", "One occupancy sensor per bed half (for example under the mattress). This is how the integration recognises who is still asleep: if one person gets up, the room stays quiet and dim for the other.")
                );
                body.appendChild(bedSec);
                p.bed_sides = p.bed_sides || [];
                p.bed_sides.forEach((b, bi) => {
                    const row = document.createElement("div");
                    row.className = "de-row";
                    row.style.padding = "3px 0";
                    row.append(
                        this._entityPicker({
                            value: b.entity,
                            domains: ["binary_sensor", "sensor"],
                            areaId: p.bedroom,
                            ph: this._t("editor.pick_bed_ph", "bed occupancy sensor…"),
                            onChange: (v) => {
                                b.entity = v;
                                this._cfgDirty();
                            },
                        }),
                        textInput(b.name, (v) => {
                            b.name = v;
                            this._cfgEdited();
                        }, this._t("editor.bed_name_ph", "left")),
                        selectBox(
                            [
                                { id: "left", label: this._t("editor.bed_side_left", "left") },
                                { id: "right", label: this._t("editor.bed_side_right", "right") },
                            ],
                            b.side || "left",
                            (v) => {
                                b.side = v;
                                this._cfgDirty();
                            }
                        ),
                        iconButton("mdi:delete-outline", () => {
                            p.bed_sides.splice(bi, 1);
                            this._cfgDirty();
                        }, this._t("editor.delete", "Delete"))
                    );
                    bedSec.appendChild(row);
                });
                bedSec.appendChild(
                    button("mdi:plus " + this._t("editor.add_bed_side", "Add bed side"), {
                        class: "de-text",
                        onclick: () => {
                            p.bed_sides.push({
                                name: `side_${p.bed_sides.length + 1}`,
                                side: p.bed_sides.length ? "right" : "left",
                                entity: "",
                            });
                            this._cfgDirty();
                        },
                    })
                );
            },
        });
    }
};
