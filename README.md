# Dynamic Environment

Rules-driven control for the whole house: lighting, shading, heating, tasks
and notifications — with a world model of **facts → modes → rules →
controllers** instead of a tree of template scripts.

> ⚠️ Early development. All functional phases P0–P5 of
> [docs/PLAN.md](docs/PLAN.md) are implemented and covered by tests plus an
> end-to-end smoke test, but the system has not run in a real house yet.
> The German-first rule DSL, mode names and entity scheme are defined in
> the plan; [docs/decisions.md](docs/decisions.md) records design decisions.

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

## Install (HACS, once published) / manual

Copy `custom_components/dynamic_environment/` into your Home Assistant
`custom_components/` folder, restart, then add the *Dynamic Environment*
integration from Settings → Devices & Services.

## Development

```bash
uv venv --python 3.14.2 .venv
uv pip install homeassistant==2026.11.3 pytest-homeassistant-custom-component ruff pre-commit
uv run pre-commit install --hook-type pre-commit --hook-type commit-msg

uv run pytest            # unit + integration tests
uv run ruff check .      # lint

scripts/run_test_instance.sh    # throwaway HA on :8123 with a mock house
scripts/smoke_test.py           # end-to-end against it (flows, services,
                                # live lighting behavior)
```

`scripts/run_test_instance.sh clean` removes the scratch instance.

Commit messages follow Conventional Commits; see
[CONTRIBUTING.md](CONTRIBUTING.md).

## Testing instance

A throwaway instance for manual smoke tests (never the production home):

```bash
scripts/run_test_instance.sh    # HA on http://localhost:8124
```
