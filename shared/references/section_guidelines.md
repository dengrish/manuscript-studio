# Section-by-Section Scientific Manuscript Guidelines

Authoritative structural and presentation rubrics for `/ms-structure`, `/ms-figures`, and `/ms-synthesize` (synthesizing Mensh & Kording, Swales CARS, Gopen & Swan, Schimel, Sainani, and Rougier).

---

## 0. Vertical Story Spine & 60-Second Skim Test

Before auditing individual sections, verify that the manuscript tells **one coherent story** across all five structural layers:
- **5-Layer Spine Lock:** **Title ↔ Abstract ↔ Introduction closing paragraph ↔ Results headings + Figure titles ↔ Discussion opening paragraph** must foreground the *exact same* 2–3 headline findings in the same priority hierarchy. Flag any drift where the Introduction sets up Claim A, Results lead with Claim B, and Discussion pivots to Claim C.
- **60-Second Skim Test:** Reading *only* the Title, Abstract, Results subheadings, and Figure titles must let a busy Handling Editor reconstruct the complete arc (problem → approach → quantified discoveries → grounded significance) without logical leaps or missing links.

---

## 1. Title, Headings, Subheadings & Figure Titles

- **Manuscript Title:** Name the core discovery, method, or resource specifically within the venue's character/word cap (see `venue_guides.md`). Avoid vague filler (`"A comprehensive study of..."`, `"Novel insights into..."`), colons separating redundant halves, and unexplained acronyms.
- **Results Section Headings & Subheadings:** Write **declarative claim-based headings** that state *what was found*, not generic topic labels (`"Analysis of host range"` -> `"Receptor-binding protein divergence predicts cross-genus host range"`). Reading the Title + Results subheadings alone should trace the paper's full logical arc. Keep grammatical parallelism and respect venue character limits (e.g., `<= 60` chars for *Nature* Portfolio).
- **Figure Titles:** One concise, bold declarative sentence (`**Fig. 1 | ...**`) faithful to *all* panels in the figure and bounded by the evidence ceiling (no causal verbs for correlational panels; no degraded or truncated Extended Data titles). Separate the title cleanly from methodological panel descriptions.

---

## 2. Abstract / Summary Paragraph

