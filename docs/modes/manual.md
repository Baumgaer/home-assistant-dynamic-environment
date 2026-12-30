# ✋ Manual — the house keeps its hands off

**What it is.** "I know what I'm doing tonight." On the **house select**
it stops every controller in every room; on a **room select**, just
that room. It is the one mode with a rank of its own outside the
precedence game: while Manual holds, nothing the sensors say moves an
actuator.

## What stops

- **Lighting, heating, shading, cleaning** — all controllers skip the
  area entirely. No circadian drift, no eco setback, no blackout close,
  no sun shading, no robot.
- **Monitors keep running:** presence, lux, diagnostics, the occupied
  sensors — the house watches and reports, it just doesn't act. The
  moment you leave Manual, everything is current again.
- **Notifications keep working** (pushes at `warning`, speakers off) —
  a water alarm does not stop because the lights did. Critical always
  passes.

## Manual vs. a hold

A **hold** is one device you touched; Manual is the whole area. They
compose: you can hold a single lamp while Auto runs the room, or pick
Manual and still operate everything by hand.

**Leaving Manual is a hand-back** — with one exception, by design:

- Picking any *other* mode on the same select releases the manual
  **holds** of that scope — the room itself on a room select, every
  room that **follows the house** on the house select; a room that
  holds its own mode (or its own Manual) keeps its holds, they are not
  the house's to give back. A mode pick is a deliberate "back to the
  rhythm".
- Picking **Manual itself does not** release holds: there, the house is
  told to keep its hands off, and releasing devices behind your back
  would be exactly the wrong kind of helpful.

When holds do end, the house re-asserts its current target, opening
included (D-2026-82). There are several ways a hold ends, and the clock
is deliberately the least of them (D-2026-115):

- **You hand it back** — `release_override` still gives a device (or a
  whole room) back right away, exactly as before (D-2026-53).
- **Agreement, unseen.** The moment the house currently wants *exactly*
  what the held device already reports — the blind closed to the night
  position, the lamp off in a bright room, the valve dialled to the
  ladder's own degree — the hold is over. A hand and a house that agree
  need no timer; giving a device back without moving it surprises
  nobody.
- **A mode page turn.** When a following room is *carried* into a new
  mode by the house's own rhythm (Auto → Away as the household leaves,
  Sleep → Morning in the morning), the hand that arranged the old
  situation gives its devices back — the new situation belongs to the
  house. A room that spoke its own word is never carried anywhere, so
  its own select remains the only one that hands it back; picking
  *Manual* is no page turn either (see above).
- **A confirmed empty room** — presence has seen the holder leave
  (D-2026-32/81).
- **The window, as backstop.** `manual_release_h` (default 8 h,
  0 = off) still catches every hold none of the above released, so even
  a sensor-less room's device comes back someday.
- **Calmly, when the house sleeps.** None of the due returns above
  ever moves a device alone through the night — but how much a
  return must wait is decided by how loud it is, not by the clock
  (D-2026-152). While the house sleeps (or a room considers its
  night, or the house has just this moment woken): *silent* devices —
  lamps — go back at once, a lamp at its target makes no noise.
  *Quiet* devices — heating valves — go back wherever the room keeps
  no night; a room that keeps its night (someone measured in bed, a
  room tucked in, an inhabited room in the sleeping house) only
  forfeits its valve to the **night floor**: below the house's global
  floor (default 16 °C) the valve comes back on its own, as long as
  the automation would truly heat — a cold room outweighs one click.
  *Loud* devices — blinds, the cleaner, media, anything unknown —
  keep waiting: the hold stands and the return only *waits*, riding
  the automation's next movement of its kind or coming back at the
  next mode page of the awake house; the page of the wake tick itself
  still counts as quiet (D-2026-149). Riding home is silent
  (D-2026-151): the device goes back exactly where the hand left it —
  the hand-back never commands it to its standing target; the next
  plan moves it. Every kind carries a default class, and the device
  sheet may name another one per device (a silent blind motor, a
  clicking valve). The whole rule is one choice too: with *Quiet
  return by night* switched off, every device returns at its due
  moment, day and night. A release that moves nothing
  (agreement) and your own hand (`release_override`, a mode pick) are
  never held back.

And there is one thing none of these touch: the timed override window
(`set_override`) is your stated "hands off for N minutes" — only you,
or a mode pick, ends it early.

## Transit rooms

Hallways derive their mode from the rooms they connect; Manual rooms
are invisible to that derivation — a bedroom you put in Manual doesn't
silently turn the hallway into Manual too.

---

← [Modes overview](README.md) · [Project README](../../README.md)
