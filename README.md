<div align="center">

<img src="docs/images/logo.svg" alt="Dynamic Environment" width="128" />

# Dynamic Environment

**The house that watches the sky.** Lighting, shading, heating, cleaning
and notifications for Home Assistant — from one controller that knows
your rooms, your people and the sun.

Free. No YAML. One model of your whole house.

[![CI][ci-shield]][ci-link]
[![Release][rel-shield]][rel-link]
[![HA 2026.10+][ha-shield]][hacs]
[![Tests: 364 passing][tests-shield]][tests-link]
[![License: MIT][mit-shield]][mit-link]

[![Download with HACS][hacs-btn]][hacs-repo]
[![Add integration][config-btn]][config-link]

</div>

![The editor: floors, rooms and their devices — every field explained.](docs/images/editor-main.png)

This is the Dynamic Environment editor. It is in your sidebar once the
integration is set up, and it *is* the configuration — have a look
around.

> [!WARNING]
> **🧪 Beta — the feedback round before 1.0.** Every feature is
> implemented, field-tested in a real house and covered
> by 364 tests plus an end-to-end smoke test. Breaking changes stay
> possible until 1.0, but the config format has a migration path and the
> [decision log](docs/decisions.md) explains every change.

## Sound familiar?

- Fifty automations, and the blinds still rise at 5:03 while someone
  is sleeping.
- The vacuum starts the moment the last person leaves — straight over
  the shoes, straight through the hallway where someone is brushing
  their teeth.
- Your `input_boolean` note pads have notes. Nobody remembers which
  ones matter.
- The heating runs toasty rooms for an empty house — and is still cold
  at the minute you walk in.

Nothing crashes. The house just stops making sense. Dynamic Environment
gives it one brain: a world model of rooms, people and sun that every
automation decision reads from — and shows in the mirror while it
decides.

## What you get

**🚪 It knows your rooms.** Every HA area becomes a managed room with
zero YAML: its devices participate by default (lamps, motion sensors,
covers, thermostats, vacuums, speakers), the dashboard groups come for
free, and rooms know how they connect — **passages** turn a door sensor
into the house's floor plan.

**💡 It lights the day.** A circadian curve carries the room's lux
band from 1800 K mornings to 6000 K noon; **zones** aim the light at the
corners people actually sit in, and transit rooms light *with* whoever
walks through. [Auto, in detail](docs/modes/auto.md)

**🪟 It watches the sun.** Every window learns which way its glass
faces (a phone compass dialog measures it) and shades against glare —
scaled by how bright the room really is. In the morning, a **wake
gate** holds bedroom blinds until the alarm rang, the bed emptied, or
the wake band ran out. [Sleep, in detail](docs/modes/sleep.md)

**🔥 It learns when you come home.** Comfort while present, eco after a
grace period, deep setback under Away — and a learned pre-heat that has
the room warm *at* your usual minute, not two hours early.

**🎭 It runs on one mode.** One mode rules the house — ✨ Auto, 🌅
Morning, ☀️ Active, 🌇 Evening, 🍃 Eco, 🚪 Away, 🏖️ Holiday, 🌙 Sleep,
🎯 Focus, 🎬 Film, 🕯️ Ambience, 🎉 Party, ✋ Manual — and every room
follows or states its own will. All thirteen, one file each:
[docs/modes/](docs/modes/README.md)

**🤖 It cleans when rooms are dirty, not when the clock says so.** The
robot runs on booked days, asks the rooms first in their own words,
waits for every sleeper it can be heard from, and retries when it got
stuck. Queue, pause and resume runs from the dashboard.
[A day of it](docs/A-DAY.md)

**🔕 It knows when to shut up.** The night rest silences speakers,
announcements duck the music and restore it, an hourly budget keeps the
house from chattering — water alarms always get through.

**🧰 It respects your hand.** Touch one lamp and the house holds *that
lamp* and keeps its hands off the rest; picking a mode hands it back.
When the defaults aren't yours, [declarative rules](docs/RULES.md)
override any controller — validated YAML, never trigger spaghetti —
and diagnostics sensors show *why* the house does what it does.

## A day with the house

🌌 Night carries a faint path across dark rooms, nothing speaks.
🌄 Dawn waits behind the wake gate. ☕ The kitchen earns its full
programme ten minutes after you actually stay. ☀️ Blinds glide against
the west sun and lift to the vent position when you open the window.
🚪 Away darkens everything, heats deep — and computes your warm return
while you're gone. 🍷 The house holds every lamp you touch yourself.
🌙 Sleep arrives when the music ends, not before.

With all the numbers, default by default:
[a whole day with the house](docs/A-DAY.md).

## See it

![The room card: devices participate by default.](docs/images/editor-room.png)

![The sun compass: which way does my glass face? Measured.](docs/images/editor-compass.png)

![The house at a glance: every room, its mode, its facts.](docs/images/dashboard-house.png)

## When the defaults aren't yours

Anything a controller does, a rule may outvote — validated YAML, per
area or house-wide, and broken files become repairs issues instead of
a broken house:

