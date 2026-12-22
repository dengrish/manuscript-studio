---
name: ms-expand
description: >-
  Read-only constructive analysis review for Markdown scientific manuscripts.
  Evaluates existing arguments, proofs, available data and public benchmarks to
  propose high-leverage new analyses, cross-validations, mechanistic ablations,
  or baselines that make the manuscript substantially stronger. Writes
  05_analysis_expand.md in the active run folder under manuscript_reports/
  after independent feasibility self-review. Never edits manuscript or code files.
---

# `/ms-expand` — Strengthening Analyses & New Experiments

Identify new analyses, controls, proofs or counterexamples that could change the manuscript's conclusions. `/ms-scrutinize` checks existing evidence. **Keep the manuscript and code read-only.**

Resolve `<plugin_dir>` from the realpath of this skill file, two levels above its directory (`Path(skill_file).resolve().parents[2]`). See `report_contract.md` §0 for tool mappings.

Read [the shared review and standalone procedure](../../shared/references/specialists.md) first. Use only the assigned rubric during coordinated work.

Read [report_contract.md](../../shared/references/report_contract.md) (§§0–2, §5) and [venue_guides.md](../../shared/references/venue_guides.md) before starting.

For the optional [research phase](../../shared/references/research.md), give the coordinator claim and input IDs, the decisive comparator, expected cost of both execution and independent verification, and the next question under each plausible outcome. No proposal grants permission to run it.

## Guardrails

1. **Read-Only on Manuscript & Codebase:** Write ONLY `<run_dir>/05_analysis_expand.md` (plus optional `<run_dir>/skill_feedback/ms-expand.md` per `report_contract.md` §5). Never execute new analyses or edit files during review. Hand proposals to the coordinator. Approved work can run in the optional research phase or in `/ms-synthesize` Stage 1.
2. **Feasibility.** Inspect authorised evidence first. Separate proof work, runnable analyses, public resources needing access and optional external experiments. For a missing baseline, dataset or theorem precedent, use a targeted [literature check](../../shared/references/literature.md) after blind tasks lock. Start with relevant installed integrations and public concepts only. Coordinate with `/ms-novelty` to avoid duplicate searches.
3. **Falsification criterion.** Define hypotheses, assumptions, thresholds, alternatives and stopping rules before observing new outcomes. Include null and inconclusive outcomes. Never search subsets for significance.

## Procedure

### Step 1 — Inventory Manuscript Gaps & Workspace Assets
1. State the unresolved decision first. Check for equivalent existing evidence before adding work.
2. For each candidate give the expected change to a claim under positive, null and contradictory results, the cheapest informative test, the strongest simple comparator, resource cost and stopping rule. Rank on expected scientific value relative to cost and risk of bias. Include a defensible decision to stop when further tests would not distinguish explanations.
3. Inspect only in-scope materials for available data, code, definitions, proofs, test cases and compute. Separate public availability from verified access and check prior exposure to intended validation data.

### Step 2 — Identify High-Leverage Strengthening Opportunities
Choose checks for the actual argument. For a theoretical contribution identify a missing implication or suspect assumption. Propose a proof, reduction, extremal case or counterexample search, specifying quantifiers, boundary cases and what would remain if it failed. Label finite evidence separately from proof. No dataset, empirical benchmark or wet-lab work is required for theory alone.

For empirical contributions consider applicable axes from `venue_guides.md` §2.
1. **External Generalization / Independent Cohort Validation:** Does the finding or model hold on an independent cohort, held-out taxonomic clade, temporal split, or public benchmark?
2. **Mechanistic / Structural Dissection:** Can existing sequences, structures, annotations, or feature attributions explain *why* the observed pattern occurs rather than only *that* it occurs?
3. **Fair Multi-Baseline & Ablation Completeness:** Are obvious simple baselines, competing state-of-the-art methods, or component ablations missing?
4. **Calibration, Failure Modes & Boundary Mapping:** Where does the method or biological rule break down, and can we quantify exact operating boundaries?
5. **Practical Utility / Scaling / Case Studies:** For methods or resource papers, what concrete biological discovery, runtime/memory scaling profile, or end-to-end case study makes the utility unmistakable?

### Step 3 — Rank & Specify Actionable Proposals
1. Include an **Impact × Feasibility Priority Matrix**. Distinguish `Quick Win` (<1 hour), `Medium` (an hour to a day), `Major` (>1 day) and `Optional Wet-Lab / External`. State uncertainty in estimates, especially for open proof problems.
2. Emit structured Recommendation Cards (`[EXP-01]`, `[EXP-02]`, ...) using the closest applicable category from `external_validation`, `mechanistic_analysis`, `baseline_benchmark`, `ablation_study`, `boundary_failure_analysis` (including assumption or proof tests), `scaling_case_study`, `optional_external_experiment` (plus optional `adjacent_insight`, 0–3 cap per `report_contract.md` §2C).
3. In each card's **Action**, specify:
   - Scientific question and exact claim or conjecture.
   - Verified data paths or accession, design, covariates, comparators and statistical test where applicable. For proof work give the statement, dependencies and proposed argument or search domain.
   - **Falsification criterion** and consequences for the claim, including a failed proof attempt with no counterexample.
   - Proposed manuscript placement, including the relevant theorem or appendix if applicable.

### Independent Self-Review checks

1. **Input check.** Confirm access to the named materials, lemma statements or data. Relabel uncertain access or feasibility.
2. **Non-duplication.** Check the assigned evidence for equivalent work. Reconcile with other reports only after independent readings lock, through the coordinator in a shared review.
3. **Scope.** Drop proposals that invite threshold fishing, duplicate evidence or lack a criterion for changing the claim.
