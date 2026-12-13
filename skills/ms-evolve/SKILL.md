---
name: ms-evolve
description: >-
  Opt-in plugin self-improvement skill for manuscript-studio. Reads friction
  notes written to manuscript_reports/*/skill_feedback/*.md (and legacy flat
  manuscript_reports/skill_feedback/*.md, plus direct user feedback) after a
  review or synthesis run, filters out one-off paper-specific overfitting and
  prompt creep, proposes minimal generalizable improvements to SKILL.md
  contracts, shared references, or shared/scripts/*.py, applies user-approved
  patches under a mandatory unittest + fresh diff-audit gate, and archives
  processed feedback. Never edits manuscript files.
---

# `/ms-evolve` — Gated Self-Improvement for `manuscript-studio`

Review real-world friction captured during manuscript reviews or synthesis runs (`<manuscript_dir>/manuscript_reports/*/skill_feedback/*.md`, legacy flat `manuscript_reports/skill_feedback/*.md`, or direct user feedback) and apply **minimal, generalizable, test-verified improvements** to the `manuscript-studio` plugin itself. **Strictly read-only on manuscript files; the sole skill authorized to edit `<plugin_dir>`.**

*(Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md` so symlinks in `~/.claude/skills/` or `~/.codex/skills/` reach `<plugin_dir>/shared/...`; see `report_contract.md` §0 for Antigravity, Claude Code, and Codex tool mappings.)*

Read [report_contract.md](../../shared/references/report_contract.md) §5 before starting.

## Guardrails

1. **Never Touch Manuscript Files:** Read ONLY `<manuscript_dir>/manuscript_reports/*/skill_feedback/*.md` and legacy flat `<manuscript_dir>/manuscript_reports/skill_feedback/*.md` (plus read-only excerpts of logs/reports if needed to confirm a friction example). Never edit the manuscript, Supplement, `SHELVED_RESULTS.md`, or accompanying tool repository.
2. **Anti-Bloat & Anti-Overfitting Filter:** Reject any proposed change that:
   - only helps a single quirk of the current paper instead of generalizing to `>=3` unrelated manuscripts;
   - bloats concise skills without a concrete observed failure (prefer tightening or replacing an unclear line over appending new sections; never re-introduce always-on `rules/`);
   - chases speculative regex edge cases or piles fragile regex heuristics into `shared/scripts/ms_manuscript.py` / `shared/scripts/ms_renumber.py` where a structural parser fix, downgrading a check to an advisory warning, or clarifying a `SKILL.md` instruction is simpler and safer.
3. **Human Approval Before Any Plugin Edit:** Present the filtered change plan first and wait for explicit approval before editing any file in `<plugin_dir>`.
4. **Mandatory Unit-Test & Fresh Diff Gate:** Never leave `<plugin_dir>` with failing tests or broken skill links. If `unittest` fails and cannot be cleanly fixed, revert **only the specific files modified by `/ms-evolve`** immediately (never run `git reset --hard` on a dirty plugin tree). Never push to git remotes without explicit user confirmation.

---

## Procedure

### Step 1 — Write-Lock Check, Collect Friction Notes & Inspect Plugin Git State
1. **Locate `<manuscript_dir>/manuscript_reports` (if working from a manuscript) & Enforce Plugin Write Lock FIRST:**
   - First check whether a manuscript directory / `<manuscript_dir>/manuscript_reports` exists in the workspace or user prompt. Whenever it exists, you MUST pass `--reports-dir` so per-manuscript local locks are enforced (omit `--reports-dir` only for standalone user-prompt-only plugin evolution with no manuscript context):
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" config check \
  --action plugin [--reports-dir "<manuscript_dir>/manuscript_reports"]
```
   - If this exits non-zero (`LOCKED`), **STOP IMMEDIATELY**—do not propose or apply edits to `<plugin_dir>`; show the lock output and re-enable command to the user.
2. Scan both `<manuscript_dir>/manuscript_reports/skill_feedback/*.md` (legacy flat) and `<manuscript_dir>/manuscript_reports/*/skill_feedback/*.md` (all timestamped agent/model run folders, noting which agent/model logged each friction note), plus any direct feedback from the user prompt.
   - If zero feedback files exist and the user gave no direct improvement request, report *"No skill friction notes recorded in this round—plugin needs no changes"* and stop cleanly.
3. Check `<plugin_dir>` git state (`git -C "<plugin_dir>" status --short`). If `<plugin_dir>` has unrelated uncommitted edits, flag them to the user before proceeding.

### Step 2 — Generalizability Triage & Minimal Proposal
Read only the specific plugin files implicated by the friction notes (`skills/*/SKILL.md`, `shared/references/*.md`, `shared/scripts/*.py`). Filter every suggestion through the 3 hard gates:
1. **Concrete Evidence:** Did this actually fail, false-block, or cause real friction during the run?
2. **Cross-Manuscript Generality (`>=3` papers):** Does this improve future manuscripts broadly rather than encoding one project's idiosyncratic convention?
3. **Lowest-Risk Layer:** Choose the smallest, safest fix layer:
   - Skill/reference wording refinement (`SKILL.md` / `shared/references/*.md`), OR
   - Targeted deterministic script fix + regression test (`shared/scripts/*.py` + `tests/test_manuscript_studio.py`), OR
   - Downgrading an overly brittle hard blocker to an advisory warning.

Present a compact **Plugin Evolution Plan** to the user:
- **Proposed Changes Table:** `| # | Source Feedback | Target Plugin File | Observed Friction | Minimal Proposed Change | Regression Test |`
- **Filtered / Rejected Suggestions:** 1-line note on any paper-specific or bloat-inducing suggestions intentionally skipped.

**Wait for explicit user approval (confirming which `#` items to apply).**

### Step 3 — Apply Approved Edits, Add Tests & Run Verification Gate
1. Apply only the approved edits cleanly in `<plugin_dir>`. Keep `SKILL.md` files concise—refine/replace existing lines wherever possible instead of piling on redundant bullets.
2. For any change to `shared/scripts/*.py`, `plugin.json`, or cross-skill contracts, add a targeted regression test in `<plugin_dir>/tests/test_manuscript_studio.py`.
3. Run the full test suite:
```bash
python3 -m unittest discover -s "<plugin_dir>/tests" -v
```
   - Every test MUST pass (`OK`). If any failure cannot be resolved cleanly, revert only the files modified by `/ms-evolve` immediately.
4. **Fresh-Context Plugin Diff Audit:** Invoke a fresh read-only subagent (`invoke_subagent`, TypeName `research`, Role `Plugin Evolution Diff Auditor`) with `git -C "<plugin_dir>" diff` to verify:
   - No unintended side effects, prompt bloat, or contradictions with other skills or `report_contract.md`;
   - No hardcoded manuscript-specific names, paths, or values leaked into the plugin;
   - All relative links and CLI flags remain valid.
5. Fix any issue raised by the diff auditor and re-run `unittest`.

### Step 4 — Archive Processed Feedback & Optional Git Commit
1. Archive each processed per-run `<run_dir>/skill_feedback/*.md` into `<run_dir>/history/skill_feedback_<YYYYMMDD_HHMMSS>/` (and any processed legacy flat `<manuscript_dir>/manuscript_reports/skill_feedback/*.md` into `<manuscript_dir>/manuscript_reports/history/skill_feedback_<YYYYMMDD_HHMMSS>/`) so the next manuscript round starts clean (leaving any deferred/unprocessed notes if the user asks to keep them). If `/ms-evolve` itself hit concrete workflow friction during this run, optionally write `<run_dir>/skill_feedback/ms-evolve.md` (or `<manuscript_dir>/manuscript_reports/skill_feedback/ms-evolve.md` when standalone) for the next pass (or include an explicit, user-approved `skills/ms-evolve/SKILL.md` refinement in Step 2—never silently self-modify without approval and diff audit).
2. Summarize the applied plugin changes, `git -C "<plugin_dir>" diff --stat`, and exact `unittest` count (`N/N OK`).
3. Ask the user whether to bump the patch/minor version across `plugin.json`, `.claude-plugin/plugin.json`, and `.codex-plugin/plugin.json`, commit the changes in `<plugin_dir>`, and push to the plugin's git remote.
