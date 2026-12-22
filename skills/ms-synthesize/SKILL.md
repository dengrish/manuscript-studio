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
  + /humanizer where useful, and requires independent diff checks, blind comparison
  with the previous draft and targeted repairs. Offers polish only for a
  genuinely empty, eligible run after checking for pending work.
---

# `/ms-synthesize` — Report Synthesizer, Experiment Runner & Manuscript Editor

Apply a single authorised revision after review. Work in **causality order** from tool fixes and computation through placement, structure, figures, prose and verification. Use polish-only mode only after checking for pending reviews and comparisons.

Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md`. See `report_contract.md` §0 for host tool mappings.

Read [report_contract.md](../../shared/references/report_contract.md), [manuscript_format.md](../../shared/references/manuscript_format.md), [writing_contract.md](../../shared/references/writing_contract.md), [section_guidelines.md](../../shared/references/section_guidelines.md), and [venue_guides.md](../../shared/references/venue_guides.md) before editing.

## Non-Negotiable Guardrails

1. **Protect the files.** Run `report_tools.py config check --action manuscript --reports-dir "<run_dir>"` before creating a run folder or modifying files. Stop on failure. Check `git status`, confirm any dirty tool repo at Gate 1 and snapshot every affected file, including planned new paths, for clean `restore`.
2. **Respect the agreed scope.** Get Gate 1 approval before heavy computation or edits. Under explicit `--autonomous`, honour every rejection and restrict automatic approval to non-destructive Quick Win or Medium work preserving the approved thesis. Defer Major >1 day compute, `full_rearchitecture`, scientific pivots and dirty tool-repo patches to `DEFERRED_BACKLOG.md`. Route a `FALSIFIED` outcome to claim narrowing or `SHELVED_RESULTS.md`. Material changes still require a fresh author decision.
3. **Audit computations.** Every Stage 1 computation needs a fresh read-only 9-point `/ms-scrutinize` audit including Axis 9 before entering the manuscript.
4. **Use placeholders.** Embed approved `/ms-figures` designs in Stage 3 as `<!-- FIGURE-PLACEHOLDER: Fig. N -->`. Render only on explicit `--render-figures` in Stage 5.
5. **Protect evidence.** Follow [writing_contract.md](../../shared/references/writing_contract.md) §§2–5. Preserve scope, numbers, archival Supplement, template tokens and author intent. Prefer the wording readers understood most accurately.

---

**Scientific direction.** Follow the [positioning protocol](../../shared/references/positioning.md) for Gate 1 approval, every analysis and any change of thesis. Record the approved direction even when the incumbent wins. Bind approved experiments to claims with `--tests-claim` and follow the frozen dependency graph. A recommendation alone grants no permission to pivot. Run `position-check` before prose edits and verify the authorised direction again at sign-off.

**Binding and output coverage.** Snapshot original values, renders and deliverables. Use repeated `regression-plan --companion <path>` for private audit files, including `numbers.json`, and for compiled Markdown verified against its template. Declare a reader-facing PDF or DOCX with `--reader-companion` instead. For each template, readers need a verified render or the declared reader deliverable on both sides. Never send raw templates or bindings to blind readers. Record the comparison and its evidence under `companions` in `decision.json`. Check the actual contents against both versions.

**Mandatory comparison after synthesis.** Use the [regression protocol](../../shared/references/regression.md) for every changed manuscript, supplement or figure, including polish-only and render-only synthesis. Before any edit, agree a separate `--regression-workers N` budget and the independent checks, include all comparison inputs in the safety snapshot and freeze `regression-plan`. Preserve the baseline. Unchanged packages and no-edit exits need no comparison. Review-only never enters synthesis.

## Causality-Ordered Pipeline

### Stage 0 — Write-Lock Check, Discovery, Report Inventory & Mode Routing
1. Locate the manuscript bundle, including draft or template, supplements, references, archive, bindings, renders, letters, figure specifications, response and verification scripts. Respect a supplied `--reports-dir <run_dir>`. Otherwise inspect `<manuscript_dir>/manuscript_reports/` and any legacy flat reports. Use `inventory --reports-dir "<manuscript_dir>/manuscript_reports" --json` for discovery. Check `active_run_dirs`, `pending_run_dirs` and `run_status`. If runs exist, use `report_tools.py compare-runs --reports-root "<manuscript_dir>/manuscript_reports" --active-only`. Resolve ambiguous active runs with the author. A new polish run starts with the parent reports directory for the lock check.
2. **Check the manuscript lock before creating or updating anything.** Use the actual reports context for this work.

```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" config check \
  --action manuscript --reports-dir "<run_dir>"
