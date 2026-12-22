# Shared Report Contract & Blackboard Protocol

All 12 specialist skills in `manuscript-studio` are **read-only on manuscript and codebase files** during review and report generation (with explicit user-triggered `/ms-figures render` as the sole rendering exception). They communicate exclusively by writing one standardized Markdown report into a shared blackboard directory, which `/ms-synthesize` ingests, reconciles, and executes (while optional `/ms-format` mechanically normalizes drafts to [manuscript_format.md](manuscript_format.md)—both gated by `report_tools.py config`).

> **Resolving `<plugin_dir>` (Cross-Agent Safe):** Throughout all `SKILL.md` commands, `<plugin_dir>` is the resolved real path (`realpath`) two directory levels above any `skills/<name>/SKILL.md` file (automatically following symlinks whether installed in Antigravity `~/.gemini/config/plugins/manuscript-studio`, Claude Code `~/.claude/skills/ms-*` or `--plugin-dir`, or OpenAI Codex `~/.codex/skills/ms-*` / `~/.agents/skills/ms-*`).

## 0. Cross-Agent Runtime Mapping (Antigravity, Claude Code & OpenAI Codex)

`manuscript-studio` uses Antigravity-style tool names (`invoke_subagent`, `read_file`, `edit_file`, `send_message`, `search_web`) as canonical placeholders in its `SKILL.md` files—map them cleanly to your active host runtime:

| Operation in `SKILL.md` | Google Antigravity | Claude Code | OpenAI Codex CLI |
|---|---|---|---|
| **Spawn fresh subagent** | `invoke_subagent` (`TypeName: research` offline; `TypeName: self` for web/vision/report writing) | `Agent` / `Task` (`Explore` or read-only prompt offline; general-purpose with explicit read-only guardrail for web/vision/report writing) | `spawn_agent` (read-only/restricted prompt; if independent reviewers are unavailable, preserve the plan and coverage gap and leave verification pending) |
| **Message / resume subagent** | `send_message` | Resume agent by ID / `SendMessage` | `send_input` (or follow-up turn) |
| **Read / inspect PNG / edit** | `read_file` / `edit_file` | `Read` / `Edit` | File read / `view_image` / `apply_patch` |
| **[Literature search](literature.md)** | Installed literature integrations first, then `search_web` for gaps | Installed literature integrations first, then `WebSearch` / `WebFetch` | Installed literature integrations first, then host web search such as `web_search` |
| **Run CLI scripts** | `run_command` (`python3 ...`) | `Bash` (`python3 ...`) | `shell` (`python3 ...`) |

---

## 1. Blackboard Directory, Timestamped Agent/Model Run Folders & Fixed Filenames

Root blackboard directory: `<manuscript_dir>/manuscript_reports/`.

**Timestamped, Agent/Model-Labeled Run Folders (`<run_dir>`):** To allow multiple runs per day across different agents and models (Antigravity/Gemini, Claude Code/Claude, Codex/GPT) without overwriting or confusing outputs, every run initializes a dedicated, chronologically sortable subfolder via `report_tools.py init-run`:

```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" init-run \
  --reports-root "<manuscript_dir>/manuscript_reports" \
  --agent "<antigravity|claude|codex>" --model "<active_model_id>" [--label "<tag>"]
```

This creates:
`<manuscript_dir>/manuscript_reports/<YYYY-MM-DD_HHMMSS>_<agent>_<model>[_<label>]/` (plus `run_meta.json`, read by `inventory`/`compare-runs` for run provenance—not counted as a specialist report—and preserved by `archive-round`), e.g.:
- `manuscript_reports/2026-12-09_091522_antigravity_gemini-3.1-pro/`
- `manuscript_reports/2026-12-09_113045_claude_claude-opus-4-6/`
- `manuscript_reports/2026-12-09_144510_codex_gpt-5.4/`

- **Orchestrated runs (`/ms-studio`, `/ms-review`):** The coordinator initializes one `<run_dir>` and withholds it from blind readers. Give reviewers only their task, permitted source material and return format. The final verification team receives its assigned drafts and underlying records. Pass the same folder to synthesis after sign-off.
- **Standalone specialist runs:** Initialize `<run_dir>` with `--label <skill>` (or write into an existing `<run_dir>` explicitly named by the user). Legacy flat `<manuscript_dir>/manuscript_reports/` directories remain 100% supported when explicitly targeted.
- **Per-manuscript write locks:** `<manuscript_dir>/manuscript_reports/studio_config.json` stays at the root `manuscript_reports/` level and is **automatically inherited** (fail-closed) by every timestamped `<run_dir>` underneath it.

