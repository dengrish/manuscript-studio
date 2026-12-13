---
name: ms-synthesize
description: >-
  Single executing synthesizer and manuscript editor for Markdown scientific
  manuscripts and accompanying computational tools. Ingests any subset of
  reports from manuscript_reports/, resolves cross-report conflicts, executes
  approved tool fixes and verification/rescue/new experiments under adversarial
  diagnostics, shelves cuts to SHELVED_RESULTS.md, applies structural,
  literature, tool-alignment, and peer-review revisions, embeds figure text
  placeholders (deferring figure rendering unless --render-figures is explicitly
  requested), revises prose following lossless density (scidedense) + /sciwrite
  + /humanizer (or skips Stage 4 polish/renumbering under --skip-polish for an
  intermediate Wave-1 synthesis pass before /ms-review --wave 2), and
  independently audits its own diff. With 0 reports present, runs a clean
  density-aware /sciwrite + /humanizer polish pass.
---

# `/ms-synthesize` — Report Synthesizer, Experiment Runner & Manuscript Editor

The primary executing skill in `manuscript-studio`: runs approved tool fixes and experiments, updates `SHELVED_RESULTS.md`, embeds figure placeholders, aligns accompanying tool repositories, and edits manuscript files (with standalone `/ms-figures render` as the sole explicit end-of-pipeline rendering exception). Synthesizes any subset of reports in `manuscript_reports/` in strict **causality order**—or, when zero reports exist, performs a clean density-aware `/sciwrite` + `/humanizer` writing pass.

