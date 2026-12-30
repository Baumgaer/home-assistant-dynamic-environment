// Dynamic Environment editor — small pure helpers over hass, areas and temperatures (D-2026-26).
//
// Split mechanically from panel.js — no function body was rewritten.

import { COLLAPSE_KEY } from "./consts.js";
export function readExpanded() {
    try {
        return new Set(JSON.parse(localStorage.getItem(COLLAPSE_KEY) || "[]"));
    } catch {
        return new Set();
    }
}

export function dedupe(list) {
    return [...new Set(list.filter(Boolean))];
}

export function labelOf(hass, entityId) {
    if (!entityId) return "";
    const st = hass.states?.[entityId];
    return st?.attributes?.friendly_name || entityId.replaceAll("_", " ");
}

export function allEntityIds(hass, domains, current) {
    const ids = Object.keys(hass.states || {}).filter((id) =>
        domains.includes(id.split(".", 1)[0])
    );
    if (current && !ids.includes(current)) ids.push(current);
    return ids.sort();
}

// Registry view of one HA area — used to auto-fill the shading rows.
// The integration's own fact entities (room devices since D-2026-27) are
// outputs — never candidates for configuration.
export function isOwnEntity(entityId) {
    return entityId.includes(".dynamic_environment_");
}

export function areaEntities(hass, areaId, prefixes, deviceClasses, owned) {
    const registry = hass.entities?.entities;
    if (!registry) return [];
    const areaOf = (info) =>
        info.area_id ?? (info.device_id && hass.devices?.[info.device_id]?.area_id) ?? null;
    const out = [];
    for (const [entityId, info] of Object.entries(registry)) {
        if (areaOf(info) !== areaId || info.disabled_by || isOwnEntity(entityId)) continue;
        if (owned?.has(entityId)) continue; // the house's own helper groups (D-2026-135)
        const prefixOk = !prefixes?.length || prefixes.includes(entityId.split(".", 1)[0]);
        if (!prefixOk) continue;
        if (deviceClasses?.length) {
            const dc = hass.states?.[entityId]?.attributes?.device_class;
            if (!deviceClasses.includes(dc)) continue;
        }
        out.push(entityId);
    }
    return out;
}

export function normaliseZoneLight(light) {
    if (typeof light === "string") return { entity: light, type: "main" };
    return light;
}

export function autoOpeningId(windows) {
    const used = new Set(windows.map((w) => w.id));
    let n = 1;
    while (used.has(`opening_${n}`)) n += 1;
    return `opening_${n}`;
}

export function autoWindowId(cover, windows) {
    const base = cover.split(".", 2)[1].replaceAll(".", "_");
    let id = base;
    let n = 2;
    while (windows.some((w) => w.id === id)) id = `${base}_${n++}`;
    return id;
}

export function directionOf(az) {
    const names = [
        "north", "northeast", "east", "southeast",
        "south", "southwest", "west", "northwest",
    ];
    return names[Math.round((((az % 360) + 360) % 360) / 45) % 8];
}

export function fmtDeg(value) {
    if (value == null) return "…";
    return String(Math.round(value));
}

export function tempToDisplay(v, kind, unit) {
    // D-2026-101: the config stores Celsius; the field speaks the
    // instance's unit system. Deltas are differences — they scale, they
    // never shift (a 2 °C setback is 3.6 °F, not 35.6 °F).
    if (unit === "°F") return Number((kind === "delta" ? v * 1.8 : v * 1.8 + 32).toFixed(2));
    if (unit === "K") return Number((kind === "delta" ? v : v + 273.15).toFixed(2));
    return v;
}

export function tempToStored(v, kind, unit) {
    if (unit === "°F") return Number((kind === "delta" ? v / 1.8 : (v - 32) / 1.8).toFixed(2));
    if (unit === "K") return Number((kind === "delta" ? v : v - 273.15).toFixed(2));
    return v;
}

// the two bands every new person starts with — weekdays and the
// weekend, an hour of snooze grace each (D-2026-90, mirrors the
// model's default_wake_times)
export function defaultWakeTimes() {
    return [
        { days: [0, 1, 2, 3, 4], start: "07:00", end: "08:00" },
        { days: [5, 6], start: "08:30", end: "09:30" },
    ];
}
