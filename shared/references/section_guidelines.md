# Section-by-Section Scientific Manuscript Guidelines

Structural and presentation guidance for `/ms-structure`, `/ms-figures`, and `/ms-synthesize` (synthesizing Mensh & Kording, Swales CARS, Gopen & Swan, Schimel, Sainani, and Rougier).

---

Use the reader's understanding, accuracy and the article's purpose to evaluate these examples. Paragraph counts, sentence patterns and narrative templates are advisory. A different structure can work better, especially in mathematical, theoretical or non-biological papers. Use verified venue requirements and explicit author constraints.

## 0. Vertical Story Spine & 60-Second Skim Test

Before auditing individual sections, verify that the manuscript tells **one coherent story** across all five structural layers:
- **5-Layer Spine Lock:** Compare title, abstract, introduction, headings and discussion. Trace the promise to its evidence and conclusion. Flag a different population, outcome, scope or unsupported shift in emphasis. Each section can emphasise a different part of a coherent argument.
- **60-Second Skim Test:** Reading *only* the Title, Abstract, Results subheadings, and Figure titles must let a busy Handling Editor reconstruct the complete arc (problem → approach → quantified discoveries → grounded significance) without logical leaps or missing links.

---

## 1. Title, Headings, Subheadings & Figure Titles

- **Manuscript Title:** Name the core discovery, method, or resource specifically within the venue's character/word cap (see `venue_guides.md`). Avoid vague filler (`"A comprehensive study of..."`, `"Novel insights into..."`), colons separating redundant halves, and unexplained acronyms.
- **Results Section Headings & Subheadings:** Write **declarative claim-based headings** that state *what was found*, not generic topic labels (`"Analysis of host range"` -> `"Receptor-binding protein divergence predicts cross-genus host range"`). Reading the Title + Results subheadings alone should trace the paper's full logical arc. Respect any verified venue limits. Check the rendered headings and consult [the cap guidance](venue_guides.md#applying-verified-limits).
- **Figure Titles:** One concise, bold declarative sentence (`**Fig. 1 | ...**`) faithful to *all* panels in the figure and bounded by the evidence ceiling (no causal verbs for correlational panels; no degraded or truncated Extended Data titles). Separate the title cleanly from methodological panel descriptions.

---

## 2. Abstract / Summary Paragraph

