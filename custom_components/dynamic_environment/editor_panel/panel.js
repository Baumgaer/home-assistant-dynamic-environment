// Dynamic Environment — Environment editor panel (D-2026-26).
//
// Vanilla ES-module custom element, registered through panel_custom
// (webcomponent tag = panel url path). No build step, no dependencies.
//
// One page of pure configuration (the rules tab is gone — the engine's
// YAML rulesets stay untouched): a global card that applies to every
// room plus one collapsible card per room. Every room is visible at
// once; rooms are added and removed right here. Entities are picked
// with domain-filtered pickers, blinds come from the HA area (never
// re-assigned) and are aligned with the compass, people are configured
// on the room they sleep in — and every field explains itself inline.
//
// Talks to /api/dynamic_environment_editor; UI strings come from the
// integration translations (GET .../strings?lang=) so the editor
// follows the user's HA language; English is the source language.

import { el, icon, sunDialog, miniCompass, grabIcon } from "./compass.js";

// Native HA chrome wherever the frontend offers it: ha-icon renders every
// icon set the frontend knows — MDI, the FontAwesome webfonts and installed
// packs like "phu:" alike (24 px, currentColor) — and ha-menu-button is the
// real sidebar opener. The editor uses these elements rather than emoji or
// hand-drawn lookalikes, so every glyph ages with HA itself. icon() (from
// compass.js) turns any "<collection>:<name>" into the element; anything
// else stays plain text, which keeps every former call site working unchanged.

