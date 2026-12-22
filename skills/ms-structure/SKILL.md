---
name: ms-structure
description: >-
  Read-only macro-structure, cohesion, and section presentation audit for
  Markdown scientific manuscripts. Evaluates titles, headings, figure titles,
  Abstract, Introduction, Results, Discussion, figure legends, Methods, and
  Supplements against best-practice rubrics, recommending cross-section moves,
  moves across Main, Supplement and Archive, or bold re-architectures. Writes
  02_structure_cohesion.md in the active run folder under manuscript_reports/
  after independent self-review. Never edits manuscript files.
---

# `/ms-structure` — Structure, Cohesion & Presentation Audit

Audit the manuscript's overall narrative architecture, section-by-section presentation, cross-section flow, and Main-vs-Supplement placement, then recommend concrete structural rewrites (from targeted reordering up to full re-architecture when a much stronger story emerges). **Strictly read-only on manuscript files.**

Resolve `<plugin_dir>` from the realpath of this skill file, two levels above its directory (`Path(skill_file).resolve().parents[2]`). See `report_contract.md` §0 for tool mappings.

Read [the shared review and standalone procedure](../../shared/references/specialists.md) first. Use only the assigned rubric during coordinated work.

Read [report_contract.md](../../shared/references/report_contract.md) (§§0–2, §5), [section_guidelines.md](../../shared/references/section_guidelines.md), and [venue_guides.md](../../shared/references/venue_guides.md) before starting.

## Guardrails

1. **Read-Only on Manuscript Files:** Write ONLY `<run_dir>/02_structure_cohesion.md` (plus optional `<run_dir>/skill_feedback/ms-structure.md` per `report_contract.md` §5). Never edit manuscript files.
2. **Evidence & Logical-Order Integrity:** Never invent findings to smooth a story arc, and never propose moving a result ahead of a metric, cohort, or control required to understand it.
3. **Start from the evidence.** Draw a dependency order from the reader’s question to the answer before evaluating existing section boundaries. Require a concrete benefit for any proposed change. Both changing and keeping the architecture need a scientific rationale. A reader’s misunderstanding outweighs a density heuristic.

## Procedure

Follow the [placement protocol](../../shared/references/placement.md) and [four-way comparison](../../shared/references/adjudication.md). Let the evidence determine which section should lead. Cross-reference one pruning card for each transfer.

### Step 1 — Discover Bundle & Build Current Reverse Outline
1. Locate `draft.md` (or `*.template.md`), `SUPPLEMENTARY*.md`, `REFERENCES*.md`, `COVER_LETTER.md` / `COVER_LETTER*.md` (if present), and any local `verify_*.py` (noting hard word/heading/legend caps).
2. Use the [contribution hierarchy](../../shared/references/contribution.md) before restructuring. Distinguish the advance from its demonstrations. Map the prerequisites for the most consequential claim and for the hardest explanation. Check whether each appears before the reader needs it.
3. Run `report_tools.py preflight --draft "<draft_path>" [--supp "<supp_path>" ...] [--refs "<refs_path>"] [--numbers "<numbers_json>"]` read-only with applicable caps. Report measured counts and warnings separately from the manually identified audience, genre, venue and article type. Cite the source of each binding limit. Mark unconfirmed targets as provisional. Preflight cannot infer venue fit.
4. Build a **Current Reverse Outline & Vertical Spine Check** in the report:
   - Manuscript title + every `##` / `###` heading + every figure/table title (`Fig. N`, `Extended Data Fig. N`, `Table N`, or `<!-- FIGURE-PLACEHOLDER -->`);
   - One-sentence summary + word count per paragraph/subsection, noting logical bridges, abrupt jumps, or forward references;
   - **5-Layer Spine Lock & 60-Second Skim Test:** Trace the promise in the title and abstract through the introduction, results and display headings to the discussion. Flag contradictory takeaways or a missing inference. Preserve purposeful differences in emphasis.

### Step 2 — Section-by-Section Presentation Audit

**Maximize scientific understanding per unit of reader effort.** Follow [clarity.md](../../shared/references/clarity.md). Compare actual alternatives throughout the main article and supplement, including each Results subsection. Add context when it prevents a misreading. In a coordinated review return the assigned entries to the coordinator. In a standalone review include the comparisons in this report and have the independent verifier perform the same reader check before seeing your preferred wording.

