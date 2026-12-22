---
name: ms-peer-review
description: >-
  Read-only simulated multi-referee and Handling Editor review (plus external
  rebuttal planning mode) for Markdown scientific manuscripts. Simulates a
  target-journal Editor and 3 distinct referees (Domain Specialist, Statistical
  Skeptic, Broad-Audience Reviewer) to surface desk-reject risks, Major Revision
  blockers, and whether evidence in the archive resolves a likely objection.
  Writes 09_peer_review.md in the active run folder under manuscript_reports/
  after independent self-review. Never edits manuscript files.
---

# `/ms-peer-review` — Simulated Peer Review Panel & Rebuttal Planner

Assess the case for publication from the target journal’s editorial and scientific perspectives. Give equal scrutiny to positive and negative interpretations. Keep a formal rebuttal separate.

*(Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md`; see `report_contract.md` §0 for cross-agent tool mappings.)*

Read [the shared review and standalone procedure](../../shared/references/specialists.md) first. Use only the assigned rubric during coordinated work.

Read [report_contract.md](../../shared/references/report_contract.md) (§§0–2, §4–5) and [venue_guides.md](../../shared/references/venue_guides.md) before starting.

## Guardrails

1. **Read-Only on Manuscript Files:** Write ONLY `<run_dir>/09_peer_review.md` (plus optional `<run_dir>/skill_feedback/ms-peer-review.md` per `report_contract.md` §5). Never edit manuscript files or code.
2. **Constructive, Grounded Critique Only:** Every criticism must cite an exact passage, table, figure/placeholder, or missing control in the actual manuscript. Never fabricate fake missing experiments that are already present in the Supplement or Methods.
3. **Simulated Review Disclaimer:** Clearly label simulated referee assessments as internal pre-submission stress tests—not an official editorial decision.

## Operating Modes

- **Simulated Panel Mode (Default):** Evaluates the manuscript against the active target venue (`venue_guides.md`) using 4 distinct perspectives.
- **External Rebuttal Mode (when the user provides real referee reports):** Parses every reviewer point into discrete `[REV-NN]` cards using categories `rebuttal_experiment`, `rebuttal_edit`, `rebuttal_clarification`, or `rebuttal_pushback`, cross-referenced against existing results and `SHELVED_RESULTS.md`.

## Procedure (Simulated Panel Mode)

### Step 1 — Read Full Bundle & Archive Context
1. Read the allocated material. Preserve cold impressions before the full-paper evaluation. In a full assessment include supporting evidence, cover materials and reporting information in scope.
2. Lock the target journal and paper archetype (`venue_guides.md`).

### Step 2 — Run 4 Independent Perspectives
Build independent arguments for acceptance and rejection before sharing conclusions. Have the adjudicator resolve each disputed premise with primary evidence. Preserve the strongest unresolved objection. If one reader must argue both positions, disclose the shared context. Use the following perspectives.
1. **Handling Editor (Desk-Triage Lens):** Assesses Title, Abstract, Cover Letter, conceptual advance, breadth of interest for the target journal, figure polish/readiness, and immediate desk-reject triggers.
2. **Referee 1 — Domain Specialist:** Assesses biological/domain validity, missing foundational citations or competing methods, biological plausibility of interpretations, and domain-specific edge cases.
3. **Referee 2 — Statistical & Methods Skeptic:** Assesses experimental design, confounders, baseline fairness, statistical rigor, sample independence, effect-size vs. *P*-value substance, negative controls, and reproducibility.
4. **Referee 3 — Broad-Audience / Clarity Reviewer:** Assesses accessibility outside the narrow sub-field, narrative coherence, figure interpretability, jargon load, and whether the Discussion stays bounded by the evidence.

### Step 3 — Compare competing assessments
1. Write a **Simulated Editorial Summary** with:
   - The strongest case for each decision, what would reverse it and the three most consequential issues. Avoid numerical acceptance odds.
   - **Cross-Reviewer Issue Matrix** (`Issue | Raised By | Severity (Desk-Reject / Major / Minor) | Fixable Pre-Submission? | Covered by SHELVED_RESULTS.md?`);
   - **Supporting evidence:** Identify current evidence that answers likely objections and what remains missing. Do not withhold necessary evidence for a later response.
2. Emit structured Recommendation Cards (`[REV-01]`, `[REV-02]`, ...) using categories: `desk_reject_risk`, `major_revision_blocker`, `minor_reviewer_concern`, `r1_reserve_match` (Simulated Panel Mode), or `rebuttal_experiment`, `rebuttal_edit`, `rebuttal_clarification`, `rebuttal_pushback` (External Rebuttal Mode), plus optional `adjacent_insight` (0–3 cap per `report_contract.md` §2C).

## Procedure (External Rebuttal Mode)
When the user supplies actual editor/referee comments:
1. Run Step 1 bundle discovery and `report_tools.py hash`, then index every numbered referee/editor point verbatim (preserving reviewer IDs like `R1.1`, `R2.3`) so zero comments are silently dropped.
2. Map each point against `draft.md`, `Methods`, `SUPPLEMENTARY*.md`, and `SHELVED_RESULTS.md` to separate points already answered (requiring signposting/clarification) from genuine new analyses or polite evidence-based pushbacks.
3. Emit one `[REV-NN]` card per actionable cluster using `rebuttal_experiment`, `rebuttal_edit`, `rebuttal_clarification`, or `rebuttal_pushback` (including exact response strategy and falsification criteria for experiments), then run Step 4 self-review verifying 100% referee-comment coverage and zero fabricated manuscript claims.

### Independent Self-Review checks

1. **Already-Addressed Check:** Search `draft.md`, `Methods`, and `SUPPLEMENTARY*.md` for every "missing control / missing detail / missing citation" raised by the simulated referees—drop any critique that the manuscript already addresses (or reclassify it as a *signposting/visibility* issue rather than a missing experiment!).
2. **Evidence Grounding Check:** Confirm every quoted claim or number matches the manuscript verbatim and that every `r1_reserve_match` actually exists in `SHELVED_RESULTS.md`.
3. **Signal-to-Noise Trim:** Consolidate duplicate criticisms raised by multiple referees into one canonical card rather than inflating card counts.
