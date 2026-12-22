---
name: ms-rescue
description: >-
  Read-only archaeology and rescue audit of SHELVED_RESULTS.md (and legacy
  CUT_FINDINGS.md), past experiment logs, docs/, results/, and bounded git
  history to find shelved or abandoned analyses worth re-including or rescuing
  given the manuscript's current thesis and state. Writes 06_archive_rescue.md
  in the active run folder under manuscript_reports/ after independent
  self-review. Never edits manuscript or code files.
---

# `/ms-rescue` — Past-Analysis & Shelved-Results Archaeology

Review `SHELVED_RESULTS.md` (and legacy `CUT_FINDINGS.md`), past revision history, project `docs/`, experiment logs, `results/`, and bounded `git log` history to find earlier analyses worth revisiting now—either **solid shelved results newly relevant** to the evolved story, or **abandoned experiments that can now be rescued** with a concrete fix. **Strictly read-only on manuscript and code files.**

*(Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md`; see `report_contract.md` §0 for cross-agent tool mappings.)*

Read [report_contract.md](../../shared/references/report_contract.md) (§§0–2, §4–5) before starting.

## Guardrails

1. **Read-Only on Manuscript & Codebase:** Write ONLY `<run_dir>/06_archive_rescue.md` (plus optional `<run_dir>/skill_feedback/ms-rescue.md` per `report_contract.md` §5). Never edit the manuscript, `SHELVED_RESULTS.md`, or scripts.
2. **Prevent Zombie Resurrections:** Never recommend reviving a shelved or failed experiment unless you explicitly state **(a) why it was originally shelved or abandoned** and **(b) what concretely changed** (shifted thesis, new dataset, fixed bug, cleaner cohort/model, anticipated reviewer critique) that resolves the original reason.
3. **Bounded History Scan:** Keep `git log` inspection bounded (e.g., last ~30 relevant commits on manuscript/analysis directories) so archaeology stays high-signal rather than drowning in noise.

## Procedure

### Step 1 — Understand Current Manuscript State & Open Needs
1. Read `draft.md`, `SUPPLEMENTARY*.md`, and root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md` (plus legacy `<run_dir>/DEFERRED_BACKLOG.md` if present). Resolve `<run_dir>` (provided by `/ms-studio`/`/ms-review`, or standalone via `python3 "<plugin_dir>/shared/scripts/report_tools.py" init-run --reports-root "<manuscript_dir>/manuscript_reports" --agent "<antigravity|claude|codex>" --model "<active_model_id>" --label ms-rescue` per `report_contract.md` §1). When invoked standalone, optionally skim existing `01_lit_novelty.md`, `03_prune_cut.md`, `04_analysis_audit.md`, or `09_peer_review.md` if present; **when invoked inside `/ms-review` Wave 1, stay strictly blind to sibling specialist reports in `<run_dir>`**. Generate exact SHA-256 frontmatter hashes via `python3 "<plugin_dir>/shared/scripts/report_tools.py" hash <files...>`.
2. List the top 3–6 active narrative or evidentiary needs where a past analysis could help.

### Step 2 — Audit All Archival & Past-Work Sources
Use [the placement protocol](../../shared/references/placement.md). For each candidate compare both published destinations with leaving it in the archive. Recheck active status, earlier restoration entries, exclusions and analytical provenance. Explicitly protect inconvenient findings that narrow a retained headline. A rescue needing an experiment stays pending. In a coordinated review, send independent evidence to the placement team for one CUT transfer per item. Never promote by copying an old narrative.

Systematically inspect each authorised historical source:
1. **`SHELVED_RESULTS.md`** (and legacy **`CUT_FINDINGS.md`** if present) — every previously cut result, figure, or reviewer-reserve entry.
2. **`manuscript_reports/DEFERRED_BACKLOG.md`, `manuscript_reports/history/`, and `manuscript_reports/*/history/` (plus any `manuscript_reports/*/DEFERRED_BACKLOG.md`)** — past synthesis logs (`EXPERIMENT_LOG.md`, `IMPLEMENTATION_LOG.md`, deferred backlogs, prior `03_prune_cut.md` / `05_analysis_expand.md`) across both legacy flat and timestamped run folders.
3. **Project `docs/`, `results/`, `scripts/`, and experiment notebooks** — analyses completed earlier in the project that never made it into the current draft.
4. **Bounded `git log`** (when inside a git repo) — check recent commits that removed or superseded analysis scripts or draft sections (`git log -n 30 --stat -- <project_dir>`).

### Step 3 — Classify Viable Candidates (`RE_INCLUDE` vs. `RESCUE_CANDIDATE`)
1. Include a **Past-Analysis Triage Table** listing every inspected candidate and its verdict (`RE_INCLUDE`, `RESCUE_CANDIDATE`, or `KEEP_SHELVED` with 1-line reason why it stays shelved).
2. Emit structured Recommendation Cards (`[RES-01]`, `[RES-02]`, ...) for actionable items only, using categories:
   - `re_include` — Previously shelved valid analysis/result whose relevance jumped given the current manuscript thesis, reframing, or reviewer anticipation (ready to integrate into Main Results or Supplement without major recomputation).
   - `rescue_candidate` — Previously failed, noisy, confounded, or incomplete analysis that can now be salvaged with a specific, concrete fix (e.g., applying the corrected normalization, running on the expanded dataset, fixing a known bug, or using a proper phylogenetic/clustered model).
   - `promote_to_reviewer_reserve` — Uncatalogued past experiment in `docs/`/`results/` that shouldn't enter Main Text now but should be documented in `SHELVED_RESULTS.md` as ready R1 rebuttal ammo.
   - `adjacent_insight` *(optional, 0–3 cap per `report_contract.md` §2C)* — Cross-cutting blind spot or framing opportunity surfaced from historical logs, archived drafts, or `git log`.
3. For every card, **Evidence & Rationale** MUST state: exact file/commit provenance, *original reason dropped/abandoned*, and *what changed now*. For `rescue_candidate` cards, **Action** MUST include the exact fix script/data plan and a **falsification criterion**.

### Step 4 — Mandatory Independent Self-Review Pass
Invoke a **fresh read-only subagent** (`invoke_subagent`, TypeName `research`, Role `Archive Provenance & Viability Auditor`) to verify every `[RES-*]` card:
1. **Artifact Existence Check:** Confirm every referenced archive entry, script, output file, or git commit actually exists and contains the numbers/analysis claimed.
2. **Original Flaw Resolution Check:** Challenge each `rescue_candidate` and `re_include`—if the original reason it was dropped (e.g., irredeemable confound, severe bloat, length overrun) still holds unresolved, drop or downgrade the card.
3. **Cross-Report Conflict Check (Standalone Only):** When invoked standalone (not in `/ms-review` Wave 1), explicitly populate `Potential Conflicts` whenever a card revives material currently targeted by `03_prune_cut.md` or overlapping `05_analysis_expand.md`.

Apply verifier edits, append `## Self-Review Audit Log`, write `<run_dir>/06_archive_rescue.md`, and validate:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" validate "<run_dir>/06_archive_rescue.md"
```
