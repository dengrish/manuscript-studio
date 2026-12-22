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

*(Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md`; see `report_contract.md` §0 for cross-agent tool mappings.)*

Read [the shared review and standalone procedure](../../shared/references/specialists.md) first. Use only the assigned rubric during coordinated work.

Read [report_contract.md](../../shared/references/report_contract.md) (§§0–2, §5) before starting.

## Guardrails

1. **Read-Only on Manuscript & Codebase:** Write ONLY `<run_dir>/04_analysis_audit.md` (plus optional `<run_dir>/skill_feedback/ms-scrutinize.md` per `report_contract.md` §5). Never edit scripts, run modifying pipelines, or alter manuscript files (verification experiments are executed later by `/ms-synthesize` Stage 1 after user approval).
2. **Verify Directly on Code & Raw Outputs:** Never rely on manuscript prose alone when analysis scripts, notebooks, cached tables, or `numbers.json` exist in the workspace. Cite exact script paths and line numbers for every finding.
3. **Falsificationist Discipline:** Every proposed verification experiment must specify an explicit **falsification criterion**—what empirical outcome supports the claim vs. overturns or narrows it.

## Procedure

### Step 1 — Map Claims to Underlying Scripts & Outputs
1. Start from the current paper and underlying inputs. For each critical claim design a specific attempt to refute it. State the estimand or proposition, data-generating process, unit of replication, assumptions, decisive failure and what remains true on failure. For proofs, reconstruct the steps from the statement, test boundary cases, hidden quantifiers and counterexamples.
2. Build an **Analysis Traceability Table** mapping every major Results claim to its script(s), raw output file(s), statistical test, sample size/unit, and reported values. Flag any headline number or test that has no traceable script/output on disk. On large repositories (`>15` analysis scripts), shard read-only code inspection cleanly by analysis domain (via bounded read-only subagents or domain batches) and write long reports in `<=8–10 KB` chunks (`Append: true`) to avoid transport timeouts or stream EOFs.

### Step 2 — Adversarial Statistical, Code & Falsification Diagnostics Checklist
Use these nine diagnostic families where applicable. Explain why a check is warranted, select methods for the actual design and quantify whether a suspected problem changes the conclusion. Numerical heuristics alone never establish an error.
1. **Collinearity and suppression:** Examine identifiability and coefficient stability under defensible alternative adjustments. Explain any change in the estimand.
2. **Leverage:** Identify units contributing disproportionate precision or influence. Compare with leave-unit-out or reweighted estimates where units are meaningful. Report the information lost.
3. **Model validity:** Inspect convergence, boundary solutions, identifiability, fit diagnostics and impossible values under the actual model.
4. **Degrees of Freedom & Non-Independence / Resampling:**
   - Identify independent units and what is fixed. For few units, justify the reference distribution or use a design-appropriate exact, randomisation or small-sample analysis.
   - For paired and crossed designs preserve pairing and account for each sampled dimension. A fixed comparator need not be resampled.
   - For longitudinal, spatial, phylogenetic or clustered observations check the dependence model against credible alternatives.
5. **Data Leakage, Circularity & Split Hygiene:** Check ML/benchmark pipelines for train/test homology leakage, shared-cluster leakage, feature scaling/selection fit before splitting, or target circularity.
6. **Multiple Testing, Negative Controls & Subgroup Disclosure:**
   - Reconstruct the family of hypotheses, selection history and inferential objective. Check multiplicity control or explicit exploratory scope.
   - Verify two-sided *P*-value defaults; verify any one-sided test or permutation floor (`P < 1/B`) is explicitly justified and accurately bounded.
   - Check whether opposite-sign subgroups, failed negative controls, or inconsistent covariate sets across compared strata were omitted or obscured.
7. **Code-to-Prose & Registry Fidelity:** Check that the statistical test, filtering thresholds, subset definitions, units/denominators, and numbers computed by code match what Methods and Results claim (checking also for silent key-mismatch drops in registry scripts).
8. **Reproducibility Gaps:** Flag unseeded stochastic runs or unrecorded package versions affecting statistical outputs (defer general software packaging/CLI/release hygiene to `/ms-tool`).
9. **Scrutiny of Falsifications & Null Findings (Anti-False-Falsification Audit — Prevent Loss of Real Results):**
   Apply the exact same adversarial skepticism to every negative result, failed sensitivity test, failed replication, or shelved/downgraded claim so genuinely real findings are not killed by flawed falsification checks:
   - **Underpowered null / LOO / clade-collapsed tests:** Check whether a "failed" sensitivity or leave-one-out check simply suffered a collapse in sample size or statistical power (e.g., `k = 5` clusters yielding `P = 0.24` while the point estimate and `95% CI` remain completely consistent with the primary effect—check heterogeneity and equivalence bounds rather than equating `P > 0.05` with `"disproved"`!).
   - **Adjustment assumptions:** Draw the relevant causal paths and check whether conditioning on a mediator, collider or proxy changes the question. Explain which comparison addresses the stated hypothesis. Correlation alone cannot establish causal roles.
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

### Independent Self-Review checks

1. **Re-Read Exact Cited Code Lines:** Open every script and line range cited in `code_bug`, `statistical_flaw`, `false_falsification_check`, and `prose_code_mismatch` cards to confirm the issue is genuinely real (LLMs frequently misread code structure or miss upstream filters/corrections—drop all false positives!).
2. **Feasibility & Non-Duplication:** Confirm proposed verification or anti-false-falsification experiments aren't already computed in an existing script/output and reference real data paths.
3. **Symmetric Rigor Check:** Confirm every verification card states an objective pass/fail criterion—neither letting fragile positive claims slide nor reviving genuinely refuted artifacts without a real methodological flaw in the falsification test.
