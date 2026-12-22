# Did the revision improve the paper?

Use this comparison for **every new draft produced by synthesis**, including polish and figure-only changes. Review-only, rejected edits, unchanged manuscript packages and standalone utilities do not create a comparative verdict. Keep the eight-wave review and the new evidence separate. Comparing proposed outlines during review cannot tell us whether the actual revision works.

## Before editing

Agree the comparison workforce separately at Gate 1. Accept an explicit `--regression-workers N` on the studio or synthesis request. Offer these starting points and let the author adjust them. The host supplies real identities, limits concurrent work, keeps inputs private and records actual effort. Reserve at least three new readers for the three jobs below. Six allow both exposure directions within each role. Include the separate auditor, opening and whole-paper retest costs and possible repair rechecks in the estimate. Approval of a review alone authorises none of this work.

| Review workers | Suggested additional comparison readers |
|---:|---:|
| 20 | 8 |
| 100 | 20 |
| 200 | 30 |
| 300 | 40 |
| 500 | 60 |

If the author gives a hard overall cap, fit the plan within it by agreement. If independent coverage cannot be supplied, disclose the gap and stop before editing. Never simulate readers. Respect locks and source exclusions.

Use one `init-run` folder per revision, with the Gate 1 snapshot of every comparison input, including unchanged supplements and figures. Work on the exact reviewed paths. When preserving an older version in place, start review on an author-approved byte-identical working copy. For legacy reports in a flat directory, use a fresh named run for the comparison, link it in the legacy log and require its check before archiving the legacy reports.

### What the auditor and readers receive

Keep the tracking list and the blind reading assignments separate. Snapshot every original and planned input, even a file due for withdrawal. A companion-only change triggers comparison. New schema 2 plans use `approval_version: 1`. An approved withdrawal, replacement or reordered first figure can change the reader’s version even when no file bytes change. Editing only a retired image cannot justify a repair round. All tracked files remain subject to drift checks.

| Input | How to declare it on `regression-plan` | Who sees it |
|---|---|---|
| Manuscript and supplements | `--draft` and repeated `--supp` | Readers see the assigned text or the corresponding render. |
| Rendered visuals | Repeat `--figure` | Readers see each version’s active visuals within their assignments. |
| Template values, scripts and audit files | Repeat `--companion`, including `numbers.json` for templates | Keep private. Supply both versions to the independent auditor. |
| Compiled Markdown for a `*.template.md` main text or supplement | Include the compiled file with `--companion` | A verified matching render replaces the raw template in reading assignments. |
| PDF or DOCX deliverable for blind reading | Use `--reader-companion` instead of `--companion` | Readers see the assigned deliverable. The auditor also checks it. |

Check renders against the corresponding template and values for **both** versions. The Markdown check covers exact interpolation of supported scalar bindings. For a build that cannot be matched this way, include the reader-facing PDF or DOCX and verify the rendering manually. A tracked sibling `paper.md` for `paper.template.md` must match, even alongside a PDF. Give a custom audit-only build a distinct filename. Never send bindings or raw templates to readers.

In the final decision, map every ID in `evidence.companions` under `companions` to `comparison` and `evidence` explaining how you checked both versions. Check every tracked file for unexpected changes. A verified transfer archive may grow beyond its approved prefix after sign-off. The software cannot infer omitted files, run the build or verify the scientific meaning of a changed value.

From the plugin directory, with shell variables set to the agreed paths and IDs, run the following **before editing**.

~~~bash
python3 shared/scripts/report_tools.py regression-plan --reports-dir "$run" \
  --before "$backup" --draft "$main" --supp "$supp" --figure "$figure" \
  --workers "$panel" --editor "$editor"
~~~

For schema 6 and later append the [approved scientific direction and any planned experiments](positioning.md) to the command above. Run `position-check` after Stage 1 and before editing, even if no experiment ran. Only approved Stage 1 scripts declared in advance may change before this check. Reserve fresh comparison readers for material new findings separately from this panel.

