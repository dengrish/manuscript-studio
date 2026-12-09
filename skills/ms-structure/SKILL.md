---
name: ms-structure
description: >-
  Read-only macro-structure, cohesion, and section presentation audit for
  Markdown scientific manuscripts. Evaluates titles, headings, figure titles,
  Abstract, Introduction, Results, Discussion, figure legends, Methods, and
  Supplements against best-practice rubrics, recommending cross-section moves,
  Main-to-Supplement relocations, or bold re-architectures. Writes
  02_structure_cohesion.md in the active run folder under manuscript_reports/
  after independent self-review. Never edits manuscript files.
---

# `/ms-structure` — Structure, Cohesion & Presentation Audit

Audit the manuscript's overall narrative architecture, section-by-section presentation, cross-section flow, and Main-vs-Supplement placement, then recommend concrete structural rewrites (from targeted reordering up to full re-architecture when a much stronger story emerges). **Strictly read-only on manuscript files.**

*(Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md` so symlinks in `~/.claude/skills/` or `~/.codex/skills/` reach `<plugin_dir>/shared/...`; see `report_contract.md` §0 for Antigravity, Claude Code, and Codex tool mappings.)*

Read [report_contract.md](../../shared/references/report_contract.md), [section_guidelines.md](../../shared/references/section_guidelines.md), and [venue_guides.md](../../shared/references/venue_guides.md) before starting.

## Guardrails

1. **Read-Only on Manuscript Files:** Write ONLY `<run_dir>/02_structure_cohesion.md` (plus optional `<run_dir>/skill_feedback/ms-structure.md` per `report_contract.md` §5, where `<run_dir>` is passed by `/ms-studio`/`/ms-review` or initialized standalone via `report_tools.py init-run`). Never edit manuscript files.
2. **Evidence & Logical-Order Integrity:** Never invent findings to smooth a story arc, and never propose moving a result ahead of a metric, cohort, or control required to understand it.
3. **No Cosmetic Churn:** If a section is already well structured and cohesive, explicitly mark it `KEEP` rather than inventing busywork rewrites.

## Procedure

### Step 1 — Discover Bundle & Build Current Reverse Outline
1. Locate `draft.md` (or `*.template.md`), `SUPPLEMENTARY*.md`, `REFERENCES*.md`, and any local `verify_*.py` (noting hard word/heading/legend caps). Resolve `<run_dir>` (provided by `/ms-studio`/`/ms-review`, or standalone via `python3 "<plugin_dir>/shared/scripts/report_tools.py" init-run --reports-root "<manuscript_dir>/manuscript_reports" --agent "<antigravity|claude|codex>" --model "<active_model_id>" --label ms-structure` per `report_contract.md` §1) and generate exact SHA-256 frontmatter hashes via `python3 "<plugin_dir>/shared/scripts/report_tools.py" hash <files...>`.
2. **Optional Wave-1 Context (Standalone-Safe):** If active Wave-1 reports exist in `<run_dir>/` (`01_lit_novelty.md`, `04_analysis_audit.md`, `06_archive_rescue.md`, `08_consistency_audit.md`, `09_peer_review.md`, `10_tool_audit.md`, `11_open_review.md`), read them as factual context so your structural plan aligns with verified novelty framing (`01`), narrowed or `FALSE_FALSIFICATION_RISK` claims (`04`), rescue candidates (`06`), consistency/cap findings (`08`), blind referee structural critiques (`09`), tool-alignment needs (`10`), and big-picture reframing ideas (`11`). If Wave 1 was already synthesized and archived (staged workflow), check the latest `<run_dir>/history/round_*/IMPLEMENTATION_LOG.md` and `EXPERIMENT_LOG.md` (plus root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md` or legacy `<run_dir>/DEFERRED_BACKLOG.md`) so your structure builds on settled Wave-1 outcomes and respects rejected items. If none exist, proceed normally on the manuscript alone. Verify all manuscript quotes directly, link exact active Wave-1 IDs in `Depends On` / `Potential Conflicts` where applicable, and never treat unexecuted Wave-1 proposals as already-settled facts.
3. Run `report_tools.py preflight` (read-only) to capture current Abstract, Main Body, and Legend word counts plus active venue profile & archetype (`venue_guides.md`).
4. Build a **Current Reverse Outline** in the report:
   - Manuscript title + every `##` / `###` heading + every figure title (`Fig. N`, `Extended Data Fig. N`, or `<!-- FIGURE-PLACEHOLDER -->`);
   - One-sentence summary + word count per paragraph/subsection, noting current logical flow and abrupt jumps or forward references.

