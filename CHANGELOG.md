# Changelog

All notable changes to this project are documented here; the decision log
with rationale lives in [docs/decisions.md](docs/decisions.md).

## Unreleased

### Added
- **The editor now says where you are.** Card heads stick under the
  top bar while their card is on screen, level beneath level, each
  with a hand's width of air above — the
  global settings, floors and their shared cleaning, rooms and their
  own cards, controllers and people all keep their label in sight — a
  deep scroll through the house no longer loses its place, in the
  spirit of an editor's file tree (D-2026-175).
- **The robot now cleans when rooms are dirty, not when the clock
  says so.** Each room reads its dirt 0–100 %: how much it has been
  used since the last clean — hallways weigh heavier, and the new
  *carpeted* and *pet's corner* room flags weigh it up further — and
  a plain dust clock that fills even with nobody home. A booked room
  that is not dirty is silently spared: no attempt, no mark, no
  message, and it stays schedulable the same day as dirt gathers.
  On holiday the robot rides less, never more, yet the house still
  gets its weekly dust clean. Journeys run dirt-first (nearer rooms
  break ties), and a room whose own event starts within the new
  *Early Clean Lead* (default 3 h) rides along with a journey the
  robot begins anyway — it never begins one. Watch it think:
  `sensor.<room>_dirt` (D-2026-174).
- **The robot now waits for sleepers it can be heard from.** Cleaning
  no longer starts while a sleeping, wake-held or just-tucked-in room
  reaches the target acoustically: through unwatched passages, through
  open doors, and through any part of the house the passage graph does
  not map at all (silence unknowns stay loud). A shut door contact
  proves the noise stays away and frees the run; a run already under
  way heads home when a sleeper appears, and the owed order simply
  waits — protection delays, never cancels (D-2026-173).
- **The cleaning calendar now books the day, not the minute.** A room
  whose booked event ended while it was occupied — or whose retry was
  still waiting — is no longer forgotten when the window closes: the
  day carries the order and sends the robot as soon as the room is
  empty and its way is free, even after the event. Night rest is the
  hard end: the robot never starts on its own during it, and an order
  the day could not serve ends there quietly — only the diagnostics
  say so (D-2026-172). Cleaning still never begins *before* an event;
  an explicit dispatch may always send the robot.
- **A passage may go unwatched.** Doorways between rooms no longer need
  a contact sensor to belong to the graph: a passage without a sensor
  always counts as walkable — the robot drives through it, nothing is
  ever asked about it — and its two rooms always count as audible
  neighbours of each other (D-2026-171). The editor only asks for the
  rooms now; the sensor remains what it was: an optional watcher that
  can prove a way blocked.
- **Sky and brightness may now come from two weather sources.** The
  household's new weather.com sky reports its location more accurately
  than the old one — but it never reports outdoor brightness, and
  brightness is evidence the sun-shading story likes to have. The
  sources card therefore grew an optional "Outdoor brightness" pick:
  a light sensor or any weather entity that carries brightness (met.no
  does, under its own name and the generic one alike), with the sky
  entity's own value as fallback. And both services report the sun's
  strength as a UV index — it now stands in the house as a new fact
  for rules (D-2026-169).

### Changed
- **The pass-through brightness is now a plain percent.** The hallway
  pass-through brightness used to be typed as a factor — "0.9?" — a
  number no one reads at a glance while every neighbouring field says
  percent. It now reads and takes percent everywhere (90 %), while the
  configuration file keeps storing the factor the engine multiplies
  with — nothing to migrate (D-2026-168).
- **The eyedropper is everywhere the lighting asks.** Two lamp fields
  still lacked it: the sleeping-room brightness floor now adopts the
  room's current lamp brightness, and the ambient-light distance adopts
  the gap between the room's main and its indirect lamps as they shine
  right now. And the pass-through brightness adopts the lamps too —
  the household tunes it by walking through dimmed rooms until it
  feels right, then wants to keep exactly that. Together with the
  brightness bounds, every lighting number can now be taken from the
  lamps with one click (D-2026-168).
- **Windows can now witness their own sun.** Whether the sun shines on
  a window used to be guessed from one sky report for the whole house.
  A window can now carry a *Direct sun sensor* — an outdoor brightness
  sensor on its own wall: while it reports, it decides alone, over the
  wall or not. A lit wall shades at full depth even under a grey sky;
  a shady wall keeps the blind up even when the forecast claims sun,
  and lets go only as calmly as a passing cloud does. Without a
  reading everything stays as it was (D-2026-163).
- **Eyedroppers adopt measured values.** A small eyedropper now sits
  beside every field whose number the house measures just now:
  brightness and shading bounds, the lamp bounds and the ducking
  level, the announcement volume, shading, night and ventilation
  positions, each window's own travel limits, the comfort temperature,
  rule-condition values (the eyedropper reads exactly the entity the row
  picked), and in the sun dialogs the sun's current height and place.
  One click adopts what is measured just now, in the field's own units.
  "Oh, this bright?" becomes the shading threshold in a click, and a
  blind left at a position that felt right becomes the proven shading
  depth. Where a room's own sensors are silent, its brightness and
  temperature fall back to what the integration measures for the room.
  And the eyedropper never hides: where there is genuinely nothing to
  take just now it stays visible but dormant — greyed and disabled,
  with a tooltip that says so — so the feature is always discoverable
  (D-2026-164, D-2026-165, D-2026-166, D-2026-167).
- **Winter shades again — just half as eagerly.** A room that is
  heating no longer throws sun shading overboard completely: against a
  bright winter noon the blinds now come down to half the summer
  demand instead of staying fully open. The free warmth still largely
  gets in, the glaring noon gets its shade, and a person sitting in
  the low sun is still shielded at full strength (refines D-2026-158,
  D-2026-161).
- **The robot now cleans the booked rooms in one journey.** Rooms whose
  calendars open at the same time used to send the vacuum back to its
  dock after *every* room — dust bin, mop wash, the whole ceremony,
  several times per evening. A queue is one journey now: every booked
  room that is ready travels in the same order, one after the other,
  and the dock chore happens once at the end. Rooms with a promised
  preparation announcement keep their own announced journey; a room
  the household sent by hand always rides along (D-2026-159).
- **Blinds can now start shading under a partly cloudy sky.** Without a
  brightness sensor in the room, only a clear sky used to count as sun
  — deliberately, so clouds never close a blind by guesswork. Rooms
  whose sun keeps breaking through the clouds can lift that hedge from
  now on, per room, under the shading settings: *Shade under a partly
  cloudy sky too*. It applies at a reduced demand — an unmeasured room
  shades moderately, never fully — and a truly grey sky still never
  shades anywhere (D-2026-160).
- **In winter the sun heats — the shading stops hiding from it.** A
  room that is heating now gets the low winter sun through the window
  instead of a closing blind: the free warmth is worth more than the
  shade, and the blinds rise for it on their own. The weather entity's
  outdoor temperature is the season (no calendar), and the room itself
  decides: once it sits clearly above its wanted temperature, or the
  low sun blinds someone standing in the room, shading returns —
  sector-local, only the blinded window closes, the rest keeps heating
  — and when the room empties or mild weather arrives, everything
  behaves as it always did. Nights are untouched: the night still
  closes the blinds (D-2026-157). Let it in by day, shut it in by
  night (D-2026-158).
- **The night may finish a half-closed blind.** When a room empties,
  its blinds now go back to the automation *aloud* and the night's own
  pass closes them — even in a house that is already asleep: an empty
  room wakes nobody, and whoever left the blind half down trusted the
  house to finish it. Rooms whose emptiness no sensor can see get the
  same trust at their release hour: a blind last seen travelling *down*
  is finished downward when the night wants it closed anyway. Three
  bounds: the night never opens a blind, never closes one over an open
  window, and never turns a hand that pulled the blind up — and rooms
  that keep their night (bedrooms) stay exactly as quiet as before
  (D-2026-157).
- **Groups now follow the house live.** A group is created the moment
  its first device appears in a room and retired the moment its last
  one leaves — no reload, no controller switch to flip first. A lamp
  whose integration joins late (the usual boot order) or a device you
  move into a room now blooms its group on the spot, and the group
  disappears again when the device is gone (D-2026-156).
- **A configured device is the room's — and floors group too.** The
  groups now also count what the owner configured for a room in the
  editor, not only what Home Assistant placed in its area: the lamps
  and blinds you assigned to a room get their group even before they
  are clamped and even if Home Assistant never put them in an area
  (opt-outs and *no role* facts still stay out). Groups are built for
  activated rooms only — a room you switched off builds nothing. And
  floors get their own aggregates above the rooms — one *Lights* and
  one *Rollos* group per storey, the union of its rooms — so the
  dashboard can grab a whole floor (D-2026-155).
- **Groups follow the room, not the armament.** The dashboard helper
  groups (D-2026-125) now form for every room whatever its controllers
  are armed for: a room that switched lighting off still gathers its
  lamps into a *Lights* group with a real slider — the group is a
  handle for cards, not a controller — so room dashboards can start
  from the groups today. Opted-out and *no role* devices stay out, and
  a room without lighting stays unlit: no hand on its lamps starts a
  hold (D-2026-154).
- **Perception is unconditional; action stays a choice.** Roles that
  only *report* — presence, illuminance and the new **room
  temperature** — are now discovered in every room, whatever
  controllers there are armed: every configured room reports its full
  set of facts wherever sensors live, and the room's fact entities
  become a dashboard- and rules-grade picture of the house. Rooms
  without a radiator valve no longer stay silent about their own
  temperature: the median of the room's thermometers becomes the room
  temperature (a valve that reports keeps the lead). Hardware that
  reports about itself — a motion sensor's chip temperature — and
  anything filed under *no role* stay out (D-2026-153).
- **A return makes no more noise than it must.** The calm release
  (D-2026-149) now knows device classes: lamps are *silent* and
  always return at night — a lamp at its target is no noise. Heating
  valves are *quiet* and return wherever the room keeps no night;
  blinds, the cleaner and media stay *loud* and wait for a movement
  of their kind. The device sheet can name another **noise class**
  per device (a silent-blind motor, a clicking valve). And room
  health never sleeps: below the new global **night floor** (default
  16 °C — old buildings may want it warmer) a room fetches its
  waiting heating valve back on its own, as long as the automation
  would truly heat. One switch — *Quiet return by night* — turns the
  waiting itself off (D-2026-152).
- **The house calms down at night.** Two settings retired, and the
  house answers both their questions itself. Whether a room counts
  as lived in — rather than only crossed — is now the rooms' classes
  alone; the grace-minute stopwatch (*House wakes after*) is gone.
  And a hand-operated device never returns alone through the night:
  when its return falls due while the household sleeps, the device
  does not move — it waits and rides along with the automation's next
  movement of its kind, or comes back at the next mode change of the
  awake house. The *Return during the night* checkboxes retired with
  it: lamps, radiators and blinds all obey the same calm rule
  (D-2026-149).
- **Whoever is up lives their own room.** A watcher outside the
  bedrooms no longer wakes the whole house — the kitchen light at
  midnight did not have to mean blackout lifted everywhere. The
  house sleeps with its bedrooms and gets up with them, and a room
  that is genuinely lived in during the night wakes *itself*: it
  lives the hour — lights, warmth, calm — while the rest of the
  house keeps sleeping, and follows the house back into the night
  when it empties (D-2026-150).

### Fixed
- **The seams and the save bar got a real background at last.** The
  panel painted them with a theme colour that HA does not define, so
  both came out fully transparent — content streamed through the
  seams between pinned heads and behind the *Save changes* bar. They
  now use HA's real page colour, and a panel check forbids painting
  with phantom theme variables (D-2026-175).
- **Zones fit a phone.** The *Sleep zone* flag moved below the name,
  leaving the name line to what belongs there — the name and its
  delete button (D-2026-74).