The coordinator consolidates one report per specialist in coordinated reviews. Standalone specialists use the same canonical filenames.

| Filename | Skill | Lens | Rec-ID Prefix | Role |
|---|---|---|---|---|
| `01_lit_novelty.md` | `/ms-novelty` | Evidence | `LIT-NN` | External literature search, prior-art overlap, citations & novelty |
| `02_structure_cohesion.md` | `/ms-structure` | Design | `STR-NN` | Macro-structure, narrative cohesion, section rubrics & moves |
| `03_prune_cut.md` | `/ms-prune` | Design | `CUT-NN` | All six placement directions, keep decisions, qualification protection, net space and dependency checks |
| `04_analysis_audit.md` | `/ms-scrutinize` | Evidence | `SCR-NN` | Statistical/code scrutiny, falsification audit & verification experiments |
| `05_analysis_expand.md` | `/ms-expand` | Design | `EXP-NN` | New strengthening analyses, baselines & validations |
| `06_archive_rescue.md` | `/ms-rescue` | Evidence | `RES-NN` | Past-analysis & `SHELVED_RESULTS.md` archaeology / rescue |
| `07_figure_studio.md` | `/ms-figures` | Design | `FIG-NN` | Text figure placeholders, existing-PNG visual critiques & on-demand render specs |
| `08_consistency_audit.md` | `/ms-consistency` | Evidence | `CON-NN` | Cross-doc numbers, claims, citations, placeholders, caps & reporting checks |
| `09_peer_review.md` | `/ms-peer-review` | Evidence | `REV-NN` | Simulated multi-referee + editor panel (or external rebuttal plan) |
| `10_tool_audit.md` | `/ms-tool` | Evidence | `TOOL-NN` | Released computational tool bugs, packaging, reproducibility & manuscript alignment |
| `11_open_review.md` | `/ms-open` | Evidence | `OPEN-NN` | Independent reconstruction of the discovery and alternatives |
| `12_external_reviews.md` | `/ms-ingest` | External | `EXT-NN` | External `.md` review intake, live grounding, cross-review dedup & causality routing |

**Coordinated reviews.** [The eight-wave protocol](deep_review.md) governs every ms-studio and ms-review run. Apply the [shared specialist procedure](specialists.md) to all twelve rubrics. The coordinator assigns tasks, controls exposure and writes one report per selected lens. Workers return a single receipt and never launch nested teams or write reports. The last wave supplies the independent Self-Review. Apply the [placement protocol](placement.md) even under the word cap.

**Scientific choice.** For new reviews preserve `deep/theses.json`, `deep/strategy.json` and `deep/POSITIONING.md` under the [positioning protocol](positioning.md). Record the author choice separately. After experiments retain the logged markers and `regression/reassessment.json` across archive operations.

**Records.** Keep responses, drafts, snapshots, claims, verification, alternatives and placements under `<run_dir>/deep/`. Do not expose prior opinions, dispositions, `IMPLEMENTATION_LOG.md`, `EXPERIMENT_LOG.md` or `DEFERRED_BACKLOG.md` until fresh assessments are recorded. Then reconcile evidence and record differences. An explicit veto blocks implementation. It cannot retroactively invalidate a finding. Preserve the deep records after archiving.

Files written by `/ms-synthesize` (with `backups/` also written by `/ms-format` as `pre_format_*` and standalone `/ms-figures render` as `pre_render_*`):
- `SYNTHESIS_PLAN.md` — Conflict Resolution Table + causality-ordered execution plan (presented at Gate 1).
- `EXPERIMENT_LOG.md` — Exact outcomes, metrics, caveats, and adversarial audit verdicts from Stage 1 compute (presented at Gate 2).
- `IMPLEMENTATION_LOG.md` — Final mapping of every `Rec-ID` to `IMPLEMENTED`, `REJECTED`, `DEFERRED`, or `BLOCKED` plus diff & audit summary.
- `DEFERRED_BACKLOG.md` — Optional history at `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md`. Consult after independent assessment. Distinguish binding author instructions from previous reviewer preferences. Maintain four buckets when applicable.
  - `INTENTIONALLY_DEFERRED_R1` — external, gated, or wet-lab scope deferred to revision;
  - `PRE_FREEZE_RENDER_LOCK` — figure placeholders & `EXTERNAL_SYNC_REQUIRED` workbooks awaiting `/ms-figures render`;
  - `AUTHOR_SIGNOFF_ONLY` — `[AUTHOR TO INSERT: ...]` slots & licensing confirmations;
  - `SETTLED_DECISIONS` — accepted architectures and explicitly rejected proposals.
