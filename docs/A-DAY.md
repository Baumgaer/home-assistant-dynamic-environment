# 🕰️ A day with the house

What the defaults actually do from midnight to midnight. All numbers
are tunable per room; the defaults are in parentheses. The mode
mechanics behind each moment: [modes/](modes/README.md).

🌌 **Deep night.** The blackout has the windows closed
(`night_blind_position` 100 %, if the opening follows the night rest).
Speakers are silent since the night rest window began (22:30), night
lamps — and only they — carry a faint path at ≤20 % when someone
crosses a dark room. Heating holds the sleep preset, 2.5 °C below
comfort.

🥱 **Early morning, someone stirs.** One person is already up while
another still sleeps. Rooms where the night has not ended switch to
*consideration*: night lamps only at 12 %, no main light, heating stays
at sleep level, speakers keep quiet — not on a separate clock but as
long as the room's own night holds (wake window, alarm), ending the
moment a bed reports empty or the band runs out. The early riser gets
normal light in the kitchen; only the sleeping rooms stay in the dark.

🌄 **Dawn.** At sun elevation −6° — the first grey light — the *dawn*
trigger fires while the sun climbs; everywhere except rooms whose
openings wait for `morning` (+6°) or a fixed time. And even then the
**wake gate** decides: in bedrooms, the blind stays down until the
person's alarm entity rang, the bed reads empty, or the *to* of their
wake time passes — a configured **alarm snooze** (D-2026-117) makes a
ringing alarm hold the night for its minutes instead, so the morning
follows the alarm rather than racing it. A set alarm outranks the wake
window (D-2026-185/186): a phone whose next alarm is known holds the
night until it has been answered — blinds never rise against an alarm
that still speaks or re-rings, and a wake window's *to* only rules a
morning no alarm was called for; noon ends the courtesy whatever still
stands armed, so late sleepers sleep in. The bedroom heats up toward
that moment — waking counts as arriving.

☕ **Morning.** The first motion in the bathroom lights it fully for a
short visit; the kitchen — a *mixed* room — promotes to a full living
space after 10 minutes of real presence, with the whole lighting and
heating programme. Blinds rise with the gate released; the morning
lift is the last opening of the night rhythm.

🚪 **Away.** The last person leaves; presence (or the armed alarm)
drops the house into `Away`. Lights stay dark even when the cat reports
motion, heating steps down to the deep setback (comfort −5 °C) while
the pre-heat learning already computes when to start warming for the
usual return — ramp, plus a 20-minute safety buffer. Cleaning runs inside
the windows the cleaning calendar books, once per room, and only while
the room — and the passages to it — read free of people. Dust itself is
an order: a room whose dust clock has outlived its dust days asks for a
pass in the floor's next open window even when nobody has lived in it
for three weeks (D-2026-176) — holiday never means ruin. The robot asks
first, in the room's own words if it has any, and an attempt that never
got cleaning — robot stuck — retries after the floor's delay until the
booking's attempts are used up. And when the robot comes home it gets
its rest before the next order: a still-landing robot swallows commands
and cleans the wrong room, so queued rooms wait politely (D-2026-127).
A room the robot cannot even reach is never driven into: if the room
has a text for it, it asks once to have the way opened, and goes as
soon as the way frees itself. Beyond its own texts the robot says
nothing — a cleaning that failed needs no audience; it shows on the
sensors. The dashboard plans rooms, takes them back off and may pause
and resume a run in flight: the cleaning-queue sensor shows what runs
in which order, and a paused robot reads `paused` in its room until it
goes on. One robot serving several rooms is one whole-house pass — it
counts for the rooms booked while it is out, and a room booked for
later still gets its own run (D-2026-116); a run you pause and then
stop is a decision, not a failure, so the robot is not sent back out
behind it.

☀️ **Sunny afternoon.** The west window reports sun: elevation inside
its band, azimuth inside its sector, the weather entity positively
sunny. The room measures 14 000 lx — between the demand floor
(2 000 lx) and ceiling (20 000 lx) — so the blind glides to roughly
half of its 40 % target. A cloud passes; nothing twitches (dead band +
15-minute settle). Somebody opens the window a minute later — the blind
lifts to the vent position (20 %) and the room's heating thinks down
after 5 minutes of truly open window. The hallway door stands open:
every blind in that room goes fully up so no drive fights a draught —
and the blackout latch clears so tonight's close still happens.

🌆 **Dusk.** Openings with the default schedule follow the room's
rhythm — by default they close at dusk (−1°; a room that picks *when
dark* waits for −6°). The circadian curve has long since descended;
lamps take over as the lux band demands.

🍷 **Evening, your hands on things.** You dim the dining lamp for
dinner — the house holds *that lamp* and everything else keeps running.
Hours later you pick `Auto` on the house select: the pick releases your
holds and the lamp returns to the rhythm — with the current demand
asserted, opening included. (Blackout outranks the sun: a cover
released into darkness closes, never climbs.)

🌙 **Night.** A time profile asks for `Sleep` at 22:45, but the sleep
gate ("bedroom speaker is playing") holds it — the house waits, shows
`gate` as its mode source, and eases into Sleep when the music ends.
Night falls; the cycle starts again.

---

← [Project README](../README.md)