```

   On failure stop, report the lock output and show the matching re-enable command. Do not start a run, plan, computation or edit.

3. **Run strict inventory before choosing a mode or disposing of any report.** With reports, supply every authorised file from the manuscript manifests, repeating `--manuscript` for each one. Repeat `--external` for each external source file used by `ms-ingest`. Supply individual files, including all relevant versions. Use exact manifest keys for duplicate basenames. Omit unused arguments. Inventory without paths checks the records only. Use preflight with the approved venue caps.

```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" inventory \
  --reports-dir "<run_dir>" --strict --json \
  --manuscript "<draft_path>" [--manuscript "<other_input>" ...] \
  [--external "<external_review_file>" ...]
python3 "<plugin_dir>/shared/scripts/report_tools.py" preflight \
  --draft "<draft_path>" [--supp "<supp_path>" ...] [--refs "<refs_path>"] \
  [--numbers "<numbers_json>"] \
  [--max-main-words <N>] [--max-abstract-words <N>] [--max-legend-words <N>] \
  [--max-ed-legend-words <N>] [--spelling <auto|uk|us>] [--allow-spelling "<term>"]
```

**Research handoff.** Respect a frozen `review_only` restriction. If the run contains research, use `research-status` before strict inventory. Return open work to the coordinator under the original [research budget](../../shared/references/research.md). Require a checked, closed record before planning edits. Include all attempts, unresolved findings and follow-up costs in the Gate 1 decision, even if all earlier cards are closed. Research authorisation alone never permits edits.

**Route pending work first.** A pending job makes strict inventory fail. Follow the `resume` hint for that run when `pending_review` is true. On an unfinished comparison use `regression-status --reports-dir "<run_dir>"` to resume from its baseline. Never edit over a pending comparison. Only on the author's explicit decision to end it, use `regression-abandon --reports-dir "<run_dir>" --reason "<why>"`. This closes the comparison without endorsement or rollback. Resume a pending review via `review-status` or the original specialist. Use `inventory --reports-dir "<run_dir>" --cancel-standalone` only for an explicitly cancelled, unpublished standalone specialist run. If archival was interrupted retry the original archive command.

**Handle external sources before synthesis.** When `--external <path>` brings in a new review, route it through read-only [ms-ingest](../ms-ingest/SKILL.md) and verification before strict intake. For a frozen coordinated run, use a separate run for late reviews. Never insert a new `12_external_reviews.md` into the frozen set. A changed scope requires checking the affected claims before a combined plan.

**Stop on invalid or stale inputs, even with no active cards.** Resolve missing reports, unmatched files, duplicate IDs, ambiguous paths, cycles, `manuscript_sha256` drift and any changed `tool_git_head` in `10_tool_audit.md`. A stale report needs fresh verification. Where preflight detects templates, target `*.template.md` and preserve its bindings.

**Check coordinated reviews before editing.** For a run with `deep/plan.json`, run `python3 "<plugin_dir>/shared/scripts/report_tools.py" review-finish --reports-dir "<run_dir>" --check`. Stop on failure, incomplete verification, `historical_only` or `archived`. Retain earlier records and obtain fresh review of current inputs before reuse. A completed review with failed or inconclusive comprehension permits authorised repairs only. Use `deep/COMPREHENSION.md` and `deep/CONTRIBUTION.md` at Gate 1. Check the hierarchy and every scientific hold. A held check does not authorise an edit. Respect review-only scope and total worker limits, disclosing any unmet need for independent readers.

4. **Polish only a genuinely empty run.** Require a clean inventory, `report_count == 0`, `polish_only_eligible` true and no pending work for these inputs.
   - Confirm target files, spelling, caps and whether to keep dense statistics in place under `--strict-no-numeric-change` or allow lossless Supplement moves under Rule 2.
   - After the lock passes, if a new run is needed, use `python3 "<plugin_dir>/shared/scripts/report_tools.py" init-run --reports-root "<manuscript_dir>/manuscript_reports" --agent "<antigravity|claude|codex>" --model "<active_model_id>" --label polish`. Snapshot all comparison inputs and potential destinations at Gate 1. Freeze `regression-plan` and run `position-check` on the unchanged baseline.
   - Run Stages 4 and 5, including the independent checks and comparison. For an explicit render-only request with pending placeholders, skip Stage 4 and keep all applicable Stage 5 checks. Deliver the verdict without an unarchived `IMPLEMENTATION_LOG.md` or `archive-round`. If no change resulted from a planned polish, report that fact. For a plan still pending, follow the resumption or author-approved abandonment procedure above.
5. **Synthesis from verified reports.** Read all reports and the root and legacy `DEFERRED_BACKLOG.md` files. Honour author approvals and rejections.
   - If `totals.proposed + totals.approved == 0` and no research attempts require assessment, resolve pending items before disposition. Without authorised rendering skip planning, snapshot and edits. Log rejections and deferrals. Report submission and render readiness, including `PLACEHOLDER_STATUS`. Use `--label converged` only after a verified review or comparison with passing comprehension and resolved scientific checks for retained claims. Use `--label reviewed` for holds. Use `--label rejected` only for actual rejections, repeating the authorised `--manuscript` and applicable `--external` paths for standalone reports.
   - For explicit render-only work after rejection, confirm scope, take the full snapshot, run `regression-plan` and `position-check`, then Stage 5, including logging and archival. Skip prose edits.
   - Consult [migration](../../shared/references/migration.md) only for earlier partial workflows.
   - For active verified reports or research attempts requiring assessment, build `<run_dir>/SYNTHESIS_PLAN.md` before editing. Include three parts.
     1. **Conflict resolution.** Resolve every conflict detected by inventory or independent review. For a disputed cut (CUT or EXT `prune_cut`), run SCR, TOOL or EXT verification before deciding what belongs at Gate 2. A RES proposal supporting its linked CUT transfer has one implementation owner. In four-way comparisons, show the preferred argument, strongest objection, disagreements and any hybrid. Resolve relevant holds and prerequisites before editing.
     2. **Execution order.** Map each proposed or approved `Rec-ID` to Stages 1–5. Route `REV-*`, `TOOL-*`, `OPEN-*`, `EXT-*` and `adjacent_insight` by action. Keep `render_figures` off unless explicitly requested.
     3. **Budget and safeguards.** List computation, tool patches, snapshots, caps, spelling and how to report numbering problems. Include any external files or workbook dependencies that need separate synchronisation.

### Gate 1 — User Approval & Pre-Edit Safety Snapshot
For current reviews show `deep/POSITIONING.md`, the preferred scientific claim and its strongest alternatives. Resolve costs, dependencies and lost strengths with the author. Include approval for Stage 1 experiments, compute auditors and contingent comparison readers. In `regression-plan` record `--thesis`, `--authority` and `--approval` where applicable. Name each `--experiment`, its `--tests-claim` targets and any explicit `--optional-experiment` before running analyses. To patch an approved analysis script before Gate 2, include it as both `--companion` and `--stage1-script`.

Link `SYNTHESIS_PLAN.md` when present. Summarise conflicts, template choice, major edits, cuts and compute. Obtain approval before proceeding, within the explicit autonomy rules above.
- **If the user rejects or defers all cards at Gate 1**, skip edits and preserve the decisions. For unchanged convergence, every proposed or approved card must have a checked disposition. A live rejection settles that card. For transfers, rejection or deferral in a complete validated `deep/receipts.json` also counts. Use `--label reviewed` for other unresolved work, including a deferral recorded only in the log. Never mark a deferral as a rejection. See [unchanged drafts](../../shared/references/regression.md#when-the-draft-stays-unchanged) for verified experiments.

After approval, snapshot every input for comparison and every file to create or modify. Include original renders, figure files, bindings, the active archive (`CUT_FINDINGS.md` or `SHELVED_RESULTS.md`) and all current or planned supplements. Include tool source, docs, `CITATION.cff` and tests for tool patches. Keep the reports directory in the command so recovery can check local locks.
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" snapshot \
  --files "<draft_path>" ["<supp_path>" ...] ["<refs_path>"] "<shelved_path>" \
  ["<numbers_json>"] ["<render>" ...] ["<figure>" ...] ["<cover_letter>"] \
  ["<reporting_summary>"] ["<figure_spec>"] ["<response_to_reviewers>"] \
  ["<scripts_or_tool_files_to_edit_or_create>" ...] \
  --reports-dir "<run_dir>" --out "<run_dir>/backups/<YYYYMMDD_HHMMSS>"
```
Record the printed rollback command with its original `--reports-dir`. Before restoring, verify the backup and inspect a `--dry-run` preview. Separately check for later writes that need preservation. Stop on corruption or ambiguity. Before edits, run `regression-plan` using this snapshot, the exact main draft, all supplements, visuals, companions and editor identities as described in the [comparison protocol](../../shared/references/regression.md). Keep the panel, auditor and independent comprehension readers separate. Stop if the snapshot, coverage, independence or approval is missing.

