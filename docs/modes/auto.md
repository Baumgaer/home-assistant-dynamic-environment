# ✨ Auto — the full programme

**What it is.** The normal state of a lived-in house: every controller
follows sun, weather and presence with its complete logic. All other
modes are variations on this.

## Lighting

- The room aims to stay inside its lux band: at or above `lux_max`
  (100 lx) the lamps stay off, below `lux_min` (45 lx) they carry the
  room, in between nothing changes.
- Brightness and colour follow the **circadian curve** — roughly
  1800 K / 60 % in the early morning, climbing to 6000 K / 100 % around
  noon, gently sinking back through the evening. Main lamps lead,
  ambient lamps stay `ambient_drop_pct` (45) points below the main
  light, task lights keep a work-time boost.
- **Zones** aim the light: lamps assigned to a zone only participate
  while that corner is occupied.
- An empty room goes dark after its presence demotion.
- Transit rooms light *with* whoever walks through, at
  `transit_dim_frac` (0.9) of normal brightness — regardless of lux.

## Heating

- Occupied → **comfort** (`comfort_temp`, default 21 °C, or the value
  the house learned from your thermostat turning).
- Empty for less than `eco_delay_min` (30) → the last preset *holds* —
  who only visits the garden comes back into a warm room.
- Empty longer → **eco** (`eco_delta` = 2 °C below comfort). Empty means
  *measured* empty: while no presence source actually reports (none
  assigned, or only unavailable ones), no absence clock runs and Auto
  stays on the schedule's face — unknown is not absence (D-2026-128).
- A return is expected (learned rhythm, `reheat_lead_min` 45 min plus
  the learned ramp and `resume_buffer_min` 20) → the house pre-heats so
  that it is warm *at* arrival.
- Anti-thrash: `setback_hysteresis_k` 0.5 K, `preset_hold_min` 30,
  `max_changes_per_day` 12, and nothing ever drops below `frost_min`
  (5 °C).

## Shading

The full sun logic: a cover moves only when the sun geometrically hits
its glass (elevation band + facing sector), the weather positively says
sun, and the room is actually bright (`shade_lux_min` 2000 lx → 0
demand, `shade_lux_max` 20000 lx → full demand). Target position
`shade_position` (40 %), clamped per window. Open window → covers go to
`vent_position` (20, or the opening's own pin); open door → fully up.
Each opening follows the room's night rhythm (D-2026-89) or runs its
own schedule — close at dusk, dark or the night rest, open at dawn,
morning light or its end, or fixed times.

## Notifications

Everything gets through, politely: pushes at `info`, speakers may
announce (ducked, rate-limited, silent during night rest).

## Fine points

- **Bedroom morning:** blackout covers open at their `up_at` trigger —
  default `follow`, the room's rhythm, which itself defaults to `dawn`
  (sun at −6°, the first grey light — and it only has the say while the
  sun climbs, D-2026-91). Bedrooms usually set
  `morning` (+6°, later) and always respect the wake gate:
  nobody is woken by a blind (see [sleep.md](sleep.md)).
- **Consideration:** while the room still sleeps — its own night, by
  wake logic or auto night (see [sleep.md](sleep.md)) — night lamps only
  at `consideration_dim_pct` (12 %), no main light, heating stays at
  sleep level.

---

← [Modes overview](README.md) · [Project README](../../README.md)
