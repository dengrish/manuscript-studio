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

Read [report_contract.md](../../shared/references/report_contract.md) (§§0–2, §5), [section_guidelines.md](../../shared/references/section_guidelines.md), and [venue_guides.md](../../shared/references/venue_guides.md) before starting.

## Guardrails

1. **Read-Only on Manuscript Files:** Write ONLY `<run_dir>/02_structure_cohesion.md` (plus optional `<run_dir>/skill_feedback/ms-structure.md` per `report_contract.md` §5, where `<run_dir>` is passed by `/ms-studio`/`/ms-review` or initialized standalone via `report_tools.py init-run`). Never edit manuscript files.
2. **Evidence & Logical-Order Integrity:** Never invent findings to smooth a story arc, and never propose moving a result ahead of a metric, cohort, or control required to understand it.
3. **No Cosmetic Churn or Architectural Oscillation:** If a section is already well structured and cohesive, mark it `KEEP` (and emit `0` cards if the whole manuscript is converged). On repeat runs where prior `IMPLEMENTATION_LOG.md` / `manuscript_reports/DEFERRED_BACKLOG.md` records a settled Option A/B architecture, do **not** propose a new Option B `full_rearchitecture` reversing it unless a concrete new structural defect exists.

## Procedure

### Step 1 — Discover Bundle & Build Current Reverse Outline
1. Locate `draft.md` (or `*.template.md`), `SUPPLEMENTARY*.md`, `REFERENCES*.md`, `COVER_LETTER.md` / `COVER_LETTER*.md` (if present), and any local `verify_*.py` (noting hard word/heading/legend caps). Resolve `<run_dir>` (provided by `/ms-studio`/`/ms-review`, or standalone via `python3 "<plugin_dir>/shared/scripts/report_tools.py" init-run --reports-root "<manuscript_dir>/manuscript_reports" --agent "<antigravity|claude|codex>" --model "<active_model_id>" --label ms-structure` per `report_contract.md` §1) and generate exact SHA-256 frontmatter hashes via `python3 "<plugin_dir>/shared/scripts/report_tools.py" hash <files...>`.
2. **Optional Wave-1 Context (Standalone-Safe):** If active Wave-1 reports exist in `<run_dir>/`, read them as factual context (`01` novelty framing, `04` narrowed/`FALSE_FALSIFICATION_RISK` claims, `06` rescues, `08` consistency/caps, `09` referee structural critiques, `10` tool alignment, `11` big-picture reframings). If Wave 1 was already synthesized and archived (or a prior completed run exists), read the latest `IMPLEMENTATION_LOG.md`, `EXPERIMENT_LOG.md`, and root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md` (or legacy `<run_dir>/DEFERRED_BACKLOG.md`) so your structure builds on settled outcomes and respects rejected items. Verify quotes directly, link active Wave-1 IDs in `Depends On` / `Potential Conflicts`, and never treat unexecuted proposals as settled facts.
3. Run `report_tools.py preflight --draft "<draft_path>" [--supp "<supp_path>" ...] [--refs "<refs_path>"] [--numbers "<numbers_json>"]` (read-only) to capture current Abstract, Main Body, Legend, and venue-telemetry counts plus active venue profile & archetype (`venue_guides.md`).
4. Build a **Current Reverse Outline & Vertical Spine Check** in the report:
   - Manuscript title + every `##` / `###` heading + every figure/table title (`Fig. N`, `Extended Data Fig. N`, `Table N`, or `<!-- FIGURE-PLACEHOLDER -->`);
   - One-sentence summary + word count per paragraph/subsection, noting logical bridges, abrupt jumps, or forward references;
   - **5-Layer Spine Lock & 60-Second Skim Test (`section_guidelines.md` §0):** Verify that Title ↔ Abstract ↔ Intro closing paragraph ↔ Results headings + Figure titles ↔ Discussion opening foreground the exact same 2–3 headline findings in the same priority order, and that skimming only Title + Abstract + Results headings + Figure titles reconstructs the full story arc.

