# Dynamic Environment — Build Plan

HA integration (repo: `home-assistant-dynamic-environment`, domain: `dynamic_environment`)
that controls an entire house via rules: lighting, shading, heating, tasks and more.
Designed as a personal system with an option to go public (Marketplace, formerly HACS).

> **Language note (D-2026-19):** Everything is English-first — code, identifiers,
> the rule DSL, modes, roles and UI strings. German exists only in the translation
> layer (`translations/de.json`), including translated mode names.

Starting point: the legacy system (scripts.yaml/automations.yaml, label-driven) is **not**
migrated — tabula rasa. The legacy system stays active until parity is reached, then
switches off.

---

## 1. Architecture: layers instead of a script tree

```
Facts (world model)  →  Mode resolution  →  Rules (YAML)  →  Domain controllers  →  Devices
                            ▲                                        ▲
                     Alarmo bridge                            manual override
```

- **Facts** are normalized sensors (room/global) — the only language rules read.
- **Modes** are policy sets, not logic. Domains react to the resolved mode.
- **Rules** are declarative YAML files (`when/then`), interpreted by a guarded engine.
- **Domain controllers** only know their own devices (typed roles) and the intent.
- **Override**: manually operating a device sets an override window (time-based, not a label).

**No labels as configuration.** Membership = opt-out from the area's disposition,
roles = typed assignments in the integration's UI, graph = edge list.
Validation replaces convention (the `minimum_brightnes` class of bugs becomes impossible).

---

## 2. Mode hierarchy (3 levels)

| Level | Entity | Options | Resolution when Auto |
|---|---|---|---|
| **House** | `select.dynamic_environment_house_mode` | `Auto` \| `Active` \| `Evening` \| `Eco` \| `Away` \| `Holiday` \| `Sleep` \| `Manual` | Source priority: `Manual` (freezes) > Alarmo > time > presence; the hypothetical mode sensor names the day's face — `Morning`/`Active`/`Evening`/`Ambience` (D-2026-121) |
| **Room** (inhabited) | `select.dynamic_environment_<raum>_mode` | `Follow house` (default) \| all modes \| `Manual` | `Follow house` = inherit; anything else = own will |
| **Transit** | `select.dynamic_environment_<area>_mode` | `Auto (derive)` (default) \| all modes \| `Manual` | `Sleep` when all inhabited rooms sleep, otherwise the most active mode |

`Manual` at room/area level = domains of that area are off; at house level =
mode resolution is frozen. Rules always reference an explicit level
(`house.mode`, `area.mode`).

### Mode registry (configurable, with activity rank for transit derivation)

| Mode | Rank | Note |
|---|---|---|
| Sleep | 0 | |
| Eco / Eco | 1 | |
| Auto | 2 | |
| Focus | 3 | |
| Ambience | 4 | |
| Party | 5 | |
| Manual | — | rankless, override only |

---

## 3. Area classes

| Class | Examples | Auto behavior |
|---|---|---|
| `inhabited` (inhabited) | bedroom, living room | `Follow house` |
| `mixed` (mixed) | kitchen, dining room, office | starts transit-derived; after `promote_after_min` (default 10) of continuous presence → behaves like `inhabited`; falls back after `demote_after_min` absence (default 15, hysteresis) |
| `transit` | hallway, bathroom, stairs, storage | purely derived; never blinding; never self-triggers cleaning; heating: frost protection only |

"Promotion" means: the area counts as inhabited in the transit aggregation.

---

## 4. Person model and `consideration` (consideration)

Facts: `people_in_room`, `betten_occupied` (beds with sides, tied to persons),
`person_awake` (bed-side change + motion, time-confirmed).

`consideration` is a derived fact (D-2026-136), not a state machine of its
own: the room still sleeps — somebody measured in bed while the wake logic
holds the morning shut (wake band, alarm, D-2026-129/130) — or the room has
tucked itself in (auto night, D-2026-131). No two-person precondition, no
bed sensor required, no cap to configure.

While active, each domain is capped — no full day-mode switch:

| Domain | Cap |
|---|---|
| Lighting | task/ambient lights on the awake side only, brightness cap `consideration_dim_pct` (~12 %), main lights forbidden |
| Shading | blinds stay closed |
| Heating | `eco + consideration_delta` (~+1 K) only; full reheat waits for the *latest* wake time of the still-sleeping persons |
| Notifications | speakers `nie`, push only `critical` |
| Tasks | cleaning/run blocked |

Ends when the room's own night ends: a bed reports empty, a rung alarm runs
out, the wake band ends, or a tucked-in room rises again. One clock for the
night and its consideration.
Wake times are per person: `number.weckzeit_<person>` (+ weekend variant).

---

## 5. Domain catalog

| Domain | Version | Facts | Roles | Bounds (number entities) |
|---|---|---|---|---|
| Lighting | **v1** | mode, presence, zones, lux, circadian, consideration, override | main_light, ambient_light, task_light, night_light, presence, illuminance | lux_min/max, night_dim_cap, override_duration, consideration_dim_pct |
| Shading | **v1** | sun.elevation/azimuth, weather.state, lux, mode, window sectors (auto shading, D-2026-20) | blinds, window_contact, windows (per-window cover + azimuth) | shade_position, shade_lux_min/max |
| Heating | **v1** | see section 6 | thermostats, window_contact | eco_delta, eco_deep_delta, sleep_delta, eco_deep_min, quick_trip_min, resume_buffer_min, preset_hold_min, setback_hysteresis_k, frost_min, consideration_delta |
| Tasks | **v1** | graph+barriers, time windows, presence, energy_price (hard) | cleaner, power_sensor, contact | max_runtime, night_rest, time windows |
| Notifications | **v1** | presence per room, at-home, person→notify mapping | speaker, push_target | stillzeit (from/to), ducking_level |
| Ventilation | v2 | co2, humidity, dew point, rain/wind, windows | co2, feuchte, ventilator, window | co2_schwelle_ppm, luefte_min, **luefte_max**, feuchte_max, freigabe_min_aussen |
| Media | v2 | tv_playing, mode, presence, consideration | speaker, tv | ducking_level |
| Climate devices | v2 | humidity, pm, temperature | reiniger, entfeuchter | feuchte_schwelle |
| Energy/charging | v2 | energy_price (hard), pv (hard), soc | lader, consumption sensor | min_soc, preis_schwelle |

**Actor domains** (lighting, shading, heating, ventilation, media) regulate a state
continuously. **Task domains** (cleaning, laundry, EV charging, later mower/irrigation)
work through a queue with priorities, time windows and barrier/price conditions —
one scheduler, multiple task types.

Deliberately out of scope: alarm logic (Alarmo; consumed as fact `security` only),
safety-critical detectors (smoke/water = own automations; at most they provide facts).

---

## 6. Heating strategy (sweet spot)

Presets: `comfort` / `eco` / `eco_deep` / `sleep` / `frost`.

**Setback ladder** (the setback dilemma: deep only pays off when long):

| Situation | Action |
|---|---|
| away briefly (< `quick_trip_min` ~30) | nothing — the pre-departure preset holds (D-2026-87) |
| inhabited, empty > `eco_delay_min` | eco |
| area class `transit` | frost (non-configurable) |
| `house.mode = Away`, < `eco_deep_min` (~60) | eco (D-2026-87) |
| `house.mode = Away`, ≥ `eco_deep_min` | eco_deep |
| `house.mode = Sleep` | sleep (moderate) |

The Away minutes are the house's **continuous** Away duration
(`house.away_since`, persisted with the night latches so a restart
cannot reset a day trip into the quick-trip grace, D-2026-87).

**Reheat:** `vorlauf_min = (comfort − ist) / aufheiz_rate * 60 + resume_buffer_min`.
`aufheiz_rate` (K/h) is learned per room (ΔT/duration of genuine eco→comfort
transitions, rolling average, exposed as a sensor). `erwartete_praesenz_ab` per person
(wake times) plus a graph bonus (presence in the hallway = "here any second").
Reheat schedules against the *latest* person still asleep — `consideration` bridges the gap.

**Anti-thrash:** `preset_hold_min`, `setback_hysteresis_k`, `max_changes_per_day`.

**Energy price = hard fact** (`energy_price`, filled manually/externally). The cheap-window
rule ships as a disabled example; no tariff connector in v1.

