---
name: ms-scrutinize
description: >-
  Read-only adversarial audit of all statistical analyses, experimental designs,
  falsification checks, and codebase scripts underlying a Markdown manuscript.
  Checks both Type I fragility (collinearity, leverage, optimizer bounds, df/
  resampling, leakage, negative controls, code-to-prose fidelity) and Type II
  false falsifications (underpowered null/LOO tests, mediator/collider
  over-adjustment, buggy ablations, non-significant misread as zero effect) to
  avoid losing real results. Writes 04_analysis_audit.md in the active run
  folder under manuscript_reports/ after independent code-level self-review.
  Never edits manuscript or code files.
---

# `/ms-scrutinize` — Experimental & Statistical Scrutiny

Adversarially scrutinize every analysis, statistical test, control, **falsification check**, and underlying script behind the manuscript, and propose concrete, runnable verification experiments to confirm or falsify questionable findings—while explicitly auditing falsification tests themselves to prevent **false falsifications** and the accidental loss of real biological results. **Strictly read-only on manuscript and code files.**

*(Scope boundary: `/ms-scrutinize` audits the paper's statistical analyses, study design, and figure/result scripts; for the released software package/CLI/packaging/release hygiene, run `/ms-tool` → `10_tool_audit.md`.)*

*(Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md` so symlinks in `~/.claude/skills/` or `~/.codex/skills/` reach `<plugin_dir>/shared/...`; see `report_contract.md` §0 for Antigravity, Claude Code, and Codex tool mappings.)*

Read [report_contract.md](../../shared/references/report_contract.md) (§§0–2, §5) before starting.

## Guardrails

1. **Read-Only on Manuscript & Codebase:** Write ONLY `<run_dir>/04_analysis_audit.md` (plus optional `<run_dir>/skill_feedback/ms-scrutinize.md` per `report_contract.md` §5, where `<run_dir>` is passed by `/ms-studio`/`/ms-review` or initialized standalone via `report_tools.py init-run`). Never edit scripts, run modifying pipelines, or alter manuscript files (verification experiments are executed later by `/ms-synthesize` Stage 1 after user approval).
2. **Verify Directly on Code & Raw Outputs:** Never rely on manuscript prose alone when analysis scripts, notebooks, cached tables, or `numbers.json` exist in the workspace. Cite exact script paths and line numbers for every finding.
3. **Falsificationist Discipline:** Every proposed verification experiment must specify an explicit **falsification criterion**—what empirical outcome supports the claim vs. overturns or narrows it.

## Procedure

### Step 1 — Map Claims to Underlying Scripts & Outputs
1. Discover the manuscript bundle (`draft.md`, `SUPPLEMENTARY*.md`, `numbers.json`) and locate the corresponding analysis scripts, notebooks, and output tables in the workspace. Resolve `<run_dir>` (provided by `/ms-studio`/`/ms-review`, or standalone via `python3 "<plugin_dir>/shared/scripts/report_tools.py" init-run --reports-root "<manuscript_dir>/manuscript_reports" --agent "<antigravity|claude|codex>" --model "<active_model_id>" --label ms-scrutinize` per `report_contract.md` §1) and generate exact SHA-256 frontmatter hashes via `python3 "<plugin_dir>/shared/scripts/report_tools.py" hash <files...>`.
2. Build an **Analysis Traceability Table** mapping every major Results claim to its script(s), raw output file(s), statistical test, sample size/unit, and reported values. Flag any headline number or test that has no traceable script/output on disk. On large repositories (`>15` analysis scripts), shard read-only code inspection cleanly by analysis domain (via bounded read-only subagents or domain batches) and write long reports in `<=8–10 KB` chunks (`Append: true`) to avoid transport timeouts or stream EOFs.

### Step 2 — Adversarial Statistical, Code & Falsification Diagnostics Checklist
Inspect the actual code and outputs for every analysis (plus any negative/falsified results in the manuscript, Supplement, or `SHELVED_RESULTS.md`) against all 9 diagnostic axes:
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
8. **Reproducibility Gaps:** Flag unseeded stochastic runs or unrecorded package versions affecting statistical outputs (defer general software packaging/CLI/release hygiene to `/ms-tool`).
9. **Scrutiny of Falsifications & Null Findings (Anti-False-Falsification Audit — Prevent Loss of Real Results):**
   Apply the exact same adversarial skepticism to every negative result, failed sensitivity test, failed replication, or shelved/downgraded claim so genuinely real findings are not killed by flawed falsification checks:
   - **Underpowered null / LOO / clade-collapsed tests:** Check whether a "failed" sensitivity or leave-one-out check simply suffered a collapse in sample size or statistical power (e.g., `k = 5` clusters yielding `P = 0.24` while the point estimate and `95% CI` remain completely consistent with the primary effect—check heterogeneity and equivalence bounds rather than equating `P > 0.05` with `"disproved"`!).
   - **Mediator / collider over-adjustment:** Check whether a control covariate added in a falsification regression is actually a downstream mediator, collider, or near-collinear proxy (`|r| >= 0.85`) of the biological mechanism itself—controlling away the signal is over-adjustment, not falsification.
   - **Mis-specified null models, broken ablations & script bugs in falsification code:** Audit permutation/shuffle schemes (did the null destroy structure unevenly or accidentally retain signal?), mismatched denominators/filters between primary vs. falsification scripts, sign flips, or optimizer boundary failures *inside* the falsification test.
   - **Premature downgrading or shelving:** Flag any real finding that was weakened, dropped, or pushed to `SHELVED_RESULTS.md` solely because of a buggy or underpowered falsification check (propose a properly powered/specified re-test and cross-note `/ms-rescue` if already shelved).

### Step 3 — Classify Findings & Write Concrete Verification Experiments
1. Include a **Statistical Audit Summary Table** classifying each inspected analysis (both positive claims AND falsification/null checks) as `VERIFIED`, `CONCERN_NEEDS_VERIFICATION`, `FALSE_FALSIFICATION_RISK`, or `BUG_OR_MISMATCH`.
2. Emit structured Recommendation Cards (`[SCR-01]`, `[SCR-02]`, ...) using categories: `code_bug`, `statistical_flaw`, `verify_experiment`, `sensitivity_check`, `false_falsification_check`, `leakage_audit`, `prose_code_mismatch`, `reproducibility_fix` (plus optional `adjacent_insight`, 0–3 cap per `report_contract.md` §2C, for high-leverage cross-cutting findings spotted inside scripts/data).
3. For every `verify_experiment`, `sensitivity_check`, or `false_falsification_check` card, specify in **Action**:
   - Exact focused question (one script per question);
   - Exact existing input files/tables and environment;
   - Exact statistical test/estimator (including power/CI-overlap or equivalence check for `false_falsification_check`) and estimated runtime;
   - **Falsification Criterion:** Explicit threshold/outcome that confirms vs. refutes or rescues the claim.

### Step 4 — Mandatory Independent Self-Review Pass
Invoke a **fresh read-only subagent** (`invoke_subagent`, TypeName `research`, Role `Code & Stats False-Positive Auditor`) to independently verify every `[SCR-*]` card:
1. **Re-Read Exact Cited Code Lines:** Open every script and line range cited in `code_bug`, `statistical_flaw`, `false_falsification_check`, and `prose_code_mismatch` cards to confirm the issue is genuinely real (LLMs frequently misread code structure or miss upstream filters/corrections—drop all false positives!).
2. **Feasibility & Non-Duplication:** Confirm proposed verification or anti-false-falsification experiments aren't already computed in an existing script/output and reference real data paths.
3. **Symmetric Rigor Check:** Confirm every verification card states an objective pass/fail criterion—neither letting fragile positive claims slide nor reviving genuinely refuted artifacts without a real methodological flaw in the falsification test.

Apply verifier edits, append `## Self-Review Audit Log`, write `<run_dir>/04_analysis_audit.md`, and validate:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" validate "<run_dir>/04_analysis_audit.md"
```