### Step 2 — Section-by-Section Presentation Audit
Evaluate every section explicitly against [section_guidelines.md](../../shared/references/section_guidelines.md) (§§0–10) and the active venue profile in [venue_guides.md](../../shared/references/venue_guides.md):
1. **Title, Headings, Subheadings & Figure Titles (§1):** Are Results headings declarative claims that narrate the arc on their own? Are figure titles crisp, honest, and aligned to all panels? Do headings fit venue character limits?
2. **Abstract / Summary Paragraph (§2):** Does it hit all 6/7 rhetorical moves (context -> gap -> main advance -> quantified findings -> grounded implication) within the word cap?
3. **Introduction (§3):** Clean Swales CARS funnel in 3–4 paragraphs without textbook bloat or buried punchline?
4. **Results, Archetype Spine, Cohesion & Cross-Section Placement (§4):** Does the subsection sequence fit the active paper archetype (Methods/Tool `Fig. 1` overview -> benchmark -> ablations/boundaries -> case study; Discovery; or Resource/Atlas)? Does each subsection follow Question -> Approach -> Quantified Finding -> Control/Takeaway with one-claim-per-paragraph (`Context -> Content -> Conclusion`) flow and explicit bridges between consecutive subsections? Identify:
   - Results better placed in a *different* Results section (e.g., merging fragmented subsections, splitting overloaded ones, or reordering to eliminate forward references);
   - Secondary sensitivity sweeps, ablations, stacked sub-arm statistics, or tangents better relocated to `SUPPLEMENTARY*.md` / Extended Data ([writing_contract.md](../../shared/references/writing_contract.md) §3 `scidedense` Rule 2), or key Supplement findings that deserve promotion to Main Results. Explicitly inspect `STYLE_DIAGNOSTICS` `nums/sent` (`nums_per_sentence`) from Step 1: whenever Main Body `nums/sent >= 4.5` or Results sentences pack `>= 10` numbers / `>= 3` stacked parentheticals (even within the word cap), emit concrete `move_to_supplement` de-densification cards targeting redundant secondary numbers already anchored in `SUPPLEMENTARY*.md`, Tables, or Figure legends so synthesis never compresses prose around stacked numbers.
5. **Discussion (§5):** Leads with the headline synthesis (not a Results recap), integrates prior art, states candid limitations without defensive hedging, and closes sharply?
6. **Figure Legends & Tables (§6–§7):** Standalone figure decoding (panel keys, units, exact `n`, error-bar/box anatomy, statistical tests, `Source data`) within venue legend cap and avoiding 1-use acronyms; Main vs. Supplementary Table triage (logical row/column ordering, consistent precision/units, self-contained footnotes, zero multi-column data dumps in Main Text).
7. **Methods & Supplements (§8–§9):** Does Methods follow a clean comp-bio architecture (Data/QC -> Model/Algorithm -> Splits/Leakage -> Baselines -> Stats/Reproducibility) mirroring Results order with exact terminology alignment ("Banana Rule")? Does `SUPPLEMENTARY*.md` open with an ordered Guide/TOC and avoid orphaned or uncited notes?
8. **Venue Companion Frontmatter & Cover Letter (§10):** Audit any venue-required companion sections (`Highlights`, `eTOC blurb`, `### Limitations of the study`, `STAR Methods`, `One-sentence summary`, `Author Summary`, `Significance Statement`) and `COVER_LETTER*.md` (if present) for vertical spine alignment and length caps.

### Step 3 — Propose Concrete Structural Recommendations (Two-Option Architecture When Warranted)
1. Include a concise **Applied Guidelines Summary** highlighting the specific rubric principles most violated in this draft (for Vertical Spine, headings/figure titles, Intro, Results/archetype flow, Discussion, Legends/Tables, Methods/Supplements, and companion frontmatter).
2. If major reorganization could substantially improve the paper, present **both**:
   - **Option A — Targeted Restructuring (Preserve Core Spine):** Reorder/tighten headings, improve paragraph/subsection bridges, execute clear Main ↔ Supplement moves, and fix weak section openings/closings or table layouts.
   - **Option B — Bold Re-Architecture (Major / Near-Complete Rewrite):** Present a full **Proposed Reverse Outline** and **Cross-Section Move Table** (`Item | From | To | Rationale`) showing why a fundamentally different narrative spine tells the story far more compellingly.
3. Emit structured Recommendation Cards (`[STR-01]`, `[STR-02]`, ...) using categories: `rewrite_title_headings`, `rewrite_section`, `reorder_sections`, `merge_or_split`, `move_results`, `move_to_supplement`, `promote_from_supplement`, `legend_structure`, `table_structure`, `methods_supplement_alignment`, `companion_frontmatter`, `full_rearchitecture` (plus optional `adjacent_insight`, 0–3 cap per `report_contract.md` §2C).

### Step 4 — Mandatory Independent Self-Review Pass
Invoke a **fresh read-only subagent** (`invoke_subagent`, TypeName `research`, Role `Structural Dependency Auditor`) with the draft report and manuscript files to check every `[STR-*]` card:
1. **Prerequisite Order Check:** Verify no proposed reorder or Main ↔ Supplement move causes a metric, cohort, method, or acronym to be used before it is defined.
2. **Venue & Control Check:** Verify recommended rewrites respect active venue caps/conventions and never drop negative controls or caveats required for retained claims.
3. **Anti-Churn Check:** Drop any recommendation that merely swaps equivalent phrasing without a real structural or cohesion win.

Apply verifier edits, append `## Self-Review Audit Log`, write `<run_dir>/02_structure_cohesion.md`, and validate:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" validate "<run_dir>/02_structure_cohesion.md"
```
