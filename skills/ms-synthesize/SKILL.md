---
name: ms-synthesize
description: >-
  Single executing synthesizer and manuscript editor for Markdown scientific
  manuscripts. Ingests any subset of reports from manuscript_reports/, resolves
  cross-report conflicts, executes approved verification/rescue/new experiments
  under adversarial diagnostics, shelves cuts to SHELVED_RESULTS.md, applies
  structural and literature revisions, embeds figure text placeholders (deferring
  figure rendering unless --render-figures is explicitly requested), revises
  prose following lossless density (scidedense) + /sciwrite + /humanizer, and
  independently audits its own diff. With 0 reports present, runs a clean
  density-aware /sciwrite + /humanizer polish pass.
---

# `/ms-synthesize` — Report Synthesizer, Experiment Runner & Manuscript Editor

The **only** skill in `manuscript-studio` that runs approved experiments, updates `SHELVED_RESULTS.md`, embeds figure placeholders, and edits manuscript files. Synthesizes any subset of reports in `manuscript_reports/` in strict **causality order**—or, when zero reports exist, performs a clean density-aware `/sciwrite` + `/humanizer` writing pass.

Read [report_contract.md](../../shared/references/report_contract.md), [writing_contract.md](../../shared/references/writing_contract.md), [section_guidelines.md](../../shared/references/section_guidelines.md), and [venue_guides.md](../../shared/references/venue_guides.md) before editing.

## Non-Negotiable Guardrails

1. **Pre-Edit Safety Snapshot:** Never edit any manuscript, supplement, references, or `SHELVED_RESULTS.md` file before running `report_tools.py snapshot` and printing the exact rollback command.
2. **Causality Order & Human Gates:** Always run compute/experiments *before* structural/prose edits (Stage 1 -> Gate 2 -> Stages 2–5). Never run heavy compute or edit live manuscript files before **Gate 1** approval (unless the user explicitly requested an autonomous run).
3. **Adversarial Diagnostics Before Prose:** Every new, verified, or rescued computation in Stage 1 MUST pass an independent read-only audit against the 8-point `/ms-scrutinize` checklist before its numbers enter the manuscript.
4. **Placeholder-First Figures:** Do **NOT** render figures by default. In Stage 3, incorporate approved `/ms-figures` designs as structured `<!-- FIGURE-PLACEHOLDER: Fig. N -->` text blocks. Render final figures **only** when the user explicitly requests `--render-figures` (after Stage 5 passes).
5. **Unified Prose Standards (`scidedense` + `/sciwrite` + `/humanizer`):** Apply [writing_contract.md](../../shared/references/writing_contract.md) during all prose edits—honoring all 8 semantic/provenance locks, zero prose em/spaced-en dashes, archival `SUPPLEMENTARY*.md` Pass-2 protection, `*.template.md` `{{placeholder}}` preservation, and defect-anchored anti-churn.

---

## Causality-Ordered Pipeline

### Stage 0 — Discovery, Report Inventory & Mode Routing
1. Locate the manuscript bundle (`draft.md` or `*.template.md`, `SUPPLEMENTARY*.md`, `REFERENCES*.md`, `SHELVED_RESULTS.md` or legacy `CUT_FINDINGS.md`, `numbers.json`, `COVER_LETTER.md`, `verify_*.py`) and `<manuscript_dir>/manuscript_reports/`.
2. Run `report_tools.py inventory` and `report_tools.py preflight` (with active venue hard caps):
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" inventory \
  --reports-dir "<manuscript_dir>/manuscript_reports" \
  --manuscript "<draft_path>" [--manuscript "<supp_path>" ...]
python3 "<plugin_dir>/shared/scripts/report_tools.py" preflight \
  --draft "<draft_path>" [--supp "<supp_path>" ...] [--refs "<refs_path>"] \
  [--max-main-words <N>] [--max-abstract-words <N>] [--max-legend-words <N>] \
  [--spelling <auto|uk|us>]
