<div align="center">

<img src="docs/images/logo.svg" alt="Dynamic Environment" width="128" />

# Dynamic Environment

**The house that watches the sky.** Lighting, shading, heating, cleaning
and notifications for Home Assistant — one controller that knows your
rooms, your people and the sun, instead of fifty YAML automations that
don't know each other.

[![CI][ci-shield]][ci-link]
[![Release][rel-shield]][rel-link]
[![HA 2026.10+][ha-shield]][hacs]
[![Tests: 364 passing][tests-shield]][tests-link]
[![License: MIT][mit-shield]][mit-link]

[![Download with HACS][hacs-btn]][hacs-repo]
[![Add integration][config-btn]][config-link]

</div>

> [!WARNING] 🧪 Beta — the feedback round before 1.0
> Every feature is implemented, field-tested in a real house and covered
> by 364 tests plus an end-to-end smoke test. Breaking changes stay
> possible until 1.0, but the config format has a migration path and the
> [decision log](docs/decisions.md) explains every change.

---

## Table of contents

- [What you get](#what-you-get)
- [Why another automation layer?](#why-another-automation-layer)
- [A day with the house](#a-day-with-the-house)
- [The modes](#the-modes)
- [See it](#see-it)
- [The Environment editor](#the-environment-editor)
- [How it works](#how-it-works)
- [Services and entities](#services-and-entities)
- [Rules: when the defaults aren't yours](#rules-when-the-defaults-arent-yours)
- [Install and setup](#install-and-setup)
- [Diagnostics and troubleshooting](#diagnostics-and-troubleshooting)
- [Development](#development)
- [Road to 1.0](#road-to-10)
- [Documentation map](#documentation-map)

---

## What you get

🚪 **Presence-aware rooms.** Every Home Assistant area becomes a managed
room with zero YAML. The room's own devices participate automatically —
lights, motion sensors, covers, thermostats, vacuums, speakers — and you
opt out what shouldn't belong. No entity ids to wire, no helpers to
create — and the dashboard gets its helpers for free: every room gets
a light and a cover group from its first lamp or blind on (the group
is the card anchor the next lamp joins), plus house-wide aggregates,
real sliders included, kept in step with the configuration and never
re-adopted as devices themselves (D-2026-125;
`auto_groups: false` opts out).

💡 **Lighting that follows the day.** A circadian curve (≈1800 K / 60 % in
the early morning to 6000 K / 100 % at noon, sinking through the
evening) drives the room's lux band; **zones** aim the light at the
corners people actually sit in — sofa, desk, counter — so lamps only
burn where you are.

🪟 **Sun-aware blinds.** Each window knows which way it faces (a phone
compass dialog measures it), when the sun hits its glass and how far to
drive down against the glare — scaled by how bright the room actually
is. Night schedules close at dusk, open at dawn, and *wait for sleepers
in the morning* — the wake gate holds the bedroom dark until the alarm
rang, the bed emptied, or the person's wake time ran out. An open
window pauses that window's shading; an open door sends every blind up.

🔥 **Heating that learns.** Comfort while you're there, eco after a grace
period when you're not, deep setback under Away, a sleep dip at night —
and a *learned pre-heat* that has the room warm exactly when you come
home, not two hours early.

🎭 **One mode at a time.** `Auto`, `Morning`, `Active`, `Evening`, `Eco`,
`Away`, `Holiday`, `Sleep`, plus the room moods `Focus`, `Film`,
`Ambience`, `Party` and the full-stop `Manual` — resolved house →
room → hallway, from presence, your alarm panel, time profiles or a
single tap in the UI.

🛠️ **A real editor panel.** The whole house configured in the browser —
floors, rooms, devices, windows with a sun compass, zones, persons,
passages — with plain-language help on every field, discovery proposals
and instant apply. No YAML required for anything, and no wizard: adding
the integration is one confirmation.

🔕 **Quiet where it counts.** Night rest silences speakers, announcements
duck the music and restore it, a per-hour budget keeps the house from
chattering — while water alarms always get through.

🧰 **Escape hatches, all the way down.** Touch any device yourself and the
house holds *that device* and keeps its hands off the rest; every mode
pick hands the room back to the rhythm. [Declarative YAML
rules](docs/RULES.md) override any controller when you want your own
business logic; diagnostics sensors show *why* the house does what it
does.

## Why another automation layer?

Because "50 YAML automations with global `input_*` helpers" stops
scaling — yours or yours-in-ten-years. Dynamic Environment keeps the
*behaviour* you know (presence lighting, circadian looks, shutter
windows, eco heating) but moves the *knowledge* into one inspectable
model of your house:

| Instead of…                                   | you get…                                        |
| --------------------------------------------- | ----------------------------------------------- |
| hard-wired entity ids scattered over YAML     | typed **roles** per room (`main_light`, `blinds`, `thermostats`, …) — or no roles at all: auto-discovery does the wiring |
| `input_boolean` note pads as state memory     | a **world model**: `occupied`, `lux`, modes, manual holds — observable as sensors |
| timers that *are* your business logic         | **modes** resolved house → room → transit, with hysteresis |
| trigger spaghetti                             | **declarative rules** in validated YAML files    |
| "which rule fired?" black boxes               | diagnostics, repairs entries and per-room fact sensors |

## A day with the house

What the defaults actually do from midnight to midnight. (All numbers
are tunable per room; defaults in parentheses.)

🌌 **Deep night.** The blackout has the windows closed (`night_blind_position`
100 %, if the opening follows the night rest). Speakers are silent since
the night rest window began (22:30), night lamps — and only they — carry
a faint path at ≤20 % when someone crosses a dark room. Heating holds
the sleep preset, 2.5 °C below comfort.

🥱 **Early morning, someone stirs.** One person is already up while another
still sleeps. Rooms where the night has not ended switch to
*consideration*: night lamps only at 12 %, no main light, heating stays
at sleep level, speakers keep quiet — not on a separate clock but as long
as the room's own night holds (wake window, alarm), ending the moment a
bed reports empty or the band runs out. The early riser gets
normal light in the kitchen; only the sleeping rooms stay in the dark.

🌄 **Dawn.** At sun elevation −6° — the first grey light — the *dawn*
trigger fires while the sun climbs; everywhere except rooms whose
openings wait for `morning` (+6°) or a fixed time. And even then the
**wake gate** decides: in bedrooms, the blind stays down until the
person's alarm entity rang, the bed reads empty, or the *to* of their
wake time passes — a configured **alarm snooze** (D-2026-117) makes a
ringing alarm hold the night for its minutes instead, so the morning
follows the alarm rather than racing it. The bedroom heats up toward
that moment — waking counts as arriving.

☕ **Morning.** The first motion in the bathroom lights it fully for a
short visit; the kitchen — a *mixed* room — promotes to a full living
space after 10 minutes of real presence, with the whole lighting and
heating programme. Blinds rise with the gate released; the morning lift
is the last opening of the night rhythm.

🚪 **Away.** The last person leaves; presence (or the armed alarm) drops
the house into `Away`. Lights stay dark even when the cat reports
motion, heating steps down to the deep setback (comfort −5 °C) while
the pre-heat learning already computes when to start warming for the
usual return — ramp, plus a 20-minute safety buffer. Cleaning runs only
on days booked by the cleaning calendar, once per room, and only while
the room — and the passages to it — read free of people. The robot asks
first, in the room's own words if it has any, and an attempt that never
got cleaning — robot stuck — retries after the floor's delay until the
booking's attempts are used up. And when the robot comes home it gets
its rest before the next order: a still-landing robot swallows commands
and cleans the wrong room, so queued rooms wait politely (D-2026-127).
A room the robot cannot even reach is
never driven into: if the room has a text for it, it asks once to have
the way opened, and goes as soon as the way frees itself. Beyond its
own texts the robot says nothing — a cleaning that failed needs no
audience; it shows on the sensors. The dashboard plans rooms, takes
them back off and may pause and resume a run in flight: the
cleaning-queue sensor shows what runs in which order, and a paused
robot reads `paused` in its room until it goes on. One robot serving
several rooms is one whole-house pass — it counts for the rooms booked
while it is out, and a room booked for later still gets its own run
(D-2026-116); a run you pause and then stop is a decision, not a
failure, so the robot is not sent back out behind it.

☀️ **Sunny afternoon.** The west window reports sun: elevation inside its
band, azimuth inside its sector, the weather entity positively sunny.
The room measures 14 000 lx — between the demand floor (2 000 lx) and
ceiling (20 000 lx) — so the blind glides to roughly half of its 40 %
target. A cloud passes; nothing twitches (dead band + 15-minute settle).
Somebody opens the window a minute later — the blind lifts to the vent
position (20 %) and the room's heating thinks down after 5 minutes of
truly open window. The hallway door stands open: every blind in that
room goes fully up so no drive fights a draught — and the blackout
latch clears so tonight's close still happens.

🌆 **Dusk.** Openings with the default schedule follow the room's rhythm —
by default they close at dusk (−1°; a room that picks *when dark* waits
for −6°). The circadian curve has long since
descended; lamps take over as the lux band demands.

🍷 **Evening, your hands on things.** You dim the dining lamp for dinner —
the house holds *that lamp* and everything else keeps running. Hours
later you pick `Auto` on the house select: the pick releases your holds
and the lamp returns to the rhythm — with the current demand asserted,
opening included. (Blackout outranks the sun: a cover released into
darkness closes, never climbs.)

🌙 **Night.** A time profile asks for `Sleep` at 22:45, but the sleep gate
("bedroom speaker is playing") holds it — the house waits, shows `gate`
as its mode source, and eases into Sleep when the music ends. Night
falls; the cycle starts again.

## The modes

One mode rules the house; every room follows or states its own will.
The full semantics — lighting, heating, shading, notifications per mode
— live in [docs/modes/](docs/modes/README.md):

| Mode | In one line | Reachable via |
|---|---|---|
| ✨ [Auto](docs/modes/auto.md) | the full programme: sun, presence, circadian | house select, presence |
| 🌅 [Morning](docs/modes/morgen.md) | the warm ramp: gentle light, heat coming | time profile, room |
| ☀️ [Active](docs/modes/aktiv.md) | bright day — circadian light, no ambient lamps | house select, time profile, room |
| 🌇 [Evening](docs/modes/abend.md) | the warm descent, capped and cosy | house select, time profile, room |
| 🍃 [Eco](docs/modes/eco.md) | comfort while present, instant saving when not | house select, time profile, room |
| 🚪 [Away](docs/modes/away.md) | nothing burns, the night still happens | house select, presence, alarm |
| 🏖️ [Holiday](docs/modes/ferien.md) | long absence — deep setback, optional lit evening | house select, room |
| 🌙 [Sleep](docs/modes/sleep.md) | dark, quiet, cool — nothing wakes anybody | house select, time profile, alarm, room |
| 🎯 [Focus](docs/modes/focus.md) | 100 % / 4000 K working light | time profile, room |
| 🎬 [Film](docs/modes/kino.md) | darker than Ambience, covers down, speaker out | time profile, room |
| 🕯️ [Ambience](docs/modes/ambience.md) | only soft indirect light, warm and low | time profile, room |
| 🎉 [Party](docs/modes/party.md) | ambient glow with a slow colour drift | time profile, room |
| ✋ [Manual](docs/modes/manual.md) | the house keeps its hands off | house select, room |

Who sets the house mode, in priority order: **manual pick → alarm
panel → time profile → night → presence** — and
`sensor.dynamic_environment_house_mode_source` names the winner.
*Night* means the household itself: with the collective night switched
on, the house turns in as soon as only sleeping bedrooms are still
occupied — a running player counts as a person in its room — and wakes
with the last sleeper (D-2026-134). A
time profile can carry `when`/`unless` conditions, so it only speaks
while the house agrees (D-2026-122). Auto only trusts what is
witnessed: a room without any usable presence sensor is unknown, not
empty, and stays on its schedules — absence-based setbacks need a
sensor that actually says empty (D-2026-128). The same honesty rules
the bed: a dark bed sensor is not an empty bed, so a bedroom stays in
its night — *Sleep* — until an alarm rang or the wake band ran out
(D-2026-129). And a room never witnesses itself: the integration's
own `occupied` sensor is a report, never a presence source
(D-2026-133). The night rest (22:30–06:30) is not a mode; it's the
evening frame around every mode — and with a room's **auto night**
switched on, the room itself decides when to sleep in that frame: a
settled bed or half an hour of silence tucks it in, its conditions
only ever veto, never trigger (D-2026-131).

## See it

The house card — one glance, every room, its mode, its facts:

![House dashboard](docs/images/dashboard-house.png)

A room up close — presence, lux, heating step, what's held:

![Living room](docs/images/dashboard-living_room.png)

Everything the integration created is an entity or a switch you can
automate against — and a room device with its fact sensors, voicing
what the world model knows: presence and absence durations, temperature
and lux, the effective mode beside the hypothetical one, and the
heating setpoint — the demand the ladder runs right now (D-2026-126):

![Integration entities](docs/images/integration-entities.png)
![Room device](docs/images/integration-device.png)

Broken rule files don't take the house down; they surface as repairs
issues and change nothing:

![Repairs](docs/images/repairs.png)

## The Environment editor

The panel *is* the setup: rooms, devices, windows, zones, persons —
configured where it's explained. Every field carries a plain-language
description; nothing assumes you read this README. The card tree keeps
its bearings even on a phone: floor, room and controller heads stick
under the header like a file tree, so you always know where you are
(D-2026-175).

![Editor](docs/images/editor-main.png)

Rooms live under their Home Assistant **floors** — one vacuum per floor
with its retry delay and attempt limit, while every room announces its
attempts in its own words — plus a shelf for
floor-less rooms. Every room, floor and
controller has a **power toggle** — off keeps all settings but drops
the room from the runtime. Room and floor cards wear **your icon sets**:
whatever the HA registry holds — MDI, the FontAwesome packs or custom
collections like `phu:` — renders exactly like in HA's own cards.

Devices **participate by default**: a lamp in the room is the room's
lamp. Open a device for its sheet: lamp type (main / ambient / task /
night) and zone, sensor role, cover schedule. Editing is live — closing
the sheet (button, scrim, Escape, or a downward swipe on phones) keeps
it, and the discard button rewinds the sheet's changes.

![Room card](docs/images/editor-room.png)
![Device sheet](docs/images/editor-device-dialog.png)

The **Blinds** section is where the sun logic gets personal: every
opening gets its type (window/door), its shading and night-rest
participation, its own contact sensor and a close/open schedule. The
**sun compass** turns "which way does my glass face?" into a measurement —
phone magnetometer included — and the elevation-band dialog decides
*when* the sun counts as too much.

![Openings and shading](docs/images/editor-blinds.png)
![Sun compass](docs/images/editor-compass.png)
![Elevation band](docs/images/editor-elevation.png)

**Passages** teach the house how rooms connect: one door sensor per
edge. That's what makes transit derivation, cleaning routes and
consideration work across rooms. **Zones** are house-wide corners —
sofa, desk, the counter that belongs to both kitchen and living room —
ticked into rooms, lamps attached per room.

![Passages](docs/images/editor-passages.png)
![Zones](docs/images/editor-zones.png)

**Persons** carry wake times — weekday bands with an explicit
from–to span — an optional alarm
entity, a bedroom — and **bed sides** with their own sensors, which is
how the morning knows who is still lying there. People show their
Home Assistant avatars. The whole house speaks your language: the panel
follows HA's UI language.

![Persons](docs/images/editor-persons.png)
![Cleaning](docs/images/editor-cleaning.png)

## How it works

One loop, every few seconds: **facts → mode → rules → controllers**.

1. **Facts.** A *world model* per room: `occupied`, smoothed `lux`,
   window/door contacts, presence of each person, sun elevation and
   azimuth, weather, night rest, manual holds. Most facts are also
   sensors, so you can watch: `sensor.dynamic_environment_living_room_lux`,
   `binary_sensor.dynamic_environment_kitchen_occupied`, …
2. **Mode.** The house mode resolves (manual → alarm → time → presence,
   sleep gate pending?), every room follows, overrides per room apply,
   hallways derive from the rooms they connect, `mixed` rooms
   promote/demote with hysteresis.
3. **Rules.** Your [rulesets](docs/RULES.md) get the stage: a matching
   rule's intent outranks the controllers — declarative YAML, validated
   on write, unknown facts never match, broken files become repairs
   issues. The integration ships zero rules; every default you see is
   controller behaviour.
4. **Controllers.** Five domains act, and only act: **lighting**
   (circadian + zones), **shading** (sun path, night schedules, vent
   guards), **heating** (comfort/eco/eco-deep/sleep ladder with learned
   pre-heat), **tasks** (calendar-bound cleaning), **notifications**
   (urgency, channel grants, ducking, budgets). Manual holds and
   override windows are honoured everywhere.

Device wiring follows the same doctrine: **opt-out, not opt-in.**
Every entity whose HA area is the room participates in the domains its
domain fits; the room's power toggle and per-device opt-outs are the
exceptions. The explicit `roles` map remains as an override layer for
cross-area assignments.

## Services and entities

| Service | What it does |
|---|---|
| `dynamic_environment.reload` | re-reads your **rulesets** (config changes go through the editor) |
| `dynamic_environment.recompute` | forces one immediate controller tick |
| `dynamic_environment.export` / `import` | YAML round-trip of the whole config + rulesets |
| `dynamic_environment.notify` | routes a message through channel grants (`urgency: info/warning/critical`) |
| `dynamic_environment.set_override` | timed manual-override window for one room (default 90 min) |
| `dynamic_environment.release_override` | hands held devices back to the rhythm |
| `dynamic_environment.schedule_clean` | schedules one room **or several in one call** — queued in the order given, ahead of the calendar (dashboard buttons, map cards) |
| `dynamic_environment.unschedule_clean` | takes named rooms off the plan (queue, preparation, running included); without rooms it only stops the runs and the queue keeps its rooms |
| `dynamic_environment.pause_clean` | stops the robot mid-run — the booking waits, the run's clocks stand still (one room or all) |
| `dynamic_environment.resume_clean` | sends a paused robot on; the run continues where it stopped |

Per room the integration creates: a mode **select**, domain **switches**
(one per controller), comfort-range **numbers** (lux band, deltas, blind
positions …), fact **sensors** (`lux`, `occupied_for`, `away_in`,
`reheat_rate`, `last_clean`, `next_attempt`, `cleaning` —
`cleaning`/`paused`/`idle` — `diagnostics`) and state
**binary sensors** (`occupied`,
`consideration`, `sleeping`, `manual_override`,
`clean_failed`). The house
gets the mode select, the `cleaning_queue` sensor — the manually scheduled
rooms in the order they run —, the source sensor and a house diagnostics
sensor that packs the whole state into one entity. And every robot
carries a **cleaning planned** sensor on its own device, beside the
sensors the robot reports itself: the rooms that wait for exactly this
machine.

## Rules: when the defaults aren't yours

Anything a controller does, a rule may outvote — validated YAML, per
area or house-wide:

```yaml
- id: movie-night
  domain: lighting
  scope: area
  when:
    media_player.living_room: playing
    area.occupied: true
  then:
    on: true
    brightness_pct: dim_min_pct   # bare bound names resolve per room
```

Conditions compare, match sets (`[a, b]`) and ranges (`[10, 45]`),
negate with `!` and combine with `or`/`and`; unknown facts never match;
the last match wins. The full grammar: [docs/RULES.md](docs/RULES.md),
a copy-paste starter: [docs/example-rules.yaml](docs/example-rules.yaml).
Files go into `<config>/dynamic_environment/rulesets-user/` and are
reloaded by the `reload` service.

## Install and setup

> [!IMPORTANT]
> **Home Assistant 2026.10+** is required.

### HACS

1. HACS → Integrations → **⋮** → *Custom repositories* → add this repo,
   category **Integration**.
2. *Download* **Dynamic Environment**, then restart Home Assistant.

### Manual

Copy `custom_components/dynamic_environment/` into your `config/`'s
`custom_components/` folder and restart.

### Add it — that's the whole setup

Settings → Devices & Services → Add integration → **Dynamic Environment**
→ confirm the one step — that's it. Open the **Dynamic Environment**
panel from the sidebar and switch on what you want — devices are
discovered, help texts explain every field, and *Save configuration*
applies instantly.

> [!TIP]
> There is no wizard: adding the integration creates an empty, harmless
> house, and every HA area is a managed room from the first tick.

![One confirmation](docs/images/setup-confirm.png)

## Diagnostics and troubleshooting

- **`sensor.dynamic_environment_house_diagnostics`** — the whole house
  in one entity: state shows sun and sky, attributes carry the mode and
  its source, per-room target states, holds and world facts.
- **`sensor.dynamic_environment_<room>_diagnostics`** — one room's
  decided states next to the raw facts that produced them.
- **`select` / `number` / `switch` entities** are live controls, not
  display-only: changing one is supported and persists.
- **Repairs** catches broken ruleset files and shows exactly which rule
  failed and why.
- **Config-entry diagnostics** (Settings → Devices & Services → ⋮ →
  Download diagnostics) dump config, rulesets and runtime for bug
  reports.
- The editor shows the current state in its status line.

> [!NOTE]
> *Save configuration* reloads the entry — a moment of `unavailable`
> entities right after saving is by design.

## Development

```bash
git clone https://github.com/Baumgaer/home-assistant-dynamic-environment
cd home-assistant-dynamic-environment

# the test suite pins its own HA version — keep it in a second venv
uv venv .venv-test --python 3.14
uv pip install --python .venv-test/bin/python \
  pytest pytest-homeassistant-custom-component==0.13.375
.venv-test/bin/python -m pytest tests/ -q          # 364 tests, headless

# live instance with a mock house backend
scripts/run_test_instance.sh                        # http://localhost:8123
.venv/bin/python scripts/smoke_test.py              # end-to-end: setup, editor API,
                                                    # services, lighting, shading, tasks

# the panel renders headless (no browser needed)
node scripts/check_panel_render.js
```

Pre-commit hooks (ruff, JSON/YAML sanity, Conventional Commits):
`pre-commit install`. The panel is a dependency-free ES module — no
build step, never build anything into `custom_components/`.

**Releases run themselves.** Push Conventional Commits (`feat:`,
`fix:` …) to `main` — the version bot reads the commits since the last
release, stamps `manifest.json`, tags `v<version>` and publishes the
GitHub Release with the HACS-ready zip. So: never bump the version by
hand and never tag manually; the bot owns that. A tag that already
exists (hotfix, repair) goes through the manual
[release.yml](.github/workflows/release.yml) workflow.

## Road to 1.0

Beta means: the doctrine is settled (the
[decision log](docs/decisions.md), currently through D-2026-175,
explains every call), the editor covers
every setting, and field reports shape the details. Open before 1.0:

- decide the `energy_price` fact (parsed, never sourced)
- HACS listing beyond the custom-repository route
- your bug report → [issues](https://github.com/Baumgaer/home-assistant-dynamic-environment/issues)

## Documentation map

| Document | What it answers |
| ---------------------------------------------------------- | ------------------------------------- |
| [docs/modes/](docs/modes/README.md) | every mode, in detail |
| [docs/PLAN.md](docs/PLAN.md) | architecture, data model, phases |
| [docs/RULES.md](docs/RULES.md) | the rule DSL, normative |
| [docs/example-rules.yaml](docs/example-rules.yaml) | copy-paste ruleset |
| [docs/decisions.md](docs/decisions.md) | why it is the way it is (D-2026-*) |
| [docs/LEGACY-PARITY.md](docs/LEGACY-PARITY.md) | cross-check vs. the system it replaces |
| [CHANGELOG.md](CHANGELOG.md) | what changed |

## License

[MIT](LICENSE)

<!-- badge links -->
[ci-shield]: https://github.com/Baumgaer/home-assistant-dynamic-environment/actions/workflows/ci.yml/badge.svg
[ci-link]: https://github.com/Baumgaer/home-assistant-dynamic-environment/actions/workflows/ci.yml
[rel-shield]: https://img.shields.io/github/v/tag/Baumgaer/home-assistant-dynamic-environment?label=release&color=blue
[rel-link]: https://github.com/Baumgaer/home-assistant-dynamic-environment/releases
[ha-shield]: https://img.shields.io/badge/Home%20Assistant-2026.10%2B-blue?logo=homeassistant
[hacs]: hacs.json
[tests-shield]: https://img.shields.io/badge/tests-364%20passing-brightgreen
[tests-link]: tests/
[mit-shield]: https://img.shields.io/badge/License-MIT-yellow
[mit-link]: LICENSE
[hacs-btn]: https://img.shields.io/badge/Download%20with-HACS-41BDF5?style=for-the-badge&logo=homeassistant&logoColor=white
[hacs-repo]: https://my.home-assistant.io/redirect/hacs_repository/?owner=Baumgaer&repository=home-assistant-dynamic-environment&category=integration
[config-btn]: https://img.shields.io/badge/Add%20integration-Dynamic%20Environment-41BDF5?style=for-the-badge&logo=homeassistant&logoColor=white
[config-link]: https://my.home-assistant.io/redirect/config_flow_start/?domain=dynamic_environment
