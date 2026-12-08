# Manuscript Studio

[![CI](https://github.com/dengrish/manuscript-studio/actions/workflows/ci.yml/badge.svg)](https://github.com/dengrish/manuscript-studio/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)

**Modular scientific manuscript review, analysis, and synthesis plugin for Markdown manuscripts.**

`manuscript-studio` replaces heavy, monolithic manuscript orchestrators with a simple **Report-Blackboard + Single-Synthesizer** architecture:

- **9 focused, read-only specialist skills** that each inspect one clear dimension of your manuscript/codebase, verify their own findings through an independent self-review subagent, and write one structured Markdown report into `<manuscript_dir>/manuscript_reports/`. Because every skill writes its own file and never touches your manuscript, you can run any subset in any order—or in parallel—and review, edit, or mark `approved`/`rejected` on individual recommendations before anything changes.
- **1 single executing skill (`/ms-synthesize`)** that ingests whatever reports are present, resolves inter-report conflicts, runs approved experiments under adversarial rigor gates, archives cut results to `SHELVED_RESULTS.md`, embeds structured figure text placeholders, edits prose using **lossless statistical density (`scidedense`) + `/sciwrite` + `/humanizer`**, and verifies its own diff (falling back to a pure density-aware `/sciwrite` + `/humanizer` polish pass when zero reports exist).
- **1 global rigor rule (`rules/AGENTS.md`)** preserving core computational-science guardrails (adversarial diagnostics before writing/plotting, falsificationist compute briefs, hard in-code invariants, canonical claim contracts, end-to-end verification) across all sessions.

---

## Skill Catalog

### Read-Only Specialist Skills (Write Reports Only — Never Edit Manuscript)

| Command | Report File | Purpose |
|---|---|---|
| **`/ms-novelty`** | `01_lit_novelty.md` | Searches published & preprint literature for prior art/scoops, verifies missing references (4-level faithfulness gate), and recommends truthful reframing or novelty-creating analyses. |
| **`/ms-structure`** | `02_structure_cohesion.md` | Audits titles, headings, figure titles, Abstract, Intro, Results, Discussion, Legends, Methods, and Supplements against best-practice guidelines; proposes targeted moves or bold re-architectures. |
| **`/ms-prune`** | `03_prune_cut.md` | Recommends cuts for length limits, general prose bloat, off-story tangents, density overload, R1 reviewer reserve, or questionable/unreliable analyses (`SHELVED_RESULTS.md`), plus confirmed orphaned references under a strict no-cherry-picking guardrail. |
| **`/ms-scrutinize`** | `04_analysis_audit.md` | Adversarially audits analysis scripts, statistical tests, collinearity, leverage, optimizer bounds, df/resampling, leakage, negative controls, and code-to-prose fidelity; proposes falsificationist verification experiments. |
| **`/ms-expand`** | `05_analysis_expand.md` | Evaluates existing analyses and workspace data to propose high-leverage new analyses, external validations, mechanistic ablations, or baselines ranked by Impact × Feasibility. |
| **`/ms-rescue`** | `06_archive_rescue.md` | Reviews `SHELVED_RESULTS.md` (and legacy `CUT_FINDINGS.md`), past revision history, `docs/`, `results/`, and bounded `git log` for shelved results worth re-including or abandoned experiments that can now be rescued. |
| **`/ms-figures`** | `07_figure_studio.md` | **Placeholder-first (never renders by default):** proposes and reviews structured `<!-- FIGURE-PLACEHOLDER -->` text blueprints and visually inspects existing rendered PNGs/Source Data. Renders publication-grade figures + Source Data **only** when explicitly invoked via `/ms-figures render` at the very end. |
| **`/ms-consistency`** | `08_consistency_audit.md` | Cross-document audit of numbers, units, claim calibration, broken cross-refs, pending figure placeholders, Banana-Rule terminology, citations, `{{placeholder}}` tokens, spelling, venue caps, and reporting checklists. |
| **`/ms-peer-review`** | `09_peer_review.md` | Simulates a target-journal Handling Editor + 3 distinct referees (Domain, Statistical Skeptic, Broad Audience) to surface desk-reject risks, Major Revision blockers, and R1 reserve matches (also supports external rebuttal planning). |

### Single Executing Writer

| Command | Purpose |
|---|---|
| **`/ms-synthesize`** | Ingests all reports in `manuscript_reports/`, builds a conflict-resolved `SYNTHESIS_PLAN.md` (Gate 1), snapshots files, runs approved Stage 1 experiments (`SCR -> RES -> EXP`) + adversarial diagnostics (`EXPERIMENT_LOG.md`, Gate 2), shelves cuts to `SHELVED_RESULTS.md`, applies structural/literature/placeholder updates, polishes prose with `scidedense` + `/sciwrite` + `/humanizer`, runs `report_tools.py audit-diff` + fresh diff review (`IMPLEMENTATION_LOG.md`), and archives the completed round to `manuscript_reports/history/`. With 0 reports present, runs a clean density-aware `/sciwrite` + `/humanizer` polish pass. |

---

## Typical Workflow

1. **Run any subset of specialist skills** on your manuscript (even in parallel):
   ```text
   Run /ms-novelty, /ms-structure, /ms-prune, /ms-scrutinize, and /ms-figures on docs/draft.md targeting Nature Methods.
   ```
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

---

## Shared Deterministic CLI (`shared/scripts/report_tools.py`)

Pure Python 3.10+ standard library (zero external dependencies):
- `validate <report.md>` — Validates YAML frontmatter, unique `[PREFIX-NN]` card IDs, required fields, and mandatory `## Self-Review Audit Log`.
- `inventory --reports-dir <dir>` — Summarizes reports, checks manuscript SHA-256 staleness, and flags cross-report target conflicts.
- `snapshot` / `restore` — SHA-256-verified pre-edit backups with one-command rollback.
- `preflight` / `audit-diff` — Separates blocking **`HARD_INVARIANTS`** (cross-refs, citations, `{{placeholder}}` lock, GFM tables, UK/US spelling, active hard word caps, prose leaks) from informational **`PLACEHOLDER_STATUS`** (pending figure placeholders) and human-only **`STYLE_DIAGNOSTICS`** (cadence, inline density, em dashes, AI tells), plus numeric conservation accounting across `draft.md` + `SHELVED_RESULTS.md`.
- `renumber` — Bijection-verified sequential renumbering of numbered citations and `Supplementary Note` / `Note S` identifiers.
- `archive-round` — Moves completed round reports and logs into `manuscript_reports/history/round_<timestamp>/`.

---

## Companion Skills & Installation

- **Google Antigravity Plugin:**
  ```bash
  git clone https://github.com/dengrish/manuscript-studio.git ~/.gemini/config/plugins/manuscript-studio
  ```
  Antigravity discovers the plugin automatically (reload plugins if needed).
- **Optional Companion Skills:** When installed, `/ms-synthesize` delegates prose checklists to [`/sciwrite`](https://github.com/labarba/sciwrite) and `/humanizer` under `shared/references/writing_contract.md` (with complete built-in fallback checklists if absent).
- **Tests:** Run `python3 -m unittest discover -s ~/.gemini/config/plugins/manuscript-studio/tests -v`.
