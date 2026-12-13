---
name: ms-open
description: >-
  Read-only unconstrained, first-principles open-ended manuscript review for
  Markdown scientific papers. Steps back from rigid checklists like a sharp
  senior colleague reading the draft over coffee to surface up to 7 highest-
  leverage ideas that transform the paper's impact—hidden headlines, unstated
  assumptions, elephants in the room, conceptual reframings, or non-obvious
  connections (emitting 0 cards when already converged). Writes 11_open_review.md
  in the active run folder under manuscript_reports/ after lightweight grounding
  self-review. Never edits manuscript or code files.
---

# `/ms-open` — Unconstrained First-Principles Open-Ended Review

Read the manuscript with **fresh, unprimed eyes**—like a sharp senior colleague reading a draft over coffee and asking *"how do we turn this from a solid paper into an unforgettable one?"* Deliberately avoids narrow rubrics so it catches forest-for-the-trees opportunities, unstated assumptions, buried headlines, and cross-disciplinary leaps that checklist-driven specialists miss. **Strictly read-only on manuscript and code files.**

*(Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md` so symlinks in `~/.claude/skills/` or `~/.codex/skills/` reach `<plugin_dir>/shared/...`; see `report_contract.md` §0 for Antigravity, Claude Code, and Codex tool mappings.)*

Read [report_contract.md](../../shared/references/report_contract.md) (§§0–2, §5) before starting.

## Guardrails

1. **Read-Only on Manuscript & Codebase:** Write ONLY `<run_dir>/11_open_review.md` (plus optional `<run_dir>/skill_feedback/ms-open.md` per `report_contract.md` §5, where `<run_dir>` is passed by `/ms-studio`/`/ms-review` or initialized standalone via `report_tools.py init-run`). Never edit manuscript files, Supplements, or code.
2. **Anti-Checklist / Anti-Filler Discipline:** Do **NOT** repeat routine copyediting, formatting, typo/spelling checks, or generic boilerplate (*"tighten the Abstract, clarify figure labels, discuss limitations"*) unless tied directly to a major leap in scientific impact.
3. **Selectivity & Convergence (0–7 Ideas Max):** Emit **0–7** genuinely high-leverage recommendations. If the paper's framing, ambition, and synthesis are already strong and converged (e.g., on a repeat review pass), emit **`0` cards** (`report_contract.md` §2C)—never invent artificial reframings to fill a quota. Respect any root `manuscript_reports/DEFERRED_BACKLOG.md` `INTENTIONALLY_DEFERRED_R1` or `SETTLED_DECISIONS` items unless new evidence invalidates them.
4. **Epistemic Independence (Wave 1 Blind):** When invoked inside `/ms-review` Wave 1, do **NOT** read sibling specialist reports in `<run_dir>`. Preserve an uncontaminated first-principles read.

---

## Procedure

### Step 1 — Unprimed Read of the Manuscript
1. Locate and read `draft.md` (or `*.template.md`) and skim `SUPPLEMENTARY*.md` (plus `README.md` or high-level project context if helpful for understanding what data/results exist). Resolve `<run_dir>` (provided by `/ms-studio`/`/ms-review`, or standalone via `python3 "<plugin_dir>/shared/scripts/report_tools.py" init-run --reports-root "<manuscript_dir>/manuscript_reports" --agent "<antigravity|claude|codex>" --model "<active_model_id>" --label ms-open` per `report_contract.md` §1) and generate exact SHA-256 frontmatter hashes via `python3 "<plugin_dir>/shared/scripts/report_tools.py" hash <files...>`.
2. Read the draft end-to-end as a curious, skeptical scientist—not as a copyeditor—noting where your intuition perks up, where a deeper insight seems buried, or where an implicit assumption goes unchallenged.

### Step 2 — High-Altitude Open Provocations (Not a Mandatory Checklist)
Use these open lenses purely as starting sparks—follow whatever genuinely matters most for *this* manuscript:
- **Is the strongest paper actually the one being told?** Is the true breakthrough buried in a later section or Supplement, or are two different papers squeezed into one?
- **What is the elephant in the room?** What fundamental biological, conceptual, or methodological question would a sharp colleague ask first that no standard checklist covers?
- **Are core framing or archetype choices mismatched?** (e.g., pitching an incremental accuracy method when the real contribution is a biological principle, scaling law, or failure-mode discovery—or vice versa.)
- **What unstated assumption could be inverted, stress-tested, or turned into a sharper claim?**
- **What unexpected synthesis, cross-field connection, or crisp unifying mental model would make a reader outside the narrow subfield remember this paper a year from now?**

### Step 3 — Emit Concise Open-Ended Report & Cards (`[OPEN-01]` … `[OPEN-07]`)
1. Write a candid **First-Principles Executive Impression** (1–2 short paragraphs: what makes this work genuinely compelling right now, what holds it back from maximum impact—if anything—and the single biggest lever available or why the framing is ready).
2. Emit **0–7** structured Recommendation Cards (`[OPEN-01]`, `[OPEN-02]`, ...) per [report_contract.md](../../shared/references/report_contract.md) using flexible categories:
   - `big_picture_reframe` — Major story-level or positioning shift that unlocks much higher impact.
   - `hidden_gem` — Under-emphasized finding, signal, or insight already in the work that deserves center stage.
   - `elephant_in_room` — Fundamental conceptual/biological question or unstated assumption left unaddressed.
   - `conceptual_leap` — Non-obvious unifying principle, cross-field bridge, or thought experiment that elevates significance.
   - `strategic_elevation` — High-leverage scientific, experimental, or presentation leap outside narrow checklists.
   - `adjacent_insight` *(optional, 0–3 cap per `report_contract.md` §2C)* — Specific cross-cutting link to another workflow dimension.
3. Keep each card concrete and grounded: cite exact manuscript sections/lines in **Evidence & Rationale**, and state a clear, actionable direction in **Action** (including a falsification criterion if proposing a conceptual/empirical test).

### Step 4 — Lightweight Grounding Self-Review (Preserve Ambition)
Invoke a **fresh read-only subagent** (`invoke_subagent`, TypeName `research`, Role `Open-Review Grounding Verifier`) with the draft report and manuscript paths to verify every `[OPEN-*]` card on three narrow checks only:
1. **Factual Grounding:** Confirm every quoted claim, number, or section reference matches the manuscript accurately (fix or drop hallucinated details).
2. **Already-Addressed Check:** Flag any suggestion the draft or Supplement already accomplishes (reframe as a visibility/prominence issue or drop if genuinely redundant).
3. **Preserve Creative Ambition:** Do **NOT** kill or water down bold, high-leverage ideas merely because they are ambitious or require rethinking the draft—only trim generic checklist filler.

Apply verifier edits, append `## Self-Review Audit Log`, write `<run_dir>/11_open_review.md`, and validate:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" validate "<run_dir>/11_open_review.md"
```
