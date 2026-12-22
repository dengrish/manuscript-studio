# Canonical Manuscript Markdown Format (`manuscript-studio`)

This specification defines the canonical Markdown format targeted by `manuscript-studio` (normalized on demand by `/ms-format` and followed when `/ms-synthesize` or `/ms-figures` writes new content).

`report_tools.py` recognises common Markdown variants. Its counts and warnings refer to the supplied sources and recognised structures. Check the actual rendering, especially after converting between Markdown dialects. A clean check cannot establish scientific equivalence or compliance with a particular journal.

---

## 1. File Bundle & Source-of-Truth Rule
- **Main draft:** `draft.md` (or `draft.template.md` when compiled from `numbers.json`—always edit and format the `*.template.md` source, never the generated `.md`).
- **Companions (optional):** `SUPPLEMENTARY.md`, `REFERENCES.md`, `numbers.json`, `SHELVED_RESULTS.md`, `COVER_LETTER.md`, `REPORTING_SUMMARY.md`, `FIGURE_SPEC.md`, `RESPONSE_TO_REVIEWERS.md`.

## 2. Title, Section Hierarchy & Abstract Delimiter
- **Title:** Single `# <Manuscript Title>` at the top (optional Pandoc/Quarto `---` YAML frontmatter above it).
- **Main sections:** Use level-2 headings (`##`) for top-level sections and level-3 (`###`) for subsections:
  - `## Abstract`
  - `## Introduction` *(or for Nature-style papers whose unheaded Introduction follows the Abstract directly—with or without a `## Abstract` heading—place `<!-- END-ABSTRACT -->` on its own line between the Abstract and the first Introduction paragraph)*
  - `## Results`
  - `## Discussion`
  - `## Methods` *(or `## Online Methods` / `## STAR Methods`)*
  - `## Figure Legends` *(when legends are collected rather than inline)*
  - `## Extended Data` *(optional)*
  - Backmatter: `## Data Availability`, `## Code Availability`, `## Acknowledgements`, `## Author Contributions`, `## Competing Interests`, `## Declaration of Interests`, `## Resource Availability`, `## Reporting Summary`
  - `## References`
- Include all subordinate parts of a structured abstract, including validation and limitations. Use a peer heading or the exposed delimiter to end it. An opening Summary can serve as the abstract. A closing Summary belongs to the body. Confirm the full span for an unlabelled or ambiguous opening before relying on counts or review excerpts.
- **No trailing ATX closing hashes** (write `## References`, not `## References ##`).

## 3. Canonical Display-Item Anchors & Legends
Use **bold pipe-delimited captions** for all figures and tables (optionally preceded immediately by a Markdown image link `![Fig. 1](figures/fig1.png)`):

- **Main Figure:**
  ```markdown
  ![Fig. 1](figures/fig1.png)
  **Fig. 1 | Declarative one-sentence title.** Standalone legend decoding panels **a–c**, error bars, statistical tests, and sample sizes (`n`).
  ```
- **Extended Data Figure:** `**Extended Data Fig. 1 | Declarative title.** Legend text.`
- **Main / Extended Data / Supplementary Table:**
  - `**Table 1 | Concise title.**`
  - `**Extended Data Table 1 | Concise title.**`
  - `**Supplementary Table 1 | Concise title.**`
- **Supplementary Figure & Note:**
  - `**Supplementary Fig. S1 | Declarative title.** Legend text.`
  - `## Supplementary Note 1 | Descriptive title`
