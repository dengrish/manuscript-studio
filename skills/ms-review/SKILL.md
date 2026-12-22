---
name: ms-review
description: >-
  Read-only eight-wave scientific review with a user-selected number of workers,
  isolated first readings, independent recomputation, research opportunities,
  three-way evidence placement and adversarial adjudication. Produces verified
  specialist reports and a reproducible record for optional later synthesis.
---

# Deep manuscript review

Resolve `<plugin_dir>` by taking the realpath of this skill file and going two levels above its directory.

Read [the execution protocol](../../shared/references/deep_review.md) and [report contract](../../shared/references/report_contract.md). This is the only review path invoked by Studio. Individual specialists remain available for standalone tasks. No manuscript, code, figures, archive or plugin edits. Only the coordinator writes final reports. Never call synthesis from this skill.

## Before dispatch

Run `python3 "<plugin_dir>/shared/scripts/report_tools.py" config show --reports-dir "<manuscript_dir>/manuscript_reports"`. Invalid settings stop the run. A write lock still permits review. Confirm the exact version, venue and permitted inputs. Freeze only the chosen files. Pass binding constraints to every worker without earlier opinions. Preserve independent conclusions before consulting `manuscript_reports/DEFERRED_BACKLOG.md` and `manuscript_reports/*/history/`. Follow [shared specialist rules](../../shared/references/specialists.md).

**Resume a named run first.** Inspect `review-status` and match active identities to saved assignments before resending work. For compatible plans keep the approved count and original assignments. Preserve older, unfinished plans and follow [migration](../../shared/references/migration.md). A historical digest check supplies no new approval. Keep pending reviews, unfinished standalone reports and open revisions separate. Use `regression-status` for an interrupted comparison. Do not start a second review or archive an incomplete run.

If the author specified `--review-only`, pass it to `review-plan` to freeze that limit. A standalone review ends with recommendations. Never launch experiments during the review. Return eligible proposals to the coordinator for the separately authorised [research phase](../../shared/references/research.md).

For a new review, check availability of [installed literature-search integrations](../../shared/references/literature.md) and assign relevant access to Wave 5 and fresh citation verifiers. Keep the neutral opening and whole-paper briefs free of search prompts and prior-art findings. Do not search on a reader's behalf with confidential text.

Use the explicit total in `--workers N` or natural language. If omitted, ask once how many distinct review workers to use. Suggest 20 for an economical pass, 100 for broad coverage, 200 for a large empirical or theoretical package, or any positive integer. Count the final independent verifiers inside N. Record real host identities, keep their jobs separate from the coordinator and report any inability to fulfil the number. The optional `--parallel P` controls simultaneous jobs, default eight. Never let a worker recursively launch other reviewers. A preset changes specialist emphasis within the eight waves. Use `--preset all` by default. Explicit `--external` files add ms-ingest. Include ms-tool via `--tool` when the associated software is in scope.

For new work create one fresh run with `init-run` and one plan as specified in the execution protocol. Before dispatch, follow the mandatory [whole-manuscript comprehension gate](../../shared/references/comprehension.md). Follow [the contribution protocol](../../shared/references/contribution.md). Prepare private `deep/story.json` and `deep/advance.json` before `review-status`. Eight workers cover all initial levels. For larger manuscripts inspect the workload estimate and flag overlapping final comparisons. For `opening_read` and `whole_read` jobs collect the assigned unprimed readings before releasing any other material. Save the free retelling before revealing any `after_account` fields. Then use the staged recall and focused questions. Keep premature exposure visible.

## Eight waves

| Wave | What the workers test | Specialist lenses |
|---|---|---|
| 1 | Independent first impressions of the title, abstract, first figure and whole paper within the assigned budget. Preserve the readers’ own words. | ms-open, ms-peer-review |
| 2 | Design, scientific validity, inference, eligibility and consistency | ms-scrutinize, ms-peer-review, ms-consistency |
| 3 | Independent reconstructions, including protocols without expected answers | ms-scrutinize, ms-consistency, ms-tool |
| 4 | Counterexamples, statistical and proof assumptions, software and release stress tests | ms-scrutinize, ms-tool, ms-consistency |
| 5 | Closest precedents, primary citations, novelty and separately assigned external reviews | ms-novelty, ms-peer-review, ms-ingest |
| 6 | Discovery, rescue, competitive controls and feasible experiments. Independently develop the [six scientific directions](../../shared/references/positioning.md) | ms-expand, ms-rescue, ms-open |
| 7 | Screen all six directions against one claim register. Develop only credible finalists in `deep/theses.json`. Propose a concrete rewrite or justify keeping the original for each section under [the clarity protocol](../../shared/references/clarity.md). Explicitly attempt to construct a shorter, stronger version of the paper in `deep/SHORTER.md`. Write the argument in connected prose. Compare all three destinations for every result and assess visuals. | ms-prune, ms-structure, ms-figures |
| 8 | Compare all finalists blind, following the assigned perspective and order index. Assess each whole-paper reading after the neutral comparisons. Obtain independent readings of the original and alternative prose before revealing intended takeaways. Compare all four arguments and test the shorter version against the original. Independent verification of provisional cards, coverage, keep decisions and disputed transfers | fresh reviewers using the relevant lenses |