- **Passages save without a watching sensor now.** Watching a
  transition has been optional all along, yet the editor sent the
  untouched watcher field as an empty string and the whole save was
  refused. An empty field now means *unwatched*, half-typed rows keep
  to the browser, the delete button sits beside the sensor picker
  instead of stranded on a line below, and every passage wears the
  same card a zone does — picker, trash and room chips gathered as
  one household item (D-2026-171).
- **Stuck heads stick to the right edge, and the save button stays on
  top.** Rooms and controllers now truly stay pinned: the fold
  animation's clipping box, which silently swallowed nested heads'
  stickiness, now only clips during its brief animation. Stacking uses
  the card heads' real height, measured when the heads are built — a
  card head with delete button stands taller than the plain shelf
  head — so rooms stick under the floor head and controllers under the
  room head, a hand's width of air between the levels — and the air
  stays clean: every lower head wears an apron of plain background
  that closes the seam to the head above, so nothing flows through
  the gaps any more — and the apron reaches a little under the head
  above, so the seam stays sealed even while a phone is scrolling,
  when the pinned heads snap to the pixel grid on their own.
  A leaving head
  now slides under the heads above instead of smearing over them, and
  the *Save changes* bar keeps its rank above every head that scrolls
  past. Pinned heads also stay solid under the cursor: the hover tint
  lies over the card colour instead of replacing it, and switched-off
  cards fade their content, not their head — no more cards shining
  *through* a head as if they overlapped it (D-2026-175).
- **Two headings now explain themselves.** *Before each attempt* and
  *Dirt sources* carry a description of their own, like every other
  heading in the room's cleaning section (D-2026-174).
- **The dirt settings speak the household's language, in their own
  place.** *Dust days*, *Dirt threshold* and *Early clean lead* showed
  as bare English keys without a word of help in the room's cleaning
  section — they now carry translated names and explanations. And the
  two dirt witnesses got a home of their own: *Carpeted room* and
  *Pet's corner* now sit together under **Dirt sources**
  (*Schmutzverursacher*), each with its own description, instead of
  dangling unnamed under the announcement settings (D-2026-174).
- **Saving settings no longer re-travels the night's open.** A plain
  *Save changes* click moved the blinds although nothing had been
  edited: fully open they came down a bit, shading ones flew fully up
  and back, and a blind let down by hand rose on its own. The save's
  show-the-configuration pass (D-2026-99) had the night rhythm re-
  travel its open latch over whatever stood under it — the sun path
  answered a shade in the same tick, and a hand position simply went
  up. A save now re-travels closes (a freshly saved night position
  shows at once, as ever); open positions belong to the sun and to the
  hand (D-2026-162).
- **The partly cloudy switch moved under the room's blinds.** It now
  sits right below the list of covers whose shading it softens, not
  above it (follow-up to D-2026-160).
- **The little compass in a blind's details now follows the big one.**
  Changing a window's direction on the big dial (say 90° → 45°) left
  the small dial in the row pointing at the old direction until the
  page was reopened; it is re-drawn with every change now. And the
  *"Shade under a partly cloudy sky too"* checkbox moved out from
  under *Night rhythm* into the sun-shading section, where a daytime
  comfort value belongs.
- **Releasing a heating valve now speaks again.** The heating
  controller remembered the last preset it had applied across the
  hand's turn — and when a released valve still stood under the same
  preset word, the anti-thrash gate swallowed the write the release
  exists for: the device came back to the automation on paper and
  stayed hand-set in the wall. The release now forgets the stamp, so
  the automation re-asserts its target at once; the silent night
  hand-back (D-2026-151) keeps its quiet by design (D-2026-152).
- **The waiting release hands back — it no longer fetches.** A
  hand-operated device that had waited through the household's sleep
  went back with the automation's next wave — but on its arrival the
  house pushed its standing target onto it, and a shutter closed by
  hand below its "never more closed than" ceiling found itself lifted
  to half open in the dark (living room, 07:06, and at every reload).
  The calm hand-back is now silent: the hold dissolves where the hand
  left the device, and the next plan — the morning, the next dusk —
  moves it. Daytime releases and the closing policy themselves are
  unchanged (D-2026-151).
- **An alarm that cannot ring is understood.** The phone or Echo alarm
  reports the next alarm as a moment in time and never appears as
  *on* in Home Assistant — a configured alarm of that kind silently
  never ended the night, and the blinds waited for the wake-up window
  however long the alarm had been rung. Now the reported moment
  counts as the ring once it has passed: the snooze starts at the
  alarm's own minute, and when it runs out the morning begins. A
  future time keeps the alarm armed as ever, and yesterday's
  dismissed timestamp stays silent (D-2026-148).
- **A switched-off robot no longer eats the plan.** Orders are only
  spoken to a robot that answers: while it reports itself offline, a
  queued room simply waits — nothing is dispatched, nothing fails, no
  day mark is stamped — and the moment the robot comes back the plan
  runs in order. Failed attempts also cleared their way too eagerly
  before: a hand-queued room's retry is now owed its floor's full
  attempts however the calendar stands, and a hand's cycle that still
  fails hands the day back, so the room's own booking gets its robot
  the same day. A retry that slept past its day dissolves instead of
  resuming someone else's old attempt count (D-2026-146).
- **A pause at the robot is a pause, not a failure.** Pressing pause
  at the device itself was judged a failed attempt — the retry sent
  the robot out again on its own, straight over the hand that stopped
  it. Robots spell that pause however they like (`idle`, even
  `error`); any robot that stops mid-run away from its dock is now
  read as paused: the run waits, its clocks stand, the room reads
  `paused`, and nothing restarts the robot until it moves by itself
  or the household ends the plan. Only a robot that never left its
  dock is a failed start, and a drive-back home stays an end
  (D-2026-145).
- **The night notices the tick it begins.** In the very moment the
  household fell asleep, a held device whose release window had run
  out could be handed back a beat before the night was seen — because
  the wait-out checked the mode as the previous tick had left it. It
  now reads the current one, so the tick that says Sleep keeps loud
  devices still, and hands them back at the first waking tick
  (D-2026-147).

### Changed
- **One clean a day — honestly.** A whole-house pass that cleaned has
  swept every room its robot serves; a room booked later the same day
  now reads "cleaned today" instead of getting the robot a second
  time. A hand-sent room always runs, but the plan never holds the
  same cleaning twice — and unscheduling a room that the current pass
  is carrying sends that pass home (D-2026-146).

### Added
- **Who may hand back by night is now a choice.** Hand-held devices
  whose release time passes during the night wait for the morning —
  but a thermostat quietly re-set or a lamp going dark disturb nobody
  in bed. A new **Return during the night** section in the *Manual
  control* card picks per controller which may still hand back while
  the house sleeps (default: Lighting and Heating; Blinds wait)
  (D-2026-144).

### Fixed
- **Nothing moves around a sleeping house.** The auto-release of
  hand-held devices expired straight through the night: a cover
  pulled down in the evening was taken back and moved at some hour
  past midnight while the house slept. The deadline now waits for
  the morning (D-2026-143).
- **The hypothetical mode no longer denies the night.** With the
  house asleep, a silent sleeper or a quick passage through the
  kitchen made every room's hypothetical read Ambiente at 04:45 —
  the theory now lives the latched night the house lives and ends it
  together with the house (D-2026-143).
- **The morning waits a moment for the alarm.** A wake window ending
  at the same minute the alarm rings could open the blinds before
  the ring's signal even arrived. An armed alarm that has not rung
  yet now gets a short overlap past the window's end; a ring within
  it runs the full snooze, silence still ends the morning (D-2026-143).

### Changed
- **The room's *cleaning* sensor now follows the household, not the
  dock.** It read `idle` while the robot was still crawling off its
  dock and never showed the preparation at all. Now: `preparing`
  while the household is asked to clear the way, `cleaning` from the
  moment the robot is dispatched, `paused` while the robot stands
  still mid-run, `idle` only when the run is over (D-2026-141).
- **A robot freed from under a chair carries on cleaning.** Away
  from its dock a caught robot blinks `idle` (or `error`) before it
  is free again — one such look is now a stumble, and only a second,
  unchanged one ends the run. When the robot moves again the stumble
  is forgiven outright: its run keeps the stopwatch, the queue lane
  and the retry it never lost (D-2026-141).
- **A blocked room now asks whoever sent the robot.** The
  "cannot get in - open the way" message only answered for
  calendar-booked rooms; a room queued by hand waited behind a shut
  door in silence. It asks now alike: once per waiting episode, at
  warning urgency, occupied rooms still never asking (D-2026-142).

### Fixed
- **A fresh cover no longer lies about taking part.** In a new room
  every cover row unchecked itself while the shading controller still
  drove all of them — the automatic covers follow the night's rest by
  default (D-2026-75), so an unchecked box that is not opted out is
  not excluded. The checkbox now reads active until the device is
  actually opted out; saving can no longer move a cover the editor
  showed as not taking part.
- **The preparation window no longer stumbles over its own lead.**
  A leftover from the German→English rename made every tick during a
  preparation window crash on a stale key — silently swallowed, but
  it starved the window's verdicts and filled the log with invisible
  tracebacks (D-2026-141).

### Changed
- **A robot that says ready waits for no timer.** Queueing rooms
  while the robot cleans always landed in the queue; the handover
  however still served the floor's *Rest after a run* even when the
  robot's own busy sensor had gone quiet. Robots that report a busy
  state on their device now take the next queued room the moment
  they report ready - the rest is the silent robots' fallback only,
  and a short internal landing settle (not a setting) guards the
  beat before a dock chore announces itself. Where the device meters
  the task, the cleaning percentage is the robot's own proof of a
  finished clean: 100 % earns a short real run as success instead of
  a misjudged drive-by, and the live percentage shows on the queue
  and the robot's plan sensor. A percentage only counts once the new
  run has lived under it - the finished task's carried-over 100
  certifies nothing and buries no retry (D-2026-140).
- **The editor speaks to strangers now.** Every label and help text in
  the environment editor was rewritten: plain professional wording
  instead of developer shorthand, and **no direct address anywhere** —
  no "you", no "Sie" or "du" — every string reads as an impersonal
  statement, in English and German alike. Terms were unified (one word
  for floor, robot, blind), option labels referenced inside help texts
  now read exactly as they appear on screen, and every configurable
  field finally carries its own explanation — the section heads, the
  device roles and the blind flags gained the help texts they never
  had. The string catalogue in `scripts/gen_editor_strings.py` remains
  the source of truth and was regenerated to match; the fallback texts
  compiled into the panel and compass scripts follow the catalogue
  (D-2026-139).
- **Corrections from the first live read.** The sleep-gate section
  now says what it does — *delaying* the automatic Sleep, never
  gating a manual one —, room transitions are explained as the
  robot's route check they are, "a watcher wakes the house" became a
  plain "house wakes after", and the failed-attempts blurb dropped a
  sentence about cleaning intensity that had nothing to do with
  retries. Form was levelled too: "Night & quiet" and the room
  basics gained their intro texts, the room's night card reads intro
  plus headed veto section, and checkbox explanations (collective
  night, automatic sleep, sleep zone, sleep aid) are visible below
  the box instead of hiding in tooltips (D-2026-139).
