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
  older partial synthesis outside the deep review), and
  independently audits its own diff. With 0 reports present, runs a clean
  density-aware /sciwrite + /humanizer polish pass.
---

# `/ms-synthesize` — Report Synthesizer, Experiment Runner & Manuscript Editor

The primary executing skill in `manuscript-studio`: synthesizes any subset of reports in `manuscript_reports/` in **causality order** (tool fixes & compute → pruning → structure/edits/placeholders → prose polish → verification, with standalone `/ms-figures render` as the sole rendering exception)—or runs a density-aware `/sciwrite` + `/humanizer` polish pass when zero reports exist.

*(Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md`; see `report_contract.md` §0 for cross-agent tool mappings.)*

Read [report_contract.md](../../shared/references/report_contract.md), [manuscript_format.md](../../shared/references/manuscript_format.md), [writing_contract.md](../../shared/references/writing_contract.md), [section_guidelines.md](../../shared/references/section_guidelines.md), and [venue_guides.md](../../shared/references/venue_guides.md) before editing.

## Non-Negotiable Guardrails

1. **Write-Lock & Pre-Edit Safety Snapshot:** Enforce `report_tools.py config check --action manuscript --reports-dir "<run_dir>"` (Stage 0 Step 2; stop immediately if non-zero) before creating a run folder or modifying any file, check `git status` (confirming any dirty tool repo at Gate 1), and `snapshot` every modified or newly created file for clean `restore`.
2. **Causality Order & Human Gates:** Always run compute/experiments *before* structural/prose edits (Stage 1 -> Gate 2 -> Stages 2–5). Never run heavy compute or edit live manuscript files before **Gate 1** approval (unless the user explicitly requested `--autonomous`, in which case honor all user-marked `rejected` cards, auto-approve only non-destructive `Quick Win`/`Medium` compute and `Option A` edits, defer `Major >1 day` compute, `Option B` `full_rearchitecture`, and dirty tool-repo patches to `DEFERRED_BACKLOG.md`, and route any `FALSIFIED` Gate-2 outcome strictly to claim narrowing or `SHELVED_RESULTS.md`).
3. **Adversarial Diagnostics Before Prose:** Every Stage 1 computation MUST pass a fresh read-only 9-point `/ms-scrutinize` audit (including Axis 9 anti-false-falsification) before entering the manuscript.
4. **Placeholder-First Figures:** Embed approved `/ms-figures` designs in Stage 3 as `<!-- FIGURE-PLACEHOLDER: Fig. N -->` text blocks; render figures **only** when `--render-figures` is explicitly requested (Stage 5 Step 3).
5. **Unified Prose Standards (`scidedense` + `/sciwrite` + `/humanizer`):** Apply [writing_contract.md](../../shared/references/writing_contract.md) §§2–5 on all prose edits (all 8 semantic locks, zero prose em/spaced-en dashes, **archival Supplement humanizer ban**, `{{placeholder}}` preservation, and anti-churn).

---

## Causality-Ordered Pipeline

### Stage 0 — Write-Lock Check, Discovery, Report Inventory & Mode Routing
1. Locate the manuscript bundle (`draft.md` or `*.template.md`, `SUPPLEMENTARY*.md`, `REFERENCES*.md`, `SHELVED_RESULTS.md` / legacy `CUT_FINDINGS.md`, `numbers.json`, `COVER_LETTER*.md`, `REPORTING_SUMMARY*.md`, `FIGURE_SPEC.md`, `RESPONSE_TO_REVIEWERS*.md`, `verify_*.py`) and resolve `<run_dir>` (without creating any folder yet):
   - Use `<run_dir>` from `/ms-studio` or explicit `--reports-dir <run_dir>`;
   - Else inspect `<manuscript_dir>/manuscript_reports/`: target the latest timestamped `<YYYY-MM-DD_HHMMSS>_<agent>_<model>` folder with active reports (if multiple active agent/model folders exist, run `report_tools.py compare-runs --reports-root "<manuscript_dir>/manuscript_reports" --active-only` and ask which to synthesize); else use legacy flat `<manuscript_dir>/manuscript_reports/`; if zero reports exist (polish-only), pass `<manuscript_dir>/manuscript_reports` to Step 2 first and run `init-run` ONLY after Step 2 passes.
2. **Enforce Manuscript Write Lock FIRST** (inherits root `<manuscript_dir>/manuscript_reports/studio_config.json`):
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" config check \
  --action manuscript --reports-dir "<run_dir>"
```
   - If non-zero (`LOCKED`), **STOP IMMEDIATELY**—create no run folder or plan, run no compute, edit no files; display the lock output and re-enable command.
   - **Optional `--external <path> [...]` shorthand:** If external `.md` review file(s) or folder(s) were passed directly to `/ms-synthesize` and `<run_dir>/12_external_reviews.md` does not yet exist, initialize `<run_dir>` (if needed) and run read-only [ms-ingest](../ms-ingest/SKILL.md) first so grounded `[EXT-NN]` cards enter `inventory` and `SYNTHESIS_PLAN.md` normally.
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
   - **Template-first check:** If `preflight` flags `detected_template_sources`, confirm at Gate 1 that edits target `*.template.md` rather than the compiled `.md`.
**Deep review gate before any editing.** If the run contains `deep/plan.json`, run `python3 "<plugin_dir>/shared/scripts/report_tools.py" review-finish --reports-dir "<run_dir>" --check`. A failure, an unfinished review, missing verification, or a stale input stops synthesis. Review the unresolved checks with the author. Never treat missing reports as polish-only. Respect a review-only request and do not initiate edits without new author instructions. Apply a single synthesis after the complete review, without intermediate manuscript changes. When the author limited total workers across review and editing, reuse available reviewers where independence permits and disclose any unmet verification needs. Do not silently add workers.

4. **Zero-Report Fast Path (`polish-only` mode):**
   - If `report_count == 0` AND `polish_only_eligible` is `true` (no un-targeted child `<run_dir>` subfolders with active reports, or explicit polish-only request):
     - Confirm target files, spelling/venue caps, and whether high-density Results stats (`STYLE_DIAGNOSTICS`) are polished in-place only (`--strict-no-numeric-change`) or also offloaded losslessly to Supplement (`scidedense` Rule 2).
     - Initialize `<run_dir>` via `python3 "<plugin_dir>/shared/scripts/report_tools.py" init-run --reports-root "<manuscript_dir>/manuscript_reports" --agent "<antigravity|claude|codex>" --model "<active_model_id>" --label polish` (if not already inside a run folder), take a `snapshot` into `<run_dir>/backups/` (including all existing `SUPPLEMENTARY*.md` files whenever Rule-2 Supplement offloads are permitted), then run **Stage 4** (full Main Body polish per `writing_contract.md`) and **Stage 5** (`audit-diff --strict-no-numeric-change` unless Supplement offloads were approved + fresh diff-auditor subagent against the snapshot and `writing_contract.md` + parallel blind cold-reader subagent on Main Body prose per Stage 5 Step 4). If `--render-figures` was explicitly requested with pending placeholders when `report_count == 0`, execute Stage 5 Step 3 (`/ms-figures` Mode 2) + Step 2 `audit-diff` + Step 4 diff/visual audit after snapshot (skipping Stage 4 polish and Blind Cold-Reader unless also requested). Do **not** write an unarchived `IMPLEMENTATION_LOG.md` or run `archive-round` here.
5. **Report Synthesis Mode (`>= 1` report present):**
   - **Zero-Active-Card Routing (`totals.proposed + totals.approved == 0`):** Handle before building `SYNTHESIS_PLAN.md`:
     1. **Wave-1 `--skip-polish` (`0` active cards):** Skip `SYNTHESIS_PLAN.md`, snapshot, and edits; if `totals.rejected > 0`, write `IMPLEMENTATION_LOG.md`, log rejections to root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md` (`SETTLED_DECISIONS`), and run `archive-round --reports-dir "<run_dir>" --label wave1 [--keep-file DEFERRED_BACKLOG.md]` (if `totals.rejected == 0`, leave Wave-1 reports active or archive `--label wave1 [--keep-file DEFERRED_BACKLOG.md]`), then recommend `/ms-review --wave 2`.
     2. **True Convergence or Pre-Marked All-Rejected Exit (not resuming `--skip-polish` and no pending `--render-figures`):** Skip `SYNTHESIS_PLAN.md`, snapshot, and edits; if `totals.rejected == 0`, archive via `report_tools.py archive-round --reports-dir "<run_dir>" --label converged [--keep-file DEFERRED_BACKLOG.md]` and deliver a **Submission / Render Readiness Verdict** (citing `PLACEHOLDER_STATUS` and `[AUTHOR TO INSERT]`); if `totals.rejected > 0`, write `IMPLEMENTATION_LOG.md`, update root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md` (`SETTLED_DECISIONS`), and archive `--label rejected [--keep-file DEFERRED_BACKLOG.md]`.
     3. **Deferred `--skip-polish` Completion or Render-Only (`--render-figures` with pending placeholders):** Skip `SYNTHESIS_PLAN.md` and Stages 1–3; confirm once (or `--autonomous`; if declined, exit via Sub-case 2). Once confirmed, take a fresh `snapshot` (including all existing `SUPPLEMENTARY*.md` files whenever Stage 4 runs without `--strict-no-numeric-change`) and run deferred Stage 4 polish and Stage 5 Step 1 `renumber` **(only if resuming `--skip-polish`)**, plus Stage 5 (`audit-diff --strict-crossrefs` with `--strict-no-numeric-change` only when no new numbers or Rule-2 offloads occurred, optional Step 3 `--render-figures`, Step 4 diff/cold-reader/visual audit [skipping cold-reader on render-only passes], `IMPLEMENTATION_LOG.md`, and `archive-round --label wave2` / `--label rendered` `[--keep-file DEFERRED_BACKLOG.md]`).
   - **Legacy standalone Wave-1 Pass (`--skip-polish`):** For a pre-0.14 partial review only, run Gate 1, Stages 1–3 (+ Gate 2), and Stage 5 `audit-diff` + diff audit + `archive-round --label wave1`—skipping Stage 4 polish, Stage 5 Step 1 `renumber`, `--render-figures`, and `--max-*-words` hard caps in `audit-diff` (deferring cap enforcement until Wave 2 pruning/polish). If `<run_dir>` holds **only Wave-1 reports** (`02`/`03`/`05`/`07` absent) and `--skip-polish` wasn't specified, ask at Gate 1 whether to defer polish until the next complete review.
   - Read every report in `<run_dir>` (plus root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md` and legacy `<run_dir>/DEFERRED_BACKLOG.md` if present), honoring user-marked `approved` / `rejected` statuses and flagging any **stale** (`manuscript_sha256` or `10_tool_audit.md` `tool_git_head` drift) or **`[INVALID]`** reports against current files.
   - Build `<run_dir>/SYNTHESIS_PLAN.md` containing:
     1. **Conflict Resolution Table:** Explicitly resolve every conflict detected by `inventory` or noticed across reports using scientific causality:
        - `SCR-*` / `TOOL-*` / `EXT-*` (`tool_fix`, `compute_verification`) vs. `CUT-*` / `EXT-*` (`prune_cut`) -> Run verification or tool-bug check first (Stage 1), then decide cut vs. keep at Gate 2;
        - `CUT-*` (or `EXT-*` `prune_cut`) vs. `LIT-*` / `EXP-*` / `RES-*` / `FIG-*` / `REV-*` / `CON-*` / `TOOL-*` / `OPEN-*` / `EXT-*` -> Recommend a winner with rationale for Gate 1 override;
        - `STR-*` Option A vs. Option B -> Recommend one clearly for Gate 1 confirmation.
     2. **Ordered Execution Plan:** Map every proposed/approved `Rec-ID` across Stages 1–5 (routing `REV-*`, `TOOL-*`, `OPEN-*`, `EXT-*`, and `adjacent_insight` cards by action type; noting `render_figures: OFF` unless `--render-figures` was requested).
     3. **Compute, Snapshot & Cap Budget:** List Stage 1 compute/tool patches, all Gate-1 snapshot targets (manuscript, companions, archive, `numbers.json`, scripts/tool files), venue caps, locked spelling, and renumbering policy (Stage 5 Step 1 transactional `renumber` + collision-safe display-item swaps).

### Gate 1 — User Approval & Pre-Edit Safety Snapshot
Present a concise summary of `SYNTHESIS_PLAN.md` (linking the file, highlighting conflicts, template-source selection, major rewrites/cuts, and Stage 1 compute) and **wait for user approval**.
- **If the user rejects/defers all cards at Gate 1** (and neither resuming `--skip-polish` nor `--render-figures`): skip snapshot/edits, write `<run_dir>/IMPLEMENTATION_LOG.md`, log to root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md`, and archive via `archive-round --reports-dir "<run_dir>" --label wave1` (if `--skip-polish`) or `--label rejected` (`[--keep-file DEFERRED_BACKLOG.md]`).
- **If resuming deferred `--skip-polish` edits or pending `--render-figures` with `0` approved cards:** Execute Stage 0 Step 5 Sub-case 3's fast path after user confirmation (or `--autonomous`).

Immediately after approval, create a SHA-256-verified pre-edit snapshot of **every** file to modify or create—**always including all existing `SUPPLEMENTARY*.md` files (and any planned new `SUPPLEMENTARY.md`) whenever Stage 4 runs without `--strict-no-numeric-change`, even if zero Gate-1 cards target the Supplement** (use active archive `CUT_FINDINGS.md` if migrating in place, else `SHELVED_RESULTS.md`; include existing/new tool source, docs, `CITATION.cff`, and test files if patching a tool repo):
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

1. Execute approved compute and result-affecting tool cards in causality order:
   1. **`/ms-tool` (`TOOL-*`) & `/ms-ingest` (`EXT-*` `tool_fix`) result-affecting bugs / `default_param_drift`:** Fix verified bugs affecting reported numbers/benchmarks first, re-run affected evaluations, and confirm unit tests pass.
   2. **`/ms-scrutinize` (`SCR-*`) & `/ms-ingest` (`EXT-*` `compute_verification`):** Fix verified analysis bugs, run verification/sensitivity checks, and run approved `false_falsification_check` re-tests (independently reproducing any external review pilot/reanalysis rather than copying external numbers verbatim).
   3. **`/ms-rescue` (`RES-*`):** Run approved `rescue_candidate` analyses.
   4. **`/ms-expand` (`EXP-*`), `/ms-novelty` (`LIT-*` `novelty_analysis`), `/ms-peer-review` (`REV-*` `rebuttal_experiment` / `major_revision_blocker`), and compute-bearing `/ms-open` (`OPEN-*`) / `/ms-ingest` (`EXT-*` `new_analysis`):** Run approved new and reviewer-requested analyses.
2. Enforce compute hygiene: one focused question per script, isolate heavy experiments to **one per subagent** and chunk long scripts (`<=100` lines/write), falsificationist framing (never tune to "confirm"), explicit in-code assertions (bounds, physical validity, `None` lookups), and log raw inputs, denominators, subgroups, and negative controls.
3. **Mandatory Adversarial Diagnostics Gate:** Before updating `numbers.json` or prose, invoke a **fresh read-only subagent** (`invoke_subagent`, TypeName `research`, Role `Adversarial Compute Auditor`) to audit every new script/output against the 9-point `/ms-scrutinize` checklist (including Axis 9); downgrade or flag any failing claim.
4. Write `<run_dir>/EXPERIMENT_LOG.md` logging each `Rec-ID`, script path, raw/rounded metrics, units/denominators, statistical test, outcome (`CONFIRMED` / `PARTIAL_OR_NARROWED` / `FALSIFIED` / `NULL`), and audit verdict.
5. **Gate 2 (Mandatory after Stage 1 experiments, unless `--autonomous`):** Summarize `EXPERIMENT_LOG.md` and confirm placement (Main Results vs. Supplement vs. `SHELVED_RESULTS.md`) before editing prose (under `--autonomous`, apply Guardrail #2 and log it). Record Gate-2 decisions in `EXPERIMENT_LOG.md` (superseding `SYNTHESIS_PLAN.md` where outcomes differed).

---

### Stage 2 — Apply approved evidence placement

Use [the six-direction protocol](../../shared/references/placement.md). Re-evaluate the combined word budget, scientific scope and dependencies after Gate 2. A transfer has one CUT owner. Preserve related RES, STR and EXT evidence, but act once. Protect disconfirming controls and material limitations. Defer stale, disputed and unverified promotions. Group moves so author rejections are respected and no linked findings disappear.

- For main_to_supplement and supplement_to_main, preserve the full evidence and exact precision. Keep necessary qualifications in Main. Trim redundant copies only after verifying the destination.
- For archive_to_main and archive_to_supplement, confirm the prior reason for shelving and verify against current data. Preserve historical text with a restoration entry and CUT ID. Restore methods and citations too.
- For main_to_archive and supplement_to_archive, follow the verbatim procedure below before removing content. Separate archival moves from direct deletion of filler.
- For coordinated reviews record every passed move as applied, deferred or rejected in `deep/receipts.json`. Finish approved structural work in Stage 3 and check receipts after renumbering and again after any changes.

### Scope pruning and archival procedure
*(Execute before structural/prose edits so cut text is never rewritten.)*

1. In a coordinated review apply the following archival procedure **only** to approved `main_to_archive` and `supplement_to_archive` cards. Never archive a promotion, a main-to-supplement move or a restored result merely because it has a CUT ID. For older standalone reviews apply it to every approved substantive cut (`CUT-*` or `EXT-*` `prune_cut`: `LENGTH_LIMIT`, `OFF_STORY`, `DENSITY_OVERLOAD`—excluding Main → Supplement/Display offloads in Stages 3–4—`REVIEWER_RESERVE`, `LOW_POWER_OR_UNRELIABLE`, or `GENERAL_BLOAT` marked to archive; never silently cutting a `MUST_RECONCILE_OR_QUALIFY` contradicting control without narrowing the retained claim):
   - Append **verbatim** cut content to `<manuscript_dir>/SHELVED_RESULTS.md` (or existing `CUT_FINDINGS.md` if migrating in place) using [report_contract.md](../../shared/references/report_contract.md) §4's metadata header.
   - Remove the passage and apply its 4-point ripple adjustments (first-use acronym expansions, Abstract/Discussion mentions, display anchors).
2. Delete pure-prose `GENERAL_BLOAT` (zero unique findings, numbers, or reusable citations) cleanly without shelving.
3. For approved `remove_orphaned_reference` items, verify `0` remaining in-text citations across Main Text, Legends, Methods, and shared-bib Supplement before deleting.

---

### Stage 3 — Structure, Literature, Results, Peer-Review & Figure Placeholders
Apply approved substantive/structural changes in order:
1. **Macro-Structure, Moves & Density Offloads (`STR-*`, `EXT-*` `structure_move`, `CUT-*` `DENSITY_OVERLOAD` Main → Supplement):** Reorder/merge/split sections, execute Main ↔ Supplement moves (updating Supplement TOC and enforcing Transfer Precision Matching), and upgrade Title, declarative subheadings, and Figure Titles per [section_guidelines.md](../../shared/references/section_guidelines.md).
2. **Literature & Verified Citations (`LIT-*`, `CON-*`, `EXT-*` `add_citation`):** Insert only 4-level-verified citations (running a fresh online 4-level check first on any `EXT-*` citation tagged `NEEDS_4_LEVEL_VERIFICATION`), replace secondary citations with primary sources, and apply truthful novelty reframings.
3. **Integrate Results, Tool Alignment, Open-Review, External-Review & Peer-Review Revisions (`SCR-*`, `RES-*`, `EXP-*`, `CON-*`, `REV-*`, `TOOL-*`, `OPEN-*`, `EXT-*`):**
   - Write Gate-2-approved `EXPERIMENT_LOG.md` findings and `[CON-*]` / `[EXT-*]` (`consistency_fix`, `IC-*`) reconciliations from locked exact values/units/denominators (preserving `{{placeholder}}` tokens on `*.template.md`).
   - Apply approved non-result-changing `TOOL-*` / `EXT-*` (`tool_fix`) updates (packaging, CLI docs/tutorials, tests, hardcoded paths, `LICENSE`/`CITATION.cff`) and align Methods defaults, CLI examples, scaling claims, and `Code Availability` with the tool.
   - Apply approved `REV-*` / `EXT-*` (`rebuttal_pushback`) actions (`r1_reserve_match` from `SHELVED_RESULTS.md`, `desk_reject_risk` / `minor_reviewer_concern` / `rebuttal_edit`, and `RESPONSE_TO_REVIEWERS.md` in External Rebuttal Mode).
4. **Embed Figure Placeholders (`FIG-*`, `EXT-*` `figure_change`) & Sync Companions:** Insert/update approved `<!-- FIGURE-PLACEHOLDER: Fig. N | status: pending-render -->` blocks (`report_contract.md` §3) and align in-text `Fig. Na` callouts—**without rendering images**. Prefer surgical `edit_file` hunks (or `<=8–10 KB` chunks) and sync `COVER_LETTER*.md`, `REPORTING_SUMMARY*.md`, and `FIGURE_SPEC.md`. On multi-card (`>=5` cards) or large (`>25 KB`) syntheses, never apply monolithic edits to `draft.md` in the main chat—delegate disjoint files (Supplement, companions) in parallel and chunk `draft.md` strictly sequentially (one writer at a time, `<=2–3` sections per subagent).

---

### Stage 4 — Unified Density, Clarity & Voice Pass (`scidedense` + `/sciwrite` + `/humanizer`)

For runs with `deep/CLARITY.md`, follow [the clarity protocol](../../shared/references/clarity.md). Resolve conflicts with shortening at Gate 1. Apply only approved recommendations. Preserve indispensable explanations even if they cost words. A reader preference alone never authorises an edit. Verify any changed number or inference independently. Reread each revised passage with its neighbouring text and check the intended takeaway.

*(Skipped under `--skip-polish` so Wave-2 structural/pruning edits are not prematurely polished; still keep Stage 3 new text clear and free of em dashes or AI puffery.)*

Load [writing_contract.md](../../shared/references/writing_contract.md) §§2–5 (plus `/sciwrite` and `/humanizer` `SKILL.md` if installed) and revise edited/new Main-Body sections, approved `EXT-*` `prose_clarity` edits, and placeholder titles/`Draft legend` text—or the **full Main Body** in polish-only mode or whenever `preflight` flags `nums/sent >= 2.5` (de-densifying unedited crowded sections too)—via surgical `edit_file` calls:
- **Contract:** Enforce `writing_contract.md` §§2–5 (`scidedense`, `/sciwrite`, `/humanizer`, 8 semantic/provenance locks, archival Supplement humanizer ban).
- **Density offload (`scidedense` Rule 2):** Outside `--strict-no-numeric-change` polish, when near the word cap or `nums/sent >= 2.5` (or any single sentence stacks `>= 5` numbers on secondary/sub-arm stats beyond a single clean Rule-1 claim / `>= 3` secondary parenthetical stats), honor **No Telegraphic Compression** and offload secondary stats cleanly to `SUPPLEMENTARY*.md` (already verbatim, or via verbatim additive entries/tables only into `SUPPLEMENTARY*.md` file(s) already tracked in the pre-edit snapshot—preserving the archival Supplement humanizer ban), Tables, or Figure legends (`vanished=0`).
- **Context hygiene:** On large drafts/multi-report passes, delegate Stage 4 polish sequentially in `<=2`-section chunks (one writer at a time on `draft.md`, passing concise inline style/word caps rather than reloading redundant full-skill manuals) to avoid `>250K`-context EOFs.

---

### Stage 5 — Final Verification, Renumbering & Optional Figure Rendering
1. **Sequential Numbering Alignment (skip under `--skip-polish`; run if citations, figures, tables, or Supplementary Notes shifted and Gate 1 approved):**
   - **Numbered Citations, Supplementary Notes & Supplementary Tables:** Runs citations + `--supp-notes` + `--supp-tables` by default (bijection/subsection guards + `EXTERNAL_SYNC_REQUIRED` reminders; pass `--no-supp-tables` / `--no-supp-notes` to freeze workbooks, `--no-reorder-sections` to skip reordering, `--no-supp-citations` for numeric brackets in author–year SI, or `--citations` for citations only):
```bash
# Preview with --dry-run, then re-run without it:
python3 "<plugin_dir>/shared/scripts/report_tools.py" renumber \
  --draft "<draft_path>" [--supp "<supp_path>" ...] [--refs "<refs_path>"] \
  --reports-dir "<run_dir>" [--no-supp-citations] [--no-reorder-sections] [--dry-run]
```
   - **Main/Extended Data/Supplementary Figures and Main/Extended Data Tables (Collision-Safe Swap):** Inspect `HARD_INVARIANTS.sequential_order_issues` from `preflight` / `audit-diff`; swap shifted IDs via temporary sentinels (`__FIG_TMP_3__`) or single-pass edits across `draft.md`, `SUPPLEMENTARY*.md`, and companions, then verify zero missing/out-of-order anchors in Step 2.
2. **Deterministic Diff Audit (`report_tools.py audit-diff`) + Local Verifiers:** (omit `--max-*-words` caps under `--skip-polish` so word counts report as telemetry for Wave 2 before final synthesis enforces caps)
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" audit-diff \
  --before "<backup_dir>" --draft "<draft_path>" [--shelved "<shelved_path>"] \
  [--supp "<supp_path>" ...] [--refs "<refs_path>"] [--numbers "<numbers_json>"] \
  [--max-main-words <N>] [--max-abstract-words <N>] [--max-legend-words <N>] \
  [--max-ed-legend-words <N>] [--spelling <auto|uk|us>] [--allow-spelling "<term>"] \
  --strict-crossrefs [--strict-no-numeric-change]
```
For a run with a deep plan also run `python3 "<plugin_dir>/shared/scripts/report_tools.py" review-receipts --reports-dir "<run_dir>" --receipts "<run_dir>/deep/receipts.json"`. Audit exact placement, provenance, references, qualifications, duplication and disappearance manually in Step 4. A receipt failure blocks closeout.

Also run local `verify_*.py` (reminding the user to run `build.py` on `*.template.md` before rendered-only verifiers) and tool unit/smoke tests if `TOOL-*` / `EXT-*` (`tool_fix`) modified the tool repo.
3. **Optional Final Figure Rendering (`--render-figures` ONLY when explicitly requested):**
   - Run **after** Steps 1–2 and **before** Step 4: execute [ms-figures](../ms-figures/SKILL.md) **Mode 2 (`render`)** on finalized placeholders (including `read_file` PNG inspection), swap in `![Fig. N](...)` + legends, and re-run Step 2 (`audit-diff`).
4. **Fresh-Context Adversarial Diff Review & Blind Cold-Reader Gate (Mandatory):**
   - **Diff & Integrity Auditor:** Invoke a **fresh read-only subagent** (`invoke_subagent`, TypeName `self` strictly read-only if `--render-figures` PNGs need `read_file`, else `research`, Role `Synthesis Diff & Integrity Auditor`) with snapshot paths, edited files, `audit-diff` output, and (in Synthesis Mode) `SYNTHESIS_PLAN.md` + `EXPERIMENT_LOG.md` (Gate-2 placements supersede `SYNTHESIS_PLAN.md`):
     - **Synthesis Mode:** Confirm approved `Rec-ID`s (including `TOOL-*`) were applied and rejected ones stayed untouched; trace `vanished` (`vanished_dropped_tokens`) and `added_tokens` numbers to `EXPERIMENT_LOG.md`, `[CON-*]` / `[EXT-*]`, `SHELVED_RESULTS.md`, or retained Main-Text anchors duplicated into verbatim additive Rule-2 Supplement entries; verify `still_present_dedup` (`count_reduced_dropped_tokens`) and net-neutral Rule-2 offloads stay verbatim at their cited target by diffing any modified `SUPPLEMENTARY*.md` against its pre-edit snapshot (verifying Transfer Precision Matching and zero stylistic edits to existing archival Supplement prose); verify tool defaults match Methods and placeholder `Source:`/panel letters match across files.
     - **Both modes:** Verify `writing_contract.md` §§2–5 (all 8 locks, No Telegraphic Compression, zero prose em/spaced-en dashes, zero AI puffery, archival Supplement humanizer ban) and rendered figure legends.
   - **Blind Cold-Reader Gate (run in parallel alongside Diff Auditor; skip under `--skip-polish` or render-only passes without prose edits):** Invoke a **fresh read-only subagent** (`invoke_subagent`, TypeName `research`, Role `Blind Cold-Reader Auditor`) passing **ONLY an inline excerpt** (or explicit `StartLine`–`EndLine` slice of `draft.md` stopping before `## Methods` / `## Online Methods` / `## STAR Methods` / `## Figure Legends` / `## References`, with an explicit ban: *"Do NOT read past line N or open any other files"*) containing the Title, Abstract, and Main Body narrative sections (e.g., Introduction, Results, Discussion, or `Main` / `Results and Discussion`; strictly **no** Supplement, **no** Methods / Online Methods, **no** `SYNTHESIS_PLAN.md`, and **no** review reports; strip or instruct the auditor to ignore internal `<!-- FIGURE-PLACEHOLDER -->` `- **Panel x:**` build-spec bullets and evaluate only manuscript prose, figure titles, and `Draft legend`s; on `*.template.md`, note that `{{key}}` tokens represent compiled scalars, not undefined jargon). Audit four criteria: (a) can a generalist state the core problem, main finding, and why it matters from the Abstract alone? (b) are all key terms, baselines, and metrics clear on first use? (c) are any paragraphs unreadable walls of stacked numbers? (d) do any Main Results subsections or paragraphs read as tangential side-studies or secondary audits that break narrative momentum and belong in Extended Data/Supplement or `SHELVED_RESULTS.md`? Failing the Abstract test or flagging `>= 2` unreadable Results / Main-Body paragraphs counts as **`MAJOR`**; for (d), execute whole-section offloads/shelving directly only if Gate 1 explicitly authorized aggressive offloading/shelving, otherwise escalate cleanly to the user rather than silently dropping an approved section.
5. Fix any `BLOCKER` or `MAJOR` finding from either gate and re-run Step 2 (`audit-diff` + local verifiers, plus Step 1 `renumber` if cross-refs or Supplement items shifted) **and** Step 4 (Diff & Integrity Auditor + Blind Cold-Reader whenever Main Body prose changed) (max **2 rounds**). Under `--strict-no-numeric-change` in-place polish, fix clarity/jargon findings in place and escalate any residual stacked-number `MAJOR` to the user to authorize Rule-2 Supplement offloads rather than mutating or dropping numbers.
6. **Log & Archive Completed Round (Report Synthesis Mode only):**
   - Write `<run_dir>/IMPLEMENTATION_LOG.md` mapping every `Rec-ID` to `IMPLEMENTED`, `REJECTED`, `DEFERRED`, or `BLOCKED` with 1-line proof.
   - If any deferred/blocked items, `EXTERNAL_SYNC_REQUIRED` reminders, pending placeholders, or settled rejections/architectures remain, update root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md` using `report_contract.md` §1's 4-bucket schema.
   - Archive completed reports/logs into `<run_dir>/history/` (preserving `backups/` and `run_meta.json`; pass `--label wave1` on `--skip-polish` runs and `--keep-file DEFERRED_BACKLOG.md` on legacy flat directories):
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" archive-round \
  --reports-dir "<run_dir>" \
  [--label wave1] [--keep-file DEFERRED_BACKLOG.md]
```

---

## Final Closeout Report Format
Deliver a concise summary containing:
1. **Mode & Executed Scope:** Reports synthesized + exact archived history path (including archived `IMPLEMENTATION_LOG.md` link and `DEFERRED_BACKLOG.md` if present) OR zero-report polish-only mode.
2. **Science & Experiments Summary:** Headline outcomes from `EXPERIMENT_LOG.md` (if Stage 1 ran).
3. **Key Manuscript & Tool Changes:** Cuts shelved to `SHELVED_RESULTS.md` (+ pure bloat deleted + orphaned refs removed), structural/literature/peer-review updates, tool patches/packaging/Methods alignment (noting any separate tool repo with uncommitted changes to review/commit), figure placeholders embedded (or final rendered figures if `--render-figures`), and density/prose highlights.
4. **Verification Verdict:** `audit-diff` (`HARD_INVARIANTS`, numeric & `{{placeholder}}` diff accounting, word counts, `STYLE_DIAGNOSTICS`), local `verify_*.py`, tool unit/smoke test verdict (if `TOOL-*` ran), and fresh diff-auditor + blind cold-reader verdicts.
5. **Next Step, Rollback & Optional Plugin Evolution:**
   - **Next step:** For a legacy partial run recommend a fresh full review before further editing. List pending `<!-- FIGURE-PLACEHOLDER -->` blocks for `/ms-figures render`, any `EXTERNAL_SYNC_REQUIRED` reminders, any `build.py` rebuild reminder (`*.template.md`), and the exact `report_tools.py restore` rollback command + backup path.
   - **Plugin feedback:** Check `report_tools.py config check --action plugin --reports-dir "<run_dir>"`; only if enabled, optionally log real friction to `<run_dir>/skill_feedback/ms-synthesize.md` (`report_contract.md` §5; never edit `<plugin_dir>`), list `skill_feedback/*.md`, and suggest **`/ms-evolve`**.
