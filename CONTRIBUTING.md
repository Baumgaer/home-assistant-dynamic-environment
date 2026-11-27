# Contributing

## Language

Code, comments, docstrings, commit messages and docs are **English**.
UI strings and first-level identifiers (modes, roles, DSL keywords such as
`aufhebung`) are **German-first** by design.

## Commits

Conventional Commits, enforced by the `commit-msg` hook:

```text
feat(engine): transit derivation tie-break prefers house mode
fix(entities): number entity clamps to bound min/max
docs(decisions): D-2026-05 config storage
```

Scopes: `engine`, `domains`, `entities`, `config`, `rules`, `docs`, `repo`.

## Setup

```bash
uv venv --python 3.14.2 .venv
uv pip install homeassistant==2026.11.3 pytest-homeassistant-custom-component ruff pre-commit
uv run pre-commit install --hook-type pre-commit --hook-type commit-msg
```

Pin the Home Assistant version to whatever the reference instance runs —
see `manifest.json` `homeassistant:` and `docs/decisions.md` D-2026-01.

## Test discipline

- Everything computable without HA goes into `engine/` (no HA imports) and
  gets plain pytest coverage.
- HA-facing behavior (config flow, entities, controllers) is covered with
  `pytest-homeassistant-custom-component` under `tests/`.
- Keep the suite green before every commit; hooks run ruff only, not pytest.

## Design changes

Significant architecture changes must be reflected in `docs/PLAN.md` and
recorded as a new entry in `docs/decisions.md`.