*(Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md` so symlinks in `~/.claude/skills/` or `~/.codex/skills/` reach `<plugin_dir>/shared/...`; see `report_contract.md` §0 for Antigravity, Claude Code, and Codex tool mappings.)*

Read [report_contract.md](../../shared/references/report_contract.md), [manuscript_format.md](../../shared/references/manuscript_format.md), [writing_contract.md](../../shared/references/writing_contract.md), [section_guidelines.md](../../shared/references/section_guidelines.md), and [venue_guides.md](../../shared/references/venue_guides.md) before editing.

## Non-Negotiable Guardrails

1. **Write-Lock & Pre-Edit Safety Snapshot:** Before doing ANY work or editing/creating any manuscript, supplement, references, `SHELVED_RESULTS.md` (or legacy `CUT_FINDINGS.md`), `numbers.json`, companion doc, analysis script, or tool-repo file, verify manuscript edits are enabled (`report_tools.py config check --action manuscript --reports-dir "<run_dir>"`, automatically inheriting root `<manuscript_dir>/manuscript_reports/studio_config.json`, or pass `"<manuscript_dir>/manuscript_reports"` before a run folder exists—if exit code != 0, **STOP IMMEDIATELY** without creating a run folder or modifying any file!). Then check `git status` / branch state (when patching a separate tool repo, verify it is on a clean writable branch or confirm with the user at Gate 1) and run `report_tools.py snapshot` across **every** file that may be modified OR newly created (e.g., `CITATION.cff`, new unit tests, tutorials) so `report_tools.py restore` rolls back cleanly.
2. **Causality Order & Human Gates:** Always run compute/experiments *before* structural/prose edits (Stage 1 -> Gate 2 -> Stages 2–5). Never run heavy compute or edit live manuscript files before **Gate 1** approval (unless the user explicitly requested `--autonomous`, in which case honor all user-marked `rejected` cards, auto-approve only non-destructive `Quick Win`/`Medium` compute and `Option A` edits, defer `Major >1 day` compute, `Option B` `full_rearchitecture`, and dirty tool-repo patches to `DEFERRED_BACKLOG.md`, and route any `FALSIFIED` Gate-2 outcome strictly to claim narrowing or `SHELVED_RESULTS.md`).
3. **Adversarial Diagnostics Before Prose:** Every new, verified, or rescued computation in Stage 1 MUST pass an independent read-only audit against the 9-point `/ms-scrutinize` checklist (including Axis 9 anti-false-falsification checks) before its numbers enter the manuscript.
4. **Placeholder-First Figures:** Do **NOT** render figures by default. In Stage 3, incorporate approved `/ms-figures` designs as structured `<!-- FIGURE-PLACEHOLDER: Fig. N -->` text blocks. Render final figures **only** when the user explicitly requests `--render-figures` (executed in Stage 5 Step 3 after prose, analyses, and renumbering pass Steps 1–2, and before Step 4's diff audit).
5. **Unified Prose Standards (`scidedense` + `/sciwrite` + `/humanizer`):** Apply [writing_contract.md](../../shared/references/writing_contract.md) during all prose edits—honoring all 8 semantic/provenance locks, zero prose em/spaced-en dashes, the **stylistic humanizer ban on archival Supplements**, `*.template.md` `{{placeholder}}` preservation, and defect-anchored anti-churn.

---

## Causality-Ordered Pipeline

### Stage 0 — Write-Lock Check, Discovery, Report Inventory & Mode Routing
1. Locate the manuscript bundle (`draft.md` or `*.template.md`, `SUPPLEMENTARY*.md`, `REFERENCES*.md`, `SHELVED_RESULTS.md` or legacy `CUT_FINDINGS.md`, `numbers.json`, `COVER_LETTER*.md`, `REPORTING_SUMMARY*.md`, `FIGURE_SPEC.md`, `RESPONSE_TO_REVIEWERS*.md`, `verify_*.py`) and resolve the target reports directory `<run_dir>` (without creating any new folder yet):
   - Use `<run_dir>` passed by `/ms-studio` or explicitly specified by the user (`--reports-dir <run_dir>`);
   - Otherwise inspect `<manuscript_dir>/manuscript_reports/`: if timestamped `<YYYY-MM-DD_HHMMSS>_<agent>_<model>` run folders contain active reports, target the latest one (if multiple active run folders from different agents/models exist, run `report_tools.py compare-runs --reports-root "<manuscript_dir>/manuscript_reports" --active-only` to summarize cross-model consensus without mixing archived prior runs and ask the user which run folder(s) to synthesize); if reports sit directly in legacy flat `<manuscript_dir>/manuscript_reports/`, use that directory; if zero reports exist anywhere (polish-only mode), pass `<manuscript_dir>/manuscript_reports` to Step 2's write-lock check first and initialize a labeled `<run_dir>` via `init-run` ONLY after Step 2 passes.
2. **Enforce Manuscript Write Lock FIRST** (automatically inherits root `<manuscript_dir>/manuscript_reports/studio_config.json`):
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" config check \
  --action manuscript --reports-dir "<run_dir>"
```
   - If this exits non-zero (`LOCKED`), **STOP IMMEDIATELY**—do not create a run folder, build `SYNTHESIS_PLAN.md`, run compute, or modify any file; show the lock output and re-enable command to the user.
3. Run `report_tools.py inventory` and `report_tools.py preflight` (with active venue hard caps):
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" inventory \
  --reports-dir "<run_dir>" \
  --manuscript "<draft_path>" [--manuscript "<supp_path>" ...] [--manuscript "<refs_path>"]
python3 "<plugin_dir>/shared/scripts/report_tools.py" preflight \
  --draft "<draft_path>" [--supp "<supp_path>" ...] [--refs "<refs_path>"] \
  [--numbers "<numbers_json>"] \
  [--max-main-words <N>] [--max-abstract-words <N>] [--max-legend-words <N>] \
  [--max-ed-legend-words <N>] [--spelling <auto|uk|us>] [--allow-spelling "<term>"]
```
   - **Template-first check:** If `preflight` reports `detected_template_sources` (a sibling `*.template.md` compiled by `build.py`), confirm at Gate 1 that edits target the `*.template.md` source rather than the build-generated `.md` so `build.py` never overwrites your work.
4. **Zero-Report Fast Path (`polish-only` mode):**
   - If `report_count == 0` AND `polish_only_eligible` is `true` (no un-targeted child `<run_dir>` subfolders with active reports, or the user explicitly asks strictly for prose polish):
     - Confirm target files, active spelling/venue caps, and whether high-density Results stats (if flagged in `STYLE_DIAGNOSTICS`) should be polished in-place only (`--strict-no-numeric-change`) or also offloaded losslessly to Supplement (`scidedense` Rule 2).
     - Initialize a labeled `<run_dir>` via `python3 "<plugin_dir>/shared/scripts/report_tools.py" init-run --reports-root "<manuscript_dir>/manuscript_reports" --agent "<antigravity|claude|codex>" --model "<active_model_id>" --label polish` (if not already inside a run folder), take a pre-edit `snapshot` into `<run_dir>/backups/`, then jump directly to **Stage 4** (full Main Body polish following `writing_contract.md`) and **Stage 5** (`audit-diff --strict-no-numeric-change` unless Supplement offloads were approved + fresh diff-auditor subagent comparing edited files against the pre-edit snapshot and `writing_contract.md`). Do **not** write an unarchived `IMPLEMENTATION_LOG.md` or run `archive-round` in polish-only mode.
5. **Report Synthesis Mode (`>= 1` report present):**
   - **Zero-Active-Card Routing (`totals.proposed + totals.approved == 0`):** Handle all cases cleanly before building `SYNTHESIS_PLAN.md`:
     1. **Wave-1 `--skip-polish` (`0` active cards):** Skip `SYNTHESIS_PLAN.md`, snapshot, and edits; if `totals.rejected > 0`, write `<run_dir>/IMPLEMENTATION_LOG.md`, record rejections in root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md` (`SETTLED_DECISIONS`), and archive via `archive-round --reports-dir "<run_dir>" --label wave1` (if `totals.rejected == 0`, leave the clean Wave-1 reports active or archive `--label wave1`), then recommend `/ms-review --wave 2`.
     2. **True Convergence or Pre-Marked All-Rejected Exit (not resuming deferred `--skip-polish` edits, and `--render-figures` not requested with pending placeholders):** Skip `SYNTHESIS_PLAN.md`, snapshot, and edits; if `totals.rejected == 0`, archive via `report_tools.py archive-round --reports-dir "<run_dir>" --label converged` and deliver a **Submission / Render Readiness Verdict** (citing `PLACEHOLDER_STATUS` and `[AUTHOR TO INSERT]` warnings); if `totals.rejected > 0`, write `<run_dir>/IMPLEMENTATION_LOG.md`, update root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md` (`SETTLED_DECISIONS`), and archive via `archive-round --reports-dir "<run_dir>" --label rejected`.
     3. **Deferred `--skip-polish` Completion or Render-Only (`--render-figures` with pending placeholders):** Skip `SYNTHESIS_PLAN.md` and Stages 1–3; confirm once with the user before snapshotting/editing (or proceed automatically under `--autonomous`; if declined, exit via Sub-case 2 above). Once confirmed, take a fresh pre-edit `snapshot` and execute deferred Stage 4 polish + Stage 5 Step 1 `renumber` (if resuming `--skip-polish`), Step 2 `audit-diff --strict-crossrefs` (with `--strict-no-numeric-change` only when no new numbers entered and no Rule-2 numeric offloads were applied), optional Step 3 `--render-figures`, Step 4 fresh diff/visual audit, `IMPLEMENTATION_LOG.md`, and `archive-round --label wave2` (or `--label rendered`).
   - **Staged Wave-1 Pass (`--skip-polish`):** When invoked with `--skip-polish` (typically after `/ms-review --wave 1` and before `/ms-review --wave 2`), run Gate 1, Stage 1 compute/tool fixes + Gate 2, Stage 2 (if any cuts), Stage 3 substantive edits, and Stage 5 `audit-diff` + diff audit + `archive-round --label wave1`—while **skipping Stage 4 full prose polish, Stage 5 Step 1 sequential renumbering, and `--render-figures`** so polishing and renumbering happen once after Wave 2. If `<run_dir>` contains **only Wave-1 reports** (zero `02`/`03`/`05`/`07` reports) and the user did not specify `--skip-polish`, ask at Gate 1 whether to run in `--skip-polish` mode before `/ms-review --wave 2` or run the full polish pass now.
   - Read every report in `<run_dir>` (plus root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md` and legacy `<run_dir>/DEFERRED_BACKLOG.md` if present). Respect every `approved` / `rejected` status the user already marked in the Markdown cards.
   - Flag any **stale** (`manuscript_sha256` drift, or `tool_git_head` drift on `10_tool_audit.md`) or **`[INVALID]`** reports and verify affected targets against current files.
   - Build `<run_dir>/SYNTHESIS_PLAN.md` containing:
     1. **Conflict Resolution Table:** Explicitly resolve every conflict detected by `inventory` or noticed across reports using scientific causality:
        - `SCR-*` / `TOOL-*` vs. `CUT-*` -> Run verification check or tool-bug check first (Stage 1), then decide cut vs. keep at Gate 2;
        - `CUT-*` vs. `LIT-*` / `EXP-*` / `RES-*` / `FIG-*` / `REV-*` / `CON-*` / `TOOL-*` / `OPEN-*` -> Recommend a clear winner with rationale and let the user override at Gate 1;
        - `STR-*` Option A vs. Option B -> Recommend one clearly and ask the user to confirm.
     2. **Ordered Execution Plan:** Map every proposed/approved `Rec-ID` across Stages 1–5 (including `REV-*`, `TOOL-*`, `OPEN-*`, and any `adjacent_insight` cards routed by action type to Stage 1 compute, Stage 2 prune, Stage 3 structure/tool/figures, or Stage 4 prose; noting `render_figures: OFF` unless `--render-figures` was explicitly requested).
     3. **Compute, Snapshot & Cap Budget:** List all Stage 1 scripts/experiments and any tool source files to patch, every file to include in the Gate-1 snapshot (`draft`, supplements, refs, active shelved archive—`SHELVED_RESULTS.md` or legacy `CUT_FINDINGS.md`, `numbers.json`, companion docs, and modified scripts/tool files), active venue hard caps, locked spelling variety, and sequential renumbering policy (default transactional renumbering of numbered citations, Supplementary Notes, and Supplementary Tables via `report_tools.py renumber`—pass `--no-supp-tables`/`--no-supp-notes` to keep archival workbook numbers frozen—plus explicit `edit_file` updates verified read-only by `preflight` for any shifted main/Extended Data figures or main tables).