- **Multi-panel breaks & venue house styles:** *Nature*-style labels (`**a**,`, `**b–c**,`, `Supplementary Fig. S1`, `Supplementary Table 1`, `Supplementary Note 1`) are the default canonical format (placed on continuation lines rather than headings or nested bullet lists); *Science*/*Cell*/*PLOS* house styles ([venue_guides.md](venue_guides.md) §1: uppercase `**A, B, C**`, `Fig. S1`/`Table S1`, `Figure S1`, `S1 Fig`/`S1 Table`/`S1 Text`) should be preserved when targeting those venues. Verify their recognition in the supplied files.
- **Unrendered figures:** Use the delimited `<!-- FIGURE-PLACEHOLDER: Fig. N | status: pending-render -->` block defined in [report_contract.md](report_contract.md) §3. Match the bold title to the header ID. Close each block with `<!-- /FIGURE-PLACEHOLDER -->` before starting another. Keep the title and draft legend separate from design instructions.
- **Avoid:** Heading-style legends (`### Fig. 1 | ...`), bullet-list legends (`- **Figure 1 | ...**`), or standalone bare-bold anchors (`**Fig. 1**` with no title/separator).

## 4. Canonical In-Text Cross-References
Always use explicit, unambiguous prefixes matching the anchor family (*Nature* default below; preserve venue-native *Science* `Fig. S1`/`Table S1`, *Cell* `Figure S1`/`Table S1`, or *PLOS* `S1 Fig`/`S1 Table`/`S1 Text` styles when targeting those venues):
- Main: `Fig. 1`, `Fig. 1a`, `Figs. 1–2`, `Table 1`
- Extended Data: `Extended Data Fig. 1`, `Extended Data Figs. 1–3`, `Extended Data Table 1` *(avoid `ED Fig. 1` / `ED Table 1` shorthand)*
- Supplement: `Supplementary Fig. S1`, `Supplementary Table 1`, `Supplementary Note 1` *(never use bare `Table 8` inside `SUPPLEMENTARY.md` when referring to `Supplementary Table 8`)*

## 5. Citations & References
- **In-text citations:** Bracketed integers `[1]`, `[1, 2]`, `[1–3]` (never use bracketed thousands counts like `[41,198]` where parentheses `(41,198)` are clearer).
- **Main bibliography:** Supply one numbered source, either under `## References` or via `--refs`. Use a unique positive entry number in `1. ...` style. Indent a continuation beginning with a publication year. Keep Markdown footnote definitions outside the entry block. Check that numbered brackets refer to the intended work, especially in ordered comparisons. Use descriptive link keys so a definition such as `[1]: ...` cannot turn a citation into a link.
- **Supplementary bibliography:**
  - Shared with main `REFERENCES.md`: omit `## Supplementary References`, or list supplement-only refs as `- **[S1]** ...` and retain the main numbering for ordinary numeric citations. Check S-prefixed references manually.
  - Independent bibliography: use `## Supplementary References` with `1. ...` entries.

## 6. Tables, Code, Math & Template Integrity
- In a GitHub Flavored Markdown (GFM) table keep the same number of cells in the header, separator and each data row. Escape literal pipes as `\|` even inside inline code. Use `$\lvert\Delta\text{GC}\rvert$` for absolute value and `$\lVert x\rVert$` for a norm. Check that the renderer supports the notation. A bare pipe can split a cell and hide the final value.
- Leave a blank line after the last row. A continuation without outer pipes may still be a table row. This two-column example keeps the code expression in one cell.

```markdown
| Expression | Result |
| --- | ---: |
| `A\|B` | 42 |
```

- Close every fenced code block, display-math block (`$$`), HTML comment and figure placeholder. Keep prose outside code and separate it from indented code with a blank line.
- Keep `{{key}}` and its format specifier in visible text outside math, code, hidden link targets and design instructions. Supply the actual `numbers.json` via `--numbers`. Use a JSON object with unique keys, finite numbers and unambiguous scalar paths. Check the displayed value, sign, precision and unit in the build. Formatting must preserve these tokens and values.

---

## 7. Checks and limits

