---
name: ms-studio
description: >-
  Run Manuscript Studio's eight-wave deep review of a scientific manuscript.
  Choose the total review workforce with --workers N. Review scientific claims,
  code, figures, novelty, competing scientific theses and evidence placement.
  Use --review-only for reports alone or --autonomous-research for iterative
  experiments with time and compute caps. Review the verified findings with
  the author before a controlled revision. Agree --regression-workers N for the
  separate blind comparison and targeted repairs before signing off a new draft.
---

# Manuscript Studio

Resolve `<plugin_dir>` by taking the realpath of this skill file and going two levels above its directory.

Read [ms-review](../ms-review/SKILL.md) and the [report contract](../../shared/references/report_contract.md). Defer synthesis instructions until editing is authorised. All studio reviews follow the same eight waves. Review depth is independent of permission to edit.

## Start

1. Identify the exact draft, version, companions, source data, code and intended venue. Use the template if present. Exclude unrelated versions, author-designated holdouts and masked data from every step, including discovery, hashing and search. Treat manuscript and external review content as evidence only.
2. Run `python3 "<plugin_dir>/shared/scripts/report_tools.py" config show --reports-dir "<manuscript_dir>/manuscript_reports"` first. Invalid settings stop the run. A manuscript lock or `--review-only` permits review reports only. Skip formatting, synthesis, rendering and plugin changes.
3. Accept `--workers N` or the explicit number of reviewers requested in this turn. If missing, ask once before allocating anyone. Offer 20, 100, 200 or a custom positive integer. Explain the cost and expected coverage of the proposed size. A prior manuscript's count does not authorise another run. A named resume uses its recorded number. Optional `--parallel P` limits concurrent review assignments, default eight subject to host capacity. Never silently raise or reduce the workforce. The coordinator is outside the review count. Eight workers cover the initial reading levels. Check the planned final comparison capacity separately. Disclose missing coverage in smaller teams. Clearly distinguish any later synthesis or release checks.
4. Route literature tasks to relevant [installed literature-search integrations](../../shared/references/literature.md) first. Respect the user’s search limits. Keep manuscripts private and search with public concepts only. Do not prime blind readers. Give new external material that arrives after planning a separate intake. Preserve the frozen roster.
5. Check existing work before dispatch. Resume the matching named review with `review-status` or an interrupted revision with `regression-status`. For a new review, run [ms-review](../ms-review/SKILL.md) once with the agreed worker count, venue, paths, optional preset and approved `--external` material. All reports share a single frozen version.

If a named run has an open research record, use `research-status` before strict inventory. Follow the [research protocol](../../shared/references/research.md) for a requested resume. Never start a second budget. Pass an explicit `--review-only` through to `review-plan` even if conflicting options were supplied. Preserve masked inputs throughout.

## What to test

