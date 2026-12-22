# Can a reader explain the whole paper?

For schema 4 and later also follow [the contribution and opening tests](contribution.md). Record the unaided account before testing recall and identifying the advance. Every new Studio review tests the frozen main manuscript as a whole. Good prose in every section can still leave the reader unable to explain why the authors did the work, how the evidence answers the question or what follows. Judge understanding of the scientific argument. Never score word overlap, agreement with an author's preferred pitch or recall of incidental numbers.

## Before dispatch

After `review-plan` the coordinator writes a private `deep/story.json`. Give the shortest defensible answer to each question and one or more main-text block IDs from the plan. Include the pivotal comparison and the limit on the inference. If the paper leaves an answer unresolved, say so and cite the passage where the explanation is missing. Do not invent a rationale. The key is a hypothesis the final reviewers can challenge. The first dispatch digest binds it to the plan. Keep it unchanged. For schema 4 and later also prepare the private `advance.json`.

~~~json
{
  "problem":{"answer":"Can a shorter test identify the same faults?","blocks":["F1.3-3"]},
  "approach":{"answer":"Both tests ran on the same machines.","blocks":["F1.5-5"]},
  "discoveries":{"answer":"The short test missed intermittent faults.","blocks":["F1.7-7"]},
  "implications":{"answer":"A short test alone cannot rule out these faults in the tested machines.","blocks":["F1.9-9"]}
}
~~~

## What each fresh reader receives

For each `whole_read`, keep the plan, batch and receipt template private. Send only the reader-facing main manuscript in order, the target readership, necessary safety restrictions and the open-ended `whole_read.prompt`. Include main displays with captions and Methods. Strip internal notes, build instructions and reviewer comments. Supply no paths, supplement, prior turns, expectations, key, sibling work, rubric or focused questions. Keep this brief isolated even when the host reuses a context later.

1. Ask “Read the entire main paper in order. Without looking back, what would you tell a colleague about it? Use your own words. Say what you are unsure of.” Save that response verbatim as `readback.account` before sending anything else. Keep the original reply in the host transcript. Never revise it in light of follow-up answers.
2. Now send `after_account.parts`. Ask the reader to answer each question, connect the steps and identify the first difficulty, without guessing. Record their words separately in `readback.parts`, `breakdown` and `unclear`. Then use the [contribution prompts](contribution.md) for the same reader.
3. Only after saving these responses, release that worker's separate tasks, focus and allowed inputs. Record that later work as sharing context. Never count it as a second independent excerpt test.

The coordinator enforces this sequence. The receipt alone cannot establish when a reader saw each prompt. If the reader saw focused questions, the template, a specialist brief or reference answers before responding, label the explanation as prompted and record `exposure: compromised`. Older plans with the four prompts inside `whole_read` tested guided recall. Preserve completed records, and use fresh readers for a new unprompted test. Model responses test interpretation under these conditions. They do not measure human recall.

Wave 1 provides up to three whole-paper readers. With multiple seats in Wave 1, the last reader receives a separate excerpt, even when opening tests repeat. Send that reader only the assigned passage, with no path to the manuscript. A whole-paper reader who later sees the same passage cannot supply a second independent reading. If it provides only one whole-paper reader, the unused first Wave 2 worker reads before the scientific audit when at least three workers were authorised. With two workers there is one independent reader. With one the coordinator records a diagnostic reading as `compromised`. Neither budget can earn a pass. Never add workers without permission. The final adjudicators are always separate.

Add this `readback` object to each designated [worker receipt](deep_review.md). Use `exposure: blind` and `history: unseen` only for an unprimed reader. Flag early access as `compromised`. If the reader could not see the complete paper, set `complete` to false and explain why. Preserve an honest “I can't tell” in the relevant answer. List every material uncertainty in `unclear` using the four keys or `connection`. Use an empty list and an explicit “none” for no difficulty.

