---
name: ms-studio
description: >-
  Default single-command end-to-end orchestrator for Markdown scientific
  manuscripts. Runs the staged science-first revision loop by default: Wave 1
  parallel blind audits (/ms-review --wave 1), intermediate science/tool/rescue
  synthesis (/ms-synthesize --skip-polish), Wave 2 parallel design, pruning,
  expansion, and figure audits (/ms-review --wave 2) on the updated draft, final
  full synthesis (/ms-synthesize) with prose polish, sequential renumbering, and
  diff audit, and optional /ms-evolve closeout. Automatically degrades to
  strictly read-only 2-wave /ms-review when manuscript edits are disabled or
  --review-only is passed.
---

# `/ms-studio` — Single-Command End-to-End Manuscript Revision Loop

Run the complete, staged **Science-First → Design & Polish** cycle in one command so Wave 2 (`/ms-structure`, `/ms-prune`, `/ms-expand`, `/ms-figures`) operates on settled science, verified numbers, and real post-experiment word counts while final prose polishing and sequential renumbering happen only once.

*(Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md` so symlinks in `~/.claude/skills/` or `~/.codex/skills/` reach `<plugin_dir>/shared/...`; see `report_contract.md` §0 for Antigravity, Claude Code, and Codex tool mappings.)*

Read [report_contract.md](../../shared/references/report_contract.md), [manuscript_format.md](../../shared/references/manuscript_format.md), [ms-review](../ms-review/SKILL.md), and [ms-synthesize](../ms-synthesize/SKILL.md) before starting.

## Guardrails

1. **Delegate, Never Bypass Gates:** Execute each phase strictly by following [ms-review](../ms-review/SKILL.md), [ms-synthesize](../ms-synthesize/SKILL.md), and (optionally) [ms-evolve](../ms-evolve/SKILL.md)—never skip Gate 1 / Gate 2 human approvals (unless `--autonomous` was explicitly requested by the user), pre-edit SHA-256 `snapshot`, mandatory fresh self-reviews / diff audits, or `report_tools.py` checks.
2. **Write-Lock First (Fail-Closed Read-Only Fallback):** Check `report_tools.py config show --reports-dir "<manuscript_dir>/manuscript_reports"` before doing anything. If `allow_manuscript_edits` is `false` (or `--review-only` is passed), NEVER edit files or invoke `/ms-synthesize`—automatically run strictly read-only 2-wave `/ms-review` (`Wave 1 → Wave 2`) and stop with the triage dashboard.
3. **Placeholder-First Figures & Opt-In Plugin Evolution:** Never render figures unless `--render-figures` is explicitly requested (passed only to Phase 4 final `/ms-synthesize`). Never edit `<plugin_dir>` directly; only offer `/ms-evolve` at closeout when `allow_plugin_edits` is `true` and `skill_feedback/*.md` notes exist.

## Options
- **Default (no flags):** Staged 4-phase loop (`Wave 1 → Synth 1 --skip-polish → Wave 2 → Synth 2 full`).
- **`--review-only`:** Strictly read-only 2-wave review (`Wave 1 → Wave 2`, zero manuscript edits).
- **`--single-synth`:** Run `Wave 1 → Wave 2` first, then a single full `/ms-synthesize` pass (fewer gates for minor/late-stage revisions).
- **Presets (`all`, `core`, `science`, `writing`, or explicit skill subset):** Forwarded to Wave 1 and Wave 2.
- **`--render-figures`:** Forwarded only to the final `/ms-synthesize` pass (Stage 5 Step 3) once text, structure, and analyses are locked.
- **`--autonomous`:** Only when explicitly requested by the user, proceed through Gate 1 / Gate 2 without pausing for interactive confirmation while keeping every snapshot, diagnostic, `audit-diff`, and diff-audit gate enforced (**Autonomous policy:** see [ms-synthesize](../ms-synthesize/SKILL.md) Guardrail #2—honors user `rejected` cards, auto-approves only non-destructive `Quick Win`/`Medium` compute and `Option A` edits, defers `Major >1 day` / `Option B` / dirty tool-repo patches to `DEFERRED_BACKLOG.md`, and strictly narrows/shelves `FALSIFIED` claims).

---

## Procedure

### Step 0 — Shared Discovery, Write-Lock Check, Run Folder Initialization & Flow Routing
1. Discover the manuscript bundle (`draft.md` or sibling `*.template.md`, Supplements, References, `numbers.json`, `SHELVED_RESULTS.md` / `CUT_FINDINGS.md`, accompanying computational tool repo if any), `<manuscript_dir>/manuscript_reports/`, and target venue.
2. Inspect active write locks FIRST:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" config show \
  --reports-dir "<manuscript_dir>/manuscript_reports"
```
   - **If `config show` exits non-zero (invalid JSON, unknown key, or broken symlink):** **STOP IMMEDIATELY** and report the config error without creating a run folder, running subagents, or editing files.
3. Initialize a timestamped, agent/model-labeled run folder (`<run_dir> = <manuscript_dir>/manuscript_reports/<YYYY-MM-DD_HHMMSS>_<agent>_<model>/`) so repeated runs across Antigravity, Claude Code, and Codex stay cleanly separated:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" init-run \
  --reports-root "<manuscript_dir>/manuscript_reports" \
  --agent "<antigravity|claude|codex>" --model "<active_model_id>"
```
   Pass the created `<run_dir>` (and its printed `agent`/`model`/`run_id` provenance block) as `--reports-dir "<run_dir>"` through every phase below.
4. Route cleanly:
   - **`allow_manuscript_edits == false` OR `--review-only`:** Follow [ms-review](../ms-review/SKILL.md) using `<run_dir>` (full read-only `Wave 1 → Wave 2`), note that edits are disabled / review-only was requested (never run `/ms-format`), and stop cleanly.
   - **Optional format check (write mode only):** Run read-only `python3 "<plugin_dir>/shared/scripts/report_tools.py" preflight --draft "<draft_path>" [--supp "<supp_path>" ...] [--refs "<refs_path>"]`. If `format_warnings` are non-empty (Pandoc all-H1 headings, Pandoc `:::figure` fenced divs, non-canonical captions, `ED Fig.` shorthand, trailing ATX hashes, or unsplit multi-paragraph `## Abstract`), offer to run [ms-format](../ms-format/SKILL.md) inside `<run_dir>` before Wave 1 (skip automatically if zero format warnings appear or the user declines; under `--autonomous`, run `/ms-format` automatically only when `format_warnings` are non-empty and pre-edit `preflight` has zero unclosed-block blockers).
   - **Repeat-run convergence routing:** Before launching Wave 1, check whether prior completed rounds exist under `<manuscript_dir>/manuscript_reports/*/history/round_*` (plus root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md`). If a prior completed run exists and the user gave no explicit mode flag (`--single-synth` / `--review-only`), pause once interactively to recommend `--single-synth` (or `--review-only` readiness audit) vs. the full 4-phase loop unless major new analyses or structural rewrites were requested; under `--autonomous`, auto-route to `--single-synth`.
   - **`--single-synth`:** Follow [ms-review](../ms-review/SKILL.md) (`Wave 1 → Wave 2` in `<run_dir>`), then [ms-synthesize](../ms-synthesize/SKILL.md) (full pass on `<run_dir>`, forwarding `--render-figures` if requested), then Step 5 closeout.
   - **Single-wave explicit subset:** If the user's explicit skill subset has `0` Wave-1 skills, skip Phases 1–2 and run `Wave 2 → full /ms-synthesize` in `<run_dir>`; if it has `0` Wave-2 skills, skip `--skip-polish` and Phases 3–4 and run `Wave 1 → full /ms-synthesize` in `<run_dir>` (never triggering zero-report `polish-only` mode mid-loop).
   - **Default staged science-first loop:** Execute Steps 1 → 5 below inside `<run_dir>`.

