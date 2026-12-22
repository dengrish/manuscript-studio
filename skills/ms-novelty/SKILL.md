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

*(Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md`; see `report_contract.md` §0 for cross-agent tool mappings.)*

Read [the shared review and standalone procedure](../../shared/references/specialists.md) first. Use only the assigned rubric during coordinated work. Supply the closest verified alternative, the precise difference and unresolved priority for the [contribution hierarchy](../../shared/references/contribution.md) after independent searching. Keep the authors’ interpretation out of the search brief.

Read [report_contract.md](../../shared/references/report_contract.md) (§§0–2, §5) and [venue_guides.md](../../shared/references/venue_guides.md) before starting.

## Guardrails

1. **Read-Only on Manuscript Files:** Write ONLY `<run_dir>/01_lit_novelty.md` (plus optional `<run_dir>/skill_feedback/ms-novelty.md` per `report_contract.md` §5). Never edit `draft.md`, `SUPPLEMENTARY*.md`, `REFERENCES*.md`, or code.
2. **Zero Hallucinated Citations (4-Level Faithfulness Gate):** Verify each recommended reference against an authorised index or source for (1) existence, (2) exact authors/year/title/journal/DOI or preprint ID, (3) accessible URL/source, and (4) actual claim match in abstract or full text. Never cite a paper from memory alone.
3. **Truthful Novelty Framing Only:** Recommend stronger positioning, synthesis angles, or genuinely new analyses—never hype, priority overclaims, or suppression of closely related prior art.

## Procedure

### Step 1 — Extract Claims, Methods & Current Bibliography
1. In standalone work map contributions from the current manuscript and reference list before seeing previous assessments.
2. For the claim map, extract the following when the source is available.
   - Core thesis and headline claims (numbered `C1..Ck`);
   - Named datasets, organisms/systems, algorithms, statistical models, and benchmarks;
   - Existing reference list (flagging secondary reviews cited where primary empirical papers should be cited).

### Step 2 — Adversarial External Literature Search
**Use relevant installed literature-search integrations first.** Follow the [literature search protocol](../../shared/references/literature.md). Check which skills, tools and indexes are accessible before choosing queries. In life sciences, use installed PubMed/NCBI Entrez discovery, PMC article lookup and bioRxiv/medRxiv version and publication links for the tasks they support. Use subject-specific integrations in other fields. Fill coverage gaps with authorised public web searches and primary sources. Never transmit unpublished claims, manuscript text or private data.

Search public concepts for each claim and method. Record the date, integrations actually used, query families, access limits and any fallback in the report or assigned receipt. In coordinated work, reserve the claim IDs used in the public brief. Save the first account before opening the private comparison or any external review. Return `search_access` and `searches` following [the receipt schema](../../shared/references/literature.md#search-evidence-for-coordinated-reviews). Distinguish blocked access, no match within the scope, metadata only, an inspected abstract and an inspected primary passage. Check a known item or broaden the query before interpreting an empty result. If the same assignment includes external review intake, mark each search `phase: first` before intake or `phase: directed` afterwards. Keep directed citation checks separate from independent priority evidence, including when a previously informed reader checks a source. An abbreviated preview cannot verify omitted wording.

- **Equivalent results:** Search through the date of review, including foundational papers, recent preprints, competing baselines and neighbouring fields under different terminology. Trace citations backwards and forwards. For each close match record the primary passage or theorem, earliest public version containing this result, any later corrections, applicable assumptions, competing explanation and the smallest defensible difference. Distinguish priority, replication, generalisation and application. Record search coverage and unresolved sources. A search miss cannot establish priority.
- **Competing baselines:** Identify state-of-the-art methods/resources reviewers will expect cited or benchmarked against.
- **Primary-source check:** Identify foundational primary studies missing from the Introduction or Discussion (or cited only second-hand via reviews).

### Step 3 — Build the Prior-Art Overlap Matrix & Recommendations
1. Construct a **Prior-Art Overlap Matrix** in the report:
   `| Claim | Closest Prior Work (Author, Year, DOI/ID) | Overlap Level (Distinct in searched sources / Incremental / Previously Reported / Contradicted / Unresolved) | Differentiation Strategy |`
2. In coordinated work, give the coordinator the specific claim and one-based receipt references for each proposed comparison or citation. Explain unresolved coverage and any evidence that resolves it. Account for each inspected version and the effect of later corrections, even on a hold. Route new discoveries to the [final search reconciliation](../../shared/references/literature.md#later-discoveries-and-directed-checks) before closure. Report scoped negatives by claim and retain contrary findings. Keep priority open for abstract-only checks and negative searches. Explain what the closest work established, what this paper adds and how the difference changes a decision.
3. Draft structured Recommendation Cards (`[LIT-01]`, `[LIT-02]`, ...) per [report_contract.md](../../shared/references/report_contract.md) using categories:
   - `add_citation` — Exact insertion target, verified bibliographic entry (DOI/URL), and 1-sentence reason it is needed.
   - `replace_secondary_citation` — Swap review/secondary citation for the verified primary source.
   - `reframe` — Concrete, truthful re-anchoring of existing results to highlight what is genuinely distinct relative to closest prior work (e.g., broader scope, stronger mechanistic resolution, overturning an assumption, unifying two separate literatures).
   - `novelty_analysis` — A concrete new analysis or head-to-head comparison against prior work that would create unmistakable novelty (specifying data source, test, and falsification criterion; note potential synergy with `/ms-expand`).
   - `adjacent_insight` *(optional, 0–3 cap per `report_contract.md` §2C)* — High-leverage cross-cutting blind spot surfaced through the literature lens (e.g., recurring confounds or benchmark standards referees demanded on competing papers).

### Independent Self-Review checks

1. **4-Level Citation Verification:** Re-check every recommended DOI/arXiv/bioRxiv/PubMed ID and confirm the paper exists, metadata match, and the cited work actually supports the proposed text. Omit unverified citations from insertion cards. Record unresolved overlap and the evidence still needed. If no permissible route can verify a claim, keep its novelty assessment pending.
2. **Claim Fidelity:** Verify the report did not misstate what the manuscript currently claims or miss a citation that is *already* in `REFERENCES*.md`.
3. **Anti-Hype Check:** Reject or tone down any `reframe` suggestion that overstates evidence or dismisses legitimate prior art.
