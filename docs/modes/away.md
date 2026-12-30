# 🚪 Away — the house on watch

**What it is.** Nobody is home. Nothing burns that doesn't have to, but
the house still lives: the night still falls, the blinds still close,
alarms still get through. The house enters Away when presence says the
last person left, when the alarm is armed away, from a time profile —
or when you pick it on the house select.

## Lighting

- **All lights stay off** — even in a room that reports motion. An
  occupied room under Away is either a false signal or something you'll
  want to know about; the diagnostics show it either way.
- If you are home but want dark rooms anyway, that's `Sleep` or a room
  select — Away really means *gone*.

## Heating

- The **absence ladder** decides how deep it goes: the first
  `quick_trip_min` (30) minutes of Away hold the temperature exactly
  where it was — the shopping trip costs nothing. Then rooms ecool,
  and only past `eco_deep_min` (60) do they drop to **eco_deep**:
  `eco_deep_delta` (5 °C) below comfort — 16 °C at the defaults. A room
  where someone sleeps (a consideration side) stays at plain eco so
  nobody freezes. The Away minutes keep counting across restarts.
- **Learned pre-heating is the way back warm:** the house learns when
  you usually return and starts early enough (`reheat_lead_min` 45,
  learned ramp in K/h, `resume_buffer_min` 20 on top) to be comfortable
  at arrival. A manual `Away` that turns out to be a quick trip costs
  nothing you can't undo by picking `Auto` when you walk in.
- `frost_min` (5 °C) is the floor under everything, holidays included.

## Shading

Away changes nothing here — deliberately. The sun shines on an empty
house too: **sun shading keeps working** (furniture and screens don't
care who's home, and the afternoon heat does too), and the **night
schedules keep running**: openings close at dusk and stay down. A cover
released from a manual hold during Away re-joins the rhythm — in
darkness that means closing, never opening.

## Notifications

Pushes arrive at `info` level, **speakers stay off** (an empty house
shouldn't talk to itself). `critical` messages — water leak, alarm —
always break through, night rest included.

## Fine points

- The house only truly counts itself empty if presence says so; a single
  `person.*` on `home` holds it at `Auto`. Alarm panels override this.
- Away is the ideal cleaning window: the calendar decides the day, and
  an empty house is exactly when the robot should run.

---

← [Modes overview](README.md) · [Project README](../../README.md)
