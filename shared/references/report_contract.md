# Shared report contract

All 12 specialists keep manuscript and code files **read-only during review**. A standalone specialist writes one Markdown report. In a coordinated review, each worker returns a receipt and the coordinator writes the reports. Approved synthesis, formatting and explicit `/ms-figures render` have their own permissions and safeguards. No report authorises an edit by itself.

## 0. Host tools

Resolve `<plugin_dir>` from the realpath of any `skills/<name>/SKILL.md` as `Path(skill_file).resolve().parents[2]`. Follow links to the plugin checkout. Keep the original reports path for permission checks. Map these names to the host's available tools.

| Operation | Google Antigravity | Claude Code | OpenAI Codex |
|---|---|---|---|
| Fresh reader | `invoke_subagent` with `research` for offline work or `self` for web or vision | `Agent` or `Task` | `spawn_agent` with isolated context |
| Message or resume | `send_message` | `SendMessage` or resume by ID | `send_message`, `send_input` or follow-up turn |
| File and image access | `read_file`, `edit_file` | `Read`, `Edit` | File read, `view_image`, `apply_patch` |
| [Literature](literature.md) | Installed integrations first, then `search_web` | Installed integrations first, then `WebSearch` or `WebFetch` | Installed integrations first, then host search such as `web_search` |
| Python CLI | `run_command` | `Bash` | Shell command |

Keep reviewers read-only. Where independent readers or necessary tools are unavailable, preserve the pending work and name the gap. A simulation cannot establish review coverage.

## 1. Run directories and responsibilities

Use `<manuscript_dir>/manuscript_reports/` as the root. Discover existing work before initialising another run. In these examples substitute the actual paths, agent, model and skill.

~~~sh
ROOT="<manuscript_dir>/manuscript_reports"
python3 "<plugin_dir>/shared/scripts/report_tools.py" config show --reports-dir "$ROOT"
python3 "<plugin_dir>/shared/scripts/report_tools.py" inventory --reports-dir "$ROOT" --json
if [ -d "$ROOT" ]
then
  python3 "<plugin_dir>/shared/scripts/report_tools.py" compare-runs --reports-root "$ROOT" --active-only --json
fi
~~~

Check `active_run_dirs`, `pending_run_dirs` and `run_status`. Discovery lists child runs. It cannot validate every child. Strict mode returns a nonzero exit for pending work. Inspect the chosen `<run_dir>` directly. Follow its `resume` hint when `pending_review` is true. An unfinished comparison or unpublished specialist can have zero active cards. Do not start a second polish on that evidence.

| Pending work | Next step |
|---|---|
| Coordinated review | Run `review-status --reports-dir "<run_dir>"` and resume at the indicated wave. If final publication was interrupted, preserve its journal and retry `review-finish` after reconciling any conflicting edits. |
| Revision comparison | Run `regression-status --reports-dir "<run_dir>"` and continue [the comparison](regression.md) from its snapshot. |
| Standalone specialist | Resume the named specialist. Only for explicit abandonment of an unpublished job use `inventory --reports-dir "<run_dir>" --cancel-standalone`. |
| Interrupted archive | Retry the same `archive-round` command with the original inputs. Preserve both the live files and `history/.pending-archive` if they differ. Resolve conflicts before retrying. |

For a new run use the returned directory (`<YYYY-MM-DD_HHMMSS>_<agent>_<model>[_<label>]`) and keep `run_meta.json`. Omit the label for a coordinated review. For a standalone specialist use the exact skill name, such as `--label ms-ingest`. Retain legacy flat folders for [historical work](migration.md).

~~~sh
python3 "<plugin_dir>/shared/scripts/report_tools.py" init-run --reports-root "$ROOT" --agent "<agent>" --model "<model>" --label "<skill>" --json
RUN="<run_dir returned by init-run>"
~~~

The [eight-wave protocol](deep_review.md) governs `/ms-studio` and `/ms-review`. Apply [the specialist procedure](specialists.md) to all twelve rubrics. Give readers only the assigned material in the specified order. Withhold the run directory, other opinions and past decisions until independent accounts are locked. Preserve actual prior exposure across jobs. Workers never launch nested teams or write reports. The last wave supplies the independent Self-Review.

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

**Decision records.** Preserve receipts, drafts, claims, alternatives and decisions in `deep/`, including `deep/theses.json`, `deep/strategy.json` and `deep/POSITIONING.md`. Record the author choice separately under [scientific positioning](positioning.md). Keep a disputed central claim visible as disputed. Distinguish clear communication from scientific support. The brief should identify the evidence, strongest objection and smallest change or test that could resolve it. A veto blocks implementation without erasing a finding.