Apply [section_guidelines.md](../../shared/references/section_guidelines.md) and [venue_guides.md](../../shared/references/venue_guides.md) to the sections and genre in scope. For theory, trace definitions, dependent lemmas, proof, example and limits. Do not require empirical sections, figures or biological validation for a theorem. For an unresolved premise about prior work, request only a targeted [literature check](../../shared/references/literature.md) after independent readings lock, using relevant installed integrations first and public concepts only. Coordinate with `/ms-novelty` to avoid duplicate discovery.
1. **Title, Headings, Subheadings & Figure Titles (§1):** Are Results headings declarative claims that narrate the arc on their own? Are figure titles crisp, honest, and aligned to all panels? Do headings fit venue character limits?
2. **Abstract:** Compare the original and three complete abstract alternatives under the contribution protocol. Identify the different argument or lead in each. Flag any proposal that depends on a withheld claim. Can a reader explain the problem, contribution, scope, strongest evidence and consequence within the applicable limit?
3. **Introduction:** Does each paragraph establish a necessary fact, gap, question or approach? Identify the shortest path to the discovery that still motivates it.
4. **Results:** Can a reader follow the sequence from question through evidence and limitations? Where helpful, test a different order with a new opening and transitions. Identify:
   - Results better placed in a *different* Results section (e.g., merging fragmented subsections, splitting overloaded ones, or reordering to eliminate forward references);
   - Material that belongs elsewhere or needs added context. Use [writing_contract.md](../../shared/references/writing_contract.md) to review dense passages and preserve numerical fidelity. Diagnose an actual loss of comprehension before recommending a move.
5. **Discussion (§5):** Leads with the headline synthesis (not a Results recap), integrates prior art, states candid limitations without defensive hedging, and closes sharply?
6. **Figure Legends & Tables (§6–§7):** Standalone figure decoding (panel keys, units, exact `n`, error-bar/box anatomy, statistical tests, `Source data`) within venue legend cap and avoiding 1-use acronyms; Main vs. Supplementary Table triage (logical row/column ordering, consistent precision/units, self-contained footnotes, zero multi-column data dumps in Main Text).
7. **Methods and supplements:** Can readers reconstruct the study or proof in the order they need? Trace inputs, assumptions, calculations, uncertainty and reproducibility. Check that readers can find each supporting item.
8. **Venue Companion Frontmatter & Cover Letter (§10):** Audit any venue-required companion sections (`Highlights`, `eTOC blurb`, `### Limitations of the study`, `STAR Methods`, `One-sentence summary`, `Author Summary`, `Significance Statement`) and `COVER_LETTER*.md` (if present) for vertical spine alignment and length caps.

### Step 3 — Compare manuscript structures
1. Include a concise **Applied Guidelines Summary** highlighting the specific rubric principles most violated in this draft (for Vertical Spine, headings/figure titles, Intro, Results/archetype flow, Discussion, Legends/Tables, Methods/Supplements, and companion frontmatter).
2. Compare the original with minimal, impact and clarity alternatives, even under the word limit. Show each opening, section and figure order, the claim that could be misunderstood, and the scientific cost of the sequence.
   - Reconstruct the alternative most likely to change the paper’s contribution from the evidence, including useful results now outside the main text.
   - Distinguish a reader preference from permission to rely on unverified evidence. For the recommended version or hybrid provide a **Proposed Reverse Outline** and **Cross-Section Move Table** with dependencies, costs and reasons. A comparison can support retaining the original.
3. Emit structured Recommendation Cards (`[STR-01]`, `[STR-02]`, ...) using categories: `rewrite_title_headings`, `rewrite_section`, `reorder_sections`, `merge_or_split`, `move_results`, `move_to_supplement`, `promote_from_supplement`, `legend_structure`, `table_structure`, `methods_supplement_alignment`, `companion_frontmatter`, `full_rearchitecture` (plus optional `adjacent_insight`, 0–3 cap per `report_contract.md` §2C).

### Independent Self-Review checks

1. **Prerequisite Order Check:** Verify no proposed reorder or Main ↔ Supplement move causes a metric, cohort, method, or acronym to be used before it is defined.
2. **Venue & Control Check:** Verify recommended rewrites respect active venue caps/conventions and never drop negative controls or caveats required for retained claims.
3. **Anti-Churn Check:** Drop any recommendation that merely swaps equivalent phrasing without a real structural or cohesion win.
