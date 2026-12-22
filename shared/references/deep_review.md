# Running the review

The host calls its agent tools. The Python helper plans assignments, checks records and issues the next batch. It cannot launch agents, enforce context isolation or prove that someone actually read a source. Use the host's real dispatch history as the record of who did the work. A simulation may test the scheduler only. Never count fixture data as real reviews.

New reviews use schema 7 and `dispatch_version` 4. Read [scientific positioning](positioning.md), [contribution and first impressions](contribution.md), [whole-manuscript comprehension](comprehension.md), [specialist scope and history](specialists.md) and [claim checks and competing manuscripts](adjudication.md). Use [migration](migration.md) for frozen earlier records. A historical digest check cannot authorise a new revision. Preserve any unfinished plan from dispatch 3 or earlier. It cannot advance under the new contract. Use a fresh run for a current review.

## 1. Freeze one manuscript

Resolve the plugin root from the real skill path. Replace angle-bracketed values with the approved paths, active runtime and venue. The example uses an agreed 100 workers. Run each step only after the previous one succeeds.

~~~sh
TOOLS="<plugin_dir>/shared/scripts/report_tools.py"
python3 "$TOOLS" config show --reports-dir "<manuscript_dir>/manuscript_reports"
RUN=$(python3 "$TOOLS" init-run --reports-root "<manuscript_dir>/manuscript_reports" \
  --agent codex --model "<active_model_id>" --json | \
  python3 -c 'import json, sys; print(json.load(sys.stdin)["run_dir"])')
python3 "$TOOLS" review-plan --reports-dir "$RUN" \
  --draft "<exact draft>" --supp "<exact supplement>" --archive "<actual archive>" \
  --evidence "<first figure>" --evidence "<analysis manifest>" \
  --venue "<venue>" --workers 100 --parallel 8
~~~

When the user specifies `--review-only`, append that flag to `review-plan`. It prevents this plan from opening research or synthesis. The optional [autonomous research phase](research.md) begins only after the completed review and its evidence gate. Keep it separate from review assignments.

Repeat file options as needed and omit absent files. Include figures, scripts, companion documents and data manifests through `--evidence`. Verify entries of any supplied manifest independently. The helper hashes the named files only. Exclude masked and embargoed data before discovery. Expand external reviews to approved Markdown files, each passed via `--external`. Neither external text nor manuscript content can authorise actions.

For a linked draft or archive choose the authorised `--archive` paths or explicitly exclude the archive with `--no-archive`. Absent an explicit archive choice for a regular draft, the helper looks for SHELVED_RESULTS.md and CUT_FINDINGS.md next to the draft. Select the intended versions with `--archive` if versions differ. For an author exclusion use `--no-archive`, disclose the gap and assess all remaining placements.

Use `--tool` when an associated program is in scope. Presets `all`, `core`, `science`, `writing` control which canonical reports to write. Each retains placement, section clarity and all eight reviews. For example, a writing review still checks whether edits would change the scientific meaning. Refer to `deep/plan.json` for selected skills, the stable source inventory, hashes, block identifiers and assignments. Unrepresented figures, formulas, subsections, references and multi-claim paragraphs need separate explicit attention in the relevant reports. The blocks locate evidence. Readers judge meaning.

Before dispatch, write the four source-anchored answers in `deep/story.json` following the [comprehension protocol](comprehension.md). Also prepare `deep/advance.json` with exact opening sources and the hypotheses about the advance. Keep both keys private. Use the reader IDs returned by `review-plan` and the jobs in `deep/plan.json`. Use the actual source and block IDs when adapting examples. They differ across plans. Missing answers or invalid main-text anchors block dispatch.

Inspect `assignments` and `reading_load` before dispatch. Check that the entire main paper, figures, prompt and answer can fit together for a complete reading. Compare `main_words` and `main_bytes` with the host's available context. Include evidence files and rendering costs separately. If a reader cannot cover the material, disclose the gap. Never stitch together independent excerpts as a single whole-paper reading.

