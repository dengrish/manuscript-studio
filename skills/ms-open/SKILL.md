---
name: ms-open
description: >-
  Read-only unconstrained, first-principles open-ended manuscript review for
  Markdown scientific papers. Steps back from rigid checklists like a sharp
  senior colleague reading the draft to uncover overlooked contributions—hidden headlines, unstated
  assumptions, elephants in the room, conceptual reframings, or non-obvious
  connections (emitting 0 cards when already converged). Writes 11_open_review.md
  in the active run folder under manuscript_reports/ after lightweight grounding
  self-review. Never edits manuscript or code files.
---

# `/ms-open` — Unconstrained First-Principles Open-Ended Review

Read the manuscript with **fresh, unprimed eyes**—like a sharp senior colleague reading a draft over coffee and asking *"how do we turn this from a solid paper into an unforgettable one?"* Deliberately avoids narrow rubrics so it catches forest-for-the-trees opportunities, unstated assumptions, buried headlines, and cross-disciplinary leaps that checklist-driven specialists miss. **Strictly read-only on manuscript and code files.**

*(Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md`; see `report_contract.md` §0 for cross-agent tool mappings.)*

Read [the shared review and standalone procedure](../../shared/references/specialists.md) first. Use only the assigned rubric during coordinated work.

Read [report_contract.md](../../shared/references/report_contract.md) (§§0–2, §5) before starting.

## Guardrails

1. **Read-Only on Manuscript & Codebase:** Write ONLY `<run_dir>/11_open_review.md` (plus optional `<run_dir>/skill_feedback/ms-open.md` per `report_contract.md` §5). Never edit manuscript files, Supplements, or code.
2. **Anti-Checklist / Anti-Filler Discipline:** Do **NOT** repeat routine copyediting, formatting, typo/spelling checks, or generic boilerplate (*"tighten the Abstract, clarify figure labels, discuss limitations"*) unless tied directly to a major leap in scientific impact.
3. **Selectivity:** Report the few ideas most likely to change the paper. Zero recommendations are valid. Judge the current draft without counting previous votes.
4. **Independence:** Before seeing any conclusions from other reviewers, reconstruct the strongest supported discovery, a rival interpretation and what observation would separate them. Compare those with the framing the authors chose. Preserve the independent reading even if the group later disagrees.

---

## Procedure

### Step 1 — Unprimed Read of the Manuscript
1. Read only the assigned material. For `opening_read` use only the assigned [opening exposure](../../shared/references/contribution.md) before this rubric. For a Studio `whole_read`, first complete the isolated [whole-paper reading](../../shared/references/comprehension.md) before using this rubric. For a cold excerpt, record what you infer and stop there. A full standalone reading can include the supplied supplement afterwards.
2. For a full-paper assignment, read the draft end-to-end as a curious, skeptical scientist—not as a copyeditor—noting where your intuition perks up, where a deeper insight seems buried, or where an implicit assumption goes unchallenged.

### Step 2 — High-Altitude Open Provocations (Not a Mandatory Checklist)
Use these open lenses purely as starting sparks—follow whatever genuinely matters most for *this* manuscript:
- **Is the strongest paper actually the one being told?** Is the true breakthrough buried in a later section or Supplement, or are two different papers squeezed into one?
- **What is the elephant in the room?** What fundamental biological, conceptual, or methodological question would a sharp colleague ask first that no standard checklist covers?
- **Are core framing or archetype choices mismatched?** (e.g., pitching an incremental accuracy method when the real contribution is a biological principle, scaling law, or failure-mode discovery—or vice versa.)
- **What unstated assumption could be inverted, stress-tested, or turned into a sharper claim?**
- **What unexpected synthesis, cross-field connection, or crisp unifying mental model would make a reader outside the narrow subfield remember this paper a year from now?**

### Step 3 — Emit Concise Open-Ended Report & Cards (`[OPEN-01]` …)
1. Write a candid **First-Principles Executive Impression** (1–2 short paragraphs: what makes this work genuinely compelling right now, what holds it back from maximum impact—if anything—and the single biggest lever available or why the framing is ready).
2. Emit grounded structured Recommendation Cards (`[OPEN-01]`, `[OPEN-02]`, ...) per [report_contract.md](../../shared/references/report_contract.md) using flexible categories:
   - `big_picture_reframe` — Major story-level or positioning shift that unlocks much higher impact.
   - `hidden_gem` — Under-emphasized finding, signal, or insight already in the work that deserves center stage.
   - `elephant_in_room` — Fundamental conceptual/biological question or unstated assumption left unaddressed.
   - `conceptual_leap` — Non-obvious unifying principle, cross-field bridge, or thought experiment that elevates significance.
   - `strategic_elevation` — High-leverage scientific, experimental, or presentation leap outside narrow checklists.
   - `adjacent_insight` *(optional, 0–3 cap per `report_contract.md` §2C)* — Specific cross-cutting link to another workflow dimension.
3. Keep each card concrete and grounded: cite exact manuscript sections/lines in **Evidence & Rationale**, and state a clear, actionable direction in **Action** (including a falsification criterion if proposing a conceptual/empirical test).

### Independent Self-Review checks

1. **Factual Grounding:** Confirm every quoted claim, number, or section reference matches the manuscript accurately (fix or drop hallucinated details).
2. **Already-Addressed Check:** Flag any suggestion the draft or Supplement already accomplishes (reframe as a visibility/prominence issue or drop if genuinely redundant).
3. **Preserve Creative Ambition:** Do **NOT** kill or water down bold, high-leverage ideas merely because they are ambitious or require rethinking the draft—only trim generic checklist filler.
