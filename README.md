# Manuscript Studio

[![CI](https://github.com/dengrish/manuscript-studio/actions/workflows/ci.yml/badge.svg)](https://github.com/dengrish/manuscript-studio/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)

**Modular scientific manuscript review, analysis, and synthesis plugin for Markdown manuscripts.**

`manuscript-studio` replaces heavy, monolithic manuscript orchestrators with a simple **Report-Blackboard + Single-Synthesizer** architecture:

- **11 focused, read-only specialist skills** (10 domain/analytical lenses plus `/ms-open` for unconstrained first-principles critique, with explicit `/ms-figures render` as the sole end-of-pipeline rendering exception) that each inspect one clear dimension of your manuscript/codebase, verify their own findings through an independent self-review subagent, and write one structured Markdown report into `<manuscript_dir>/manuscript_reports/`. Because every skill writes its own file and never touches your manuscript during review, you can invoke any individual skill directly or run them concurrently in **2 parallel waves via `/ms-review`** before triaging recommendations.
- **1 opt-in 2-wave parallel review orchestrator (`/ms-review`)** that runs blind ground-truth and open-ended audits in Wave 1 (`01`, `04`, `06`, `08`, `09`, `10`, `11`) in parallel, then runs Wave-1-informed strategy, pruning, expansion, and figure-design skills in Wave 2 (`02`, `03`, `05`, `07`) in parallel, and presents a single `report_tools.py inventory --strict` triage dashboard.
- **1 single executing skill (`/ms-synthesize`)** and **1 opt-in plugin-evolution skill (`/ms-evolve`)** — both independently disableable globally or per-manuscript via `report_tools.py config set` (strict read-only review mode).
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
| **`/ms-open`** | Wave 1 (blind) | `11_open_review.md` | Unconstrained first-principles "senior colleague over coffee" read surfacing the 3–7 highest-leverage ideas checklists miss (hidden headlines, elephants in the room, unstated assumptions, conceptual reframings). |
| **`/ms-structure`** | Wave 2 (informed) | `02_structure_cohesion.md` | Audits titles, headings, figure titles, Abstract, Intro, Results, Discussion, Legends, Methods, and Supplements against best-practice guidelines; proposes targeted moves or bold re-architectures (reads Wave 1 reports if present). |
| **`/ms-prune`** | Wave 2 (informed) | `03_prune_cut.md` | Recommends cuts for length limits, general prose bloat, off-story tangents, density overload, R1 reviewer reserve, or questionable/unreliable analyses (`SHELVED_RESULTS.md`), plus confirmed orphaned references under a strict no-cherry-picking guardrail (reads Wave 1 reports if present). |
| **`/ms-expand`** | Wave 2 (informed) | `05_analysis_expand.md` | Evaluates existing analyses, Wave 1 gaps/blockers, and workspace data to propose high-leverage new analyses, external validations, mechanistic ablations, or baselines ranked by Impact × Feasibility. |
| **`/ms-figures`** | Wave 2 (informed) | `07_figure_studio.md` | **Placeholder-first (never renders by default):** proposes and reviews structured `<!-- FIGURE-PLACEHOLDER -->` text blueprints and visually inspects existing rendered PNGs/Source Data (reads Wave 1 reports if present). Renders publication-grade figures + Source Data **only** when explicitly invoked via `/ms-figures render` at the very end. |

### Orchestrators & Meta-Skills (Review Dispatcher, Single Writer, Self-Evolution)

| Command | Mode | Purpose |
|---|---|---|
| **`/ms-review`** | Read-only orchestrator | Discovers the manuscript bundle & SHA-256 hashes once, runs selected Wave 1 blind audits in parallel followed by selected Wave 2 design/strategy skills in parallel (with presets `all`, `core`, `science`, `writing`, `--wave 1` / `--wave 2` for staged synthesis, or `--one-wave`), validates all outputs with `report_tools.py inventory --strict`, and presents a unified triage dashboard. |
| **`/ms-synthesize`** | Single executing writer | Ingests all reports in `manuscript_reports/`, builds a conflict-resolved `SYNTHESIS_PLAN.md` (Gate 1), snapshots all touched files, runs approved Stage 1 tool fixes & experiments (`TOOL -> SCR -> RES -> EXP / LIT / REV / OPEN`) + adversarial diagnostics (`EXPERIMENT_LOG.md`, Gate 2), shelves cuts to `SHELVED_RESULTS.md`, applies structural/literature/tool-alignment/peer-review/placeholder updates, polishes prose with `scidedense` + `/sciwrite` + `/humanizer` (or skips Stage 4 polish & citation renumbering under `--skip-polish` for an intermediate Wave-1 pass before `/ms-review --wave 2`), runs `report_tools.py renumber --citations` + `audit-diff` + fresh diff review, writes `IMPLEMENTATION_LOG.md` (plus `DEFERRED_BACKLOG.md` if needed), and archives the completed round to `manuscript_reports/history/`. With 0 reports present, runs a clean density-aware `/sciwrite` + `/humanizer` polish pass. |
| **`/ms-evolve`** | Optional plugin updater | Strictly read-only on manuscript files; the sole skill authorized to edit `manuscript-studio` itself. Triages friction-only `manuscript_reports/skill_feedback/*.md` notes (or direct user feedback), filters out one-off overfitting/bloat, applies user-approved patches under mandatory `unittest` + fresh diff-audit gates, and archives processed feedback. |

---

## Typical Workflow

1. **Run a 2-wave parallel review (single-pass or staged science-first):**
   - **Staged science-first loop (recommended for major revisions):**
     ```text
     Run /ms-review --wave 1 on docs/draft.md targeting Nature Methods.
     # Triage Wave-1 reports, then settle science, tool fixes, rescues & reframings (without premature polish):
     Run /ms-synthesize --skip-polish on docs/draft.md.
     # Now run Wave 2 (structure, prune, expand, figures) on the updated draft + settled numbers:
     Run /ms-review --wave 2 on docs/draft.md targeting Nature Methods.
     # Triage Wave-2 reports, then apply final edits + one prose polish & citation renumbering pass:
     Run /ms-synthesize on docs/draft.md.
     ```
   - **Single-pass read-only review (default for read-only mode or minor revisions):**
     ```text
     Run /ms-review on docs/draft.md targeting Nature Methods.
     ```
     *(Or run any standalone skill directly, e.g. `Run /ms-scrutinize and /ms-tool on docs/draft.md`.)*
2. **Triage the Markdown reports** in `<manuscript_dir>/manuscript_reports/` (optional: mark individual cards `approved` or `rejected` right in the Markdown files).
3. **Synthesize and implement** everything in causality order:
   ```text
   Run /ms-synthesize on docs/draft.md.
   ```
   - Approves `SYNTHESIS_PLAN.md` at Gate 1 (and `EXPERIMENT_LOG.md` at Gate 2 if experiments ran).
   - Incorporates figure designs as `<!-- FIGURE-PLACEHOLDER: Fig. N -->` text blocks without premature rendering.
   - Archives the finished round into `manuscript_reports/history/` so Round 2 starts clean.
4. **Render final figures at the very end** once text, structure, and analyses are locked:
   ```text
   Run /ms-figures render on docs/draft.md.
   ```
5. **Polish-only shortcut:** Invoke `/ms-synthesize` when `manuscript_reports/` is empty to run a clean density-aware `/sciwrite` + `/humanizer` writing pass under a strict zero-number-mutation lock.
6. **Optional plugin self-improvement:** If any skills logged friction notes in `manuscript_reports/skill_feedback/*.md`, run `/ms-evolve` after synthesis (or review) to review and apply unit-tested improvements to `manuscript-studio`.

---

## Shared Deterministic CLI (`shared/scripts/report_tools.py`)

Pure Python 3.10+ standard library (zero external dependencies), split into a thin CLI dispatcher (`report_tools.py`) over three focused modules (`ms_core.py`, `ms_reports.py`, `ms_manuscript.py`):
- `hash <files...>` — Emits ready-to-paste YAML `manuscript_files` and 64-char hex `manuscript_sha256` frontmatter blocks.
- `validate <report.md>` — Validates YAML frontmatter, skill-to-prefix matching, 64-hex SHA-256s, unique `[PREFIX-NN]` card IDs, required fields (preserving fenced code/placeholders inside `Action`), and non-empty `## Self-Review Audit Log`.
- `inventory --reports-dir <dir>` — Summarizes reports, checks manuscript SHA-256 staleness, flags invalid reports (`--strict` to fail closed), detects cross-report target conflicts across all 11 specialist skills, and optionally emits a compact priority-grouped Markdown triage table (`--triage-md`).
- `snapshot` / `restore` — Deduplicated, permission-preserving SHA-256-verified pre-edit backups with one-command rollback.
- `preflight` / `audit-diff` — Read-only verification (automatically skipping Pandoc/Quarto YAML frontmatter) separating blocking **`HARD_INVARIANTS`** (broken cross-refs incl. plural/range/Science/PLOS/Extended Data & placeholder panels, missing references, code/math-safe `{{placeholder}}` lock + optional `--numbers <numbers.json>` key-binding check, escaped-pipe/backtick GFM tables, active hard word/legend caps, locked `--spelling uk|us`, prose leaks) from advisory warnings (**sequential first-appearance order checks** with suggested remaps for figures, tables, Supplementary Notes, and citations; orphaned refs; `--spelling auto` mix notices), informational **`PLACEHOLDER_STATUS`**, and human-only **`STYLE_DIAGNOSTICS`**—plus numeric & template conservation across `draft.md`, new `--supp` files, and `SHELVED_RESULTS.md` (or legacy `CUT_FINDINGS.md`).
- `renumber --citations` — Transactional, bijection-verified sequential renumbering of numbered citations and bibliography entries (enforcing `allow_manuscript_edits` write locks unless `--dry-run`, and syncing shared-bib Supplements while skipping independent-bib Supplements). Figures, tables, and Supplementary Notes are verified read-only by `preflight` rather than regex-rewritten in place.
- `archive-round` — Collision-safe archiving of completed round reports into `manuscript_reports/history/round_<timestamp>/` (with `--keep-file` support for `DEFERRED_BACKLOG.md`).
- `config show|check|set` — Global (`<plugin_dir>/studio_config.json`, gitignored) and per-manuscript (`manuscript_reports/studio_config.json`) write-lock controls to disable manuscript edits (`--allow-manuscript-edits false`, blocking `/ms-synthesize` and `/ms-figures render`), disable plugin edits (`--allow-plugin-edits false`, blocking `/ms-evolve`), or lock both (`--read-only` / `--allow-all`).

### Read-Only Mode (Disable Manuscript and/or Plugin Edits)
```bash
# Disable BOTH manuscript edits (/ms-synthesize, /ms-figures render) and plugin edits (/ms-evolve) globally:
python3 ~/.gemini/config/plugins/manuscript-studio/shared/scripts/report_tools.py config set --read-only

# Or lock only one manuscript (local override; fail-closed if either global or local is false):
python3 ~/.gemini/config/plugins/manuscript-studio/shared/scripts/report_tools.py config set \
  --scope local --reports-dir docs/manuscript_reports --allow-manuscript-edits false

# Re-enable all edits later:
python3 ~/.gemini/config/plugins/manuscript-studio/shared/scripts/report_tools.py config set --allow-all
```

---

## Companion Skills & Installation

- **Google Antigravity Plugin:**
  ```bash
  git clone https://github.com/dengrish/manuscript-studio.git ~/.gemini/config/plugins/manuscript-studio
  ```
  Antigravity discovers the plugin automatically (reload plugins if needed).
- **Optional Companion Skills:** When installed, `/ms-synthesize` delegates prose checklists to [`/sciwrite`](https://github.com/labarba/sciwrite) and `/humanizer` under `shared/references/writing_contract.md` (with complete built-in fallback checklists if absent).
- **Tests:** Run `python3 -m unittest discover -s ~/.gemini/config/plugins/manuscript-studio/tests -v`.