- Follow the high-impact **6-move funnel** (Nature's 7-move Summary Paragraph if targeting flagship *Nature*):
  1. **Broad context** (1 sentence accessible across disciplines);
  2. **Specific context** (1–2 sentences narrowing to the exact problem);
  3. **Knowledge gap / bottleneck** (1 crisp sentence starting with `However,` or `Yet,`);
  4. **Main advance** (`Here we show/develop...`, stating exact system/cohort/method);
  5. **Core quantified findings** (2–3 sentences with primary effect sizes, key comparators, and boundary conditions—skip secondary sweeps);
  6. **Broader implication** (1 grounded sentence on what the advance enables, without brochure hype).
- Must stand completely alone: define non-universal acronyms at first use inside the Abstract (and redefine them at first use in the Main Text), avoid undefined pipeline jargon, and stay strictly within the venue word cap.

---

## 3. Introduction (Swales CARS Funnel)

Structure in **3–4 crisp paragraphs** (typically 400–700 words; unheaded immediately after the Summary in flagship *Nature*):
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
- **One Claim per Paragraph (`Context → Content → Conclusion`) & Gopen–Swan Flow:** Dedicate each paragraph to one clear claim (opening with familiar context in the **topic position**, presenting the core evidence in the middle, and placing the new finding or implication in the **stress position** at the end).
- **Explicit Inter-Section Bridges:** Connect consecutive Results subsections so each new subsection grows logically out of the question, mechanism, or boundary left open by the preceding one—avoiding a disconnected checklist of experiments.
- **Main Text vs. Supplement Triage (`scidedense`):**
  - Keep **core story findings, primary comparators, anchor denominators, and negative controls/caveats** on retained claims in Main Results.
  - Move **ablation grids, parameter sensitivity sweeps, secondary subgroup splits, and refuted tangential checks** to named `Supplementary Notes` / `Supplementary Tables` / `Extended Data Figures`—leaving a concise 1-sentence qualitative summary + exact Supplement pointer in Main Results.
  - Keep **1–2 headline takeaways per 0–3 panel subsection**; for `>=4`-panel figures, anchor one primary quantified contrast per panel and route secondary checks to Supplement.
- **Cross-Section Movement:** Reorder Results subsections whenever a different logical arc eliminates forward references or clarifies causality. Verify that every metric, cohort, and acronym is introduced before its first use.

---

## 5. Discussion

Structure as an **inverted funnel** (typically 2–5 paragraphs, 500–1,000 words depending on venue):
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
7. **Visual & Source-Data Parity:** Every plotted value, axis label, unit, spelling variety, and legend series must match the actual rendered image (or figure placeholder spec) and Source Data table 1-to-1.

---

## 7. Main & Supplementary Tables

- **Table vs. Figure vs. Prose Triage:** Use a **Main Table** for compact, exact multi-attribute lookups (cohort inventories, compact multi-baseline scorecards, structured taxonomy/feature definitions); use a **Figure** whenever distributions, scaling curves, or visual comparisons communicate the pattern faster; route dense `>6`-column or `>15`-row data dumps to `Supplementary Tables` / `Extended Data Tables`.
- **Logical Ordering & Numerical Hygiene:** Order rows by effect size, performance rank, workflow stage, or biological grouping—never arbitrary alphabetical or script-output order. Put units in column headers, use consistent significant figures per column, avoid raw internal script IDs (`exp042`), and apply bolding/highlighting symmetrically across compared rows.
- **Standalone Decoding:** Pair every table with a crisp bold title (`**Table 1 | ...**`), exact `n`/denominators, and self-contained footnotes defining every abbreviation, symbol (`*`, `†`, `—`), and statistical test.

---

## 8. Methods

- **Chronological Mirroring & Computational Biology Blueprint:** Mirror the exact order of Results subsections (with explicit cross-pointers back to `Fig. N` / Results sections), organizing long computational Methods cleanly along the standard flow: **Data & Cohort Assembly / QC → Model / Algorithm Formulation → Train/Validation/Test Splits & Leakage Controls → Baselines, Benchmarking & Ablations → Statistical Analysis & Reproducibility** (without duplicating identical boilerplate across subsections).
- Enforce **exact terminology alignment** ("Banana Rule") with Main Text and Tables.
- Report every parameter required for independent reproduction: dataset versions/accessions/download dates, exact inclusion/exclusion filters, train/validation/test split leakage guards, software/package versions, statistical model formulas, covariates, degrees of freedom, clustering/resampling scheme, multiple-testing correction, random seeds, and AI/LLM disclosure if required by venue.
- Keep `Data availability`, `Code availability`, `Reporting summary`, `Acknowledgements`, `Author contributions`, and `Competing interests` cleanly separated in Backmatter/Governance subsections.

---

## 9. Supplements (`SUPPLEMENTARY*.md`, Extended Data & Source Data)

- Open `SUPPLEMENTARY*.md` with a clean **Supplementary Guide / Table of Contents** listing every Supplementary Note, Supplementary Figure, and Supplementary Table in exact order of first citation in the Main Text.
- Every Supplementary Note/Table/Figure must be **explicitly cited** in Main Text or Methods (no orphan supplements), and every Main-Text pointer must resolve to an existing Supplementary item covering that exact comparator.
- Ensure every Supplementary Note is self-contained (explicit cohort/subset definition, full precision matching `numbers.json`, exact statistical test, and clear column headers/units in tables).
- Keep non-submitted cut results out of `SUPPLEMENTARY*.md`—route them strictly to `SHELVED_RESULTS.md`.

---

## 10. Venue Companion Frontmatter & Cover Letter Alignment

When the target venue requires companion structural pieces (`venue_guides.md` §1) or a `COVER_LETTER.md` is present, audit them against the **Vertical Story Spine** (§0) and exact venue caps:
- **Cell Press:** `Highlights` (3–4 standalone bullets, `<=85` chars each), `eTOC blurb` (`<=50`w), explicit `### Limitations of the study` subsection, and `STAR Methods` (`Resource availability` + `Key resources table` + `Quantification and statistical analysis`).
- **Science / PNAS / PLOS:** `One-sentence summary` (`<=125` chars, *Science*); `Significance Statement` (`<=120`w, *PNAS*); non-specialist `Author Summary` (150–200w, *PLOS*).
- **Cover Letter (`COVER_LETTER.md`):** Pitches the exact same headline advance and venue fit as the Title/Abstract, bounded honestly by the Results controls without overclaiming.