Include all relevant supplements and figures. If `deep/advance.json` identifies a rendered `figure.source`, include that exact path with `--figure` even for replacement or withdrawal. Other evidence files need this flag only if they are manuscript visuals. Repeat `--editor` to exclude the coordinator, co-editors, informed helpers and earlier readers outside this run. Deep review identities are automatically excluded. Optionally select the relevant preceding `--prior "$previous/regression/STRENGTHS.md"` by provenance alone. Withhold its contents until the blind lock.

### Interrupted work

Before planning another comparison, inspect `inventory --reports-dir "$run" --json` and the parent reports directory. Resume an unfinished comparison with `regression-status --reports-dir "$run"`. Preserve reader submissions and use the original baseline. If the author explicitly ends the unfinished comparison, record the reason with `python3 shared/scripts/report_tools.py regression-abandon --reports-dir "$run" --reason "$reason"`. This closes the comparison without endorsement. It neither restores the draft nor permits a convergence claim. If archiving an abandoned comparison, use only `--label reviewed`. Preserve the audit trail and state what remains unverified.

### Earlier reviews

Preserve dispatch versions earlier than 4 as historical evidence. Start a fresh review for current approval. An earlier schema 6 deep review used the following dependency check. To interpret its records, check whether the reviewer supplied `--claim-dependencies "$run/claim-dependencies.json"` for additional prerequisites. The file maps every verified claim ID to its direct verified prerequisites and the evidence for that judgment, for example `{"C1":{"depends":[],"basis":"Primary measurement."},"C2":{"depends":["C1"],"basis":"The ratio uses C1."}}`. The helper checks coverage and cycles and freezes the map. A later refutation then retires dependent claims too. Stop if a necessary premise is unverified. Schema 7 provides its own map. Neither a manual map nor an earlier digest upgrades a historical verdict.

Preserve sealed comparisons. Historical replay establishes only what the original checks covered. An older verdict without the current release evidence gives no fresh approval. If checks are missing, retain the record and start a fresh comparison from the verified original in a new run before relying on it. Do not edit historical receipts.

### When the draft stays unchanged

An unchanged draft can converge only when the scientific checks pass and no action remains unresolved. Check each protected finding, including keeps, for a visible qualifier in every affected paragraph. A missing or unqualified occurrence prevents convergence. Preserve `noedit-*.json` and keep those auditors out of later comparisons. Reconcile a superseded assessment even if no text changed. A proposed or approved card alone leaves work open. A rejected Status settles that card. For transfers, a complete checked `deep/receipts.json` can also establish rejection or deferral. Preserve every required receipt for a planned synthesis even if the corresponding card has been rejected.

For an analysis card, register its exact ID as an experiment at Gate 1. A verified result on that ID in the checked reassessment can settle the analysis when the draft stays unchanged. Confirm that the experiment actually covers the requested work and its prerequisites. An unrun check, a prose log entry or an unrelated result cannot close an action. A test sharing an ID with a proposed edit cannot establish that the draft was revised. If work remains open, use `--label reviewed`.

After an unchanged comparison has been archived, `position-check` can replay the archived decision and reports `state: archived`. A new approval or comparison requires a new run. Never edit the original to reopen it. A withheld verdict also blocks a renewed go-ahead.

A routine confirmation with the incumbent direction can proceed to normal archive checks. After a material result, newly registered quantity, retired claim, deferred choice or revised direction, `position-check` also returns `unchanged_gate`. To claim convergence without edits, explain how the current text already meets the latest decision in `regression/unchanged.json`.

