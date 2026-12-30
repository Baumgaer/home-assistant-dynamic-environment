// Dynamic Environment editor — the panel stylesheet, injected once on import (D-2026-26).
//
// Split mechanically from panel.js — no function body was rewritten.

export const STYLE = `
:host { display:block; padding:24px 16px; box-sizing:border-box; min-height:100%;
  color:var(--primary-text-color); background:var(--primary-background-color);
  font-family:var(--primary-font-stack, Roboto, sans-serif); }
* { box-sizing:border-box; }
/* every hairline paints from the TEXT colour (MDC does the same) — a
   theme's own --divider-color may equal the page background (seen with
   "Atom One Dark"), and then borders, rails and strokes just vanish */
:root, :host { --de-line: color-mix(in srgb, var(--primary-text-color) 18%, transparent); }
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
  border:1px solid var(--de-line); border-radius:var(--ha-card-border-radius,12px); }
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
.de-expBody { border-left:2px solid var(--de-line);
  border-bottom:2px solid var(--de-line); border-bottom-left-radius:10px;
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
  margin:8px auto 2px; background:var(--de-line); }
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
.de-section { padding:18px 0 12px; border-top:1px solid var(--de-line); }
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
.de-chips label { border:1px solid var(--de-line); border-radius:999px;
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
  font-size:.8em; color:var(--secondary-text-color); border-bottom:1px solid var(--de-line);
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
.de-gateRow input[type=number] { width:64px; border:1px solid var(--de-line); border-radius:8px;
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
.de-condPickSearch { width:100%; border:1px solid var(--de-line); border-radius:12px;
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
    border-inline-start:1px solid var(--de-line); padding-inline-start:14px;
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
.de-plate { fill:var(--secondary-background-color); stroke:var(--de-line); }
.de-tick { stroke:var(--de-line); stroke-width:1; }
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
  border:1px dashed var(--de-line); border-radius:10px; padding:6px 8px; }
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
