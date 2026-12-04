<div align="center">

# 🏠 Dynamic Environment

**The rules engine for your whole house.** Lighting, shading, heating, cleaning
and notifications for Home Assistant — driven by a world model of
*facts → modes → rules → controllers* instead of a tree of template scripts.

[![CI][ci-shield]][ci-link]
[![HA 2026.10+][ha-shield]][hacs]
[![Tests: 110 passing][tests-shield]][tests-link]
[![License: MIT][mit-shield]][mit-link]

[![Download with HACS][hacs-btn]][hacs-repo]
[![Add integration][config-btn]][config-link]

</div>

> ⚠️ **Early development.** All functional phases P0–P6 of
> [docs/PLAN.md](docs/PLAN.md) are implemented — 110 tests green, an
> end-to-end smoke test against a live instance, and a point-for-point
> [legacy cross-check](docs/LEGACY-PARITY.md). It has not run in a real
> house yet; the HACS publication is still pending.

---

## Why another automation layer?

Because "50 YAML automations with global `input_*` helpers" stops scaling —
yours or yours-in-ten-years. Dynamic Environment keeps the *behaviour* you
know (presence lighting, circadian looks, shutter windows, eco heating) but
moves the *knowledge* into one inspectable model of your house:

| Instead of…                                   | you get…                                        |
| --------------------------------------------- | ----------------------------------------------- |
| hard-wired entity ids scattered over YAML     | typed **roles** per room (`main_light`, `blinds`, `thermostats`, …) |
| `input_boolean` note pads as state memory     | a **world model**: `occupied`, `lux`, modes, manual holds |
| timers that *are* your business logic         | **modes** (`Auto`, `Eco`, `Away`, `Sleep`, …) resolved house → room → transit |
| trigger spaghetti                             | **declarative rules** in validated YAML files    |
| "which rule fired?" black boxes               | diagnostics, repairs entries and per-area fact sensors |

## How it works

```mermaid
flowchart LR
    E[(Entity states)] --> F["Facts<br/>per area + house"]
    F --> M["Modes<br/>house → room → transit"]
    F --> R["Rules<br/>when / then / release"]
    M --> R
    R --> C["Domain controllers<br/>lighting · shading · heating<br/>cleaning · notifications"]
    M --> C
    C --> S["Service calls<br/>with override awareness"]

    classDef fact fill:#e8f0fe,stroke:#4285f4,color:#1a1a1a
    classDef mode fill:#fef7e0,stroke:#f9ab00,color:#1a1a1a
    classDef rule fill:#fce8e6,stroke:#ea4335,color:#1a1a1a
    classDef ctrl fill:#e6f4ea,stroke:#34a853,color:#1a1a1a
    class F fact
    class M mode
    class R rule
    class C ctrl
```

- **Facts** — normalized room/global sensors are the only language rules read.
- **Modes** are policy sets resolved on three levels; transit areas
  (`hallway`) derive their mode automatically from the rooms they connect.
- **Manual operation** holds *the device you touched* — that lamp, that
  blind, that thermostat stays exactly as you left it, while the
  automation keeps driving everything else. In rooms that measure
  presence the hold ends when the room is *seen* empty — and only for
  a holder the sensors actually noticed, never for someone they never
  saw; everywhere else a global **Hand control** window
  (`manual_release_h`, default 12 h) gives the device back to the
  house once no hand has been on it for that long, so even a room with
  no presence sensor is never locked out forever. You can always
  return it sooner with the `release_override` service (the natural
  long-press action on a dashboard button) — and any mode you pick by
  hand does it too, house-wide or per room (`Manual` excepted: there
  the house keeps its hands off). Handing a device back returns it to
  the automatic rhythm: the house re-asserts its current target — a
  blackout cover released into darkness closes again, a blind with no
  demand rises. Set the window to `0` to go back to
  hold-until-released — holds as well as manually selected modes
  survive restarts. The room's **Manual
  Override** binary sensor tells your dashboard who is steering: on
  while a hold or a timed override
  runs, and its
  `held_entities` attribute names exactly which devices a hand is on —
  e.g. a conditional badge on one blind's card via
  `{{ 'cover.living_room_blind' in state_attr('binary_sensor.dynamic_environment_living_room_manual_override', 'held_entities') }}`.
- **Domain controllers** know their mode, typed roles and the winning rule
  intent — each ships a config-driven *baseline* (presence light, night rest,
  reheat …) that user rules simply layer on top of.