| Check | What can block | What still needs review |
|---|---|---|
| `preflight` | Unclosed blocks, inconsistent table widths, malformed template tokens, missing or null keys with `--numbers`, prose leaks such as `[CITE]` or `[TODO]`, invalid numbered ranges, duplicate or missing numeric references in a parsed bibliography, active spelling or word limits | `[AUTHOR TO INSERT: ...]` markers, missing assets, spelling mix in auto mode, orphan entries, first-appearance order and format notices. Check author–year and unparsed bibliographies manually. An empty bibliography supplied for numbered citations can block even where omitting the file gives a warning. |
| `preflight --strict-crossrefs` | Also promotes recognised display-reference and placeholder mismatches, including panel and title-ID conflicts | An omitted supplement can still leave unverified citations. Check every figure, ordered attribution and destination. |
| `audit-diff` | Current preflight blockers, unaccounted template losses and applicable strict checks | Review added, removed, moved and reassigned quantities in context. Density flags such as `nums/sent >= 2.5` invite inspection only. |

### Scope of the checks

Use a positive integer to enforce each verified word cap. Zero disables it. See [venue_guides.md](venue_guides.md) for what counts. Pass each supplement with a separate `--supp`. In `preflight --json` inspect `HARD_INVARIANTS`, including `warnings`, `format_warnings` and `sequential_order_issues`, alongside `PLACEHOLDER_STATUS` and `word_counts`. A missing input, invalid snapshot or command error can stop a check before any JSON verdict exists.

For polish, `audit-diff --strict-no-numeric-change` blocks detected numeric drift and meaning alerts. For mechanical formatting, `--strict-format` implies that flag and also checks source order, digits, placeholders and references. Snapshot all inputs first, including the original registry, and supply the same paths and options to the audit. Review `audit_scope`, `template_binding_comparison`, `changed_bindings` and `numeric_diff.meaning_checks`. An untracked binding warning means the comparison is incomplete. Check each affected occurrence in its own document and rendered context. Even unchanged totals can conceal a changed denominator or a value assigned to another group.

### Renumbering

Keep identifier changes separate from formatting. For an authorised remap, preview `renumber --dry-run --json` with the original `--reports-dir`, draft, supplements and references. Select `--citations`, `--supp-notes` or `--supp-tables` explicitly to limit the scope. Without a family flag all three are selected. Figures and main or Extended Data tables require separate review. Check independent supplement bibliographies and `external_sync_warnings`. External workbooks and graphics require their own authorised updates.

Check the mapping against the original evidence. Preserve source order and multiplicity even within a range or a “respectively” list. After swapping references 1 and 2, `[1, 2]` must point to the same sources in order as `[2, 1]` in the revision. Ambiguous compound ranges, affected citations inside bibliography entries or colliding fragment IDs can prevent a safe rewrite. Prefer explicit link keys, unique heading targets and single-line destinations. Keep measurements such as `1.5% saline` and confidence intervals intact.

Check wrappers, images, footnotes and data rows, including inherited blank cells. Moving sections or contents entries requires clear ownership. `--no-reorder-sections` skips physical Note/Table and index movement but can still change identifiers. Decline ambiguous remaps. After an authorised write, inspect the diff and rendered links, rerun preflight and confirm a second preview would leave the files unchanged.

### Snapshots and recovery

Follow [permissions and recovery](report_contract.md#permissions-backups-and-recovery) with one writer, a separate trusted copy and `snapshot --reports-dir "<run_dir>"` in a fresh backup directory. Preserve the original reports context through linked paths. Keep the backup outside the edit set. If integrity checks fail, preserve the evidence and use the independent copy. A matching digest alone cannot authenticate a manifest.

Preview `restore --backup "<backup_dir>" --reports-dir "<run_dir>" --dry-run --json`. A successful preview does not grant write permission. Ordinary restore can overwrite later changes and remove files originally absent. Compare every target with the planned revision first. Stop on any unexpected change.

Transactional writes replace files individually. An interruption can leave a mixed set and a private `.ms-recovery-*` directory. Preserve its `manifest.json` and `journal.jsonl`. Preview that directory as the backup. For journalled recovery inspect `recovery_status` and `blocked_by_divergence` even on exit 0. Restore acts only on `proposed` targets. It skips `original` and `unattempted` targets. A `diverged` or `unattempted-diverged` target blocks the write. Resolve conflicts without discarding intervening work, then recheck all outputs.
