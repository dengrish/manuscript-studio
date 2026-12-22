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

Screen first, then spend time on full competing drafts. Write `deep/theses.json`. In schema 7 each screen entry includes `claims` with the relevant IDs from the single register and a Boolean `close_call`. For a close call give the strongest `countercase`. A finalist may use only supported claims identified at screening. Exclude claims with withheld prerequisites. If the thesis repeats a registered statement, cite its own record. Check paraphrases and duplicate statements by hand. Return new evidence to the screen before promotion. Zero or one survivor is valid with reasons. Avoid polishing rejected options. Its `screen` object covers all six keys. For each, reconcile the proposals and dissent from that direction with exact evidence. Record `status` (`finalist`, `reject`, `hold` or `merge`) and `reason`. For `merge` name the surviving finalist in `into`. Reject mere restatements. Document the strongest case against excluding a rival. Keep untested hypotheses conditional. Include the corrected incumbent unless untenable. Do not invent six papers or force a winner.

The `finalists` object contains one entry per surviving key. For **each** develop the following, in comparable depth. A promise to write a section later cannot substitute for its proposed prose.

- `thesis` gives a falsifiable central claim. `claims` lists its checked IDs in `claims.json`. Map predictions, controls and admissible scope to the source records, including disconfirming results. Give consequential claims independent challenges.
- In dispatch 4 give each Wave 7 finalist a `roles` list of present hierarchy roles it uses, or `[]`. Include all corresponding `presentation.json` → `role_claims` IDs in `claims`, plus every registered assertion repeated in the thesis or abstract. A hierarchy hold excludes finalists relying on those interpretations, including copied accounts. Other finalists can remain eligible. Check paraphrases manually.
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

A strong first reading cannot clear a scientific hold. Check the selected claims and their prerequisites against the final decisions. Distinguish contested interpretations from verified contributions, especially when they share a source paragraph. Explain why any excluded thesis lost support. Check scientific distinctions such as derivative marks, factorials, per mille and inequality signs when comparing claims.

For each finalist, locate the closest earlier passage, theorem or table in the actual version inspected. Follow the [literature search protocol](literature.md) again if the scientific question changes. Explain the changed question, lead or conclusion in words. A lexical difference alone does not distinguish scientific directions. Check the original venue, readership and approved scope before autonomous work.

### Gate 1 · Commit to a direction before editing

When [autonomous research](research.md) preceded synthesis, verify its closure and present all attempts before choosing a direction. The comparison plan imports them with the original targets and excludes research participants from independent review. At Gate 2 put the sealed finding on the line immediately after its outcome marker. Quote every imported measurement from that finding. Each finalist must address withheld attempts, including those without claim links.

Get explicit approval for any pivot, split, substantial restructuring or change of audience or venue. Ask separately for experiments and any additional compute auditors and two fresh comparison readers needed if results are material. Respect rejections and the agreed budget. Do not interpret a worker count as consent. For schema 6 and later supply these additional [regression-plan](regression.md) arguments.

~~~sh
--thesis hidden --authority author --approval "Author selected the paired comparison, retaining the control." --experiment EXP-01 --tests-claim EXP-01=C1
~~~

Name the actual choice and authority. `--authority autonomous` is available only for the recommended eligible `incumbent` within the approved scope. Use `--thesis pending` with author approval to defer the choice until the agreed analysis is complete. For standalone synthesis without a completed schema 6 or later review, omit the three direction arguments and preserve the original question.

- Repeat `--experiment` for each approved ID, including verification or rescue work. Omit it for no experiments. When the register contains claims, bind each planned experiment to its direct targets using `--tests-claim EXP-01=C1,C2`, or `--tests-claim EXP-01=new` for independent work.
- Add `--optional-experiment EXP-01` alongside `--experiment EXP-01` for a genuinely optional test. Identify what the existing evidence establishes without it. A necessary check cannot become optional after results are known.
- For an approved script change needed to run an experiment, snapshot the script and include both `--companion "$script"` and `--stage1-script "$script"` in the plan with the experiment. Supported script extensions are `.py`, `.r`, `.jl`, `.sh`, `.bash`, `.ps1`, `.js`, `.ts`, `.m`, `.sql`, `.pl`, `.rb` and `.lua`, irrespective of case. Keep scripts private from blind readers. Wait for Gate 2 before changing prose, figures, bindings or builds.

