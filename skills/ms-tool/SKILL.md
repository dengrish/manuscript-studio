---
name: ms-tool
description: >-
  Read-only software quality, bug, reproducibility, and manuscript-alignment
  audit for computational tools, Python/R packages, CLIs, pipelines, or model
  repositories released alongside a Markdown scientific manuscript. Checks
  code-to-Methods alignment, default-parameter drift, edge-case bugs, genomic/
  scientific pitfalls, hardcoded paths/secrets, installability, tests, tutorials,
  and Code Availability parity. Writes 10_tool_audit.md in the active run
  folder under manuscript_reports/ after independent code-level self-review.
  Never edits code or manuscript files.
---

# `/ms-tool` — Computational Tool Bug, Reproducibility & Manuscript-Alignment Audit

Audit the **computational tool, package, CLI, pipeline, or pretrained model repository** released alongside a computational biology manuscript—catching real software bugs, silent misalignment between code defaults and Methods/Results prose, installability/packaging failures, hardcoded local paths, and reviewer-facing usability blockers. **Strictly read-only on manuscript and codebase files.**

*(Distinct from `/ms-scrutinize`, which audits the paper's statistical analyses and experiment scripts: `/ms-tool` audits the released software artifact that external users and referees will install and run.)*

*(Resolve `<plugin_dir>` via `realpath` two levels above this `SKILL.md` so symlinks in `~/.claude/skills/` or `~/.codex/skills/` reach `<plugin_dir>/shared/...`; see `report_contract.md` §0 for Antigravity, Claude Code, and Codex tool mappings.)*

Read [report_contract.md](../../shared/references/report_contract.md) (§§0–2, §5) and [venue_guides.md](../../shared/references/venue_guides.md) before starting.

## Guardrails

1. **Read-Only on Manuscript & Tool Repo:** Write ONLY `<run_dir>/10_tool_audit.md` (plus optional `<run_dir>/skill_feedback/ms-tool.md` per `report_contract.md` §5, where `<run_dir>` is passed by `/ms-studio`/`/ms-review` or initialized standalone via `report_tools.py init-run`). Never edit source code, configs, `README.md`, or manuscript files (fixes execute in `/ms-synthesize` after Gate 1 approval).
2. **Zero-Side-Effect Read-Only Execution:** Before running any read-only check (`pytest`, `--help`, version/import checks), inspect `pyproject.toml`/`pytest.ini`/`tests/` for side effects (coverage files, fixture writes, weight downloads) and check `git status --porcelain` before and after. Always run Python/pytest with `PYTHONDONTWRITEBYTECODE=1 pytest -p no:cacheprovider -o addopts=""` and route any temporary test outputs to `/tmp` so zero `.pytest_cache/`, `__pycache__/`, or `.coverage` artifacts mutate the tool repository. Never install into global environments or launch long/expensive compute.
3. **Zero Speculative Bug Reports:** Every bug or code–manuscript mismatch MUST cite exact file paths, line numbers, and verbatim quotes from both the tool code and the manuscript.

## Procedure

### Step 1 — Discover Manuscript Claims & Tool Repository Scope
1. Locate `draft.md` (or `*.template.md`), `SUPPLEMENTARY*.md`, `METHODS`, `Code Availability`, and the accompanying tool repository/directory (`src/`, `pyproject.toml`/`setup.py`/`DESCRIPTION`, `environment.yml`/`requirements.txt`/`Dockerfile`, CLI entrypoints, `README.md`, `tests/`, example data/tutorials, model weight download scripts).
2. Resolve `<run_dir>` (provided by `/ms-studio`/`/ms-review`, or standalone via `python3 "<plugin_dir>/shared/scripts/report_tools.py" init-run --reports-root "<manuscript_dir>/manuscript_reports" --agent "<antigravity|claude|codex>" --model "<active_model_id>" --label ms-tool` per `report_contract.md` §1) and generate exact manuscript SHA-256 frontmatter hashes via `python3 "<plugin_dir>/shared/scripts/report_tools.py" hash <manuscript_files...>`. Also record the tool repository path (`tool_repo: "<path>"`), current `git rev-parse HEAD` SHA (`tool_git_head: "<sha>"`), and boolean dirty state (`tool_git_dirty: true|false`, derived from whether `git status --porcelain` is non-empty—never paste raw multi-line `git status` output into YAML frontmatter) so `/ms-synthesize` can detect tool-repo drift between audit and synthesis.
3. Extract every manuscript claim about the tool:
   - Algorithm steps, model architecture, statistical formulas, and filtering thresholds;
   - Claimed default hyperparameters, CLI flags/subcommands, supported input/output formats;
   - Claimed software/dependency versions, hardware/GPU requirements, runtime/memory scaling, license, and Code/Model Availability URLs/DOIs.

### Step 2 — 6-Axis Computational Tool Audit
Inspect the actual tool code, configs, docs, and tests across all six axes:

1. **Manuscript ↔ Tool Alignment & Default-Parameter Drift (CRITICAL):**
   - Compare every equation, preprocessing filter, normalization, model hyperparameter, and statistical test described in Methods/Results against the actual implementation.
   - Flag **silent default mismatches** (e.g., manuscript states `FDR < 0.05` or `min_len = 80 aa`, while the CLI/API defaults to `0.10` or `50`).
   - Flag **phantom or stubbed features** (modes, flags, or outputs described in the manuscript/README that are unimplemented, broken, or named differently).
   - Flag **result-affecting bugs** explicitly inside the card's **`Action`** text (`Affects manuscript numbers: yes/no`, never as a standalone top-level bullet) so `/ms-synthesize` knows whether Stage 1 re-benchmarking is required!
2. **Core Logic Bugs & Scientific Computing Pitfalls:**
   - Edge cases: empty inputs, single-sample inputs, missing/NaN/Inf values, zero-variance/zero-division, silent exception swallowing (`except Exception: pass`), silent `None` fallbacks;
   - Domain/bioinformatics traps: 0-based vs. 1-based coordinate off-by-one bugs (BED vs. GFF/VCF/FASTA), strand/reverse-complement handling, sequence case/ambiguous-base handling (`N`, `X`, `*`), header/ID parsing edge cases, silently dropped malformed records;
   - Numerical & statistical stability: log-of-zero, overflow/underflow, unseeded RNGs / non-determinism, optimizer non-convergence silently ignored, multiprocessing race conditions or non-atomic file writes;
   - Data leakage or evaluation coupling: hardcoded dataset-specific column names, species assumptions, or test-set scalers baked into inference code.
3. **Installability, Packaging & Dependency Hygiene:**
   - Check `pyproject.toml` / `setup.py` / `environment.yml` / `requirements.txt` / `Dockerfile` / `DESCRIPTION` for missing dependencies, broken entrypoints (`console_scripts`), unpinned breaking major versions, OS/CUDA assumptions, or import errors.
   - Check whether pretrained model weights / reference databases have clean, documented, checksum-verified download mechanisms (no broken URLs or missing private-bucket instructions).
4. **CLI / API Usability, Documentation & Minimal Tutorial:**
   - Run `<tool> --help` (read-only) and verify CLI flags, defaults, and example commands in the repo `README.md` match actual code and manuscript descriptions.
   - Verify a **minimal runnable example / tutorial** (tiny test input + expected output + approximate runtime) exists so a reviewer can verify installation in `<5` minutes.
   - Check error messages when given invalid inputs (fail loudly with actionable guidance vs. cryptic tracebacks).
5. **Test Suite & Reproducibility Verification:**
   - Inspect existing `tests/` (and run them read-only if fast & safe) to check pass/fail status, coverage of core scientific invariants (not just trivial smoke tests), and deterministic seed reproducibility.
   - Flag critical untested paths (core scoring/inference/statistical functions with zero unit tests).
6. **Release Hygiene, Security & Code Availability Parity:**
   - Scan for leaked local/private paths (`/home/...`, `/mnt/disks/...`, `/Users/...`, private GCS/S3 buckets), hardcoded tokens/credentials, dead scratch/debug scripts, or bloated binary artifacts accidentally committed to git.
   - Verify `LICENSE` file matches the manuscript's `Code Availability` statement, check for `CITATION.cff` / citation section, release version/tag/Zenodo archival readiness, and confirm zero raw internal run IDs (`exp042`) leak into user-facing CLI outputs.

### Step 3 — Emit Alignment Matrix & Recommendation Cards
1. Include two compact tables in the report:
   - **Manuscript ↔ Tool Alignment Matrix:** `| Manuscript Claim / Parameter (Section) | Tool Implementation (File:Line) | Match Status (MATCH / DRIFT / BUG / MISSING) | Affects Paper Numbers? |`
   - **Release Readiness Scorecard:** `Packaging/Install`, `Core Correctness`, `CLI & Docs`, `Minimal Example`, `Tests`, `Hygiene & License` (`READY` / `NEEDS_FIX` / `BLOCKER`).
2. Emit structured Recommendation Cards (`[TOOL-01]`, `[TOOL-02]`, ...) per [report_contract.md](../../shared/references/report_contract.md) using categories:
   - `tool_bug` *(state `Affects manuscript numbers: yes/no` explicitly inside **Action**, plus whether Stage 1 re-benchmarking is needed)*
   - `manuscript_tool_mismatch`
   - `default_param_drift`
   - `hardcoded_path_or_leak`
   - `install_packaging`
   - `cli_docs_tutorial`
   - `reproducibility_test_gap`
   - `release_hygiene`
   - `adjacent_insight` *(optional, 0–3 cap per `report_contract.md` §2C)* — High-leverage cross-cutting opportunity surfaced from inspecting the software repo (e.g., an under-emphasized scaling strength, existing repo benchmark/plot suited for `Fig. 1`, or positioning shift).

### Step 4 — Mandatory Independent Self-Review Pass
Invoke a **fresh subagent instructed strictly read-only** (`invoke_subagent`, TypeName `self` with an explicit "Strictly read-only: do not modify any files" prompt whenever external model-weight/Zenodo download URLs were checked, else `research`, Role `Software Bug & Alignment Verifier`) with the draft report, manuscript paths, and tool repo paths to audit every `[TOOL-*]` card:
1. **Line-by-Line Code Verification:** Re-read every cited tool file and line range to confirm every reported `tool_bug`, `default_param_drift`, and `manuscript_tool_mismatch` is genuinely real (check upstream callers, config files, and wrapper functions—drop all false positives!).
2. **Impact Classification Check:** Confirm every bug tagged as affecting manuscript numbers genuinely alters reported results (vs. affecting only external CLI users).
3. **Practicality Check:** Drop pedantic style nitpicks (e.g., linting preferences) that do not affect correctness, reproducibility, usability, or reviewer trust.

Apply verifier edits, append `## Self-Review Audit Log`, write `<run_dir>/10_tool_audit.md`, and validate:
```bash
python3 "<plugin_dir>/shared/scripts/report_tools.py" validate "<run_dir>/10_tool_audit.md"
```