- **Every string audited against the code.** Wrong statements were
  corrected — the preheat lead is a minimum for preheating, not a
  cap; the empty-house alarm example is `armed_away` only — and so
  were misnomers ("Sun hours" for sun elevation, "Rücksicht-
  Absenkung" for a temperature surcharge). Help texts now quote
  option and field labels exactly as shown, and one term per thing
  holds across both languages (Sonnenschutz, Reinigungskalender,
  deep-eco/Eco-Tief) (D-2026-139).
- **Controller sections explain themselves.** Lighting, heating,
  cleaning and notifications each open with their own sentence now,
  as every other section already did, and the "Windows & doors"
  block likewise. The checkbox explanations added in the previous
  round finally render styled — the help style had only ever applied
  inside field rows. The bed-timing labels read "Bed occupied
  before sleep (min)", "Quiet before sleep (min)" and "Bed empty
  before waking (min)" instead of "Silence tucks in after" and
  friends (D-2026-139).
- **Sub-blocks are real sections now.** "Comfort ranges", "Devices &
  roles", "Before each attempt", "Night rhythm", "Windows & doors",
  "Wake times" and "Bed sides" carried a small uppercase caption
  where the floor cards use a proper heading - icon, larger type and
  a divider above. They all render as full sections now, and comfort
  ranges got their heading in every controller, not just lighting
  and blinds; the leftover caption style was deleted (D-2026-139).
- **Comfort values are grouped.** The heading icon of "Comfort
  ranges" had stayed blank - `mdi:sliders` does not exist in
  Material Design Icons, and an unknown name renders nothing; the
  verified `mdi:tune` took its place. Lighting and heating then
  split their many bounds into titled subsections: **Daylight
  thresholds**, **Brightness range**, **Night and transit** and
  **Temperatures**, **Eco behaviour**, **Reheating & ventilation** -
  the grouping lives in the bound registry, every group carries its
  own intro, and controllers with few bounds keep the one comfort-
  ranges section. A new pin checks every `mdi:` name the panel uses
  against the upstream icon set - it caught a second dead glyph,
  `mdi:dots-square-horizontal` in the condition picker (D-2026-139).
- **Floors gained a collapsible cleaning card.** The robot, the
  cleaning calendar and the retry rules no longer sit always-open on
  the floor card: they fold into a **Cleaning** card under a new
  **Floor-specific configuration** heading with its own intro - the
  slot the further per-floor settings will use. The robot now reads
  once, on the cleaning card's head, instead of in both heads
  (D-2026-139).

### Added
- **Every robot now carries its own plan.** A **cleaning planned**
  sensor sits on the robot's device, right beside its own "cleaning"
  sensors: the rooms this machine is told to run — running first,
  then preparing and queued, in order — `idle` when its schedule is
  empty. The house-wide queue answers "what did the household say?",
  the robot's sensor answers "what is waiting for *this* one"
  (D-2026-138).
- **The robot's own word outranks the landing timer.** When the
  cleaner's device carries a `running` binary sensor (Roborock and
  friends keep it on through the whole dock chore — dust-emptying,
  mop-washing — long after the vacuum deigned to report `docked`), no
  dispatch leaves while it reports running: the queue holds the room
  until the robot itself goes quiet, instead of trusting `ready_min`
  alone. Two swallowed orders on the live device (34 seconds apart
  from the truth) inspired it; robots without such a sensor keep the
  old timer behavior, and no new setting appeared (D-2026-137).
- **The collective night — the house turns in with its bedrooms.** A
  global switch (off by default): once only sleeping bedrooms are
  still occupied, Auto says Sleep for the whole house — mode source
  `night`. Mixed and transit rooms are never bedrooms: whoever still
  sits in the kitchen keeps the evening. Where no presence witness
  exists, a running player counts as a person in its room; a declared
  sleep aid never does, and unknown is never occupied. The night
  never feeds on rooms it put to sleep itself — the last sleeper
  getting up wakes the house; a walk through the hall never does, only
  a watcher who stays over the configurable `house_night_wake_min`
  (10 min) gives it back (D-2026-134).
- **Auto night — the room goes to bed on its own.** Per room (off by
  default): inside the night window, a bed measured occupied for a
  few settled minutes — or, without any bed witness, half an hour of
  silence (no speaker playing, no condition holding) — tucks the room
  into Sleep all by itself: blackout, setback, dark and quiet for
  that one room while the rest of the house keeps its evening. A
  quick fetch never adds up; rising again gives the room back once
  the empty bed has held its minutes, otherwise the window's own end
  does. The room's own conditions are now honestly what they always
  were — a **veto**, never a trigger — and the panel says so; all
  three durations are configurable (D-2026-131). White-noise people
  need not worry: a speaker can be declared a **sleep aid** on its
  device sheet, and playing sleep sound never vetoes the night.

### Changed
- **Consideration is derived, not counted.** The old window needed
  two people, two bed sides and knew its own 120-minute cap; a solo
  sleeper got nothing. Now a room takes care exactly while *its own
  night* lasts — somebody measured in bed whose morning the wake
  logic still holds (wake band, alarm), or a room that tucked itself
  in (D-2026-131): night lamps only, heating at sleep level, the
  robot waits. One clock now — when the night ends, consideration
  ends; a bed sensor stuck on "occupied" can no longer darken the
  morning, the band's end is the end. No sensor to wire, nothing to
  set: `consideration_max_min` lost its field in the editor (stored
  configs keep loading) and the whole thing is the same predicate the
  room's hypothetical mode quotes as Sleep (D-2026-136).

### Fixed
- **The editor never offers its own mirrors.** The auto-maintained
  dashboard groups (D-2026-125) showed up in the room's device list
  and could be wired as openings - the office listed its own "Büro
  Rollos" group among the real blinds. Helper groups this house
  created now vanish from every editor view - device lists, discovery
  proposals, cover and condition pickers; the user's own groups stay
  selectable (D-2026-135).
- **The house no longer reads its own reports.** Every room's own
  `occupied` sensor lives on the room's controller device inside the
  room's area — and carries device class `occupancy`. Auto-discovery
  claimed it as the room's presence source, so each room reported
  *itself* measurably empty: the away clock ran forever, Eco setbacks
  were earned from nothing, and a dark bedroom showed `Energiespar`
  again (D-2026-128 nullified by its own output; D-2026-133). Own
  entities are now reports, never evidence — discovery skips them
  like it already skips helper groups; explicit assignments stay.
