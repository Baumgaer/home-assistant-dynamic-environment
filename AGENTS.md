# Repository Guidelines

This file is loaded by AI coding agents working in this repository. It complements
(does not replace) the user's global rules.

## Language: English, everywhere — always

Everything in this repository is written in English **at all times**:

- Code, identifiers, docstrings, comments, log messages
- Documentation, rules examples, commit messages, issue/PR text
- Anything newly created in this repo

There is no exception: Home Assistant UI strings come from `strings.json` /
`translations/en.json` (English), and German appears **only** in
`translations/de.json` as a translation — including translated mode names
(Auto/Energiespar/…). The rule DSL itself is English-first (D-2026-19).

## Git: no write commands without explicit instruction

No writing Git commands — `add`, `commit`, `push`, `merge`, `rebase`, `reset`,
`restore`, `stash`, `tag`, `clean`, `rm`, `mv`, `cherry-pick`, `worktree add|remove`,
or branch switches that change the working tree — unless explicitly asked.

Read-only commands are always allowed: `status`, `diff`, `log`, `show`, `blame`,
`ls-files`, `fetch`.

Editing files is allowed; staging, committing or pushing is not. If it is unclear
whether a command writes: ask first and name the command.

## Plan and documentation locations

- **The plan** lives in [`docs/PLAN.md`](docs/PLAN.md). It is the single source of
  truth for architecture, data model, rule DSL, and phases (P0–P6). Significant
  design decisions must be reflected there.
- **Detailed feature docs** live in `docs/` (`RULES.md` for the rule DSL,
  `LEGACY-PARITY.md` for the cross-check against the legacy system).
- The integration code lives under `custom_components/dynamic_environment/`,
  user-facing runtime config (`<config>/dynamic_environment/`) is documented in
  the plan and never committed.
