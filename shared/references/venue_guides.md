# Target Venue Profiles, Comp-Bio Archetypes & Altitude Guide

Select the target audience, venue, article type and spelling from the brief and manuscript. Without a venue, use the relevant field and audience. Leave numerical caps off unless the author specified a limit. Verify current requirements for the actual article type before enforcing them. The table and related-venue mappings provide provisional editorial examples only. Flag conflicts with author requirements or local checks instead of silently adopting a proxy.

---

## 1. Quick-Reference Venue Matrix

### Applying verified limits

Record the source, article type, date and inclusion rules for each enforced limit. Use positive integers with `preflight` and `audit-diff`. Zero disables a cap. Keep ranges, approximate lengths and suggestions advisory. Check `word_counts` in the preflight JSON against the rendered submission.

- `--max-abstract-words` covers the recognised opening prose, including subordinate abstract sections. Check the boundary of an unheaded opening manually.
- `--max-main-words` covers recognised body prose. The count excludes recognised headings, pipe tables, legends, Methods and references. Reconcile any different venue definition separately.
- `--max-legend-words` applies per recognised main figure legend in the draft. `--max-ed-legend-words` applies per Extended Data figure legend in the draft **and** supplied `--supp` files. For placeholders, the title and draft legend count together. Inspect `legends` and `ed_legends` for missing or duplicated items. Check supplementary figure legends and table notes separately.
- Verify title, subheading, reference and display limits manually. Use `--spelling uk` or `--spelling us` for a confirmed convention. `auto` warns on detected mixtures. Document each proper-name exception passed with `--allow-spelling`.

### Illustrative profiles

| Parameter | *Nature* (Flagship) | *Nature* Sister (*Nat. Micro.*, *Nat. Genet.*) | *Nature Methods* / *Nat. Biotech.* / *Nat. Comp. Sci.* | *Nature Communications* | *Science* | *Cell* / *Cell Systems* | *PLOS Comp. Biol.* / *Genome Biol.* / *eLife* / *bioRxiv* |
|---|---|---|---|---|---|---|---|
| **Title cap** | `<= 75` chars (no punctuation/jargon) | `<= 75–90` chars | `<= 66–75` chars (signal method/resource) | `<= 15` words (~90–100 chars) | `<= 96` chars | `<= 145` chars / `<= 15` words | Descriptive, `<= 150` chars (+ `<= 50`c running title) |
| **Abstract (`--max-abstract-words`)** | ~200w referenced Summary Paragraph | `<= 150`w unreferenced | `<= 150`w unreferenced | `<= 150`w unreferenced | `<= 125`w print unreferenced | `<= 150`w unreferenced Summary | 250–300w (+ optional Author Summary) |
| **Main Body (`--max-main-words`, Intro+Res+Disc)** | ~3,000–4,000w (Intro often unheaded) | ~3,500–4,000w (Intro often unheaded) | ~3,000w | ~5,000w | ~2,500–4,500w | ~4,000–7,000w (check whether to include main legends) | ~3,500–6,000w (bioRxiv flexible) |
| **Main Subheadings** | `<= 6` total, `<= 40`c each | `<= 6–8`, `<= 60`c | `<= 6`, `<= 60`c, claim-driven | Flexible, declarative | Minimal / optional | Flexible, assertion-based | Flexible, assertion-based |
| **Main Display Items** | 4–6 Figs/Tables | 5–6 Figs/Tables | 5–6 Figs/Tables (Fig. 1 schematic/benchmark) | Up to 10 Figs/Tables | 4–6 Figs/Tables | 5–7 Figs/Tables | 4–8 Figs/Tables |
| **Secondary Compartment** | `<= 10` peer-reviewed **Extended Data** Figs/Tables + SI | `<= 10` **Extended Data** Figs/Tables + SI | `<= 10` **Extended Data** Figs/Tables + SI | **Supplementary Figures** + Tables/Notes *(NO Extended Data)* | Supplementary Materials (`Fig. S1`, `Table S1`, Text) | Supplemental Information (`Figure S1`, `Table S1`, STAR Methods) | Supporting Information (`S1 Fig`, `S1 Table`, `S1 Text`) |
| **Main / ED Legend Cap (`--max-legend-words`, `--max-ed-legend-words`)** | `<= 300`w (bold title + **a, b, c**) | `<= 300–350`w (**a, b, c**) | `<= 300–350`w (**a, b, c**) | `<= 350`w (**a, b, c**) | Concise (**A, B, C**) | Standalone (**A, B, C**) | Self-contained (**A, B, C**) |
| **Methods Placement & Cap** | Online Methods after Refs, `<= 3,000`w | Online Methods after Refs, `<= 3,000`w | Online Methods after Refs, exhaustive | After Discussion; no strict 3,000w cap | Concise in main or SI | STAR Methods (Resource Avail. + Key Resources + Stats) | After Discussion (or before Results); flexible |
| **Discussion Style** | 2–4 paras (~500–800w) | 2–4 paras (~600–900w) | 1–3 paras (~400–600w); utility + boundaries | 3–5 paras (~700–1,000w) | Brief (2–3 paras) or merged | Dedicated Discussion + `### Limitations of the study` | Dedicated Discussion (~800–1,200w) |
| **Reference Policy** | ~50 main refs; SI own bibliography; numbered | ~50–60 main refs; SI own bib; numbered | ~50–60 main refs; SI own bib; numbered | ~70 main refs; SI own bib; numbered | ~40–60 refs; numbered | Flexible; author–year or numbered | Flexible; numbered |
| **Companion Frontmatter** | Reporting Summary, Source Data | Reporting Summary, Source Data | Reporting Summary, Code/Data/Weights Avail. | Reporting Summary, Peer Review file | One-sentence summary (`<= 125`c) | Highlights (3–4 bullets `<= 85`c), eTOC blurb (`<= 50`w) | Author Summary (150–200w) |

