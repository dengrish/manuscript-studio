# Can readers identify the advance?

A reader may accurately recall the results yet miss what the authors contributed. Test both. A new measurement, a useful null, a replication, a simpler explanation or a proof can be the central advance. Never invent novelty to satisfy this protocol. The frozen manuscript receives the verdict. Proposed alternatives do not earn it a pass.

All paths below are relative to `deep/`. The coordinator keeps source keys and assignments private. Follow [the whole-paper protocol](comprehension.md) as well.

## Before dispatch

Alongside `story.json`, prepare `advance.json`. Record the most defensible account, including uncertainty, before collecting answers. Reference main-text blocks. Identify the original title and abstract with exact text, without adding cues. For Figure 1 use a frozen `--evidence` file ID with an optional verbatim caption, or `{"text":"…"}` for a complete in-text diagram or table. A caption, description or placeholder alone cannot substitute for a visual. Supply only the actual figure with its caption, never raw build notes, paths or access to the entire evidence file. For schema 5 and later copy the complete title line including its Markdown and the entire abstract body, preserving paragraph breaks and all display equations, including opening or closing delimiters. Keep adjacent captions distinct. A confirmed range cannot cut a display in half or leave a displayed equation out of a detected abstract. For nonstandard layouts or inline visuals give a one-based inclusive `lines` pair and a `confirmed` explanation of how you verified that this is the complete unit. Use separate, non-overlapping ranges. A rendered figure must be a frozen visual file. Confirm its identity and page manually. Supply a caption from the main file with its own range when needed. The examples below are fictional.

~~~json
{
  "reference":{
    "advance":"A paired test separates speed gains from failures to detect intermittent faults.",
    "enables":"Operators can identify which faults need a longer check.",
    "prior":"Earlier comparisons pooled all faults. Priority still needs verification.",
    "roles":"The paired comparison is the method. The missed faults demonstrate its use.",
    "loss":"A faster procedure could be adopted without testing the exception."
  },
  "blocks":["F1.3-3","F1.5-5"],
  "title":{"text":"# Testing shortcuts for intermittent faults"},
  "abstract":{"text":"On the same machines, a faster test missed intermittent faults."},
  "figure":{"source":"F3","caption":"Figure 1. Paired checks on the same machine.","lines":[18,18],"confirmed":"Complete legend under the first plotted figure."}
}
~~~

For unavailable inputs replace the corresponding object with `{"unavailable":"reason"}`. Only for a paper deliberately without a figure use `{"absent":"reason"}`. Still assess the case for adding one. When the draft lacks an abstract, draft the alternatives and disclose the missing original.

## Independent first impressions

Use `opening_read` and `whole_read` in the coordinator's schedule. A reader gets one exposure level. Give each a fresh context, no earlier turns, only the material listed and the neutral questions. Withhold all specialist work, examples, comparison labels, reference answers and other readers' views until the response is locked. Later work on the same seat shares context. Do not recruit extra people. Eight workers suffice to schedule every level. Smaller budgets run with explicit gaps. Missing coverage cannot earn a pass.

| Stage | Supply only | Ask in the reader's own words |
|---|---|---|
| `title` | Title | What is the subject? What does the paper promise? |
| `abstract` | Title and abstract | What problem does the paper address? What exactly did the authors contribute? Why does it matter? |
| `figure` | Title, abstract and first figure with caption | How does the mechanism work? How does this figure connect to the paper's promise? |
| Whole paper | Complete main manuscript | Collect the [connected account](comprehension.md) first. Then test recall and the contribution. |

Add `opening` to the assigned opening receipt, using the exact answer names in `opening_read.questions`. Record early exposure honestly. A fresh reader may record `history: after-lock` in Waves 6 or 7 only if the opening account and independent task response were locked before consulting history. A reader who cannot tell should say so in the answer and list that key in `unclear`. Failure to understand an available passage is a complete reading. Reserve `complete:false` for incomplete access. If material is absent, skip that exposure, state the reason in each answer and record the coverage gap. Never simulate a reading.

~~~json
{"stage":"abstract","complete":true,"answers":{"problem":"Can testing be faster?","advance":"I only know that one test failed.","significance":"A shortcut may be risky."},"unclear":["advance"],"breakdown":"The abstract gives a result without explaining how it was obtained."}
~~~

