---
name: ms-review
description: >-
  Opt-in 2-wave parallel review orchestrator for Markdown scientific
  manuscripts. Runs blind ground-truth and open-ended specialist audits in Wave 1
  (/ms-novelty, /ms-scrutinize, /ms-rescue, /ms-consistency, /ms-peer-review,
  /ms-tool, /ms-open) in parallel, then runs Wave-1-informed design and strategy
  skills in Wave 2 (/ms-structure, /ms-prune, /ms-expand, /ms-figures) in
  parallel—either in a single read-only pass or split via --wave 1 / --wave 2
  around an intermediate /ms-synthesize --skip-polish pass—validates all outputs
  with report_tools.py inventory --strict, and presents a unified triage
  dashboard. Strictly read-only on manuscript, codebase, and figure files.
---

# `/ms-review` — Two-Wave Parallel Manuscript Review Orchestrator

Run a full or targeted multi-specialist review in **two parallel waves**—keeping ground-truth audits blind to each other in Wave 1 while letting editorial, pruning, expansion, and figure-design skills read Wave 1 facts in Wave 2—and finish with a single validated triage dashboard ready for `/ms-synthesize`. **Strictly read-only on manuscript, codebase, tool, and image files.**

*(Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md` so symlinks in `~/.claude/skills/` or `~/.codex/skills/` reach `<plugin_dir>/shared/...`; see `report_contract.md` §0 for Antigravity, Claude Code, and Codex tool mappings.)*

Read [report_contract.md](../../shared/references/report_contract.md) before starting.

## Guardrails

1. **Strictly Read-Only on Manuscript, Code & Figures:** Never edit manuscript files, Supplements, `SHELVED_RESULTS.md`, analysis scripts, tool-repo files, or rendered figures. Never invoke `/ms-figures` in `render` mode during `/ms-review`—always run it in default read-only `spec-and-review` mode.
2. **Preserve Wave-1 Epistemic Independence:** Wave-1 subagents must NOT read each other's reports; they audit primary sources directly (literature, code/data, archives, numeric parity, tool repo, and blind referee read) so convergent findings stay genuinely independent.
3. **No Cascading Groupthink in Wave 2:** Wave-2 subagents read completed Wave-1 reports as factual context (avoiding duplicate proposals and declaring explicit `Depends On` / `Potential Conflicts` IDs), while independently verifying all manuscript quotes and never treating unexecuted Wave-1 proposals as settled facts.
4. **Always Invoke `TypeName: self` for Specialist Subagents (with Wave-Scoped Depth-Limit Fallback):** Each specialist skill must write its own report into `<run_dir>/`, run `report_tools.py validate`, and spawn its own independent self-review subagent (which requires `TypeName: self`, not read-only `research`). Instruct every subagent explicitly to write ONLY its assigned report file inside `<run_dir>` (plus an optional `<run_dir>/skill_feedback/<skill>.md` per `report_contract.md` §5). **Nesting-depth fallback:** if the host runtime blocks nested subagent spawning inside a specialist (depth-1 cap), instruct the specialist to save its draft report without fabricating a self-review log and return `NEEDS_TOP_LEVEL_SELF_REVIEW`; `/ms-review` then runs the independent self-review verifier subagents from the top level and messages each specialist via `send_message` to apply verifier drops/revisions, append `## Self-Review Audit Log`, and re-run `validate`—completing Wave-1 verification **before launching Wave 2** (never feeding unverified Wave-1 drafts to Wave 2) and Wave-2 verification before Step 3 `inventory --strict`.

---

## Two-Wave Execution Map

| Wave | Purpose | Skills (All Parallel Within Wave) | Output Reports |
|---|---|---|---|
| **Wave 1** | Blind Ground-Truth & Open-Ended Audits | `/ms-novelty`, `/ms-scrutinize`, `/ms-rescue`, `/ms-consistency`, `/ms-peer-review`, `/ms-tool`, `/ms-open` | `01`, `04`, `06`, `08`, `09`, `10`, `11` |
| **Wave 2** | Wave-1-Informed Design, Pruning, Expansion & Figures | `/ms-structure`, `/ms-prune`, `/ms-expand`, `/ms-figures` (spec-and-review only) | `02`, `03`, `05`, `07` |

**Supported Execution Flows:**
- **Single-Pass Read-Only Review (default):** Runs Wave 1 → Wave 2 with zero manuscript edits (best for read-only mode, late-stage drafts, or seeing all 11 reports before editing).
- **Staged Science-First Loop (`--wave 1`, then `--wave 2`, recommended for major revisions):**
  1. Run `/ms-review --wave 1` (executes Step 1 only).
  2. Run `/ms-synthesize --skip-polish` to settle science, tool fixes, rescues, contradictions, citations, and reframings without premature prose polish/renumbering (archiving Wave 1 as `history/round_<ts>_wave1/`).
  3. Run `/ms-review --wave 2` on the **edited** manuscript (executes Step 2 only, passing the latest archived Wave-1 `IMPLEMENTATION_LOG.md` & `EXPERIMENT_LOG.md` as context so Wave 2 designs on settled science and real word counts without re-proposing rejected/falsified items).
  4. Run `/ms-synthesize` (full final pass with Stage 4 prose polish + Stage 5 sequential renumbering).
- **Single-Wave Override (`--one-wave`):** Launch all selected skills concurrently in one wave.

---

## Procedure

### Step 0 — Shared Discovery, Provenance Hashing & Skill Selection
1. Locate the manuscript bundle once:
   - Main draft (`draft.md`, or sibling `*.template.md` source when a build-compiled `.md` exists);
   - Companion files (`SUPPLEMENTARY*.md`, `REFERENCES*.md`, `numbers.json`, `SHELVED_RESULTS.md` or legacy `CUT_FINDINGS.md`, `FIGURE_SPEC.md`, `COVER_LETTER*.md`, `REPORTING_SUMMARY*.md`);
   - Accompanying computational tool repository/package directory (if any).
   - **Prior-run convergence context (when present):** Locate root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md` and the latest prior completed run's archived `IMPLEMENTATION_LOG.md` (under `<manuscript_dir>/manuscript_reports/*/history/round_*/`) so repeat runs honor settled architectures, rejected items, `PRE_FREEZE_RENDER_LOCK` placeholders, and `INTENTIONALLY_DEFERRED_R1` scope without oscillating or re-flagging resolved decisions.
2. Resolve or initialize the run folder `<run_dir>` under `<manuscript_dir>/manuscript_reports/`:
   - **If invoked by `/ms-studio` or given an explicit `--reports-dir <run_dir>`:** use that `<run_dir>` directly.
   - **Fresh standalone review or `--wave 1`:** create a fresh timestamped, agent/model-labeled run folder so multiple same-day/multi-agent runs stay cleanly separated:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" init-run \
  --reports-root "<manuscript_dir>/manuscript_reports" \
  --agent "<antigravity|claude|codex>" --model "<active_model_id>"
```
     *(If intentionally re-running inside an existing folder that already has prior-round reports, archive them first via `report_tools.py archive-round --reports-dir "<run_dir>" --keep-file DEFERRED_BACKLOG.md` so stale reports never contaminate Wave 2 or Step 3 `inventory --strict`.)*
   - **`--wave 2` only:** target the active `<run_dir>` from Wave 1 (or the latest timestamped run folder under `<manuscript_dir>/manuscript_reports/`). Keep any fresh, current-round Wave-1 reports in `<run_dir>` intact, and if Wave 1 was already synthesized and archived (staged loop), locate the latest `<run_dir>/history/round_*/IMPLEMENTATION_LOG.md` and `EXPERIMENT_LOG.md` (plus root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md` or legacy `<run_dir>/DEFERRED_BACKLOG.md` if present) to pass to Wave 2 as read-only context. If stale prior Wave-2 reports coexist with active Wave-1 reports, archive only those stale Wave-2 files via `report_tools.py archive-round --reports-dir "<run_dir>" --only <stale_file.md>` (never bare `archive-round`, which moves all `*.md` files).
3. Compute the canonical SHA-256 frontmatter block and inspect active write-lock settings (`studio_config.json`, automatically inheriting root `manuscript_reports/studio_config.json`) ONCE so every subagent targets the exact same file snapshot:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" hash "<draft_path>" ["<supp_path>" ...] ["<refs_path>"]
python3 "<plugin_dir>/shared/scripts/report_tools.py" config show --reports-dir "<run_dir>"
```
   *(If `config show` exits non-zero, warn the user about the invalid config and treat `allow_plugin_edits` as `false`; whenever `allow_plugin_edits` is `false`, omit `skill_feedback/` logging instructions from subagent prompts.)*
4. Confirm target venue (from user prompt or manuscript context) and resolve the active skill set:
   - **Default (`all` applicable):** all 7 Wave-1 + all 4 Wave-2 skills, automatically omitting `/ms-tool` if no accompanying software tool/CLI/package exists and omitting `/ms-rescue` only if there is no `SHELVED_RESULTS.md`/`CUT_FINDINGS.md`, no prior `manuscript_reports/history/` or `manuscript_reports/*/history/`, no unincluded analyses in `docs/`/`results/`, and no git history to inspect (unless explicitly requested).
   - **Wave filters:** `--wave 1` runs only the selected Wave-1 skills (skipping Step 2); `--wave 2` runs only the selected Wave-2 skills (skipping Step 1); omitting `--wave` runs both waves sequentially.
   - **Optional presets (combinable with `--wave 1` / `--wave 2`):**
     - `core`: Wave 1 (`ms-novelty`, `ms-scrutinize`, `ms-consistency`, `ms-peer-review`, `ms-open`) → Wave 2 (`ms-structure`, `ms-prune`)
     - `science`: Wave 1 (`ms-novelty`, `ms-scrutinize`, `ms-rescue`, `ms-tool`, `ms-open`) → Wave 2 (`ms-expand`)
     - `writing`: Wave 1 (`ms-consistency`, `ms-peer-review`, `ms-open`) → Wave 2 (`ms-structure`, `ms-prune`, `ms-figures`)
     - Or any explicit subset named by the user.

### Shared Subagent Prompt Contract & Failure Recovery (Used by Steps 1 & 2)
Include in every specialist subagent prompt:
- Exact `<plugin_dir>/skills/<skill>/SKILL.md` path ("Read and follow every step verbatim, including its mandatory independent self-review subagent and final `report_tools.py validate` command; if nested subagent spawning is blocked by host depth limits, save the draft report without fabricating `## Self-Review Audit Log`, **skip `validate` until top-level verification finishes**, and return `NEEDS_TOP_LEVEL_SELF_REVIEW`"; for `ms-figures`, always enforce **Mode 1 `spec-and-review` ONLY — NEVER render images**);
- Exact manuscript/companion paths, target venue, `<run_dir>` output path, precomputed `manuscript_files` / `manuscript_sha256` + `agent`/`model`/`run_id` provenance block (plus tool repo path for `ms-tool`), and any prior-run root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md` + latest prior-run archived `IMPLEMENTATION_LOG.md` (respect `INTENTIONALLY_DEFERRED_R1`, `PRE_FREEZE_RENDER_LOCK`, `AUTHOR_SIGNOFF_ONLY`, and `SETTLED_DECISIONS`—or semantically equivalent sections in pre-existing backlogs—unless new evidence invalidates them);
- Explicit guardrails: **"Strictly read-only on all manuscript, Supplement, codebase, tool, and figure files—write ONLY your assigned report file inside `<run_dir>` [ONLY if `allow_plugin_edits` is `true`: plus optional `<run_dir>/skill_feedback/<skill>.md` ONLY on genuine plugin/tooling friction, per `report_contract.md` §5]. Emit `0` cards if the manuscript is already clean/converged on your axis (`report_contract.md` §2C), and 0–3 `adjacent_insight` cards only for genuine cross-cutting blind spots from your vantage point. On large codebases (`>15` scripts) or long reports, shard reads and write in `<=8–10 KB` chunks (`Append: true`)."**
- Return summary required: report path, validation status, recommendation count (`HIGH`/`MEDIUM`/`LOW`), and top 3 findings.
- **EOF / Timeout Recovery:** If a parallel specialist errors before validating (e.g., stream EOF or timeout), inspect any partial output on disk and retry that single skill **once** with a sharded/chunked brief; if a core Wave-1 ground-truth skill (`ms-scrutinize` or `ms-consistency`) still fails after 1 retry, report the gap and confirm with the user before launching Wave 2.

### Step 1 — Launch Wave 1 in Parallel (Blind Evidence Audits)
*(Skip straight to Step 2 if no Wave-1 skills were selected.)*

In a **single turn**, invoke one `invoke_subagent` (`TypeName: self`) per selected Wave-1 skill with a distinct `Role` using the **Shared Subagent Prompt Contract** above plus the **Wave-1 Blind Rule** (*"Do NOT read sibling specialist reports inside the current `<run_dir>`"*):
- `ms-novelty` → Role `Novelty & Literature Auditor`
- `ms-scrutinize` → Role `Statistical & Code Scrutiny Auditor`
- `ms-rescue` → Role `Archive & Shelved-Results Auditor`
- `ms-consistency` → Role `Cross-Document Consistency Auditor`
- `ms-peer-review` → Role `Simulated Peer Review Panel`
- `ms-tool` → Role `Computational Tool Auditor`
- `ms-open` → Role `Unconstrained Senior-Colleague Reviewer`

Wait for all Wave-1 subagents to complete (applying 1-retry EOF recovery if needed). If any returned `NEEDS_TOP_LEVEL_SELF_REVIEW`, run its independent verifier subagent from the top level and resume that specialist via `send_message` to apply verifier edits, append `## Self-Review Audit Log`, and pass `report_tools.py validate` **before starting Wave 2**. Record which Wave-1 reports succeeded and flag any failed/blocked skill clearly.

### Step 2 — Launch Wave 2 in Parallel (Wave-1-Informed Design & Strategy)
*(Skip straight to Step 3 if no Wave-2 skills were selected.)*

In a **single turn**, invoke one `invoke_subagent` (`TypeName: self`) per selected Wave-2 skill with a distinct `Role` using the **Shared Subagent Prompt Contract** above plus exact **Wave-1 Context Paths** (active Wave-1 reports in `<run_dir>`, OR—after `/ms-synthesize --skip-polish`—the latest archived `IMPLEMENTATION_LOG.md` & `EXPERIMENT_LOG.md` in `<run_dir>/history/`, plus root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md` / legacy `<run_dir>/DEFERRED_BACKLOG.md`) and the **Wave-2 Informed Rule** (*"Read the listed Wave-1 reports or logs to avoid duplicating proposals, respect rejected items and falsification outcomes, link exact active Wave-1 IDs in `Depends On` / `Potential Conflicts`, verify every manuscript quote directly, and never treat unexecuted Wave-1 proposals as settled facts"*):
- `ms-structure` → Role `Structure & Cohesion Architect`
- `ms-prune` → Role `Scope & Pruning Auditor`
- `ms-expand` → Role `Analysis Expansion Strategist`
- `ms-figures` → Role `Figure Studio Designer`

Wait for all Wave-2 subagents to complete (applying 1-retry EOF recovery and completing any `NEEDS_TOP_LEVEL_SELF_REVIEW` verification + specialist revision before Step 3).

### Step 3 — Strict Inventory, Repair & Unified Triage Dashboard
1. Run strict inventory across the blackboard directory:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" inventory \
  --reports-dir "<run_dir>" \
  --manuscript "<draft_path>" [--manuscript "<supp_path>" ...] [--manuscript "<refs_path>"] \
  --strict [--triage-md]
```
2. If any report is `[INVALID]`, message that specific subagent via `send_message` with the exact validation error to repair and re-validate its report, then re-run `inventory --strict`.
3. Present a concise **Two-Wave Review Dashboard** to the user:
   - **Reports Table:** Wave, skill, clickable report link, card count (`HIGH`/`MEDIUM`/`LOW`), self-review status, and any skipped/failed skills.
   - **Top Convergent & `HIGH`-Priority Findings:** Highlight issues flagged independently across waves (e.g., `/ms-scrutinize` + `/ms-peer-review`).
   - **Cross-Report Conflicts & Dependencies:** Summarize all conflicts detected by `inventory` and key Wave-2 → Wave-1 `Depends On` chains.
   - **Next Step:** If `allow_plugin_edits` is enabled and `/ms-review` itself hit real orchestration friction, optionally log it to `<run_dir>/skill_feedback/ms-review.md` per `report_contract.md` §5. Report active write-lock status from `config show`:
     - If `allow_manuscript_edits` is `true` and `--wave 1` ran alone: invite the user to triage Wave-1 cards and either run `/ms-synthesize --skip-polish` followed by `/ms-review --wave 2` (staged science-first loop) or run `/ms-review --wave 2` directly before a single synthesis pass.
     - If `allow_manuscript_edits` is `true` after a full or `--wave 2` run: invite the user to triage card statuses and run `/ms-synthesize` (mentioning optional `/ms-format` if `08_consistency_audit.md` noted format-conformance warnings—noting that post-review `/ms-format` causes expected `manuscript_sha256` drift reconciled at `/ms-synthesize` Stage 0—and `/ms-evolve` only when `allow_plugin_edits` is `true` and feedback notes exist).
     - If edits are disabled: state clearly that the studio is in read-only review mode and omit `/ms-format` / `/ms-synthesize` / `/ms-evolve` write prompts (noting any format-conformance warnings strictly as read-only observations).
