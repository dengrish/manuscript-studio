# Comparing Manuscript Studio releases

Run these checks with Python 3.9 or later and the standard library from a checkout
containing this directory. Give **trusted local plugin roots in chronological order**.
Each root must contain `plugin.json` and `shared/scripts/report_tools.py`. The
runner uses the supplied paths in order, even if two builds report the same version.

```sh
python3 -B benchmarks/history.py ../studio-021 ../studio-022 ../studio-023 .
python3 -B benchmarks/history.py ../studio-023 . --json > comparison.json
python3 -B benchmarks/history.py . --only format/ --only backup/ --jobs 1
```

The first command prints a tab-separated matrix to stdout. Summary counts and
diagnostics go to stderr. JSON includes those counts and per-case notes. A
nonzero exit is expected when comparing a build with a retired writer.

* **0** means the latest build passed or explicitly declined only cases allowing
  a safe refusal. Check the refused rows to see what the user can actually do.
* **1** means the latest build has a failure, an absent option or a retired
  capability. A removed writer cannot earn credit for successfully fixing edits.
* **2** indicates a bad invocation, unusable checkout or a probe error anywhere.
  Investigate that run before drawing conclusions.

## Reading a row

The column labels contain the input number and declared version. **First failure**
is the earliest supplied build with a reproduced defect. For a failure already
present in the oldest tested version, its origin may predate the series. The
same limitation applies when earlier versions lack the tested feature. A review
date alone says nothing about when an issue first appeared.

| State | Interpretation |
|---|---|
| PASS | The checked behavior met the fixture's expectation, including positive controls. |
| FAIL | A tested property failed, including an unjustified refusal of a required edit. |
| REFUSED | The CLI declined a case permitting refusal with a diagnostic and unchanged inputs. |
| RETIRED | The CLI explicitly reported removal of automatic writing and left the inputs intact. |
| ABSENT | The audit help lacks the requested strict formatting option. No substitute mode was scored. |
| ERROR | A command crashed, timed out, or could not be interpreted by the probe. |

The last column compares the final two builds. A failure followed by a pass is
**fixed**, repeated failure **remains**, and a pass or safe refusal followed by
failure is a **regression**. A new failure without a comparable predecessor is
**first observed**. A failure followed by a safe refusal is **contained**. The
other statuses report the latest state. Inspect earlier columns for intermediate
changes, or rerun with the release of interest last. Counts refer to test rows,
including multiple probes of one issue. They do not measure error prevalence.

## Coverage and isolation

[Fixtures](cases.py) reproduce public CLI examples from the 0.21–0.23 audits.
For example, compare `write/ci-for` with `write/ci-of`, and `write/dollar-code`
with `write/indented-code`. The strict audit pairs use supplied edits independently
of the writer. Both modes check inequalities, changed assignments, concentration
denominators and table header units. Author declarations are tested only in
formatting mode. The supplement uses a third-level heading after the main
bibliography because this boundary matters for section scope.

* Preview is expected to leave all manuscripts intact and give the right
  mapping for an explicit citation control. Writer tests inspect actual draft
  and supplement bytes for refusals, targeted content and strict cross-references
  on success. A successful preview alone cannot establish that a write was safe.
* List nesting checks distinguish unchanged list items from a result moved
  under a different group or detached from a list. A literal markup probe
  checks that formatting cannot turn escaped text into a hidden negation.
  Approval checks vary author decisions on the requested experiment or its
  prerequisite. Planning must allow the approved controls and refuse either
  veto without creating a plan.
* A normal backup must restore two changed files byte-for-byte, with a read-only
  preview. A repeated file option must preserve both files or be declined before
  a manifest is created.
* The [runner](history.py) invokes each checkout's public CLI as separate
  subprocesses with a temporary working directory, home, configuration location
  and synthetic input files. No live manuscript, installation, Git, network or
  third-party dependency is needed. The checkout receives the caller's OS
  privileges. A temporary home is **not a security sandbox**. Use trusted trees,
  ordinary local permissions and the same account and interpreter for comparisons.
  Older CLIs may edit the disposable files. Newer builds can be read-only for
  renumbering while still allowing snapshot and restore.
* The checks cover selected source spans and outcomes. They do not establish
  general Markdown fidelity, rendered appearance, workflow approval integrity
  or transaction safety during interruptions. Keep the release's full unit
  tests and human review separate.

## Adding a regression

Give each probe a stable case name. Add before/after texts and a blocking
expectation in `AUDITS` or `FORMAT_ONLY`. Add a protected sentence in
`CITATIONS` or a custom edit predicate in `writes()`. Include a positive
control, then rerun the same cases across old and new builds. For a new command
add a probe to `suite()` and return a state plus a short reason. Probe errors
must remain distinct from expected rejections. Never infer the outcome from a
version string.
