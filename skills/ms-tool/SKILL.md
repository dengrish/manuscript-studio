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

Audit the **computational tool, package, CLI, pipeline, or pretrained model repository** released alongside a scientific manuscript—catching real software bugs, silent misalignment between code defaults and Methods/Results prose, installability/packaging failures, hardcoded local paths, and reviewer-facing usability blockers. **Strictly read-only on manuscript and codebase files.**

*(Distinct from `/ms-scrutinize`, which audits the paper's statistical analyses and experiment scripts: `/ms-tool` audits the released software artifact that external users and referees will install and run.)*

Resolve `<plugin_dir>` from the realpath of this skill file, two levels above its directory (`Path(skill_file).resolve().parents[2]`). See `report_contract.md` §0 for tool mappings.

Read [the shared review and standalone procedure](../../shared/references/specialists.md) first. Use only the assigned rubric during coordinated work.

Read [report_contract.md](../../shared/references/report_contract.md) (§§0–2, §5) and [venue_guides.md](../../shared/references/venue_guides.md) before starting.

## Guardrails

1. **Read-Only on Manuscript & Tool Repo:** Write ONLY `<run_dir>/10_tool_audit.md` (plus optional `<run_dir>/skill_feedback/ms-tool.md` per `report_contract.md` §5). Never edit source code, configs, `README.md`, or manuscript files (fixes execute in `/ms-synthesize` after Gate 1 approval).
2. **Read-only testing.** Inspect entry points, imports, fixtures, plugins and configuration for side effects before even a help or version command. Use an authorised isolated scratch copy with writes, caches and temporary outputs confined there. Disable unapproved network access. For pytest use `PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest -p no:cacheprovider -o addopts=""` where appropriate and record disabled dependencies. Flags alone do not ensure isolation. Check source state before and after. If safety, scope or dependencies are uncertain, inspect statically and mark execution untested. Never install globally or launch expensive jobs.
3. **Evidence.** Cite exact paths and lines for a bug and both sources for a claimed mismatch. Redact secrets and sensitive paths from all evidence. Distinguish an observed defect from a suspected risk. For a disputed published algorithm or claimed baseline use the [literature protocol](../../shared/references/literature.md) after blind checks lock. Use relevant installed integrations first, public concepts only and no duplicate novelty search. Verify software releases separately against the official versioned code or documentation.

## Procedure

### Step 1 — Discover Manuscript Claims & Tool Repository Scope
1. Locate `draft.md` (or `*.template.md`), `SUPPLEMENTARY*.md`, `METHODS`, `Code Availability`, and the accompanying tool repository/directory (`src/`, `pyproject.toml`/`setup.py`/`DESCRIPTION`, `environment.yml`/`requirements.txt`/`Dockerfile`, CLI entrypoints, `README.md`, `tests/`, example data/tutorials, model weight download scripts).
2. Record `tool_repo`, `tool_git_head` (the commit if available), boolean `tool_git_dirty` where known and the tested artifact version without embedding raw status output. Distinguish the release from a dirty working copy. Under the read-only safeguards, follow the public instructions alone in scratch space to attempt to reproduce one meaningful manuscript result. Record dependencies, versions, input provenance, commands, expected and actual output, and a failure case. Check missing or malformed inputs. If setup, installation, network access or execution is unavailable or unauthorised, mark the exact step untested.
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
   - Flag **result-affecting bugs** explicitly inside the card's **`Action`** text (`Affects manuscript numbers: yes/no`, never as a standalone top-level bullet) to guide Stage 1 re-benchmarking. If impact is unknown, record the gap and propose a verification step before signing off either answer.
2. **Core Logic Bugs & Scientific Computing Pitfalls:**
   - Edge cases: empty inputs, single-sample inputs, missing/NaN/Inf values, zero-variance/zero-division, silent exception swallowing (`except Exception: pass`), silent `None` fallbacks;
   - Domain/bioinformatics traps: 0-based vs. 1-based coordinate off-by-one bugs (BED vs. GFF/VCF/FASTA), strand/reverse-complement handling, sequence case/ambiguous-base handling (`N`, `X`, `*`), header/ID parsing edge cases, silently dropped malformed records;
   - Numerical & statistical stability: log-of-zero, overflow/underflow, unseeded RNGs / non-determinism, optimizer non-convergence silently ignored, multiprocessing race conditions or non-atomic file writes;
   - Data leakage or evaluation coupling: hardcoded dataset-specific column names, species assumptions, or test-set scalers baked into inference code.
3. **Installability, Packaging & Dependency Hygiene:**
   - Check `pyproject.toml` / `setup.py` / `environment.yml` / `requirements.txt` / `Dockerfile` / `DESCRIPTION` for missing dependencies, broken entrypoints (`console_scripts`), unpinned breaking major versions, OS/CUDA assumptions, or import errors.
   - Check whether pretrained model weights / reference databases have clean, documented, checksum-verified download mechanisms (no broken URLs or missing private-bucket instructions).
4. **CLI / API Usability, Documentation & Minimal Tutorial:**
   - If safe in isolation, run `<tool> --help` and verify CLI flags, defaults, and example commands in the repo `README.md` match actual code and manuscript descriptions.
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

### Independent Self-Review checks

1. **Line-by-Line Code Verification:** Re-read every cited tool file and line range to confirm every reported `tool_bug`, `default_param_drift`, and `manuscript_tool_mismatch` is genuinely real (check upstream callers, config files, and wrapper functions—drop all false positives!).
2. **Impact Classification Check:** Confirm every bug tagged as affecting manuscript numbers genuinely alters reported results (vs. affecting only external CLI users).
3. **Practicality Check:** Drop pedantic style nitpicks (e.g., linting preferences) that do not affect correctness, reproducibility, usability, or reviewer trust.