Gate chain: `house.mode` (baseline) → `area.mode` (modification) → presence
(refinement) → class/frost-protection floor (non-configurable).

---

## 7. Notifications: urgency × mode

Every message carries `urgency ∈ {info, warning, critical}`. Modes define
channel grants; callers never query the mode themselves.

```yaml
channel_grants:
  Auto:         { push: info,     speaker: info }
  Focus: { push: warning,  speaker: nie }
  Sleep:     { push: critical, speaker: nie }
  Away:  { push: info,     speaker: nie }
stillzeit: ["22:30", "06:30"]
zurueckhaltung: { default: sammlung }   # morning digest possible
```

`ducking_level`: target volume (percent) to duck running media during announcements
or doorbell, per area.

---

## 8. Fact catalog

| Category | Facts |
|---|---|
| Area | class, mode (3 levels), occupied, occupied_since, lux, temperature, preset |
| Persons | people_in_room, bett_seiten_occupied, person_awake, consideration |
| House | house.mode, at-home, security (Alarmo fact) |
| Environment | weather.state (chosen weather entity), sun.elevation/azimuth, outdoor_lux, outdoor_temperature; co2/humidity/rain/wind (v2) |
| Energy | energy_price (hard, optional) |
| Infrastructure | graph edges + barrier states, aufheiz_rate (learned), expected wake time per person |

---

## 9. Rule YAML

Storage: user rulesets in `<config>/dynamic_environment/rulesets-user/*.yaml`
(survive updates, versionable via git). Since D-2026-21 the integration
itself ships **no** rules — the house baselines are controller behaviour,
and the DSL is for mode transitions and special overrides layered on top.

```yaml
- id: anti_glare                      # anti-glare
  domain: shading
  scope: area
  when:
    sun.elevation: [10, 45]
    weather.state: [sunny, partlycloudy]
    area.lux: { above: glare_lux_min }   # reference to a number-entity bound
    area.occupied: true
    house.mode: !not [Manual]
  then: { position: 40, reason: anti_glare }
  release:                            # release/restore behavior
    when: [{ sun.elevation: { below: 10 } }, { area.occupied: false }]
    return: open
```

```yaml
- id: heizung_eco
  domain: heating
  scope: area
  when:
    house.mode: [Away, Eco]
    or: { area.occupied_for_min: { above: eco_delay_min } }
  then: { preset: eco }
```

```yaml
- id: reheat                     # reheat
  domain: heating
  scope: area
  when:
    away_in_min: { below: vorlauf_min }
    area.preset: [eco, eco_deep, sleep]
  then: { preset: comfort, reason: reheat }
```

Semantics: lists = sets, `!not` negates, `or:` for disjunction, bound references as
bare words (resolved per area), `release` defines the restore behavior.

_The `reheat` example above is now the heating ladder's own baseline
(D-2026-21) — it stays here because a user rule overrides the ladder
exactly this way, which is also how a baseline is switched off._

---

## 10. Config entry / config flow

