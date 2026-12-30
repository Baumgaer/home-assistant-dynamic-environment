# 🎭 Modes — how the house decides, and what each mode means

The house always runs in exactly **one mode**, and every room follows it
unless it has its own will. This folder explains each mode in detail;
this file explains the machinery in front of them.

## Who decides the mode

The house mode is resolved from five sources — the first active one
wins, and `sensor.dynamic_environment_house_mode_source` tells you which
one it was:

1. **`manual`** — anything other than `Auto` on the house mode select
   pins that mode until you set it back.
2. **`alarm`** — your alarm panel: the *armed-away* state maps to
   `Away`, `armed_home`/`armed_night` map to `Sleep`.
3. **`time`** — the first time profile whose window contains now. A
   profile may carry `when`/`unless` condition stacks: it speaks inside
   its window only while one `when` node holds and no `unless` node
   does — a profile whose conditions don't bite is simply skipped and
   the next profile, or presence, decides (D-2026-122).
4. **`night`** — the collective night (D-2026-134): with it switched
   on, the house turns in as soon as only sleeping bedrooms are still
   occupied, and wakes again with its last sleeper (D-2026-150).
5. **`presence`** — somebody home ⇒ `Auto`, everybody gone ⇒ `Away`.

**Sleep gate.** When `time`, `alarm` or `night` wants `Sleep` but a
sleep-gate condition holds (e.g. “the bedroom speaker is still
playing”), the house waits — the source reads `gate` and the mode stays
what it was. Pick `Sleep` yourself on the select and the gate is
skipped: a hand-picked mode never waits.

**Hypothetical mode.** The selects tell you a room's *will*;
`sensor.dynamic_environment_house_mode_hypothetical` and the matching
sensor on every room tell you what **Auto** would make of this very
moment — alarm, time, night and presence, the sleep gate included, every
select unheard (D-2026-120). And it names the *day's face*, not the
bare machine word (D-2026-121): where the theory says `Auto`, the
sensor reads `Morning` through the configured wake bands, `Active` on
the bright plateau, `Evening` on the descent and `Ambience` at the
curve's floor; a room long empty and actually running its setback
honestly shows `Eco`. A room where somebody actually sleeps quotes its
own night: `Sleep`, even while the house already wears `Morning`
(D-2026-124). The `base` attribute keeps the unrefined
resolution behind the face. Where a room went its own way (*Manual*,
an explicit mode), its sensor still quotes the theory; actual and
hypothetical disagreeing is exactly the room's own will showing —
and the *actual* has a voice of its own too: the room's
effective-mode sensor shows the resolved mode right there
(D-2026-126).

**Mode scripts.** Entering any mode fires its script or scene (the mode
scripts list) — including when the house slips into the mode by itself.
One script per mode: entering the mode is the whole trigger, and what
happens in the moment is the script's own decision (D-2026-118).

## Room modes

Every room has its own select on top of the house mode:

- **Follow house** — do what the house mode says (the default).
- one of the **twelve real modes** — this room’s own will.
- **Manual** — this room alone stops being controlled.

Transit rooms (hallways, stairs) default to **Auto (derive)**: they take
the *strongest* mode demanded by the inhabited rooms they connect —
`Away`/`Holiday`/`Sleep` outrank `Eco` and `Morning`, which outrank
`Auto` and `Evening`, then `Active`, then `Focus` and `Film`, and
`Ambience`, `Party` sit on top. A Manual room is invisible to the
derivation. `mixed` rooms (kitchen, bathroom) promote to full living
space after ~10 min of use and fall back after ~15 min of quiet.

> [!NOTE]
> `Morning`, `Focus`, `Film`, `Ambience` and `Party` are **not offered
> on the house select** — they are reachable through time profiles and
> per-room selects.

## Holds: when you touch something yourself

The moment you operate a lamp, cover or thermostat yourself, the house
holds *that device* and keeps its hands off — everything else continues
as usual. A hold ends when

- the room is **seen empty** again (only for rooms whose presence sensor
  also noticed you there — a hold in a sensor-less room is never released
  by an “empty” reading),
- the **auto-release horizon** (`manual_release_h`, default 8 h) passes,
- you call `dynamic_environment.release_override`, or
- you **pick a mode** on the house or room select (Manual excepted) — a
  mode pick is a deliberate hand-back.

Release means *back into the automatic flow*: the house re-asserts its
currently computed target, opening included. A blackout cover released
into darkness closes again; a blind with no demand rises. Details:
decisions D-2026-81/82.

## The night rest

The night rest (default **22:30 – 06:30**) is a clock window, not a mode:
loudspeakers go silent for non-critical announcements and the whole
evening programme gets its frame. The per-opening shading trigger
`night_rest` is stricter: it waits for the actual **Sleep mode** — which
the sleep gate can defer.

## The modes

| Mode | In one line | Detail |
|---|---|---|
| ✨ Auto | the full programme, following sun and presence | [auto.md](auto.md) |
| 🌅 Morning | the warm ramp: gentle light, heat already coming | [morgen.md](morgen.md) |
| ☀️ Active | the bright day — circadian light, no ambient lamps | [aktiv.md](aktiv.md) |
| 🌇 Evening | the warm descent, capped and cosy | [abend.md](abend.md) |
| 🍃 Eco | comfort while you're there, saving while you're not | [eco.md](eco.md) |
| 🚪 Away | the house on watch — nothing burns, the night still happens | [away.md](away.md) |
| 🏖️ Holiday | long absence — deep setback at once, maybe a lit evening | [ferien.md](ferien.md) |
| 🌙 Sleep | dark, quiet, cool — nothing wakes anybody | [sleep.md](sleep.md) |
| 🎯 Focus | bright, white working light | [focus.md](focus.md) |
| 🎬 Film | a step darker than Ambience, covers down, speaker out | [kino.md](kino.md) |
| 🕯️ Ambience | only soft indirect light, warm and low | [ambience.md](ambience.md) |
| 🎉 Party | warm ambient glow with a touch of colour | [party.md](party.md) |
| ✋ Manual | the house keeps its hands off everything | [manual.md](manual.md) |

Morning, Active and Evening are the *ramps and plateau of the day* —
the same circadian curve seen from one side (D-2026-121). That is why
the hypothetical sensor names them so readily: they are what Auto's
curve already looks like at that hour. A room still living its night
does not wear the day though: somebody measured in bed, or a morning
the wake gate still holds shut, makes it *Sleep* (D-2026-124) —
and a dark bed during the wake band counts as night, not as morning
(D-2026-129).

---

← [Project README](../../README.md)
