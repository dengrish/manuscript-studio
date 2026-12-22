# Which scientific question should lead?

Every new Studio review challenges the choice of paper, including review-only. A different thesis changes what a reader would conclude, do or try to falsify. A different opening can still lead to the same thesis. Assess both levels. Keep the four [presentation alternatives](adjudication.md) and [contribution assessment](contribution.md) as separate tests. This procedure does not authorise experiments, disclosure or edits.

## Wave 6 · Reconstruct competing discoveries

Complete the `theses` assignments before seeing sibling findings, preferences or the provisional hierarchy. Use the existing worker budget. Have separate readers develop these cases where capacity permits. For repeated assignments, use different populations, assumptions or adversarial tests. Say when a reader covered several directions. Never count them as independent votes.

| Key | Scientific question |
|---|---|
| `incumbent` | What is the strongest defensible version of the authors’ thesis after all corrections? |
| `hidden` | Would a secondary finding, exception or null in the paper, supplement or archive change the central conclusion? |
| `principle` | Is there a more general mechanism or law? Under what conditions does it fail? |
| `application` | What can a researcher now decide or do? What benefit has actually been demonstrated? |
| `contrarian` | Does this overturn a documented assumption? Would a fair control or earlier result remove the surprise? |
| `radical` | Given only the evidence, what paper would you write from scratch? |

For `radical` supply a neutral evidence packet first. Include measurements, methods, assumptions, nulls and limitations with block IDs. Remove title, abstract, interpretations, tier cues, filename history, preferred venue pitch and earlier reviews. Capture the reconstruction before providing the manuscript for other tasks. If `clean_start` is false or masking fails, disclose exposure. Preserve the earlier opening-test isolation rules. Do not send private information to external services.

Add `hypotheses` to each Wave 6 receipt, keyed by exactly the assigned lenses. Example for one assignment only.

~~~json
{"hypotheses":{"radical":{
  "proposition":"The test distinguishes intermittent faults only when repeated.",
  "distinction":"This predicts when a single reading will fail, beyond comparing average speeds.",
  "blocks":["F1.5-5","F2.9-10"],
  "challenge":"Compare single and repeated readings with equal total observation time.",
  "status":"pursue",
  "reason":"The paired tests isolate missed events but duration remains a competing explanation.",
  "access":"evidence-only"
}}}
~~~

Use `pursue`, `reject` or `uncertain`. For `radical` declare `access` as `evidence-only` or `exposed`. Treat the Wave 6 hierarchy as a dated hypothesis. Preserve it for comparison even if later evidence changes it.

## Wave 7 · Give credible rivals a fair hearing

Screen first, then spend time on full competing drafts. Write `deep/theses.json`. In schema 7 each screen entry includes `claims` with the relevant IDs from the single register and a Boolean `close_call`. For a close call give the strongest `countercase`. A finalist may use only supported claims identified at screening. Return new evidence to the screen before promotion. Zero or one survivor is valid with reasons. Avoid polishing rejected options. Its `screen` object covers all six keys. For each, reconcile the proposals and dissent from that direction with exact evidence. Record `status` (`finalist`, `reject`, `hold` or `merge`) and `reason`. For `merge` name the surviving finalist in `into`. Reject mere restatements. Document the strongest case against excluding a rival. Keep untested hypotheses conditional. Include the corrected incumbent unless untenable. Do not invent six papers or force a winner.

The `finalists` object contains one entry per surviving key. For **each** develop the following, in comparable depth. A promise to write a section later cannot substitute for its proposed prose.

- `thesis` gives a falsifiable central claim. `claims` lists its checked IDs in `claims.json`. Map predictions, controls and admissible scope to the source records, including disconfirming results. Give consequential claims independent challenges.
- Write a full `title`, venue-length `abstract`, proposed `introduction` and `conclusion` as manuscript prose. Test whether a reader would infer a genuinely different advance.
- `prior` identifies the closest verified work, precise overlap and limits of the search. `novelty` states the residual contribution. Recheck priority for the new question, even when the incumbent passed.
- `results` and `figures` give the ordered argument and panel sequence. `placement` identifies promotions, demotions, cuts, protections and space costs across main, supplement and archive. Preserve obligatory controls. Use the ordinary transfer ledger for the recommended implementation.
- `missing` identifies missing analyses and the smallest decisive test. `falsifier` says what result would overturn the case. `objection` gives the strongest likely referee criticism and what remains unanswered.
- `audience` and `venue` describe the readers, practical consequences and possible journal fit. Keep the requested venue and cost constraints as the common comparison. A different target requires author agreement.

