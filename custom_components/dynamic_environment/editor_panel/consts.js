// Dynamic Environment editor — the stored keys and domain tables of the configuration (D-2026-26).
//
// Split mechanically from panel.js — no function body was rewritten.

export const COLLAPSE_KEY = "dynamic_environ…nded";
export const GROUPS_KEY = "dynamic_environ…oups";

// heading icons for the per-controller groups
export const DOMAIN_ICONS = {
    lighting: "mdi:lightbulb",
    shading: "mdi:blinds",
    heating: "mdi:thermostat",
    tasks: "mdi:broom",
    notifications: "mdi:bell-outline",
};

// which device domains live inside which controller section (D-2026-78);
// anything not listed here is a fact provider and lands in "Sensors &
// facts" — the same buckets the coordinator's auto-discovery fills.
// Lighting shows lamps only (D-2026-102): a plug or a blind's switch is
// not a lamp by domain — it joins the lighting by an explicit role.
export const DEVICE_DOMAINS = {
    lighting: ["light"],
    shading: ["cover"],
    heating: ["climate", "water_heater"],
    tasks: ["vacuum"],
    notifications: ["media_player", "notify"],
};
export const DEVICE_DOMAIN_SET = new Set(Object.values(DEVICE_DOMAINS).flat());

// what a floor with no cleaning settings of its own says (D-2026-94) —
// the editor's placeholders and the save hygiene both speak these values
export const FLOOR_DEFAULTS = {
    cleaner: "",
    cleaning_calendar: "",
    retry_min: 15,
    attempts: 3,
    ready_min: 3,
};
export const FLOOR_KEYS = Object.keys(FLOOR_DEFAULTS);

// what a room with no auto-night settings of its own says (D-2026-131) —
// the editor's placeholders and the save hygiene both speak these values
export const AREA_NIGHT_DEFAULTS = {
    sleep_confirm_min: 5,
    sleep_fallback_min: 30,
    sleep_release_min: 25,
};
