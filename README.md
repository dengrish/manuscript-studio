# Manuscript Studio

[![CI](https://github.com/dengrish/manuscript-studio/actions/workflows/ci.yml/badge.svg)](https://github.com/dengrish/manuscript-studio/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776AB.svg)](https://www.python.org/)

**Modular scientific manuscript review, analysis, and synthesis plugin for Markdown manuscripts — compatible with Google Antigravity, Claude Code, and OpenAI Codex.**

`manuscript-studio` replaces heavy, monolithic manuscript orchestrators with a simple **Report-Blackboard + Single-Synthesizer** architecture, isolating every run in a **timestamped, agent/model-labeled folder** (`manuscript_reports/<YYYY-MM-DD_HHMMSS>_<agent>_<model>/`) so you can run it multiple times a day across Gemini, Claude, and Codex with zero collisions:

- **1 single-command default orchestrator (`/ms-studio`)** that runs the full staged science-first loop in one line (**Wave 1** blind audits → intermediate science/tool/rescue synthesis `--skip-polish` → **Wave 2** design/pruning/expansion/figure audits on the updated draft → final synthesis with one prose polish & sequential renumbering pass → optional `/ms-evolve`), automatically degrading to strictly read-only 2-wave `/ms-review` when manuscript edits are disabled or `--review-only` is passed.
- **11 focused, read-only specialist skills** (10 domain/analytical lenses plus `/ms-open` for unconstrained first-principles critique, with explicit `/ms-figures render` as the sole end-of-pipeline rendering exception) that each inspect one clear dimension of your manuscript/codebase, verify their own findings through an independent self-review subagent, and write one structured Markdown report into the run folder `<manuscript_dir>/manuscript_reports/<run_id>/`. Every skill is independently callable or orchestrated in 2 parallel waves via `/ms-review`.
- **4 modular orchestrators & utilities** — strictly read-only 2-wave `/ms-review`, opt-in mechanical normalizer `/ms-format`, single executing writer `/ms-synthesize`, and opt-in plugin updater `/ms-evolve` — with manuscript and plugin edits independently disableable globally or per-manuscript via `report_tools.py config set`.
- **100% opt-in (zero always-on rules):** Skills load on demand only, adding zero token overhead to unrelated conversations.

---

## Skill Catalog

### Read-Only Specialist Skills (Write Reports Only — Never Edit Manuscript)

| Command | Wave | Report File | Purpose |
|---|---|---|---|
| **`/ms-novelty`** | Wave 1 (blind) | `01_lit_novelty.md` | Searches published & preprint literature for prior art/scoops, verifies missing references (4-level faithfulness gate), and recommends truthful reframing or novelty-creating analyses. |
| **`/ms-scrutinize`** | Wave 1 (blind) | `04_analysis_audit.md` | Adversarially audits analysis scripts, statistical tests, collinearity, leverage, optimizer bounds, df/resampling, leakage, negative controls, code-to-prose fidelity, **and falsification checks themselves** (preventing false falsifications and loss of real results); proposes verification experiments. |
| **`/ms-rescue`** | Wave 1 (blind) | `06_archive_rescue.md` | Reviews `SHELVED_RESULTS.md` (and legacy `CUT_FINDINGS.md`), past revision history, `docs/`, `results/`, and bounded `git log` for shelved results worth re-including or abandoned experiments that can now be rescued. |
| **`/ms-consistency`** | Wave 1 (blind) | `08_consistency_audit.md` | Cross-document audit of numbers, units, claim calibration, broken cross-refs, sequential numbering order, pending figure placeholders, Banana-Rule terminology, citations, `{{placeholder}}` tokens, spelling, venue caps, and reporting checklists. |
| **`/ms-peer-review`** | Wave 1 (blind) | `09_peer_review.md` | Simulates a target-journal Handling Editor + 3 distinct referees (Domain, Statistical Skeptic, Broad Audience) to surface desk-reject risks, Major Revision blockers, and R1 reserve matches (also supports external rebuttal planning). |
| **`/ms-tool`** | Wave 1 (blind) | `10_tool_audit.md` | Audits the computational tool, package, CLI, pipeline, or model repository released alongside the manuscript for bugs, default-parameter drift, Methods/Code Availability alignment, hardcoded paths, installability, minimal tutorials, and test coverage. |
| **`/ms-open`** | Wave 1 (blind) | `11_open_review.md` | Unconstrained first-principles "senior colleague over coffee" read surfacing up to 7 (`0–7`) highest-leverage ideas checklists miss (hidden headlines, elephants in the room, unstated assumptions, conceptual reframings; emits `0` when converged). |
| **`/ms-structure`** | Wave 2 (informed) | `02_structure_cohesion.md` | Audits titles, headings, figure titles, Abstract, Intro, Results, Discussion, Legends, Methods, and Supplements against best-practice guidelines; proposes targeted moves or bold re-architectures (reads Wave 1 reports if present). |
| **`/ms-prune`** | Wave 2 (informed) | `03_prune_cut.md` | Recommends cuts for length limits, general prose bloat, off-story tangents, density overload, R1 reviewer reserve, or questionable/unreliable analyses (`SHELVED_RESULTS.md`), plus confirmed orphaned references under a strict no-cherry-picking guardrail (reads Wave 1 reports if present). |
| **`/ms-expand`** | Wave 2 (informed) | `05_analysis_expand.md` | Evaluates existing analyses, Wave 1 gaps/blockers, and workspace data to propose high-leverage new analyses, external validations, mechanistic ablations, or baselines ranked by Impact × Feasibility. |
| **`/ms-figures`** | Wave 2 (informed) | `07_figure_studio.md` | **Placeholder-first (never renders by default):** proposes and reviews structured `<!-- FIGURE-PLACEHOLDER -->` text blueprints and visually inspects existing rendered PNGs/Source Data (reads Wave 1 reports if present). Renders publication-grade figures + Source Data **only** when explicitly invoked via `/ms-figures render` at the very end. |

### Orchestrators, Utilities & Meta-Skills (Review Dispatcher, Normalizer, Single Writer, Self-Evolution)

| Command | Mode | Purpose |
|---|---|---|
| **`/ms-studio`** | Default end-to-end orchestrator | Single-line default workflow running the staged science-first loop (optional `/ms-format` if format warnings appear in write mode → `Wave 1 → /ms-synthesize --skip-polish → Wave 2 on updated draft → final /ms-synthesize → optional /ms-evolve`), pausing at Gate 1 / Gate 2 human checkpoints and automatically degrading to strictly read-only `/ms-review` when `allow_manuscript_edits` is `false` or `--review-only` is passed. Supports presets (`core`, `science`, `writing`), `--single-synth`, `--render-figures`, and `--autonomous`. |
| **`/ms-review`** | Read-only orchestrator | Discovers the manuscript bundle & SHA-256 hashes once, runs selected Wave 1 blind audits in parallel followed by selected Wave 2 design/strategy skills in parallel (with presets `all`, `core`, `science`, `writing`, `--wave 1` / `--wave 2` for staged synthesis, or `--one-wave`), validates all outputs with `report_tools.py inventory --strict`, and presents a unified triage dashboard. |
| **`/ms-format`** | Opt-in mechanical normalizer | Normalizes Markdown headings, `<!-- END-ABSTRACT -->`, bold pipe-delimited captions, explicit `Extended Data`/`Supplementary` prefixes, and `References` structure to `shared/references/manuscript_format.md`. Strictly forbidden from rewriting prose, changing citations, or altering numbers; enforces `allow_manuscript_edits`, pre-edit SHA-256 `snapshot`, `audit-diff --strict-no-numeric-change` (auto-rollback on drift), and an independent diff audit. Supports `--dry-run`. |
| **`/ms-synthesize`** | Single executing writer | Ingests all reports in the active `<run_dir>` (`manuscript_reports/<run_id>/`, or legacy flat `manuscript_reports/`), builds a conflict-resolved `SYNTHESIS_PLAN.md` (Gate 1), snapshots all touched files, runs approved Stage 1 tool fixes & experiments (`TOOL -> SCR -> RES -> EXP / LIT / REV / OPEN`) + adversarial diagnostics (`EXPERIMENT_LOG.md`, Gate 2), shelves cuts to `SHELVED_RESULTS.md`, applies structural/literature/tool-alignment/peer-review/placeholder updates, polishes prose with `scidedense` + `/sciwrite` + `/humanizer` (or skips Stage 4 polish & sequential renumbering under `--skip-polish` for an intermediate Wave-1 pass before `/ms-review --wave 2`), runs `report_tools.py renumber` (transactional citations + Supplementary Notes + Supplementary Tables) + `audit-diff` + fresh diff review, writes `IMPLEMENTATION_LOG.md` (plus `DEFERRED_BACKLOG.md` if needed), and archives the completed round to `<run_dir>/history/`. With 0 active reports present, runs a clean density-aware `/sciwrite` + `/humanizer` polish pass. |
| **`/ms-evolve`** | Optional plugin updater | Strictly read-only on manuscript files; the sole skill authorized to edit `manuscript-studio` itself. Triages friction-only `<run_dir>/skill_feedback/*.md` (and legacy flat `manuscript_reports/skill_feedback/*.md`) notes or direct user feedback, filters out one-off overfitting/bloat, applies user-approved patches under mandatory `unittest` + fresh diff-audit gates, and archives processed feedback. |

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
4. **Polish-only shortcut:** Invoke `/ms-synthesize` when no active reports exist to run a clean density-aware `/sciwrite` + `/humanizer` writing pass under a strict zero-number-mutation lock.
5. **Optional plugin self-improvement:** If any skills logged friction notes in `<run_dir>/skill_feedback/*.md` (or legacy `manuscript_reports/skill_feedback/*.md`), run `/ms-evolve` after synthesis (or review) to review and apply unit-tested improvements to `manuscript-studio`.

---

## Shared Deterministic CLI (`shared/scripts/report_tools.py`)

Pure Python 3.9+ standard library (zero external dependencies), split into a thin CLI dispatcher (`report_tools.py`) over four focused modules (`ms_core.py`, `ms_reports.py`, `ms_manuscript.py`, `ms_renumber.py`):
- `init-run --reports-root <dir> [--agent <name>] [--model <id>]` — Creates a collision-safe timestamped, agent/model-labeled run folder (`<YYYY-MM-DD_HHMMSS>_<agent>_<model>/`), writes `run_meta.json`, and emits ready-to-paste `agent` / `model` / `run_id` frontmatter provenance lines.
- `hash <files...>` — Emits ready-to-paste YAML `manuscript_files` and 64-char hex `manuscript_sha256` frontmatter blocks.
- `validate <report.md>` — Validates YAML frontmatter, skill-to-prefix matching, 64-hex SHA-256s, unique `[PREFIX-NN]` card IDs, required fields (preserving fenced code/placeholders inside `Action`), and non-empty `## Self-Review Audit Log`.
- `inventory --reports-dir <dir>` — Summarizes reports, checks manuscript SHA-256 staleness (failing closed on missing `--manuscript` paths), flags invalid reports (`--strict` to fail closed), detects cross-report target conflicts across all 11 specialist skills, surfaces active child `<run_dir>` subfolders if pointed at root `manuscript_reports/`, and optionally emits a self-sufficient priority-grouped Markdown triage table (`--triage-md`, including invalid-report errors and rejected counts).
- `compare-runs --reports-root <dir>` (or repeatable `--run <run_dir>`, `--active-only` to ignore archived rounds, `--strict` to fail closed on invalid reports) — Read-only cross-model triage comparing multiple timestamped Antigravity/Claude/Codex runs to surface per-model card counts, consensus targets flagged by `>=2` runs, and run-unique `HIGH` findings.
- `snapshot` / `restore` — Deduplicated, permission-preserving SHA-256-verified pre-edit backups with atomic one-command rollback (`restore` verifies manifest path containment and enforces `allow_manuscript_edits` write locks unless `--dry-run`).
- `preflight` / `audit-diff` — Read-only verification (skipping Pandoc/Quarto YAML frontmatter and HTML comments, supporting `<!-- END-ABSTRACT -->` for *Nature*-style unheaded Introductions, and supporting Pandoc H1 sections plus *Nature*/*Science*/*Cell* `Supplemental`/*PLOS* `Supporting` display prefixes) separating deterministic blocking **`HARD_INVARIANTS`** (unclosed fences/math/comments/placeholders, missing/reversed citations across main/shared-bib and independent-bibliography Supplements, code/math-safe `{{placeholder}}` lock + optional `--numbers <numbers.json>` typed key-binding check, escaped-pipe/backtick GFM tables, active hard word/legend caps, locked `--spelling uk|us` with `--allow-spelling`, prose leaks) from advisory `[WARN]` checks (**display-item cross-ref & placeholder-panel mismatches**—pass `--strict-crossrefs` to promote them to hard blockers—**format-conformance notices** incl. Pandoc `:::figure` recommending `/ms-format`, **sequential first-appearance order checks** with suggested remaps, unfilled `[AUTHOR TO INSERT]` reminders, missing local figure assets, orphaned refs, and `--spelling auto` mix notices), venue telemetry (`Title` chars, `Results Subheadings`, `Main` vs. `Total` refs), informational **`PLACEHOLDER_STATUS`**, and human-only **`STYLE_DIAGNOSTICS`**—plus numeric & template conservation across `draft.md`, new `--supp` files, and `SHELVED_RESULTS.md` (or legacy `CUT_FINDINGS.md`).
- `renumber` — Transactional, bijection-verified sequential renumbering of numbered citations, Supplementary Notes, and Supplementary Tables (all three by default; opt out via `--no-citations` / `--no-supp-notes` / `--no-supp-tables` / `--no-supp-citations` / `--no-reorder-sections`, or isolate with `--citations` / `--supp-notes` / `--supp-tables`), with fail-closed subsection/contiguity/duplicate guards, post-rewrite self-verification, atomic section/TOC reordering, `EXTERNAL_SYNC_REQUIRED` workbook reminders, and write-lock enforcement unless `--dry-run`. Main and Extended Data figures remain read-only via `preflight`.
- `archive-round` — Collision-safe archiving of completed round reports into `<run_dir>/history/round_<timestamp>/` (supporting `--label`, `--keep-file` for `DEFERRED_BACKLOG.md`, and `--only` for selective stale-report cleanup).
- `config show|check|set` — Global (`<plugin_dir>/studio_config.json`, gitignored) and per-manuscript (`manuscript_reports/studio_config.json`) write-lock controls to disable manuscript edits (`--allow-manuscript-edits false`, blocking `/ms-format`, `/ms-synthesize`, and `/ms-figures render`), disable plugin edits (`--allow-plugin-edits false`, blocking `/ms-evolve`), or lock both (`--read-only` / `--allow-all`).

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