### Step 1 — Phase 1: Wave 1 Blind Ground-Truth & Open-Ended Audits
Follow [ms-review](../ms-review/SKILL.md) with `--wave 1` (forwarding target venue and any preset/subset). Present the Wave-1 triage summary (using `report_tools.py inventory --strict --triage-md` for quick scanning).

### Step 2 — Phase 2: Wave-1 Science, Tool & Ground-Truth Synthesis (`--skip-polish`)
- If Wave 1 emitted `0` total recommendation cards, skip Phase 2 cleanly without writing `SYNTHESIS_PLAN.md` and proceed to Step 3.
- Otherwise, follow [ms-synthesize](../ms-synthesize/SKILL.md) in `--skip-polish` mode:
  - Build `<run_dir>/SYNTHESIS_PLAN.md` and confirm approved Wave-1 cards at Gate 1. If the user rejects/defers **all** Wave-1 cards at Gate 1, write `<run_dir>/IMPLEMENTATION_LOG.md` (and root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md` for deferred cards) and run `archive-round --label wave1` with **zero manuscript edits** so Wave 2 respects those rejections and Phase 4 never re-proposes rejected cards (leave Wave-1 reports active *only* if the user explicitly asks to merge Wave-1 triage into Phase 4, deleting Phase 2's draft `SYNTHESIS_PLAN.md`).
  - Take pre-edit `snapshot`, execute Stage 1 tool fixes & compute + adversarial diagnostics (`EXPERIMENT_LOG.md`, Gate 2), apply Stage 2/3 substantive edits, run Stage 5 `audit-diff` + fresh diff review, write `IMPLEMENTATION_LOG.md`, and archive with `archive-round --label wave1`—skipping Stage 4 full prose polish, Stage 5 sequential renumbering, and figure rendering.

### Step 3 — Phase 3: Wave 2 Design, Pruning, Expansion & Figures on the Updated Draft
Follow [ms-review](../ms-review/SKILL.md) with `--wave 2` on the **edited manuscript** (automatically passing the latest archived Wave-1 `IMPLEMENTATION_LOG.md` & `EXPERIMENT_LOG.md`—or active Wave-1 reports if Phase 2 was skipped—plus root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md` as read-only context). Present the Wave-2 triage summary.