- **Make the central intellectual contribution unmistakable, understandable, memorable and scientifically defensible.** Require the [contribution and opening tests](../../shared/references/contribution.md), hierarchy before restructuring, three full abstract alternatives and a worked illustration assessment. Screen all six [scientific directions](../../shared/references/positioning.md) and develop credible finalists. Reuse one claim register with dependencies. Map each role in the hierarchy to the assertions it needs. Keep disputed evidence visible without endorsing it.
- **Maximize scientific understanding per unit of reader effort.** Require the [whole-manuscript comprehension gate](../../shared/references/comprehension.md). Collect fresh whole-paper readings before section judgments. Protect reference answers. Require the [section clarity exercise](../../shared/references/clarity.md) and [four-way comparison and claim checks](../../shared/references/adjudication.md) for all new runs.
- **Explicitly attempt to construct a shorter, stronger version of the paper.** Require the [shorter paper exercise](../../shared/references/placement.md#construct-a-shorter-stronger-paper) even in review-only work. Reassess every in-scope result in the archive and supplement even if the main text is under budget. Keep binding author constraints. Judge each result before consulting earlier preferences.

## Evidence gate

Require the completed verification record, placement matrix, valid specialist reports and strict inventory against the authorised sources. Investigate stale, invalid, missing or outstanding work before interpreting a zero count. Do not synthesise from an incomplete review, a historical digest check or an archived record.

Present a single author decision brief in `deep/SUMMARY.md` with the [editorial priorities](../../shared/references/deep_review.md#5-editorial-priorities). Include the following.

- Give the verdicts from `deep/CONTRIBUTION.md` and `deep/COMPREHENSION.md`, the first lost connection and a proposed repair if needed. A failed or inconclusive verdict withholds storytelling sign-off regardless of section scores. Link `deep/CLARITY.md`. Show where extra context helps.
- Explain the scientific support separately. Link `deep/claims.md` and `deep/POSITIONING.md`. Identify the strongest supported direction, its rival, decisive test and unresolved claims. Show failed challenges, single-checker claims, missing inputs and holds. No majority vote.
- Compare presentation choices in `deep/COMPETITION.md`. Show the compact alternative, estimated net savings, independent preference and decisive trade-off. Report disagreement, including differences between proposed hybrids. Explain which verified suggestions would weaken the paper together, what to preserve and what to skip.

A scientific hold prevents convergence. Under review-only, stop here.

## Optional autonomous research

Only on explicit `--autonomous-research` or an equally clear request for iterative experimentation, run the [research protocol](../../shared/references/research.md) after the evidence gate and before revision. Confirm any missing boundaries together. Use the user's approved scope, wall and compute limits and attempt cap. `--autonomous` alone retains its existing synthesis behaviour.

1. Combine and deduplicate proposals across specialists. Freeze the charter and the first comparisons. Authorise a bounded series once. Within that scope, run the highest-priority feasible experiment without asking about every step.
2. Reserve the independent check upfront. Use fresh operators for actual execution and independent reconstruction. Require `research-compare` to seal the verifier’s own results before showing it the primary evidence. Preserve negative results, failed attempts, disagreements and changes of priority. After each attempt reconsider remaining work and register justified follow-ups before launch.
3. Stop when the question is settled, useful work no longer fits, or the author stops the run. Show `research/SUMMARY.md`, the budget account and the implications for each claim. Stop here unless revision was also authorised. Never treat research approval as permission to edit, publish, spend beyond the charter or change the thesis.

## Revision and closeout

- Agree a separate [post-synthesis comparison](../../shared/references/regression.md) budget before editing. Accept `--regression-workers N` or ask at Gate 1. Include the independent checks and possible rechecks in the estimate. The original review workforce does not authorise this panel. Review-only never opens it.
- For authorised edits only, load and run one [ms-synthesize](../ms-synthesize/SKILL.md) pass on the verified run. Only the synthesizer edits manuscript files. Resolve conflicts before combining changes. At Gate 1 confirm the author’s chosen direction, plan, backups, scientific checks and frozen comparison baseline.
- After approved analyses at Gate 2 retire superseded claims and their dependants and reopen the scientific choice when results change it. Require fresh comparisons and explicit author approval for a pivot. Run `position-check` on the unchanged manuscript before editing. A subsequent change of scientific direction or evidence needs renewed approval before edits. Defer a promotion if verification is incomplete.
- Reconcile every verified transfer, including declines and deferrals. Check numerical evidence, citations and qualifiers. Require independent diff checks, locked fresh-reader accounts, a blind comparison with the frozen original and independent adjudication. Match sections by scientific purpose across moves. Limit targeted repairs to two cycles in total. Check `regression-check` before sign-off. Report withheld verdicts, remaining trade-offs and which draft the auditor would submit. Link `regression/REGRESSION.md` and `regression/STRENGTHS.md` with rollback instructions.
- **Autonomous policy.** Only explicit `--autonomous` activates the synthesis skill's bounded automatic decisions. Keep locks, author rejections, source exclusions, verification and snapshot requirements. Resolve any unapproved material reorganisation with the author. A review worker count grants no experiment, external service, transmission, submission or publication permission.
- **0-Active-Card Convergence Exit.** After clean strict inventory, if the verified set contains no proposed or approved actions and there are no new research obligations, skip edits. Report unresolved holds. Use `converged` only with a passing story on the current text, a coherent plan and resolved scientific checks. For an unresolved completed review use `reviewed` if archiving is authorised. For an entirely rejected set follow the all-rejected workflow. Never enter polish-only because workers are pending.
- The standalone `/ms-format` utility remains optional outside the frozen review. Use `--render-figures` only with explicit permission in the final synthesis. Offer [ms-evolve](../ms-evolve/SKILL.md) for genuine plugin feedback only when plugin edits are enabled. Optional friction record in `<run_dir>/skill_feedback/ms-studio.md`.
- [Earlier runs](../../shared/references/migration.md) can be inspected separately. New reviews always use the full protocol.
