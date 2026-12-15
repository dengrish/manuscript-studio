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

Run the staged **Science-First → Design & Polish** cycle in one command so Wave 2 operates on settled science and real post-experiment word counts while prose polish and sequential renumbering run once.

*(Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md`; see `report_contract.md` §0 for cross-agent tool mappings.)*

Read [report_contract.md](../../shared/references/report_contract.md), [manuscript_format.md](../../shared/references/manuscript_format.md), [ms-review](../ms-review/SKILL.md), and [ms-synthesize](../ms-synthesize/SKILL.md) before starting.

## Guardrails

1. **Delegate, Never Bypass Gates:** Follow [ms-review](../ms-review/SKILL.md), [ms-synthesize](../ms-synthesize/SKILL.md), and optional [ms-evolve](../ms-evolve/SKILL.md) strictly—never skip Gate 1/2 approvals (unless `--autonomous`), SHA-256 `snapshot`, fresh self-reviews/diff audits, or `report_tools.py` checks.
2. **Write-Lock First (Fail-Closed):** Run `report_tools.py config show --reports-dir "<manuscript_dir>/manuscript_reports"` before acting. If `allow_manuscript_edits` is `false` or `--review-only` is passed, never run `/ms-format` or `/ms-synthesize`—route strictly to read-only 2-wave `/ms-review` (Step 0.4).
3. **Placeholder-First Figures & Opt-In Evolution:** Pass `--render-figures` only to Phase 4 when explicitly requested; never edit `<plugin_dir>` directly (offer `/ms-evolve` at closeout only when `allow_plugin_edits` is `true` and `skill_feedback/*.md` notes exist).

## Options
- **Default:** Staged 4-phase loop (`Wave 1 → Synth 1 --skip-polish → Wave 2 → Synth 2 full`).
- **`--review-only`:** Read-only 2-wave `/ms-review` (Guardrail #2).
- **`--single-synth`:** `Wave 1 → Wave 2`, then one full `/ms-synthesize` pass (for minor/late-stage revisions).
- **Presets (`all`, `core`, `science`, `writing`, or explicit subset):** Forwarded to Wave 1 and Wave 2.
- **`--external <path> [...]`:** Optional external `.md` review file(s) or folder(s), forwarded to Wave 1 `/ms-review` so read-only `/ms-ingest` (`12_external_reviews.md`) runs alongside blind Wave-1 audits.
- **`--render-figures`:** Forwarded only to Phase 4 `/ms-synthesize` Stage 5 Step 3.
- **`--autonomous`:** Proceeds through Gate 1/2 without pausing while keeping all snapshot, diagnostic, `audit-diff`, and diff-audit gates (**Autonomous policy:** see [ms-synthesize](../ms-synthesize/SKILL.md) Guardrail #2).

---

## Procedure

### Step 0 — Shared Discovery, Write-Lock Check, Run Folder Initialization & Flow Routing
1. Discover the manuscript bundle (`draft.md` or `*.template.md`, Supplements, References, `numbers.json`, `SHELVED_RESULTS.md`/`CUT_FINDINGS.md`, tool repo if any), `<manuscript_dir>/manuscript_reports/`, and target venue.
2. Inspect active write locks FIRST:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" config show \
  --reports-dir "<manuscript_dir>/manuscript_reports"
```
   - If non-zero (invalid JSON, unknown key, broken symlink), **STOP IMMEDIATELY** without creating `<run_dir>` or running subagents.
3. Initialize a timestamped, agent/model-labeled `<run_dir>` and pass it (with `agent`/`model`/`run_id`) as `--reports-dir "<run_dir>"` through every phase:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" init-run \
  --reports-root "<manuscript_dir>/manuscript_reports" \
  --agent "<antigravity|claude|codex>" --model "<active_model_id>"
```
4. Route cleanly:
   - **Read-only fallback (Guardrail #2):** Run [ms-review](../ms-review/SKILL.md) in `<run_dir>` (`Wave 1 → Wave 2`), report lock/`--review-only` status, and stop.
   - **Optional format check (write mode):** Run `python3 "<plugin_dir>/shared/scripts/report_tools.py" preflight --draft "<draft_path>" [--supp "<supp_path>" ...] [--refs "<refs_path>"]`. If `format_warnings` are non-empty (`manuscript_format.md` §7), offer [ms-format](../ms-format/SKILL.md) in `<run_dir>` before Wave 1 (skip if clean/declined; under `--autonomous`, run only with zero pre-edit unclosed-block blockers).
   - **Repeat-run convergence routing:** If prior rounds exist under `<manuscript_dir>/manuscript_reports/*/history/round_*` (plus root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md`) and no mode flag was given, pause once to recommend `--single-synth` (or `--review-only`) vs. the 4-phase loop unless major analyses/rewrites were requested (`--autonomous` auto-routes to `--single-synth`).
   - **`--single-synth`:** Run [ms-review](../ms-review/SKILL.md) (`Wave 1 → Wave 2`), full [ms-synthesize](../ms-synthesize/SKILL.md) (forwarding `--render-figures` if requested), then Step 5.
   - **Single-wave explicit subset:** With `0` Wave-1 skills, run `Wave 2 → full /ms-synthesize`; with `0` Wave-2 skills, skip `--skip-polish` and run `Wave 1 → full /ms-synthesize` (never triggering zero-report `polish-only` mid-loop).
   - **Default staged loop:** Execute Steps 1 → 5 inside `<run_dir>`.