```
Entry "Dynamic Environment"
├─ global
│  ├─ weather_entity, security_entity (optional entities)
│  ├─ auto_groups: bool (default true — the house maintains its own
│  │   dashboard group helpers: rooms' lamps and blinds, floors' and
│  │   the house-wide aggregates; helper entries walked through the core
│  │   group config flow, marked with our unique id, D-2026-125;
│  │   groups follow the room, not the armament — a room with a
│  │   switched-off domain still groups its devices (D-2026-154),
│  │   configured devices count even outside the registry areas and
│  │   floors aggregate their rooms, activated rooms only (D-2026-155))
│  ├─ night_rest: [start, end]   (consideration_max_min deprecated, D-2026-136)
│  ├─ manual_release_h (global hand-control window, D-2026-62)
│  ├─ calm_release: bool (default true — the night's quiet return,
│  │   off hands every device back at its due moment, D-2026-149/152)
│  ├─ night_floor: °C (default 16 — room-health floor: below it a
│  │   waiting heating valve is fetched back if the ladder would
│  │   heat, D-2026-152)
│  ├─ time_profiles: [{ start, end, mode, when?, unless? }]
│  ├─ mode_scripts: [{ mode, entity }]         # D-2026-41/118
│  │          (scripts/scenes fired when the house *enters* a mode;
│  │          one script per mode — the entry itself is the trigger)
│  ├─ sleep_gate: [condition…]                  # D-2026-42/44/111
│  │          (an OR of condition nodes that defers time/alarm Sleep;
│  │          condition = {entity, is, for_min?} | {entity, attribute?,
│  │          op, value} | {time: {from?, to?, days?}} | {and|or|not: …}
│  │          — the automation stack, nestable; legacy rows {entity,
│  │          state, for_min} load as the state leaf)
│  ├─ persons: [{ person, wake_times: [{ days: [0–6], start, end }]
│  │              (the person's wake bands — from–to per weekday group,
│  │              D-2026-90; replaces wake_time/wake_time_weekend),
│  │              alarm (alarm-clock entity, ends the night — D-2026-24),
│  │              alarm_snooze_min (minutes a ringing alarm holds the
│  │              night from its first ring — D-2026-117; 0 = ends with it),
│  │              bedroom (area id — night-end applies there),
│  │              bed_sides: [{ name, side: left|right, entity }] }]
│  ├─ zones: { name: { presence: [], rooms: [area_id…], sleep: bool } }
│  │          (house-wide zone library, D-2026-74; the room's lamps join
│  │          through its entity settings, areas see a runtime view)
│  ├─ floors: { <ha_floor_id>: { cleaner, cleaning_calendar,
│  │            retry_min, attempts, ready_min } }     # D-2026-76/94/127/137/140
│  │          (one robot + one trigger + one retry policy per floor,
│  │          D-2026-76/94; how the robot cleans is its own business)
│  └─ areas:
│     └─ <area_id>                       (every HA area is a room by
│        │                                 default — the coordinator
│        │                                 materialises it, D-2026-77)
│        ├─ enabled: bool (false keeps the settings but leaves the runtime)
│        ├─ class: inhabited | mixed | transit
│        ├─ domains: { lighting: ✓, shading: ✓, heating: ✗, … }
│        ├─ membership: discovered − excluded (multi-select)
│        ├─ roles: main_light[], ambient_light[], task_light[], night_light[],
│        │          presence[], illuminance[], temperature[], thermostats[], speaker[] …
│        │          (explicit overrides — every entity in the HA area takes
│        │          part automatically, D-2026-75; roles that only *report*
│        │          — presence, illuminance, temperature — are perceived
│        │          whatever the room's domain switches armed, D-2026-153)
│        ├─ entities: { entity_id: { role, light_type, zone, kind,
│        │            sleep_aid?, noise? } }   # noise: silent|quiet|loud, D-2026-152
│        ├─ opt_out: [entity_id]  (the room's only "never touch" switch)
│        ├─ windows: [{ id, cover, kind, shading, night, contact, azimuth,
│        │              sector, position, pos_min/max (hard travel limits,
│        │              D-2026-84), vent_position (D-2026-88),
│        │              down_at/down_time, up_at/up_time (D-2026-60,
│        │              default "follow" the room — D-2026-89),
│        │              cover_position_mode (D-2026-66),
│        │              sun_sensor (the wall's own direct-sun witness,
│        │              D-2026-163) }]
│        ├─ night_down_at / night_up_at — the room's night rhythm
│        │   (dusk|dark|night_rest|time / dawn|morning|night_rest|time,
│        │   D-2026-89/91/92; time reads night_down_time/night_up_time;
│        │   replaces the retired night_blinds_at_dusk toggle)
│        ├─ mode_scripts: [{ mode, entity }]
│        │   (the room's own scripts for entering a mode — a room may
│        │   override the house mode, one script per mode, D-2026-111/118)
│        ├─ presence_sim: bool
│        │   (Holiday presence simulation: while the house is in Holiday
│        │   this room plays its evening — ambient lamps 18:00 until the
│        │   night rest begins, D-2026-123)
│        ├─ shade_partlycloudy: bool
│        │   (without an illuminance sensor the sky alone witnesses sun
│        │   shading: by default only a plain sunny sky, with this a
│        │   partly cloudy sky too, at the hedged sun-only strength,
│        │   D-2026-160)
│        ├─ sleep_gate: [condition…]
│        │   (conditions deferring this room's night rest: the room's
│        │   night is Sleep-mode + free gate, and lying in bed with
│        │   music running is not sleeping yet, D-2026-111)
│        ├─ prep_message / prep_urgency / prep_lead_min — what the
│        │   robot announces before a cleaning attempt in this room,
│        │   how loudly and how far ahead ({room} names the room;
│        │   no message, no announcement — D-2026-94)
│        ├─ bounds: number entities (per active domain)
│        └─ promote_after_min / demote_after_min (mixed hysteresis)
└─ graph (own level, not per area)
   └─ edges: [ { sensor: binary_sensor.tuer_x, between: [hallway, kitchen] } ]
```