- `regression/` — [Comparative regression review](regression.md) of actual drafts during synthesis. Preserve the private baseline, per-round assignments, locked readings, independent decisions, `REGRESSION.md` and `STRENGTHS.md` across archiving. Exclude from active specialist inventories and all blind materials.
- `backups/<timestamp>/` — Pre-edit SHA-256-verified snapshot created via `report_tools.py snapshot` (written by `/ms-synthesize` as `<timestamp>/`, `/ms-format` as `pre_format_*`, and standalone `/ms-figures render` as `pre_render_*`).
- `history/round_<YYYYMMDD_HHMMSS>/` — Processed reports archived by `report_tools.py archive-round` at the end of a completed synthesis round so the next iteration starts clean.

Optional configuration & friction-only feedback files (ignored by `inventory` and preserved by `archive-round`):
- `studio_config.json` *(optional local override alongside global `<plugin_dir>/studio_config.json`)* — Boolean write-lock toggles (`allow_manuscript_edits`, `allow_plugin_edits`) managed via `report_tools.py config show|check|set`. Disabling in *either* global or local config fails closed.
- `skill_feedback/<skill>.md` — Optional friction-only notes consumed by `/ms-evolve` (see §5).

---

## 2. Mandatory Report Structure

Every specialist report MUST contain:

### A. YAML Frontmatter
```yaml
---
skill: ms-novelty
generated_at: "2026-12-08T22:45:00Z"
agent: "claude"                                       # optional provenance from init-run
model: "claude-opus-4-6"                              # optional provenance from init-run
run_id: "2026-12-08_224500_claude_claude-opus-4-6"    # optional provenance from init-run
manuscript_files:
  - draft.md
  - SUPPLEMENTARY.md
  - REFERENCES.md
manuscript_sha256:
  draft.md: "<64-char sha256>"
  SUPPLEMENTARY.md: "<64-char sha256>"
  REFERENCES.md: "<64-char sha256>"
target_venue: "Nature Methods"
self_review_status: PASSED # PASSED | PASSED_WITH_CAVEATS
recommendation_count: 4
---
```
*(Every file in `manuscript_files` must have a matching 64-char hex entry in `manuscript_sha256`; generate exact blocks via `python3 "<plugin_dir>/shared/scripts/report_tools.py" hash <draft_path> [<supp_path> ...]`, and `agent`/`model`/`run_id` via `report_tools.py init-run`—never fabricate placeholder hashes. For `/ms-ingest`, also include `external_sources` and `external_sha256` generated via `report_tools.py hash --external <ext_files...>`. If a sibling `*.template.md` exists alongside a rendered `.md`, target the `*.template.md` source and note the companion rendered file.)*

For `inventory`, pass `--manuscript` for each authorised live manuscript input. Without paths, hashes remain unchecked. Missing entries in an explicit set are flagged and never opened by inference from a report. Use `hash --absolute` (and `--external` separately for reviews) in coordinated runs. Match the absolute paths and hashes in the frozen plan exactly. Standalone reports can use relative names where unambiguous. For literature work include search provenance, limitations and the actual supporting passage or locator under the [literature protocol](literature.md).

### B. Executive Summary & Skill-Specific Tables
A concise 3–6 sentence executive summary followed by any structured diagnostic tables required by that skill (e.g., Prior-Art Overlap Matrix, Reverse Outline, Word-Budget Savings Table, Statistical Audit Matrix).

### C. Recommendation Cards
Every actionable recommendation MUST use this exact heading and bullet schema so both humans and `report_tools.py` can parse, triage, and cross-check it:

```markdown
### [LIT-01] Short imperative recommendation title
- **Priority:** HIGH
- **Category:** `add_citation`
- **Target:** `draft.md :: Results — Section 2`
- **Status:** `proposed`
- **Depends On:** `none`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Exact observations citing file paths, section names, line numbers, verified numbers, or DOIs.
- **Action:** Concrete, self-contained implementation instruction (including exact text/citation/move, or runnable script plan + falsification criterion if analytical).
- **Self-Review Check:** `VERIFIED` — 1-sentence proof of what the independent verifier checked.
```

