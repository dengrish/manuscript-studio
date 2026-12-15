# Manuscript Studio

[![CI](https://github.com/dengrish/manuscript-studio/actions/workflows/ci.yml/badge.svg)](https://github.com/dengrish/manuscript-studio/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776AB.svg)](https://www.python.org/)

**Modular scientific manuscript review, analysis, and synthesis plugin for Markdown manuscripts — compatible with Google Antigravity, Claude Code, and OpenAI Codex.**

`manuscript-studio` uses a **Report-Blackboard + Single-Synthesizer** architecture, isolating each run in a timestamped, agent/model-labeled folder (`manuscript_reports/<YYYY-MM-DD_HHMMSS>_<agent>_<model>/`) across Gemini, Claude, and Codex:

- **1 single-command orchestrator (`/ms-studio`)** running the staged science-first loop (see Typical Workflow below), automatically degrading to strictly read-only 2-wave `/ms-review` when edits are disabled or `--review-only` is passed.
- **12 focused, read-only specialist skills** (10 domain/analytical lenses plus `/ms-open` and opt-in external review adapter `/ms-ingest`, with explicit `/ms-figures render` as the sole rendering exception) that verify findings via an independent self-review subagent and write one report to `<manuscript_dir>/manuscript_reports/<run_id>/`.
- **4 modular orchestrators & utilities** — read-only 2-wave `/ms-review`, mechanical normalizer `/ms-format`, single executing writer `/ms-synthesize`, and opt-in plugin updater `/ms-evolve` — independently lockable via `report_tools.py config set`.
- **100% opt-in (zero always-on rules):** Skills load on demand only.

---

## Skill Catalog

### Read-Only Specialist Skills (Write Reports Only — Never Edit Manuscript)

| Command | Wave | Report File | Purpose |
|---|---|---|---|
| **`/ms-novelty`** | Wave 1 (blind) | `01_lit_novelty.md` | Searches literature/preprints for prior art & scoops, verifies missing citations (4-level faithfulness gate), and proposes truthful reframings or novelty analyses. |
| **`/ms-scrutinize`** | Wave 1 (blind) | `04_analysis_audit.md` | Adversarially audits scripts, statistics, collinearity, leverage, bounds, resampling, leakage, negative controls, code-to-prose fidelity, and **false-falsification risks**; proposes verification experiments. |
| **`/ms-rescue`** | Wave 1 (blind) | `06_archive_rescue.md` | Mines `SHELVED_RESULTS.md` (and legacy `CUT_FINDINGS.md`), revision history, `docs/`, `results/`, and bounded `git log` for shelved or abandoned analyses worth rescuing. |
| **`/ms-consistency`** | Wave 1 (blind) | `08_consistency_audit.md` | Cross-document audit of numbers, units, claim calibration, cross-refs, sequential order, placeholders, Banana-Rule terms, citations, `{{placeholder}}` tokens, spelling, venue caps, and reporting checklists. |
| **`/ms-peer-review`** | Wave 1 (blind) | `09_peer_review.md` | Simulates a Handling Editor + 3 distinct referees (Domain, Statistical Skeptic, Broad Audience) for desk-reject risks, major blockers, R1 reserve matches, and external rebuttal plans. |
| **`/ms-tool`** | Wave 1 (blind) | `10_tool_audit.md` | Audits the accompanying tool/package/CLI/model repo for bugs, default-parameter drift, Methods/Code Availability parity, hardcoded paths, installability, tutorials, and tests. |
| **`/ms-open`** | Wave 1 (blind) | `11_open_review.md` | Unconstrained first-principles "senior colleague over coffee" read surfacing `0–7` high-leverage ideas checklists miss (hidden headlines, elephants in the room, reframings; `0` when converged). |
| **`/ms-ingest`** | Wave 1 (opt-in `--external`) | `12_external_reviews.md` | Ingests arbitrary external `.md` review files or multi-file review directories, grounds claims against live files/code, deduplicates cross-review overlaps, filters stale/already-addressed points, and routes verified `[EXT-NN]` cards by causality stage. |
| **`/ms-structure`** | Wave 2 (informed) | `02_structure_cohesion.md` | Audits titles, headings, figure titles, Abstract, Intro, Results, Discussion, Legends, Methods, and Supplements; proposes targeted moves or bold re-architectures. |
| **`/ms-prune`** | Wave 2 (informed) | `03_prune_cut.md` | Recommends cuts (length, bloat, off-story, density, R1 reserve, unreliable analyses → `SHELVED_RESULTS.md`) and orphaned refs under a strict no-cherry-picking guardrail. |
| **`/ms-expand`** | Wave 2 (informed) | `05_analysis_expand.md` | Proposes high-leverage new analyses, external validations, mechanistic ablations, or baselines ranked by Impact × Feasibility using Wave 1 gaps and workspace data. |
| **`/ms-figures`** | Wave 2 (informed) | `07_figure_studio.md` | **Placeholder-first (never renders by default):** authors/reviews `<!-- FIGURE-PLACEHOLDER -->` blueprints and audits existing PNGs/Source Data. Renders figures + Source Data **only** on explicit `/ms-figures render`. |

### Orchestrators, Utilities & Meta-Skills

| Command | Mode | Purpose |
|---|---|---|
| **`/ms-studio`** | Default orchestrator | Single-command orchestrator running optional `/ms-format` + the staged 4-phase loop (see Typical Workflow below), pausing at Gate 1/2 and degrading to read-only `/ms-review` when locked or `--review-only`. Supports presets (`core`, `science`, `writing`), `--external <path>...`, `--single-synth`, `--render-figures`, and `--autonomous`. |
| **`/ms-review`** | Read-only orchestrator | Discovers the bundle & SHA-256 hashes once, runs Wave 1 then Wave 2 in parallel (presets `all`/`core`/`science`/`writing`, `--external <path>...`, `--wave 1`/`--wave 2`, or `--one-wave`), validates via `report_tools.py inventory --strict`, and prints a unified triage dashboard. |
| **`/ms-format`** | Mechanical normalizer | Normalizes headings, `<!-- END-ABSTRACT -->`, bold pipe-delimited captions, explicit display prefixes, and `References` to [manuscript_format.md](shared/references/manuscript_format.md). Zero prose/citation/number changes; enforces write locks, `snapshot`, `audit-diff --strict-no-numeric-change` (auto-rollback), diff audit, and `--dry-run`. |
| **`/ms-synthesize`** | Single executing writer | Synthesizes active `<run_dir>` reports in causality order: `SYNTHESIS_PLAN.md` (Gate 1) → `snapshot` → Stage 1 compute/tool fixes + diagnostics (`EXPERIMENT_LOG.md`, Gate 2) → cuts (`SHELVED_RESULTS.md`) → structural/literature/peer-review/placeholder edits → `scidedense` + `/sciwrite` + `/humanizer` polish (skipped with `--skip-polish`) → `renumber`, `audit-diff`, diff review, `IMPLEMENTATION_LOG.md`, and `archive-round`. Also supports zero-report polish-only mode (see below). |
| **`/ms-evolve`** | Optional plugin updater | Strictly read-only on manuscript files; sole skill allowed to edit `manuscript-studio`. Triages `<run_dir>/skill_feedback/*.md` (and legacy flat `manuscript_reports/skill_feedback/*.md`) or user feedback, applying approved patches under `unittest` + diff-audit gates. |

---

## Typical Workflow

1. **Default single-command end-to-end loop (`/ms-studio`):**
   ```text
   Run /ms-studio on docs/draft.md targeting Nature Methods.
   ```
   - Automatically runs **Wave 1** blind audits → **Synthesis 1 (`--skip-polish`)** after your Gate 1/2 approval to settle science, tool fixes, rescues, contradictions, and reframings → **Wave 2** (`structure`, `prune`, `expand`, `figures`) directly on the updated draft → **Synthesis 2** (final edits + **one** prose polish & sequential renumbering pass) → optional `/ms-evolve`.
   - Automatically falls back to strictly read-only 2-wave `/ms-review` when `allow_manuscript_edits` is disabled (or pass `--review-only`).
2. **Or run individual phases / standalone skills directly:**
   - Strictly read-only review only: `Run /ms-review on docs/draft.md targeting Nature Methods.`
   - Specific specialists only: `Run /ms-scrutinize and /ms-tool on docs/draft.md.`
   - Manual synthesis of existing `<run_dir>` (under `manuscript_reports/`): `Run /ms-synthesize on docs/draft.md.`
3. **Render final figures at the very end** once text, structure, and analyses are locked (or pass `--render-figures` to `/ms-studio` / `/ms-synthesize`):
   ```text
   Run /ms-figures render on docs/draft.md.
   ```
4. **Polish-only shortcut:** Invoke `/ms-synthesize` when `report_count == 0` (`polish_only_eligible`, no un-targeted active child run folders) to run a density-aware `/sciwrite` + `/humanizer` pass offering either in-place `--strict-no-numeric-change` edits or lossless `scidedense` Rule-2 Supplement offloads.
5. **Optional plugin self-improvement:** If any skills logged friction notes in `<run_dir>/skill_feedback/*.md` (or legacy `manuscript_reports/skill_feedback/*.md`), run `/ms-evolve` after synthesis (or review) to review and apply unit-tested improvements to `manuscript-studio`.

---

## Shared Deterministic CLI (`shared/scripts/report_tools.py`)

Pure Python 3.9+ stdlib (`report_tools.py` over `ms_core.py`, `ms_reports.py`, `ms_manuscript.py`, `ms_renumber.py`):
- `init-run --reports-root <dir> [--agent <name>] [--model <id>] [--label <tag>]` — Creates a timestamped, agent/model-labeled `<run_dir>`, writes `run_meta.json`, and prints frontmatter provenance lines.
- `hash [--external] <files...>` — Emits YAML `manuscript_files`/`manuscript_sha256` (or `external_sources`/`external_sha256` for `/ms-ingest`) frontmatter blocks.
- `validate <report.md>` — Checks frontmatter schema, skill prefix, 64-hex hashes, unique `[PREFIX-NN]` cards, and non-empty `## Self-Review Audit Log`.
- `inventory --reports-dir <dir>` — Summarizes reports, checks SHA-256 staleness, detects cross-report conflicts across all 12 skills, flags invalid reports (`--strict`), surfaces child `<run_dir>` folders, and optionally emits `--triage-md`.
- `compare-runs --reports-root <dir>` (`--run`, `--active-only`, `--strict`) — Cross-model triage comparing Antigravity/Claude/Codex runs for consensus (`>=2` runs) and run-unique `HIGH` findings.
- `snapshot` / `restore` — Permission-preserving SHA-256 backups with atomic rollback (enforcing path containment and write locks unless `--dry-run`).
- `preflight` / `audit-diff` — Read-only verification separating blocking **`HARD_INVARIANTS`** from advisory `[WARN]` checks (see [manuscript_format.md](shared/references/manuscript_format.md) §7), plus venue telemetry, `PLACEHOLDER_STATUS`, human-only `STYLE_DIAGNOSTICS`, and numeric (`vanished` vs. `still_present_dedup`) / `{{template}}` conservation across `draft.md`, Supplements, and `SHELVED_RESULTS.md`.
- `renumber` — Transactional, bijection-verified sequential renumbering of numbered citations (range-collapsed summaries), Supplementary Notes, and Supplementary Tables (all three by default; `--citations`/`--supp-notes`/`--supp-tables`/`--no-*`/`--dry-run`; write-lock gate per [manuscript_format.md](shared/references/manuscript_format.md) §7). Figures and Main/ED Tables remain read-only via `preflight`.
- `archive-round` — Collision-safe archiving into `<run_dir>/history/round_<timestamp>/` (`--label`, `--keep-file`, `--only`).
- `config show|check|set` — Global (`<plugin_dir>/studio_config.json`) and per-manuscript (`manuscript_reports/studio_config.json`) fail-closed write locks (`--allow-manuscript-edits`, `--allow-plugin-edits`, `--read-only`, `--allow-all`).

### Read-Only Mode (Disable Manuscript and/or Plugin Edits)
```bash
# Disable BOTH manuscript edits (/ms-format, /ms-synthesize, /ms-figures render) and plugin edits (/ms-evolve) globally:
python3 ~/.gemini/config/plugins/manuscript-studio/shared/scripts/report_tools.py config set --read-only

# Or lock only one manuscript (local override; fail-closed if either global or local is false):
python3 ~/.gemini/config/plugins/manuscript-studio/shared/scripts/report_tools.py config set \
  --scope local --reports-dir docs/manuscript_reports --allow-manuscript-edits false

# Re-enable all edits later:
python3 ~/.gemini/config/plugins/manuscript-studio/shared/scripts/report_tools.py config set --allow-all
```

---

## Multi-Agent Installation (Antigravity, Claude Code & OpenAI Codex)

Clone once and install skill symlinks for any combination of runtimes via the zero-dependency installer:

```bash
git clone https://github.com/dengrish/manuscript-studio.git ~/.gemini/config/plugins/manuscript-studio

# Link into Claude Code (~/.claude/skills/) and OpenAI Codex (~/.codex/skills/):
python3 ~/.gemini/config/plugins/manuscript-studio/shared/scripts/install.py --target claude --target codex

# Or install/verify all three (antigravity + claude + codex):
python3 ~/.gemini/config/plugins/manuscript-studio/shared/scripts/install.py --target all

# Check link health across all runtimes (read-only; exits 0 when healthy):
python3 ~/.gemini/config/plugins/manuscript-studio/shared/scripts/install.py --target all --status
```
*(Install pre-validates every destination atomically before modifying disk and protects live third-party symlinks unless `--force` is passed.)*

- **Google Antigravity:** Discovers `plugin.json` + `skills/` automatically from `~/.gemini/config/plugins/manuscript-studio` (reload plugins if needed).
- **Claude Code:** Works natively either via `claude --plugin-dir ~/.gemini/config/plugins/manuscript-studio` (reads `.claude-plugin/plugin.json` + `skills/`, exposing namespaced commands like `/manuscript-studio:ms-studio`) OR globally via `install.py --target claude` (`~/.claude/skills/ms-*` symlinks, exposing `/ms-studio` directly).
- **OpenAI Codex CLI:** Works natively via `.codex-plugin/plugin.json` + `skills/` OR globally via `install.py --target codex` (`~/.codex/skills/ms-*` symlinks; add `--target agents` for `~/.agents/skills/`).
- **Optional Companion Skills:** When installed, `/ms-synthesize` delegates prose checklists to [`/sciwrite`](https://github.com/labarba/sciwrite) and `/humanizer` under `shared/references/writing_contract.md` (with complete built-in fallback checklists if absent).
- **Tests:** Run `python3 -m unittest discover -s ~/.gemini/config/plugins/manuscript-studio/tests -v`.