// What the native entity rows show: the entity's own icon when it has
// one, else the device class, else the domain fallback.
const DOMAIN_MDI = {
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
const DEVCLASS_MDI = {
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
const DEVICE_CLASS_BADGE = {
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
function entityIcon(hass, eid) {
    const attrs = hass?.states?.[eid]?.attributes;
    const own = attrs?.icon;
    if (typeof own === "string" && own.startsWith("mdi:")) return own;
    const domain = eid.split(".", 1)[0];
    const dc = attrs?.device_class;
    if (dc && (domain === "binary_sensor" || domain === "sensor") && DEVCLASS_MDI[dc])
        return DEVCLASS_MDI[dc];
    return DOMAIN_MDI[domain] || "mdi:puzzle-outline";
}

const STYLE = `
:host { display:block; padding:24px 16px; box-sizing:border-box; min-height:100%;
  color:var(--primary-text-color); background:var(--primary-background-color);
  font-family:var(--primary-font-stack, Roboto, sans-serif); }
* { box-sizing:border-box; }
.de-wrapper { max-width:920px; margin:0 auto; }
/* the header is HA's app header: sticky bar, native menu button, 18 px/500
   title in the header's own colours — like every native settings page */
.de-header { position:sticky; top:0; z-index:40; display:flex; align-items:center;
  gap:8px; min-height:56px; margin:-24px -16px 16px; padding:2px 16px 2px 4px;
  background:var(--app-header-background-color,var(--card-background-color));
  color:var(--app-header-text-color,var(--primary-text-color));
  box-shadow:0 2px 4px -1px rgba(0,0,0,.2), 0 4px 5px 0 rgba(0,0,0,.14),
    0 1px 10px 0 rgba(0,0,0,.12); }
.de-header ha-menu-button { flex:none; }
.de-headerIcon { width:24px; height:24px; flex:none; }
.de-headerTitle { font-size:18px; font-weight:500; letter-spacing:.1px; }
/* text fields — HA's filled input: tonal fill, ink and line from the
   --input-* theme tokens, primary underline on focus (like ha-textfield) */
select,input[type=text],input[type=number],input[type=time] {
  background-color:var(--input-fill-color,var(--secondary-background-color));
  color:var(--input-ink-color,var(--primary-text-color));
  border:none; border-bottom:1px solid var(--input-line-color,var(--secondary-text-color));
  border-radius:8px 8px 0 0; padding:11px 14px;
  font:inherit; min-height:44px; transition:box-shadow .15s ease; }
select:hover,input[type=text]:hover,input[type=number]:hover,input[type=time]:hover {
  box-shadow:0 1px 0 0 var(--primary-text-color); }
select:focus-visible,input:focus-visible { outline:none;
  box-shadow:inset 0 -2px 0 0 var(--primary-color); }
select { appearance:none; -webkit-appearance:none; padding-right:42px;
  background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='%235e5e5e'%3E%3Cpath d='M7.41 8.58 12 13.17l4.59-4.59L18 10l-6 6-6-6z'/%3E%3C/svg%3E");
  background-repeat:no-repeat; background-position:right 9px center; background-size:24px; }
input[type=text] { min-width:120px; }
/* buttons — HA's pill look: tonal default, filled primary, plain text;
   40 px tall, 999 px radius, 24 px icons in 44 px round icon buttons */
button { background:var(--secondary-background-color); color:var(--primary-text-color);
  border:none; border-radius:999px; padding:0 18px; min-height:40px;
  display:inline-flex; align-items:center; gap:8px;
  font:inherit; font-weight:500; letter-spacing:.1px; cursor:pointer;
  transition:box-shadow .15s ease, filter .15s ease; }
button:hover { box-shadow:inset 0 0 0 999px rgba(var(--primary-color-rgb,3,169,244),.07); }
button:focus-visible { outline:2px solid var(--primary-color); outline-offset:1px; }
button:disabled { opacity:.42; cursor:default; box-shadow:none; }
button .de-icon { width:20px; height:20px; flex:none; color:inherit; }
button.de-primary { background:var(--primary-color); color:var(--text-primary-color,#fff);
  box-shadow:0 1px 2px rgba(0,0,0,.22), 0 1px 3px rgba(0,0,0,.12); }
button.de-primary:hover { box-shadow:0 2px 4px rgba(0,0,0,.22), 0 3px 8px rgba(0,0,0,.14); }
button.de-danger { background:transparent; color:var(--error-color); }
button.de-danger:hover { box-shadow:inset 0 0 0 999px rgba(var(--error-color-rgb,219,68,55),.08); }
button.de-iconButton { min-height:44px; width:44px; padding:0; background:transparent;
  justify-content:center; }
button.de-iconButton .de-icon { width:24px; height:24px; color:var(--secondary-text-color); }
button.de-iconButton:hover { background:rgba(var(--primary-color-rgb,3,169,244),.08);
  box-shadow:none; }
button.de-text { background:transparent; color:var(--primary-color); padding:0 12px; }
button.de-text .de-icon { color:currentColor; }
button.de-text:hover { background:rgba(var(--primary-color-rgb,3,169,244),.08); box-shadow:none; }
.de-hint { font-size:.87em; color:var(--secondary-text-color); margin:0 0 14px; }
.de-status { padding:12px 16px; border-radius:12px; margin:12px 0; font-size:.9em;
  background:var(--secondary-background-color);
  box-shadow:0 1px 2px rgba(0,0,0,.12), 0 2px 6px rgba(0,0,0,.08); }
.de-status.errors { color:var(--error-color); }
.de-status.ok { color:var(--success-color,#4caf50); }
input[type=checkbox] { accent-color:var(--primary-color); }
input[type=radio] { accent-color:var(--primary-color); }

/* disclosure carets: a real 24 px MDI chevron, pointing left while
   collapsed — the size native expand controls use */
.de-caret { width:24px; height:24px; flex:none; color:var(--secondary-text-color);
  transition:transform .15s ease; transform:rotate(-90deg); }
details[open] > summary .de-caret { transform:none; }

/* automation-style expandables (D-2026-80): caret at the head's left,
   animated body behind an indent rule, power toggle and delete in the
   head — floors, rooms, domain sections and person cards all share
   this one idiom. Only the head is a visible card (border and fill);
   the body hangs under it from the left rule alone, flush right */
.de-exp { margin:10px 0; }
.de-expHead { display:flex; align-items:center; gap:10px; padding:13px 16px;
  cursor:pointer; user-select:none; background:var(--card-background-color);
  border:1px solid var(--divider-color); border-radius:var(--ha-card-border-radius,12px); }
/* the hover tint lies over the opaque card colour (D-2026-175): a
   pinned head that turns translucent on the cursor's pass would let
   the cards sliding past beneath it shine through as fake overlap */
.de-expHead:hover { background:linear-gradient(rgba(var(--primary-color-rgb,3,169,244),.04),rgba(var(--primary-color-rgb,3,169,244),.04)) var(--card-background-color); }
.de-expCaret { flex:none; width:24px; height:24px; color:var(--secondary-text-color);
  transition:transform .16s ease; transform:rotate(-90deg); }
.de-expOpen > .de-expHead .de-expCaret { transform:none; }
/* sticky heads (D-2026-175): like a file tree — the floor, room and
   controller head stays pinned under the panel header while its own
   card is on screen, so a long scroll never loses its place. Each
   level sticks a hand's width below the heads above it; --de-h1/
   --de-h2 carry the tallest real head of each level, measured whenever
   heads exist, so nothing depends on the head's exact box. Ranks
   descend with depth: a head that unsticks at its card's end slides
   under the heads above rather than smearing over them, and the next
   card's head takes its place. */
.de-sticky1, .de-sticky2, .de-sticky3 { position:sticky; }
/* the seam above a pinned head must not become a slit with the house
   flowing through it: every sticky head carries an apron of plain page
   background above itself, tall enough to reach whatever it sticks
   under - its senior's bottom edge or the panel header (the top 1 px
   hides behind them). At rest the apron is background colour on background
   colour - invisible, and it only ever lies over the card's own top
   margin. The +1px compensates the head's own top border (the
   containing block is the padding box), so the apron ends flush with
   the head's outer edge; its 2 px reach under the senior absorbs the
   independent device-pixel snapping of the two sticky layers mid
   scroll, which a 1 px tuck cannot on a phone (D-2026-175) */
.de-sticky1::before, .de-sticky2::before, .de-sticky3::before {
  content:""; position:absolute; left:-1px; right:-1px;
  bottom:calc(100% + 1px); height:10px;
  background:var(--primary-background-color); }
.de-sticky1 { top:64px; z-index:7; }
.de-sticky2 { top:calc(64px + var(--de-h1, 72px) + 8px); z-index:6; }
.de-sticky3 { top:calc(64px + var(--de-h1, 72px) + var(--de-h2, 72px) + 16px);
  z-index:5; }
.de-expHead .de-cardIcon { width:24px; height:24px; flex:none;
  color:var(--secondary-text-color); }
/* a person's avatar in a head — same footprint as the card icons */
.de-avatar { width:26px; height:26px; flex:none; border-radius:50%;
  object-fit:cover; background:var(--secondary-background-color); }
.de-expTitle { margin:0; font-size:1.04em; font-weight:500; flex:none;
  max-width:38%; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.de-expSummary { display:flex; align-items:center; gap:6px; flex:1; min-width:0;
  font-size:.84em; color:var(--secondary-text-color); overflow:hidden;
  white-space:nowrap; }
.de-expPower { flex:none; border:none; background:transparent; cursor:pointer;
  width:36px; height:36px; padding:0; border-radius:999px; display:inline-flex;
  align-items:center; justify-content:center; color:var(--secondary-text-color); }
.de-expPower.is-on { color:var(--primary-color); }
.de-expPower:hover { background:rgba(var(--primary-color-rgb,3,169,244),.08); }
.de-expDel { flex:none; }
/* the anim box clips only while its height animates (D-2026-80) —
   setOpen hides the overflow for the moment of the animation and
   removes it again. At rest it stays visible: an overflow:hidden
   ancestor would become the sticky heads' scroll container and undo
   their stickiness for every card nested inside (D-2026-175) */
.de-expBody { border-left:2px solid var(--divider-color);
  border-bottom:2px solid var(--divider-color); border-bottom-left-radius:10px;
  margin:2px 0 12px 16px; padding:2px 0 6px 10px; }
/* a switched-off card fades its head's content, not the head itself
   (D-2026-175) — the same opacity rule on the head would make pinned
   off-cards translucent against everything scrolling past */
.de-expOff > .de-expHead .de-expCaret,
.de-expOff > .de-expHead .de-cardIcon,
.de-expOff > .de-expHead .de-expSummary,
.de-expOff > .de-expHead .de-expPower,
.de-expOff > .de-expHead .de-expDel { opacity:.62; }
.de-expOff .de-expTitle { color:var(--secondary-text-color); }

/* device rows inside a domain section (D-2026-78): the whole row opens
   the settings sheet, only the checkbox opts the device out (D-2026-79) */
.de-devRow { display:flex; align-items:center; gap:10px; padding:7px 8px;
  border-radius:10px; cursor:pointer; }
.de-devRow:hover { background:rgba(var(--primary-color-rgb,3,169,244),.05); }
.de-devRow.de-entityOff { opacity:.55; cursor:default; }
.de-devRow.de-entityOff:hover { background:transparent; }
.de-devRow input[type="checkbox"] { flex:none; width:18px; height:18px; cursor:pointer; }
.de-devRow .de-ent-icon { width:24px; height:24px; flex:none;
  color:var(--secondary-text-color); }
.de-devRow .de-ent-label { flex:1; min-width:0; overflow:hidden; text-overflow:ellipsis;
  white-space:nowrap; }
.de-devRow .de-devChev { flex:none; color:var(--secondary-text-color); }

/* device settings sheet (D-2026-79): right drawer on desktop, bottom
   sheet with grabber on phones — the automation editor's editing popup */
.de-sheetScrim { position:fixed; inset:0; background:rgba(0,0,0,.45); z-index:1200;
  opacity:0; transition:opacity .18s ease; }
.de-sheetScrim.is-in { opacity:1; }
.de-sheet { position:fixed; z-index:1201; left:0; right:0; bottom:0; max-height:88vh;
  background:var(--card-background-color); color:var(--primary-text-color);
  border-radius:18px 18px 0 0; box-shadow:0 -6px 30px rgba(0,0,0,.35);
  display:flex; flex-direction:column; transform:translateY(102%);
  transition:transform .22s ease; }
.de-sheet.is-in { transform:none; }
.de-sheetGrab { flex:none; width:38px; height:4px; border-radius:2px;
  margin:8px auto 2px; background:var(--divider-color); }
.de-sheet .de-dialog-head { padding:8px 20px 6px; }
.de-sheetScroll { overflow:auto; overscroll-behavior:contain; padding:4px 20px 10px; flex:1; }
/* the sheet is narrow: stack the three-column field rows and let the
   cover-mode row wrap instead of overflowing */
.de-sheet .de-fieldRow { grid-template-columns:minmax(0,1fr); }
.de-sheet .de-fieldRow > label { padding-top:2px; }
.de-sheet .de-fieldRow .de-fieldHelp { padding-top:2px; }
.de-sheet .de-openMode { flex-wrap:wrap; row-gap:8px; }
.de-sheet .de-openCompass { flex-wrap:wrap; }
@media (min-width:1024px) {
  .de-sheet { top:0; right:0; bottom:0; left:auto; width:min(460px,92vw);
    max-height:none; border-radius:18px 0 0 18px; transform:translateX(102%);
    box-shadow:-8px 0 30px rgba(0,0,0,.28); }
  .de-sheetGrab { display:none; }
}

/* sections inside a card */
.de-section { padding:18px 0 12px; border-top:1px solid var(--divider-color); }
.de-expBody > .de-section:first-child { border-top:none; }
.de-sectionTitle { display:flex; align-items:center; gap:12px; font-weight:500;
  font-size:1.02em; margin-bottom:6px; }
.de-sectionTitle .de-cardIcon { width:24px; height:24px; flex:none;
  color:var(--secondary-text-color); }
.de-sectionHelp { font-size:.86em; color:var(--secondary-text-color); margin:0 0 10px;
  max-width:70ch; }

/* field rows: label | control | explanation */
.de-fieldRow { display:grid; grid-template-columns:200px minmax(0,340px) 1fr;
  gap:4px 16px; align-items:start; padding:8px 0; }
.de-fieldRow > label { padding-top:9px; }
/* base: a free-standing field help (e.g. below a checkbox row) */
.de-fieldHelp { font-size:.82em; color:var(--secondary-text-color); }
.de-fieldRow .de-fieldHelp { font-size:.82em; color:var(--secondary-text-color);
  padding-top:9px; }
.de-fieldRow.chipsRow { grid-template-columns:200px 1fr; }
/* full-width block field (label, control, help stacked) */
.de-blockField { padding:10px 0 4px; }
.de-blockField > label { display:block; }
.de-blockField .de-chips { margin:8px 0 4px; }
.de-blockField > .de-fieldHelp { font-size:.82em; color:var(--secondary-text-color); }
@media (max-width:760px) {
  :host { padding:16px 10px; }
  .de-header { margin:-16px -10px 14px; padding:2px 10px 2px 4px; }
  .de-fieldRow { grid-template-columns:1fr; gap:2px; }
  .de-fieldRow > label { padding-top:0; }
  .de-expTitle { max-width:44%; }
  .de-expBody { margin:2px 0 10px 12px; padding-left:8px; }
}
.de-row { display:flex; gap:8px; align-items:center; flex-wrap:wrap; }
.de-inputCell { display:flex; gap:6px; align-items:center; }
.de-unit { font-size:.85em; color:var(--secondary-text-color); }
.de-timeRow { display:flex; gap:6px; align-items:center; }
.de-neg { display:flex; gap:5px; align-items:center; font-size:.85em; }
.de-dayChip { display:inline-flex; gap:3px; align-items:center; font-size:.82em;
  opacity:.9; cursor:pointer; }
.de-dayChip input { margin:0; }

/* sub-cards (zones, sleepers, covers) — tonal surface, Material nesting */
.de-subCard { background:var(--secondary-background-color); border-radius:12px;
  padding:14px 16px; margin:12px 0; }
.de-subHead { display:flex; gap:8px; align-items:center; flex-wrap:wrap; row-gap:10px; }
.de-subHead strong { font-weight:500; }
.de-subHead input[type=text] { flex:1 1 150px; max-width:260px; }
.de-subHead .de-iconButton,
.de-row > .de-iconButton { margin-left:auto; }
/* the dialog adopt buttons (D-2026-164) sit inline, not as touch tiles;
   the direction chip keeps its own pill look */
button.de-grab:not(.de-chip) {
  display:inline-flex; align-items:center; background:transparent; border:none;
  color:inherit; cursor:pointer; min-height:36px; padding:0 6px; border-radius:8px;
}
button.de-grab:not(.de-chip):hover { background: rgba(var(--primary-color-rgb,3,169,244),.08); }
button.de-grab.de-iconButton { justify-content:center; }
/* a dormant adopt button (D-2026-167): shown so the feature is visible,
   greyed because the house has nothing to give right now — hover stays
   off, the explaining tooltip stays on */
button.de-grab:disabled { opacity:.38; cursor:default; box-shadow:none; }
button.de-grab:not(.de-chip):disabled:hover { background:transparent; }

/* collapsible controller groups (comfort ranges) */
.de-domainGroup { background:var(--secondary-background-color); border-radius:12px;
  padding:0 16px 10px; margin:12px 0; }
.de-domainGroup summary { cursor:pointer; font-weight:500; padding:14px 0 8px;
  list-style:none; display:flex; gap:10px; align-items:center; }
.de-domainGroup summary::-webkit-details-marker { display:none; }
.de-domainCount { font-size:.78em; font-weight:500; border-radius:999px; padding:2px 9px;
  background:rgba(var(--primary-color-rgb,3,169,244),.14); color:var(--primary-color); }

/* chips (domain toggles, entity lists) — Material filter chips */
.de-chips { display:flex; flex-wrap:wrap; gap:8px; }
.de-chips label { border:1px solid var(--divider-color); border-radius:999px;
  padding:7px 15px; font-size:.87em; font-weight:500; cursor:pointer; display:flex;
  gap:6px; align-items:center; background:var(--card-background-color);
  transition:background .15s ease, border-color .15s ease, color .15s ease; }
.de-chips label:hover { border-color:var(--primary-text-color); }
.de-chips label.isSet { background:var(--primary-color); color:var(--text-primary-color,#fff);
  border-color:transparent;
  box-shadow:0 1px 2px rgba(0,0,0,.2), 0 1px 3px rgba(0,0,0,.1); }
.de-chips input { display:none; }
.de-chip { font-size:.84em; padding:7px 14px; }
.de-chip-status { font-size:.75em; font-weight:500; border-radius:999px; padding:3px 9px;
  background:var(--secondary-background-color); color:var(--secondary-text-color);
  white-space:nowrap; }
.de-ent-chip { border-radius:999px; padding:5px 8px 5px 12px; font-size:.84em;
  display:inline-flex; align-items:center; gap:6px; min-width:0; max-width:100%;
  background:var(--secondary-background-color); }
.de-ent-chip .de-icon { width:18px; height:18px; flex:none; color:var(--secondary-text-color); }
.de-ent-label { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.de-ent-x { border:none; background:transparent; color:inherit; cursor:pointer;
  padding:0; width:20px; height:20px; flex:none; border-radius:999px;
  display:inline-flex; align-items:center; justify-content:center; }
.de-ent-x .de-icon { width:16px; height:16px; }
.de-ent-x:hover { background:rgba(0,0,0,.12); }

/* entity picker with domain-filtered suggestions — chips wrap, input shrinks */
.de-pick { position:relative; display:flex; flex-wrap:wrap; gap:6px;
  align-items:center; flex:0 1 360px; min-width:0; max-width:100%; }
.de-pick input { flex:1 1 130px; min-width:110px; }
.de-pick .de-pickClear { border:none; background:transparent; cursor:pointer;
  width:32px; height:32px; padding:0; flex:none; border-radius:999px;
  display:inline-flex; align-items:center; justify-content:center; }
.de-pick .de-pickClear:hover { background:rgba(var(--primary-color-rgb,3,169,244),.08); }
.de-pick .de-pickClear .de-icon { width:20px; height:20px; color:var(--secondary-text-color); }
.de-drop { position:absolute; top:calc(100% + 6px); left:0; right:0; z-index:60;
  background:var(--card-background-color); border-radius:14px;
  box-shadow:0 5px 5px -3px rgba(0,0,0,.2), 0 8px 10px 1px rgba(0,0,0,.14),
    0 3px 14px 2px rgba(0,0,0,.12);
  overflow:hidden auto; max-height:300px; }
.de-dropHead { display:flex; align-items:center; gap:6px; padding:8px 14px;
  font-size:.8em; color:var(--secondary-text-color); border-bottom:1px solid var(--divider-color);
  position:sticky; top:0; background:var(--card-background-color); }
.de-dropHead label { display:flex; gap:5px; align-items:center; cursor:pointer; }
.de-dropItem { padding:8px 14px; cursor:pointer; display:flex; align-items:center;
  gap:14px; min-height:48px; }
.de-dropItem:hover, .de-dropItem.is-active { background:var(--secondary-background-color); }
.de-dropItem .de-icon { width:24px; height:24px; flex:none;
  color:var(--secondary-text-color); }
.de-dropCol { display:flex; flex-direction:column; min-width:0; overflow:hidden; }
.de-dropItem .de-dropName { font-size:.92em; overflow:hidden; text-overflow:ellipsis;
  white-space:nowrap; }
.de-dropItem .de-dropId { font-size:.76em; color:var(--secondary-text-color);
  overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.de-dropEmpty { padding:12px 14px; font-size:.85em; color:var(--secondary-text-color); }
.de-pickState { font-size:.82em; color:var(--secondary-text-color); white-space:nowrap; }

/* shading rows */
.de-coverRow { display:flex; gap:12px; align-items:center; flex-wrap:wrap;
  background:var(--secondary-background-color); border-radius:12px;
  padding:12px 16px; margin:12px 0; }
.de-coverName { font-weight:500; min-width:140px; flex:1 1 160px; }
.de-coverSub { font-size:.78em; color:var(--secondary-text-color); font-weight:400; }
.de-coverRead { font-size:.82em; color:var(--secondary-text-color); }
/* opening rows (D-2026-51): the entity is the switch, sun and night are
   decided separately, the compass lives inline in the row */
.de-coverRow { flex-direction:column; align-items:stretch; gap:10px; }
.de-coverToggle { display:flex; gap:12px; align-items:center; cursor:pointer; }
.de-coverToggle > input[type=checkbox] { width:20px; height:20px; flex:none;
  accent-color:var(--primary-color); cursor:pointer; }
.de-openMode { display:flex; gap:20px; align-items:center; flex-wrap:wrap;
  font-size:.92em; }
.de-openKind { display:flex; gap:8px; align-items:center; margin-left:auto; }
/* blackout schedule (D-2026-60) */
.de-sched { display:flex; flex-direction:column; gap:6px; padding:8px 0 2px;
  border-top:1px solid rgba(127,127,127,.25); }
.de-sched .de-row { display:flex; gap:10px; align-items:center; flex-wrap:wrap; }
.de-sched input[type=time] { min-width:96px; }
/* times + trash travel together when a row wraps (mobile wake rows) —
   shrinkable so the pair never overflows a phone's card edge */
.de-timePair { display:inline-flex; gap:10px; align-items:center;
  margin-left:auto; min-width:0; }
.de-timePair input[type=time] { flex:0 1 auto; min-width:84px; }
.de-openCompass { display:flex; gap:16px; align-items:center; }
.de-openCompassCol { display:flex; flex-direction:column; gap:4px; min-width:0; }
.de-sunNow { font-size:.82em; color:var(--secondary-text-color); }
.de-mini-compass { flex:none; cursor:pointer; }
.de-mini-compass .de-plate { fill:rgba(127,127,127,.14); stroke:currentColor;
  stroke-opacity:.4; stroke-width:1.5; }
.de-mini-compass .de-tick, .de-mini-compass .de-tick-major {
  stroke:currentColor; stroke-opacity:.45; stroke-width:2; }
.de-mini-compass .de-tick-major { stroke-opacity:.75; }
.de-mini-compass .de-cardinal { font-size:17px; font-weight:600;
  fill:currentColor; fill-opacity:.8; }
.de-mini-compass .de-wedge { fill:var(--primary-color); fill-opacity:.25; }
.de-mini-compass .de-sun-path { fill:none; stroke:#f5a623; stroke-width:2.4;
  stroke-dasharray:4 4; opacity:.9; }
.de-mini-compass .de-sun { fill:#ffd54f; stroke:#b28704; stroke-width:1; }
@media (max-width:760px) {
  .de-openCompass { flex-direction:column; align-items:flex-start; }
  .de-openKind { margin-left:0; }
}
.de-extras { width:100%; font-size:.88em; }
.de-extras summary { cursor:pointer; color:var(--primary-color); font-size:.88em;
  font-weight:500; padding:4px 0; list-style:none;
  display:flex; align-items:center; gap:10px; }
.de-extras summary::-webkit-details-marker { display:none; }
/* the caret is a real ha-icon inside the summary */
.de-extrasBody { padding-top:8px; }

/* people */

/* footer */
.de-addRow { display:flex; gap:10px; align-items:center; flex-wrap:wrap; margin:6px 0 20px; }
/* mode script rows (D-2026-118): fixed-width mode select, the picker
   filling the line, delete at its end — every row starts its picker at
   the same pixel, so the list reads as one column */
.de-scriptRow { display:flex; gap:10px; align-items:center; flex-wrap:wrap; margin:6px 0; }
.de-scriptRow .de-pick { flex:1 1 240px; }
.de-scriptMode { flex:none; width:170px; min-width:170px; }
@media (max-width:560px) { .de-scriptMode { width:100%; } }
/* the gate rows live inside popups now — the sheet is their container,
   they need no frame of their own */
.de-gateRow { display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin:6px 0;
  padding:8px 0; }
.de-gateWord { font-size:.76em; text-transform:uppercase; letter-spacing:.05em; color:var(--secondary-text-color); }
.de-gateRow input[type=number] { width:64px; border:1px solid var(--divider-color); border-radius:8px;
  background:var(--card-background-color); color:var(--primary-text-color); padding:7px 8px; font:inherit; }
/* condition stacks (D-2026-111) — collapsible cards in the page,
   popups for the palette and the editing, stack cards inside */
.de-condList { display:flex; flex-direction:column; gap:6px; margin:6px 0 10px; }
.de-condEmpty { color:var(--secondary-text-color); font-style:italic; }
.de-condCard { margin:6px 0; }
.de-condLeaf .de-expCaret { visibility:hidden; }
.de-condKids { display:flex; flex-direction:column; }
.de-combo { display:inline-flex; }
.de-combo input { min-width:120px; }
/* the condition palette — the automation editor's target dialog: search,
   drill-down list with section bands, and the hint pane on wide screens
   only */
.de-sheetFixed { max-height:88vh; }
.de-condPick { display:flex; flex-direction:column; gap:10px; }
.de-condPickSearch { width:100%; border:1px solid var(--divider-color); border-radius:12px;
  background:var(--card-background-color); color:var(--primary-text-color);
  padding:10px 12px; font:inherit; }
.de-condCrumb { display:flex; align-items:center; gap:10px; font-size:.9em;
  color:var(--secondary-text-color); min-width:0; }
.de-condCrumb:empty { display:none; }
.de-condCrumb span { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.de-condPickCols { display:flex; gap:14px; align-items:flex-start; }
.de-condPickList { flex:1; min-width:0; display:flex; flex-direction:column;
  max-height:52vh; min-height:0; overflow-y:auto; -webkit-overflow-scrolling:touch;
  overscroll-behavior:contain; }
/* nothing inside the scrolling column may squeeze — a two-line row
   squashed to the button's 40px floor pokes its id into the next row */
.de-condPickList > * { flex:none; }
.de-condPickSection { display:flex; gap:8px; align-items:center; margin:10px 0 2px;
  padding:7px 10px; background:rgba(128,128,128,.13); border-radius:10px;
  font-weight:600; font-size:.85em; letter-spacing:.03em; }
.de-condPickSection .de-icon { width:18px; height:18px; flex:none;
  color:var(--secondary-text-color); }
.de-condPickSection:first-child { margin-top:0; }
.de-condPickFold { cursor:pointer; }
.de-condPickFold:hover { background:rgba(128,128,128,.22); }
.de-condPickCaret { margin-inline-start:auto; flex:none;
  color:var(--secondary-text-color); }
.de-condPickFoldBox { display:flex; flex-direction:column; gap:2px; }
.de-condScopeNote { width:100%; color:var(--secondary-text-color); font-size:.9em; }
.de-condPickPane { display:none; }
.de-condPickPaneHelp { color:var(--secondary-text-color); font-size:.9em; margin-top:6px; }
.de-condPickItem { display:flex; gap:12px; align-items:center; text-align:left; width:100%;
  background:none; border:none; color:inherit; font:inherit; cursor:pointer;
  padding:9px 6px 9px 22px; border-radius:10px; }
.de-condPickItem:hover { background:rgba(128,128,128,.1); }
.de-condPickChevron { margin-inline-start:auto; flex:none; color:var(--secondary-text-color); }
.de-condPickItemText { display:flex; flex-direction:column; gap:2px; flex:1; min-width:0; }
.de-condPickItemText strong { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.de-condPickItemText small { color:var(--secondary-text-color); overflow-wrap:anywhere; }
.de-condPickNone { padding:14px 6px; color:var(--secondary-text-color); font-style:italic; }
@media (min-width:1024px) {
  .de-sheetWide { width:min(880px,94vw); }
  .de-condPickPane { display:block; flex:0 0 240px; align-self:stretch;
    border-inline-start:1px solid var(--divider-color); padding-inline-start:14px;
    color:var(--secondary-text-color); font-size:.9em; }
}
.de-openingRow { display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin:6px 0; }
.de-overrideGroup { margin:10px 0 4px; }
.de-overrideGroup summary { cursor:pointer; font-size:.78em; text-transform:uppercase;
  letter-spacing:.06em; color:var(--secondary-text-color); padding:4px 0;
  display:flex; align-items:center; gap:10px; }
.de-overrideGroup summary::-webkit-details-marker { display:none; }

/* the save bar keeps its rank above the sticky heads (5-7) */
.de-footer { position:sticky; bottom:0; z-index:10;
  background:var(--primary-background-color);
  padding:12px 0 16px; display:flex; gap:8px; align-items:center; }
.de-dirty { font-size:.85em; color:var(--secondary-text-color); }

/* dialogs (compass) */
/* dialogs stack above the device sheet (1200/1201) — the compass and
   the sun-height picker open from inside a sheet and must be visible */
.de-overlay { position:fixed; inset:0; background:rgba(0,0,0,.45); z-index:1300;
  display:flex; align-items:center; justify-content:center; padding:16px; }
.de-dialog { background:var(--card-background-color); color:var(--primary-text-color);
  border-radius:16px; padding:18px 20px; max-width:760px; width:100%;
  max-height:92vh; overflow:auto; box-shadow:0 12px 40px rgba(0,0,0,.4);
  position:relative; }
.de-dialog-head h3 { margin:0 0 4px; }
.de-dialog-head small { color:var(--secondary-text-color); }
/* the close button belongs in the corner, not inline after the subtitle */
.de-dialog-head { display:grid; grid-template-columns:1fr auto; align-items:start; }
.de-dialog-head h3, .de-dialog-head small { grid-column:1; min-width:0; }
.de-dialog-head > .de-iconButton { grid-column:2; grid-row:1; }
.de-dialog-head > .de-headButtons { grid-column:2; grid-row:1; display:flex; gap:2px; }
.de-compass-row { display:flex; gap:16px; flex-wrap:wrap; margin-top:10px; }
.de-compass { width:320px; height:320px; flex:0 0 auto; touch-action:none; cursor:crosshair; }
.de-side { flex:1 1 260px; display:grid; gap:10px; align-content:start; }
.de-plate { fill:var(--secondary-background-color); stroke:var(--divider-color); }
.de-tick { stroke:var(--divider-color); stroke-width:1; }
.de-tick-major { stroke:var(--primary-text-color); stroke-width:1.4; }
.de-cardinal { fill:var(--primary-text-color); font-size:13px; font-weight:600; }
.de-sun-path { fill:none; stroke:#f9ab00; stroke-width:2.5; stroke-dasharray:4 3; }
.de-hour-dot { fill:#f9ab00; }
.de-wedge { fill:rgba(249,171,0,.18); stroke:none; }
.de-needle { stroke:var(--primary-color); stroke-width:3; }
.de-handle { fill:var(--primary-color); cursor:grab; }
.de-sun { fill:#ff9800; stroke:#fff59d; stroke-width:2; }
.de-sun-label { fill:var(--primary-text-color); font-size:11px; }
.de-info { font-size:.9em; min-height:44px; }
.de-presets { display:flex; flex-wrap:wrap; gap:6px; }
.de-radio { font-size:.85em; display:flex; gap:5px; align-items:center; }
.de-stepLabel { font-size:.85em; font-weight:500; margin-bottom:2px; }
.de-legend { font-size:.8em; color:var(--secondary-text-color); }
.de-dialog-footer { display:flex; justify-content:flex-end; gap:8px; margin-top:16px; }
.de-ok { background:var(--primary-color) !important; color:#fff !important;
  border-color:var(--primary-color) !important; }
.de-phone { display:flex; gap:8px; align-items:center; flex-wrap:wrap;
  border:1px dashed var(--divider-color); border-radius:10px; padding:6px 8px; }
.de-phone-needle { width:22px; height:22px; flex:none; color:var(--primary-color);
  transition:transform .15s ease-out; }
.de-phone-read { font-size:.85em; color:var(--secondary-text-color); }

/* persons and the "no floor" shelf build on the one .de-exp expandable */
.de-entityOff { opacity:.5; }
`;
if (!document.getElementById("de-editor-styleEl")) {
    const styleEl = document.createElement("style");
    styleEl.id = "de-editor-styleEl";
    styleEl.textContent = STYLE;
    document.head.appendChild(styleEl);
}

const COLLAPSE_KEY = "dynamic_environ…nded";
const GROUPS_KEY = "dynamic_environ…oups";

// heading icons for the per-controller groups
const DOMAIN_ICONS = {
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
const DEVICE_DOMAINS = {
    lighting: ["light"],
    shading: ["cover"],
    heating: ["climate", "water_heater"],
    tasks: ["vacuum"],
    notifications: ["media_player", "notify"],
};
const DEVICE_DOMAIN_SET = new Set(Object.values(DEVICE_DOMAINS).flat());

// what a floor with no cleaning settings of its own says (D-2026-94) —
// the editor's placeholders and the save hygiene both speak these values
const FLOOR_DEFAULTS = {
    cleaner: "",
    cleaning_calendar: "",
    retry_min: 15,
    attempts: 3,
    ready_min: 3,
};
const FLOOR_KEYS = Object.keys(FLOOR_DEFAULTS);

// what a room with no auto-night settings of its own says (D-2026-131) —
// the editor's placeholders and the save hygiene both speak these values
const AREA_NIGHT_DEFAULTS = {
    sleep_confirm_min: 5,
    sleep_fallback_min: 30,
    sleep_release_min: 25,
};

// ---------------------------------------------------------------------------
// The panel element
// ---------------------------------------------------------------------------
class DynamicEnvironmentEditor extends HTMLElement {
    constructor() {
        super();
        this._state = {
            strings: {},
            cfg: null, // {config, ha_areas, proposals, meta}
            cfgDirty: false,
            status: null, // {kind:'ok'|'error', text}
            expanded: readExpanded(),
            loaded: false,
        };
    }

    set hass(hass) {
        this._hass = hass;
        if (this._$headerMenu) this._$headerMenu.hass = hass;
        if (!this._gebaut) {
            this._gebaut = true;
            this._buildScaffold();
            this._start();
        }
    }

    get hass() {
        return this._hass;
    }

    // editor.<a>.<b> from the fetched translation catalogue, English fallback
    _t(path, fallback = "") {
        let node = this._state.strings;
        for (const part of path.split(".")) {
            if (node == null || typeof node !== "object") return fallback;
            node = node[part];
        }
        if (node == null || typeof node !== "string") return fallback;
        return node;
    }

    _tf(path, params, fallback = "") {
        let text = this._t(path, fallback);
        for (const [k, v] of Object.entries(params || {})) {
            text = text.replaceAll(`{${k}}`, String(v));
        }
        return text;
    }

    async _api(path, opts = {}) {
    // hass.callApi is the supported frontend transport: it signs every
    // request with a *current* token and refreshes it when needed. The
    // old raw fetch baked one Bearer header in and 401ed once the
    // token's hour passed (field report: "kein Login"); the first fix
    // tried hass.auth.asyncFetch, which the 2026 frontend no longer
    // exposes — it threw before any request went out ("Network error").
        let payload;
        if (typeof opts.body === "string") {
            try {
                payload = JSON.parse(opts.body);
            } catch {
                payload = undefined;
            }
        }
        try {
            const data = await this._hass.callApi(
                opts.method || "GET",
                `dynamic_environment_editor/${path}`,
                payload
            );
            return { ok: true, status: 200, data: data ?? {} };
        } catch (e) {
            const status = e?.statusCode ?? e?.status ?? 0;
            const data =
                e?.body && typeof e.body === "object" && e.body.message
                    ? { ...e.body }
                    : { message: e?.message || "Request failed." };
            if (status === 401) {
                data.message = "Session expired — reload the page to sign in again.";
            } else if (status === 403) {
                data.message = "Admin rights required for the editor.";
            }
            return { ok: false, status, data };
        }
    }

    async _start() {
        const lang = (this._hass.language || "en").slice(0, 2);
        const strings = await this._api(`strings?lang=${encodeURIComponent(lang)}`);
        if (strings.ok) this._state.strings = strings.data;
        this._$("panelTitle").textContent = this._t(
            "editor.title",
            "Environment editor"
        );
        this._state.loaded = true;
        this._render();
        this._ensureCfg();
        this._loadEntityAreas();
    }

    /// which area an entity stands in — the frontend's own registries when
    /// the panel was handed them, the fetched ones as a fallback (a custom
    /// panel does not subscribe to the entity registry by itself)
    _entityArea(eid) {
        const h = this._hass;
        const entry = h.entities?.entities?.[eid];
        if (entry) {
            if (entry.area_id) return entry.area_id;
            const dev = entry.device_id && h.devices?.[entry.device_id];
            return dev?.area_id ?? null;
        }
        return this._state.entityAreas?.[eid] ?? null;
    }

    /// the helper groups this house created (D-2026-125): they mirror its
    /// own decisions, so they are no device to wire and no entity to build
    /// a condition on — the pickers hide them by this id set (D-2026-135)
    _ownedSet() {
        return new Set(this._state.cfg?.owned_entities || []);
    }

    /// the registries the palette and the pickers live from: entity and
    /// device registry (areas, devices, labels per entity) and the label
    /// registry — a custom panel is handed none of them and fetches them
    /// itself over the frontend connection
    async _loadEntityAreas() {
        const z = this._state;
        if (z.registries || !this._hass.callWS) return;
        try {
            const [entries, devices, labels] = await Promise.all([
                this._hass.callWS({ type: "config/entity_registry/list" }),
                this._hass.callWS({ type: "config/device_registry/list" }),
                this._hass.callWS({ type: "config/label_registry/list" }).catch(() => []),
            ]);
            const devArea = {};
            const devName = {};
            for (const d of devices || []) {
                devArea[d.id] = d.area_id || "";
                devName[d.id] = d.name_by_user || d.name || d.id;
            }
            const areas = {};
            const devs = {};
            const labelsByEntity = {};
            for (const e of entries || []) {
                const a = e.area_id || devArea[e.device_id];
                if (a) areas[e.entity_id] = a;
                if (e.device_id) devs[e.entity_id] = e.device_id;
                if (Array.isArray(e.labels) && e.labels.length)
                    labelsByEntity[e.entity_id] = e.labels;
            }
            const labelReg = {};
            for (const l of labels || []) labelReg[l.label_id] = l;
            z.entityAreas = areas;
            z.entityDevices = devs;
            z.entityLabels = labelsByEntity;
            z.deviceAreas = devArea;
            z.deviceNames = devName;
            z.labelReg = labelReg;
        } catch {
            z.entityAreas = {}; // without a registry everything counts as homeless
        }
        z.registries = true;
    }

    async _ensureCfg() {
        if (this._state.cfg || this._state.cfgLoading) return;
        this._state.cfgLoading = true;
        const resp = await this._api("config");
        this._state.cfgLoading = false;
        if (!resp.ok) {
            this._showStatus({
                kind: "error",
                text:
                    resp.data?.message ||
          this._t("editor.err_config_load", "Failed to load the configuration."),
            });
            this._render();
            return;
        }
        const raw = resp.data.config;
        raw.areas = raw.areas || {};
        raw.global = raw.global || {};
        raw.graph = raw.graph || { edges: [] };
        this._state.cfg = resp.data;
        // first impression of the tree (round-7 wish): everything folded
        // until one has opened it — the memory keeps only the open ones
        let stored = null;
        try {
            stored = localStorage.getItem(COLLAPSE_KEY);
        } catch {
            stored = "[]"; // private mode — folded for this visit only
        }
        if (!stored) {
            this._state.expanded = new Set();
        }
        this._render();
    }

    // ----------------------------------------------------------------- UI ---
    _buildScaffold() {
        const shadow = this.attachShadow({ mode: "open" });
        const styleEl = document.createElement("style");
        styleEl.textContent = STYLE;
        shadow.appendChild(styleEl);
        const scaffold = document.createElement("div");
        scaffold.innerHTML = `<div class="de-header">
      <ha-menu-button></ha-menu-button>
      <ha-icon class="de-headerIcon" icon="mdi:weather-partly-cloudy"></ha-icon>
      <span class="de-headerTitle" id="panelTitle">Dynamic Environment</span>
    </div>
    <div class="de-wrapper">
      <div class="de-status" style="display:none"></div>
      <div class="de-content"></div>
      <div class="de-footer">
        <button class="de-primary" id="saveCfg" style="display:none">Save configuration</button>
        <span class="de-dirty"></span>
      </div>
    </div>`;
        shadow.appendChild(scaffold);
        this._$headerMenu = scaffold.querySelector("ha-menu-button");
        // the real HA sidebar opener: it shows itself exactly when the
        // sidebar is not docked (mobile, undocked desktop) — same as every
        // native panel header
        this._$headerMenu.hass = this._hass;
        this._$ = (id) => shadow.getElementById(id);
        this._$content = scaffold.querySelector(".de-content");
        this._$status = scaffold.querySelector(".de-status");
        this._$dirty = scaffold.querySelector(".de-dirty");
        this._$("saveCfg").addEventListener("click", () => this._saveConfig());
    }

    _showStatus(status) {
        this._state.status = status;
    }

    // Structural change: redraw everything (keep the user's scroll position —
    // the shadow root lives in the page scroller, so it survives anyway).
    _cfgDirty() {
        this._state.cfgDirty = true;
        this._render();
    }

    // Plain input edit: only the footer changes, the DOM stays put (a full
    // redraw would close <details> the user is typing in).
    _cfgEdited() {
        this._state.cfgDirty = true;
        this._renderFooter();
    }

    _renderFooter() {
        const z = this._state;
        this._$("saveCfg").style.display = z.cfgDirty || z.cfg ? "" : "none";
        this._$dirty.textContent = z.cfgDirty ? this._t("editor.cfg_dirty", "· unsaved settings") : "";
    }

    // collapsed state of the comfort-range groups (per room and controller)
    _groupCollapsed(id) {
        try {
            return new Set(JSON.parse(localStorage.getItem(GROUPS_KEY) || "[]")).has(id);
        } catch {
            return false;
        }
    }

    _setGroupCollapsed(id, collapsed) {
        let set;
        try {
            set = new Set(JSON.parse(localStorage.getItem(GROUPS_KEY) || "[]"));
        } catch {
            set = new Set();
        }
        if (collapsed) set.add(id);
        else set.delete(id);
        try {
            localStorage.setItem(GROUPS_KEY, JSON.stringify([...set]));
        } catch {
            /* private mode — collapse just won't persist */
        }
    }

    _render() {
        const z = this._state;
        if (z.status) {
            this._$status.style.display = "";
            this._$status.className = `de-status ${z.status.kind}`;
            this._$status.textContent = z.status.text;
        } else {
            this._$status.style.display = "none";
        }
        this._$("panelTitle").textContent = this._t("editor.title", "Environment editor");
        this._$("saveCfg").textContent = this._t("editor.save_config", "Save configuration");
        this._renderFooter();
        const content = this._$content;
        content.replaceChildren();
        if (!z.cfg) {
            content.appendChild(hint(this._t("editor.loading", "Loading configuration …")));
            return;
        }
        content.appendChild(this._globalSection());
        content.appendChild(
            sectionTitle("mdi:office-building", this._t("editor.floors", "Floors"))
        );
        content.appendChild(
            hint(this._t("editor.floors_help", "Rooms follow the floors assigned in Home Assistant (Settings → Areas, Labels & Floors). Each floor holds its floor-specific configuration — beginning with the shared cleaning — and the rooms on it."))
        );
        // floors group the rooms by their HA floor registry entry (D-2026-76);
        // every registry area is a room by default (D-2026-77) — rooms
        // without a floor wait in the "no floor" shelf below
        for (const a of z.cfg.ha_areas || []) this._areaEntry(a.id);
        const areas = z.cfg.config.areas;
        const floorOfArea = {};
        for (const a of z.cfg.ha_areas || []) floorOfArea[a.id] = a.floor_id;
        const floors = z.cfg.ha_floors || [];
        const placed = new Set();
        for (const f of floors) {
            const rooms = Object.keys(areas).filter((id) => floorOfArea[id] === f.id);
            rooms.forEach((id) => placed.add(id));
            content.appendChild(this._floorCard(f, rooms));
        }
        const rest = Object.keys(areas).filter((id) => !placed.has(id));
        if (rest.length) {
            const shelf = this._expandable("shelf:nofloor", {
                icon: "mdi:map-marker-question-outline",
                sticky: 1,
                title: this._t("editor.floor_none", "Rooms without a floor"),
                build: (body) => {
                    for (const areaId of rest) body.appendChild(this._roomCard(areaId));
                },
            });
            content.appendChild(shelf);
        }
        content.appendChild(this._personsSection());
        this._measureSticky();
    }

    // sticky heads stack by the real head heights (D-2026-175): every
    // card measures its own head onto itself, so the juniors inside it
    // stick to that card's head — a shelf's rooms stack by the plain
    // shelf head, a floor's by the full floor head — and the aprons
    // close exactly those seams too. Cards that are still folded build
    // lazily (offsetHeight 0) and get measured the moment they open.
    _measureSticky() {
        const content = this._$content;
        if (!content?.querySelectorAll) return;
        for (const [prop, sel] of [
            ["--de-h1", ".de-sticky1"],
            ["--de-h2", ".de-sticky2"],
        ]) {
            for (const head of content.querySelectorAll(sel)) {
                const h = head.offsetHeight;
                if (h && head.parentNode)
                    head.parentNode.style.setProperty(prop, `${h}px`);
            }
        }
    }

    async _saveConfig() {
        const raw = this._state.cfg?.config;
        if (!raw) return;
        // half-filled mode script / sleep gate rows never leave the browser
        // (D-2026-41, D-2026-42) — filtered on a copy so the editor keeps what
        // the user just typed
        const payload = structuredClone(raw);
        if (payload.global) {
            payload.global.mode_scripts = pruneScriptRows(payload.global.mode_scripts);
            payload.global.sleep_gate = pruneConds(payload.global.sleep_gate);
            // half-open floor rows never leave the browser (D-2026-76) — an
            // empty floor object only clutters entry.data; a floor counts as
            // set once anything deviates from the defaults (D-2026-94)
            const floors = {};
            for (const [fid, f] of Object.entries(payload.global.floors || {}))
                if (
                    f &&
          FLOOR_KEYS.some((k) => f[k] !== undefined && f[k] !== FLOOR_DEFAULTS[k])
                )
                    floors[fid] = f;
            payload.global.floors = floors;
        }
        for (const area of Object.values(payload.areas || {})) {
            if (Array.isArray(area.windows))
                area.windows = area.windows.filter((w) => w.cover || w.contact);
            // the room's own scripts and night gate ride the same prune (D-2026-111)
            if (area.mode_scripts !== undefined)
                area.mode_scripts = pruneScriptRows(area.mode_scripts);
            if (area.sleep_gate !== undefined)
                area.sleep_gate = pruneConds(area.sleep_gate);
        }
        // half-typed passages never leave the browser either (D-2026-171):
        // an edge needs its two rooms, and an empty watcher speaks null to
        // the schema instead of the empty string that refused the save
        if (payload.graph) payload.graph.edges = pruneEdges(payload.graph.edges);
        const resp = await this._api("config", {
            method: "POST",
            body: JSON.stringify(payload),
        });
        if (!resp.ok) {
            this._showStatus({
                kind: "error",
                text:
                    resp.data?.message || resp.data?.body?.message ||
          this._t("editor.save_failed", "Save failed."),
            });
            this._render();
            return;
        }
        this._state.cfgDirty = false;
        this._showStatus({ kind: "ok", text: this._t("editor.saved_reloading", "Saved — the integration is reloading.") });
        this._render();
        setTimeout(async () => {
            this._state.cfg = null;
            await this._ensureCfg();
            this._render();
        }, 1600);
    }

    _areaName(areaId) {
        const found = this._state.cfg?.ha_areas?.find((a) => a.id === areaId);
        return found ? found.name : areaId;
    }

    // ---------------------------------------------------------- collapsible --
    // the one expandable of the panel (D-2026-80) — built like the block
    // cards of the automation editor: caret at the head's left, click
    // anywhere to toggle with an animated height, body content indented
    // behind a rule, and a power toggle plus delete at the head's right.
    // Toggling never re-renders the panel; only power/delete actions do.
    _expandable(id, opts = {}) {
        const z = this._state;
        // sections start folded (round-7 wish) — only what one has opened
        // before comes back open
        const collapsed = !z.expanded.has(id);
        const off = !!opts.off;
        const root = el(
            "div",
            {
                class:
                    `de-exp ${opts.cls || ""}` +
          (collapsed || off ? "" : " de-expOpen") +
          (off ? " de-expOff" : ""),
            }
        );
        const head = el("div", { class: "de-expHead" });
        // sticky level (D-2026-175): floors and shelves pin at 1, rooms at
        // 2, controllers at 3 — only the house cards ask for it
        if (opts.sticky) head.classList.add(`de-sticky${opts.sticky}`);
        head.appendChild(icon("mdi:chevron-down", "de-expCaret"));
        // an iconNode (a person's avatar) wins over the plain icon name
        if (opts.iconNode) head.appendChild(opts.iconNode);
        else if (opts.icon) head.appendChild(icon(opts.icon, "de-cardIcon"));
        head.appendChild(el("h3", { class: "de-expTitle", text: opts.title || "" }));
        const sums = (opts.summary || []).filter(Boolean);
        // the summary always takes the flex space — power and delete sit
        // hard right even on a head with nothing to summarise
        const s = el("span", { class: "de-expSummary" });
        sums.forEach((x, i) => {
            if (i) s.appendChild(document.createTextNode("·"));
            s.appendChild(typeof x === "string" ? document.createTextNode(x) : x);
        });
        head.appendChild(s);
        if (opts.power) {
            const p = el("button", {
                class: "de-expPower" + (opts.power.on ? " is-on" : ""),
                title: opts.power.title,
            });
            p.appendChild(icon("mdi:power"));
            p.addEventListener("click", (ev) => {
                ev.stopPropagation();
                opts.power.onclick();
            });
            head.appendChild(p);
        }
        if (opts.remove) {
            const d = iconButton("mdi:delete-outline", () => opts.remove.onclick(), opts.remove.title);
            d.classList.add("de-expDel");
            d.addEventListener("click", (ev) => ev.stopPropagation());
            head.appendChild(d);
        }
        const anim = el("div", { class: "de-expAnim" });
        const body = el("div", { class: "de-expBody" });
        anim.appendChild(body);
        root.append(head, anim);
        root.body = body;
        // bodies build lazily (the heavy ones carry timers and mini-compasses):
        // a collapsed, switched-off block never builds its content
        root._built = false;
        const ensureBuilt = () => {
            if (root._built) return;
            root._built = true;
            if (opts.build) opts.build(body);
        };
        const isOpen = () => root.classList.contains("de-expOpen");
        const persist = () => {
            try {
                localStorage.setItem(COLLAPSE_KEY, JSON.stringify([...z.expanded]));
            } catch {
                /* private mode — collapse just won't persist */
            }
        };
        const animate = (from, to, done) => {
            if (typeof anim.animate !== "function") {
                done();
                return;
            }
            const a = anim.animate([{ height: from }, { height: to }], {
                duration: 160,
                easing: "ease",
            });
            if (a && a.finished) a.finished.then(done).catch(() => {});
            else done();
        };
        root.setOpen = (open) => {
            if (open) {
                z.expanded.add(id);
                root.classList.add("de-expOpen");
                anim.style.display = "";
                anim.style.overflow = "hidden";
                ensureBuilt();
                // the heads just built stack under the ones above them (D-2026-175)
                this._measureSticky();
                const h = anim.scrollHeight || 400;
                animate("0px", `${h}px`, () => {
                    if (anim.isConnected !== false) {
                        anim.style.height = "";
                        anim.style.overflow = "";
                    }
                });
            } else {
                z.expanded.delete(id);
                root.classList.remove("de-expOpen");
                anim.style.overflow = "hidden";
                animate(`${anim.offsetHeight || anim.scrollHeight || 400}px`, "0px", () => {
                    if (anim.isConnected !== false) {
                        anim.style.display = "none";
                        anim.style.height = "";
                        anim.style.overflow = "";
                    }
                });
            }
            persist();
        };
        head.addEventListener("click", () => {
            // a switched-off block opens again through its power toggle alone
            if (off) return;
            root.setOpen(!isOpen());
        });
        if (collapsed || off) anim.style.display = "none";
        else ensureBuilt();
        return root;
    }

    // global-card shorthand: same block without power/delete affordances.
    // The id names the card's rank (D-2026-175): house-wide cards
    // (`global.`) stick like a floor's head, the room's own cards
    // (`room:…`) like a controller's; everything else rides along
    // unfastened.
    _card(id, iconName, title, summaryEls = []) {
        return this._expandable(id, {
            icon: iconName,
            title,
            summary: summaryEls,
            sticky: id.startsWith("global.") ? 1 : id.startsWith("room:") ? 3 : undefined,
        });
    }

    // every HA area is a room (D-2026-77): the editor materialises the
    // default room the moment anything in it is touched — every domain
    // on, every device in; the room's power switch is the opt-out
    _areaEntry(areaId) {
        const raw = this._state.cfg.config;
        if (!raw.areas[areaId]) {
            const domains = {};
            for (const d of this._state.cfg.meta.domains) domains[d] = true;
            raw.areas[areaId] = {
                class: "inhabited",
                enabled: true,
                domains,
                membership: [],
                roles: {},
                windows: [],
                entities: {},
                opt_out: [],
                bounds: {},
            };
        }
        raw.areas[areaId].domains = raw.areas[areaId].domains || {};
        return raw.areas[areaId];
    }

    _section(icon, title, help = "") {
        const box = document.createElement("div");
        box.className = "de-section";
        box.appendChild(sectionTitle(icon, title));
        if (help) box.appendChild(el("p", { class: "de-sectionHelp", text: help }));
        return box;
    }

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

    // device settings sheet (D-2026-79): right drawer on desktop, bottom
    // sheet with grabber on phones. Editing is live (automation-editor
    // doctrine): closing — Done, scrim, Escape or a downward swipe —
    // keeps everything, and the head's discard button rewinds the sheet
    // to its state at open before closing (opts.onDiscard)
    _sheet(title, subtitle, bodyEl, onClose, opts = {}) {
        const scrim = el("div", { class: "de-sheetScrim" });
        // wide sheets are the desktop variant of the palette dialogs —
        // on phones the sheet stays the full-width bottom drawer it is;
        // fixed sheets keep their height, so tab changes never shove the
        // buttons out from under a thumb
        const sheet = el("div", {
            class:
                "de-sheet" +
        (opts.wide ? " de-sheetWide" : "") +
        (opts.fixed ? " de-sheetFixed" : ""),
            role: "dialog",
            "aria-modal": "true",
        });
        sheet.appendChild(el("div", { class: "de-sheetGrab" }));
        const head = el("div", { class: "de-dialog-head" });
        head.append(
            el("h3", { text: title }),
            el("small", { text: subtitle })
        );
        let closed = false;
        const close = () => {
            if (closed) return;
            closed = true;
            document.removeEventListener("keydown", onKey);
            scrim.classList.remove("is-in");
            sheet.classList.remove("is-in");
            const drop = () => {
                scrim.remove();
                sheet.remove();
            };
            if (typeof sheet.animate === "function") {
                const a = sheet.animate([], { duration: 200 });
                if (a && a.finished) a.finished.then(drop).catch(drop);
                else setTimeout(drop, 220);
            } else drop();
            if (onClose) onClose();
        };
        const onKey = (ev) => {
            if (ev.key === "Escape") close();
        };
        document.addEventListener("keydown", onKey);
        if (opts.onDiscard) {
            const headButtons = el("div", { class: "de-headButtons" });
            headButtons.appendChild(
                iconButton(
                    "mdi:close-circle-outline",
                    () => {
                        opts.onDiscard();
                        close();
                    },
                    opts.discardTitle ||
            this._t("editor.sheet_discard", "Discard the changes made here")
                )
            );
            headButtons.appendChild(
                iconButton("mdi:close", close, this._t("editor.close", "Close"))
            );
            head.appendChild(headButtons);
        } else {
            head.appendChild(iconButton("mdi:close", close, this._t("editor.close", "Close")));
        }
        const scroll = el("div", { class: "de-sheetScroll" }, bodyEl);
        // no footer: closing (X, scrim, Escape, swipe) is the accepting
        // gesture — the head's discard button is the way back
        sheet.append(head, scroll);
        scrim.addEventListener("pointerdown", (ev) => {
            if (ev.target === scrim) close();
        });
        // swipe down closes the bottom sheet once nothing the finger
        // touched can scroll up any further — inner lists (the palette's!)
        // keep their own scrolls, the phone muscle memory the desktop
        // drawer does not need
        const canScrollUp = (node) => {
            while (node && node !== sheet) {
                if (node.scrollTop > 0) return true;
                node = node.parentElement;
            }
            return false;
        };
        let dragFrom = null;
        let dragDy = 0;
        sheet.addEventListener(
            "touchstart",
            (ev) => {
                if (
                    window.matchMedia("(min-width:1024px)").matches ||
          ev.touches.length !== 1 ||
          canScrollUp(ev.target)
                )
                    return;
                dragFrom = ev.touches[0].clientY;
                dragDy = 0;
                sheet.style.transition = "none";
            },
            { passive: true }
        );
        sheet.addEventListener(
            "touchmove",
            (ev) => {
                if (dragFrom === null) return;
                dragDy = Math.max(0, ev.touches[0].clientY - dragFrom);
                if (dragDy <= 0) return;
                ev.preventDefault(); // no page rubber band under the sheet
                sheet.style.transform = `translateY(${dragDy}px)`;
            },
            { passive: false }
        );
        const endDrag = () => {
            if (dragFrom === null) return;
            dragFrom = null;
            sheet.style.transition = "";
            sheet.style.transform = "";
            if (dragDy > 96) close();
        };
        sheet.addEventListener("touchend", endDrag);
        sheet.addEventListener("touchcancel", endDrag);
        document.body.append(scrim, sheet);
        requestAnimationFrame(() => {
            scrim.classList.add("is-in");
            sheet.classList.add("is-in");
        });
        return { close, sheet };
    }

    // small generic popup in the compass dialogs' visual language
    _dialog(title, subtitle, bodyEl, onClose) {
        const overlay = el("div", { class: "de-overlay" });
        const card = el("div", { class: "de-dialog" });
        const head = el("div", { class: "de-dialog-head" });
        head.append(
            el("h3", { text: title }),
            el("small", { text: subtitle })
        );
        let closed = false;
        const close = () => {
            if (closed) return;
            closed = true;
            document.removeEventListener("keydown", onKey);
            overlay.remove();
            if (onClose) onClose();
        };
        const onKey = (ev) => {
            if (ev.key === "Escape") close();
        };
        document.addEventListener("keydown", onKey);
        head.appendChild(iconButton("mdi:close", close, this._t("editor.close", "Close")));
        card.append(head, bodyEl);
        const footer = el("div", { class: "de-dialog-footer" });
        footer.appendChild(
            button(this._t("editor.done", "Done"), {
                class: "de-primary",
                onclick: close,
            })
        );
        card.appendChild(footer);
        overlay.appendChild(card);
        overlay.addEventListener("pointerdown", (ev) => {
            if (ev.target === overlay) close();
        });
        document.body.appendChild(overlay);
        return { close, overlay };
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

    // ---------------------------------------------------------- field bits --
    _fieldRow(label, help, control) {
        const row = document.createElement("div");
        row.className = "de-fieldRow";
        row.append(labelText(label), control);
        if (help) row.appendChild(el("div", { class: "de-fieldHelp", text: help }));
        return row;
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
}

// ---------------------------------------------------------------------------
// small DOM helpers
// ---------------------------------------------------------------------------
function readExpanded() {
    try {
        return new Set(JSON.parse(localStorage.getItem(COLLAPSE_KEY) || "[]"));
    } catch {
        return new Set();
    }
}

function dedupe(list) {
    return [...new Set(list.filter(Boolean))];
}

// Registry icons (rooms, floors): whatever the HA registry holds goes
// straight to ha-icon — MDI, the FA webfonts, installed packs ("phu:")
// and uploaded sets included. A bare name follows the HA convention of
// meaning MDI; only a missing icon falls back to the block's default.
function registryIcon(name) {
    if (typeof name !== "string") return null;
    const n = name.trim();
    if (!n) return null;
    return /^[a-z][a-z0-9-]*:/i.test(n) ? n : `mdi:${n}`;
}

function labelOf(hass, entityId) {
    if (!entityId) return "";
    const st = hass.states?.[entityId];
    return st?.attributes?.friendly_name || entityId.replaceAll("_", " ");
}

function allEntityIds(hass, domains, current) {
    const ids = Object.keys(hass.states || {}).filter((id) =>
        domains.includes(id.split(".", 1)[0])
    );
    if (current && !ids.includes(current)) ids.push(current);
    return ids.sort();
}

// Registry view of one HA area — used to auto-fill the shading rows.
// The integration's own fact entities (room devices since D-2026-27) are
// outputs — never candidates for configuration.
function isOwnEntity(entityId) {
    return entityId.includes(".dynamic_environment_");
}

function areaEntities(hass, areaId, prefixes, deviceClasses, owned) {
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

function normaliseZoneLight(light) {
    if (typeof light === "string") return { entity: light, type: "main" };
    return light;
}

function autoOpeningId(windows) {
    const used = new Set(windows.map((w) => w.id));
    let n = 1;
    while (used.has(`opening_${n}`)) n += 1;
    return `opening_${n}`;
}

function autoWindowId(cover, windows) {
    const base = cover.split(".", 2)[1].replaceAll(".", "_");
    let id = base;
    let n = 2;
    while (windows.some((w) => w.id === id)) id = `${base}_${n++}`;
    return id;
}

function directionOf(az) {
    const names = [
        "north", "northeast", "east", "southeast",
        "south", "southwest", "west", "northwest",
    ];
    return names[Math.round((((az % 360) + 360) % 360) / 45) % 8];
}

function fmtDeg(value) {
    if (value == null) return "…";
    return String(Math.round(value));
}

function toggleChip(text, on, onChange) {
    const label = document.createElement("label");
    label.className = on ? "isSet" : "";
    const input = document.createElement("input");
    input.type = "checkbox";
    input.checked = !!on;
    input.addEventListener("change", () => onChange(input.checked));
    label.append(input, document.createTextNode(text));
    return label;
}

function numberField(label, help, value, onChange, { min, max, step } = {}) {
    const row = document.createElement("div");
    row.className = "de-fieldRow";
    const input = document.createElement("input");
    input.type = "number";
    input.value = Number.isFinite(value) ? value : "";
    if (min !== undefined) input.min = min;
    if (max !== undefined) input.max = max;
    if (step !== undefined) input.step = step;
    input.addEventListener("change", () => {
        if (input.value === "") return;
        onChange(Number(input.value));
    });
    row.append(labelText(label), input);
    if (help) row.appendChild(el("div", { class: "de-fieldHelp", text: help }));
    return row;
}

function tempToDisplay(v, kind, unit) {
    // D-2026-101: the config stores Celsius; the field speaks the
    // instance's unit system. Deltas are differences — they scale, they
    // never shift (a 2 °C setback is 3.6 °F, not 35.6 °F).
    if (unit === "°F") return Number((kind === "delta" ? v * 1.8 : v * 1.8 + 32).toFixed(2));
    if (unit === "K") return Number((kind === "delta" ? v : v + 273.15).toFixed(2));
    return v;
}

function tempToStored(v, kind, unit) {
    if (unit === "°F") return Number((kind === "delta" ? v / 1.8 : (v - 32) / 1.8).toFixed(2));
    if (unit === "K") return Number((kind === "delta" ? v : v - 273.15).toFixed(2));
    return v;
}

function optionalNumber(value, onChange, min, max, step, mirror) {
    // mirror: the field shows the dashboard's counting (opening degrees)
    // while the config stores closing degrees (D-2026-100)
    const show = (v) => (mirror && v != null ? 100 - v : v);
    const input = document.createElement("input");
    input.type = "number";
    input.min = min;
    input.max = max;
    input.step = step;
    input.value = show(value) ?? "";
    input.addEventListener("change", () => {
        if (input.value === "") onChange(null);
        else {
            const v = Number(input.value);
            onChange(mirror ? 100 - v : v);
        }
    });
    return input;
}

function timeInput(value, onChange) {
    const input = document.createElement("input");
    input.type = "time";
    input.value = value || "";
    input.addEventListener("change", () => {
        if (input.value) onChange(input.value);
    });
    return input;
}

// the two bands every new person starts with — weekdays and the
// weekend, an hour of snooze grace each (D-2026-90, mirrors the
// model's default_wake_times)
function defaultWakeTimes() {
    return [
        { days: [0, 1, 2, 3, 4], start: "07:00", end: "08:00" },
        { days: [5, 6], start: "08:30", end: "09:30" },
    ];
}

function iconButton(text, onclick, titleEl = "") {
    const b = button(text, { onclick, class: "de-iconButton" });
    if (!onclick) {
        b.disabled = true;
        b.style.opacity = 0.35;
    }
    if (titleEl) b.title = titleEl;
    return b;
}
function hint(text) {
    const p = document.createElement("p");
    p.className = "de-hint";
    p.textContent = text;
    return p;
}

function sectionTitle(iconName, text) {
    const d = document.createElement("div");
    d.className = "de-sectionTitle";
    d.append(icon(iconName, "de-cardIcon"), document.createTextNode(text));
    return d;
}

function labelText(text) {
    const l = document.createElement("label");
    l.textContent = text;
    return l;
}

function button(text, { onclick, class: kls } = {}) {
    const b = document.createElement("button");
    // "mdi:<name>" — the native icon; "mdi:<name> label" — icon + label
    if (typeof text === "string" && text.startsWith("mdi:")) {
        const sp = text.indexOf(" ");
        const name = sp < 0 ? text : text.slice(0, sp);
        const rest = sp < 0 ? "" : text.slice(sp + 1);
        b.appendChild(icon(name));
        if (rest) b.appendChild(document.createTextNode(rest));
    } else {
        b.textContent = text;
    }
    if (kls) b.className = kls;
    if (onclick) b.addEventListener("click", onclick);
    return b;
}

function textInput(value, onChange, ph, dis) {
    const f = document.createElement("input");
    f.type = "text";
    f.value = value ?? "";
    f.placeholder = ph || "";
    f.disabled = !!dis;
    f.addEventListener("change", () => onChange(f.value));
    return f;
}

// half-filled condition nodes never leave the browser (D-2026-111) —
// the editor keeps what the user is typing, the payload only carries
// what could validate: leaves with their entity, groups with what
// survived inside them, time windows that actually say something
function condComplete(node) {
    if (!node || typeof node !== "object") return false;
    for (const g of ["and", "or", "not"])
        if (Array.isArray(node[g])) return node[g].some(condComplete);
    if (node.time) {
        const t = node.time;
        return !!(t.from || t.to || (t.days || []).length);
    }
    if (node.scope) {
        const wanted = node.is;
        return !!(node.scope.id && (Array.isArray(wanted) ? wanted.length : wanted));
    }
    if (node.is !== undefined || node.state !== undefined) {
        const wanted = node.is ?? node.state;
        return !!(node.entity && (Array.isArray(wanted) ? wanted.length : wanted));
    }
    return !!(
        node.entity &&
    node.op &&
    node.value !== "" &&
    node.value !== undefined &&
    node.value !== null
    );
}

// a passage is one once it joins two rooms; its watcher stays
// optional (D-2026-171) — an empty sensor field means "unwatched" and
// leaves as null, never as the empty string the schema refuses
function pruneEdges(edges) {
    return (edges || [])
        .filter((e) => (e.between || []).length >= 2)
        .map((e) => ({ ...e, sensor: e.sensor || null }));
}

function pruneConds(list) {
    const out = [];
    for (const node of list || []) {
        if (!condComplete(node)) continue;
        const group = ["and", "or", "not"].find((g) => Array.isArray(node[g]));
        if (group) {
            node[group] = pruneConds(node[group]);
            out.push(node);
            continue;
        }
        if (node.time) {
            const t = node.time;
            if (!t.from) delete t.from;
            if (!t.to) delete t.to;
            if (!(t.days || []).length) delete t.days;
            out.push(node);
            continue;
        }
        if (node.is !== undefined || node.state !== undefined) {
            out.push(node); // the legacy shape validates as the state leaf
            continue;
        }
        if (typeof node.value === "string" && /^-?\d+(\.\d+)?$/.test(node.value.trim()))
            node.value = Number(node.value); // numbers compare as numbers
        out.push(node);
    }
    return out;
}

/// mode-script rows (house and rooms alike): only whole rows ship, the
/// optional when condition pruned along with them (D-2026-111)
function pruneScriptRows(rows) {
    // one script per mode (D-2026-118): half-typed rows never leave the
    // browser, the retired when-condition is stripped, and a mode listed
    // twice collapses to its newest row — exactly the loader's rule
    const byMode = {};
    for (const s of rows || []) {
        if (!s.entity) continue;
        const { when, ...row } = s;
        byMode[s.mode] = row;
    }
    return Object.values(byMode);
}

function selectBox(opts, value, onChange, dis) {
    const sel = document.createElement("select");
    for (const o of opts) sel.appendChild(new Option(o.label ?? o.id, o.id));
    sel.value = value;
    sel.disabled = !!dis;
    sel.addEventListener("change", () => onChange(sel.value));
    return sel;
}

// test hook: the headless render check exercises the save prune against
// this exact code (D-2026-111) — a harness-only window, the browser's
// is never armed
if (typeof window !== "undefined" && window.__dePanel)
    Object.assign(window.__dePanel, {
        condComplete,
        pruneConds,
        pruneEdges,
        pruneScriptRows,
    });

customElements.define("dynamic-environment-editor", DynamicEnvironmentEditor);
