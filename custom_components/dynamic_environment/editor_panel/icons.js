// Dynamic Environment editor — entity and registry icon resolution (D-2026-26).
//
// Split mechanically from panel.js — no function body was rewritten.

import { icon } from "./compass.js";
import { button } from "./controls.js";
// Native HA chrome wherever the frontend offers it: ha-icon renders every
// icon set the frontend knows — MDI, the FontAwesome webfonts and installed
// packs like "phu:" alike (24 px, currentColor) — and ha-menu-button is the
// real sidebar opener. The editor uses these elements rather than emoji or
// hand-drawn lookalikes, so every glyph ages with HA itself. icon() (from
// compass.js) turns any "<collection>:<name>" into the element; anything
// else stays plain text, which keeps every former call site working unchanged.

// What the native entity rows show: the entity's own icon when it has
// one, else the device class, else the domain fallback.
export const DOMAIN_MDI = {
    alarm_control_panel: "mdi:shield-home-outline",
    automation: "mdi:robot",
    binary_sensor: "mdi:checkbox-blank-circle-outline",
    button: "mdi:gesture-tap-button",
    climate: "mdi:thermostat",
    cover: "mdi:window-shutter",
    fan: "mdi:fan",
    humidifier: "mdi:air-humidifier",
    input_boolean: "mdi:toggle-switch-outline",
    input_number: "mdi:ray-vertex",
    input_select: "mdi:format-list-bulleted",
    light: "mdi:lightbulb",
    lock: "mdi:lock",
    media_player: "mdi:speaker",
    number: "mdi:ray-vertex",
    person: "mdi:account",
    scene: "mdi:palette",
    script: "mdi:code-braces",
    select: "mdi:format-list-bulleted",
    sensor: "mdi:eye",
    switch: "mdi:toggle-switch-variant",
    timer: "mdi:timer-outline",
    vacuum: "mdi:robot-vacuum",
    weather: "mdi:weather-partly-cloudy",
};
export const DEVCLASS_MDI = {
    battery: "mdi:battery",
    door: "mdi:door-closed",
    garage_door: "mdi:garage",
    illuminance: "mdi:brightness-5",
    lock: "mdi:lock",
    motion: "mdi:motion-sensor",
    occupancy: "mdi:motion-sensor",
    opening: "mdi:door-open",
    occupancy_sensing: "mdi:account-question", // presence, HA 2025+ naming
    presence: "mdi:account-question",
    humidity: "mdi:water-percent",
    temperature: "mdi:thermometer",
    window: "mdi:window-closed-variant",
    power: "mdi:flash",
    energy: "mdi:lightning-bolt",
    pm25: "mdi:air-filter",
    pm10: "mdi:air-filter",
    aqi: "mdi:air-filter",
    carbon_dioxide: "mdi:molecule-co2",
    carbon_monoxide: "mdi:molecule-co",
    smoke: "mdi:smoke",
    gas: "mdi:gas-cylinder",
    moisture: "mdi:water",
    vibration: "mdi:vibrate",
    pressure: "mdi:gauge",
    wind_speed: "mdi:weather-windy",
    wind_direction: "mdi:compass-outline",
};
// one plain word per Home Assistant device class — what the thing IS in
// household terms, named the way Home Assistant names it (D-2026-108).
// Rows show this instead of leaking the English class key; each entry
// is the catalogue key with its English word as the fallback.
export const DEVICE_CLASS_BADGE = {
    // things that report open or shut
    window: ["contact", "contact"],
    door: ["contact", "contact"],
    opening: ["contact", "contact"],
    garage_door: ["contact", "contact"],
    gate: ["contact", "contact"],
    lock: ["contact", "contact"],
    // things that sense people
    motion: ["motion", "motion sensor"],
    occupancy: ["motion", "motion sensor"],
    presence: ["motion", "motion sensor"],
    occupancy_sensing: ["motion", "motion sensor"],
    // living readings
    temperature: ["temperature", "temperature"],
    humidity: ["humidity", "humidity"],
    illuminance: ["brightness", "brightness"],
    pressure: ["pressure", "air pressure"],
    wind_speed: ["wind", "wind"],
    wind_direction: ["wind", "wind"],
    pm25: ["air", "air quality"],
    pm10: ["air", "air quality"],
    aqi: ["air", "air quality"],
    carbon_dioxide: ["air", "air quality"],
    volatile_organic_compounds: ["air", "air quality"],
    // energy
    power: ["power", "power"],
    energy: ["energy", "energy"],
    battery: ["battery", "battery"],
    // alarms
    smoke: ["smoke_alarm", "smoke alarm"],
    carbon_monoxide: ["co_alarm", "CO alarm"],
    gas: ["gas_alarm", "gas alarm"],
    moisture: ["water_alarm", "water alarm"],
};
export function entityIcon(hass, eid) {
    const attrs = hass?.states?.[eid]?.attributes;
    const own = attrs?.icon;
    if (typeof own === "string" && own.startsWith("mdi:")) return own;
    const domain = eid.split(".", 1)[0];
    const dc = attrs?.device_class;
    if (dc && (domain === "binary_sensor" || domain === "sensor") && DEVCLASS_MDI[dc])
        return DEVCLASS_MDI[dc];
    return DOMAIN_MDI[domain] || "mdi:puzzle-outline";
}


// Registry icons (rooms, floors): whatever the HA registry holds goes
// straight to ha-icon — MDI, the FA webfonts, installed packs ("phu:")
// and uploaded sets included. A bare name follows the HA convention of
// meaning MDI; only a missing icon falls back to the block's default.
export function registryIcon(name) {
    if (typeof name !== "string") return null;
    const n = name.trim();
    if (!n) return null;
    return /^[a-z][a-z0-9-]*:/i.test(n) ? n : `mdi:${n}`;
}
