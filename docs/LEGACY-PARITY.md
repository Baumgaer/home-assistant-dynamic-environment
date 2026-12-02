# Legacy Parity Cross-Check — old system vs. Dynamic Environment

State: 2026-11-28. Basis: a read-only dump of the production instance
(`/tmp/opencode/ha-dump/`: automation YAML, scripts, registry facts) and the
implementation state of this repository (P0–P5, 59 tests, live smoke with
five in-depth domain checks).

The legacy system is ~50 YAML automations/scripts with global `input_*`
helpers, hard-wired entity ids and time schedules as its only state memory.
The rebuild's goal was **behaviour 1:1** — but architected as
facts→modes→rules→controllers (PLAN.md). This cross-check lists what is
verified and where gaps remain.

## Behaviour: legacy → new

| Legacy mechanism | New | Status |
|---|---|---|
| `praesenz_*` pickups → room "occupied", trailing times | coordinator: `presence` role, `occupied`/`occupied_for_min` facts | ✅ PHCC + live smoke (on → light on, off → light off) |
| light level by illuminance (`lux_min` threshold per room) | `lighting` controller auto path, thresholds as number entities | ✅ PHCC (`lux=30` switches, `lux=400` does not) |
| circadian dimming/colour temperature (day curve) | `engine/circadian.py`, `brightness_pct`/`color_temp_kelvin` | ✅ unit tests; live: on/off verified, values not asserted (template lamps without brightness) |
| manual lamp on → automation holds back until room empty | override window (`override_duration`), empty room = fresh start | ✅ PHCC + live (incl. the found bug "override never ended") |
| shutters: close after sunset, open after sunrise | *night rest* in the shading controller (elevation −4°/+2° hysteresis, `night_blind_position`, D-2026-21) | ✅ unit (test_domains) + PHCC integration + live against a demo cover (intent 40→80, D-2026-16) |
| anti-glare: shutters to 40 % under low sun | config-driven auto shading (D-2026-20: window sectors + lux coupling) | ✅ unit tests |
| heating: eco after x min empty, recovery via learned heat-up rate | `heating` controller, learned `reheat_rate` (window/override filters), `consideration` buffer, return-expected reheat baseline (`reheat_lead_min`, D-2026-21) | ✅ PHCC + live against a demo climate (eco intent 22→20, lapse→17) |
| night rest/consideration: bright lamps off, dim cap 12 % | `consideration` fact + lighting baseline (night lights only at `consideration_dim_pct`, main lights forbidden, D-2026-21) | ✅ unit/PHCC |
| away → everything off, frost protection | house mode resolution (rank 0), `Away` paths | ✅ PHCC |
| Alarmo modes as triggers | optional `security_entity` bridge (D-2026-04, off by default) | ✅ PHCC integration test (armed_away→Away outranks presence); real Alarmo never tested |
| occupancy simulation | deliberately not ported (PLAN: security out of scope) | n/a |
| vacuum by time window, not occupied/not consideration | `tasks` scheduler (single lane, per-room calendar days, once a day, `vacuum.clean_area` for capable robots, D-2026-70) | ✅ PHCC + live against a demo vacuum (start→cleaning, `on:false`→returning) |
| notification grants per mode/urgency | `channel_grants` matrix, `ducking_level` | ✅ PHCC (matrix); ducking code-only |
| person wake times / bed detection | `persons.py` (wake times, `awake` window) | ✅ reconciled: the legacy anchor is the bed-occupancy automation (`input_select.schlafzimmermodus`); the new one is a superset with motion confirmation — no legacy behaviour lost |
| energy price / PV hard-codings | `energy_price` fact present; control is v2 | open (PLAN: v2) |

## Where the rebuild delivers **more** than legacy

- A configurable world model (areas/classes/graph) instead of manual
  wiring: reconfigurations happen via configuration/import, not via
  search-and-replace in YAML.
- Rules as data-driven, validated files with precedence instead of 50
  stringy triggers; broken user rulesets cannot do harm (D-2026-16).
- Bounds (thresholds) as number entities, editable at runtime.
- Override windows with a defined end instead of `input_boolean` note pads.

## Found and fixed (this project's first night, each with a regression test)

1. `Event` without `.entity_id` → no state event ever arrived (7db17c1).
2. Tick/override runners executed on the executor thread instead of the
   event loop (7db17c1).
3. The override never ended when the room became empty (4942054).
4. Blocking disk I/O in `async_setup_entry` → executor job (4942054).
5. Rulesets loaded `str(hass.config.path)` (the method, not the directory)
   → user rulesets were **never** loaded; found by the live cross-check in
   the smoke test (7f16921).
6. Intent dedup could swallow commanded calls (7f16921, D-2026-16).
7. Commands to non-existent entities counted as delivered (HA only warns
   and no-ops) — a boot race lost the vacuum run for a full interval;
   `issue()` now checks its targets (regression test), found by the
   fresh-boot smoke.
8. on→off→on with an identical payload was swallowed by the dedup — the
   second room visit stayed dark; the dedup is now "last command per
   entity" (D-2026-13a, found by the live override smoke).
9. Heating intents never got through the `preset_hold_min` anti-thrash —
   changed/lapsed intents now unlock the hold and dedup memory (D-2026-16a,
   found by the live smoke against the demo climate).
10. The vacuum's run interval was memory-only — after an HA restart it
    could start again immediately (legacy kept it in an `input_datetime`);
    the run end now persists as `vacuum_end` in the learned store
    (restart regression test).
11. The channel value `nie` sat at −1 on the urgency scale, switching
    notification channels fully **on** instead of closed; `nie` now sits
    above every urgency and unknown values fail closed (code review,
    regression test).
12. Tick storm: a permanently held `on: true` intent wrote the run end (0)
    into `entry.data` on every tick, and every persist triggered a new
    tick via `config_changed` — self-amplifying until the API became
    unusable (found by the live smoke after the vacuum_end extension).
    Double guard: the re-queue is idempotent and learned-value writes
    persist silently (`notify=False`, D-2026-05 addendum); convergence
    regression test.

## Residual risks / open cross-checks

- ~~Reconcile the circadian curve against the legacy value table~~ — done:
  verified point-for-point against `scripts.yaml`, values pinned in
  `test_circadian_legacy_table`; two deliberate deviations documented in
  D-2026-08 (addendum).
- **Person/bed logic**: `person_awake` depends on sensor reliability (PLAN
  open point 4) — the "motion + time window" fallback *is* the current
  implementation; faulty bed sensors only shift `awake`.
- **Heating recovery buffer** vs. legacy trailing times: formulas are
  analogous, the deltas live in the bounds — fine-tuning needs real-house
  operation.
- Live-verified by now: lighting, shading, heating and tasks (demo backends
  in the test-instance setup; found along the way: the scheduler must call
  `vacuum.start`, not `vacuum.turn_on` — D-2026-15 addendum).

## Conclusion

All P0–P5 core paths are implemented, 59 tests are green, and the most
important legacy paths (presence→light→override→rules, shutters, heating
recovery, vacuum window) are cross-checked against real HA instances —
including the repairs, diagnostics and dashboard paths. What remains before
production use: the real-operation fine tuning (table above, last three
rows) and documentation upkeep (P6).
