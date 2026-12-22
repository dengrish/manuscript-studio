---
name: ms-format
description: >-
  Opt-in mechanical Markdown formatting for scientific manuscripts. Preview
  headings, captions, display prefixes, abstract boundaries and reference
  structure. Preserve prose, scientific meaning, numbers and citations. Check
  permissions, take a snapshot, use audit-diff --strict-format and obtain
  an independent diff review. Never edit during a read-only review.
---

# /ms-format

Resolve `<plugin_dir>` from the realpath of this skill file via `Path(skill_file).resolve().parents[2]`. Read [manuscript_format.md](../../shared/references/manuscript_format.md) and [report_contract.md](../../shared/references/report_contract.md) first. Substitute actual paths in the examples. Omit unused options and repeat `--supp` once per supplement.

## 1. Identify the sources and check permission

Use the authorised manuscript bundle. Format the editable `*.template.md` source when present. Leave the compiled copy and `numbers.json` unchanged. Preserve existing work. Check inventory for an unfinished review, comparison or edit before creating a run. Do not format during `/ms-review` or `/ms-studio --review-only`.

`--dry-run` for this skill means read-only inspection through step 2. It creates no folders, backups or edits and can run under a write lock. Otherwise require authorisation for formatting and check the manuscript lock **before any write**. Use the original run path, or the reports root before creating a standalone run. Also check the local `manuscript_reports` roots of all targets, including linked and resolved locations. Any denial or error stops the edit.

```bash
TOOLS="<plugin_dir>/shared/scripts/report_tools.py"
python3 "$TOOLS" config check --action manuscript --reports-dir "<run_dir_or_reports_root>"
```

## 2. Preview the changes

```bash
python3 "$TOOLS" preflight --draft "<draft_path>" --supp "<supp_path>" \
  --refs "<refs_path>" --numbers "<numbers_json>" --json
```

Include any verified word, spelling and cross-reference options here and on the subsequent audit. Record pre-existing blockers and the proposed changes by location. If no safe changes are needed or this is a dry run, report that and stop.

- **Sections.** Normalise heading levels and trailing ATX hashes without changing the hierarchy. Place `<!-- END-ABSTRACT -->` on its own line only at a clear boundary before an unheaded Introduction. Keep all abstract subsections, including adverse validation results. Leave uncertain boundaries for author review.
- **Captions.** Preserve each image, title, caption, notes, panel labels and anchors as a unit. Where unambiguous use `**Fig. 1 | Title.** Legend...`, `**Extended Data Fig. 1 | Title.**` or `**Table 1 | Title.**`. Preserve venue conventions, div attributes and linked targets. Flag missing assets. Never invent content or convert a missing image into an assumed placeholder.
- **References.** Expand an unambiguous `ED Fig.` prefix or adjust a References heading. Leave ambiguous shorthand, citation groups, identifiers and order intact. Handle requested renumbering separately under [the remapping procedure](../../shared/references/manuscript_format.md#renumbering).
- **Tables.** Correct only unambiguous separator errors. GFM needs escaped literal pipes even inside backticks. Verify the cells against the original data and check the rendered result. Preserve mathematical meaning, including the distinction between `\lvert x\rvert` and `\lVert x\rVert`. Defer changes to formulas or uncertain cell boundaries.
- **Do NOT repair pre-existing unclosed** fences, display math, comments or placeholder blocks in this pass. Flag them and defer affected edits. Changing a parser boundary, including the scope of a nested References heading, can expose or hide evidence.

## 3. Snapshot and edit

Use the authorised active run or, for a standalone job, `init-run --reports-root "<manuscript_dir>/manuscript_reports" --agent "<agent>" --model "<model>" --label ms-format`. Keep one writer, a separate trusted copy and a fresh `<backup_dir>` such as `<run_dir>/backups/pre_format_<timestamp>`. Include the draft even for supplement-only edits, every supplement, reference input, binding registry and any other target. Avoid aliases for the same file.

```bash
python3 "$TOOLS" config check --action manuscript --reports-dir "<run_dir>"
python3 "$TOOLS" snapshot --reports-dir "<run_dir>" --out "<backup_dir>" \
  --files "<draft_path>" "<supp_path>" "<refs_path>" "<numbers_json>" --json
```

Stop on failure or unexpected source drift. Keep the returned `restore_command` and manifest. Check each live input against the snapshot before editing. Apply only the previewed structural changes. Preserve prose, scientific notation, units, code, citations, template tokens and bindings. Track the expected post-edit bytes of each target.

## 4. Audit and recover safely

```bash
python3 "$TOOLS" audit-diff --before "<backup_dir>" --draft "<draft_path>" \
  --supp "<supp_path>" --refs "<refs_path>" --numbers "<numbers_json>" \
  --strict-no-numeric-change --strict-format --json
```

1. Check `audit_scope` for all expected paths and roles. Inspect `numeric_diff` including `meaning_checks`, `template_placeholder_diff`, `template_binding_comparison`, `changed_bindings` and `new_blockers`. Investigate warnings. Missing JSON, untracked bindings in a template or incomplete coverage leave verification open. If the sole failures are unchanged `preexisting_blockers`, confirm them against the baseline and report the failed gate without reverting solely for those issues.
2. Obtain a fresh read-only Format Diff Auditor under the shared procedure. Compare each changed line to the manifest's saved copy and inspect the rendered result. Check original claims and qualifiers, signs, units, comparisons, citation targets, link destinations, captions, tables and paragraph boundaries. Require an independent account of any changes beyond formatting. If unavailable, report verification pending.
3. **Roll back a regression only when safe.** The audit command does not undo edits. For new blockers, numeric or binding changes, or an unintended content change, pause writes and inspect the backup and **every** live target, including untouched files. Stop on corruption, unexpected edits or permission changes. Preserve both versions for reconciliation. Follow [recovery instructions](../../shared/references/manuscript_format.md#snapshots-and-recovery) for interrupted transactions.

```bash
python3 "$TOOLS" restore --backup "<backup_dir>" --reports-dir "<run_dir>" --dry-run --json
```

Inspect proposed overwrites and removals. Only if the backup is trusted and each target still matches the expected edit or untouched baseline, use the saved restore command in the original reports context without `--dry-run`. Verify restored files against the baseline. Recheck any corrected attempt from a fresh snapshot.

## 5. Close out

Report affected files and changes, deferred ambiguities, audit and independent review results, remaining blockers, backup and exact restore preview. For concrete plugin friction only, follow [the feedback rules](../../shared/references/report_contract.md) before appending to `<run_dir>/skill_feedback/ms-format.md`. Skip feedback under a plugin write lock.
