<div align="center">

# 🏠 Dynamic Environment

**The rules engine for your whole house.** Lighting, shading, heating, tasks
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
| `input_boolean` note pads as state memory     | a **world model**: `occupied`, `lux`, modes, override windows |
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
    R --> C["Domain controllers<br/>lighting · shading · heating<br/>tasks · notifications"]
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
- **Manual operation** opens a time-boxed *override window* — the automation
  freezes, then takes over again when the window lapses.
- **Domain controllers** know their mode, typed roles and the winning rule
  intent — each ships a config-driven *baseline* (presence light, night rest,
  reheat …) that user rules simply layer on top of.

## House modes — one mode at a time, strongest first

The house always runs exactly one mode. **Who may set it** follows a strict
source priority — the first active source wins:

| Priority | Source    | Sets                                                        |
| -------- | --------- | ----------------------------------------------------------- |
| 1        | `Manual`  | the `House mode` select — freezes resolution entirely        |
| 2        | Alarm     | an armed panel maps directly to `Away` or `Sleep`            |
| 3        | Time      | `time_profiles` (from → to → mode) on the house              |
| 4        | Presence  | someone home → `Auto`, empty house → `Away`                  |

Each mode carries a **rank** (shown below) used to derive transit-area modes:
a hallway runs the strongest mode of the inhabited rooms it connects, ties
fall back to the house mode. Rooms may also pin their own mode
(`Follow` · explicit mode · `Manual`). What each mode actually does:

| Mode       | Rank | Lighting                                | Heating                    | Notifications           |
| ---------- | ---- | --------------------------------------- | -------------------------- | ----------------------- |
| `Manual`   | —    | frozen; manual state stands             | frozen                     | push ≥ warning          |
| `Party`    | 5    | ambient lights, 75 %, rotating hues     | as `Auto`                  | everything allowed      |
| `Ambience` | 4    | ambient lights, warm circadian dim      | as `Auto`                  | everything allowed      |
| `Focus`    | 3    | main + task lights, 100 % @ 4000 K      | as `Auto`                  | push ≥ warning          |
| `Eco`      | 1    | circadian look under the eco cap        | empty → eco, present → comfort | speakers off        |
| `Sleep`    | 0    | night lights only                       | sleep preset (eco if up)   | push critical only      |
| `Away`     | 0    | all off                                 | deep eco setback¹          | speakers off            |

¹ While someone *should* still be asleep (consideration), the sleeping side
only drops to eco, and a *learned* return time preheats before you're back.

**`Auto` comes last because it is the baseline everything else overrides** —
and the one that walks through the others as your day unfolds: presence and
illuminance drive circadian lighting, an empty room past `eco_delay_min`
slips to eco behaviour, shading follows the sun, all notification channels
are open. Presence puts you into `Auto` the moment you're home; time
profiles can hand the evening to `Ambience` or the night to `Sleep` without
you touching anything; the alarm takes over at the door. Note the separate
*time-of-day* **night rest** window (default 22:30–06:30): speakers go
silent and blinds close — independent of which mode is active.

## The five domains

| Domain             | What it does out of the box                                                        |
| ------------------ | ---------------------------------------------------------------------------------- |
| 💡 `lighting`         | presence + illuminance → circadian brightness/colour; zones, night lights, dim caps |
| 🪟 `shading`   | sun-elevation rules, anti-glare, night-rest closure — with explicit release moves   |
| 🔥 `heating`       | eco setback when empty, recovery heating via a **learned heat-up rate** (K/h)       |
| 🤖 `tasks`      | single-lane task scheduler (cleaning windows, intervals — survives restarts)        |
| 🔔 `notifications` | urgency × mode channel grants: push vs. speakers, night silence                  |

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
88 of them for a three-room demo house. Each room is also a *device* of
the integration, placed in its HA area, so all of a room's controls sit
together on one device page and on the room's own dashboard:

<img src="docs/images/integration-entities.png" alt="Entity registry filtered to the integration: occupied, reheat_rate, glare_lux and friends" width="720"/>

<img src="docs/images/integration-device.png" alt="Device page: the Living room room-environment controller with all its threshold and switch entities" width="720"/>

And when a user ruleset is broken, the engine keeps running on the healthy
files while a repairs card tells you exactly what failed to compile:

<img src="docs/images/repairs.png" alt="Settings → Repairs showing a 'Ruleset files are broken' issue raised by Dynamic Environment" width="720"/>

## Environment editor — the whole house, no YAML required

Everything the setup wizard asks — and everything it doesn't — lives in
one admin panel, in your Home Assistant language. The panel is pure
configuration (D-2026-26): a **Global configuration** card for
everything house-wide, plus one collapsible card per room — rooms are
added and removed right here, offered straight from the area registry.

<img src="docs/images/editor-main.png" alt="Environment editor: the global configuration card with weather, alarm panel, night rest and global exceptions, above collapsible cards for Living room, Kitchen and Hallway" width="720"/>

**Global configuration** picks the house's senses — weather entity,
alarm panel with its armed-away state — sets the night rest window and
the consideration cap, and holds the **global exceptions**: entities
this integration may never touch, even though their Home Assistant area
belongs to a room. Every person sleeps in exactly one room, so wake
times, alarm-clock entity and bed sides live on that room's card.

**Every room card** configures itself from Home Assistant: everything
a controller owns lives under that controller's own collapsible group
— zones and lamps under 💡 Lighting, covers under 🪟 Shading — and
each group's comfort ranges sit directly beneath its settings, with
badges counting what is set. The area's covers appear as shading rows
automatically (nothing to assign — each gets its direction from the
sun compass and, while shading is on, a sun-height band), and entity
pickers filter to the domain that makes sense — the light list of a
zone offers only lights, preferring this room's. Zones name the corners
someone can be in (sofa, desk), and
every lamp carries its light type — main, ambient, task or night — so
circadian light follows you exactly where you are. A zone flagged
*sleep zone* tells the house someone sleeps there. Every field explains
itself inline, every value shows its default. Saving validates through
the same gate as the wizard, reloads the integration and keeps you on
screen.

<img src="docs/images/editor-room.png" alt="Living room card: room type and controllers, then one collapsible group per controller — Lighting with the sofa corner zone and its typed lamps, Shading, Heating and Tasks, each followed by its comfort ranges, and the people sleeping here" width="720"/>

<img src="docs/images/editor-shading.png" alt="Kitchen card, Shading group: the area's cover listed automatically with its compass direction and sun-hours band, above the comfort ranges" width="720"/>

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

<img src="docs/images/config-area_domains.png" alt="Setup step: domain switches per room — lighting, shading, heating, tasks, notifications" width="620"/>

Where shading is on, describe each window: which blind cover, which way
the facade faces, how far to close:

<img src="docs/images/config-area_windows.png" alt="Setup step: add a window with blind cover, facing azimuth slider and capture sector" width="620"/>

Finally wire door/passage sensors between neighbouring rooms so the
presence model knows where people can walk — then the hub is live:

<img src="docs/images/config-graph.png" alt="Setup step: passages — pick a door sensor and the two rooms it connects" width="620"/>

The finished hub looks like this:

<img src="docs/images/integration-entry.png" alt="The configured integration: Dynamic Environment with one controller device per room, 88 entities" width="720"/>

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
                                       # services, lighting + override window,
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
