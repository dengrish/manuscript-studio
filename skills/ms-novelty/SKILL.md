---
name: ms-novelty
description: >-
  Read-only literature search and novelty audit for Markdown scientific
  manuscripts. Searches published and preprint literature for prior art, scoops,
  and missing references, recommends verified citations, and proposes truthful
  reframing or novelty-creating analyses. Writes 01_lit_novelty.md in the
  active run folder under manuscript_reports/ after an independent 4-level
  citation self-review. Never edits manuscript files.
---

# `/ms-novelty` — Literature Grounding & Novelty Audit

Evaluate whether the manuscript's claims have been reported before, identify missing or mis-cited prior art, and recommend concrete ways to sharpen novelty through better framing or targeted new analyses. **Strictly read-only on manuscript files.**

*(Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md` so symlinks in `~/.claude/skills/` or `~/.codex/skills/` reach `<plugin_dir>/shared/...`; see `report_contract.md` §0 for Antigravity, Claude Code, and Codex tool mappings.)*

Read [report_contract.md](../../shared/references/report_contract.md) (§§0–2, §5) and [venue_guides.md](../../shared/references/venue_guides.md) before starting.

## Guardrails

1. **Read-Only on Manuscript Files:** Write ONLY `<run_dir>/01_lit_novelty.md` (plus optional `<run_dir>/skill_feedback/ms-novelty.md` per `report_contract.md` §5, where `<run_dir>` is passed by `/ms-studio`/`/ms-review` or initialized standalone via `report_tools.py init-run`). Never edit `draft.md`, `SUPPLEMENTARY*.md`, `REFERENCES*.md`, or code.
2. **Zero Hallucinated Citations (4-Level Faithfulness Gate):** Every recommended reference must be verified via live search/database lookup for: (1) existence, (2) exact authors/year/title/journal/DOI or preprint ID, (3) accessible URL/source, and (4) actual claim match in abstract or full text. Never cite a paper from memory alone.
3. **Truthful Novelty Framing Only:** Recommend stronger positioning, synthesis angles, or genuinely new analyses—never hype, priority overclaims, or suppression of closely related prior art.

## Procedure

### Step 1 — Extract Claims, Methods & Current Bibliography
1. Discover the manuscript bundle (`draft.md` or `*.template.md`, `SUPPLEMENTARY*.md`, `REFERENCES*.md`, plus root `manuscript_reports/DEFERRED_BACKLOG.md` if present so already-settled `INTENTIONALLY_DEFERRED_R1` baselines aren't re-flagged as pre-submission blockers), resolve `<run_dir>` (provided by `/ms-studio`/`/ms-review`, or standalone via `python3 "<plugin_dir>/shared/scripts/report_tools.py" init-run --reports-root "<manuscript_dir>/manuscript_reports" --agent "<antigravity|claude|codex>" --model "<active_model_id>" --label ms-novelty` per `report_contract.md` §1), and generate exact SHA-256 frontmatter hashes via `python3 "<plugin_dir>/shared/scripts/report_tools.py" hash <files...>`.
2. Extract:
   - Core thesis and headline claims (numbered `C1..Ck`);
   - Named datasets, organisms/systems, algorithms, statistical models, and benchmarks;
   - Existing reference list (flagging secondary reviews cited where primary empirical papers should be cited).

### Step 2 — Adversarial External Literature Search
For each discrete claim `C1..Ck` and core methodological component, conduct systematic external searches (`search_web` targeting PubMed, bioRxiv, arXiv, OpenAlex, Semantic Scholar, *Nature*/*Science*/*Cell*/domain journals; also leverage installed literature skills such as `bgpt-paper-search`, `literature-review`, or `citation-management` when available):
- **Prior-art & scoop search:** Actively search for papers reporting the same or overlapping biological finding, scaling law, dataset, or algorithmic idea (including 2024–2026 preprints).
- **Competing baselines:** Identify state-of-the-art methods/resources reviewers will expect cited or benchmarked against.
- **Primary-source check:** Identify foundational primary studies missing from the Introduction or Discussion (or cited only second-hand via reviews).

### Step 3 — Build the Prior-Art Overlap Matrix & Recommendations
1. Construct a **Prior-Art Overlap Matrix** in the report:
   `| Claim | Closest Prior Work (Author, Year, DOI/ID) | Overlap Level (Novel / Incremental / Previously Reported / Contradicted) | Differentiation Strategy |`
2. Draft structured Recommendation Cards (`[LIT-01]`, `[LIT-02]`, ...) per [report_contract.md](../../shared/references/report_contract.md) using categories:
   - `add_citation` — Exact insertion target, verified bibliographic entry (DOI/URL), and 1-sentence reason it is needed.
   - `replace_secondary_citation` — Swap review/secondary citation for the verified primary source.
   - `reframe` — Concrete, truthful re-anchoring of existing results to highlight what is genuinely distinct relative to closest prior work (e.g., broader scope, stronger mechanistic resolution, overturning an assumption, unifying two separate literatures).
   - `novelty_analysis` — A concrete new analysis or head-to-head comparison against prior work that would create unmistakable novelty (specifying data source, test, and falsification criterion; note potential synergy with `/ms-expand`).
   - `adjacent_insight` *(optional, 0–3 cap per `report_contract.md` §2C)* — High-leverage cross-cutting blind spot surfaced through the literature lens (e.g., recurring confounds or benchmark standards referees demanded on competing papers).

### Step 4 — Mandatory Independent Self-Review Pass
Before saving the final report, invoke a **fresh subagent instructed strictly read-only** (`invoke_subagent`, TypeName `self`, Role `Citation & Novelty Verifier`, instructing it not to modify any files—using `self` rather than `research` so it retains live web/DOI verification access) with the draft report and manuscript paths to audit every `[LIT-*]` card:
1. **4-Level Citation Verification:** Re-check every recommended DOI/arXiv/bioRxiv/PubMed ID and confirm the paper exists, metadata match, and the cited work actually supports the proposed text. Drop any unverified citation immediately.
2. **Claim Fidelity:** Verify the report did not misstate what the manuscript currently claims or miss a citation that is *already* in `REFERENCES*.md`.
3. **Anti-Hype Check:** Reject or tone down any `reframe` suggestion that overstates evidence or dismisses legitimate prior art.

Apply the verifier's drops/revisions, append `## Self-Review Audit Log`, write `<run_dir>/01_lit_novelty.md`, and validate:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" validate "<run_dir>/01_lit_novelty.md"
```