Config flow steps:
1. Create (name) — **no legacy import**
2. Add areas + choose class
3. Per area: discovery proposal (filtered by device_class) → exclude
4. Per area: assign roles
5. Per area: zones (inhabited/mixed only)
6. Connections graph, global (edges; island warnings)
7. Per area: domain switches (+ house default)
8. Per area: bounds (number, min/max/step, active domains only)
9. Later: export/import buttons (services)

Runtime editing lives in the **Environment editor** panel (D-2026-23,
redesigned as a pure configuration surface in D-2026-26; round 24:
D-2026-74/75/76; round 25: D-2026-77/78/79/80): a **Global
configuration** heading with one card per topic (sources, night rest,
hand control, mode scripts, room transitions, the zone library), then
**every HA area as a room card inside its floor card** — all switched
on by default, everything opts out. Floor, room, controller-domain and
person blocks are **automation-style expandables**: header toggles
collapse them, the header's power switch disables the block. Devices
live **inside their controller's domain section** (lamps under
Lighting, covers under Blinds, …; other entities under "Sensors &
facts"), each row opening a **settings sheet** (right drawer on
desktop, bottom sheet on mobile) that holds the device's full editor —
light type and zone, the opening editor with compass and sun-height
band, sensor roles. Bounds sit under their domain. All validated
through the same `models.parse` gate as this wizard. Rules are no
longer edited in the panel; rulesets are YAML files with the same REST
validation.

**Export/import** (service `dynamic_environment.export` → one YAML dump of the entry
plus rulesets) = moving-house insurance.

Alarmo is a fact source only (bridge sensor from the alarm_armed trigger + mode);
the integration never arms the alarm itself.

---

## 11. Repo structure

```
home-assistant-dynamic-environment/
├── .gitignore · LICENSE · README.md · hacs.json
├── custom_components/dynamic_environment/
│   ├── manifest.json · __init__.py · const.py        # registries: modes, area classes, roles, defaults
│   ├── config_flow.py
│   ├── coordinator.py            # world model, mode resolution, graph state
│   ├── engine/
│   │   ├── __init__.py
│   │   ├── modes.py              # house→room→transit, aggregation, hysteresis
│   │   ├── rules.py              # interpreter (when/then, !not, oder, gates)
│   │   ├── graph.py              # adjacency + BFS (barriers)
│   │   ├── persons.py            # bed sides, person_awake, consideration
│   │   └── circadian.py          # central, for all domains
│   ├── domains/
│   │   ├── __init__.py · base.py                     # interface: facts_in → intent_out
│   │   ├── lighting.py · shading.py · heating.py
│   │   ├── notifications.py
│   │   └── tasks.py                               # queue: cleaner/laundry/EV
│   ├── entities/
│   │   ├── __init__.py
│   │   ├── select.py             # modes (3 levels)
│   │   ├── number.py             # bounds + wake times
│   │   ├── switch.py             # domain enables
│   │   ├── sensor.py             # facts: lux, occupied_since, aufheiz_rate,
│   │   │                         #   hypothetical mode (D-2026-120),
│   │   │                         #   temperature, effective mode, heating
│   │   │                         #   setpoint, away duration (D-2026-126),
│   │   │                         #   diagnostics pair (D-2026-65): per-area verdicts + house world
│   │   └── binary_sensor.py      # occupied, consideration, weather facts …
│   ├── editor.py + editor_panel/  # Environment editor (panel + REST, D-2026-18/-23)
│   ├── services.yaml             # reload, recompute, export, import
│   ├── strings.json + translations/{de,en}.json
│   └── icons.json
├── dashboards/dynamic_environment.yaml               # Lovelace card (P6)
├── docs/
│   └── PLAN.md · RULES.md · LEGACY-PARITY.md
└── tests/
    ├── test_rules.py · test_modes.py · test_graph.py · test_persons.py

# At runtime (not in the repo):
<config>/dynamic_environment/
├── rulesets-user/*.yaml
└── export_<datum>.yaml
```

