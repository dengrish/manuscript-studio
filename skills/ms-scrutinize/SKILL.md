---
name: ms-scrutinize
description: >-
  Read-only audit of statistical analyses, experimental designs, proofs and
  supporting scripts in Markdown manuscripts. Checks threats to positive
  findings and to apparent refutations, including low power, leakage,
  over-adjustment, dependence, faulty controls and broken ablations.
  Writes 04_analysis_audit.md in the active manuscript_reports/ run after
  independent review. Never edits manuscripts or code.
---

# `/ms-scrutinize` — Experimental & Statistical Scrutiny

Challenge each consequential claim and its strongest apparent refutation. Propose the smallest check that could change the conclusion. **Keep the manuscript and code read-only.**

*(Scope boundary: `/ms-scrutinize` audits the paper's statistical analyses, study design, and figure/result scripts; for the released software package/CLI/packaging/release hygiene, run `/ms-tool` → `10_tool_audit.md`.)*

Resolve `<plugin_dir>` from the realpath of this skill file, two levels above its directory (`Path(skill_file).resolve().parents[2]`). See `report_contract.md` §0 for tool mappings.

Read [the shared review and standalone procedure](../../shared/references/specialists.md) first. Use only the assigned rubric during coordinated work.

Read [report_contract.md](../../shared/references/report_contract.md) (§§0–2, §5) before starting.

## Guardrails

1. **Read-Only on Manuscript & Codebase:** Write ONLY `<run_dir>/04_analysis_audit.md` (plus optional `<run_dir>/skill_feedback/ms-scrutinize.md` per `report_contract.md` §5). Never edit scripts, run modifying pipelines or alter manuscript files during review. Hand verification proposals to the coordinator for the separately authorised [research phase](../../shared/references/research.md) or `/ms-synthesize` Stage 1.
2. **Check the primary evidence.** Cite exact script and output locations, or theorem, proof step and assumptions. Flag missing evidence. Distinguish code inspection, observed output and independent verification.
3. **Falsification criterion.** State in advance what would support, narrow or overturn each claim and what would leave it unresolved. If a method or theorem depends on a disputed precedent, request a targeted [literature check](../../shared/references/literature.md) after blind work locks. Use relevant installed integrations first, public concepts only, and reuse verified sources instead of repeating the novelty search.

## Procedure

### Step 1 — Map Claims to Underlying Scripts & Outputs
1. For each critical claim identify decisive assumptions and what survives their failure. For experiments state the estimand, data-generating process, unit of replication and omissions. For proofs reconstruct the argument from the statement, inspect quantifiers and boundary cases, and seek counterexamples.
2. Build an **Analysis Traceability Table**. For empirical claims link scripts, raw outputs, tests, independent units, sample sizes and values. For theory link each inference to assumptions, lemmas and proof obligations. A bounded search cannot prove an unrestricted claim. Divide large reviews within the assigned budget and state coverage gaps.

### Step 2 — Adversarial Statistical, Code & Falsification Diagnostics Checklist
Use these nine diagnostic families where applicable. Explain why a check is warranted, select methods for the actual design and quantify whether a suspected problem changes the conclusion. Numerical heuristics alone never establish an error.
1. **Collinearity and suppression:** Examine identifiability and coefficient stability under defensible alternative adjustments. Explain any change in the estimand.
2. **Leverage:** Identify units contributing disproportionate precision or influence. Compare with leave-unit-out or reweighted estimates where units are meaningful. Report the information lost.
3. **Model validity:** Inspect convergence, boundary solutions, identifiability, fit diagnostics and impossible values under the actual model.
4. **Degrees of Freedom & Non-Independence / Resampling:**
   - Identify independent units and what is fixed. For few units, justify the reference distribution or use a design-appropriate exact, randomisation or small-sample analysis.
   - Estimate the claimed contrast and its uncertainty directly. Preserve pairing, shared controls and sampled dimensions in crossed designs. Include selection and refitting within resampling when part of the target procedure. Justify what stays fixed. Overlap of marginal confidence intervals cannot decide a paired contrast. With estimates 0 and 1, each SE 1 and correlation 0.99, the normal 95% interval for their difference is about [0.72, 1.28] despite overlapping marginal intervals.
   - For longitudinal, spatial, phylogenetic or clustered observations check the dependence model against credible alternatives.
5. **Data Leakage, Circularity & Split Hygiene:** Check ML/benchmark pipelines for train/test homology leakage, shared-cluster leakage, feature scaling/selection fit before splitting, or target circularity.
6. **Multiple Testing, Negative Controls & Subgroup Disclosure:**
   - Reconstruct the family of hypotheses, selection history and inferential objective. Check multiplicity control or explicit exploratory scope.
   - Check the tail, exchangeability, restrictions and tie rule. For exhaustive equally likely permutations divide the tail count by the total, including the observed arrangement in both. For `B` independent uniform null draws with `b` statistics at least as extreme as observed, the plus-one Monte Carlo value is `(b+1)/(B+1)`. With `b=0` and 999 draws, report 0.001. Report simulation uncertainty and justify any different scheme.
   - Check whether opposite-sign subgroups, failed negative controls, or inconsistent covariate sets across compared strata were omitted or obscured.
7. **Code-to-Prose & Registry Fidelity:** Check that the statistical test, filtering thresholds, subset definitions, units/denominators, and numbers computed by code match what Methods and Results claim (checking also for silent key-mismatch drops in registry scripts).
8. **Reproducibility Gaps:** Flag unseeded stochastic runs or unrecorded package versions affecting statistical outputs (defer general software packaging/CLI/release hygiene to `/ms-tool`).
9. **Negative findings and failed replications.** Audit apparent refutations as carefully as positive claims.
   - **Imprecise estimates and sensitivity tests.** Report effective units, precision, missingness and changes in the estimand after omissions. A nonsignificant test establishes neither absence nor equivalence. For equivalence require a scientifically justified prespecified margin, appropriate test and corresponding interval inside the margins. Otherwise acknowledge inconclusive evidence where relevant.
   - **Adjustment assumptions:** Draw the relevant causal paths and check whether conditioning on a mediator, collider or proxy changes the question. Explain which comparison addresses the stated hypothesis. Correlation alone cannot establish causal roles.
   - **Mis-specified null models, broken ablations & script bugs in falsification code:** Audit permutation/shuffle schemes (did the null destroy structure unevenly or accidentally retain signal?), mismatched denominators/filters between primary vs. falsification scripts, sign flips, or optimizer boundary failures *inside* the falsification test.
   - **Premature downgrading or shelving.** If the only counterevidence is an invalid or insensitive test, propose a defensible retest or narrower conclusion. Cross-link `/ms-rescue` when relevant. A failed check on a refutation cannot validate the original claim.

### Step 3 — Classify Findings & Write Concrete Verification Experiments
1. Include a **Statistical Audit Summary Table** separating method status (`VERIFIED`, `CONCERN_NEEDS_VERIFICATION`, `FALSE_FALSIFICATION_RISK` or `BUG_OR_MISMATCH`) from the conclusion. A sound analysis can be `INCONCLUSIVE`. Record the scope of any untested steps.
2. Emit structured Recommendation Cards (`[SCR-01]`, `[SCR-02]`, ...) using categories: `code_bug`, `statistical_flaw`, `verify_experiment`, `sensitivity_check`, `false_falsification_check`, `leakage_audit`, `prose_code_mismatch`, `reproducibility_fix` (plus optional `adjacent_insight`, 0–3 cap per `report_contract.md` §2C, for high-leverage cross-cutting findings spotted inside scripts/data).
3. For every `verify_experiment`, `sensitivity_check`, or `false_falsification_check` card, specify in **Action**:
   - The question, existing inputs and environment or formal statement and assumptions.
   - The estimand, design-aware contrast, uncertainty procedure and estimated runtime, or a proposed proof check and counterexample search.
   - **Falsification criterion** with the decisive evidence, what survives failure and the inconclusive case.

### Independent Self-Review checks

1. **Evidence check.** Reopen every cited passage, script or proof. Check upstream filters, corrections and definitions before alleging an error.
2. **Feasibility.** Verify input paths or lemma dependencies and check for prior resolution before proposing work.
3. **Symmetric rigor.** Check the same decision criteria and uncertainty standards on claims and attempted refutations. Preserve valid adverse and inconclusive results.