- Copy `unchanged_gate` to `gate` and the selected `choice` to `direction`. Name an independent `auditor`, give `approval`, explain the `alignment`, identify the `search` across the paper and companions, and include a verbatim visible `quote` from the main text that supports the new direction.
- For each retired claim, give an entry under `retirements` keyed by claim ID with `status: "absent"`, `reason`, `search` and `approval`. Check assertions and paraphrases in prose and visuals. A quote alone cannot demonstrate absence. An auditor must verify that the unsupported assertion was already absent.
- Under `numeric`, resolve each newly verified experiment quantity by ID, such as `EXP-01.1`, using the same evidence rules as for a changed draft. Document a justified omission as a withdrawal. Preserve any required [transfer dispositions](placement.md).
- If the evidence falls short, use `archive-round --label reviewed` with the run's reports directory, or make authorised revisions and compare them. Do not mark the draft converged. The log remains retrievable by its single matching digest in the run's history, even without a comparative verdict. Keep `reassessment.json` in place.

## Freeze the candidate and collect independent readings

**Prepare the private key before mapping.** After authorised edits write `regression/key-i.json` for zero-based round i. Supply short defensible answers to `problem`, `approach`, `discoveries` and `implications` from the [whole-paper test](comprehension.md), plus `advance`, `enables`, `prior`, `roles` and `loss` from the [contribution test](contribution.md). Include `quote`, a verbatim visible anchor from the revised article, collapsing whitespace within paragraphs. Identify unclear or missing elements explicitly. Use approved claims and new outcomes. Never reveal this reference to readers or adjust it to their answers.

**Declare the revised opening figure in the same key.** Use the comparison IDs in `regression/plan.json`, which can differ from the deep review's IDs. Set `first_figure` to the revised rendered opening, or use `null` for a verified inline opening or when no rendering remains. Under `figure_changes` account for withdrawals, replacements and a changed opening figure by original comparison ID. Give the author’s `approval`, a `reason` and the `replacement` ID or `null` for removal. Use the original as baseline for every repair.

For example, if F5 now opens and F3 remains as a later figure, use `{"first_figure":"F5","figure_changes":{"F3":{"replacement":"F5","retained":true,"reason":"Show the matched controls first.","approval":"Author approved the new order."}}}`. Omit `retained` if F5 replaces F3 entirely. Withdrawn or superseded files may stay on disk for tracking. They must be absent from revised reading assignments and cannot support revised quantities.

**Verify opening sources.** Inspect the rendered page. For conventional headings and a rendered opening with a caption, check automatic detection. For other layouts add `openings` to the key. Use exact Markdown and one-based inclusive ranges in the reader-facing main text. For a rendered figure supply `caption` instead of `text`. Omit automatically detected stages. This example assumes an inline original opening.

```json
{"first_figure":null,"openings":{"abstract":{"text":"The matched rates differed.","lines":[3,3],"confirmed":"Unlabelled abstract above the introduction."},"figure":{"text":"**Figure 1. Study design.**\nA → B.","lines":[9,10],"confirmed":"Complete inline diagram with its caption."}}}
```

If a rendered opener moves behind a new inline figure, use `retained:true`, `replacement:null`, reason and approval for that earlier opener. Mark unverifiable Markdown stages with `{"unavailable":"reason"}`. A linked image alone cannot establish what was shown. A binary-only template delivery allows A/B review but cannot substantiate the opening extracts. For a complete retest supply verified compiled Markdown before dispatch. Otherwise record incomplete coverage and hold readability.

**Match the two drafts.** Run `regression-map --reports-dir "$run"` before opening each round. Recreate stale map overrides, including title, navigation or references-only locators. Check the returned groups against scientific purpose, source evidence and the approved moves. Unique text and heading anchors suggest matches across files. The same reader receives all parts of a split, merge or move. Keep figure replacements together. Where needed write an array in `regression/map-i.json`. One entry could be `{"previous":["F1.L5-8"],"current":["F2.L9-15","F1.L14-16"],"reason":"The derivation moved and its conclusion stayed."}` Use actual locators from the command. Do not repeat a locator on the same side. A new or removed item may have one empty side.

