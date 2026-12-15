---
name: ms-ingest
description: >-
  Read-only external review intake, grounding, and deduplication adapter for
  Markdown scientific manuscripts. Ingests any arbitrary external .md review
  files or multi-file external review directories (from other models,
  co-authors, or referees—regardless of formatting or topical scope), verifies
  claims against the live manuscript and codebase, deduplicates overlapping
  findings across sources, logs filtered/already-addressed/stale items, and
  writes validated [EXT-NN] cards into 12_external_reviews.md in the active run
  folder under manuscript_reports/. Never edits manuscript, code, or external
  review files.
---

# `/ms-ingest` — External Review Intake, Grounding & Deduplication Adapter

Convert **any arbitrary external `.md` review file(s) or multi-file review folder(s)**—from another LLM, co-author, lab meeting, or external reviewer, regardless of formatting or mixed multi-topic scope—into a strictly grounded, deduplicated, synthesis-ready `manuscript-studio` blackboard report (`12_external_reviews.md`, prefix `EXT-NN`). **Strictly read-only on manuscript, codebase, and external review files.**

*(Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md`; see `report_contract.md` §0 for cross-agent tool mappings.)*

Read [report_contract.md](../../shared/references/report_contract.md) (§§0–2, §4–5) and [venue_guides.md](../../shared/references/venue_guides.md) before starting.

## Guardrails

1. **Read-Only on Manuscript, Codebase & External Reviews:** Write ONLY `<run_dir>/12_external_reviews.md` (plus optional `<run_dir>/skill_feedback/ms-ingest.md` per `report_contract.md` §5). Never modify manuscript files, Supplements, code, or the supplied external `.md` files.
2. **Ground Before Recommending (Zero Blind Trust):** External reviews routinely mix real issues with stale quotes, points already answered in Methods/SI, or misread scripts. Verify every major/moderate claim against the *live* manuscript bundle, `SHELVED_RESULTS.md`, root `manuscript_reports/DEFERRED_BACKLOG.md`, and relevant scripts. Log every `ALREADY_ADDRESSED`, `STALE_DRAFT`, `REFUTED`, or `DEFERRED` point explicitly in the **Filtered, Already-Addressed & Disputed External Points** table—never silently dropping major critiques and never turning refuted points into edit cards.
3. **External Citation & Pilot-Analysis Hygiene:**
   - **Citations:** Never mark unverified bibliography suggestions from an external review as ready-to-insert. Either run live 4-level web verification (`TypeName: self` read-only verifier) during Step 4 OR explicitly tag `NEEDS_4_LEVEL_VERIFICATION` in `Action` so `/ms-synthesize` never inserts unverified references.
   - **External Reanalyses / Pilot Scripts:** When an external review supplies newly executed exploratory analyses or pilot scripts/tables, route them as `compute_verification` or `new_analysis` cards citing the external script/table strictly as a **starting lead**—never copy unverified external numbers straight into manuscript prose before `/ms-synthesize` Stage 1's independent re-run and 9-point adversarial diagnostics gate.
4. **Wave-1 Epistemic Independence:** When invoked inside `/ms-review` or `/ms-studio` Wave 1 via `--external`, do **NOT** read sibling internal specialist reports inside `<run_dir>`.
5. **Distinction from `/ms-peer-review` External Rebuttal Mode:** Use `/ms-peer-review` External Rebuttal Mode for formal journal decision letters needing 1:1 `R1.1`/`R2.3` indexing and `RESPONSE_TO_REVIEWERS.md`; use `/ms-ingest` for arbitrary external `.md` reviews, multi-model cross-reviews, or unstructured colleague notes.

---

## Procedure

### Step 1 — Discover Inputs, Scope Packages & Hash Provenance
1. Locate the live manuscript bundle (`draft.md` or `*.template.md`, `SUPPLEMENTARY*.md`, `REFERENCES*.md`, `SHELVED_RESULTS.md` / legacy `CUT_FINDINGS.md`, `COVER_LETTER*.md`, `REPORTING_SUMMARY*.md`, root `manuscript_reports/DEFERRED_BACKLOG.md`, and tool/analysis scripts if referenced) and resolve `<run_dir>` (provided by `/ms-studio`/`/ms-review`/`/ms-synthesize`, or standalone via `python3 "<plugin_dir>/shared/scripts/report_tools.py" init-run --reports-root "<manuscript_dir>/manuscript_reports" --agent "<antigravity|claude|codex>" --model "<active_model_id>" --label ms-ingest` per `report_contract.md` §1).
2. Resolve every supplied external path (files and/or directories):
   - **Single `.md` files:** Include directly.
   - **Review directories:** Select top-level review/summary and appendix `.md` files while **skipping** embedded manuscript snapshots (e.g., `snapshot/`), raw upstream subagent dumps (e.g., `agent_reports/`), shared reviewer meta-briefs/prompts (unless needed to decode ID legends), and auxiliary pilot-script/table directories (e.g., `scripts/`, `agent_scripts/`, or companion reanalysis folders) during initial intake—consulting pilot scripts/tables only on demand when verifying a specific claim.
   - **Draft-drift check:** If an external package ships a checksum manifest (e.g., `snapshot.sha256`) or records manuscript hashes, compare against the live `manuscript_sha256` immediately and report exact match vs. drift.
3. Compute deterministic provenance hashes for both manuscript files and selected external `.md` files:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" hash "<draft_path>" ["<supp_path>" ...] ["<refs_path>"]
python3 "<plugin_dir>/shared/scripts/report_tools.py" hash --external "<ext_file_1.md>" ["<ext_file_2.md>" ...]
```

### Step 2 — Sharded Extraction, Grounding & Cross-Source Consolidation
1. **Shard large packages:** Whenever total external input exceeds `~50 KB` or spans `>=2` files, shard reading across parallel read-only subagents (`TypeName: research`) by file or section so context never overflows. Each shard returns every major/moderate finding, proposed analysis, citation block, and code/tool bug with exact `<file> :: <section/ID>` provenance.
2. **Ground against live files:** Check candidate findings against live `draft.md`, `SUPPLEMENTARY*.md`, `REFERENCES*.md`, `SHELVED_RESULTS.md`, `DEFERRED_BACKLOG.md`, and cited scripts to classify each point as:
   - `VERIFIED` / `PARTIALLY_VALID` / `SIGNPOSTING_ONLY` → keep for actionable `[EXT-NN]` cards;
   - `ALREADY_ADDRESSED` / `STALE_DRAFT` / `REFUTED` / `DEFERRED` → record in the **Filtered, Already-Addressed & Disputed External Points** table with live file/line proof.
3. **Deduplicate & Cluster for Actionable Granularity:**
   - Merge overlapping findings across multiple external reviews (e.g., two reviewers flagging the same script bug or framing gap) into **one canonical `[EXT-NN]` card**, listing *all* originating sources in `- **Source:**` and noting convergence (`2/2 independent reviews`) in `Evidence & Rationale`.
   - Consolidate micro-findings (e.g., large finding registers or bulk citation tables) into coherent, synthesis-ready action clusters (typically `5–30` focused cards for comprehensive multi-review packages; `0` if every external point is already addressed/refuted), referencing exact external IDs/appendix tables inside `Action` so detail is preserved without card explosion.

### Step 3 — Emit `<run_dir>/12_external_reviews.md` (`[EXT-01]`, …)
1. Include valid YAML frontmatter per `report_contract.md` §2A with `skill: ms-ingest`, `generated_at`, `manuscript_files`/`manuscript_sha256`, `external_sources`/`external_sha256`, `target_venue`, `self_review_status`, and `recommendation_count`.
2. Structure the body cleanly:
   - **Executive Summary** (3–6 sentences: sources ingested, draft-drift status, top convergent blockers, major disagreements, and net actionable scope);
   - **External Source Manifest & Draft-Drift Check** table (`Source File | Role / Reviewer | Snapshot Match? | Scope Covered`);
   - **Cross-Review Consensus & Disagreement Matrix** *(when `>=2` external reviews are ingested)* (`Theme | Sources Agreeing | Disagreement / Nuance | Mapped Card / Resolution`);
   - **Filtered, Already-Addressed & Disputed External Points** table (`External Source & ID | External Claim | Grounding Verdict | Live Manuscript / Code Proof`);
   - **`## Recommendations`** with `[EXT-01]`, `[EXT-02]`, … cards per `report_contract.md` §2C, each including mandatory `- **Source:**` provenance (`<file> :: <section/ID>; ...`) and an explicit causality-routed **Category**:
     - Stage 1 (Science & Tool First): `tool_fix`, `compute_verification`, `new_analysis`
     - Stage 2 (Pruning): `prune_cut`
     - Stage 3 (Structure, Literature, Consistency, Figures, Rebuttal): `structure_move`, `add_citation`, `consistency_fix`, `figure_change`, `rebuttal_pushback`
     - Stage 4 (Prose): `prose_clarity`
     - Optional (`0–3` cap per `report_contract.md` §2C): `adjacent_insight`
3. **Chunk long reports:** When emitting `>10` cards (or `>10 KB`), write frontmatter, summary/consensus/filtered tables, and the first `<=8–10` cards first, then append `<=5–8` cards per turn (`write_file` with `Append: true`) to avoid output-stream EOFs.

### Step 4 — Mandatory Independent Self-Review & Validation
Invoke a **fresh read-only subagent** (`invoke_subagent`, TypeName `research` offline—or `TypeName: self` with an explicit *"Strictly read-only: do not modify any files"* prompt if running live 4-level web verification on external citation candidates) with the draft report, manuscript paths, and external source paths to verify:
1. **Live Grounding:** Every quoted manuscript/SI/script passage, line number, and metric in `[EXT-*]` cards and the Filtered table matches live files accurately (dropping or reclassifying any already-addressed or stale claim).
2. **Source Fidelity & Zero Silent Drops:** Every major external critique from the input packages appears either in a `[EXT-*]` card or in the Filtered/Disputed table, with accurate `Source:` attribution.
3. **Citation & Pilot Guardrails:** Zero unverified external citations marked ready-to-insert (must either pass 4-level check or carry `NEEDS_4_LEVEL_VERIFICATION`); zero external exploratory/pilot outputs framed as manuscript-ready without Stage 1 independent reproduction.
4. **Routing & Granularity:** Every `Category` matches its causality stage cleanly and duplicate cross-review points are properly merged.

Apply verifier edits, append `## Self-Review Audit Log`, finalize `<run_dir>/12_external_reviews.md`, and validate:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" validate "<run_dir>/12_external_reviews.md"
```