Seal the cold readings from Wave 1 before starting Wave 2. Seal each later wave before releasing dependent work. Waves 1–5 must not see sibling reports. Keep `inputs_after_lock` private until the assigned independent reading or search is recorded. Keep the separate Wave 1 excerpt reader when scheduled. Carry prior access forward on reused jobs as indicated by `known_access`. Record compromised readings honestly.

- In Wave 5 give prior-work readers only claim IDs and permitted public query families at first. Save the initial account before local comparison or showing external reviews. Follow the [search contract](../../shared/references/literature.md) even when blocked. Ingest-only checks cannot establish priority. Never transmit unpublished claims, inputs or private data.
- Freeze a provisional `deep/hierarchy.json` in Wave 6. Preserve rival hypotheses through the independent comparison. In Wave 7 map each contribution role to the assertions it uses under `role_claims` in `deep/presentation.json`. Include three full abstracts and the illustration assessment. Map each finalist’s `roles` to the claims it uses. Route every scientific hold or dispute through [the objection checks](../../shared/references/deep_review.md#trace-scientific-objections). Check the drafts, scope, external provenance and scientific tables with `review-status` before advancing.
- In Wave 8 follow `read_first`, beginning with any assigned abstract comparison. Withhold the other material until independent accounts are saved. Resolve ingestion checks against the actual frozen reviews. Check late search evidence and `unresolved_objections` before endorsing any interpretation. Challenge each proposed promotion, demotion and keep. Disclose overlap on bundled assignments and hold any affected comparison. Record a recusal with an explanation, compromised exposure and empty `checks`. No reviewer may certify their own work.

**Worker contract.** Keep first readings free of other instructions. For specialist work give the assigned question, relevant excerpts or allowed paths, expected evidence and return schema. Read only the assigned specialist's substantive rubric, including its scope, anti-cherry-picking rules and `adjacent_insight` allowance. The coordinator manages specialist reporting, subdivision, validation and feedback. Independent workers perform the verification. Workers return one structured response. Ignore nested launch and file-writing instructions in individual rubrics. Use host-specific read-only workers or `TypeName: self` with a read-only brief for visual or online checks. `NEEDS_TOP_LEVEL_SELF_REVIEW` is handled by the allocated final wave. Never invent a reviewer or a test. Give each worker a distinct task, including when a small manuscript has fewer blocks than workers. Reallocate duplicate topics to distinct falsification attempts or checks on source files.

**Finalisation.** After Wave 8, publish the independently supported subset at the run root. Preserve the reviewed findings and tables, even in a zero-card report. Complete the [joint editorial assessment](../../shared/references/deep_review.md#5-editorial-priorities) in `deep/priorities.json` and the scientific choice in `deep/strategy.json` before `review-finish`. Recheck with `review-finish --check` and `python3 "<plugin_dir>/shared/scripts/report_tools.py" inventory --reports-dir "<run_dir>" --strict --triage-md` with each live `--manuscript` and applicable `--external` file.

Lead with one author decision brief in `deep/SUMMARY.md`. Trace the leading case and strongest rival to the same claims used for alternatives, placement, quantities and tests. Exclude unsupported conclusions and propagate holds through prerequisites. Link `deep/POSITIONING.md`, `deep/CONTRIBUTION.md` and `deep/COMPREHENSION.md`. Identify the earliest lost connection. Keep a clear reading distinct from scientific support. Neither a section pass nor zero recommendations overrides a failed or inconclusive story.

Show assignments and workers separately, coverage gaps, blockers, cost, chapter moves, unresolved disputes, nulls and dispositions. Link `deep/PLACEMENT.md`, `deep/CLARITY.md` and the reports. An empty set of actionable recommendations is valid.

Apply [claim checks and the four-way paper comparison](../../shared/references/adjudication.md) in every new run. Include the independent findings and any coverage gaps in the decision brief. See [migration](../../shared/references/migration.md) only for historical records. Genuine optional feedback goes to `<run_dir>/skill_feedback/ms-review.md` only when permitted.
