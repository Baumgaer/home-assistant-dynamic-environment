# 🌙 Sleep — dark, quiet, cool

**What it is.** The night programme. Reachable from the house select,
from a time profile ("23:00–06:00"), from the alarm (`armed_home` /
`armed_night`) — or per room. Everything in this mode is built around
one promise: **nothing wakes anybody**.

## Lighting

- Only **night-type lamps** participate, and only when the room is both
  occupied *and* dark — you get a faint path to the bathroom, not a
  concert hall. Brightness cap: `night_dim_cap` (20 %).
- Main, ambient and task lamps stay out. If you want light anyway,
  touch it yourself — a manual hold is always stronger (see
  [README](README.md#holds-when-you-touch-something-yourself)).

## Heating

- Occupied rooms go to the **sleep** preset: `sleep_delta` (2.5 °C)
  below comfort — cool but comfortable under a duvet.
- Bedrooms stay in sleep setback while the wake gate is on, even if the
  house mode has already moved on — the room warms up *with* waking,
  not before.

## Shading — the morning is the hard part

- Night blackout closes the openings that follow the night rest
  (`night_blind_position`, default fully closed).
- The morning opening waits for two things: the sun past the opening's
  `up_at` trigger **and** the wake gate clear. The gate follows each
  sleeper's **wake times** — bands of weekdays with a from–to span
  (D-2026-90). Until the *from* the night still rules; an alarm that
  **rang** or a bed sensor **measurably reading empty** releases earlier
  (D-2026-129: a dark sensor is not an empty bed); by the
  *to* the night is over for good, whatever still lies there. A
  snoozed alarm (D-2026-117) is the exception that keeps the night:
  from its first ring the gate holds for `alarm_snooze_min` minutes,
  past the *to* too — the morning begins when the snooze has run out
  (or the alarm is still ringing then). No band
  for the day: nothing holds — a dark bed without a band would have
  nothing to end the night, so it must not hold it either (D-2026-129).
- Once the bedroom's night has **proven** over — an alarm rang and ran
  out, a bed read empty, a wake band ended — the room's *personal*
  waiting falls (D-2026-130): a fixed up time is struck (the opening
  rises at once) and a `morning` (+6°) wish relaxes to dawn — both
  were spoken for the sleeper, and the sleeper is up. What no morning
  can ever waive is the dark: opening before the dawn line stays the
  sun's decision alone. A day nothing could hold on (no band, no
  sleeper) knows no morning — the fixed time then stands untouched.
- Triggers to choose per opening: `follow` (the room's rhythm — the
  default), or its own: `dawn` (sun at −6°, opens at the first grey
  light while the sun climbs, D-2026-91), `morning` (+6°, later and
  brighter), `night_rest`
  (waits for Sleep mode to end), or a fixed time.

## Notifications

- Pushes at **critical** urgency only; speakers silent. The house saves
  its opinions for the morning.

## Consideration — the room's own night

While somebody is still sleeping in a room, the room takes care: night
lamps only at `consideration_dim_pct` (12 %), no main light, speakers off,
heating stays at sleep level, the robot waits. Consideration is not a
second concept next to the night — it *is* the room's own night (D-2026-136):
somebody measured in bed whose morning the wake logic still holds shut
(wake band, alarm, dark bed), or a room that tucked itself in (auto night).
No bed sensor is required and nothing is to set: the wake window the house
already has is the whole configuration. It ends the moment the night ends —
a bed reports empty, the alarm has run, the band is through. The rest of
the house may have woken long since; the sleeping room does not have to
agree yet.

## Sleep gate

A `time`- or `alarm`-driven Sleep entry can be held back while its gate
conditions hold (e.g. "bedroom speaker is playing" for 10 min) — the
house waits and shows `gate` as mode source. Picking Sleep yourself
skips the gate.

## Auto night — the room goes to bed on its own

Per room and switched off by default, the room can declare its own
Sleep without the house being asked (D-2026-131). Two engines share
one latch, and both only ever read measurements:

- **The witness.** Inside the night window, a bed side that reads
  occupied for `sleep_confirm_min` (5) minutes in one stretch tucks
  the room in — a quick fetch never adds up, the clock starts fresh
  with every getting-in.
- **The plan.** No bed sensor, or none that reports: `sleep_fallback_min`
  (30) minutes of the room's silence — no speaker playing, no night
  gate holding — is plain readiness, and the window's opening tucks
  the room in. A dark sensor is neither witness nor veto; the plan
  carries it (D-2026-128/129 doctrine).

The room's night gate (and its speakers) are a **veto, not a
trigger**: they keep the night from beginning, they never have to.
Once the room sleeps, the veto no longer bites — whoever switched on
the radio at midnight has not opened a door back out. One exemption:
a speaker may be declared a **sleep aid** (white noise, a sleep
soundtrack) — it plays *for* sleep, so it never vetoes (D-2026-131).

Release reads measurements too: a bed *measurably* empty for
`sleep_release_min` (25) gives the room back to the house; otherwise
the night window's own end does. The room's own select pick, `Manual`
and an empty house (`Away`) always stand above the auto night.

## Collective night — the house turns in with its bedrooms

Off by default (D-2026-134): once **a bedroom has gone to sleep**,
Auto says Sleep for the whole house — source `night`. Bedrooms are
the rooms of class *inhabited*; mixed and transit rooms are never
bedrooms. The house gets up with its bedrooms again — when the last
sleeper rises, the night is over (D-2026-150).

Whoever is up elsewhere **never wakes the household; they wake their
own room** (D-2026-150): it lives Auto's own face of the moment —
lights, warmth, the hour's calm — until it gives up and follows the
house back into the night. Whether a room is up answers the room's
class alone: an *inhabited* room is up with measured presence **or** a
player running in it; a *mixed* room only while it is genuinely lived
in — promoted presence, or a player that has stayed as long as
presence would need (where no presence witness exists, the radio is
the witness — but a witness who stays, not a doorbell); a *transit*
room is never up beyond its own derived glow. A declared sleep aid
plays for sleep and never counts (D-2026-131), a room with someone
measured in bed sleeps, it does not watch, and unknown is never
occupied (D-2026-128).

A bedroom counts with a reason of its own to sleep: its auto night
(D above) or a hand's pick on its select. The house night never feeds
on rooms it put to sleep itself. The global sleep gate (D-2026-42)
defers the collective night at the door like time and alarm, and any
hand's pick, the alarm or an empty house stand above it throughout.

---

← [Modes overview](README.md) · [Project README](../../README.md)