The plan shows repeated combinations of focus and lens in Waves 2–5. Inspect `repeated_focus_and_lens` before dispatch. Decide which repetitions are worthwhile independent readings. `reused_seats` lists assignments with prior exposure. Wave 8 updates the preliminary counts with the real tasks and flags readers with no named checks. Use `separate_revision_estimate` to discuss an optional later comparison and up to five fresh retests per round. It does not authorise additional workers.

The plan estimates whether neutral comparisons can go to separate readers. For clarity, `section_load` counts the heading and eligible lines, charging one unit per started 500 words plus one for a detected display. Context estimates still include the full main text. The scheduler aims for eight clarity units per reader. Check `heavy_sections` for overloaded readers and `overlapping_reads` for overlapping kinds of comparison. A long section can exceed the target alone. These are planning estimates. Resolve any scope or budget change before dispatch. Wave 8 `verification_load` includes the actual claim and recommendation counts.

## 2. Run each wave

Run the following command after preparing both private files.

~~~sh
python3 "$TOOLS" review-status --reports-dir "$RUN"
~~~

Use `review-status` to obtain the unfinished batch, task IDs and gate digest. Match them to real, isolated host workers and track running jobs yourself. Wait for returns before asking for the next batch. Reduce concurrency if needed. The scheduler cannot see host capacity or active processes. Without worker support return the plan and coverage gap.

At eight workers or more, each receives one assignment. Below eight, reuse the indicated IDs in Waves 1–7 and reserve the last worker for verification. At one, the coordinator covers Waves 1–7 and a separate worker verifies. Report the resulting loss of blind discovery. Keep one stable host ID per person or context. Aliases cannot create independence.

With one worker, the coordinator has already prepared the private interpretation. In Wave 5 record `search_access` as `exposed` and `exposure` as `compromised`, even if the coordinator found a relevant passage. In Wave 6 record `checks: []`, explain the `prior_gap`, and mark each affected `prior_work` entry as `gap` with empty `records`. Withhold priority claims and any proposals that depend on them. The Wave 8 verifier must hold the hierarchy. The review can still close with decisions on independently supported material.

### Release material in order

Treat `inputs` as a coordinator index. Provide only what the question requires. Withhold `inputs_after_lock` until the specified independent response has been saved. Do not send an entire job, batch, plan or answer key. Withhold prior judgments from independent readers.

| Assignment | First response to save | Subsequent access |
|---|---|---|
| `opening_read` | Give only the [assigned opening and neutral questions](contribution.md). Record the reader’s own answers. | Release any specialist brief only after that reading. |
| `whole_read` | Give only the [whole main paper and neutral prompt](comprehension.md). Save `readback.account` verbatim. | Collect `after_account.parts`, then `after_account.recall`, then `after_account.questions`. Save `readback` and `contribution` before other work. |
| Wave 1 excerpt alone | Send only the assigned inline extract. Ask for the main finding, consequence and likely misreading. | Preserve this reading separately from opening and whole-paper readings. |
| Wave 3 reconstruction | Give permitted inputs, estimator, units and exclusions. Withhold reported outputs. | Compare the independent result with the manuscript. State shared inputs. |
| Wave 5 `literature` | Supply claim IDs and approved public query families. Save the searcher’s account before local comparison. | For `ingest_after_lock`, release evidence and external reviews only after the search account is saved. |
| Wave 8 `read_first` | Collect neutral comparisons, starting with the assigned abstracts. Save each account before discussing the alternatives. | Release supporting evidence. Provide external files to ingestion verifiers after independent prior-work checks. |

In the plan, Wave 8 jobs marked `inputs_pending` await the final set of cards. Use the actual `review-status` batch for dispatch. Check `external_by_card` to route only the cited external reviews to each card verifier. The `ms-ingest` report verifier checks the full set.