For `whole_read` jobs, first save the open-ended account, then collect the four `after_account.parts` answers as described in [comprehension](comprehension.md). Only then send `after_account.recall`. Without looking back, finish “This paper introduces…”, “The surprising thing is…”, “This matters because…” and “In my own research, I would now…”. Then send `after_account.questions`. Ask for the main advance, what became possible, the closest difference, which findings establish versus illustrate the advance and what would be lost without the paper. Do not prompt with an example or supply the name of a rival. Record `contribution` alongside `readback`.

~~~json
{
  "advance":"The paired comparison exposes faults hidden in averages.",
  "enables":"We can decide when to keep the long test.",
  "prior":"Earlier reports combined fault types.",
  "roles":"Pairing is the approach, missed intermittent faults the example.",
  "loss":"We would lack this comparison under matched conditions.",
  "recall":{"introduces":"a paired check","surprise":"a rare fault is missed","matters":"a fast negative can mislead","use":"compare by fault type"},
  "unclear":[]
}
~~~

Use `memory` in `unclear` for a material recall gap. Neither surprise nor personal adoption is compulsory. An accurate reason for taking no action is a valid answer. These are prompted follow-ups. Judge what the reader could infer from the paper. Do not infer long-term retention or test outside knowledge of the literature.

## Before structural proposals

For new runs preserve [rival scientific hypotheses](positioning.md) through Wave 8. This hierarchy freezes a provisional interpretation and can be superseded with reasons. At the end of Wave 6, reconcile the private hypothesis with the evidence in `hierarchy.json`. Give each role a concrete account, frozen block IDs and a placement rationale. Distinguish the primary contribution from enabling work, empirical findings, demonstrations, applications and supporting evidence. Roles can share evidence. Use `{"absent":"reason"}` wherever a role does not fit. If no central contribution is defensible, state that explicitly and hold the hierarchy. Cite the closest verified alternative or explain the limits of the search. Record any correction to the initial interpretation. Do not force agreement with it.

Cite at least one Wave 5 assignment that performed the literature search (`ms-novelty`). Follow the [literature search guidance](literature.md) to use installed integrations. Identify the question, nearest result, version and source location in the receipt. Additional Wave 5 `ms-peer-review` comparisons may support the assessment. Ingesting external suggestions alone cannot establish priority. A combined seat must save its literature check before opening those suggestions. Exclude compromised checks. If no eligible search is available, set `checks` to an empty list and supply a nonempty `prior_gap` explaining why. A declared gap requires a Wave 8 hold on the hierarchy.

~~~json
{
  "roles":{
    "central":{"account":"Identify missed fault types under matched conditions.","blocks":["F1.3-3"],"placement":"State the advance in the abstract."},
    "enabling":{"account":"Paired tests.","blocks":["F1.5-5"],"placement":"Explain pairing before the comparison."},
    "empirical":{"account":"Intermittent failures escaped.","blocks":["F1.7-7"],"placement":"Retain the exception."},
    "demonstration":{"absent":"No separate demonstration."},
    "application":{"absent":"No deployment study."},
    "supporting":{"absent":"No further analyses."}
  },
  "closest":"The earlier pooled comparison identified in the literature audit.",
  "difference":"This analysis separates fault types. Pairing itself is established.",
  "checks":["W5-0001"],"revision":"Narrow the novelty claim to the diagnostic comparison."
}
~~~

## Wave 7 alternatives

Use the hierarchy to guide [placement](placement.md), [competing arguments](adjudication.md) and `presentation.json`. In schema 7 map each version to its source claims under `abstract_claims`. Give three genuinely different, complete, venue-appropriate abstracts using the same evidence. Lead with the intellectual contribution, the strongest discovery, or the practical problem and solution. The frozen original competes too. Check length and mandatory structure under the actual venue rules. Never fill a numerical quota. Show the most informative example and the limitation that changes its interpretation. Mere changes of emphasis or punctuation cannot distinguish the versions. Reviewers should identify the changed lead or conclusion in their comparison and check meaningful differences in signs, quantities and case-sensitive identifiers.

For each proposed abstract, keep every referenced claim in its list. Where a claim is quoted solely to correct or withdraw it, record a reason under `abstract_corrections` keyed first by version and then by that claim ID. For an illustration use `illustration.corrections` keyed by claim ID. For example, `"abstract_corrections":{"discovery":{"C1":"Withdraws the unsupported extrapolation."}}`. Omit these optional maps when all references are affirmative. Check each exception against the actual wording. A corrective reference cannot support a positive assertion.

