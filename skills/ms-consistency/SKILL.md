---
name: ms-consistency
description: >-
  Read-only cross-document consistency, numerical parity, claim calibration,
  citation integrity, placeholder tracking, and venue-cap audit for Markdown
  scientific manuscripts. Runs deterministic report_tools.py preflight plus a
  semantic audit across Abstract, Main Text, Tables, Figures/Legends, Methods,
  Supplements, numbers.json, and References. Standalone runs write 08_consistency_audit.md
  after independent self-review. Coordinated assignments return a receipt.
  Never edits manuscript files.
---

# `/ms-consistency` — Cross-Document Consistency & Integrity Audit

Check the authorised manuscript bundle for contradictions, broken evidence links and reporting gaps. Record any missing source, unexamined material or uncertain version. **Keep the manuscript read-only.**

Resolve `<plugin_dir>` from the realpath of this skill file, two levels above its directory (`Path(skill_file).resolve().parents[2]`). See `report_contract.md` §0 for tool mappings.

Read [the shared review and standalone procedure](../../shared/references/specialists.md) first. Use only the assigned rubric during coordinated work.

Read [report_contract.md](../../shared/references/report_contract.md) (§§0–3, §5), [manuscript_format.md](../../shared/references/manuscript_format.md), [writing_contract.md](../../shared/references/writing_contract.md) §5, and [venue_guides.md](../../shared/references/venue_guides.md) before starting.

## Guardrails

1. **Read-only scope.** In coordinated work return the assigned receipt only. For standalone work follow the shared procedure for `<run_dir>/08_consistency_audit.md` and optional `<run_dir>/skill_feedback/ms-consistency.md`. Never edit manuscript files or `numbers.json`.
2. **Hard Invariants vs. Human-Only Style Diagnostics:** Strictly preserve the separation from `report_tools.py preflight`—never escalate human-only style diagnostics (sentence cadence, inline numeric density, soft margins) into `HIGH` blockers.
3. **Exact Evidence Quotes:** Every contradiction or inconsistency must quote the exact conflicting passages, files, and line numbers verbatim. Never guess which conflicting number is correct unless a canonical `numbers.json` or raw output script proves it.

## Procedure

### Step 1 — Deterministic Preflight Check
1. Locate authorised source templates, renders, related documents, figures, scripts, reference lists, number registries and outputs. Trace consequential claims both ways, from primary rows or proof to every prose and display occurrence and back. Compare population, estimand, comparator, units, rounding, direction, precision, missingness and scope. Flag missing links separately from contradictions.
2. Run `report_tools.py preflight` on the editable sources. Omit unused options, repeat `--supp` for each supplement and use only confirmed spelling and length requirements. Leave unverified limits off. This example includes all four word limits.
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" preflight \
  --draft "<draft_path>" --supp "<supp_path>" --refs "<refs_path>" \
  --numbers "<numbers_json>" --max-main-words "<main_limit>" \
  --max-abstract-words "<abstract_limit>" --max-legend-words "<legend_limit>" \
  --max-ed-legend-words "<ed_limit>" --spelling auto --json