Field rules:
- **ID:** `[PREFIX-01]`, `[PREFIX-02]`, ... unique within the report, matching the skill's assigned prefix.
- **Priority:** `HIGH`, `MEDIUM`, or `LOW`.
- Use one field per name. Write a single-line Status. Keep comments in the rationale. For Depends On, use `none` or comma-separated canonical IDs such as `CUT-01, SCR-02`.
- **Status:** Always written as `proposed` by specialist skills. Humans may edit `proposed` to `approved` or `rejected` directly in the Markdown file before running `/ms-synthesize`, which honors those decisions automatically.
- **Target:** `<filename> :: <section / Fig. N / Table N / script path>` using consistent section/figure names so `report_tools.py inventory` can detect cross-report target overlaps.
- **Source (`/ms-ingest` required; optional elsewhere):** `- **Source:** \`<external_file> :: <section/ID>; ...\`` recording exact originating external review provenance on every `[EXT-NN]` card.
- **Open-Ended Cross-Cutting Findings (`adjacent_insight`, 0–3 cap):** Keep ~85–90% of effort on your core mandate, then apply a brief open-ended lens: if your specific vantage point (literature, code, tool repo, archive, figures, or referee read) surfaces a genuine high-leverage issue, missed opportunity, or intersectional blind spot outside your core checklist, emit **0–3** cards in the same report with `Category: adjacent_insight` (0 if nothing high-signal emerged). Only emit findings rooted in your vantage point—never generic remarks on another skill's core job—name the adjacent skill(s) in **Evidence & Rationale**, and subject every `adjacent_insight` card to the same mandatory self-review verification.
- **Zero-Recommendation Reports:** If a specialist finds the manuscript genuinely clean on its axis, set `recommendation_count: 0`, write `No changes recommended.` under `## Recommendations`, and still include `## Self-Review Audit Log`.
- **Large-Report & Multi-Script Pacing:** To avoid tool-transport timeouts or stream EOFs on large codebases (`>15` scripts) or long reports, shard read-only code audits by domain, isolate heavy synthesis compute to one experiment per subagent, and write long Markdown files in `<=8–10 KB` chunks (e.g., Antigravity `write_file` with `Append: true`, or incremental appends/edits per host runtime).

### D. Mandatory Independent Self-Review Audit Log
For coordinated reviews the final wave performs these checks within the workforce budget. Standalone specialists follow the steps below. Never substitute a simulated reviewer or let an author of a proposal certify it.
1. Draft the candidate recommendations.
2. Invoke a **fresh read-only subagent** (`invoke_subagent`) with the draft report, manuscript/code paths, and the skill's adversarial verification checklist:
   - Use **`TypeName: self`** with an explicit **"Strictly read-only: do not modify any files"** prompt whenever external web/DOI/URL checks (e.g., `/ms-novelty`, or `/ms-tool` external archive/weight links—since `research` runs offline) or visual PNG inspection via multimodal `read_file` (`/ms-figures`, `/ms-synthesize --render-figures`) is required.
   - Use **`TypeName: research`** for all other offline local text and codebase verification.
3. Drop or downgrade every recommendation that fails independent verification (hallucinated citation, false-positive code bug, broken dependency, cherry-picking violation, or unseen visual defect).
4. Append a `## Self-Review Audit Log` section summarizing checked items, dropped/revised items, and remaining caveats:

```markdown
## Self-Review Audit Log
- **Verifier:** Fresh read-only subagent (`research` / `self`)
- **Items Checked:** 6
- **Passed:** 4 | **Revised:** 1 | **Dropped:** 1
- **Notes:** Dropped `[LIT-05]` because primary paper used a different assay; narrowed `[LIT-02]` claim to match abstract.
```