### Step 1 — Phase 1: Wave 1 Blind Ground-Truth & Open-Ended Audits
Follow [ms-review](../ms-review/SKILL.md) with `--wave 1` (forwarding venue, preset/subset, and `--external` if given) and present the Wave-1 triage summary (`inventory --strict --triage-md`).

### Step 2 — Phase 2: Wave-1 Science, Tool & Ground-Truth Synthesis (`--skip-polish`)
Follow [ms-synthesize](../ms-synthesize/SKILL.md) in `--skip-polish` mode (deferring Stage 4 polish, Stage 5 renumbering, and `--render-figures` to Phase 4):
- **`totals.proposed + totals.approved == 0`:** Per `ms-synthesize` Stage 0 Step 5 Sub-case 1, skip `SYNTHESIS_PLAN.md` and edits—if `totals.rejected == 0`, skip Phase 2 cleanly to Step 3; if Wave-1 cards are pre-marked `rejected`, log `IMPLEMENTATION_LOG.md` + root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md` and archive `--label wave1`.
- **Otherwise:** Follow `ms-synthesize` Gate 1 (`--skip-polish`), including Gate-1 all-rejected handling (leave Wave-1 reports active without archiving only if the user asks to merge triage into Phase 4, deleting draft `SYNTHESIS_PLAN.md`).

### Step 3 — Phase 3: Wave 2 Design, Pruning, Expansion & Figures on the Updated Draft
Follow [ms-review](../ms-review/SKILL.md) with `--wave 2` on the updated draft (passing archived Wave-1 `IMPLEMENTATION_LOG.md` & `EXPERIMENT_LOG.md`—or active Wave-1 reports if Phase 2 was skipped—plus root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md`) and present the Wave-2 triage summary.

### Step 4 — Phase 4: Final Synthesis, Polish, Renumbering & Optional Rendering
Follow [ms-synthesize](../ms-synthesize/SKILL.md) (full pass in `<run_dir>`, forwarding `--render-figures` only if requested):
- **0-Active-Card Convergence Exit (`totals.proposed + totals.approved == 0`):** Execute `ms-synthesize` Stage 0 Step 5 Sub-case 2 (convergence/all-rejected exit) or Sub-case 3 (confirm deferred `--skip-polish` completion or `--render-figures`), then jump to Step 5.
- **Otherwise:** Confirm Wave-2 cards at Gate 1 (if Phase 2 ran `--skip-polish` and the user rejects/defers **all** Wave-2 cards, ask whether to run deferred polish + renumbering via Sub-case 3 or archive rejections and jump to Step 5), then run full `/ms-synthesize` (archiving `--label wave2`).

### Step 5 — Studio Closeout & Optional Plugin Evolution
1. Deliver a concise summary: Phase 1–2 science/tool and Phase 3–4 structure/pruning/expansion/figure/prose outcomes, archived history paths, final `audit-diff`/verifier verdicts, pending figure placeholders, and `report_tools.py restore` rollback commands.
2. If `allow_plugin_edits` is `true`, optionally log orchestration friction to `<run_dir>/skill_feedback/ms-studio.md` (`report_contract.md` §5), list collected `skill_feedback/*.md` files, and offer [ms-evolve](../ms-evolve/SKILL.md).