### Gate 1 — User Approval & Pre-Edit Safety Snapshot
Present a concise summary of `SYNTHESIS_PLAN.md` (linking the file, highlighting conflicts, template-source selection, major rewrites/cuts, and Stage 1 compute) and **wait for user approval**.
- **If the user rejects/defers all proposed cards interactively at Gate 1:** When **not** completing deferred `--skip-polish` edits (and no `--render-figures` work was approved), skip snapshot and manuscript edits—write `<run_dir>/IMPLEMENTATION_LOG.md`, record rejections/deferrals in root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md`, and archive via `archive-round --label wave1` (if `--skip-polish`) or `--label rejected`.
- **If resuming deferred `--skip-polish` edits with `0` approved Wave-2 cards:** After user confirmation (or automatically under `--autonomous`), take a fresh `snapshot`, skip Stages 1–3, and run Stage 4 polish + Stage 5 Step 1 `renumber` + Step 2 `audit-diff --strict-crossrefs` (passing `--strict-no-numeric-change` unless Rule-2 numeric offloads were applied) + optional Step 3 `--render-figures` + Step 4 fresh diff audit + `IMPLEMENTATION_LOG.md` + `archive-round --label wave2`.

Immediately after approval, create a SHA-256-verified pre-edit snapshot of **every** file that may be modified OR newly created (use the active archive path—`CUT_FINDINGS.md` if migrating in place, else `SHELVED_RESULTS.md`; include existing/new tool source, docs, `CITATION.cff`, and test files if patching a tool repo):
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" snapshot \
  --files "<draft_path>" ["<supp_path>" ...] ["<refs_path>"] "<shelved_path>" \
  ["<numbers_json>"] ["<cover_letter>"] ["<reporting_summary>"] ["<figure_spec>"] ["<response_to_reviewers>"] \
  ["<scripts_or_tool_files_to_edit_or_create>" ...] \
  --out "<run_dir>/backups/<YYYYMMDD_HHMMSS>"
```
Record the printed rollback command for the final closeout report.

