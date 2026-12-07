# Rule DSL reference

The rule interpreter (`engine/rules.py`, plan §9, decisions D-2026-09) reads
declarative YAML rulesets written in the English-first DSL. This page is the
normative reference for what is (and is not) valid. A copy-paste starting
point ships as [`example-rules.yaml`](example-rules.yaml).

Since D-2026-26 rulesets are edited as plain YAML files in
`<config>/dynamic_environment/rulesets-user/` — the **Environment editor**
is a pure configuration surface (rooms, zones, shading, people) and
deliberately does not build rules. Every validation error this document
describes is still reported precisely, by the `reload` service, the REST
endpoint (`POST /api/dynamic_environment_editor/ruleset/<file>`) and the
repairs card.

## Where rulesets live

| Location | Order | Notes |
|---|---|---|
| `<config>/dynamic_environment/rulesets-user/*.yaml` | by file name | survives updates; a broken file is reported by the `reload` service but never takes the engine down |

Since D-2026-21 the integration ships **no** rules of its own: everything a
house does by default (transit presence light, consideration caps, reheat
before wake-up, night rest for blinds) is config-driven controller
behaviour. The DSL layers user rules on top — a matching rule's intent
always wins over the controllers, which is also how you switch a baseline
off in a single room.

Within the directory **file order is precedence**: the *last* matching
rule wins. Reload with the service
`dynamic_environment.reload` (returns the list of load errors, also logged).

## Anatomy of a rule

```yaml
- id: anti_glare-workspace      # required, unique-ish, used in diagnostics
  domain: shading             # required, one of the known domains
  scope: area                  # required: area | house
  when:                           # required, all keys AND-ed
    sun.elevation: [10, 45]     # two numbers = inclusive range
  then: { position: 40, reason: anti_glare }   # required, the intent
  release:                      # optional release behavior
    when:                         # OR over the entries
      - sun.elevation: { below: 10 }
      - area.occupied: false
    return: open
```

`scope: house` evaluates once per tick against house facts only; `scope:
area` evaluates per area with house facts available as well.

## Facts

Unknown facts (sensor not configured for the area, value `unknown`/
`unavailable`) **never match** — a rule with an unsatisfied fact is simply
not active. Bare names resolve as `name` → `area.<name>` →
`house.<name>`, so `occupied` works inside `scope: area`.

House scope:

| Fact | Type | |
|---|---|---|
| `house.mode` | `Auto` … `Manual` | resolved house mode |
| `house.at_home` | bool | any person home |
| `house.security` | str \| None | Alarmo state, if bridged |
| `sun.elevation`, `sun.azimuth` | float | degrees |
| `weather.state` | str | weather entity state |
| `outdoor.lux`, `outdoor.temperature` | float | if configured |
| `energy_price` | float \| None | if configured |

Area scope (prefix `area.`):

| Fact | Type | |
|---|---|---|
| `mode` | str | resolved area mode |
| `derived_mode` | str \| None | only for transit areas |
| `class` | `inhabited` \| `mixed` \| `transit` | |
| `occupied` | bool | presence |
| `occupied_for_min`, `away_in_min` | float \| None | minutes |
| `lux` | float \| None | aggregated brightness |
| `temperature`, `preset` | float / str | heating facts |
| `people_in_room` | int | coarse estimate |
| `consideration`, `override` | bool | considerate mode / human window |
| `sleeping` | bool | an asleep bed side or an occupied sleep zone |

## Matchers

| Syntax | Meaning |
|---|---|
| `fact: value` | equality (numbers compare across int/float) |
| `fact: [a, b, c]` | set membership |
| `fact: [10, 45]` | two *numbers* → inclusive range (not membership!) |
| `fact: { above: 3 }` | comparisons: `above`, `at_least`, `below`, `at_most`, `between`, `equals`, `not_equals` |
| `fact: { above: lux_min }` | a *bare word* operand resolves to that area's bound (number entity) |
| `fact: !not [Manual]` | negates whatever matcher follows |
| `or: [ {…}, {…} ]` | disjunction of full sub-conditions |
| `and: [ {…}, {…} ]` | splices nested AND conditions (sugar) |

`when` maps are AND over all entries; `or` entries must each match *in
addition* to the plain keys.

## Actions (`then`)

The `then` mapping is the winning rule's *intent*; each domain reads its own
keys (unknown keys are ignored). Every controller treats `reason` as a free
reason label.

| Domain | Keys |
|---|---|
| `lighting` | `on: true/false`, `brightness_pct`, `dimm_frac` (fraction of the circadian cap), `color_hue`, `nightlight_only`, `zone_only` |
| `shading` | `position` (0 = open, 100 = closed) |
| `heating` | `preset` (`comfort`, `eco`, `eco_deep`, `sleep`, `frost`) |
| `notifications` | `message` (required), `urgency: info/warning/critical` |
| `tasks` | `on: true` re-queues the area — lifting day mark, calendar gate and the attempt cycle — `on: false` stops its run and cancels a pending preparation |

The shading `position` is a closing degree and every cover position the
integration is asked for or configured to speak is one: 0 is fully
open, 100 fully shut, whatever the cover itself reports back (D-2026-66
converts per cover at the service boundary — Home Assistant covers
count the other way, 0 % = closed).

An intent **holds** while its rule matches: the area stays in that state
until the rule stops matching (then the controller's automatic behavior
resumes) or a `release` fires.

## Release (`release`)

Normally an intent just vanishes when its `when` no longer matches.
`release` describes the *explicit return move* for actuator domains:
`when` ORs its entries, `return` names the move. For `shading` the
tokens are `open` and `closed`; other domains currently ignore the token.

## Full example

```yaml
# <config>/dynamic_environment/rulesets-user/homeoffice.yaml
- id: homeoffice-glare
  domain: shading
  scope: area
  when:
    sun.elevation: [10, 45]
    area.occupied: true
  then: { position: 40, reason: homeoffice }
  release:
    when:
      - sun.elevation: { below: 10 }
      - area.occupied: false
    return: open

- id: guest-lighting
  domain: lighting
  scope: area
  when:
    house.mode: [Ambience, Party]
    area.class: inhabited
  then: { on: true, dimm_frac: 0.7, reason: guests }
```

After editing: call `dynamic_environment.reload` (or restart). Broken rules
are listed by the service and in the error log — the last *valid* state of
that file stays loaded.
