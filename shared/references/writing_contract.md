# Unified Writing, Density & Voice Contract (`scidedense` + `/sciwrite` + `/humanizer`)

Loaded by `/ms-synthesize` (Stage 4 and zero-report polish mode) and referenced by `/ms-consistency`, `/ms-prune`, and `/ms-structure`. Unifies **lossless statistical density**, **scientific clarity (`/sciwrite`)**, and **natural scientific voice (`/humanizer`)** under strict semantic, numeric, and provenance locks.

---

## 1. Companion Skill Delegation & Built-In Fallback

1. **When `/sciwrite` and `/humanizer` are installed** (e.g., Antigravity `~/.gemini/config/plugins/sciwrite/skills/sciwrite/SKILL.md` / `~/.gemini/config/plugins/humanizer/skills/humanizer/SKILL.md`, Claude Code `~/.claude/skills/...`, or OpenAI Codex `~/.codex/skills/...`), read and apply their full checklists under the **Conflict Precedence Table** and **Semantic Locks** below.
2. **When either companion is absent**, apply the self-contained checklists in §§2–5 below directly.

---

## 2. Conflict Precedence Table (`/sciwrite` vs. `/humanizer` vs. Scientific Register)

Where guidelines pull in opposite directions, enforce these explicit resolutions:

| Dimension | Resolution | Rationale |
|---|---|---|
| **Punctuation** | Follow venue and author usage. Fix genuine ambiguity or distracting repetition. Do not normalise punctuation mechanically or change mathematical symbols, signs or ranges. | A dash, minus sign and range separator can carry different meanings. |
| **Terminology repetition ("Banana Rule")** | **`/sciwrite` Pass 4 wins:** Keep exact defined technical terms, group names, and metric names identical across Abstract, Results, Discussion, Legends, Tables, and Methods. | Synonym variation for technical concepts confuses scientific readers. |
| **Methods passive voice** | **`/sciwrite` Pass 2 exception wins:** Use active voice in Abstract/Intro/Results/Discussion where the authors acted; keep standard passive voice in Methods when journal conventions favor it. | Preserves idiomatic scientific Methods register. |
| **Substantive contrasts & domain verbs** | **Scientific register overrides `/humanizer` §1, §12, §14, §15, §18:** Keep genuine falsification contrasts (`not X, but Y` when testing rival hypotheses), non-causal verbs (`associated with`, `correlated with`), technical uses (`robust`, `key`, `gating`, `functions as`), and literal visual-cue `"highlighting"` in legends referring to shaded bands/callouts. | Prevents voice sweeps from distorting scientific precision or turning association into causation. |
| **Archival `SUPPLEMENTARY*.md` protection** | **Hard ban on stylistic `/humanizer` sweeps on archival Supplements:** Never stylistically smooth methodological/statistical Supplementary Notes or Tables (risks re-binding `*P*`-values or estimator provenance). Restrict Supplement edits to approved factual/structural updates, verbatim additive Rule-2 density offloads, mechanical UK/US spelling alignment, clarity fixes on broken prose, and table footnote/heading hygiene. | Protects complex statistical provenance in archival SI. |
| **Formatting, math & template tokens** | Preserve functional bold (`**a**,`, `**Fig. 1 \| Title.**`), math, code, template tokens, figure placeholder delimiters, panel instructions, paths and the exact `- **Draft legend:**` prefix. Keep template keys outside math, where braces may belong to TeX. Check the figure title and draft legend as reader-facing text. | Prevents formatting and build errors while keeping scientific content visible for review. |

---

## 3. Lossless Statistical Density (`scidedense` Rules 1–3)

When revising crowded Results paragraphs or applying approved de-densification edits, optimize readability **without losing verified evidence or chasing mechanical quotas**:

1. **Rule 1 — KEEP in Main Text:**
   - For empirical claims show the relevant estimate and uncertainty when available. For formal claims give the guarantee, assumptions and boundary cases.
   - Anchor sample sizes/denominators, coverage fractions (`42/60`), `"from X to Y"` baselines, and direct contrast pairs (`64.2% vs. 41.8%`) once per claim.
   - Keep adverse evidence beside any claim it limits. Include enough numbers, uncertainty and context for the reader to evaluate size and direction. Where needed show a direct comparison rather than an isolated estimate.
   - Summarise subgroup results only if a summary preserves important heterogeneity. Give exact pointers to the disaggregated evidence.