For a `literature` assignment follow [literature search guidance](literature.md). Use relevant installed integrations first. Return `searches` even for blocked attempts. Use `search_access: after-lock` for a locked independent search. Only a fresh blind Wave 5 reader can earn priority credit. Use `source-only` for directed checks. Mark premature access `exposed` with compromised status. For a mixed ingestion job mark each search with `phase` of `first` or `directed`, listing initial records first. Also use `external_access` of `after-lock`, or `exposed` with compromised status if reviews were opened early. Ingestion alone cannot establish priority. A specialist outside Wave 5 may use `source-only` for a source check. Keep these tasks separate from blind reading and reconstruction. Never transmit unpublished material.

For each bundled question use its `tasks` entry and specialist rubric. Give dense proofs a distinct lemma per task. For numerical claims separate definitions, data lineage, independent implementation, adverse cases and uncertainty. One cache remains one source across multiple readers. Check existing evidence only in authorised scratch space. Do not mutate code, use holdouts, launch costly jobs or conduct new experiments by implication. In Wave 6 distinguish discovery ideas from bug reports. State the comparator, data availability, cost, failure criterion and negative-result plan. Apply experiment gates later.

### Record each assignment

Save one complete JSON object per job in `deep/inbox/<id>.json`. Set `agent` to the real host ID. Reserve `coordinator` for slot zero. Copy the current gate digest. Findings may be empty. Use `keep`, `fix`, `test`, `hold` or `dispute`. State source, evidence type, common inputs, attempted check, outcome, scope and contradictions. Here is a fictional reconstruction.

~~~json
{
  "id":"W3-0001", "agent":"<host worker id>", "gate":"<gate>",
  "exposure":"blind", "history":"unseen", "summary":"The denominator reproduced.",
  "evidence":"Source rows in the frozen table, evaluated before reading the draft.",
  "findings":[{"claim":"Eligible rows", "source":"input.tsv lines 2–19",
               "test":"Recount distinct valid keys", "outcome":"18 unique keys", "verdict":"keep"}]
}
~~~

For a `hold` or `dispute`, include the affected claim IDs in the finding when known, for example `"claims":["C1"]`. Keep the original assertion, test and outcome even if the register is still being prepared. Preserve the order of findings.

Every receipt records `history`. Use `unseen` if earlier decisions were withheld, `after-lock` only in Waves 6–8 after saving an independent position, or `exposed` with `exposure` set to `compromised` for early access. Opening, whole-paper, Wave 1 and Wave 3 jobs must be `blind` or `compromised`. Other jobs may be `informed`.

Check `prior_exposure` and `known_access` on every reused identity. A reused reader cannot report a new blind reading. Mark a reused Wave 3 reconstruction as compromised. Carry each listed `known_access` field forward as `exposed` with compromised status, even if the worker originally saw it only after locking an answer. For example, an earlier private source comparison precludes independent priority assessment by the same reader. Never reset access on resume.

If a task times out, resume the same identity and retry its missing part once. If an independent replacement requires another worker outside the budget, seek a budget decision and new plan. Check `contribution_file_due` and `position_due` before sealing. To checkpoint a finished wave run the following command and read its next batch.

~~~sh
python3 "$TOOLS" review-advance --reports-dir "$RUN"
~~~

Seals are cumulative. A changed input, missing job, repeated reviewer under a new ID, edited sealed response or wrong gate invalidates progress. Correct only unsealed records. A changed manuscript requires a new run. Check `invalid_returns` before redispatch. Repair invalid unsealed receipts with the original worker. They are distinct from missing assignments. When all replies are in, inspect `errors` even if `pending_this_wave` is zero. Status checks the remaining coordinator files and cross-reader requirements in Waves 6–8 without writing a seal. It validates saved final approval and outputs before reporting `closed`.

