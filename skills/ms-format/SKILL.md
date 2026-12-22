---
name: ms-format
description: >-
  Opt-in mechanical Markdown normalizer for scientific manuscripts. Converts a
  draft and companion files to the canonical manuscript-studio format
  (headings, bold pipe-delimited captions, explicit Extended Data/Supplementary
  prefixes, END-ABSTRACT delimiter, and clean References structure)
  under strict write-lock, pre-edit SHA-256 snapshot, and zero-number-mutation
  (audit-diff --strict-no-numeric-change --strict-format) verification. Never rewrites prose,
  changes scientific claims, alters numbers, or runs during read-only reviews.
---

# `/ms-format` — Mechanical Manuscript Markdown Normalizer

Safely normalize an existing or imported Markdown manuscript (and optional Supplements) into the canonical `manuscript-studio` format so word counts, legend caps, cross-reference checks, and downstream review skills operate cleanly with zero format drift. **Strictly mechanical formatting only — never rewrites prose, alters numbers, or changes scientific claims.**

*(Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md`; see `report_contract.md` §0 for cross-agent tool mappings.)*

Read [manuscript_format.md](../../shared/references/manuscript_format.md) and [report_contract.md](../../shared/references/report_contract.md) before starting.

## Non-Negotiable Guardrails

1. **Write-Lock First (Never Runs in Read-Only Mode):** Before modifying any file (unless `--dry-run` was explicitly requested), check `report_tools.py config check --action manuscript --reports-dir "<reports_dir>"`. If exit code != `0`, **STOP IMMEDIATELY** without creating a run folder or modifying any file. Never invoke `/ms-format` during `/ms-review` or `/ms-studio --review-only`.
2. **Zero Prose, Number, Citation, or Template Mutation:** You may ONLY normalize Markdown structural formatting (heading levels, `<!-- END-ABSTRACT -->`, caption syntax, explicit display-item prefixes, panel-label formatting, trailing ATX hashes, table column alignment, and References heading syntax). You are **strictly forbidden** from rewording sentences, summarizing, cutting content, altering/rounding any number, touching `{{placeholder}}` tokens, or reordering citation, Supplementary Note, or Supplementary Table IDs (use `report_tools.py renumber` only when explicitly requested).
3. **Mandatory Snapshot + `--strict-no-numeric-change --strict-format` Auto-Rollback Gate:** Before writing a single byte, create a SHA-256 pre-edit `snapshot` of every target file. Immediately after formatting, run `report_tools.py audit-diff --strict-no-numeric-change --strict-format`. If **any** numeric token or `{{template}}` token shifts, first check that every live snapshot path still matches the expected post-format bytes or untouched baseline. On unexpected drift stop and preserve both versions for reconciliation. Otherwise **immediately roll back** via `report_tools.py restore --backup "<backup_dir>"` and report the failure.
4. **Template-Source Priority:** If a sibling `*.template.md` exists alongside a build-rendered `.md`, format the `*.template.md` source (never overwrite a compiled `.md` out from under `build.py`).

## Options
- **Default:** Preview detected format deviations via `preflight`, confirm with the user (unless invoked directly for formatting or under `/ms-studio --autonomous`), snapshot, normalize mechanically, verify with `audit-diff --strict-no-numeric-change --strict-format` + fresh diff auditor, and report the rollback command.
- **`--dry-run`:** Inspect the manuscript with `preflight` and print the exact proposed mechanical normalizations without modifying any file (safe even when `allow_manuscript_edits` is `false`).

---

## Procedure

### Step 1 — Discovery, Write-Lock Check & Baseline Preflight
1. Locate the manuscript bundle (`draft.md` or `*.template.md`, `SUPPLEMENTARY*.md`, `REFERENCES*.md`, `numbers.json`).
2. Unless `--dry-run` was requested, enforce the manuscript write lock FIRST (inheriting root `<manuscript_dir>/manuscript_reports/studio_config.json`):
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" config check \
  --action manuscript --reports-dir "<run_dir_or_reports_root>"
```
   - If exit code != `0`, **STOP IMMEDIATELY** and display the lock output.
3. Run read-only `preflight` to detect format-conformance warnings and baseline invariants:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" preflight \
  --draft "<draft_path>" [--supp "<supp_path>" ...] [--refs "<refs_path>"] \
  [--numbers "<numbers_json>"] [--allow-spelling "<term>"]
```
4. Inspect the manuscript against [manuscript_format.md](../../shared/references/manuscript_format.md) and list concrete mechanical normalizations needed:
   - **Section headings & Abstract boundary:** Normalize Pandoc all-H1 top-level sections (`# Abstract`, `# Results`, `# Methods`) to `# Title` + `##` sections (shifting nested headings down by one level if needed); strip trailing ATX closing hashes (`## References ##` -> `## References`); insert `<!-- END-ABSTRACT -->` on its own line between the Abstract paragraph and unheaded Introduction paragraphs on *Nature*-style drafts lacking `## Introduction` (only when the boundary is unambiguous—otherwise ask the user).
   - **Canonical display-item captions, panel labels & Pandoc `:::figure` divs:** Convert heading-style (`### Fig. 1 | Title` + legend paragraph), bullet-list (`- **Figure 1 | Title.** ...`), bare-bold (`**Fig. 1**` + paragraph), or Pandoc `:::figure` fenced divs into canonical `**Fig. 1 | Title.** Legend...` / `**Extended Data Fig. 1 | Title.** Legend...` / `**Supplementary Fig. S1 | Title.** Legend...` / `**Table 1 | Title.**` captions (or `<!-- FIGURE-PLACEHOLDER -->` when unrendered) and normalize multi-panel breaks (`**a**,`, `**b–c**,`) without altering a single word of the caption text. Report any missing local figure asset paths surfaced by `preflight` rather than inventing image files.
   - **Unambiguous display-item prefixes:** Expand `ED Fig.` / `ED Table` shorthand to `Extended Data Fig.` / `Extended Data Table`; disambiguate bare `Table N` references inside `SUPPLEMENTARY.md` that clearly point to `Supplementary Table N` (verify each occurrence directly before editing—never guess if a real main `Table N` exists).
   - **Broken GFM table column counts:** Fix obvious missing/extra pipe separators and escape unescaped LaTeX absolute-value/norm pipes inside table cells (`$|...|$` → `$\lvert...\rvert$` or `$\|...\|$`, per `manuscript_format.md` §6) without changing cell values. **Do NOT repair pre-existing unclosed code fences, `$$` math blocks, HTML comments, or level-4 `#### References` headings inside a `--strict-no-numeric-change --strict-format` pass**—closing an unclosed block shifts parser boundaries and reveals previously hidden numbers, guaranteeing a numeric-diff rollback; instead report those structural syntax errors to the user for explicit repair first.
5. If **zero** mechanical normalizations are needed, report that the manuscript already conforms to `manuscript_format.md` and stop with zero file edits. If `--dry-run` was requested, present the exact list of proposed mechanical normalizations and stop.

### Step 2 — Pre-Edit SHA-256 Snapshot
Include the original numbers file whenever using `--numbers`. List every supplement and reference input. Verify the intended files still match before writing. Stop on concurrent changes.
Resolve `<run_dir>` (using the active `<run_dir>` if called from `/ms-studio`, or initializing one via `report_tools.py init-run --reports-root "<manuscript_dir>/manuscript_reports" --agent "<antigravity|claude|codex>" --model "<active_model_id>" --label ms-format`), and snapshot `<draft_path>` plus every companion file that will be touched (always include `<draft_path>` even if only `SUPPLEMENTARY.md` needs edits, so `audit-diff` has an exact pre-edit baseline):
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" snapshot \
  --files "<draft_path>" ["<supp_path>" ...] ["<refs_path>"] ["<numbers_json>"] \
  --out "<run_dir>/backups/pre_format_<YYYYMMDD_HHMMSS>"
```

### Step 3 — Apply Mechanical Formatting Only
Apply only the verified mechanical formatting normalizations from Step 1 using targeted edits (`edit_file`). Keep every sentence, number, unit, statistical value, citation ID, equation, code block, and `{{placeholder}}` token completely unchanged.

### Step 4 — Hard Zero-Numeric-Drift Gate & Independent Diff Verification
1. Run `audit-diff --strict-no-numeric-change --strict-format` against the pre-edit snapshot (use `--json` when pre-existing blockers were present in Step 1 so you can inspect `new_blockers` vs. `preexisting_blockers`):
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" audit-diff \
  --before "<backup_dir>" --draft "<draft_path>" \
  [--supp "<supp_path>" ...] [--refs "<refs_path>"] \
  [--numbers "<numbers_json>"] [--allow-spelling "<term>"] --strict-no-numeric-change --strict-format
```
   - **Auto-rollback on regression:** If `numeric_diff` reports any dropped/added token, either `template_placeholder_diff.dropped` or `template_placeholder_diff.added` is non-empty, or `new_blockers` is non-empty, apply the concurrent-change check in guardrail 3 to every snapshot path first. Only if the check passes, run the following command.
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" restore --backup "<backup_dir>"
```
     and inspect what shifted before attempting a corrected mechanical edit (or stop and report the rollback cleanly). *(If `audit-diff` exits `1` solely due to `preexisting_blockers` already present in Step 1—such as an existing `TBD` marker—while `new_blockers` is empty and all numeric and template differences are empty, do NOT roll back; report those pre-existing blockers clearly.)*
2. Invoke a **fresh read-only subagent** (`invoke_subagent`, TypeName `research`, Role `Format Diff Auditor`) to inspect the diff between `<backup_dir>/files/` and the edited files and confirm:
   - Zero prose rewrites, claim shifts, dropped sentences, altered numbers, or changed citation IDs;
   - Every changed line is purely mechanical formatting conforming to `manuscript_format.md`.
   Fix or revert any stray non-formatting change flagged by the diff auditor and re-run `audit-diff --strict-no-numeric-change --strict-format`.

### Step 5 — Concise Closeout & Optional Feedback
1. Report the normalized files, count of formatting normalizations by type, `audit-diff --strict-no-numeric-change --strict-format` verdict, Format Diff Auditor verdict, and the exact `report_tools.py restore --backup "<backup_dir>"` rollback command.
2. Only if genuine plugin/tooling friction occurred AND `allow_plugin_edits` is enabled (check `python3 "<plugin_dir>/shared/scripts/report_tools.py" config check --action plugin --reports-dir "<run_dir>"` when invoked standalone), append 1–3 concise notes to `<run_dir>/skill_feedback/ms-format.md` per `report_contract.md` §5.