---

### Stage 1 — Science First (Verification, Rescues & New Analyses)
*If no computation was approved, skip only the compute work. Run the pre-edit `position-check` in step 6 before proceeding to Stage 2.*

For prior research, `regression-plan` imports the experiments and targets. Never run these a second time as part of routine synthesis. Include each sealed outcome and exact finding on the line after its marker, audit afresh and reassess through steps 3–6. See [research handoff](../../shared/references/research.md#revision-handoff). A change of question or evidence requires fresh scope.

1. Run approved work in this order.
   1. Fix verified result-affecting bugs and `default_param_drift` from `/ms-tool` or `/ms-ingest`. Rerun affected evaluations and unit tests.
   2. Run `/ms-scrutinize` and external `compute_verification` actions. Fix verified analysis bugs and run sensitivity checks. For an approved `false_falsification_check`, independently reproduce the external pilot or reanalysis.
   3. Run approved `/ms-rescue` analyses for `rescue_candidate` items.
   4. Run approved new analyses from `/ms-expand`, `/ms-novelty`, `/ms-peer-review`, `/ms-open` and `/ms-ingest`, including `novelty_analysis`, `rebuttal_experiment`, `major_revision_blocker` and `new_analysis` cards.
2. Give each script one question. Test assumptions, bounds, missing inputs and negative controls. Record raw inputs, denominators and subgroups. Respect the approved compute budget.
3. Before changing bindings or prose have a fresh read-only compute auditor check every new script and output against the 9-point `/ms-scrutinize` checklist, including Axis 9. Flag failed or inconclusive evidence.
4. In `<run_dir>/EXPERIMENT_LOG.md` mark each result before its text, including `NOT_RUN`. Include its ID, script, raw and rounded values, units, denominators, test, outcome and audit verdict. Use `CONFIRMED`, `PARTIAL_OR_NARROWED`, `FALSIFIED`, `NULL`, `UNEXPECTED` or `NOT_RUN`.
5. **Gate 2.** Confirm placement in Main, Supplement or `SHELVED_RESULTS.md` and record decisions in the log. Apply the agreed autonomy limits. Follow [positioning](../../shared/references/positioning.md) for `regression/reassessment.json`, including `quantities` and `source_quote` for verified numeric findings. Check retirements and dependencies. A material change reopens comparison even under `--autonomous`. Preserve the incumbent if tenable, compare finalists blind, disclose disagreements and get a new author decision.
6. Run `python3 "<plugin_dir>/shared/scripts/report_tools.py" position-check --reports-dir "<run_dir>"` even without experiments. Require a ready decision **before** changing the manuscript, bindings, figures or builds. Preserve the frozen evidence and approval. Renew a changed decision only with actual fresh author confirmation against the original baseline.

---

### Stage 2 — Apply approved evidence placement

Check the joint editorial assessment in `deep/SUMMARY.md` before Gate 1. Treat rankings as advice. Resolve incompatible changes explicitly before applying a combined plan. Use [the six-direction protocol](../../shared/references/placement.md). Re-evaluate the combined word budget, scientific scope and dependencies after Gate 2. A transfer has one CUT owner. Preserve related RES, STR and EXT evidence, but act once. Protect disconfirming controls and material limitations. Defer stale, disputed and unverified promotions. Group moves so author rejections are respected and no linked findings disappear.

- For main_to_supplement and supplement_to_main, preserve the full evidence and exact precision. Keep necessary qualifications in Main. Trim redundant copies only after verifying the destination.
- For archive_to_main and archive_to_supplement, record the prior reason for shelving when known, mark it undocumented otherwise, and verify against current data. Preserve historical text with a restoration entry and CUT ID. Restore methods and citations too.
- For main_to_archive and supplement_to_archive, follow the verbatim procedure below before removing content. Separate archival moves from direct deletion of filler.
- In coordinated reviews, record every passed move as applied, deferred or rejected in `deep/receipts.json`. Include any required `retained_claims` and `claim_qualifiers` from the placement protocol. Keep these obligations through every repair. Finish approved transfers in Stage 3 and check receipts after each change.

### Scope pruning and archival procedure
*(Execute before structural/prose edits so cut text is never rewritten.)*

1. Archive only approved `main_to_archive` and `supplement_to_archive` transfers in coordinated reviews. For older standalone reviews apply this procedure to approved substantive `CUT-*` or `EXT-*` `prune_cut` items, including `LENGTH_LIMIT`, `OFF_STORY`, `DENSITY_OVERLOAD`, `REVIEWER_RESERVE`, `LOW_POWER_OR_UNRELIABLE` or `GENERAL_BLOAT` marked to archive. Exclude moves to the supplement or displays. Retain every `MUST_RECONCILE_OR_QUALIFY` control that limits a retained claim.
   - Append **verbatim** cut content to `<manuscript_dir>/SHELVED_RESULTS.md` (or existing `CUT_FINDINGS.md` if migrating in place) using [report_contract.md](../../shared/references/report_contract.md) §4's metadata header.
   - Remove the passage and apply its 4-point ripple adjustments (first-use acronym expansions, Abstract/Discussion mentions, display anchors).
2. Delete pure-prose `GENERAL_BLOAT` (zero unique findings, numbers, or reusable citations) cleanly without shelving.
3. For approved `remove_orphaned_reference` items, verify `0` remaining in-text citations across Main Text, Legends, Methods, and shared-bib Supplement before deleting.

---

### Stage 3 — Structure, Literature, Results, Peer-Review & Figure Placeholders
Apply the approved direction throughout the submission. Preserve disconfirming results.

1. Reorder, merge or split sections as approved. Apply STR and EXT `structure_move` actions and CUT transfers. Update the supplement contents and preserve exact precision. Follow [section_guidelines.md](../../shared/references/section_guidelines.md) for titles and subheadings.
2. Recheck novelty for changed claims using [the literature protocol](../../shared/references/literature.md). Use relevant installed search integrations first. For LIT, CON and EXT `add_citation` items, verify existence, bibliographic identity, a resolvable source and direct support for the wording. Record the passage, version and claim-specific search evidence. Complete all four checks on `NEEDS_4_LEVEL_VERIFICATION` items before citing. Prefer primary evidence. Defer unresolved cases.
3. Integrate approved Gate 2 findings, consistency fixes and responses. Preserve exact values, units, denominators and `{{placeholder}}` tokens in `*.template.md`. Align Methods defaults, CLI examples, scaling claims and Code Availability with the authorised tool changes. Check packaging, paths, tests and `LICENSE` or `CITATION.cff` when affected. For approved rebuttal changes, verify any `r1_reserve_match` against `SHELVED_RESULTS.md` and update `RESPONSE_TO_REVIEWERS.md` in External Rebuttal Mode.
4. Insert approved FIG or EXT `figure_change` designs as `<!-- FIGURE-PLACEHOLDER: Fig. N | status: pending-render -->` blocks. Follow `report_contract.md` §3 and align `Fig. Na` callouts, `COVER_LETTER*.md`, `REPORTING_SUMMARY*.md` and `FIGURE_SPEC.md` without rendering images. Prefer small edits. For at least five cards or drafts over 25 KB, delegate disjoint files in parallel within the authorised worker budget. Edit `draft.md` sequentially, one writer at a time and at most two or three sections per assignment.

---

### Stage 4 — Unified Density, Clarity & Voice Pass (`scidedense` + `/sciwrite` + `/humanizer`)

For runs with `deep/CLARITY.md`, follow [the clarity protocol](../../shared/references/clarity.md). Resolve conflicts with shortening at Gate 1. Apply only approved recommendations. Preserve indispensable explanations even if they cost words. A reader preference alone never authorises an edit. Verify any changed number or inference independently. Reread each revised passage with its neighbouring text and check the intended takeaway.

Load [writing_contract.md](../../shared/references/writing_contract.md) §§2–5. Use `/sciwrite` and `/humanizer` where useful and installed. Limit changes to authorised text, including approved EXT clarity edits and placeholder titles and legends. Full-body polish requires explicit scope.

- Observe all eight semantic and provenance locks. Never apply the humanizer to archival Supplement prose.
- Treat density flags as prompts for human inspection. Only apply approved lossless moves into displays or a pre-edit snapshotted `SUPPLEMENTARY*.md`, preserving verbatim numbers and controls. Under `--strict-no-numeric-change` polish keep numbers in place. Never move a result solely to meet a style diagnostic.
- On long drafts or across multiple reports, delegate at most two sections at a time in sequence. Supply the agreed style and word limits.

---

### Stage 5 — Final verification and optional figure rendering
1. **Check numbering without changing it.** Run the read-only check below. Inspect `HARD_INVARIANTS.sequential_order_issues`, every callout’s target, and any dependent captions, workbooks, figures and supplements. Report original locations and unresolved references. Leave the existing identifiers intact. Do not generate or run a replacement script. If the author supplies corrected files, repeat the evidence and rendering checks.

```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" preflight \
  --draft "<draft_path>" [--supp "<supp_path>" ...] [--refs "<refs_path>"] \
  --strict-crossrefs --json
```

2. **Check the diff.** Enforce verified venue caps and report unresolved requirements.
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" audit-diff \
  --before "<backup_dir>" --draft "<draft_path>" [--shelved "<shelved_path>"] \
  [--supp "<supp_path>" ...] [--refs "<refs_path>"] [--numbers "<numbers_json>"] \
  [--max-main-words <N>] [--max-abstract-words <N>] [--max-legend-words <N>] \
  [--max-ed-legend-words <N>] [--spelling <auto|uk|us>] [--allow-spelling "<term>"] \
  --strict-crossrefs [--strict-no-numeric-change]
```
For a run with a deep plan also run `python3 "<plugin_dir>/shared/scripts/report_tools.py" review-receipts --reports-dir "<run_dir>" --before "<backup_dir>" --receipts "<run_dir>/deep/receipts.json"`. Include every passed transfer ID. Use `{}` for this audit when none passed. A receipt failure blocks closeout. Resolve any `implementation_log_checks` and `diff_audit` warnings with an independent diff against the snapshot, including rejected or deferred changes and prerequisites. Recheck exact placement, provenance, references, qualifications, duplication and disappearance manually in Step 4.

For authorised builds, regenerate the current version from its exact template inputs. Record template, build and output identities. Flag stale or missing renders. Run relevant `verify_*.py` checks and the tool’s unit and smoke tests for TOOL or EXT tool fixes.

3. **Render only on explicit `--render-figures`.** After Steps 1–2 and before Step 4, run [ms-figures](../ms-figures/SKILL.md) Mode 2 (`render`) on final placeholders. Stage outputs in isolation. Inspect PNG and final vector or PDF at reading size before replacement. Update image links and legends, then repeat Step 2.
4. **Check integrity and comprehension independently.**
   - Give a fresh read-only Diff & Integrity Auditor the snapshot, edited files, `audit-diff` output and any `SYNTHESIS_PLAN.md` and `EXPERIMENT_LOG.md`. Gate 2 placements supersede the earlier plan. Check approved and rejected actions, including tool changes. Compare defaults to Methods and panel letters to figure sources.
   - Trace `vanished_dropped_tokens` and `added_tokens` to primary evidence, approved corrections, experiment records, the archive or justified duplication. Resolve `count_reduced_dropped_tokens` and check each Rule 2 move against the Supplement snapshot. Verify exact precision, complete controls, unchanged archival prose, all eight writing locks and the rendered legends.
   - **Whole-manuscript retest after prose changes, supplement edits or figure revisions.** Prepare `regression/key-i.json`, including figure dispositions, before `regression-map`. Review the matches and run `regression-open` under the [regression protocol](../../shared/references/regression.md). Repeat the [whole-paper test](../../shared/references/comprehension.md) and [contribution, recall and independent opening tests](../../shared/references/contribution.md). Keep both whole-paper readers and all opening readers separate from one another, the editor, previous readers, comparison panel and adjudicator.
   - Give the abstract reader only the title and complete abstract as an inline excerpt, including subordinate sections and limitations. Strip internal build-spec bullets. After locking the first accounts, locate unexplained terms, missing baselines, crowded numbers and tangents. Check protected keeps and moves, including deferred proposals. A misleading abstract or material failure to explain a result is `MAJOR`. Missing independent coverage is inconclusive. Both prevent storytelling sign-off.
5. **Compare the actual drafts.** Check `regression-status`, save retest accounts in `round-i/readers.json` and collect A/B readings. Use `regression-lock` before exposing history. The independent auditor may now adjudicate. Reconcile retired claims and new findings against the data. Quote surviving operands of every numerical alert from the correct changed occurrence, including on withdrawal. Address every objection and lost strength. Document `direction` and `alignment` as required in `decision.json`. Run `regression-finish` and inspect its state.
   - On `repair`, fix authorised `BLOCKER` or `MAJOR` findings and repeat the applicable numbering, build, diff, transfer and reader checks. Keep numbers in place during strict polish unless the author approves Supplement moves. Allow at most two repair rounds across Stage 5. Compare against the same original after each repair. Declare returning comparison readers informed. Use fresh independent retest readers and a new auditor. Link recurring objections and reassess any restored candidate.
   - Preserve scientific corrections. On `withheld`, report the hold and rollback instructions. Never describe a tie or unresolved trade-off as an improvement. Require `regression-check` to pass before comparative sign-off. Historical replay alone gives no new approval.
6. **Log and archive completed synthesis.** In report synthesis mode, map every ID to `IMPLEMENTED`, `REJECTED`, `DEFERRED` or `BLOCKED` with evidence in `<run_dir>/IMPLEMENTATION_LOG.md`. Update `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md` for unresolved items, external synchronisation, pending placeholders and settled decisions under `report_contract.md` §1.

Archive reports and logs together. Preserve `deep/`, `regression/`, `backups/`, `run_meta.json` and the shared backlog. Never archive a pending comparison. Use `--label reviewed` for a closed withheld or abandoned comparison.

```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" archive-round \
  --reports-dir "<run_dir>" [--keep-file DEFERRED_BACKLOG.md]
```

Retry an interrupted move with the same command. Preserve conflicting files in the run and pending archive for reconciliation. Check the published `history/round_*/manifest.json` and `manifest.sha256`. Earlier unsealed evidence cannot grant fresh approval. For a successful comparison rerun `regression-check` after relocation.

---

## Final report

1. State the mode and scope. Link archived reports, `IMPLEMENTATION_LOG.md` and any `DEFERRED_BACKLOG.md`. Identify polish-only work explicitly.
2. Summarise `EXPERIMENT_LOG.md` outcomes, changed claims, shelved findings, unresolved evidence, structural edits, citations, tool and packaging changes, figures and prose. Flag uncommitted changes in separate repositories.
3. Give `audit-diff` results, including `HARD_INVARIANTS`, quantities, `{{placeholder}}` accounting, counts and `STYLE_DIAGNOSTICS`. Report local checks, tool tests and fresh integrity, opening and whole-paper verdicts. For completed comparisons link `regression/REGRESSION.md` and `regression/STRENGTHS.md`. State which draft you would submit tomorrow and why. Include changes by dimension, repairs, trade-offs and any withheld sign-off. For unfinished work give the status and resumption path.
4. Identify pending `<!-- FIGURE-PLACEHOLDER -->` blocks for `/ms-figures render`, `EXTERNAL_SYNC_REQUIRED` work and any `build.py` rebuild needed for templates. Give the backup path and exact `report_tools.py restore` command with the original reports context. If backup integrity is uncertain, flag it and withhold rollback advice.
5. Check `report_tools.py config check --action plugin --reports-dir "<run_dir>"`. Only if enabled, optionally log actual friction to `<run_dir>/skill_feedback/ms-synthesize.md` under `report_contract.md` §5, list feedback files and suggest `/ms-evolve`. Never edit `<plugin_dir>`.
