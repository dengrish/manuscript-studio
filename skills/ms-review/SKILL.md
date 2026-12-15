---
name: ms-review
description: >-
  Opt-in 2-wave parallel review orchestrator for Markdown scientific
  manuscripts. Runs blind ground-truth and open-ended specialist audits in Wave 1
  (/ms-novelty, /ms-scrutinize, /ms-rescue, /ms-consistency, /ms-peer-review,
  /ms-tool, /ms-open, plus opt-in /ms-ingest via --external) in parallel, then runs Wave-1-informed design and strategy
  skills in Wave 2 (/ms-structure, /ms-prune, /ms-expand, /ms-figures) in
  parallel—either in a single read-only pass or split via --wave 1 / --wave 2
  around an intermediate /ms-synthesize --skip-polish pass—validates all outputs
  with report_tools.py inventory --strict, and presents a unified triage
  dashboard. Strictly read-only on manuscript, codebase, and figure files.
---

# `/ms-review` — Two-Wave Parallel Manuscript Review Orchestrator

Run a full or targeted multi-specialist review in **two parallel waves** (Wave 1 blind ground-truth audits, Wave 2 Wave-1-informed design/pruning/expansion/figures) and present a validated triage dashboard for `/ms-synthesize`. **Strictly read-only on manuscript, codebase, tool, and image files.**

