# Dynamic Environment

Rules-driven control for the whole house: lighting, shading, heating, tasks
and notifications — with a world model of **facts → modes → rules →
controllers** instead of a tree of template scripts.

> ⚠️ Early development. All functional phases P0–P5 of
> [docs/PLAN.md](docs/PLAN.md) are implemented and covered by 54 tests plus
> an end-to-end smoke test that drives lighting, shading, heating and
> cleaning against real backend entities — but the system has not run in a
> real house yet. The German-first rule DSL, mode names and entity scheme
> are defined in the plan; [docs/decisions.md](docs/decisions.md) records
> design decisions and [docs/ENTGEGENPRUEFUNG.md](docs/ENTGEGENPRUEFUNG.md)
> the point-for-point comparison with the legacy it replaces.

## Core ideas

```mermaid
flowchart LR
    E[(Entity states)] --> F[Facts<br/>per area + house]
    F --> M[Modes<br/>haus → raum → transit]
    F --> R[Rules<br/>when / then / aufhebung]
    M --> R
    R --> C[Domain controllers<br/>licht · beschattung · heizung<br/>aufgaben · benachrichtigung]
    M --> C
    C --> S[Service calls<br/>with override awareness]
```

- **Facts** — normalized room/global sensors are the only language rules read.
- **Modes** (`Auto`, `Energiespar`, `Abwesenheit`, `Schlafen`, `Konzentriert`,
  `Ambiente`, `Party`, `Manuell`) are policy sets resolved on three levels
  (house → room → transit areas derive automatically).
- **Rules** are declarative YAML (`when`/`then`/`aufhebung`) interpreted by a
  guarded engine; user rulesets live in
  `<config>/dynamic_environment/rulesets-nutzer/` and survive updates.
  Full DSL reference: [docs/regeln.md](docs/regeln.md),
  copy-paste starting point: `docs/beispiel-regelwerk.yaml`.
- **Domain controllers** know only their typed roles (hauptlicht, rolladen,
  thermostate …) and the resolved intent — membership is opt-out, validation
  replaces convention.
- **Manual operation** opens a time-boxed override window instead of mutating
  labels.

A user rule reads (operators are German, lists are ranges or set membership,
`!not` negates, later rules win):

```yaml
- id: abenddaemmerung
  domain: licht
  scope: flaeche
  when:
    flaeche.belegt: true
    flaeche.lux: { unter: 40 }
    haus.modus: !not [Manuell]
  then: { an: true, grund: daemmerung }
```

`aufhebung` keeps such an intent held even after `when` goes false — until a
release condition fires (see `blendfrei.yaml` for a shading example with
`aufhebung.wenn` + `zurueck`).

## Install (HACS, once published) / manual

Copy `custom_components/dynamic_environment/` into your Home Assistant
`custom_components/` folder, restart, then add the *Dynamic Environment*
integration from Settings → Devices & Services.

A ready-made control dashboard (built-in cards only) ships as
[`dashboards/dynamic_environment.yaml`](dashboards/dynamic_environment.yaml).

## Development

```bash
uv venv --python 3.14.2 .venv
uv pip install homeassistant==2026.11.3 ruff pre-commit
uv run pre-commit install --hook-type pre-commit --hook-type commit-msg

# the test suite pins its own HA version — keep it in a second venv
uv venv --python 3.14 .venv-test
uv pip install --python .venv-test/bin/python pytest-homeassistant-custom-component
.venv-test/bin/python -m pytest -q     # unit + integration tests (51)
.venv/bin/ruff check .                 # lint

scripts/run_test_instance.sh           # throwaway HA on :8123 + mock house
.venv/bin/python scripts/smoke_test.py # end-to-end: onboarding, config flow,
                                       # services, lighting + override window,
                                       # user rulesets, demo cover/climate/
                                       # vacuum intents, diagnostics
scripts/run_test_instance.sh clean     # remove the scratch instance
```

Commit messages follow Conventional Commits; see
[CONTRIBUTING.md](CONTRIBUTING.md). Design decisions are logged in
[docs/decisions.md](docs/decisions.md), releases in
[CHANGELOG.md](CHANGELOG.md) and the legacy-system comparison in
[docs/ENTGEGENPRUEFUNG.md](docs/ENTGEGENPRUEFUNG.md).
