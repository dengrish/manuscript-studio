# Clarity in every section

**Maximize scientific understanding per unit of reader effort.** Make the manuscript shorter wherever possible and more explanatory wherever necessary. A reader should be able to explain what the authors did, what they learned and where their conclusion stops. Review clarity in every new run, including review-only work, all presets and papers already within their word limit.

## Define the reader and task

Use the venue's audience for the title and main argument, a reproducing scientist for Methods and Supplementary Notes, and a reader looking at each display on its own. Use [the section guidelines](section_guidelines.md) and [the writing contract](writing_contract.md) to guide judgment. Give the relevant question to the reviewer.

| Unit | What should a reader understand? |
|---|---|
| Title and headings | What changed, in which setting, with what scope? Can the headings alone tell the story? |
| Abstract | Why does the problem matter, what was unknown, what did we find and what can a reader now do? |
| Introduction | What concrete problem motivates the study? Why did previous approaches leave it open? |
| Each Results subsection | Which question, comparison, population and outcome are at issue? What did the control rule out? What motivates the next section? |
| Discussion | What does the evidence change? Which conclusions remain uncertain, and why? |
| Methods | Could a colleague reconstruct the units, inputs, exclusions, comparator, calculation and uncertainty? |
| Each figure, legend and table | Can someone decode the axes, groups, denominators, symbols, estimates and uncertainty unaided? Which comparison matters? |
| Supplement and supporting displays | Can a reader locate the evidence for a claim and find the qualifications without guessing? |

## Wave 7 · Keep or improve

Use the `sections` returned by `review-plan`. Each Wave 7 job receives its own `clarity` IDs. The coordinator compares the detected units to the actual contents before dispatch. Include nested Results sections and the supplement. In a structured abstract, check the validation and limitations in context even if they have their own section IDs. After an explicit abstract end, review unheaded introductory prose separately. Inspect panels, captions, headings in unusual formats and unheaded subsections that the scanner misses within their enclosing unit. If several distinct items share a unit, give them separate comparisons in the structure or figure report and check them in Wave 8. Record missing or inaccessible material explicitly. Never infer a clean display from its caption alone. Keep files excluded by the author out of the review.

For each unit, state the intended takeaway in one sentence. Identify the exact phrase or inference likely to slow or mislead the reader. Consider delayed definitions, an unstated baseline, unexplained units, stacked numbers, abrupt transitions, ambiguous pronouns and unwarranted causal implications. When the original is clear, keep it with evidence. Supply `takeaway`, `original`, `preserve` and `keep` explaining what the reader can already tell. Omit `obstacle` and `rewrite`. An independent reader must recover that meaning before seeing the rationale. For a revision, use the comparison below. Reuse an abstract from the opening exercise when it addresses the same difficulty.

Write the strongest concrete replacement for the bottleneck in context. Try a short example, intuitive explanation, explicit comparison, change of order or a conceptual illustration if useful. Give actual proposed wording even when suggesting a visual change. Additional words may earn their place. Keep explanations a reader needs even if the global shortening exercise would remove them. Check adjacent transitions, first uses and the relationship between the text and displays. Check navigation-only headings with the structure review. Bibliographies and production metadata receive separate citation and integrity checks. Leave citation entries, raw data and author statements intact.

The coordinator writes `deep/clarity.json` before advancing Wave 7. Use one entry per section ID. Copy a contiguous source passage into `original`, preserving the Markdown. Choose a passage with substantive reader-visible content. For example, quote `See [placements](placement.md).` in full. A link destination, an invisible reference ID or a delimiter alone gives no reading to assess. A fenced or indented code listing can supply an exact line such as `return max(xs)`. Read the listing without running it. If the text promised a minimum, refer the mismatch for scientific review. Supply the intended reader in the difficulty description when it matters. An example follows.

~~~json
{
  "F1.L12": {
    "takeaway": "The absolute difference was small despite a doubling in relative terms.",
    "obstacle": "Readers have to calculate the absolute change from two numbers in the same clause.",
    "original": "The rate doubled from 1% to 2%.",
    "rewrite": "The rate rose from 1% to 2%, an increase of one percentage point. In relative terms it doubled.",
    "preserve": "Retain both rates and distinguish percentage points from relative change."
  }
}
~~~

Do not introduce a new quantity unless it is directly derivable, verified and identified as such. Apply the numerical integrity rules to any eventual edit. If the original is scientifically questionable, refer the scientific issue for scrutiny. Keep it separate from a prose improvement. Each proposal that merits an edit also needs a corresponding recommendation card. Co-ordinate with the placement exercise so one change is counted once.

## Wave 8 · Compare independently

Use the fresh readers already budgeted in Wave 8. For a keep, present the original alone and require an independent readback, fidelity check, `choice: original` and `preserved: true` or a reasoned hold. For other `clarity:<ID>` assignments, send the original and rewrite in varied order as A and B, with identical necessary context. **Do this before sharing the intended takeaway, author's preference, analysis of the weakness or other review reports.** Have the reader state the meaning of each in their own words, what they had to infer and what they might overinterpret. Record this first reading. Then reveal the intended meaning and primary evidence. Check numbers, units, population, assumptions, uncertainty, exceptions, negative evidence and strength of inference. If the comparison was compromised, document it and hold the recommendation when independent verification is unavailable.

In the same Wave 8 receipt, use the normal `checks` object. The coordinator maps A and B back to their identities. An example follows.

~~~json
{
  "clarity:F1.L12": {
    "verdict": "pass",
    "choice": "rewrite",
    "readback": "Both versions describe a doubling. Only the longer version makes the one-point difference immediately apparent.",
    "fidelity": "The endpoints match the original. Subtracting them confirms the absolute change.",
    "preserved": true,
    "reason": "The absolute and relative changes are easy to distinguish on first reading."
  }
}
~~~

A pass records a completed comparison. Choose `original`, `rewrite` or `hybrid` and give a specific reason. For a hybrid add `hybrid` with the exact combined wording. Set `preserved` to true only when the alternative being assessed preserves scientific meaning. If it distorts the claim, set it to false, keep the original and explain the failure. Use `hold` or `drop` with a reason if no reliable choice is possible. An unreviewed hybrid cannot be applied automatically. An original can win even when the alternative is shorter.

## Report and synthesis

`review-finish` creates `deep/CLARITY.md` and links it in the summary. Highlight the three most consequential comprehension problems, or fewer if warranted. Include any case where a longer explanation won. The helper validates coverage, source excerpts, distinct alternatives, explicit choices and recorded checks. Only the reviewers can judge scientific fidelity and clarity.

This report is read-only advice. Retain the original for rejected alternatives. Reconcile conflicts with the shorter-paper exercise and with verified cards before seeking author approval. If the shorter version loses a necessary explanation, restore the explanation and update the estimated budget. After authorised revisions, reread the edited section and its neighbours in the rendered document.