2. **Rule 2 — RELOCATE to Supplement / Display (lossless numeric de-densification):**
   - Inspect dense passages, including `nums/sent >= 2.5`, for actual reader difficulty. Use approved structural or density changes only. A flag can lead to keeping, explaining, displaying or relocating a statistic. No automatic transfer. Under `--strict-no-numeric-change` or in-place-only polish, keep numbers in place.
   - **No Telegraphic Compression:** Never delete plain-English context, intuitive definitions, narrative verbs, transitions, or topic sentences just to squeeze extra numbers under a word cap; when over budget or density-overloaded, offload secondary numbers first and preserve explanatory prose.
   - Offload secondary sensitivity grids, hyperparameter sweeps, ablation ladders, multi-condition sub-arms, ruled-out confounders, secondary subgroup splits, and stacked per-subgroup `*P*`-values (`>= 3` in one sentence) cleanly to `SUPPLEMENTARY*.md`, Main Tables, or Figure legends—**after verifying every offloaded value already appears verbatim in the cited Supplement/Display target**, or by moving secondary numbers cleanly into a **pre-edit snapshotted** `SUPPLEMENTARY*.md` via **verbatim additive entries/tables only** (preserving original archival prose and all qualifications).
   - Leave a concise Main-Text takeaway stating headline metric, primary `*P*` or range, direction, null/`NS` status, caveat, and the **exact `Supplementary Note`, `Supplementary Table`, or `Fig.` pointer holding the full breakdown**.
   - **Transfer Precision Matching:** Never paste rounded 3-decimal Main numbers into a 4-decimal Supplement equation where arithmetic stops matching; verify high-precision digits from raw outputs/`numbers.json`.
   - **Acronym Continuity:** If relocating text removes an acronym's first Main-Text expansion, move the expansion to its new earliest Main-Text appearance.
3. **Rule 3 — Human-Only Style Diagnostics (Triage Triggers, Never Mechanical Quotas):**
   - Rule-2 density thresholds and cadence flags (`% <=20w`, `<=18w` triplets, uniform 4-sentence runs) are **human-triage triggers**, never mechanical quotas.
   - Validate any density change by asking what readers can explain afterwards. Retain the original when it works better. Preserve informative parentheses, definitions, controls and transitions.

---

## 4. Core `/sciwrite` Clarity & `/humanizer` Voice Checklists

### Clarity & Precision (`/sciwrite` Passes 1–6)
- **Cut clutter:** Strip dead-weight openers (`It is worth noting that`, `Due to the fact that` -> `Because`, `In order to` -> `To`, `A number of` -> `Several`), empty openers (`There are several studies that have shown`), and redundant modifiers (`completely eliminate`).
- **Active voice & vital verbs:** Revive smothered nominalizations (`performs an analysis of` -> `analyzes`, `achieves a reduction in` -> `reduces`) while honoring the calibration lock.
- **Sentence & paragraph craft:** Fix buried predicates (>12 words between subject and main verb), split overloaded `>60w` walls, fix dangling modifiers and vague opening `This`/`These` without a noun, ensure one clear topic per paragraph with logical transitions, and maintain varied sentence length (`15–35w` natural mix; break staccato `<=18w` triplets or uniform 4-sentence runs via subordination or semicolons).
- **Terminology & acronyms:** Enforce Banana Rule; define every non-universal acronym on first use in both Abstract and Main Text; gloss specialist statistical/bioinformatics abbreviations plainly; strip leaked internal pipeline tags (`Track-B`, `exp042`, `acc_gene`) from running prose.
- **Abstract structure:** Verify the summary paragraph hits the venue's rhetorical moves (context -> gap -> main advance -> quantified core results -> implication).

### Natural Scientific Voice (`/humanizer` Core Tells)
- **Staging:** Cut empty `not X but Y` contrasts (keep only genuine scientific contrasts), one-line recap closers (`That is the real win.`), aphorisms (`at its core`, `the currency of`), staged run-ups (`Let's dive in`, `Here is what matters`), and arguing against strawman objections nobody raised.
- **Rhythm & inflation:** Break mechanical forced triads (`X, Y, and Z` padding) and repeated identical sentence openings; strip overused AI words (`delve`, `tapestry`, `pivotal`, `testament`, `underscores`, `showcases`, `meticulously`, figurative `landscape`/`vibrant`/`bolstered`), inflated significance (`marking a pivotal moment`), shallow `-ing` appendages (`highlighting the broader importance`), sales adjectives, and vague unnamed authority (`experts argue`).
- **Leftovers & framing:** Strip chatbot residue, draft-archaeology references (`our earlier pipeline`, `our honest estimate`, `added to replace`), decorative bold lists that belong in prose, and generic brochure closers (`-ing ... while guiding ...`).

