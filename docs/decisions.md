# Decisions Log

Every significant decision taken while building this integration, newest first.
The rationale is written so that future readers (human or AI) can retrace the
thinking without the original conversation. `docs/PLAN.md` remains the source
of truth for architecture; this file records the *why* and the deviations.

---

## D-2026-11 · Conventional Commits + pre-commit hooks

**Decision.** Commit messages follow Conventional Commits
(`feat|fix|refactor|test|docs|chore|perf|ci[(scope)]: text`, scopes are the
sub-package: `engine`, `domains`, `entities`, `config`, `rules`, `docs`, `repo`).
Hooks via `pre-commit`: ruff lint+format on staged Python, conventional message
check on commit-msg.

**Why.** The user asked to prepare the repo for future (partly AI-assisted)
collaboration. A machine-checkable message scheme keeps `git log` readable
without discipline; ruff keeps style out of review discussions.

**Install once.** `uv run pre-commit install --hook-type pre-commit --hook-type commit-msg`
(hooks only make sense in a dev checkout — HACS installs never touch them).

## D-2026-10 · Override detection via context (legacy lesson)

**Decision.** A manual device operation is detected the way the legacy system
detects it — `Context.parent_id is None` means "a human (UI/voice/physical
switch via direct service call) did this" — but instead of labeling the device,
it opens a time-boxed override window (`override_dauer` minutes, per area).
The integration remembers the context id of every service call it issues
itself, so its own writes never open an override.

**Why.** The legacy `ignoriert` label + `saver` timestamp combination is the
single most fragile part of the old system (labels as runtime state, global
"last_ignore_set" variable, manual re-triggers). A runtime-only window with a
configurable bound replaces it 1:1 and disappears on reload.

## D-2026-09 · Rule precedence and release semantics

**Decision.** Rules within a domain apply in file order; a later match
overrides an earlier one ("last match wins"). A rule with `aufhebung` is
*activated* while its `when` holds and *released* when any entry of
`aufhebung.wenn` holds (OR semantics); on release the `zurueck` token is fed
back to the domain controller (e.g. `zurueck: offen` re-opens blinds).
User rulesets override house-internal rulesets by loading the user directory
after the shipped one. *(Superseded by D-2026-21: no rulesets ship anymore,
so "last match wins" applies between user files only.)*

**Why.** Simple, debuggable ("which line fired?" is answered by the log) and
matches the plan's example rules. Priority numbers invite arms races.

## D-2026-08 · Circadian stays time-of-day (legacy parity), lux smoothing ported

**Decision.** The circadian curve is time-of-day based, using the legacy
shape: color temperature 1800 K → 6000 K (06:00 → 12:00) and back down
(12:00 → 21:30), brightness 60–100 % on the same curve, ambient variant
5–50 % brightness with saturation 70 → 30 → 70. Implemented once in
`engine/circadian.py` for all domains. The legacy lux pipeline (room median +
asymmetric EMA: fast dimming 70/30, storm override at >35 % drop, extremely
slow brightening 5 %, 5 % deadband) is ported as `engine/smoothing.py`.

