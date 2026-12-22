# Canonical Manuscript Markdown Format (`manuscript-studio`)

This specification defines the canonical Markdown format targeted by `manuscript-studio` (normalized on demand by `/ms-format` and followed when `/ms-synthesize` or `/ms-figures` writes new content).

All `report_tools.py` checks remain tolerant of real-world drafts (non-canonical display-item styles emit **advisory `[WARN]`** diagnostics rather than hard-blocking), while following this format guarantees exact word/legend counts and zero format warnings.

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
- **Multi-panel breaks & venue house styles:** *Nature*-style labels (`**a**,`, `**b–c**,`, `Supplementary Fig. S1`, `Supplementary Table 1`, `Supplementary Note 1`) are the default canonical format (placed on continuation lines rather than headings or nested bullet lists); *Science*/*Cell*/*PLOS* house styles ([venue_guides.md](venue_guides.md) §1: uppercase `**A, B, C**`, `Fig. S1`/`Table S1`, `Figure S1`, `S1 Fig`/`S1 Table`/`S1 Text`) are natively supported by `report_tools.py` and should be preserved when targeting those venues.
- **Unrendered figures:** Use the delimited `<!-- FIGURE-PLACEHOLDER: Fig. N | status: pending-render -->` block defined in [report_contract.md](report_contract.md) §3.
- **Avoid:** Heading-style legends (`### Fig. 1 | ...`), bullet-list legends (`- **Figure 1 | ...**`), or standalone bare-bold anchors (`**Fig. 1**` with no title/separator).

## 4. Canonical In-Text Cross-References
Always use explicit, unambiguous prefixes matching the anchor family (*Nature* default below; preserve venue-native *Science* `Fig. S1`/`Table S1`, *Cell* `Figure S1`/`Table S1`, or *PLOS* `S1 Fig`/`S1 Table`/`S1 Text` styles when targeting those venues):
- Main: `Fig. 1`, `Fig. 1a`, `Figs. 1–2`, `Table 1`
- Extended Data: `Extended Data Fig. 1`, `Extended Data Figs. 1–3`, `Extended Data Table 1` *(avoid `ED Fig. 1` / `ED Table 1` shorthand)*
- Supplement: `Supplementary Fig. S1`, `Supplementary Table 1`, `Supplementary Note 1` *(never use bare `Table 8` inside `SUPPLEMENTARY.md` when referring to `Supplementary Table 8`)*

## 5. Citations & References
- **In-text citations:** Bracketed integers `[1]`, `[1, 2]`, `[1–3]` (never use bracketed thousands counts like `[41,198]` where parentheses `(41,198)` are clearer).
- **Main bibliography:** Under `## References` (or external `REFERENCES.md`), use plain `1. ...` numbered entries with zero HTML comments inside the entry block.
- **Supplementary bibliography:**
  - Shared with main `REFERENCES.md`: omit `## Supplementary References`, or list supplement-only refs as `- **[S1]** ...` so numeric `[1..N]` citations remain synced with main `REFERENCES.md`.
  - Independent bibliography: use `## Supplementary References` with `1. ...` entries.

## 6. Tables, Code, Math & Template Integrity
- Keep GFM table column counts uniform across header, separator, and every data row; escape literal pipes inside cells as `\|` (or wrap in backticks), and write LaTeX absolute-value/norm pipes inside table cells as `\lvert...\rvert` or `\|` (e.g., `$\lvert\Delta\text{GC}\rvert$` instead of raw `$|\Delta\text{GC}|$`, which GFM splits as a column separator).
- Close every fenced code block (`` ``` ``), display-math block (`$$`), HTML comment (`<!-- -->`), and `<!-- FIGURE-PLACEHOLDER -->` block cleanly.
- Never alter `{{key}}` template placeholders or numeric values during formatting.

---

## 7. `report_tools.py` Gate Boundary: Hard Blockers vs. Advisory Warnings

| Category | Status | Examples |
|---|---|---|
| **`preflight` Hard Blockers** (`HARD_INVARIANTS.passed == false`) | Blocking (exit `1`) | Unclosed fences/math/comments/placeholders; missing/null `numbers.json` keys or malformed `{{...}}`; unresolved prose leaks (`[AUTHOR ADVISORY...]`, `[TODO...]`, `[CITE]`, `[REF]`, `TODO:`, `FIXME`, `TBD`); GFM table column mismatches; malformed citation ranges (`[3–1]`) or missing numeric citation IDs; explicitly passed `--spelling uk\|us` or `--max-*-words` caps. |
| **`audit-diff` & CLI Gates** (`audit-diff` `passed == false`, or CLI exit `1`) | Blocking (exit `1`) | All `preflight` hard blockers plus `audit-diff` checks (`--strict-no-numeric-change` numeric drift, dropped `{{template}}` tokens); CLI exit-`1` write-lock (`config check`, `renumber`, `restore`), snapshot manifest integrity/path-containment, and `validate`/`inventory --strict` schema errors. |
| **Advisory Warnings** (`[WARN]`, non-blocking by default) | Advisory (exit `0`; pass `--strict-crossrefs` to block on cross-refs) | Display-item cross-reference & placeholder-panel mismatches (verified semantically by `/ms-consistency`); sequential first-appearance order issues; orphaned references; `--spelling auto` mix notices; unfilled `[AUTHOR TO INSERT: ...]` pre-submission sign-off markers; missing local figure asset links; high Main Body numeric density (`nums/sent >= 2.5`, recommending `writing_contract.md` Rule-2 de-densification); Supplement prose em/spaced-en dash regressions and unsnapshotted modified-Supplement notices in `audit-diff`; **format-conformance notices** with `file:line` hits (Pandoc all-H1 sections, Pandoc `:::figure` fenced divs, heading/bullet/standalone captions, `ED Fig.` shorthand, trailing ATX hashes, multi-paragraph `## Abstract` missing `<!-- END-ABSTRACT -->`) recommending `/ms-format`. |

### Scope of the checks

Set a positive word cap to enforce it, or zero to disable it. Review rendered title length, journal-specific conventions and author–year references manually. An absent supplement still limits coverage under `--strict-crossrefs`. A missing source is different from a supplied empty bibliography. Check every ordered comparison, caption's data, footnote, link and displayed identifier after renumbering. Decline ambiguous remaps rather than guessing.

For mechanical formatting use `audit-diff --strict-format` with the pre-edit snapshot, draft, all supplied supplements and references, and the original `--numbers` file when applicable. It implies `--strict-no-numeric-change` and applies stricter checks to each source, templates and bindings. An untracked binding warning means its value has not been verified. A general revision may move material into the archive, whereas a format-only change must leave scientific content in place.

Use a separate pre-edit snapshot. Keep one writer active. Each replacement is atomic but a forced termination can leave a mixed set of files. If automatic recovery does not finish, stop, inspect the reported or surviving `.ms-recovery-*` snapshot and journal beside the affected files, check for intervening edits and preview `restore --backup <snapshot> --dry-run` before restoring. Recheck all outputs. Preserve the recovery files if recovery remains incomplete.
