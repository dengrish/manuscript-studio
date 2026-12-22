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

Resolve `<plugin_dir>` from the realpath of this skill file, two levels above its directory (`Path(skill_file).resolve().parents[2]`). See `report_contract.md` §0 for tool mappings.

Read [the shared review and standalone procedure](../../shared/references/specialists.md) first. Use only the assigned rubric during coordinated work.

Read [report_contract.md](../../shared/references/report_contract.md) (§§0–2, §4–5) before starting.

## Guardrails

1. **Read-Only on Manuscript & Codebase:** Write ONLY `<run_dir>/06_archive_rescue.md` (plus optional `<run_dir>/skill_feedback/ms-rescue.md` per `report_contract.md` §5). Never edit the manuscript, `SHELVED_RESULTS.md`, or scripts.
2. **Assess merit first.** Judge masked evidence under the same standard as material already in the paper. Lock that judgment before learning why it was excluded. Then distinguish a genuine unresolved flaw from a prior preference. Explain any reversal. An old rejection never establishes invalidity. Recheck real faults and retain counterevidence bearing on current claims.
3. **Bounded History Scan:** Keep `git log` inspection bounded (e.g., last ~30 relevant commits on manuscript/analysis directories) so archaeology stays high-signal rather than drowning in noise.

## Procedure

### Step 1 — Understand Current Manuscript State & Open Needs
1. Identify unresolved needs from current claims alone. Use masked evidence extracts where possible. Record the initial assessment before consulting reasons for exclusion and declare unavoidable exposure.
2. Identify needs where unused evidence could substantiate or limit the current claim. Allow an empty list.

### Step 2 — Audit All Archival & Past-Work Sources
Use [the placement protocol](../../shared/references/placement.md). For each candidate compare both published destinations with leaving it in the archive. Recheck active status, earlier restoration entries, exclusions and analytical provenance. Explicitly protect inconvenient findings that narrow a retained headline. A rescue needing an experiment stays pending. In a coordinated review, send independent evidence to the placement team for one CUT transfer per item. Never promote by copying an old narrative. For a disputed attribution or superseded method, use the [literature protocol](../../shared/references/literature.md) after the independent assessment locks. Start with relevant installed integrations, public concepts only and no duplicate novelty search.

Systematically inspect each authorised historical source:
1. **`SHELVED_RESULTS.md`** (and legacy **`CUT_FINDINGS.md`** if present) — every previously cut result, figure, or reviewer-reserve entry.
2. Only after independent triage compare authorised earlier analysis records with the current evidence under the history rules in the shared report contract. Record whether inputs, method, question or interpretation changed. If no reason for exclusion is documented, say so without inferring the authors' motives.
3. **Project `docs/`, `results/`, `scripts/`, and experiment notebooks** — analyses completed earlier in the project that never made it into the current draft.
4. **Bounded `git log`** (when inside a git repo) — check recent commits that removed or superseded analysis scripts or draft sections (`git log -n 30 --stat -- <project_dir>`).

### Step 3 — Classify Viable Candidates (`RE_INCLUDE` vs. `RESCUE_CANDIDATE`)
1. Include a **Past-Analysis Triage Table** listing every inspected candidate and its verdict (`RE_INCLUDE`, `RESCUE_CANDIDATE`, or `KEEP_SHELVED` with 1-line reason why it stays shelved).
2. Emit structured Recommendation Cards (`[RES-01]`, `[RES-02]`, ...) for actionable items only, using categories:
   - `re_include` — Valid evidence that improves the argument or its scientific qualifications. Specify verification and destination.
   - `rescue_candidate` — Previously failed, noisy, confounded, or incomplete analysis that can now be salvaged with a specific, concrete fix (e.g., applying the corrected normalization, running on the expanded dataset, fixing a known bug, or using a proper phylogenetic/clustered model).
   - `promote_to_reviewer_reserve` — Document out-of-scope work for later questions only when readers can assess the current conclusions without it.
   - `adjacent_insight` *(optional, 0–3 cap per `report_contract.md` §2C)* — Cross-cutting blind spot or framing opportunity surfaced from historical logs, archived drafts, or `git log`.
3. In **Evidence & Rationale** give the exact source version and file or commit, documented reason for exclusion (or `undocumented`), present merits and any material change. Preserve citation keys, stable IDs or full references needed to recover older numbering. For `rescue_candidate` specify the repair, inputs, falsification criterion and what would remain inconclusive.

### Independent Self-Review checks

1. **Artifact Existence Check:** Confirm every referenced archive entry, script, output file, or git commit actually exists and contains the numbers/analysis claimed.
2. **Flaw check:** Was any genuine methodological defect resolved? Retain the prior exclusion if its scientific justification still holds.
3. **Conflict check.** A rescue finding and the single CUT transfer it supports are complementary. Reference the finding in the transfer's rationale, use `Depends On` for genuine prerequisites and reserve `Potential Conflicts` for incompatible actions. Preserve dependent controls.
