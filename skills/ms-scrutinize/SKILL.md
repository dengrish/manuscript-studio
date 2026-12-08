---
name: ms-scrutinize
description: >-
  Read-only adversarial audit of all statistical analyses, experimental designs,
  and codebase scripts underlying a Markdown manuscript. Checks collinearity,
  single-cohort/clade leverage, optimizer bounds, degrees of freedom, cluster
  resampling, data leakage, negative controls, and code-to-prose fidelity, and
  proposes concrete falsificationist verification experiments. Writes
  manuscript_reports/04_analysis_audit.md after independent code-level
  self-review. Never edits manuscript or code files.
---

# `/ms-scrutinize` — Experimental & Statistical Scrutiny

Adversarially scrutinize every analysis, statistical test, control, and underlying script behind the manuscript, and propose concrete, runnable verification experiments to confirm or falsify questionable findings. **Strictly read-only on manuscript and code files.**

Read [report_contract.md](../../shared/references/report_contract.md) before starting.

## Guardrails

1. **Read-Only on Manuscript & Codebase:** Write ONLY `<manuscript_dir>/manuscript_reports/04_analysis_audit.md`. Never edit scripts, run modifying pipelines, or alter manuscript files (verification experiments are executed later by `/ms-synthesize` Stage 1 after user approval).
2. **Verify Directly on Code & Raw Outputs:** Never rely on manuscript prose alone when analysis scripts, notebooks, cached tables, or `numbers.json` exist in the workspace. Cite exact script paths and line numbers for every finding.
3. **Falsificationist Discipline:** Every proposed verification experiment must specify an explicit **falsification criterion**—what empirical outcome supports the claim vs. overturns or narrows it.

## Procedure

### Step 1 — Map Claims to Underlying Scripts & Outputs
1. Discover the manuscript bundle (`draft.md`, `SUPPLEMENTARY*.md`, `numbers.json`) and locate the corresponding analysis scripts, notebooks, and output tables in the workspace. Generate exact SHA-256 frontmatter hashes via `python3 "<plugin_dir>/shared/scripts/report_tools.py" hash <files...>`.
2. Build an **Analysis Traceability Table** mapping every major Results claim to its script(s), raw output file(s), statistical test, sample size/unit, and reported values. Flag any headline number or test that has no traceable script/output on disk.

### Step 2 — Adversarial Statistical & Code Diagnostics Checklist
Inspect the actual code and outputs for every analysis against all 8 diagnostic axes:
1. **Collinearity & Suppression:** Check multivariate regressions/logits for collinear predictors (`|r| >= 0.85`, `VIF >= 10`) or control covariates whose sign flips strongly negative while inflating a focal predictor. Propose an ablation dropping or residualizing collinear covariates.
2. **Single-Study / Single-Clade / Outlier Leverage:** Check whether any single cohort, study, host genus, or clade accounts for `>35%` of observations or WLS/REML weight. Require leave-one-cohort-out / leave-one-clade-out sensitivity checks.
3. **Optimizer Bounds & Physical Validity:** For MLE, PGLS, OU, mixed models, or nonlinear fits, check whether parameters hit lower/upper optimizer bounds or yield physically impossible optima (negative branch lengths, zero/infinite variance, non-converged fits).
4. **Degrees of Freedom & Non-Independence / Resampling:**
   - Flag normal `Z`-tests (`norm.sf`) when group count `k < 15` (require Welch–Satterthwaite `t` or Hartung–Knapp with exact `df`).
   - For pairwise/dyadic metrics, verify bootstrap/permutation resamples **both** sides of each pair, not only focal units.
   - For tree-structured or phylogenetically linked traits, verify claims survive clade-collapsing (1 observation per independent transition) and phylogenetic regression (BM/lambda-PGLS).
5. **Data Leakage, Circularity & Split Hygiene:** Check ML/benchmark pipelines for train/test homology leakage, shared-cluster leakage, feature scaling/selection fit before splitting, or target circularity.
6. **Multiple Testing, Negative Controls & Subgroup Disclosure:**
   - Verify FDR/Bonferroni correction matches the full family of tested hypotheses (not post-hoc subsets).
   - Verify two-sided *P*-value defaults; verify any one-sided test or permutation floor (`P < 1/B`) is explicitly justified and accurately bounded.
   - Check whether opposite-sign subgroups, failed negative controls, or inconsistent covariate sets across compared strata were omitted or obscured.
7. **Code-to-Prose & Registry Fidelity:** Check that the statistical test, filtering thresholds, subset definitions, units/denominators, and numbers computed by code match what Methods and Results claim (checking also for silent key-mismatch drops in registry scripts).
8. **Reproducibility Gaps:** Flag unseeded stochastic runs, hardcoded ephemeral paths, or unrecorded package versions affecting results.

### Step 3 — Classify Findings & Write Concrete Verification Experiments
1. Include a **Statistical Audit Summary Table** classifying each inspected analysis as `VERIFIED`, `CONCERN_NEEDS_VERIFICATION`, or `BUG_OR_MISMATCH`.
2. Emit structured Recommendation Cards (`[SCR-01]`, `[SCR-02]`, ...) using categories: `code_bug`, `statistical_flaw`, `verify_experiment`, `sensitivity_check`, `leakage_audit`, `prose_code_mismatch`, `reproducibility_fix`.
3. For every `verify_experiment` or `sensitivity_check` card, specify in **Action**:
   - Exact focused question (one script per question);
   - Exact existing input files/tables and environment;
   - Exact statistical test/estimator and estimated runtime;
   - **Falsification Criterion:** Explicit threshold/outcome that confirms vs. refutes or forces downgrading the claim.

### Step 4 — Mandatory Independent Self-Review Pass
Invoke a **fresh read-only subagent** (`invoke_subagent`, TypeName `research`, Role `Code & Stats False-Positive Auditor`) to independently verify every `[SCR-*]` card:
1. **Re-Read Exact Cited Code Lines:** Open every script and line range cited in `code_bug`, `statistical_flaw`, and `prose_code_mismatch` cards to confirm the bug is genuinely real (LLMs frequently misread code structure or miss upstream filters/corrections—drop all false positives!).
2. **Feasibility & Non-Duplication:** Confirm proposed verification experiments aren't already computed in an existing script/output and reference real data paths.
3. **Falsification Criterion Check:** Confirm every verification card states an objective pass/fail criterion rather than open-ended exploration.

Apply verifier edits, append `## Self-Review Audit Log`, write `<manuscript_dir>/manuscript_reports/04_analysis_audit.md`, and validate:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" validate "<manuscript_dir>/manuscript_reports/04_analysis_audit.md"
```