```yaml
- id: movie-night
  domain: lighting
  scope: area
  when:
    media_player.living_room: playing
    area.occupied: true
  then:
    on: true
    brightness_pct: dim_min_pct   # bare bound names resolve per room
```

Conditions compare, match sets and ranges, negate with `!` and combine
with `or`/`and`; unknown facts never match; the last match wins. Full
grammar: [docs/RULES.md](docs/RULES.md) · starter:
[docs/example-rules.yaml](docs/example-rules.yaml).

## Safe to try

- **Free and open source.** MIT, no account, no cloud.
- **Adding it changes nothing.** An empty house is a harmless house;
  every device participates until you opt it out — and every room and
  controller has its own power toggle.
- **Easy to remove.** Delete the config entry and the integration's
  entities go with it; your automations were never its to begin with.
- **Nothing is hidden.** Every world-model fact is a sensor, every
  decision shows in diagnostics, every design call is argued in the
  [decision log](docs/decisions.md).

> Dynamic Environment is not part of the Home Assistant project. It is
> a community project, not made, endorsed or supported by the Home
> Assistant project, and it comes as-is, without warranty.

## Get Dynamic Environment

> [!IMPORTANT]
> You need **Home Assistant 2026.10** or newer.

**HACS:** Integrations → **⋮** → *Custom repositories* → add this repo,
category **Integration** → *Download* **Dynamic Environment** →
restart Home Assistant. **Manual:** copy `custom_components/dynamic_environment/`
into your config and restart.

Then: Settings → Devices & Services → Add integration →
**Dynamic Environment** → confirm the one step. Open the panel from
the sidebar and switch on what you want — devices are discovered, help
texts explain every field, and *Save configuration* applies instantly.

> [!TIP]
> There is no wizard: adding the integration creates an empty, harmless
> house, and every HA area is a managed room from the first tick.

Done. The house has a brain.

![One confirmation](docs/images/setup-confirm.png)

## Like Dynamic Environment?

A ⭐ on [GitHub](https://github.com/Baumgaer/home-assistant-dynamic-environment)
helps others find it — and bug reports shape the road to 1.0, so
[yours](https://github.com/Baumgaer/home-assistant-dynamic-environment/issues)
is a feature request in disguise.

## More

- **Modes:** all thirteen, in detail — [docs/modes/](docs/modes/README.md)
- **A day with the house:** defaults from midnight to midnight — [docs/A-DAY.md](docs/A-DAY.md)
- **Rules:** the DSL, normative — [docs/RULES.md](docs/RULES.md) · copy-paste starter — [docs/example-rules.yaml](docs/example-rules.yaml)
- **Services and entities:** the complete reference — [docs/SERVICES.md](docs/SERVICES.md)
- **Architecture:** world model, engines, phases — [docs/PLAN.md](docs/PLAN.md)
- **Why it is the way it is:** [docs/decisions.md](docs/decisions.md) (D-2026-*)
- **When in doubt:** `sensor.dynamic_environment_house_diagnostics` packs mode, source, per-room targets and holds into one entity.
- **Contributing:** setup, tests, the release bot — [CONTRIBUTING.md](CONTRIBUTING.md)
- **Changelog:** [CHANGELOG.md](CHANGELOG.md)
- **License:** [MIT](LICENSE)

Thanks to everyone who already contributed! ❤️

[![Contributors](https://contrib.rocks/image?repo=Baumgaer/home-assistant-dynamic-environment)](https://github.com/Baumgaer/home-assistant-dynamic-environment/graphs/contributors)

<!-- badge links -->
[ci-shield]: https://github.com/Baumgaer/home-assistant-dynamic-environment/actions/workflows/ci.yml/badge.svg
[ci-link]: https://github.com/Baumgaer/home-assistant-dynamic-environment/actions/workflows/ci.yml
[rel-shield]: https://img.shields.io/github/v/tag/Baumgaer/home-assistant-dynamic-environment?label=release&color=blue
[rel-link]: https://github.com/Baumgaer/home-assistant-dynamic-environment/releases
[ha-shield]: https://img.shields.io/badge/Home%20Assistant-2026.10%2B-blue?logo=homeassistant
[hacs]: hacs.json
[tests-shield]: https://img.shields.io/badge/tests-364%20passing-brightgreen
[tests-link]: tests/
[mit-shield]: https://img.shields.io/badge/License-MIT-yellow
[mit-link]: LICENSE
[hacs-btn]: https://img.shields.io/badge/Download%20with-HACS-41BDF5?style=for-the-badge&logo=homeassistant&logoColor=white
[hacs-repo]: https://my.home-assistant.io/redirect/hacs_repository/?owner=Baumgaer&repository=home-assistant-dynamic-environment&category=integration
[config-btn]: https://img.shields.io/badge/Add%20integration-Dynamic%20Environment-41BDF5?style=for-the-badge&logo=homeassistant&logoColor=white
[config-link]: https://my.home-assistant.io/redirect/config_flow_start/?domain=dynamic_environment
