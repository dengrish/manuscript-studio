---
name: ms-prune
description: >-
  Decide where each result belongs across the main text, supplement and archive.
  Compare all six transfer directions, protect negative controls and critical
  qualifications, and quantify what a shorter story would lose or recover.
  Write only the read-only 03_prune_cut.md report.
---

# Evidence placement, pruning and recovery

Resolve `<plugin_dir>` from the realpath of this skill file, two levels above its directory (`Path(skill_file).resolve().parents[2]`). See `report_contract.md` §0 for tool mappings.

Read [the shared review and standalone procedure](../../shared/references/specialists.md) first. Use only the assigned rubric during coordinated work.

Read [placement.md](../../shared/references/placement.md) before the audit. Assess the best attainable argument, including strong work hidden outside the main paper. Use a single home for each result with deliberate supporting detail elsewhere. Never move a finding because of its sign.

Read [report_contract.md](../../shared/references/report_contract.md) (§§0–2, §4–5) and [venue_guides.md](../../shared/references/venue_guides.md) before starting.

## Guardrails

1. **Read-Only on Manuscript Files:** Write ONLY `<run_dir>/03_prune_cut.md` (plus optional `<run_dir>/skill_feedback/ms-prune.md` per `report_contract.md` §5). Never edit `draft.md`, `REFERENCES*.md`, or `SHELVED_RESULTS.md`.
2. **Hard Integrity Guardrail (`NO_CHERRY_PICKING`):**
   - Cutting a **methodologically unreliable, confounded, underpowered, or failed-QC** exploratory analysis (`LOW_POWER_OR_UNRELIABLE`) to `SHELVED_RESULTS.md` is valid **only** when the report documents the exact reliability/QC flaw and cross-links `/ms-scrutinize` to confirm whether it should be fixed or dropped.
   - **Never** recommend silently cutting a *methodologically valid* negative control, failed replication, or contradicting subgroup that directly undermines a headline claim remaining in the manuscript. Flag such items explicitly as `MUST_RECONCILE_OR_QUALIFY` (either narrow/qualify the headline claim, keep the caveat, or fix a genuine bug via `/ms-scrutinize`).
3. **Preserve evidence.** Only pure filler with no unique results or numbers qualifies for direct deletion (`GENERAL_BLOAT`). Archive substantive removals verbatim. Compare all three destinations independently. Prior keep and cut decisions carry no evidentiary weight. Keep the current placement when the alternatives weaken understanding or verification.

## Procedure

### Step 1 — Measure Word Budgets & Map Every Result to the Core Thesis
1. Work from authorised main, supplement and archive evidence with earlier editorial verdicts masked where feasible.
2. Build the minimum complete argument. Remove one result at a time, then test combinations for lost context, uncertainty, competing explanations and reproducibility. Restore every necessary qualification.
3. Run `report_tools.py preflight --draft "<draft_path>" [--supp "<supp_path>" ...] [--refs "<refs_path>"] [--numbers "<numbers_json>"]` with active venue hard caps (`--max-main-words`, `--max-abstract-words`, `--max-legend-words`, `--max-ed-legend-words`) to measure space by tier. Inspect `STYLE_DIAGNOSTICS` and `HARD_INVARIANTS`. Use the triggers in [writing_contract.md](../../shared/references/writing_contract.md) to identify passages to test with readers.
4. Predict the paper’s central claim from the evidence **before** reading the authors' preferred outline. Map every result, display, control and essential method to its current and proposed disposition tier. Identify what a reader would lose under each alternative. Explicitly search the supplement for the strongest missing explanation and the archive for decisive positive and negative findings. Recheck current data and eligibility before recommending reuse.
5. Supply the minimal version for the [four-way comparison](../../shared/references/adjudication.md). Defend the strongest omitted result, test whether it belongs higher up and identify what it displaces. No cutting quota.

### Step 1b — Write the alternative