- **Why did it do that?** Every room's **Diagnostics** sensor states the
  **Soll** it currently demands — "1 cover down · 2 lights off · heat
  17°" — and attributes a `should` ledger pairing each wanted state with
  what the device physically reports, next to the full reasoning:
  per-cover schedule triggers and blackout latch, sun demand and
  anti-thrash gates, the heating preset with its ladder reason, the
  cleaner's waiting reason, and each manual hold with the exact moment
  it returns to the house. **House Diagnostics** shows the raw sun, sky
  and mode facts, and per room which mode `Auto` currently resolves to
  with its Soll line. Quoting these two entities is all a bug report
  needs (D-2026-65, D-2026-68).

## House modes — one mode at a time, and how `Auto` decides

The house always runs **exactly one mode**. A mode is not a scene — no
fixed "evening lights on" script behind it. A mode changes *what the
controllers read*: which sensor values matter, which limits apply, how
far they may act. The same room at the same brightness looks different
under `Auto` than under `Sleep` because the controllers ask different
questions.

### Who sets the mode

Four sources may set the house mode, and only one of them is ever
heard — the first active source wins, everything below it is not even
consulted:

1. **The house mode select** (`select.dynamic_environment_house_mode`).
   As long as it reads `Auto`, control stays with the sources below.
   Any other value *pins* the house: pick `Eco` and Eco runs until you
   hand control back — even while the alarm is armed or it is the middle
   of the night. The special value `Manual` pins the freeze mode itself
   (see below).
2. **The alarm panel.** If you connect one, arming sets the mode
   directly: armed-away ⇒ `Away`, armed-home or armed-night ⇒ `Sleep`.
   Disarming hands control back to the sources below.
3. **Time profiles** (`time_profiles` on the house): entries of
   *from → to → mode*, evaluated top to bottom, the first window that
   contains "now" wins. This is how the evening hands the house to
   `Ambience` or the night to `Sleep` without you touching anything —
   e.g. `22:30 → 06:30 → Sleep`.
4. **Presence**, the floor under everything: someone is home ⇒ `Auto`,
   the house is empty ⇒ `Away`.

So on a normal evening your mode walk is `Auto → (time) Ambience →
(time) Sleep → (alarm, when you arm at night) Sleep` — and the
`sensor.dynamic_environment_house_mode_source` tells you *which* of
these four is currently driving, any time you wonder.

Two house-level settings shape that walk further:

- **Mode scripts** (`mode_scripts`): bind a script or scene to a mode
  and it runs whenever the house *enters* that mode — the source does
  not matter, so Auto walking into `Sleep` at 22:30 fires the same
  goodnight scene as picking it by hand. Leaving a mode never fires
  anything; re-entering it later does.
- **Sleep entry conditions** (`sleep_gate`): rows of *entity + state*
  that must clear before the night begins. While one holds — e.g. the
  bedroom speaker is still `playing` — a time- or alarm-driven switch
  into `Sleep` is deferred (the source sensor reads `gate`); the moment
  it clears, the house falls asleep normally. Choosing `Sleep` by hand
  always works — the gate delays automation, never you.

### Ranks — how rooms and hallways relate

Every mode has a **rank**: `Away` and `Sleep` at 0, `Eco` at 1, `Auto`
at 2, `Focus` at 3, `Ambience` at 4, `Party` at 5. Ranks exist for one
reason: **transit areas** (hallway, stairs) have no life of their own —
they run the *strongest* mode among the inhabited rooms they connect,
so the hallway is bright (`Auto`) while the living room parties, and
drops to `Sleep` when every inhabited room sleeps. Ties prefer the
house mode (no flickering between `Sleep` and `Away` at bedtime), and
rooms pinned to `Manual` are invisible to the derivation — their will
is opaque. Rooms themselves pick between `Follow house` (the default),
an explicit mode, and `Manual`.

### `Auto` — the baseline, step by step

`Auto` feels like magic because nobody programmed it. It is the mode
where each controller simply looks at the room right now — presence,
zones, brightness, the clock, who is asleep — and answers in order.
Here is that order, exactly as the controllers run it, with the default
bounds (every number is a per-room tunable in the editor):

**Lighting under `Auto`** answers in this order:

1. *Someone touched a light?* A hand on a switch **holds that lamp** —
   it keeps exactly what you set, while the automation keeps driving
   every other lamp in the room. The hold ends when the room empties or
   when you release the lamp (`dynamic_environment.release_override`).
2. *A user rule matches?* Rules are imperative and always win over the
   baseline look.
3. *Room empty* ⇒ everything off, immediately — and the next presence
   starts fresh.
4. *Consideration* — someone in a bed here has not had their wake time
   yet ⇒ **night lights only**, at ≤ 12 % — and never the main lights,
   whatever else is true.
5. *Transit room* ⇒ light the way **regardless of lux**: passing
   through always works, at 90 % of the circadian level.
6. *The lux band decides how hard to act:* at or above 100 lx the room
   is bright enough — stay off. Below 45 lx — go full circadian. In
   between the two, **hold**: don't switch on, don't switch off. (That
   dead band is why lights don't flicker around dusk.)
7. *Your band wraps the result:* whatever the curve and the band
   decide, the brightness lands between the **brightness floor** (30 %)
   and the **brightness ceiling** (100 %) — the room never glows dimmer
   or burns brighter than you allow.
8. *Zones aim the light.* Only the lamps of **occupied zones** get the
   circadian look; lamps in empty corners stay dark. Inactive lamps
   that are typed `ambient` (or aren't main lights) glow
   `ambient light distance` points **below the room's current level**,
   night-typed ones at ≤ 20 %. A room without zones is one big zone.

The circadian curve itself: from 06:00 to 12:00 brightness ramps 60 →
100 % and colour 1800 → 6000 K, then descends symmetrically until
21:30; before and after, the night floor 60 % @ 1800 K. `Auto` is also
the mode where shading acts — see below.

**Heating under `Auto`:** occupied ⇒ comfort — the **comfort
temperature** you set (default 21.0 °C, also the ceiling the automation
heats to; unset, it learns from your habits). Empty for less than
`eco_delay_min` (30) ⇒ *hold* whatever preset was active — a quick trip
to the shop costs nothing. Empty longer ⇒ `eco` preset (−2 K). And once
a return is *expected* — the person model says someone is due back
within the warm-up lead time — the room preheats back to comfort in
time. The lead time is the house's own **learned heat-up rate** (K/h,
measured from genuine eco→comfort ramps), floored at 45 min. A quick
cross-ventilation never touches the setpoint at all — the heating
waits `window_open_wait_min` before stepping back to eco and
`window_resume_wait_min` after closing before it heats again; open
doors count too. A manual thermostat action blocks the setback while
it lasts — and a thermostat you touched stays yours until the room
empties or you release it. In rooms where someone is sleeping, the
setback runs 1 K gentler — and where the night ended only on paper, it
holds on: while the bedroom's **wake-up window** still holds the blinds
down, the setback holds with them, and the room warms back up the
moment the alarm rings or the bed goes empty — waking up counts as
coming home (D-2026-61).

**Shading under `Auto`:** a cover moves only when the sun actually hits
its glass — its compass sector, a positive sun elevation — **and** the
weather positively reports sun (`sunny`/`partlycloudy`); an unknown or
missing weather entity never shades (D-2026-50). How far it closes
then scales with the *room's* brightness: open below 2000 lx, the
target position (40 %) above 20000 lx, proportional between. Without
an illuminance sensor only a plain `sunny` sky moves anything — a
hedged `partlycloudy` is no evidence of need when nothing measures the
room — and even then only to *half* the target: an unmeasured room is
shaded moderately, never fully closed (D-2026-54). While a
window is open every cover pins at the **ventilation position**
instead of grinding against it — and while a door is open they all go
fully open, because nobody gets shut in. All of that is decided in
**closing degrees** (100 % = fully shut) and converted per cover on the
way out (D-2026-66): Home Assistant covers count 0 % = closed, legacy
bridges count 0 % = open — the direction is learned from the end stops
a cover reports, stated per opening in the editor, or falls back to the
Home Assistant standard, and the room diagnostics sensor shows which
way each cover was read. Every opening then runs its
own **night schedule** (D-2026-60): *when it closes* — at dusk, when
it is properly dark, with the global night rest or at an exact time —
and *what opens it again*: dawn, morning light, the night rest ending
or an exact time; dusk → dawn are the defaults. "At dawn" is the
morning twilight itself — the blind climbs as soon as the sky lightens
(D-2026-72), not some minutes after sunrise; "morning light" waits for
the sun above the horizon. In bedrooms every up
rule defers to the sleepers: while an alarm could still ring or someone
is still in bed, nothing opens — the **wake-up window** after the wake
time (default 60 min; with no sensor at all its end decides) lifts the
hold, and a fixed up-time after the wake-up simply wins. Note what that
means for the two easy mix-ups: **consideration** dims lights, softens
heating and quiets notifications — it never holds a blind; wake time
plus wake-up window decide the bedroom morning (the window is the
deadline: with no alarm or bed sensor the blinds open at its end, so
"wake 08:30" with a 60-minute window opens at 09:30 unless the bed
empties earlier). And the plain night blackout obeys that same gate —
bedrooms sleep in even without any schedule configured (D-2026-73). A
blind you
moved by hand waits until the room empties, until your
`release_override`, or until the global **Hand control** window lets the
house take it back (D-2026-62). A restart never loses the night: once a
blind closed for the night, that fact is saved, so the next morning
opens it even after a reboot mid-twilight (D-2026-73) — only a cover
that has genuinely never been closed waits for dusk first.

**Notifications under `Auto`:** everything is allowed — pushes from
`info` up, speakers from `info` up. Speakers duck to the **announce
volume** for an announcement (capped by the **maximum announce
volume**) and get their old volume back afterwards;
**announcements per hour** keeps a chatty rule from spamming the house,
though critical messages always pass. Every other mode tightens the
grants (see below), and during night rest speakers go silent unless the
message is `critical`.

**Cleaning under `Auto`:** one house-wide lane — a single robot runs at
a time, and the room waiting longest since its last finish goes first.
Rooms that share one vacuum share their day: a whole-house pass counts
for all of them, so two calendars that are on at once cannot buy two
passes (D-2026-59). A room is cleaned when all of this holds:

- **Its own calendar says so.** A room is only ever a candidate when it
  has a `cleaning_calendar` of its own *and* that calendar currently
  shows an event (D-2026-70). A room nobody booked is never cleaned on
  its own — there is no hour-window fallback any more. A calendar that
  closes mid-run does not interrupt the robot — it finishes what it
  started (D-2026-59).
- **Not cleaned today.** A room the robot already served today waits
  until tomorrow (D-2026-70). An explicit dispatch — a rule intent
  `an: true` — outranks both gates: that is the "send it out again,
  now" that stays exempt from the once-a-day rule.
- **Nobody is there.** An occupied room is never cleaned, and
  *consideration* (a sleeper) pauses a running robot — it returns to
  its dock and resumes once the room is quiet again.
- **A passage is free.** If you maintain **Room transitions** (the
  graph edges on the global card — doors and passages with a sensor),
  the robot only drives where it doesn't cross people: every adjacent
  room occupied, or the passage sensor blocked, and the run waits — or,
  if it is already out, heads home. Rooms you never list stay freely
  reachable.

Only `Manual` stops the lane outright, and rule intents can stop
(`an: false`) or force (`an: true`) a room's run. A robot sent out
**elsewhere** — the custom_map dashboard button, a hand on the robot —
is never fought: the scheduler watches the dock, joins in never, sends
it home never, and simply defers its own starts until the robot comes
back on its own.

A robot that reports per-room support is steered with
`vacuum.clean_area` straight into the booked room (D-2026-70) — exactly
how a hand-built central-control automation drives it; robots without
that feature (or without the room mapped on the vacuum entity's
settings, which is how Home Assistant routes those orders) get the
classic `vacuum.start`. While a room is
*physically* being cleaned, its `…_<room>_cleaning` binary sensor is
on (D-2026-71) — not queued, not scheduled: only what the robot is
doing to that room right now.

*A day in `Auto`:* 06:20, the bedroom zone wakes — soft 62 % warm light
follows you to the bathroom (which lights its way at 90 % without being
asked twice). 13:00, full-brightness neutral-white where you sit, the
south blind 40 % closed while the room glares. 19:40, the living room
zone follows you from desk to sofa, lamps dimming and reddening as the
sun does, the kitchen fading out behind you. 23:50 you get water — the
night lamp under the bed at 12 %, everything else dark because
consideration has you covered. This is not a schedule; it is one mode,
reading the house.

### The other modes

**`Manual`** is not a look — it is the integration stepping back: no
controller touches lights or thermostats anywhere (house level) or in
that room (room level); manual states stand, even across restarts.
Notifications still flow (`warning` and up) so alarms don't go silent
just because you took over. It has no rank and never leaks into
transit derivation.

**`Away`** (usually the alarm's doing): all lights off; heating drops
to the deep setback (−5 K) — except: while someone *should* still be
asleep, the sleeping side only drops to `eco`, and once your return
becomes expected the learned ramp preheats the rooms before you're
through the door. Speakers off, pushes allowed. A room that sensors
find occupied despite the flag simply heats to comfort.

**`Sleep`** (a time profile, or arming at night): night lights only —
and only while the room is occupied *and* dark, at ≤ 20 %. Heating runs
the sleep preset (−2.5 K); a room someone got up in switches to `eco`
so they don't freeze at 3 a.m. Notifications must be `critical` to even
ring a phone.

**`Eco`** is `Auto` with the savings pedal down: heating goes to `eco`
the moment a room empties (no 30-minute grace), occupied rooms stay
comfort, speakers are off, and the lighting look drops the soft ambient
fill — only the lamps of where you actually are, at the circadian
level.

**`Focus`** is work light: main and task lamps at 100 %, a steady
4000 K, ambient mood lights stay out of it; heating behaves like
`Auto`, and only `warning`-and-up notifications get through.

**`Ambience`** is the evening host mode: only ambient-typed lamps are
on, warm and low along the ambient curve (5–50 %, gently tinted),
everything else off; heating like `Auto`, all notifications allowed.

**`Party`** is `Ambience` at full tilt: the ambient lamps burn at 75 %
and rotate through the hue wheel; heating still like `Auto`,
everything may notify.

### Night rest — the window that is not a mode

Separate from all of the above, a *time window* (default 22:30–06:30)
runs quietly in the background of **every** mode: speakers stay silent
unless a message is `critical`, and every opening ticked for *Night
rest* follows its own down and up schedule — whose *night rest start*
and *night rest end* are two of the available triggers (configurable
position; 0 disables it per room). It is purely clock-driven — which is
why "the blinds closed even though we were in
`Auto`" is not the mode's doing.

## The five domains

| Domain             | What it does out of the box                                                        |
| ------------------ | ---------------------------------------------------------------------------------- |
| 💡 `lighting`         | presence + illuminance → circadian brightness/colour; zones, night lights, dim caps and floor/ceiling band |
| 🪟 `shading`   | sun-elevation rules, anti-glare, per-opening night schedules with a wake-up gate — with explicit release moves   |
| 🔥 `heating`       | eco setback when empty, recovery heating via a **learned heat-up rate** (K/h), a settable comfort temperature |
| 🧹 `cleaning`      | single-lane robot scheduler — booked calendar days only, one pass a room a day, passage-aware reachability, external runs left alone  |
| 🔔 `notifications` | urgency × mode channel grants: push vs. speakers, night silence, announce volume and budget |

## The rule DSL in six lines

```yaml
- id: evening_dusk
  domain: lighting
  scope: area
  when:
    area.occupied: true
    area.lux: { below: 40 }
    house.mode: !not [Manual]
  then: { on: true, reason: dusk }
```

Operators are English (`below`, `above`, `between`), lists are ranges or set
membership, `!not` negates, later rules win. User rulesets in
`<config>/dynamic_environment/rulesets-user/` survive updates; a broken
file shows up in **Settings → Repairs** and never takes the engine down.
Most houses never need a single rule: every shipped behaviour is a
configuration knob (see the editor below). Full reference:
[docs/RULES.md](docs/RULES.md) ·
copy-paste start: [docs/example-rules.yaml](docs/example-rules.yaml).

## See it

The bundled control dashboard (built-in cards only, no JavaScript) ships as
[`dashboards/dynamic_environment.yaml`](dashboards/dynamic_environment.yaml) —
one house view, one view per area:

<img src="docs/images/dashboard-house.png" alt="House dashboard: house mode select and per-area occupancy" width="720"/>

The room view exposes the live facts (`Occupied`, `Brightness`), a switch per
domain and every threshold as a number you can tune while walking past:

<img src="docs/images/dashboard-living_room.png" alt="Room dashboard: facts, domain switches and tunable thresholds" width="720"/>

Every area exposes its modes, facts and thresholds as regular Home
Assistant entities — greppable by design (`dynamic_environment_<area>_*`),
220 of them for the five-room demo house shown here. Each room is also a
*device* of the integration, placed in its HA area, so all of a room's
controls sit together on one device page and on the room's own dashboard:

<img src="docs/images/integration-entities.png" alt="Entity registry filtered to dynamic_environment: every room's facts and thresholds as ordinary entities, grouped by device" width="720"/>

<img src="docs/images/integration-device.png" alt="Device page: the Living room room-environment controller with all its threshold and switch entities" width="720"/>

And when a user ruleset is broken, the engine keeps running on the healthy
files while a repairs card tells you exactly what failed to compile:

<img src="docs/images/repairs.png" alt="Settings → Repairs showing a 'Ruleset files are broken' issue raised by Dynamic Environment" width="720"/>

## Environment editor — the whole house, no YAML required

Everything the setup wizard asks — and everything it doesn't — lives in
one admin panel, in your Home Assistant language. The panel is pure
configuration (D-2026-26) in three movements: a **Global configuration**
heading with one small collapsible card per topic, the **Floors** with
their room cards underneath, and the **Persons** of the house at the
bottom — rooms are added and removed right here, offered straight from
the area registry.

<img src="docs/images/editor-main.png" alt="Environment editor: the Global configuration heading with its small collapsible cards — Environment sources, Night & quiet, Hand control, Mode scripts, Room transitions, Zones — above the Floors section with a floor card holding the floor's vacuum and its room cards" width="720"/>

**Global configuration** groups everything house-wide into its own
cards: *Environment sources* (weather entity, alarm panel with its
armed-away state), *Night & quiet* (the night rest window, the **sleep
entry conditions** that must clear before the night begins, the
consideration cap), *Hand control* (how long hand-held devices stay
yours), *Mode scripts* (scripts or scenes that run when the house enters
a mode), *Room transitions* — doors and passages between rooms with a
watching sensor, which the cleaning robot respects — and the house's
**Zones** library (D-2026-74): a zone is a corner someone can be in
(sofa, desk), defined once for the house and ticked into every room it
spans; a zone flagged *sleep zone* tells the house someone sleeps there.

<img src="docs/images/editor-passages.png" alt="Room transitions card: two passage rows, each a sensor picker with Hallway, Kitchen and Living room chips marking the rooms it connects, and an Add transition button" width="720"/>

<img src="docs/images/editor-zones.png" alt="Zones card: the sofa zone with its presence sensor chip and the Rooms chips — only Living room ticked — marking which rooms the corner spans" width="720"/>

**Floors follow Home Assistant** (D-2026-76): every room shows up under
the floor its Home Assistant area is assigned to, rooms without a floor
wait in their own shelf. The floor card is where cleaning scales: one
**vacuum for the whole floor** and an optional **cleaning calendar**
that triggers the floor's rooms — a room with its own calendar keeps
it, and without any setting the first robot found on the floor serves
it.

**Every room card starts with its devices** (D-2026-75): everything
whose Home Assistant area is this room takes part **by default** —
lamps, thermostats, blinds, motion sensors, speakers all appear in one
list, each with its type spelled out (lamp, window, thermostat,
speaker…). Unchecking a device is the only opt-out; the gear opens a
small dialog where a lamp chooses its **light type** (main, ambient,
task or night) and its **zone**, a cover says whether it is a *window*
or a *door*, and a sensor can be given an explicit **role**. Below that
live the controllers' collapsible groups: the room's openings under
Blinds, comfort ranges under each group, with badges counting what is
set. The area's covers appear automatically (nothing to assign): an
unlisted cover already joins the **night rest** with sensible defaults;
opening it as a full **opening** adds the *Sun shading* and *Night
rest* decisions and the opening's **night schedule** — a **Close** and
an **Open** trigger (dusk, dark, night rest or an exact time on each
side, D-2026-60). Each opening declares itself a *window* or a *door*
and can carry its own contact sensor — a door keeps its blind fully
open while a window pins it to the ventilation position. Every opening
gets its direction from the compass — a live inline dial showing today's
sun arc, the glass wedge and, while shading is on, whether the sun is
on it right now — and, while shading is on, a sun-height band. Only
what a controller genuinely needs a decision on shows a picker; where
the device list or the openings already own the decision the old role
pickers hide, and anything you did configure there stays visible and
removable under a collapsed “N overrides”. Entity pickers filter to the
domain that makes sense — the light list of a zone offers only lights,
preferring this room's. Only the lamps of **occupied zones** follow
you; every lamp keeps its type, so circadian light aims exactly where
you are. Every field explains itself inline, every value shows its
default. Saving validates through the same gate as the wizard, reloads
the integration and keeps you on screen.

<img src="docs/images/editor-room.png" alt="Living room card: room type and controllers, the Devices list with every lamp, blind and sensor of the area ticked in by default, then one collapsible group per controller — Lighting with its comfort ranges, Blinds, Heating with the comfort temperature, Cleaning" width="720"/>

<img src="docs/images/editor-device-dialog.png" alt="Device settings dialog for a floor lamp: Light type set to Ambient light, Zone set to sofa, each with its inline help, Done in the corner" width="720"/>

<img src="docs/images/editor-blinds.png" alt="Living room card, Blinds group: two windows, each with Sun shading and Night rest checkboxes and its Type, the night schedule with Close and Open trigger selects and the bedroom wake-up note, the live inline compass with its sun-now reading, an aligned contact-sensor row, above the comfort ranges including the Wake-up window" width="720"/>

The 🧹 Cleaning group keeps a room's own **cleaning calendar** (its
events open the cleaning window for that room — day by day, managed on
the calendar itself) and can still name a dedicated robot; the robot
and calendar of the **floor** cover whole floors by default. No event
today, no cleaning; presence still pauses a running robot.

<img src="docs/images/editor-cleaning.png" alt="Living room card, Cleaning group: cleaner picker, the cleaning calendar picker with its chip marking the bound calendar, and the comfort ranges — no cleaning while the calendar is on, day by day" width="720"/>

**Persons live under the floors** (round 24): one card per person with
wake times (weekday and weekend), alarm-clock entity and bed sides —
plus **Sleeps in**, the room whose night the person's wake time
protects. Add a person right there from your `person.*` entities.

<img src="docs/images/editor-persons.png" alt="Persons section under the floors: Alex's card with Sleeps in set to Bedroom, weekday and weekend wake times, and the Alarm clock chip" width="720"/>

Sun direction is the one thing nobody fills in blind, so the direction
field opens a **Sun compass**: drag a needle to the way your facade
faces (or pick one of eight directions), and the dialog draws today's
sun path for your latitude, shows the live sun, answers "direct sun
roughly 12:10–15:30" — and writes the bearing and capture sector for
you. Standing at the window with your phone is better still: **📱 Start
compass** reads the real magnetometer, the needle follows the wall you
point at, one tap adopts the bearing. The sun-height band works the
same way — pick a preset (morning/evening sun, overhead sun) or set the
band yourself: the blind shades only while the sun stands between those
two heights.

<img src="docs/images/editor-compass.png" alt="Sun compass dialog: labelled steps, draggable facade needle on a compass rose with today's sun path, the live sun position and the phone-compass row" width="720"/>

<img src="docs/images/editor-elevation.png" alt="Sun height dialog: presets from low winter sun to overhead summer sun with a from/to band editor" width="720"/>

Rules still sit underneath everything — but as plain validated YAML
files, not as editor screens: the panel stays on the configuration the
controllers act on, and your rulesets remain yours (see above).

## Install

**Requirements:** Home Assistant ≥ 2026.10, and a metric instance —
temperature semantics (eco offsets, learned heat-up rates) are Celsius
until a v2 unit-conversion pass ([D-2026-17](docs/decisions.md)).

### HACS

[![Download with HACS][hacs-btn]][hacs-repo]

> The repository is prepared for HACS (`hacs.json`, min. HA **2026.10.0**)
> but **not yet published to the default repositories** — until then, use
> HACS *"Custom repositories"* with this URL, or install manually.

### Manual

1. Copy `custom_components/dynamic_environment/` into your Home Assistant
   `custom_components/` folder.
2. Restart Home Assistant.
3. Add the integration:

[![Add integration][config-btn]][config-link]

### The setup wizard

No YAML to start — the config flow walks through the house step by step.
One entry controls it all, and the first screen picks the global sources:
weather for the shading facts, optionally an alarm entity as a house-mode
upstream:

<img src="docs/images/config-user.png" alt="Setup dialog: a single entry controls the whole house — next global sources, areas, roles and the passage graph" width="620"/>

<img src="docs/images/config-global.png" alt="Setup step: global sources — weather entity for shading facts, optional security entity" width="620"/>

Then pick the rooms you want:

<img src="docs/images/config-areas.png" alt="Setup step: pick which rooms to manage, with every Home Assistant area offered" width="620"/>

Per room, set its class — `inhabited` follows the house, `mixed` promotes
on longer stays, `transit` derives its mode from the neighbouring rooms:

<img src="docs/images/config-area_class.png" alt="Setup step: room class — inhabited, mixed or transit" width="620"/>

Per room, every role arrives **pre-filled from discovery** — remove
whatever does not belong, that is the whole job:

<img src="docs/images/config-area_roles.png" alt="Setup step: roles per room with discovery proposals as removable chips" width="620"/>

Switch on the domains the room should automate:

<img src="docs/images/config-area_domains.png" alt="Setup step: domain switches per room — lighting, shading, heating, cleaning, notifications" width="620"/>

Where shading is on, describe each window: which blind cover, which way
the facade faces, how far to close:

<img src="docs/images/config-area_windows.png" alt="Setup step: add a window with blind cover, facing azimuth slider and capture sector" width="620"/>

Finally wire door/passage sensors between neighbouring rooms so the
presence model knows where people can walk — then the hub is live:

<img src="docs/images/config-graph.png" alt="Setup step: passages — pick a door sensor and the two rooms it connects" width="620"/>

The finished hub looks like this:

<img src="docs/images/integration-entry.png" alt="The configured integration: Dynamic Environment with one controller device per room" width="720"/>

After that, add the bundled dashboard under Settings → Dashboards (paste the
YAML file).

## Development

```bash
uv venv --python 3.14.2 .venv
uv pip install homeassistant==2026.11.3 ruff pre-commit
uv run pre-commit install --hook-type pre-commit --hook-type commit-msg

# the test suite pins its own HA version — keep it in a second venv
uv venv --python 3.14 .venv-test
uv pip install --python .venv-test/bin/python pytest-homeassistant-custom-component
.venv-test/bin/python -m pytest -q     # unit + integration tests (100)
.venv/bin/ruff check .                 # lint

scripts/run_test_instance.sh           # throwaway HA on :8123 + mock house
.venv/bin/python scripts/smoke_test.py # end-to-end: onboarding, config flow,
                                       # services, lighting + manual holds,
                                       # user rulesets, demo cover/climate/
                                       # vacuum intents, diagnostics
scripts/run_test_instance.sh clean     # remove the scratch instance
```

Commit messages follow Conventional Commits; see
[CONTRIBUTING.md](CONTRIBUTING.md).

## Documentation map

| Document                                                   | What it answers                       |
| ---------------------------------------------------------- | ------------------------------------- |
| [docs/PLAN.md](docs/PLAN.md)                               | architecture, data model, phases      |
| [docs/RULES.md](docs/RULES.md)                             | the rule DSL, normative               |
| [docs/example-rules.yaml](docs/example-rules.yaml)         | copy-paste ruleset                    |
| [docs/decisions.md](docs/decisions.md)                     | why it is the way it is (D-2026-*)    |
| [docs/LEGACY-PARITY.md](docs/LEGACY-PARITY.md)             | cross-check vs. the system it replaces |
| [CHANGELOG.md](CHANGELOG.md)                               | what changed                          |

## License

[MIT](LICENSE)

<!-- badge links -->
[ci-shield]: https://github.com/Baumgaer/home-assistant-dynamic-environment/actions/workflows/ci.yml/badge.svg
[ci-link]: https://github.com/Baumgaer/home-assistant-dynamic-environment/actions/workflows/ci.yml
[ha-shield]: https://img.shields.io/badge/Home%20Assistant-2026.10%2B-blue?logo=homeassistant
[hacs]: hacs.json
[tests-shield]: https://img.shields.io/badge/tests-110%20passing-brightgreen
[tests-link]: tests/
[mit-shield]: https://img.shields.io/badge/License-MIT-yellow
[mit-link]: LICENSE
[hacs-btn]: https://img.shields.io/badge/Download%20with-HACS-41BDF5?style=for-the-badge&logo=homeassistant&logoColor=white
[hacs-repo]: https://my.home-assistant.io/redirect/hacs_repository/?owner=Baumgaer&repository=home-assistant-dynamic-environment&category=integration
[config-btn]: https://my.home-assistant.io/badges/config_flow_start.svg
[config-link]: https://my.home-assistant.io/redirect/config_flow_start/?domain=dynamic_environment