~~~json
{
  "account":"The authors compared fault tests on the same machines. I remember a missed fault but cannot tell when to use the short test.",
  "parts":{"problem":"Can testing be faster?","approach":"They compared both tests on each machine.","discoveries":"The short test missed intermittent faults.","implications":"I cannot tell what to do differently."},
  "breakdown":"The conclusion switches to testing speed without returning to missed faults.",
  "unclear":["implications"],
  "complete":true
}
~~~

## Adjudication and repair

During Wave 7, trace each breakdown back to its first cause. Propose a specific repair in a normal specialist card where warranted. Compare the four alternatives on how well they restore that link. Preserve contrary evidence and qualifications. An explanation may need adding, moving or simplifying.

For each Wave 8 `comprehension:<reader ID>` target, finish the other blind comparisons first. Independently check the frozen argument against its evidence, then inspect the key and the verbatim account. Assess each answer **and the connection between them**. Could a reader accurately repeat four facts yet mistake the comparison, confuse association with causation, merge different cohorts or misunderstand why one result follows from another? Give credit for any faithful paraphrase, a valid alternative interpretation or an accurate account of a null result. Never favour a confident overclaim. If the reference itself is questionable, hold the check and explain the uncertainty.

In each assessment reason, distinguish an idea in the initial account from one recovered only after prompting. Identify a material error, an unresolved point or a genuinely inapplicable question explicitly. Give the first source location and explain the consequence of a serious error in the breakdown. A brief first account need not volunteer every detail. Judge the central inference and its limits, allowing a defensible conclusion that practice should stay unchanged.

Use `clear`, `partial`, `missed`, `misread` or `overclaim` for each grade with specific reasons. Reserve adverse grades for substantive failures of comprehension. Never erase a reader's stated uncertainty. A material gap requires `hold`, the first breakdown, a concrete repair and a neutral retest. Use `pass` only when all five assessments are clear and defensible. No drops.

~~~json
{
  "verdict":"hold",
  "reason":"The comparison survives but the practical limitation is lost.",
  "assessment":{
    "problem":{"grade":"clear","reason":"The reader identified the proposed shortcut."},
    "approach":{"grade":"clear","reason":"The paired design was recovered."},
    "discoveries":{"grade":"clear","reason":"The missed fault type was named."},
    "implications":{"grade":"missed","reason":"The reader could not explain the consequence for ruling out faults."},
    "connection":{"grade":"clear","reason":"The account links the paired comparison to the missed faults."}
  },
  "breakdown":"F1.9-9 changes subject before explaining the limitation.",
  "repair":"Connect missed faults to what a negative result can exclude.",
  "retest":"What would you conclude after the shorter test?"
}
~~~

## Decision and retest

- **Fail** if any complete blind reader misses a material element or the link between them. Good section scores and majority agreement cannot overturn that result.
- **Inconclusive** if there is no such failure but fewer than two independent complete readers, any compromised or incomplete reading, or an unresolved assessment.
- **Pass** only with at least two fresh independent readings, full coverage and every target clear and verified.

Missing or malformed records stop the review. A failed or inconclusive verdict still publishes `deep/COMPREHENSION.md`, the verified recommendations and a diagnosis. Show the verdict alongside the scientific status of the proposed contribution. For example, a reader may accurately report a claimed advantage even when the validation table contradicts it. Keep the unaided account intact. Identify the conflicting evidence and withhold the unsupported conclusion. A failed or inconclusive story prevents sign-off and convergence even with zero cards. For this outcome, use `--label reviewed` if archiving is authorised. The `converged` label requires a verified pass on the current text and resolution of outstanding scientific holds. Only approved verified actions may change the manuscript. A proposed repair, a preferred outline or an old pass cannot clear a revised paper.

After any authorised change to the article, supplement or figures, repeat the same test against the revised whole paper. Freeze an updated reference before new readings, keep the readers fresh and record the version, accounts, independent assessments, outstanding gaps and verdict in the synthesis record. Preserve the original review. If the authorised budget or host cannot support the retest, report the gap. For schema 4 and later a pass additionally requires independent opening tests where applicable, the contribution and recall assessment and a verified hierarchy. Retest these alongside the complete paper. A full new review uses a new run directory. Software checks records and provenance. The host must enforce isolation and reviewers must judge meaning.
