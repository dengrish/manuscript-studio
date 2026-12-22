# Scientific verification and manuscript alternatives

For schema 2 and later runs use the files below, all under `deep/`. The coordinator prepares them after independent evidence collection and before sealing Wave 7. These are review records. Never edit the manuscript to produce them. Older runs follow [migration](migration.md).

## Claim register

Write `claims.json`. Give each substantive assertion an ID and tie it to the frozen sources. Several claims can occupy the same paragraph. Audit coverage against the abstract, displays, conclusions, supplement and any evidence proposed for restoration. Distinguish derived, observed, exploratory and hypothetical assertions. For every claim include the population, denominator or assumptions, primary evidence, method, adverse findings, verification level, uncertainty and proposed disposition. Report common dependencies and gaps. No need to invent a control.

~~~json
{
  "claims": {
    "C1": {
      "statement":"The observed rate was 9 of 20.",
      "blocks":["F1.3-3"], "tasks":["W3-0001"], "cards":["CON-01"],
      "scope":"Twenty eligible records. Two outcomes missing.",
      "risk":"headline", "depends":[], "use":"supported",
      "quantities":[{"entity":"Full cohort","comparator":"No comparison",
        "endpoint":"Positive observations","value":"9 of 20","unit":"records",
        "denominator":"20 eligible records including two missing",
        "direction":"Count only","source":"F2 rows 2–21"}],
      "basis":"Recount of F2 rows 2–21, nine positive. No independent replication.",
      "counterevidence":"The rate among measured records uses 18 as denominator.",
      "disposition":"Qualify the denominator and report missingness."
    }
  },
  "editorial":{"STR-01":"Navigation wording only. No scientific inference changes."}
}
~~~

Use this **single scientific record** in every subsequent exercise. In schema 7, `depends` lists direct claim prerequisites, never citation links or circular references. `use` is `supported` only for a proposition that can be asserted as worded. Choose `withhold` for unresolved assertions and retain corrections separately. An accurate diagnosis of a defect may pass review while the assertion remains unusable. Held premises also withhold dependent claims and edits.

List every consequential comparison under `quantities`, using `[]` when none applies. Include the group, comparator, endpoint, exact value, unit, denominator, direction and reproducible source. Explain genuine inapplicability. Split compound assertions. Never infer scientific conservation from identical digits. Challenge omissions in the overall register check, including evidence in displays. Cite the same IDs from the thesis screen, briefs, four structures, abstracts and illustration. Use the same source blocks and cards for placement, including keeps. A change to a premise requires following every downstream use through the final release check.

- Risk is `headline`, `theorem`, `consequential` (including disputed issues capable of changing the conclusion) or `standard`. Use valid source blocks and sealed task IDs. A claim may have an empty `cards` list. Every draft card must be linked to relevant claims or justified as purely editorial. Map scientific transfers to claims in the source blocks. A document with no scientific assertions needs an empty claims object and a written `no_claims` explanation.
- In Wave 8, `claims` audits completeness, risk classifications and omissions including editorial exceptions. Hold that target for a material coverage failure. Each `claim:C1` and, for elevated risks when another reader is available, `challenge:C1` needs a separate primary-source check. The challenge should try to break the conclusion through a different argument or calculation. Supply `verdict`, `reason`, `source`, `test` and `result`. A pass endorses the recorded assessment, which may be a correction or a limitation. An unresolved assertion cannot support a promotion. Use hold when verification is unavailable. A held or dropped claim check withholds related changes and dependent edits even when their cards pass. Review the `withhold` list from `review-status` and dependent cards before publication. Report disagreements without voting. The helper validates the record. It cannot certify statistical correctness.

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
{"argument":"Connected narrative of the discovery and its limits.", "opening":"Actual proposed opening prose.", "sequence":"Question, control, result and display order with costs.", "tradeoff":"What the reader gains and could lose.", "claims":["C1"]}
~~~

## Fresh comparison

Before revealing interpretations, previous decisions or specialist reports, give each assigned final reader all four passages with neutral labels in counterbalanced order. Hold the evidence and context constant. Capture each reading before showing the intended claims. Collect [section readbacks](clarity.md) and shorter-paper comparisons before revealing preferences as well. If a reader has already seen an overlapping passage, disclose it and seek an unexposed check or hold. Separate these tasks across readers within the budget where feasible. Do not call a shared-context reading independent.

For `competition` and `competition:challenge`, the coordinator maps neutral labels back to the four keys. Each reader evaluates all four versions on each dimension using specific evidence. Accuracy and faithful scope are prerequisites. Do not average scores or favour the incumbent. A reader may hold or drop an unreliable comparison with a reason. A passed comparison includes all these fields.

~~~json
{
 "verdict":"pass","choice":"hybrid","reason":"The evidence supports the shorter lead with the original control.",
 "readbacks":{"original":"…","minimal":"…","impact":"…","clarity":"…"},
 "comparison":{"accuracy":"…","novelty":"…","logic":"…","accessibility":"…","density":"…","memorability":"…","venue":"…","evidence":"…"},
 "faithful":["original","minimal","clarity"],
 "tradeoff":"Restore the control before the main result.",
 "parts":{"minimal":"Opening example","original":"Control and scope"}
}
~~~

Replace each ellipsis with the reader's actual judgment. Choose a faithful candidate or a hybrid with `parts` from at least two faithful candidates. Compare the reasons if readers disagree, including the shorter-only comparison. Preserve dissent and present the strongest evidence for retaining the original. A preference has no editing authority. Use independently passed cards and explicit author decisions for implementation. See `COMPETITION.md` and `claims.md` after sign-off.