**Explicitly attempt to construct a shorter, stronger version of the paper.** Follow [the exercise](../../shared/references/placement.md#construct-a-shorter-stronger-paper) even when no cut is initially obvious. Use the resulting comparison to decide which changes deserve cards. Under coordinated review the coordinator records the candidate in `deep/SHORTER.md`. For standalone pruning include it in `03_prune_cut.md` before the recommendation cards and have the independent verifier compare it to the original.

### Step 2 — Compare all six moves and the option to stay

Use the [contribution hierarchy](../../shared/references/contribution.md) to identify what supports or qualifies the central advance. An impressive demonstration may be secondary. Never demote a material caveat just because it complicates the pitch. For every result, compare Main, Supplement and Archive in a placement table. Include promotions, retained contradictions, empty tiers, estimated gross and net change in words and panels, costs of promotions, and the strongest rejected alternative. Use these exact transfer categories for CUT cards, in both standalone and orchestrated reviews.

| From | To | Category |
|---|---|---|
| Main | Supplement | `main_to_supplement` |
| Main | Archive | `main_to_archive` |
| Supplement | Main | `supplement_to_main` |
| Supplement | Archive | `supplement_to_archive` |
| Archive | Main | `archive_to_main` |
| Archive | Supplement | `archive_to_supplement` |

For each promotion check underlying results anew, answer why the prior placement no longer serves readers, and identify what it displaces. Compare the shortest defensible outline with the strongest alternative led by a buried result. Coordinate with ms-rescue and ms-structure. Own the placement decision in a single CUT card. Link supporting evidence in the rationale, genuine prerequisites in `Depends On` and only incompatible actions in `Potential Conflicts`. Supporting RES and STR cards do not compete with their single CUT transfer. The coordinator records the ledger when using ms-review. Standalone users get the same assessment inside this report.

### Step 2b — Give a reason for each proposed cut
Record the primary reason below in Evidence & Rationale for demotions. Use the actual direction as Category. Only filler deletion can use GENERAL_BLOAT directly.
1. **`LENGTH_LIMIT`** *(archive -> `SHELVED_RESULTS.md`)* — Solid secondary results, panels, or details cut specifically to meet active journal word, display-item, or reference limits with minimal scientific loss.
2. **`GENERAL_BLOAT`** *(delete cleanly if 0 unique empirical findings; archive if holding reusable framing/citations)* — Repetitive background paragraphs, redundant Intro/Results/Discussion recapitulations, verbose setup paragraphs, filler transitions, or unnecessary methodological narration that add words without adding evidence.
3. **`OFF_STORY`** *(archive -> `SHELVED_RESULTS.md`)* — Tangential analyses or side findings that dilute focus and break narrative cohesion.
4. **`DENSITY_OVERLOAD`** — Test whether readers can reconstruct the comparison. Try a short explanation, a table or a verified move following [writing_contract.md](../../shared/references/writing_contract.md) section 3. Preserve adverse results and scope with the claim. A count alone cannot justify a move.
5. **`REVIEWER_RESERVE`** — A documented secondary analysis outside the current scope may be retained for later questions only if its absence cannot change the interpretation of a submitted claim.
6. **`LOW_POWER_OR_UNRELIABLE`** *(archive -> `SHELVED_RESULTS.md` + cross-flag `/ms-scrutinize`)* — Exploratory, underpowered, noisy, confounded, or questionable-reliability analyses that do not reliably inform the paper's core findings (subject strictly to Guardrail #2).

### Step 3 — Compute Word-Budget Savings, Cut Ripples & Orphaned References
1. Include a **Word-Budget Savings Table** (`Tier | Current Words | Target Cap | Gross Additions | Gross Removals | Net Change | Final Words | Display Changes`) for each alternative. Include restored explanations, cross-references and new citations. Avoid counting an offload and an archival move twice.
2. For every proposed move or cut card (`[CUT-01]`, `[CUT-02]`, ...), explicitly document **4-Point Cut Ripples**:
   - **Orphaned references.** Identify citations unique to the cut passage and recheck all planned destinations under the correct bibliography. Before recommending removal, map every local citation number in archived material to a stable key, DOI or full bibliographic entry for later recovery. Preserve that mapping and the verbatim passage together in the proposed archive entry.
   - **Display Anchors:** Any Figure/panel, Table, or Supplementary Note left uncited if this passage is removed.
   - **Acronym First-Use:** Any acronym whose sole Main-Text definition sits inside the cut passage (must move expansion to the next earliest use).
   - **Downstream Prose Dependencies:** Any Abstract, Discussion, or later Results sentence that references the cut finding and must be trimmed in lockstep.
3. Emit an **Orphaned References Summary Table** plus cards (`category: remove_orphaned_reference`) listing exact numbers or keys only after confirming `0` remaining uses. A missing identifier alone warrants no new search. For a genuinely ambiguous source use a targeted [literature check](../../shared/references/literature.md) after blind work locks, with relevant installed integrations first and public bibliographic facts only. Avoid duplicate searches. Hold any unresolved deletion. Keep optional `adjacent_insight` cards within the 0–3 cap per `report_contract.md` §2C.

### Independent Self-Review checks

1. **Zero Cherry-Picking:** Audit every `LOW_POWER_OR_UNRELIABLE`, `OFF_STORY`, and `DENSITY_OVERLOAD` card to confirm no valid contradicting control or disconfirming subgroup on a retained headline claim is being swept under the rug (and that Main → Supplement `DENSITY_OVERLOAD` offloads retain Rule-1 takeaway, direction, and scope boundary in Main Text).
2. **Zero Lost Unique Findings in `GENERAL_BLOAT`:** Confirm every item marked for direct deletion truly contains zero unique numbers, controls, proof steps, assumptions or empirical findings.
3. **Exact Orphan Reference Count:** Search the entire remaining manuscript (Abstract, Main, Methods, Legends, shared-bib Supplement) to confirm every reference flagged for deletion truly has **0** remaining in-text citations after the proposed cuts.
4. **Dangling Dependencies:** Confirm no remaining paragraph depends on a cut result without a matching adjustment noted.
5. **Bidirectional challenge:** Challenge each move and each keep. Recheck promotions against current inputs, search for active archive duplicates, and verify controls, nulls and qualifications in the proposed destination.
