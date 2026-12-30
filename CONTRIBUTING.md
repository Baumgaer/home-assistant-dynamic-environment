# Contributing

## Language

Code, comments, docstrings, commit messages and docs are **English**.
String sources follow HA convention: `strings.json` and `translations/en.json`
are English, the German UI ships in `translations/de.json` only. Domain
identifiers that *are* the product (mode names, roles, DSL keywords such as
`release`, service field names) are **English-first** by design (D-2026-19);
German mode names are a translation concern (`entity.select.*.state`).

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
uv pip install homeassistant==2026.11.3 ruff pre-commit
uv run pre-commit install --hook-type pre-commit --hook-type commit-msg

# the test suite pins its own HA version — keep it in a second venv
uv venv --python 3.14 .venv-test
uv pip install --python .venv-test/bin/python pytest-homeassistant-custom-component
.venv-test/bin/python -m pytest -q
```

Pin the Home Assistant version to whatever the reference instance runs —
see `homeassistant:` in `hacs.json` and `docs/decisions.md` D-2026-01.

## Test discipline

- Everything computable without HA goes into `engine/` (no HA imports) and
  gets plain pytest coverage.
- HA-facing behavior (config flow, entities, controllers) is covered with
  `pytest-homeassistant-custom-component` under `tests/`. Note: PHCC pins
  its own HA version, so run it from a separate venv (`.venv-test`, see
  D-2026-01) — never mix it with the pinned dev venv.
- Tests that write into `hass.config.path()` (e.g. user rulesets) must
  clean up in `finally`: PHCC shares one `testing_config` directory across
  tests.
- Keep the suite green before every commit; hooks run ruff only, not pytest.
  CI (`.github/workflows/ci.yml`) runs ruff and the full pytest suite on
  every push/PR.

## Live smoke test

Against a real (throwaway) instance, end to end:

```bash
scripts/run_test_instance.sh      # HA on :8123, mock-house + demo backends
.venv/bin/python scripts/smoke_test.py   # config flow, services, lighting
                                 # behavior, override window, user rulesets,
                                 # cover/climate/vacuum intents, diagnostics
scripts/run_test_instance.sh clean
```

## Releases

**Releases run themselves.** Push Conventional Commits (`feat:`,
`fix:` …) to `main` — the version bot reads the commits since the last
release, stamps `manifest.json`, tags `v<version>` and publishes the
GitHub Release with the HACS-ready zip. So: never bump the version by
hand and never tag manually; the bot owns that. A tag that already
exists (hotfix, repair) goes through the manual
`.github/workflows/release.yml` workflow (`workflow_dispatch`, tag as
input).

## Design changes

Significant architecture changes must be reflected in `docs/PLAN.md` and
recorded as a new entry in `docs/decisions.md`.
