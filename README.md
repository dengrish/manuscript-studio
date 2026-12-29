# Manuscript Studio

[![CI](https://github.com/dengrish/manuscript-studio/actions/workflows/ci.yml/badge.svg)](https://github.com/dengrish/manuscript-studio/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776AB.svg)](https://www.python.org/)

**Modular scientific manuscript review, analysis, and synthesis plugin for Markdown manuscripts — compatible with Google Antigravity, Claude Code, and OpenAI Codex.**

## Manuscript Studio 0.25.1

`/ms-studio` and `/ms-review` use the same deep review. Choose the **number of distinct review workers**. If you omit it, Studio asks before dispatching anyone. Independent adjudicators count toward that total. The host manages actual agents. The coordinator and any later writing or release work are accounted for separately. A run can be read-only or proceed to a gated revision.

Start with the author decision brief in `deep/SUMMARY.md`. It names the proposed paper, strongest rival, up to five verified changes, decisive test and unresolved risks. The same [claim register](shared/references/adjudication.md) supports competing theses, sections, abstracts, placements and the final audit. A refuted premise also retires the conclusions that depend on it.

### What changed in 0.25.1

- **Recognise HTML entities and escaped footnote markers in author bylines.** `_is_preamble_meta()` now unescapes HTML entities (such as `&#42;`, `&dagger;`, and `&amp;`) and accepts comma-separated or escaped footnote markers so opening abstracts after rich-Markdown author/correspondence headers are detected accurately across preflight, clarity, and contribution gates.

### What changed in 0.25.0

- **Authorise a series of experiments once.** Use [autonomous research](#autonomous-research) after review to investigate a question within approved limits. Studio reserves resources for the analysis and its independent check, then uses the results to prioritise follow-ups.
- **Check the answer before revising.** A fresh verifier records a separate calculation before seeing the primary result. `research/SUMMARY.md` records findings, disagreements, costs and deferred tests. Revision still requires separate permission.

### What changed in 0.24.0

- **Automatic renumbering has been removed.** Preflight reports numbering problems. The optional preview describes hypothetical effects and original line ranges. The user decides which identifiers to correct.
- **A formatting pass must preserve the scientific text.** Strict format checks restrict permitted changes and flag altered qualifiers, links, ordered citation targets and table assignments. Inspect the rendered files as well.
- **Decisions stay attached to their evidence.** New reviews use dispatch 4. A held claim follows its dependencies and any proposed reuse. Independent adjudication requires the current lock ID. See [migration and recovery](shared/references/migration.md).
- **Check the same cases across releases.** The [historical benchmark](benchmarks/README.md) distinguishes new failures, existing problems and features that no longer exist.

### Review workflow

- **Author decisions travel with the evidence.** The brief shows which claims support the proposed headline and what remains disputed. For priority claims, record which installed search integration or fallback was actually used, what it reached and which gaps remain.
- **Check the draft before sending it to the last readers.** Wave 7 checks source identity, card controls and dependencies. Wave 8 records verifier assignments. Approval covers scientific prose and prior-art tables as well as recommendations. Moving a result requires a disposition for each approved move and a check of its destination.
- **Keep one comparison open per set of inputs in a reports root.** Use `inventory` to find outstanding work and `regression-status` to resume. To retire an incomplete comparison explicitly, use `regression-abandon --reports-dir <run> --reason "<reason>"`. This preserves the record without granting approval.
- **Check actual changes.** Preview identifier edits, then inspect the rendered manuscript against a snapshot. The audit checks signs, units, labels and source occurrences. Ambiguous references can require manual resolution.
- **Upgrading?** Read the [migration guide](shared/references/migration.md). An old review can verify as historical while lacking the evidence required for a new approval. Keep it intact. Start new work in a separate run.

- **Are we writing the right paper?** Every review includes a [scientific repositioning challenge](shared/references/positioning.md). Six directions compete, including a reconstruction from the evidence alone where possible. Develop the credible alternatives into full scientific briefs and compare them blind. `deep/POSITIONING.md` gives the author a recommendation, alternatives, costs and objections. Material experimental findings reopen the choice before writing. A pivot requires explicit approval.
- **Did the actual revision improve the paper?** Every changed synthesis draft gets a [comparative regression review](shared/references/regression.md). Independent readers compare both versions under neutral labels, look for lost strengths and check the whole paper and its sections. An independent auditor resolves objections across twelve dimensions. Up to two targeted repair cycles preserve scientific corrections. If improvement remains unclear, Studio withholds sign-off. Review-only runs stay unchanged.
- **Which changes would make the paper stronger together?** The [editorial priorities](shared/references/deep_review.md#5-editorial-priorities) in `deep/SUMMARY.md` rank up to five verified changes, protect strong material, surface incompatible recommendations and identify analyses to skip.
- Studio estimates workloads from manuscript size, review scope and evidence files, then distributes final checks using the actual claim and recommendation counts. An unresolved move holds dependent proposals. Unrelated verified changes can proceed.
- **Can readers identify the advance?** Compare separate first impressions of the title, abstract, first figure with context and complete paper. Readers distinguish the contribution from its demonstrations and explain what they remember. A lucid article cannot rescue an opaque abstract. See the [contribution protocol](shared/references/contribution.md).
- `deep/CONTRIBUTION.md` maps the hierarchy of contributions, compares three complete abstract alternatives with the original, and tests whether a worked illustration would explain the mechanism better.
- **Can fresh readers explain the whole paper?** Every run includes the [whole-manuscript comprehension gate](shared/references/comprehension.md). Readers explain the problem, approach, discoveries and implications in their own words. A broken connection can fail the story even if every section passes. See `deep/COMPREHENSION.md` for the readings, diagnoses and retests.
- Start with the current evidence and the author’s binding constraints. Record a fresh judgment before comparing previous editorial decisions. [Specialist procedure](shared/references/specialists.md) · [Earlier reviews](shared/references/migration.md)
- [Four competing manuscripts](shared/references/adjudication.md) compare the original, minimal, impact and clarity versions. See `deep/COMPETITION.md` for independent readings, scientific trade-offs and hybrid proposals. Alternatives are arguments and worked passages, not four full manuscript rewrites.
- `deep/claims.md` traces individual claims to sources, controls and checks. Elevated risks receive a second independent challenge when the budget allows. Unresolved claims hold affected edits. The host supplies real review workers. Python validates the records and cannot judge scientific truth.
- Eight waves cover first impressions, scientific validity, independent reconstruction, adversarial testing, prior art, discovery, placement and final adjudication.
- **Explicitly attempt to construct a shorter, stronger version of the paper.** Read the proposed story in `deep/SHORTER.md` and the independent comparison with the original in `deep/SUMMARY.md`. This is a review exercise, including when the paper is already under its word limit.
- [Clarity in every section](shared/references/clarity.md) records independently assessed reasons to keep clear passages or compares exact excerpts with alternatives in `deep/CLARITY.md`. A longer explanation can win when it makes a scientific distinction easier to understand.
- [Evidence placement](shared/references/placement.md) considers every direction among the main text, supplement and archive. Verify buried results before promoting them. Keep material negative evidence visible beside the claim it limits.
- Each run has a source manifest, reviewer assignments, progress checkpoints, evidence ledger, independent verdicts and one consolidated report per active specialist. The frozen review is complete before revision begins.
- The [execution guide](shared/references/deep_review.md) explains the host and CLI responsibilities, safe recovery and the limitations of checking machine-readable records.

## Skill Catalog

### Read-Only Specialist Skills (Write Reports Only — Never Edit Manuscript)

| Command | Lens family | Report File | Purpose |
|---|---|---|---|
| **`/ms-novelty`** | Evidence | `01_lit_novelty.md` | Searches literature/preprints for prior art & scoops, verifies missing citations (4-level faithfulness gate), and proposes truthful reframings or novelty analyses. |
| **`/ms-scrutinize`** | Evidence | `04_analysis_audit.md` | Adversarially audits scripts, statistics, collinearity, leverage, bounds, resampling, leakage, negative controls, code-to-prose fidelity, and **false-falsification risks**; proposes verification experiments. |
| **`/ms-rescue`** | Evidence | `06_archive_rescue.md` | Mines `SHELVED_RESULTS.md` (and legacy `CUT_FINDINGS.md`), revision history, `docs/`, `results/`, and bounded `git log` for shelved or abandoned analyses worth rescuing. |
| **`/ms-consistency`** | Evidence | `08_consistency_audit.md` | Cross-document audit of numbers, units, claim calibration, cross-refs, sequential order, placeholders, Banana-Rule terms, citations, `{{placeholder}}` tokens, spelling, venue caps, and reporting checklists. |
| **`/ms-peer-review`** | Evidence | `09_peer_review.md` | Simulates a Handling Editor + 3 distinct referees (Domain, Statistical Skeptic, Broad Audience) for desk-reject risks, major blockers, R1 reserve matches, and external rebuttal plans. |
| **`/ms-tool`** | Evidence | `10_tool_audit.md` | Audits the accompanying tool/package/CLI/model repo for bugs, default-parameter drift, Methods/Code Availability parity, hardcoded paths, installability, tutorials, and tests. |
| **`/ms-open`** | Evidence | `11_open_review.md` | Unconstrained first-principles "senior colleague over coffee" read surfacing high-leverage ideas checklists miss (hidden headlines, elephants in the room, reframings; `0` when converged). |
| **`/ms-ingest`** | Evidence (opt-in `--external`) | `12_external_reviews.md` | Ingests arbitrary external `.md` review files or multi-file review directories, grounds claims against live files/code, deduplicates cross-review overlaps, filters stale/already-addressed points, and routes verified `[EXT-NN]` cards by causality stage. |
| **`/ms-structure`** | Design | `02_structure_cohesion.md` | Audits titles, headings, figure titles, Abstract, Intro, Results, Discussion, Legends, Methods, and Supplements; proposes targeted moves or bold re-architectures. |
| **`/ms-prune`** | Design | `03_prune_cut.md` | Tests the value and cost of keeping, elevating or moving each finding across all three tiers. Protects counterevidence and checks dependencies. |
| **`/ms-expand`** | Design | `05_analysis_expand.md` | Proposes high-leverage new analyses, external validations, mechanistic ablations, or baselines ranked by Impact × Feasibility using earlier evidence gaps and workspace data. |
| **`/ms-figures`** | Design | `07_figure_studio.md` | **Placeholder-first (never renders by default):** authors/reviews `<!-- FIGURE-PLACEHOLDER -->` blueprints and audits existing PNGs/Source Data. Renders figures + Source Data **only** on explicit `/ms-figures render`. |

### Orchestrators, Utilities & Meta-Skills

| Command | Mode | Purpose |
|---|---|---|
| **`/ms-studio`** | Default orchestrator | Runs one eight-wave review with `--workers N` and optional `--parallel P`. Asks for the worker total if missing. Stops after review when locked or given `--review-only`. Supports `--autonomous-research` before any separately authorised synthesis. |
| **`/ms-review`** | Read-only orchestrator | Freezes the selected files, coordinates the same eight waves, checks each report and records recommendations, unresolved disputes, placements and prior work. Supports resumable runs, specialist presets and `--external` material. |
| **`/ms-format`** | Mechanical normalizer | Normalizes headings, `<!-- END-ABSTRACT -->`, bold pipe-delimited captions, explicit display prefixes, and `References` to [manuscript_format.md](shared/references/manuscript_format.md). Preserve prose, citations and values. Check locks, use `snapshot` and `audit-diff --strict-format`, inspect the diff and preview recovery before restoring. |
| **`/ms-synthesize`** | Single executing writer | Synthesizes active `<run_dir>` reports in causality order: `SYNTHESIS_PLAN.md` (Gate 1) → `snapshot` → Stage 1 compute/tool fixes + diagnostics (`EXPERIMENT_LOG.md`, Gate 2) → cuts (`SHELVED_RESULTS.md`) → structural/literature/peer-review/placeholder edits → `scidedense` + `/sciwrite` + `/humanizer` polish → numbering check, `audit-diff`, independent checks, blind comparison and targeted repairs, `IMPLEMENTATION_LOG.md`, and `archive-round`. Also supports zero-report polish-only mode (see below). |
| **`/ms-evolve`** | Optional plugin updater | Strictly read-only on manuscript files; sole skill allowed to edit `manuscript-studio`. Triages `<run_dir>/skill_feedback/*.md` (and legacy flat `manuscript_reports/skill_feedback/*.md`) or user feedback, applying approved patches under `unittest` + diff-audit gates. |

---

## Finding and checking prior work

Use [installed literature-search integrations](shared/references/literature.md) first for relevant searches. For example, a host with Life Sciences Literature can use PubMed via NCBI Entrez for discovery, PMC for article access and status, and bioRxiv or medRxiv records for version and publication links. Choose field-specific alternatives for non-biomedical work. Fill scope gaps through authorised primary-source searches. Record actual coverage, source version and passage, and any unresolved overlap. No special vendor, API key or plugin is required by the CLI.

Keep fresh readings and literature discovery separate. Search public concepts only. Do not send private manuscript text, findings or reviewer comments to external services. If external lookup is restricted or inaccessible, report the gap and leave unverified claims pending.

## Autonomous research

Start with a fresh review in 0.25.0 or later so Studio can recheck permissions on the original input paths.

After review, Studio can run a series of experiments within a single author-approved scope. For example, give Studio the draft and allowed data, then ask for the following.

~~~text
/ms-studio --workers 20 --autonomous-research --research-minutes 60 --cpu-minutes 120 --max-experiments 3
Check whether the primary comparison survives the proposed controls.
Use local evidence only. Keep the validation cohort sealed. Stop before editing.
~~~

The coordinator ranks open questions, reserves resources for independent replication and uses the result to decide what to test next. The verifier records its own calculation before seeing the primary result. A disagreement keeps the finding out of the evidence for revision. Studio can stop early. The report in `research/SUMMARY.md` includes costs, nulls, disagreements, withheld results and deferred ideas. The research budget is separate from the review workforce. GPU, API and paid allowances default to zero. The [research protocol](shared/references/research.md) covers host metering, provider permissions, resume, command examples and revision checks.

Use `--review-only` for reports alone. This takes precedence over research and bars later experiments or revision on that run. Use `/ms-review` without the flag to review first and decide later. Ordinary `--autonomous` keeps its existing synthesis behaviour. Only explicit research authority starts the experiment loop. The host must enforce execution limits and provide independent workers.

## Typical Workflow

~~~text
/ms-studio --workers 100 --parallel 8 --review-only
/ms-studio --workers 200 --regression-workers 30
/ms-review --workers 40
/ms-prune
~~~

Name the exact manuscript and version, target venue, permitted sources and any excluded inputs. On a first run, start with review only. For a large project the work can resume from its named run folder. A 200-worker review schedules 200 distinct reviewers over eight waves. Smaller budgets than eight reuse earlier workers and reserve a fresh independent verifier. With one worker the coordinator handles the first seven waves, leaving priority claims without an independent search. Eight workers suffice to schedule the separate first impressions, two complete readings and independent adjudication. Smaller reviews still run. Any missing required reading leaves storytelling unresolved. If the host cannot dispatch the requested workforce, the review reports the gap.

Read the decision brief, `deep/SUMMARY.md`, the transfer matrix in `deep/PLACEMENT.md`, `deep/claims.md`, `deep/COMPETITION.md` and `deep/placements.json`. Inspect the verified specialist cards before approving revisions. Studio keeps previous results when supported, brings overlooked evidence back into the article when warranted and archives displaced findings verbatim. Check the receipt for each move. Read-only runs stop before formatting or editing.

Studio completes review before the author decides on revisions. You may still run individual specialist skills, render figures explicitly, or use standalone utilities on earlier reports.

For synthesis, agree the comparison panel separately before editing. The example reserves 30 additional comparison readers beyond the 200 review workers. Budget independent release checks separately. The host manages dispatch, anonymisation and scientific judgment. `regression/REGRESSION.md` records the submission preference, trade-offs and checks. `regression/STRENGTHS.md` preserves specific strengths for future adjudication after blind readings are locked.

## Before signing off

Keep the first unaided explanation separate from prompted recall. Inspect actual reading load, missing roles, disputed claims and withheld dependencies alongside the recommendations. A preferred story may still rest on unsupported evidence. After changes, recheck all figures and numerical comparisons against the snapshot, including the files marked deferred. Record scientific objections until independently resolved. See the [revision and no-change protocol](shared/references/regression.md).

## Shared Deterministic CLI (`shared/scripts/report_tools.py`)

Pure Python 3.9+ stdlib (`report_tools.py` over `ms_review.py`, `ms_research.py`, `ms_regression.py`, `ms_revision.py`, `ms_position.py`, `ms_core.py`, `ms_reports.py`, `ms_manuscript.py`, `ms_renumber.py`):
- `research-start`, `research-status`, `research-update`, `research-next`, `research-compare`, `research-record` and `research-finish` manage [authorised experiments](shared/references/research.md), follow-ups and independent checks. The host executes and meters admitted work.
- `position-check` checks the [authorised direction against new results](shared/references/positioning.md) before prose edits. The host supplies readers and scientific assessments.
- `regression-plan`, `regression-map`, `regression-open`, `regression-status`, `regression-lock`, `regression-finish` and `regression-check` manage the [post-synthesis comparison](shared/references/regression.md) and its release checks.
- `review-plan`, `review-status`, `review-advance`, `review-finish` and `review-receipts` manage the frozen plan, wave gates, sign-off and transfer checks. See [the workflow](shared/references/deep_review.md).
- `init-run --reports-root <dir> [--agent <name>] [--model <id>] [--label <tag>]` — Creates a timestamped, agent/model-labeled `<run_dir>`, writes `run_meta.json`, and prints frontmatter provenance lines.
- `hash [--absolute] [--external] <files...>` — Emits YAML `manuscript_files`/`manuscript_sha256` (or `external_sources`/`external_sha256` for `/ms-ingest`) frontmatter blocks.
- `validate <report.md>` — Checks frontmatter schema, skill prefix, 64-hex hashes, unique `[PREFIX-NN]` cards, and non-empty `## Self-Review Audit Log`.
- `inventory --reports-dir <dir>` — Summarizes reports, checks SHA-256 staleness, detects cross-report conflicts across all 12 skills, flags invalid reports (`--strict`), surfaces child `<run_dir>` folders, and optionally emits `--triage-md`.
- `compare-runs --reports-root <dir>` (`--run`, `--active-only`, `--strict`) — Cross-model triage comparing Antigravity/Claude/Codex runs for consensus (`>=2` runs) and run-unique `HIGH` findings.
- `snapshot` / `restore` — SHA-256 backups of contents, presence and ordinary POSIX permissions with per-file atomic replacement and [recoverable multi-file changes](shared/references/manuscript_format.md#scope-of-the-checks) with path and write-lock checks. Preserve ownership, ACLs and extended attributes separately.
- `preflight` / `audit-diff` (use `--strict-format` for formatting only) — Read-only verification separating blocking **`HARD_INVARIANTS`** from advisory `[WARN]` checks (see [manuscript_format.md](shared/references/manuscript_format.md) §7), plus venue telemetry, `PLACEHOLDER_STATUS`, human-only `STYLE_DIAGNOSTICS`, and numeric (`vanished` vs. `still_present_dedup`) / `{{template}}` conservation across `draft.md`, Supplements, and `SHELVED_RESULTS.md`.
- `renumber --dry-run` — Read-only [numbering diagnostic](shared/references/manuscript_format.md#renumbering). A legacy write command exits with an error before reading the draft. No changes are applied.
- `archive-round` — Collision-safe archiving into `<run_dir>/history/round_<timestamp>/` (`--label`, `--keep-file`, `--only`).
- `config show|check|set` — Global (`<plugin_dir>/studio_config.json`) and per-manuscript (`manuscript_reports/studio_config.json`) fail-closed write locks (`--allow-manuscript-edits`, `--allow-plugin-edits`, `--read-only`, `--allow-all`).

### Read-Only Mode (Disable Manuscript and/or Plugin Edits)
```bash
# Disable BOTH manuscript edits (/ms-format, /ms-synthesize, /ms-figures render) and plugin edits (/ms-evolve) globally:
python3 ~/.gemini/config/plugins/manuscript-studio/shared/scripts/report_tools.py config set --read-only

# Or lock only one manuscript (local override; fail-closed if either global or local is false):
python3 ~/.gemini/config/plugins/manuscript-studio/shared/scripts/report_tools.py config set \
  --scope local --reports-dir docs/manuscript_reports --allow-manuscript-edits false

# Re-enable all edits later:
python3 ~/.gemini/config/plugins/manuscript-studio/shared/scripts/report_tools.py config set --allow-all
```

---

## Multi-Agent Installation (Antigravity, Claude Code & OpenAI Codex)

Clone once and install skill symlinks for any combination of runtimes via the zero-dependency installer:

```bash
git clone https://github.com/dengrish/manuscript-studio.git ~/.gemini/config/plugins/manuscript-studio

# Link into Claude Code (~/.claude/skills/) and OpenAI Codex (~/.codex/skills/):
python3 ~/.gemini/config/plugins/manuscript-studio/shared/scripts/install.py --target claude --target codex

# Or install/verify all three (antigravity + claude + codex):
python3 ~/.gemini/config/plugins/manuscript-studio/shared/scripts/install.py --target all

# Check link health across all runtimes (read-only; exits 0 when healthy):
python3 ~/.gemini/config/plugins/manuscript-studio/shared/scripts/install.py --target all --status
```
*(The installer checks destinations before linking. It preserves live third-party links unless you explicitly pass `--force`. Check status after installation or interruption.)*

- **Google Antigravity:** Discovers `plugin.json` + `skills/` automatically from `~/.gemini/config/plugins/manuscript-studio` (reload plugins if needed).
- **Claude Code:** Works natively either via `claude --plugin-dir ~/.gemini/config/plugins/manuscript-studio` (reads `.claude-plugin/plugin.json` + `skills/`, exposing namespaced commands like `/manuscript-studio:ms-studio`) OR globally via `install.py --target claude` (`~/.claude/skills/ms-*` symlinks, exposing `/ms-studio` directly).
- **OpenAI Codex CLI:** Works natively via `.codex-plugin/plugin.json` + `skills/` OR globally via `install.py --target codex` (`~/.codex/skills/ms-*` symlinks; add `--target agents` for `~/.agents/skills/`).
- **Optional Companion Skills:** When installed, `/ms-synthesize` delegates prose checklists to [`/sciwrite`](https://github.com/labarba/sciwrite) and `/humanizer` under `shared/references/writing_contract.md` (with complete built-in fallback checklists if absent).
- **Tests:** Run `python3 -m unittest discover -s ~/.gemini/config/plugins/manuscript-studio/tests -v`.