5. Validate the saved report via:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" validate "<report_path>"
```
Fix any validation errors before finishing.

---

## 3. Standardized Figure Placeholder Syntax

Figures are **never rendered by default**. `/ms-figures` proposes and reviews text figure blueprints, and `/ms-synthesize` embeds them directly in the manuscript using this exact delimited block:

```markdown
<!-- FIGURE-PLACEHOLDER: Fig. 2 | status: pending-render -->
**Fig. 2 | Declarative one-sentence title capturing the figure's main finding.**
*(Figure placeholder — pending final render)*
- **Panel a:** Plot type, x/y axes with units, visual encodings, color/marker semantics, sample size (`n`), and exact data/script source (`data/...`, `scripts/...`).
- **Panel b:** Plot type, comparators, uncertainty definition (e.g., 95% CI, IQR), statistical test annotation, and source.
- **Draft legend:** Concise standalone legend decoding every panel, error bar, test, and `n` (within venue word cap).
<!-- /FIGURE-PLACEHOLDER -->
```

Use `Extended Data Fig. N` or `Supplementary Fig. SN` in place of `Fig. N` when appropriate. `report_tools.py` recognizes these blocks as valid figure/panel cross-reference anchors, excludes placeholder design bullets from Main Body word counts and `[TODO]` leak errors, and lists all `FIGURE-PLACEHOLDER` blocks with their `status:` value in `PLACEHOLDER_STATUS` until final rendering replaces them.

---

## 4. Curated Archive Format (`SHELVED_RESULTS.md`)

[Placement and recovery](placement.md) covers transfers to and from either live tier. For new archival entries use `main_to_archive` or `supplement_to_archive` as Category with the original reason in Rationale. Keep earlier records intact. Append a restoration note with ID, source version, linked files, destination, verification and date when activating prior material.

Substantive results cut during `/ms-synthesize` Stage 2 are archived verbatim in `<manuscript_dir>/SHELVED_RESULTS.md` (if a legacy `CUT_FINDINGS.md` already exists in the project, honor or migrate it rather than losing history). Delete pure prose filler (`GENERAL_BLOAT` with zero unique empirical findings) cleanly unless it holds reusable framing or citations worth shelving.

Every archived entry in `SHELVED_RESULTS.md` uses this structured header so `/ms-rescue` and R1 rebuttal prep can search and revive items cleanly (keep the exact `### Verbatim Shelved Content` subheading, which `report_tools.py audit-diff` keys on for numeric conservation):

```markdown
## [CUT-01] Short title of shelved result
- **Shelved On:** 2026-12-08
- **Original Location:** `draft.md :: Results — Section 3`
- **Category:** `REVIEWER_RESERVE` <!-- LENGTH_LIMIT | OFF_STORY | DENSITY_OVERLOAD | REVIEWER_RESERVE | LOW_POWER_OR_UNRELIABLE | GENERAL_BLOAT -->
- **Rationale:** Concrete reason the result was shelved (and methodological/QC note if `LOW_POWER_OR_UNRELIABLE`).
- **Associated Data / Scripts:** `scripts/exp07.py`, `results/exp07_summary.tsv`
- **Associated References:** `[14] Author et al. (2024)` (kept or removed from main Refs)

### Verbatim Shelved Content
<Exact original text, numbers, table, or figure placeholder preserved verbatim>
```

---

## 5. Optional Skill-Feedback Protocol (`skill_feedback/<skill>.md`)

Every skill in `manuscript-studio` (all 17: the 12 specialists, `/ms-studio`, `/ms-review`, `/ms-format`, `/ms-synthesize`, and `/ms-evolve`) may **optionally** write `<run_dir>/skill_feedback/<skill>.md` (or `<manuscript_dir>/manuscript_reports/skill_feedback/<skill>.md` in legacy flat layouts) **ONLY when it hits genuine, concrete friction during execution** (skip if `allow_plugin_edits` is disabled via `report_tools.py config`, or when the run was smooth; when invoked standalone outside `/ms-review`, run `report_tools.py config check --action plugin --reports-dir "<run_dir>"` before writing a feedback file):

- **Default is write nothing:** If the skill ran smoothly, create **zero** feedback files—never invent busywork suggestions.
- **Parallel-safe, append-safe & `inventory`-safe:** Each skill owns its own filename inside `skill_feedback/`, avoiding parallel write collisions and staying invisible to `report_tools.py inventory` and `archive-round`. If `skill_feedback/<skill>.md` already exists from an earlier un-evolved round, **append** new dated entries rather than overwriting prior notes.
- **Entry format (concise, max 1–3 items per run):**
```markdown
# Skill Feedback: <skill>

## 1. Short issue title
- **Observed Friction:** Exact failure, false positive, or gap hit during this run (quote/command).
- **Generalizability:** Why this will help >=3 unrelated manuscripts (not a one-off quirk).
- **Minimal Proposed Fix:** Target plugin file (`skills/...`, `shared/references/...`, or `shared/scripts/...`) and tightest change (prefer refining an existing rule or downgrading a brittle blocker over adding bloat).
```
- **Strictly separated execution:** Neither specialist skills nor `/ms-synthesize` ever edit `<plugin_dir>` themselves. After reviewing or synthesizing, the user may optionally invoke **`/ms-evolve`** to triage `skill_feedback/*.md`, approve generalizable edits, run `unittest` + a fresh plugin diff audit, and archive processed feedback.