**Why.** Parity with the proven legacy behavior was an explicit goal for P3;
a sun-elevation curve would change perceived behavior on day one. The lux
smoothing in particular encodes hard-won tuning (storm = react fast, dawn =
don't flicker) that the new system must not lose.

**Addendum (legacy parity cross-check).** Point-for-point against the legacy
`scripts.yaml` formulas (pinned in `test_circadian_legacy_table`): ramps
and anchors match exactly; two intentional deviations — the descent hits
the floor exactly at 21:30 (legacy's `/10` descent left a ~5 % step at the
21:30 cutoff) and the morning saturation is clamped to 70 (legacy briefly
reached 78 at 06:00). Both only change values in the last few minutes
before bedtime / first hour after wake by ≤ 200 K / ≤ 8 sat points.

## D-2026-07 · Pure-Python engine package

**Decision.** Everything computable without HA (mode resolution, graph BFS,
rücksicht state machine, circadian, smoothing, rule interpreter) lives in
`engine/` with zero HA imports and plain dataclasses in/out. The coordinator
is the only module translating HA state ⇄ engine data.

**Why.** The whole rule/mode logic can be unit-tested in milliseconds without
booting HA, and the semantics stay reviewable. This also prevents accidental
API drift: engine code cannot call `hass.services`.

## D-2026-06 · Entity naming scheme

**Decision.** All entities get the explicit name
`"Dynamic Environment <flaeche_id> <Merkmal>"` (e.g.
`select.dynamic_environment_wohnzimmer_mode`), per PLAN §11. German display
names come from translations via `translation_key` where useful.

**Why.** Greppability and collision safety against the legacy helpers
(`input_select.wohnzimmermodus` …). Device-based naming would produce
`select.wohnzimmer_mode`-style ids that clash conceptually with legacy
entities during the parallel-run phase.

## D-2026-05 · Configuration lives entirely in `entry.data` (versioned)

**Decision.** One config entry holds the complete configuration (global,
areas, graph) as a versioned dict (`CONFIG_VERSION`). `models.parse()/dump()`
are the only readers/writers. Number entities (bounds) and selects (modes)
write through the coordinator, which persists via `async_update_entry`
**without** scheduling a reload; internal listeners get an updated
`HouseConfig` immediately.

**Why.** Export/import ("moving-house insurance", PLAN §10) then means one
YAML dump of entry.data + rulesets. Reload-on-every-bound-change would churn
entities constantly; the internal update path avoids that while keeping
`entry.data` the single persisted truth.

**Addendum (learned values persist silently).** Bookkeeping writes that
ride the same store — learned `reheat_rate`, `comfort_temp`, the cleaning
run lock — persist via `mutate(..., notify=False)`: the caller has already
applied the runtime effect, and a full config-change fan-out for them once
fed the flushing tick back into itself (storm found by the live smoke).
User-facing config writes keep notifying.

**v1 limitation.** The coordinator rebuilds runtime, rules and subscriptions
on every config change, but the entity *platforms* register their per-area
entities at setup only. An import that adds or removes areas is fully
effective for automation behavior; the number/select entities for the new
areas (or stale ones) need one config-entry reload. Acceptable while the
config flow is the primary editing path (D-2026-12).

## D-2026-04 · Alarmo bridge becomes a generic "security fact" (disabled default)

**Decision.** The live instance (inspected 2026-11-27, HA 2026.11.3) has
**no** Alarmo and no alarm_control_panel entity at all. The house-mode alarm
source is therefore configured as: optional `security_entity` (any entity) +
`security_armed_state` (default `armed_away`) + mode mapping; ships disabled.
When set, the mapped mode acts as the `alarm` source in the priority chain
(Manuell > alarm > time > presence).

**Why.** PLAN §2/§10 assumed Alarmo ("verify distinguishable panel states
during build" — open point 1). Verification result: there is no alarm to
bridge today, so we keep the hook without making Alarmo a hidden dependency.

## D-2026-03 · Barriers fail open

**Decision.** A graph edge whose barrier sensor state is unknown/unavailable
counts as passable. Explicit closed state blocks BFS reachability.

**Why.** A dead Zigbee contact must not freeze cleaning scheduling or the
"where is the robot" logic for the whole house; a wrong path is recoverable,
a house-wide deadlock is not.

## D-2026-02 · Mode registry: ranks and tie-breaking

**Decision.** Ranks per PLAN §2 (Schlafen 0, Energiespar 1, Auto 2,
Konzentriert 3, Ambiente 4, Party 5). `Abwesenheit` gets rank 0 (shares the
rest rank with Schlafen). Transit derivation: maximum rank among areas that
count as inhabited; areas on `Manuell` are excluded; ties prefer the current
house mode, then a fixed order (Auto → Energiespar → Abwesenheit → Schlafen
→ Konzentriert → Ambiente → Party).

**Why.** The plan left `Abwesenheit` out of the rank table. Deriving "no
activity anywhere + nobody home" must not invent activity, so it sits at the
bottom; the house-mode tiebreak prevents flickering between Schlafen and
Abwesenheit, which both mean "house at rest".

## D-2026-01 · Dev/test environment without Docker

**Decision.** Development runs in a `uv`-managed venv (`.venv`, Python 3.14.2)
with `homeassistant==2026.11.3` — the exact version of the production
instance — plus `pytest-homeassistant-custom-component`. The live test
instance runs from the same venv on **port 8124** with a scratch config dir;
the production instance is only ever contacted through read-only REST/WS
APIs and (one-time, per user grant) read-only SSH to inspect legacy YAML.

**Why.** No Docker daemon is reachable in this WSL (no root). A venv pinned
to the production HA version gives *better* fidelity than a "stable" Docker
image and lets tests import the integration directly. `pip`'s default mirror
here is stale (max 2025.1.x), hence installs pin `--index-url https://pypi.org/simple`
via uv defaults.

## D-2026-00 · Scope for the autonomous build (night 2026-11-27 → 28)

**Decision.** Implement P0→P5 of the plan as far as possible with green
tests, prioritizing: config model → engine (+unit tests) → coordinator and
entities → config flow → domain controllers (licht, heizung, beschattung,
benachrichtigung, aufgaben) → rulesets → live smoke test on the test
instance. The Lovelace dashboard (P6) is skipped if time runs out; English
code/docs with German-first UI strings as required by AGENTS.md.

**Why.** Explicit instruction: decide alone, document decisions, mind the
architecture, avoid duplication, do not touch the production instance.

## D-2026-08a · Addendum: lux deadband applies to the raw change (2026-11-27)

While porting the legacy smoothing templates we found a quirk: the legacy
comparison applied the 5 % deadband to the *smoothed* value, so slow
brightening over hours never crossed the gate and lights updated late.
The ported `LuxSmoother` therefore applies the deadband to the raw
candidate change instead of the smoothed result; median filtering and the
EMA behaviour are otherwise 1:1.

## D-2026-12 · Config flow ships condensed (v1 steps)

**Decision.** The flow implements plan §10 as: user → global (weather,
security) → bereiche (multi-select of HA areas) → per area: klasse →
rollen (discovery proposal with opt-out) → domains. Zones, person/bett
configuration, time profiles and per-bound tuning are **not** flow steps
in v1 — they are edited via number entities (bounds), reconfigure/export-
import (layout) or YAML later. The graph step loops one edge at a time
and warns about islands before ``anlegen``.

**Why.** A 20-step wizard is miserable in the HA UI; every omitted step
has a non-broken default (empty zones, default bounds, no time profiles).
Bounds as number entities were already a plan decision (D-2026-05 makes
them live-editable without reload).

## D-2026-13 · Dedup is entity-scoped; override close purges the cache

**Decision.** `DomainController.issue` deduplicates per
``(service domain, service, target entities)`` — identical payloads for
two different areas can never swallow each other. When a human-override
window closes, the lighting controller drops all cached signatures for
that area's entities (`purge_entity_cache`) so the next automatic tick
re-asserts the look: the human may have changed anything during the
window, and HA state (not our memory) is the truth (consistent with
D-2026-10).

## D-2026-14 · Live smoke test: HA 2026 REST/first-boot findings

**Context.** The first real boot of the integration (not PHCC) surfaced
several HA 2026 specifics worth recording for anyone scripting an
instance.

**Findings (all now implemented in `scripts/`).**

- `server_port` in `http:` YAML is a *pending* config change in 2026: if
  nobody confirms it in the UI, HA reverts it after 5 minutes **and
  restarts** (exit code 100 looks like a crash). The test instance
  simply listens on the default 8123.
- The password grant on `/auth/token` is gone. Scripted login goes
  through `POST /auth/login_flow` (requires a same-origin URL as
  `client_id` per IndieAuth) → `type: create_entry` whose `result` is an
  auth code → exchanged at `/auth/token` **as form data**.
- The area registry is WebSocket-only in this build (`config/area_registry/*`).
- `EntityRegistry.entities` maps id → entry; iterating it yields strings
  (hit in the discovery helper; use `.values()`).
- Blocking file I/O in `async_setup_entry` is now flagged; ruleset
  loading moved to an executor job.
- A template light whose backend is driven via `call_service` shows the
  light state change with `parent_id=None` — indistinguishable from a
  human at the wall. That is accepted behavior (a physical switch looks
  the same); the smoke test therefore ends override windows by emptying
  the room, which is exactly the legacy "empty room is a fresh start"
  path (fixed in `licht.tick` alongside).

## D-2026-15 · Tasks (cleaning) v1: single-lane scheduler

**Decision.** The `aufgaben` domain ships as one house-wide scheduler with
a single lane: at most one vacuum runs at a time; candidate areas (empty,
no rücksicht, cleaner role present, inside `zeit_start_stunde`/
`zeit_ende_stunde`, last finish older than `intervall_stunden`) are
ordered oldest-finished-first. A run ends on docked/idle after having
cleaned, on `max_laufzeit` (forced `return_to_base`), on a never-left
dock (10 min grace), or when rücksicht/the time window close — the end
also purges the entity's issue-dedup cache (D-2026-13) so the next run
re-issues. Rule intents: `an: false` stops a run, `an: true` re-queues.

**Why.** The plan (§5) calls for one queue scheduler for all task
domains; cleaning is the only v1 task type, so the queue collapses to a
priority order over areas plus a single active-run lock. Run
bookkeeping is intentionally in-memory — a restart shifts the next run
by at most one interval, and persisting it would mean a new store
section for no real benefit in v1.

**Correction (live smoke).** Runs start with `vacuum.start`, not
`vacuum.turn_on`: no demo vacuum implements `turn_on`, and many real
robot vacuums do not either — `start` is the canonical begin-cleaning
service.

## D-2026-16 · Rule intents are imperative; dedup is intent-scoped

**Decision.** A matching rule intent is re-issued whenever the intent
itself changes (action mapping or target set) — the controller purges the
entity dedup cache first, so a stale cached command can never swallow the
rule's demand. While the *identical* intent keeps matching, the controller
holds (one service call, no spam). When the intent lapses, the cache is
purged again so the automatic behavior re-asserts against whatever the
rule did (extends D-2026-13).

**Found by.** The live user-ruleset smoke step, which also exposed that
the rules loader received ``str(hass.config.path)`` (the bound method!)
instead of the directory — user rulesets had never actually loaded. The
PHCC suite shares one ``testing_config`` directory across tests, so tests
that write rulesets must clean up in ``finally``.

## D-2026-16a · Heating intents follow the same imperative rule

**Decision.** `HeizungController` mirrors D-2026-16: an identical rule
intent holds (anti-thrash exists exactly for that), a *changed* intent
clears the preset hold and the issue dedup cache and re-issues
(`climate.set_temperature`), and a *lapsed* intent releases both so the
stufenleiter re-asserts against whatever the rule left behind. Without
this, a rule could never override a write that happened within the
`preset_halt_min` window — the live demo-climate smoke exposed exactly
that dead end.

## D-2026-13a · Issue dedup is last-command-per-entity

**Decision.** `DomainController.issue` keys its dedup by the *set* of
target entities and keeps only the last command per entity: issuing any
different command to an overlapping entity drops all other cached entries
for that domain. Consequence: an on→off→on cycle at identical payloads
physically re-issues (the previous key shape treated a whole-room
``turn_off`` and a per-lamp ``turn_on`` as unrelated worlds, and the
second visit to a room stayed dark). Consecutive *identical* commands are
still held — that remains the anti-spam guarantee. Supersedes the
event-by-event purge list of D-2026-13 (purging stays valid for changes
the controller did not cause).

## D-2026-17 · Temperatures are °C-first; non-metric instances are out of scope for v1

**Decision.** All temperature semantics in the engine — learned
`comfort_temp`, eco offsets, `reheat_rate` (K/h), bound ranges — are
Celsius. The heating controller reads and writes `temperature` attributes
raw, without `UnitSystem` conversion, so an instance running
`us_customary` units would apply a 2 °F offset where 2 °C is meant.
v1 does not convert: the integration is German-first (legacy parity was
cross-checked against a °C house) and a metric-instance requirement is the
honest support boundary for a 0.x release.

**Consequence.** State it in the user docs (README install note, PLAN open
point); revisit as a v2 polish item (convert at the fact-ingress and
intent-egress edges only — the engine itself stays unitless). Found by the
live smoke after a scratch instance was flipped to US units during
onboarding click-through: the eco intent computed 68 − 2 = 66 and drove
the demo climate to 66 °F.

## D-2026-18 · Rule editor: build-step-free panel, server-side YAML, sun compass

**Decision.** Users must never be forced to hand-write rule YAML. The
editor is a `panel_custom` integration panel (`require_admin`) whose UI is
plain ES-module JavaScript shipped inside the package — no bundler, no
npm dependency, no build step in CI; HA loads it straight from a static
path. A small authenticated REST API (`/api/dynamic_environment_editor`)
lists, reads, validates and writes user rulesets; the built-in
`rulesets_hausintern/` files are exposed read-only and can be copied.

**Decision (round trip).** The browser edits structured JSON and never
generates YAML itself: the server serializes with a matching dumper and —
this is the load-bearing part — writes are rejected unless
`load_rules()` accepts the result, so the editor cannot push a broken
file into the engine (and into the repairs issue). The `!not` tag
travels as the JSON-safe dict `{"!not": …}` in both directions.

**Decision (schema pin).** `GET …/schema` serves the machine-readable
DSL description (facts × scope, operators per type, per-domain `then`
keys, `aufhebung` tokens) that the UI renders from. Tests pin that schema
against the real interpreter (every fact + probe matcher must compile as
a rule) and against the fact tables of docs/RULES.md, so the editor
cannot silently drift away from the engine or the docs.

**Decision (sonnenkompass).** Sun azimuth conditions are the one DSL
piece people cannot fill out blind — most users have no compass and no
feel for azimuth degrees. The editor therefore offers a dialog where a
draggable facade needle (or one of eight direction chips) becomes the
matcher: sector ±45° (main side) or ±90° (both sides of the wall), the
day's sun path computed from the instance's latitude, the live position
from `sun.sun`, and a plain-text answer ("today direct sun roughly
08:50–15:30"). A sector wrapping over north is emitted as the `oder`
pair the DSL expects — knowledge the user should not need.

**Consequence.** Two extra files ride along in the package
(`editor.py`, `editor_panel/`); they stay admin-only and are never
required for rule execution. The panel JS is intentionally not
transpiled — HA's browser baseline already covers ES modules.

## D-2026-19 · English-first everywhere; German is a translation concern

**Context.** The project started German-first: DSL keywords (`wenn`, `dann`,
`aufhebung`), mode names, roles, domain ids, entity ids and even file names
were German, with the argument that the DSL is our own invention. In practice
this hurt: every code sample, doc, error message and editor string needed two
languages at once, HA platform conventions (English `strings.json` +
`en.json`) clashed with German config keys, and sharing or upstreaming
anything meant translating the *product* itself, not just its UI.

**Decision.** Everything is English-first from now on — code, identifiers,
the rule DSL (`when`/`then`/`release`, `or`/`and`, operators
`above`/`at_least`/`below`/`at_most`/`between`/`equals`/`not_equals`), modes
(`Auto`/`Eco`/`Away`/`Sleep`/`Focus`/`Ambience`/`Party`/`Manual`), classes
(`inhabited`/`mixed`/`transit`), domains (`lighting`/`shading`/`heating`/
`tasks`/`notifications`), roles, fact keys (`area.*`, `house.*`, `sun.*`),
entity object-ids, service names and file names (`rulesets_builtin/`).
German exists **only** in the translation layer: `translations/de.json`
carries the UI strings *and* the translated mode names via
`entity.select.house_mode.state` / `entity.select.area_mode.state` plus
`translation_key` on the select entities. The `!not` tag keeps its name.

**Supersedes.** The "German-first" language note of D-2026-01 (and every
earlier entry that mentions German DSL tokens). Those entries stay as
history; their German tokens are to be read as their English equivalents.

**Consequence.** A breaking rename of all persisted data: ruleset YAMLs,
`<config>/dynamic_environment/` layouts and dashboards written before this
flip must be re-exported/rewritten. Accepted — nothing was released and the
legacy system remains the only installed prior art. Legacy automation names
quoted in docstrings (e.g. `deaktivierte_lampe_aktivieren`) stay German:
they are proper nouns of the old system, not our DSL.

## D-2026-20 · Windows are configuration: per-window cover + azimuth, lux-coupled closing

**Context.** Shading v1 was pure DSL (`anti_glare` rule: sun sector and lux
written per ruleset). In practice every household answers the same three
questions per window — which blind, which direction does the glass face, how
far should it go down — and almost nobody can fill in azimuth degrees from
memory. Encoding that as rules repeated the same `when` block per area and
hid the *geometry* of the house in rule syntax.

**Decision.** Windows become first-class configuration
(`AreaConfig.windows`, D-2026-20): each window carries its own blind
`cover`, its facing `azimuth` (0 = north, clockwise) and a capture
`sector` (default 90° = both sides of the wall). An optional per-window
`position` overrides the area's `shade_position` bound, and `pos_min`/
`pos_max` clamp the result. The shading controller runs two paths: a live
rule intent still wins (and drives the `blinds` role covers); with no
intent, *auto shading* engages window by window — sun above 2°, weather
sunny/partlycloudy (when configured), azimuth inside the sector — and the
closing scales linearly with room brightness between `shade_lux_min`
(stays open) and `shade_lux_max` (full target). Guards: open window contact
holds everything, Manual house mode and per-area override freeze the pass;
unchanged positions are never re-sent.

**Decision (bounds).** The shading bounds become `shade_position` (default
40 %), `shade_lux_min` (2000 lx) and `shade_lux_max` (20000 lx); the old
`glare_lux_*` and `sun_angle_*` bounds and the shipped `anti_glare` ruleset
are dropped — the sector geometry moved into the window config, so the
rule would only re-express it.

**Decision (compass).** The rule editor gains a Windows dialog (admin, same
save-only-if-valid gate through the full config parse) where the sun
compass sets direction *and* sector of a window: the needle answers
"which way does my façade face?" and the dialog converts its between/OR
result into centre azimuth + width. The config flow asks the same question
crudely (cover + degrees) for the first pass; the compass refines it.

**Consequence.** `windows` rides through dump/parse, export/import and
diagnostics; a window cover that is also a `blinds`/`window_contact` role
entity in the same area is rejected — one actuator, one owner.

---

## D-2026-21 · Baselines out of the DSL — zero shipped rules

**Decision.** The three shipped rulesets (`base_light`, `heating_basics`,
`night_rest`) and the whole `rulesets_builtin/` mechanism are removed; the
runtime loads *only* user files from `<config>/dynamic_environment/rulesets-user/`.
Their four rules became first-class controller/config behaviour:

| former rule | new home | knob |
|---|---|---|
| `transit_auto` | lighting tick: an occupied transit room gets the full circadian look regardless of lux | new bound `transit_dim_frac` (0.9) |
| `consideration_cap` | lighting tick: consideration → night lights only at `consideration_dim_pct`; without night lights the capped look takes over (main lights stay forbidden, §5) | existing `consideration_dim_pct` |
| `reheat` | heating ladder: any setback outcome (eco / eco_deep / sleep, incl. the kurz_weg hold) is upgraded to comfort once presence is expected within the lead time — learned ramp, floored by the bound | new bound `reheat_lead_min` (45 min, 0 = learned only) |
| `night_rest_blinds` | shading `_night_rest`: close at ≤ −4°, open again at ≥ +2°, hold inside the twilight band (latched per area) | new bound `night_blind_position` (100 %, 0 disables) |

**Why.** User brief: *"Das Regelset muss minimiert werden."* The DSL exists
for what cannot be known declaratively — mode transitions and one-off
overrides. The baselines were the opposite: universal behaviour every house
gets anyway, modelled in YAML, which forced the editor to keep a read-only
"Built-in" group + copy button alive just to show them. Two of the four
rules also had partial native twins in the controllers already
(`consideration` caps, learned reheat) — the rule *overrode* logic that
should own it. D-2026-20 (anti_glare → window config) was the successful
precedent.

**Details.**
- Override semantics survive: controllers consult the rule intent *before*
  any baseline, so a user rule still wins wherever a baseline runs — which
  is also how a baseline gets switched off per room. Only the "user file
  after shipped file" precedence *between* rule sets disappeared; with zero
  shipped rules there is nothing left to override (amends D-2026-09).
- Documented simplifications vs. the old rules: the transit and
  consideration baselines now respect the mode ladder (Away/Sleep paths and
  the empty-room rule win first), and the transit light no longer hard-gates
  `house.mode != Manual` — the mode machinery already covers Manual. The
  reheat baseline unifies the crude 45-min rule with the learned-ramp reheat
  into one mechanism (`away_in_min ≤ max(bound, ramp)`), Active in every
  house mode except Manual.
- Night rest never *opens* covers that were never closed — a fresh install
  at dawn sends nothing; the latch opens only after a dusk decision (matches
  the old rule, whose `release` only existed after activation).
- The editor shrinks with it: no Built-in group, no copy button, no
  read-only plumbing (≈60 lines of panel.js, the REST `read_only` flag);
  the file picker is "My rulesets" only. The sun compass and elevation
  presets helpers are untouched.
- New bounds are additive; stored configs keep working through the BOUNDS
  default merge (no config version bump).

**Verification.** New `tests/test_domains.py` — 14 pure unit tests over the
four baselines (reheat matrix incl. learned-vs-bound lead, consideration
night-light-only, night-rest hysteresis + guards, bound-0 disable); night
rest and transit presence light wired through the real coordinator in
`test_integration.py`; diagnostics now pin `rules.loaded == []`. 100 tests
green.

## D-2026-22 · Translated display names, integration name out of the UI

**Context.** User feedback on 0.1.0: entity names like
`dynamic_environment Living Room lux_max` are unreadable, repeat the
integration name and are not translated ("Friendly Names z. B.
»Wohnzimmer Max. Helligkeit«").

**Decision.** Split the two jobs the old technical name did alone:

- **entity_id** keeps the `dynamic_environment_<area>_<trait>` scheme
  (D-2026-06) — greppable, collision-safe, *identical in every language*.
  It is anchored by pre-creating the entity-registry entries with an
  explicit `suggested_object_id` (`entities.async_precreate`) before the
  platform adds the entities. Without that anchor HA would slug fresh
  entity_ids from the *translated* name whenever
  `hass.config.language ∈ NATIVE_ENTITY_IDS` (e.g. `de`).
- **Display name** is resolved from the per-trait `translation_key`
  (`entity.<platform>.<key>.name` in `strings.json`) with the HA area
  registry name as `{area}` placeholder. No `_attr_name` — HA's
  `Entity.name` prefers an explicit `_attr_name` over translations.

All 41 entity kinds (28 bounds, 5 domain switches, 2 selects, 6 sensors,
3 binary sensors) got EN names in `strings.json`/`en.json` and DE names
in `de.json`; the previously dead `select.*.name` entries became live.
`entity_name()` → `technical_name()` (entity_id anchor only).

**Notes.** `original_name`/friendly_name refresh on the next entry
reload for existing installs; entity_ids never change (registry wins on
unique_id). Area renames reflect after an integration reload.
`tests/test_naming.py` pins parity: every translation key exists in all
three i18n files with matching `{area}` placeholders; EN `strings.json`
is the master for `en.json`.

**Verification.** New integration tests assert EN and (with
`hass.config.language = "de"`) DE friendly_names with stable ids; smoke
run against a fresh German instance shows all 92 entities German-named,
zero `dynamic_environment` strings in display names. 107 tests green.

## D-2026-23 · Environment editor: the whole house becomes editable at runtime

**Context.** User feedback on 0.1.0: the wizard's choices are carved in
stone — there is no way to add/remove areas later, to edit entities per
area (roles, covers, zones…), to configure zones or persons, or to see
what any setting means. "Regel-Editor" undersells what it must become.

**Decision.** The panel grows into an **Environment editor** (sidebar
title in English, UI strings fully localized via the integration
translations): tabs for *Areas* (full per-area CRUD incl. zones and
bounds), *People & sleep*, *Windows* (the D-2026-20 dialog) and *Rules*
(the existing builder).

- **One config REST endpoint** — `GET/POST …/editor/config`:
  GET returns the raw `entry.data` plus the HA area registry (unconfigured
  areas offered, deleted-but-configured areas still visible); POST runs
  the complete candidate through `models.parse` — the same gate as the
  config flow, `store.mutate` and the import service — persists via
  `async_update_entry` and reloads the entry so added areas get their
  entities and removed ones lose them. Rejection answers **422** with the
  validation message; nothing is stored on failure.
- **Unknown keys survive**: the panel mutates the GET payload in place
  (YAML-imported extras like `speaker_service` are never dropped).
- **Registry pruning**: dropping an area in the editor also removes its
  entity-registry entries (`_prune_removed_areas` by unique-id prefix),
  instead of leaving `unavailable` orphans behind.
- **Help texts** (feedback "Erklärungen für jede Einstellung") live in
  the i18n files under `editor.*` — labels *and* one-line explanations
  per field, incl. per-bound explanations. The panel fetches them from
  `GET …/editor/strings?lang=` (strings.json master deep-merged with the
  language file), so the editor follows the user's HA language without
  relying on `/local/` serving.
- No reconfigure config-flow step: the editor is the config surface;
  the wizard remains the guided first run.

**Shipped (same day).** Tabs *Areas* / *People & sleep* / *Rules* with
the config tabs mutating the GET payload in place and a shared "Save
configuration" action (POST → validate → reload → refetch, dirty marker
in the footer). The config GET additionally returns `proposals` (the
config-flow discovery reused) and `meta` (classes, domains, role specs,
bound ranges) so the panel needs no second source of truth. The panel
now **survives entry reloads** — it is registered once per HA run and
no longer torn down on unload, so saving a configuration keeps the user
on screen (`test_editor_config_api` pins this; headless browser check
covers the full toggle → save → server round trip in EN and DE). Every
visible string — footer, windows and compass dialogs, rule builder,
placeholders, empty states, status messages — comes from the `editor.*`
catalogue, so the panel follows the user's HA language completely.

**Verification.** `tests/test_editor.py::test_editor_config_api`:
area add/drop with entity lifecycle, 422-without-side-effects, persons
and zones round trip, panel-still-registered after reload;
`test_editor_strings_api` for the localized UI strings endpoint.

## D-2026-24 · When does the night end? Alarms, bedrooms and sleep zones

**Context.** User feedback: the compass alone doesn't tell the system
when people get up, and zones could not be configured anywhere —
including the one piece of info a zone exists for: "here, someone
sleeps".

**Decision.** Three additive sources, all editable, all optional:

- **`person.alarm`** — an alarm-clock entity (`binary_sensor`,
  `alarm_control_panel`, …). While it is on (HA on-states), that
  person's night is over: their bed sides count as awake, the bedroom's
  `away_in_min` becomes 0 (reheat lead fires immediately), and the alarm
  doubles as motion for the wake detection. When the alarm entity turns
  off, the `wake_time` heuristic takes over again. The entity is added
  to the watch set, so this reacts instantly.
- **`person.bedroom`** — the area id where the person sleeps. The area's
  night-end derivation (`away_in_min`) now applies to the *assigned*
  area even without bed-side sensors; bed sides keep their extra role in
  the consideration computation.
- **`zone.sleep`** — a zone flagged as sleep zone means: occupied →
  someone sleeps in this area. It synthesizes a sleeping bed side for
  the consideration computation (guest on the sofa corner now dims the
  rest of the room once a second person is up and about) and feeds the
  new boolean **`area.sleeping`** fact — true for an asleep bed side or
  an occupied sleep zone — surfaced as
  `binary_sensor.dynamic_environment_<area>_sleeping` and as a rule
  fact.

Both new person fields and the zone flag round-trip through
parse/dump/diagnostics; `person.bedroom` must name a configured area
(semantic validation), and sleep zones obey the existing
"no zones in transit areas" rule.

**Fix.** The coordinator fed the wake-state update as `bett_belegt=`
while `PersonAwakeState.update` expects `bed_occupied=` — a latent
`TypeError` for every configured bed side (bed sides had never been
integration-tested). Now covered by a real integration test.

**Verification.** `test_sleeping_zone_and_alarm_end_the_night` (bed
side → sleeping, sleep zone → sleeping, alarm on → `away_in_min == 0`,
alarm off → wake-time heuristic resumes); models round trip + semantic
validation for the new fields.

## D-2026-25 · The compass dialog reads the real phone compass

**Context.** User feedback: "which way does my façade face?" is answered
by dragging a needle — but everyone holding a phone at the window *has*
a compass. Aligning a rule to the sun deserved the real bearing.

**Decision.** `phoneCompassControl()` in the shared compass module adds a
"📱 Start compass" row to the façade dialog: it listens to
`deviceorientation` (`webkitCompassHeading` on iOS — started behind the
required `requestPermission()` user-gesture prompt — or absolute
`alpha` elsewhere), smooths the last eight samples with a circular mean
(jitter-proof and wrap-safe around north) and shows a live needle plus
"Facing 135° · Southeast". The façade needle follows live while running;
"Use direction" adopts the current bearing. The control renders only in
secure contexts where `DeviceOrientationEvent` exists (plain-http LAN
installs and compass-less browsers see nothing), a 3 s first-signal
timeout explains devices that stay silent, empty pre-events are
tolerated, and a containment watchdog detaches the listener when the
dialog closes.

Also fixes the long-standing truncated direction names ("theast",
"thwest") in the compass info line.

**Verification.** Headless run drives the full path with simulated
orientation events: start → fake east (absolute alpha 270) → "Facing 90°
· East" → adopt moves the needle to 90° → stop detaches (later events
change nothing). Desktop gating verified in headless Chromium (control
renders in secure context; no-signal path covered by the timeout).

## D-2026-26 · The editor becomes a pure configuration surface

**Context.** User feedback after the localisation round: the editor still
*felt* like a rule editor — rules dominated it, blinds had to be
re-assigned even though their HA area already says where they live,
zone lights had no type, persons lived on their own tab, rooms could not
be added later, and nowhere did the UI explain itself ("Ich will nicht
immer erst die DOCS öffnen müssen").

**Decision.** The *panel* drops the Rules and People tabs entirely and
becomes one page of configuration: a global card (weather, alarm panel,
night rest, consideration cap, global exceptions) plus one collapsible
card per room — every room visible at once, rooms added and removed
right there. Inside a room: type and controllers, zones whose lights
carry a **type** (`main`/`ambient`/`task`/`night`, so a zone lamp behaves
exactly like that light role without touching roles), shading rows that
are **auto-filled from the covers in the HA area** (never re-assigned —
each row only sets orientation via the compass and, when shading is on,
a sun-elevation band — also compass), comfort ranges, and the people
sleeping *in this room* with their wake times, alarm and bed sides.
Domain-filtered entity pickers everywhere (item: "wenn möglich direkt
die entsprechende Domain filtern").

The rules **engine, files and REST endpoints stay** — the baselines are
implemented as rules and removing the DSL from the product would be a
near-irreversible change the feedback did not clearly ask for; only the
editor UI stops showing rules. Assumption recorded: the user asked for
"nurnoch Konfigurationen" *in the editor*; raw YAML remains for power
users.

Config-model additions that the new UI needs:

- `global.excluded_entities` — global exceptions: entities that opt out
  of the framework *although* their HA area is configured. The parsed
  runtime view (`AreaConfig.role()`, `participates()`, the
  coordinator's watch-set, person/bed/alarm handling, discovery
  proposals) skips them; the **raw entry keeps them where they are**, so
  un-excluding is lossless and the exclusion never silently rewrites
  user config.
- Zone lights are typed (`ZoneLight{entity,type}`); a plain string still
  parses (legacy → type `main`). A zone light's type joins the same look
  behaviour as the identically named light role; `night`-typed zone
  lamps act as night lights under consideration/Sleep mode.
- Windows gained `elev_min`/`elev_max` — an optional sun-elevation band
  that narrows *when* a window shades (set via the elevation compass);
  night rest now also drives an area's window covers, so a room shaded
  purely through windows still blacks out at night (blinds roles stay
  supported for legacy configs).

**Verification.** Model round trips (typed lights, bands, exclusions),
watch-set and house-fact drops for excluded entities, editor config API
writing typed lights/exclusions, discovery following **device-inherited**
areas (the registry area alone hides entities of device-backed
integrations — fixed in discovery, coordinator bed areas and the panel
pickers), full suite green. Live UI check (headless browser, EN and DE):
every feedback point — sidebar title, tab-less one-page configuration,
collapsible rooms with add/remove, typed zone lights through a
domain-filtered room-aware picker, global exception taking a cover out
of the runtime view, compass labelling, persistence round trip.

## D-2026-27 · Every configured room is a device

**Context.** User feedback: the integration entry under
Settings → Devices & Services showed a single bare hub — no way to see
which rooms exist, no room dashboard grouping, and the entities of a
room were only findable by their id prefix.

**Decision.** `DEEntityBase` now gives every area entity a
`device_info`: one "room environment controller" device per configured
area, named after the HA area. Because the entity-registry entries are
pre-created with an explicit `suggested_object_id` (D-2026-06), adding
a device cannot re-derive entity ids — they stay byte-identical. The
`{area}` placeholder in the translated trait names is dropped: with
`has_entity_name` semantics the *device* name supplies the area prefix,
so friendly names ("Living Room Max Brightness" / "Wohnzimmer Max.
Helligkeit") stay exactly as D-2026-22 defined them. House-level
entities stay device-less and appear under the integration itself.

`DeviceInfo` carries no `area_id` in this HA generation (and
`async_get_or_create` rejects it), so placement is a post-setup step:
after the platforms forward, the integration puts each room device
inside its HA area — the room then shows on its own dashboard too.
Devices of areas that left the configuration are pruned at every setup
(next to the existing entity-re pruning).

Side effect handled deliberately: the integration's own fact entities
now appear among an area's entities, so role discovery, the config-flow
auto-suggest and all panel pickers filter `.dynamic_environment_`
ids out — outputs are never candidates for configuration.

**Verification.** `test_rooms_appear_as_devices` (device exists, named
and placed in the area; area entity on the device; house entity
device-less), editor config API test asserts the device of a removed
area disappears while the added area's appears; display-name tests pass
unchanged in EN and DE.

## D-2026-28 · Editor refinement round: Material look, phone compass fix

**Context.** Eight-point feedback batch after D-2026-26: controller
chips pushed to the right edge, entity chips overflowing the picker on
phones, comfort ranges as an undifferentiated wall, the phone compass
never starting on Android ("No compass signal"), a person removed from
a room card lingering as an empty row in the global list, inconsistent
removal affordances, the hub-only device view (→ D-2026-27) and missing
mode documentation. Plus: "Der Editor darf ruhig mehr wie das gängige
Material-Design von Home Assistant aussehen."

**Decision.**

- *Layout.* Controllers moved below their heading into a full-width
  block of wrapping filter chips; `.de-pick` wraps its chips and the
  input shrinks (`flex:1 1 130px; min-width:0`), long chip labels get
  an ellipsis — nothing runs off the right edge at 390 px any more.
  Comfort ranges became one collapsible `<details>` group per
  controller with an "n adjusted" badge; open/closed state persists per
  room+domain in localStorage (separate from room-card collapse).
- *Removal semantics.* All removal affordances are a 🗑 at the right
  edge of their section (room cards, zones, sleepers, people rows,
  zone lights, bed sides). The room card's sleeper trash now deletes
  the **whole person entry** instead of clearing `bedroom` — the old
  behaviour left an empty shell in the global "People in this house"
  list; the person can be re-assigned from any room card at any time.
- *Phone compass.* The Android bug: Chrome fires `deviceorientation`
  with `absolute: false` and delivers the north reference only via
  `deviceorientationabsolute` — the listener saw events but computed
  nothing, and the watchdog printed "No compass signal". The control
  now listens to both events, prefers `webkitCompassHeading` /
  absolute alpha, additionally reads `DeviceOrientationSensor`
  (`absolute === true`) where available, waits 6 s and distinguishes a
  silent device from one that reports orientation *without* a north
  reference (no magnetometer or blocked) with distinct, actionable
  messages.
- *Material look.* Cards became borderless elevated surfaces (HA
  dashboard shadow), nested surfaces use the secondary background
  tone instead of borders, outlined text fields got hover/focus rings,
  buttons and chips picked up elevation and weight 500, spacing
  loosened throughout — explicitly accepted to cost vertical room.
- *Docs.* README gained a "House modes" section: source priority
  (Manual > alarm > time > presence), the rank ladder with what each
  mode does per domain, and `Auto` last — it is the baseline the other
  modes override and what walks through the day.

**Verification.** Strings catalogue symmetric and fully referenced;
full suite (116) green; live headless runs: comfort groups with badge
and persisted collapse, wrapping chips at 390 px without overflow,
sleeper trash removing the global entry, global trash rows at the right
edge, phone compass driven through `deviceorientationabsolute`
events (Android path) and the no-north-reference watchdog message.

## D-2026-29 · Room cards group everything under its controller

**Context.** After D-2026-28 the user still reported seeing "no
groupings for lighting, shading, heating, tasks and notifications" and
entity chips pushing the picker input off screen. Reproducing live
showed two causes. First, the element helper `el()` created any tag
outside a small whitelist with `document.createElementNS(SVG_NS, …)` —
including `<summary>`. An SVG `<summary>` is not a summary: `<details>`
ignores it and Chrome renders its generic "Details" caption, so every
collapsible group in the editor (comfort ranges included) was headed
"Details" and carried no name or badge — the grouping was there but
recognisably absent. Second, the room card itself still mixed concerns:
zones and covers lived in their own sections and only the bounds were
grouped, so nothing visually belonged "to" a controller. And browsers
cache ES modules per URL, so even fixed JS only appeared after a hard
reload.

**Decision.**
- *`el()` namespace.* The helper now inverts its logic: an explicit
  `SVG_TAGS` set (`svg path circle line g text rect polyline ellipse`)
  gets `createElementNS`, everything else is a plain HTML element. This
  also fixes a silently invisible `<strong>` used in the dialogs.
- *Room card = controller groups.* `_domainSections()` renders one
  collapsible group per domain switched on for the room, in catalogue
  order: the heading is icon + domain name + count badges ("1 zone",
  "1 window", "n adjusted", "no shading switched on"). The 💡 Lighting
  group holds the zone editor, 🪟 Shading holds the area's cover rows,
  and each group ends with its own comfort-range rows behind a small
  "Comfort ranges" label (the old standalone sections and the "Comfort
  ranges" wrapper are gone). People and Advanced stay outside — they
  are not controller property. Collapse state persists under
  `domain:<area>:<domain>` in localStorage (old `bounds:…` keys simply
  read as never-collapsed).
- *Module cache-busting.* `editor.py` registers the panel with
  `module_url=…panel.js?v=<token>`, the token generated once per HA
  start (`time.time()`), so every restart ships a fresh module graph
  while the file itself keeps ETag revalidation.

**Consequences.** The editor's structure finally mirrors the mental
model ("what does lighting own in this room?"); groups are recognisable
again; users see editor updates after a plain reload once Home
Assistant restarted. New strings `count_zone(s)`, `count_window(s)`,
`shading_none_short`; `zones` and `shading_title` retired (absorbed
into the group headings).

**Verification.** Strings catalogue symmetric and fully referenced;
full suite (117) green; live headless runs: seven groups with icons,
names, badges and zones/covers nested inside the right group, group
headers laid out (848×38 px) and persisted collapse, 7 long entity
chips in a zone picker without horizontal overflow at 390 px, compass
dialog (SVG) still intact, and the served `panel.js` carrying the new
code.

## D-2026-30 · Modes explained so `Auto` stops feeling like magic

**Context.** Feedback after D-2026-29: the mode tables were "too
short — you have to be able to *understand* the modes, and `Auto`
above all, otherwise it works like magic". Second point: collapsible
affordances were inconsistent — "Advanced · role overrides" carried no
fold marker while the controller groups did. Investigating the mode
documentation also exposed a real engine gap: the house select offers
`Eco`/`Away`/`Sleep`, but `resolve_house_mode` only honoured `Manual` —
an explicit pick fell through to alarm/time/presence and did nothing.

**Decision.**
- *Engine.* Any select value other than `Auto` pins the house mode
  (source `manual`) — the same "own will" rule the area selects already
  implemented; `Manual` pins the freeze mode itself. Unit test added:
  an explicit pin beats alarm, profiles and presence.
- *Docs.* The README mode section is prose now (tables only where a
  ladder helps): the four sources with a worked evening walk, what
  ranks are *for*, every mode as "what changes against `Auto`", the
  night rest as an orthogonal clock window — and `Auto` itself as the
  literal decision chain the controllers run (override window → rules
  → empty → consideration → transit → lux dead band → zone targeting
  → circadian curve; heating ladder with the learned reheat ramp;
  shading engagement test; notification grants), each default number
  named so nothing stays unexplained.
- *Editor consistency.* One disclosure idiom everywhere: the ▸ caret
  from `.de-domainGroup` also drives "Advanced" (which became such a
  group — icon, "n overridden" badge, persisted `adv:<area>` state) and
  the cover rows' "Details". Unused `bounds_help` string retired.

**Verification.** 118 tests green incl. the new pin test; live headless
run: every `<details>` in the editor shows the caret and is laid out
(11/11), Advanced toggles and its collapsed state survives a reload,
cover-row Details carries the same caret; strings catalogue symmetric
and fully referenced; README numbers re-checked against `const.py`
bounds and the controller sources.

## D-2026-31 · A brightness band the circadian curve never leaves

**Context.** Feedback: "the lamps sometimes go to 100 % and sometimes
to barely 20 % — I want to decide the range myself, and the ambient
lights should simply be a bit dimmer than the main ones (e.g. 20 %
less), not a fixed value." The circadian curve produced absolute
percentages and the ambient drop was a fixed percentage point, so a
room tuned for evenings stayed blinding at night.

**Decision.** Three lighting bounds per room: `dim_min_pct` (default
30) and `dim_max_pct` (default 100) wrap the room level — the curve's
output is remapped into that band — and `ambient_drop_pct` (default
45) is now *relative*: an ambient lamp gets `room level × (1 −
drop/100)`, floored at 5 %. The editor shows the band right above the
lighting comfort ranges, so the effect is visible where it is tuned.

**Verification.** Unit test pins a level to the band ends and checks
the relative ambient math (60 % room, 45 % drop → 33 %); live run in
the editor shows the two bound rows in the Lighting group.

## D-2026-32 · A hand on a device outranks the automation

**Context.** Feedback, three times over (lights, blinds, heating):
"if I set the lamp to 30 % myself, the automation must not reset it
the next day — it should hold until the room empties or I *give the
device back*". The existing override was room-wide and windowed
(`override_duration`), which fit "don't touch this room for an hour"
but not "this blind stays where I left it".

**Decision.** Any human-attributable state change on a configured
light, cover or thermostat entity adds that *device* to
`AreaRuntime.held` — no expiry. All three controllers skip held
entities in their auto pass, and a rule intent does not punch through
a hold either: the written rule is automation too, and the user's
explicit touch is newer than any YAML. The hold ends when the room
empties (the last person leaving tidies the room's will away) or via
the new `dynamic_environment.release_override` service (`entity_id`
as string or list and/or `area`) — the natural pairing for a
dashboard long-press button. While any device is held, the room's
Override binary sensor and the `area.override` rule fact are on, so
rules can see it too. `set_override` keeps its room-wide window as
the temporary variant; the `override_duration` bound retired with the
old semantics. Releasing a controller's anti-thrash memory matters:
heating forgets its preset stamp *and* the applied rule signature on
release, otherwise the next tick's dedup would swallow the write the
release just enabled — and the intent branch only remembers after the
override gate, so a skipped-while-held intent re-applies on release.

**Verification.** Hold lifecycle tests (cover and climate: hold → auto
skips → empty room releases; release service → auto resumes), a rule
intent test (eco applied → hand at 24 °C → changed intent ignored →
release → intent lands again); live smoke: manual 22 °C survives
several ticks of a running eco_deep rule and only moves after
`release_override`.

## D-2026-33 · Comfort temperature is yours to set

**Context.** Feedback: "the temperature it heats up to should be
adjustable". So far comfort was *learned* only (highest setpoint seen
≥ 15 °C), which felt uncontrollable — a guest cranking the dial moved
the automation's baseline permanently.

**Decision.** New heating bound `comfort_temp` (default 21 °C, 5–30
in 0.5 steps). When set explicitly it wins over the learned value and
doubles as the ceiling of the heating ladder — the automation never
heats past it. Learning is skipped entirely for rooms with the bound
pinned, so the two mechanisms can never fight.

**Verification.** Bound test (explicit 23.5 wins over a learned 21 and
caps the comfort target); the bound row sits in the editor's
Heating comfort ranges; smoke's learning path (unpinned room learns
the manual 22 °C and eco_deep lands at 17 °C) stays green.

## D-2026-34 · Announcements: loudness you can bound, budget you can see

**Context.** Feedback: "more sensible notification options — maximum
volume and so far on". The `ducking_level` bound existed but nothing
consumed it; announcements also spoke unbounded through the hour.

**Decision.** An announcement ducks every target speaker to
`ducking_level` % (capped by `notify_volume_max_pct`, default 60),
remembers the previous level and restores it two minutes after the
last announcement — but only if the volume still equals the ducked
value (±0.02), so a human who grabbed the volume in between keeps
theirs. `max_announce_per_hour` (default 6) rate-limits non-critical
speech; critical urgency is always exempt, as from the night rest
already was. Restore timers hang off the controller and are cancelled
on unload via the new `DomainController.shutdown()` hook, so no timer
survives the entry.

**Verification.** Duck/cap/restore and rate-limit tests (including
"unload cancels pending timers" — which pytest-homeassistant enforces
hard); the two new bounds are editor rows with help text in the
Notifications group.

## D-2026-35 · Cleaning runs when the calendar says so

**Context.** Feedback: "'Aufgaben' is misleading — it's the cleaning
robot; and when it may run belongs in a calendar, not in two hour
spinners."

**Decision.** The domain is labelled **Cleaning**/**Reinigung**
everywhere (the internal key `tasks` stays). A new
`cleaning_calendar` role (a `calendar` entity) owns the run window:
while the calendar event is on, the lane may run; without a calendar
the hour bounds still decide. A closing event ends the run and sends
the robot home. The hour bounds stay as the calendar-less mode and
are labelled "cleaning window". While implementing, a latent bug
surfaced: the run watchdog's `continue` skipped *all* run-end checks
while cleaning, so window closes and manual stops only took effect
between runs — fixed.

**Verification.** Calendar window test (event on → lane open, off →
run ends + return-to-base), the renamed labels are covered by the
strings catalogue; live smoke drives the robot through re-queue and
an `an: false` intent to "returning" with the fixed watchdog.

## D-2026-36 · Venting buffers around window contacts

**Context.** Feedback: "Heating reacts to window contacts instantly —
it steps down the moment the window opens and heats up again the
second it closes. A quick cross-ventilation should not be visible in
the heating at all; wait about 5 minutes in each direction."

**Decision.** The heating lane wraps its ladder in a small per-area
state machine fed by the `window_contact` role. While a contact is
open nothing happens during the **open buffer** (`window_open_wait_min`,
default 5); once it elapses the room steps back to eco — but no
deeper, because nobody is watching the window and the room must not
freeze. After the contact closes, the **resume buffer**
(`window_resume_wait_min`, default 5) holds the setback, then the
anti-thrash memory is cleared so the ladder re-asserts immediately.
A ventilation shorter than the open buffer never touches the
setpoint. Both bounds live in the heating group (0–120 min, 0 keeps
the old instant reaction); the state machine runs after the manual
override and hold gates — a room a human operates stays untouched.

**Verification.** An integration test drives all four phases (wait,
open → eco, closing → hold, resume → comfort) against the real
coordinator with rewound buffer clocks; the smoke heating phase still
passes with closed contacts.

## D-2026-37 · Ventilation position instead of blind freeze

**Context.** Feedback: "When windows or doors are open the blinds have
to react — windows to their ventilation position, and open doors stay
fully open. I am not getting locked out by a roller shutter." Until
now shading simply froze every cover while a window contact read open
— which also froze doors into whatever position the sun last left.

**Decision.** A new `door_contact` role joins the shading and heating
domains, and the window-contact discovery class no longer auto-grabs
door sensors — windows and doors are distinct inputs now. The shading
tick starts with a *vent guard*: an open door contact pins every shade
cover fully open, an open window pins them at `vent_position` (default
20 %). While pinned, neither sun nor night path may move anything; the
night-rest flag is cleared, so the blackout re-asserts (after purging
the dedup cache) the moment the last contact closes. The heating
venting buffer (D-2026-36) counts door contacts too — a wide-open
balcony door loses heat like a window. The guard runs before the
Manual-mode and override gates (safety outranks convenience); manual
holds on individual covers are never pinned.

**Verification.** Unit test walks window → door → closed (20 %, then
0, then the blackout re-asserts); the integration sector test covers
window and door pinning live; the smoke suite passes untouched.

## D-2026-38 · Non-bedroom rooms close at dusk, not deep dusk

**Context.** Feedback: "The blinds in the rooms that are not bedrooms
may come down earlier in winter — as soon as it is dark outside. Come
up with something." The night rest (D-2026-21) waited for deep dusk
(−4°) in every room, so in December the living room sat dark and
uncovered for the better part of an hour every evening.

**Decision.** The closing trigger now depends on the room's purpose:
rooms nobody sleeps in close at civil twilight (−1°) — dark outside,
blinds down; the opening side stays at civil dawn everywhere.
Sleeping rooms keep the deep-dusk rule so nobody's evening read gets
blacked out too early. *Bedroom* means a person lists the room as
their bedroom or a zone in it is flagged for sleeping. The bound
`night_blinds_at_dusk` (default on) opts a room back into the
deep-dusk behaviour.

**Verification.** Unit tests for dusk close, bedroom exemption and the
toggle-off; the integration night-rest test keeps its deep-dusk
sequence and gained the vent-pin round trip.

## D-2026-39 · Ducking survives a missing speaker role

**Context.** Feedback: "The notifications lost their ducking — I liked
that." Announcements duck the room's media player to `ducking_level`;
that only fired for entities in the `speaker` role. Rebuilding config
through the new editor (which auto-wires most things) left several
rooms with a media player in the room but no `speaker` role, so
`_active_speakers` came back empty and ducking silently disappeared —
the music kept blasting through the announcement.

**Decision.** A room's speakers are now its `speaker` role when one is
configured, otherwise every `media_player.*` in the room's membership
that has not been globally excluded — matching legacy, which ducked
whatever player the room held. An explicit role still narrows the set
(two players, announce on one); the fallback only kicks in when the
role is empty.

**Verification.** A new integration test deletes the `speaker` role and
still sees the membership player duck to 25 %; the original duck/cap/
rate-limit test is unchanged and green.

## D-2026-40 · Roles live inside their controller group

**Context.** Feedback: "Those advanced role assignments belong in their
categories — the robot and the calendar should show up under Cleaning.
It is very confusing how they are pulled apart." Every role picker sat
in one "Advanced · role overrides" pile at the bottom of the room card,
far from the controller that consumes it.

**Decision.** The room card now shows a **Devices & roles** section
inside each enabled controller group with exactly the roles that
controller consumes — cleaner and cleaning calendar under Cleaning,
speaker and push target under Notifications, lights and presence under
Lighting, thermostats under Heating, blinds and contacts under
Shading. A role belongs to the first *enabled* domain of its spec, so
shared roles (presence, illuminance, contacts) appear exactly once. An
"N overridden" badge on the group heading counts configured overrides,
matching the comfort-range badge. The Advanced section survives only as
a fallback for roles whose controller was switched off — configured
entities must never silently vanish from the UI. (D-2026-39's ducking
complaint shares a root: with roles hidden away, rooms lost their
`speaker` assignment and ducking disappeared with it.)

**Verification.** Pure UI change — no data shape moved; the coverage
pin guarantees every new string (`roles_section`, rewritten
`advanced_help`) exists in EN and DE and is referenced; screenshots
regenerated.

## D-2026-41 · Scripts bound to house modes

**Context.** Feedback: "I want scripts to run at a house mode and Auto
must honour them." HA automations can key off the mode select today, but
only once somebody *picks* a mode — when Auto walks into Sleep or Away
on its own the select never changes, so those scripts never ran.

**Decision.** A new house-level list `mode_scripts`:
`[{mode, entity}]` with `entity` a `script.*` or `scene.*`. The
coordinator compares the resolved house mode with the previous one on
every tick and calls `script.turn_on` / `scene.turn_on` for every entry
whose mode the house just *entered* — the source does not matter, so
manual picks, alarm, time profiles, presence and Auto's own progression
all fire identically. The first resolution after setup or reload only
records the baseline (a restart must not re-run the goodnight scene),
leaving a mode never fires anything, and re-entering later does. The
editor's global card grows a "Mode scripts" list (mode select +
script/scene picker); half-filled rows are filtered out in the browser
before saving so a freshly added row cannot break the config schema.

**Verification.** A new integration test pins the semantics: boot is
silent, presence walking Auto into Away fires once, staying in Away does
not repeat, leaving Away fires nothing new.

## D-2026-42 · Sleep-entry conditions (sleep gate)

**Context.** Feedback: "Configure the conditions for falling asleep —
if media is still playing, it is not time yet." The time profile and
the alarm panel decided when the house entered Sleep regardless of what
was still happening in the rooms.

**Decision.** A new house-level list `sleep_gate`: `[{entity, state}]`
where `state` may hold comma-separated states. The gate is active while
any entity reports one of its states (typically
`media_player.bedroom` = `playing`). While it is active, a *time- or
alarm-driven* switch into Sleep is deferred: the house stays in Auto
(or Away when empty) with source `gate`; the moment the gate clears the
normal switch happens and, with D-2026-41, the Sleep scripts run. A
manually selected Sleep always wins — the gate defers automation, never
the occupants. Entities that are `unknown`/`unavailable` never hold the
gate (a dead player must not keep the house in Auto all night). The
editor shows it under Night rest as "Sleep entry conditions" with an
entity picker plus state text field per row.

**Verification.** A new integration test drives a time profile into
Sleep with a playing media player: mode stays Auto with source `gate`,
manual Sleep still lands immediately, and after the player idles the
house enters Sleep through time — firing the bound goodnight script
exactly once per real entry.

## D-2026-43 · The cleaning calendar is edited in the editor — as a week agenda

**Context.** Feedback: "Cleanings controlled by calendar day by day,
presence respected like in the legacy instance — and the calendar should
be editable in the editor, as a week agenda." The backend already had
the first half since D-2026-35 (an assigned `cleaning_calendar` owns the
run window: cleaning only while one of its events is running, so the
calendar decides day by day; `occupied` blocks a start and consideration
pauses a run — the legacy semantics, unchanged) — but scheduling still
meant leaving the editor for the HA calendar view.

**Decision.** The Cleaning group grows a **Cleaning days** section below
its role pickers: a week agenda (‹ prev / next ›) of the assigned
calendar's events. Every day row lists its events as `10:00 – 11:00
Cleaning ✕` chips and a ＋ that opens an inline form (summary, start,
end) creating an event on that day. Reads go through
`GET /api/calendars/<entity>?start=&end=` (the same REST view HA's own
calendar card uses — note its `start`/`end` nested `{dateTime|date}`
shape on HA 2026.11); writes use the calendar WebSocket commands
`calendar/event/create` (plain ISO `dtstart`/`dtend`) and
`calendar/event/delete` by `uid`. No integration backend endpoint: the
panel is an HA panel and talks to HA with the user's own session, so
permissions are HA's (control on the entity, admin-gated panel).
All-day events render without times; events without a `uid` render
without the delete button. The integration itself keeps reading only
the calendar's `on` state — this decision adds authoring, not logic.

**Verification.** A scripted browser run against the live scratch
instance: the seeded week shows its events, ＋/form/Save creates a real
calendar entry that appears in the agenda, ✕ removes it again; the flow
is exercised against HA 2026.11's Local Calendar (features create +
delete). README gained the section and a screenshot.

## D-2026-44 · Mode-script crash fix; sleep gate gains "held for"

**Context.** Two reports. First: "When I click Add script the whole
editor disappears." The mode-script rows (D-2026-41) were rendered from
`meta.modes`, but `_globalCard` never had `meta` in scope — clicking the
button threw a `ReferenceError` inside the render and the panel went
blank. Second: "Sleep entry conditions should also allow time —
*media player playing for 5 minutes* — and look like automation
triggers."

**Decision.** (a) One-line scope fix; a scripted browser run now clicks
"Add script" against the live panel and asserts the editor survives
and the row round-trips through save/reload. (b) `SleepGate` grows
`for_min` (0–720, default 0): a gate only bites once its state has been
reported *continuously* for that stretch — media playing five minutes
is "still going", a skipped track ad is not. The coordinator tracks the
matching stretch per gate (`_gate_seit`), and any non-matching tick
resets that gate's clock. The editor row became a trigger-style card:
**when** · entity picker · states · **for** · number · **min** · ✕.

**Verification.** New integration test: fresh `playing` does not defer
Sleep, the same state held five minutes does, and a brief `idle`
interruption resets the clock. Browser run: both lists round-trip
through the real HA 2026.11 instance; no JS errors on any editor
interaction.

## D-2026-45 · Windows become openings: kind, own contact, optional cover

**Context.** Feedback: "Under Blinds I pick the covers anyway — and how
should the automation know which window contact belongs to which
window? The contacts must be assigned to the openings. And the windows
are not windows yet — they are openings: say whether it is a door or a
window so the integration knows how the blind should act. Also: with
shading off but heating on, the heating still needs its contacts;
otherwise take them from the blinds."

**Decision.** `WindowConfig` becomes an **opening**: `kind` (`window`
or `door`), `contact` (the opening's own sensor) and an *optional*
`cover` (None = contact-only, for rooms without a blind controller).
The Blinds group renders each auto-listed cover as an opening row with
a **Type** select and a **Contact sensor** picker; a door drops the
direction and sun-hours rows — nobody shades a doorway — and pins its
blinds fully open while a window pins them at `vent_position`
(D-2026-37's guard now reads `_contacts(area, kind)`: per-opening
assignments lead, the flat `window_contact`/`door_contact` roles stay
as the legacy fallback, so no config migrates). The Heating group
shows the full opening list (kind + contact, plus a blind picker)
whenever the room has no shading controller; with shading on, the
heating simply shares the Blinds assignments — same list, one editor
surface. The integration's `windows` REST view grew `kind`/`contact`
and accepts entries without a cover.

**Verification.** New tests: a coverless door parses/dumps unchanged;
an assigned kitchen window contact pins the covers at the ventilation
position with no flat role set; a living-room balcony door — a room
*without* shading — still vents the heating through its assigned
contact (buffer intact). A scripted browser run drives the whole flow
in the panel: door opening created under Heating, persisted through
the real schema, no JS errors.

## D-2026-46 · Role pickers only where they decide; hidden otherwise

**Context.** Feedback: "Under Lighting I build zones with their lamps
and types — and then the old role pickers let me do the same thing
again without a zone. That is doubled. Same for presence, same for
Shading. And the Cleaning group shows power/contact roles that have
nothing to do with cleaning — badly described."

**Decision.** `RoleSpec` and `BoundSpec` grow a `ui` flag. First-class
pickers stay exactly where the controller has no other way to learn
the decision: thermostats (Heating), cleaner + cleaning calendar
(Cleaning), speaker + push target (Notifications). Everything a zone,
an opening or auto-discovery already owns — the four light-type roles,
presence, illuminance, blinds, both contact roles, power sensor,
generic contact — has `ui: false`: no row by default. Configured
overrides never vanish: each group shows a collapsed **"N overrides"**
disclosure containing exactly its own hidden roles with entries, and
the Advanced area keeps catching roles whose controller is switched
off. `start_hour`/`end_hour` (the cleaning window) went `ui: false`
too — the calendar is the window now (D-2026-35/43); the bounds still
exist as number entities and defaults for calendar-free rooms, they
just no longer clutter the card. Hidden roles' help strings say so in
plain words.

**Verification.** Browser run: the kitchen's Lighting group shows no
Main-light row (hidden), the disclosure reveals the configured ones;
the Blinds group has no flat contact block; the Cleaning card ends at
Minimum interval — no window bounds. Full suite green on the changed
role/bound metadata; screenshots regenerated (editor-blinds.png).

## D-2026-47 · One blackout rule for every room; sleepers open nothing

**Context.** Feedback: "No exceptions in blind control — rooms should
all behave the same. Exempting bedroom blinds from automatic control
makes no sense. What does make sense: if someone is still asleep and
the bedroom blinds are down, they stay down."

**Decision.** The D-2026-38 room-type split is gone. With
`night_blinds_at_dusk` on (default), *every* room — bedrooms included —
starts its night rest at civil twilight (−1°); the bound simply tunes
civil-vs-deep dusk for the whole house, and `_is_bedroom` disappears.
The exception moves to the morning instead: the civil-dawn *open* is
deferred while the area reports `sleeping` (person asleep in a bed or
a sleep zone occupied — the D-2026-24 fact). A sleeping room's blinds
stay down until the occupant wakes, then the normal paths re-assert;
the evening close never waits, so privacy is never the sleeper's
problem. The bound's user-facing name drops "(non-bedroom)": *Close at
first dusk / Schon in der Dämmerung schließen*.

**Verification.** Unit tests: a bedroom with a sleep zone now closes
at civil twilight like any room; dawn with `sleeping=True` sends
nothing and the same tick without it opens — while the toggle-off
deep-dusk test still holds. Full suite green; naming pins updated.

## D-2026-48 · Room transitions move to the global card; cleaning respects them

**Context.** Feedback: "The room transitions (edges — for example so
the cleaning robot knows which rooms it can even reach) can no longer
be configured anywhere. Put them in the global settings." They had only
ever existed in the setup wizard's graph step; the editor silently kept
them alive (and pruned them on room deletion) but never showed them.

**Decision.** The global card gains a **Room transitions /
Raumübergänge** section: one row per edge = one passage sensor plus
area chips for its `between` set, add and remove, saved through the
existing graph schema — nothing migrates. The cleaning scheduler now
*reads* that graph (D-2026-03's barrier semantics, fail-open):
`_reachable(area)` is true when the graph names no edge for the room
(unchanged behaviour for the overwhelming majority of installs), else
it needs one passable edge into an unoccupied neighbour. Starts skip
unreachable rooms and retry next tick; a run whose last free path fills
up mid-run is ended like a closing time window — `return_to_base`,
interval restarts the clock. The robot never drives through people.

**Verification.** Integration tests on the test house (living_room
hangs on hallway alone): occupied hallway blocks the start, a `closed`
passage sensor blocks it even with an empty hallway, freeing either
lets it go, and re-occupying the hallway mid-run sends the robot home;
a config with `edges: []` still cleans freely. A scripted browser run
adds a third transition in the panel (sensor + two chips), persists it
through the real schema and removes it again — no JS errors.

## D-2026-49 · Externally started cleaning is never fought

**Context.** Feedback: "Cleaning can also be started externally — with
the custom_map integration I have a button on the dashboard for it. The
integration must not get in each other's way."

**Decision.** The scheduler's single lane gains one more gate:
`_fremdlauf()` — any cleaner entity of an area with cleaning enabled
reporting `cleaning` that is *not* part of the scheduler's own book-
keeping defers new starts for as long as it lasts. The foreign run is
deliberately untouchable: it is never tracked, never paused, never sent
home (`_lauefe_pruefen` only knows its own runs; the `an: false` intent
likewise stops only what the scheduler started). When the robot docks
by itself the lane simply resumes. This makes the dashboard button, a
hand on the robot and the scheduler three safe ways to the same dock.
The README's Cleaning section was rewritten around these rules —
calendar days, interval, presence pause, passages, external runs.

**Verification.** Integration test: robot already `cleaning` before
setup → no `vacuum.start`, no `return_to_base`, no run recorded;
docked → the scheduler starts its own run normally. Full suite green.

## D-2026-50 · Shading needs positive sun evidence — never assume it

**Context.** Live incident: "The living-room blinds just closed for no
reason. It is cloudy outside, the room has no sensors at all, and it
wasn't even that time of day." The auto-shading path read *missing*
evidence as consent twice over: an unknown/absent weather state passed
the sun-friendly gate, and a room without any illuminance sensor shaded
at the full factor (`NO_LUX_FACTOR`). Cloudy afternoon + sensor-less
room = blinds down. That is the automation lying about the sky.

**Decision.** Both holes close fail-CLOSED. `_sun_hits` requires
`weather_state in {sunny, partlycloudy}` — None (no entity, unknown,
unavailable) never shades. The brightness factor without a lux sensor
is `NO_LUX_FACTOR` **only while the sky outright says `sunny`**;
`partlycloudy` is a hedge, and a hedged sky plus an unmeasured room is
no evidence of need — nothing moves (a room *with* lux is unaffected:
the sensor sees the grey and scales the closing to zero by itself).
The not-hit path still actively opens covers, so a room never stays
closed under an overcast sky. The smoke test gained a weather stub
(`weather.smoke_sky` = `sunny`) because the shading lane now genuinely
depends on the sky report.

**Verification.** Integration test walks the whole evidence matrix:
unknown sky → nothing, cloudy → nothing, partlycloudy + 30000 lx →
closes to target, partlycloudy without lux → opens again, sunny without
lux → shades on the sun alone. Full suite green (the sector-coupling
test now sets a sunny weather entity — proof it used to rely on the
fail-open).

## D-2026-51 · Opening rows: the entity is the switch; sun and night decide separately

**Context.** Feedback on D-2026-45's rows: "The compass and the sun
position are gone from the windows. Check the alignment of the
'Contact sensor' label and its picker. And I would not call the
checkbox 'Sun protection' any more — tick the ENTITY NAME instead:
checked means the integration controls this blind. Whether it shades
from the sun or closes for the night, that is what the two checkboxes
are for."

**Decision.** `WindowConfig` gains two per-opening opt-ins, both
default-on so existing configs behave identically: `shading` (follow
the sun) and `night` (join the night rest). The controller honours
them: `_auto_shade` skips `shading: false` openings entirely; the night
rest blacks out the blinds role plus `night: true` windows
(`_night_covers`); the vent guard pins every cover the integration may
move at all (`shading or night`) — an opening opted out of both is
untouched, contact still informs the heating's window phase. The row
itself is rebuilt: the entity label *is* the checkbox (checked = the
integration controls this cover; unchecked = not configured at all),
underneath the two named checkboxes *Sun shading* and *Night rest*;
the type select sits on the same line; the compass comes back INLINE —
a live mini dial in the row showing today's sun arc, the glass wedge
and the current sun dot, click opens the full compass dialog — beside
it the direction reading and a *Sun now* line ("15° up, az 193° —
shining on this glass / not shining"); the contact picker becomes a
proper aligned field row (label column, control column — the floating
label is gone).

**Verification.** Integration test: `shading: false` never follows the
sun; `night: false` sits out the dusk blackout while the neighbour
window still closes; browser run drives the new row end to end.

## D-2026-52 · "How do I know a device is being steered by hand?"

**Context.** Round-14 follow-up: "I just raised the blinds by hand. How
do I recognise whether an entity is manually controlled? I want to
query that and show it on the dashboard." The hold bookkeeping
(D-2026-32) lived only in `AreaRuntime.held`; the room's *Manual
Override* binary sensor went on for a hold but never said **which**
devices it was about — a dashboard could not badge the one blind a
human took over.

**Decision.** No new entity — the existing per-room
`binary_sensor.dynamic_environment_<area>_manual_override` is the one
honest answer ("a human has taken over this room") and gains a
`held_entities` attribute: the sorted list of entity ids currently
parked out of the automation. Dashboards template against it directly
(`'cover.x' in state_attr(..., 'held_entities')`); the list empties the
moment the room empties or `release_override` returns the device, and
the sensor rewrites on every coordinator tick. README documents the
template next to the manual-operation bullet.

**Verification.** The manual-hold lifecycle test now reads the sensor
state and asserts `held_entities` follows the hold through take-over
and release.

## D-2026-53 · No sensorry means no auto-release — a hand is given back by hand

**Context.** Round-14 follow-ups, from the user's sensor-less living
room: "Changing the blind position from my dashboard puts nothing in
held_entities. The room has no sensorry at all — you have to bear that
in mind *everywhere*. Same for lights and heating. If I intervene by
hand I will then hand it back to the house by hand. And mode changes
stay as I set them until I change them myself." The hold machinery had
three places that silently treated "no presence sensors" as "room is
empty", each undoing manual operation in exactly such rooms:

1. `_compute_watched` never watched the openings' covers — a manual
   dashboard move on a window blind produced no state event at all, so
   `_track_override` never even ran (the D-2026-51 window covers live
   outside `membership`, and the hold gate checked `membership`).
2. The empty-room release in `_refresh_area_facts` cleared holds
   whenever `not occupied` — which in a sensor-less room is *always*.
3. Lighting's "room went empty" branch called `clear_override`, which
   also wiped `held` — every lighting tick in an unoccupied room
   discarded all holds.

**Decision.** Manual operation is defined by the *device set the
integration controls*, not by membership: `AreaConfig.controlled_by`
covers role membership, opening covers and zone lights, is used for the
hold gate and for event watching alike (domain-agnostic — lights,
covers, thermostats). Auto-release on an empty room now requires
presence to have actually *been seen* empty — real readings from a
presence role or zone sensors; an area whose sensors have never
reported (sensor-less room, or restart warm-up) is never *seen* empty,
so holds stand until `release_override` — "given back by hand". The
mirror rule applies at the hold gate itself: a device's *first* report
(no previous state, or `unknown`/`unavailable`) is the device
announcing itself, not a hand operating it — otherwise every restart
would phantom-hold every device as it comes back online. Lighting gets
`clear_mode_override` (closes only the timed mode window) and no longer
touches holds. And because "until I hand it back" must outlive an HA
restart, holds **and manually selected modes** persist to `.storage` on
change and restore on setup, validated against the current config
(entities that left the control set, areas that are gone and unknown
mode options fall away). Mode semantics otherwise unchanged — selects
already stood until changed; they now also *survive* until changed.

**Verification.** Integration test: in a living room whose presence
sensor has not reported yet, a lamp, a thermostat and a never-in-any-
role window blind are taken by hand; the holds stand through repeated
ticks and survive a config-entry reload, appear in `held_entities`, and
only `release_override` (which also persists) empties the list — while
a presence sensor read *off* does release automatically, because
absence of a person is a reading and absence of readings is not.

## D-2026-54 · An unmeasured room is shaded, not blacked out

**Context.** Even after D-2026-50 a sensor-less room under a genuinely
`sunny` sky closed its blinds to the *full* shading target — with
`NO_LUX_FACTOR = 1.0` the missing illuminance sensor counted as maximal
need, and the user pushed back: "I don't think the blinds have to go
all the way down for shading."

**Decision.** Without an illuminance sensor the closing demand is
`NO_LUX_FACTOR = 0.5`: a positive `sunny` report still shades (that
much *is* known), but only to half the configured target — evidence
proportional action. Rooms *with* a lux sensor are untouched: their
measured brightness still scales the full range to the target. This
stacks on D-2026-50: no evidence → nothing moves; half evidence → half
closing; real numbers → the real curve.

**Verification.** The evidence-matrix test now demands 20 (= 0.5 × 40)
for `sunny`-without-lux, and still 0 for anything weaker.

## D-2026-55 · The compass is a property of the opening, not of shading

**Context.** Round-15 follow-up: "I found the compass — it only shows
for windows. It should show for all openings, doors too." The D-2026-51
row rebuild had gated the inline compass behind `kind !== "door" &&
shading`, coupling it to sun shading. But which way an opening faces is
a property of the opening itself, and the coupling was wrong twice
over: the backend shades *any* opening whose `shading` flag is on — it
never checks the kind — so a door blind with shading enabled was
actively steered by the sun while its row hid the compass that sets
the direction; and simply unchecking shading hid the compass although
the reading stays the opening's own.

**Decision.** The inline compass (dial, direction reading, Change
button, dialog) renders on every opening row unconditionally. The
shading *interpretation* — the sun-now verdict line and the sun-height
band — follows the `shading` checkbox alone, mirroring the backend
gate in `_auto_shade`. `kind` now decides only what its name says:
window vs door contact semantics (D-2026-45) — nothing about the
compass.

**Verification.** Live browser check: a kitchen balcony *door* opening
and the west *window* opening both render a visible inline compass and
their (differing) sun-now readings; no editor strings changed.

## D-2026-56 · Boolean attributes are properties — the dialog's radios lied

**Context.** Round-15 follow-up: "In the compass, the yellow wedge
doesn't match the default selection at 'how much of the wall counts as
sun on the glass' — 90° is selected by default, but 45° is displayed."
Live repro confirmed: for the default sector (90 = ±45°) the dialog
checked *both wall sides (±90°)* while the wedge, the sun-lit arc
highlight and the info line all correctly showed ±45°. The `el()`
element helper assigned all attributes via `setAttribute` — and
`setAttribute("checked", false)` *sets* the boolean attribute
(any value is "checked"), so both radios rendered checked and the
radio group kept the last one in DOM order. The wedge came from the
`halfWidth` variable and was right; only the visible selection lied.

**Decision.** Fix it in `el()`, not at the call site: `checked`,
`disabled`, `selected` and `value` are assigned as DOM properties,
everything else stays an attribute — the helper is shared by all
dialogs, so the trap is closed for every future radio, checkbox or
input. No semantic change anywhere else.

**Verification.** Browser check on the live editor: default opening →
*main side (±45°)* checked, wedge span 90° (= ±45°), info "±45°";
after storing sector 180 → *both wall sides (±90°)* checked, wedge
180°, info "±90°".

## D-2026-57 · The editor is rebuilt on Home Assistant's own design system

**Context.** Round-16 feedback, verbatim: "Das soll bitte WIRKLICH komplett
so aussehen, wie die Nativen Elemente von Home Assistant." Seven points: the
emoji glyphs look foreign; the expand/collapse arrows are too small; the
entity picker looks nothing like HA's; the buttons are too small; the editor
as a whole must match the native design; on a phone there is no way back to
the rest of Settings (the sidebar could not be opened); and the sidebar
entry read "Environment Editor" while everything else was German.

**Decision.** Use Home Assistant's own parts instead of hand-drawn
lookalikes, so every glyph and control ages with HA itself.

- *Icons.* A shared `icon("mdi:…")` helper (now in `compass.js`, imported by
  `panel.js`) creates the frontend's globally-defined `ha-icon` (24 px,
  follows `currentColor`); `button()`/`iconButton()`/`sectionTitle()`/
  `_card()` accept an `"mdi:name label"` string. Every emoji became an MDI
  icon — the phone-compass needle is `mdi:navigation`, its toggle is
  `mdi:compass`/`mdi:stop`, and the `phone_start`/`phone_stop` strings lost
  their embedded emoji. Rooms and passages are disambiguated (`mdi:floor-plan`
  vs `mdi:door`).
- *Form language.* Fields switched to HA's **filled** input (the
  `--input-*` theme tokens, a primary underline on focus, 44 px tall);
  buttons became 40 px pills (tonal default, filled primary, plain text)
  with 44 px round icon buttons; cards adopted the `--ha-card-*` tokens;
  and the disclosure carets grew to real 24 px `mdi:chevron-down` icons
  pointing left while collapsed — the earlier CSS-mask experiment was
  dropped because the browser silently ignored masked glyphs inside the
  shadow root.
- *Entity picker.* Dropdown rows follow the native row grammar: 48 px tall,
  an icon on the left (the entity's own icon, else its device class, else a
  domain fallback via `DOMAIN_MDI`/`DEVCLASS_MDI`), friendly name as the
  primary line and the entity id as the secondary line; the field itself is
  a filled combobox with a chevron.
- *Header.* The panel gained a sticky app-header bar (header theme colours +
  elevation) carrying the **real** `ha-menu-button`, fed the `hass` object —
  the same element native pages use, so on phones the sidebar opens exactly
  as users expect. A hand-dispatched `hass-open-menu` event was tried first
  and had no listener.
- *Titles.* `panel_custom` stores only one static sidebar string, so the
  entry now reads `panel.title` from the translation file matching the
  **instance** language (a German instance shows *Umgebungs-Editor*) and the
  panel header uses `editor.title` per **user** language. The panel is
  re-registered on every setup (the `async_panel_exists` short-circuit was
  removed) so an upgrade refreshes the title. That read runs through
  `async_add_executor_job` — HA 2026 flags a blocking `read_text` on the
  event loop, and the resulting abort had silently killed panel
  registration (found in the live log).

**Verification.** Live browser check on HA 2026.11.3 (headless Chromium):
92 `ha-icon` elements in the editor, 78 with a rendered SVG while collapsed
(the rest live inside folded groups); card chevrons and all 8 group/section
carets are `HA-ICON`s with SVGs; the entity picker dropdown shows 48 px rows
with a real icon; a `/p{Extended_Pictographic}/` scan of the panel's text
finds no emoji. At a 400 px viewport the header's `ha-menu-button` is
visible (48 px) and clicking it slides the real sidebar in (drawer at x=0,
256 px wide). With the instance language set to German, `get_panels` reports
the sidebar title *Umgebungs-Editor* and the panel header follows the user
language. Smoke test green (including the entry-reload re-registration),
0 blocking-call detections in the HA log; 143 pytest, ruff and the strings
gate pass; all five README editor screenshots retaken against the new look.

## D-2026-58 · The sun path only releases what it closed itself

**Context.** Round-17 feedback, point one: in the evening the blinds
jerked up and down several times before finally going down — far too
many actuations. The trace showed the two shading minds fighting: the
night rest commanded *closed*, the sun-path release commanded *open*
for every shadowed cover it remembered — including ones it had never
closed itself — and `issue()`'s dedup only remembers the last command,
so the pair flipped every tick. Cloud minutes and lux wiggles added
fresh targets on top.

**Decision.** Give the sun path manners:

- *Boot respect.* A cover the sun path did not close itself (nothing in
  its memory at startup) is never released by it — the night rest owns
  the evening close, and a manual move pops the sun-path memory so the
  path lets go of a cover a hand touched.
- *Never open a blackout-owned cover.* While the night rest wants a
  cover closed the sun path may shade it further but never release it.
  `_night_rest` runs **before** `_auto_shade` in `tick()` so the
  blackout decision is the one the shading path sees.
- *Dead band and settle.* Re-targets inside 10 points are ignored; a
  purely weather-caused release (clouds) must persist for
  `SHADE_OPEN_SETTLE = 15` minutes before the cover may open, while a
  geometric release (the sun left the window's sector) opens at once.
  `_sun_hits` split into `_sun_in_band` (pure geometry) plus the
  weather check so the two release reasons can be treated apart.
- *Manual-hold release re-asserts.* When a hold expires the computed
  position is sent again — opening included — via the `assert_next`
  flag, instead of waiting for the next thing to change.

**Verification.** New `test_sun_path_anti_thrash` integration test:
night-owned covers never receive an open from the sun path, cloud flips
inside the settle window produce no commands, geometric release opens
immediately and hold release re-asserts. 152 pytest, ruff and smoke
green; live instance shows no flip-flop in the debug log.

## D-2026-59 · The cleaning interval lock lives on the robot

**Context.** Round-17 feedback, point two: cleaning must follow the
room's own calendar, and the same robot was running one whole-house
pass per ON calendar. Rooms may have no presence sensor at all, and a
closing calendar must not abort a run in flight (abort was not even
required — keeping the run was acceptable).

**Decision.** The interval lock is a property of the *robot*, not of
the room: when a run finishes, `_beende` and the re-queue mirror the
learned `vacuum_end` value plus the last-finish stamp (`_zuletzt`) to
**every** area that shares this cleaner (found via `_geteilte_gebiete`),
so parallel ON calendars cannot multiply passes — the second room's
calendar sees the robot's lock and waits its turn. Candidate selection
requires the room's *own* calendar event to be running (rooms without a
calendar keep the plain hour window), and `_fenster_zu` no longer lets
a closing calendar interrupt a run in flight — only the hour window of
calendar-free rooms still ends a run. Deliberately **no mid-run
occupancy abort**: the robot itself trips presence sensors, so an abort
on "room occupied" would kill every pass; the start-time gate is the
correct place, and rooms without presence sensors stay cleanable.

**Verification.** New `test_cleaning_lock_lives_on_the_robot` (one
vacuum, two ON calendars → one pass); `test_cleaning_calendar_owns_the_run_window`
rewritten to assert the run is *not* interrupted when the calendar ends.

## D-2026-60 · Every opening gets its own down and up schedule

**Context.** Round-17 feedback, point three: "at night" was one
elevation rule for every cover. Users want per-opening control — close
at dusk *or* when it is properly dark *or* with the global night rest
*or* at an exact time, and open again at dawn *or* in the morning light
*or* when the night rest ends *or* at an exact time — and bedrooms must
respect the sleepers: while an alarm could still ring, the blind stays
down, and a fixed up-time after wake-up wins over the wake-up rule.

**Decision.** `WindowConfig` gains four fields — `down_at`
(`dusk|dark|night_rest|time`, default `dusk`) and `down_time`,
`up_at` (`dawn|morning|night_rest|time`, default `dawn`) and `up_time`
(default `07:00`) — whose defaults reproduce the old dusk→dawn
behavior exactly. Dusk/dark/dawn/morning are elevation crossings at
−1°/−4°/+2°/+6° (`NIGHT_MORNING_ELEVATION`); the `night_rest` trigger
follows the house mode being `Sleep` (the real mode with its sleep
gates, not merely the time window); the time pair is the closed span
`in_window(now, down_time, up_time)`. State lives in a per-cover latch
(remember key `nacht:<cover>`); blinds-role covers without a schedule
keep the legacy elevation baseline. The down condition **outranks** the
up condition — privacy wins when dark and past-time are both true — and
the controller never opens blindly: a cover whose position it has never
seen stays put until a close was commanded first.

*The wake-up gate.* The coordinator computes `wake_held` per bedroom:
the night is over when the person's alarm entity is on, or the wake-up
window ended (`wake_time`, weekend-aware, plus the `wake_window_min`
bound — default 60, range 0–240), or a bed presence sensor reports the
bed empty during the window; with no sensor at all the window's end
decides. Persons bind to rooms via the `bedroom` field or their bed
sides' area; an occupied sleep zone counts as a bed for everyone; a
person who is not home is never wake-held. **Every** up trigger — dawn,
morning, night-rest end, even an exact time before the window ends —
defers while `wake_held`; a fixed up-time at or after the release
simply fires. The editor shows each opening's Close/Open trigger
selects with a time input when *At time* is chosen; the schedule block
appears only when the opening's Night rest box is ticked.

**Verification.** Six schedule unit tests (time pair, night-rest pair,
dark-vs-dusk, morning-vs-dawn, wake defer, down outranks up, no blind
open on boot) plus `test_bedroom_morning_follows_wake_up` — a
freezegun-controlled 06:00 morning where Sleep ends at 06:00, the dawn
trigger holds the blind closed and the setback on, and the ringing
alarm opens the blind and warms the room at once. Live: the editor
persists Close=At time 21:30 + Open=In the morning through save and
reload, unticking Night rest hides the schedule.

## D-2026-61 · Night setback follows the wake-up, waking is coming home

**Context.** Round-17 feedback, point four: the heating night setback
must follow the same wake-up behavior as the blinds, and waking up
counts as coming home.

**Decision.** The heating ladder gained one branch: `wake_held and not
occupied → PRESET_SCHLAF`, placed after the mode's own preset logic —
the setback now holds even after the house mode left `Sleep`, for
exactly as long as the bedroom's wake gate holds, and ends together
with the blind opening. "Waking up counts as coming home" is realized
in the away-candidate computation rather than a new actuator: a person
at home contributes 0.0 minutes (full comfort demand) as soon as their
wake gate released — alarm ringing or bed empty after their wake time —
otherwise they contribute minutes until the wake window ends; persons
who are not home keep the old minutes-until-wake-time estimate. The
existing reheat preheat therefore warms towards the window's end, and
the release itself drops the away value to zero so comfort comes via
the normal path without touching anti-thrash.

**Verification.** The bedroom integration test asserts the setback
target holds while the gate holds and that 21.0 °C comfort is commanded
the tick the alarm turns on; no heating unit test changed — the ladder
branch is additive and all previous preset tests pass untouched.

## D-2026-62 · A hand that stays away eventually gives the device back

**Context.** Round-18 feedback, verbatim in spirit: the blinds never
came up, so the users raised them by hand themselves — "und sie werden
momentan auch nie wieder freigegeben". D-2026-53 was right that a hold
must not silently evaporate, but in a room whose presence is never
*seen* empty the hold was literally eternal: `release_override` or an
emptying room were the only exits. The user asked for a setting —
"manuell bediente Aktoren nach einer gewissen Zeit wieder dem Haus
übergeben … das sollte denke ich wirklich global sein" — and stressed
that the presence release and the manual `release_override` must all
keep working.

**Decision.** One global window, `manual_release_h` (default 12 h,
0 = disabled = the old eternal hold). A hold now records the time of
the **last** hand on the device — repeated fiddling refreshes the lease
— and the coordinator's per-area fact pass releases every hold whose
lease lapsed before `now - manual_release_h`. The two existing exits
are untouched and win whenever they come first: a room whose presence
is *seen* empty still releases instantly, and `release_override` still
returns a device right away; the window only ever catches what neither
of them releases. Releasing goes through the same `_release_memory`
path as the empty-room gate, so the controller forgets its dedup state
and re-asserts the computed position on that very tick. The manual
store persists holds as `{entity: iso-timestamp}`; the older bare-list
format restores with a fresh lease, so upgrading never strands an old
hold into instant release. `AreaRuntime.held` became
`dict[str, datetime]`; every consumer reads keys, so views and sensors
are unchanged. The editor's global card gains a **Hand control**
section with the window; it is deliberately *not* a per-area bound —
one promise for the whole house, exactly as asked.

**Verification.** `test_manual_hold_auto_release_window`: in the
sensorless-seen kitchen a manual cover hold survives inside the window,
is taken back past the horizon (hold gone **and** the shading decision
re-asserted the same tick), a new hand holds again, `release_override`
still releases early, and `0` lets a 100-hour-old hold stand. All
earlier hold/persistence tests pass with the timestamped store.

## D-2026-63 · The cleaning week agenda leaves the editor

**Context.** Round-18 feedback: "Die Kalenderansicht … kannst du wieder
ausbauen. Es reicht, wenn man sich den Kalender direkt ansieht." The
D-2026-43 agenda re-implemented a calendar view inside the room card —
fetching events, chips per day, add/delete forms — which duplicated
what Home Assistant's own calendar UI does better, and the editor kept
having to mirror the calendar's behavior.

**Decision.** Remove it: the agenda methods, its CSS, the ten `cal_*`
strings and the calendar picker's re-render hook all go; the editor
again only *assigns* the `cleaning_calendar` entity, and the role's own
help line ("cleaning runs while one of its events is running") carries
the meaning. Editing events happens where the events live — in the
calendar.

**Verification.** `node --check` green, string gate regenerated without
the `cal_*` keys, 153 pytest green; live screenshots of the Cleaning
group and the room card retaken against the slimmed UI (cleaner and
calendar pickers above the comfort ranges, no agenda).

## D-2026-64 · An empty schedule window is empty, not "all day"

**Context.** Round-19 feedback: the covers were given back and closed
*immediately* — "obwohl es noch nicht dämmert und auch der Himmel nicht
klar ist". Every dusk/dawn path was exonerated by the report itself;
the one trigger that closes regardless of sky or clock is the per-
opening `time` schedule evaluated through `in_window`, and `in_window`
reads `start == end` as *all day*. That convention is deliberate for
mode time profiles — but a half-filled opening schedule (`down_time`
equal to `up_time`) inherits it, and such an opening is then forever
inside its own down window: the moment a manual hold releases, the
blackout pass re-asserts the closing position.

**Decision.** The opening schedule gets its own window reader,
`_schedule_window`: a zero-width pair never fires — neither down nor
up — and the opening simply behaves as if it were on its other trigger.
The all-day semantics of `in_window` stay untouched everywhere else
(profiles). Graceful by design: refusing to *load* a config a user
already saved would be a worse service than ignoring an unfilled pair.

**Verification.** `test_schedule_zero_width_time_pair_never_closes`
holds the old repro (22:00→22:00, once the closing command, now silence
with an `idle: never closed yet` line in the diagnostics) and the whole
schedule suite stays green.

## D-2026-65 · Every decision wears its reason: the diagnostics pair

**Context.** Same round: "Vielleicht implementierst du auch mal einige
Sensoren, mit denen man all das mal anständig debuggen kann, damit ich
dir auch sagen kann, welchen Zustand das System gerade hat." When a
cover moved "wrong", the user had no way to tell what the system
believed — sun elevation, latch states, trigger evaluations, the held
set — because all of it lived in controller memory and DEBUG logs.

**Decision.** One house sensor plus one per room, pure read-only views
of state the controllers now record every tick. Each controller calls
`coord.note(area, verdict, **facts)` at its decision points; the
coordinator stores the notes per area (`AreaRuntime.debug`, cleared at
the top of every dispatch so disabled domains and removed openings
leave no stale text behind) and merges same-tick dict facts, so the
night pass, the sun path and the vent guard can each describe their
share. `sensor.dynamic_environment_house_diagnostics` states the raw
sun/sky the house believes and attributes every house fact — mode and
source, elevation, azimuth, weather, outdoor lux, night rest, the hand
window of D-2026-62. `sensor.dynamic_environment_<area>_diagnostics`
shows the newest verdict of the room and attributes all verdicts with
their facts (per-cover schedule triggers and latch state, sun demand
and anti-thrash gate reasons, heating preset with its ladder reason,
cleaning's waiting reason including the D-2026-59 lock horizon), the
world-model slice, and the manual holds with the exact `releases_at`
moment each device returns to the house. Verdict texts are English
(log-level strings, per the repo rule); the sensors are the debug
surface, not the dashboard UI — they carry no translations beyond
their names.

**Verification.** The integration test reads both sensors from the
running instance: sun facts on the house entity, the shading schedule
report and heating reason on the room entity, and a hand on the west
blind appearing under `held` with a release deadline one hand-window
ahead. Live run on the scratch instance shows a full kitchen verdict
chain — schedule, sun demand, anti-thrash gate — in the attributes.

## D-2026-66 · Covers count from their own end: direction at the boundary

**Context.** Round 20, and the user had finally diagnosed it themselves:
"Du bist davon ausgegangen, dass 0% offen und 100% geschlossen ist. Es
ist aber genau anders herum." Everything the integration had decided
spoke *closing degrees* — `RETURN_POSITION` said closed = 100, the
night position default was 100, "never closed further than 20 %" meant
20 — and every number went straight into `set_cover_position`. Home
Assistant covers count the other way (0 % = closed, 100 % = fully open),
so every single command arrived mirrored: the release at the wrong hour
"closing" the blinds fully was the integration demanding *open* and the
cover understanding *shut*. The tests never saw it because every mock
and demo cover in the suite compared mirrored numbers with mirrored
expectations.

**Decision.** The integration keeps thinking in closing degrees — the
whole config language ("night position", "never more closed than", the
rule action's position) stays exactly as it is — and converts per cover
at the one boundary that leaves the house, `_positions()`. Which way a
cover counts resolves per command: the opening's explicit
`cover_position_mode` (`open_zero` for legacy bridges that report 0 % =
open, `closed_zero` for the documented standard) outranks everything;
without it, *auto* reads the end stops the cover itself reports — state
and `current_position` together say which end is which ("closed" at 100
can only be legacy); a cover mid-travel or silent gets the Home
Assistant standard, which is also the documented semantics. The editor
states the direction per opening (auto / 0 % = open / 0 % = closed), and
the room diagnostics show the resolved word — `dir: "0=closed"` — so a
wrong-way cover is a quoted attribute, not a guess.

**Verification.** A new integration test drives one night rest over
three differently-counting covers: unreported → standard (shut = 0),
auto-learned legacy end stops (shut = 100), declared `open_zero`
outranking a standard-looking report (shut = 100); the dawn opening
mirrors all three. Every existing position expectation in both test
modules was re-read against the wire it asserts on — legacy-reported
covers keep their legacy numbers, unknown covers got mirrored. The
smoke test now proves it on a real demo cover: rule intent 40 closes to
`current_position 60`, the shading target lands at 60 and the release
at 100, and the live scratch instance shows `dir: "0=closed"` detected
on the kitchen blind.

## D-2026-67 · `dump()` must survive every field round-trip

**Context.** While tracing the round-19 complaint, a second real defect
surfaced: `store.mutate()` rewrites `entry.data` through `dump()` on
every persist — including the silent learned-value writes — but `dump()`
never emitted the D-2026-60 schedule fields. The first learned-value
write silently erased every per-opening `down_at`/`down_time`/`up_at`/
`up_time` back to the dusk/dawn defaults on the next reload. The round
19 "zero-width window never fires" hardening was real but had not been
the user's cause; this was a way for schedules to vanish entirely.

**Decision.** `dump()` now emits `down_at`, `down_time`, `up_at`,
`up_time` (and D-2026-66's `cover_position_mode`) for every window, and
the window round-trip test pins the full stored dict, so a field added
to the schema cannot slip through unpersisted again unnoticed.

## D-2026-68 · The diagnostics show the Soll, not just what happened

**Context.** Round 21: "Der Sensor 'Diagnose' für jeden Raum ist doch
eher ein 'Wird gereinigt' … Hausdiagnose sollte noch mehr anzeigen,
also z.B. dass Rollos runter oder hochgehen sollten oder welche
Lichtszene theoretisch gerade läuft. … Quasi der Sollzustand. Die
Realität (also physisch) ist dann der Istzustand." The room sensor
states *one rolling verdict* — when cleaning was the last domain to
speak, the room "Diagnose" reads like a cleaning status; and nowhere
did the system admit what it currently *wants* of a device, so Soll
and Ist could only be compared by hand.

**Decision.** Every command is now stamped into a per-area *desired
ledger* (`AreaRuntime.desired`): entity → service, wire payload and —
for covers — the same demand in the integration's own closing degrees
plus the resolved direction. A hand on a device voids its entry until
the next command re-stamps it, and a domain that stops deciding stops
being believed: entries are pruned whenever their domain survives a
dispatch without recording any verdict. The room sensor's state line
becomes the Soll summary ("1 cover down · 2 lights off · heat 17°"),
its `should` attribute pairs each wanted state with the live device
reading (`is`, `position`) — a mismatch there is the bug worth
reporting. The house sensor gains `rooms`: per area the mode Auto
currently resolves to and the room's Soll line — the mode theory in
one glanceable attribute.

**Verification.** The diagnostics test drives the pair end to end:
deep dusk puts the blind into the ledger (`want.position 0`,
`closing 100`, `dir 0=closed`) while the device still reports open —
the Soll/Ist gap visible — a hand removes the entry, and the house
sensor's `rooms` attribute names each room's mode and Soll. The live
scratch instance shows the full picture across all three rooms.

## D-2026-69 · One broken row must not blank the editor

**Context.** Round 21, urgent: "Jetzt sehe ich im Editor meine
konfigurierten Räume nicht mehr und kann auch keine hinzufügen." The
round-20 direction select passed a *function* where `selectBox`
iterates its options — a runtime `TypeError` inside `_coverRow` that
took down the render of every room card. `node --check` had passed
because the file parses fine; no gate had ever *rendered* the panel.

**Decision.** Fixed the argument, and hardened on two levels. In the
panel, each cover row is rendered behind a try/catch that degrades to
a one-line error note for its own cover instead of swallowing the
list. And `scripts/check_panel_render.js` now renders a real cover row
head-less: a ~150-line DOM stub, the actual panel code, one fixture
opening with schedule and direction select — it fails exactly where
the user's browser failed ("opts is not iterable") and is part of the
gate list from now on.

**Verification.** The harness was proven both ways: with the bug
re-inserted it exits 1 with the same TypeError, with the fix it exits
0 naming the rendered direction options.

## D-2026-70 · Cleaning is a booked calendar day — once per room per day

**Context.** Round 22: the robot cleaned the bedroom at ~19:00 "Für
heute hat nur der Kalender der Küche einen Eintrag von 19 bis 22 Uhr."
Wanted: "Der Roboter soll nur die Räume reinigen, die einen Kalender
für den Roboter haben und auch nur dann, wenn der Kalender gerade einen
Termin zum Reinigen hat. … Zudem soll der Roboter einen Raum natürlich
nur ein mal am Tag reinigen, es sei denn, ich schicke ihn noch mal
explizit los." The scheduler gave every calendar-free room the
`start_hour`..`end_hour` fallback window (defaults 10–20), so the
bedroom — booked by nobody — was a perfectly normal candidate at 19
o'clock. The user also shared their legacy central-control automation:
labels `do_cleaning`/`force_cleaning`/`is_cleaning`, a per-room
scheduler-entity gate, a BFS over passage labels — and a robot steered
per room via `vacuum.clean_area`.

**Decision.** Three gates, one escape hatch.

1. **A room without its own `cleaning_calendar` is never a candidate.**
   The hour-window fallback is gone; so are the `start_hour`,
   `end_hour` and `interval_hours` bounds. Older config flows
   materialised every bound of an enabled domain into stored entry
   data, so `parse()` migrates those three keys away before validation
   — live configs set up cleanly, and the next editor save persists
   the cleaned bounds (only genuinely unknown keys still fail loudly).
   Only while *the room's own* calendar shows an event may it be
   queued — the kitchen's 19–22 entry means nothing to the bedroom.
2. **A room the robot served today waits until tomorrow.** The
   persisted `vacuum_end` learned key doubles as the day mark; the old
   `interval_hours` cooldown is replaced by it ("ein Mal am Tag" is a
   day, not a span). A per-room run marks only its room; a whole-house
   pass marks every room the robot serves, so D-2026-59's one-pass
   rule for shared robots survives.
3. **An explicit dispatch outranks both gates.** The rule intent
   `an: true` is the legacy `force_cleaning`: it queues the room past a
   closed calendar and past the day mark — armed once per intent
   acquisition, so a held intent is one run, not a loop.
4. **Capable robots get per-room orders.** A robot reporting HA's
   `CLEAN_AREA` feature is sent with
   `vacuum.clean_area cleaning_area_id=[area]` — exactly how the legacy
   automation steered it — instead of `vacuum.start` letting the map
   decide. HA 2026 routes that service through the entity registry's
   area mapping (room → robot zones), so the per-room lane additionally
   requires a non-empty mapping entry for the booked room; robots
   without feature or mapping keep the whole-house `vacuum.start`
   (the smoke's demo vacuum advertises the bit but maps nothing — it
   lives in that fallback).

**Verification.** New integration tests pin each gate: a room without a
calendar is never queued, a booked calendar starts the run, the day
mark blocks a second pass (and survives a restart), `an: true`
outranks calendar *and* day mark and stays a single dispatch, a
CLEAN_AREA robot receives `clean_area` with the booked area and marks
only that room — the next booked room still gets its own pass.

## D-2026-71 · A per-room sensor for "is the robot really cleaning here"

**Context.** Same round: "Implementiere noch einen Sensor pro Raum, ob
dieser gerade vom Roboter TATSÄCHLICH gereinigt wird oder nicht." The
diagnostics note says what the scheduler is *doing*; nothing stated
plainly which room the robot is physically washing right now.

**Decision.** `binary_sensor.dynamic_environment_<room>_cleaning`
(device class `running`): on exactly while the robot serving this room
reports `cleaning` and the run concerns this room — a per-room dispatch
lights only its room, a whole-house run lights every room that robot
serves. Not queued, not booked, not scheduled: only the physical act,
the live `is_cleaning` of the legacy labels.

**Verification.** The CLEAN_AREA test drives the sensor end to end:
off before the run, on for the kitchen while the robot cleans, off next
door, off again when docked.

## D-2026-72 · The morning twilight lifts the blinds, not the sun

**Context.** A December morning: the civil dawn is underway, night rest
over, consideration over, no hand on anything — and the living room
(mixed, nobody sleeps there) still sits with its blinds down, while the
bedroom's 08:30 wake-up time (which never applies to this room) looks
like the culprit from the outside. The real culprit was a constant: the
blackout opened at **+2° elevation** — about fifteen minutes *after*
sunrise, i.e. long after the morning twilight the user was standing in.
The wake-up gate itself is per-room and was never involved.

**Decision.** `NIGHT_OPEN_ELEVATION` drops from +2° to −4° — the
floor of dawn. The evening close keeps priority (privacy wins while it
holds), so a room flips where it closes: with the default
`night_blinds_at_dusk` that is −1° (end of civil twilight, the first
real light), with the deep-dusk rule at −4° — the blind now climbs
*during* the morning twilight instead of some minutes after sunrise.
The twilight hold band disappears by design: the sun crosses each
elevation once per passage and the latch absorbs the rest, so no
hysteresis is lost in practice. Bedroom deferral (D-2026-47) is
untouched — sleepers in the room still hold *their* blinds, and only
theirs.

**Verification.** The baseline integration test now opens at −0.5° and
stays shut at −1.0° (the close threshold dominating); the sleeper test
holds at −0.5° and opens on waking; all earlier dusk/dark close cases
unchanged.

## D-2026-73 · The night survives a restart; bedrooms sleep in everywhere

**Context.** Same December morning, second half: even after D-2026-72
the bedroom stayed down — all day. The user had just updated, and the
update restarts Home Assistant: the blackout's "closed last night"
latch lived only in memory, so the boot pass saw no prior close and
"never open blindly" held the blinds until the *next* dusk. The user's
follow-up also surfaced a semantics question — wake time 08:30 with
the default 60-minute wake-up window means "open by 09:30 at the
latest", and *consideration* (Rücksichtnahme, 120 min) holds nothing
about blinds at all: it is lighting, heating and notifications only.

**Decision.** Three changes. (1) The night latches (`nacht`,
`nacht:<cover>`) move from the in-memory command dedup into a small
persistence store (same pattern as the manual holds, D-2026-53). Only
the *closed* state is ever saved — the morning opening clears the
latch — so a restored store can only say "closed for the night, not
yet opened", which is exactly the fact a mid-morning restart needs.
"Never open blindly" keeps guarding covers that truly were never
closed. (2) The blackout baseline now also defers to `wake_held`: a
bedroom morning holds *every* opening — baseline or schedule — while
an alarm could still ring or someone is still in bed; per-room as
always, so a bedroom's wake time never reaches into the living room.
(3) The README spells out the two mix-ups (window-end deadline;
consideration ≠ blinds).

**Verification.** A new integration test closes at night, reloads the
config entry for real (store on disk), and opens at −0.5° — the
latch survives. The sleeper unit test gained the `wake_held` case;
rooms without sleepers are unaffected (`wake_held` is False there).

## D-2026-74 · Zones are the house's, not the room's

**Context.** Round-24 feedback asked for a *Zonen* card under global
configuration: "Zonen sind doch global und sollen später wiederverwendet
werden". Zones had always lived inside one area — a "sofa corner" was a
property of the living room — which made the concept unrepresentable
the moment a zone's presence sensor or lamp touched two rooms, and
buried a house-wide idea one card level too deep.

**Decision.** Zones move to `global.zones`: name → `{presence, rooms,
sleep}`. A zone carries the **rooms it spans** explicitly — inferring
them from the lamps' areas broke the useful case (a sleep zone with no
lamps of its own) — and the editor ticks rooms onto a zone with chips.
Lamps join a zone through the room's per-entity settings
(`entities[eid].zone`, D-2026-75) instead of a per-zone light list.
Areas keep a *runtime-only* `zones` view: on every config or registry
change the coordinator synthesises, per area, the global zones whose
`rooms` include it with that area's lamps attached — every existing
consumer (lighting follow, occupancy, per-zone sensors) keeps reading
`area.zones` untouched. `_migrate` lifts stored per-area zones into the
library (colliding names get the area id as prefix, lamps their zone
and type), so old configs keep loading.

**Consequences.** One zone can light several rooms; renaming a zone in
the editor also renames every lamp's `zone` string. The editor's room
cards no longer edit zones at all — the global *Zones* card is the one
place.

**Verification.** Model tests cover the legacy lift (including the
collision rename); an integration test defines a global zone, ticks
`living_room` onto it, binds a lamp through the entity settings and
watches the room flip occupied and the zone lamp follow.

## D-2026-75 · Opt-out instead of opt-in: every device in the room takes part

**Context.** "Die Entitäten (Lampen, Heizkörper, Fenster, Musik, …)
sind doch alle schon den Bereichen zugeordnet — die sollen standardmäßig
aktiv sein, Abwählen statt Zuweisen, und der Typ (Fenster/Tür,
Hauptlicht/Nachtlicht) soll direkt dran einstellbar sein." The editor
made users *assign* per role what Home Assistant already knows: every
entity's area. That is duplication with extra steps — and everything
unassigned silently did nothing.

**Decision.** Room participation is the **default**. The coordinator's
auto-discovery (`_apply_auto`, run on every tick after config or
registry changes) buckets each entity whose HA area is a configured
room: lights by their light type's role, climate → thermostats,
media_player → speaker, motion/occupancy/illuminance/window/door
contacts by device class, covers → auto openings joining the night
rest with defaults (device classes like awning or gate excluded).
`AreaConfig.role()` returns explicit + auto minus the opted-out:
`opt_out: [entity_id]` is the only "never touch this" switch, and
`entities: {entity_id: {role, light_type, zone, kind}}` holds per-
entity decisions — a forced role, a lamp's type and zone, a cover's
window-vs-door kind. Auto openings are runtime `WindowConfig`s
synthesised next to the configured ones (`all_windows()`), so blackout,
ventilation and the diagnostics report see them like any opening; a
cover owned by a real opening is never doubled. `controlled_by()`
counts auto members as integration-controlled, so hand operations on
them still hold (D-2026-53). The editor lists the area's entities on
top of the room card — checkbox, type badge, gear → the settings dialog
(type / zone / role); devices that moved out of the area surface in a
"moved away" shelf instead of lingering invisibly. Global exceptions
lose their UI ("das regeln wir in Zukunft anders") — the key keeps
working for hand-edited configs; per-device opt-out replaces it.

**Consequences.** A room needs no role pickers to work: pairing a bulb
into the HA area is the configuration. Explicit role assignments stay
as overrides; the wizard and old configs are untouched.

**Verification.** Integration tests seed a HA area with a blind, a
motion sensor and a lamp through the entity registry and prove they
act with *zero* configuration (presence lights the lamp, the blind
joins the blackout), and that unchecking keeps both untouched. The
headless render harness now renders the whole page — floors, device
list, dialogs — not just a cover row.

## D-2026-76 · Floors: one robot per floor, rooms under their HA floor

**Context.** "Räume sollen unter ihren Etagen liegen, der Saugroboter
gehört pro Etage gesetzt, und die Etagen-Karte darf noch mehr sinnvolle
Einstellungen haben." Cleaning was per room — with one robot per floor
every room had to repeat the same vacuum, and the editor listed rooms
flatly while homes are vertical.

**Decision.** The editor groups rooms by their **HA floor registry**
entry (`ha_floors`, `floor_id` on each area); rooms without a floor sit
in a "Rooms without a floor" shelf. `global.floors` keys by floor id and
holds the two things that scale per floor: `cleaner` — the floor's
robot, which every room on the floor gets as its auto cleaner (a room's
explicit `cleaner` role still outranks it, and a floor with no setting
falls back to the first vacuum found in its rooms) — and
`cleaning_calendar`, a floor-wide trigger inherited by every room that
has no calendar of its own. Nothing else is duplicated from HA: floor
membership itself is edited in Home Assistant, and the editor says so.

**Consequences.** Multi-floor houses configure cleaning once per floor
card; rooms stay clean (no per-room robot picker). The D-2026-70/71
per-room calendar semantics are untouched — the floor calendar is just
an inherited one.

**Verification.** An integration test puts a cellar on a HA floor with
only the floor's cleaner and calendar set and watches the robot start
while the calendar is on; the editor API test pins `ha_floors` and the
per-area `floor_id`.

## D-2026-77 · Every HA area is a room; rooms and floors switch off

**Context.** "Du setzt die Etagen einfach so da hin — warum nicht auch
die Räume einfach so in die Etagen? Ich muss sie dann entsprechend
abwählen / deaktivieren können." Floors listed the HA floor registry
while rooms still had to be *added* to appear — the last corner of the
editor that still opted in.

**Decision.** Every Home Assistant area is a managed room by default:
the coordinator materialises a default `AreaConfig` for each registry
area missing from `entry.data` at setup, and the editor lists every
registry area inside its floor card (new ones collapsed). The opt-out
is `AreaConfig.enabled` (default `true`): a disabled room keeps every
setting but leaves the runtime — no controllers, no entities, nothing
watched (`HouseConfig.live_areas()` is the only loop platforms and the
coordinator iterate). The floor header carries a power toggle that
switches **all rooms of the floor** at once; there is deliberately no
floor flag in the model — the floor toggle is a bulk operation over
its rooms, so no second source of truth can drift.

**Consequences.** Pairing a device into an HA area is now the whole
configuration end to end: the room appears on its floor, all
controllers on, devices in. "Remove room" becomes "switch room off"
(the trash stays for ghost areas whose HA area was deleted). Disabled
rooms' entities disappear through the existing stale-unique-id cleanup
on reload.

**Verification.** An integration test creates a bare HA area, reloads
the entry and shows the room acts without ever appearing in
`entry.data`; switching it off makes its entities vanish on reload
while its stored settings survive. The editor API lists every registry
area whether configured or not.

## D-2026-78 · Devices live inside their controller domain

**Context.** "Du hast jetzt eine Rubrik Geräte in die Räume eingebaut.
So war das nicht gemeint. Die Geräte gehören in die jeweiligen Domänen.
Und die Domänen können auch alle ausgewählt sein — ausgeschaltet wird
dort, wo man sie ein- und ausklappt."

**Decision.** The room-level "Devices" section is gone. Every device of
the room shows up inside the domain section of its controller —
light/switch/fan → Lighting, cover → Blinds, climate → Heating,
vacuum → Cleaning, media_player/notify → Notifications; everything
else (sensors, persons, …) lives in a "Sensors & facts" section that
carries the role editor and the "moved away" shelf. New rooms get
**every domain switched on** (materialised defaults). The domain's
on/off switch moves into the domain section header (power toggle next
to the collapse caret); the "Controllers" chip row is removed. A
cover's participation checkbox is its entry in the openings list —
unchecking removes the opening and opts the cover out, so the
D-2026-75 auto night rest skips it too.

**Consequences.** One glance at a domain shows every device it drives
and what is off; the double cover toggle (device list vs. Blinds group)
is gone. Role pickers keep working as overrides exactly as before —
they just sit beside the devices they override.

**Verification.** The render harness renders the per-domain device rows
and asserts a lamp lands under Lighting, a blind under Blinds and a
vacuum under Cleaning; the existing D-2026-75 auto-discovery tests keep
passing unchanged.

## D-2026-79 · Device settings open an automation-style sheet

**Context.** "Das Konfigurationspopup soll so funktionieren wie im
Automations-Editor: auf dem Desktop rechts, auf Mobilgeräten modern am
unteren Rand, wie die Bubble-Card-Popups."

**Decision.** Clicking a device row opens its settings in a **sheet**:
a right-docked drawer on desktop (≥ 1024 px), a bottom sheet with a
grabber on small screens, scrim behind, Done in the footer. The sheet
carries everything the device can decide — light type and zone, the
*full* opening editor for a cover (kind, sun shading, night rest,
schedule, position counting, compass, sun-height band, contact sensor,
details), the role for a sensor. The centred `_dialog` stays for the
compass and sun-height tools, which are pickers, not settings.

**Consequences.** Cover configuration leaves the cramped inline rows;
long opening editors stay readable on a phone. The panel gains no
dependencies — the sheet is DOM and CSS transitions in the panel's own
shadow host.

## D-2026-80 · Automation-style expandables throughout

**Context.** "Das mit dem Ein- und Ausklappen soll EXAKT so
funktionieren wie im Editor für Automationen, wenn man z.B. einen
Wenn-Dann-Block einfügt." Also: person cards must collapse too.

**Decision.** One `_expandable` primitive renders every hierarchical
block — global cards, floor cards, room cards, domain sections, the
facts section and person cards — in the automation editor's visual
language: caret at the head's left that rotates, click anywhere on the
header toggles with an animated height, body content is indented
behind a vertical rule, and the block's power toggle and delete live
at the header's right. Collapsed state persists per block in
localStorage as before; toggling no longer re-renders the whole panel.

**Consequences.** The panel reads as one nested block tree, matching
what users already know from automations; the old mixed idiom of
`details` groups plus chevron-right cards disappears.

## D-2026-81 · A release only asserts what the house demands now

**Context.** Field report: at noon a resident lowered the blinds at the
wall switch — seconds later they rose again, five or six times in a
row. In the evening, after dusk had closed them, raising and stopping a
blind made it climb fully open seconds later; giving it back through
`release_override` opened it instead of closing it again. Two defects
met: the empty-room hold release fired on the next tick even though
presence had never seen the operator (an "off" reading said nothing
about the person at the switch), and the sun path's release re-assert
treated its *own* memory as the only ownership test — a blackout-owned
cover whose memory had been popped sailed past the "darkness outranks
the sun" gate (which was conditioned on `current > 0`) and received a
full opening. The old doctrine "a release re-asserts the computed
position, opening included" meant a sun path with nothing to ask
commanded position 0 — open — over whatever the human had just set.

**Decision.** Releasing a manual hold re-takes the device only where
the house *positively demands* a position right now: a blackout whose
latch is still closed re-arms (the down trigger, still true, closes the
released cover again on the next pass); a sun path with a live shading
demand re-asserts it; where nothing demands anything, the human's
position simply stands — the sun path's "0" is silence, never an
opening command. Blackout ownership is decided by the latch alone
(`_blackout_owns`), independent of the sun path's memory, and it blocks
every sun-path move on that cover while it holds. The empty-room
release ends only a *confirmed* hold: presence must have been seen
occupied at some point since the hand (a room reading occupied at the
moment of the touch confirms instantly); holds in rooms whose presence
never noticed the operator — or with no presence sensorry at all — end
only via `manual_release_h` or `release_override`. Presence stays
entirely optional; only sun, weather and time drive the shading
decision itself.

**Consequences.** Manual operations finally stick: the house never
fights a position it never asked to move, and a released night cover
goes *down* — the trigger that closed it still speaks. Test doctrine
flipped accordingly: release into darkness recloses, release without
demand issues nothing, and an unconfirmed "empty" never ends a hold.

## D-2026-82 · Handing a device back returns it to the rhythm

**Context.** D-2026-81 had a release re-take a device only where the
house *positively demanded* a position right now — "no demand, the
human's position stands". The field trial showed that strands devices:
a blind lowered at noon and released (or given back by the 12 h hand
window after a long sleep) stayed down — with no sun on the glass the
sun path demanded nothing, so "back into Auto" never happened. Fixing
it by hand would mean driving the blind *and* releasing it *and*
handing the house the domain back — the opposite of a house that
works. Mode changes showed the same gap: switching `Sleep` → `Auto`
left the bedroom blinds down.

**Decision.** Release means *back into the automatic flow*: the house
re-asserts its currently computed target, opening included — the
baseline of a cover with no demand is open, and the position a human
left does not survive the hand-back. The two fixes from D-2026-81
stand and carry the original report on their own: an "empty" reading
ends only a *confirmed* hold (presence must have noticed the holder
since the touch; rooms without presence sensorry are untouched), and
blackout ownership is decided by the latch alone — releasing into
darkness re-arms the blackout, so the cover goes *down*, never up.
Additionally, picking a mode on any select is itself a hand-back:
every manual hold of the picked scope — one room, or the whole house
on the house select — ends with it; `Manual` alone keeps holds
standing, because there the house is told to keep its hands off.

**Consequences.** While a hold stands, nothing moves the device; when
it ends — by service, by horizon, by a confirmed empty room or by a
mode pick — the house's rhythm takes over on the next tick. The fight
from the report was the premature release plus the blackout bypass,
both still fixed; re-asserting the Soll after a *real* release is
what "Auto" means.

## D-2026-83 · The panel is the onboarding — the wizard is gone

**Context.** Adding the integration once walked the user through eight
wizard steps (global sources, areas, class, roles, domains, windows,
passages) before creating the entry. Since D-2026-75/77 the runtime
decides all of that kindly by itself: every HA area is a managed room
until switched off, every device participates until opted out, and the
editor offers discovery proposals, icons and plain-language help *at the
place where each setting lives*. The field trial confirmed what the
decision log suspected — the wizard was clicked through without being
read, and its pre-answers were then changed in the panel anyway.

**Decision.** The config flow is a single confirmation step that creates
an empty, parseable house (D-2026-83); the editor panel *is* the
onboarding. `_discovery` stays in `config_flow.py` because the editor
borrows it. The wizard's "window cover supersedes the blinds role" step
retires with it — under the opt-out model the panel assigns covers
directly and the roles map is only the explicit override layer. The
smoke test now configures its demo house over the editor's `/config`
API, the same path the panel uses.

**Consequences.** One install path, one place to explain anything. The
README's setup section shrinks to "add the integration, open the panel".
`quick_trip_min` and `eco_deep_min` remain dormant knobs (flagged during
this rewrite): they ship as number entities no controller reads — to be
wired or removed before 1.0.

## D-2026-84 · Travel limits are hard bounds on every commanded position

**Context.** Users read "never more open than" / "never more closed than"
as the cover's travel limits — valid always. The implementation only
honoured them inside the sun pass, so the night rest drove a limited
window fully shut and the vent pin, rule intents and releases ignored
them entirely; worse, the two help texts described each other's field,
which made even the working clamp look broken.

**Decision.** `pos_min`/`pos_max` are hard bounds on every position the
integration commands. The clamp lives in `ShadingController._positions`,
the one door every shading command leaves through, so sun, night rest,
vent pin, rule intents and releases obey it by construction. Several
openings sharing one cover intersect their bounds (an impossible
intersection keeps the more-open bound). The help texts now say in both
languages what the fields really are, for both of them.

**Consequences.** A door-open pin stops at a configured `pos_min`
instead of forcing fully open — the user's bound outranks the pin. The
sun path's own per-window clamp stays (its anti-thrash bookkeeping must
compare the clamped target), and `_positions` clamping is then the
safety net for every other path.

## D-2026-85 · The cleaning day mark is earned at the dispatch

**Context.** A kitchen cleaned twice directly in a row: the "already
cleaned today" mark was only written when the robot docked, while the
run itself lived in memory alone. Restarting Home Assistant mid-run
(e.g. a deploy) erased both, and the still-open cleaning calendar sent
the robot out a second time the same day.

**Decision.** The day mark is written when the robot leaves the dock,
not when it returns — mirrored to every area sharing the robot and
persisted through the learned store as before. A run that ends early or
badly consumed its day before as well, so this only moves the mark
across restarts, not its meaning. An explicit dispatch still lifts the
mark (D-2026-70 unchanged).

**Consequences.** Rebooting mid-run can no longer double-clean a room.
The note in the diagnostics says "cleaned today at HH:MM", now quoting
the dispatch time.

## D-2026-86 · One action, one INFO line — quiet otherwise

**Context.** Debugging a live house meant raising the logger to debug
and drowning in per-tick lines. The question "why did it do that?"
deserved a single answer per executed action, and normal operation
should log nothing at all.

**Decision.** Every service call that really leaves the integration
gets exactly one INFO line from `coordinator.async_issue`: the command,
its targets and values, the deciding domain and area (from the dispatch
context `_guarded` sets), and the why — the domain's latest verdict
note, or an explicit `reason` where no note fits (mode scripts,
announcements). Commands swallowed by dedup, ticks that change nothing
and missing-target skips stay silent; the old per-call INFO lines
(`house mode → …`, `notify → …`) fold into the action line or drop to
debug.

**Consequences.** The default log level shows exactly the actions the
house executed, one line each, greppable by `action:`. Debug lines
remain for tick-level tracing when explicitly enabled.

## D-2026-87 · The heating absence ladder gets wired

**Context.** `quick_trip_min` and `eco_deep_min` shipped as number
entities and PLAN §6 promised the ladder ("away briefly → nothing;
away → eco_deep from `eco_deep_min`"), but no controller read them:
every entry into Away commanded the deep setback immediately, so even
the shopping trip cooled the house fully and the reheat logic had to
warm it back.

**Decision.** The Away branch of the ladder implements the promise:
under `quick_trip_min` the pre-departure preset simply holds (a deep
preset never carries over — eco is the cap), between the two bounds the
room ecools, and only past `eco_deep_min` does it deepen (consideration
still parks the sleeping side at eco). The Away minutes are the house's
continuous Away duration — `house.away_since`, persisted with the night
latches so a restart cannot reset a day trip back into the grace.

**Consequences.** The two knobs are honest now; the dormant-knob flag
from D-2026-83 clears. Default behaviour changes for every absence
under an hour: eco instead of deep — that is the documented promise,
and anyone who wants the old behaviour sets `quick_trip_min: 0` and
`eco_deep_min: 0`.

## D-2026-88 · Ventilation positions per opening

**Context.** The room-level `vent_position` treated every window
identically; the tall kitchen window that needs to stay wide for
drafting and the small bathroom one that only needs a finger's width
could not be told apart.

**Decision.** `WindowConfig.vent_position` (default empty) pins one
opening while its contact is open; the room's bound stays the fallback
for every cover without an own value. The open-door pin (fully open)
outranks all of it — crossing a doorway beats any pin.

**Consequences.** The vent guard now commands per pin group instead of
one command for all covers; the travel limits of D-2026-84 clamp every
pin as always. The editor shows the field in the opening's Details.

## D-2026-89 · The room picks its night rhythm; openings follow

**Context.** "Close already at dusk" confused: it was a 0/1 comfort
range that only affected the blinds-role baseline, while every window
silently carried its own dusk/dawn defaults — five vocabulary sets for
one question ("when is the night here?").

**Decision.** Each room gets an explicit night rhythm: `night_down_at`
(dusk | dark | night_rest) and `night_up_at` (dawn | morning |
night_rest). Blinds-role covers obey it directly; every window trigger
gains `follow` as the new default, so a room with one rhythm configures
nothing per window — and a window that sets a trigger overrides the
room for itself (exact clock times stay a per-opening precision). The
`night_blinds_at_dusk` bound retires; the loader migrates it (1 →
dusk, 0 → dark). The baseline keeps its pairing semantics — down
outranks up, nothing opens blindly, sleepers and the wake gate defer
the morning.

**Consequences.** One place answers "when does this room sleep", and
the wake-up-window help now says exactly when the morning gate opens
(wake time → +`wake_window_min`, alarm/empty-bed release, end-of-window
release) instead of hinting. The editor shows the two selects above the
openings and "Follow the room" as the windows' first choice.

## D-2026-90 · Wake times become the person's own from–to bands

**Context.** A person carried a single `wake_time` plus a weekend
variant, and every room could add a `wake_window_min` of slack on top.
The pair read as a mysterious "von–bis" that was nowhere labelled as
workday/weekend, the slack knob was a fourth place to answer one
question ("when may the bedroom morning start?"), and the field report
was blunt: the whole mechanism confused more than it helped.

**Decision.** Persons get `wake_times`: a list of bands, each naming
its weekdays and an explicit from–to span. Until the *from* the night
still rules; an alarm that rang or an empty bed release earlier; by the
*to* the night is over for good — that span *is* the snooze grace the
room-wide window used to grant, now visible per person per day. No
band for the weekday and no bed sensor: nothing holds. The pre-heat
horizon keeps both anchors it had (absent sleepers aim at the *from*,
sleeping ones at the *to*). The `wake_window_min` bound retires, the
loader migrates the old pair into two bands with an hour of grace each
and strips the bound.

**Consequences.** The editor gets a real list editor (weekday chips,
from, to) instead of two bare time fields; the wake gate's help text
describes one concept the user can see. Behaviour at defaults is the
old behaviour; anyone whose room used a custom window finds it as an
editable per-person span. The D-2026-61/73 gate stays — only its
clock moved to the person.

## D-2026-91 · The rhythm follows the sun's direction, and the words
mean their start

**Context.** A December field report: civil dawn at 07:40, living-room
shutters still down — the room picked "dusk" closes and "dawn" opens,
and "the down trigger outranks the up trigger" held the shutters down
until the sun climbed back over the *dusk* line (-1°, past 08:10).
The pairing rule was written for the evening (so a shutter does not
open again an hour after closing) and silently taxed the morning with
it. Two further traps: the trigger elevations sat mid-twillight (-4°)
where the labels promise their *start* ("Bei Morgengrauen" — not
"after"), and a morning restart stranded closed covers all day —
"never open blindly without a prior close decision" outranked a
fully due up trigger.

**Decision.** The rhythm is directional. While the sun is climbing,
the up trigger rules on its own line — the morning opens at dawn even
while the evening's down condition would still technically hold;
while the sun sinks or rests, the down trigger rules as always. And
every trigger word fires at the start of what it names: dawn opens at
the first grey light (-6°, the start of civil dawn), "dark" closes as
the last light fades (-6° descending), "dusk" keeps its just-after-
sunset line (-1°), "morning" its +6°. Lastly, the blind-opening guard
is gone: a due up trigger *is* the permission — opening is never the
dangerous direction; the sleep deferral and the wake gate still defer
it, holding is still what an unspoken rhythm does.

**Consequences.** `NIGHT_OPEN_ELEVATION` and `NIGHT_CLOSE_ELEVATION`
move from -4° to -6° (one line, two directions — the direction picks
the meaning); the shading domain tracks the sun's trend from tick to
tick. Mismatches like dusk-close + dawn-open now read exactly as they
sound: shut down at first dusk, up at first grey. A restart at dawn
no longer needs the afternoon to notice.

## D-2026-92 · The room's night gets a clock, and the words match

**Context.** With the rhythm directional (D-2026-91) the elevation
words finally mean what they say — but a fixed "quiet hours start at
22:15" style of night was only expressible per opening, not per room.
Field feedback also noted the naming: the room's rhythm rows read
"Close at night"/"Open at night" while the openings right below simply
say "Close"/"Open", and the room lacked the "At time" choice its
openings had.

**Decision.** The room rhythm gains the ``time`` trigger on both sides,
reading the room's own ``night_down_time``/``night_up_time`` pair —
the same zero-width guard as an opening's pair (equal times never
fire). Windows with ``follow`` inherit the clock along with the word.
The editor labels the room rows "Close" and "Open" like the opening
rows and shows the time input next to a "time" pick.

**Consequences.** One more vocabulary word in the rhythm (`time`) for
down and up alike; the room config grows two HH:MM fields with
22:00/07:00 defaults. A room on the clock behaves day-like outside its
night span — the up side says "not night → free", which is the whole
point of naming your own hours.

## D-2026-93 · The integration reads HA's clock, not the machine's

**Context.** A December field report: bedroom shutters stayed down long
after dawn while every elevation-driven room opened on time — and the
diagnostics showed `wake_held` still true at mid-morning. The HA server
turned out to run its OS clock in a zone two hours off the configured
`Europe/Berlin` (container misconfiguration). The integration had been
reading the wall clock through naive `datetime.now()` — the *machine's*
time. Every wall-clock feature (wake bands, night rest, quiet hours,
time profiles, day marks) therefore ran two hours behind the
household's actual clock, while every sun-elevation feature — which
HA computes internally — was perfectly on time. Exactly the split the
user observed.

**Decision.** All clock reads go through `homeassistant.util.dt`
(`dt_util.now()`), which follows the timezone configured in Home
Assistant — the only clock whose wall time means anything to the
house. Persisted stamps became tz-aware ISO strings; the loaders
normalize old naive entries into the default zone, epoch restores use
`utc_from_timestamp` (durations are zone-blind), and the vacuum day
mark restores as *local* — it speaks the household's calendar, and a
UTC date would flip it around local midnight.

**Consequences.** Correct behaviour on any correctly-configured HA;
correct behaviour on a mis-zoned OS — the OS clock stops mattering.
Old stores self-heal on the first write. The test harness ships a
non-UTC default zone, so time-freezing tests pin
`dt_util.DEFAULT_TIME_ZONE` through a shared `frozen_clock` helper.

## D-2026-94 · Cleaning attempts: the robot asks first and retries on its own

**Context.** Field report from the beta: the robot was sent into a room
that was not ready — the door was shut, the room had no edge in the
passage graph, or a sensor simply never fired — and it came back having
cleaned nothing. Under D-2026-85 every run end earned the day mark, so
the missed room stayed dirty until tomorrow's calendar event. The user
asked for: a configurable retry after a configurable delay, a limited
number of attempts, a heads-up message ("the robot wants to clean room
X — please clear the way") with configurable urgency, the cleaning mode
per attempt where the robot supports it, and the robot configured per
floor rather than per room.

**Decision.** A dispatched run that ends **without the robot ever
reporting `cleaning`**, or ends in `error`/`unavailable`, is a *failed
attempt* — pure robot-state logic, no runtime heuristics about why. The
floor's `attempts` (default 3) count dispatches per booking; a failed
attempt schedules the next one after the floor's `retry_min` (default
15), persisted in the learned store (`clean_try`, `clean_retry_at`) so
retries survive restarts. Pending retries skip the day mark — the room
is booked and dirty, that is exactly what the mark was earned for — but
still bow to occupancy, consideration and passages, and they bow to
their calendar: if the booking window ends, the retry is abandoned
("the booking window ended" note + message). Exhausting the attempts
abandons likewise; the next calendar event starts a fresh cycle.
A run that did clean clears the attempt state. An explicit `an: true`
dispatch (D-2026-70) resets the cycle and never counts as a retry.

Before **each** attempt the room can ask the household to clear the
way: a room whose `prep_message` is set (with `{room}` standing for the
room's name) sends exactly that text through the notifications domain
at the room's `prep_urgency` (default info) and dispatches
`prep_lead_min` minutes (default 0) later — once per attempt, and a
room that turns unready during the lead delays the dispatch without
re-notification and without burning the attempt. A room with no message
sends nothing and leaves at once: the message is what opens the
preparation window. (The same-day first cut additionally announced
failures and abandonment at `warning` — retired the same day by
D-2026-95: the cleaning domain only ever sends the room's own texts.)
How the robot then actually cleans — fan speed, mopping,
how hard it scrubs — stays **the robot's own decision**; the scheduler
never touches modes. (The same-day first cut had carried per-floor
`fan_speeds`/`mop_modes` lists driving `vacuum.set_fan_speed` and the
robot's mopping select — HA core has never standardised mopping, only
the brands' select entities exist — and the feedback was that the
robot's own modes are quite enough; the keys are swept from stored
configs by a migration.)

The robot **belongs to the floor**: `global.floors[floor].cleaner` is
the only picker (the per-room `cleaner` role left the editor already
as a concept — its spec goes `ui=False`). Resolution order: the
floor's declared robot → a vacuum found in the room → the house's only
robot, if exactly one exists (a one-robot home needs no floors) → a
legacy per-room `cleaner` role entry, which `_apply_auto` still
resolves so pre-floor configs keep working until the next editor save
writes the cleaned config. Bookings stay per room: a room nobody
booked is still never auto-cleaned (D-2026-70 unchanged). Two new
timestamp sensors per area make the machinery visible:
`…_last_clean` (dispatch-time mark, same value as the day mark) and
`…_next_attempt` (only while a retry is pending). In the editor the
floor card groups its rows under **Basics**, **Failed attempts** and
**Rooms** headings — each with its short explanation, like the room
cards — and the announcement is edited on the room's Cleaning section.

**Consequences.** A shut door costs a delayed re-clean, not the whole
day; the household gets an ask before the robot leaves, which is also
what makes "door shut" recoverable at all. Single-lane discipline
holds: a pending prep or retry holds the lane exactly like a running
robot. Attempt bookkeeping rides the learned store, so it needs no new
persistence mechanism. The preparation text is the household's own —
set per room, sent verbatim — and a room that wants no ceremony sets no
message.

## D-2026-95 · A booked room behind a shut door waits — and says only what the room was told to say

**Context.** The passage graph (D-2026-48) already kept the robot away
from a room it cannot reach — an edge sensor reporting `off`/`closed`
(a shut door) or passages surrounded by people — and the room simply
waited until a way freed itself. But it waited *silently*: nobody in
the household learned that the door at the cellar was the reason the
room stayed dirty. The user asked: do not drive into an unreachable
room (already true); say so when it matters; go as soon as the way
frees itself while the booking is still on; and of course still never
disturb an occupied room. Asked about the *wording*, the user drew
the line for the whole domain: what the robot may say is what the
room was told to say — and if the robot could not clean, nothing at
all is worth saying, because by then nobody can change it any more
("the child is already in the well"). Only *that it wants to clean*
is news.

**Decision.** A booked room that fails the reachability test is never
dispatched; it waits without burning an attempt, and if the way frees
itself while the booking is on, the next tick sends it. If the room's
`blocked_message` is set, that text — `{room}` naming the room — is
sent once per *waiting episode*, at `warning`; no text, no ask. The
episode starts with the first blocked tick and ends with the
dispatch, an explicit `an:` intent or the booking; waiting ticks
never re-notify, and a way that shuts *during* a preparation lead
sends the ask once too. An occupied room never asks — a notification
about one's own presence is noise — and neither does consideration.

And the domain-wide doctrine this settles: **the cleaning controller
only ever sends the room's own texts** — `prep_message` and
`blocked_message`. Failed attempts, exhausted retries and given-up
bookings announce nothing (the same-day first cut of D-2026-94 did,
at `warning`; all of it is retired): after a failed dispatch there is
nothing left for the household to act on, and a booking that passed
while the robot waited outside is water under the bridge. All of it
remains visible without a message — in the room's diagnostics note,
on the `…_next_attempt` and `…_last_clean` sensors, and in the action
log. The episode mark is runtime state, like the prep windows; a
restart may ask once again.

**Consequences.** "Door shut" stays a recoverable event with a known
cost: one delayed clean after the door opens (D-2026-94's retry
machinery never even engages, because nothing was dispatched). Where
the ask does fire it rides the notifications domain — mode grants
and channel routing unchanged — so in Away it lands as a push, at
home also on speakers. Homes without graph edges keep the old
behaviour fail-open: nothing is known to block, nothing is asked. A
truly silent household learns about a missed cleaning at most by
glancing at the sensors; the integration will not nag about it.

## D-2026-96 · The dashboard sends and stops the robot; order is the order of the presses

**Context.** The scheduler only ever spoke "rule": sending a room by
hand meant an `an: true` rule, stopping meant another one, and the
custom:map card's button — which calls `vacuum.start` directly —
bypassed the whole domain: the run counted as foreign (D-2026-49),
earned no day mark and joined no queue. The user asked for plain
dashboard buttons: send this room (queued, in the order pressed),
cancel the current cleaning with the next queued room taking over,
and a way to *see* which room could not be cleaned — since D-2026-95
decided failures never announce themselves.

**Decision.** Two services on the config entry's domain:
`clean` (required `area_id`, an HA area selector) arms the same
explicit dispatch the `an: true` intent arms (D-2026-70 — the shared
machinery lifts calendar gate and day mark, resets the attempt cycle)
and then recomputes at once; `stop_cleaning` (optional `area_id` —
without it every running room stops) sends the robot to its dock and
ends the run; queued rooms stay queued and the next one takes the
lane as soon as the robot is physically back. Both reject unknown
areas and rooms whose cleaning domain is off with a
`ServiceValidationError`, so a misconfigured button fails loudly.

The explicit queue is **insertion-ordered** — rooms leave in the
order they were sent (pressing an already-queued room keeps its
place) — and hand-sent rooms take the lane *before* the calendar's
bookings, which keep oldest-finished-first behind them. A room that
is occupied or unreachable right now does not hold the queue
hostage: it is overtaken and goes when it is ready — the order
promises "as pressed", never "blocked until".

The verdict of an unresolved booking becomes state: attempts
exhausted, or the booking window passing while the robot waited
outside a shut door, mark the room via the learned store
(`clean_failed`); a `PROBLEM` binary sensor `…_clean_failed` shows
it, off again with the room's next dispatch. Silent per D-2026-95 —
the sensor is what "the child is in the well" leaves behind: a
glance, not a notification.

**Consequences.** A dashboard button is one service call; custom:map
cards that can call services should point at `clean` instead of
`vacuum.start`, or their runs stay foreign and unqueued. The manual
queue is runtime state like the prep windows — a restart drops the
press order, never the bookings. Rooms the graph knows nothing
about, the fail-open cases, behave unchanged.

*Same-day reshaping (D-2026-97): the unreleased pair became the
quartet `schedule_clean` / `unschedule_clean` / `pause_clean` /
`resume_clean` — multi-room scheduling, per-room removal from the
queue and pause/resume; everything decided here about priority,
order and validation holds unchanged.*

## D-2026-97 · Schedule, unschedule, pause, resume — the dashboard speaks the scheduler's language

**Context.** The D-2026-96 pair showed the same day what the
dashboard still could not do: the custom map card (the Roborock
custom map is driven by `xiaomi-vacuum-map-card`, whose map modes
may call any service) wants to schedule a *selection* of rooms in
one flow rather than one per tap; a single room should be droppable
from the plan without stopping the rest; and *pause* — the one
button every vacuum owner presses — was missing entirely: a robot
paused mid-run simply *ended* the booking and counted the room done
for the day. Naming several rooms in one call gave up the promise
of a strict order — "the order is the robot's then" — but whatever
is scheduled must stay glanceable, including whether the room in
progress is cleaning or merely paused, which the binary
`…_cleaning` sensor of D-2026-71 could not express.

**Decision.** The service surface is four services, replacing the
unreleased pair; D-2026-96's doctrine — the explicit dispatch
lifts calendar gate and day mark, hand rooms outrank bookings,
insertion order is queue order, unknown or cleaning-disabled areas
fail with `ServiceValidationError` — carries over in full:

- `schedule_clean(area_id: [area …])` schedules one *or several*
  rooms in one call; they queue in the order given. Whether one
  whole-house pass then sweeps several of them or every room drives
  out alone is the robot's own decision — the queue only never
  forgets who was named first.
- `unschedule_clean(area_id: [area …])` takes named rooms off the
  plan: out of the hand queue, out of the preparation, and a running
  one is stopped with its robot sent home. Without the field only
  the runs in flight stop and the queue keeps its rooms — the
  dashboard's abort button, next room takes over; who should not be
  planned any more has to be named.
- `pause_clean` / `resume_clean(area_id: [area …])` command
  `vacuum.pause` / `vacuum.start` on the robots of the running —
  respectively paused — bookings; without the field, all of them.
  Queued-only rooms are not paused; there is nothing to pause yet.

And in the scheduler a **paused robot holds its run instead of
ending it**: `paused` left the "at rest" states, the lane stays
taken, no attempt burns, and the run's clocks stand still — on
resume `max_runtime` and the never-left-the-dock deadline continue
exactly where they stood, because pause time is not run time. This
does not care *who* paused: a hand on the robot or the vendor app
holds the booking just as `pause_clean` does. A pause that is never
resumed ends the way a robot dying ends — unavailable or error ends
the run, and the attempt machinery decides about a retry.

Visible instead of announced (D-2026-95 holds): the per-room
`…_cleaning` entity becomes a three-state **sensor** — `cleaning` /
`paused` / `idle` — the successor of the binary sensor, which
simply cannot say three things, and a house-level
`…_cleaning_queue` sensor shows the *manual* plan in order: the
running room first, then preparations, then the hand queue in the
order it was filled; its `queue` attribute carries one
`{area_id, room, state}` entry per room. The calendar's open
bookings are not on it — only what was *told* to go.

**Consequences.** Map cards point at the four services instead of
`vacuum.start` and their buttons join the queue instead of
starting foreign runs (D-2026-49). The old binary entity is pruned
on update (new unique id); dashboards move to
`sensor.dynamic_environment_<room>_cleaning`. A forever-paused run
holds the lane forever — on purpose: pausing is the human's
explicit act, and only resuming, `unschedule_clean` or the robot
going away ends it. The plan, like the press queue, is runtime
state — a restart drops it, never the bookings.

## D-2026-98 · A run only ends clean on proof of real cleaning

**Context.** Field case, December 2026: the booked hall got its
dispatch, the robot drove off — and stood in front of a shut door
somewhere on the map. Roborock shows "target unreachable" in its
app and nothing else: no `error`, no `unavailable` — the vacuum
drives home and reports `idle` like any finished clean. The
scheduler's end-of-run logic (D-2026-94) trusted the state machine
alone — `started_cleaning and status in IDLE_STATES` reads
"finished" — so the short drive-by counted as a clean pass: the
day mark was earned, no attempt burned, no retry owed, no
`…_clean_failed` mark, no `…_next_attempt` value. The room stayed
dirty and the sensors said otherwise.

**Decision.** A robot's word is not enough; it has to show its
work. The run now bookkeeps every check that found it `cleaning`
(count and first/last sighting), and an end in `idle`/`docked` may
only count as finished when the robot was seen cleaning on at least
two checks spanning at least `MIN_CLEAN` (2 minutes) of real
cleaning — the span only a real pass accumulates, never the drive
out, the giving up and the way home. Anything shorter is an
attempt that failed, exactly like one that never left the dock:
`_attempt_failed` decides between retry (with `…_next_attempt`
showing when) and giving up (with the room's `…_clean_failed` mark,
D-2026-96), and the verdict names the span — "robot came back after
63 s — target unreachable?" — where the household can read it.

The day mark keeps its D-2026-85 meaning (earned at dispatch,
covering the waiting time either way); only the *meaning of the
end* changed. A hand that stops the robot is not affected —
`unschedule_clean` still ends its run by design, not by evidence.
And a robot that pauses (D-2026-97) waits rather than cleans:
the counter only ticks while the state is `cleaning`, so resuming
continues the proof where it stood.

## D-2026-99 · The editor save presses apply

**Context.** Every path into the configuration except one re-evaluates
the house the moment it changes: the dashboard's number entities write
through the store, and the store listener rebuilds and ticks
immediately. The editor panel is the exception — saving reloads the
entry, and the fresh coordinator meets a house that already follows
the old numbers: the blackout latches were restored from the store and
"unchanged" means "idle", the anti-thrash memories start clean and
hold covers without demand where they stand. The household edits the
night position at ten to eight and sees nothing happen — the change
lands, invisibly, with the next event that moves the cover anyway.
That is respect doing its job at the wrong moment: respect protects
against chasing the world, not against being asked to show a decision.

**Decision.** An editor save is a press of "apply". The save marks the
entry (module state, it survives the reload it triggers itself), and
the reloaded setup — as soon as it completes — runs a **re-assert
pass**: every controller forgets which commands it last sent, the sun
path asserts its computed targets across the dead band, and the
blackout re-positions even a latched decision to the freshly saved
position. One pass, then the respect layers hold again as always. A
plain config change without the mark (store write, service, restart)
never re-asserts — respect keeps its full meaning there, and manual
holds and venting are untouched by the pass: it re-asserts the
automation's own decisions, it does not seize anyone's devices. (The
first implementation waited five seconds "for the world to settle";
on inspection the reload settles by itself — setup has awaited its
first tick and the platform forwarding, and the tick's own debounce is
the only beat the pass needs — so the pass now runs with the loop turn
after setup completes.)

## D-2026-100 · Percent fields speak the dashboard's counting

**Context.** The configuration counts blind positions in closing
degrees (D-2026-66) — deliberately, because the household's own
devices proved that covers can count from either end and the closing
degree is the stable anchor between them. But Home Assistant documents
the opposite for cover *cards* (0 % = closed, 100 % = open), and the
household reads its blind positions off those cards. Every shading
percent therefore met the user twice in two languages: the editor's
"Never more open than 60" and the card's "zu 40 % geöffnet" were the
same decision stated in opposite counting — and one of the two felt
like a bug.

**Decision.** Everything the household *shows* speaks the direction the
cover card will show; everything the system *stores* stays closing
degrees (D-2026-66 untouched, no migration). One shared verdict —
explicit setting first, then the end stop the cover itself reports,
then the documented convention — answers "does this device count from
the open end?"; the shading converts commands with it, and the number
entities and the editor mirror the stored percent with it: a field and
the card of the same cover always display the same number. Mirroring
applies where it is needed and not otherwise — a room of open-end
devices already shows the stored number, so nothing flips there;
unknown devices follow the documented convention. Percent bounds get a
`dash` mark in the editor meta and a one-line hint naming the counting
("Shows the same number as the dashboard card"); help texts that said
"drives down" became direction-neutral. The room verdict falls to
mirroring whenever *any* of its covers counts the HA way — mixed rooms
are rare, the common case is what must feel effortless.

## D-2026-101 · Temperatures speak the instance's unit system

**Context.** The heating configuration showed its reductions as "K"
— 2 K eco, 2.5 K night — which a German household reads as Kelvin
and correctly distrusts: nobody at home sets a thermostat in Kelvin.
The question came up whether the integration should ask for the unit
itself (its own setting, the home location, an environment source).

**Decision.** It does not ask — the question is asked once per home
already: the instance's unit system, the same one its thermostat
cards follow. A second knob inside the integration could only ever
contradict the dashboard. So the **stored canon stays Celsius** (no
migration, rules and logs keep their Celsius figures) and **every
presentation converts** with `hass.config.units.temperature_unit`:
the number entities, the editor's fields and their frame (default,
range, step, unit travel pre-converted, marked `temp: abs|delta`).
Absolute temperatures shift and scale (21 °C read 69.8 °F); deltas
are differences and only ever scale — a setback of 2 °C is 3.6 °F,
never 35.6 — and steps count as differences whatever the bound is.
On a Celsius instance nothing moves anywhere; the delta fields simply
trade "K" for the household-native "°C" (identical size, familiar
word). Changing the unit system reloads the entry, which is when the
entities read it — no live re-formatting of half the dashboard.

## D-2026-102 · A plug is not a lamp

**Context.** The editor's device grouping (D-2026-78) put every
switch and fan of a room under the lighting section — the comment
claimed those were the buckets the coordinator fills, but the
coordinator's auto-discovery never put a switch into a lighting role.
So smart plugs, fan outlets and the switches of blinds all presented
themselves as lights: too much of a good thing. A household cannot
trust a section called *lighting* to mean lamps anymore.

**Decision.** The lighting section shows lamps — domain `light` — and
nothing else. Everything else that can be switched (switches, fans)
rests in *Sensors & facts* first, and can be **promoted** there: a
switch given a lighting role (or a zone) appears under the lighting,
joins the lighting role and is driven. Promotion is the whole
escape hatch — a real lamp hanging in a plug says so once and behaves
like any other lamp. Driving follows suit: HA rejects ``light.turn_on``
at a switch entity, so a lighting power command fans out where needed
— light-domain targets keep the light service with all attributes,
the rest receive ``homeassistant.turn_on/off`` with nothing but their
entity, because a switch cannot dim. Auto-discovery itself never
promotes: what the domain does not prove, the household has to say.

## D-2026-103 · Hands reach devices through promotions and buttons

**Context.** Two holes had opened in the manual hold (D-2026-32). A
plug lamp promoted into the lighting (D-2026-102) is a switch entity —
the hold logic read only the entity's domain, so touching that lamp by
hand was ignored. And a smart radio button whose automation switches
the lamp left an automation context on the change, which the hold
logic had always dismissed as "not a human" — the house then overrode
the lamp minutes later, straight over the occupant's pressed button.

**Decision.** A promoted device is its controller's kind: the hold
logic asks the role view, not the domain prefix — a switch in a
lighting role (or a zone) is lighting's lamp and held as one. The
button case cannot be solved in the event context — a pressed button
and a night scene look identical there — but the press itself speaks:
interactions ride the bus (the standardized ``event`` domain and the
legacy remote families: ``zha:action``, ``deconz_event``, …). So a
lighting flip that arrives through an automation is a hand **only
within a few seconds of a seen interaction**, and only when it is a
real on/off flip. Attribute trims (adaptive light) never hold; blinds
and heaters keep the strict rule whole, because their automations —
weather protection, utility control — legitimately move them and must
not be locked out. Honest edges: radios bound directly at the mesh
already flip the lamp with their own context and always were hands;
buttons whose integration reports no bus event stay invisible.

## D-2026-104 · Conversion is one word, details live where the device lives

**Context.** The plug promotion (D-2026-102) overshoot: the sheet of
a plain plug offered four lighting roles, a light kind and a zone —
details of a lamp the plug is not (yet). Everywhere else the editor
is consistent: at *Sensors & facts* a sensor picks what it **is**
(one role), and the controller section tunes what that means.

**Decision.** The device sheet asks one thing per layer. A
non-lamp device (plug, fan) offers one conversion: *lamp* — stored as
`main_light`, the honest default, because a lamp on a plug is a room
lamp until told otherwise. Only a lamp — a real light or a promoted
one — shows the kind picker and the zone; a promoted device's kind is
stored **as its role** (the picker maps kind ↔ role), so one number
decides both where it lives and which role it plays. Demoting clears
the zone with the role: what rode on the lamp decision returns with
it. And the promoted device now rests in the lighting **alone** — no
second listing under facts. The unifying rule, said once: *Sensors &
facts converts types, the controller owns the details* — which holds
for sensors (role there, tuning here) exactly as for plugs.

## D-2026-105 · Every sheet asks the type question — and lets devices retire

**Context.** The plug picker broke the editor's one rule: every other
sheet defaulted to *auto*, only it invented its own "just power"
entry. The user asked for the consistent form — convert anything into
anything *where that makes sense*, auto-discovered entities included —
and named the case the old design could not answer: Home Assistant
mislabels devices, and a "lamp" that is really only a socket had no
way out. Auto-discovery claims entities by *type*, so emptying the
role would only return an entity to the very type that misled.

**Decision.** One type question, same shape on every device sheet:
*auto (by device type)* first — the default everywhere, also on
auto-discovered entities, where it simply shows what already happens —
then the conversions, then *no role — fact only*. Conversions are
bounded by what the runtime can actually do with an entity: lamps,
plugs and fans may become lamps; sensors choose among the live sensor
roles (the dead legacy roles are no longer offered); nothing else may
be converted, because a sensor has nothing to switch, a blind has no
on/off, a plug announces nothing and only a climate entity takes a
temperature. Meaningless choices are no choices. *No role* (stored as
role `none`) retires an entity everywhere at once — out of role views
and auto-discovery, out of configured openings, zone lamps and the
floor's vacuum candidates, and out of the manual hold — while it stays
listed as a fact and rules may still read it. The decision outranks
even explicit role lists, and it survives in the config: re-choosing
revives everything. In the lists a retired device leaves the
controller rows for the facts, a promoted one lives in its section
alone.

## D-2026-106 · Night is not a sunrise — the boot direction asks the sun's arc

**Context.** An update at nightfall (whose reload D-2026-99 arms with a
re-assert) drove a household's freshly closed blinds back up — for
two minutes, until the next tick brought them down. The night rhythm
(D-2026-89/91) decides between its close and open lines by the sun's
direction, and the close and open lines touch at -6°: direction is
the *only* arbiter there. The boot question "which way is the sun
travelling?" had been answered by comparing the next rising and
setting instants — but after sunset the next sunrise *always* comes
before the next sunset, so that answer said "climbing" through the
entire night. Any boot or reload after dusk therefore opened
blackowned covers at once; only the first real elevation trend
corrected it.

**Decision.** Ask the arc, not the horizon: the sun climbs from solar
midnight to solar noon and rests from noon to midnight, turning at
neither horizon crossing. Which half of that arc now lies in follows
from the imminent event (a setting due first means the sun is up),
and the turn lies at the midpoint of the two events bracketing the
current half — the older of the pair a day back. A morning boot still
opens at once (D-2026-91's intent stands), an evening boot still
holds, and a night boot now holds too. The re-assert itself stays as
designed — a config or update *should* re-show the household's
decisions; it was the lying direction that seized the devices, and
the live logbook (close at dusk, reopen at reload, re-close two
minutes later) is the witness.

## D-2026-107 · A device reporting the target needs no second push

**Context.** A household woke to blinds travelling at four in the
morning: the evening's manual holds (a hand on a glitching blind)
expired twelve hours later, and releasing a hold re-asserts the
house's demand — D-2026-82 says a device given back returns to the
rhythm, and the purge forces the command even when nothing else
changed. The rhythm wanted *down*; every blind stood down, reported
*closed* — and was commanded down again, audibly, through the night.
Every reload or boot in darkness does the same thing to the whole
house at once: the dedup cache is empty and the re-assert travels
every cover regardless of what the devices report.

**Decision.** Re-asserts respect the physical world — that includes
the world *already standing where the demand wants it*. Before a
cover position command leaves the shading controller, the device's
own report is asked: an end stop matching the demand (state *closed*
or *open* against the target end) settles it; for mid positions the
reported number counts only while the counting verdict came from the
reports themselves — a declared position mode that contradicts them
keeps every command going out. Where nothing observed the position
(unknown state, no feedback), the command still goes — an unobserved
world may differ. Only the cover domain is guarded: a re-issued
light switch is silent, a re-travelled blind is not. The release
doctrine stands untouched; it now consults the world instead of
ignoring it. (Releasing a hold may still re-issue the *first* move
after a human left a device somewhere else — that is the point.)

**Correction (2026-12-11).** A household woke to their office blinds
still down at ten: the window's travel limit closed the blind to 80 %
each evening — HA calls that *open* — and the morning's fully-open
demand read the state word as the open end stop and never went out.
*Closed* is a trustworthy end stop (HA reports it only at zero);
*open* only means *not fully closed*. The state word therefore settles
an open demand only where the cover reports no number at all; where a
position is reported, the number alone decides — and a cover standing
at 20 % still receives its morning push.

## D-2026-108 · The row names the thing Home Assistant named

**Context.** A household noticed their cover configuration switches
listed among the sensors as *Steckdose* — they are plainly switches.
The audit found the row badge had turned every `switch.*` into a plug
(the word D-2026-104 chose for promoted plug-lamps had leaked into the
generic switch badge), and the fallback for sensors looked device
classes up in the *role* catalogue, whose keys are role ids — so
nearly every lookup missed and printed the raw English class key
(`temperature`, `motion`, `window`) or a blanket *Sensor*; retired
entities even leaked the internal `none`.

**Decision.** The panel names a device the way Home Assistant names
it. A switch is a plug only where Home Assistant itself reports the
*outlet* device class — everything else is a switch. One shared table
gives every common device class of both sensor domains its own
household word — contact, motion sensor, temperature, humidity,
brightness, air quality, power, energy, battery, air pressure, wind,
and the alarm kinds — each with its English word as the fallback, so
no internal key can surface even before the catalogue loads. An
unknown class says *detector* (binary sensor) or *sensor*; a retired
entity says *no role — fact only*. The icon table gained the same
classes. Classification and strings only: stored data, role ids and
behaviour are untouched — the row finally tells the truth it always
meant to.

## D-2026-109 · Every type question, all of its honest answers

**Context.** The type field had grown one conversion per family but
had never been audited as a whole: could every entity become
everything it truthfully is, and was every offered answer actually
meaningful? The question that exposed the gap — "why can a switch
become a lamp but not a plug?" — names a real household need: many
sockets never report Home Assistant's `outlet` device class, so the
house calls them switches and the household cannot say otherwise.

**Decision.** A conversion is honest exactly when the target's
consumer can consume the source — the role registry's declared
domains are the contract. The full matrix, · meaning "impossible by
that contract" and therefore correctly absent:

| from ↓ · to → | lamp | window/door | heating | speaker | robot | live roles | plug | no role |
|---|---|---|---|---|---|---|---|---|
| light | pin | · | · | · | · | · | · | ✓ |
| switch | ✓ | · | · | · | · | ✓ manual (D-2026-110) | **✓ new** | ✓ |
| fan | ✓ | · | · | · | · | · | · | ✓ |
| cover | · | ✓ (kind) | · | · | · | · | · | ✓ |
| climate | · | · | ✓ auto | · | · | · | · | ✓ |
| media_player | · | · | · | ✓ auto | · | · | · | ✓ |
| vacuum | · | · | · | · | ✓ floor | · | · | ✓ |
| binary_sensor | · | · | · | · | · | ✓ by class | · | ✓ |
| sensor | · | · | · | · | · | ✓ by class | · | ✓ |

Lamp reaches light, switch and fan because a promoted lamp is driven
through the domain-neutral switch services; heating stops at climate
because its service is `climate.set_temperature`; live roles follow
each role's declared domains (only the dead legacy `contact` ever
accepted switches — retired by D-2026-46); a media player could be
powered but never *means* light, and offering it would promise a lamp
that cannot dim. **Plug** joins as the first *truth label*: like
*no role* it belongs to no controller — it only states what stands
there, offered for switches alone, where the class HA could not read
is the household's known fact. An outlet is steered by nothing, rides
no zone light, and its flips are never a hand against the
integration (D-2026-53): `controlled_by` answers no to label-only
roles. Domains that neither inform nor are driven (button, scene,
update, …) stay unlisted entirely — an inert fact informs nothing.

## D-2026-110 · A switch may admit it only senses

**Context.** Home Assistant mislabels in both directions. D-2026-105
retired lamps that were really sockets; the mirror case is sensors
that arrive as `switch`: relay modules reporting a reed contact,
Zigbee relays in sensor mode, wall buttons — all on/off states, all
speaking the same language the window contacts and presence sensors
already speak. The type field offered switches only lamp, plug and
retirement, so the household could not say "this switch only reports
a door".

**Decision.** A switch's type field also offers the *reading* roles —
presence, window contact, door contact: everything a role's consumers
learn from an on/off state and nothing more (brightness stays out —
it demands numbers). The backend needed no new contract: an explicit
role was always domain-free bucketing, and hand doctrine already
ignores switches unless promoted. Two consequences fell out and are
now doctrine. **Zone rides a lamp only**: any role change that does
not end in `_light` gives the zone back. **Section membership
follows drivability**: a role joins a controller's device list only
where that controller can drive the entity's domain — before this,
giving a motion sensor the presence role had it parading as a lamp;
reading roles inform from the facts shelf, the drivable plug lamp
joins the lighting as ever. Follow-up agreed: the *heater plug*
(on/off heating with hysteresis and a safety ceiling) as its own
feature — the one remaining on/off target worth building.

## D-2026-111 · The condition stack, rooms of their own word

**Context.** Three asks from the household, one doctrine behind them:
a room is a citizen, not an echo of the house. Mode scripts existed
house-wide only — yet a room that overrides the house mode scenes its
own way (the children's night light belongs to *their* Sleep, not the
house's). The sleep gate (D-2026-42) existed house-wide only — yet
"Nachtruhebedingungen pro Raum": whoever lies in bed with music
running is not sleeping yet, and the bedroom's night must not begin
before its own conditions clear. And the flat gate row ("when <entity>
reports <states> for <n> min") was a fraction of what an automation
can ask — the household wanted the full stack: And, Or, Not, values
picked rather than typed, building blocks to insert.

**Decision.** One condition language everywhere, spoken by a new
`conditions.py`. A node is one dictionary: the groups `and`/`or`/`not`
nest without limit; a state leaf `{"entity", "is", "for_min"}`
(`is` a word or list, comma words accepted); a value leaf
`{"entity", "attribute"?, "op", "value"}` over `== != < <= > >=` —
numbers compare as numbers, words as words, and a word never wins an
order; a time leaf `{"time": {from, to, days}}` with midnight-wrapping
window and weekdays (Monday is 0, unticked means every day). The
legacy gate row `{"entity", "state", "for_min"}` loads as sugar for
the state leaf and stores in the new shape from the first save on.
A gate *list* is an OR. The evaluator never short-circuits — every
branch is asked, or the for-min clocks (D-2026-44) of the unanswered
branches would freeze — and whoever drives an evaluation owns the
clock dict and prunes it to the paths that matched. With no clock
dict the check is one-shot: a for-min leaf then reads the entity's
own report of how long the state has stood (the moment a mode script
is asked whether it may fire).

**Room mode scripts.** `AreaConfig.mode_scripts` fires when *this
room* enters a mode — whether the house carried it there or the room
walked in through its own override. The house's baseline doctrine
holds: the first pass only records, entering fires, staying does not;
house and room scripts share the row builder and the `when` condition
a script may carry.

**The room's night rest.** `AreaView.night_rest` is the room's own:
its effective mode is Sleep *and* no node of the room's `sleep_gate`
holds. The shading triggers that read the night rest (`night_rest`
down/up, the blackout) read this word instead of the house mode —
a room that follows the house behaves exactly as before, a room of
its own will now truly sleeps its own night, and its gate defers
bedroom blinds the way the house gate defers the house. Lying in bed
is not sleeping: the bedroom gate asks.

**Editor.** The gate rows became the automation editor's popup
culture, inline. Wherever a stack lives, its conditions rest as cards
in the floors' own visual language — the head says in one line what
the node asks and unfolds to its fields; the pencil opens the full
edit popup, the plus opens the palette popup. Inside the
edit popup a group stacks its children as cards in the floors' and
rooms' own visual language — caret, icon, summary, collapsible,
delete in the head — and a child's card builds its body only when it
is opened for the first time. Editing is live like the device sheet;
the head's discard button rewinds the whole node. Entity leaves use
the entity picker; states and attribute values are free text *with*
suggestions — the domain's common states, the entity's real
attributes, its current values — pick where the world offers
choices, type where it does not. Time leaves get the wake bands'
weekday chips. Half-typed conditions never leave the browser: the
save prunes every node that could not validate, groups down to what
survived inside them. The same popups rule the house gate, each
script's `when`, the rooms' *Mode scripts* and their *Night & quiet*
gate. The palette itself is the automation editor's target dialog,
rebuilt in our language's shape: a search field above a list that
drills — *Home* lays the floors and their rooms out, a room (or
floor, device or label) unfolds into its devices and its entities
under state headings (occupancy, windows & doors, covers, lights,
temperature…), each heading carrying the leaf shape its picks take;
*Other* holds the persons, the five leaf shapes the language can
speak — state, state for a while, value, attribute value, time
window — and the blocks; *Unassigned* holds entities and devices
without a room; *Labels* holds the label registry. The dialog's title
follows the drill and a crumb carries the way back; desktop shows the
hint pane beside the list, just like HA's. Lists cap at a scrollable
height — the dialog stands as tall as it needs, never taller, so
nothing slides from under the thumb — and the search spans floors,
rooms, labels, entities, states, types and blocks at once, banded by
category. The targets know their areas because the panel fetches the
registries itself when the frontend does not hand them over (a custom
panel never receives them). A leaf card never opens: everything on
the entity level is edited in the popup — head or pencil lead there —
and only blocks stack children. The sheet's close gesture asks every
scroll the finger touched before it drags — scrolling a long list
never swallows the dialog; the category bands themselves fold, so a
long room is a tap, not a scroll. The house's corners speak for
themselves: every category in a scope offers a *group state* leaf —
the whole area, floor, device or label asked at once, *all of them*
or *any* — and because the engine resolves the scope through the
registries at every check, blinds added to the room later still
answer; an unreadable entity never counts as reporting, an empty
corner says no, and without a resolver the leaf cannot answer and
says no either. Inside a leaf the entity is the question
itself: no clear button in its field, the card's trash is the only
way to let go — and inside a popup the field rows wear no frame, the
sheet is their container.

**Room settings, carded.** The night rest gate is a room-level rule,
not a shading detail — it rules every controller of the room. So the
room's own settings gather under one *Room-specific configuration*
reading — a plain heading with its own short reading, like the
controllers' chapter, never collapsible — and split into cards in the
global configuration's language: *Basics* (its type and hysteresis),
*Mode scripts* (its own scripts — the house's word, they are the same
kind) and *Night & quiet* (its gate), each card head carrying its
summary and folding. The night rhythm stays with the blinds, whose
schedule it is.

**Where a mode was entered is the script's to know, and the editor
starts quiet.** A room's script used to need its own copy of the
house's just to know whose night it was lighting — so the coordinator
now quotes the origin to every script it runs: `mode`, `area_id` and
`area_name`, empty and `house` for the house itself. One script
serves every room and branches on where it was called; scenes, which
reject unknown service data, are still called bare. Around that the
editor took its seventh round of wishes: every section starts folded
(the memory keeps the *open* ones now, under a fresh key — the old
fold-list would read as a never-opened page), *Sensors & facts* moved
into *Room-specific configuration* under *Night & quiet* because what
a room senses is the room's own reading, the two *Mode scripts* heads
and the two *Night & quiet* heads each settled on one shared icon
(`mdi:script-text-outline`, `mdi:weather-night`), a script row is
deleted with the trash the rest of the editor uses rather than an
unlabelled *X* — on the line of its fields — and the zone heads keep
their rhythm when they wrap.

## D-2026-112 · Manual is one question, asked once per room

**Context.** Morning report: the bedroom's select was put on *Manual*
just before the wake band ended and the blinds rose anyway. Reading
`docs/modes/manual.md` against the code, the promise — *"all
controllers skip the area entirely"* — was kept in only one place:
lighting tested its own resolved mode, shading only the **house** mode
(so a room's own *Manual* was invisible to the blackout and the sun
path), heating never gated its ladder at all (only the preheat
detour), and the robot's scheduler never looked at the area's mode.
A house on *Manual* also kept running in any room that held an
explicit mode of its own, since none of those paths read `house_mode`.

**Decision.** One honest question on the area view —
`AreaView.manual`, true when the room's effective mode is *Manual* or
the house's is — and every acted-upon controller asks it at the head
of its area pass: lighting (replacing the bare mode test, which also
closes the explicit-mode hole), shading before its rule-intent branch
and the blackout/sun paths, heating before any preset leaves, and the
cleaner's scheduler when picking its next room. Three edges keep their
documented precedence: the ventilation guard still runs **before** the
Manual gate (safety outranks convenience, D-2026-37), monitors and
observation keep running so the room is current the moment *Manual*
ends, and notifications answer to their own channel grants, not to
this gate. An explicit robot dispatch is the human's own command and
still enters a *Manual* room — "keep your hands off" is the house
speaking, not the owner.

**Verification.** `test_area_manual_view_outranks_own_pick` pins the
property's four combinations; the new integration test closes the
blinds at dusk, takes the room to *Manual* just before the dawn line
(house still Auto), proves the morning cannot lift them, and hands the
room back to find the rhythm resumes at once; the existing
blackout-guard and heating-manual tests keep their house-level teeth.

## D-2026-113 · A hand-back reaches the rooms that follow

**Context.** Follow-up to D-2026-82 from the D-2026-112 round: the
expectation was stated plainly — leaving *Manual* hands the scope back,
so the manual holds it was holding are released; on a room select for
that room, on the house select "for the whole house". The code did
release — but the house select released *every* room, even one that
holds a mode of its own and above all one on its own *Manual*. That
contradicts Manual's own promise (releasing devices behind a room's
back "would be exactly the wrong kind of helpful") and the user's
wording: the hand-back reaches the rooms **that follow the house**.

**Decision.** The release follows the scope a select actually rules.
A room pick other than *Manual* releases that room's holds (unchanged,
and it also releases them when the pick is *Follow house* — following
is handing back). A house pick other than *Manual* releases the holds
of every room whose own select is *Follow house* (or, for transit,
*Auto (derive)* — derivation holds no will of its own); a room that
spoke its own word — an explicit mode or its own *Manual* — keeps its
holds, they are that room's scope to give back, and its own select is
the only one that does it. The `release_override` service is untouched:
it is the human explicitly asking for devices back, there the whole
house stays one scope.

**Verification.** `test_room_mode_pick_hands_the_room_back` pins the
room level — entering *Manual* keeps the hold, leaving it lands the
pick as the room's mode, releases the hand and re-asserts the blind;
`test_house_mode_pick_hands_back_only_following_rooms` pins the house
level — a following room gives its blind back while the room on its
own *Manual* keeps its thermostat until its own select says otherwise,
and a room on an explicit *Sleep* is the same own-will case; the
original `test_mode_switch_hands_holds_back` keeps its house-wide
teeth for the ordinary following room.

## D-2026-114 · A room that cannot be served must not stall the others

**Context.** User report: two rooms booked, the robot's way into the
first one shut — and instead of driving to the second booked room it
just stood there. Reading back, the scheduler had two places where a
room that could not be served right now took the single lane hostage.
A preparation whose room turned unready during its lead (`held = True`)
returned from the whole house tick — the lane was "taken" by a room the
robot could not even enter. And a whole-house pass that failed without
ever cleaning (the D-2026-98 drive-by) kept the day marks it had
stamped on *every* room at dispatch (D-2026-85): the rooms it never
drove into stood marked "cleaned today", their bookings silently
swallowed. The tried room recovers through the retry ladder, which
ignores the day mark (D-2026-94) — nobody else ever did.

**Decision.** The lane belongs to the robot, not to the room waiting
for it. A preparation that turns unready keeps its window, its ask and
its unburned attempt (D-2026-94/95 unchanged) but releases the lane:
if the robot is free and another room is booked and ready, it goes. And
a run remembers the collateral day marks its dispatch stamped
(`collateral` in the run record, prior values included): a pass that
*cleaned* keeps marking every room it serves — D-2026-59's lock stands,
parallel calendars still cannot multiply passes — but a pass that
*failed* hands those rooms their marks back, and with them their turn.
The tried room alone keeps its mark; it owes itself a retry anyway.
Both writes go through one `_mark_day` helper that updates the
in-memory mark and the learned mirror together: the learned flush is
batched, and a same-tick decision (the next candidate is picked in the
very tick the failed run ends) must not rehydrate a mark that was just
given back.

**Verification.** `test_failed_whole_house_pass_gives_the_other_rooms_their_turn`
pins the mark roll-back — two booked rooms, the pass returns without
cleaning, the second room drives out at once instead of at the first
room's retry time;
`test_blocked_preparation_frees_the_lane_for_the_next_room` pins the
lane — the way shuts during the lead, the household is asked exactly
once (D-2026-95), the preparation stands and the second booked room is
served meanwhile. `test_cleaning_lock_lives_on_the_robot` keeps the
lock for passes that really cleaned — it now plays a genuine D-2026-98
cleaning span so its "done for the day" verdict rests on a cleaned run,
not on a drive-by.

## D-2026-115 · A hand gives back when the house catches up

**Context.** D-2026-62's flat window — twelve hours by the clock, for
every device in the house — was the last resort doing the everyday
work: the user's unease ("das mit den 12 Stunden halten … stört mich")
named exactly that. A hold actually means *"not while things stand as
they do"*; the clock knows nothing about how things stand. Meanwhile
the real exits were all situation-shaped — an empty room, a mode pick —
and one situation-shaped exit was missing entirely: when the house's
own rhythm *came around to what the hand had done anyway* (the blind
closed by hand at 21:00 is exactly where the morning wants it), and
when a room's mode turned a page on its own (Night → Wake, Auto →
Away) — a transition the user never touched still opens a new
situation, and the hand belonged to the old one.

**Decision.** The clock becomes a backstop; the situations do the
handing back. Three layers, whichever comes first:

1. **Agreement, unseen.** A controller that holds a standing target
   answers one question per held entity — *do I currently want exactly
   what this device reports?* (`held_agreements`). Shading reads the
   ordinary wish: the room's night verdict (extracted as
   `_night_decision` so the blackout pass and the probe speak one
   sentence), each opening's own trigger, the sun demand beneath
   (computed over held covers too now — the wish does not stop
   existing because a hand answers it), the latch where a rhythm has no
   word, and no probe at all while venting (the house speaks through
   pins that deliberately ignore held devices). Lighting replays its
   decision chain through the new pure `_auto_plan` (the looks are now
   *built* before they are delivered) and compares on what a human
   perceives — state, brightness, the warmth/colour asked for, not the
   exact wire. Heating agrees on the ladder's preset or its degree
   (±0.2 °C). The coordinator runs the probes right after the regular
   ticks, on the same fresh views, and releases whatever agrees through
   the ordinary release path — since intent and world are equal, the
   re-assert moves nothing. A rule intent or a Manual room silences its
   domain's probe: an imperative is not something to look through.
2. **The mode page turn.** Where a following room's *resolved* mode
   changes on its own account (the same hook that fires the room's mode
   scripts), the room's holds go back — entering *Manual* excluded,
   because picking Manual means "keep it this way" (D-2026-113), and an
   own-will room's resolved mode never changes without its own pick, so
   this arm can only ever reach rooms that follow. The `set_override`
   window is *not* cleared by a page turn: it is the human's stated
   time fence, not part of the old situation.
3. **The window, shrunk to a backstop.** `manual_release_h` defaults to
   **8 h** now (was 12) and rarely decides anything: agreement, page
   turn, presence and `release_override` normally end a hold first; the
   clock only catches holds none of them ever reaches.

**Verification.** `test_a_hand_that_agrees_with_the_house_is_over`
plays the classic case at night: the blind closed to the exact night
position is back unseen — no push, and the rhythm that wanted it there
still pushes nothing after the hand-back — while its sibling parked
half way stays held. `test_a_lamp_switched_off_in_a_bright_room_gives_itself_back`
and `test_a_dialled_to_the_house_temperature_agrees` pin the lighting
and heating arms, each with the "no write at all" guarantee.
`test_a_mode_page_turn_hands_the_room_back` drives the household out
and back: the following room is handed over on the Auto → Away turn,
the room on its own *Eco* keeps its hold — and the earlier
`test_room_mode_pick_hands_the_room_back` keeps its teeth: a pick
*into* Manual still keeps holds, page-turn arm notwithstanding.

## D-2026-116 · A pass speaks for its bookings, and a stop is not a failure

**Context.** Two faces of one live incident. The user stopped the
shared robot by hand around ten in the morning — and the kitchen,
booked for 19:00, was never cleaned that day. Reading #1: a
whole-house pass had mirrored its day mark onto *every* room sharing
the robot (D-2026-59's anti-multiplication rule) at dispatch, the
unbooked kitchen included — the morning pass had silently spent the
evening's booking. Reading #2: the hand stop ended the run below
thoroughness, and D-2026-94's attempt machinery read it as a robot
failure — retry after retry against a robot the household had just
taken out of service.

**Decision.** Two scalings, one on each end of the run.

1. **The pass speaks for its bookings.** The day-mark mirror narrows
   from *every room sharing the robot* to *the rooms booked at that
   moment*: `_pass_targets` marks the tried room plus the sharing
   rooms whose cleaning calendar is on right now (used at dispatch and
   in the success mark). Parallel calendars still cannot multiply
   passes — a booking that opens *while the robot is out* rides along
   on the pass physically in progress, because the success mark
   re-reads the calendars — and a room booked for later keeps its
   turn.
2. **A stopped run is given up, not retried.** A run seen paused by
   the household (D-2026-97) that then ends below thoroughness was
   stopped, not broken: `_end_run(stopped=True)` bows to the decision
   — the booking gives up on the spot (`…_clean_failed` sensor, no
   automatic second dispatch), the retry cycle is *not* advanced, and
   the collateral marks the pass carried stay stamped: nobody sends
   the robot back out behind a stop. Tomorrow's booking starts fresh.

**Verification.** `test_a_room_booked_after_the_pass_keeps_its_turn`
plays the kitchen case: a thorough morning pass leaves the unbooked
second room unmarked, and its evening calendar still sends the robot.
`test_a_hand_stopped_run_is_given_up_not_retried` pauses and stops a
running pass: no retry, the sensor carries it, the carried room's
mark stands, half an hour of open calendars moves nothing — and the
next day's booking gets its robot. `test_cleaning_lock_lives_on_the_robot`
keeps the anti-multiplication teeth for a booking opened mid-pass, and
`test_failed_whole_house_pass_gives_the_other_rooms_their_turn`
(D-2026-114) keeps its for a genuinely failed one.

## D-2026-117 · A snoozing alarm is still being respected

**Context.** "Der Wecker klingelt exakt um 8 — und in derselben Sekunde
gehen die Rollläden hoch." The wake band ended where the user's alarm
began, and D-2026-24's law — alarm on, night over — made the alarm and
the morning the same event. The wish: a configurable snooze, and an
alarm that rings at (or after) the wake time is *still respected* for
its minutes before the house wakes.

**Decision.** `alarm_snooze_min` per person (0 — the default — keeps
D-2026-24 exactly). The coordinator records each person's alarm onset
and runs the window from it; the window **outlives the ringing** — a
silenced alarm does not end the snooze. While the window runs, the
alarm counts as *grace*, not as up: `_awake` holds — past the band's
end too, which is the user's 08:00 case — and the alarm feeds neither
the bed's awake state nor its motion count. The window settling
verdicts the ring as heard: the bed's awake state begins (one verdict
per ring, in every area alike — the settled state is stored, not
deleted), a **still-ringing** alarm past its window means up, and the
morning decision itself still speaks band, empty bed and alarm, so a
ring silenced inside a band that has not ended falls back to holding
exactly as a short blip did before.

**Verification.** `test_a_snoozing_alarm_holds_the_morning` replays
the live case: band to 08:00, alarm at 08:00, silenced at 08:01,
snooze 10 — held through 08:06, released at 08:11 with the bed awake.
`test_an_alarm_outrunning_its_snooze_ends_the_night` pins the grace
is a grace, not a mute: a ring past its minutes ends the night inside
the band. `test_sleeping_zone_and_alarm_end_the_night` (D-2026-24,
snooze 0) passes untouched, so the old law still rules by default.

## D-2026-118 · The mode itself is the trigger

**Context.** "Modus-Skripte brauchen keine Bedingungen — es soll pro
Modus genau ein Skript geben, die Integration entscheidet wann der
Modus gilt." A mode script's `when` (D-2026-111) asked the user for a
second opinion about the moment — yet *when* a mode applies is exactly
what the integration itself decides, and a script can always look at
the world itself before acting. In the editor the condition card
stacked a second row under every script, the mode select listed raw
`Sleep`/`Eco` where the rest of the UI speaks *Schlafen*/*Energiespar*,
and the rows did not line up.

**Decision.** Mode scripts — the house's and a room's alike — carry
`mode` and `entity`, nothing else; entering the mode is the whole
trigger. The schema still tolerates a stored `when` so an old config
loads, but the loader ignores it and every save drops it. A mode
listed twice collapses to its newest row (the schema validator and the
editor's save prune follow the same rule), and the editor's mode select
offers translated mode names, hides the modes other rows already hold,
and retires the *Add script* button once every mode has its one script.

**Verification.** `test_mode_scripts_fire_plain_and_one_per_mode`
loads two Sleep rows with conditions, keeps the newest condition-free
and fires it on entering Sleep while the speaker still plays;
`test_condition_stack_config_round_trip` pins that a stored `when`
loads and leaves, while gate stacks still round-trip; the panel
render check refuses a condition UI and hands out a free mode on add.

## D-2026-119 · A speaker is picked once

**Context.** "Der Lautsprecher wird oben ausgewählt — was soll die
zweite Auswahl bei den Benachrichtigungen?" Every room's media players
are already chosen in its device list, and since D-2026-39 any
media_player a room carries *is* its speaker by auto-discovery — the
`speaker` role row under Notifications asked for the same entity a
second time and suggested a choice that did not exist.

**Decision.** The editor no longer shows the `speaker` role row.
Delivery stays as D-2026-39 established it: a room's explicit role
entries still win when a config carries them, otherwise its
media_players serve; the global `speaker_service`/`speaker_data`
decide how announcements are played. Only the redundant picker left.

**Verification.** The notification tests are untouched — they pin the
role-or-auto-discovery lookup, which still answers exactly as before;
the panel render check keeps the notifications card rendering without
the row.

## D-2026-120 · A theory every room can quote

**Context.** The selects speak a room's *will*, never the decision:
the house select reads `Auto` while Auto is busy deciding, an
inhabited room reads *Follow house* no matter where the house walks
it. The resolved mode lived only in the diagnostics attributes, and
the one exposed twin — the transit rooms' *derived* sensor — covered
just those rooms. The `sleeping` binary sensor had grown just as
hollow: it asks for a bed side or an occupied sleep zone, so in a
house without bed sensors it never left `off`, and asleep-or-not is
answered more honestly by the mode itself (one mode at a time — the
select has always said so).

**Decision.** A **hypothetical mode** sensor on the house and on
every room: the mode Auto would decide *right now* — alarm, time and
presence alone, every select unheard, the sleep gate included (it is
Auto's own decision, deferred from the very same reading). One theory
rules the house, so every room quotes the same state; its worth is
the contrast beside each room's own select, where actual *Manual* or
*Focus* meets what the moment would have made of itself. The sensor
replaces the transit-only derived sensor and retires the `sleeping`
binary sensor. The facts stay — `area.sleeping` keeps deferring the
morning blinds, `area.derived_mode` keeps serving rules; only their
entity voices changed.

**Verification.** `test_hypothetical_mode_quotes_what_auto_would_decide`
holds the gate and pins theory and source, lets manual Sleep outrank
the gate in reality while the theory defers, carries a room's own
*Focus* beside the shared theory and buries both retired entities;
`test_sleeping_zone_and_alarm_end_the_night` now pins the fact
without its sensor.

## D-2026-121 · Modes are faces of the day, and the day has more faces

**Context.** The hypothetical mode sensor (D-2026-120) answered honest
questions — but often with the bare machine word. A bedroom at noon,
selects unheard, reads `Auto`; so does one at 21:50, and so does one
during the wake band. `Auto` is the *full programme*, yet the moment
inside that programme always wears one face, and users read the sensor
as "what is this room right now" — an answer of `Auto` felt like a
shrug. The axis analysis showed the existing modes are named settings
on fixed behaviour axes (light curve, ambient lamps, blinds, heating,
notifications), and three faces of the curve itself had no name: the
morning ramp, the bright plateau, the warm descent.

**Decision.** Three new real modes, English ids, German labels Aktiv /
Morgen / Abend. They are *dynamic programmes, not scenes*: each moves
only its own axes, so picking one never slams devices, and a
transition between curve-faithful modes cannot step the brightness —
they ride the same circadian curve, only under different lids.

- **`Active` (Aktiv)** — the plateau: full curve on main and task
  lamps, ambient-type lamps left out, the sun's closing hand silenced
  (blinds keep their place; night rhythm and vent guard keep their
  say). House- and room-selectable.
- **`Morning` (Morgen)** — the ramp: the curve's day factor capped at
  0.5 (warm, gentle), ambient lamps take part, heating goes to comfort
  even while the wake-up gate still holds elsewhere, blinds honour the
  morning opens but not the sun. Room-only, like Focus — waking up is
  a room's affair.
- **`Evening` (Abend)** — the descent: day factor capped at 0.4,
  ambient lamps in; shading and heating unchanged from Auto. House-
  and room-selectable.

The **hypothetical sensor now names the face**: where the pure Auto
resolution says `Auto`, the sensor classifies the moment from
configuration that already exists — the persons' wake bands (band
start to band end + 60 min ⇒ *Morning*), the circadian factor
(≥ 0.5 ⇒ *Active*, the sub-plateau hours after noon ⇒ *Evening*,
everything rising or dark ⇒ *Ambience*) — and a room long
empty and actually at its setback shows *Eco*. **No rank table is
consulted**; the day's internal activity ranks stay the transit
derivation's private business, and nobody has to manage an ordering
for the sensor. The unrefined resolution survives as the sensor's
`base` attribute. The day tag sequence the sensor walks is
*Morgen → Aktiv → (Konzentriert) → Aktiv → Ambiente → Schlafen* —
`Auto` as a state becomes the rarity its users always wanted.

**Verification.** `test_hypothetical_mode_shows_the_day_face` walks a
frozen Monday from the wake band through plateau, descent and ambient
hours, pinning every face, the coffee hour past the band's end, the
hallway's honest *Eco* and the theory's deafness to selects;
`test_morning_and_evening_ride_the_curve_under_a_lid`,
`test_active_mode_leaves_ambient_lamps_dark`,
`test_active_mode_also_skips_ambient_inside_an_occupied_zone`,
`test_morning_wants_the_room_warm` and
`test_active_and_morning_silence_the_sun` pin the programmes.

## D-2026-122 · Time profiles learn to ask the house first

**Context.** A time profile was absolute: 09:00–17:00 *Focus* meant
Focus — also on the holiday, also while the desk sensor that could
prove anybody works has been silent for a week. The condition
language (D-2026-44/111) already decides sleep gates and rule
triggers, and users were starting to express "work hours **while
home**" with rule workarounds. Meanwhile the day's face sequence
(D-2026-121) wanted exactly this: a *Konzentriert* profile that shows
on the hypothetical sensor precisely when it would actually rule.

**Decision.** A time profile gains optional `when` and `unless`
condition stacks — the sleep gate's language, `for_min` leaves
maturing from the coordinator's condition clocks. Inside its window
the profile counts as a source only while one `when` node holds (or
`when` is empty) and no `unless` node holds; a skipped profile hands
the decision to the next profile, or to presence. Every pass evaluates
*every* profile's stacks whatever the outcome, so clocks mature while
another profile or an `unless` still blocks — the D-2026-44 doctrine,
carried over verbatim: the moment the blocker clears, a matured
profile bites at once. Reality and the hypothetical theory share the
one reading, so the sensor never quotes a profile the house didn't
hear. Configs without conditions parse and dump exactly as before;
the editor is untouched (profiles remain a YAML feature).

**Verification.** `test_conditional_time_profiles_bite_only_when_told`
freezes a Monday noon and walks the whole doctrine: maturation, the
`unless` silencing, the bite the instant the blocker clears, the fresh
stretch after the desk leaves — with the hypothetical sensor quoting
every step. `test_time_profile_conditions_round_trip` pins parse,
dump-when-set, bare rows dumping bare, and condition validation.

## D-2026-123 · Ferien and Kino — absence with a light on, and a room at the cinema

**Context.** Two wishes kept returning. Away is a trip model: quick
hold, gradual cooling, return rhythm learned from the wake bands —
all of it wrong for a declared fortnight away, where the graces only
waste heat and the preheating guesses are noise. And "Kino" was the
one Ambience variant users actually asked for: darker, covers down,
and above all a speaker that stops interrupting.

**Decision.** Two more real modes. **`Holiday` (Ferien)** is
house-selectable: the heating ladder's Away branch, but without the
absence graces — the deep setback comes at once (occupied rooms still
get comfort, sleeping rooms the eco floor), and the holiday teaches
nothing (the reheat branch never reads the Holiday ladder, so no
return rhythm and no preheat). Everything else is Away: away scene,
night rhythm, silent speakers, pushes through. Optionally a room sets
`presence_sim: true`: during Holiday it lights its ambient lamps
through the evening — 18:00 until the *global* night rest begins —
and goes dark with it. The global night rest is the simulation's
frame because that is exactly what the docs promise it to be: the
evening's frame around every mode. The simulation is Holiday-only by
construction: outside the mode no code path reads the flag.

**`Film` (Kino)** is room-only, like Focus. Lighting is the Ambience
branch with `15` points dropped off the ambient level, floored at the
faint 5 % — "noch etwas dunkler", one honest step. Shading: the
room's covers (blinds role plus window covers, clamped by their
travel limits) go fully down on entering the mode and the sun path
and night rhythm are passed over while it holds; held covers keep
their claim, the vent guard outranks the film, and on leaving the
mode the covers are handed back with `assert_next` — the give-back of
D-2026-82, opening included. Notifications stay *considerate*: the
film room's speaker is filtered out of every announcement (push
untouched, other rooms unaffected), and a profile-driven house-level
Film gets the usual grant, speaker off.

Ranking stays the derivation's private business: `Holiday` shares the
bottom rank with Away/Sleep (the house at rest), `Film` shares
Focus's — and where a cinema and a work desk compete for the
hallway, the desk's brighter claim wins the tie.

**Verification.** `test_holiday_rules_the_house_on_long_absence` and
`test_film_room_keeps_its_speaker_quiet` pin the modes end to end;
`test_holiday_settles_deep_without_graces`,
`test_holiday_plays_the_evening_only_where_configured`,
`test_film_is_ambience_one_step_darker` and
`test_film_lays_the_room_dark_and_gives_it_back` pin the programmes.

## D-2026-124 · A sleeping room quotes its own night

**Context.** The hypothetical sensor's faces (D-2026-121) are one
theory per house — but a bedroom at seven, bed occupied, house face
*Morgen*, answering `Morgen` was still a small lie: that room is not
morning, that room is night. The room's own `sleeping` fact (bed side
asleep or sleep zone occupied, D-2026-24) was already the most honest
local reading available, and the retired `sleeping` binary sensor
(D-2026-120) had left that truth without an entity voice.

**Decision.** The room-level hypothetical mode gains one local
override, ordered before the empty-room *Energiespar* face: **while
`sleeping` holds in a room, its sensor reads `Sleep`** — whatever the
house currently wears. No new configuration, no new fact: the same
reading that defers the morning blinds and dims the consideration
lamps now also names the room. The house-level sensor is untouched;
the face machinery stays a pure reading of the moment, and the one
room that provably knows better gets to say so.

**Verification.** `test_a_sleeping_room_quotes_its_own_night` freezes
Monday seven — house `Morning`, bedroom `Sleep` — and lets the room
join the morning the second the bed empties.

## D-2026-125 · The house keeps its own dashboard groups

**Context.** The integration knows which lamps belong to a room, which
blinds, who opted out and who retired — and the dashboard wants
exactly that knowledge as control entities: a room light group with a
brightness slider, a cover group with a position slider, a house-wide
"all lamps". Hand-building helpers per room duplicates the world model
and rots on the first config change. Spook was the first idea (its
`group.set_members` family can change members at runtime) — but those
services only *edit existing* helpers, never create them; Spook's own
helper-creation feature is an AI-assistant tool, not a callable
service. What Spook's source does prove, though: driving a helper's
config flow from code is a workable mechanism.

**Decision.** `groups.py` maintains the groups as ordinary Home
Assistant helper entries, walked through the core `group` integration's
own config flow — creation through the user flow, membership updates
through the options flow (which reloads the helper by design). That
keeps every group a normal citizen: editable in the UI, visible to
automations, real sliders, and if the mechanism ever breaks the groups
merely stop following — they keep working. Ownership is a unique id of
ours on each entry (`dynamic_environment:<entry>:group:<key>`); a sync
creates what the configuration asks for, updates membership when it
drifts (surviving members keep the order the user gave them), retires
groups whose room dropped below two members or left the config, and
never touches an unmarked entry. Rooms with fewer than two members of a
kind get no group; aggregates ("All Lights", "All Blinds" / "Alle
Lampen", "Alle Rollos" — titles follow the server language, since a
helper's title is what the dashboard shows) collect the rest. Room
groups find their room's dashboard through an entity-registry listener;
attribution at that moment runs on the plan title (single-use), because
the entity can be born a beat before its entry gets marked. The flag is
global `auto_groups: true` by default; off sweeps the marked entries.

Two doctrines came out of it. **The house never adopts its own
aggregates**: helper groups are made of devices the house already
drives, so auto-discovery passes over every `platform == "group"`
entity — a group is a second way to touch the lamps, never a lamp
itself (an explicit per-entity assignment can still promote one on
purpose). And **no climate groups**: the core group integration has no
climate helper, so thermostats stay individual; the honest limit beats
a fake.

**Verification.** `test_dashboard_groups_bloom_around_the_house` pins
the four groups of the test house, the slider behaviour, the room
placement and the no-adoption rule; `test_groups_follow_a_config_change`,
`test_groups_can_be_switched_off` and
`test_groups_never_touch_someones_own_group` pin the sync's three other
promises. The integration test harness sets up `light` and `cover`
before every test: the helper platforms would otherwise set up the real
domains mid-test and replace the mocked services — the collision only
existed because the groups are real now, which is the point.

## D-2026-126 · The facts the house knew, now spoken

**Context.** The world model computes far more per room than it shows.
The temperature heating reads appeared only inside the diagnostics
text; the *effective* mode — the resolution house → room → transit
actually running, profile and rule demands included — had no entity at
all (the select shows the will, the hypothetical sensor the theory);
"away for" had no mirror of "occupied for"; and "why is it cold?" was
unanswerable from the dashboard, because the ladder's demand existed
only as one tick's local variable. A wish for a "people in room"
sensor came up too — and was refused: the integration estimates from
"somebody home" and "room occupied", never from localisation, and an
estimate that reads like a fact is worse than no sensor.

**Decision.** Four sensors per room: `temperature` (device class
temperature, unknown until a source reports — never zero), `mode`
(device class enum, the whole registry including `Manual` — the naming
parity test now pins its translations too), `heating_preset` (device
class enum over the ladder presets `frost/eco_deep/eco/sleep/comfort`,
the same five a rule intent may carry), and `away_for` (duration, the
mirror of `occupied_for`). The heating demand needed one new runtime
fact, `preset_wanted`: the heating tick records what it *demands* each
pass — ladder preset, rule intent, the vent eco floor, the held buffer
value — and writes `None` whenever the house demands nothing: no
thermostats, Manual, an override window or an intent held off by a
human. It is the demand, not the device's echo: anti-thrash may still
be throttling, and `preset_current` (the reported preset) keeps its
own diagnostic role. Translations follow the preset words users see in
German (`Komfort`, `Energiespar`, `Frostschutz`, `Tief-Setback`,
`Schlafen`).

**Verification.** `test_the_facts_the_house_knows_get_their_own_sensors`
walks one room through all four voices: unknown-until-read,
Auto → Focus → Manual reality, the away mirror starting as the
occupied one rests, comfort demanded and — under Manual — honestly
empty. The naming test gained `sensor.mode` to keep every mode
translated where reality can name it.

**Revision (same evening).** The first edition planted groups only from
**two** members up — one lamp, so the thought, needs no second way to
switch it. The dashboard argues otherwise: cards reference the group
entity, so the one-member group is exactly the anchor that survives
the room growing a second lamp — the card keeps working with no
redesign. Groups now bloom from the **first** member; only a room with
none goes without (an empty aggregate has nothing to aggregate), and
retirement follows the same line.
`test_dashboard_groups_bloom_around_the_house` and
`test_groups_follow_a_config_change` pin the new edge: a one-lamp room
keeps its group, and it retires only when its last member walks out.

## D-2026-127 · The robot lands before it is sent

**Context.** A booked room went unreachable, the household re-queued it
by service while the robot still cleaned another room, and nothing
happened — the queue entry, inspected in the live history, had actually
been dispatched the second the robot reported `docked`. Its `current
room` telemetry told the rest: the robot was still landing (undocking,
emptying, washing), swallowed the order, and spent nine minutes cleaning
other rooms instead of the one it was given — a "successful" run that
marked the booked room clean. The hand queue had been honored; only the
handover to the physical robot had been naive. (A re-plan after six
minutes of robot quiet worked first try — the control case.)

**Decision.** A dispatched order is not a delivered order: every
dispatch — queued by hand or booked by calendar, ours or after a
foreign run — waits until the cleaner has rested `ready_min` minutes
(the floor's setting, three by default, 0 hands over at once) past its
last run. The gate lives at the handover itself (`_dispatch`), so the
queue entry, the preparation window and the attempt bookkeeping all
stay intact while the robot lands; only the command waits. Foreign
runs (D-2026-49) land like our own: the moment their `cleaning` state
falls, their cleaner gets the same rest window. The panel shows the
setting on the floor, next to retry and attempts.

An alternative considered and set aside: verifying room passes against
the robot's current-room telemetry (the Roborock integration offers
it) — the honest witness the flur case showed missing. It is the right
follow-up for *success* honesty (nine minutes cleaned somewhere is not
nine minutes in the booked room), but its room names are the robot's
("Arbeitszimmer" beside the HA area *büro*), so crediting needs a
mapping and a UI of its own — a decision of its own, not a side
effect. The rest window fixes the swallowed order today.

**Verification.** `test_a_queued_room_waits_for_the_robot_to_land_and_rest`
replays the live case: re-queue mid-run, docking, silence, rest, and
the order arriving at the room it named — the queue sensor showing the
order through the whole wait. The hand-queue, attempt and foreign-run
tests pin that nothing else moved: their floors rest zero minutes;
the two that assert the handover itself (`a foreign run`, `a room after
 a per-room pass`) now watch the rest gate first.

## D-2026-128 · Unknown is not absence

**Context.** A live house with no reachable presence sensors (the only
motion sensor stored in a box, the bedroom and living-room presence
sensors `unavailable`) watched every room's hypothetical sensor settle
into *Energiespar* and stay there. The integration had read
"no usable sensor reading" as "sensor says empty": the absence clock
ran on nobody's word, and past `eco_delay_min` every room honestly
believed it had earned the setback. The user's diagnosis, in one
sentence: *ohne Sensoren bleiben eigentlich nur noch die Zeitpläne* —
without sensors, all that may remain are the schedules. (The same
audit found the night's *Schlafen* missing for a different reason: the
house's time profiles simply never schedule that face — correct
behavior, worth knowing.)

**Decision.** Presence becomes three-valued at the fact layer:
a room's sources either report (occupied / empty *measured*) or they
do not (no sources, or all unavailable) — and ignorance is its own
state. Consequences: `away_min` only runs on measured emptiness, so
every absence-gated decision — Auto's Eco setback (effective *and*
hypothetical), the away-for sensor, absence-conditioned rules —
quietly stays out while nobody is watching; when knowledge returns,
the clock restarts at that moment, because the dark minutes were
measured by nobody. `occupied` itself remains a two-valued gate for
things that *defer* on presence (cleaning, consideration): ignorance
must not hold those hostage either — a sensorless house still gets
cleaned on its bookings. What ignorance leaves behind is exactly the
schedule: the time profiles, the wake bands, the house-level presence
(persons and their tracking devices, which the house already asks)
still drive every face. The diagnostics world gained
`presence_known` so the dashboard can tell an empty room from an
unwitnessed one.

**Verification.** `test_unknown_presence_is_not_absence` walks a room
through dark witness → four ignorant hours (face holds, away sensor
unknown) → witness returns empty → clock restarts → Eco only after its
full delay. The heating setback and hypothetical-face tests now *earn*
their emptiness with a witness reading off before the clock is bent —
a faked flip time alone buys nothing anymore.

## D-2026-129 · A dark bed is not an empty bed

**Context.** With ignorance no longer buying the Eco setback
(D-2026-128), the next honest look at a live house: the bedroom's
hypothetical sensor read *Morgen* while both sleepers were still
asleep — nobody's alarm had rung, the wake band had not run out, and
the only bed sensor was `unavailable`. The night logic had been
reading that dark sensor as *bed empty*, and its wake rule — "an
empty bed proves the night is over, rising early is never punished" —
let the whole household up on nobody's word. The wake gate, the band
logic and the room's face all agreed with the sensor's lie, so the
room greeted the day at band start.

**Decision.** The bed joins presence in being three-valued (D-2026-128
doctrine, now for sleep): a side *reads* occupied, *reads* empty, or
*reads nothing*. Consequences: a dark side neither empties the bed nor
updates the side's awake state — going dark puts nobody back to bed
and wakes nobody up; the wake rule treats unknown as no evidence, so
during a band only an alarm or the band's own end ends the night, and
without a band a dark bed lets go of the night too — nothing would
ever end it. A sleep zone whose presence sensors all went dark counts
the same way. And the room's face (D-2026-121) finally speaks what the
wake gate does: while a bedroom's morning is held — somebody measured
in bed, or nobody's night measurably over inside the band — its
hypothetical mode is *Schlafen*, not the house's *Morgen*. That is the
user's own sentence: the wake time hasn't run out and not everybody's
alarm had been set, so of course it is still night there.

**Verification.** `test_a_dark_bed_is_still_night` holds the bedroom in
Schlafen through a dark sensor while the band runs — the house says
Morgen beside it — and lets it join the morning the moment a reading
comes back empty. `test_a_wake_band_alone_carries_the_night` shows the
schedule-only case: no bed sensor at all, the band carries the night,
and its end releases whatever still sleeps there.

## D-2026-130 · The alarm strikes the human waits — never the dark

**Context.** A concept round with the user, driven by a real December
scene: everyone's wake band over, nobody's alarm rung, the house dark
until civil twilight — and the bedroom openings following the light
floor, not the waking. Walking the cases through, one doctrine kept
surfacing: the alarm is the highest human word of the morning ("die
sollten immer gewinnen, solange man von Morgen sprechen kann"), while
opening a blind into the dark — no light to gain, heat to lose and a
lit room turned aquarium — answers to nobody. The waiting an opening
asks for is either *the sun's* (`dawn`, `morning`) or *a human's*
(a fixed hour) — and the human waits exist to serve sleep, which the
wake gate already guards on its own.

**Decision.** A bedroom's openings carry two floors: the wake gate
(unchanged — the last sleeper rules) and, above it, the room's
personal waiting: a fixed `up_at: time` hour or the `morning` (+6°)
wish. When the room's night has *proven* over — the gate has fallen
AND somebody's night ended measurably (a rung alarm past its snooze,
a bed read empty, an awake verdict, the band's own end) — the personal
waiting falls: the fixed hour is struck and the opening rises, and
`morning` relaxes to dawn, the plain light minimum. The dark floor
(`dawn`, −6°) is never struck: no alarm can rise the sun, and the
fixed hour's own darkness stays the user's explicit choice — release
never *delays* anything, it only lets the morning come earlier when
light exists. Without proof there is no release: a Sunday with no
band, no alarm and no bed knows no morning, and the typed hour stands
untouched; rooms without sleepers keep their triggers as configured.

**Verification.** `test_the_rung_alarm_strikes_the_fixed_hour` (the
ring opens what 07:00 would have held, and before the ring the hour
stands), `test_a_woken_bedroom_rises_at_dawn_not_at_morning_light`
(between the dawn line and +6°, only the proven night opens it) and
`test_nothing_proven_keeps_the_fixed_hour` (gate open without proof
releases nothing — the hour itself still opens).

## D-2026-131 · The room goes to bed on its own

**Context.** The night's beginning had no sensor story: `night_rest`
was clock and profiles, and any evening reality ("whoever gets into
bed after the window opens wants sleep — unless the radio runs") had
to be hand-crafted as gate conditions. Meanwhile the user's old house
did exactly this automatically, and the old integration's condition
stacks had always *really* been delays — the UI only described them
like triggers.

**Decision.** Auto night: a per-room switch (off by default) that
lets the room declare its own Sleep inside the night window. Two
engines, one latch, all readings measured: the *witness* engine
tucks the room in after `sleep_confirm_min` of continuously occupied
bed (a short visit never accumulates - the streak restarts), the
*plan* engine after `sleep_fallback_min` of silence - no speaker
playing, no night-gate node holding - which also serves every room
without a bed witness, dark sensors included (D-2026-128/129: dark
is neither tuck-in nor wake-up). The user's condition stacks are
codified as **veto, not trigger**: they can only delay the night's
beginning, they never have to speak - and once the room sleeps the
veto no longer bites, because it opened no door back out. Release is
measured too: a bed empty for `sleep_release_min`, or the window's
end; a hand's pick, `Manual` and `Away` outrank the whole mechanism
at the mode override (the veto deliberately does not read the house
mode - the fact pass sees it one tick stale, and it is no *room*
veto). The room then does what Sleep always did - blackout, setback,
dark quiet - alone; the rest of the house keeps its evening. The UI
finally describes the gate stacks as what they have always been:
a veto. White noise got its own truth: a speaker declared a **sleep
aid** plays *for* sleep and is exempt from the veto entirely.

**Verification.** `test_the_plan_engine_tucks_the_room_in` (window +
silence, window's end wakes it), `test_a_brief_visit_does_not_tuck_in`
(the fetch never accumulates; the settled stretch does),
`test_the_playing_veto_delays_and_silence_tucks_in` (radio vetoes,
silence counts from its end, a midnight veto no longer bites) and
`test_getting_up_gives_the_room_back` (empty-bed release, Manual
above the sleeping room, Follow-house back into the night) and
`test_white_noise_is_a_sleep_aid_not_a_veto` (the sleep aid runs all
evening and the room sleeps anyway).

## D-2026-132 · Zero delay does not open the door to ignorance

**Context.** With D-2026-128 in place, a live bedroom still showed
*Energiespar* on its hypothetical sensor though nobody could have
measured it empty. The absence doctrine was intact - `away_min` stays
`None` in ignorance - but the hypothetical Eco comparison had been
written `(away_min or 0.0) >= eco_delay_min`. With the legally
configurable `eco_delay_min = 0` ("set back the moment the room
reads empty") ignorance's `None` collapsed to `0.0` and won `0 >= 0`
in every room that owned no witness. The heating ladder had always
compared with `is not None` - the hypothetical face had been the
lone leak.

**Decision.** Ignorance has no length, so it can never be long
enough: every absence comparison requires a *measured* absence
first, and `eco_delay_min = 0` reads "at once when measured", never
"always when unmeasured". The comparison idiom becomes
`away_min is not None and away_min >= delay` house-wide.

**Verification.** `test_a_zero_delay_never_earns_eco_from_ignorance`
fails on the old comparison (proven by reverting it) and passes on
the new one: an unwitnessed room keeps its day face at zero delay,
and a witness reading empty still earns the setback immediately.

## D-2026-133 · The house never reads its own reports

**Context.** A live bedroom kept showing *Energiespar* on its
hypothetical face although every real sensor in the room was dark.
D-2026-128's doctrine was intact - the culprit was the witness itself:
since D-2026-27 every room owns a controller device *placed inside
the room's HA area*, and that device carries
`binary_sensor.dynamic_environment_<room>_occupied` - an entity of
device class `occupancy`. Auto-discovery claimed it as the room's
presence source, so the room reported itself measurably empty: the
away clock ran forever, Eco setbacks were "earned" from nothing, and
D-2026-128 was silently nullified in every room. Tests never caught
it because the controller device only gets an area once the room
exists in the HA area registry - a live-house condition.

**Decision.** Own entities are reports, never evidence: auto-discovery
skips the integration's own platform exactly like it already skips
helper groups (D-2026-125). An explicit role assignment still works -
the *auto* layer no longer claims them; what a user deliberately
assigns remains assigned. The room's `occupied` sensor stays the
integration speaking; it never becomes its own witness.

**Verification.** `test_the_house_never_reads_its_own_reports` creates
the room in the area registry (the live-house setting), strips every
other presence source and sets `eco_delay_min = 0`: the room's own
`occupied` sensor says `off`, yet `away_for` stays `unknown` and the
hypothetical face never turns Eco. On the old discovery rule the test
fails - the room earns the setback by listening to itself.

## D-2026-134 · The house turns in with its bedrooms

**Context.** Auto night (D-2026-131) lets a single room sleep while
the house keeps its evening - right for one early sleeper, wrong for
the moment the *whole household* has turned in: mode scripts,
blackout and the quiet programme hung on the house ladder (manual >
alarm > time > presence), and "everyone is asleep" was not a fact it
knew. The user's doctrine: the house sleeps when only inhabited rooms
are still occupied **and** those sleep - mixed and transit rooms are
never bedrooms. And since many rooms own no presence witness, a
player running in a room counts as a person there.

**Decision.** A global switch (off by default) adds the source
`night` to Auto's reading: sleepers are inhabited rooms with a reason
of their *own* to sleep - their auto-night latch or their select's
pick, never a room merely following the house (that would let the
house night feed on the rooms it put to sleep and latch forever); a
watcher is any other room measured occupied or with a player running,
and a declared sleep aid never watches (D-2026-131). Entry is the
bare invariant, release is it too: the last sleeper getting up ends
the night at once, and while the house sleeps a *passing* watcher
(the night's water glass) may not wake it - only one who stays over
`house_night_wake_min` (10) hands the house back, and the night
returns when they give up. Unknown is never occupied (D-2026-128);
the global sleep gate defers `night` at the door like time and alarm
(D-2026-42); a hand, the alarm, a profile or an empty house stand
above it and unwind the latch. The hypothetical theory knows the
invariant too, raw and unlatched - the theory is the moment.

**Verification.** `test_the_house_goes_to_bed_with_its_bedroom`
(entry, source `night`, kitchen follows, last sleeper wakes the
house), `test_a_watcher_keeps_the_house_awake` (a lived-in mixed room
blocks, its emptying admits the night),
`test_a_playing_player_is_a_watcher_without_sensors` (the radio is
the witness), `test_a_sleep_aid_never_keeps_the_house_up`,
`test_a_passing_watcher_does_not_wake_the_night` (passage survives,
staying releases, giving up returns the night) and
`test_the_collective_night_stays_off_when_switched_off`.

## D-2026-135 · The editor never offers its own mirrors

**Context.** The auto-maintained dashboard groups (D-2026-125) live
in the rooms' areas like any device, and the environment editor
listed them: the office showed a "Büro Rollos" blind that could be
wired as an opening - a group the integration had built around its
own blinds, i.e. a decision wired back in as an input. This is the
D-2026-133 feedback doctrine seen from the editor side: own reports
are never evidence, and they are never devices to wire either.

**Decision.** Helper groups this house created (the group config
entries carrying our unique id, D-2026-125) vanish from every editor
view: the device lists (`area_entities`), the discovery proposals and
the panel's live pickers (entity picker, shading cover list,
condition browser). The panel cannot read unique ids, so the config
payload carries `owned_entities` and the pickers hide them by id.
The **user's own** groups stay selectable - unmarked is not ours, and
an explicit assignment remains a legitimate wish.

**Verification.** `test_owned_group_helpers_stay_out_of_the_editor`
- an owned group cover (unique id of ours) and a user's own group side
by side in the room: the owned one is absent from `area_entities` and
the blind proposals, the user's is present in both; `owned_entities`
names the house's own auto groups. Reverting the filter fails it.

## D-2026-136 · Consideration is the room's night, not a second clock

**Context.** Consideration ("Rücksicht") had run since the plan as its
own state machine: two people in a room, one bed-side awake, one still
asleep, capped by `consideration_max_min` (120 min). By now three
things had grown around it. The two-person precondition left a gap:
a *solo* sleeper was unprotected - holiday deep setback straight over
their head, a robot starting next to the bed. The 120-minute cap had
been the only morning rescue against a bed sensor stuck on "occupied"
- but D-2026-129/130 had since built the real wake doctrine (alarm,
band, measured empty), so two clocks ruled the same night. And with
auto night (D-2026-131) and the collective night (D-2026-134) there
were suddenly three systems holding "this place still sleeps" in
slightly different words. The user's question - is consideration
still needed at all? - and their doctrine: derive it, ask for no
sensor and no setting, and let the room's hypothetical face be the
truth ("man sieht es ja am hypothetischen Modus").

**Decision.** The behaviour stays, the machine goes: consideration
becomes a *derived* fact, recomputed every pass - somebody measured
in bed while the wake logic still holds the morning shut
(`wake_held`, whose end is the wake band itself: no cap needed), or a
room that tucked itself in (`auto_night`). Exactly the predicate the
room's hypothetical face quotes as Sleep; what the sensor shows, the
domains honour. `ConsiderationState` and `consideration_active` are
deleted; `consideration_max_min` loses its knob in the editor and its
meaning in the engine, but the config key survives so stored configs
keep parsing. Consumers (lighting caps, heating eco floor, robot
block, the per-room binary sensor, the world fact) keep their trigger
word - `rt.consideration` is a plain bool now. Solo sleepers are
covered by construction; a stuck "occupied" bed no longer darkens the
morning because the band's end is the end.

**Tests.** `test_a_solo_sleeper_is_taken_consideration_for` (one
person, no bed sensor at all - the old machine could never have fired
here; the band's end releases),
`test_a_measured_empty_bed_ends_the_consideration` (one clock: the
empty bed ends night and consideration
together) and `test_the_tucked_in_room_takes_consideration` (auto
night is a reason) pin it; reverting the derivation to the
two-person window fails the first.

## D-2026-137 · The robot's own word outranks the landing timer

**Context.** D-2026-127 taught the house to let a docked robot rest
`ready_min` minutes before the next order - a guess at how long
docking, dust-emptying and mop-washing take. On the live device the
guess lost by 34 seconds: a room was re-queued three minutes after the
robot reported docked, the dock was still mid-chore (washing the mop,
emptying the bin), and the order was swallowed - twice. The robot's
own integration had been saying the whole time what it was really
doing: a binary sensor with device class `running` on the robot's
device stays on through the entire chore and only falls when the robot
is truly finished - the user's observation ("it reads out of service
when the robot is really done"), and the history agreed to the second.

**Decision.** Where the robot tells the house it is working, its word
outranks the timer. If the cleaner's device carries a `binary_sensor`
whose state reports `device_class: running`, no dispatch leaves while
it reads *on* - queue entries and preparation windows hold through the
chore, the handover waits, exactly as under D-2026-127. Robots without
such a sensor live off `ready_min` alone, so the rule degrades to the
old behavior wherever it cannot be heard. The sensor is discovered
automatically on the cleaner's device - no new setting; `ready_min`
stays as the floor's lower bound for devices that stay silent. What
the sensor can never prove is *where* the robot cleaned: a robot that
physically visited the wrong room while its own telemetry claimed the
right one stays beyond any house-side verification - that is a map
problem, not a scheduler one.

**Tests.** `test_a_running_robot_gets_no_next_order` replays the live
incident: a second room queued behind a run, the robot reporting
docked while its `running` sensor is still on, the timer rest passing
- and no order going out until the sensor falls. Deactivating the
sensor gate fails it.

## D-2026-138 · Each robot carries its own plan

**Context.** The household's plan lived on one house-wide entity
(D-2026-97): correct, but far from the machine. Standing at the
robot's card - where its own "cleaning" and dock sensors already live -
the question "what is this one still supposed to do?" had no answer.

**Decision.** Every robot a floor names gets a **cleaning planned**
sensor: the entries of `cleaning_plan()` whose room resolves to this
cleaner (rooms share one robot, D-2026-59), in the plan's order,
empty reads `idle`. It shows exactly what the hand queue shows -
running, preparing, queued - scoped to the machine; the calendar's
open bookings stay the house queue's exclusion, so the two entities
never disagree. The entity lives on the robot's device through
`Entity.device_entry`: HA scopes device identifiers per config entry,
and a `DeviceInfo` claim of another integration's device grows a
shadow device instead - a test proved it. The robot is discovered via
its entity-registry device, never by guessing ids.

**Tests.** `test_the_robot_carries_its_own_plan` registers a vacuum
on a device, queues two rooms and asserts the plan state
("Cellar → Study"), the per-entry states and the device attachment;
attaching via shadow device or detaching fails it.

## D-2026-139 · The editor copy speaks to strangers

**Context.** The editor's strings grew over thirty rounds of live
debugging, and it showed: sentences written as internal shorthand for
one developer's machine ("what the hand asks", "night falls freely"),
an informal tone mixed through half the German catalogue, and fields
standing with a bare label and no explanation. Users who never saw a
decision record could not decode it.

**Decision.** Three rules for every UI string, pinned as a copy
style: **(1) no direct address in any language** - no "you", no
"Sie"/"du"/"dein"; help texts read as impersonal statements ("Wird ein
Rollladen selbst bedient, pausiert die Automatik…"), never as commands
to the reader. Object-referencing "sie" (they/it) stays legal.
**(2) plain professional language** - describe what a setting does
now, never the incident or doctrine behind it; one term per thing
(floor, robot, blind), and option labels quoted inside help texts must
read exactly as the select shows them. **(3) every configurable field
carries label + help** - buttons, options, chips and counters stay
bare. The catalogue in `scripts/gen_editor_strings.py` stays the
source of truth for the `editor` block (it was regenerated from the
strings after the rewrite and verified idempotent), and the fallback
literals compiled into `panel.js`/`compass.js` must match it - they
are what renders before translations load.

**Tests.** `test_strings.py` pins the three-file mirror; the render
drill-down needles follow the new copy; a sweep over every strings
file and both JS catalogues asserts no address form survived.

**Live review.** The first read on a live instance found what the
sweep could not: descriptions that misstate behaviour - the sleep
gate does not *admit* Sleep, it *delays* the automatic switch (a
manual choice always starts at once), so the section became
"Conditions that delay Sleep mode" / "Bedingungen zur
Schlafmodusverzögerung"; passages do not tell the integration where
people move - they tell the robot whether its route is clear. And
gaps in the uniform form: "Night & quiet" had no intro while every
other card had one; "Collective night", auto sleep, sleep zone and
sleep aid hid their explanation in tooltips nobody hovers on on a
phone; the room gate's help stood where its heading should be; one
label invented a persona ("a watcher"). Three rules were added to
the style: every card and every sub-block reads heading + intro,
checkbox explanations are visible text below the box - tooltip-only
help is invalid - and a label names the mechanism, never a mascot.

**Audit.** After that, every string was read against the code and
the catalogue it sits in. Wrong claims fell out: the reheat lead is
a *floor* for preheating (`max(learned, reheat_lead_min)`) and had
been described as a cap; "armed_home" was suggested as a house-empty
alarm state, which it is not; "protects hearing at night" was
invented. Labels quoted inside helps must read exactly as displayed
- that fixed "Leuchte", "Hauptlicht/Ambientelicht", "Bewohnt",
"Night rest start/end" and the compass hint's leaked `at_least/
at_most` keys. Terms were swept to one word per thing (Sonnenschutz,
Reinigungskalender, Staubsaugerroboter, Eco-Tief, deep-eco,
Transit/Durchgang only where the class or the hallway is meant),
and a mislabelled bound ("Sun hours" for sun *elevation*, "Rücksicht-
Absenkung" for a surcharge) was renamed.

**Second review round.** Three gaps remained on the live panel: the
freestanding checkbox helps had no styling at all - every
`.de-fieldHelp` rule in the stylesheet was scoped inside a field row,
so a help below a bare checkbox rendered unstyled - which got a base
rule; the four controller sections (lighting, heating, cleaning,
notifications) and the Windows & doors block had no own
explanation, unlike every other section - each now opens with one
plain sentence (`domain_helps.*`, `openings_help`, the shading
section already had its own); and the bed-timing labels ("Silence
tucks in after", "Rising releases after") were poetry without a
unit - they are now "Quiet before sleep (min)" and friends. The
sub-blocks ("Comfort ranges", "Devices & roles", "Before each
attempt", "Night rhythm", "Windows & doors", "Wake times", "Bed
sides") still wore the small uppercase caption where the floor cards
use icon, larger type and a divider - all of them render as proper
sections now, comfort ranges got that heading in every controller
rather than lighting and blinds only, and the caption style itself
was deleted. One heading icon stayed blank on the live panel:
`mdi:sliders` does not exist in Material Design Icons and `ha-icon`
renders nothing for an unknown name - verified against the upstream
icon set, `mdi:tune` replaced it; the same sweep caught
`mdi:dots-square-horizontal` in the condition picker and a new pin
now checks every `mdi:` name in the panel against a vendored copy
of the upstream name list. Lighting and heating then split
their comfort values further: the registry now carries a `group` per
bound and each controller renders one titled section per group
(daylight / brightness range / night and transit; temperatures / eco
behaviour / reheating & ventilation), while controllers with few
bounds keep the single comfort-ranges section. The floors followed:
their always-open cleaning blocks moved into a collapsible *Cleaning*
card under a new *Floor-specific configuration* heading - the slots
where the growing per-floor settings will arrive - and the robot
name now reads once, on the cleaning card's head, instead of twice
in the floor card.

## D-2026-140 · A robot that says ready waits for no timer

**Context.** The queue discipline itself had long since been proven
by test - queue a room while the robot cleans, the order waits - yet
the handover still ran on two gates in series: the floor's
`ready_min` rest *and* the robot's `running` sensor (D-2026-127/137).
For a robot that reports its own busy state the timer is a guess it
does not need: once its word says ready, nothing is being washed,
emptied or swallowed any more, and every extra minute is the queue
waiting on a calendar instead of on the machine. The user's words:
the rest "shouldn't theoretically be necessary". A returning-state
trigger, as an outside suggestion had it, would fire earlier still -
but also on low-battery aborts and on a hand sending the robot home,
and the house does not fight either decision (D-2026-116). What was
still missing for the full picture: a small room honestly cleaned in
under two minutes read as a drive-by (D-2026-98), because the
stopwatch could not tell a finished clean from a surrender.

**Decision.** Talking robots are gated by their word alone: a device
with a `running` binary sensor takes the next queued room the moment
the sensor goes quiet - `ready_min` is now the fallback rest of the
silent robots, never a wait a talking robot must serve. Only a short
internal landing settle (90 s, not a setting) stays between a
reported arrival and the first trust in a fresh silence, because the
live robot had announced its chore 34 seconds after reporting docked
- a silence spoken in that beat is not yet the robot's word. Where
the robot's device also meters the task - a `progress` sensor, or
the Roborock-style `…_cleaning_progress` - its percentage is the
robot's own proof: 100 % earns the run as finished however short it
was, while a return below it stays the drive-by the attempt
machinery retries; the running room's live percentage rides along on
the queue and robot plan sensors (D-2026-138). The sensor belongs to
the robot, not to the run, and between tasks it may still carry the
finished one's 100 - so a percentage only speaks for its run once the
run has lived under it: readings count from the first sub-100
observation, and a carry-over 100 blesses nothing.

**Consequences.** `Rest after a run` in the editor means what it now
does: a value for silent robots. The settle is deliberately not
configurable - it guards an integration quirk, not a household
preference. The three new tests pin the handover without the timer,
the settle against the late chore, and the percentage against the
stopwatch.

## D-2026-141 · Cleaning is what the household lives, not what the dock reports

**Context.** A live run told the story from the ugly side: the robot
caught under a chair, and the wife freed it before the robot itself
ever said error. Through that whole minute the room's *cleaning*
sensor told the household `idle` — twice wrongly. At the start it
read `idle` while the robot was already crawling off its dock,
because the sensor only trusted the vacuum state `cleaning` ("the
preparation belongs to the cleaning" — the user's words); mid-run a
stopped blink of `idle` away from the dock ended the whole run, and
the room stood as done though its robot was still under the chair.
The forensics over the coordinator log dug up a second wound: the
preparation window (D-2026-94) still quoted the pre-rename key
`faellig` in its verdicts after the German→English sweep renamed the
dict field to `due` — every tick inside a lead threw a `KeyError`
that the house guard swallowed, invisible in the UI, silently
starving that tick's remaining verdicts.

**Decision.** The room's sensor follows the household's view, not the
device's: `preparing` while the preparation window asks the household
to clear the way, `cleaning` from the dispatch — the robot leaving
its dock belongs to the run rather than preceding it — `paused`
while its robot stands still mid-run (D-2026-97), `idle` only once
the run has ended. And a robot stopped away from its dock is not
necessarily an ended run: an `idle` or `error` blink after it had
begun cleaning earns a second, unchanged look — one observation is a
stumble, the second is an ending — and the moment the robot moves
again the stumble is forgiven outright, stopwatch, lane and retry
untouched. `docked` still ends with its first word (the robot is
visibly home) and `unavailable` with its only one; the hand that
paused a run (D-2026-116) is remembered across the extra look, so a
hand-stopped run is still given up rather than retried.

**Consequences.** A genuinely ended run is now noticed one tick
(at most a minute) later, and only away from the dock — the price of
not burying a freed robot's room. The `…_cleaning` sensor gained a
fourth state, `preparing`; automations on the old three keep working
unchanged. The lead's verdicts read `due` again, and a new test
pins that a preparation window ticks through its lead without a
single error record — a swallowed exception is still an exception.
What this round deliberately left open: the blocked-room ask still
fires only for calendar-booked rooms, while hand-queued rooms wait
silently — the user has not yet said whether that asymmetry is right.

## D-2026-142 · A blocked room asks, whoever called the robot

**Context.** D-2026-141 had ended with the one asymmetry its
forensics surfaced: a shut-off room with a `blocked_message` asked
its household to open the way - but only when a *calendar booking*
was what held the robot there. A room queued by hand
(`schedule_clean`, the dashboard button) waited out its shut door in
silence, however long the wait ran. The gate dated from D-2026-70's
"a hand-sent robot needs no ceremony" - yet the ask was never a
ceremony. It is the one message the household can act on: the
scheduler cannot open a door, whoever sent the robot can. Asked
directly, the user's word was plain: asking makes sense.

**Decision.** The blocked-room ask answers for every waiting room
alike - booked or hand-queued. Nothing else about the ask changes:
one ask per waiting episode rather than per tick, `warning` urgency,
the room's own text with `{room}`, no text no ask. Occupied rooms
still never ask - nobody wants a notification for their own presence
- and the episode still ends with the dispatch, a re-arm or taking
the room off the plan.

**Consequences.** A hand-queued room behind a shut door now behaves
like a booked one; the queue sensor was already showing it, the
message only adds the push. The editor help for *Announcement when
unreachable* now says "booked rooms and hand-queued rooms alike" and
quotes the episode, not the attempt, as the ask's rhythm. The
queue-walk test flipped its pin: the shut-off hand-queued room asks
exactly once and then waits quietly.

## D-2026-143 · The night outranks the schedule

**Context.** One night and one morning told three stories. At some
hour past midnight a held living-room cover reached the end of its
`manual_release_h` window — in the middle of the house's Sleep — and
the release moved it to its daytime position around the sleepers.
At 04:45, debugging exactly that, the hypothetical mode answered
"Ambiente" in every room but the bedroom: the theory quotes the raw
invariant (a *measurable* sleeper, no watcher), while the house's
actual night is latched (D-2026-134) — a silent sleeper is not
measurable and a glass of water is a passage, so the theory denied
the very night the house was living in. And at 08:00, wake band end
and alarm ring colliding to the second: the ring's signal trailed
the tick by moments, the band ended before the snooze had anything
to start from, and the blinds went up through the snooze.

**Decision.** While the household sleeps, no schedule moves anything:
the auto-release deadline waits out the house's Sleep and the room's
own consideration, and runs as ever from the moment they end (for
every controller alike — a deferred hand-back harms nobody, a release
at 04:00 harms everybody; a per-controller switch for this would only
let one configure the disturbance). The hypothetical mode is what
Auto would decide, and Auto's night is the *latched* one: the theory
still opens on the raw invariant but lets go only when the latch
does, so house and theory end the night together. And an armed alarm
that has not rung yet is owed a short overlap (2 minutes, not a
setting) past its wake band's end — the ring may trail the last
minute by seconds; a ring within the overlap takes the full snooze
from its onset (D-2026-117), silence hands the morning over when the
overlap runs out.

**Consequences.** Held devices now go back at the first tick after
the household wakes, never during it. The hypothetical sensor becomes
trustworthy at night — which is exactly when it gets consulted. The
alarm's overlap only exists for a wired `alarm` entity: a clock the
integration cannot see remains a clock it cannot respect.

## D-2026-144 · The household names who may hand back by night

**Context.** D-2026-143 deferred every auto-release while the house
slept, deliberately without a setting — "a deferred hand-back harms
nobody". The household disagreed on the strength of lived experience:
a thermostat quietly re-set at four is nobody's enemy, a lamp handed
back in the night at worst goes dark, and neither wakes anyone. A
blind is a different animal entirely — it moves, it is heard — and
announcements would disturb too, were they ever held. How loud a
controller's return is differs from home to home; the blanket rule
made the quiet cases wait for no reason.

**Decision.** The night's wait-out of the auto-release is now a
global per-controller choice: `night_release_controllers` lists the
controllers whose hand-held devices may still be handed back while
the house (or the room's own night) sleeps. Default: **lighting and
heating** hand back as ever; **blinds** wait for the morning. A held
device whose kind no controller claims waits too — unknown may not
mean careless.

**Consequences.** D-2026-143's "no setting" stands only for what the
list cannot express; the list itself lives in the editor's *Manual
control* card under **Return during the night**, right beside the
release window it modulates. Notifications needed no entry: they
never hold a device, so there is nothing to hand back — a message
that must stay silent is silenced by its own urgency, not here.

## D-2026-145 · A stopped robot is the household's hand, not a failure

**Context.** Pressing pause at the robot itself ended in a fight:
the integration judged the paused run a failed attempt and the retry
sent the robot out again — "it keeps starting on its own". D-2026-97
honours a robot that reports `paused`, but that is the integration's
word, not the robot's: plenty spell the hand's pause at the device as
plain `idle`, and the household's own robot was read as an error —
and D-2026-141's second, unchanged look then ended the run as a
genuine failure, exactly as the stuck-under-a-chair case demands.
The same stopped robot was thus both the hand and the machine's
confession, depending only on how its integration happens to spell a
standstill.

**Decision.** A run whose robot stops mid-run away from its dock —
`idle` or `error`, once it had begun cleaning — **is** the hand's
pause, whatever word the integration spells it: the run waits, its
clocks stand (D-2026-97's pause-time-is-not-run-time), the room's
sensor reads `paused`, and no retry, no re-dispatch and no return
order ever rides over that hand — for as long as it lasts. What
keeps failing stays failing: a dispatch the robot never moved on
(a start that took no single cleaning metre) is a failed attempt the
room is owed again, a drive-back home short of an earned clean stays
"target unreachable?", and a hand that pauses and then carries the
robot home ends the run without a retry (D-2026-116). The scheduler
no longer ends anything on a standstill: D-2026-141's second look is
retired, motion or the dock are the only endings left.

**Consequences.** The hand is honoured with every pause word every
integration has — the price is that a robot stuck in a genuine error
awaits a free hand rather than retrying itself into the same chair,
which is the calmer wrong. The `…_cleaning` sensor now says `paused`
for such a standstill too. A paused run holds its room's lane until
the household ends the plan or the robot goes home by itself — the
household stays the only one who can overrule the hand.

## D-2026-146 · One clean a day — and no order into silence

**Context.** One afternoon laid five defects bare at once. The
household queued three rooms while the robot stood powered off: every
dispatch into that silence created a run that failed on the next tick,
burning an attempt and stamping the day mark; and the retry it
scheduled died in the *same* tick, because the "booking window ended"
rule (D-2026-94) reads every room with a calendar as booked — a
hand-queued room, whose booking is by definition closed, was given up
instantly and lit `clean_failed`. The rooms stood dirty, their day
marks stolen by dispatches that never moved a wheel, and their own
evening bookings read "cleaned today". Meanwhile a whole-house pass
dispatched for one room swept the kitchen at five — and the kitchen's
seven o'clock booking dutifully sent the robot through a second time:
D-2026-116 had kept the later booking's turn precisely because the
pass was not *meant* for it, though the robot had physically been
there. Unscheduling the kitchen meanwhile did nothing at all — the
run was keyed under the room it was dispatched to, and the carried
room "had no run". Finally a persisted retry turned out to rehydrate
raw across days: yesterday's half-spent cycle could greet a fresh
booking as "attempt 3 of 3".

**Decision.** What the robot physically did is what the household
knows: a whole-house pass that cleaned has swept every room its robot
serves, and each room's day is done — one clean a day, later bookings
included (D-2026-146 amends D-2026-116; a pass that did not clean
still hands every mark back, D-2026-114). A hand's dispatch always
runs, but the plan never holds the same cleaning twice: a driving or
queued room is not re-planned by a second press. Orders are only ever
spoken to a robot that answers — against `unavailable`/`unknown` the
order waits, queue place kept, day mark untouched, nothing burns
(D-2026-146 extends D-2026-97's patience to before the dispatch). A
cycle the hand started is owed its floor's full retries regardless of
any calendar, and when those attempts run out the failed hand hands
the day mark back — the room's own booking must still get its robot.
Unscheduling a room that a whole-house pass is carrying ends that
pass (one robot is one body, the household said stop); a merely
queued room still only loses its place. And a persisted retry that
slept six hours past its due time is stale: it dissolves, attempts
and all, and the next booking starts a fresh cycle.

**Consequences.** The incident's three queued rooms would have simply
waited for the robot to come back and then run in order. The kitchen
cleaned at five sleeps through seven — the household's explicit wish;
a room genuinely dirty again is one button press away, and a hand's
press never bows to a mark. `clean_failed` now lights only for cycles
that actually ran and failed or were stopped by hand. The hand's
retry flag persists alongside the attempt counters (`clean_hand`), so
a restart does not orphan a hand's queued wish. Tests: the silent
robot is never dispatched into; a queued room gets every retry its
floor promises and hands the day back afterwards; a swept pass closes
the day for the carried rooms; unscheduling a carried room ends the
pass; yesterday's retry is stale.

## D-2026-147 · The night's handback gate reads its own tick

**Context.** A tick reads facts, resolves modes, then evaluates rules —
in that order. The auto-release of manual holds (D-2026-62) lived
*inside* the fact pass, and its night gate (D-2026-143/144: a loud
device waits for the morning instead of being handed back over
sleepers) read `house.mode` there — the mode as the *previous* tick had
resolved it. In the very tick a household fell asleep, a held blind
whose release window had run out was handed back a moment before the
night was noticed: one tick of a few seconds, but its whole point was
to not move a cover around people on their way to bed. It was the last
known one-tick staleness in the pipeline.

**Decision.** The night's wait-out is a decision the modes rule over,
not a fact feeding them, so it moves after the modes resolve: the
release pass now runs as its own step right after `_resolve_modes`, and
the night it honours is the one of this very tick. Rooms whose mode
turns with the house hand their holds back at the page turn itself
(D-2026-115) and never reach the release gate asleep; the gate governs
the rooms that keep their own word — a hand-picked Manual, a room
already tucked in — which is exactly where it always mattered.

**Consequences.** Same rule, honest clock: the tick that says Sleep also
stands guard, and the first waking tick runs the deferred release as
ever. No setting changed, nothing persisted. Tests: the tick the alarm
arms the house to Sleep keeps a Manual room's overdue blind held and
motionless, and hands it back at the disarming.

## D-2026-148 · An alarm that cannot ring is still heard

**Context.** The person's alarm clock ends the night — the editor
promises it and the whole morning gate is built on it. But phones and
Echos report their alarm to Home Assistant as a `timestamp` sensor:
the next alarm as a moment in time, never a state that turns *on*. A
configured sensor of that kind could therefore never ring in DE's
ears — the night only ever ended with the wake band, and the promise
was silently dead for the most common alarm entity there is, without
any setting or error to hint at it.

**Decision.** A moment that passes *is* a ring. When the alarm sensor
reports a parseable timestamp that has just run past, the episode
begins at the reported moment — not at the tick that happened to be
watching — and from there the familiar machinery speaks unchanged:
the snooze is respected from the alarm's own minute, a window running
out in silence was heard, and the morning proves itself long before
the band's end. Only a moment inside `snooze + overlap` minutes
speaks: a stale timestamp belongs to a night nobody is watching any
more and must not end today's, and a future one simply keeps the
alarm armed and waiting, exactly as before.

**Consequences.** Binary alarm sensors are untouched; every ring path
shares one episode store, so a phone that later shows a fresh moment
re-rings like any clock. The fix is best-effort by nature — a sensor
that jumps straight to tomorrow's alarm at the moment of ringing is
never seen ringing, and then the band ends the morning the ordinary
way. Tests: a silent timestamp sensor whose minute passed holds the
night through its snooze and releases after it; yesterday's dismissed
alarm stays silent and the band rules as ever.

## D-2026-149 · The night's watchers are classes, and waiting hands ride the wave

**Context.** Two settings had crept in around the household's sleep,
and neither spoke the household's language: `house_night_wake_min`
kept a grace-minute stopwatch for who may wake the sleeping house —
it judged a passage and an all-nighter by the same ruler and still
asked a human to tune a minute count — and `night_release_controllers`
answered "will this disturb anybody?" with a per-controller list while
a hand-held blind could still be handed back alone at four in the
morning, only *quietly*. Both tried to say one thing the house can say
itself, and both were settings nobody wanted to own.

**Decision.** Who may wake the house is the room's class alone. A
*transit* room never watches — a passage is a passage however long it
takes. A *mixed* room watches only while it is genuinely lived in,
and its promotion is exactly that proof; a player where no presence
witness exists counts the same way, and only once it has stayed as
long as presence would need. An *inhabited* room always watches. The
latch becomes a genuine latch: one honest witness and it opens; the
stopwatch is gone. And the second half — the calm release: while the
house sleeps, a room considers its night, or the house has just woken,
a due return never moves a device. The hold stands (the pin remains
visible) and the return marks itself *waiting*: it rides the next
"wave" of its kind — any command the automation itself issues to that
controller, day or night, for then the house is moving that kind
anyway and the device merely joins the movement — and where no wave
comes, the next mode page of the awake house hands it back, the wake
tick's own page excluded: the moment of waking belongs to the quiet.
The controller list dies with this rule; no kind may ride alone, so
none needs a night exemption. Silent agreement (D-2026-115, it moves
nothing), a human's `release_override` and a mode pick stay immediate
at every hour.

**Consequences.** Both settings leave the config, the editor and the
strings; a store that still carries them loads and buries them on the
next save. The Manual Override sensor's `held` attribute gains a
per-entity `waiting` flag, so a dashboard can show a pin that stands
with a return waiting on it; the wait persists with the hold and
survives a restart waiting. The auto-release horizon pays a pending
hold out no more — after the wait is marked, only the wave, a page of
the awake house, agreement or a human ends it, so a hold can stand
until morning by design. The player-as-witness now needs a streak
(where presence has no voice, the streak is the promotion's own
length) — a radio that merely started is a doorbell, not a watcher.
Tests: a due release marks waiting at night, the wake tick stays
quiet, a lamp hold rides a lamp wave in another room while the blind
waits for the blinds' own wave; a waiting hold survives a restart
without a lone move; transit never wakes, a mixed room wakes the
house only promoted and a player only when it stayed; agreement still
hands back through the night without a single move; retired keys load
and vanish from the save.

## D-2026-150 · Whoever is up lives their own room — the house sleeps on

**Context.** The collective night asked every watcher outside the
bedrooms to answer for the whole household: whoever stayed up in the
kitchen — even honestly lived-in, as D-2026-149 had just refined —
handed the entire house back to its day, and the bedrooms' blackout,
setback and quiet were torn open for one person's water glass. The
household's question was never "may the house wake?" but "may *this
room* be awake?" — and the answer to that one does not concern the
sleeping rooms at all.

**Decision.** A watcher never wakes the house; the watcher wakes
their own room. The night latches with the bedrooms and unlatches
with them — release is the last sleeper getting up, nothing else.
While the house sleeps, a room that is genuinely up (inhabited with
presence or a player; mixed only while lived in, exactly D-2026-149's
class rule; transit never; a room with someone measured in bed
sleeps, it does not watch) lives Auto's own face of the moment —
lights, warmth, the hour's calm — instead of the house's Sleep, and
follows the house back into the night the moment it gives up. The
room's hypothetical theory wakes with it, the house's theory keeps
the night it is living. Entry loosens with the same insight: the
house goes to bed with its bedrooms whether or not somebody is still
up downstairs — that somebody simply lives their room.

**Consequences.** One question fewer at the settings and one drama
less at night: a night kitchen no longer means a bright whole house,
and the morning stays the bedrooms' affair. Self-wake speaks the
mode, so every domain obeys it without new plumbing — and the calm
release (D-2026-149) carries over untouched: a woken room still
never hands its held devices back alone through the house's night.
The D-2026-149 class rule survives whole, it only lost the power to
wake the household. Tests: a promoted kitchen keeps the house asleep
while its own mode and theory wake, and follows back into the night
after demotion; a player's radio wakes its room, not the house, and
a sleep aid's never; a passage wakes not even the room; the house's
hypothetical theory quotes the night while the kitchen's wakes.

## D-2026-151 · The waiting release hands back — it does not fetch

**Context.** The calm release (D-2026-149) keeps a due hand-back waiting
while the household sleeps, then lets it ride the automation's next
wave of the same kind. Riding along, however, had been implemented as
*re-assert on release* (D-2026-82 carried over): the moment the hold
was gone, the house pushed its currently computed target onto the
device. A shutter the mother had closed by hand below its closing
ceiling (`pos_max: 50`) came home from every ride lifted to half open
— the closing demand reads as a position command, and against a fully
closed cover a position of 50 is an opening. Living-room fireplace,
07:06 in the dark, and again at every reload: the hand-back itself was
the lone errand the wait existed to prevent, dressed up as riding
along.

**Decision.** Travel limits stay hard bounds on every commanded
position (D-2026-84 unchallenged) — closing is a policy and the policy
keeps its full voice: the dusk tick closes a clamped window to its
ceiling even where a hand left the cover deeper. What changes is the
hand-back: a *quiet* release — the calm release finally riding a wave —
dissolves the hold and arms nothing. The device returns to the
automation exactly where the hand left it; the next plan moves it. A
re-assert at release would be the release's own movement, not the
household's.

**Consequences.** The daytime hand-back (awake house: due auto-release,
empty room, a clear-override word) keeps D-2026-82's eager re-assert —
in daylight the return into the flow is seen and wanted; only the
night's quiet version is silent. A hand that left a cover open under a
closing demand keeps it open until the next decision change — the wait
trades that one inconsistency for the household's sleep, exactly as
D-2026-149 always intended; the morning finds every room where the
plan puts it. Tests: a waiting shutter below its ceiling rides the
blinds wave home without a sound and stays at zero through the rest of
the night; the risen sun — the next plan — opens it again; the waiting
lamp and the restart-surviving wait keep their D-2026-149 verdicts.

## D-2026-152 · A return may make no more noise than it must

**Context.** The calm release (D-2026-149) hushed every return at
night — and hushed it across the board. A valve hand-turned down for
a fireplace evening left the living room freezing the whole night:
the return waited for a wave that a mild night never sends, and the
room cooled until morning, because the valve's soft click had been
treated like a blind's grind. A lamp switched off by hand waited for
the morning too, though a lamp at *off* makes no sound at four
o'clock. Meanwhile the retired per-controller night list
(D-2026-144) had at least let the valve go — the hush had traded a
real ability away. The household's actual rule, spoken by its owner:
*as little noise as possible — unless something matters more, like a
warm bedroom.*

**Decision.** The hush is classified per device, not per domain.
Every kind knows its class: lamps are **silent** — they always go
back, a lamp at its target makes no noise; valves are **quiet** —
they go back wherever the room keeps no night (a measured sleeper, a
room tucked in, an inhabited room in the sleeping house *keeps* the
night); blinds, cleaners, media and any unknown kind are **loud** —
they wait for their kind's wave or an awake page exactly as
D-2026-149 says. The device sheet may name another class per device —
a silent-blind motor, a relay-clicking valve. And room health never
sleeps: a room under the global **night floor** (default 16 °C — the
mould line from the energy consultations; old buildings may raise it)
fetches its waiting valve back on its own, *provided* the heat ladder
truly wants to warm it — a fetch that only lets a valve click
without warming is not worth a fetch. The whole rule is one switch:
*Quiet return by night* off returns every device at its due moment,
day and night — D-2026-149's quiet is a choice, never a trap. A
waiting hold is re-asked every tick while the night lasts (a room
that stops keeping its night, or cools under the floor, collects its
valves without a wave); an awake house still fetches waiting holds by
wave and page alone (D-2026-149 intact).

**Consequences.** The fireplace evening warms up again: the due valve
returns through the night in lived rooms at once, and in the
bedroom as soon as the room turns cold — mild nights hear nothing.
The health exception is a heating one, and it only ever touches holds
already due (empty, page, hour): a hand that has not yet forfeited
the device keeps it (D-2026-32 stands), and whoever turns the heat
down while going to bed in that same room is not woken by a valve —
morning hands it back. The fetch exposed a real bug: heating's
release forgot its applied-preset stamp, and the anti-thrash gate
then swallowed the very re-assert the release exists for — a
released valve whose preset word had not changed stayed hand-set.
The stamp now belongs to the release; only the quiet hand-back
(D-2026-151) keeps it, its device waits for the next plan anyway.
Tests: the lamp and a declared-silent blind go back through the
night without a wave, a declared-loud lamp waits like a blind yet
agreement still ends its hand; the valve returns at night in a mixed
room and not in a bedroom whose ladder would not heat above a raised
night floor; the cold bedroom fetches its valve and heats; with the
switch off even a blind comes back alone at night.

## D-2026-153 · Perception is unconditional, action is a choice

**Context.** The opt-out world (D-2026-74) hands every entity in a
room to that room — but only into the roles its armed domains consume.
A hallway running cleaning and notifications therefore knew when it
was walked through, yet its motion sensor's brightness channel stayed
invisible to the house, because no lamp or blind was armed there; a
shading-only room perceived nothing at all. Temperature was worse: a
room's temperature came from a thermostat's reported reading alone, so
a house without radiator valves — no lamps clamped yet, no TRVs bought,
only the Alexa thermometers standing about — kept every room's
temperature fact `unknown`, and the night floor (D-2026-152) could
never have anything to probe. The owner's question while planning
room dashboards from the fact entities: pure sensor readings are
always interesting — what *is* in a room should reach the world model
and its reports wherever a controller was armed for it.

**Decision.** Roles divide into perception and action. Fact roles —
presence, illuminance, and the new **temperature** — join their room
wherever the sensor lives, whatever the room's domain switches say;
actor roles (lamps, blinds, valves, speakers, the robot) stay
domain-gated, because what the house may *move* remains a decision the
owner armed. A room's temperature now has two sources in a clear rank:
a thermostat the heating answers for outranks everything, else the
median of the room's own temperature sensors becomes the fact — the
same number the diagnostics sensor, the rules and the night floor's
probe read. The impostors stay out twice over: entities the registry
filed under a settings or diagnostic category (a motion sensor's
self-reported chip temperature, a router's CPU) never pose as the
room's facts, and *no role* on the device sheet still outranks even
unconditional perception (D-2026-132 carries over — what the owner
excluded stays excluded).

**Consequences.** Every configured room reports its full set of facts
wherever sensors exist: dashboards and rules speak the integration's
own facts instead of bare sensor ids, and the planned
dynamic-environment-card finds its whole foundation there. Perception
is not inert, and the decision says so openly: a shading-only room
that now perceives presence hands back held devices when it empties —
the behaviour the docs always promised for empty rooms; the household
accepted it as what should already happen, and the calm release
(D-2026-149/152) keeps any resulting movement out of the night. A
valveless house finally knows its room temperatures — thermometers
feed the facts today and any later heat demand. Tests: a room armed
with nothing but its blinds perceives motion, brightness and a bare
thermometer; the categorised chip reading and a *no role* thermometer
stay out; where a valve reports, the valve's number outranks the
wall's.

## D-2026-154 · Groups follow the room, not the armament

**Context.** D-2026-125 said a room's groups follow its configuration,
and the code read that as *following its controllers*: lamps counted
only in rooms with lighting armed, covers only with shading armed. Once
perception became unconditional (D-2026-153) and room dashboards began
to build on the fact entities, the seam showed: a room whose lighting
waits to be clamped — or whose owner never armed one — shows its
presence, brightness and temperature on the dashboard, yet offers no
grip on the lamps that are physically there, because a domain switch
was off. But a group was never a controller. It is an ordinary helper
whose whole job is to give cards a handle — the same report side that
facts live on.

**Decision.** Group membership follows the room, not the armament.
Auto-discovery now records the devices its controllers left unclaimed
— the room's lamps and covers, minus opt-outs, retired facts, entities
the owner moved to another role, and hardware self-reports — in a
**dashboard view** beside the role view, and the group sync merges both
views into one membership. The domain switches stay the line for
*action*: a room without lighting gets a lamp group and no lighting
controller, so nothing there is driven and a hand on one of its lamps
starts no hold. Withholding by name still outranks everything: an
opt-out or a *no role* fact joins no group, and a room whose master
switch is off (D-2026-77) still retires its groups entirely.

**Consequences.** Every room presents whatever lamps and blinds it
physically has — the aggregates count them too — and room dashboards
(D-2026-125, planned card) can start from the groups today, before a
single controller is armed. The new view is read by the group sync and
by nothing else: controllers keep reading the role view, so the old
boundary between knowing a lamp and driving one survives the merge
exactly where it was. Tests: a room armed with nothing but cleaning
blooms its lamp group around two unclaimed lamps while its opted-out
cover and its retired lamp stay out, and the house still controls
nothing in that room.

## D-2026-155 · A configured device is the room's, and floors group too

**Context.** D-2026-154 opened the groups to unarmed domains, and the
live house immediately showed the remaining half of the seam: the
lamps were configured for their rooms in the editor — four wall and
ceiling lamps under Hallway alone — yet no group bloomed, because the
dashboard view reads Home Assistant's *registry areas* and those lamp
entities were never placed into one (bought, configured, awaiting the
day they get clamped). The owner's picture of a room is the editor,
not the registry; if the editor says a lamp belongs to a room, the
room's group must show it. Meanwhile the house spans storeys, and the
dashboard's natural grip between "room" and "whole house" was missing:
floors had cleaning (D-2026-94) but no group.

**Decision.** Group membership gains a third source beside the role
view and the registry-found dashboard view: whatever the **owner
configured for the room** — entity-sheet decisions and zone lamps —
counts as the room's device, even when Home Assistant knows no area
for it and the entity has no state yet (D-2026-155). The named
withholdings still filter it: opt-outs, *no role* facts and devices
moved to another role stay out; a configured device that is not yet
clamped honestly renders its group unavailable until it appears.
Membership is for **activated rooms only** — a room whose master
switch is off (D-2026-77) builds nothing anywhere, and its groups
retire. Above the rooms, **floors get their own aggregates**: every
floor carrying live rooms contributes one group per kind, union of its
rooms' members, titled by the floor's registry name ("Erdgeschoss
Rollos"). A floor group is skipped when its title would duplicate a
room's — attribution elsewhere rides titles (D-2026-125), so one name
is spoken once.

**Consequences.** The Hallway's four configured lamps bloom a group
today, before a single one is clamped, and the planned card finds
storey handles beside the room ones. Nothing about action moved: the
floor group drives no more than the room group did, and the master
switch stays the room's full silence. Tests: a configured lamp and
cover with no registry area join their room's groups while the
opt-out cover stays out; two storeys group their rooms' lamps and
blinds under the floors' names while the floorless and the empty stay
unmentioned and the house aggregates keep their exact set.

## D-2026-156 · A group arrives with its device, not on the next reload

**Context.** D-2026-154/155 let a room's group follow whatever devices
the room holds, and the tests set the devices up before the house — a
luxury the real house never grants. Boot is a race: Home Assistant
brings up its integrations in no promised order, and MQTT lamps report
their first state only after Dynamic Environment has already set up.
Auto-discovery is built for exactly this (D-2026-75 listens for a
first state and re-shapes its views on the next tick), but the group
sync ran once, at entry setup, before the lamps existed. The rooms
whose lamps the owner had *configured* grouped fine; the rooms whose
lamps live in a device area — the whole rest of the house — stayed
groupless until the next reload, and the editor, which reads the
registries live, cheerfully listed three lamps the group builder had
never seen. The owner's verdict: turning the controller on to make a
group appear is backwards.

**Decision.** The group sync follows the house on the same heartbeat
as discovery. Whenever the registries move — an entity added, an
entity placed, a **device** moved into a room (device-area membership
now wakes discovery too, closing the blind spot for the common case),
an area or floor changed — the debounced tick re-shapes the auto views
and then re-runs the group sync beside them. The sync is idempotent:
unchanged groups are left untouched, a group is created the moment its
first member appears and retired the moment its last leaves, and every
failure is swallowed as befits dashboard sugar. No new setting; a
group that tracks its room is never a surprise the owner has to arm.

**Consequences.** A lamp that joins late gets its group seconds after
it joins, and one moved out of the room retires its group seconds
later — no reload, no controller switch, matching what the editor
shows in the same breath. The device-registry listener means the usual
housekeeping (assigning a lamp's device to its room) is enough on its
own. Group churn is bounded: the extra sync rides an already-debounced
tick and only the registries changing can start it. Tests: a lamp
whose state and room appear only after setup blooms its room's group
on the next tick, and is swept away again when it leaves the room.

## D-2026-157 · The emptied room speaks; the night finishes a downward hand

**Context.** The calm release (D-2026-149/151/152) kept a due return
from moving a device alone — for blinds that made it fully silent: a
hand that stopped a blind halfway down in the sleeping house was handed
back unheard, the cover stood open all night, and the household
noticed it could not trust the house with its own economy. A closed
blind is insulation, and the night is the cold hour. The household's
verdict came in three parts: the bedrooms keep the calm exactly as it
is — the hush exists for their sleep. Everywhere else, the moment the
room *empties*, the release should still happen — whoever left a blind
half-closed could have closed it by hand and trusted the house
instead. And a room without presence sensorry, whose emptiness is
never seen, should be trusted to the house too: there the night may
finish what the hand began.

**Decision.** Two exceptions to the night's hush, and the gate they
pass through is the existing one — a room that *keeps its night*
(measured sleepers, its own night, an inhabited room in a sleeping
house, D-2026-152) keeps the calm untouched. *The emptied room
speaks:* presence having seen the room empty releases its confirmed
shading holds as an ordinary hour does — no silence, no waiting —
the room's emptiness is presence's own proof that nobody there is to
be woken. *The night finishes a downward hand:* where a hold falls
due in a room whose emptiness nobody measures, and the hand was seen
closing its cover, the house asks the night's own oracle — the verdict
the blackout pass and the agreement probe already share (D-2026-115) —
and when the night wants the cover closed and the cover stands more
open than the night position, the release speaks: the cover returns
to the house and the night's own pass closes it together with all the
others, so the completion is never a lone errand. The hand's direction
comes from the cover's own reports (number first, direction word
while travelling) and is stored beside the hold (D-2026-53's store
carries it across restarts). Three rules bind both exceptions: the
night **never opens** — a finishing hand travels down only, and a hand
that closed deeper than the night's own position stands untouched;
**never over an open window** — the vent owns the covers (D-2026-37);
**never on an unseen or upward hand** — a hand pulled up wanted
exactly that, and a restored hand without a saved direction is nobody's
permission (unknown may not mean careless). No new setting: a closed
blind is never colder than an open one, so no sensor gates the rule.

**Consequences.** Daylight behaviour is untouched — an awake release
already re-asserted in both directions (D-2026-82). The upward hand
survives the night until the morning plan, exactly as before, and the
quiet wave-riding hand-back (D-2026-151) stays the lot for everything
the two rules do not release. Direction is one set stored beside the
holds; stores written before this decision name no direction, and old
stores simply leave hands standing. The living-room blind that someone
"just pulled down a bit" now closes itself with the night it was left
for, while the bedroom's careful position stays precisely where the
hand put it. Tests: an emptied room closes its blind with the night;
an emptied bedroom keeps quiet; the night finishes a downward hand in
a sensorless room and travels to the night position, never beyond it;
an upward hand outlives the night; a deeper hand is never opened; an
open window stops the completion; the direction survives the restart.

## D-2026-158 · The winter sun heats — the shade path answers to the heat

**Context.** The sun path shaded whatever the sector and the lux
demanded, all year round. In winter that is economically backwards:
a room that is heating pays for every closed blind, because the sun
through the glass is free warmth and the shading stands right in
front of it. The household named both sides: in summer shading is
right, in winter the light should come in — and it also named the
human side, the low winter sun that floods a bright cold room and
blinds the person standing in it. Warmth, comfort and sight must not
be argued with a calendar, and no new setting may be needed for any
of it.

**Decision.** One economy gate in the sun path's demand, decided by
three facts the house already measures. *The room must want heat* —
only rooms with the heating domain have an economy to protect; a room
without it shades as ever. *The weather entity's outdoor temperature
is the season sensor* — below the heating-season line the house counts
as winter, and a house without the witness knows no winter and shades
as today (unknown may not mean carelessly baking a summer room). *The
room itself must not have overheated* — the heating ladder knows its
target, and a room that has climbed past the overheat margin earns
nothing more from sun: the summer path returns inside the winter day,
and this is also the self-regulation — shade, room cools, valve opens,
shading stands down again. When the gate says *the sun is money*, the
closing demand is zeroed: the sun path's own anti-thrash memory
releases what it closed itself, so the blinds rise for the free heat.
Two exceptions outrank the economy. **Glare:** low sun (at eye level
by elevation, not by lux — the sun's own height separates blinding
from mere brightness) on a sunny hit into an *occupied* room shades
normally, and it is sector-local for free: the window the sun hits is
the window that blinds, the rest of the house keeps heating; when the
person leaves, the economy lets the blind rise again — blinding needs
a witness. **Overheat** (above) simply lets the ordinary path run.
Daylight falls out as a byproduct: the bright winter living room stops
turning into a cave at the first 900 lx. Untouched stand the night
rhythm and blackout, the vent guard, Manual, rules and holds — and
D-2026-157 still closes the room's blinds when the night itself comes:
*let it in by day, shut it in by night* is one doctrine in two
decisions.

**Consequences.** Three code constants (season line 15 °C, overheat
margin 0.5 K, glare line 30°), no settings, no new sensors, no
calendar. The weather entity becomes load-bearing for shading economy
— a house without one keeps exactly yesterday's behaviour. Rooms with
blinds but no window sectors cannot localise glare and therefore never
get the glare exception — economy alone applies there, honest rather
than guessed. The agreement probe shares the gate through the shared
target computation, so a hand that left a winter blind shaded stands
(want 0 disagrees), and one that left it open agrees unseen. Tests:
the same low sun shades at 22 °C outdoors and heats at 5 °C; an
occupied room is shielded from the blinding winter sun and releases it
when the person leaves; an overheated room shades in January; a sky
without a temperature shades as ever; the diagnostics keep reporting
the hit honestly with the winter wish zeroed.

## D-2026-159 · A queue is one journey

**Context.** The household heard the robot come home after every
single room. The scheduler's lane is strict — one room, one order, one
run — and every per-room `clean_area` order is a *mission* to the
robot: it drives back, empties the dust bin, washes the mop, and only
then hears the next order. Several bookings open at the same time thus
became several errands with a dock chore between every two rooms, each
one noise the doctrine (D-2026-152) counts and nobody asked for. The
robot itself offers the answer: `vacuum.clean_area` accepts a *list*
of areas and walks them one after the other, docking once at the end.

**Decision.** Every room of this very robot that is ready on the
current tick rides the dispatching order. Ready means what it always
meant — booked (or hand-sent), unoccupied, reachable, its day not
done — and riding changes nothing about it: the batched rooms are
marked for the day at the dispatch like the primary (D-2026-85), they
are restored from their collateral together with it when the journey
fails (D-2026-114), their sensors report `cleaning` while the journey
runs, and a stopped journey hands the not-yet-cleaned rooms their turn
back. Two conditions guard the ceremony: a room whose household was
promised a preparation announcement travels on its own announced turn
— the announcement promised *this room's* journey — while a hand's
room, which needs no ceremony (D-2026-70), always rides along. Only
first attempts join, so a retry keeps its own bookkeeping, and only
rooms with a per-room mapping, so no order is ever rejected. A
whole-house robot keeps whole-house runs — the batching is precisely
the per-room mode learning that a queue is not a row of errands.

**Consequences.** A booked evening is one journey with one dock chore,
not one per room; the lane, the rest windows and the day marks are
untouched. The `…_cleaning_queue` sensor keeps ranking rooms
individually — the plan is honest even though the robot travels once.
The action log says *rooms kitchen, living_room*, and each riding room
notes that it rides. Tests: two open bookings produce one
`clean_area` carrying both areas and one run; the honest end (the
robot's own 100 %) marks both rooms and no second journey starts; the
old per-room tests stand, so an alone-ready room still travels alone.

## D-2026-160 · A partly cloudy sky is the room's own witness

**Context.** D-2026-50 hedged: a `partlycloudy` sky is the weather's
maybe, and a maybe plus a room no sensor measures is no evidence of
sun — such rooms shade on a plain `sunny` report only. The household
named the everyday case the hedge was drawn too small: a room whose
sun keeps breaking through the clouds is a sunny room most of the
day, and its blinds stayed up through it. The lux path never had the
problem — `partlycloudy` is sun-friendly there — so the complaint
lands exactly on the rooms without an illuminance sensor, and the fix
must not quietly re-draw D-2026-50 for the houses that chose the hedge
knowingly.

**Decision.** The room decides: ``shade_partlycloudy``, an opt-in per
area, default off — the hedge stands until the room lifts it. A lifted
room lets the hedged sky bear witness *at the hedged strength*: the
no-lux pass keeps its half demand (D-2026-54), so an unmeasured room
still shades moderately, never fully, and an opted-in room with
measurements changes nothing at all, because its witness was never the
sky alone. The knob is a room setting, not a house or floor one:
shading is a window's business (D-2026-78's sectors, D-2026-89's
rhythm), floors are the robot's, and a house with both measured and
unmeasured rooms gets exactly the per-room honesty its sensors have —
one global switch would force the hedge open where a family sleeps.
A grey sky stays no witness either way, and the anti-thrash settle
(D-2026-58) keeps a passing cloud from lifting what the hedged sun
closed.

**Consequences.** One area boolean, one editor checkbox under the
shading help, no new states in diagnostics beyond the existing sun
verdicts. Houses that never touch it behave exactly as yesterday,
tests included. Tests: an opted-in room with no lux shades on
`partlycloudy` at the hedged position, holds through a passing cloud,
and opens again under a grey sky that stays; the D-2026-50 test still
proves the hedge stands for every other room.

## D-2026-161 · Winter softens the shade, it does not cancel it

**Context.** D-2026-158 sent the sun path entirely out of the winter
day: where the room wanted heat, every hit's demand was zeroed — the
free warmth stood right in front of the blind. The first live winter
days showed the choice was drawn too black: yes, the blinds stayed up
and the sun warmed the room — and no, nobody had asked for a bright
February noon to be *fully* open. The household asked for the middle
path: shading in winter again, just not as eagerly as in summer.

**Decision.** The winter gate stays exactly as it is — same three
facts (heating domain, outdoor temperature under the season line, room
under its target plus margin), same two exceptions (blinding low sun
in an occupied room and an overheated room shade at full summer
strength). What changes is what the gate *does*: instead of silencing
the demand it **attenuates** it — a hit's closing demand keeps half
its summer value (one constant, no new setting). The room still earns
its warmth, most of the glass still lets it in, and a glaring winter
noon gets its shade — half as deep. The softened demand rides every
path the full demand rode: the anti-thrash memory releases toward the
softened position rather than fully open, the agreement probe compares
hands against it, and the diagnostics report the softened wish
honestly (`want: 20` where the summer scene wants 40).

**Consequences.** Rooms in heating season now shade mildly where
D-2026-158 left them open — the warmth given up is half a blind, not
a whole one; houses without the weather witness and rooms without the
heating domain are untouched, as before. The glare exception is
unchanged and remains the full-strength shade it always was: blinding
is never softened, only the economy's share is. Tests: the same bright
low sun closes a summer room to full demand and a winter one to half;
the blinded occupied room still shades fully and, when the person
leaves, settles to the softened half instead of flying open; the
overheated room and the witnessless house keep their full shading.

## D-2026-162 · A save never re-travels the night's idle open

**Context.** Saving in the editor moved the living room blinds although
nothing had been edited — fully open they came down a bit, half down
they flew fully up and back; the household could toggle them with
clicks, and a blind let down by hand rose on the next save. A plain
Home Assistant restart, which never arms the save's re-assert pass,
set everything correctly, and neither the sun path's nor the night's
own decisions were wrong anywhere. The culprit was that pass itself
(D-2026-99): every save makes the household *show* what the
configuration wants now, and the blackout re-positions even its latched
decisions. By day the blackout's latched decision is *open* — so the
re-assert re-travelled the night's open command over whatever stood
under the latch: the shade the sun path was holding answered in the
same tick (the pair read as a toggle — the shutter executed the open,
and the sun's answer was swallowed by dedup against the position still
reported), and a position the hand had left simply went up.

**Decision.** The re-assert round belongs to the blackout's *close*
decisions: a freshly saved night position re-positions a blind the
dark already holds — that is what a save wants to show, and D-2026-99
keeps it. Its *open* baseline is never re-travelled: while the latch
agrees, the cover's place is no longer the night's business, and
whatever stands there is somebody else's word — the sun path's live
shade, which owns the cover until the sky releases it, or a position
the hand left, the same respect D-2026-58 grants at boot that a save
must not erase. Genuine transitions are untouched: a morning opening
that is due, a latch that no longer matches its triggers, and the
boot-time baseline all still command, and the sun path keeps
re-asserting its own target — a fully open cover whose room wants
shade still shades on save.

**Consequences.** Saving an unchanged configuration moves nothing:
covers already where the house wants them stay silent, shades and hand
positions stand. The save keeps its full effect on genuine changes —
closes re-position, the sun path asserts its shade, boot still opens
the baseline. No new setting, no new state: one gate condition, in
both blackout paths (the room's blinds rhythm and the per-opening
schedule). Tests: a room shaded by a hedged sky (D-2026-160) survives
two unchanged editor saves with no open or fully-open command ever
reaching the shaded blind and no command at all reaching a blinds-role
blind standing half-down by hand; the existing D-2026-99 test keeps
pinning that a saved night position re-travels its close.

## D-2026-163 · A window may carry its own sun witness

**Context.** Whether the sun shines *now, on this window* was answered
by two stand-ins: one sky report for the whole house — a witness with
a lag, which is why D-2026-50 made an unmeasured room shade only
hedged and D-2026-160 allowed the hedge to be lifted per room — and
the room's indoor illuminance, which is a dimmer, not a witness, and
a fickle one: it darkens *because* the blind lowered, and lamps and
legacy helpers can feed it whatever they like. What shading actually
hangs on is whether light falls onto the facade — and that is exactly
what a vertical outdoor brightness sensor measures: direct sun reads
over 20 000 lx even low, an overcast day stays under 10 000 even at
noon, and the sensor on the wall sees its own side of the sky.

**Decision.** An opening may name a ``sun_sensor`` — an outdoor
illuminance entity mounted facing the window's direction. While it
reports a readable value, that value alone answers the hit question
for the window, overruling the sky report in both directions: at or
above a direct-sun line (one constant, 10 000 lx, no new setting) it
witnesses the shade at full depth — no sky hedge applies, and the
room's dimmer does not cap it either, because a measured hit is no
guess and a witness that fades with what it justifies is no witness;
below the line the window does not shade, even when the forecast
claims sun — and such a veto releases through the anti-thrash settle
like any passing cloud, so no single reading yanks a blind up alone.
Without a readable value (no sensor, unknown, unavailable) the sky
path decides exactly as before, D-2026-160's opt-in included. The
geometry stays the precondition: a sensor never shades a window the
sun merely passed yesterday.

**Consequences.** Facade sensors become a worthwhile, honest
investment per house side, and rooms that carry one shade at full
configured depth under skies the hedged path only half-trusts — the
opt-in checkbox simply stops mattering there. Diagnostics keep
speaking per-window ``hit``; the winter economy (D-2026-161) still
attenuates measured hits, and glare, vent and blackout precedence are
untouched. Tests: a lit wall shades at full depth under a grey sky
and vetoes a lying ``sunny`` — with the settle before the release;
without a value the old hedge path stands; the witness survives the
config round trip.

## D-2026-164 · A blossom adopts what the house measures just now

**Context.** Tuning comfort ranges works best from live numbers:
"this bright, and no brighter" is a lux bound that equals what the
sensor reads at the moment of deciding, and a blind left at a
position that felt right *is* a proven shading depth. Reading a value
off another card and typing it in is a chore, and by the time the
save happens the reading was yesterday's.

**Decision.** Number fields whose value the house measures right now
grow a small flower beside the input. Clicking it writes the live
reading into the field — in the field's own counting (mirrored
percents and unit-converted temperatures stay as they are shown) —
and lets the field's own change handler store it: units, mirroring
and dirty-marking run through the very code a typed number takes, so
no second persistence path exists. Blossoms bloom where there is a
witness: the lighting and shading brightness bounds read the room's
illuminance sensors (median), the shading and night position bounds
and each window's shading depth read a blind's reported position —
the window's own cover, or the room's first one — in its configured
counting direction, and the comfort temperature reads the room's
thermometers and valve reports (median). Where no sensor can be
read, no flower is rendered: a dead button is noise.

**Consequences.** The editor gains one shared helper and no new
configuration surface; an adopted value is an ordinary typed value —
it sits in the field, reviewable before saving, revertible like any
edit. The panel check pins both blossoms and their stored results,
and pins that a witness-less room renders plain.

## D-2026-165 · The adoption flower becomes a periwinkle, and blooms everywhere

**Context.** D-2026-164 shipped the adoption button as a generic MDI
blossom on a first trio of bound groups. The wish came back twice:
make it a real periwinkle, and put one at *every* field
where a device value can be taken. A survey agreed — the house already
measures far more of what the editor asks for: each window's own
ventilation pin and travel limits, the lamp caps, floor and ducking
level, the announcement volume, every rule condition's value, and the
two sun dialogs, which could offer the sun's own height and place.

**Decision.** The button draws its own glyph: an inline SVG — five
flat petals in the periwinkle's pinwheel and a soft heart, in
`currentColor` — so it matches every HA theme and no icon pack, and
ages with the panel's other hand-drawn parts like the compass. It
blooms wherever a field can read a live number: the room bounds read
the room's median light sensor, lamp brightness, speaker volume,
thermometers and valves, or the first blind's reported position; all
four position fields of an opening read that opening's own cover in
its configured counting direction; a rule condition's value field
reads exactly the entity the row itself picked — its state, or the
named attribute — numbers only, so no key-to-witness mapping table is
needed and state words stay a typed choice; the elevation dialog
adopts the sun's current height into either limit and the azimuth
dialog grew a "where the sun sits" chip that turns the facade to the
sun's current bearing, snapped to the dial's own five-degree steps.
One gate rules everywhere: the value must be readable just now, or no
button is rendered — the no-noise doctrine (D-2026-152) forbids dead
controls. Adopted values still travel the field's own change handler,
so units, mirroring and dirty-marking stay single-sourced.

**Consequences.** Tuning any comfort number, rule threshold or sun
window starts from a live reading instead of a guess, and the flower
doubles as a tiny witness display: its absence answers "this room
measures nothing here". The panel check pins the glyph's shape, four
blossoms per window sheet, the adopted values through the real change
handlers (position, brightness, lux, volume, condition attribute),
both sun dialogs end to end, and the silence of witness-less fields.
The render shim learned that class attributes and className are one
thing — as they are in every real DOM.

## D-2026-166 · The eyedropper, and the room answers for itself

**Context.** Two follow-ups to the adoption button (D-2026-164,
D-2026-165) came from the household. First the glyph: the hand-drawn
periwinkle is charming, but the household asked for MDI's
``eyedropper`` — Home Assistant's own "take the value that is right
here" icon, which every HA user reads correctly without a tooltip
first. Then the reach: the household reported the shading-start,
shading-full and comfort-temperature fields — and the lighting
brightness settings in general — as still having no adoption button.
The fields were in fact wired, but
a field goes silent whenever the catalogue's sensors for the room
report nothing right now — and many households name their sensors
only to the integration, whose per-area *diagnostic sensors*
(``sensor.dynamic_environment_<area>_lux`` / ``_temperature``,
entity-id-anchored since D-2026-06) already speak exactly the number
the controllers act on.

**Decision.** The adoption button wears ``mdi:eyedropper`` (one shared
``grabIcon()`` helper, the hand-drawn glyph retires). And where the
room's own named sensors stay silent, the room answers for itself:
brightness and shading bounds fall back to the area's lux diagnostic,
the comfort temperature to its temperature diagnostic. A diagnostic
that also reports nothing leaves the field silent — there is honestly
no value to take, and HA reports lamp brightness only while a lamp
shines, so dim bounds show their eyedropper only while some lamp in
the room is lit.

**Consequences.** The button is instantly legible without learning a
household glyph, and every room the integration can measure already
offers adoption — even rooms whose thermometers and light sensors
are configured inside the integration rather than in Home Assistant's
area registry. The fallback reads states by the anchored technical
entity id, stable by design (D-2026-06); a renamed room's display
name never moves it. Tests: the glyph is pinned as the eyedropper
icon, and a witness-less room gains exactly the two diagnostic
eyedroppers when its diagnostics begin to speak.

## D-2026-167 · The eyedropper is always shown, dormant when there is nothing to take

**Context.** D-2026-164 and D-2026-166 followed the no-crach doctrine
(D-2026-152) to its literal end: no readable value right now, no
adoption button. The household read that as the opposite of its
intent — a room whose lamp happens to be off, or whose light sensor
is dark, simply had *no button*, and "the field cannot adopt a value
at this moment" was indistinguishable from "the editor forgot this
field". The family had to re-learn, field by field and visit by
visit, where the feature lives.

**Decision.** Measured fields always render their eyedropper. When
the getter finds no value at render time the button is only *dormant*
— native `disabled` (so no click can reach it), greyed, and carrying
an explanatory tooltip ("Nothing is measured here just now") instead
of the adoption one. Which fields are measured at all stays the
existing single decision (the names in `_liveForBound`, plus every
window position field, every condition value field, and the sun
dialogs); what changed is only that a measured field never loses its
button. The enabled state is a snapshot of the moment the editor
rendered the row — the editor is a configuration surface, not a live
dashboard — and refreshes on the next render (reopening a sheet,
saving, navigating). Non-measured fields (durations, counts, deltas,
fractions) keep no button; that silence is meaningful, not missing.

**Consequences.** Discoverability beats minimalism at this one spot:
a dormant button is a labelled "nothing to take now", which the
household read as clearer than an empty gap. The doctrine survives
where it was aimed — no *enabled* button that does nothing; a
disabled control that explains itself is information, not noise.
Because a disabled native button cannot be clicked, the click-time
null guard stays as a second belt for a value that vanishes between
render and click. The panel check pins both states: witnessless
rooms, lamp-less bounds, unreadable condition leaves and sun-less
dialogs all show a dormant eyedropper, while rooms with a reading
still adopt.

## D-2026-168 · Percent everywhere the house counts in percent

**Context.** Two related rough edges from the household. First, the
pass-through brightness bound asked for "0.9" — a factor nobody
reads at a glance and everyone mistypes, while every sibling field
(dim floor, dim cap, night cap, duck) speaks plain percent: "why not
just enter a percentage?" Second, the lighting controller still had
two fields without an adoption eyedropper even though the lamps
report both numbers right now: the sleeping-room brightness floor is
an absolute lamp percentage, and the ambient-light distance is
exactly what separates the room's main lamps from its indirect ones
at this moment.

**Decision.** A bound spec may declare itself a *fraction bound*
(``pct``): the stored canon stays the factor 0..1 the engine
multiplies with — no migration, no rename, existing configurations
are untouched — but every surface converts at its edge, the
established D-2026-101 pattern (store one canon, show the household's
language). The editor's frame (default, range, step, unit) arrives
converted from the backend and only the typed and stored figures
travel through the field's display transform; the number entity
shows, takes and clamps in percent likewise. And the two remaining
lamp fields get their eyedroppers: the sleeping-room floor adopts
the room's current lamp brightness like the other lamp bounds, and
the ambient distance adopts the median main lamp over the median
indirect lamp — main and indirect being the room's own lamp-type
assignments. A room whose two lamp groups do not both shine has no
distance to show: dormant button (D-2026-167). The pass-through
brightness adopts the lamps' current brightness likewise — the
household tunes it by walking through dimmed rooms until it feels
right, then wants to keep exactly that level (stored as the factor,
shown in percent).

**Consequences.** One lighting bound now reads 90 % where the config
file still says 0.9 — the two dialects are documented at both ends
(spec comment, number entity). Every brightness number the lighting
controller asks for can be adopted from the lamps, no typed guessing
left. Tests: the number entity's percent round trip (90 shown, typed
35 stores 0.35) and panel pins for the adopted sleeping-floor
brightness, the adopted lamp distance, the adopted pass-through
level (a shining ceiling lands as its factor) and the percent
field's frame and storage.

## D-2026-169 · Sky and brightness are separate questions

**Context.** The household adopted a weather.com entity: its sky
report matches the actual location better than met.no's ever did, and
DE's shading permission and every ``weather.state`` rule immediately
benefit. But the two services speak different dialects, and switching
exposed it: DE read outdoor brightness from the weather entity's
met.no-only ``forecast_home_illuminance`` attribute, and weather.com
has no brightness to give at all — the ``outdoor.lux`` fact silently
died with the switch. Neither entity alone is the whole truth: the
accurate sky is mute about brightness, the old one reports it.

**Decision.** The house asks for sky, brightness and sun strength as
three separate questions (D-2026-169). The configured weather entity
answers the sky (state, temperature) and — what both dialects share —
its ``uv_index``, which arrives as the new ``outdoor.uv_index`` house
fact for rules. Brightness follows its own source: the optional new
global ``outdoor_lux_entity`` answers first, in whichever dialect it
speaks — a light sensor's numeric state (a reading of zero counts,
darkness is a value) or a weather entity's attribute under the generic
``illuminance`` or met.no's own name — and a silent or unconfigured
one falls back to the weather entity's own attribute. No migration:
houses that keep one weather entity behave exactly as before.

**Consequences.** A precise sky and an honest brightness can join
forces — weather.com for the clouds, met.no (or any sensor) for the
light — and the brightness fact survives a future service change. The
UV index stands ready as the continuous sun-load signal the shading
story can grow toward (categorical sky permission today, measured
load perhaps later). The house diagnostics sensor quotes
``outdoor_uv`` alongside the other sky readings. Tests: both dialects
on one entity, a named sensor serving a silent sky (zero included),
and the fallback when the named entity goes quiet; a panel pin keeps
the sources card's new picker wired.

## D-2026-170 · Auto is the optimum, Eco is the conscience

**Context.** In the cleaning discussion the household set a doctrine
correction: Auto had been read increasingly as "the careful, frugal
mode". That is not what it is for — a house that only ever acts on
absolute permission never gets anything done at the right minute.

**Decision.** ``Auto`` is the optimum: a compromise of ecology,
comfort and **workflow efficiency**, and the workflow efficiency is
wanted essentially always — a sequence that finishes, a route that is
short and a task that happens while it disturbs nobody need never
justify themselves with savings. Where economy or ecology alone should
decide — cheapest power, gentlest rhythm — ``Eco`` is the mode that
says so (D-2026-170). Consequence for the cleaning domain: it may
plan efficiently (order, routing, the justified minute) inside Auto
without an eco-gate, and price-awareness is an Eco subject, not an
Auto one.

## D-2026-171 · A passage may go unwatched

**Context.** Graph edges required a sensor — the schema's ``sensor``
was Required. That made the passage graph all-or-nothing: either every
doorway wears a contact, or the robot's route planning and (coming:
the noise neighbour reasoning) have no graph at all. Households have
plenty of doors nobody measures.

**Decision.** An edge's ``sensor`` is optional. An edge without one is
a passage nobody watches: **always passable** for the robot — what no
sensor measures must never lock the graph, the same fail-open spirit
as D-2026-03 — and, by the same honesty, it carries sound as if open:
a room on the other side of an unwatched passage always counts as an
audible neighbour, so the conservative reading governs noise while the
free reading governs the way (D-2026-171). The editor's passage row
now asks only for the two rooms; a sensor stays an optional watcher
that can *prove* a way blocked.

**Consequences.** The graph becomes usable in every household, and
reachability gains a dialect: unmeasured ≠ impossible, unmeasured =
unwatched. The barrier map simply never holds an entry for a sensorful
edge's missing state — that behaviour already fail-opened. Tests: the
engine's always-walkable edge beside a shut watched door, and the
robot dispatching to a room booked behind an unwatched passage; the
panel pin lets a sensorless row pass and still scolds a one-room row.

## D-2026-172 · The calendar books the day, not the minute

**Context.** The cleaning calendar was read as a strict time frame: no
open event — never clean; event ends — any pending retry is given up on
("retry bows to its closed calendar", D-2026-94) and a room that spent
its whole event occupied simply lost the day. The household corrected
the intent: an event *orders* the cleaning for that day. When the house
is full, the robot may not make noise on the minute — but the floor
should still get its pass later, and it must never need to be told
twice.

**Decision.** A booked day is remembered per room (`clean_open_date` in
the learned store, written while the event shows — a restart does not
forget what the day was for). While the event is open, dispatch works
as before. After it closes, the room stays the day's **owed order**: as
soon as its gates turn green (empty, reachable, robot free) it is sent,
past the window's end — this covers both the pending retry (D-2026-94
amended) and the never-dispatched occupied room. The order is served
only by the same gates as before and is settled by a day mark whose
attempt cycle has come to rest — a cleaned pass or a final give-up ends
it just as it did. Two hard bounds stand over everything: **night rest
begins, the day rests** — no autonomous dispatch ever starts in it and
an owed order ends there, quietly (diagnostics and sensors only, never
a message; D-2026-95's doctrine holds); and the day **never starts
before** an event — a booking says "from when", not "at latest", so the
earliest autonomous start remains the event's opening. A hand's
dispatch (`an: true`) still stands above all of it.

**Consequences.** The scheduler now optimizes within the day instead of
losing it to the clock: empty-at-evening gets cleaned, full-house days
end in one quiet failed mark, and tomorrow's event starts a fresh
order. Tests pin the three shapes: the owed retry surviving its
closing, the occupied-until-late room being served past the window,
and the night's rest holding the robot home — even against an open
calendar. (The robot tests learned a general lesson on the way: the
wall clock must be pinned wherever a dispatch is expected — night rest
must not make CI a time-dependent lottery.)

## D-2026-173 · The robot waits for the sleeper next door

**Context.** Consideration (D-2026-136) protected only the sleeping
room itself: a booked kitchen next to a room whose sleeper the wake
band still held sent the vacuum — the loudest device the house moves
(D-2026-152 classes unknown devices as *loud*: unknown may not mean
careless) — straight through the shared hallway.

**Decision.** The cleaning domain's consideration gate reads audible
neighbours, not just the target room: a room is protected while a
sleeping, wake-held or auto-nooked room reaches it acoustically.
Sound travels every passage it is not measurably shut out of — an
unwatched passage always (D-2026-171), a watched one while its sensor
does not report closed, and *unknown counts as open*: fail-open for
the way, fail-loud for the noise. A room the graph does not map at all
is acoustic neighbours with every other room: what a household has not
drawn, DE must not assume to isolate. A shut contact is a proven
barrier — with the sleeper's door shut and the way elsewhere free, the
robot may run. Runs already home themselves when consideration starts
mid-run; owed orders simply wait (D-2026-172), so protection delays
and never cancels (D-2026-173).

**Consequences.** Consideration's existing notes ("someone sleeps
nearby — waiting") become literally true, and the graph earns a second
use: it is now also the house's noise map. In a house with no graph at
all the robot waits for any sleeper — conservative by intent; drawing
the doors is how a household earns its evening runs back. Tests:
open doors block, an unwatched doorway blocks, a shut contact frees;
the unmapped house halts and the wake band's end frees it.

## D-2026-174 · The dirt sensor decides

**Context.** A calendar event had meant "clean now" — the robot rode
on the hour of an event even into rooms nobody had walked through
since it was last swept. The household's correction: an event orders
a clean *if the room is dirty*. And when nobody is home at all
(holiday), the robot should ride less, yet the house must not go to
ruin. The Roborock map was examined as a dirt source (D-2026-172
discussion): its room segments are exposed to Home Assistant, carpet
markings and the pet's corners are not — nothing to build on.

**Decision.** Every room carries a dirt reading, 0–100, from two
witnesses; the dirtier one rules. **Use** banks the occupied minutes
since the last honest clean (deposited when the room empties, live on
top) and weighs them by what the room is — transit weighs three,
mixed two, inhabited one — and by two room flags the household knows
best: *carpet* (×1.5) and *pet corner* (×2). **Dust** is the plain
clock since the last honest clean, full marks at ``dirt_dust_days``
(default 7, off at 0). The scheduler's threshold is ``dirt_min``
(default 50): a booked room below it is silently skipped — no
attempt, no day mark, no news; the witnesses keep counting and a
later tick inside the same event may still send the robot. The dust
clock alone is enough — that is the holiday case. An honest clean
settles the dirt of every room the journey carried. Two riders on
top: the queue runs **dirt-first** (inside a ten-point tie band the
nearer room travels first — D-2026-170's workflow efficiency), and a
room whose own event starts within ``early_clean_lead`` (default 3 h,
0 = never) may *ride* a journey the booked rooms begin anyway — it
never begins one (D-2026-174).

**Consequences.** Dirt shows as `sensor.<area>_dirt` — the robot
explains itself in a dashboard instead of messaging; the room facts
carry `area.dirt` for rules. The learned store gained
`dirt_occ_min`/`dirt_clean_at`; the deposit writes once per emptying
edge, not per tick. The scheduler's day logic (D-2026-172) keeps its
shape: debt exists only while the room is dirty, an unswept-but-clean
day settles by itself. Tests: the spared room and the holiday dust,
dirt-first journey order, the rider that joins but never departs
alone, and the carpet-and-pet weight that turns 25 % into 75 %.

## D-2026-175 · Heads stick where the house is read

**Context.** Room cards are long — one room's cleaning section alone
runs past a screen. Scrolled deep into a controller, the editor no
longer said which floor, which room, which controller was being
edited; orientation was lost exactly where settings are most alike.

**Decision.** The collapsible heads of the global settings, floors
(and the no-floor shelf), rooms, controllers and people stick under
the panel header for as long as their own card is on screen — the
file-tree idiom. Sticking is per level: global cards, floors and shelf
at level 1, rooms and the floor's own cleaning at 2, controllers and
the room's own cards (basics, scripts, night) at 3.
Each level sticks a hand's width below the heads above it — rooms
under the floor head, controllers under the room head — and even the
topmost head keeps a hand's width under the panel header (56 + 8 px).
Every band of air is sealed by the apron of the head below it; the
offsets come from the measured head heights (`--de-h1`/`--de-h2`, each
card's own head height, read whenever heads exist: every render and every card
that opens and builds its deeper heads), so no head box is
hard-coded. Paint ranks descend with depth, so a head that unsticks at
its card's end slides under the heads above instead of smearing over
them. The air between pinned heads would otherwise be a slit with the
house flowing through it, so every junior level wears an apron of page
background above its head that meets its senior's bottom edge; each
card measures its own head (`--de-h1`/`--de-h2` on the card itself),
so mixed senior heights — plain shelf, full floor — seal exactly too.
The apron (10 px) sits flush on its own head — the `+1px` offset in
`bottom` compensates the head's top border, because absolute
positioning measures from the padding box — and reaches 2 px under its
senior: a 1 px tuck met the independent device-pixel snapping of the
two sticky layers mid scroll and let a hairline of house through on
phones, though desktop screenshots at rest looked sealed. The save bar keeps rank over the
heads (`z-index`) — sticky elements paint above plain content. A head
unsticks the moment its card ends, so the next card's head slides the
old one away. Nothing else sticks — facts and dialogs stay free;
dialogs scroll in their own containers.

**Consequences.** Pure CSS plus the measurements in
`_measureSticky` (render and card open); no scroll listeners, no
state, nothing in `entry.data`. Two browser realities shaped the
details: a sticky element needs every ancestor overflow-free — the
height-animation box (`.de-expAnim`) therefore clips only during its
160 ms animation, at rest it stays visible, or nested heads never
stick — and sticky heads paint above plain content, so the save bar
got a rank. And a pinned head must stay paint-opaque against everything
sliding beneath it: the hover tint lies as a gradient over the card
colour, and a switched-off card dims its head's content instead of the
head itself — translucent heads read as overlapping cards. Dropdowns
(z-index 60) and dialogs keep painting above the heads.

## D-2026-176 · Overdue dust gives the order

**Context.** D-2026-174 made dirt the gate, but the gate only ever
asked *booked* rooms: without an open calendar event no order existed,
and the holiday witness the dust clock promised never triggered
anything on its own — during a long trip an unbooked room is never
used, and dust alone could not get the robot out. The live house
showed the other face of the same clock on update day: a room without
a proven clean reads as fully dusty, so every room looks overdue at
once and every open window floods the robot.

**Decision.** A room's plain dust clock, run past its full
``dirt_dust_days`` span, orders a pass itself. The household's plan
stays the permission: the order lands while *some* booking on the
room's floor shows an open window (its own or a neighbour's) — with no
window anywhere the dust waits, it never invents a minute. On a day
the floor already sent its robot out the dusty room rides the next
journey instead of beginning a second one; one journey a day stays the
robot's. Night rest, the room's own one-pass-a-day mark and a blocked
way outrank the dust as they outrank the calendar. A room without any
calendar can now be swept too — by dust alone. And because the witness
that orders must also be able to rest, the first honest settle
(D-2026-174) replaces the reading: on the integration's first day a
room the robot was sent to before starts its clock at that dispatch —
unproven, but recent; only a room the robot has never seen keeps full
dust.

**Consequences.** Every room on a floor with a regular window is
cleaned at least about once per ``dirt_dust_days`` even in a three-week
holiday, without a single calendar change. Dust-first ranking starts
meaning something once cleans settle honestly — before, a house of
unproven cleans was 100 % everywhere and every booking sent the robot.
The scheduler still begins at most one journey per floor and day from
bookings, and the dust only ever joins one; the wait verdicts name the
missing window, so the diagnostics explain a resting robot. Seeding
happens once at setup and never overwrites a stored clock. The panel pin
asserts that a sticky level reaches the card head.

## D-2026-177 · Appointments stay appointments

**Context.** D-2026-174 made dirt the question a booking asks, and
D-2026-176 let overdue dust give its own order — yet the appointment
still behaved like a gate: dirt only ever spoke when a calendar showed
its event, and the dust order still needed somebody's open window. The
live house showed the consequence the week the sensors shipped: the
kitchen's booking landed while its reading sat under the minimum, so
the robot sat in the dock although the floor was anything but clean.
Two witnesses maxed against each other also made the number unreadable,
and the ``dirt_dust_days`` clock guessed at dust that plain time
settles anyway. The household's word was final: *appointments are and
remain appointments, not gates* — an appointment permits a clean, it
never gates one, and a room that says "enough" gets its robot.

**Decision.** Dirt is one accumulation since the last honest clean
(D-2026-174) with two contributors that simply add. *Dust* is the
settling baseline — a full ``DIRT_DUST_FULL_DAYS`` (14) untouched read
as 100, which retires the ``dirt_dust_days`` setting (obsolete bound).
*Use* is the minutes lived in since, weighed by traffic class, carpet,
the pet's corner and the new ``meal_area`` (cooking ×2, dining ×1.4),
full at ``DIRT_USAGE_HOURS`` of weighed use. A room no presence sensor
measures lives the household's average instead of standing empty:
``dirt_sim_min`` simulated minutes a day — the simulation never touches
real occupancy. The thresholds trade roles: ``dirt_min`` stays the
*permission* a booked room must reach, and ``dirt_max`` (90) becomes a
*trigger* that orders its own pass with no appointment at all — night
rest, the day's one pass and a blocked way still hold it, but the
D-2026-176 floor-window permission is gone. A new use gate asks rooms
whose presence is measured: the robot goes only after an episode of at
least ``clean_use_min`` minutes banked its ``use_at`` and the room has
been empty ``clean_calm_min`` since — walking through is not use, and
the robot does not mop after every trip to the fridge. An unmeasured
room never fails a gate it cannot read, and a forced or hand dispatch
answers to no gate at all. A room without any clean history still
reads full dirt, seeding unchanged (D-2026-176).

**Consequences.** The kitchen travels: past the maximum no calendar
silence spares it, and under the minimum an appointment still lets it
rest — both witnesses now speak in one readable percentage. An unbooked,
unused room is swept about every two weeks by the trigger alone, which
is what the dust clock always promised. Rooms with presence sensors
block after the update until their first qualifying stay banks a
``use_at`` (persisted, so restarts do not reset it) — the release
notes say so. The editor gains the meal-area select and the four bound
rows; tests cover the trigger without a calendar, dust-plus-use
addition, the cooking factor, the simulated life and the use gate's
three waits.

## D-2026-178 · An order carries one room

**Context.** On New Year's Day the live house showed what the batched
order (D-2026-159) costs: the dirt trigger sent office and kitchen in
one order, and while the robot walked the finished office, the panel
still read both rooms as *cleaning* and the office sat at 100 % dirt —
a vacuum reports per robot, never per zone, so a batched room cannot
tell the truth about itself until the last zone ends and the robot is
home. Efficiency had been bought with the rooms' own account.

**Decision.** An order carries the room it was ordered for. A room
that ordered itself — booking, dirt trigger, the day's debt — travels
in its own journey: its status, its dirt, its retries and its day mark
are its own from dispatch to settle. Two guests remain: a hand's
explicit multi-room call keeps its one journey (the human chose it),
and a rider whose event the early lead invited into a journey that
happens anyway physically rides along (D-2026-174). Between two rooms
the robot goes home and the finished room settles there — the short
drive back is the price of per-room honesty, and the household pays
it knowingly: D-2026-159's silence about dock chore between rooms is
over. Whole-house passes (unmapped robots) are unchanged (D-2026-146).

**Consequences.** ``_batch_peers`` admits only the hand's rooms and
the invited riders. A house with several open bookings hears its robot
come home once per room again. The rewritten tests show the honest
face: two open bookings travel in two orders, the first settles before
the second departs, and a room nobody dispatched never reads
*cleaning*.

## D-2026-179 · Floorless rooms are a floor of their own

**Context.** The robot is found through its floor (D-2026-76): the
first vacuum of a floor serves its rooms. A room the household never
gave a floor took part in nothing — the live house showed a hallway at
full dirt the scheduler walked past in silence, only because no floor
held it. Floors are an optimization for multi-storey homes; a
single-storey home must not have to invent one just so its rooms may
earn a robot.

**Decision.** Rooms without a floor form the **standard floor** —
floor id `""`, the id no floor registry can ever mint. It is treated
exactly like a real floor: the first vacuum found among the floorless
rooms serves all of them; the declared floor robot, the vacuum found
in the room and the one-robot fallback keep their usual order inside
that pool. A floorless room is never another room's fallback outside
the pool, and a real floor's robot never reaches into it unsolicited.

**Consequences.** The silent skip is gone: floorless homes clean.
Homes with several vacuums that want floorless rooms served still
place one vacuum among them (or declare nothing anywhere and rely on
the one-robot fallback) — the mechanism is the floors' own, no new
settings. While at it the progress witness (D-2026-140) learned the
language-neutral registry key: a robot whose progress sensor answers
to the household's language (``Reinigungsfortschritt``, translation
key ``clean_percent``) is understood like the English-named one.

## D-2026-180 · A speaking robot tours, room by room

**Context.** D-2026-178 ended batched orders because a vacuum reports
per robot, never per zone — a carried room could not tell the truth
about itself. The live house then showed the robot *can* speak per
room after all: the integration carries a ``current_room`` location
sensor (and a percentage the scheduler now reads, D-2026-179). But
location alone is no proof of cleaning: routes cross rooms on the way
to the next zone, and a robot whose mop got dirty dashes home, crosses
everything, and comes back to work.

**Decision.** A robot whose device reports the language-neutral
``current_room`` sensor — and whose zone names the editor's mapping
joins to rooms (``area_mapping`` × ``last_seen_segments``) — carries
tours again: ready rooms join its order. A tour settles by a double
witness. A carried room counts as **worked** only while the robot is
seen standing in it, cleaning, for ``TOUR_ROOM_WORK``; every passage
through restarts the stay, so a walk-through never earns anything. A
worked room **settles** only when the robot is seen in another carried
room of the same order — pass-throughs and unnamed ground, dock dashes
included, settle nothing. A settled room leaves the display and its
dirt at once. The honest end still settles whatever the tour carried
but never saw (the last stop, an unreachable zone); a failed run hands
its marks back only for the rooms it never settled — a worked room
really was swept. A robot without a location sensor keeps D-2026-178's
one room per order; the hand's multi-room calls and the riders are
unchanged. The household's own helper sensors are never read as the
robot's word.

**Consequences.** Efficiency and honesty are no longer opposites: one
journey, per-room truth. The queue still runs dirt-first — which tour
forms and what joins it is the scheduler's; the order of zones inside
a tour is the robot's own routing (workflow efficiency needs no
permission, D-2026-170). A dock dash delays a room's settle at worst,
it can never fake one.

## D-2026-181 · DE sequences, the robot walks

**Context.** D-2026-180 let a speaking robot carry its ready rooms as
one order, leaving the zone order to the robot. The household sent it
away with two observations: a robot's own routing is not always the
shortest path — and the house cannot rank what it does not sequence.
A batched order also spends the trust of every carried room at once.

**Decision.** One order, one room stays (D-2026-178) — for speaking
robots too. DE sequences the day: the queue ranks dirt-first, and
inside one tie band by the **fewest room transitions from where the
robot's ``current_room`` sensor says it actually stands** (the graph
hops of D-2026-174, with the last sent room as the fallback for silent
robots). The hand's explicit multi-room call remains the one journey
that carries several rooms, riders included — and on such orders the
per-room witness (D-2026-180) settles each room as it is honestly
worked and left. A room is worked only while the robot stands in it,
cleaning, **and the task's own percentage rises** — two desperate
minutes against a closed door move the robot, not the percentage, and
work nothing.

**Consequences.** The house keeps the ordering decisions it can rank;
the robot only executes legs. Greedy-from-the-actual-place is not a
globally optimal tour — with one room per order it need not be: each
order starts where the robot stands, and the sequence shortens by
construction. The door case no longer earns a false settle mid-tour;
its residual trust lives only in the robot's final 100 % (D-2026-140),
exactly as it did for solo orders before.

## D-2026-182 · A worked room does not have to see the dock

**Context.** Orders travelled one room each (D-2026-178/181), but
every run still ended the robot's way: its own 100 %, or the drive
home. The household watched the cost — the robot rolling back to the
dock between two rooms it was asked to clean, and a large room that
would never reach 100 % standing between the queue and the next
order. The dock was the honesty backstop of D-2026-98, written before
the per-room witness (D-2026-180) could prove a room worked.

**Decision.** The queue, not the robot, ends a worked room. A solo
order whose room the witness says is **worked** — the robot seen
inside it, cleaning, the percentage rising (D-2026-180) — hands the
robot to the next waiting order the moment the robot reports
``returning``/``docking``, or the moment it has held the room past
``ROOM_HANDOFF`` (10 minutes) while an order waits behind it. The
handoff closes the run **as credited by the robot's own percentage**:
a pass at 40 % settles 40 % of the dust clock and the weighed use —
the room keeps the dirt the robot did not reach — and the day mark
stands. The next order dispatches through a short re-task window that
outranks the robot's still-running word (D-2026-137); a caught run
starts *inside* someone else's cleaning, so an early dock may only be
called honest by the witness or the robot's own 100 % — a swallowed
re-task fails and owes its retry like any drive-by. Without a waiting
order nothing is cut short: the last room of the day runs to its
honest end. A hand's multi-room journey is the human's own routing
and is never diverted; a paused run (D-2026-97) is never overruled;
an unworked room keeps the dock as its only judge.

**Consequences.** Two asked-for rooms cost one journey, not two plus
the drives home. The robot's percentage stops being a gate and
becomes a meter: it decides *what a pass is worth*, never *whether
the day continues*. Small rooms that finish early still end normally
— the handoff only ever *advances* the queue, it cannot delay or cut
anything. The 10-minute share is a fairness constant, not a dirt
model: dirt itself stays honest at partial credit, so a room left at
60 % dirties back into the queue's view sooner. The trust that a
worked room's pass was real now rests on the witness alone; the dock
no longer vouches for it.

## D-2026-183 · Rooms finish whole; only the drive home is saved

**Context.** D-2026-182 let the queue re-task a robot mid-room (past a
10-minute share) and credited a partial pass by its percentage. The
household rejected that outright: a room is the job and the job is to
finish it — leaving a room at forty percent to chase efficiency is
not a trade the house makes. What the house *will* save is the empty
drive: once a room is truly done and the robot is already rolling to
the dock, the next asked-for room should catch it on that road rather
than pay for a round trip.

**Decision.** A room is always cleaned whole; the robot's own end is
untouched. The divert fires **only on the real way home**. The
handoff (D-2026-182) now requires the robot's own completion word
before anything is diverted, and the settle is full, never partial.
The 10-minute fair-share cutoff and fractional dirt are gone. What
counts as the completion word is the research point: Home Assistant
folds the Roborock ``returning_home``, ``docking`` **and** the
mid-task ``going_to_wash_the_mop`` into one ``returning`` vacuum
state — the mop-wash dash the household keeps hitting looks exactly
like a finished room — and the robot's percentage is no end signal
either (a finished Roborock task reports home at ninety-odd percent).
So the device's own ``status`` sensor — its language-neutral enum
key — is the word: only a way that reaches the dock for good
diverts; a way that says *wash the mop* or *empty the bin* is an
errand and waits. A device that names no status falls back to the
only other completion word, its own 100 %. And a robot its battery
called home (below a charge floor) never diverts: a returning_home
on empty is a recharge, not a finished room.

**Consequences.** Efficiency comes from skipping dead travel, never
from under-cleaning: two asked-for rooms still cost one journey, but
each is swept whole. The witness (D-2026-180) remains the first
proof a divert trusts, so a swallowed re-task still fails honestly
and owes a retry. Robots whose device speaks no status are safe but
blind to the mop errand — for them only the 100 % opens the divert.

## D-2026-184 · The window bounds the start, not the clean

**Context.** D-2026-172 had made a booking an order for the whole day:
a room its event closed uncleaned stayed the day's owed order and went
out solo, past the closing, until night rest. The household drew the
line differently: a time window is a *start* boundary, honoured to
the second — a window closing at 17:00 permits a start at 16:59:59
and no start after it. What the day may still do is pick the room up
when the robot rides that way anyway, and dirt past the maximum keeps
its own command.

**Decision.** A room **starts** (begins or retries a journey of its
own) only inside the bounds it owns: its calendar window open until
its final second, its dirt at or over ``dirt_max`` (D-2026-177), or
the hand. Past the window there is no solo start and no retry — an
attempt cycle whose window closed gives itself up, quietly (amends
D-2026-172's owed order; restores D-2026-94's window). A room may
still be **cleaned** outside its window two ways: it *rides* a
journey the robot makes anyway — its event near ahead
(D-2026-174) **or its day's window gone by uncleaned** — riding is
not starting, so no window bounds it; or its dirt reaches
``dirt_max``, which orders a pass calendar or none. A room already
swept today rides no more (one clean a day). Night rest rules over
both: past the night's beginning no room starts and none rides;
the hand alone stays free (D-2026-172 kept). A run in flight
outlives its window's close as ever (D-2026-59).

**Consequences.** "At 17:00 it goes" means *at* 17:00, not after: a
room the robot could not fit in today waits for its next window, its
event, its maximum — or the next journey that passes its door. The
day no longer chases the calendar; efficiency stays where it belongs,
in journeys the house is taking anyway. A failed attempt cycle ends
with its window instead of lingering until night.

## D-2026-185 · The bedroom belongs to the night rest

**Context.** A household set its night rest to 21:30–10:00 with an
alarm at 08:30 watched the bedroom open at dawn anyway: the up
triggers (dawn, morning light, a fixed hour) never consulted the
night rest — only the wake gate did, and its band had run out two
hours before. The same morning the house itself lay awake: a reload
wiped the auto-night latch, and the sleeper's own player, still
reporting *playing*, kept the plan engine from ever re-arming. The
household drew the line: while night rest is open, the bedroom stays
night whatever the sun says; night rest's darkness binds the bedrooms
alone, elsewhere blinds may rise through it; and an alarm that is set
says "wait for me" — the wake band's end rules only a morning no
alarm was called for.

**Decision.** Three rules, one doctrine. **(1) The night rest holds
the bedroom.** While the night rest window is open, a bedroom — an
area a person sleeps in or a sleep zone lives in — closes and stays
closed: no down/up contest, no dawn, no fixed hour opens anything
until the window's own end (the blackout decision, the per-opening
schedule and the agreement probe share the verdict). Rooms nobody
sleeps in keep their rhythm; they may rise through the night rest as
ever (D-2026-89/91 stand). **(2) A set alarm outranks the wake band.**
An armed, silent alarm whose known moment (a phone's next-alarm
timestamp) lies within three hours ahead holds the morning gate
past the band's end (amends D-2026-143: the two-minute overlap stays
for alarms without a clock; the lead covers alarms that ring long
after the band). Once the moment passes, D-2026-117's ring and snooze
end the night as ever; a measurably empty bed still proves morning
first. **(3) A reload is not a waking.** The auto-night latch is
persisted, dated by day: a restart inside the night rest resumes the
night the room was already sleeping, and the veto that bars the plan
engine from re-arming (a player running) can no longer lock the house
out of its own night. The window's own end, or a measured-empty bed
for its minutes, still ends it.

**Consequences.** The bedroom's morning now begins no earlier than
the later of the night rest's end and the morning's proof (alarm
rung, bed empty, band's end without an alarm) — the user's holiday
morning sleeps until ten even at nine degrees of dawn. A phone alarm
set at midnight still holds: its moment lies hours ahead and the
lead only speaks near it, so ordinary evenings keep their rhythm. The
house wakes with its bedrooms through updates and reloads; the night
that was asleep stays asleep.

## D-2026-186 · The morning begins with silence

**Context.** The doctrine that had just given the set alarm its rank
over the wake band (D-2026-185) capped its reach at a three-hour lead —
an arbitrary leash a long Saturday morning could trip — and it left the
old snooze rule (D-2026-117) standing: an alarm still speaking past its
grace minutes had been "respected enough", and the blinds rose while it
was still ringing. A sleeper who hits snooze, hears the alarm return
minutes later, and is answered by *daylight in the face* lives the
shock of a life: alarm and blinds ringing up in one second. The
household's word: no leash of hours — latest at noon the day takes
over, so even late sleepers sleep out the alarm they set — and a snooze
is followed for as long as it lasts, not once.

**Decision.** Silence is the morning. **(1)** The alarm lead becomes a
ceiling: an armed, silent alarm whose known moment lies ahead holds the
wake gate for the rest of *this* morning — until twelve, whatever
still stands armed (amends D-2026-185's three-hour lead; an alarm set
for the afternoon or a later day never holds). **(2)** A snooze is
pursued until it is silenced: while the alarm still speaks past its
grace minutes, or the phone still reports the very moment being waited
out — the next-alarm timestamp is the snooze's clock, every snooze
re-rings from there — the night holds and no blind rises (amends
D-2026-117's "still ringing — up": the sleeper's *heat* may rise, the
blinds never do). The night ends when the phone moves on or the alarm
falls silent, and a bed read *measurably* empty still proves morning
first — the one proof that outranks a speaking alarm, because a body
that has left the bed has left the night. Past noon the courtesy ends
whatever stands. **(3)** An alarm episode that rang and was silenced
proves this morning over inside the band and all — answered is decided
per episode, and a fresh ring starts a new one.

**Consequences.** The bedroom's morning is bounded by the later of the
night rest's end (D-2026-185), the morning's proofs — silence after
the ring, an empty bed — and, when no alarm was called for, the wake
band's end; a set alarm moves that boundary to its own moment, yet
never past midday. House automations that silence the alarm (dismissing
the phone, a morning radio the sleeper switches off) are now also the
bedroom's sunrise. And a phone that keeps showing yesterday's undimmed
moment is followed as the long snooze it reports — until noon says
otherwise.

## D-2026-187 · A day is the floor's fastest fill

**Context.** The dirt witnesses (D-2026-177) multiplied freely, and the
kitchen proved it: cooking, a busy afternoon, and the sensor read fully
dirty within hours — a curve so steep the household watched the number
climb. The same config screen asked for *either* a cooking area *or* a
dining area, leaving the Wohnküche — where the household does both —
unstatable. And a room past its dirt maximum charged at the robot even
when the calendar had its pass on the plan an hour later, so the day
cleaned the same floor twice. The household's word: without witnesses
the floor takes its two weeks, with *all* of them at least a whole
day — cooks *and* eats are two witnesses a room may carry at once —
and a maximum that already has today's appointment waits for it.

**Decision.** Three bounds, one curve. **(1)** The accumulation never
outruns an honest day: dust and use may stack their weights freely,
but the room is bounded at a hundred points a day since its last
honest clean — full dirt is a day old at the earliest, an untouched
room still fills in its two weeks, and the kitchen's morning no longer
ends before its evening. **(2)** Cooking and dining are witnesses of
their own (amending D-2026-177's either/or): the room checks the
cooking area and the dining area like it checks carpet and the pet's
corner, both weigh together, and the old stored select migrates to the
witness it once named. **(3)** The maximum keeps its patience (amending
D-2026-177): dirt past ``dirt_max`` is still an order against a silent
calendar — but a room whose own event awaits later *today* is left to
the appointment, which will find it dirty; only a day whose event
already passed uncleaned, or a calendar that names no hour today,
earns the journey of its own.

**Consequences.** The dirt sensor's scale speaks the household's
language again: two untouched weeks at one end, a day of full
household life at the other, nothing in between faster than honest.
The Wohnküche reads as what it is — the busiest floor in the house.
And the robot runs a room's day once: the appointment it was waiting
for is the pass, not a second one after it.

## D-2026-188 · Full dirt needs no proof of use

**Context.** A hallway stood at its dirt maximum — 100 %, the whole
house crossing it — and the robot stayed docked, its verdict: *never
used for long*. The use gate (D-2026-177) demands an episode of
``clean_use_min`` measured minutes before any cleaning, and it stands
before every path, the maximum's order among them. In a transit room
such an episode may never occur at all — nobody moves in a hallway —
so the gate did not filter walk-throughs any more, it denied the room
its maximum outright. The household's word: at full dirt the minimum
stay plays no role; at most the minimum absence does.

**Decision.** Dirt at or over its maximum waives the use gate's proof
of use (amending D-2026-177) — wherever the scheduler asked for it:
the order of its own, the booked event, the rider's lift. What the
maximum never waives is the calm: ``clean_calm_min`` minutes since the
room's last *real* use must still pass before the robot drives in, and
the room must stand unoccupied — the waiver speaks to the past, not to
the people in the room. And the patience of D-2026-187 stands whole:
a booking still awaiting the room today outranks the ordered journey
even when the room could go at once.

**Consequences.** A hallway at 100 % goes out on its maximum like any
kitchen — through gateless rooms the doctrine was always clear, and
measured rooms now answer it too. The gate keeps its real work where
dirt has not spoken: no errand after every trip to the fridge. The
combination to test is the triangle — waiver, calm, appointment — and
it now has a verdict for every corner of it.

## D-2026-189 · A landing the robot leaves again was never the end

**Context.** The live robot cleaned the kitchen while DE showed idle.
The station's own sensors told the story: mid-task the robot drove
home (``going_to_wash_the_mop``), reported ``docked`` while it washed
its mop — where DE read the honest end, settled the room and freed
its lane — and two and a half minutes later drove back into the same
room to finish. To DE that resumption was a stranger's run it must
not fight. Since stations began emptying dust and washing mops, a
landing proves nothing: the very same station also performs a final
wash after the real end, so landing alone cannot tell an errand from
the way home.

**Decision.** The robot's own words say what a landing is (amending
the dock-as-honest-end of D-2026-97/98). On the road the ``status``
word promises what the visit will be — ``going_to_wash_the_mop``
comes back, ``returning_home`` stays — and the promise rules the
landing even when the station starts its final wash the second the
robot touches the dock. At the dock the word of a parked robot
(``charging``, ``idle``) ends the run whatever was promised before.
Where no promise was made, an errand word (``washing_the_mop``,
``emptying_the_bin``) holds the run only within the floor's landing
rest plus the settle beat, and a talking robot whose ``running``
word fell silent past that beat is taken at its word
(D-2026-137/140, now ruling the run's end too). A wholly silent
robot is judged only by patience: a landing it *stayed* through ends
the run. A robot that drives back out of the dock continues the same
run — lane, progress and rooms kept — and the rest that the waiting
rooms measure runs from the landing, not from the tick the patience
ran out. ``max_runtime`` still caps every case.

**Consequences.** The cleaning sensor reads *cleaning* through a
mid-run chore, so the household sees what the robot is doing instead
of watching it idle on screen. Queued rooms lose nothing: the rest
clock from the landing keeps the handover exactly where D-2026-127
put it. Tests that had encoded *docked ends at once* now either let
the robot speak its way home or wait the patience out; the promised
errand and the silent fallback each have a test of their own.