```
3. Review `HARD_INVARIANTS`, including `warnings` and `format_warnings`. Check `word_counts` against the [counting rules](../../shared/references/venue_guides.md#applying-verified-limits) and the submission. Include all structured abstract subsections and distinguish an opening from a closing Summary. Reconcile `ed_legends` across the draft and supplied supplements. A missing input or failed command can leave no JSON verdict.
4. Inspect local `verify_*.py` inputs and side effects before any authorised read-only run. Record command, exit status, exact resolved template, registry and/or rendered paths and hashes actually read. Compare to the reviewed sources and check build provenance. A pass on a stale render cannot clear its template. Flag unknown lineage or an unsafe check as unverified. Do not rebuild or edit to make verification pass.

### Step 2 — Full Semantic Cross-Document Audit
Audit all 7 dimensions across Abstract ↔ Main Text ↔ Tables ↔ Figures/Placeholders/Legends ↔ Methods ↔ Supplement ↔ `numbers.json` ↔ References ↔ Cover Letter:
1. **Internal Numerical Contradictions (Table rows `IC-01`, `IC-02`, ... linked from `[CON-*]` `numeric_contradiction` cards):** Cross-check every shared `n`, percentage, effect size, CI, *P*-value, threshold, and denominator across sections and against `numbers.json` / `Source_Data_*`. Trace the exact occurrence to its entity and source, including all arms of ordered comparisons. Check minus signs, exponents, operators, scale and compound units such as `mg/mL` across line wraps, formulas and table cells. Distinguish valid precision rounding (`84.2%` vs. `84.18%`) from genuine contradictions (`84.1%` vs. `84.2%`, mismatched `n`, broken subtraction arithmetic).
2. **Unit, Denominator & Provenance Lock:** Verify genomes vs. trios vs. clades vs. pairs are never conflated; verify statistical-metric wording (`OR` vs. relative risk); check for compound-subject provenance re-binding, actor-bound trailing scalar ambiguity, scope-anchor deletion, or rounded-equality overstatement (`writing_contract.md` §5).
3. **Claim-Strength Calibration Across Sections:** Check whether the Title, Abstract, Discussion, or Cover Letter overstates a finding relative to the actual Results, controls, or CIs (e.g., association in Results upgraded to causation in Abstract).
4. **Terminology & Acronym Consistency ("Banana Rule"):** Verify group names, model names, variable names, and abbreviations match Methods identically across all sections; verify non-universal acronyms are defined at first use in both Abstract and Main Text; flag leaked raw codebase/pipeline IDs (`Track-B`, `exp042`, column names).
5. **Cross-Reference, Citation & Placeholder Completeness:**
   - Inspect display warnings, `sequential_order_issues`, duplicate and missing entries, orphans, independent supplement bibliographies, missing assets and unresolved image links. `--strict-crossrefs` promotes recognised cross-reference and placeholder conflicts. An omitted supplement still limits coverage. Suggest formatting only where the intended structure is clear.
   - Follow ordered lists, ranges, link fragments and footnote citations to their actual destinations. Verify each visual against its caption, source data and panel calls. Compare table widths, inherited blanks, literal pipes and the last cell of every row in the rendered table. Flag unsupported or ambiguous mappings. Never run a remap in this audit.
   - Report `PLACEHOLDER_STATUS` and outstanding `[AUTHOR TO INSERT: ...]` markers as submission tasks. Check the current files regardless of prior disposition.
   - Trace decisive statistics and theorem attributions to the primary passage and version. Check the actual cohort, estimator, assumptions and scope. After blind tasks lock use relevant installed integrations first for targeted [source checks](../../shared/references/literature.md), with public identifiers or concepts only. Coordinate with `/ms-novelty` to avoid duplicate discovery. Record gaps separately from errors and propose corrections only.
6. **Template and companion sync.** Inspect `PLACEHOLDER_STATUS.numbers_binding` when `--numbers` was supplied. Check each `{{placeholder}}` in context, including multiplicity, order, value binding, format specifier and adjoining signs, units and percentages. A key match alone cannot verify the rendered result. Compare the reviewed version with its actual render, cover letter, reporting summary and figure specifications. Separate stale copies from contradictions within the same version.
7. **Venue Caps & Reporting Completeness:** Check active word/title/abstract/legend caps, UK/US spelling consistency, and required governance/reporting sections (Data Availability, Code Availability, software versions/seeds, AI disclosure, Competing Interests, Ethics/Reporting Summary).

### Step 3 — Standalone report and cards
1. Include a **Consistency Summary Dashboard** (`HARD_INVARIANTS` pass/fail, `PLACEHOLDER_STATUS`, `STYLE_DIAGNOSTICS` telemetry, and an **Internal Contradiction Table** if any `IC-*` conflicts exist).
Use `crossref_only` only for a numbering or internal link repair that preserves the source. A citation insertion or replacement requires direct evidence for that claim and version.

2. Emit Recommendation Cards (`[CON-01]`, `[CON-02]`, ...) using categories: `numeric_contradiction`, `claim_calibration`, `provenance_binding`, `terminology_acronym`, `crossref_or_citation`, `crossref_only`, `template_or_companion_sync`, `venue_cap_or_spelling`, `reporting_checklist`, `pending_figure_placeholder` (plus optional `adjacent_insight`, 0–3 cap per `report_contract.md` §2C).

### Independent Self-Review checks

1. **Quote Verification:** Re-read the exact lines cited in both sides of every `numeric_contradiction`, `claim_calibration`, and `terminology_acronym` card to confirm the conflict is real and not a misread subset or valid rounding.
2. **Severity Calibration:** Confirm no soft style heuristic was inflated to `HIGH` priority. Have the independent verifier check consequential prose and tables even when no card follows. Keep the report pending if verification is unavailable.