### Step 4 — Phase 4: Final Synthesis, Polish, Renumbering & Optional Rendering
Follow [ms-synthesize](../ms-synthesize/SKILL.md) (full pass, forwarding `--render-figures` ONLY if explicitly requested):
- **0-Active-Card Convergence Exit:** When active reports in `<run_dir>` have `totals.proposed + totals.approved == 0`:
  - If `totals.rejected == 0`, Phase 2 did **not** edit under `--skip-polish`, and `--render-figures` was **not** requested (or `0` pending placeholders remain): skip `SYNTHESIS_PLAN.md`, snapshot, and edits—archive via `archive-round --reports-dir "<run_dir>" --label converged` and jump to Step 5 with a **Submission / Render Readiness Verdict** (pointing to `/ms-figures render` if `PLACEHOLDER_STATUS` lists pending placeholders, or the remaining `[AUTHOR TO INSERT]` sign-off checklist).
  - If `totals.rejected > 0` (all cards pre-marked rejected, no deferred polish, no pending `--render-figures`): skip snapshot/edits, write `IMPLEMENTATION_LOG.md` + update root `DEFERRED_BACKLOG.md` (`SETTLED_DECISIONS`), and archive via `archive-round --reports-dir "<run_dir>" --label rejected`.
  - If Phase 2 **did** edit under `--skip-polish` (leaving deferred polish/renumbering) and Wave 2 has `0` active cards (`totals.proposed + totals.approved == 0`), explicitly ask once (or proceed automatically under `--autonomous`) to execute deferred Stage 4 prose polish + Stage 5 sequential renumbering + optional `--render-figures` via `/ms-synthesize`'s deferred-completion fast path (if declined, archive via `--label converged` when `totals.rejected == 0`, or write `IMPLEMENTATION_LOG.md` + update root `DEFERRED_BACKLOG.md` and archive via `--label rejected` when `totals.rejected > 0`). If `--render-figures` was explicitly requested with pending placeholders on a `0`-active-card run, confirm once (or proceed under `--autonomous`) and execute `/ms-synthesize`'s render-only path cleanly.
- Otherwise confirm approved Wave-2 cards at Gate 1 (if Phase 2 ran with `--skip-polish` and the user rejects/defers **all** Wave-2 cards at Gate 1, explicitly ask whether to still execute the deferred Stage 4 prose polish + Stage 5 sequential renumbering on the edited manuscript or archive Wave-2 rejections and skip straight to closeout), take a fresh pre-edit `snapshot`, run any approved `/ms-expand` compute (Stage 1 + Gate 2), prune to exact venue caps (`SHELVED_RESULTS.md`, Stage 2), apply structural/figure-placeholder edits (Stage 3), run the **single** final Stage 4 prose polish (`/sciwrite` + `/humanizer`), and complete Stage 5 sequential renumbering, `audit-diff --strict-crossrefs`, optional figure rendering, fresh diff audit, `IMPLEMENTATION_LOG.md`, and `archive-round --label wave2`.

### Step 5 — Studio Closeout & Optional Plugin Evolution
1. Deliver a concise end-to-end summary covering Phase 1–2 science/tool outcomes, Phase 3–4 structure/pruning/expansion/figure/prose outcomes, archived history directories, final `audit-diff` & verifier verdicts, pending figure placeholders, and exact `report_tools.py restore` rollback commands.
2. If `allow_plugin_edits` is `true`: optionally log concrete orchestration friction to `<run_dir>/skill_feedback/ms-studio.md` per `report_contract.md` §5, list any `skill_feedback/*.md` files collected in `<run_dir>/skill_feedback/` (or `<manuscript_dir>/manuscript_reports/skill_feedback/`), and ask whether to invoke [ms-evolve](../ms-evolve/SKILL.md).