Entity naming scheme: `select.dynamic_environment_<area>_mode`,
`number.dynamic_environment_<area>_lux_max`, `sensor.dynamic_environment_<area>_reheat_rate`.
The entity_id prefix stays language-independent (D-2026-06, anchored via
entity-registry pre-registration); the *display* name is translated per
trait — "Living Room Max Brightness" / "Wohnzimmer Max. Helligkeit"
(D-2026-22). Since D-2026-27 every configured area owns one integration
*device* named after its HA area and placed inside it, so the device
supplies the area half of the display name (`has_entity_name`) and each
room shows up with its facts and tunables on its own device page.
House-level entities stay device-less; registry entries no platform
provided (disabled controller, removed area) are pruned at setup.

---

## 12. Phases

| Phase | Content | Result | Status (2026-11-28) |
|---|---|---|---|
| P0 | Repo skeleton, manifest, const registries, empty flow pages | commitable scaffold | ✅ |
| P1 | Entry + config flow (areas, discovery, roles, graph), coordinator, reload service | system "sees" the house, does nothing | ✅ flow E2E in tests + live smoke |
| P2 | Mode hierarchy + entities + Alarmo bridge + consideration | modes incl. transit derivation usable | ✅ 84 entities live; bridge per D-2026-04 |
| P3 | Lighting domain (parity with legacy) + override windows + bounds | legacy lighting off → new one on (reversible) | ✅ live incl. override window + circadian pinned to legacy table |
| P4 | Rule interpreter + tasks (cleaning) + notifications | declarative rules live | ✅ live incl. user rulesets + demo vacuum (shipped default rulesets retired, D-2026-21) |
| P5 | Shading + heating (learned reheat rate) + export/import | full system incl. moving tool | ✅ live against demo cover/climate; import roundtrip tested |
| P6 | Docs, hacs.json polish, translations, Lovelace card | marketplace-ready (optional) | ✅ repairs + diagnostics + dashboard; CI workflow; graphical rule editor + sonnenkompass (D-2026-18) |

Verification baseline: 100 tests (unit + PHCC integration), end-to-end smoke
green from a fresh instance boot, docs examples compile against the real DSL.

---

## 13. Open points

1. **Alarmo**: ~~verify distinguishable panel states~~ — resolved at build
   (D-2026-04): the reference instance has no Alarmo/alarm panel at all, so the
   bridge is a generic optional `security_entity` (disabled by default) and is
   covered by an integration test instead of live Alarmo states.
2. **Weather entity choice** in the config flow (forecast quality of the available
   source) — still a user decision; the flow accepts any `weather.*` entity.
3. **aufheiz_rate learning**: ~~filter edge conditions~~ — implemented: ramps are
   dropped when a window contact opens or an override window is active during
   the warm-up (`heating._verunreinigt`).
4. **person_awake detection**: check reliability of bed-side sensors, otherwise fall
   back to motion + time window. The fallback *is* the implementation (motion +
   wake bands confirm the bed sensor); only long-term sensor reliability in
   the real house remains to be seen.
5. ~~i18n: German first, EN strings for the marketplace only in P6~~ — done in P6;
    corrected to HA convention (English `strings.json`/`en.json`, German
    `translations/de.json`, parity verified by key-set comparison).
6. **Non-metric instances**: temperature semantics are °C without
    `UnitSystem` conversion — documented v1 boundary (D-2026-17); a v2
    polish item converts at the fact-ingress/intent-egress edges.
7. **dynamic-environment-card**: a Lovelace card that builds room
   dashboards from the world model itself — facts on top, controllers
   below, rooms and layout managed through the Environment editor.
   The unconditional fact perception of D-2026-153 is its foundation
   (every room reports whatever sensors live in it); the card itself
   is not started.