---

## 5. Non-Negotiable Semantic, Calibration & Provenance Locks

Apply the eight checks below to every edit. Reassess them during `/ms-synthesize` Stage 5. Automated checks cover selected patterns. Review the rendered result as well as the source.

1. **Calibration Lock:** Never strengthen hedged/subgroup scope into exclusive scope (`strongest in X` -> `in X`), association/variance into causation (`accounts for variance` -> `drives`/`causes`), wide-CI/non-significant contrasts into equivalence (`parity`/`matched`/`identical`), correlated splits into `"independent replications"`, or model scores (`pLDDT`/`PAE`) into `"falsifying"`. Never drop polarity-inverting words (`1% ANI divergence` -> `1% ANI`).
2. **Statistical-Metric Precision:** Never conflate statistical quantities (e.g., `OR = 2.85` is `"2.85-fold higher odds"`, never `"2.85x more likely"` or `"enriched 2.85-fold"`).
3. **No Compound-Subject Provenance Re-Binding:** Never merge `A verb B (qualifier)` into `A and B ... (qualifier)` unless every trailing qualifier (`NS`, `*P*`, follow-on assay) holds for BOTH `A` and `B`.
4. **Actor-Bound Trailing Scalar & Subject Check:** In 2-entity comparisons (`A outperformed B`), an unlabeled trailing value (`at 0.664`) attaches to subject `A`; if it belongs to `B`, name `B` explicitly (`0.760 vs. 0.664`). Keep grammatical subject identical to empirical actor (`Cohort X confirmed Model Y picks`, never `Model Y confirmed`).
5. **Scope-Anchor & Rounded-Equality Lock:** Never delete bounded demonstratives (`those`, `these`, `the three`, `the tested`) turning `none of those X` into universal `no X`. Never rewrite rounded display matches (`0.6446` vs. `0.6447` -> `0.645`) as exact equality (`"had the same 0.645"`).
6. **Number and template conservation.** Preserve signed values, exponents, units including denominators, comparisons, intervals, *P*-values and complete `{{placeholder}}` tokens. Trace each occurrence to its group, comparator and source, including repeated values and all arms of a comparison. Check adjoining signs, operators, percentages and units even when the key is unchanged. For example, `P < {{limit}}` and `P > {{limit}}` can use the same binding and imply opposite conclusions. Use verified `EXPERIMENT_LOG.md` entries for new results or author-approved `CON-*` / `IC-*` reconciliations checked against primary outputs for corrections.
7. **Defect-Anchored Anti-Churn:** Leave already-clear, accurate sentences verbatim. Never perform lateral synonym swaps or mechanically homogenize natural scientific verbs (`reached`/`achieved`/`attained`, `outperformed`/`exceeded`/`surpassed`).
8. **Single Spelling Variety & Zero Advisory Leaks:** Preserve one locked UK or US spelling variety (deferring to any local `verify_*.py` lock, then dominant manuscript variety). Never write `[AUTHOR ADVISORY]`, `[TODO]`, or reviewer notes into manuscript prose.

### Checking numerical edits

- When using a registry, include it in the snapshot and pass `--numbers` for both preflight and audit. Verify the actual rendered precision and contexts independently. A visible number in link text may carry evidence. A link key, citation number or unchanged result elsewhere cannot stand in for the affected occurrence.
- In the `numeric_diff` section of `audit-diff --json`, review `meaning_checks` alongside the source diff. The document indices in `meaning_records` start at zero in `meaning_documents`. Offsets refer to normalised blocks. Check additions as well as losses. A matching inventory can hide a rotation of group labels. For revision comparisons follow [the evidence procedure](regression.md).
- For approved Rule 2 moves, verify the exact passage and pointer in the destination and preserve all Rule 1 evidence. Reconcile `vanished_dropped_tokens`, `count_reduced_dropped_tokens` and `moved_to_shelved_tokens` against actual occurrences and required [transfer receipts](placement.md). A count decrease alone cannot establish duplicate removal. Keep substantive transfers separate from polish and formatting.