---

### Stage 1 — Science First (Verification, Rescues & New Analyses)
*(Skip straight to Stage 2 if zero computational/experimental items were approved.)*

1. Execute approved compute and result-affecting tool cards strictly in causality order:
   1. **`/ms-tool` (`TOOL-*` result-affecting `tool_bug` / `default_param_drift`):** Fix verified tool bugs that affect reported numbers/benchmarks FIRST and re-run the affected evaluations (confirming unit tests pass).
   2. **`/ms-scrutinize` (`SCR-*`):** Fix verified analysis bugs, run falsificationist verification & sensitivity checks, and run approved `false_falsification_check` re-tests (to confirm whether previously downgraded/shelved results were falsely falsified).
   3. **`/ms-rescue` (`RES-*`):** Run approved `rescue_candidate` analyses.
   4. **`/ms-expand` (`EXP-*`), `/ms-novelty` (`LIT-*` `novelty_analysis`), `/ms-peer-review` (`REV-*` `rebuttal_experiment` / `major_revision_blocker`), and any compute-bearing `/ms-open` (`OPEN-*`) cards:** Run approved new analyses and reviewer-requested experiments.
2. Enforce strict compute hygiene on every script: one focused question per script, isolate heavy experiments to **one experiment per subagent** and chunk long generated scripts (`<=100` lines per write) to prevent stream EOF/timeouts, falsificationist framing (never tune to "confirm"), explicit in-code assertions (optimizer bounds, physical validity, `None` lookups), log raw inputs, exact denominators, all tested subgroups, and negative controls.
3. **Mandatory Adversarial Diagnostics Gate:** Before updating `numbers.json` or writing any new result into the draft, invoke a **fresh read-only subagent** (`invoke_subagent`, TypeName `research`, Role `Adversarial Compute Auditor`) to audit every newly produced script and output against the 9-point `/ms-scrutinize` checklist (including Axis 9 anti-false-falsification checks). Downgrade or flag any failing claim.
4. Write `<run_dir>/EXPERIMENT_LOG.md` documenting each executed `Rec-ID`, script path, exact raw/rounded metrics, units/denominators, statistical test, falsification outcome (`CONFIRMED` / `PARTIAL_OR_NARROWED` / `FALSIFIED` / `NULL`), and adversarial audit verdict.
5. **Gate 2 (Mandatory whenever Stage 1 ran experiments, unless `--autonomous`):** Summarize `EXPERIMENT_LOG.md` to the user and confirm how verified, narrowed, falsified, or new findings should be placed (Main Results vs. Supplement vs. `SHELVED_RESULTS.md`) before touching manuscript prose (under `--autonomous`, apply the Guardrail #2 policy—strictly narrowing/shelving `FALSIFIED` claims—and log the decision). Record Gate-2 placement decisions explicitly in `EXPERIMENT_LOG.md` (they supersede `SYNTHESIS_PLAN.md` wherever outcomes differed).

---

### Stage 2 — Scope Pruning & Archiving (`SHELVED_RESULTS.md`)
*(Execute before structural/prose edits so you never waste effort rewriting cut text.)*

1. For every approved substantive cut (`LENGTH_LIMIT`, `OFF_STORY`, `DENSITY_OVERLOAD`—excluding `DENSITY_OVERLOAD` Main → Supplement/Display offloads executed in Stages 3–4—`REVIEWER_RESERVE`, `LOW_POWER_OR_UNRELIABLE`, or `GENERAL_BLOAT` marked to archive for reusable framing/citations—never silently cutting a `MUST_RECONCILE_OR_QUALIFY` valid contradicting control without narrowing the retained claim!):
   - Append the **verbatim** cut content into the active archive (`<manuscript_dir>/SHELVED_RESULTS.md`, or existing `CUT_FINDINGS.md` if migrating in place) using the structured metadata header in [report_contract.md](../../shared/references/report_contract.md) §4.
   - Remove the cut passage from the manuscript and apply its 4-point ripple adjustments (move sole first-use acronym expansions, adjust downstream Abstract/Discussion mentions, update display anchors).
2. For approved pure-prose `GENERAL_BLOAT` (verified zero unique empirical findings, numbers, or reusable citations): delete cleanly without cluttering `SHELVED_RESULTS.md`.
3. For approved `remove_orphaned_reference` items: verify `0` remaining in-text citations across Main Text, Legends, Methods, and shared-bib Supplement before deleting each reference entry.

---

### Stage 3 — Structure, Literature, Results, Peer-Review & Figure Placeholders
Apply all approved substantive and structural changes in clean logical order:
1. **Macro-Structure & Moves (`STR-*`):** Reorder/merge/split sections, execute Main ↔ Supplement relocations (updating Supplement Guide/TOC and enforcing Transfer Precision Matching so 3-decimal Main numbers never break 4-decimal SI equations), and upgrade Title, declarative Results subheadings, and Figure Titles per [section_guidelines.md](../../shared/references/section_guidelines.md).
2. **Literature & Verified Citations (`LIT-*`, `CON-*`):** Insert only 4-level-verified citations, replace secondary "telephone-game" citations with primary sources, and apply approved truthful novelty reframings.
3. **Integrate Verified/Rescued/New Results, Tool Alignment, Open-Review Reframings & Peer-Review Revisions (`SCR-*`, `RES-*`, `EXP-*`, `CON-*`, `REV-*`, `TOOL-*`, `OPEN-*`):**
   - Write Gate-2-approved findings from `EXPERIMENT_LOG.md` and approved internal-contradiction reconciliations (`[CON-*]` cards referencing `IC-*` rows) directly from locked exact values/units/denominators (keeping `{{placeholder}}` tokens intact on `*.template.md`).
   - Apply approved non-result-changing `TOOL-*` fixes (packaging, CLI docs/tutorials, tests, removing hardcoded local paths, `LICENSE`/`CITATION.cff`) and align Methods defaults, CLI usage examples, scaling claims, and `Code Availability` in the manuscript with the released tool.
   - Apply approved `REV-*` actions: pull `r1_reserve_match` items from `SHELVED_RESULTS.md` if approved for pre-submission inclusion, address `desk_reject_risk` / `minor_reviewer_concern` / `rebuttal_edit` items, and (in External Rebuttal Mode) draft or update `RESPONSE_TO_REVIEWERS.md` covering `rebuttal_clarification` and `rebuttal_pushback` points.
4. **Embed Structured Figure Placeholders (`FIG-*`) & Sync Companions:** Insert or update approved `<!-- FIGURE-PLACEHOLDER: Fig. N | status: pending-render -->` blocks (bold title, panel-by-panel encodings, data/script sources, draft legend within venue cap) and align all in-text `Fig. Na` callouts—**without rendering images**. Prefer surgical `edit_file` hunks (or `<=8–10 KB` chunked writes) over monolithic full-file rewrites on large drafts/Supplements, and keep `COVER_LETTER*.md`, `REPORTING_SUMMARY*.md`, and `FIGURE_SPEC.md` synced with any shifted titles, headline numbers, or table/figure counts.

---

### Stage 4 — Unified Density, Clarity & Voice Pass (`scidedense` + `/sciwrite` + `/humanizer`)
*(Skipped under `--skip-polish` so Wave-2 structural/pruning edits are not prematurely polished; still keep Stage 3 new text clear and free of em dashes or AI puffery.)*

Load [writing_contract.md](../../shared/references/writing_contract.md) §§2–5 (plus installed `/sciwrite` and `/humanizer` `SKILL.md` files if present) and revise edited/new Main-Body sections and placeholder titles/`Draft legend` text (or full Main Body in zero-report polish mode) via surgical `edit_file` calls—applying `scidedense` Rules 1–3, `/sciwrite` Passes 1–6, `/humanizer` voice cleanup with scientific-register overrides, all 8 Semantic/Calibration/Provenance Locks, and the archival Supplement stylistic-humanizer ban. Outside `--strict-no-numeric-change` / in-place-only polish, whenever Stage 1–3 additions push Main Body near/over its word cap or `STYLE_DIAGNOSTICS` shows high numeric density (`nums/sent >= 4.5` or Results sentences stacking `>= 10` numbers / `>= 3` parenthetical stats), apply `scidedense` Rule 2 to offload redundant secondary stats already verified verbatim in `SUPPLEMENTARY*.md`, Tables, or Figure legends (`audit-diff` `vanished=0`, never editing archival Supplements unapproved) rather than stripping narrative scaffolding around stacked numbers. On large manuscripts or multi-report passes, delegate Stage 4 polish (and, when needed, front- vs. back-half main-draft edits) to a fresh subagent rather than combining report ingestion, Stage 3 edits, and Stage 4 polish in one `>250K`-context worker (preventing stream EOFs).

---

### Stage 5 — Final Verification, Renumbering & Optional Figure Rendering
1. **Sequential Numbering Alignment (skip under `--skip-polish`; otherwise run if citations, figures, tables, or Supplementary Notes shifted and alignment was approved at Gate 1):**
   - **Numbered Citations, Supplementary Notes & Supplementary Tables:** Preview with `--dry-run`, then run deterministic transactional renumbering (runs citations + `--supp-notes` + `--supp-tables` by default, with fail-closed bijection/subsection guards and `EXTERNAL_SYNC_REQUIRED` workbook reminders; pass `--no-supp-tables` or `--no-supp-notes` to freeze external workbook IDs, `--no-reorder-sections` to rewrite labels without reordering blocks, `--no-supp-citations` when an author–year Supplement holds numeric brackets, or `--citations` for citations only):
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" renumber \
  --draft "<draft_path>" [--supp "<supp_path>" ...] [--refs "<refs_path>"] \
  --reports-dir "<run_dir>" [--no-supp-citations] [--no-reorder-sections] --dry-run
python3 "<plugin_dir>/shared/scripts/report_tools.py" renumber \
  --draft "<draft_path>" [--supp "<supp_path>" ...] [--refs "<refs_path>"] \
  --reports-dir "<run_dir>" [--no-supp-citations] [--no-reorder-sections]
```
   - **Main & Extended Data Figures / Main Tables (Collision-Safe Swap):** Inspect `HARD_INVARIANTS.sequential_order_issues` from `preflight` / `audit-diff` (read-only); when swapping IDs (e.g., `Fig. 3 <-> Fig. 4`), use temporary sentinels (`__FIG_TMP_3__`) or single-pass edits across `draft.md`, `SUPPLEMENTARY*.md`, and companions (`COVER_LETTER*.md`, `REPORTING_SUMMARY*.md`, `FIGURE_SPEC.md`) so numbers never collide, then re-verify zero missing anchors and zero out-of-order warnings in Step 2.
2. **Deterministic Diff Audit (`report_tools.py audit-diff`) + Local Verifiers:**
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" audit-diff \
  --before "<backup_dir>" --draft "<draft_path>" [--shelved "<shelved_path>"] \
  [--supp "<supp_path>" ...] [--refs "<refs_path>"] [--numbers "<numbers_json>"] \
  [--max-main-words <N>] [--max-abstract-words <N>] [--max-legend-words <N>] \
  [--max-ed-legend-words <N>] [--spelling <auto|uk|us>] [--allow-spelling "<term>"] \
  --strict-crossrefs [--strict-no-numeric-change]
```
Also run any project-local `verify_*.py` (on `*.template.md`, remind the user to rebuild via `build.py` before running rendered-only verifiers live), and if any `TOOL-*` edits modified the released computational tool, re-run the tool's unit/smoke tests to confirm they pass.
3. **Optional Final Figure Rendering (`--render-figures` ONLY when explicitly requested at Gate 1):**
   - Run **after** Steps 1–2 pass so final figure numbers and data are locked, and **before** Step 4's diff audit and Step 6's round archiving:
   - Follow [ms-figures](../ms-figures/SKILL.md) **Mode 2 (`render`)** for every finalized `<!-- FIGURE-PLACEHOLDER: Fig. N -->` block: code-driven quantitative plots with clipping/`None`/Source-Data assertions (`PDF`/`SVG` + `300+ DPI PNG`), clean vector schematics, and mandatory visual inspection of every rendered PNG via `read_file`.
   - Swap each rendered `<!-- FIGURE-PLACEHOLDER: Fig. N -->` block in the manuscript for the verified `![Fig. N](...)` image link and finalized legend, then re-run Step 2 (`audit-diff`).
4. **Fresh-Context Adversarial Diff Review (Mandatory):** Invoke a **fresh read-only subagent** (`invoke_subagent`, TypeName `self` with an explicit "Strictly read-only: do not modify any files" prompt whenever `--render-figures` generated PNGs needing visual inspection via `read_file`, else `research`, Role `Synthesis Diff & Integrity Auditor`) with the pre-edit snapshot paths, edited manuscript and tool files, `audit-diff` output, and (in Report Synthesis Mode) `SYNTHESIS_PLAN.md` + `EXPERIMENT_LOG.md` (explicitly noting that Gate-2 placements in `EXPERIMENT_LOG.md` supersede `SYNTHESIS_PLAN.md`):
   - In Report Synthesis Mode: confirm every approved `Rec-ID` (including `TOOL-*` code/doc/packaging patches) was implemented faithfully and rejected ones stayed untouched; confirm every added or `vanished` (`vanished_dropped_tokens`) manuscript number traces to `EXPERIMENT_LOG.md`, an approved `[CON-*]` fix, or `SHELVED_RESULTS.md`, and confirm any `still_present_dedup` (`count_reduced_dropped_tokens`) Main-Text Rule-2 numeric offloads remain verbatim in their cited `SUPPLEMENTARY*.md`, Table, or Figure pointer; confirm tool code defaults match edited Methods prose; spot-check that figure placeholder `Source:` paths/JSON keys exist on disk and that all manuscript, Supplement, and ledger/companion panel letters match each figure's declared panel list.
   - In both modes: verify all 8 Semantic, Calibration & Provenance Locks (`writing_contract.md` §5), zero prose em/spaced-en dashes, zero AI staging/puffery, zero stylistic humanizer regressions on archival Supplements, and clean finalized figure legends (if rendered).
5. Fix any `BLOCKER` or `MAJOR` audit finding and re-verify (max **2 rounds**).
6. **Log & Archive Completed Round (Report Synthesis Mode only):**
   - Write `<run_dir>/IMPLEMENTATION_LOG.md` mapping every `Rec-ID` across all ingested reports to `IMPLEMENTED`, `REJECTED`, `DEFERRED`, or `BLOCKED` with 1-line proof.
   - If any `DEFERRED` or `BLOCKED` items, `EXTERNAL_SYNC_REQUIRED` workbook reminders from `renumber`, pending pre-freeze figure placeholders, or settled architectural/rejection decisions remain, write/update root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md` using the 4-bucket schema in `report_contract.md` §1 (`INTENTIONALLY_DEFERRED_R1`, `PRE_FREEZE_RENDER_LOCK`, `AUTHOR_SIGNOFF_ONLY`, `SETTLED_DECISIONS`) so repeat runs converge cleanly without re-flagging resolved choices.
   - Move the completed round's reports and logs into `<run_dir>/history/` (never deleting `backups/` or `run_meta.json`, and pass `--keep-file DEFERRED_BACKLOG.md` when operating in a legacy flat `manuscript_reports/` directory):
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" archive-round \
  --reports-dir "<run_dir>" \
  [--label wave1] [--keep-file DEFERRED_BACKLOG.md]
```
   *(Pass `--label wave1` when archiving an intermediate `--skip-polish` Wave-1 pass so `/ms-review --wave 2` can easily identify its archived `IMPLEMENTATION_LOG.md` and `EXPERIMENT_LOG.md`.)*

---

## Final Closeout Report Format
Deliver a concise summary containing:
1. **Mode & Executed Scope:** Reports synthesized + exact archived history path (including archived `IMPLEMENTATION_LOG.md` link and `DEFERRED_BACKLOG.md` if present) OR zero-report polish-only mode.
2. **Science & Experiments Summary:** Headline outcomes from `EXPERIMENT_LOG.md` (if Stage 1 ran).
3. **Key Manuscript & Tool Changes:** Cuts shelved to `SHELVED_RESULTS.md` (+ pure bloat deleted + orphaned refs removed), structural/literature/peer-review updates, tool patches/packaging/Methods alignment (noting any separate tool repo with uncommitted changes to review/commit), figure placeholders embedded (or final rendered figures if `--render-figures`), and density/prose highlights.
4. **Verification Verdict:** `audit-diff` (`HARD_INVARIANTS`, numeric & `{{placeholder}}` diff accounting, word counts, `STYLE_DIAGNOSTICS`), local `verify_*.py`, tool unit/smoke test verdict (if `TOOL-*` ran), and fresh diff-auditor verdict.
5. **Next Step, Pending Figure Placeholders, Rollback & Optional Plugin Evolution:** If `--skip-polish` ran after Wave 1, explicitly recommend running **`/ms-review --wave 2`** on the updated manuscript next (inside `<run_dir>`, followed by a final full `/ms-synthesize`). Otherwise list any `<!-- FIGURE-PLACEHOLDER -->` blocks ready for `/ms-figures render` when finalized, any `EXTERNAL_SYNC_REQUIRED` workbook/script reminders from `renumber`, any `build.py` rebuild reminder on `*.template.md`, plus the persistent backup path and exact `report_tools.py restore` rollback command. Check `report_tools.py config check --action plugin --reports-dir "<run_dir>"`—only if plugin edits are enabled, optionally log real friction to `<run_dir>/skill_feedback/ms-synthesize.md` (per `report_contract.md` §5; never edit `<plugin_dir>` directly), list any `skill_feedback/*.md` files, and suggest running **`/ms-evolve`** as an optional follow-up.
