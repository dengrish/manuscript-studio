---
name: ms-expand
description: >-
  Read-only constructive analysis review for Markdown scientific manuscripts.
  Evaluates existing analyses, available local data, and public benchmarks to
  propose high-leverage new analyses, cross-validations, mechanistic ablations,
  or baselines that make the manuscript substantially stronger. Writes
  05_analysis_expand.md in the active run folder under manuscript_reports/
  after independent feasibility self-review. Never edits manuscript or code files.
---

# `/ms-expand` — Strengthening Analyses & New Experiments

Review all current analyses alongside available project data, code, and public resources to propose concrete **new analyses** that elevate the manuscript's evidence, mechanistic depth, generalizability, or benchmarking strength. Distinct from `/ms-scrutinize` (which tests whether existing claims are airtight), `/ms-expand` asks what *new* experiments will make the paper materially stronger. **Strictly read-only on manuscript and code files.**

*(Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md` so symlinks in `~/.claude/skills/` or `~/.codex/skills/` reach `<plugin_dir>/shared/...`; see `report_contract.md` §0 for Antigravity, Claude Code, and Codex tool mappings.)*

Read [report_contract.md](../../shared/references/report_contract.md) and [venue_guides.md](../../shared/references/venue_guides.md) before starting.

## Guardrails

1. **Read-Only on Manuscript & Codebase:** Write ONLY `<run_dir>/05_analysis_expand.md` (plus optional `<run_dir>/skill_feedback/ms-expand.md` per `report_contract.md` §5, where `<run_dir>` is passed by `/ms-studio`/`/ms-review` or initialized standalone via `report_tools.py init-run`). Never execute new analyses or edit files (approved experiments run in `/ms-synthesize` Stage 1).
2. **Grounded in Real Data & Feasibility:** Inspect the workspace data/code inventory first. Clearly separate **locally runnable computational analyses** (using existing workspace data or accessible public datasets) from **optional external/wet-lab experiments** so proposals stay practical.
3. **Falsificationist Design (Zero p-Hacking):** Frame every proposed analysis to test a sharp scientific hypothesis or stress-test a boundary condition—never suggest fishing across thresholds/subsets until something becomes significant. Every proposal must state what happens if the result is null.

## Procedure

### Step 1 — Inventory Manuscript Gaps & Workspace Assets
1. Read `draft.md`, `SUPPLEMENTARY*.md`, and `SHELVED_RESULTS.md` (if present, so you do not re-propose already-done shelved work). Resolve `<run_dir>` (provided by `/ms-studio`/`/ms-review`, or standalone via `python3 "<plugin_dir>/shared/scripts/report_tools.py" init-run --reports-root "<manuscript_dir>/manuscript_reports" --agent "<antigravity|claude|codex>" --model "<active_model_id>" --label ms-expand` per `report_contract.md` §1) and generate exact SHA-256 frontmatter hashes via `python3 "<plugin_dir>/shared/scripts/report_tools.py" hash <files...>`.
2. **Optional Wave-1 Context (Standalone-Safe):** If active Wave-1 reports exist in `<run_dir>/` (`01_lit_novelty.md`, `04_analysis_audit.md`, `06_archive_rescue.md`, `08_consistency_audit.md`, `09_peer_review.md`, `10_tool_audit.md`, `11_open_review.md`), read them as factual context so you target real novelty gaps (`01`), Major Revision blockers (`09`), tool-benchmarking opportunities (`10`), and bold conceptual leaps (`11`) without duplicating verification checks already proposed in `04_analysis_audit.md` or archived results already surfaced in `06_archive_rescue.md`. If Wave 1 was already synthesized and archived (staged workflow), check the latest `<run_dir>/history/round_*/IMPLEMENTATION_LOG.md` and `EXPERIMENT_LOG.md` (plus root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md` or legacy `<run_dir>/DEFERRED_BACKLOG.md`) so you build on verified Wave-1 outcomes and never re-propose already-run, falsified, or user-rejected analyses. If none exist, proceed normally on the manuscript alone. Verify every manuscript and workspace reference directly, record exact active Wave-1 IDs in `Depends On` / `Potential Conflicts`, and never treat unexecuted Wave-1 proposals as settled facts.
3. Inspect the workspace directory (`data/`, `results/`, `src/`, `scripts/`, `README.md`, environment specs) to see what raw datasets, embeddings, models, annotations, and compute resources are already available on disk.

### Step 2 — Identify High-Leverage Strengthening Opportunities
Evaluate the manuscript against its active **Paper Archetype** (`venue_guides.md` §2) across five value axes:
1. **External Generalization / Independent Cohort Validation:** Does the finding or model hold on an independent cohort, held-out taxonomic clade, temporal split, or public benchmark?
2. **Mechanistic / Structural Dissection:** Can existing sequences, structures, annotations, or feature attributions explain *why* the observed pattern occurs rather than only *that* it occurs?
3. **Fair Multi-Baseline & Ablation Completeness:** Are obvious simple baselines, competing state-of-the-art methods, or component ablations missing?
4. **Calibration, Failure Modes & Boundary Mapping:** Where does the method or biological rule break down, and can we quantify exact operating boundaries?
5. **Practical Utility / Scaling / Case Studies:** For methods or resource papers, what concrete biological discovery, runtime/memory scaling profile, or end-to-end case study makes the utility unmistakable?

### Step 3 — Rank & Specify Actionable Proposals
1. Build an **Impact × Feasibility Priority Matrix** in the report grouping proposals into:
   - `Quick Win` (`<1 hr`, existing local data/code);
   - `Medium` (`1–4 hrs`, new script or straightforward public dataset pull);
   - `Major` (`>1 day`, heavy compute or large external dataset);
   - `Optional Wet-Lab / External` (clearly separated if outside local computational scope).
2. Emit structured Recommendation Cards (`[EXP-01]`, `[EXP-02]`, ...) using categories: `external_validation`, `mechanistic_analysis`, `baseline_benchmark`, `ablation_study`, `boundary_failure_analysis`, `scaling_case_study`, `optional_external_experiment` (plus optional `adjacent_insight`, 0–3 cap per `report_contract.md` §2C).
3. In each card's **Action**, specify:
   - Exact scientific question/hypothesis;
   - Exact input data paths (verified on disk) or named public accession/database;
   - Method, covariates, controls, and statistical test;
   - **Falsification Criterion:** What outcome strengthens the paper, and how a null/opposite result would refine the claim honestly;
   - Proposed manuscript placement (which Results section, Figure/Placeholder, or Supplement).

### Step 4 — Mandatory Independent Self-Review Pass
Invoke a **fresh read-only subagent** (`invoke_subagent`, TypeName `research`, Role `Experiment Feasibility & Novelty Verifier`) to audit every `[EXP-*]` card:
1. **Data & Tool Existence Check:** Verify every referenced local path, dataset, or tool actually exists on disk (drop or relabel any proposal assuming nonexistent data).
2. **Non-Duplication Check:** Confirm none of the proposals already exist in `SUPPLEMENTARY*.md`, `SHELVED_RESULTS.md`, `04_analysis_audit.md`, or `06_archive_rescue.md`.
3. **Rigor & Scope Check:** Flag and remove any proposal that smells like threshold-fishing, adds low-value bloat, or lacks a clear falsification criterion.

Apply verifier edits, append `## Self-Review Audit Log`, write `<run_dir>/05_analysis_expand.md`, and validate:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" validate "<run_dir>/05_analysis_expand.md"
```