### Gate 2 · Reopen the question when the evidence changes

Run `python3 shared/scripts/report_tools.py position-check --reports-dir "$run"` after Stage 1 and **before changing any manuscript input**. An approved direction without analyses needs no further record. Otherwise put one marker **before** each discrete result in `EXPERIMENT_LOG.md`, for example `<!-- result EXP-01 CONFIRMED -->` followed by `The paired analysis found 9 events.` Use unique uppercase IDs, splitting mixed findings. Record missing tests as `NOT_RUN`. Keep outcome, exact numbers, audit, tests, caveats, failures and permissions in the log. Complete the log before hashing it. Write `regression/reassessment.json` in the following form.

~~~json
{
  "log_sha256":"<SHA-256 of the completed experiment log>",
  "assessment":{"results":{"EXP-01":{
    "outcome":"CONFIRMED","effect":"unchanged","central":false,"verified":true,
    "links":{"C1":"confirms"},"finding":"The paired analysis found 9 events.",
    "quantities":[{"entity":"Paired records","comparator":"Single readings",
      "endpoint":"Detected events","value":"9","unit":"events",
      "denominator":"All eligible pairs","direction":"Count detected",
      "source":"EXP-01 paired analysis output, events column",
      "source_quote":"The paired analysis found 9 events."}],
    "auditor":"<fresh compute auditor ID>","audit":"Reproduced from paired rows.",
    "reason":"The auxiliary scale check did not change the comparison or its scope."
  }}}
}
~~~

In new comparisons, `links` maps every affected claim, including all predeclared targets, to `confirms`, `narrows`, `contradicts`, `supersedes` or `unresolved`. For an independent result use `"links": {}` and explain `independent`. Every verified outcome needs a precise `finding`. For a quantitative finding register every value, including counts and percentages, in `quantities` using the claim fields above. Inside **each quantity** include a verbatim `source_quote` under the result’s marker covering the complete ordered comparison, signs, bounds, units, scale and denominators. If the same quote occurs more than once in that passage, supply a longer unique quote or add the one-based `source_occurrence` to the quantity. If the passage includes incidental numbers, explain each exclusion in `non_result_numbers` on the result, for example a software version. Never exempt a number in the finding. Register quantities only for verified results. These quantities enter the [revision audit](regression.md) under keys such as `EXP-01.1`. A purely nonnumeric result can omit the list or use `[]`.

Resolve unrelated hypotheses as separate results. If a verified analysis confirms some linked claims and narrows or defeats others, add `confirmation_reasons` keyed by exactly the confirmed IDs, explaining the evidence for each. A partial or weakening result with predeclared targets must identify an adverse effect on at least one such target. A falsification or unrun test cannot confirm a claim. A central null or missing central check requires reassessing all planned targets.

Normally any link other than verified confirmation retires the assertion and its dependent conclusions. One narrow exception applies to a predeclared optional `NOT_RUN` with `"central": false`, `"verified": false` and `"effect": "unchanged"`. Leave links `unresolved`. Use `retention_basis` to explain the independent support for each predeclared verified claim to retain, for example `{"C1":"The original paired count was verified separately. Only the sensitivity analysis was optional."}` This supplies no new evidence. Check the returned `retired` list, including any claim that lost a prerequisite through another result. Audit paraphrases, figures, companions and new wording at release.

Record every marker. Add `permission` for any extra authorised result. `verified` means the *observed outcome* survived the audit. A verified refutation defeats the original claim. An unrun test cannot be verified and needs no auditor. Judge the joint effect as well as each result. Use `effect` of `unchanged`, `strengthens`, `weakens` or `changes`. Mark material confirmations and new discoveries explicitly. Any material effect, `FALSIFIED`, `PARTIAL_OR_NARROWED`, `UNEXPECTED`, central `NULL`, unverified central result or pending direction reopens positioning. Any adverse link that retires a claim also reopens positioning. A peripheral null or routine confirmation can leave the direction intact if no such link remains. Give reasons.

When reopened, pause the rewrite. Revisit all six lenses against the changed evidence. Add these fields **inside** `assessment`.

