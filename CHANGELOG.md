# Changelog

All notable changes to this project are documented here; the decision log
with rationale lives in [docs/decisions.md](docs/decisions.md).

## 0.1.0 — 2026-11-28

First development milestone: all functional phases P0–P6 of
[docs/PLAN.md](docs/PLAN.md) are implemented.

### Added

- Config flow for a single house-wide entry: areas, classes, role discovery,
  domain opt-in, presence-graph edges (condensed v1 flow, D-2026-12).
- World model: facts per area and house, three-level mode resolution
  (house → room → transit derivation), `rücksicht` and night-rest handling.
- Five domain controllers: `licht` (circadian look, legacy parity),
  `beschattung`, `heizung` (learned `aufheizrate` with vented/manual filters),
  `aufgaben` (single-lane cleaning scheduler) and `benachrichtigung`
  (urgency × mode channel grants).
- Declarative rule DSL (`when`/`then`/`aufhebung`, German operators) with
  guarded interpreter, user rulesets in
  `<config>/dynamic_environment/rulesets-nutzer/` and a repairs issue for
  broken files.
- Graphical rule editor (admin panel, build-step-free vanilla JS): builds
  ruleset YAML through forms — fact pickers, per-domain actions, negation,
  or-groups, `aufhebung` — plus a sun compass that turns "which way does my
  facade face?" into azimuth matchers (D-2026-18). Files are only saved when
  the interpreter accepts them; a YAML expert mode exposes the raw DSL.
- Override windows on manual backend operation (D-2026-10).
- Services: `reload`, `recompute`, `export`, `import`, `benachrichtige`,
  `setze_override`; diagnostics download; a built-in-card dashboard
  (`dashboards/dynamic_environment.yaml`).
- Tooling: 79-test suite (unit + pytest-homeassistant-custom-component),
  end-to-end smoke script against a throwaway instance, ruff + pre-commit
  with Conventional Commits, GitHub Actions CI (py3.13).

### Known limitations

- Not yet operated in a real house; bounds fine-tuning is open
  (docs/LEGACY-PARITY.md).
- Temperature semantics are Celsius; instances with non-metric units are
  not supported yet (docs/decisions.md D-2026-17).
- An import that adds/removes areas needs one config-entry reload for the
  entity platforms (D-2026-05 addendum).
- Speaker ducking is reserved (`ducking_level`) but not wired yet.