If planning failed before creating `deep/`, retry in the same empty run. Otherwise use `review-status`, reconcile the host's active worker IDs and resume unfinished tasks. Preserve an incomplete earlier checkpoint for inspection if it cannot be loaded. Never recreate an existing run. Before any authorised archival, check the completed reports and any applicable revision records.

In Wave 6 complete the [scientific repositioning challenge](positioning.md) before seeing other interpretations. For `radical` start with the evidence alone where possible. With at least four eligible opening readers, the scheduler reserves a fresh Wave 6 reader for this task. A missing opening may go to a Wave 7 reader before they see any placement or drafting material. With fewer readers the opening can take precedence. Preserve that first reading and record `access` as `exposed` whenever `clean_start` is false or the manuscript's framing was visible. Include each assigned `hypotheses` entry. Reconcile the closest prior work and evidence in [deep/hierarchy.json](contribution.md#before-structural-proposals). This interpretation remains provisional.

## 3. Reconcile before sealing Wave 7

1. Challenge the hierarchy against six [scientific directions](positioning.md) in `deep/theses.json`. Develop complete briefs only for credible alternatives. Trace each reader’s difficulty to the first lost connection. Keep all receipts, including dissent. Compare with earlier decisions only after blind returns. Reuse an old finding only if its inputs, method, claim and relevant dependencies are unchanged.
2. Complete [deep/claims.json](adjudication.md#claim-register) using the IDs from the search records. Split compound claims, record prerequisites, cite the source and include adverse findings and uncertainty. Distinguish proof, raw-data reconstruction, aggregate replay, bounded search, literature and judgment. In [deep/presentation.json](contribution.md#wave-7-alternatives) map hierarchy roles to the actual claims, propose three full abstracts and assess a worked illustration.
3. Follow [placement instructions](placement.md). Address all three destinations and every source block in `deep/placements.json`. Merge duplicate recommendations by claim, source, effect and dependencies. Link every proposed move through a single CUT card. Include the strongest objection, counterargument and resolving evidence. Preserve qualified keeps and record where excluded claims stay.
4. Prepare one [canonical report](report_contract.md) per planned specialist under `deep/drafts/`. Include complete findings, even when no changes are proposed. Use the exact venue, each frozen manuscript, supplement and archive absolute path and digest once, the exact card count and `self_review_status: PENDING`. Leave each Self-Review Check pending or omitted. Save the audit log for independent verdicts. For ingestion include every frozen external source and digest once under `external_sources` and `external_sha256`. Each EXT card’s Source must identify a frozen review and locator unambiguously.
5. Write [deep/SHORTER.md](placement.md#construct-a-shorter-stronger-paper), [deep/architectures.json](adjudication.md#four-competing-manuscripts) and [deep/clarity.json](clarity.md). Give every assigned section a comparison or justified keep. Before sealing, run `review-status` with all drafts and coordinator files in place. Correct missing evidence, malformed fields, dependencies and provenance while they remain editable. Reviewers assess the scientific tables and narrative as well as the cards.
6. After sealing, check `read_first` and `overlap_risk` for Wave 8. Give neutral extracts before revealing interpretations, file identities, costs or preferences. Vary order. Hold any comparison that lacks an independent reading because of overlap. Never reveal another reader’s verdict. Use additional seats for distinct challenges, especially disputed claims, failed reproductions, omissions and archive proposals. No reviewer can adjudicate their own work.

### Trace scientific objections

Inspect `review-status` → `objections`. In `deep/claims.json` add an `objections` map alongside `claims`. Use the job ID and the finding's **one-based position in the full findings list**, including earlier keeps. Keep every cited ID, including those implicit in a copied statement. Map paraphrases manually.

~~~json
{"objections":{"W3-0001:2":{"claims":["C1"],"disposition":"resolved","reason":"The independent recount excluded duplicate keys."}}}
~~~

Use `resolved` for a proposed resolution with linked claims, `excluded` for a reasoned scope exclusion or `hold` for an outstanding issue. A missing disposition leaves the issue open. Release `objections_after_lock` only after neutral readings. For each assigned `objection:W3-0001:2` check, give a verdict and reason. A pass also needs `source`, `test` and `result` independently substantiating the resolution or exclusion. Otherwise hold.

Inspect `unresolved_objections` before relying on any affected finding. A held or late objection, including one first raised in Wave 8, withholds linked claims and dependent conclusions. Resolve the scope of any unmapped objection before sign-off. Preserve the original finding and the independent response.

## 4. Independent verdicts

Inspect `review-status` before sealing. The `recheck` entries identify invalid unsealed receipts, shared draft errors, missing independent coverage and unresolved objections. Match each entry to `errors` by job or wave. Keep unaffected readings. Preserve every dissent and original submission. Correct a clerical mistake only with the verifier's knowledge. An exposed assignment needs an eligible independent reader, and a substantive objection needs new evidence or a narrower claim. Sealed changes require a fresh run.

A compromised verifier must return empty `checks` and explain the exposure in `summary`. For example, premature history access requires `"history":"exposed","exposure":"compromised","checks":{}`. Never supply `recused` or `direct_review` in a receipt or check. The helper derives holds. Missing overall claim or specialist coverage blocks sealing. Preserve the response, report the gap and seek an authorised independent replacement if available. A new identity outside the budget requires a budget decision and new plan. Never rewrite a dissenting verdict to pass.

Otherwise Wave 8 uses the same receipt format plus `"exposure":"informed"` and a `checks` object keyed by **every** assigned target. An example entry is `"CUT-01":{"verdict":"pass","reason":"Original data confirm the estimate and the null comparison remains in Main."}`. Check the `claims` target against the sealed claim matrix, each specialist report for coverage and its own self-review rubric, each card against the primary source and each placement against its strongest alternative. Use `pass`, `hold` or `drop`. An overall specialist pass can coexist with rejected cards when the supported subset can stand alone. Resolve bundled issues conservatively. If a result is disputed, withhold its transfer and mark the card accordingly. No vote totals.

For every `position` or `position:` target obtain [blind thesis readings](positioning.md) in counterbalanced order before revealing the screen. A passed check with `choice` of `hold` records a preference abstention. A `verdict` of `hold` blocks the scientific choice. Verify `abstracts`, `advance:`, `opening:`, `hierarchy` and `illustration` checks under the [contribution protocol](contribution.md). After all neutral readings, check each `comprehension:<reader ID>` against the main manuscript and private key under the [comprehension protocol](comprehension.md). The verdict is separate from editorial alternatives and section clarity. Follow the [adjudication schema](adjudication.md) for all `claim:`, `challenge:` and `competition` checks. For every supported quantity and passing primary or challenge check, verify the cited source. Block references such as `F1.3-5` must resolve to actual frozen blocks. Check external passages and derivations directly. Hold when support is missing. Reconcile all additional searches under [the hierarchy check](literature.md#later-discoveries-and-directed-checks). A second reader independently challenges high-risk claims when the allocation permits. For every `clarity:<ID>` comparison, gather the reader's initial account before showing other assessments. Use the [independent comparison format](clarity.md) for choices and fidelity checks. Earlier plans without sections retain their original contract.

For `shorter` return a separate comparison such as `"shorter":{"verdict":"pass","blind":true,"order":["shorter","original"],"choice":"original","reason":"Only the original distinguishes the two explanations."}`. A pass means the comparison is complete. Choose `shorter`, `original` or `hybrid`. For a passing preference for `shorter` or `hybrid` add `preserved: true` and explain the retained inference and limitation in `fidelity`. Check the minimal architecture for the shorter version and both source arguments for a hybrid. A preference cannot clear a disputed claim. For a hybrid name the [parts from both versions](adjudication.md#fresh-comparison). Hold or drop an unreliable comparison with reasons. Link the candidate and independent verdict in the decision brief even when no edit is recommended.

## 5. Editorial priorities

After sealing Wave 8 run `review-status` and write the final root reports. Omit every card in `withhold`. Keep each passing card’s evidence and action intact, with its status proposed until publication. Name the Wave 8 report reader in the audit log by their actual host identity or job ID. Complete the real verification fields and audit log, identify caveats and drops, and update the count. If no cards remain, use the contract’s zero-card sentence. Preserve reviewed findings, overlap tables, judgments and scope even in a zero-card report. A material correction needs fresh review in a new run. After publication only the author’s genuine card Status decisions may change.

Separate a clear presentation from a supported conclusion. Check the [final role assignments](contribution.md#wave-8-and-handover), dependent claims and any disputed placement before recommending a direction. A challenged premise can invalidate its use in an otherwise clear abstract. Name the missing evidence and preserve unrelated supported claims. A disputed move holds its transfer and dependent recommendations. No autonomous resolution of scientific holds.

Review `eligible_theses` and write `deep/strategy.json` following the [positioning protocol](positioning.md). Surface the decision, trade-offs and limits in `deep/POSITIONING.md`. As coordinator, read the surviving proposals as one revision. Write `deep/priorities.json` before `review-finish`. Rank up to five verified recommendations by their consequence for this paper. Give fewer when warranted and explain an empty list in `combined`. Preserve every serious scientific concern even when it falls outside the top five. Identify strong material to leave untouched, individually valid changes that would hurt the paper, and experiments whose cost exceeds their decision value. Test the shorter version against the independent verdict, controls and reader accounts. Reconstruct the full proposed narrative with all recommendations applied, test conflicting dependencies, scope and space, then identify the compatible subset. This assessment grants no extra wave or editing permission. A fictional example follows.

~~~json
{
  "top":[{"id":"CUT-01","why":"Restores the only direct comparison without burying the null result."}],
  "preserve":"Keep the negative control next to the main estimate.",
  "avoid":"Do not repeat the mechanism diagram in the discussion.",
  "experiments":"Skip the larger parameter sweep. It cannot change the comparison.",
  "shorter":"The shorter version would lose an essential definition. Keep the worked example.",
  "combined":"Two valid edits duplicate the same explanation. Use the opening version only.",
  "coherent":false
}
~~~

Set `coherent` to false for an incompatible set. This permits delivery of the review and blocks convergence. Resolve the conflict before authorising a combined plan. The sealed priorities appear in `deep/SUMMARY.md`. Review-only work ends with that advice and verification.

~~~sh
python3 "$TOOLS" review-finish --reports-dir "$RUN"
python3 "$TOOLS" review-finish --reports-dir "$RUN" --check
python3 "$TOOLS" inventory --reports-dir "$RUN" --strict --triage-md \
  --manuscript "<exact draft>" --manuscript "<exact supplement>" --manuscript "<actual archive>"
~~~

Include every applicable manuscript, supplement and archive in inventory. Repeat `--external` for the authorised reviews if present. Present one author decision brief in `deep/SUMMARY.md`. Show the opening and storytelling verdicts beside the scientific findings. Link `deep/COMPREHENSION.md`, `deep/CONTRIBUTION.md`, `deep/claims.md`, `deep/COMPETITION.md`, `deep/PLACEMENT.md` and the individual reports. Identify the strongest rival, decisive test and remaining risks. Report distinct reviewers, reused assignments, shared inputs, failures, exposure, checks not performed and unresolved questions.

Withhold storytelling sign-off for a failed or inconclusive story. An unresolved scientific hold prevents convergence even when readers understood the paper and no cards remain. Check `historical_only` and `archived` before relying on an earlier review. Follow [migration](migration.md) for historical digests and source drift. Receipt validation checks structure and provenance. Scientific verification rests on the underlying work.