Use one connected brief per thesis. Reuse an already suitable abstract or opening verbatim where appropriate. Hold all options if none is supported. Preserve serious minority ideas in the screen and proposals. Use `full_rearchitecture` and related verified cards to implement a change. Flag missing verification or card coverage for focused follow-up.

## Wave 8 · Compare the science independently

Give every assigned scientific reader the same anonymous finalist briefs. In schema 7 the panel has up to two readers below 80 review workers, four at 80–179 and six from 180, capped by available Wave 8 seats. Each evaluates **all** finalists and supplies a `focus` finding on the assigned `perspective`. The ordered perspectives are scientific validity, novelty, significance, accessibility, practical utility and sceptical peer review. This uses the existing budget. Randomise the first order privately. For zero-based `order_index` i, rotate that initial order left by floor(i/2) places, then reverse for odd i. Withhold lens names, history, sponsors, author preferences and the intended winner. Supply the same scientific context and evidence. Record each reading before exposing the next. Lock neutral readings before discussing the screening reasons or other judgments. If tasks overlap, disclose the dependence and hold any compromised comparison. A single available reader cannot establish independent replication.

In each assigned check record `verdict`, `reason` and, for a pass, `blind: true`, `order` (all finalist keys decoded privately by the coordinator) and `ratings` keyed by those same finalists. Every rating contains `readback`, a Boolean `supported` and concrete evidence on each of `strength`, `originality`, `impact`, `coherence`, `accessibility`, `utility`, `memorability` and `vulnerability` to reviewer criticism. Supply `screen` assessing omitted directions after the neutral readings, `bias` explaining checks against incumbent and novelty bias, and `choice` (supported key or `hold`). For no finalists, record an empty order and ratings, audit the exclusions and hold the choice. If an excluded direction merits development, hold pending re-evaluation. A failed support check or disputed claim excludes that direction. Never average away an objection.

## Give the author a decision

After Wave 8 consult `eligible_theses` in `review-status`. Write `deep/strategy.json` with `choice` (eligible key or `hold`), `reason`, `gains`, `sacrifices`, `requires`, `dissent`, `rebuild` and `reconsider`. In schema 7 also give `rival` (the strongest different finalist key, or `none` only if no alternative exists), `rival_reason`, `test` (the decisive test or why none is warranted) and `risk` (material uncertainty). Keep these short for the author brief in `deep/SUMMARY.md`. Compare the strongest rival, disclose weak checks, resolve disagreements on evidence and explain any departure from the provisional hierarchy. In `rebuild` connect the preferred scientific direction to the best presentation, verified cards, sequence, visuals, companions and transfer plan. In `reconsider` name the observation that would change the recommendation. Include the option of retaining the paper. Present `deep/POSITIONING.md` with the choices, costs and the author decision needed. **Stop in review-only.**

For each finalist, locate the closest earlier passage, theorem or table in the actual version inspected. Follow the [literature search protocol](literature.md) again if the scientific question changes. Explain the changed question, lead or conclusion in words. A lexical difference alone does not distinguish scientific directions. Check the original venue, readership and approved scope before autonomous work.

### Gate 1 · Commit to a direction before editing

Get explicit approval for any pivot, split, substantial restructuring or change of audience or venue. Ask separately for experiments and any additional compute auditors and two fresh comparison readers needed if results are material. Respect rejections and the agreed budget. Do not interpret a worker count as consent. For schema 6 and later supply these additional [regression-plan](regression.md) arguments.

~~~sh
--thesis hidden --authority author --approval "Author selected the paired comparison, retaining the control." --experiment EXP-01 --tests-claim EXP-01=C1
~~~

Name the actual choice and authority. `autonomous` is available only for the recommended eligible `incumbent` under existing autonomy rules. `pending` allows author-approved analysis while deferring the manuscript choice. Repeat `--experiment` for each approved ID, including verification or rescue work. Omit it for no experiments. When the register contains claims, bind each planned experiment to its direct targets using `--tests-claim EXP-01=C1,C2`, or `--tests-claim EXP-01=new` for independent work. For standalone synthesis without a completed schema 6 or later review, omit the three direction arguments and preserve the original question. Use the same evidence check after any analysis.

### Gate 2 · Reopen the question when the evidence changes

