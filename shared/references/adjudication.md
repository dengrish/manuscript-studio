# Scientific verification and manuscript alternatives

The files below are under `deep/` for current reviews. The coordinator prepares them after independent evidence collection and before sealing Wave 7. These are review records. Never edit the manuscript to produce them. Older runs follow [migration](migration.md).

## Claim register

Write `claims.json`. Reuse every ID assigned to an earlier search. Give each additional substantive assertion a distinct ID and tie it to the frozen sources. Several claims can occupy the same paragraph. Audit coverage against the abstract, displays, conclusions, supplement and any evidence proposed for restoration. Distinguish derived, observed, exploratory and hypothetical assertions. For every claim include the population, denominator or assumptions, primary evidence, method, adverse findings, verification level, uncertainty and proposed disposition. Report common dependencies and gaps. No need to invent a control.

~~~json
{
  "claims": {
    "C1": {
      "statement":"In the paired comparison, we documented short-test misses of intermittent faults on nine of twenty eligible machines.",
      "blocks":["F1.3-3"], "tasks":["W3-0001"], "cards":["CON-01"],
      "scope":"Twenty machines had intermittent faults on the long test. Two short-test outcomes are missing.",
      "risk":"headline", "depends":[], "use":"supported",
      "quantities":[{"entity":"Full cohort","comparator":"No comparison",
        "endpoint":"Documented short-test misses","value":"9 of 20","unit":"machines",
        "denominator":"20 eligible machines including two missing short-test results",
        "direction":"Count only","source":"F2 rows 2–21"}],
      "basis":"Paired results by machine in F2 rows 2–21 confirm nine misses.",
      "verification":"Recomputed from deposited rows. No independent replication.",
      "uncertainty":"The two missing outcomes could increase the count to eleven.",
      "counterevidence":"The rate among complete pairs uses 18 as denominator.",
      "disposition":"Qualify the denominator and report missingness."
    }
  },
  "editorial":{"STR-01":"Navigation wording only. No scientific inference changes."}
}
~~~

Use this **single scientific record** in every subsequent exercise. In schema 7, `depends` lists direct claim prerequisites, never citation links or circular references. `use` is `supported` only for a proposition that can be asserted as worded. Choose `withhold` for unresolved assertions and retain corrections separately. An accurate diagnosis of a defect may pass review while the assertion remains unusable. Held premises also withhold dependent claims and edits.

For an assertion that depends on prior work, follow [the evidence rules](literature.md). Use `"literature":"priority"` for priority. A supported priority claim requires verified prior work. For a source-dependent fact use `"literature":"source"` and cite the inspected records under `source_checks.claim`. For example, a claim linked to an `add_citation` card can carry `"source_checks":{"claim":["W5-0001:1"],"LIT-01":["W5-0001:1"]}`. Link each citation or replacement to direct support for the assertion it advances. A citation card cannot be purely editorial. Withhold an unsupported assertion and omit its proposed citation. Keep unrelated advice available.

