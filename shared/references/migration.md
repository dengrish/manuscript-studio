# Reading earlier reviews

Use this guide for an explicitly selected earlier run. Keep the original plans, reports, receipts, hashes, decisions, archives and settings intact. Never infer authority to edit from old reports. Old votes, arrangement decisions, filenames and workforce sizes have no weight in a new assessment.

## New work in 0.25.0

For [autonomous research](research.md), begin with a new review. Earlier plans lack the original paths needed to recheck permission. A run started with `--review-only` remains limited to reports. For an open investigation, use `research-status` on the original run before inventory. Resume the existing reservation and budget. Close research before revision or archival.

## New work in 0.24.0

Use a fresh run. Dispatch 4 records unresolved objections, claim-specific evidence and search versions. A completed dispatch 3 review can be inspected as historical evidence. Do not backfill missing reviews or attestations. New comparisons use `approval_version: 1`. Copy the current `lock_id` into the independent decision after `regression-lock`. Adding a specialist report, even the first one, changes the locked input. If publication stops between the verdict and the two output files, retry `regression-finish` with the original evidence. If that is impossible, use `regression-abandon --reason "<reason>"` in the original run and preserve the incomplete record.

Remove automatic numbering commands from existing workflows. `renumber --dry-run` remains a read-only diagnostic. Run preflight and review affected sources manually. Keep special file metadata in a separate backup.

## Identify what was checked

First inspect `run_meta.json` if present and, for coordinated work, `deep/plan.json`. Standalone records created in 0.23.0 use `records_schema: 2`. Coordinated plans in 0.23.0 use schema 7 with `dispatch_version: 3`. These numbers describe different records. Two schema 7 runs can have different safeguards.

~~~sh
TOOLS="<plugin_dir>/shared/scripts/report_tools.py"
RUN="<original_run_dir>"
python3 "$TOOLS" inventory --reports-dir "$RUN" --json
python3 "$TOOLS" review-status --reports-dir "$RUN"
python3 "$TOOLS" review-finish --reports-dir "$RUN" --check
~~~

Use `review-status` only for coordinated runs and `review-finish --check` only on a completed review. For a comparison inspect `regression-status` and use `regression-check` on a completed comparison. Run these commands only while the recorded inputs remain authorised. For active standalone records, give strict inventory each relevant `--manuscript` and, for intake, each `--external` path to compare live hashes.

- **Historical seals.** A completed review with dispatch version 2 or the supported earlier format without that field can return `state: historical` and `historical_only: true`. This checks the recorded digests under the old exclusions. It grants no current approval. The 0.21.0 seals excluded every Status-like line, even in fenced examples. Dispatch version 2 in 0.22.0 excluded live Status fields. Inspect the actual dispositions separately. The historical seal cannot establish that draft and final scientific judgements matched under today's checks.
- **Archived records.** Point commands at the original run directory. Preserve the whole history, including any `manifest.json` and `manifest.sha256`. For an archived replay inspect `archived` and `changed_or_missing_sources`. A record can verify even when the manuscript has since changed. If an old archive lacks sufficient evidence for automatic replay, report the gap. Never manufacture a manifest, copy reports back to the active folder or rewrite receipts to obtain a pass.
- **Earlier comparisons.** A historical comparison may lack sealed author decisions or destinations for approved transfers. Do not reuse the old verdict for a current revision. For new work follow [revision checks](regression.md) and [transfer records](placement.md), including companion files and every applicable disposition in `deep/receipts.json`.
- **Open work.** Inspect the indicated resume step before starting any overlapping edit. Continue an unfinished assignment only under its own recorded rules where supported. If the record is incompatible, retain the gap and use a separate run to recheck the affected work. Keep genuinely independent readings intact. Never replace a dissent with an approval or silently convert a legacy run.
- **Older standalone reports.** A warning about absent verifier attribution leaves independence unestablished. Verify the record independently before relying on it. If two versions have the same basename, use exact authorised paths. Preserve any conflicting or truncated original and obtain a fresh report where necessary.

## What earlier plans covered

- **Frozen schema 7 before dispatch version 3**. Retain the original claims, priorities and comparison records. Recheck consequential prose and tables, worker exposure, search coverage, dependencies and transfer destinations before relying on them. A completed historical review needs a fresh plan for current approval.
- **Frozen schema 6**. Keep the two original scientific comparisons where allocated, the original register, disposition rules and judgment format. Reassess unrecorded dependencies manually when using historical claims. Never imply that older releases verified fresh reader receipts or numerical meaning.
- **Frozen schema 5**. Keep the existing worker schedule and original checks. It compared four presentations without requiring independent scientific theses. Start a new review for the positioning challenge. Do not retrofit it onto a sealed synthesis.
- **Frozen schema 4**. Keep the original scheduler, opening keys, clarity comparisons, seals and transfer records. Its receipts do not certify changes against a snapshot. Review them independently before relying on them. Start a new run for verified destinations and editorial priorities.
- **Frozen schema 3**. Retain the whole-paper comprehension verdict, private key, checks and output hashes. Earlier reviews do not establish the distinct contribution or opening verdicts. Use a new run to assess these.
- **Frozen schema 2**. Preserve its claim, competition and section checks. No whole-paper verdict was collected. Start a fresh run for a comprehension assessment. Never infer a pass from an old review.
- **Frozen schema 1**. Preserve its original plan, receipts, `claims.md` matrix and optional shorter and section targets. Retain the original seals. Never retrofit new tasks or manufacture new-format evidence. Start a separate run to obtain claim-level or architecture checks. A historical archive can be read without treating its checks as current verification.
- **Earlier partial workflows**. Legacy Wave 1, Wave 2, `--one-wave`, `--skip-polish` and `--label wave1` appear in old records. They are historical labels. No partial workflow can authorize a new Studio revision. Inspect the old implementation and experiment logs for pending items. If the author rejected all remaining actions, preserve the rejections and skip edits. Use a fresh complete review before applying any remaining proposals. Never infer an outstanding polish or rendering request.
- **Flat directories**. Read only an explicitly named flat report directory, preserving old backups, logs, locks and the shared deferred backlog. Use `archive-round --only` solely for separately authorised maintenance. Do not combine source versions. A new review always uses a new run folder.
