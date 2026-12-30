# 🔌 Services and entities reference

Everything the integration offers to automate against — the compact
version of what the [README](../README.md) promises.

## Services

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

## Entities

Per room the integration creates: a mode **select**, domain **switches**
(one per controller), comfort-range **numbers** (lux band, deltas, blind
positions …), fact **sensors** (`lux`, `occupied_for`, `away_in`,
`reheat_rate`, `last_clean`, `next_attempt`, `cleaning` —
`cleaning`/`paused`/`idle` — `diagnostics`) and state
**binary sensors** (`occupied`, `consideration`, `sleeping`,
`manual_override`, `clean_failed`).

The house gets the mode select, the `cleaning_queue` sensor — the
manually scheduled rooms in the order they run —, the source sensor
(`house_mode_source`) and a house diagnostics sensor that packs the
whole state into one entity. And every robot carries a **cleaning
planned** sensor on its own device, beside the sensors the robot reports
itself: the rooms that wait for exactly this machine.

The `select` / `number` / `switch` entities are live controls, not
display-only: changing one is supported and persists.

---

← [Project README](../README.md)
