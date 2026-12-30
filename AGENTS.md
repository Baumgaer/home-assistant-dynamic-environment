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

## Indentation: 4 spaces, everywhere

All code in this repository is indented with **4 spaces** (never tabs):
Python (enforced by `ruff format`) and JavaScript (enforced by ESLint,
see `eslint.config.mjs` — the editor panel and the scripts under
`scripts/`). New JS must be written at 4 spaces; run
`npx eslint --fix` before committing.

## Git: no write commands without explicit instruction

No writing Git commands — `add`, `commit`, `push`, `merge`, `rebase`, `reset`,
`restore`, `stash`, `tag`, `clean`, `rm`, `mv`, `cherry-pick`, `worktree add|remove`,
or branch switches that change the working tree — unless explicitly asked.

Read-only commands are always allowed: `status`, `diff`, `log`, `show`, `blame`,
`ls-files`, `fetch`.

Editing files is allowed; staging, committing or pushing is not. If it is unclear
whether a command writes: ask first and name the command.

## Releases: the bot versions, never the agent

Releases are owned by **python-semantic-release** (`.github/workflows/auto-version.yml`):
every push to `main` (or `beta`) reads the Conventional Commits since the last tag,
stamps `manifest.json`, commits `"<version> [skip ci]"`, tags `v<version>`, and
publishes the GitHub Release with the HACS zip.

Agents must therefore:

- Push **only** the `feat:`/`fix:`/`perf:` commits — nothing else, no version bump,
  no tag, no `--follow-tags`. The bot creates the release from the pushed commits.
- Never stamp `manifest.json` by hand and never create `v*` tags manually: the tag
  makes the bot's "commits since last release" empty, and the `[skip ci]` in a head
  commit makes Actions skip the whole push — the release silently never happens.
- The manual path for a tag that already exists (hotfix, repair) is a
  `workflow_dispatch` on `.github/workflows/release.yml` with the tag as input
  (`gh workflow run release.yml -f tag=vX.Y.Z` or the Actions page) — it validates
  tag ↔ manifest, runs the suite and publishes the release.

## Plan and documentation locations

- **The plan** lives in [`docs/PLAN.md`](docs/PLAN.md). It is the single source of
  truth for architecture, data model, rule DSL, and phases (P0–P6). Significant
  design decisions must be reflected there.
- **Detailed feature docs** live in `docs/` (`RULES.md` for the rule DSL,
  `LEGACY-PARITY.md` for the cross-check against the legacy system).
- The integration code lives under `custom_components/dynamic_environment/`,
  user-facing runtime config (`<config>/dynamic_environment/`) is documented in
  the plan and never committed.