Always run `python3 shared/scripts/report_tools.py position-check --reports-dir "$run"` after analyses and **before prose edits**. No additional record is needed for an approved direction with no analyses. Otherwise mark each discrete Stage 1 outcome once in `EXPERIMENT_LOG.md`, for example `<!-- result EXP-01 NULL -->`. Use unique uppercase IDs, splitting mixed findings. Record missing tests as `NOT_RUN`. Keep outcome, exact numbers, audit, tests, caveats, failures and permissions in the log. Complete the log before hashing it. Write `regression/reassessment.json` in the following form.

~~~json
{
  "log_sha256":"<SHA-256 of the completed experiment log>",
  "assessment":{"results":{"EXP-01":{
    "outcome":"CONFIRMED","effect":"unchanged","central":false,"verified":true,
    "links":{"C1":"confirms"},"finding":"Nine positive records among twenty eligible.",
    "auditor":"<fresh compute auditor ID>","audit":"Reproduced from paired rows.",
    "reason":"The auxiliary scale check did not change the comparison or its scope."
  }}}
}
~~~

For new comparisons `links` maps every affected claim, including all predeclared targets, to `confirms`, `narrows`, `contradicts`, `supersedes` or `unresolved`. For a genuinely independent result use `links: {}` and explain `independent`. Every verified outcome needs a precise `finding`. Resolve unrelated hypotheses as separate results. When a single verified analysis confirms some linked claims and narrows or defeats others, add `confirmation_reasons` keyed by exactly the confirmed IDs, explaining the evidence for each. For a partial or weakening result with predeclared targets, at least one of those targets must be adverse. A falsification or unrun test cannot confirm a claim. A central null still requires reassessing all planned targets. A falsification, narrowing, weakening, central null or missing central check must flag affected planned claims. All links except verified confirmation retire the linked assertions and every dependent conclusion. Verify the resulting `retired` list before writing. Audit paraphrases, figures, companions and new wording at release.

Record every marker. Add `permission` for any extra authorised result. `verified` means the *observed outcome* survived the audit. A verified refutation defeats the original claim. An unrun test cannot be verified and needs no auditor. Judge the joint effect as well as each result. Use `effect` of `unchanged`, `strengthens`, `weakens` or `changes`. Mark material confirmations and new discoveries explicitly. Any material effect, `FALSIFIED`, `PARTIAL_OR_NARROWED`, `UNEXPECTED`, central `NULL`, unverified central result or pending direction reopens positioning. A peripheral null or routine confirmation can leave the direction intact with reasons.

When reopened, pause the rewrite. Revisit all six lenses against the changed evidence. Add these fields **inside** `assessment`.

1. `change` explains the altered scientific claim, affected decisions and previously rejected rivals worth reconsidering. Recheck the closest prior work, controls and scope. Preserve the failed comparison even if it makes the new paper less exciting.
2. `finalists` uses the Wave 7 brief format. Here `incumbent` means the previously selected direction, corrected or narrowed where necessary. Explain its `withdrawal` if untenable. Explain `no_rival` if only one defensible direction remains. In each brief include `delta`, `evidence_check` and `addresses` listing all material result IDs. Ground `claims` in verified review claim IDs and audited new outcome IDs. Key `support` by exactly those IDs, stating what each actually supports after correction. Use an audited new outcome ID for a replacement proposition. Retire contradicted claims. Never treat a failed result as proof of the old proposition.
3. `comparisons` is an array of two fresh Wave 8 style blinded checks, each including a distinct `agent` ID. Exclude prior workers, editors, auditors and later regression readers. Reuse the comparison rubric and reverse order. With insufficient evidence, authority or reader capacity, hold and explain the gap.
4. `strategy` uses the strategic decision format above. Present it to the author before recording the actual `selected` key, `authority` of `author`, `approval` and `implementation`. Explicitly reconcile a departure from the recommendation. Update the authorised plan, transfer decisions, figures, methods, companion documents and claims together. Preserve sealed records. If the pivot needs unreviewed claims or moves beyond verified scope, conduct a fresh review of the affected evidence before proceeding.

Re-run `position-check`. Only a ready result permits moving on. The comparison gate revalidates the evidence record and detects changes after opening. New work after the candidate is frozen invalidates its comparison. Preserve that run and restart the affected review on the updated inputs. Include the authorised `direction` key and `alignment` evidence in each regression adjudication for a schema 6 or later review or any later result record. Verify end-to-end execution and ask whether the old paper did anything better.