- Let a reader identify what became possible, how the authors achieved it and which evidence supports it. Compare contribution-first, discovery-first and practical problem–solution openings under [the contribution protocol](contribution.md). Retain the original when it works better.
- Context, gap, approach, evidence and consequence can appear in whichever order communicates the contribution most faithfully. Use only the numbers needed to establish scope and importance. A single decisive comparison may be enough. Keep essential qualifiers. Follow verified venue requirements without inventing a sentence template or a quota of findings.
- Define non-universal acronyms in both the abstract and the body. Assess the entire rendered opening, including structured subsections, validation and limitations. A short excerpt can omit contrary evidence. If an unheaded introduction follows the abstract, confirm the boundary before applying a word cap. See [the abstract delimiter](manuscript_format.md#2-title-section-hierarchy--abstract-delimiter).

---

## 3. Introduction (Swales CARS Funnel)

Give the reader the background, gap and approach in as much space as needed.
1. **Establish the territory:** State why the biological or methodological problem matters broadly, citing primary landmark papers (not secondary reviews where primary sources exist).
2. **Narrow to the niche & tension:** Summarize what prior work achieved and pinpoint the exact conceptual, empirical, or technical gap—without turning the Introduction into a meandering literature dump.
3. **Occupy the niche ("Here we..."):** Preview the study design, core dataset/model, headline result, and main takeaway cleanly. Do not withhold the punchline like a mystery novel.

---

## 4. Results

### Archetype-Specific Narrative Spines
Match the sequence of Results subsections to the active paper archetype (`venue_guides.md` §2) rather than presenting analyses in chronological lab-notebook order:
- **Methods / Algorithm / Software Tool:** (1) Conceptual overview & intuitive workflow (`Fig. 1` — clear mental model without dumping Methods equations into Results §1) → (2) primary leakage-audited multi-baseline benchmark → (3) ablations, calibration & out-of-distribution failure boundaries → (4) non-trivial biological discovery or runtime/memory scaling case study.
- **Biological Discovery:** (1) Core empirical observation/pattern → (2) confounder & primary negative-control ruling-out → (3) mechanistic or structural dissection → (4) independent cohort, held-out clade, or experimental validation.
- **Resource / Atlas / Benchmark:** (1) Scope, scale & QC vs. prior resources → (2) coverage & explicit sampling blind spots → (3) atlas-scale biological discoveries unlocked → (4) user utility, workflows & FAIR access.

### Paragraph, Subsection & Bridge Architecture
- **Question → Approach (brief) → Quantified Finding → Control / Takeaway:** Open each subsection with the specific hypothesis or question; give just enough methodological intuition so a reader understands what was tested (push algorithmic minutiae to Methods); report the primary quantified contrast with comparator and uncertainty; close with the key control, caveat, or takeaway.
- **Paragraphs:** Give each paragraph a clear purpose. Test whether a reader can connect context, evidence and conclusion. Combine related claims or separate competing ones when comprehension improves.
- **Explicit Inter-Section Bridges:** Connect consecutive Results subsections so each new subsection grows logically out of the question, mechanism, or boundary left open by the preceding one—avoiding a disconnected checklist of experiments.
- **Main text and supplement:** Use the [writing contract](writing_contract.md) to compare a worked explanation, a table and a lossless move. Ground every major inference in its display or evidence and point to necessary details. The number of panels alone does not determine the placement.
- **Cross-Section Movement:** Reorder Results subsections whenever a different logical arc eliminates forward references or clarifies causality. Verify that every metric, cohort, and acronym is introduced before its first use.

---

## 5. Discussion

Consider moving from the main finding to broader implications.
1. **Lead with the headline advance** in paragraph 1—do *not* repeat the Results section number-for-number. Synthesize *what the findings mean together*.
2. **Situate in prior literature:** Explain specifically how your results extend, reconcile, or challenge prior studies (referencing the exact prior-art distinctions from `/ms-novelty`).
3. **Mechanistic, translational, or methodological implications:** State concrete consequences or hypotheses generated, clearly distinguishing observed results from informed speculation.
4. **Candid limitations & scope boundaries:** State real limitations plainly and matter-of-factly (anti-defensive directness—no apologetic preambles, and no burying major caveats).
5. **Focused closing:** End on a concrete next step or sharp conceptual payoff—never generic `"exciting future directions"` filler.

---

## 6. Figure Descriptions & Legends

Figure legends exist to **decode visual encodings cleanly and reproducibly**, not to duplicate Main-Text narrative or hoard secondary per-panel statistical tables:
1. **Bold declarative title** faithful to all panels and locked to the evidence ceiling.
2. **Panel-by-panel decoding** (`**a**,`, `**b**,`, ... matching venue house style): axis quantities, units, color/shape/size encodings, shaded bands, threshold lines, and callouts. Preserve literal visual-cue wording (`"highlighting"` when describing a plotted shaded band or arrow).
3. **Exact `n` and unit of replication:** Distinguish independent vs. repeated observations and distinguish `displayed` vs. `total` / `scored` counts.
4. **Dispersion & plot anatomy:** Define every center and error bar (`mean ± SD`, `SEM`, `median` and `IQR`, `95% CI`) and box/violin anatomy (center line, box bounds, whiskers, points).
5. **Statistical tests:** Exact test name, two-sided vs. one-sided specification, multiple-testing correction, and primary `*P*`-values or precision floors.
6. **Provenance & discipline:** Include `Source data` pointer (*Nature* Portfolio), scale bars for imaging, and hypothesis-generating disclaimers on structural model confidence (`pLDDT`/`PAE`/`ipTM`). Avoid 1-use acronyms inside `<300w` Main legends (keep universal acronyms like `DNA`, `CI`, `IQR`, `FDR`, `AUROC`, plotted axis labels, and terms used `>=2` times in that legend).
7. **Visual and source-data parity.** Trace plotted quantities, transformations, axis labels, units and legends to the correct data and rendered panel. For a placeholder, check the header, title, panel definitions and draft legend against the specification. Leave the visual check pending until the actual figure is available.

---

## 7. Main & Supplementary Tables

- **Table vs. Figure vs. Prose Triage:** Use a **Main Table** for compact, exact multi-attribute lookups (cohort inventories, compact multi-baseline scorecards, structured taxonomy/feature definitions); use a **Figure** whenever distributions, scaling curves, or visual comparisons communicate the pattern faster; consider Supplementary or Extended Data tables where a detailed breakdown would obscure the comparison. Keep the decisive evidence accessible.
- **Ordering and precision.** Choose an order suited to the comparison or lookup. Preserve paired rows, previously ranked data and inherited entries in blank cells. Check units, column alignment, precision and symmetric highlighting in the rendered table. Follow [the Markdown table rules](manuscript_format.md#6-tables-code-math--template-integrity).
- **Standalone Decoding:** Pair every table with a crisp bold title (`**Table 1 | ...**`), exact `n`/denominators, and self-contained footnotes defining every abbreviation, symbol (`*`, `†`, `—`), and statistical test.

---

## 8. Methods

- **Chronological Mirroring & Computational Biology Blueprint:** Mirror the exact order of Results subsections (with explicit cross-pointers back to `Fig. N` / Results sections), organizing long computational Methods cleanly along the standard flow: **Data & Cohort Assembly / QC → Model / Algorithm Formulation → Train/Validation/Test Splits & Leakage Controls → Baselines, Benchmarking & Ablations → Statistical Analysis & Reproducibility** (without duplicating identical boilerplate across subsections).
- Enforce **exact terminology alignment** ("Banana Rule") with Main Text and Tables.
- Report every parameter required for independent reproduction: dataset versions/accessions/download dates, exact inclusion/exclusion filters, train/validation/test split leakage guards, software/package versions, statistical model formulas, covariates, degrees of freedom, clustering/resampling scheme, multiple-testing correction, random seeds, and AI/LLM disclosure if required by venue.
- Keep `Data availability`, `Code availability`, `Reporting summary`, `Acknowledgements`, `Author contributions`, and `Competing interests` cleanly separated in Backmatter/Governance subsections.

---

## 9. Supplements (`SUPPLEMENTARY*.md`, Extended Data & Source Data)

- Use an explicit **Supplementary Guide / Table of Contents** where helpful. Distinguish the index from data tables. Check first-appearance order under the actual venue rules. Never sort scientific rows to make numbering sequential.
- Every Supplementary Note/Table/Figure must be **explicitly cited** in Main Text or Methods (no orphan supplements), and every Main-Text pointer must resolve to an existing Supplementary item covering that exact comparator.
- Ensure every Supplementary Note is self-contained (explicit cohort/subset definition, full precision matching `numbers.json`, exact statistical test, and clear column headers/units in tables).
- Keep non-submitted cut results out of `SUPPLEMENTARY*.md`—route them strictly to `SHELVED_RESULTS.md`.

---

## 10. Venue Companion Frontmatter & Cover Letter Alignment

When the target venue requires companion structural pieces or a `COVER_LETTER.md` is present, audit them against the **Vertical Story Spine** (§0):
- **Venue Companion Frontmatter & Required Subsections:** Verify each requirement against current instructions for the article type. The [venue examples](venue_guides.md) are provisional.
- **Cover Letter (`COVER_LETTER.md`):** Pitches the exact same headline advance and venue fit as the Title/Abstract, bounded honestly by the Results controls without overclaiming.
