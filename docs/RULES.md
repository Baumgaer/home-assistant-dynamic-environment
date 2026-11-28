# Rule DSL reference

The rule interpreter (`engine/rules.py`, plan §9, decisions D-2026-09) reads
declarative YAML rulesets written in the German-first DSL. This page is the
normative reference for what is (and is not) valid. A copy-paste starting
point ships as [`example-rules.yaml`](example-rules.yaml). You do not have
to write any of it by hand — the **Regel-Editor** panel builds rulesets
from this exact schema (D-2026-18); this document describes what it emits.

## Where rulesets live

| Location | Order | Notes |
|---|---|---|
| `rulesets_hausintern/*.yaml` (inside the package) | first, by file name | shipped defaults, read-only |
| `<config>/dynamic_environment/rulesets-nutzer/*.yaml` | after that, by file name | survives updates; a broken file is reported by the `reload` service but never takes the engine down |

Within and across both directories **file order is precedence**: the *last*
matching rule wins. A user file named `zz_sonderregeln.yaml` therefore
overrides every shipped rule. Reload with the service
`dynamic_environment.reload` (returns the list of load errors, also logged).

## Anatomy of a rule

```yaml
- id: blendfrei-arbeitsplatz      # required, unique-ish, used in diagnostics
  domain: beschattung             # required, one of the known domains
  scope: flaeche                  # required: flaeche | haus
  when:                           # required, all keys AND-ed
    sonne.elevation: [10, 45]     # two numbers = inclusive range
  then: { position: 40, grund: blendfrei }   # required, the intent
  aufhebung:                      # optional release behavior
    wenn:                         # OR over the entries
      - sonne.elevation: { unter: 10 }
      - flaeche.belegt: false
    zurueck: offen
```

`scope: haus` evaluates once per tick against house facts only; `scope:
flaeche` evaluates per area with house facts available as well.

## Facts

Unknown facts (sensor not configured for the area, value `unknown`/
`unavailable`) **never match** — a rule with an unsatisfied fact is simply
not active. Bare names resolve as `name` → `flaeche.<name>` →
`haus.<name>`, so `belegt` works inside `scope: flaeche`.

House scope:

| Fact | Type | |
|---|---|---|
| `haus.modus` | `Auto` … `Manuell` | resolved house mode |
| `haus.anwesend` | bool | any person home |
| `haus.sicherheit` | str \| None | Alarmo state, if bridged |
| `sonne.elevation`, `sonne.azimut` | float | degrees |
| `wetter.zustand` | str | weather entity state |
| `aussen.lux`, `aussen.temperatur` | float | if configured |
| `energiepreis` | float \| None | if configured |

Area scope (prefix `flaeche.`):

| Fact | Type | |
|---|---|---|
| `modus` | str | resolved area mode |
| `abgeleiteter_modus` | str \| None | only for transit areas |
| `klasse` | `bewohnt` \| `gemischt` \| `transit` | |
| `belegt` | bool | presence |
| `belegt_seit_min`, `erwartet_ab_min` | float \| None | minutes |
| `lux` | float \| None | aggregated brightness |
| `temp_ist`, `preset` | float / str | heating facts |
| `personen_im_raum` | int | coarse estimate |
| `rücksicht`, `override` | bool | considerate mode / human window |

## Matchers

| Syntax | Meaning |
|---|---|
| `fact: value` | equality (numbers compare across int/float) |
| `fact: [a, b, c]` | set membership |
| `fact: [10, 45]` | two *numbers* → inclusive range (not membership!) |
| `fact: { ueber: 3 }` | comparisons: `ueber`, `ueber_gleich`, `unter`, `unter_gleich`, `zwischen`, `gleich`, `ungleich` |
| `fact: { ueber: lux_min }` | a *bare word* operand resolves to that area's bound (number entity) |
| `fact: !not [Manuell]` | negates whatever matcher follows |
| `oder: [ {…}, {…} ]` | disjunction of full sub-conditions |
| `und: [ {…}, {…} ]` | splices nested AND conditions (sugar) |

`when` maps are AND over all entries; `oder` entries must each match *in
addition* to the plain keys.

## Actions (`then`)

The `then` mapping is the winning rule's *intent*; each domain reads its own
keys (unknown keys are ignored). Every controller treats `grund` as a free
reason label.

| Domain | Keys |
|---|---|
| `licht` | `an: true/false`, `helligkeit_pct`, `dimm_frac` (fraction of the circadian cap), `farbe_hue`, `nachtlicht_nur`, `zone_nur` |
| `beschattung` | `position` (0 = open, 100 = closed) |
| `heizung` | `preset` (`comfort`, `eco`, `eco_tief`, `schlaf`, `frost`) |
| `benachrichtigung` | `meldung` (required), `dringlichkeit: info/wichtig/kritisch` |
| `aufgaben` | `an: true` re-queues the area, `an: false` stops its run |

An intent **holds** while its rule matches: the area stays in that state
until the rule stops matching (then the controller's automatic behavior
resumes) or an `aufhebung` fires.

## Release (`aufhebung`)

Normally an intent just vanishes when its `when` no longer matches.
`aufhebung` describes the *explicit return move* for actuator domains:
`wenn` ORs its entries, `zurueck` names the move. For `beschattung` the
tokens are `offen` and `zu`; other domains currently ignore the token.

## Full example

```yaml
# <config>/dynamic_environment/rulesets-nutzer/homeoffice.yaml
- id: homeoffice-blendschutz
  domain: beschattung
  scope: flaeche
  when:
    sonne.elevation: [10, 45]
    flaeche.belegt: true
  then: { position: 40, grund: homeoffice }
  aufhebung:
    wenn:
      - sonne.elevation: { unter: 10 }
      - flaeche.belegt: false
    zurueck: offen

- id: besuch-licht
  domain: licht
  scope: flaeche
  when:
    haus.modus: [Ambiente, Party]
    flaeche.klasse: bewohnt
  then: { an: true, dimm_frac: 0.7, grund: besuch }
```

After editing: call `dynamic_environment.reload` (or restart). Broken rules
are listed by the service and in the error log — the last *valid* state of
that file stays loaded.
