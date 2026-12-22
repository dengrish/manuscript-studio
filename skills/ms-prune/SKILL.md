---
name: ms-prune
description: >-
  Decide where each result belongs across the main text, supplement and archive.
  Compare all six transfer directions, protect negative controls and critical
  qualifications, and quantify what a shorter story would lose or recover.
  Write only the read-only 03_prune_cut.md report.
---

# Evidence placement, pruning and recovery

*(Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md`; see `report_contract.md` §0 for cross-agent tool mappings.)*

Read [placement.md](../../shared/references/placement.md) before the audit. Assess the best attainable argument, including strong work hidden outside the main paper. Use a single home for each result with deliberate supporting detail elsewhere. Never move a finding because of its sign.

Read [report_contract.md](../../shared/references/report_contract.md) (§§0–2, §4–5) and [venue_guides.md](../../shared/references/venue_guides.md) before starting.

## Guardrails

1. **Read-Only on Manuscript Files:** Write ONLY `<run_dir>/03_prune_cut.md` (plus optional `<run_dir>/skill_feedback/ms-prune.md` per `report_contract.md` §5). Never edit `draft.md`, `REFERENCES*.md`, or `SHELVED_RESULTS.md`.
2. **Hard Integrity Guardrail (`NO_CHERRY_PICKING`):**
   - Cutting a **methodologically unreliable, confounded, underpowered, or failed-QC** exploratory analysis (`LOW_POWER_OR_UNRELIABLE`) to `SHELVED_RESULTS.md` is valid **only** when the report documents the exact reliability/QC flaw and cross-links `/ms-scrutinize` to confirm whether it should be fixed or dropped.
   - **Never** recommend silently cutting a *methodologically valid* negative control, failed replication, or contradicting subgroup that directly undermines a headline claim remaining in the manuscript. Flag such items explicitly as `MUST_RECONCILE_OR_QUALIFY` (either narrow/qualify the headline claim, keep the caveat, or fix a genuine bug via `/ms-scrutinize`).
3. **Zero Silent Evidence Deletion & Convergence Discipline (with Readability Override):** Only pure prose filler containing **zero unique empirical findings or numbers** (`GENERAL_BLOAT`) may be marked for direct deletion; every substantive removal from the submission must be archived verbatim to `SHELVED_RESULTS.md`. After considering all three homes including promotions, if no move improves the argument and the manuscript reads with focus, emit **`0` cards** rather than over-pruning essential evidence or ping-ponging recently settled items from `manuscript_reports/DEFERRED_BACKLOG.md` / prior `IMPLEMENTATION_LOG.md`. **Readability Override:** If reader confusion or dense secondary statistics obscure the decision, revisit prior KEEP recommendations. Compare a clearer sentence, a table, a promotion that explains the mechanism, a move to the supplement and archiving unrelated material. Honour `SETTLED_DECISIONS` unless the user reopens them. Density alone cannot justify removing evidence.

## Procedure

### Step 1 — Measure Word Budgets & Map Every Result to the Core Thesis
1. Discover `draft.md` (or `*.template.md`), `SUPPLEMENTARY*.md`, `REFERENCES*.md`, and any existing `SHELVED_RESULTS.md` (or legacy `CUT_FINDINGS.md`). Resolve `<run_dir>` (provided by `/ms-studio`/`/ms-review`, or standalone via `python3 "<plugin_dir>/shared/scripts/report_tools.py" init-run --reports-root "<manuscript_dir>/manuscript_reports" --agent "<antigravity|claude|codex>" --model "<active_model_id>" --label ms-prune` per `report_contract.md` §1) and generate exact SHA-256 frontmatter hashes via `python3 "<plugin_dir>/shared/scripts/report_tools.py" hash <files...>`.
2. **Optional Wave-1 Context (Standalone-Safe):** Per `report_contract.md` §1, read active Wave-1 reports in `<run_dir>/` (`04` `FALSE_FALSIFICATION_RISK`, `08` caps, `09` `REVIEWER_RESERVE`, `11` hidden gems, `12` `12_external_reviews.md` when present) plus latest `IMPLEMENTATION_LOG.md`, `EXPERIMENT_LOG.md`, and root `manuscript_reports/DEFERRED_BACKLOG.md` so verified/settled findings aren't cut; verify quotes directly and cite active IDs in `Depends On` / `Potential Conflicts`.
3. Run `report_tools.py preflight --draft "<draft_path>" [--supp "<supp_path>" ...] [--refs "<refs_path>"] [--numbers "<numbers_json>"]` with active venue hard caps (`--max-main-words`, `--max-abstract-words`, `--max-legend-words`, `--max-ed-legend-words`) to measure space by tier. Inspect `STYLE_DIAGNOSTICS` and `HARD_INVARIANTS`. Use the triggers in [writing_contract.md](../../shared/references/writing_contract.md) to identify passages to test with readers.
4. Predict the paper’s central claim from the evidence **before** reading the authors' preferred outline. Map every result, display, control and essential method to its current and proposed disposition tier. Identify what a reader would lose under each alternative. Explicitly search the supplement for the strongest missing explanation and the archive for decisive positive and negative findings. Recheck current data and eligibility before recommending reuse.
5. Present the strongest pair of alternative outlines. Start one from the minimum evidence needed to substantiate the central claim. Build the other around the most consequential buried result if it holds up. Compare the central claim, strongest challenge, legibility, word and figure cost, and reproducibility. If there is no credible rival outline, record what you checked and why the current one wins. Material required to evaluate a retained claim must remain in the submission.

### Step 1b — Write the alternative

**Explicitly attempt to construct a shorter, stronger version of the paper.** Follow [the exercise](../../shared/references/placement.md#construct-a-shorter-stronger-paper) even when no cut is initially obvious. Use the resulting comparison to decide which changes deserve cards. Under coordinated review the coordinator records the candidate in `deep/SHORTER.md`. For standalone pruning include it in `03_prune_cut.md` before the recommendation cards and have the independent verifier compare it to the original.

### Step 2 — Compare all six moves and the option to stay

For every result, compare Main, Supplement and Archive in a placement table. Include promotions, retained contradictions, empty tiers, estimated gross and net change in words and panels, costs of promotions, and the strongest rejected alternative. Use these exact transfer categories for CUT cards, in both standalone and orchestrated reviews.

| From | To | Category |
|---|---|---|
| Main | Supplement | `main_to_supplement` |
| Main | Archive | `main_to_archive` |
| Supplement | Main | `supplement_to_main` |
| Supplement | Archive | `supplement_to_archive` |
| Archive | Main | `archive_to_main` |
| Archive | Supplement | `archive_to_supplement` |

For each promotion check underlying results anew, answer why the prior placement no longer serves readers, and identify what it displaces. Compare the shortest defensible outline with the strongest alternative led by a buried result. Coordinate with ms-rescue and ms-structure. Own the placement decision in a single CUT card. Keep their evidence through explicit Depends On and Potential Conflicts fields. The coordinator records the ledger when using ms-review. Standalone users get the same assessment inside this report.

### Step 2b — Give a reason for each proposed cut
Record the primary reason below in Evidence & Rationale for demotions. Use the actual direction as Category. Only filler deletion can use GENERAL_BLOAT directly.
1. **`LENGTH_LIMIT`** *(archive -> `SHELVED_RESULTS.md`)* — Solid secondary results, panels, or details cut specifically to meet active journal word, display-item, or reference limits with minimal scientific loss.
2. **`GENERAL_BLOAT`** *(delete cleanly if 0 unique empirical findings; archive if holding reusable framing/citations)* — Repetitive background paragraphs, redundant Intro/Results/Discussion recapitulations, verbose setup paragraphs, filler transitions, or unnecessary methodological narration that add words without adding evidence.
3. **`OFF_STORY`** *(archive -> `SHELVED_RESULTS.md`)* — Tangential analyses or side findings that dilute focus and break narrative cohesion.
4. **`DENSITY_OVERLOAD`** *(archive tangential results -> `SHELVED_RESULTS.md`, OR offload secondary stats -> `SUPPLEMENTARY*.md` / Figures / Tables per [writing_contract.md](../../shared/references/writing_contract.md) §3 Rule 2)* — Too many parallel results or stacked secondary statistics (`nums/sent >= 2.5`, or `>= 5` numbers on secondary/sub-arm stats beyond a single clean Rule-1 claim / `>= 3` stacked parentheticals in any single sentence, even when total word count fits the venue cap) crowding out core takeaways. Do **not** skip density triage because `NO_CHERRY_PICKING` forbids cutting valid controls: honoring `NO_CHERRY_PICKING` requires stating the control's takeaway, direction, and scope boundary in plain English (with at most 1 headline metric, optionally paired with its primary `*P*`-value or null CI) in Main Text while offloading stacked secondary sub-arm numbers cleanly to `SUPPLEMENTARY*.md` (verbatim additive entries/tables if not already present), Tables, or Figure legends (`vanished=0`).
5. **`REVIEWER_RESERVE`** *(archive -> `SHELVED_RESULTS.md`)* — Clean, valid secondary analyses intentionally held back in reserve as ready-made rebuttal ammo for anticipated peer-review questions.
6. **`LOW_POWER_OR_UNRELIABLE`** *(archive -> `SHELVED_RESULTS.md` + cross-flag `/ms-scrutinize`)* — Exploratory, underpowered, noisy, confounded, or questionable-reliability analyses that do not reliably inform the paper's core findings (subject strictly to Guardrail #2).

### Step 3 — Compute Word-Budget Savings, Cut Ripples & Orphaned References
1. Include a **Word-Budget Savings Table** (`Tier | Current Words | Target Cap | Gross Additions | Gross Removals | Net Change | Final Words | Display Changes`) for each alternative. Include restored explanations, cross-references and new citations. Avoid counting an offload and an archival move twice.
2. For every proposed move or cut card (`[CUT-01]`, `[CUT-02]`, ...), explicitly document **4-Point Cut Ripples**:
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

5. **Bidirectional challenge:** Challenge each move and each keep. Recheck promotions against current inputs, search for active archive duplicates, and verify controls, nulls and qualifications in the proposed destination.

Apply verifier edits, append `## Self-Review Audit Log`, write `<run_dir>/03_prune_cut.md`, and validate:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" validate "<run_dir>/03_prune_cut.md"
```