List every consequential comparison under `quantities`, using `[]` when none applies. Include the group, comparator, endpoint, exact value, unit, denominator, direction and reproducible source. Explain genuine inapplicability. Split compound assertions. Never infer scientific conservation from identical digits. Challenge omissions in the overall register check, including evidence in displays. Cite the same IDs from the [role assignments](contribution.md#wave-7-alternatives), thesis screen, briefs, four structures, abstracts and illustration. Use the same source blocks and cards for placement, including keeps. A change to a premise requires following every downstream use through the final release check.

- Risk is `headline`, `theorem`, `consequential` (including disputed issues capable of changing the conclusion) or `standard`. Use valid source blocks and sealed task IDs. A claim may have an empty `cards` list. Every draft card must be linked to relevant claims or justified as purely editorial. Map scientific transfers to claims in the source blocks. A document with no scientific assertions needs an empty claims object and a written `no_claims` explanation.
- In Wave 8, `claims` audits completeness, risk classifications and omissions including editorial exceptions. Hold that target for a material coverage failure. Each `claim:C1` and, for elevated risks when another reader is available, `challenge:C1` needs a separate primary-source check. The challenge should try to break the conclusion through a different argument or calculation. Supply `verdict`, `reason`, `source`, `test` and `result`. A pass endorses the recorded assessment, which may be a correction or a limitation. An unresolved assertion cannot support a promotion. Use hold when verification is unavailable. A held or dropped claim check withholds related changes and dependent edits even when their cards pass. Review the `withhold` list from `review-status` and dependent cards before publication. Report disagreements without voting. The helper validates the record. It cannot certify statistical correctness.

### Record how each claim is used

A link in a claim’s `cards` array normally means the recommendation relies on that claim. For a corrective edit retain the link and add a `corrections` object to the claim, for example `"corrections":{"SCR-02":"Withdraw the unsupported comparison."}`. For a mention that supplies context only, use `"context":{"STR-03":"Quote the rejected hypothesis as background only."}`. Each key must appear in `cards` and have one role. Record every replacement assertion separately. A passed diagnosis permits the specified correction or contextual mention even when the assertion has `use` set to `withhold`. A disputed review of that diagnosis still blocks the linked card. A promotion into the main text or out of the archive needs affirmative support from the source.

For each transfer in `placements.json`, link its card to every claim in every source block that it uses. Identify assertions that will stay behind with a reason, for example `"excluded_claims":{"C4":"The second estimate stays in the supplement."}`. When a scientific transfer includes a block with no linked assertion, also specify what moves, for example `"context_blocks":{"F2.5-5":"Carry the heading only."}`. A purely editorial move must meet the existing placement and editorial-exception rules. Every reviewer should compare these dispositions to the actual proposed action. For an unchanged supporting table and a new takeaway in Main, record a keep and a linked recommendation for the new prose. Reserve a transfer for a move that removes content at source. After editing, inspect all affected tiers for the promised retention, qualifications, exclusions, corrections and any new copies. No text parser can certify the intended meaning.

Record verification level and uncertainty for every assertion. Use the separate `verification` and `uncertainty` fields above or include the details in the existing evidence fields. For a proof, check the exact statement, quantifiers, assumptions, boundary cases and any gaps. Explain why measurement uncertainty does not apply when the claim is purely deductive. The final claim report separates proposed use, final eligibility, inherited holds and each reader’s original evidence.

## Four competing manuscripts

Also compare the [scientific theses](positioning.md) separately. These four versions test how to present the evidence. They do not exhaust the possible discoveries.

Prepare comparable, connected versions of the central argument with a concrete opening and a proposed sequence of sections and displays. A full rewrite is unnecessary. Use the same evidence, audience and budget rules. For each version disclose its strongest objection and any narrowing of the claim. Preserve nulls, essential caveats and methodological prerequisites. Explain what stays, moves or disappears and account for displaced material. Make each a serious contender. Test a genuine distinction even if the preferred final structure is unchanged.

| Key | Task |
|---|---|
| `original` | Retain the present narrative and address demonstrable defects. |
| `minimal` | Write the shortest scientifically complete argument. Use the same candidate and cost accounting as [SHORTER.md](placement.md#construct-a-shorter-stronger-paper). |
| `impact` | Lead with the most consequential supported discovery, including one previously outside the article if justified. |
| `clarity` | Order evidence by what readers need to know next. Spend words where comprehension improves. |

Write `architectures.json` as an object keyed by all four names. Each value has this shape.

~~~json
{
  "argument":"The comparison pairs tests on the same machines. The short test missed intermittent faults, so a negative reading alone cannot rule them out.",
  "opening":"Can a shorter test rule out intermittent faults?",
  "sequence":"Pair the tests in one diagram. Then give the nine misses and two missing outcomes in one paragraph.",
  "tradeoff":"Readers meet the question immediately but wait until the second paragraph for the count.",
  "claims":["C1"]
}
~~~

For a corrective mention only, an architecture or illustration can include `"corrections":{"C4":"Withdraw the old estimate."}`. An abstract can use `"abstract_corrections":{"problem":{"C4":"Explain why the estimate was withdrawn."}}` in `presentation.json`. Use only IDs listed for that alternative. These annotations explain reader preferences without clearing an assertion for reuse.

## Fresh comparison

Before revealing interpretations, previous decisions or specialist reports, give each assigned final reader all four passages with neutral labels in counterbalanced order. Hold the evidence and context constant. Capture each reading before showing the intended claims. Collect [section readbacks](clarity.md) and shorter-paper comparisons before revealing preferences as well. If a reader has already seen an overlapping passage, disclose it and seek an unexposed check or hold. Separate these tasks across readers within the budget where feasible. Do not call a shared-context reading independent.

For `competition` and `competition:challenge`, the coordinator maps neutral labels back to the four keys. Record `blind` and the actual `order` for each pass. Use different orders for the two readers. If they saw the same passage elsewhere first, document the overlap and hold any comparison that lacks an independent assessment. Each reader evaluates all four versions on each dimension using specific evidence. Accuracy and faithful scope are prerequisites. Do not average scores or favour the incumbent. A reader may hold or drop an unreliable comparison with a reason. A passed comparison includes all these fields.

~~~json
{
 "verdict":"pass","blind":true,"order":["clarity","original","minimal","impact"],
 "choice":"hybrid","reason":"Use the shorter lead with the original accounting for missing observations.",
 "readbacks":{
   "original":"Nine documented misses among twenty eligible. Two outcomes are missing.",
   "minimal":"Nine documented misses, with eligibility explained later.",
   "impact":"The opening implies that the observed rate applies beyond this cohort.",
   "clarity":"The flow of records explains why two counts differ."
 },
 "comparison":{
   "accuracy":"Only impact overstates the scope.",
   "novelty":"All four give a descriptive finding.",
   "logic":"Clarity establishes eligibility before counting outcomes.",
   "accessibility":"Minimal names the outcome most directly.",
   "density":"Original delays the estimate behind the missingness analysis.",
   "memorability":"The short lead makes the numerator easy to recall.",
   "venue":"A short lead leaves room for the qualification.",
   "evidence":"The source table shows two missing outcomes."
 },
 "faithful":["original","minimal","clarity"],
 "tradeoff":"State missingness earlier at the cost of a longer opening.",
 "parts":{"minimal":"Opening observation","original":"Missingness and scope"}
}
~~~

Choose a faithful candidate or a hybrid with `parts` from at least two faithful candidates. Compare the actual parts and reasons, including when both readers choose hybrids. Preserve dissent and present the strongest evidence for retaining the original. A preference has no editing authority. Use independently passed cards and explicit author decisions for implementation. See `COMPETITION.md` and `claims.md` after sign-off.

For the separate `shorter` comparison, a passing hybrid can read `{"verdict":"pass","blind":true,"order":["shorter","original"],"choice":"hybrid","parts":{"original":"Denominator and missingness","shorter":"Opening observation"},"reason":"The short lead needs an immediate qualification."}`. Report the actual order and name both retained parts. A reader who cannot assess the comparison independently should hold it. An entire assignment lost to prior exposure needs a [recusal](deep_review.md#4-independent-verdicts).

## Publication and recovery

If publication stops before `final.json`, retry `review-finish`. The pending publication record identifies generated pages. A retry preserves superseded generated pages under `.interrupted-review-*` and stops on unrecognised edits. Save and reconcile those edits separately. After sign-off, use `review-finish --check` to verify the sealed files. On earlier dispatch versions a historical result covers only the recorded digests. It cannot grant current approval. If a stricter check exposes a malformed decision, a missing source link or an unsupported promotion in a sealed record, preserve the original and start a fresh review for any new approval. Never patch the sealed evidence.