**Synthesis records.** Keep `SYNTHESIS_PLAN.md` for Gate 1, `EXPERIMENT_LOG.md` with metrics, caveats, markers and diagnostics for Gate 2, and `IMPLEMENTATION_LOG.md` with each ID marked `IMPLEMENTED`, `REJECTED`, `DEFERRED` or `BLOCKED`. Retain `regression/` with the private baseline, assignments, locked readings, independent decisions, any `reassessment.json`, `REGRESSION.md` and `STRENGTHS.md`. Keep these records out of blind materials.

**Standing instructions and past advice.** Consult the optional `<manuscript_dir>/manuscript_reports/DEFERRED_BACKLOG.md` after independent assessment. Separately extract binding instructions before dispatch. Preserve explicit author decisions. Reassess reviewer preferences on the present evidence. Use the following buckets when applicable.

- `INTENTIONALLY_DEFERRED_R1` covers gated, external or wet-lab work deferred to revision.
- `PRE_FREEZE_RENDER_LOCK` covers placeholders and `EXTERNAL_SYNC_REQUIRED` workbooks awaiting explicit rendering.
- `AUTHOR_SIGNOFF_ONLY` covers `[AUTHOR TO INSERT: ...]` slots and licensing confirmations.
- `SETTLED_DECISIONS` records accepted designs and explicit rejections.

### Permissions, backups and recovery

Reserve `<run_dir>/research/` and `research-started.json` for the optional [autonomous research phase](research.md). Research workers write only to their own reserved work directories. The coordinator records scope, priorities, costs and independent checks through the research commands. Specialists remain read-only on the source material. An open research run blocks synthesis and archival. Check `research-status` on the named run before resuming.

Check `config show` and `config check` with the original run path. `allow_manuscript_edits` and `allow_plugin_edits` in `studio_config.json` control distinct actions. A denial in the global, reports-root or run configuration prevails. Avoid concurrent manual edits to settings. `config set` rejects directly linked or multiply linked settings files. An unchanged effective setting can return `changed: false`. Linked paths can involve both the original and resolved parents. Never simplify a link followed by `..` by hand or change the path to bypass a refusal. If the user reverses a local lock, use `config set --scope local --reports-dir` at that same location for just the requested permission. Changing a global default cannot remove a local lock.

Before authorised writes keep a separate versioned copy and take a verified snapshot in `backups/<timestamp>/` (`pre_format_*` for formatting and `pre_render_*` for standalone rendering). Include archives, transfer destinations, binary companions and planned new files. Avoid concurrent edits and aliases for the same target. Match the snapshot manifest to the full input list. Snapshots cover content, presence and ordinary POSIX permission bits. Back up ownership, ACLs, extended attributes and other required metadata separately. Use the same reports context throughout.

~~~sh
python3 "<plugin_dir>/shared/scripts/report_tools.py" config check --action manuscript --reports-dir "$RUN"
python3 "<plugin_dir>/shared/scripts/report_tools.py" snapshot --reports-dir "$RUN" --out "<backup_dir>" --files "<draft>" "<other_target>"
~~~

For recovery, first preview with `restore --backup "<backup_dir>" --reports-dir "<run_dir>" --dry-run` before considering the actual restore. Supply that context explicitly for older snapshots. Inspect every target, including files originally absent. In JSON output `unchanged` includes matching absences. Ordinary restore can overwrite later changes or remove files created since the snapshot. For a private `.ms-recovery-*` directory preserve `journal.jsonl`, check for divergent or unattempted targets and resolve differences without discarding intervening work. If the baseline digest, existence metadata or path checks fail, preserve the evidence and recover from an independent trusted copy. A matching digest cannot authenticate its own manifest.

## 2. Mandatory report structure

### A. YAML frontmatter

Use one key per field and one entry per authorised input. Generate the actual lists and digests with `hash --absolute`. For `/ms-ingest` and any other standalone report using external documents, such as a peer-review letter, also include `external_sources` and `external_sha256` from `hash --external --absolute`. Every entry needs its own 64-character hexadecimal SHA-256. Replace illustrative values below. Use the real host, model and run ID from the run metadata if included.

~~~yaml
---
skill: ms-novelty
generated_at: "2026-12-08T22:45:00Z"
agent: "claude"
model: "<active model>"
run_id: "<run ID>"
manuscript_files:
  - "<absolute draft path>"
