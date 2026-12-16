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
| **Em dashes (`—`) & spaced en dashes (` – `)** | **`/humanizer` §8 wins:** Use **zero** em dashes or spaced en dashes in prose; replace with commas, colons, parentheses, or semicolons. Keep unspaced range/compound en dashes (`5–10`, `Mann–Whitney`), Unicode minus (`−`), and GFM table `—` N/A cells. | Overrides `/sciwrite` Pass 3's dash suggestion to eliminate a primary AI-prose marker. |
| **Terminology repetition ("Banana Rule")** | **`/sciwrite` Pass 4 wins:** Keep exact defined technical terms, group names, and metric names identical across Abstract, Results, Discussion, Legends, Tables, and Methods. | Synonym variation for technical concepts confuses scientific readers. |
| **Methods passive voice** | **`/sciwrite` Pass 2 exception wins:** Use active voice in Abstract/Intro/Results/Discussion where the authors acted; keep standard passive voice in Methods when journal conventions favor it. | Preserves idiomatic scientific Methods register. |
| **Substantive contrasts & domain verbs** | **Scientific register overrides `/humanizer` §1, §12, §14, §15, §18:** Keep genuine falsification contrasts (`not X, but Y` when testing rival hypotheses), non-causal verbs (`associated with`, `correlated with`), technical uses (`robust`, `key`, `gating`, `functions as`), and literal visual-cue `"highlighting"` in legends referring to shaded bands/callouts. | Prevents voice sweeps from distorting scientific precision or turning association into causation. |
| **Archival `SUPPLEMENTARY*.md` protection** | **Hard ban on stylistic `/humanizer` sweeps on archival Supplements:** Never stylistically smooth methodological/statistical Supplementary Notes or Tables (risks re-binding `*P*`-values or estimator provenance). Restrict Supplement edits to approved factual/structural updates, verbatim additive Rule-2 density offloads, mechanical UK/US spelling alignment, clarity fixes on broken prose, and table footnote/heading hygiene. | Protects complex statistical provenance in archival SI. |
| **Formatting, math & template tokens** | Preserve functional bold (`**a**,`, `**Fig. 1 |**`), math spans, backticked identifiers, `{{placeholder}}` tokens in `*.template.md` (keep `{{key}}` outside `$...$` math spans so `preflight --numbers` verifies them cleanly without colliding with LaTeX `\text{{...}}`), and `<!-- FIGURE-PLACEHOLDER -->` HTML delimiters, `- **Panel x:**` spec bullets, data/script paths, and the exact `- **Draft legend:**` prefix verbatim; apply Banana Rule, spelling lock, legend word caps, and prose hygiene cleanly to placeholder titles and `Draft legend` text. | Prevents formatting/build regressions while keeping placeholder legends submission-ready. |

---

## 3. Lossless Statistical Density (`scidedense` Rules 1–3)

When revising crowded Results paragraphs or applying approved de-densification edits, optimize readability **without losing verified evidence or chasing mechanical quotas**:

1. **Rule 1 — KEEP in Main Text:**
   - Primary effect size + primary `*P*`-value (or `95% CI`) per headline claim.
   - Anchor sample sizes/denominators, coverage fractions (`42/60`), `"from X to Y"` baselines, and direct contrast pairs (`64.2% vs. 41.8%`) once per claim.
   - **All falsifications, negative controls, null bounds, and caveats on retained claims:** Honoring `NO_CHERRY_PICKING` and keeping a caveat or control in Main Text requires stating the takeaway, direction, null/`NS` status, and scope boundary in plain English (with **at most 1 headline metric**, optionally paired with its primary `*P*`-value or null CI), NOT stacking secondary sub-arm CIs, cutoffs, and sensitivity `*P*`-values inline.
   - Headline range + omnibus `*P*` when summarizing `>=3` subgroup statistics, with at most one explicit Supplement pointer per de-densified paragraph.