*(Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md`; see `report_contract.md` §0 for cross-agent tool mappings.)*

Read [report_contract.md](../../shared/references/report_contract.md) before starting.

## Guardrails

1. **Strictly Read-Only on Manuscript, Code & Figures:** Never edit manuscript files, Supplements, `SHELVED_RESULTS.md`, analysis scripts, tool files, or figures (always invoke `/ms-figures` in default `spec-and-review` mode, never `render`).
2. **Preserve Wave-1 Epistemic Independence:** Wave-1 subagents must NOT read sibling reports; they audit primary sources directly so convergent findings stay genuinely independent.
3. **No Cascading Groupthink in Wave 2:** Wave-2 subagents read completed Wave-1 reports as context (avoiding duplicates and declaring explicit `Depends On` / `Potential Conflicts` IDs), verify all manuscript quotes directly, and never treat unexecuted Wave-1 proposals as settled facts.
4. **Always Invoke `TypeName: self` for Specialist Subagents (Depth-Limit Fallback):** Invoke every specialist subagent with `TypeName: self` (not read-only `research`) so it can write ONLY its assigned report in `<run_dir>/` (plus optional `<run_dir>/skill_feedback/<skill>.md` per `report_contract.md` §5), run `report_tools.py validate`, and spawn its self-review subagent (per `report_contract.md` §2D). If host depth limits block nested spawning, the specialist saves its draft without fabricating `## Self-Review Audit Log`, skips `validate`, and returns `NEEDS_TOP_LEVEL_SELF_REVIEW`; `/ms-review` then runs the verifier from the top level and resumes the specialist via `send_message` to apply edits, append the log, and pass `validate`—finishing Wave-1 checks **before launching Wave 2** and Wave-2 checks before Step 3 `inventory --strict`.

---

## Two-Wave Execution Map

| Wave | Purpose | Skills (All Parallel Within Wave) | Output Reports |
|---|---|---|---|
| **Wave 1** | Blind Ground-Truth, Open & Opt-In External Audits | `/ms-novelty`, `/ms-scrutinize`, `/ms-rescue`, `/ms-consistency`, `/ms-peer-review`, `/ms-tool`, `/ms-open` *(+ `/ms-ingest` when `--external` is given)* | `01`, `04`, `06`, `08`, `09`, `10`, `11` *(+ `12`)* |
| **Wave 2** | Wave-1-Informed Design, Pruning, Expansion & Figures | `/ms-structure`, `/ms-prune`, `/ms-expand`, `/ms-figures` (spec-and-review only) | `02`, `03`, `05`, `07` |

**Supported Execution Flows:**
- **Single-Pass Read-Only Review (default):** Runs Wave 1 → Wave 2 with zero edits.
- **`--wave 1` (Staged Wave 1):** Executes Step 1 only so `/ms-synthesize --skip-polish` can settle science, tool fixes, rescues, contradictions, and reframings (archiving `history/round_<ts>_wave1/`) before Wave 2.
- **`--wave 2` (Staged Wave 2):** Executes Step 2 only on the updated draft, passing archived Wave-1 `IMPLEMENTATION_LOG.md` & `EXPERIMENT_LOG.md` so Wave 2 builds on settled science and real word counts before final `/ms-synthesize`.
- **`--one-wave`:** Launches all selected skills concurrently in one wave.

---

## Procedure

### Step 0 — Shared Discovery, Provenance Hashing & Skill Selection
1. Locate the manuscript bundle once:
   - Main draft (`draft.md` or sibling `*.template.md`), companions (`SUPPLEMENTARY*.md`, `REFERENCES*.md`, `numbers.json`, `SHELVED_RESULTS.md` / legacy `CUT_FINDINGS.md`, `FIGURE_SPEC.md`, `COVER_LETTER*.md`, `REPORTING_SUMMARY*.md`), and accompanying tool repo (if any);
   - **Prior-run context (if present):** root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md` and the latest archived `IMPLEMENTATION_LOG.md` under `<manuscript_dir>/manuscript_reports/*/history/round_*/`.
2. Resolve or initialize `<run_dir>` under `<manuscript_dir>/manuscript_reports/`:
   - **From `/ms-studio` or explicit `--reports-dir <run_dir>`:** use `<run_dir>` directly.
   - **Fresh standalone review or `--wave 1`:** initialize a timestamped, agent/model-labeled run folder:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" init-run \
  --reports-root "<manuscript_dir>/manuscript_reports" \
  --agent "<antigravity|claude|codex>" --model "<active_model_id>"
```
     *(If re-running inside a folder with prior reports, archive them first via `report_tools.py archive-round --reports-dir "<run_dir>" --keep-file DEFERRED_BACKLOG.md`.)*
   - **`--wave 2` only:** target Wave 1's `<run_dir>` (or latest run folder). Keep active Wave-1 reports intact; if Wave 1 was already archived, locate the latest `<run_dir>/history/round_*/IMPLEMENTATION_LOG.md` & `EXPERIMENT_LOG.md` (plus root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md`). Clean any stale Wave-2 files selectively via `report_tools.py archive-round --reports-dir "<run_dir>" --only <stale_file.md>` (never bare `archive-round`).
3. Compute canonical SHA-256 hashes and inspect write locks (inheriting root `manuscript_reports/studio_config.json`) ONCE:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" hash "<draft_path>" ["<supp_path>" ...] ["<refs_path>"]
python3 "<plugin_dir>/shared/scripts/report_tools.py" config show --reports-dir "<run_dir>"
```
   *(If `config show` exits non-zero, warn and fail closed with both edit toggles `false`; whenever `allow_plugin_edits` is `false`, omit `skill_feedback/` instructions from subagent prompts.)*
4. Confirm target venue and active skill set:
   - **Default (`all` applicable):** all 7 Wave-1 + all 4 Wave-2 skills, omitting `/ms-tool` if no tool/CLI/package exists and `/ms-rescue` only if no `SHELVED_RESULTS.md`/`CUT_FINDINGS.md`, `manuscript_reports/history/` or `manuscript_reports/*/history/`, unincluded `docs/`/`results/` analyses, or git history exists (unless requested).
   - **Wave filters:** `--wave 1` (Step 1 only), `--wave 2` (Step 2 only), or omit for both sequentially.
   - **External reviews (`--external <path> [...]`):** Optional external `.md` file(s) or review directory(ies); when supplied, adds `/ms-ingest` (`12_external_reviews.md`) to Wave 1 in parallel with the selected blind skills (omitted automatically when absent).
   - **Optional presets (combinable with `--wave 1` / `--wave 2`):**
     - `core`: Wave 1 (`ms-novelty`, `ms-scrutinize`, `ms-consistency`, `ms-peer-review`, `ms-open`) → Wave 2 (`ms-structure`, `ms-prune`)
     - `science`: Wave 1 (`ms-novelty`, `ms-scrutinize`, `ms-rescue`, `ms-tool`, `ms-open`) → Wave 2 (`ms-expand`)
     - `writing`: Wave 1 (`ms-consistency`, `ms-peer-review`, `ms-open`) → Wave 2 (`ms-structure`, `ms-prune`, `ms-figures`)
     - Or any explicit subset named by the user.

### Shared Subagent Prompt Contract & Failure Recovery (Used by Steps 1 & 2)
Include in every specialist subagent prompt:
- Exact `<plugin_dir>/skills/<skill>/SKILL.md` path ("Follow verbatim, including self-review and `validate`; if depth-limited, save draft without `## Self-Review Audit Log`, skip `validate`, and return `NEEDS_TOP_LEVEL_SELF_REVIEW`"; for `ms-figures`, enforce **Mode 1 `spec-and-review` ONLY — NEVER render**);
- Manuscript/companion paths, target venue, `<run_dir>`, precomputed `manuscript_files`/`manuscript_sha256` + `agent`/`model`/`run_id` (plus tool repo for `ms-tool`, and `--external` path(s) for `ms-ingest`), and any prior-run root `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md` + archived `IMPLEMENTATION_LOG.md` (`report_contract.md` §1);
- Guardrails: **"Read-only on manuscript, Supplement, codebase, tool, and figure files—write ONLY your assigned report in `<run_dir>` [ONLY if `allow_plugin_edits` is `true`: plus optional `<run_dir>/skill_feedback/<skill>.md` on genuine plugin friction per `report_contract.md` §5]. Emit `0` cards if clean/converged (`report_contract.md` §2C), and 0–3 `adjacent_insight` cards only for genuine cross-cutting blind spots. On large codebases (`>15` scripts) or long reports, shard reads and write in `<=8–10 KB` chunks (`Append: true`)."**
- Return summary: report path, validation status, card counts (`HIGH`/`MEDIUM`/`LOW`), and top 3 findings.
- **EOF / Timeout Recovery:** If a specialist errors before validating, inspect partial output and retry that skill **once** with a sharded/chunked brief; if `ms-scrutinize` or `ms-consistency` still fails, report the gap and confirm with the user before launching Wave 2.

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
- `ms-ingest` *(only when `--external` is provided)* → Role `External Review Intake & Grounding Auditor`

Wait for all Wave-1 subagents (applying 1-retry EOF recovery and completing any Guardrail #4 `NEEDS_TOP_LEVEL_SELF_REVIEW` verification **before starting Wave 2**). Record which Wave-1 reports succeeded and flag any failures.

### Step 2 — Launch Wave 2 in Parallel (Wave-1-Informed Design & Strategy)
*(Skip straight to Step 3 if no Wave-2 skills were selected.)*

In a **single turn**, invoke one `invoke_subagent` (`TypeName: self`) per selected Wave-2 skill with a distinct `Role` using the **Shared Subagent Prompt Contract**, the active Wave-1 reports in `<run_dir>` (or Step 0's archived Wave-1 logs), and the **Wave-2 Informed Rule** (Guardrail #3 — never treat unexecuted proposals as settled facts):
- `ms-structure` → Role `Structure & Cohesion Architect`
- `ms-prune` → Role `Scope & Pruning Auditor`
- `ms-expand` → Role `Analysis Expansion Strategist`
- `ms-figures` → Role `Figure Studio Designer`

Wait for all Wave-2 subagents (applying 1-retry EOF recovery and any Guardrail #4 self-review fallback before Step 3).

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
   - **Next Step:** If `allow_plugin_edits` is enabled and `/ms-review` hit orchestration friction, optionally log `<run_dir>/skill_feedback/ms-review.md` (`report_contract.md` §5). Report write-lock status from `config show`:
     - `allow_manuscript_edits` `true`, `--wave 1` alone: invite triage, then `/ms-synthesize --skip-polish` → `/ms-review --wave 2` (staged loop) or direct `/ms-review --wave 2`.
     - `allow_manuscript_edits` `true`, full or `--wave 2`: invite triage and `/ms-synthesize` (mention optional `/ms-format` if `08_consistency_audit.md` flagged format warnings—noting post-review `/ms-format` causes expected `manuscript_sha256` drift reconciled at Stage 0—and `/ms-evolve` only if `allow_plugin_edits` is `true` with feedback notes).
     - Edits disabled: state read-only mode clearly and omit `/ms-format` / `/ms-synthesize` / `/ms-evolve` write prompts (keeping format warnings read-only).
