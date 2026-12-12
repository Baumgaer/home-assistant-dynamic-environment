# Manual — the house keeps its hands off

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

When holds do end — by service (`release_override`), by the 12 h
horizon, or by a confirmed empty room — the house re-asserts its
current target, opening included (D-2026-82).

## Transit rooms

Hallways derive their mode from the rooms they connect; Manual rooms
are invisible to that derivation — a bedroom you put in Manual doesn't
silently turn the hallway into Manual too.