- **Zero delay does not open the door to ignorance.** With
  `eco_delay_min` set to 0 ("set back the moment a witness reads
  empty"), the hypothetical Eco comparison read ignorance's missing
  absence clock as *zero minutes* — and zero had legally reached the
  zero-minute threshold: every room without a presence witness showed
  `Energiespar` again (the heating ladder had always compared
  correctly; the hypothetical face was the last leak). Absence
  comparisons now require a *measured* absence first — unknown has no
  length, so it can never be long enough (D-2026-132).
- **The alarm outranks the typed hour.** A bedroom opening that
  should rise in the morning waited for its configured `up_at` — a
  fixed clock time or the +6° `morning` wish — even when everybody
  was demonstrably up: the alarm had rung, the band had run out, the
  bed was empty. Those waits exist to protect sleep, and the wake
  gate protects it on its own; once the room's night has proven over,
  the fixed hour is struck (the opening rises at once) and `morning`
  relaxes to dawn. Waivable is only what humans set: opening before
  the dawn line stays the sun's alone, and a morning nobody proved
  (Sunday without band, alarm or bed) leaves the configured hour
  untouched (D-2026-130).
- **A dark bed is not an empty bed.** An unavailable bed sensor was
  read as *empty*, and the wake rule ("an empty bed proves the night
  is over") let the household wake up on nobody's word — a bedroom
  with a dead sensor showed `Morgen` from wake-band start while
  everybody was still asleep. Bed readings are now three-valued like
  presence (D-2026-128): while the wake band runs, only a ringing
  alarm or the band's own end ends the night; a dark side keeps the
  last known state without proving either way. And a bedroom whose
  morning is still held by the wake gate — nobody's night measurably
  over — now honestly shows `Schlafen` on its hypothetical sensor
  while the rest of the house greets the day (D-2026-129).
- **Unknown is not absence.** Rooms whose presence sensors are all
  unavailable (or absent altogether) were read as *empty* — and after
  the Eco delay every room settled into `Energiespar` with nobody ever
  having measured it (a live house with the sensors out of service
  showed exactly this across every room). Absence clocks now only run
  while a presence source actually reports: the Eco setback, the
  away-duration sensor and absence-conditioned rules stay out of
  ignorance, and when a witness comes back the clock starts fresh.
  What remains without sensors is exactly the schedule — time profiles,
  wake bands and the house's own person tracking (D-2026-128). The
  diagnostics show `presence_known` so an unwitnessed room is
  recognizable as one.
- **The robot lands before it is sent.** A cleaning order handed to the
  robot the second it reported *docked* was swallowed mid-landing —
  the robot cleaned some other room than the one it was given, and the
  booked room was marked clean without ever having seen the robot (a
  live re-plan that silently did nothing was traced this way). Orders
  now wait in the queue while the robot lands, empties and washes:
  every floor got a **Ruhepause nach dem Lauf** (`ready_min`, default
  3 minutes, 0 hands over at once), and a foreign run's robot gets the
  same rest before it takes our next order (D-2026-127).

### Added
- **The facts the house knew, now spoken.** Four sensors per room that
  the world model already computed but never showed: its **observed
  temperature** (the number heating reads — no longer buried in the
  diagnostics text), the **effective mode** (the select is the will,
  the hypothetical sensor the theory — this is what the room actually
  *is*, profile and rule demands included), the **heating setpoint**
  (what the ladder demands right now — the honest answer to "why is it
  cold?", empty whenever a human owns the room), and the **away
  duration** (the mirror of the occupied one). No "people in room":
  the integration estimates from `home` and presence and will not
  dress an estimate up as a sensor (D-2026-126).
- **The house keeps its own dashboard groups.** Every room with at
  least one lamp or blind gets its light group and cover group — real
  helper entries with brightness and position sliders — from the first
  member on, so the dashboard can anchor on the group today and the
  second lamp finds it waiting; plus the house-wide `All Lights` and `All Blinds`, and room groups arrive
  already inside their room's dashboard. They are ordinary helpers,
  created and edited through Home Assistant's own group flows:
  membership follows the configuration, retired groups retire with it,
  and a group you made by hand is never touched. The house never
  adopts its own aggregates back as devices; `auto_groups: false` in
  the global configuration sweeps them away (D-2026-125).
- **Ferien and Kino — two more ways to live in the house.** `Holiday`
  on the house select is declared long absence: the deep heating
  setback at once without the Away ladder's trip graces, nothing about
  the holiday taught to the house, the night rhythm untouched — and,
  in rooms configured with `presence_sim: true`, an ambient lamp
  playing the evening from six until the night rest, dark when an
  honest evening goes quiet. `Film` (room select) is the cinema: the
  room glows a step darker than Ambience, its covers go fully down
  and stay down while the mode holds and then hand back to the
  rhythm, and its speaker stops answering announcements while push
  still arrives (D-2026-123).
- **Time profiles can ask the house first.** A profile may now carry
  `when` and `unless` condition stacks — the sleep gate's language,
  including `for_min` maturation: *09:00–17:00 Konzentriert* can wait
  for the desk to be occupied and stay silent on the holiday flag. A
  profile whose conditions don't bite is skipped and the next profile
  — or presence — decides; matured conditions bite the instant a
  blocker clears, and the hypothetical sensor hears exactly the same
  gating (D-2026-122).
- **Three new modes — the day's ramps and plateau have names.**
  `Aktiv` (house and room select) is the bright plateau: the full
  circadian curve without ambient lamps, and the sun no longer closes
  the blinds while it holds. `Morgen` (room select, like Focus) is the
  warm ramp: the curve capped gentle, ambient lamps in, heating
  already comfortable while the wake-up gate still holds elsewhere.
  `Abend` (house and room select) is the descent: the same curve under
  a warm lid. All three are dynamic programmes on their own axes, not
  scenes — entering or leaving one never steps the brightness, because
  they ride the very curve Auto rides (D-2026-121).
- **The hypothetical sensor names the day's face.** Where Auto's
  theory says `Auto`, the sensor now reads the moment: `Morgen`
  through the wake bands (plus an hour of coffee), `Aktiv` on the
  bright plateau, `Abend` on the descent, `Ambiente` at the curve's
  floor — and a room long empty and actually running its setback
  honestly shows `Energiespar`, and a room where somebody actually
  sleeps quotes its own night — `Schlafen`, even while the house
  already wears `Morgen` (D-2026-121/124). Everything it reads is configured
  already; there is no ordering to manage. The bare resolution stays
  visible as the sensor's `base` attribute (D-2026-121).
- **A hypothetical mode — what Auto would decide right now.** The
  house and every room gained a sensor that quotes the theory: the
  mode alarm, time and presence would make of this very moment, the
  sleep gate included — unheard of any select. The house select may
  read `Auto`, a room may stand on *Manual* or its own *Focus*; the
  sensor still says what the moment would have been, and its `source`
  says who decided (D-2026-120).
- **A snooze for the alarm clock.** A person's alarm can now carry a
  snooze in minutes: when it rings, the night **holds** for that many
  minutes from the first ring — past your wake time too — so the blinds
  no longer throw themselves open in the very second the alarm starts.
  The grace keeps running even after you silence the alarm; when it runs
  out, the morning begins. An alarm still ringing once its snooze is
  over ends the night regardless — a snooze is a grace, not a mute.
  Set to `0` (the default) the alarm ends the night at once, as before
  (D-2026-117).
- **A mode script learns where its mode was entered.** When the
  coordinator runs a script it now hands it the moment and its origin
  as call data — `mode`, plus `area_id` and `area_name` (empty and
  `house` for the house itself) — so one script can serve every room
  and still know whose night light it is lighting; a room no longer
  needs its own copy of the house's script to say where it applies.
  Scenes are called bare, as they take no service data (D-2026-111).

### Changed
- **A hand gives back when the house catches up — the 12 h wait is
  over as the everyday exit.** A device you operated by hand used to
  wait out a flat twelve hours before the house dared touch it again,
  whatever the house wanted in the meantime. Now the situations do the
  handing back: a held device returns **unseen** the moment the house
  currently wants exactly what it already is — the blind closed to the
  night position, the lamp off in a bright room, the valve dialled to
  the ladder's own degree; and when a following room is carried into a
  new mode by the house's own rhythm (Night → Wake, Auto → Away), the
  hand that arranged the old situation gives its devices back — the new
  page belongs to the house. Picking *Manual* is no such page, and a
  room with a mode of its own is never carried anywhere — both keep
  their holds; the timed *override window* stands through a page turn
  too, it is your stated "hands off for N minutes". The clock stays as
  a backstop for holds none of this ever reaches, at a slimmer default
  of **8 h** (existing configs keep whatever number you set).
  (D-2026-115)
- **The editor opens quiet.** Every section starts folded now — floors,
  rooms, controllers, facts, the lot; only what one has opened comes
  back open, and the first visit is a readable outline rather than a
  wall of fields.
- **A room keeps its own reading.** *Sensors & facts* moved out of the
  controller pile into *Room-specific configuration*, under *Night &
  quiet* — what the room senses belongs to the room. Its head wears
  the same gauge as its content.
- **One kind, one icon.** The house's mode scripts and a room's both
  wear the script page, and a room's night wears the house's starried
  moon — the two settings that are the same thing finally look it.
- **Script rows tidy up.** A row is deleted with the same trash can the
  rest of the editor uses — not an unlabelled *X* — and it stands on
  the line of its fields; the zone heads keep their rhythm when they
  wrap.
- **Mode scripts decide for themselves.** A mode script no longer
  carries a *when* condition: entering the mode is the whole trigger —
  and *when* a mode applies is the integration's own call, while a
  script can always look at the world itself before acting. Exactly one
  script per mode: a mode listed twice keeps its newest row, and a
  stored condition loads without complaint and is quietly retired on
  the next save. In the editor the mode select now speaks the same
  words as the mode cards (*Schlafen*, not `Sleep`), offers only the
  modes no other row holds, and rows stand neatly aligned in one column
  (D-2026-118).
- **A speaker is picked once.** The redundant speaker picker under
  *Notifications* is gone — a room's media players are already chosen
  in its device list and serve as its speakers by themselves; an
  explicitly stored speaker role keeps working exactly as before
  (D-2026-119).

### Removed
- **The *Sleeping* sensor has retired.** It only ever lit where a bed
  side or an occupied sleep zone reported — without bed sensors it
  never left `off` — and asleep-or-not is answered more honestly by
  the mode itself. The new hypothetical mode sensor takes its place
  (D-2026-120); the underlying fact still rules the morning blinds
  and speaks in rules.
- **The transit rooms' *Derived mode* sensor merged** into the
  hypothetical mode sensor — one mode-sensor kind, every room
  (D-2026-120).

### Fixed
- **The robot no longer cleans the calendar.** Two faces of one live
  mishap: a hand stop around ten in the morning, and the kitchen's
  19:00 booking silently skipped. A whole-house pass used to mark
  *every* room sharing the robot as cleaned for the day — including
  rooms booked only for later; now it speaks for the rooms booked
  while it is out and a room booked for later keeps its turn. And a
  run you paused on the robot and then stopped read as a stuck robot —
  the scheduler kept sending it back out behind your hand; now a
  stopped run is taken for what it is: given up for the moment, shown
  on the room's *clean failed* sensor, and nobody restarts the robot
  until the next booking (D-2026-116).
- **A room the robot cannot serve no longer stalls the others.** When a
  booked room's way shut during its preparation, the whole scheduler
  waited for it — the free robot stood idle while the next booked room
  watched its turn pass; and when a whole-house pass failed without
  ever cleaning, the day marks it had stamped on every room it swept
  marked those rooms as cleaned, so they never went out that day
  either. Now a blocked preparation keeps its ask and its attempt but
  frees the lane, and a failed pass hands the rooms it never drove
  into their marks — and their turn — back; the room actually tried
  still owes itself its retry (D-2026-114).
- **Leaving `Manual` hands the room back — within its own scope.** A
  room's *Manual* → other mode already released that room's manual
  holds, but a *house* mode pick released the holds of **every** room,
  even one on its own *Manual* or holding an explicit mode — taking
  back devices a room had deliberately kept by hand. Now the house pick
  hands back exactly the rooms that follow it (*Follow house*, or the
  derive default for transit rooms); a room that spoke its own word
  keeps its holds until its own select hands it back. The
  `release_override` service is unchanged — the whole house stays one
  scope there, because that is the human asking for devices back by
  name. Both paths are covered by dedicated tests now (D-2026-113).
- **`Manual` on a room now silences the whole room.** Picking *Manual*
  on a room's own select only reached the lighting controller — the
  blinds still rose at the dawn line and the robot still swept through,
  because shading and cleaning watched the *house* mode and heating
  only dodged preheat, never its own ladder. Now all four acted-upon
  domains — lighting, shading, heating, cleaning — stand down together
  when either the room or the house says *Manual*, exactly as
  `docs/modes/manual.md` has always promised: no blackout close, no
  sun shading, no eco setback, no robot. Monitors, the ventilation
  guard and notifications keep running, and an explicit robot dispatch
  by hand still goes through — it is the human's own command, not the
  house's (D-2026-112).

### Added
- **The house's corners answer for themselves.** Every category in a
  room, floor, device or label now offers its group row — *Rollladen,
  alle zusammen*: one condition asks the whole corner at once, *all
  of them* or *at least one* ("when all blinds in the living room are
  down"), and it stays true, because the engine resolves the corner
  through the registries at every single check rather than copying
  the entity list at creation — a blind added to the room later is
  asked from the start. An unreadable entity never counts as
  reporting; an empty corner says no. The group's edit popup carries
  the all/any choice, the states and the hold time (D-2026-111).
- **The condition palette is Home Assistant's target dialog.** Where
  tabs were, the dialog now drills: *Home* lists the floors and their
  rooms, a room opens into its devices and its entities under state
  headings — occupancy, windows, covers, lights, temperature, grouped
  like the automation editor's quick states, and picking one already
  knows the condition's shape; *Other* holds the clock, the persons,
  the five leaf types and the blocks; *Unassigned* holds entities and
  devices without a room; *Labels* holds the label registry. The
  dialog's title follows the drill, a crumb carries the way back, and
  the search still spans everything at once (D-2026-111).
- **Conditions are now as capable as an automation's.** The sleep
  entry conditions grew into the full stack, edited in popups like
  Home Assistant does it: a palette popup in the automation editor's
  target-dialog shape — and inside the edit popup nested
  conditions stack as cards, collapsible the way floors and rooms
  are. States and attribute values are offered
  for selection — the entity's real attributes, its current values
  and the domain's common states — instead of only typing. Value
  comparisons (`above 21`, `is not locked`), time windows with
  weekday chips and a duration a state must hold all arrive as
  blocks too. Old gate rows load unchanged (D-2026-111).
- **Rooms scene themselves, and gate their own night.** A room can
  override the house mode — so it now runs *its own* mode scripts
  when the room enters a mode (the children's night light with
  their Sleep, whatever the rest of the house does), and every
  script, the house's too, may carry an "only when" condition.
  Each room also gained a night rest gate: while one of its
  conditions holds — the speaker still playing, say — that room's
  night has not begun and every blind following the night rest
  waits; lying in bed is not sleeping yet. The gate rules the whole
  room, so it lives where the room is configured, not at one
  controller — and the room's own settings now gather under one
  *Room-specific configuration* heading and divide into collapsible
  cards like the global configuration: Basics, Mode scripts,
  Night & quiet (D-2026-111).
- **A switch can now admit it only senses.** Relay modules, Zigbee
  relays in sensor mode and wall buttons often arrive as `switch`
  although they report doors, openings and people — the type field
  offers them the reading roles (presence, window contact, door
  contact), and their flips stay the sensor speaking: never a
  command, never a manual hold. Two rules fell out: only a lamp
  rides a zone, and a device joins a controller's list only where
  that controller can actually drive it — a motion sensor given the
  presence role no longer parades as a lamp (D-2026-110).
- **A switch can now say it is a plug.** Many sockets never report
  Home Assistant's outlet device class, so the house called them
  switches with no way to object. The type field offers *plug* for
  switches: a truth label like *no role* — steered by no controller,
  riding no zone light, and its flips are never held as a hand
  against the integration. The full conversion matrix was audited on
  the way: every other answer stays absent exactly where the target
  controller could not consume the source (D-2026-109).

### Fixed
- **Palette rows are never squashed.** The scrolling list is a flex
  column and its rows were allowed to shrink — a two-line entity row
  squeezed to the buttons' 40 px floor bled its id into the label
  below it, which is why long ids "overlapped" exactly when the list
  scrolled. Rows no longer shrink at all.
- **Palette rows stopped overlapping.** A long description or entity
  id pushed itself under its neighbour — the text block never took
  the row's width; it flexes now, long names end in an ellipsis and
  long ids wrap inside their own line. Category headings fold.
- **A condition's entity is no longer erasable.** The picker's ×
  stood in the leaf's entity field too, and one tap deleted what the
  condition asks — the field is not clearable now, the condition's
  own trash button is the way to let go. And the leaf popups shed
  their framed rows: inside a sheet the fields stand on the sheet
  itself, no second box around them.
- **The condition palette breathes and shows its shelves.** A long
  entity id no longer collides with its description in the picker's
  suggestion list; search results now stand on labelled, iconed bands
  per category; the five shapes the language speaks — state, state
  for a while, value, attribute value, time window — are all on
  offer, and the rooms divide by the house's floors. Scrolling a
  palette list
  no longer closes the popup on phones: the close gesture now feels
  through the touched content whether anything can still scroll back
  up (D-2026-111).
- **The condition dialog keeps its height.** The bottom drawer grew
  and shrank with every list change — the search field and buttons
  slid out from under the thumb. Its lists now cap at a scrollable
  height: the dialog stands as tall as its content needs, never
  taller, and the capped lists stop the jumping.
- **The stack's entity level no longer folds.** Leaf cards (state,
  value, time) opened inline and their fields could be erased right
  out from under the editor; now only blocks fold to their children
  and a leaf goes straight into the popup — by head or by pencil —
  while its card keeps the summary current.
- **The condition palette sees the house.** *By target* had been
  listing everything under *No area* — a custom panel is not handed
  the entity registry, and the palette had nothing to ask; it fetches
  the registries itself now, and the entity pickers' "this room only"
  filter follows the same verdict. The search runs across all four
  categories at once and groups its hits under their headings
  (D-2026-111).
- **The entity pickers stand upright again.** The condition palette
  had taken the pickers' own CSS name and stretched every entity
  field and search row on the page to an enormous height; the palette
  lives under its own name now (D-2026-111).
- **Switches, sensors and facts are now named what Home Assistant
  calls them.** Every switch was badged *plug* — only the outlet
  device class is one, everything else is a switch again — and most
  sensors printed their raw English class key (`temperature`,
  `motion`, `window`) or a blanket *sensor*. Each common device class
  now carries its own word (contact, motion sensor, humidity, air
  quality, smoke alarm …), unknown ones say *detector* or *sensor*,
  and retired entities finally read *no role — fact only* instead of
  leaking `none` (D-2026-108).
- **Re-asserts no longer drive covers that already report the target.**
  When an evening's manual holds expired twelve hours later, releasing
  them re-asserted the night blackout — and every blind that stood
  down, reporting *closed*, travelled down again through the night;
  reloads and boots in darkness do the same to the whole house at
  once. A cover whose own report sits at the demanded end stop (or,
  for mid positions, reports the demanded number under its learned
  counting) is now left standing; unobserved positions still get the
  command, and a release still re-asserts over a human's different
  position — the world is consulted, not ignored (D-2026-107).
- **The morning push survives a cover that calls itself open.** Office
  blinds stayed down all morning: their travel limit closed them to
  80 % for the night — which Home Assistant reports as *open* — and
  the fully-open demand read that state word as the open end stop and
  cancelled itself, tick after tick. Now only a reported number can
  silence an open demand (covers that report none keep the state
  word's service), while *closed* stays trusted as an end stop
  (D-2026-107 correction).
- **A night boot or reload no longer raises freshly closed blinds.**
  After sunset the next sunrise comes before the next sunset — the
  boot question "which way is the sun travelling?" had read exactly
  that as *climbing*, and since a reload re-asserts the house
  (D-2026-99), updating the integration in the evening reopened the
  night blackout for two minutes until the sun's real trend corrected
  it. The rhythm now asks the sun's arc (it climbs from solar
  midnight to solar noon) instead of comparing horizon events: a
  morning boot still opens at once, evening and night boots hold
  (D-2026-106).

### Added
- **Every device sheet now asks the same type question.** The picker
  offers *auto (by device type)* as the default everywhere — including
  auto-discovered entities —, the conversions that make sense (a plug
  or fan can become a lamp; sensors choose their role), and *no role —
  fact only* for devices Home Assistant mislabelled: a "lamp" that is
  really only a socket now retires to a plain fact — no controller
  claims it any more, lighting, openings, zones and the manual hold
  included, and it stays visible and readable among the facts (the
  choice is stored and revives when taken back). Nonsensical
  conversions (a sensor as a lamp, anything as a heater, a blind as a
  lamp) are deliberately not offered (D-2026-105).

### Changed
- **A hand is a hand, wherever it touches.** Switching a promoted
  plug lamp by hand now holds it like any other lamp, and a smart
  button that reaches the light through a Home Assistant automation
  holds it too — but only when the press was actually seen on the bus
  within a few seconds (standardized `event` entities plus the known
  remote formats). Automation flips on their own — night scenes,
  presence simulation, adaptive-light trims — are still not a hand,
  and blinds and heaters keep the strict rule so weather protection
  and utility automations may still move them (D-2026-103).
- **Lighting shows lamps only.** The lighting section listed every
  switch and fan of the room — smart plugs, fan outlets and the
  switches of blinds all presented themselves as lights. Plugs and
  switches now rest under *Sensors & facts* first, and a lamp really
  hanging in a plug is promoted there with one word — *lamp*: it then
  appears under — and moves with — the lighting, where its kind
  (main/ambient/task/night) and zone are set like any other lamp's
  (D-2026-104); power commands reach it through the generic services,
  because Home Assistant rejects `light.turn_on` at a switch (its
  own brightness wishes stop at the plug). Blind switches simply stop
  pretending to be lamps (D-2026-102).
- **Temperatures read like the rest of the house.** The heating
  settings asked for reductions in "K" — eco 2 K, night 2.5 K —
  which reads as Kelvin and is not how anyone at home talks about a
  thermostat. Stored figures stay Celsius underneath (no migration);
  every surface — dashboard number entities and the editor's fields —
  now speaks the instance's unit system, the same one the thermostat
  cards follow, so no second unit setting is needed anywhere. On a
  Celsius instance the deltas simply show "°C"; on Fahrenheit or
  Kelvin systems absolute temperatures shift and scale (21 °C read
  69.8 °F) while reductions scale only — 2 °C of setback are 3.6 °F,
  never 35.6 (D-2026-101).
- **Shading percents now read like the cover card.** The editor said
  "Never more open than 60" while the dashboard card of the same blind
  read "zu 40 % geöffnet" — one decision in two counting directions
  (D-2026-66 stored closing degrees; Home Assistant documents the
  opposite for cards). Every shading percent — the room's bounds and
  the window's sun, ventilation and limit fields, on the dashboard and
  in the editor — now shows and takes the number the cover's own card
  shows, detected per device: explicit setting first, then the end
  stop the cover reports, then the documented convention. Devices that
  count from the open end keep their number untouched — nothing
  mirrors where nothing needs mirroring. Stored values are unchanged
  (D-2026-100).

### Added
- **The editor save presses apply.** Editing the night position and
  seeing nothing move was respect taken too far: the reload after a
  save met restored latches and clean anti-thrash memories, so the
  saved number only landed with the next event that moved the cover
  anyway. A save now marks the entry, and the reloaded setup runs one
  **re-assert pass** — every controller forgets what it last sent, the
  sun path asserts its targets across the dead band, the blackout
  re-positions even a latched decision — and the change is visible
  while you are still looking at the editor. Manual holds and venting
  keep their say; plain config writes without a save stay quiet
  (D-2026-99).

### Changed
- **CI owns the version number.** Merging a `fix`/`feat` (or a
  `BREAKING CHANGE`) to `main` now publishes itself: python-semantic-release
  derives the next version from the Conventional Commits, stamps the manifest,
  tags and writes the release notes — every step a small release with real
  notes instead of one big link-only one. `CHANGELOG.md` stays hand-written.
  The **`beta` branch** publishes `-rc` pre-releases on the same rules, which
  HACS installs through its “show beta” switch; merging `beta` back resolves
  the open rc into the stable release.

## 0.9.9 — 2026-12-08

### Fixed
- **A robot that gives up now reads as a failure.** When the Roborock
  cannot reach its target it says "target unreachable" in its app only,
  drives home silently and reports `idle` — the scheduler took that for
  a finished clean: the day mark was earned, no retry was owed, and the
  "Reinigung fehlgeschlagen" sensor stayed off. An end of run now needs
  proof of real cleaning: a robot seen cleaning for under two minutes
  across fewer than two checks ends the attempt as *failed* — retry
  where the booking lives (`…_next_attempt` says when), unresolved mark
  after the last attempt (`…_clean_failed`), and the verdict reads
  "robot came back after 63 s — target unreachable?" (D-2026-98).

## 0.9.8 — 2026-12-08

### Fixed
- **The wake-time row now truly fits a phone (follows 0.9.7).** The
  times-and-button group was unshrinkable, so on narrow screens it
  overflowed the card's right edge; the time fields may now squeeze
  down and the group stays one unit that wraps at every width.

## 0.9.7 — 2026-12-08

### Added
- **The dashboard drives the robot now (D-2026-96/97).** Four
  services: `dynamic_environment.schedule_clean` schedules one room
  **or several rooms in one call** — queued **in the order given**,
  ahead of the calendar's bookings, lifting the day mark like the
  `an: true` rule always did; `dynamic_environment.unschedule_clean`
  takes named rooms off the plan (out of the queue, and a running
  one is sent home) — without rooms it only stops the runs and the
  queue keeps its rooms, so the next takes over as soon as the robot
  is back; `dynamic_environment.pause_clean` stops the robot
  mid-run and the booking waits with it;
  `dynamic_environment.resume_clean` sends it on again where it
  stopped. A button per room is all a dashboard needs — map cards
  that can call services queue their taps through these four.
- **The plan and its states are glanceable (D-2026-97).** The new
  house sensor `…_cleaning_queue` names the hand-scheduled rooms **in
  the order they run** — running room first — and its `queue`
  attribute carries each room with its state (`running`, `paused`,
  `preparing`, `queued`). The per-room `…_cleaning` entity is now a
  **three-state sensor** — `cleaning` / `paused` / `idle` — the
  successor of the binary sensor of the same name, which could not
  say three things. Dashboards must point at
  `sensor.dynamic_environment_<room>_cleaning` now.
- **A room that stayed dirty says so on the shelf (D-2026-96).** The
  new problem binary sensor `…_clean_failed` is on while the room's
  last booking ended unresolved — attempts exhausted, or the calendar
  passed while the robot could not get in — silently, as D-2026-95
  demands, and goes off with the room's next dispatch. Survives
  restarts.
- **Rooms can ask to be let in (D-2026-95).** The passage graph
  already kept the robot at the dock when every way into a booked
  room was shut or surrounded. A room whose new **announcement when
  unreachable** is set now says so with its own text (`{room}` stands
  for the room's name) — once per waiting episode, urgency warning —
  and goes the moment a way frees itself while the booking is on.
  Without a text it waits silently. Occupied rooms are never announced
  to themselves.

### Changed
- **A paused robot waits instead of ending the run (D-2026-97).**
  The robot's `paused` state no longer finishes a booking: the run
  holds the lane, burns no attempt and its clocks — `max_runtime`,
  the never-left-the-dock deadline — stand still until it resumes,
  whoever paused it. A run that is never resumed ends the way any
  dying robot ends, and the retry machinery decides from there.
- **Cleaning only ever says what the room was told to say
  (D-2026-95).** Failed attempts, exhausted retries and given-up
  bookings no longer send messages — by the time the robot failed,
  nobody can change it; the household only hears *that the robot
  wants to clean*. Failures stay visible on the **Last Cleaning** and
  **Next Attempt** sensors, in the room's diagnostics and in the
  action log.
- **The code is English-only — and stays that way.** All remaining
  German identifiers are translated (the integration never spoke
  German to the user, but its internals did); a new guard
  `scripts/check_english_code.py` runs in pre-commit and CI and fails
  on German identifiers, German prose and umlauts (with a
  `# english-ok` opt-out for the tests that assert the German
  translation).

### Fixed
- **The editor reads like the floors (round 31 feedback).** The room's
  **Basics** heading gets its short explanation, and the controllers
  below it start under their own heading — they now separate from the
  room's own settings the way every other section does. On phones the
  wake-time trash button stays level with its times: times and button
  wrap as one unit instead of the button drifting a line down.

## 0.9.6 — 2026-12-07

### Changed
- **The robot asks in the room's own words (D-2026-94).** The
  preparation announcement left the floor for the room: each room
  carries its own text — `{room}` stands for the room's name — plus its
  urgency and preparation lead, and a room with no message sends
  nothing and leaves at once. Settings from 0.9.5 on the floor are
  swept away on the first load.
- **The robot decides how hard it cleans (D-2026-94).** The
  per-attempt fan-speed and mop-mode lists shipped with 0.9.5 and are
  retired again the same day: the scheduler never touches fan speeds or
  mopping selects — robots clean in their own modes.
- **The floor card reads like the room cards (D-2026-94).** Its rows
  are grouped under **Basics**, **Failed attempts** and **Rooms**
  headings, each with a short explanation.

## 0.9.5 — 2026-12-07

### Added
- **The robot asks, waits and retries (D-2026-94).** An attempt where
  the robot never got cleaning — door shut, dock stuck, robot never
  left — is no longer the room's last chance for the day: the floor's
  **Retry after** schedules the next attempt (past calendar and day
  mark — the room is booked and still dirty) until its **Attempts per
  booking** are used up, then says so and waits for the next calendar
  event. Before every attempt the floor's **Preparation lead** gives
  the household warning minutes of "the robot wants to clean <room> —
  please clear the way" at the chosen urgency. Retries survive
  restarts; a run that cleaned resets the cycle. New per-area sensors:
  **Last Cleaning** and **Next Attempt**.
- **Cleaning modes per attempt (D-2026-94).** The floor can name fan
  speeds and — via the robot's own mopping select, since Home Assistant
  never standardised mopping — mop modes as comma-separated lists:
  attempt 1 quiet and gentle, attempt 2 the way it has to work.
  Robots without either simply clean in their own mode.
- **The robot belongs to the floor, fully (D-2026-94).** The room cards
  lost their per-room robot picker: the floor's robot wins, then a
  vacuum found in the room, then the house's only robot — a leftover
  room robot from older versions only serves its room while the floor
  resolves nothing else.

### Fixed
- **Learning no longer wipes the discovered world.** Persisting a
  learned value handed out a freshly parsed config without the
  auto-discovered roles and floor links — until the next registry
  event, presence sensors and floor robots were simply gone. The
  silent write re-applies the runtime views now.

## 0.9.4 — 2026-12-07

### Fixed
- **Wall-clock features trust Home Assistant now (D-2026-93).** Wake
  bands, the night rest, quiet hours, time profiles and the vacuum's
  day mark read the *machine's* clock — on a server whose OS timezone
  differs from the one configured in Home Assistant they fired minutes
  or hours late (bedrooms stayed dark long past dawn while every
  sun-driven room opened on time). They all follow HA's configured
  timezone now; old persisted entries heal themselves on the first
  write.

## 0.9.3 — 2026-12-05

### Added
- **The room's night can have a clock (D-2026-92).** The room rhythm's
  Close and Open picks learned **"At time"** — close at the room's set
  time, open at its set time — the choice every opening already had.
- **Wake times you can actually read (D-2026-90).** Every person now
  keeps a list of wake bands — weekdays picked with little checkboxes,
  each with an explicit **from–to** span. Until the *from* the night
  still rules, an alarm that rang or an empty bed release earlier, and
  by the *to* the night is over for good (that span is your snooze
  grace). The old pair of bare time fields and the room's **Wake-up
  window** knob are gone — your settings are migrated into two bands
  (weekdays, weekend) with an hour of grace each.

### Fixed
- **A morning restart no longer imprisons the shutters (D-2026-91).**
  After a restart the automation refused to open covers that were
  already down "without a closing decision of its own" — some rooms
  waited until the *next* evening. A due opening trigger is the
  permission now: if it says open, it opens.
- **"At dawn" finally means dawn (D-2026-91).** The night rhythm now
  watches which way the sun travels: while it climbs, the opening
  trigger rules on its own line — a room that closes "at dusk" and
  opens "at dawn" goes up at the **first grey light** (−6°), not only
  once the sun has climbed back over the evening's dusk line (−1°, in
  December well past 8). "When dark" likewise closes as the last light
  fades (−6°). The evening still dominates while the sun sinks — a
  shutter never opens again an hour after closing.

### Changed
- The editor shows each opening's Close/Open and **Position counts**
  help **inside the row**, like every other field, instead of as loose
  paragraphs — and the room rhythm's rows are simply called **Close**
  and **Open** now, like the openings' (D-2026-92).

## 0.9.2 — 2026-12-04

### Added
- **The heating absence ladder is live (D-2026-87).** The two knobs
  that always promised it finally do their job: an absence shorter
  than the **quick-trip window** leaves the temperature exactly where
  it was, a longer one ecools the rooms, and only past **deep-eco
  after** does the house really cool down. The Away minutes keep
  counting across restarts, so an update mid-trip cannot trick the
  heating into treating a day trip like a quick one. (Set both to 0 to
  get the old immediate-deep behaviour back.)
- **The room picks its night rhythm (D-2026-89).** Every room now has
  an explicit **Close at night** / **Open at night** pick — dusk, dark
  or the night rest; dawn, morning light or the night rest's end.
  Every window's schedule defaults to **Follow the room**, and a window
  that names a trigger itself overrides the room for exactly that
  window. The old "Close at first dusk" 0/1 range retires (your setting
  is migrated: it was the room's down pick all along).
- **Ventilation position per window (D-2026-88).** An opening can pin
  itself where *it* likes while the window is open — under Details.
  Empty keeps following the room's value; an open door still throws
  every cover fully up.

### Changed
- **One honest word for one thing.** A window's "target position" is
  now called its **shading position** — the same word the room uses —
  and the wake-up window help finally says *when* the bedroom morning
  gate opens: from each sleeper's wake-up time (weekend times on
  weekends), released early by a rung alarm or an empty bed, released
  for good when the window runs out.

## 0.9.1 — 2026-12-04

### Added
- **The action log: one line per executed action (D-2026-86).** Every
  command the house really fires — a light, a cover, the robot, an
  announcement, a mode script — now leaves exactly one INFO line
  carrying everything about it: the command with its targets and
  values, the domain and room that decided, and the *why* (the
  domain's own verdict). Ticks that change nothing stay silent, so the
  default log level answers "why did it do that?" without drowning in
  tick noise; grep for `action:`.

### Fixed
- **"Never more open/closed than" now means never (D-2026-84).** The
  two travel limits only held inside the sun pass — the night rest
  drove limited windows fully shut and vent pins or rule positions
  ignored them. They are hard bounds on every commanded position now,
  clamped on the one path every shading command takes. And the two
  help texts, which had each other's field swapped in both languages,
  finally describe the right setting in both languages.
- **No more cleaning a room twice in one day (D-2026-85).** The
  "already cleaned today" mark was written at the dock while the run
  itself lived only in memory — a restart mid-run (an update, say)
  erased both and the open calendar sent the robot out again. The mark
  is now earned when the robot leaves the dock, persisted like before,
  so a reboot cannot make the kitchen clean twice; an explicit
  dispatch still lifts it.

## 0.9.0 — 2026-12-04 · opens the beta

### Added
- **Every icon set, every face.** Room and floor cards render whatever
  icon collection the Home Assistant registry holds — MDI, the
  FontAwesome webfonts and installed packs like `phu:` alike — exactly
  as HA's own cards do, and person cards show the person's avatar.
- **Sheets that behave like the automation editor.** Closing a device
  sheet *is* accepting — Done button, scrim, Escape or a downward swipe
  on phones (the sheet follows the finger) all keep the live edits; a
  discard button rewinds everything the sheet touched. Rooms, floors
  and controllers got leaner power tooltips and tri-state floor power,
  and the redundant section phrasing ("Dieser Raum") became "Basics".
- **Releases are a tag push.** `.github/workflows/release.yml` verifies
  tag ↔ `manifest.json`, runs the suite and publishes the HACS-ready
  zip as a GitHub Release. Version **0.9.0** opens the beta.
- **Modes, documented one by one.** `docs/modes/` explains every mode
  (lighting, heating, shading, notifications, fine points) and the
  machinery in front of them; the README walks a full day through the
  defaults and lists the feature set.
- A logo — sun path over the house, dusk in the window, blinds half
  drawn. Since Home Assistant 2026.3 integrations ship their own brand
  images, so `brand/icon.png` and `brand/logo.png` now show that logo
  on the integration page, in Repairs and wherever else the UI names
  the integration.
- **Screenshots for the beta.** Every image in the README and the mode
  docs comes from a live demo house — floors, zones, passages, persons
  with their avatars, the compass and elevation dialogs, a repair in
  place and the single honest setup step included.
- **The editor grew floors — and the devices opt themselves in (D-2026-74/75/76).**
  Global configuration is a heading with one small card per topic
  (Environment sources, Night & quiet, Hand control, Mode scripts, Room
  transitions, **Zones**); rooms now live under their Home Assistant
  floor, each floor with its **own vacuum** and an optional floor-wide
  cleaning calendar. In a room, everything whose Home Assistant area is
  that room — lamps, thermostats, blinds, motion sensors, speakers —
  now **takes part by default**: uncheck what the house should never
  touch, open a device to pick its type (window or door, main light or
  night light) and the zone a lamp joins. Zones are defined once for
  the whole house and ticked into every room they span. Persons moved
  out of the room cards into their own section, bedroom chosen right on
  their card. The *Global exceptions* screen is gone — per-room
  opt-out is the way now (the config key keeps working).
- **The morning twilight lifts the blinds (D-2026-72).** Blackout
  opened at 2° *above* the horizon — a good quarter hour after sunrise.
  It now opens with the dawn itself: as the morning twilight passes the
  line the blinds closed at in the evening (−1° by default). Bedrooms
  keep sleeping through it — the deferral only ever applied to the room
  someone actually sleeps in, and still does.
- **Cleaning only where a calendar booked it — once a day (D-2026-70).**
  A room is now a cleaning candidate only when it has a
  `cleaning_calendar` of its own *and* that calendar currently shows an
  event; the old hour-window fallback is gone, so a room nobody booked
  (like a bedroom with only the kitchen on the schedule) is never
  cleaned on its own. Each room is cleaned at most once a day — and an
  explicit dispatch (rule intent `an: true`) outranks both the calendar
  and the day mark: that is the "send it out again, now". Robots with
  per-room support (Home Assistant's `CLEAN_AREA` feature plus the
  entity's configured room mapping) are steered with `vacuum.clean_area`
  straight into the booked room instead of cleaning at the map's whim.
- **A "really cleaning" sensor per room (D-2026-71).**
  `binary_sensor.dynamic_environment_<room>_cleaning` is on exactly
  while the robot is physically cleaning that room — per-room dispatch
  lights only its room, a whole-house run lights every room the robot
  serves.

### Removed
- **The setup wizard is gone (D-2026-83).** Adding the integration is a
  single confirmation that creates an empty house — the panel *is* the
  onboarding, with discovery proposals and plain-language help where
  the settings live. The wizard's window-supersedes-blinds bookkeeping
  retired with it (covers are assigned directly now), and the smoke
  test configures its demo house over the editor API instead.
- The cleaning bounds `start_hour`, `end_hour` and `interval_hours` —
  the booked calendar and the once-a-day rule replaced them. Configs
  that still carry these keys (older config flows stored every bound)
  migrate away on load; the next editor save cleans them for good.
- **Diagnostics show the Soll next to the Ist (D-2026-68).** Every room
  now tracks what the integration currently *wants* of each device: the
  room Diagnostics sensor's state line names the demand ("1 cover down
  · 2 lights off · heat 17°") instead of one rolling verdict, and its
  `should` attribute pairs each wanted position (in the integration's
  closing degrees and on the wire) with what the device physically
  reports — a mismatch there is the bug worth reporting. The House
  Diagnostics sensor gained a `rooms` attribute: per room the mode Auto
  currently resolves to plus the room's Soll line.
- **Covers count from their own end (D-2026-66).** Every position is now
  converted per cover on its way out: Home Assistant covers (0 % =
  closed) get the complement of the integration's closing degrees,
  legacy bridges that count 0 % = open get it unchanged. Auto-detection
  learns the direction from the end stops a cover reports; where nothing
  is to learn, the documented Home Assistant standard applies. Each
  opening also has an explicit **Position counts** setting (auto /
  0 % = open / 0 % = closed), and the room diagnostics sensor shows the
  resolved direction (`dir`) per cover.
- **Diagnostics you can quote (D-2026-65).** Two read-only sensors tell
  what the system currently believes and why it acted: **House
  Diagnostics** states the raw sun and sky (elevation, azimuth, weather,
  night rest, hand window), and every room's **Diagnostics** sensor
  shows the newest controller verdict plus per-cover schedule triggers,
  blackout latch, sun demand and anti-thrash gates, the heating preset
  with its ladder reason, the cleaner's waiting reason, and each manual
  hold with the exact moment it auto-releases.
- **Hand-held devices come home on their own (D-2026-62).** A device you
  moved by hand used to stay held until the room was *seen* empty or you
  called `release_override` — in a room without presence sensors, that
  is never. A new global **Hand control** window (`manual_release_h`,
  default 12 h) now gives the device back after that many hours without
  a new hand on it; every manual move refreshes the lease. The
  empty-room release and `release_override` still win earlier, and `0`
  restores the old hold-until-released behavior.

### Changed
- **One honest sentence at setup.** The config flow's confirmation text
  no longer points at the retired onboarding wizard, and the README's
  teaser rule finally shows the DSL's real shape — a top-level list,
  which is exactly the format the repair message insists on.
- **Cleaning days live in the calendar, not the editor (D-2026-63).**
  The week agenda that listed and edited the cleaning calendar's events
  inside the room card is gone — Home Assistant's own calendar view does
  that, and the editor now just assigns the calendar.

### Fixed
- **A restart no longer loses the night (D-2026-73).** The blackout
  remembered "closed last night" in memory only — so after an update
  or reboot the blinds were not allowed to open again all day ("never
  open blindly"). The latch is now persisted: a mid-morning restart
  resumes the opening. Bedrooms also sleep in properly now: the plain
  night blackout defers to the wake-up window too, not just configured
  schedules — per room, so the bedroom's wake time still never holds
  the living room.
- **The editor blanked the whole room list (D-2026-69).** The round-20
  direction select crashed every cover row at render time, which took
  down every room card — no rooms, no add button. Fixed, each row now
  degrades to an inline error note instead, and a new head-less render
  check (`scripts/check_panel_render.js`) fails whenever the panel
  code throws on a row.
- **Every cover command used to arrive mirrored (D-2026-66).** The
  integration speaks closing degrees (100 = fully shut) but sent them
  raw into `set_cover_position`, where 0 % is closed — so a release
  closed the blinds and a blackout opened them. Positions are now
  converted per cover at the service boundary, with auto-detected or
  explicitly stated direction (see *Added*).
- **Night schedules could silently vanish (D-2026-67).** `dump()` never
  wrote the per-opening schedule fields back, so the first learned-value
  persist reset every custom `down_at`/`down_time`/`up_at`/`up_time` to
  its default on the next reload. The fields survive every round-trip
  now, and a test pins the full stored window dict.
- **An unfilled night-schedule time pair no longer means "closed all
  day" (D-2026-64).** An opening whose down trigger is *At time* with
  `down_time` equal to `up_time` inherited `in_window`'s all-day
  convention and closed its cover every hour — visibly right after a
  manual release, whatever the sky did. A zero-width window now never
  fires; the opening follows its other trigger instead.

### Added
- **Every opening has its own night schedule (D-2026-60).** Each cover
  now chooses when it closes — at dusk, when it is properly dark, with
  the global night rest or at an exact time — and what dares to open it
  again: at dawn, in the morning light, when the night rest ends or at
  an exact time. The old dusk→dawn behavior remains the default for
  every opening. The editor shows Close/Open trigger picks on each
  cover row, with a time field whenever *At time* is chosen.
- **Bedroom mornings belong to the sleepers (D-2026-60).** Whatever up
  trigger a bedroom opening has, nothing opens while the night could
  still go on: a configured alarm that has not rung keeps everything
  closed, otherwise an occupied bed does, and where there is no sensor
  the wake-up window (*Aufsteh-Fenster*, a new per-room threshold) ends
  the hold. A fixed up-time after the wake-up simply wins. The heating
  night setback holds for exactly as long (D-2026-61) and warms back up
  the moment the alarm rings or the bed goes empty — waking up counts
  as coming home.

### Fixed
- **The blind up/down jitter is over (D-2026-58).** Blinds jerked up
  and down before the evening close because the sun path opened covers
  the night rest had just closed and every cloud minute produced a new
  command. The sun path now only releases what it closed itself, never
  fights the night rest, ignores re-targets within 10 points and waits
  15 minutes of persistent fair weather before opening after a
  cloud-driven shade.
- **One robot, one pass (D-2026-59).** A vacuum shared by several rooms
  ran a whole-house pass per calendar that happened to be ON. The
  interval lock now lives on the robot — every room served by the same
  cleaner sees its last finish — rooms are only candidates while their
  *own* calendar event runs, and a closing calendar no longer interrupts
  a run in flight: the robot finishes what it started.

### Changed
- **The editor now speaks native Home Assistant (D-2026-57).** No more
  emoji anywhere: every action, group, opening and status glyph uses
  Home Assistant's own bundled MDI icons (`ha-icon`), the phone-compass
  needle included. Fields adopt HA's *filled* input style, buttons
  became 40 px pills with 44 px round icon buttons, cards follow the
  theme's card tokens and the disclosure carets grew to the native
  24 px size. Entity pickers read like native rows — 48 px tall, the
  entity's own icon (or its domain/device-class fallback), friendly
  name plus secondary entity id. A sticky app-header bar carries the
  real `ha-menu-button`, so the sidebar opens on phones again, and the
  sidebar entry is localized to the instance language (German:
  *Umgebungs-Editor*) while the editor header follows the user's
  language.

### Fixed
- **The compass dialog pre-selected the wrong capture width (D-2026-56).**
  “How much of the wall counts as sun on the glass” showed *both wall
  sides (±90°)* checked while the yellow wedge and the reading showed
  the saved ±45°: the dialog's `el()` helper set `checked` as an HTML
  attribute, where `false` still *is* the attribute — so both radios
  were “checked” and the last one won. Radio state now follows the
  stored sector: sector 90 → *main side (±45°)* with a ±45° wedge,
  sector 180 → *both wall sides (±90°)* with a ±90° wedge.

### Added
- **The compass belongs to every opening (D-2026-55).** The inline
  compass — dial, sun path, direction reading, edit dialog — now shows
  on *every* opening row, doors included, regardless of the shading
  checkbox: which way an opening faces is a property of the opening.
  The sun-now verdict and the sun-height band follow the *Sun shading*
  checkbox, which is exactly how the backend decides (it shades any
  opening that opted in, whatever its kind).
- **Manual control is queryable (D-2026-52).** The room's *Manual
  Override* binary sensor now carries a `held_entities` attribute —
  the exact devices a hand is on right now (until the room empties or
  `release_override` gives them back), so a dashboard can badge the
  one blind a human took over.
- **Manual state survives restarts (D-2026-53).** Holds and manually
  selected modes are persisted and restored on startup — a hand on a
  device stays a hand across HA restarts, and a room you pinned stays
  pinned until you change it yourself.

### Fixed
- **Manual holds work in rooms without sensorry (D-2026-53).** Three
  places read "no presence sensors" as "room empty" and undid every
  hand on a lamp, thermostat or blind: window blinds were never even
  watched for manual moves, the empty-room release cleared holds on the
  next tick, and lighting cleared them wholesale when leaving. Holds
  now register for every controlled device and, where presence is never
  *seen* empty, stand until you hand the device back with
  `release_override`; a device's first report after pairing or a
  restart is no longer mistaken for a hand at it.
- **Sun shading never closes fully in unmeasured rooms (D-2026-54).**
  Without an illuminance sensor even a `sunny` sky now only closes to
  *half* the shading target — moderate shading instead of a full
  blackout.

### Changed
- **Shading never assumes sun again (D-2026-50).** An unknown or
  missing weather entity, and `partlycloudy` without an illuminance
  sensor in the room, no longer close any blind. Cloudy afternoons stay
  open even in sensor-less rooms.
- **Opening rows rebuilt (D-2026-51).** Tick the *entity* to hand the
  blind to the integration; separate *Sun shading* and *Night rest*
  checkboxes decide what it does with it. The compass is back inline —
  a live mini dial with today's sun arc and the current sun position —
  with a *Sun now* reading, and the contact picker sits in a properly
  aligned row.
- **Room transitions are configurable again (D-2026-48).** The global
  card gained a *Room transitions* editor (passage sensor + rooms), and
  the cleaning robot now respects the graph: it only starts where a
  passage is free of people and heads home if its last free path fills
  up.
- **External cleaning is never fought (D-2026-49).** A run started by
  the custom_map dashboard button or by hand is left completely alone —
  the scheduler defers until the robot is docked again. The Cleaning
  docs were rewritten around calendar, interval, presence, passages and
  external runs.
- **One blackout rule for every room (D-2026-47).** Bedroom blinds no
  longer wait for deep dusk — every room closes at civil twilight.
  The exception moved to the morning: while someone is still asleep,
  the dawn opening waits and the blinds stay down.
- **Windows are openings now (D-2026-45).** Every blind row declares
  *window* or *door* and gets its own contact sensor — the integration
  knows which sensor belongs to which blind, doors keep blinds fully
  open, windows go to the ventilation position. Without a shading
  controller the Heating group edits the openings itself. The Blinds
  group is named **Rollläden/Blinds** — it moves the blinds, sun or no sun.
- **No more doubled pickers (D-2026-46).** Role rows that zones,
  openings or auto-discovery already own are hidden; configured
  overrides survive in a collapsed “N overrides” disclosure per group.
  The cleaning window start/end leave the card — the calendar sets the
  days (the bounds stay as number entities). The never-consumed
  `power_sensor` and `contact` roles became pure legacy: no wizard or
  group offers them; configured ones sit in Advanced to be removed.

### Fixed
- **Editor: "Add script" blanked the whole panel (D-2026-44).** The mode
  scripts section used a variable it never had — clicking the button
  crashed the render.

### Added
- **Sleep conditions with duration (D-2026-44).** "Media player is
  playing **for 5 minutes**" — a sleep-gate condition only defers the
  night once its state has held that long, trigger-style in the editor.
- **Cleaning week agenda in the editor (D-2026-43).** Assign a
  `cleaning_calendar` and the Cleaning group shows the calendar's week:
  events that open the cleaning window, day by day — add them inline,
  delete them with a click, no need to leave the editor.
- **Mode scripts (D-2026-41).** Bind a script or scene to a house mode
  and it runs the moment the house *enters* that mode — including the
  modes Auto walks into on its own (Sleep at night, Away when empty).
- **Sleep entry conditions (D-2026-42).** Time- and alarm-driven Sleep
  start is deferred while a configured condition holds, e.g. the
  bedroom speaker is still playing. Choosing Sleep by hand is never
  blocked.
- **Roles inside their controller group (D-2026-40).** The room card no
  longer hides every role picker in one "Advanced" pile: each controller
  now shows a **Devices & roles** section with exactly its own roles —
  the cleaner and cleaning calendar under Cleaning, the speaker and push
  target under Notifications, thermostats under Heating, and so on.
- **Duck-what's-in-the-room (D-2026-39).** A room with no explicit
  `speaker` role now ducks whatever `media_player` it contains, so
  announcements always lower the music like the legacy system did.
- **Ventilation position & open-door safety (D-2026-37).** Blinds no
  longer freeze mid-air when you ventilate: an open window pins every
  shade cover at `vent_position`, and a new `door_contact` role pins
  them fully open while a door is open — nobody gets shut in. Closing
  the contacts lets the sun and night paths re-assert on their own.
- **Dusk blackout for non-bedroom rooms (D-2026-38).** Rooms nobody
  sleeps in already close their blinds at civil twilight — in winter
  it is dark early and the privacy reason applies the moment the sun
  is down. Bedrooms keep the deep-dusk rule; `night_blinds_at_dusk`
  toggles the early close per room.
- **Venting buffers (D-2026-36).** Window contacts no longer punch
  through the heating instantly: the setpoint holds for
  `window_open_wait_min` after a window opens (quick cross-ventilation
  never touches it), only then steps back to eco, and it holds the
  setback for `window_resume_wait_min` after closing before the ladder
  reheats. Both are editor rows in the heating group.
- **One device per room (D-2026-27).** Every configured room is now a
  Home Assistant *device* — named after its area, placed inside it (so
  it appears on the room's dashboard too) and carrying that room's
  facts, switches and tunables; house-level entities stay under the
  integration itself. Entity ids and friendly names are unchanged.
- **Mode documentation.** The README explains every house mode: source
  priority (Manual > alarm > time > presence), the rank ladder with
  what each mode does to lighting, heating and notifications, and
  `Auto` last as the baseline that walks through the day.
- **Configuration-first Environment editor (D-2026-26).** The editor is
  now one page of pure configuration: a global card (weather, alarm
  panel, night rest, consideration cap and **global exceptions** —
  entities that opt out of the framework despite their room
  assignment) plus one collapsible card per room with every room
  visible at once; rooms are added and removed right in the editor.
  Zone lights got a **type** (main/ambient/task/night), shading rows
  are auto-filled from the covers assigned to the room's Home Assistant
  area (orientation and sun-elevation band are set per row through the
  compass — nothing is re-assigned), people sleeping in a room are
  configured on that room's card, and domain-filtered entity pickers
  replace raw entity-id fields. The rules tab is gone from the editor
  (the engine and its YAML files are unchanged).
- **A hand on a device outranks the automation (D-2026-32).** Manually
  moving a configured light, blind or thermostat *holds that device* —
  the automation, rule intents included, leaves it alone until the room
  empties or you give it back with the new `release_override` service
  (the perfect companion for a dashboard button). The room's Override
  sensor reports a hold, and the temporary room-wide `set_override`
  window stays as before.
- **Brightness band for the circadian look (D-2026-31).** Set the
  room's dimming range (`dim_min_pct`/`dim_max_pct`), and ambient
  lights now follow the room level *relatively* (`ambient_drop_pct`
  percent below the mains — the "20 % dimmer, always" behaviour)
  instead of an absolute value.
- **Comfort temperature is settable (D-2026-33).** The `comfort_temp`
  bound pins the temperature the automation heats up to — it beats
  the learned comfort and is the ceiling the ladder never passes.
- **Cleaning runs when the calendar says so (D-2026-35).** A
  `cleaning_calendar` entity owns the robot's run window: the lane
  opens with the event and closes with it, sending the robot home;
  the hour bounds remain the calendar-less mode.
- **Sensible announcement volume and budget (D-2026-34).** Speakers
  duck to `ducking_level` % for an announcement (capped by
  `notify_volume_max_pct`) and get their previous volume back
  afterwards — unless you changed it in the meantime;
  `max_announce_per_hour` limits non-critical speech per hour.

### Changed
- **"Tasks" is now "Cleaning" / "Reinigung" (D-2026-35)** everywhere
  the word appeared; the old `override_duration` bound retired with
  the room-wide hold semantics (D-2026-32). A latent cleaning bug
  surfaced on the way: while a run was active, the watchdog skipped
  every run-end check, so a closing window or manual stop only took
  effect between runs.
- **The phone compass works on Android (D-2026-28).** `deviceorientation`
  is *relative* on Chrome/Android — the north reference arrives on
  `deviceorientationabsolute` (and via the Generic Sensor API), which the
  control now listens to as well; plain relative events are never taken
  for a bearing. A device that reports movement but no north direction now
  says so instead of the misleading "no compass signal", and the
  first-signal grace period is longer.
- **Editor takes the Home Assistant Material look (D-2026-28).** Cards are
  elevated surfaces with wider room inside, sub-cards read as tonal
  layers, chips and buttons follow HA's filled/outlined variants, and
  every removal is one trash icon at the top right of its section.
  Controllers sit below their heading as wrapping chips, comfort ranges
  collapse into one group per controller ("n adjusted" badge), entity
  chips wrap instead of overflowing on phones, and removing a person from
  a room card deletes the entry instead of leaving an empty shell.
- Night rest now also closes a room's configured **window** covers, not
  only blinds-role covers — rooms shaded purely through windows go
  dark at night too.
- Entity pickers, auto-discovery and the bed-area logic now follow
  entities whose area is inherited from their **device** (the registry
  area alone used to hide them); with a room context, same-room
  entities sort first in every picker. The façade compass numbers its
  two steps and explains the drawn arc; the sun-height dialog explains
  the band and labels its presets.

### Added
- **Fully localised editor UI.** The Environment editor now follows the
  Home Assistant language end to end — footer buttons, window dialog,
  sun compass (direction chips, needle readout, phone-compass row),
  rule builder (file pickers, conditions with every fact and operator
  label, per-domain action labels, release sections), placeholders,
  empty states and status messages included (English and German
  catalogues, 319 strings maintained by `scripts/gen_editor_strings.py`).
- **Real phone compass alignment.** In the façade compass dialog,
  "📱 Start compass" now reads the phone's magnetometer: point the top
  of the phone at the glass and the needle follows live; "Use direction"
  adopts the bearing (permission prompt on iOS, smooth wrap-safe
  averaging, hidden where no compass can exist). Direction names fixed
  ("Southeast" instead of the truncated "theast").

- **Alarms, bedrooms and sleep zones (D-2026-24).** A person can name
  an alarm-clock entity (`alarm`) — while it is on, the night is over:
  the bedroom reheats immediately and the wake detection gets a signal.
  `bedroom` assigns a person's wake times to an area even without bed
  sensors. Zones gained a `sleep` flag: an occupied sleep zone makes the
  house considerate and feeds the new `binary_sensor…<area>_sleeping`
  entity / `area.sleeping` rule fact.
- **Environment editor UI (D-2026-23).** The panel now has tabs *Areas*
  / *People & sleep* / *Rules*: add or remove areas (offered from the
  HA area registry), edit every per-area setting — room type,
  controllers, role entity pickers with auto-discovered candidates,
  zones incl. sleep zones, per-controller tuning with defaults and
  explanations, mixed-room hysteresis — and manage weather/security,
  night rest, persons (wake times, alarm, bedroom, bed sides). One
  "Save configuration" button validates, applies and reloads without
  leaving the page; every label and help text follows the user's HA
  language (new `…/editor/strings` endpoint).

### Changed
- **The rule editor becomes the Environment editor (D-2026-23).** A new
  config REST endpoint exposes the whole house configuration — areas
  (incl. add/remove), per-area roles, zones, bounds, persons and global
  settings; writes pass the full validation gate, reload the entry and
  drop orphaned entities of removed areas. The panel survives the
  reload triggered by a save.
- **Entities have friendly, translated names now (D-2026-22).** The UI
  shows e.g. "Living Room Max Brightness" / "Wohnzimmer Max. Helligkeit"
  — the `dynamic_environment` prefix is gone from display names while
  entity_ids stay exactly as before (registry-anchored, language
  independent).
- **Rule set minimised (D-2026-21): the integration ships no rules
  anymore.** The four baseline rules became config-driven controller
  behaviour — transit presence light (new bound `transit_dim_frac`),
  consideration = night lights only, return-expected reheat (new bound
  `reheat_lead_min` flooring the learned ramp) and night rest for
  blinds-role covers (new bound `night_blind_position`, 0 disables).
  User rules still override the controllers wherever a baseline runs.
- Rule editor: the file picker holds your own rulesets only.

### Removed
- `rulesets_builtin/` and the editor's read-only "Built-in" group incl.
  the copy-built-in button; the ruleset REST API lists user files only.

### Added
- **Room cards are grouped per controller (D-2026-29).** Everything a
  controller owns now lives under its own collapsible group inside the
  room card: 💡 Lighting holds the zones and lamps, 🪟 Shading holds
  the area's covers, and each group's comfort ranges sit directly
  beneath its settings behind a small "Comfort ranges" label — instead
  of zones, blinds and one "Comfort ranges" pile as separate sections.
  Group headings carry badges counting what is configured ("1 zone",
  "2 adjusted"), and the open/closed state persists per room+domain.

### Fixed
- **Editor groups are no longer headed "Details" (D-2026-29).** The
  element helper built every tag outside a small whitelist with
  `createElementNS` — so `<summary>` elements arrived as *SVG* elements,
  which `<details>` ignores; Chrome then showed its generic "Details"
  caption and no group was recognisable. The helper now creates HTML
  elements for everything except an explicit SVG tag set (the same bug
  had silently hit `<strong>`).
- **Updated editor JS is picked up on reload (D-2026-29).** Browsers
  cache ES modules per URL, so a changed `panel.js` only appeared after
  a hard reload; the panel's module URL now carries a token that is new
  on every Home Assistant start.

### Fixed
- **An explicit house mode now holds.** `Eco`, `Away` or `Sleep` chosen
  in `select.dynamic_environment_house_mode` pin the house to that mode
  — like `Manual` pins the freeze — instead of being silently
  overridden by the alarm, time profiles or presence. `Auto` hands
  control back to the sources below.
- **Consistent disclosure in the editor.** Every collapsible now wears
  the same caret: "Advanced · role overrides" became a real group
  (icon, "n overridden" badge, persisted open/closed state) and the
  cover rows' "Details" picked up the matching marker.

### Changed
- **House modes documented to be understood, not looked up.** The
  README section explains each mode in prose and lays out `Auto`'s
  decision chain step by step — override window, rules, emptiness,
  consideration, the lux dead band, zone targeting, the circadian
  curve, the heating ladder with the learned reheat ramp — so nothing
  about `Auto` has to feel like magic.

## 0.1.0 — 2026-11-28

First development milestone: all functional phases P0–P6 of
[docs/PLAN.md](docs/PLAN.md) are implemented.

> **Note:** this milestone shipped with a German-first DSL and was flipped to
> **English-first everywhere** (D-2026-19) before any release: DSL keywords
> (`when`/`then`/`release`), operators (`below`/`between`/…), modes, roles,
> domain ids, service names, entity ids and file names are English. German
> remains only as a translation (`translations/de.json`), including
> translated mode names.

### Added

- Config flow for a single house-wide entry: areas, classes, role discovery,
  domain opt-in, presence-graph edges (condensed v1 flow, D-2026-12).
- World model: facts per area and house, three-level mode resolution
  (house → room → transit derivation), `consideration` and night-rest handling.
- Five domain controllers: `lighting` (circadian look, legacy parity),
  `shading`, `heating` (learned `reheat_rate` with vented/manual filters),
  `tasks` (single-lane cleaning scheduler) and `notifications`
  (urgency × mode channel grants).
- Declarative rule DSL (`when`/`then`/`release`, English operators) with
  guarded interpreter, user rulesets in
  `<config>/dynamic_environment/rulesets-user/` and a repairs issue for
  broken files.
- Graphical rule editor (admin panel, build-step-free vanilla JS): builds
  ruleset YAML through forms — fact pickers, per-domain actions, negation,
  or-groups, `release` — plus a sun compass that turns "which way does my
  facade face?" into azimuth matchers (D-2026-18). Files are only saved when
  the interpreter accepts them; a YAML expert mode exposes the raw DSL.
- Override windows on manual backend operation (D-2026-10).
- Services: `reload`, `recompute`, `export`, `import`, `notify`,
  `set_override`; diagnostics download; a built-in-card dashboard
  (`dashboards/dynamic_environment.yaml`).
- Tooling: 81-test suite (unit + pytest-homeassistant-custom-component),
  end-to-end smoke script against a throwaway instance, ruff + pre-commit
  with Conventional Commits, GitHub Actions CI (py3.14).

### Known limitations

- Not yet operated in a real house; bounds fine-tuning is open
  (docs/LEGACY-PARITY.md).
- Temperature semantics are Celsius; instances with non-metric units are
  not supported yet (docs/decisions.md D-2026-17).
- An import that adds/removes areas needs one config-entry reload for the
  entity platforms (D-2026-05 addendum).
- Speaker ducking is reserved (`ducking_level`) but not wired yet.