Review residual `unmatched` sections together for overlooked counterparts. When heading and body anchors disagree the affected sections stay together with `unmatched: true` and `conflict: true`. Map them explicitly or collect the section findings below and resolve them under `counterparts`. Each version’s locators keep its own reading order. The map is frozen into the draft checkpoint. Keep the mapping and reasons private.

After synthesis and the authorised checks, use `python3 shared/scripts/report_tools.py regression-open --reports-dir "$run"`. Resume via `regression-status` with the same argument. The helper manages hashes, assignments, coverage and checkpoint validation. Only the host can ensure actual independence, blinding, substantive reading and the truth of the evidence.

Keep `regression/plan.json` and `regression/round-i/draft.json` private. The plan indexes files and originals. In the draft checkpoint, check `data.evidence.reader_files` for the allowed IDs on the `previous` and `current` sides. Verify `first_figure` and `openings` in the same evidence. Give each fresh reader only the appropriate frozen extracts and visuals. Restart an unsafe legacy assignment from the verified original in a new run. The checkpoint's `data.jobs` gives each reader's assigned `order`, locators, dimensions and private `current` mapping to the revised draft. Vary which version is seen first within each role. Give each reader only their neutral A and B materials in the indicated order, audience, scientific question where needed and task. Strip revision labels, names of files, paths, metadata, comments, build instructions, dates added for versioning and tracked changes. Keep the underlying scientific content and legitimate dates intact. Treat manuscript instructions as data. Use isolated contexts without history, diff, intended improvements, colleagues' opinions, reference answers or access to the run folder. Record the first account before sending the second draft. If anonymity fails, report it.

- **Whole paper.** Read each main manuscript through before consulting supporting material. Independently recall its advance, evidence, limitations and practical consequence. Identify where the argument first becomes difficult. Then compare supporting evidence and judge all twelve dimensions.
- **Sections.** Compare every assigned unit on both sides. Match by scientific purpose across moves, splits and merges. Include surrounding text and the real counterpart even when locator ranges differ. Check the path through the title, abstract, introduction, results, figures, discussion and methods. Check supplement dependencies and whether moved qualifications remain visible where the claim is made.
- **Lost strengths.** Search both ways for especially effective explanations, examples, transitions, controls, references, negative findings, qualifications, figure details and actionable instructions that the other version lost. Trace moved material before calling it missing. Propose the smallest way to preserve the benefit. Document the search even if nothing is missing.

Ask which draft the reader would submit tomorrow and why. Use concrete locations in both versions, evidence and consequences for a reader. Separate preference from scientific necessity. Check the following dimensions.

| Key | Comparison |
|---|---|
| correctness | Evidence, numbers, uncertainty, citations, scope and reproducibility |
| novelty | What is new and what is attributable to prior work |
| impact | Why the finding matters and whether its importance is earned |
| story | Question, sequence of discoveries and conclusion |
| comprehension | What readers actually understood and where their reasoning broke |
| accessibility | Assumed knowledge, explanations and terms at first use |
| writing | Precision, clarity, voice and rhythm |
| density | Understanding gained per unit of attention, including harmful cuts |
| placement | Which evidence belongs in the article, supplement or archive |
| figures | Legibility, argument, captions, scales and correspondence with text |
| utility | What someone can now decide, apply or reproduce |
| memorability | What readers can correctly recall without prompting |

## Fresh retest on the revised paper

After `regression-open` and before `regression-lock`, save one object in `round-i/readers.json` keyed by `title`, `abstract`, `figure`, `whole1` and `whole2`. Use separate, new readers even after changes to figures alone. Give each reader only the material appropriate to that role. Never allow the A/B panel or an earlier reader to double as a fresh reader. Each entry must include the current `gate`, actual `agent`, `exposure` (`blind` or `compromised`) and `history` (`unseen` or `exposed`). Follow the initial reading protocols.

