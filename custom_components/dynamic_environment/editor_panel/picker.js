// Dynamic Environment editor — the advanced section and the entity picker (D-2026-26).
//
// A feature mixin of the one custom element: panel.js folds all mixins back
// into DynamicEnvironmentEditor, so every `this` below is the live editor.
// Split mechanically from panel.js — no method body was rewritten.

import { el, icon } from "./compass.js";
import { entityIcon } from "./icons.js";
import { dedupe, labelOf, isOwnEntity } from "./util.js";
import { button } from "./controls.js";

export const PickerMixin = (Base) => class extends Base {

    // ------------------------------------------------------------- advanced --
    // Only roles that no enabled controller owns any more — configured
    // entities must stay visible even when their domain got switched off.
    _advancedSection(areaId, area) {
        const z = this._state;
        const meta = z.cfg.meta;
        const enabled = meta.domains.filter((d) => area.domains?.[d]);
        const orphans = Object.entries(meta.roles).filter(
            ([role, spec]) =>
                (area.roles?.[role] || []).length > 0 &&
        !spec.domains.some((d) => enabled.includes(d))
        );
        if (!orphans.length) return document.createDocumentFragment();
        const box = document.createElement("div");
        box.className = "de-section";
        const details = document.createElement("details");
        details.className = "de-domainGroup";
        const gid = `adv:${areaId}`;
        details.open = !this._groupCollapsed(gid);
        details.addEventListener("toggle", () => this._setGroupCollapsed(gid, !details.open));
        const summary = el("summary", {});
        summary.prepend(icon("mdi:chevron-down", "de-caret"));
        summary.appendChild(icon("mdi:wrench-outline", "de-cardIcon"));
        summary.appendChild(
            el("span", { text: this._t("editor.advanced", "Devices of disabled controllers") })
        );
        details.appendChild(summary);
        details.appendChild(
            el("p", {
                class: "de-sectionHelp",
                text: this._t(
                    "editor.advanced_help",
                    "These devices belong to controllers that are switched off for this room. The configuration is retained but inactive. Unneeded entries can be deleted."
                ),
            })
        );
        for (const [role, spec] of orphans)
            details.appendChild(this._roleRow(areaId, area, role, spec));
        box.appendChild(details);
        return box;
    }

    // --------------------------------------------------------- entity picker --
    // Domain-filtered combobox over the live entity registry: suggestions as
    // you type, friendly names first, "this room only" when an area is given.
    // Free text stays allowed — configured-but-unknown ids must remain visible.
    _entityPicker(opts) {
        const hass = this._hass;
        const wrap = document.createElement("div");
        wrap.className = "de-pick";
        const input = document.createElement("input");
        input.type = "text";
        input.placeholder = opts.ph || "entity_id …";
        const clear = el("button", { class: "de-pickClear", title: "×" });
        clear.appendChild(icon("mdi:close"));
        // where the entity is the condition itself, it is not clearable —
        // the whole condition is thrown away with its trash button instead
        const noClear = !!opts.noClear;
        clear.style.display = "none";
        const drop = document.createElement("div");
        drop.className = "de-drop";
        drop.style.display = "none";
        wrap.append(input, clear, drop);

        const multi = !!opts.multi;
        const values = multi ? (opts.value || []).filter(Boolean) : [opts.value].filter(Boolean);

        const areaOf = (eid) => this._entityArea(eid);
        const areaMatch = (eid) => !opts.areaId || areaOf(eid) === opts.areaId;
        // start with "this room only" when the room actually has candidates
        let roomOnly =
            !!opts.areaId &&
      Object.keys(hass.states || {}).some(
          (id) =>
              (!opts.domains?.length || opts.domains.includes(id.split(".", 1)[0])) &&
          areaOf(id) === opts.areaId
      );
        let query = "";
        let active = -1;
        let shown = [];

        const showValue = () => {
            if (multi) {
                input.value = "";
                clear.style.display = "none";
            } else if (values.length) {
                input.value = labelOf(hass, values[0]);
                clear.style.display = noClear ? "none" : "";
            } else {
                input.value = "";
                clear.style.display = "none";
            }
        };

        if (multi) {
            for (const eid of values) {
                const chipEl = document.createElement("span");
                chipEl.className = "de-ent-chip";
                chipEl.title = eid;
                chipEl.appendChild(icon(entityIcon(hass, eid)));
                chipEl.appendChild(
                    el("span", { class: "de-ent-label", text: labelOf(hass, eid) || eid })
                );
                const x = el("button", { class: "de-ent-x", title: eid });
                x.appendChild(icon("mdi:close"));
                x.addEventListener("click", () =>
                    opts.onChange(values.filter((e) => e !== eid))
                );
                chipEl.appendChild(x);
                wrap.insertBefore(chipEl, input);
            }
        }
        showValue();

        clear.addEventListener("click", () => opts.onChange(multi ? values : []));

        const candidates = () => {
            const owned = this._ownedSet();
            const registry = Object.keys(hass.entities?.entities || {});
            const ids = dedupe([...Object.keys(hass.states || {}), ...registry])
                .filter((id) => id.includes("."))
                .filter((id) => !isOwnEntity(id) && !owned.has(id))
                .filter((id) => !opts.domains?.length || opts.domains.includes(id.split(".", 1)[0]))
                .filter((id) => (roomOnly ? areaMatch(id) : true))
                .filter((id) => !multi || !values.includes(id));
            const q = query.trim().toLowerCase();
            const scored = ids.map((id) => {
                const name = (labelOf(hass, id) || "").toLowerCase();
                let score = -1;
                if (!q) score = 3;
                else if (id.toLowerCase() === q) score = 0;
                else if (name.startsWith(q)) score = 1;
                else if (id.toLowerCase().includes(q)) score = 2;
                else if (name.includes(q)) score = 3;
                // with an area context, same-room entities sort first anyway
                return { id, name, score, off: opts.areaId && !areaMatch(id) ? 1 : 0 };
            });
            return scored
                .filter((c) => c.score >= 0)
                .sort(
                    (a, b) =>
                        a.score - b.score ||
            a.off - b.off ||
            a.name.localeCompare(b.name)
                )
                .slice(0, 30);
        };

        const commit = (id) => {
            hide();
            if (!id) return;
            opts.onChange(multi ? [...values, id] : id);
        };

        const paint = () => {
            drop.replaceChildren();
            if (opts.areaId) {
                const head = el("div", { class: "de-dropHead" });
                const box = document.createElement("input");
                box.type = "checkbox";
                box.checked = roomOnly;
                box.addEventListener("change", () => {
                    roomOnly = box.checked;
                    paint();
                });
                head.append(
                    box,
                    document.createTextNode(this._t("editor.picker_this_room", "This room only"))
                );
                drop.appendChild(head);
            }
            shown = candidates();
            if (!shown.length) {
                drop.appendChild(
                    el("div", {
                        class: "de-dropEmpty",
                        text: this._t(
                            "editor.picker_none",
                            "Nothing found — an entity ID can also be entered directly."
                        ),
                    })
                );
            }
            shown.forEach((c, i) => {
                // native row language: icon left, primary name + secondary id
                const item = el(
                    "div",
                    { class: "de-dropItem" + (i === active ? " is-active" : "") },
                    icon(entityIcon(hass, c.id)),
                    el(
                        "span",
                        { class: "de-dropCol" },
                        el("span", { class: "de-dropName", text: c.name || c.id }),
                        el("span", { class: "de-dropId", text: c.id })
                    )
                );
                item.addEventListener("mousedown", (ev) => {
                    ev.preventDefault();
                    commit(c.id);
                });
                drop.appendChild(item);
            });
        };

        const open = () => {
            paint();
            drop.style.display = "";
        };
        const hide = () => {
            drop.style.display = "none";
            active = -1;
        };

        input.addEventListener("focus", open);
        input.addEventListener("input", () => {
            query = input.value;
            active = -1;
            open();
        });
        input.addEventListener("blur", () => setTimeout(hide, 120));
        input.addEventListener("keydown", (ev) => {
            if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
                ev.preventDefault();
                if (drop.style.display === "none") open();
                if (shown.length) {
                    active =
                        ev.key === "ArrowDown"
                            ? (active + 1) % shown.length
                            : (active - 1 + shown.length) % shown.length;
                    paint();
                }
            } else if (ev.key === "Enter") {
                ev.preventDefault();
                if (active >= 0 && shown[active]) commit(shown[active].id);
                else {
                    const raw = input.value.trim();
                    if (raw.includes(".")) commit(raw);
                    else if (shown.length) commit(shown[0].id);
                }
            } else if (ev.key === "Escape") {
                hide();
                showValue();
            }
        });
        return wrap;
    }
};