manuscript_sha256:
  "<absolute draft path>": "<generated SHA-256>"
target_venue: "Nature Methods"
self_review_status: PASSED
recommendation_count: 1
---
~~~

For coordinated drafts and final reports match the plan's absolute main, supplement and archive paths, hashes and venue exactly. Intake covers every frozen external review in its separate manifest. Do not mix unrelated versions. For two inputs named `draft.md` use the exact distinct keys throughout. A single matching file cannot verify both. Prefer editable `*.template.md` sources and identify their rendered companions.

### B. Executive summary and specialist tables

Write a 3–6 sentence summary and the tables required by the rubric. Identify negative results, unresolved challenges, limitations and material omissions. For source-dependent judgements include [search provenance and passage locators](literature.md). Record the finding even if no card follows. Keep scientific judgements in the report body, outside the verification log.

### C. Recommendation cards

Use the exact heading and bullets below. Keep examples of other field formats inside fenced blocks.

~~~markdown
## Recommendations

### [LIT-01] Short imperative recommendation title
- **Priority:** HIGH
- **Category:** `add_citation`
- **Target:** `draft.md :: Results — Section 2`
- **Status:** `proposed`
- **Depends On:** `none`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Cite the exact source version, observation, passage and limitation.
- **Action:** Give a self-contained instruction and, for an analysis, the falsification criterion.
- **Self-Review Check:** `VERIFIED` — State the independent check and its result.
~~~

- Give each ID its specialist prefix and a number, unique across the active folder. Do not copy reports into the same active set. Use one field per name, including Potential Conflicts. Keep the colon inside the bold label. Duplicate and near-miss controls can invalidate the report.
- Use `HIGH`, `MEDIUM` or `LOW`. Keep Priority, Category and Status on their field lines. Category takes a single code. Spell transfer directions exactly as in [placement](placement.md). Use `none` or comma-separated canonical IDs such as `CUT-01, SCR-02` for Depends On. Keep comments in the rationale.
- Specialists use `proposed`. Authors can change a live Status to `approved` or `rejected`. Recheck dependencies and any affected implementation or comparison after a change. A rejected prerequisite cannot silently enable its dependants.
- Use `<file> :: <section, figure, table or script locator>` for Target. Retain the original display series in figure and table locators. For every EXT card add `- **Source:**` followed by the exact external path or unique basename and locator. Separate multiple entries as in `referee.md :: R1; appendix.md :: Table A2`. Cite all originals on merged cards.
- Spend about 85–90% of the effort on the assigned rubric. Include 0–3 `adjacent_insight` cards only for concrete findings from that work. Name the affected skills in the rationale and verify these cards independently too.
- With no cards, set `recommendation_count: 0` and write `No changes recommended.` under `## Recommendations`. Retain the findings and audit log. For large reports divide read-only work within the approved budget and assemble complete sections with one writer.

### D. Independent Self-Review and publication

**Coordinated drafts.** Before sealing Wave 7 prepare each canonical file under `deep/drafts/` with the complete scientific text, tables, card controls, source manifests and correct count. Leave every card at `Status: proposed` through first publication. Use `self_review_status: PENDING` and omit or mark the Self-Review Check pending. The audit log can wait until verification. Resolve every `review-status` error before requesting final readers.

**Verification.** Use Wave 8 for coordinated work and a fresh read-only verifier for standalone work. Provide the draft, permitted source evidence and the specialist's adversarial checklist. Use web or visual access where required. Check consequential prose and tables as well as cards, even when there are zero cards. Preserve the actual verifier identity, checks, drops, caveats and reasons. Lack of access or independence leaves verification pending. Never convert a recusal into a pass.

**Publication.** For coordinated reviews omit exactly the cards listed under `withhold` by `review-status`. Keep the remaining cards, scientific prose, tables and scope unchanged. Update the generation time, count, actual review fields and audit log. If all cards were removed, include the zero-card sentence. A changed scientific judgement, including a revised novelty classification, needs fresh review in a new run. Never edit sealed receipts. After final sign-off only the actual live Status fields may change. Leave archived reports intact.

Use `PASSED` or `PASSED_WITH_CAVEATS` for a completed independent report check. A verifier can pass a report that disputes a manuscript claim. Record the verifier under the exact audit heading. For coordinated dispatch version 4 use the exact host identity or job ID of the Wave 8 reader who checked this specialist report. A coordinator cannot supply the missing independent verdict. Subheadings can organise a longer log. Use the actual counts and attribution in place of this illustration.

