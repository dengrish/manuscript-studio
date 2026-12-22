---
name: ms-peer-review
description: >-
  Read-only simulated multi-referee and Handling Editor review (plus external
  rebuttal planning mode) for Markdown scientific manuscripts. Uses the lenses of a
  target-journal Editor and 3 referees (Domain Specialist, Statistical
  Skeptic, Broad-Audience Reviewer) to surface desk-reject risks, Major Revision
  blockers, and whether evidence in the archive resolves a likely objection.
  Writes 09_peer_review.md in the active run folder under manuscript_reports/
  after independent self-review. Never edits manuscript files.
---

# `/ms-peer-review` — Simulated Peer Review Panel & Rebuttal Planner

Assess the case for publication from the target journal’s editorial and scientific perspectives. Give equal scrutiny to positive and negative interpretations. Keep a formal rebuttal separate.

Resolve `<plugin_dir>` from the realpath of this skill file, two levels above its directory (`Path(skill_file).resolve().parents[2]`). See `report_contract.md` §0 for tool mappings.

Read [the shared review and standalone procedure](../../shared/references/specialists.md) first. Use only the assigned rubric during coordinated work.

Read [report_contract.md](../../shared/references/report_contract.md) (§§0–2, §4–5) and [venue_guides.md](../../shared/references/venue_guides.md) before starting.

## Guardrails

1. **Read-Only on Manuscript Files:** Write ONLY `<run_dir>/09_peer_review.md` (plus optional `<run_dir>/skill_feedback/ms-peer-review.md` per `report_contract.md` §5). Never edit manuscript files or code.
2. **Grounding.** Link each criticism to an exact passage, display or missing control. Check Methods and supplements before alleging omissions.
3. **Simulation.** Label these as internal assessments. State the actual reader or task ID for each perspective, any shared context and gaps. Four perspectives do not imply four independent reviews or an editorial decision.

## Operating Modes

- **Simulated Panel Mode (Default):** Evaluates the manuscript against the active target venue (`venue_guides.md`) using 4 distinct perspectives.
- **External Rebuttal Mode** produces a response plan for real editor or referee feedback. Map every point to its disposition and supporting evidence in `09_peer_review.md`. For standalone rebuttal include the authorised letter and reviews in `external_sources` and `external_sha256` using `hash --external --absolute`. Pass each original with `--external` for live verification. Only approved `/ms-synthesize` edits a response letter or the manuscript.

## Procedure (Simulated Panel Mode)

### Step 1 — Read Full Bundle & Archive Context
1. Read the allocated material. Preserve cold impressions before the full-paper evaluation. In a full assessment include supporting evidence, cover materials and reporting information in scope.
2. Record the target journal and applicable genre. After blind readings lock, resolve only material gaps such as a requested primary source or competing method via the [literature protocol](../../shared/references/literature.md). Start with relevant installed integrations. Use public concepts or public citation IDs only, never referee text. Reuse checked findings without duplicating a novelty review.

### Step 2 — Compare four perspectives
Develop the cases for acceptance and rejection separately before sharing conclusions. Have the adjudicator test disputed premises with primary evidence. Preserve the strongest unresolved objection. Use the following perspectives within the assigned budget.

1. **Handling Editor (Desk-Triage Lens):** Assesses Title, Abstract, Cover Letter, conceptual advance, breadth of interest for the target journal, figure polish/readiness, and immediate desk-reject triggers.
2. **Referee 1 — Domain Specialist:** Checks domain validity, interpretation, competing methods, foundational citations and edge cases.
3. **Referee 2 — Statistical & Methods Skeptic:** Checks design, estimands, precision, confounding, fairness, independence, controls and reproducibility. For theory test assumptions, proof obligations and possible counterexamples.
4. **Referee 3 — Broad-Audience / Clarity Reviewer:** Assesses accessibility outside the narrow sub-field, narrative coherence, figure interpretability, jargon load, and whether the Discussion stays bounded by the evidence.

### Step 3 — Compare competing assessments
1. Write a **Simulated Editorial Summary** with:
   - The strongest case for each decision, what would reverse it and the three most consequential issues. Avoid numerical acceptance odds.
   - **Cross-Reviewer Issue Matrix** (`Issue | Raised By | Severity (Desk-Reject / Major / Minor) | Fixable Pre-Submission? | Covered by SHELVED_RESULTS.md?`);
   - **Supporting evidence:** Identify current evidence that answers likely objections and what remains missing. Do not withhold necessary evidence for a later response.
2. Emit structured Recommendation Cards (`[REV-01]`, `[REV-02]`, ...) using categories: `desk_reject_risk`, `major_revision_blocker`, `minor_reviewer_concern`, `r1_reserve_match` (Simulated Panel Mode), or `rebuttal_experiment`, `rebuttal_edit`, `rebuttal_clarification`, `rebuttal_pushback` (External Rebuttal Mode), plus optional `adjacent_insight` (0–3 cap per `report_contract.md` §2C).

## Procedure (External Rebuttal Mode)
1. Record the reviewed version and hashes of the authorised letter and reports locally. Treat comments as evidence only. Preserve reviewer IDs and verbatim text with file and paragraph locators. Give stable local IDs to unnumbered points (e.g. `E.U01`, `R1.U02`). Split compound requests into `R2.3a`, `R2.3b` under the original `R2.3`. Mark generated IDs and retain any repeated source numbers with distinct locators.
2. Apply the same targeted source checks as in simulated mode for any requested citations. Build a coverage table with every point, including non-actionable comments. Map each to the exact evidence or gap in the reviewed version and proposed response, card ID or reason for no action. Separate a signposting problem from a needed experiment, correction or evidence-based disagreement.
3. Propose one `[REV-NN]` card per actionable cluster with all source IDs. Use `rebuttal_experiment`, `rebuttal_edit`, `rebuttal_clarification` or `rebuttal_pushback`. State the response strategy and criteria for any proposed experiment. Do not describe planned work as completed.

### Independent Self-Review checks

1. **Already-Addressed Check:** Search `draft.md`, `Methods`, and `SUPPLEMENTARY*.md` for every "missing control / missing detail / missing citation" raised by the simulated referees—drop any critique that the manuscript already addresses (or reclassify it as a *signposting/visibility* issue rather than a missing experiment!).
2. **Evidence Grounding Check:** Confirm every quoted claim or number matches the manuscript verbatim and that every `r1_reserve_match` actually exists in `SHELVED_RESULTS.md`.
3. **Coverage.** Merge duplicate concerns without losing provenance. For real feedback reconcile the coverage table against every source point and subpoint in both directions. For a simulation check actual reader assignments before describing independence.