1. `change` explains the altered scientific claim, affected decisions and previously rejected rivals worth reconsidering. Recheck the closest prior work, controls and scope. Preserve the failed comparison even if it makes the new paper less exciting.
2. `finalists` uses the Wave 7 brief format. Here `incumbent` means the previously selected direction, corrected or narrowed where necessary. Explain its `withdrawal` if untenable. Explain `no_rival` if only one defensible direction remains. In each brief include `delta`, `evidence_check` and `addresses` listing all material result IDs. Ground `claims` in verified review claim IDs and audited new outcome IDs. Key `support` by exactly those IDs, stating what each actually supports after correction. Use an audited new outcome ID for a replacement proposition. Check the thesis and abstract against every repeated frozen claim. A new experiment ID alone cannot reinstate a withdrawn assertion. Retire contradicted claims. Never treat a failed result as proof of the old proposition.
3. `comparisons` contains two fresh blinded Wave 8 checks. Give each a distinct `agent` ID and a `focus` finding, first on scientific validity and second on novelty. Reverse the order of the finalists for the second reader. Exclude prior workers, editors, auditors and later regression readers. With insufficient evidence, authority or reader capacity, hold and explain the gap.
4. `strategy` uses the strategic decision format above, including `rival`, `rival_reason`, `test` and `risk`. Present it to the author before recording the actual `selected` key, `authority` of `author`, `approval` and `implementation`. Reconcile a departure from the recommendation. Update the authorised plan, transfer decisions, figures, methods, companion documents and claims together. Preserve sealed records. If the pivot needs unreviewed claims or moves beyond verified scope, conduct a fresh review of the affected evidence before proceeding.

### Audit inputs and renewals

New comparison plans use `approval_version: 1`. Retain the numbered approvals and `noedit-*.json` records. Historical records can document earlier decisions. Start a fresh review from verified inputs for a new assessment or renewal on an unversioned plan.

- With any tracked Stage 1 script, or a changed log after a completed result, obtain a current compute audit for **every** result that ran. Inside each such result include `"audit_inputs":{"log_sha256":"<log digest>","scripts":{"F4":"<script digest>"}}`. Use byte SHA-256 for the log and all Stage 1 scripts keyed by comparison ID. Use `{}` for no scripts. Keep the field current on later approvals. Check the values against the diagnostic. Only a future script absent at baseline may stay absent, and only if every logged experiment is optional, noncentral and `NOT_RUN`. Check `unused_scripts`.
- On renewal, changes to the log, script digests, scientific results, `change`, finalist briefs, `withdrawal` or `no_rival` require fresh independent readers for reopened comparisons. Have each attest the revised material with `packet_sha256` in their comparison, using the digest reported by validation. An author-only selection change can retain identical readings in their original seats. Keep compute auditors, comparison readers and no-edit auditors separate across the full history.
- If an approved result is removed, amended (including its claim links) or reintroduced, or if a claim regains eligibility, add `supersession` beside `assessment` in `reassessment.json`. Use the latest `preedit` digest. Explain exactly the changed IDs and restored claims, including dependants, listed in the diagnostic. Empty maps are valid when no IDs of that kind changed. Completing a previously unrun test alone needs no correction. Planned IDs remain required.

~~~json
{"supersession":{"previous":"<last preedit>","author":"<identity>","approval":"<specific decision>","results":{"EXP-01":"Corrected linkage after checking the raw paired records."},"reinstatements":{"C1":"The conflicting rows belong to a different assay."}}}
~~~

Review original and revised findings, permissions and dependent claims with the author. A matching digest binds the recorded inputs. It cannot verify that an audit ran, a person was independent or an approval was genuine.

### Before releasing the revision

Require a ready `position-check` before editing. The original plan binds the direction when there is no further work. With a reassessment, the check freezes the approved decision and linked evidence against the unedited manuscript, including the state of approved Stage 1 scripts. Preserve the numbered `position-NNNNNN.json` records in `regression/`. A changed decision or log requires fresh approval. If an analysis script changes after the check, obtain a fresh audit and update the reassessment before renewing approval. While still on the baseline, correct the record and run `position-check --reports-dir "$run" --renew-approval "Author confirmed the corrected assessment and direction."` with the real author decision and basis. If edits have begun, preserve them separately and verify the original inputs and rollback plan before any authorised restoration. Never renew against edited manuscript inputs.

New evidence after a candidate is frozen calls for a fresh review of the affected inputs. Preserve the earlier record. In each regression decision give the authorised `direction` key and `alignment` evidence for a schema 6 or later review or any later result record. Verify end-to-end execution and ask whether the old paper did anything better.
