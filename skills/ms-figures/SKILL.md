---
name: ms-figures
description: >-
  Placeholder-first scientific figure design, visual critique, and on-demand
  publication rendering for Markdown manuscripts. By default (spec-and-review
  mode), NEVER renders figures: proposes new figures, evaluates existing
  rendered PNGs and plotting code/Source Data, proposes figure additions or
  removals, and writes structured text FIGURE-PLACEHOLDER specs into
  07_figure_studio.md in the active run folder under manuscript_reports/ for
  /ms-synthesize to embed. Renders publication figures + Source Data ONLY when
  explicitly invoked in render mode (/ms-figures render) after manuscript
  content is finalized.
---

# `/ms-figures` — Figure Architecture, Text Placeholders, Visual Critique & Final Rendering

Design figure architecture, propose and review structured text figure descriptions/placeholders, and visually audit any existing rendered figures—**deferring actual figure rendering to the very end unless explicitly requested**. Enforces publication-grade visual engineering and PNG ↔ caption ↔ Source-Data parity.

*(Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md` so symlinks in `~/.claude/skills/` or `~/.codex/skills/` reach `<plugin_dir>/shared/...`; see `report_contract.md` §0 for Antigravity, Claude Code, and Codex tool mappings.)*

Read [report_contract.md](../../shared/references/report_contract.md) (§§0–3, §5), [manuscript_format.md](../../shared/references/manuscript_format.md), [section_guidelines.md](../../shared/references/section_guidelines.md) §6, and [venue_guides.md](../../shared/references/venue_guides.md) before starting.

## Operating Modes

1. **`spec-and-review` mode (DEFAULT — ZERO rendering, strictly read-only on manuscript & live figures):**
   - Never render, overwrite, or generate image files in the manuscript/figures directory.
   - Propose new figures, revise existing `<!-- FIGURE-PLACEHOLDER -->` text blocks, visually critique any *already-rendered* PNGs/PDFs on disk, and recommend figure additions, removals, or Main ↔ Extended Data / Supplement moves.
   - Write complete, ready-to-embed `<!-- FIGURE-PLACEHOLDER: Fig. N -->` text blocks inside `<run_dir>/07_figure_studio.md` (plus optional `<run_dir>/skill_feedback/ms-figures.md` per `report_contract.md` §5, where `<run_dir>` is passed by `/ms-studio`/`/ms-review` or initialized standalone via `report_tools.py init-run`) so `/ms-synthesize` incorporates them as placeholders while the paper iterates.
2. **`render` mode (EXPLICIT ONLY — invoke via `/ms-figures render` or `/ms-synthesize --render-figures` at the very end):**
   - Render finalized figures from locked data/placeholders once text, structure, and analyses are complete.

---

## Mode 1: Default `spec-and-review` Procedure (Read-Only)

### Step 1 — Inventory Manuscript Figures, Placeholders, Scripts & Data
1. Read `draft.md`, `SUPPLEMENTARY*.md`, `FIGURE_SPEC.md` (if present), resolve `<run_dir>` (provided by `/ms-studio`/`/ms-review`, or standalone via `python3 "<plugin_dir>/shared/scripts/report_tools.py" init-run --reports-root "<manuscript_dir>/manuscript_reports" --agent "<antigravity|claude|codex>" --model "<active_model_id>" --label ms-figures` per `report_contract.md` §1), and generate exact SHA-256 frontmatter hashes via `python3 "<plugin_dir>/shared/scripts/report_tools.py" hash <files...>`.
2. **Optional Wave-1 Context (Standalone-Safe):** If active Wave-1 reports exist in `<run_dir>/`, read them as factual context (`04` fragile analyses, `08` numeric/legend-cap/panel defects, `09` referee figure critiques, `10` tool visuals, `11` visual reframings). If Wave 1 was already synthesized and archived (or a prior completed run exists), read the latest `IMPLEMENTATION_LOG.md`, `EXPERIMENT_LOG.md`, and root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md` (or legacy `<run_dir>/DEFERRED_BACKLOG.md`) so placeholders reflect settled numbers, panels, and `PRE_FREEZE_RENDER_LOCK` decisions. Verify captions, data paths, and PNGs directly, link active Wave-1 IDs in `Depends On` / `Potential Conflicts`, and never treat unexecuted proposals as settled facts.
3. Inventory every display item:
   - Existing rendered figures (`figures/*.png`, `*.pdf`, `*.svg`, inline `![Fig. N](...)`);
   - Existing `<!-- FIGURE-PLACEHOLDER: Fig. N -->` blocks;
   - Plotting scripts (`render_figures.py`, `plot_*.py`, etc.) and `Source_Data_*` tables;
   - Figure titles, legends, and every in-text panel callout (`Fig. 1a`, `Extended Data Fig. 2b`, etc.).

### Step 2 — Visual & Engineering Audit of Existing Figures (When Rendered Assets Exist)
For every existing rendered PNG/image on disk, **open and visually inspect it with `read_file`** (never guess from code alone) alongside its plotting script and Source Data:
1. **Zero Silent Clipping:** Check axes/code for points or error bars clipped at `xlim`/`ylim`; if truncating extreme outliers intentionally, require open arrowheads (never flat caps) + exact values annotated.
2. **Honest Encodings & Symmetric Styling:** Zero-baseline bars, consistent axis limits/metrics across comparable panels, identical highlighting/bolding rules across compared rows/bars, explicit uncertainty (`SD`, `SE`, `IQR`, `95% CI`) and `n`, raw points shown where feasible, no decorative 3D or misleading dual axes.
3. **Accessibility & Print Legibility:** Colorblind-safe palettes (Okabe–Ito / Viridis / ColorBrewer) paired with redundant shape/linestyle/direct-label cues; target `>=5.5–6.0 pt` labels at final column width (hard floor `5.0 pt`), zero overlapping text, every symbol (`*`, `†`) defined.
4. **PNG ↔ Caption ↔ Source-Data ↔ Prose Parity:** Verify plotted numbers, panel letters, axis labels, units, UK/US spelling, and legend series match the caption, `Source_Data`, and Main Text 1-to-1. Flag any mismatch explicitly.

### Step 3 — Evaluate Figure Architecture & Author Structured Text Placeholders
1. Check venue display-item limits (`venue_guides.md`) and whether each Main Figure justifies its real estate:
   - Propose **adding a figure** (or splitting an overcrowded figure) when a headline result or workflow lacks visual grounding.
   - Propose **removing or demoting a figure** to Extended Data / Supplement (or `SHELVED_RESULTS.md`) when redundant or off-story.
   - Refine existing `<!-- FIGURE-PLACEHOLDER -->` descriptions against the latest Results and legends. If existing placeholders already match Results, reference verified local data/script paths, and satisfy venue legend caps, mark them **`READY_TO_RENDER`** and emit **`0` churn cards**.
2. Emit structured Recommendation Cards (`[FIG-01]`, `[FIG-02]`, ...) using categories: `figure_placeholder_add`, `figure_placeholder_revise`, `figure_visual_fix`, `figure_remove_or_demote`, `legend_parity_fix`, `source_data_fix` (plus optional `adjacent_insight`, 0–3 cap per `report_contract.md` §2C, for high-leverage visual/scientific cross-cutting blind spots).
3. Every `figure_placeholder_add` or `figure_placeholder_revise` card MUST include a complete, copy-ready placeholder block in **Action** (either fenced in ```` ```markdown ```` or embedded directly) following [report_contract.md](../../shared/references/report_contract.md) §3 (`<!-- FIGURE-PLACEHOLDER: Fig. N | status: pending-render -->` ... `<!-- /FIGURE-PLACEHOLDER -->`), naming exact data files, plotting scripts (if existing), panel-by-panel encodings, statistical annotations, and a concise `- **Draft legend:** **a**, ...` line within the venue's `--max-legend-words` cap (without repeating `**Fig. N | Title.**` inside the legend line). For `figure_visual_fix` cards on *already-rendered* PNGs, specify the exact plotting-code/layout fix (and updated legend if needed) rather than replacing the live figure with a `pending-render` placeholder.

### Step 4 — Mandatory Independent Self-Review Pass
Invoke a **fresh subagent instructed strictly read-only** (`invoke_subagent`, TypeName `self` when PNG visual verification via `read_file` is needed—explicitly instructing it not to modify any files—else `research`, Role `Figure Visual & Data Parity Verifier`) to verify every `[FIG-*]` card:
1. **Visual Grounding Check:** For critiques of existing PNGs, open each PNG via `read_file` and verify the reported visual defect is genuinely visible (eliminate hallucinated critiques).
2. **Data & Script Traceability Check:** Verify every data path, column/metric, and `n` named in proposed placeholders exists in the workspace or is explicitly marked as depending on an `[EXP-*]` / `[SCR-*]` card.
3. **Legend Cap & Encoding Check:** Verify draft legends obey venue word caps and avoid 1-use acronyms.

Apply verifier edits, append `## Self-Review Audit Log`, write `<run_dir>/07_figure_studio.md`, and validate:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" validate "<run_dir>/07_figure_studio.md"
```

---

## Mode 2: Explicit Final Render Procedure (`/ms-figures render`)

Run **ONLY** when the user explicitly requests rendering (e.g., `/ms-figures render Fig. 2` or `/ms-synthesize --render-figures`) after manuscript text and analyses are finalized:

0. **Enforce Manuscript Write Lock FIRST:** Run `python3 "<plugin_dir>/shared/scripts/report_tools.py" config check --action manuscript --reports-dir "<run_dir>"` (passing `"<manuscript_dir>/manuscript_reports"` when invoked standalone; parent `manuscript_reports/studio_config.json` locks are automatically inherited). If exit code != 0 (`LOCKED`), **STOP IMMEDIATELY**—do not render figures or modify manuscript files; report that manuscript edits/rendering are disabled.

1. **Data vs. Schematic Split:**
   - **Quantitative Data Plots:** Render strictly via reproducible code (Matplotlib / Seaborn / R, using `layout="constrained"`, Okabe–Ito / Viridis colorblind-safe palettes, `>=5.5 pt` print typography, `PDF`/`SVG` vector + `300+ DPI PNG`). Never generate quantitative charts with AI image generators.
   - **Conceptual Schematics / Pipeline Diagrams:** Use clean programmatic vector SVG/diagram generation (or installed schematic tools), clearly labeled as schematics with zero fabricated numbers.
2. **Hard In-Code Plotting Assertions (Mandatory):**
   - Assert `xlim`/`ylim` strictly enclose `[min, max]` of all plotted points and error bars (or explicitly draw open-arrowhead truncation markers + exact value labels).
   - Assert zero silent `None`/missing color/group/metadata lookups.
   - Export **100% of plotted points** into tidy per-subpanel Source Data (`CSV`/`TSV`/`XLSX`) with explicit units, no polymorphic overloaded columns, no literal `"None"`, and no raw internal script IDs (`expNNN`).
3. **Mandatory Visual Audit Loop (Max 3 Iterations):**
   - Open every rendered PNG with `read_file` and inspect labels, overlap, clipping, contrast, alignment, and caption parity. Fix any visual defect in plotting code and re-render until visually clean.
4. **Manuscript Update Rule:**
   - When invoked via `/ms-synthesize --render-figures`, return the verified image paths, Source Data paths, and final legends for `/ms-synthesize` to swap into the manuscript.
   - When invoked standalone by the user (`/ms-figures render`), write rendered figures + Source Data and ask before replacing any `<!-- FIGURE-PLACEHOLDER -->` block in `draft.md` or `SUPPLEMENTARY*.md`. When swapping placeholders, snapshot `<draft_path>` plus any edited `SUPPLEMENTARY*.md` into `<manuscript_dir>/manuscript_reports/backups/pre_render_<YYYYMMDD_HHMMSS>` (or `<run_dir>/backups/pre_render_<YYYYMMDD_HHMMSS>` if inside an active run) first, replace each placeholder with canonical `![Fig. N](...)` + `**Fig. N | Title.**` legend (`manuscript_format.md` §3, preserving placeholder numbers for zero numeric drift), run `report_tools.py audit-diff --before "<backup_dir>" --draft "<draft_path>" [--supp "<supp_path>" ...] [--refs "<refs_path>"] --strict-crossrefs` with active `--max-legend-words` / `--max-ed-legend-words` caps, and invoke a fresh read-only verifier subagent (`TypeName: self`, strictly read-only) to inspect every rendered PNG via `read_file` and verify caption ↔ PNG ↔ Source-Data parity.