Consider an intuitive worked example against the existing figure, another data panel or prose alone. Specify what varies and stays fixed, verify the logic and arithmetic, label constructed examples, and explain what they cannot establish. For a method, prioritise a mechanism the reader can follow before technical notation. Recommend `keep`, `add`, `replace` or `omit` with reasons. A paper without figures can add or omit. Reference valid Wave 7 claim IDs, allowing an empty list only for a documented no-claims case. This is a design exercise. Rendering and edits require separate authority.

~~~json
{
  "budget":"Illustrative 60-word cap. All three are within it.",
  "abstract_claims":{"contribution":["C1"],"discovery":["C1"],"problem":["C1"]},
  "abstracts":{
    "contribution":"We compare fault tests by pairing readings on each machine and distinguishing fault types. The faster test missed intermittent failures. Its negative result therefore cannot exclude these faults in the tested machines.",
    "discovery":"Intermittent faults escaped a faster test. Comparing both tests on the same machines by fault type revealed the exception. A short test alone cannot rule out these failures.",
    "problem":"Can a faster test replace the usual procedure? We compared both tests on the same machines for each fault type. The short test missed intermittent faults, limiting its use as a replacement."
  },
  "illustration":{"current":"Pooled rates hide the exception.","example":"Pair a long and short reading on a single machine with an intermittent fault.","mechanism":"The machine stays fixed and the test changes.","alternative":"A pooled bar chart conveys speed alone.","comparison":"The pair clarifies the exception in less space.","limits":"A constructed example cannot estimate prevalence.","decision":"replace","claims":["C1"]}
}
~~~

## Wave 8 and handover

For `abstracts` and, when assigned, `abstracts:challenge`, read the full versions **first** under neutral labels in different orders. Keep title, readership and budget constant. Collect takeaways before revealing claims or evidence. Map labels back only after locking these accounts. As with other comparisons, disclose overlap. Hold a comparison that cannot be assessed independently. The following is one complete check.

~~~json
{
  "verdict":"pass","order":["problem","original","contribution","discovery"],
  "readings":{
    "problem":{"takeaway":"When replacement fails.","clarity":"The question is direct.","fidelity":"Scope is accurate.","faithful":true},
    "original":{"takeaway":"The shortcut missed a fault.","clarity":"The method is obscure.","fidelity":"The observation holds.","faithful":true},
    "contribution":{"takeaway":"A paired comparison separates failures.","clarity":"The approach is clear.","fidelity":"The paired design is supported.","faithful":true},
    "discovery":{"takeaway":"The unexpected exception.","clarity":"Easy to remember.","fidelity":"No generalisation beyond this test.","faithful":true}
  },
  "choice":"contribution","reason":"It states what was added.","tradeoff":"The exception arrives later."
}
~~~

Omit `original` only when unavailable. Never endorse an inaccurate version. For `hold` preserve the readings and trade-off but omit `choice`. Report disagreement only between different choices on passed comparisons. Keep holds and recusals visible separately. `CONTRIBUTION.md` preserves reader choices and flags reliance on withheld claims, including failed prerequisites. A preference cannot clear those claims or authorise changes. Check the original abstract separately against the evidence if considering reuse.

After all neutral readings, assess the assigned targets with `verdict` and `reason`. For `advance:<ID>` assess the five answers and `memory`. For `opening:<ID>` assess the exact questions for that stage. Use the [same grades and repair fields](comprehension.md) as for whole-paper readings. Assess the meaning in context. A reader who remembers a number but misses the intellectual advance has a material gap. A misleading promise, missed mechanism or unsupported claim is equally important. A title need not explain the entire method. Diagnose whether a difficulty first appears or disappears as context changes.

For `hierarchy` supply `evidence`, `priority`, `comparison` across the four reading levels and `placement`. Audit the original interpretation against primary evidence and the closest prior work. For `illustration` supply `mechanism`, `fidelity` and `comparison` to the strongest alternative. Use `pass` or `hold`. A good diagnosis can recommend changing the text. Keep unresolved issues visible.

Report the overall verdict and the distinct opening, whole-paper and contribution results. A complete unprimed reader's material misunderstanding fails the story. Missing or compromised required coverage or a disputed hierarchy precludes a pass. An absent-by-design figure is exempt from the opening test only. Report candidate preferences and illustration judgments separately from the original's verdict. Link `CONTRIBUTION.md` and `COMPREHENSION.md`. On revision repeat the blind tests on the revised text with fresh readers, under the authorised budget. Withhold sign-off if a retest is unavailable.