~~~markdown
## Self-Review Audit Log
- **Verifier:** <independent reader ID>
- **Items Checked:** 2
- **Passed:** 1 | **Revised:** 0 | **Dropped:** 1
- **Notes:** Verified LIT-01 against the cited passage. Dropped LIT-02 because the study used a different assay.
~~~

### E. Check the report set and preserve the record

Run `validate` on each saved final report. Before triage use strict inventory on the selected run against **every** authorised live input. Repeat the path options and omit unused ones. A bare inventory checks records without inferring access from the report. Use plain top-level YAML keys. A live check needs every declared external input, including a peer-review letter. Physical aliases cannot establish distinct sources. Restore a damaged `run_meta.json` from a trusted copy before triage.

~~~sh
python3 "<plugin_dir>/shared/scripts/report_tools.py" validate "<report_path>"
python3 "<plugin_dir>/shared/scripts/report_tools.py" inventory --reports-dir "$RUN" --strict --manuscript "<draft>" --external "<external_review.md>"
~~~

Investigate stale inputs, invalid reports, version conflicts and duplicate IDs before acting on counts. A missing or rejected prerequisite or dependency cycle blocks affected cards and their dependants. They stay out of active totals and prevent strict inventory and comparison. Inspect the original statuses and dependency links. Zero active cards alone cannot establish that all work was rejected or completed. Confirm the real verification and author decisions independently. A syntactically valid report cannot establish either.

Before closing a revision, inspect rendered changes to numerical statements, interval signs, denominators, ordered citations, links, figures, captions and table rows. Check both the reader's view and the underlying sources. Recheck live [transfer receipts](placement.md) against all required destinations after any change of disposition and immediately before archival. Retain the original reviewed hashes through revisions. Use [comparison checks](regression.md) to verify edited files.

Archive the full coordinated set with `archive-round`. Use `--label reviewed` for a closed review with unresolved scientific issues where archival is permitted. Never claim convergence on a necessary hold. Use `--label rejected` only after confirming every card was rejected. For a standalone rejection repeat `--manuscript` and any `--external` paths on the archive command. An archive without verified sources cannot justify edits. Use regular files for reports. Keep the shared backlog in place. Preserve `history/round_*/manifest.json`, `manifest.sha256`, supporting records and backups. Compare original run directories and check the archive manifest before merging historical evidence. Older standalone archives without a manifest lack a file-set seal. Replay verifies the recorded history without renewing approval. See [migration](migration.md).

## 3. Standardized Figure Placeholder Syntax

Figures are **never rendered by default**. `/ms-figures` proposes and reviews text figure blueprints, and `/ms-synthesize` embeds them directly in the manuscript using the following delimited block.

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

[Placement and recovery](placement.md) covers transfers to and from either live tier. Use `main_to_archive` or `supplement_to_archive` for the CUT card Category. In the archive entry record the reason code as Category and explain it under Rationale. Preserve earlier records byte for byte. Append a restoration note with ID, source version, linked files, destination, verification and date when activating prior material.

For approved substantive cuts in `/ms-synthesize` Stage 2 append the exact original content to `<manuscript_dir>/SHELVED_RESULTS.md` or the designated legacy `CUT_FINDINGS.md`. Pure filler (`GENERAL_BLOAT`) without unique evidence, reusable framing or citations needs no archive entry.

Use the structured header below for every entry. Preserve the exact `### Verbatim Shelved Content` subheading for `audit-diff`, recovery and rebuttal work.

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

## 5. Optional feedback from all 17: `skill_feedback/<skill>.md`

This applies to the 12 specialists, `/ms-studio`, `/ms-review`, `/ms-format`, `/ms-synthesize` and `/ms-evolve`. Write nothing when the run was smooth. For concrete problems first run `config check --action plugin --reports-dir "<run_dir>"`. Skip feedback if locked.

The coordinator or standalone specialist appends 1–3 dated items to `<run_dir>/skill_feedback/<skill>.md` (or the explicitly selected legacy flat equivalent). Preserve previous entries. Keep private details out of examples. Inventory and normal archival leave these files in place.

~~~markdown
# Skill Feedback: <skill>

## 1. Short issue title
- **Observed Friction:** State the failure and a safe reproducer.
- **Generalizability:** Explain its relevance across at least three unrelated manuscripts.
- **Minimal Proposed Fix:** Name the affected file and the smallest reliable repair.
~~~

Only [`/ms-evolve`](../../skills/ms-evolve/SKILL.md) may change the plugin. Apply approved version changes before testing. Verify the complete candidate with the test suite and a fresh diff audit before archiving processed feedback.