```
3. **Zero-Report Fast Path (`polish-only` mode):**
   - If `report_count == 0` (or the user asks strictly for prose polish):
     - Confirm with the user: target files, active spelling/venue caps, whether high-density Results stats (if flagged in `STYLE_DIAGNOSTICS`) should be polished in-place only (`--strict-no-numeric-change`) or also offloaded losslessly to Supplement (`scidedense` Rule 2).
     - Take a pre-edit `snapshot`, then jump directly to **Stage 4** (full Main Body polish following `writing_contract.md`) and **Stage 5** (`audit-diff --strict-no-numeric-change` unless Supplement offloads were approved + fresh diff-auditor subagent). Skip `archive-round`.
4. **Report Synthesis Mode (`>= 1` report present):**
   - Read every report in `manuscript_reports/`. Respect every `approved` / `rejected` status the user already marked in the Markdown cards.
   - Flag any **stale reports** (where `manuscript_sha256` drifted since generation) and verify affected targets against current text.
   - Build `manuscript_reports/SYNTHESIS_PLAN.md` containing:
     1. **Conflict Resolution Table:** Explicitly resolve every conflict detected by `inventory` or noticed across reports using scientific causality:
        - `SCR-*` vs. `CUT-*` -> Run verification check first (Stage 1), then decide cut vs. keep at Gate 2;
        - `CUT-*` vs. `LIT-*` / `EXP-*` / `RES-*` / `FIG-*` -> Recommend clear winner with rationale and let the user override at Gate 1;
        - `STR-*` Option A vs. Option B -> Recommend one clearly and ask the user to confirm.
     2. **Ordered Execution Plan:** Map every proposed/approved `Rec-ID` into Stages 1–5 (plus note `render_figures: OFF` unless `--render-figures` was explicitly requested).
     3. **Compute & Cap Budget:** List all Stage 1 scripts/experiments to execute, estimated runtimes, and active venue hard caps / spelling variety / citation renumbering policy.

### Gate 1 — User Approval & Pre-Edit Safety Snapshot
Present a concise summary of `SYNTHESIS_PLAN.md` (linking the file, highlighting conflicts, major rewrites/cuts, and Stage 1 compute) and **wait for user approval**.

Immediately after approval, create a SHA-256-verified pre-edit snapshot of every file that may be touched (including `SHELVED_RESULTS.md` even if not yet created):
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" snapshot \
  --files "<draft_path>" ["<supp_path>" ...] ["<refs_path>"] "<manuscript_dir>/SHELVED_RESULTS.md" \
  --out "<manuscript_dir>/manuscript_reports/backups/<YYYYMMDD_HHMMSS>"
```
Record the printed rollback command for the final report.

---

### Stage 1 — Science First (Verification, Rescues & New Analyses)
*(Skip straight to Stage 2 if zero computational/experimental items were approved.)*