### Step 2 — Section-by-Section Presentation Audit
Evaluate every section explicitly against [section_guidelines.md](../../shared/references/section_guidelines.md) and the active venue profile in [venue_guides.md](../../shared/references/venue_guides.md):
1. **Title, Headings, Subheadings & Figure Titles:** Are Results headings declarative claims that narrate the arc on their own? Are figure titles crisp, honest, and aligned to all panels? Do headings fit venue character limits?
2. **Abstract / Summary Paragraph:** Does it hit all 6/7 rhetorical moves (context -> gap -> main advance -> quantified findings -> grounded implication) within the word cap?
3. **Introduction:** Clean Swales CARS funnel in 3–4 paragraphs without textbook bloat or buried punchline?
4. **Results & Cross-Section Placement:** Does each subsection follow Question -> Approach -> Quantified Finding -> Control/Takeaway? Identify:
   - Results better placed in a *different* Results section (e.g., merging fragmented subsections, splitting overloaded ones, or reordering to eliminate forward references);
   - Secondary sensitivity sweeps, ablations, or tangents better relocated to `SUPPLEMENTARY*.md` / Extended Data (`scidedense` Rule 2), or key Supplement findings that deserve promotion to Main Results.
5. **Discussion:** Leads with the headline synthesis (not a Results recap), integrates prior art, states candid limitations without defensive hedging, and closes sharply?
6. **Figure Descriptions / Legends:** Standalone decoding (panel keys, units, exact `n`, error-bar/box anatomy, statistical tests, `Source data`), within venue legend cap, avoiding 1-use acronyms?
7. **Methods & Supplements:** Does Methods mirror Results order with exact terminology alignment ("Banana Rule")? Does `SUPPLEMENTARY*.md` open with an ordered Guide/TOC and avoid orphaned or uncited notes?

### Step 3 — Propose Concrete Structural Recommendations (Two-Option Architecture When Warranted)
1. Include a concise **Applied Guidelines Summary** highlighting the specific rubric principles most violated in this draft (for headings/figure titles, Intro, Results, Discussion, Legends, Methods, and Supplements).
2. If major reorganization could substantially improve the paper, present **both**:
   - **Option A — Targeted Restructuring (Preserve Core Spine):** Reorder/tighten headings, improve transitions, execute clear Main ↔ Supplement moves, and fix weak section openings/closings.
   - **Option B — Bold Re-Architecture (Major / Near-Complete Rewrite):** Present a full **Proposed Reverse Outline** and **Cross-Section Move Table** (`Item | From | To | Rationale`) showing why a fundamentally different narrative spine tells the story far more compellingly.
3. Emit structured Recommendation Cards (`[STR-01]`, `[STR-02]`, ...) using categories: `rewrite_title_headings`, `rewrite_section`, `reorder_sections`, `merge_or_split`, `move_results`, `move_to_supplement`, `promote_from_supplement`, `legend_structure`, `methods_supplement_alignment`, `full_rearchitecture` (plus optional `adjacent_insight`, 0–3 cap per `report_contract.md` §2C).

### Step 4 — Mandatory Independent Self-Review Pass
Invoke a **fresh read-only subagent** (`invoke_subagent`, TypeName `research`, Role `Structural Dependency Auditor`) with the draft report and manuscript files to check every `[STR-*]` card:
1. **Prerequisite Order Check:** Verify no proposed reorder or Main ↔ Supplement move causes a metric, cohort, method, or acronym to be used before it is defined.
2. **Venue & Control Check:** Verify recommended rewrites respect active venue caps/conventions and never drop negative controls or caveats required for retained claims.
3. **Anti-Churn Check:** Drop any recommendation that merely swaps equivalent phrasing without a real structural or cohesion win.

Apply verifier edits, append `## Self-Review Audit Log`, write `<run_dir>/02_structure_cohesion.md`, and validate:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" validate "<run_dir>/02_structure_cohesion.md"
```