*(Additional mappings: **Nature Machine Intelligence** -> *Nature Methods* col.; **Cell Genomics / Cell Reports** -> *Cell* col.; **PNAS** -> *Science* col. + `Significance Statement <= 120w`, ~4,000w / 6 pages; **Bioinformatics** -> *Nature Methods* altitude, Application Notes ~1,300–2,600w / Original Papers ~4,000–5,000w; **Nucleic Acids Research** -> *PLOS Comp. Biol.* col.)*

---

## 2. Match the rubric to the contribution

For mathematical and theoretical work, identify the decision or theorem, quantifiers, scope and computational model. Compare directly with the closest prior statement under the [literature protocol](literature.md). Reconstruct proofs from the statement, test boundary cases, look for counterexamples and separate existence from efficient computation. Check conventional proofs, formal verification and finite tests independently. Ask for empirical validation only when the paper makes empirical claims. For mixed papers apply the relevant criteria to each claim.

### Computational biology examples

1. **Methods / Algorithm / Software Tool** (*Nature Methods*, *Nature Biotech.*, *Bioinformatics*, *PLOS Comp. Biol.*):
   - Core pillars: crisp workflow/architecture schematic (`Fig. 1`), leakage-audited multi-baseline benchmarking, systematic ablations, calibration & out-of-distribution failure boundaries, runtime/memory/GPU scaling, a non-trivial real biological application, and candid guidance on when competitors win.
2. **Biological Discovery (Computational / Multi-Omics / Hybrid)** (*Nature*, *Science*, *Cell*, *Nat. Micro.*, *Nat. Genet.*):
   - Core pillars: novel biological mechanism or scaling law replicated across cohorts with strict confounding controls (phylogeny, batch, ascertainment bias, label circularity), primary negative controls, mechanistic/structural dissection, and external cohort or experimental validation.
3. **Resource / Atlas / Benchmark Dataset** (*Nature*, *Nature Biotech.*, *Cell*, *Nucleic Acids Res.*, *Genome Biol.*):
   - Core pillars: coverage/completeness vs. prior resources, rigorous QC and explicit sampling blind spots, discoveries unlocked only at atlas scale, and FAIR metadata/versioning/access portals.

---

## 3. Altitude Calibration & Anti-Defensive Directness

- **Flagship Broad-Audience Altitude (*Nature*, *Science*, *Cell*):** Open paragraphs with the biological principle, mechanism, or field-level bottleneck rather than implementation mechanics. Translate algorithmic or statistical design choices into the scientific question they answer; route hyperparameter grids, sensitivity sweeps, and architectural minutiae to Methods/Extended Data/Supplement.
- **Specialist / Technical Altitude (*Nature Methods*, *Nature Biotechnology*, *Nature Computational Science*, *PLOS Comp. Biol.*, *Genome Biol.*):** Keep algorithmic intuition, leakage controls, fair baseline parity, calibration/OOD boundaries, ablations, and computational scaling legible in the main narrative while applying `scidedense` rules when inline statistics crowd readability.
- **Anti-Defensive Directness:** Strip stacked defensive hedges and apologetic preambles (*"It is important to note that although our approach has inherent limitations, these findings may potentially suggest..."*) down to one clean, honest epistemic verb matching the evidence tier (*"suggests"*, *"is associated with"*, *"indicates"*). State real scope limits and negative controls plainly—never over-apologetically and never upgrading correlation to causation.
