---
name: ms-prune
description: >-
  Read-only scope, length, and bloat pruning audit for Markdown scientific
  manuscripts. Proposes cutting weak, distracting, over-dense, length-exceeding,
  reviewer-reserve, or methodologically unreliable results to SHELVED_RESULTS.md,
  cutting pure general prose bloat, and removing newly orphaned references—under
  a strict no-cherry-picking integrity guardrail. Writes 03_prune_cut.md in
  the active run folder under manuscript_reports/ after independent
  self-review. Never edits manuscript files.
---

# `/ms-prune` — Scope, Length & Bloat Pruning Audit

Identify results, paragraphs, panels, supplementary items, and references that should be cut from the submission—archiving substantive results cleanly into `SHELVED_RESULTS.md` and deleting pure prose bloat—to make the manuscript sharper, more cohesive, less dense, and compliant with length limits. **Strictly read-only on manuscript files.**

*(Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md`; see `report_contract.md` §0 for cross-agent tool mappings.)*

Read [report_contract.md](../../shared/references/report_contract.md) (§§0–2, §4–5) and [venue_guides.md](../../shared/references/venue_guides.md) before starting.

## Guardrails

1. **Read-Only on Manuscript Files:** Write ONLY `<run_dir>/03_prune_cut.md` (plus optional `<run_dir>/skill_feedback/ms-prune.md` per `report_contract.md` §5). Never edit `draft.md`, `REFERENCES*.md`, or `SHELVED_RESULTS.md`.
2. **Hard Integrity Guardrail (`NO_CHERRY_PICKING`):**
   - Cutting a **methodologically unreliable, confounded, underpowered, or failed-QC** exploratory analysis (`LOW_POWER_OR_UNRELIABLE`) to `SHELVED_RESULTS.md` is valid **only** when the report documents the exact reliability/QC flaw and cross-links `/ms-scrutinize` to confirm whether it should be fixed or dropped.
   - **Never** recommend silently cutting a *methodologically valid* negative control, failed replication, or contradicting subgroup that directly undermines a headline claim remaining in the manuscript. Flag such items explicitly as `MUST_RECONCILE_OR_QUALIFY` (either narrow/qualify the headline claim, keep the caveat, or fix a genuine bug via `/ms-scrutinize`).
3. **Zero Silent Evidence Deletion & Convergence Discipline (with Readability Override):** Only pure prose filler containing **zero unique empirical findings or numbers** (`GENERAL_BLOAT`) may be marked for direct deletion; every cut containing actual data, analyses, or numbers must be archived verbatim to `SHELVED_RESULTS.md`. If the manuscript already fits active venue caps cleanly and reads with focus, emit **`0` cards** rather than over-pruning essential evidence or ping-ponging recently settled items from `manuscript_reports/DEFERRED_BACKLOG.md` / prior `IMPLEMENTATION_LOG.md`. **Readability Override:** Whenever Main Body `nums/sent >= 2.5` (verified to reflect genuine unreadability or stacked secondary stats, honoring `writing_contract.md` §3 Rule 3 as a triage trigger rather than a mechanical quota) or a user/cold reader reports poor comprehension, treat density overload as a concrete structural defect overriding repeat-run `KEEP` / anti-ping-pong inertia—warranting aggressive Main -> Supplement offloading and shelving tangential analyses to `SHELVED_RESULTS.md` (still honoring explicitly user-rejected items in `DEFERRED_BACKLOG.md` `SETTLED_DECISIONS` unless the user/cold reader asks to revisit readability or new dense prose was added).

## Procedure

### Step 1 — Measure Word Budgets & Map Every Result to the Core Thesis
1. Discover `draft.md` (or `*.template.md`), `SUPPLEMENTARY*.md`, `REFERENCES*.md`, and any existing `SHELVED_RESULTS.md` (or legacy `CUT_FINDINGS.md`). Resolve `<run_dir>` (provided by `/ms-studio`/`/ms-review`, or standalone via `python3 "<plugin_dir>/shared/scripts/report_tools.py" init-run --reports-root "<manuscript_dir>/manuscript_reports" --agent "<antigravity|claude|codex>" --model "<active_model_id>" --label ms-prune` per `report_contract.md` §1) and generate exact SHA-256 frontmatter hashes via `python3 "<plugin_dir>/shared/scripts/report_tools.py" hash <files...>`.
2. **Optional Wave-1 Context (Standalone-Safe):** Per `report_contract.md` §1, read active Wave-1 reports in `<run_dir>/` (`04` `FALSE_FALSIFICATION_RISK`, `08` caps, `09` `REVIEWER_RESERVE`, `11` hidden gems, `12` `12_external_reviews.md` when present) plus latest `IMPLEMENTATION_LOG.md`, `EXPERIMENT_LOG.md`, and root `manuscript_reports/DEFERRED_BACKLOG.md` so verified/settled findings aren't cut; verify quotes directly and cite active IDs in `Depends On` / `Potential Conflicts`.
3. Run `report_tools.py preflight --draft "<draft_path>" [--supp "<supp_path>" ...] [--refs "<refs_path>"] [--numbers "<numbers_json>"]` with active venue hard caps (`--max-main-words`, `--max-abstract-words`, `--max-legend-words`, `--max-ed-legend-words`) to compute exact word deficits **and** inspect `STYLE_DIAGNOSTICS` `nums/sent` (`nums_per_sentence`) and `HARD_INVARIANTS` density warnings (even when total words fit the cap, `nums/sent >= 2.5` or any single sentence stacking `>= 5` numbers on secondary/sub-arm stats beyond a single clean Rule-1 claim / `>= 3` parenthetical stats require `DENSITY_OVERLOAD` Main → Supplement offload or shelving triage, plus word headroom when `/ms-expand` additions are anticipated).
4. State the manuscript's **1-sentence core thesis** and map every subsection, paragraph, table, figure/placeholder panel, and supplementary note to its disposition tier: `ESSENTIAL` (`3–5` core narrative beats carrying the thesis -> keep in Main Results), `SUPPORTING` (valid secondary sweeps, extra cohorts, ablations -> offload as whole blocks to Extended Data / `SUPPLEMENTARY*.md` with at most a 1-clause pointer in Main Text rather than a dedicated Main paragraph), `TANGENTIAL` / `REVIEWER_RESERVE` (valid side stories or non-core audits that dilute focus -> proactively cut completely out of the submission into `SHELVED_RESULTS.md`, subject strictly to `NO_CHERRY_PICKING`), or `BLOAT` (`0` unique findings -> delete cleanly).

### Step 2 — Identify Cut Candidates Across All 6 Categories
Evaluate every candidate cut and assign exactly one category:
1. **`LENGTH_LIMIT`** *(archive -> `SHELVED_RESULTS.md`)* — Solid secondary results, panels, or details cut specifically to meet active journal word, display-item, or reference limits with minimal scientific loss.
2. **`GENERAL_BLOAT`** *(delete cleanly if 0 unique empirical findings; archive if holding reusable framing/citations)* — Repetitive background paragraphs, redundant Intro/Results/Discussion recapitulations, verbose setup paragraphs, filler transitions, or unnecessary methodological narration that add words without adding evidence.
3. **`OFF_STORY`** *(archive -> `SHELVED_RESULTS.md`)* — Tangential analyses or side findings that dilute focus and break narrative cohesion.
4. **`DENSITY_OVERLOAD`** *(archive tangential results -> `SHELVED_RESULTS.md`, OR offload secondary stats -> `SUPPLEMENTARY*.md` / Figures / Tables per [writing_contract.md](../../shared/references/writing_contract.md) §3 Rule 2)* — Too many parallel results or stacked secondary statistics (`nums/sent >= 2.5`, or `>= 5` numbers on secondary/sub-arm stats beyond a single clean Rule-1 claim / `>= 3` stacked parentheticals in any single sentence, even when total word count fits the venue cap) crowding out core takeaways. Do **not** skip density triage because `NO_CHERRY_PICKING` forbids cutting valid controls: honoring `NO_CHERRY_PICKING` requires stating the control's takeaway, direction, and scope boundary in plain English (with at most 1 headline metric, optionally paired with its primary `*P*`-value or null CI) in Main Text while offloading stacked secondary sub-arm numbers cleanly to `SUPPLEMENTARY*.md` (verbatim additive entries/tables if not already present), Tables, or Figure legends (`vanished=0`).
5. **`REVIEWER_RESERVE`** *(archive -> `SHELVED_RESULTS.md`)* — Clean, valid secondary analyses intentionally held back in reserve as ready-made rebuttal ammo for anticipated peer-review questions.
6. **`LOW_POWER_OR_UNRELIABLE`** *(archive -> `SHELVED_RESULTS.md` + cross-flag `/ms-scrutinize`)* — Exploratory, underpowered, noisy, confounded, or questionable-reliability analyses that do not reliably inform the paper's core findings (subject strictly to Guardrail #2).

### Step 3 — Compute Word-Budget Savings, Cut Ripples & Orphaned References
1. Include a **Word-Budget Savings Table** (`Current Words | Target Cap | Deficit | Proposed Savings by Category | Projected Final Words`).
2. For every proposed cut card (`[CUT-01]`, `[CUT-02]`, ...), explicitly document **4-Point Cut Ripples**:
   - **Orphaned References:** Citations used *exclusively* inside the cut passage (`0` remaining uses in Main Text, Legends, Methods, or shared-bib Supplement -> safe to remove).
   - **Display Anchors:** Any Figure/panel, Table, or Supplementary Note left uncited if this passage is removed.
   - **Acronym First-Use:** Any acronym whose sole Main-Text definition sits inside the cut passage (must move expansion to the next earliest use).
   - **Downstream Prose Dependencies:** Any Abstract, Discussion, or later Results sentence that references the cut finding and must be trimmed in lockstep.
3. Emit a dedicated **Orphaned References Summary Table** plus cards (`category: remove_orphaned_reference`) listing exact citation numbers/keys and confirming `0` remaining occurrences outside the proposed cuts (plus optional `adjacent_insight`, 0–3 cap per `report_contract.md` §2C, if scope-mapping surfaces a high-leverage cross-cutting gap).

### Step 4 — Mandatory Independent Self-Review Pass
Invoke a **fresh read-only subagent** (`invoke_subagent`, TypeName `research`, Role `Pruning & Integrity Verifier`) with the draft report and manuscript files to verify:
1. **Zero Cherry-Picking:** Audit every `LOW_POWER_OR_UNRELIABLE`, `OFF_STORY`, and `DENSITY_OVERLOAD` card to confirm no valid contradicting control or disconfirming subgroup on a retained headline claim is being swept under the rug (and that Main → Supplement `DENSITY_OVERLOAD` offloads retain Rule-1 takeaway, direction, and scope boundary in Main Text).
2. **Zero Lost Unique Findings in `GENERAL_BLOAT`:** Confirm every item marked for direct deletion truly contains zero unique numbers, controls, or empirical findings.
3. **Exact Orphan Reference Count:** Search the entire remaining manuscript (Abstract, Main, Methods, Legends, shared-bib Supplement) to confirm every reference flagged for deletion truly has **0** remaining in-text citations after the proposed cuts.
4. **Dangling Dependencies:** Confirm no remaining paragraph depends on a cut result without a matching adjustment noted.

Apply verifier edits, append `## Self-Review Audit Log`, write `<run_dir>/03_prune_cut.md`, and validate:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" validate "<run_dir>/03_prune_cut.md"
```
