---
name: ms-consistency
description: >-
  Read-only cross-document consistency, numerical parity, claim calibration,
  citation integrity, placeholder tracking, and venue-cap audit for Markdown
  scientific manuscripts. Runs deterministic report_tools.py preflight plus a
  semantic audit across Abstract, Main Text, Tables, Figures/Legends, Methods,
  Supplements, numbers.json, and References. Writes 08_consistency_audit.md in
  the active run folder under manuscript_reports/ after independent self-review.
  Never edits manuscript files.
---

# `/ms-consistency` — Cross-Document Consistency & Integrity Audit

Audit every number, claim, unit, cross-reference, citation, acronym, figure placeholder, and venue requirement across the entire manuscript bundle to catch silent drift before submission. **Strictly read-only on manuscript files.**

*(Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md` so symlinks in `~/.claude/skills/` or `~/.codex/skills/` reach `<plugin_dir>/shared/...`; see `report_contract.md` §0 for Antigravity, Claude Code, and Codex tool mappings.)*

Read [report_contract.md](../../shared/references/report_contract.md) (§§0–3, §5), [manuscript_format.md](../../shared/references/manuscript_format.md), [writing_contract.md](../../shared/references/writing_contract.md) §5, and [venue_guides.md](../../shared/references/venue_guides.md) before starting.

## Guardrails

1. **Read-Only on Manuscript Files:** Write ONLY `<run_dir>/08_consistency_audit.md` (plus optional `<run_dir>/skill_feedback/ms-consistency.md` per `report_contract.md` §5, where `<run_dir>` is passed by `/ms-studio`/`/ms-review` or initialized standalone via `report_tools.py init-run`). Never edit manuscript files or `numbers.json`.
2. **Hard Invariants vs. Human-Only Style Diagnostics:** Strictly preserve the separation from `report_tools.py preflight`—never escalate human-only style diagnostics (sentence cadence, inline numeric density, soft margins) into `HIGH` blockers.
3. **Exact Evidence Quotes:** Every contradiction or inconsistency must quote the exact conflicting passages, files, and line numbers verbatim. Never guess which conflicting number is correct unless a canonical `numbers.json` or raw output script proves it.

## Procedure

### Step 1 — Deterministic Preflight Check
1. Discover `draft.md` (or `*.template.md`), `SUPPLEMENTARY*.md`, `REFERENCES*.md`, `numbers.json`, `FIGURE_SPEC.md`, `COVER_LETTER*.md`, `REPORTING_SUMMARY*.md`, `Source_Data_*`, and any local `verify_*.py`. Resolve `<run_dir>` (provided by `/ms-studio`/`/ms-review`, or standalone via `python3 "<plugin_dir>/shared/scripts/report_tools.py" init-run --reports-root "<manuscript_dir>/manuscript_reports" --agent "<antigravity|claude|codex>" --model "<active_model_id>" --label ms-consistency` per `report_contract.md` §1) and generate exact SHA-256 frontmatter hashes via `python3 "<plugin_dir>/shared/scripts/report_tools.py" hash <files...>`. If a sibling `*.template.md` exists alongside a build-rendered `.md`, audit the `*.template.md` source (noting any companion rendered `.md`).
2. Run `report_tools.py preflight` with active venue hard caps (`--max-main-words`, `--max-abstract-words`, `--max-legend-words`, `--spelling`, `--allow-spelling`):
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" preflight \
  --draft "<draft_path>" [--supp "<supp_path>" ...] [--refs "<refs_path>"] \
  [--numbers "<numbers_json>"] \
  [--max-main-words <N>] [--max-abstract-words <N>] [--max-legend-words <N>] \
  [--max-ed-legend-words <N>] [--spelling <auto|uk|us>] [--allow-spelling "<term>"]
```
3. Run any project-local `verify_*.py` read-only if present (never running modifying build scripts) and record its findings.

### Step 2 — Full Semantic Cross-Document Audit
Audit all 7 dimensions across Abstract ↔ Main Text ↔ Tables ↔ Figures/Placeholders/Legends ↔ Methods ↔ Supplement ↔ `numbers.json` ↔ References ↔ Cover Letter:
1. **Internal Numerical Contradictions (Table rows `IC-01`, `IC-02`, ... linked from `[CON-*]` `numeric_contradiction` cards):** Cross-check every shared `n`, percentage, effect size, CI, *P*-value, threshold, and denominator across sections and against `numbers.json` / `Source_Data_*`. Distinguish valid precision rounding (`84.2%` vs. `84.18%`) from genuine contradictions (`84.1%` vs. `84.2%`, mismatched `n`, broken subtraction arithmetic).
2. **Unit, Denominator & Provenance Lock:** Verify genomes vs. trios vs. clades vs. pairs are never conflated; verify statistical-metric wording (`OR` vs. relative risk); check for compound-subject provenance re-binding, actor-bound trailing scalar ambiguity, scope-anchor deletion, or rounded-equality overstatement (`writing_contract.md` §5).
3. **Claim-Strength Calibration Across Sections:** Check whether the Title, Abstract, Discussion, or Cover Letter overstates a finding relative to the actual Results, controls, or CIs (e.g., association in Results upgraded to causation in Abstract).
4. **Terminology & Acronym Consistency ("Banana Rule"):** Verify group names, model names, variable names, and abbreviations match Methods identically across all sections; verify non-universal acronyms are defined at first use in both Abstract and Main Text; flag leaked raw codebase/pipeline IDs (`Track-B`, `exp042`, column names).
5. **Cross-Reference, Citation & Placeholder Completeness:**
   - Semantically verify every advisory `[WARN]` cross-reference, missing local figure asset, or placeholder-panel mismatch emitted by `preflight` (pass `--strict-crossrefs` only if you want them reported as hard blockers) to separate real broken `Fig.` / `Extended Data Fig.` / `Table` / `Supplementary Note` anchors from benign prose idioms, plus surface out-of-order sequential numbering (`sequential_order_issues`), orphaned references, and any format-conformance notices (including Pandoc `:::figure` divs) recommending `/ms-format`;
   - List all pending `<!-- FIGURE-PLACEHOLDER: Fig. N -->` blocks from `PLACEHOLDER_STATUS` and unfilled `[AUTHOR TO INSERT: ...]` markers cleanly in the dashboard as pre-submission reminders—**not** as `HIGH` drafting defects (and skip redundant cards if already tracked under `PRE_FREEZE_RENDER_LOCK` / `AUTHOR_SIGNOFF_ONLY` in root `manuscript_reports/DEFERRED_BACKLOG.md`);
   - Run a **Telephone-Game Citation Check** flagging key empirical statistics cited only via secondary reviews rather than primary papers, and verify 1:1 citation-to-cohort/method accuracy.
6. **Template & Companion Sync:** On `*.template.md` drafts, confirm all `{{placeholder}}` tokens are intact; check whether changed titles/claims drifted out of sync with `COVER_LETTER*.md`, `REPORTING_SUMMARY*.md`, or `FIGURE_SPEC.md`.
7. **Venue Caps & Reporting Completeness:** Check active word/title/abstract/legend caps, UK/US spelling consistency, and required governance/reporting sections (Data Availability, Code Availability, software versions/seeds, AI disclosure, Competing Interests, Ethics/Reporting Summary).

### Step 3 — Emit Report & Structured Cards
1. Include a **Consistency Summary Dashboard** (`HARD_INVARIANTS` pass/fail, `PLACEHOLDER_STATUS`, `STYLE_DIAGNOSTICS` telemetry, and an **Internal Contradiction Table** if any `IC-*` conflicts exist).
2. Emit Recommendation Cards (`[CON-01]`, `[CON-02]`, ...) using categories: `numeric_contradiction`, `claim_calibration`, `provenance_binding`, `terminology_acronym`, `crossref_or_citation`, `template_or_companion_sync`, `venue_cap_or_spelling`, `reporting_checklist`, `pending_figure_placeholder` (plus optional `adjacent_insight`, 0–3 cap per `report_contract.md` §2C).

### Step 4 — Mandatory Independent Self-Review Pass
Invoke a **fresh read-only subagent** (`invoke_subagent`, TypeName `research`, Role `Consistency Fact-Checker`) to audit every `[CON-*]` card:
1. **Quote Verification:** Re-read the exact lines cited in both sides of every `numeric_contradiction`, `claim_calibration`, and `terminology_acronym` card to confirm the conflict is real and not a misread subset or valid rounding.
2. **Severity Calibration:** Confirm no soft style heuristic was inflated to `HIGH` priority.

Apply verifier edits, append `## Self-Review Audit Log`, write `<run_dir>/08_consistency_audit.md`, and validate:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" validate "<run_dir>/08_consistency_audit.md"
```