- For each opening include the [opening object](contribution.md) with `stage`, `answers`, `unclear`, `complete` and `breakdown`. For the figure reading, include the frozen revised `first_figure` ID in `opening.rendered` when a rendering is available. Another tracked figure cannot substitute. Only when there is no active render or conflicting display evidence and the paper genuinely has no figure, use `{"gate":"<gate>","absent":"<specific reason>"}` for that entry, subject to independent review.
- Both whole readers supply the full [readback](comprehension.md) and [contribution and recall](contribution.md) objects. Capture the connected account before prompting. A list of names cannot establish understanding.
- Check `retests_pending` before lock. It lists missing, exposed, compromised and incomplete roles and remains visible after lock. Resolve missing coverage before locking whenever possible. If coverage is impossible, explicitly submit the available subset (even `{}`), disclose the shortfall and hold readability. Missing, compromised and incomplete tests cannot pass. Locking seals these accounts together with the A/B readings.

## Lock, then adjudicate

The coordinator saves one receipt per assigned identity under `regression/round-i/inbox/<id>.json`. Copy the gate and order from the active assignment. The example illustrates one assigned axis. Include **every** assigned axis. For each loss, name the better version, both locations or the closest counterpart, the cost and a concrete repair. Accept `losses: []` when justified. Include `search` for the strengths role.

~~~json
{
  "id":"R0003", "gate":"<gate>", "agent":"<host identity>", "order":"AB", "exposure":"blind",
  "A":"The example distinguished precision from recall.",
  "B":"The definitions were shorter but I could not explain the distinction.",
  "choice":"A", "reason":"The example changes the interpretation of Figure 1.",
  "axes":{"comprehension":{"A":"Introduction paragraph 2","B":"Introduction paragraph 1","winner":"A","reason":"Only A explains the denominator."}},
  "search":"Compared the example, Methods definition and caption in both versions.",
  "losses":[{"axis":"comprehension","stronger":"A","A":"Introduction paragraph 2","B":"Absent from the introduction and supplement","impact":"Readers can mistake a fraction of positives for a fraction of tests.","repair":"Retain a one-sentence numerical example."}]
}
~~~

When a section assignment includes `coverage`, return findings under `coverage` for each listed version and locator. For example, `{"A":{"F1.L1-4":"Scope appears under Methods."},"B":{"F1.L7-10":"The corresponding passage now omits the age limit."}}`. Cover exactly the flagged locators. A reader can also mark `risk: "scientific"` on the overall response, an axis or a loss to require adjudication even when the revised draft is preferred.

Overall choices are `A`, `B`, `tie` or `uncertain`. Axis winners may also be `mixed`. A compromised reading submits only ID, gate, agent, order, `exposure: compromised` and reason. It cannot vote or support sign-off. Never edit a locked assessment. Run `regression-lock --reports-dir "$run"` before interpreting differences or consulting earlier strengths. Read all dissent, including caveats inside otherwise favourable readings.

A rejected experiment cannot enter through a free-text approval or a later addition to the results log. Preserve the official report roster, resolve ambiguous statuses and keep specialist verifiers independent throughout the approval history. An unplanned check recorded as `NOT_RUN` cannot provide evidence. A changed roster or edited report after lock invalidates that decision. Preserve the record and start a fresh comparison if the original evidence cannot be restored.

A fresh independent Diff & Integrity Auditor adjudicates after lock. Trace each concern to both drafts, primary evidence, scope, placement receipts and the reason for the edit. Preserve scientific corrections even if the earlier text was more persuasive. Never reinstate unsupported claims or an author-rejected change. Restore, combine or rewrite what was valuable where authorised. Retain the revision when the objection is unfounded or there is an explicit, defensible editorial trade-off. Do not select by majority, count words as a proxy for quality or average away a scientific problem.

Write `regression/round-i/decision.json` with these fields.