1. Execute approved compute cards strictly in causality order:
   1. **`/ms-scrutinize` (`SCR-*`):** Fix verified code bugs and run falsificationist verification & sensitivity checks first (so bad findings don't propagate).
   2. **`/ms-rescue` (`RES-*`):** Run approved `rescue_candidate` analyses.
   3. **`/ms-expand` (`EXP-*`) & `/ms-novelty` (`novelty_analysis`):** Run approved new strengthening analyses.
2. Enforce strict compute hygiene on every script: one focused question per script, falsificationist framing (never tune to "confirm"), explicit in-code assertions (optimizer bounds, physical validity, `None` lookups), log raw inputs, exact denominators, all tested subgroups, and negative controls.
3. **Mandatory Adversarial Diagnostics Gate:** Before updating `numbers.json` or writing any new result into the draft, invoke a **fresh read-only subagent** (`invoke_subagent`, TypeName `research`, Role `Adversarial Compute Auditor`) to audit every newly produced script and output against the 8-point `/ms-scrutinize` checklist. Downgrade or flag any failing claim.
4. Write `manuscript_reports/EXPERIMENT_LOG.md` documenting each executed `Rec-ID`, script path, exact raw/rounded metrics, units/denominators, statistical test, falsification outcome (`CONFIRMED` / `PARTIAL_OR_NARROWED` / `FALSIFIED` / `NULL`), and adversarial audit verdict.
5. **Gate 2 (Mandatory whenever Stage 1 ran experiments):** Summarize `EXPERIMENT_LOG.md` to the user and confirm how verified, narrowed, falsified, or new findings should be placed (Main Results vs. Supplement vs. `SHELVED_RESULTS.md`) before touching manuscript prose.

---

### Stage 2 — Scope Pruning & Archiving (`SHELVED_RESULTS.md`)
*(Execute before structural/prose edits so you never waste effort rewriting cut text.)*

1. For every approved substantive cut (`LENGTH_LIMIT`, `OFF_STORY`, `DENSITY_OVERLOAD`, `REVIEWER_RESERVE`, `LOW_POWER_OR_UNRELIABLE`—never silently cutting a `MUST_RECONCILE_OR_QUALIFY` valid contradicting control without narrowing the retained claim!):
   - Append the **verbatim** cut content into `<manuscript_dir>/SHELVED_RESULTS.md` (or existing `CUT_FINDINGS.md` if migrating in place) using the structured metadata header in [report_contract.md](../../shared/references/report_contract.md) §4.
   - Remove the cut passage from the manuscript and apply its 4-point ripple adjustments (move sole first-use acronym expansions, adjust downstream Abstract/Discussion mentions, update display anchors).
2. For approved pure-prose `GENERAL_BLOAT` (verified zero unique empirical findings or numbers): delete cleanly without cluttering `SHELVED_RESULTS.md`.
3. For approved `remove_orphaned_reference` items: verify `0` remaining in-text citations across Main Text, Legends, Methods, and shared-bib Supplement before deleting each reference entry.

---

### Stage 3 — Structure, Literature, Results & Figure Placeholders
Apply all approved substantive and structural changes in clean logical order:
1. **Macro-Structure & Moves (`STR-*`):** Reorder/merge/split sections, execute Main ↔ Supplement relocations (updating Supplement Guide/TOC and enforcing Transfer Precision Matching so 3-decimal Main numbers never break 4-decimal SI equations), and upgrade Title, declarative Results subheadings, and Figure Titles per [section_guidelines.md](../../shared/references/section_guidelines.md).
2. **Literature & Verified Citations (`LIT-*`, `CON-*`):** Insert only 4-level-verified citations, replace secondary "telephone-game" citations with primary sources, and apply approved truthful novelty reframings.
3. **Integrate Verified/Rescued/New Results (`SCR-*`, `RES-*`, `EXP-*`, `CON-*`):** Write Gate-2-approved findings from `EXPERIMENT_LOG.md` and approved `IC-*` numerical reconciliations directly from locked exact values/units/denominators (keeping `{{placeholder}}` tokens intact on `*.template.md`).
4. **Embed Structured Figure Placeholders (`FIG-*`):** Insert or update approved `<!-- FIGURE-PLACEHOLDER: Fig. N | status: pending-render -->` blocks (bold title, panel-by-panel encodings, data/script sources, draft legend within venue cap) and align all in-text `Fig. Na` callouts—**without rendering images**.

---

### Stage 4 — Unified Density, Clarity & Voice Pass (`scidedense` + `/sciwrite` + `/humanizer`)
Load [writing_contract.md](../../shared/references/writing_contract.md) (plus installed `/sciwrite` and `/humanizer` `SKILL.md` files if present) and revise edited/new sections (or full Main Body in zero-report polish mode) via surgical `edit_file` calls:
1. **Statistical Density (`scidedense` Rule 1–3):** On genuinely crowded Results paragraphs (or approved density targets), keep Rule-1 primary effects/CIs/denominators/controls in Main and route Rule-2 secondary sweeps/ablation grids to Supplement with exact pointers—stopping as soon as the paragraph reads clearly (never chasing `nums/sent` or `% <=20w` quotas or creating staccato prose).
2. **Clarity & Precision (`/sciwrite`):** Cut dead-weight clutter, revive smothered verbs, untangle buried predicates and `>60w` walls, vary sentence length naturally (`15–35w` mix), enforce Banana Rule terminology consistency and acronym definitions, strip leaked internal pipeline IDs, and ensure Abstract/Intro/Discussion hit their structural moves.
3. **Natural Scientific Voice (`/humanizer` with Scientific-Register Overrides):** Remove `0`-tolerance prose em dashes (`—`) and spaced en dashes (` – `), strip AI staging, forced triads, overused AI words, inflated significance, shallow `-ing` appendages, draft-archaeology residue, and brochure closers—while strictly obeying all 8 Semantic, Calibration & Provenance Locks and **never running stylistic humanizer sweeps on archival `SUPPLEMENTARY*.md`**.

---

### Stage 5 — Final Verification, Renumbering & Round Archiving
1. **Sequential Renumbering (if citations or Supplementary Notes changed and renumbering was approved at Gate 1):**
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" renumber \
  --draft "<draft_path>" [--supp "<supp_path>" ...] [--refs "<refs_path>"] \
  [--citations] [--supp-notes]
```
2. **Deterministic Diff Audit (`report_tools.py audit-diff`) + Local Verifiers:**
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" audit-diff \
  --before "<backup_dir>" --shelved "<manuscript_dir>/SHELVED_RESULTS.md" \
  [--supp "<supp_path>" ...] [--refs "<refs_path>"] \
  [--max-main-words <N>] [--max-abstract-words <N>] [--max-legend-words <N>] \
  [--spelling <auto|uk|us>] [--strict-no-numeric-change]
```
Also run any project-local `verify_*.py` (on `*.template.md`, remind the user to rebuild via `build.py` before running rendered-only verifiers live).
3. **Fresh-Context Adversarial Diff Review (Mandatory):** Invoke a **fresh read-only subagent** (`invoke_subagent`, TypeName `research`, Role `Synthesis Diff & Integrity Auditor`) with the pre-edit snapshot paths, edited files, `SYNTHESIS_PLAN.md`, `EXPERIMENT_LOG.md`, and `audit-diff` output to check:
   - Every approved `Rec-ID` was implemented faithfully (and rejected ones untouched);
   - Every added/removed/changed number traces either to `EXPERIMENT_LOG.md`, an approved `IC-*` fix, or `SHELVED_RESULTS.md`;
   - All 8 Semantic, Calibration & Provenance Locks (`writing_contract.md` §5) hold;
   - Zero prose em/spaced-en dashes, zero AI staging/puffery, zero archival-Supplement Pass-2 regressions, and clean human cadence.
4. Fix any `BLOCKER` or `MAJOR` audit finding and re-verify (max **2 rounds**).
5. Write `manuscript_reports/IMPLEMENTATION_LOG.md` mapping every `Rec-ID` across all ingested reports to `IMPLEMENTED`, `REJECTED`, `DEFERRED`, or `BLOCKED` with 1-line proof.
6. **Archive Completed Round (Report Synthesis Mode only):** Move the processed round's reports and logs into `manuscript_reports/history/` so the next revision cycle starts clean (never deleting `backups/`):
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" archive-round \
  --reports-dir "<manuscript_dir>/manuscript_reports"
```

---

### Optional Final Stage — Explicit Figure Rendering (`--render-figures` ONLY)
Run **ONLY** if the user explicitly requested figure rendering at the end (after Stage 5 is completely green):
1. Follow `/ms-figures` **Mode 2 (`render`)** (`skills/ms-figures/SKILL.md`) for every finalized `<!-- FIGURE-PLACEHOLDER: Fig. N -->` block: code-driven quantitative plots with clipping/`None`/Source-Data assertions (`PDF`/`SVG` + `300+ DPI PNG`), clean vector schematics, and mandatory visual inspection of every rendered PNG via `read_file`.
2. Swap each rendered `<!-- FIGURE-PLACEHOLDER: Fig. N -->` block in the manuscript for the verified `![Fig. N](...)` image link and finalized legend.
3. Re-run `report_tools.py audit-diff` and confirm `PLACEHOLDER_STATUS` shows `0` unrendered placeholders for rendered figures.

---

## Final Closeout Report Format
Deliver a concise summary containing:
1. **Mode & Executed Scope:** Reports synthesized (and archived history path) OR zero-report polish-only mode.
2. **Science & Experiments Summary:** Headline outcomes from `EXPERIMENT_LOG.md` (if Stage 1 ran).
3. **Key Manuscript Changes:** Cuts shelved to `SHELVED_RESULTS.md` (+ pure bloat deleted + orphaned refs removed), structural/literature updates, figure placeholders embedded/updated, and prose/density highlights.
4. **Verification Verdict:** `audit-diff` (`HARD_INVARIANTS`, numeric diff accounting, `STYLE_DIAGNOSTICS`), local `verify_*.py`, fresh diff-auditor verdict, and clickable links to `IMPLEMENTATION_LOG.md` and `SHELVED_RESULTS.md`.
5. **Pending Figure Placeholders & Rollback:** List of `<!-- FIGURE-PLACEHOLDER -->` blocks ready for `/ms-figures render` when finalized, plus the persistent backup path and exact `report_tools.py restore` rollback command.