2. **Rule 2 — RELOCATE to Supplement / Display (lossless numeric de-densification):**
   - Triggered by approved structural/density cards **or** automatically during Stage 4 whenever Main-Text numeric density is overloaded (`STYLE_DIAGNOSTICS` `nums/sent >= 2.5` [excluding citations and display pointers], or any single sentence stacks `>= 5` numbers on secondary/sub-arm stats beyond a single clean Rule-1 claim / `>= 3` secondary parenthetical stats) or incoming Stage 1 additions push Main Body over its venue word cap—**except under `--strict-no-numeric-change` / in-place-only polish**.
   - **No Telegraphic Compression:** Never delete plain-English context, intuitive definitions, narrative verbs, transitions, or topic sentences just to squeeze extra numbers under a word cap; when over budget or density-overloaded, offload secondary numbers first and preserve explanatory prose.
   - Offload secondary sensitivity grids, hyperparameter sweeps, ablation ladders, multi-condition sub-arms, ruled-out confounders, secondary subgroup splits, and stacked per-subgroup `*P*`-values (`>= 3` in one sentence) cleanly to `SUPPLEMENTARY*.md`, Main Tables, or Figure legends—**after verifying every offloaded value already appears verbatim in the cited Supplement/Display target**, or by moving secondary numbers cleanly into a **pre-edit snapshotted** `SUPPLEMENTARY*.md` via **verbatim additive entries/tables only** (preserving the archival Supplement humanizer ban—never stylistically rewriting existing archival Supplement prose—so Main Text stays readable with `audit-diff` `vanished=0`).
   - Leave a concise Main-Text takeaway stating headline metric, primary `*P*` or range, direction, null/`NS` status, caveat, and the **exact `Supplementary Note`, `Supplementary Table`, or `Fig.` pointer holding the full breakdown**.
   - **Transfer Precision Matching:** Never paste rounded 3-decimal Main numbers into a 4-decimal Supplement equation where arithmetic stops matching; verify high-precision digits from raw outputs/`numbers.json`.
   - **Acronym Continuity:** If relocating text removes an acronym's first Main-Text expansion, move the expansion to its new earliest Main-Text appearance.
3. **Rule 3 — Human-Only Style Diagnostics (Triage Triggers, Never Mechanical Quotas):**
   - Rule-2 density thresholds and cadence flags (`% <=20w`, `<=18w` triplets, uniform 4-sentence runs) are **human-triage triggers**, never mechanical quotas.
   - When triggered, de-densify via Rule 2 (offloading redundant secondary numbers to Supplement/Display) and stop as soon as a crowded paragraph reads clearly with Rule-1 evidence intact. Never chop fluid scientific prose into choppy telegraph staccato (`<=14w` stubs), and never unwrap informative parentheticals just to lower a count.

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

Every edit MUST obey all 8 locks below (checked in `/ms-synthesize` Stage 5):

1. **Calibration Lock:** Never strengthen hedged/subgroup scope into exclusive scope (`strongest in X` -> `in X`), association/variance into causation (`accounts for variance` -> `drives`/`causes`), wide-CI/non-significant contrasts into equivalence (`parity`/`matched`/`identical`), correlated splits into `"independent replications"`, or model scores (`pLDDT`/`PAE`) into `"falsifying"`. Never drop polarity-inverting words (`1% ANI divergence` -> `1% ANI`).
2. **Statistical-Metric Precision:** Never conflate statistical quantities (e.g., `OR = 2.85` is `"2.85-fold higher odds"`, never `"2.85x more likely"` or `"enriched 2.85-fold"`).
3. **No Compound-Subject Provenance Re-Binding:** Never merge `A verb B (qualifier)` into `A and B ... (qualifier)` unless every trailing qualifier (`NS`, `*P*`, follow-on assay) holds for BOTH `A` and `B`.
4. **Actor-Bound Trailing Scalar & Subject Check:** In 2-entity comparisons (`A outperformed B`), an unlabeled trailing value (`at 0.664`) attaches to subject `A`; if it belongs to `B`, name `B` explicitly (`0.760 vs. 0.664`). Keep grammatical subject identical to empirical actor (`Cohort X confirmed Model Y picks`, never `Model Y confirmed`).
5. **Scope-Anchor & Rounded-Equality Lock:** Never delete bounded demonstratives (`those`, `these`, `the three`, `the tested`) turning `none of those X` into universal `no X`. Never rewrite rounded display matches (`0.6446` vs. `0.6447` -> `0.645`) as exact equality (`"had the same 0.645"`).
6. **Number & Template Conservation:** Never alter numbers, signs, units, CIs, *P*-values, or `{{placeholder}}` tokens except via verified `EXPERIMENT_LOG.md` entries or user-approved `[CON-*]` (`IC-*`) reconciliations checked against raw outputs/`numbers.json`. Lossless `scidedense` Rule-2 offloads are permitted when every removed value remains verbatim in Supplement/Display (either already present or added via verbatim additive entries/tables in a snapshotted `SUPPLEMENTARY*.md` while preserving the archival Supplement humanizer ban; `audit-diff` `vanished=0`, with `still_present_dedup` / `count_reduced_dropped_tokens`, net-neutral transfers, or retained anchors duplicated into verbatim additive Supplement entries only; disallowed under `--strict-no-numeric-change`) with all Rule-1 evidence intact.
7. **Defect-Anchored Anti-Churn:** Leave already-clear, accurate sentences verbatim. Never perform lateral synonym swaps or mechanically homogenize natural scientific verbs (`reached`/`achieved`/`attained`, `outperformed`/`exceeded`/`surpassed`).
8. **Single Spelling Variety & Zero Advisory Leaks:** Preserve one locked UK or US spelling variety (deferring to any local `verify_*.py` lock, then dominant manuscript variety). Never write `[AUTHOR ADVISORY]`, `[TODO]`, or reviewer notes into manuscript prose.