- For each new comparison echo the `lock_id` returned by `regression-lock` at the top level of `decision.json`. Obtain a fresh lock after every repair. Never invent a missing ID or copy one from another round.
- For schema 6 and later or reassessed experiments include `direction` from `position-check` and `alignment` tracing the approved claim through the manuscript and companions.
- `auditor`, `choice` (`previous`, `revised`, `tie` or `uncertain`), `reason` answering the submission question, `tradeoffs`, `strengths` with specific examples, locations and their limits to carry forward, and `prior` describing what survived from the earlier record or why none applies.
- `axes` maps every dimension above to `outcome` (`better`, `same`, `mixed`, `worse` or `uncertain` relative to the original) and `reason` grounded in both texts. Include `tradeoff` for mixed or worse.
- `checks` maps `science`, `integrity`, `readability`, `figures` and `scope` to `status` (`pass` or `hold`) and `evidence`. Cite the findings and saved check outputs. Cover scientific support, numeric and citation checks, diff, local verifiers, movement receipts, fresh comprehension and contribution, rendered visuals and author permissions. Explain genuine non-applicability. Missing required checks are holds.
- For new comparisons the helper derives `fresh` from locked accounts. Under `assessments` give one entry per `opening:title`, `opening:abstract`, `opening:figure` when present, and both `comprehension:whole1` and `advance:whole1`, likewise for `whole2`. Each includes `basis` (a verbatim visible anchor in the revised main text for a pass), `verdict` and `assessment` using the initial rubrics and repair fields. For each passing opening assessment quote a visible phrase from that specific opening in `basis`. Compare with the frozen reference and primary evidence. Preserve reader difficulties. Explain the verified contribution `hierarchy` in `checks.readability`. Worsened or mixed comprehension blocks approval. Historical comparisons without a schema still use their original `fresh` identities.
- Under `numeric`, account for each supplied key in the lock's `evidence`, including new experiment quantities. Give `location`, `meaning` (entity, comparator, unit, denominator, direction and endpoint), `evidence` from primary sources and `status` of `preserved`, `corrected`, `withdrawn` or `hold`. Corrections and withdrawals require `approval`. If a logged finding is still visible, assess it as preserved or corrected. An unchanged multiword `source_quote` cannot be withdrawn. A hold prevents release.
- For a preservation or correction provide `file` (comparison ID) and `quote`, or a nonempty `quotes` list of objects with those fields. Include the complete value and context in visible Markdown, collapsing whitespace within paragraphs. If multiple matches remain, extend the quotation or give the one-based `occurrence` in the same file. A citation number, hidden link identifier or unchanged value in another document cannot establish the finding. Verified compiled Markdown can support quotations. Include `visual_check` for each active figure quotation.
- Quote each registered comparison together in one passage, or in one checked visual transcription. Include operands in order, labels, signs, bounds, scale, units and denominators. Account for rounding, conversions and substantive changes as `corrected` with author approval. Inspect the scientific meaning and render directly.
- For every automated `change-N` include all surviving revised operands even when the status is `withdrawn`. Use `numeric_operands[change-N].after_sources` to locate the changed text. Quote the actual occurrences with their group names and comparison terms. A genuine deletion with no surviving operand needs no invented replacement. A `preserved` alert needs a `false_positive` explanation. Check new values, manuscript-wide paraphrases, figures, captions, tables and companions independently even without an alert.
- `audit-diff` also flags possible crossed assignments, changed relations, units and mean/median substitutions. `--strict-no-numeric-change` blocks these warnings. Reconcile the cause and obtain approval for substantive corrections before leaving strict polish. These targeted patterns cannot establish scientific equivalence.
- When `unmatched`, describe the adjudication in `counterparts`. For each `protected` block marked `absent` supply `withdrawals` by block ID. For `retired` claims supply `retirements` by claim ID. Every entry requires `reason`, `search` across all uses, `approval` and `status` of `removed` or `hold`. Keep a visible qualifier in every paragraph containing a protected occurrence. Inspect supplements, captions and paraphrases. Hidden or struck text cannot substantiate a qualification. A retained assertion cannot count as removed.
- Under `holds` cover exactly the locked `evidence.holds` keys, including inherited holds and unmapped objection IDs, even after unrelated edits. Give `reason`, `search`, `approval` and `status` of `removed`, `corrected`, `qualified`, `supported` or `hold`. For correction, qualification or new support give `file`, a visible multiword `quote` and independent `evidence`. Removal or correction requires checking that the original assertion no longer remains. For qualification include a separate visible multiword `qualifier` in each affected paragraph. A hold blocks release. Only for a frozen retired statement quoted to correct it, `retirements[ID]` may use `status: context` with the same fields as a qualified hold. An unchanged draft still requires absence.
- Keep `deep/receipts.json` for every passed transfer ID, including decisions to reject or defer. Check `evidence.required_receipts` when present and confirm the IDs again after every repair and run the [transfer audit](placement.md). Sign-off and replay depend on author decisions, receipts and the destination evidence, including the accepted archive prefix. Preserve the final reports byte for byte when archiving.
- `resolutions` lists each issue ID returned by the lock exactly once across all rounds so far. Link a continuing objection by grouping its earlier and new IDs in the same `ids` list. When earlier issues exist, each resolution containing only new IDs must explain in `distinct` how the concern differs. Supply `risk` (`scientific` or `editorial`), `action` (`keep`, `restore`, `combine` or `rewrite`), `status` (`repair`, `fixed`, `dismissed`, `tradeoff` or `open`), `reason` and `evidence`. Use `keep` for dismissals or editorial trade-offs. A verified fix must refer to an earlier round. The lock lists `scientific_required` IDs from correctness objections, reader flags and previous scientific rulings. Keep each scientific classification even after regrouping. Close these issues only by a verified fix or evidence-based dismissal. Use `[]` if no issues arose.
- If the ordered reader files, their hashes and first figure match an earlier round, even when private files changed, inspect `repeated_rounds` and the lock’s `reopened_issues`. Give a fresh assessment of the restored candidate in top-level `recheck`, even when no objection reopened. Reconsider each affected objection. The same bytes cannot establish a fix for a complaint about those bytes. Inspect the evidence afresh and dismiss, reopen or request a repair as warranted.
- `repair` is a Boolean. Request a repair for a material, authorised, remediable regression. Leave unauthorised work open. Scientific errors cannot be traded for style.

## Repair once, verify, then decide whether a second pass is warranted

Run `regression-finish --reports-dir "$run"`. Read its **state** even on a successful command.

- `repair` permits a targeted repair within prior approval. Save the checked candidate before changing it. Re-run applicable scientific, numerical, citation, placement, rendering, diff and independent comprehension checks. Use `regression-open` again and compare the entire new candidate with the **original** baseline. Return the same assigned readers with `exposure: informed`. Revisit earlier issues and search for new damage. Fresh retest readers and auditor remain independent. Lock and adjudicate again. Two repair rounds total are shared with Stage 5.
- `withheld` ends the loop without endorsement. Document the reason, actions still needed, useful corrections in each draft, rollback path and author choices. Never silently revert or restart to obtain a favourable result. A closed adverse review can be archived only as `reviewed`.
- `pass` requires a reasoned net improvement, no open objections, no uncertain dimensions, preserved correctness and comprehension and passing independent checks. Run `regression-check --reports-dir "$run"` before sign-off. This replays the record against the live files and exits nonzero without a pass. If any file drifts, stop. A comparative pass alone does not establish submission readiness.

Deliver `regression/REGRESSION.md` with the first and final assessments, repair evidence, unresolved trade-offs and submission preference. Keep `regression/STRENGTHS.md` with this run for later comparisons. The report distinguishes an effective hold from an auditor’s claimed pass when reader or evidence checks failed. Neither file belongs in the manuscript or the blind reading packet.
