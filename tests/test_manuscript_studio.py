#!/usr/bin/env python3
"""Automated regression & packaging test suite for manuscript-studio."""

from __future__ import annotations

import contextlib
import datetime as dt_mod
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = PLUGIN_ROOT / "shared" / "scripts"
REPORT_TOOLS = SCRIPTS_DIR / "report_tools.py"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import ms_core  # noqa: E402  # type: ignore[import-not-found]
import ms_reports  # noqa: E402  # type: ignore[import-not-found]
import report_tools  # noqa: E402  # type: ignore[import-not-found]

ALLOWED_PLUGIN_FIELDS = {
    "name",
    "displayName",
    "version",
    "description",
    "logo",
    "suggestedPrompts",
    "author",
    "homepage",
    "repository",
    "disabled",
}

EXPECTED_SKILLS = [
    "ms-novelty",
    "ms-structure",
    "ms-prune",
    "ms-scrutinize",
    "ms-expand",
    "ms-rescue",
    "ms-figures",
    "ms-consistency",
    "ms-peer-review",
    "ms-tool",
    "ms-open",
    "ms-ingest",
    "ms-studio",
    "ms-review",
    "ms-format",
    "ms-synthesize",
    "ms-evolve",
]

SPECIALIST_SKILLS = [
    s for s in EXPECTED_SKILLS if s not in {"ms-studio", "ms-review", "ms-format", "ms-synthesize", "ms-evolve"}
]


_TEST_GLOBAL_CONFIG = str(Path(tempfile.gettempdir()) / f"ms_studio_test_nonexistent_cfg_{os.getpid()}.json")


_AGENT_ENV_VARS = (
    "MS_STUDIO_AGENT",
    "MS_STUDIO_MODEL",
    "CLAUDECODE",
    "CLAUDE_CODE",
    "CLAUDE_CODE_ENTRYPOINT",
    "ANTHROPIC_MODEL",
    "CLAUDE_MODEL",
    "CODEX_CI",
    "CODEX_SANDBOX",
    "CODEX_THREAD_ID",
    "OPENAI_CODEX",
    "CODEX_MODEL",
    "OPENAI_MODEL",
    "ANTIGRAVITY_AGENT",
    "GEMINI_CLI",
    "GEMINI_MODEL",
)


def run_cli(*args: str, env_override: dict[str, str] | None = None) -> types.SimpleNamespace:
    env = os.environ.copy()
    for k in _AGENT_ENV_VARS:
        env.pop(k, None)
    env["MS_STUDIO_GLOBAL_CONFIG"] = _TEST_GLOBAL_CONFIG
    if env_override:
        env.update(env_override)
    out_buf = io.StringIO()
    err_buf = io.StringIO()
    with mock.patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
        try:
            rc = report_tools.main(list(args))
        except SystemExit as exc:
            code = exc.code
            rc = code if isinstance(code, int) else (0 if code is None else 1)
    return types.SimpleNamespace(returncode=rc, stdout=out_buf.getvalue(), stderr=err_buf.getvalue())


def preview_fixture(*args, **kwargs):
    """Inspect an in-memory proposal, then seed a synthetic follow-up fixture.

    The CLI itself must leave every input untouched. Existing idempotence and
    preflight tests check the hypothetical second state as well. This adapter
    is confined to disposable unittest fixtures and is never part of the CLI.
    """
    import ms_renumber
    if "--dry-run" in args:
        return run_cli(*args, **kwargs)
    assert args[0] == "renumber"
    seen = {}
    locations = ms_renumber._locations

    def capture(before, after):
        for path, text in before.items():
            relative = path.resolve().relative_to(Path(tempfile.gettempdir()).resolve())
            if len(relative.parts) < 2 or not relative.parts[0].startswith("tmp") or path.is_symlink():
                raise AssertionError("Only temporary unittest fixtures are allowed")
            raw = path.read_bytes()
            if raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n") != text:
                raise AssertionError("Preview changed an input")
            seen[path] = raw, after[path]
        return locations(before, after)

    with mock.patch.object(ms_renumber, "_locations", capture):
        result = run_cli(*args, "--dry-run", **kwargs)
    if not result.returncode:
        for path, (raw, text) in seen.items():
            if path.read_bytes() != raw:
                raise AssertionError("Preview modified a file")
            if b"\r\n" in raw:
                text = text.replace("\n", "\r\n")
            encoding = "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8"
            if text.encode(encoding) != raw:
                path.write_bytes(text.encode(encoding))
    return result


class TestPluginPackaging(unittest.TestCase):
    def test_plugin_json_schema(self) -> None:
        pj = json.loads((PLUGIN_ROOT / "plugin.json").read_text(encoding="utf-8"))
        unknown = set(pj.keys()) - ALLOWED_PLUGIN_FIELDS
        self.assertEqual(unknown, set(), f"Unknown top-level fields in plugin.json: {unknown}")
        if (PLUGIN_ROOT / ".codex-marketplace-install.json").is_file():
            self.assertRegex(PLUGIN_ROOT.name, r"^\d+\.\d+\.\d+$")
            self.assertEqual(pj["name"], PLUGIN_ROOT.parent.name)
        # A custom checkout directory is valid. The marketplace and manifests define the ID.
        marketplace = json.loads((PLUGIN_ROOT/".agents/plugins/marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(pj["name"], "manuscript-studio")
        self.assertEqual(pj["name"], marketplace["plugins"][0]["name"])
        for folder in (".codex-plugin", ".claude-plugin"):
            self.assertEqual(pj["name"], json.loads((PLUGIN_ROOT/folder/"plugin.json").read_text(encoding="utf-8"))["name"])
        self.assertRegex(pj["name"], r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
        self.assertTrue((PLUGIN_ROOT / pj["logo"]).is_file(), "Logo path missing")
        self.assertLessEqual(len(pj.get("suggestedPrompts", [])), 3)
        self.assertGreaterEqual(len(pj.get("suggestedPrompts", [])), 1)

    def test_no_always_on_rules(self) -> None:
        self.assertFalse((PLUGIN_ROOT / "rules").exists(), "manuscript-studio should ship with no always-on rules/")

    def test_all_skills_valid_frontmatter_and_links(self) -> None:
        skills_dir = PLUGIN_ROOT / "skills"
        found = sorted(p.name for p in skills_dir.iterdir() if p.is_dir())
        self.assertEqual(found, sorted(EXPECTED_SKILLS))

        for sname in EXPECTED_SKILLS:
            skill_md = skills_dir / sname / "SKILL.md"
            self.assertTrue(skill_md.is_file(), f"Missing {skill_md}")
            text = skill_md.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("---\n"), f"{sname}: missing YAML frontmatter")
            fm_end = text.find("\n---\n", 4)
            self.assertGreater(fm_end, 0, f"{sname}: unclosed YAML frontmatter")
            fm = text[4:fm_end]
            self.assertRegex(fm, rf"(?m)^name:\s*{re.escape(sname)}\s*$", f"{sname}: frontmatter name mismatch")
            self.assertIn("description:", fm)

            for m in re.finditer(r"\[[^\]]+\]\((\.\./[^)#]+)\)", text):
                rel = m.group(1)
                resolved = (skill_md.parent / rel).resolve()
                self.assertTrue(resolved.is_file(), f"{sname}: broken relative link '{rel}' -> {resolved}")

            if sname in SPECIALIST_SKILLS:
                self.assertIn("Self-Review", text, f"{sname}: missing mandatory self-review step")
                self.assertIn("../../shared/references/specialists.md", text)
                self.assertNotIn("invoke_subagent", text)

    def test_contract_regression_guards(self) -> None:
        shared = (PLUGIN_ROOT/"shared"/"references"/"specialists.md").read_text(encoding="utf-8")
        self.assertIn("validate", shared)
        self.assertIn("report_tools.py", shared)
        nov = (PLUGIN_ROOT/"skills"/"ms-novelty"/"SKILL.md").read_text(encoding="utf-8")
        self.assertIn("4-Level Citation Verification", nov)
        self.assertNotIn("2024–2026", nov)
        # M9/M10: ms-synthesize links cleanly to ../ms-figures/SKILL.md and avoids legacy analysis-gate / Pass-2 phrasing
        syn = (PLUGIN_ROOT / "skills" / "ms-synthesize" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("[ms-figures](../ms-figures/SKILL.md)", syn)
        self.assertNotIn("Pass-2", syn)
        for sname in ("ms-scrutinize", "ms-figures"):
            txt = (PLUGIN_ROOT / "skills" / sname / "SKILL.md").read_text(encoding="utf-8")
            self.assertNotIn("analysis-gate", txt)
        # Round-2 & Anti-False-Falsification contract guards
        scr = (PLUGIN_ROOT / "skills" / "ms-scrutinize" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("FALSE_FALSIFICATION_RISK", scr)
        self.assertIn("false_falsification_check", scr)
        self.assertIn("false_falsification_check", syn)
        tool = (PLUGIN_ROOT / "skills" / "ms-tool" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("PYTHONDONTWRITEBYTECODE=1", tool)
        self.assertIn("tool_git_head", tool)
        self.assertIn("tool_git_head", syn)
        # v0.4.0 modular architecture & read-only display-item verification guards
        scripts_dir = PLUGIN_ROOT / "shared" / "scripts"
        for mod in ("report_tools.py", "ms_core.py", "ms_reports.py", "ms_manuscript.py", "ms_renumber.py"):
            self.assertTrue((scripts_dir / mod).is_file(), f"Missing modular script {mod}")
        self.assertIn("sequential_order_issues", syn)
        self.assertNotIn("--figures", syn)
        self.assertNotIn('report_tools.py" renumber', syn)
        self.assertIn("Leave the existing identifiers intact", syn)
        rev_orch = (PLUGIN_ROOT / "skills" / "ms-review" / "SKILL.md").read_text(encoding="utf-8")
        for token in ("inventory", "--strict", "adjudication.md", *SPECIALIST_SKILLS):
            self.assertIn(token, rev_orch)
        for sname in SPECIALIST_SKILLS:
            txt = (PLUGIN_ROOT / "skills" / sname / "SKILL.md").read_text(encoding="utf-8")
            self.assertNotRegex(txt, r"Wave-[12]|SETTLED_DECISIONS|DEFERRED_BACKLOG")
        # v0.5.1 regression guards (9-point checklist, depth-limit fallback, External Rebuttal Mode)
        self.assertIn("9-point", syn)
        self.assertNotIn("8-point", syn)
        self.assertIn("NEEDS_TOP_LEVEL_SELF_REVIEW", rev_orch)
        self.assertIn("External Rebuttal Mode", (PLUGIN_ROOT / "skills" / "ms-peer-review" / "SKILL.md").read_text(encoding="utf-8"))
        # v0.6.0 /ms-evolve & skill_feedback/ contract guards
        evo = (PLUGIN_ROOT / "skills" / "ms-evolve" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("skill_feedback/ms-evolve.md", evo)
        self.assertIn("skill_feedback/ms-review.md", rev_orch)
        self.assertIn("skill_feedback/ms-synthesize.md", syn)
        self.assertIn("unittest", evo)
        self.assertIn("Never Touch Manuscript Files", evo)
        self.assertIn("/ms-evolve", syn)
        self.assertIn("all 17:", (PLUGIN_ROOT / "shared" / "references" / "report_contract.md").read_text(encoding="utf-8"))
        # v0.10.0 /ms-format & manuscript_format.md contract guards
        fmt = (PLUGIN_ROOT / "skills" / "ms-format" / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue((PLUGIN_ROOT / "shared" / "references" / "manuscript_format.md").is_file())
        self.assertIn("skill_feedback/ms-format.md", fmt)
        self.assertIn("--strict-no-numeric-change", fmt)
        self.assertIn("config check", fmt)
        self.assertIn("restore --backup", fmt)
        self.assertIn("--dry-run", fmt)
        self.assertIn("ms-format", (PLUGIN_ROOT / "skills" / "ms-studio" / "SKILL.md").read_text(encoding="utf-8"))
        # v0.6.2 bounded adjacent_insight cross-cutting lens across all 11 specialists + orchestrators
        self.assertIn("adjacent_insight", (PLUGIN_ROOT / "shared" / "references" / "report_contract.md").read_text(encoding="utf-8"))
        self.assertIn("adjacent_insight", rev_orch)
        self.assertIn("adjacent_insight", syn)
        for sname in SPECIALIST_SKILLS:
            stxt = (PLUGIN_ROOT / "skills" / sname / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("adjacent_insight", stxt, f"{sname}: missing adjacent_insight")
            self.assertIn(f"skill_feedback/{sname}.md", stxt, f"{sname}: missing skill_feedback exception in Guardrail")
        # Interim inspections cannot leak to the next wave.
        self.assertIn("Seal the cold readings from Wave 1", rev_orch)
        self.assertIn("before starting Wave 2", rev_orch)
        # v0.7.0 /ms-open + config write-lock guards
        self.assertIn("ms-open", rev_orch)
        self.assertIn("config check", syn)
        self.assertIn("config check", evo)
        self.assertIn("config check", (PLUGIN_ROOT / "skills" / "ms-figures" / "SKILL.md").read_text(encoding="utf-8"))
        self.assertIn("config show", rev_orch)
        # Complete one review before synthesis. Preserve older logs and standalone options.
        self.assertIn("review-finish", rev_orch)
        self.assertIn("after Wave 8".lower(), rev_orch.lower())
        self.assertIn("No manuscript, code, figures, archive or plugin edits", rev_orch)
        migration = (PLUGIN_ROOT/"shared"/"references"/"migration.md").read_text(encoding="utf-8")
        for flag in ("--skip-polish", "--label wave1"):
            self.assertNotIn(flag, syn)
            self.assertIn(flag, migration)
        # v0.8.0 single-command /ms-studio end-to-end orchestrator guards
        studio = (PLUGIN_ROOT / "skills" / "ms-studio" / "SKILL.md").read_text(encoding="utf-8")
        for token in (
            "config show",
            "--workers",
            "--parallel",
            "eight waves",
            "--review-only",
            "Evidence gate",
            "Autonomous policy",
            "skill_feedback/ms-studio.md",
            "[ms-review](../ms-review/SKILL.md)",
            "[ms-synthesize](../ms-synthesize/SKILL.md)",
            "[ms-evolve](../ms-evolve/SKILL.md)",
        ):
            self.assertIn(token, studio, f"ms-studio missing {token}")
        self.assertIn("--only", migration)
        self.assertIn("--reports-dir", syn)
        # v0.9.5 enriched /ms-structure & section_guidelines.md rubrics (keeping §6 Figure Legends intact for /ms-figures)
        sg = (PLUGIN_ROOT / "shared" / "references" / "section_guidelines.md").read_text(encoding="utf-8")
        ms_str = (PLUGIN_ROOT / "skills" / "ms-structure" / "SKILL.md").read_text(encoding="utf-8")
        for tok in (
            "## 0. Vertical Story Spine",
            "## 6. Figure Descriptions & Legends",
            "## 7. Main & Supplementary Tables",
            "## 10. Venue Companion Frontmatter",
            "Archetype-Specific Narrative Spines",
            "Explicit Inter-Section Bridges",
        ):
            self.assertIn(tok, sg, f"section_guidelines.md missing {tok}")
        for tok in ("5-Layer Spine Lock", "60-Second Skim Test", "table_structure", "companion_frontmatter"):
            self.assertIn(tok, ms_str, f"ms-structure missing {tok}")


class TestHashValidateAndInventory(unittest.TestCase):
    def _make_report(
        self,
        skill: str,
        sha: str,
        cards_md: str,
        count: Any,
        include_log: bool = True,
        log_body: str = "- **Verifier:** Fresh read-only subagent\n- **Items Checked:** 1\n",
    ) -> str:
        log_block = f"\n## Self-Review Audit Log\n{log_body}" if include_log else ""
        return f"""---
skill: {skill}
generated_at: "2026-12-08T22:45:00Z"
manuscript_files:
  - draft.md
manuscript_sha256:
  draft.md: "{sha}"
target_venue: "Nature Methods"
self_review_status: PASSED
recommendation_count: {count}
---

# Report

## Recommendations

{cards_md}
{log_block}
"""

    def test_hash_subcommand(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            f1 = root / "draft.md"
            f1.write_text("Hello manuscript\n", encoding="utf-8")
            expected = hashlib.sha256(f1.read_bytes()).hexdigest()
            cp = run_cli("hash", str(f1), "--json")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            data = json.loads(cp.stdout)
            self.assertEqual(data["manuscript_sha256"]["draft.md"], expected)

    def test_frontmatter_indent0_windows_paths_and_comments(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            rep = Path(td) / "01_lit_novelty.md"
            h = "a" * 64
            rep.write_text(
                f"""---
skill: ms-novelty
generated_at: "2026-12-08T22:45:00Z"
manuscript_files:
- draft.md
manuscript_sha256:
  "C:\\Users\\dev\\draft.md": "{h}"
target_venue: "Nature" # target
self_review_status: PASSED
recommendation_count: 0
---

## Recommendations

No changes recommended.

## Self-Review Audit Log
- Checked 0 items.
""",
                encoding="utf-8",
            )
            cp = run_cli("validate", str(rep), "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            fm = json.loads(cp.stdout)["frontmatter"]
            self.assertEqual(fm["manuscript_files"], ["draft.md"])
            self.assertEqual(fm["manuscript_sha256"]["C:\\Users\\dev\\draft.md"], h)

    def test_validate_fenced_action_placeholder_and_strict_schema(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            h = "b" * 64
            # C9: Card with fenced markdown block AND unfenced placeholder/Falsification Criterion inside Action
            card_fig = """### [FIG-01] Add Fig. 2 validation placeholder
- **Priority:** HIGH
- **Category:** `figure_placeholder_add`
- **Target:** `draft.md :: Fig. 2`
- **Status:** `proposed`
- **Depends On:** `none`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Results §2 lacks a visual summary.
- **Action:**
```markdown
<!-- FIGURE-PLACEHOLDER: Fig. 2 | status: pending-render -->
**Fig. 2 | Cross-cohort performance.**
- **Panel a:** Scatter plot (`data/perf.tsv`).
- **Draft legend:** Performance across n = 120 genomes.
<!-- /FIGURE-PLACEHOLDER -->
```
- **Falsification Criterion:** Must match raw table values.
- **Self-Review Check:** `VERIFIED` — data path exists.
"""
            good = root / "07_figure_studio.md"
            good.write_text(self._make_report("ms-figures", h, card_fig, 1), encoding="utf-8")
            cp = run_cli("validate", str(good), "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            parsed = json.loads(cp.stdout)
            self.assertTrue(parsed["valid"])
            self.assertIn("FIGURE-PLACEHOLDER", parsed["cards"][0]["fields"]["Action"])
            self.assertIn("Falsification Criterion", parsed["cards"][0]["fields"]["Action"])
            self.assertGreater(parsed["cards"][0]["line"], 12)  # absolute line number, not body-relative

            # Wrong prefix for skill must fail
            bad_pfx = root / "bad_pfx.md"
            bad_pfx.write_text(
                self._make_report("ms-novelty", h, card_fig, 1), encoding="utf-8"
            )
            self.assertEqual(run_cli("validate", str(bad_pfx)).returncode, 1)

            # Invalid SHA-256 must fail
            bad_sha = root / "bad_sha.md"
            bad_sha.write_text(self._make_report("ms-figures", "NOT_A_HASH", card_fig, 1), encoding="utf-8")
            self.assertEqual(run_cli("validate", str(bad_sha)).returncode, 1)

            # Quoted string recommendation_count or bool must fail
            bad_cnt_str = root / "bad_cnt_str.md"
            bad_cnt_str.write_text(self._make_report("ms-figures", h, card_fig, '"999"'), encoding="utf-8")
            self.assertEqual(run_cli("validate", str(bad_cnt_str)).returncode, 1)
            bad_cnt_bool = root / "bad_cnt_bool.md"
            bad_cnt_bool.write_text(self._make_report("ms-figures", h, card_fig, "true"), encoding="utf-8")
            self.assertEqual(run_cli("validate", str(bad_cnt_bool)).returncode, 1)

            # Empty Self-Review Audit Log must fail
            empty_log = root / "empty_log.md"
            empty_log.write_text(self._make_report("ms-figures", h, card_fig, 1, log_body=""), encoding="utf-8")
            self.assertEqual(run_cli("validate", str(empty_log)).returncode, 1)

    def test_inventory_conflicts_disambiguation_and_strict(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text("# Title\n\n## Results\nBody.\n", encoding="utf-8")
            real_sha = hashlib.sha256(draft.read_bytes()).hexdigest()
            rdir = root / "manuscript_reports"
            rdir.mkdir()

            # Extended Data Figure 2 must NOT collide with Main Fig. 2; Fig. S1 MUST collide with Supplementary Fig. 1;
            # CUT-01 vs REV-01 MUST be detected
            cut_cards = """### [CUT-01] Shelve Supplementary Fig. 1
- **Priority:** MEDIUM
- **Category:** `LENGTH_LIMIT`
- **Target:** `SUPPLEMENTARY.md :: Fig. S1`
- **Status:** `proposed`
- **Depends On:** `none`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Over budget.
- **Action:** Move to SHELVED_RESULTS.md.
- **Self-Review Check:** `VERIFIED` — no dependencies.

### [CUT-02] Trim Main Fig. 2
- **Priority:** LOW
- **Category:** `OFF_STORY`
- **Target:** `draft.md :: Fig. 2`
- **Status:** `proposed`
- **Depends On:** `none`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Secondary.
- **Action:** Move to SHELVED_RESULTS.md.
- **Self-Review Check:** `VERIFIED` — checked.
"""
            rev_cards = """### [REV-01] Keep Supplementary Fig. 1 for R1 defense
- **Priority:** HIGH
- **Category:** `major_revision_blocker`
- **Target:** `SUPPLEMENTARY.md :: Supplementary Figure 1`
- **Status:** `proposed`
- **Depends On:** `none`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Referees will ask for it.
- **Action:** Retain in Supplement.
- **Self-Review Check:** `VERIFIED` — grounded.

### [REV-02] Clarify Extended Data Figure 2
- **Priority:** MEDIUM
- **Category:** `minor_reviewer_concern`
- **Target:** `draft.md :: Extended Data Figure 2`
- **Status:** `proposed`
- **Depends On:** `none`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Clarify axis.
- **Action:** Update caption.
- **Self-Review Check:** `VERIFIED` — grounded.
"""
            (rdir / "03_prune_cut.md").write_text(self._make_report("ms-prune", real_sha.upper(), cut_cards, 2), encoding="utf-8")
            (rdir / "09_peer_review.md").write_text(self._make_report("ms-peer-review", real_sha, rev_cards, 2), encoding="utf-8")

            cp = run_cli("inventory", "--reports-dir", str(rdir), "--manuscript", str(draft), "--strict", "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            inv = json.loads(cp.stdout)
            self.assertEqual(inv["stale_reports"], [], "Uppercase SHA-256 should match case-insensitively")
            self.assertEqual(len(inv["conflicts"]), 1, f"Expected exactly 1 conflict (CUT-01 vs REV-01), got {inv['conflicts']}")
            self.assertEqual(set(inv["conflicts"][0]["ids"]), {"CUT-01", "REV-01"})

    def test_ms_tool_report_validation_and_conflict(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text("# Tool Paper\n\n## Methods\nDefault min_len = 80 aa.\n", encoding="utf-8")
            sha = hashlib.sha256(draft.read_bytes()).hexdigest()
            rdir = root / "manuscript_reports"
            rdir.mkdir()

            tool_card = """### [TOOL-01] Fix min_len CLI default mismatch (50 vs 80 aa in Methods)
- **Priority:** HIGH
- **Category:** `default_param_drift`
- **Target:** `draft.md :: Methods`
- **Status:** `proposed`
- **Depends On:** `none`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** `src/cli.py:42` defaults `--min-len` to `50`, while `draft.md` Methods states `80 aa`.
- **Action:** Update `--min-len` default to `80` in `src/cli.py:42` and add unit test; affects_manuscript_numbers: no (paper ran with explicit `--min-len 80`).
- **Self-Review Check:** `VERIFIED` — checked `src/cli.py:42` and `draft.md:4`.
"""
            tool_rep = rdir / "10_tool_audit.md"
            tool_rep.write_text(self._make_report("ms-tool", sha, tool_card, 1), encoding="utf-8")
            cp_v = run_cli("validate", str(tool_rep), "--json")
            self.assertEqual(cp_v.returncode, 0, cp_v.stdout + cp_v.stderr)
            self.assertTrue(json.loads(cp_v.stdout)["valid"])

            con_card = """### [CON-01] Clarify Methods min_len wording
- **Priority:** MEDIUM
- **Category:** `terminology_acronym`
- **Target:** `draft.md :: Methods`
- **Status:** `proposed`
- **Depends On:** `none`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Methods uses `min_len` and `minimum length`.
- **Action:** Standardize to `minimum length`.
- **Self-Review Check:** `VERIFIED` — checked Methods.
"""
            (rdir / "08_consistency_audit.md").write_text(
                self._make_report("ms-consistency", sha, con_card, 1), encoding="utf-8"
            )
            cp_i = run_cli("inventory", "--reports-dir", str(rdir), "--manuscript", str(draft), "--strict", "--json")
            self.assertEqual(cp_i.returncode, 0, cp_i.stdout + cp_i.stderr)
            inv = json.loads(cp_i.stdout)
            self.assertEqual(inv["report_count"], 2)
            self.assertEqual(len(inv["conflicts"]), 1)
            self.assertEqual(set(inv["conflicts"][0]["ids"]), {"TOOL-01", "CON-01"})


class TestPreflightAuditRenumberArchive(unittest.TestCase):
    def test_preflight_math_code_spelling_reporting_summary_and_gfm_pipes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text(
                """# Study Title

## Abstract

We analyse 120 genomes from the National Center for Biotechnology Information using `scipy.optimize.minimize` [1].

## Main

The likelihood is $\\frac{1}{\\sqrt{2\\pi\\sigma^2}}$ with 95% CI [2, 8], array element `arr[0]`, and link [source][1] (Fig. 1a and Extended Data Table 1).

| Metric | Rule |
|---|---|
| Collinearity | \\|r\\| >= 0.85 |

**Fig. 1 | Receptor divergence across clades.**
Panel **a** shows divergence across n = 120 genomes (two-sided Mann–Whitney test, P = 0.001).

**Extended Data Table 1 | Summary of cohorts.**

```json
{"nested": {"k": 1}}
```

## Reporting Summary

Further information on research design is available in the Nature Portfolio Reporting Summary linked to this article with many extra words that must never count toward the abstract word cap.

## References

1. Author A. Title mentioning Table 77. Journal (2024).

[1]: https://example.org/source
""",
                encoding="utf-8",
            )

            cp = run_cli(
                "preflight",
                "--draft",
                str(draft),
                "--max-abstract-words",
                "25",
                "--max-main-words",
                "50",
                "--max-legend-words",
                "30",
                "--spelling",
                "uk",
                "--json",
            )
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            res = json.loads(cp.stdout)
            self.assertTrue(res["HARD_INVARIANTS"]["passed"], res["HARD_INVARIANTS"]["blockers"])
            self.assertLessEqual(res["word_counts"]["abstract_words"], 25)
            self.assertGreater(res["word_counts"]["main_body_words"], 10)
            # Wrapped caption line 2 ("Panel a shows...") must not leak into main_body_words
            self.assertLess(res["word_counts"]["main_body_words"], 35)

            # Broken GFM separator row (3 cols vs 2 header cols) MUST fail
            bad_tbl = draft.read_text(encoding="utf-8").replace("|---|---|", "|---|---|---|")
            draft.write_text(bad_tbl, encoding="utf-8")
            cp_bad = run_cli("preflight", "--draft", str(draft), "--json")
            self.assertEqual(cp_bad.returncode, 1)
            self.assertIn("separator", " ".join(json.loads(cp_bad.stdout)["HARD_INVARIANTS"]["blockers"]).lower())

    def test_preflight_plural_crossrefs_plos_ed_placeholder_panels_and_shared_supp_refs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            supp = root / "SUPPLEMENTARY.md"
            draft.write_text(
                """# Study

## Results

See Figs. 1 and 2, Extended Data Fig. 1, Supplementary Fig. S1, and S1 Table [1]. Panel Fig. 2a is strong.

**Fig. 1 | Main finding.** Summary of Fig. 1.

<!-- FIGURE-PLACEHOLDER: Fig. 2 | status: pending-render -->
**Fig. 2 | Second finding.**
- **Panels a–b:** Validation scatter and forest plots.
- **Draft legend:** Cross-cohort validation across n = 120 genomes.
  Second line of legend text.
<!-- /FIGURE-PLACEHOLDER -->

<!-- FIGURE-PLACEHOLDER: Extended Data Figure 1 | status: pending-render -->
**Extended Data Fig. 1 | Extended check.**
- **Draft legend:** Extended validation details.
<!-- /FIGURE-PLACEHOLDER -->

## References

1. Primary Ref (2024).
2. Shared Supplement Ref (2025).
""",
                encoding="utf-8",
            )
            supp.write_text(
                """### Supplementary Fig. S1
Details citing [2].

**Supplementary Table S1 | Full cohort list.**
""",
                encoding="utf-8",
            )

            cp = run_cli("preflight", "--draft", str(draft), "--supp", str(supp), "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            res = json.loads(cp.stdout)
            self.assertTrue(res["HARD_INVARIANTS"]["passed"], res["HARD_INVARIANTS"]["blockers"])
            # Ref [2] cited in shared-bib Supplement must NOT be flagged orphaned
            self.assertFalse(any("Orphaned" in w for w in res["HARD_INVARIANTS"]["warnings"]))
            # Multi-line draft legend + title counted cleanly
            leg2 = [l for l in res["word_counts"]["legends"] if l["label"] == "Fig. 2"][0]
            self.assertGreaterEqual(leg2["words"], 14)

            # Now cite broken second figure in plural ("Figs. 1 and 9") AND undefined panel ("Fig. 2z")
            draft.write_text(
                draft.read_text(encoding="utf-8").replace("Figs. 1 and 2", "Figs. 1 and 9").replace("Fig. 2a", "Fig. 2z"),
                encoding="utf-8",
            )
            cp_bad = run_cli("preflight", "--draft", str(draft), "--supp", str(supp), "--strict-crossrefs", "--json")
            self.assertEqual(cp_bad.returncode, 1)
            blk = " ".join(json.loads(cp_bad.stdout)["HARD_INVARIANTS"]["blockers"])
            self.assertIn("Fig. 9", blk)
            self.assertIn("['z']", blk)

    def test_audit_diff_filename_ref_unicode_minus_superscript_shelved_tpl_and_new_supp(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # C4: Filename contains 'ref' ('host_preference_draft.template.md')!
            draft = root / "host_preference_draft.template.md"
            refs = root / "REFERENCES.md"
            shelved = root / "SHELVED_RESULTS.md"
            draft.write_text(
                """# Title

## Results

Correlation was −0.45 (P = 2.5 × 10⁻⁴, {{main_auc}}) [1].
Side metric was 61.7% ({{side_auc}}).
Moved to new supp: 73.9%.
""",
                encoding="utf-8",
            )
            refs.write_text("1. Author A (2024) J. Sci. 12, 100–110.\n", encoding="utf-8")
            if os.name != "nt":
                os.chmod(draft, 0o644)

            bk = root / "bk"
            self.assertEqual(
                run_cli("snapshot", "--files", str(draft), str(refs), str(shelved), "--out", str(bk)).returncode, 0
            )

            # Test Unicode minus flip (−0.45 -> +0.45) and superscript mutation (10⁻⁴ -> 10⁻⁹) under strict lock
            draft.write_text(
                draft.read_text(encoding="utf-8").replace("−0.45", "0.45").replace("10⁻⁴", "10⁻⁹"),
                encoding="utf-8",
            )
            cp_flip = run_cli("audit-diff", "--before", str(bk), "--strict-no-numeric-change", "--json")
            self.assertEqual(cp_flip.returncode, 1)
            nd = json.loads(cp_flip.stdout)["numeric_diff"]
            self.assertIn("-0.45", nd["unaccounted_dropped_tokens"])
            self.assertIn("2.5e-4", nd["unaccounted_dropped_tokens"])
            self.assertIn("2.5e-9", nd["added_tokens"])

            # Restore and verify original 0o644 permission preserved (M5)
            self.assertEqual(run_cli("restore", "--backup", str(bk)).returncode, 0)
            if os.name != "nt":
                self.assertEqual(draft.stat().st_mode & 0o777, 0o644)

            # Now cleanly shelve side metric + {{side_auc}}, move 73.9% to brand-new SI.md, and add new ref in REFERENCES.md
            draft.write_text(
                """# Title

## Results

Correlation was −0.45 (P = 2.5 × 10⁻⁴, {{main_auc}}) [1, 2] (Supplementary Note 1).
""",
                encoding="utf-8",
            )
            refs.write_text(
                "1. Author A (2024) J. Sci. 12, 100–110.\n2. Author B (2026) Nature 620, 55–61.\n",
                encoding="utf-8",
            )
            shelved.write_text(
                """## [CUT-01] Side metric
- **Shelved On:** 2026-12-08
- **Original Location:** `host_preference_draft.template.md :: Results`
- **Category:** `OFF_STORY`

### Verbatim Shelved Content
Side metric was 61.7% ({{side_auc}}).
""",
                encoding="utf-8",
            )
            new_supp = root / "SI.md"
            new_supp.write_text("## Supplementary Note 1\nMoved to new supp: 73.9%.\n", encoding="utf-8")

            cp_ok = run_cli(
                "audit-diff",
                "--before",
                str(bk),
                "--draft",
                str(draft),
                "--supp",
                str(new_supp),
                "--refs",
                str(refs),
                "--shelved",
                str(shelved),
                "--json",
            )
            self.assertEqual(cp_ok.returncode, 0, cp_ok.stdout + cp_ok.stderr)
            res = json.loads(cp_ok.stdout)
            self.assertTrue(res["passed"])
            self.assertEqual(res["numeric_diff"]["unaccounted_dropped_tokens"], {})
            self.assertEqual(res["numeric_diff"]["added_tokens"], {}, "REFERENCES.md years/pages must not pollute numeric diff")
            self.assertEqual(res["template_placeholder_diff"]["dropped"], {})
            self.assertIn("{{side_auc}}", res["template_placeholder_diff"]["moved_to_shelved"])

    def test_renumber_citations_external_refs_preview_and_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            refs = root / "REFERENCES.md"
            supp = root / "SUPPLEMENTARY.md"
            bad_supp = root / "SUPPLEMENTARY_BAD.md"

            draft_orig = """# Nature Study

## Results

First cite [3], code `arr[1]`, interval CI [1, 3], then [1, 3] (Supplementary Notes 1 and 2).

## References

See external REFERENCES.md.

## Online Methods

Methods cite [2] and use Supplementary Note 2.
"""
            refs_orig = "1. First Ref.\n2. Second Ref.\n3. Third Ref.\n"
            supp_orig = """# Supplementary Information

## Supplementary Note 1
Original note 1 citing [1].

## Supplementary Note 2
Original note 2 citing [3].
"""
            draft.write_text(draft_orig, encoding="utf-8")
            refs.write_text(refs_orig, encoding="utf-8")
            supp.write_text(supp_orig, encoding="utf-8")
            bad_supp.write_text("## Supplementary Note 3\nBroken ref [99].\n", encoding="utf-8")

            # Transactional rollback check: bad_supp fails -> ZERO files modified on disk!
            cp_fail = preview_fixture(
                "renumber",
                "--draft",
                str(draft),
                "--refs",
                str(refs),
                "--supp",
                str(supp),
                "--supp",
                str(bad_supp),
                "--citations",
            )
            self.assertEqual(cp_fail.returncode, 1)
            self.assertEqual(draft.read_text(encoding="utf-8"), draft_orig)
            self.assertEqual(refs.read_text(encoding="utf-8"), refs_orig)
            self.assertEqual(supp.read_text(encoding="utf-8"), supp_orig)

            # Dry-run previews mapping without modifying any file
            cp_dry = preview_fixture(
                "renumber",
                "--draft",
                str(draft),
                "--refs",
                str(refs),
                "--supp",
                str(supp),
                "--citations",
                "--dry-run",
                "--json",
            )
            self.assertEqual(cp_dry.returncode, 0, cp_dry.stdout + cp_dry.stderr)
            self.assertEqual(json.loads(cp_dry.stdout)["citations"]["mapping"], {"3": 1, "1": 2, "2": 3})
            self.assertEqual(draft.read_text(encoding="utf-8"), draft_orig)
            self.assertEqual(refs.read_text(encoding="utf-8"), refs_orig)

            # Now apply cleanly without bad_supp
            cp_ok = preview_fixture(
                "renumber",
                "--draft",
                str(draft),
                "--refs",
                str(refs),
                "--supp",
                str(supp),
                "--citations",
                "--json",
            )
            self.assertEqual(cp_ok.returncode, 0, cp_ok.stdout + cp_ok.stderr)
            new_draft = draft.read_text(encoding="utf-8")
            # ## Online Methods preserved and remapped
            self.assertIn("## Online Methods", new_draft)
            self.assertIn("Methods cite [3] and use Supplementary Note 2.", new_draft)
            # Inline code and CI interval untouched!
            self.assertIn("code `arr[1]`, interval CI [1, 3], then [2, 1]", new_draft)
            # Shared-bib Supplement updated cleanly without touching note headings
            new_supp = supp.read_text(encoding="utf-8")
            self.assertIn("Original note 1 citing [2].", new_supp)
            self.assertIn("Original note 2 citing [1].", new_supp)

    def test_preflight_read_only_sequential_order_and_spelling_auto_advisory(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            supp = root / "SUPPLEMENTARY.md"
            draft_txt = """# Study

## Results

We analyse and normalize cohorts [2] before [1].
Main: Fig. 3, then Figs. 1, 2, and 3; Table 2 before Table 1; Extended Data Fig. 2 then Extended Data Fig. 1.
Science SI: Figs. S2–S4 then Fig. S1; Tables S2–S4 then Table S1; Notes S2–S4 before Note S1.

**Fig. 1 | F1.**
**Fig. 2 | F2.**
**Fig. 3 | F3.**
**Extended Data Fig. 1 | ED1.**
**Extended Data Fig. 2 | ED2.**
**Table 1 | T1.**
**Table 2 | T2.**

## References

1. First Ref (2024).
2. Second Ref (2025).
"""
            supp_txt = """**Fig. S1 | A.**
**Fig. S2 | B.**
**Fig. S3 | C.**
**Fig. S4 | D.**
**Table S1 | TA.**
**Table S2 | TB.**
**Table S3 | TC.**
**Table S4 | TD.**
## Note S1
N1.
## Note S2
N2.
## Note S3
N3.
## Note S4
N4.
"""
            draft.write_text(draft_txt, encoding="utf-8")
            supp.write_text(supp_txt, encoding="utf-8")

            # Read-only preflight in auto spelling mode: ZERO hard blockers, advisory warnings for order + mixed spelling!
            cp = run_cli("preflight", "--draft", str(draft), "--supp", str(supp), "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            res = json.loads(cp.stdout)
            self.assertTrue(res["HARD_INVARIANTS"]["passed"], res["HARD_INVARIANTS"]["blockers"])
            by_fam = {x["family"]: x for x in res["HARD_INVARIANTS"]["sequential_order_issues"]}
            self.assertEqual(by_fam["fig"]["suggested_remap"], {"3": 1, "1": 2, "2": 3})
            self.assertEqual(by_fam["ed_fig"]["suggested_remap"], {"2": 1, "1": 2})
            self.assertEqual(by_fam["table"]["suggested_remap"], {"2": 1, "1": 2})
            self.assertEqual(by_fam["supp_fig"]["suggested_remap"], {"2": 1, "3": 2, "4": 3, "1": 4})
            self.assertEqual(by_fam["supp_table"]["suggested_remap"], {"2": 1, "3": 2, "4": 3, "1": 4})
            self.assertEqual(by_fam["supp_note"]["suggested_remap"], {"2": 1, "3": 2, "4": 3, "1": 4})
            self.assertEqual(by_fam["citations"]["observed_order"], [2, 1])
            self.assertTrue(any("Mixed UK/US spelling" in w for w in res["HARD_INVARIANTS"]["warnings"]))
            # Strictly read-only: files completely untouched
            self.assertEqual(draft.read_text(encoding="utf-8"), draft_txt)
            self.assertEqual(supp.read_text(encoding="utf-8"), supp_txt)

            # Explicitly locking --spelling uk turns mixed spelling into a hard blocker
            cp_uk = run_cli("preflight", "--draft", str(draft), "--supp", str(supp), "--spelling", "uk", "--json")
            self.assertEqual(cp_uk.returncode, 1)
            self.assertIn("normalize", " ".join(json.loads(cp_uk.stdout)["HARD_INVARIANTS"]["blockers"]).lower())

            # PLOS S<N> Fig / Table / Text sequential order detection
            d_plos = root / "plos.md"
            s_plos = root / "plos_si.md"
            d_plos.write_text("# T\n\n## Results\nSee S2 Fig then S1 Fig, S2 Table then S1 Table, S2 Text then S1 Text.\n", encoding="utf-8")
            s_plos.write_text("**S1 Fig | A.**\n**S2 Fig | B.**\n**S1 Table | TA.**\n**S2 Table | TB.**\n## S1 Text\nA.\n## S2 Text\nB.\n", encoding="utf-8")
            cp_p = run_cli("preflight", "--draft", str(d_plos), "--supp", str(s_plos), "--json")
            self.assertEqual(cp_p.returncode, 0, cp_p.stdout + cp_p.stderr)
            pfam = {x["family"]: x for x in json.loads(cp_p.stdout)["HARD_INVARIANTS"]["sequential_order_issues"]}
            self.assertEqual(pfam["supp_fig"]["suggested_remap"], {"2": 1, "1": 2})
            self.assertEqual(pfam["supp_table"]["suggested_remap"], {"2": 1, "1": 2})
            self.assertEqual(pfam["supp_note"]["suggested_remap"], {"2": 1, "1": 2})

    def test_archive_round_keep_file_empty_and_collision(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            rdir = Path(td) / "manuscript_reports"
            rdir.mkdir()
            # Empty dir creates NO empty history/ directory
            cp0 = run_cli("archive-round", "--reports-dir", str(rdir), "--json")
            self.assertEqual(cp0.returncode, 0)
            self.assertIsNone(json.loads(cp0.stdout)["archive_dir"])
            self.assertFalse((rdir / "history").exists())

            (rdir / "01_lit_novelty.md").write_text("# Lit\n", encoding="utf-8")
            (rdir / "DEFERRED_BACKLOG.md").write_text("# Backlog\n", encoding="utf-8")
            # skill_feedback/*.md must be ignored by inventory AND preserved by archive-round for /ms-evolve
            fb_dir = rdir / "skill_feedback"
            fb_dir.mkdir()
            fb_file = fb_dir / "ms-scrutinize.md"
            fb_file.write_text("# Skill Feedback: ms-scrutinize\n\n## 1. Real gap\n", encoding="utf-8")

            cp_inv0 = run_cli("inventory", "--reports-dir", str(rdir), "--json")
            self.assertEqual(cp_inv0.returncode, 0, cp_inv0.stderr)
            self.assertEqual(json.loads(cp_inv0.stdout)["report_count"], 1)

            cp1 = run_cli("archive-round", "--reports-dir", str(rdir), "--keep-file", "DEFERRED_BACKLOG.md", "--json")
            self.assertEqual(cp1.returncode, 0)
            self.assertTrue((rdir / "DEFERRED_BACKLOG.md").is_file())
            self.assertTrue(fb_file.is_file(), "skill_feedback/*.md must stay active for /ms-evolve after archive-round")
            self.assertFalse((rdir / "01_lit_novelty.md").exists())

            # Second archive in the same second gets _2 suffix instead of colliding
            (rdir / "02_structure_cohesion.md").write_text("# Str\n", encoding="utf-8")
            cp2 = run_cli("archive-round", "--reports-dir", str(rdir), "--keep-file", "DEFERRED_BACKLOG.md", "--json")
            self.assertEqual(cp2.returncode, 0)
            self.assertNotEqual(json.loads(cp1.stdout)["archive_dir"], json.loads(cp2.stdout)["archive_dir"])

    def test_snapshot_tamper_and_audit_diff_fail_closed_missing_draft(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            shelved = root / "SHELVED_RESULTS.md"
            draft.write_text("Original 42.5%.\n", encoding="utf-8")
            bk = root / "bk"
            self.assertEqual(run_cli("snapshot", "--files", str(draft), str(draft), str(shelved), "--out", str(bk)).returncode, 0)
            # Duplicate files deduplicated in manifest
            manifest = json.loads((bk / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(len(manifest["files"]), 2)

            draft.write_text("Edited 99.1%.\n", encoding="utf-8")
            shelved.write_text("## Shelved\n", encoding="utf-8")
            self.assertEqual(run_cli("restore", "--backup", str(bk)).returncode, 0)
            self.assertEqual(draft.read_text(encoding="utf-8"), "Original 42.5%.\n")
            self.assertFalse(shelved.exists())

            # Deleting draft makes audit-diff fail closed (exit 1, never silent pass)
            draft.unlink()
            self.assertEqual(run_cli("audit-diff", "--before", str(bk)).returncode, 1)

            # Tampered backup must fail restore
            bk_file = next((bk / "files").iterdir())
            bk_file.write_text("TAMPERED", encoding="utf-8")
            self.assertEqual(run_cli("restore", "--backup", str(bk)).returncode, 1)

    def test_renumber_skips_independent_bib_supplements_h1_and_h2(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            supp_indep = root / "SUPPLEMENTARY_INDEP.md"
            draft.write_text(
                "# Title\n\n## Results\nCite [2] then [1].\n\n## References\n\n1. First.\n2. Second.\n",
                encoding="utf-8",
            )
            supp_indep.write_text("# Supplementary\n\nCite [1].\n\n# References\n\n1. Indep Ref.\n", encoding="utf-8")
            cp = preview_fixture("renumber", "--draft", str(draft), "--supp", str(supp_indep), "--citations", "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            res = json.loads(cp.stdout)
            self.assertEqual(res["citations"]["skipped_independent_bib_supplements"], ["SUPPLEMENTARY_INDEP.md"])
            self.assertIn("Cite [1].", supp_indep.read_text(encoding="utf-8"))


class TestRound2HardeningRegressions(unittest.TestCase):
    def test_round2_citations_after_biology_words_adjacent_and_h3_refs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text(
                """# Study

## Results

We analyzed the receptor-binding protein [3] in this strain [4], public dataset [5], subset [6], host range [7, 8], phage loci [9], and in [10]. Also Claim[1] and adjacent [1][2]. Keep 95% CI [2, 8] and `arr[0]` untouched.

### References

1. Ref 1.
2. Ref 2.
3. Ref 3.
4. Ref 4.
5. Ref 5.
6. Ref 6.
7. Ref 7.
8. Ref 8.
9. Ref 9.
10. Ref 10.

[src]: https://example.org/data

### Online Methods

Methods cite [2] with 95% CI [1, 4].
""",
                encoding="utf-8",
            )
            cp_pre = run_cli("preflight", "--draft", str(draft), "--json")
            self.assertEqual(cp_pre.returncode, 0, cp_pre.stdout + cp_pre.stderr)
            pre = json.loads(cp_pre.stdout)
            self.assertTrue(pre["HARD_INVARIANTS"]["passed"], pre["HARD_INVARIANTS"]["blockers"])
            self.assertFalse(
                any("Orphaned" in w for w in pre["HARD_INVARIANTS"]["warnings"]),
                "No ref 1..10 should be misclassified as orphaned",
            )

            cp_ren = preview_fixture("renumber", "--draft", str(draft), "--citations", "--json")
            self.assertEqual(cp_ren.returncode, 0, cp_ren.stdout + cp_ren.stderr)
            nd = draft.read_text(encoding="utf-8")
            self.assertIn("protein [1] in this strain [2], public dataset [3], subset [4], host range [5, 6], phage loci [7], and in [8]. Also Claim[9] and adjacent [9][10].", nd)
            self.assertIn("Keep 95% CI [2, 8] and `arr[0]` untouched.", nd)
            self.assertIn("### Online Methods\n\nMethods cite [10] with 95% CI [1, 4].", nd)
            self.assertIn("[src]: https://example.org/data", nd)
            # After renumbering citations, preflight reports ZERO warnings
            cp_after = run_cli("preflight", "--draft", str(draft), "--json")
            self.assertEqual(cp_after.returncode, 0, cp_after.stdout + cp_after.stderr)
            self.assertEqual(json.loads(cp_after.stdout)["HARD_INVARIANTS"]["warnings"], [])

            # Duplicate reference IDs must abort loudly
            dup = root / "dup.md"
            dup.write_text("# T\n\n## Results\nCite [1].\n\n## References\n\n1. A.\n1. B.\n", encoding="utf-8")
            self.assertEqual(preview_fixture("renumber", "--draft", str(dup), "--citations").returncode, 1)

    def test_round2_inventory_empty_field_tool_cut_parse_h3_and_hash_quoting(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # m6: filename with '#' and duplicate basename across subdirs
            (root / "a").mkdir()
            (root / "b").mkdir()
            f_hash = root / "a" / "draft #2.md"
            f_dup = root / "b" / "draft #2.md"
            f_hash.write_text("# A\n", encoding="utf-8")
            f_dup.write_text("# B\n", encoding="utf-8")
            cp_h = run_cli("hash", str(f_hash), str(f_dup))
            self.assertEqual(cp_h.returncode, 0, cp_h.stderr)
            self.assertIn('"a/draft #2.md"', cp_h.stdout)
            self.assertIn('"b/draft #2.md"', cp_h.stdout)

            # C6 + M3 + M9 + m4 + m8
            draft = root / "draft.md"
            draft.write_text("# D\n", encoding="utf-8")
            sha = hashlib.sha256(draft.read_bytes()).hexdigest()
            rdir = root / "manuscript_reports"
            rdir.mkdir()

            # Empty Category card -> validate fails cleanly, inventory MUST NOT crash with IndexError!
            (rdir / "01_lit_novelty.md").write_text(
                f"""---
skill: ms-novelty
generated_at: "2026-12-08T23:00:00Z"
manuscript_files:
  - missing_deleted.md
manuscript_sha256:
  missing_deleted.md: "{sha}"
target_venue: "Nature"
self_review_status: PASSED
recommendation_count: 1
---

### [LIT-01] Card with empty category and trailing H3
- **Priority:** HIGH
- **Category:**
- **Target:** `s1_analysis.py :: Supplementary Fig. 2`
- **Status:** `proposed`
- **Depends On:** `none`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Test.
- **Action:** Do X.
- **Self-Review Check:** `VERIFIED` — ok.

### Additional Notes
- **Status:** `rejected`

## Self-Review Audit Log
- Checked 1 item.
""",
                encoding="utf-8",
            )
            (rdir / "03_prune_cut.md").write_text(
                f"""---
skill: ms-prune
generated_at: "2026-12-08T23:00:00Z"
manuscript_files:
  - draft.md
manuscript_sha256:
  draft.md: "{sha}"
target_venue: "Nature"
self_review_status: PASSED
recommendation_count: 1
---

### [CUT-01] Cut result
- **Priority:** MEDIUM
- **Category:** `OFF_STORY`
- **Target:** `draft.md :: S2 Table`
- **Status:** `proposed`
- **Depends On:** `none`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Tangent.
- **Action:** Shelve.
- **Self-Review Check:** `VERIFIED` — ok.

## Self-Review Audit Log
- Checked 1 item.
""",
                encoding="utf-8",
            )
            (rdir / "10_tool_audit.md").write_text(
                f"""---
skill: ms-tool
generated_at: "2026-12-08T23:00:00Z"
manuscript_files:
  - draft.md
manuscript_sha256:
  draft.md: "{sha}"
target_venue: "Nature"
self_review_status: PASSED
recommendation_count: 1
---

### [TOOL-01] Fix bug in table generator
- **Priority:** HIGH
- **Category:** `tool_bug`
- **Target:** `SUPPLEMENTARY.md :: Supplementary Table 2`
- **Status:** `proposed`
- **Depends On:** `none`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Off-by-one bug.
- **Action:** Fix index; Affects manuscript numbers: yes.
- **Self-Review Check:** `VERIFIED` — ok.

## Self-Review Audit Log
- Checked 1 item.
""",
                encoding="utf-8",
            )
            cp_inv = run_cli("inventory", "--reports-dir", str(rdir), "--manuscript", str(draft), "--json")
            self.assertEqual(cp_inv.returncode, 0, cp_inv.stdout + cp_inv.stderr)
            inv = json.loads(cp_inv.stdout)
            lit_rep = [r for r in inv["reports"] if r["file"] == "01_lit_novelty.md"][0]
            # M9: trailing ### Additional Notes did NOT overwrite LIT-01 status to rejected
            self.assertEqual(lit_rep["cards"][0]["status"], "proposed")
            # m4: s1_analysis.py :: Supplementary Fig. 2 normalized to supplementary fig 2 (not 1!)
            self.assertEqual(lit_rep["cards"][0]["target_key"], "supplementary fig 2")
            # m8: vanished file flagged stale
            self.assertTrue(lit_rep["stale"])
            # M3 + m4: TOOL-01 vs CUT-01 on S2 Table == Supplementary Table 2 classified as scrutinize_vs_cut
            self.assertEqual(len(inv["conflicts"]), 1)
            self.assertEqual(inv["conflicts"][0]["type"], "scrutinize_vs_cut")

            # M9: empty manuscript_files / manuscript_sha256 must fail validate
            empty_fm = root / "empty_fm.md"
            empty_fm.write_text(
                "---\nskill: ms-prune\ngenerated_at: '2026-12-08'\nmanuscript_files: []\nmanuscript_sha256: {}\ntarget_venue: Nature\nself_review_status: PASSED\nrecommendation_count: 0\n---\n\n## Self-Review Audit Log\n- Checked.\n",
                encoding="utf-8",
            )
            self.assertEqual(run_cli("validate", str(empty_fm)).returncode, 1)

    def test_round2_multiline_math_currency_panels_declarative_headings_and_gfm_backticks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            supp = root / "SUPPLEMENTARY.md"
            draft.write_text(
                """# Study

## Abstract

We analyse cohorts from Memorial Sloan Kettering Cancer Center [1].

## Methods

Standard methods before results (PLOS layout).

## Benchmarking against existing methods reveals 2.3x speedup

Multi-line display math must not false-block:
$$
L(\\theta) = \\frac{1}{\\sqrt{2\\pi\\sigma^2}}
$$

See Fig. 1a, b and supplementary Fig. 1. Compute cost was $5 per genome (max=$10).

| Metric | Expr |
|---|---|
| Pipe in code | ``a \\| b`` |

<!-- FIGURE-PLACEHOLDER: Fig. 1 | status: pending-render -->
**Fig. 1 | Speedup across cohorts.**
- **Panel a (Overview):** Runtime curve.
- **Panel b (Accuracy):** AUROC comparison.
- **Draft legend:** Speedup benchmarked against baseline [2].
<!-- /FIGURE-PLACEHOLDER -->

## Summary of phage host-range cohorts

Declarative section containing the word Summary stays in Main Body, not Abstract.

## References

1. Primary Ref (2024).
2. Legend Ref (2025).
""",
                encoding="utf-8",
            )
            supp.write_text("**Supplementary Fig. 1 | Details.**\n", encoding="utf-8")

            cp = run_cli(
                "preflight",
                "--draft",
                str(draft),
                "--supp",
                str(supp),
                "--max-abstract-words",
                "20",
                "--spelling",
                "uk",
                "--json",
            )
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            res = json.loads(cp.stdout)
            self.assertTrue(res["HARD_INVARIANTS"]["passed"], res["HARD_INVARIANTS"]["blockers"])
            self.assertLessEqual(res["word_counts"]["abstract_words"], 20)
            # Both declarative Results headings after ## Methods must count in main_body_words
            self.assertGreaterEqual(res["word_counts"]["main_body_words"], 25)
            # Ref [2] inside placeholder Draft legend must NOT be flagged orphaned
            self.assertEqual(res["HARD_INVARIANTS"]["warnings"], [])

            # Now inject broken Fig. 99 between $5 and $10 AND undefined panel Fig. 1a, z AND US spelling in legend
            bad = (
                draft.read_text(encoding="utf-8")
                .replace("Compute cost was $5 per genome (max=$10).", "Compute cost was $5 (Fig. 99, max=$10).")
                .replace("Fig. 1a, b", "Fig. 1a, z")
                .replace("Speedup benchmarked", "Normalized speedup benchmarked")
            )
            draft.write_text(bad, encoding="utf-8")
            cp_bad = run_cli("preflight", "--draft", str(draft), "--supp", str(supp), "--spelling", "uk", "--strict-crossrefs", "--json")
            self.assertEqual(cp_bad.returncode, 1)
            blk = " ".join(json.loads(cp_bad.stdout)["HARD_INVARIANTS"]["blockers"])
            self.assertIn("Fig. 99", blk)
            self.assertIn("['z']", blk)
            self.assertIn("normalized", blk.lower())

    def test_round2_audit_diff_tool_readme_unmodified_supp_and_numeric_edge_cases(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            supp = root / "SUPPLEMENTARY.md"
            tool_dir = root / "tool_repo"
            tool_dir.mkdir()
            tool_readme = tool_dir / "README.md"

            draft.write_text(
                "# Title\n\n## Results\nGrid 3 × 100 had IQR [12, 48]. We note 12 exceptions (Supplementary Note 1).\n",
                encoding="utf-8",
            )
            supp.write_text("## Supplementary Note 1\nSupp value 77.7%.\n", encoding="utf-8")
            # Backdate supp so it clearly pre-dates snapshot
            old_ts = supp.stat().st_mtime - 60
            os.utime(supp, (old_ts, old_ts))
            tool_readme.write_text("# Tool\nDefault `--min-len 50`, workflow ${{ github.sha }}.\n", encoding="utf-8")

            bk = root / "bk"
            # m5: passing a directory to snapshot --files must fail
            self.assertEqual(run_cli("snapshot", "--files", str(tool_dir), "--out", str(bk)).returncode, 1)
            self.assertEqual(
                run_cli("snapshot", "--files", str(draft), str(tool_readme), "--out", str(bk)).returncode, 0
            )
            # m5: overwriting existing snapshot without --overwrite must fail
            self.assertEqual(run_cli("snapshot", "--files", str(draft), "--out", str(bk)).returncode, 1)

            # Edit tool_repo/README.md (different numbers & dropped {{ github.sha }}), leave draft.md untouched,
            # pass pre-existing unmodified --supp -> audit-diff --draft --strict-no-numeric-change MUST PASS!
            tool_readme.write_text("# Tool\nDefault `--min-len 80`.\n", encoding="utf-8")
            cp_ok = run_cli(
                "audit-diff",
                "--before",
                str(bk),
                "--draft",
                str(draft),
                "--supp",
                str(supp),
                "--strict-no-numeric-change",
                "--json",
            )
            self.assertEqual(cp_ok.returncode, 0, cp_ok.stdout + cp_ok.stderr)

            # M4: Mutating 3 × 100 -> 3 × 200, IQR [12, 48] -> IQR [99, 101], "We note 12" -> "We note 99" MUST FAIL!
            draft.write_text(
                "# Title\n\n## Results\nGrid 3 × 200 had IQR [99, 101]. We note 99 exceptions (Supplementary Note 1).\n",
                encoding="utf-8",
            )
            cp_mut = run_cli(
                "audit-diff",
                "--before",
                str(bk),
                "--draft",
                str(draft),
                "--supp",
                str(supp),
                "--strict-no-numeric-change",
                "--json",
            )
            self.assertEqual(cp_mut.returncode, 1)
            nd = json.loads(cp_mut.stdout)["numeric_diff"]
            self.assertIn("100", nd["unaccounted_dropped_tokens"])
            self.assertIn("12", nd["unaccounted_dropped_tokens"])
            self.assertIn("48", nd["unaccounted_dropped_tokens"])
            self.assertIn("200", nd["added_tokens"])
            self.assertIn("99", nd["added_tokens"])
            self.assertIn("101", nd["added_tokens"])


class TestRound3HardeningRegressions(unittest.TestCase):
    def test_c1_singular_fig_table_prose_numbers_stats_and_panel_ranges(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text(
                """# Study

## Results

As shown in Fig. 1, 120 genomes were analyzed (Fig. 1a, P = 0.001, n = 120).
In Table 1, 5 cohorts exceeded the threshold. In Figs. 1 and 2, 42 isolates passed QC.
Also see Fig. 1a, b and Fig. 1a, a significant jump.

<!-- FIGURE-PLACEHOLDER: Fig. 1 | status: pending-render -->
**Fig. 1 | Overview.**
- **Panels a–b:** Main results.
- **Draft legend:** Summary.
<!-- /FIGURE-PLACEHOLDER -->

**Fig. 2 | Secondary.**
**Table 1 | Summary.**
""",
                encoding="utf-8",
            )
            cp = run_cli("preflight", "--draft", str(draft), "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            res = json.loads(cp.stdout)
            self.assertTrue(res["HARD_INVARIANTS"]["passed"], res["HARD_INVARIANTS"]["blockers"])

            # audit-diff --strict-no-numeric-change MUST catch mutating "In Table 1, 5 cohorts" -> "999 cohorts"
            bk = root / "bk"
            self.assertEqual(run_cli("snapshot", "--files", str(draft), "--out", str(bk)).returncode, 0)
            draft.write_text(draft.read_text(encoding="utf-8").replace("In Table 1, 5 cohorts", "In Table 1, 999 cohorts"), encoding="utf-8")
            cp_mut = run_cli("audit-diff", "--before", str(bk), "--draft", str(draft), "--strict-no-numeric-change", "--json")
            self.assertEqual(cp_mut.returncode, 1)
            nd = json.loads(cp_mut.stdout)["numeric_diff"]
            self.assertIn("5", nd["unaccounted_dropped_tokens"])
            self.assertIn("999", nd["added_tokens"])

            # Broken panel range Fig. 99a–99c MUST NOT be silently dropped!
            draft.write_text("# T\n\n## Results\nSee Fig. 99a–99c.\n", encoding="utf-8")
            cp_bad = run_cli("preflight", "--draft", str(draft), "--strict-crossrefs", "--json")
            self.assertEqual(cp_bad.returncode, 1)
            self.assertIn("Fig. 99", " ".join(json.loads(cp_bad.stdout)["HARD_INVARIANTS"]["blockers"]))

    def test_c2_and_m9_citations_post_period_bio_names_footers_and_idempotence(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text(
                """# Study

## Results

We used AlphaFold2[2], ESM2[3], SARS-CoV-2[4], and Smith et al.[1]. Previously shown.[2]
Keep unbackticked arr[1] and x_i[2] untouched.

## References

1. Ref 1.
2. Ref 2.
3. Ref 3.
4. Ref 4.

---
*Footer note after references.*
""",
                encoding="utf-8",
            )
            cp = preview_fixture("renumber", "--draft", str(draft), "--citations", "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            self.assertEqual(json.loads(cp.stdout)["citations"]["mapping"], {"2": 1, "3": 2, "4": 3, "1": 4})
            once = draft.read_text(encoding="utf-8")
            self.assertIn("We used AlphaFold2[1], ESM2[2], SARS-CoV-2[3], and Smith et al.[4]. Previously shown.[1]", once)
            self.assertIn("Keep unbackticked arr[1] and x_i[2] untouched.", once)
            # M9: Footer rule stays AFTER the reordered bibliography
            self.assertLess(once.index("4. Ref 1."), once.index("---\n*Footer note after references.*"))

            # M9: Re-running renumber MUST be 100% idempotent (zero blank-line growth!)
            cp2 = preview_fixture("renumber", "--draft", str(draft), "--citations")
            self.assertEqual(cp2.returncode, 0, cp2.stderr)
            self.assertEqual(draft.read_text(encoding="utf-8"), once)

    def test_c3_m4_m5_parse_report_inline_placeholder_panel_targets_dup_hashes_and_deps(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a").mkdir()
            (root / "b").mkdir()
            da = root / "a" / "draft.md"
            db = root / "b" / "draft.md"
            da.write_text("# A\n", encoding="utf-8")
            db.write_text("# B\n", encoding="utf-8")
            sha_a = hashlib.sha256(da.read_bytes()).hexdigest()
            sha_b = hashlib.sha256(db.read_bytes()).hexdigest()

            rdir = root / "manuscript_reports"
            rdir.mkdir()
            # C3: backticked inline <!-- FIGURE-PLACEHOLDER: ... --> in Evidence & Rationale MUST NOT swallow report!
            (rdir / "08_consistency_audit.md").write_text(
                f"""---
skill: ms-consistency
generated_at: "2026-12-09T00:00:00Z"
manuscript_files:
  - "a/draft.md"
  - "b/draft.md"
manuscript_sha256:
  "a/draft.md": "{sha_a}"
  "b/draft.md": "{sha_b}"
target_venue: "Nature"
self_review_status: PASSED
recommendation_count: 1
---

### [CON-01] Pending figure placeholder check
- **Priority:** LOW
- **Category:** `pending_figure_placeholder`
- **Target:** `a/draft.md :: Fig. 2a`
- **Status:** `proposed`
- **Depends On:** `none`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** `a/draft.md:45` still contains `<!-- FIGURE-PLACEHOLDER: Fig. 2 | status: pending-render -->` awaiting render.
- **Action:** Render via `/ms-figures render` when text locks.
- **Self-Review Check:** `VERIFIED` — line 45 confirmed.

## Self-Review Audit Log
- Checked 1 card.
""",
                encoding="utf-8",
            )
            # C3b: unfenced placeholder starting directly on - **Action:** line + M4 panel target Fig. 2 vs Fig. 2a + Depends On
            (rdir / "03_prune_cut.md").write_text(
                f"""---
skill: ms-prune
generated_at: "2026-12-09T00:00:00Z"
manuscript_files:
  - "a/draft.md"
manuscript_sha256:
  "a/draft.md": "{sha_a}"
target_venue: "Nature"
self_review_status: PASSED
recommendation_count: 1
---

### [CUT-01] Cut panel 2a
- **Priority:** MEDIUM
- **Category:** `OFF_STORY`
- **Target:** `draft.md :: Figure 2`
- **Status:** `proposed`
- **Depends On:** `[CON-01], [SCR-99]`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Tangent.
- **Action:** <!-- FIGURE-PLACEHOLDER: Fig. 2 | status: pending-render -->
**Fig. 2 | Revised.**
<!-- /FIGURE-PLACEHOLDER -->
- **Self-Review Check:** `VERIFIED` — ok.

## Self-Review Audit Log
- Checked 1 card.
""",
                encoding="utf-8",
            )

            self.assertEqual(run_cli("validate", str(rdir / "08_consistency_audit.md")).returncode, 0)
            self.assertEqual(run_cli("validate", str(rdir / "03_prune_cut.md")).returncode, 0)

            cp_inv = run_cli("inventory", "--reports-dir", str(rdir), "--manuscript", str(da), "--manuscript", str(db), "--strict", "--json")
            self.assertEqual(cp_inv.returncode, 1, cp_inv.stdout + cp_inv.stderr)
            inv = json.loads(cp_inv.stdout)
            self.assertEqual(inv["blocked_ids"], ["CUT-01"])
            # M5: Neither report falsely flagged stale despite duplicate basename 'draft.md'
            self.assertEqual(inv["stale_reports"], [])
            # M4: Fig. 2a and Figure 2 normalize to identical 'fig 2' and collide!
            self.assertEqual(len(inv["conflicts"]), 1)
            self.assertEqual(inv["conflicts"][0]["target_key"], "fig 2")
            # Minor 2: active + dangling Depends On surfaced cleanly
            self.assertEqual(inv["dependencies"], [{"from": "CUT-01", "depends_on": "CON-01"}])
            self.assertEqual(inv["dangling_dependencies"], [{"from": "CUT-01", "missing_id": "SCR-99"}])

    def test_m6_m7_m8_m10_math_blocks_spelling_missing_flags_and_structured_abstract(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            # M6 aligned math + M7 greedy National Center + M10 multi-paragraph structured abstract
            draft.write_text(
                """# Study

## Abstract

**Background:** We study viral host range across clinical isolates from the National Center for Biotechnology Information.

**Results:** Our model achieves 0.91 AUROC and normalized the behavior of all tumor samples across ten diverse cohorts.

## Discovery of receptor motifs

$$\\begin{aligned}
L(\\theta) &= \\frac{1}{{n + 1}} \\sum x_i[1]
\\end{aligned}$$

Main body prose.
""",
                encoding="utf-8",
            )
            # M8: missing --supp must fail closed with exit 1
            self.assertEqual(run_cli("preflight", "--draft", str(draft), "--supp", str(root / "nonexistent.md")).returncode, 1)

            # M6: aligned $$ block MUST NOT trigger false {{...}} or missing citation [1]
            # M7: 'normalized', 'behavior', 'tumor' after National Center MUST be caught under --spelling uk
            # M10: BOTH abstract paragraphs must count toward --max-abstract-words (25w cap exceeded!)
            cp = run_cli("preflight", "--draft", str(draft), "--max-abstract-words", "20", "--spelling", "uk", "--json")
            self.assertEqual(cp.returncode, 1)
            res = json.loads(cp.stdout)
            blk = " ".join(res["HARD_INVARIANTS"]["blockers"])
            self.assertNotIn("template token", blk)
            self.assertIn("Abstract word count", blk)
            self.assertIn("normalized", blk)
            self.assertIn("behavior", blk)
            self.assertIn("tumor", blk)

            # M6b: unclosed $$ block MUST fail closed with a hard blocker
            unclosed = root / "unclosed.md"
            unclosed.write_text("# T\n\n## Results\n$$\nx = 1\nStill unclosed TODO: leak\n", encoding="utf-8")
            cp_u = run_cli("preflight", "--draft", str(unclosed), "--json")
            self.assertEqual(cp_u.returncode, 1)
            self.assertIn("Unclosed '$$'", " ".join(json.loads(cp_u.stdout)["HARD_INVARIANTS"]["blockers"]))


class TestRound4HardeningRegressions(unittest.TestCase):
    def test_v063_c1_m2_underscore_italics_bio_ids_and_blank_line_doi_refs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text(
                """# Study

## Results

First we tested *Bacillus subtilis*[2], then _Escherichia coli_[1], UniRef_50[3], E.coli[4], and each row[5] with microbial mat[6] and attention tensor[7]. Keep x_i[1] and df.iloc[2] untouched. Cost was $50/sample [2], max=$100.

## References

1. Ref 1 (E. coli).

https://doi.org/10.1038/e-coli

2. Ref 2 (B. subtilis).

3. Ref 3 (UniRef).
4. Ref 4.
5. Ref 5.
6. Ref 6.
7. Ref 7.

---
*Footer stays at bottom.*
""",
                encoding="utf-8",
            )
            cp = preview_fixture("renumber", "--draft", str(draft), "--citations", "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            res = json.loads(cp.stdout)
            # C1 + M2: ALL 7 refs parsed and remapped ({2:1, 1:2, 3:3, ...})
            self.assertEqual(res["citations"]["mapping"], {"2": 1, "1": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7})
            nd = draft.read_text(encoding="utf-8")
            self.assertIn("*Bacillus subtilis*[1], then _Escherichia coli_[2], UniRef_50[3], E.coli[4], and each row[5]", nd)
            self.assertIn("Cost was $50/sample [1], max=$100.", nd)
            self.assertIn("Keep x_i[1] and df.iloc[2] untouched.", nd)
            self.assertIn("2. Ref 1 (E. coli).\nhttps://doi.org/10.1038/e-coli", nd)
            self.assertLess(nd.index("7. Ref 7."), nd.index("---\n*Footer stays at bottom.*"))

    def test_v063_c2_c3_m2_plural_ranges_bio_panel_tails_and_placeholder_panel_titles(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            supp = root / "SUPPLEMENTARY.md"
            draft.write_text(
                """# Study

## Results

As shown in Figs. 1–2, 120 genomes were analyzed (Figs. 1a–b, 42 isolates passed QC).
In Tables 1–2, 5 cohorts exceeded threshold, and in Figs. 1, 2, 77 samples replicated.
See Supplementary Figs. S1–S2, 33 controls.
Panels: (Fig. 1a, p-value < 0.001, t-test, k-mer, e.g., cohort A, s.d. = 0.2) and (Fig. 1A, E. coli, T-cell, R^2 = 0.85, F(1,20) = 5.4, N/A, I observed).
Inline code `scores[1]` and math $M[2]$ plus $2.5 \\times 10^{-4}$ are preserved.

<!-- FIGURE-PLACEHOLDER: Fig. 1 | status: pending-render -->
**Fig. 1 | Main summary.**
- **Panel a: Overview** of host range.
- **Panel b:** Validation curve.
- **Draft legend:** Concise summary.
<!-- /FIGURE-PLACEHOLDER -->

**FIG. 2 | Secondary panel.**
**Table 1 | T1.**
**Table 2 | T2.**
""",
                encoding="utf-8",
            )
            supp.write_text("### Supplementary Fig. S1\nA.\n### Supplementary Fig. S2\nB.\n", encoding="utf-8")

            # C2 + C3 + m2: ZERO false blockers!
            cp = run_cli("preflight", "--draft", str(draft), "--supp", str(supp), "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            res = json.loads(cp.stdout)
            self.assertTrue(res["HARD_INVARIANTS"]["passed"], res["HARD_INVARIANTS"]["blockers"])
            # m2: both Panel a (with `: Title` inside bold) and Panel b extracted, AND uppercase FIG. 2 legend counted
            ph1 = res["PLACEHOLDER_STATUS"]["pending_figure_placeholders"][0]
            self.assertEqual(ph1["panels"], ["a", "b"])
            self.assertTrue(any(l["label"] == "FIG. 2" for l in res["word_counts"]["legends"]))

            # C2 + m3 + m4: audit-diff --strict-no-numeric-change catches mutating prose numbers after ranges & inline code/math indices
            bk = root / "bk"
            self.assertEqual(run_cli("snapshot", "--files", str(draft), str(supp), "--out", str(bk)).returncode, 0)
            mut = (
                draft.read_text(encoding="utf-8")
                .replace("Figs. 1–2, 120 genomes", "Figs. 1–2, 999 genomes")
                .replace("Tables 1–2, 5 cohorts", "Tables 1–2, 888 cohorts")
                .replace("`scores[1]`", "`scores[7]`")
                .replace("$M[2]$", "$M[8]$")
            )
            draft.write_text(mut, encoding="utf-8")
            cp_mut = run_cli("audit-diff", "--before", str(bk), "--draft", str(draft), "--supp", str(supp), "--strict-no-numeric-change", "--json")
            self.assertEqual(cp_mut.returncode, 1)
            nd = json.loads(cp_mut.stdout)["numeric_diff"]
            for tok in ("120", "5", "1", "2"):
                self.assertIn(tok, nd["unaccounted_dropped_tokens"])
            for tok in ("999", "888", "7", "8"):
                self.assertIn(tok, nd["added_tokens"])

            # M5: audit-diff with explicit --draft NOT in snapshot MUST fail closed (exit 1)
            other = root / "draft.template.md"
            other.write_text("# Other\n", encoding="utf-8")
            self.assertEqual(run_cli("audit-diff", "--before", str(bk), "--draft", str(other)).returncode, 1)

    def test_v063_m1_m1_adjacent_insight_conflicts_and_strict_rec_id_deps(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text("# D\n", encoding="utf-8")
            sha = hashlib.sha256(draft.read_bytes()).hexdigest()
            rdir = root / "manuscript_reports"
            rdir.mkdir()
            (rdir / "03_prune_cut.md").write_text(
                f"""---
skill: ms-prune
generated_at: "2026-12-09T01:00:00Z"
manuscript_files:
  - draft.md
manuscript_sha256:
  draft.md: "{sha}"
target_venue: "Nature"
self_review_status: PASSED
recommendation_count: 1
---

### [CUT-01] Cross-cutting framing idea
- **Priority:** MEDIUM
- **Category:** `adjacent_insight`
- **Target:** `draft.md :: Fig. 1`
- **Status:** `proposed`
- **Depends On:**
  - `[TOOL-01]`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Adjacent insight, not a cut. Reconciles IC-01 and COVID-19 subset.
- **Action:** Highlight scaling in Fig. 1.
- **Self-Review Check:** `VERIFIED` — ok.

## Self-Review Audit Log
- Checked 1 item.
""",
                encoding="utf-8",
            )
            (rdir / "10_tool_audit.md").write_text(
                f"""---
skill: ms-tool
generated_at: "2026-12-09T01:00:00Z"
manuscript_files:
  - draft.md
manuscript_sha256:
  draft.md: "{sha}"
target_venue: "Nature"
self_review_status: PASSED
recommendation_count: 1
---

### [TOOL-01] Tool bug
- **Priority:** HIGH
- **Category:** `tool_bug`
- **Target:** `draft.md :: Fig. 1`
- **Status:** `proposed`
- **Depends On:** `none`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Bug.
- **Action:** Fix bug; Affects manuscript numbers: yes.
- **Self-Review Check:** `VERIFIED` — ok.

## Self-Review Audit Log
- Checked 1 item.
""",
                encoding="utf-8",
            )
            cp = run_cli("inventory", "--reports-dir", str(rdir), "--manuscript", str(draft), "--strict", "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            inv = json.loads(cp.stdout)
            # M1: CUT-01 (adjacent_insight) vs TOOL-01 must NOT classify as scrutinize_vs_cut!
            self.assertEqual(len(inv["conflicts"]), 1)
            self.assertEqual(inv["conflicts"][0]["type"], "multi_skill_same_target")
            # m1: Multi-line Depends On parses [TOOL-01] and ignores prose identifiers in Evidence.
            self.assertEqual(inv["dependencies"], [{"from": "CUT-01", "depends_on": "TOOL-01"}])
            self.assertEqual(inv["dangling_dependencies"], [])

    def test_v070_ms_open_report_and_config_write_locks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text("# D\n", encoding="utf-8")
            sha = hashlib.sha256(draft.read_bytes()).hexdigest()
            rdir = root / "manuscript_reports"
            rdir.mkdir()
            gcfg = root / "global_studio_config.json"

            # 1. Default config allows both manuscript and plugin edits
            self.assertEqual(run_cli("config", "check", "--action", "manuscript", "--global-config", str(gcfg), "--reports-dir", str(rdir)).returncode, 0)
            self.assertEqual(run_cli("config", "check", "--action", "plugin", "--global-config", str(gcfg), "--reports-dir", str(rdir)).returncode, 0)

            # 2. Global --read-only locks BOTH manuscript and plugin edits
            cp_ro = run_cli("config", "set", "--read-only", "--global-config", str(gcfg), "--json")
            self.assertEqual(cp_ro.returncode, 0, cp_ro.stderr)
            self.assertFalse(json.loads(cp_ro.stdout)["effective"]["allow_manuscript_edits"])
            self.assertFalse(json.loads(cp_ro.stdout)["effective"]["allow_plugin_edits"])
            self.assertEqual(run_cli("config", "check", "--action", "manuscript", "--global-config", str(gcfg), "--reports-dir", str(rdir)).returncode, 1)
            self.assertEqual(run_cli("config", "check", "--action", "plugin", "--global-config", str(gcfg), "--reports-dir", str(rdir)).returncode, 1)

            # 3. Fail-closed intersection: even if local config says true, global false keeps it locked
            self.assertEqual(
                run_cli("config", "set", "--scope", "local", "--reports-dir", str(rdir), "--global-config", str(gcfg), "--allow-all").returncode,
                0,
            )
            self.assertEqual(run_cli("config", "check", "--action", "manuscript", "--global-config", str(gcfg), "--reports-dir", str(rdir)).returncode, 1)

            # 4. Global --allow-all + local --allow-manuscript-edits false locks ONLY manuscript (plugin stays allowed)
            self.assertEqual(run_cli("config", "set", "--allow-all", "--global-config", str(gcfg)).returncode, 0)
            self.assertEqual(
                run_cli("config", "set", "--scope", "local", "--reports-dir", str(rdir), "--global-config", str(gcfg), "--allow-manuscript-edits", "false").returncode,
                0,
            )
            self.assertEqual(run_cli("config", "check", "--action", "manuscript", "--global-config", str(gcfg), "--reports-dir", str(rdir)).returncode, 1)
            self.assertEqual(run_cli("config", "check", "--action", "plugin", "--global-config", str(gcfg), "--reports-dir", str(rdir)).returncode, 0)

            # 5. Validate 11_open_review.md (ms-open / OPEN-01), verify studio_config.json ignored by inventory & preserved by archive-round
            open_rep = rdir / "11_open_review.md"
            open_rep.write_text(
                f"""---
skill: ms-open
generated_at: "2026-12-09T01:30:00Z"
manuscript_files:
  - draft.md
manuscript_sha256:
  draft.md: "{sha}"
target_venue: "Nature"
self_review_status: PASSED
recommendation_count: 1
---

### [OPEN-01] Elevate buried scaling law to the headline claim
- **Priority:** HIGH
- **Category:** `hidden_gem`
- **Target:** `draft.md :: Results — Section 4`
- **Status:** `proposed`
- **Depends On:** `none`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Section 4 reveals a universal scaling law currently buried as a secondary check.
- **Action:** Reframe the Abstract and Section 1 around the scaling law.
- **Self-Review Check:** `VERIFIED` — section 4 verified directly.

## Self-Review Audit Log
- Checked 1 card.
""",
                encoding="utf-8",
            )
            self.assertEqual(run_cli("validate", str(open_rep)).returncode, 0)
            cp_inv = run_cli("inventory", "--reports-dir", str(rdir), "--manuscript", str(draft), "--strict", "--json")
            self.assertEqual(cp_inv.returncode, 0, cp_inv.stdout + cp_inv.stderr)
            self.assertEqual(json.loads(cp_inv.stdout)["report_count"], 1)

            self.assertEqual(run_cli("archive-round", "--reports-dir", str(rdir)).returncode, 0)
            self.assertTrue((rdir / "studio_config.json").is_file(), "studio_config.json must survive archive-round")
            self.assertFalse(open_rep.exists())


class TestV071HardeningAndFeatures(unittest.TestCase):
    def test_v071_c1_m1_m2_config_hardening_and_renumber_write_lock(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            rdir = root / "manuscript_reports"
            rdir.mkdir()
            gcfg = root / "global_cfg.json"

            # C1: Conflicting config set flags must fail closed
            self.assertEqual(run_cli("config", "set", "--read-only", "--allow-all", "--global-config", str(gcfg)).returncode, 1)
            self.assertEqual(
                run_cli("config", "set", "--read-only", "--allow-manuscript-edits", "true", "--global-config", str(gcfg)).returncode, 1
            )
            self.assertEqual(
                run_cli("config", "set", "--allow-all", "--allow-plugin-edits", "false", "--global-config", str(gcfg)).returncode, 1
            )

            # C1: Unknown key in studio_config.json (typo!) must fail closed
            typo_cfg = root / "typo_cfg.json"
            typo_cfg.write_text('{"allow_manuscript_edit": false}\n', encoding="utf-8")
            self.assertEqual(run_cli("config", "check", "--action", "manuscript", "--global-config", str(typo_cfg)).returncode, 1)
            self.assertEqual(run_cli("config", "show", "--global-config", str(typo_cfg)).returncode, 1)

            # C1: Regular file or broken symlink as --reports-dir must fail closed
            not_a_dir = root / "not_a_dir.txt"
            not_a_dir.write_text("x", encoding="utf-8")
            self.assertEqual(
                run_cli("config", "check", "--action", "manuscript", "--global-config", str(gcfg), "--reports-dir", str(not_a_dir)).returncode, 1
            )
            if os.name != "nt":
                broken_dir = root / "broken_reports_link"
                broken_dir.symlink_to(root / "does_not_exist_target")
                self.assertEqual(
                    run_cli("config", "check", "--action", "manuscript", "--global-config", str(gcfg), "--reports-dir", str(broken_dir)).returncode, 1
                )
                broken_cfg = root / "broken_cfg.json"
                broken_cfg.symlink_to(root / "missing_cfg.json")
                self.assertEqual(
                    run_cli("config", "check", "--action", "plugin", "--global-config", str(broken_cfg)).returncode, 1
                )

            # m2: Nonexistent parent for --scope local --reports-dir must fail closed
            bad_local = root / "nonexistent_parent" / "manuscript_reports"
            self.assertEqual(
                run_cli("config", "set", "--scope", "local", "--reports-dir", str(bad_local), "--read-only", "--global-config", str(gcfg)).returncode,
                1,
            )

            # m1: Local-only lock prints exact local --reports-dir re-enable hint (and not misleading global hint)
            self.assertEqual(
                run_cli("config", "set", "--scope", "local", "--reports-dir", str(rdir), "--allow-manuscript-edits", "false", "--global-config", str(gcfg)).returncode,
                0,
            )
            cp_chk = run_cli("config", "check", "--action", "manuscript", "--global-config", str(gcfg), "--reports-dir", str(rdir))
            self.assertEqual(cp_chk.returncode, 1)
            self.assertIn("--scope local --reports-dir", cp_chk.stdout)
            self.assertNotIn("--scope global", cp_chk.stdout)

            # M1: legacy write command refuses edits (auto-detecting local manuscript_reports/), while --dry-run succeeds
            draft = root / "draft.md"
            orig_draft = "# Title\n\n## Results\nSecond [2] then first [1].\n\n## References\n\n1. Ref A.\n2. Ref B.\n"
            draft.write_text(orig_draft, encoding="utf-8")
            cp_dry = run_cli("renumber", "--draft", str(draft), "--citations", "--dry-run", "--global-config", str(gcfg))
            self.assertEqual(cp_dry.returncode, 0, cp_dry.stderr)
            cp_locked = run_cli("renumber", "--draft", str(draft), "--citations", "--global-config", str(gcfg))
            self.assertEqual(cp_locked.returncode, 1)
            self.assertIn("removed", cp_locked.stderr)
            self.assertEqual(draft.read_text(encoding="utf-8"), orig_draft)

            # Also blocked by MS_STUDIO_GLOBAL_CONFIG env override even after unlocking local
            self.assertEqual(
                run_cli("config", "set", "--scope", "local", "--reports-dir", str(rdir), "--allow-all", "--global-config", str(gcfg)).returncode, 0
            )
            self.assertEqual(run_cli("config", "set", "--read-only", "--global-config", str(gcfg)).returncode, 0)
            cp_env_locked = run_cli("renumber", "--draft", str(draft), "--citations", env_override={"MS_STUDIO_GLOBAL_CONFIG": str(gcfg)})
            self.assertEqual(cp_env_locked.returncode, 1)
            self.assertEqual(draft.read_text(encoding="utf-8"), orig_draft)

    def test_v071_c2_m4_last_ref_blank_line_doi_and_currency_paren_citations(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            # C2: blank-line DOI on the LAST reference + trailing prose; M4: $500 (see [2]; max=$1,000) + $500 [1], max=$1,000 + $2(x + 1)$
            draft.write_text(
                """# Title

## Results
Compute cost was $500 (see [2]; max=$1,000) and $500 [1], max=$1,000, with formula $2(x + 1)$ held fixed.

## References

1. Author A. First study. Nature (2023).

doi:10.1038/first

2. Author B. Last study. Science (2024).

https://doi.org/10.1126/last

Acknowledgements: Supported by grant XYZ.
""",
                encoding="utf-8",
            )
            # M4: preflight must detect BOTH [2] and [1] (zero orphaned-ref warning!)
            cp_pre = run_cli("preflight", "--draft", str(draft), "--json")
            self.assertEqual(cp_pre.returncode, 0, cp_pre.stdout + cp_pre.stderr)
            warns = " ".join(json.loads(cp_pre.stdout)["HARD_INVARIANTS"]["warnings"])
            self.assertNotIn("Orphaned", warns)

            # C2 + M4: renumber swaps [2] -> [1] inside currency prose AND keeps https://doi.org/10.1126/last attached to Author B!
            cp_ren = preview_fixture("renumber", "--draft", str(draft), "--citations")
            self.assertEqual(cp_ren.returncode, 0, cp_ren.stderr)
            updated = draft.read_text(encoding="utf-8")
            self.assertIn("$500 (see [1]; max=$1,000) and $500 [2], max=$1,000", updated)
            self.assertIn("$2(x + 1)$", updated)
            idx_b = updated.index("1. Author B.")
            idx_doi_b = updated.index("https://doi.org/10.1126/last")
            idx_a = updated.index("2. Author A.")
            idx_ack = updated.index("Acknowledgements: Supported by grant XYZ.")
            self.assertTrue(idx_b < idx_doi_b < idx_a < idx_ack, updated)

            # C2b: Horizontal rule followed by numbered footnote stays in trailing_lines (not pulled into last_entry_idx)
            draft_hr = root / "draft_hr.md"
            draft_hr.write_text(
                """# Title

## Results
See [2] then [1].

## References

1. Alpha.

2. Beta.

---

1. Footnote kept below rule.
""",
                encoding="utf-8",
            )
            cp_hr = preview_fixture("renumber", "--draft", str(draft_hr), "--citations")
            self.assertEqual(cp_hr.returncode, 0, cp_hr.stderr)
            hr_txt = draft_hr.read_text(encoding="utf-8")
            self.assertLess(hr_txt.index("1. Beta."), hr_txt.index("2. Alpha."))
            self.assertLess(hr_txt.index("---"), hr_txt.index("1. Footnote kept below rule."))

    def test_v071_c3_m2_m3_m4_plural_decimals_panel_bio_terms_reversed_range_and_after_dir(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text(
                """# Title

## Results
In Figs. 1, 2, 77.5% of isolates passed QC (Fig. 1A, T cells, P value < 0.001, X chromosome, Z score).
In Tables 1, 2, 0.85 was achieved across 1,200 samples with a 42:1 ratio (Fig. 1a, t test, x axis, p values).
In Tables 1, 2, 1,200, the cohort median remained stable.

<!-- FIGURE-PLACEHOLDER: Fig. 1 | status: pending-render -->
**Fig. 1 | Main plot.**
- **Panel a:** Summary.
- **Panel b:** Breakdown.
<!-- /FIGURE-PLACEHOLDER -->

**Fig. 2 | Second plot.**
**Table 1 | First table.**
**Table 2 | Second table.**
""",
                encoding="utf-8",
            )
            # C3 + M2: ZERO false blockers!
            cp = run_cli("preflight", "--draft", str(draft), "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            self.assertTrue(json.loads(cp.stdout)["HARD_INVARIANTS"]["passed"])

            # C3: audit-diff --strict-no-numeric-change catches mutating 77.5%, 0.85, 1,200, 42
            bk = root / "bk"
            self.assertEqual(run_cli("snapshot", "--files", str(draft), "--out", str(bk)).returncode, 0)
            # m4: nonexistent --after directory must fail closed (exit 1)
            self.assertEqual(run_cli("audit-diff", "--before", str(bk), "--after", str(root / "no_such_dir")).returncode, 1)

            draft.write_text(
                draft.read_text(encoding="utf-8")
                .replace("77.5%", "88.5%")
                .replace("0.85", "0.95")
                .replace("1,200 samples", "1,500 samples")
                .replace("42:1", "55:1"),
                encoding="utf-8",
            )
            cp_mut = run_cli("audit-diff", "--before", str(bk), "--draft", str(draft), "--strict-no-numeric-change", "--json")
            self.assertEqual(cp_mut.returncode, 1)
            nd = json.loads(cp_mut.stdout)["numeric_diff"]
            for tok in ("77.5%", "0.85", "1200", "42"):
                self.assertIn(tok, nd["unaccounted_dropped_tokens"])
            for tok in ("88.5%", "0.95", "1500", "55"):
                self.assertIn(tok, nd["added_tokens"])

            # M2: Real undefined panel (Fig. 1a, z) and (Fig. 1A, Z) STILL caught
            d_bad_p = root / "bad_panel.md"
            d_bad_p.write_text(
                """# T

## Results
See (Fig. 1a, z) and (Fig. 1A, Z).

<!-- FIGURE-PLACEHOLDER: Fig. 1 | status: pending-render -->
**Fig. 1 | Main.**
- **Panel a:** A.
- **Panel b:** B.
<!-- /FIGURE-PLACEHOLDER -->
""",
                encoding="utf-8",
            )
            cp_bp = run_cli("preflight", "--draft", str(d_bad_p), "--strict-crossrefs", "--json")
            self.assertEqual(cp_bp.returncode, 1)
            self.assertIn("['z']", " ".join(json.loads(cp_bp.stdout)["HARD_INVARIANTS"]["blockers"]))

            # M3 + m4: 3+-item list after leading range (Figs. 1a–b, 2a–b, and 99a; Figs. 1–2, 4, and 99) AND reversed range (Figs. 99–1) catch Fig. 99!
            for snippet in (
                "See Figs. 1a–b, 2a–b, and 99a.",
                "See Figs. 1–2, 4, and 99.",
                "See Figs. 99–1.",
            ):
                d_rng = root / "bad_rng.md"
                d_rng.write_text(f"# T\n\n## Results\n{snippet}\n\n**Fig. 1 | A.**\n**Fig. 2 | B.**\n**Fig. 4 | D.**\n", encoding="utf-8")
                cp_r = run_cli("preflight", "--draft", str(d_rng), "--strict-crossrefs", "--json")
                self.assertEqual(cp_r.returncode, 1, snippet)
                self.assertIn("Fig. 99", " ".join(json.loads(cp_r.stdout)["HARD_INVARIANTS"]["blockers"]), snippet)

    def test_v071_yaml_frontmatter_numbers_binding_and_triage_md(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.template.md"
            nums = root / "numbers.json"
            nums.write_text(
                json.dumps({"_generated_at": "2026-12-09", "n_total": 420, "cohort": {"auroc": 0.94}, "unused_metric": 12}),
                encoding="utf-8",
            )
            # Idea #2 (YAML frontmatter with comment, US spelling, TODO, numbers) + Idea #1 (--numbers flat & dotted keys)
            draft.write_text(
                """---
# Pandoc / Quarto metadata
title: "Analyze color TODO: finalize 2026"
author:
  - Jane Doe
bibliography: refs.bib
---

# Title

## Abstract
We analysed {{n_total}} genomes and achieved AUROC {{cohort.auroc}} [2].

## Results
Primary evaluation confirmed AUROC {{cohort.auroc}} across {{n_total}} genomes [1].

## References

1. First ref.
2. Second ref.
""",
                encoding="utf-8",
            )
            cp_ok = run_cli("preflight", "--draft", str(draft), "--numbers", str(nums), "--spelling", "uk", "--max-abstract-words", "15", "--json")
            self.assertEqual(cp_ok.returncode, 0, cp_ok.stdout + cp_ok.stderr)
            res_ok = json.loads(cp_ok.stdout)
            self.assertTrue(res_ok["HARD_INVARIANTS"]["passed"])
            # YAML frontmatter must NOT inflate abstract word count or leak "color" / "TODO:"
            self.assertLessEqual(res_ok["word_counts"]["abstract_words"], 15)
            nb = res_ok["PLACEHOLDER_STATUS"]["numbers_binding"]
            self.assertEqual(nb["missing_keys"], [])
            self.assertEqual(nb["unused_keys"], ["unused_metric"])
            self.assertTrue(any("unused_metric" in w for w in res_ok["HARD_INVARIANTS"]["warnings"]))

            # Renumber must preserve leading YAML frontmatter byte-for-byte
            cp_ren = preview_fixture("renumber", "--draft", str(draft), "--citations")
            self.assertEqual(cp_ren.returncode, 0, cp_ren.stderr)
            self.assertTrue(draft.read_text(encoding="utf-8").startswith("---\n# Pandoc / Quarto metadata\n"))

            # Missing key in --numbers fails closed on BOTH preflight and audit-diff
            bk = root / "bk"
            self.assertEqual(run_cli("snapshot", "--files", str(draft), "--out", str(bk)).returncode, 0)
            draft.write_text(draft.read_text(encoding="utf-8") + "\nExtra {{missing_key}}.\n", encoding="utf-8")
            cp_miss = run_cli("preflight", "--draft", str(draft), "--numbers", str(nums), "--json")
            self.assertEqual(cp_miss.returncode, 1)
            self.assertIn("missing_key", " ".join(json.loads(cp_miss.stdout)["HARD_INVARIANTS"]["blockers"]))
            cp_aud_miss = run_cli("audit-diff", "--before", str(bk), "--draft", str(draft), "--numbers", str(nums), "--json")
            self.assertEqual(cp_aud_miss.returncode, 1)
            self.assertIn("missing_key", " ".join(json.loads(cp_aud_miss.stdout)["blockers"]))

            # Nonexistent --numbers fails closed
            self.assertEqual(run_cli("preflight", "--draft", str(draft), "--numbers", str(root / "no.json")).returncode, 1)

            # Idea #3: inventory --triage-md produces priority-grouped Markdown table with report:line, conflicts, deps
            rdir = root / "manuscript_reports"
            rdir.mkdir()
            sha = hashlib.sha256(draft.read_bytes()).hexdigest()
            (rdir / "04_analysis_audit.md").write_text(
                f"""---
skill: ms-scrutinize
generated_at: "2026-12-09T01:40:00Z"
manuscript_files:
  - draft.template.md
manuscript_sha256:
  draft.template.md: "{sha}"
target_venue: "Nature"
self_review_status: PASSED
recommendation_count: 1
---

### [SCR-01] Verify scaling outlier
- **Priority:** HIGH
- **Category:** `verification_experiment`
- **Target:** `draft.template.md :: Results`
- **Status:** `proposed`
- **Depends On:** `none`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Check leverage.
- **Action:** Run leave-one-out check.
- **Self-Review Check:** `VERIFIED` — ok.

## Self-Review Audit Log
- Checked 1.
""",
                encoding="utf-8",
            )
            (rdir / "03_prune_cut.md").write_text(
                f"""---
skill: ms-prune
generated_at: "2026-12-09T01:41:00Z"
manuscript_files:
  - draft.template.md
manuscript_sha256:
  draft.template.md: "{sha}"
target_venue: "Nature"
self_review_status: PASSED
recommendation_count: 1
---

### [CUT-01] Trim secondary sweep
- **Priority:** LOW
- **Category:** `density_overload`
- **Target:** `draft.template.md :: Results`
- **Status:** `proposed`
- **Depends On:** `[SCR-01]`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Dense.
- **Action:** Move sweep to Supplement.
- **Self-Review Check:** `VERIFIED` — ok.

## Self-Review Audit Log
- Checked 1.
""",
                encoding="utf-8",
            )
            cp_tri = run_cli("inventory", "--reports-dir", str(rdir), "--manuscript", str(draft), "--strict", "--triage-md")
            self.assertEqual(cp_tri.returncode, 0, cp_tri.stderr)
            out = cp_tri.stdout
            self.assertIn("| Rec-ID | Priority | Status | Source | Category | Target | Conflicts | Depends On | Title |", out)
            self.assertIn("`SCR-01`", out)
            self.assertIn("`CUT-01`", out)
            self.assertIn("scrutinize_vs_cut(CUT-01)", out)
            self.assertIn("| SCR-01 |", out)
            self.assertIn("04_analysis_audit.md:", out)
            self.assertLess(out.index("`SCR-01`"), out.index("`CUT-01`"), "HIGH priority must precede LOW priority")


class TestV081HardeningAndFeatures(unittest.TestCase):
    def test_v081_c1_m1_anti_backtracking_ranges_and_conjunction_bio_panels(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text(
                """# Title

## Results
In Figs. 1 and 77.5% of isolates passed. In Figs. 1 and 120% of baseline was observed.
In Tables 1 and 42:1 ratio was observed. In Figs. 1 and 12,000 genomes were screened.
In Tables 1 and 12.5 mg/ml remained active. In Figs. 1–2, 42; sensitivity fell (see Figs. 1–2, 42).
In Figs. 1–2, 5 and 10 ng/ml yielded signal.
In Fig. 1A and T cells expanded alongside Fig. 1A and B cells on Fig. 1A and X chromosome.
Meanwhile Fig. 1a and p values, Fig. 1a and t tests, and Fig. 1a and x axis remained stable.

<!-- FIGURE-PLACEHOLDER: Fig. 1 | status: pending-render -->
**Fig. 1 | Main plot.**
- **Panel a:** Summary.
- **Panel b:** Breakdown.
<!-- /FIGURE-PLACEHOLDER -->

**Fig. 2 | Second plot.**
**Table 1 | Summary table.**
""",
                encoding="utf-8",
            )
            cp = run_cli("preflight", "--draft", str(draft), "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            self.assertTrue(json.loads(cp.stdout)["HARD_INVARIANTS"]["passed"])

            # C1 + M1: audit-diff --strict-no-numeric-change catches mutating every protected prose number!
            bk = root / "bk"
            self.assertEqual(run_cli("snapshot", "--files", str(draft), "--out", str(bk)).returncode, 0)
            draft.write_text(
                draft.read_text(encoding="utf-8")
                .replace("77.5%", "88.5%")
                .replace("12,000", "22,000")
                .replace("42;", "55;")
                .replace("5 and 10 ng/ml", "6 and 11 ng/ml"),
                encoding="utf-8",
            )
            cp_mut = run_cli("audit-diff", "--before", str(bk), "--draft", str(draft), "--strict-no-numeric-change", "--json")
            self.assertEqual(cp_mut.returncode, 1)
            nd = json.loads(cp_mut.stdout)["numeric_diff"]
            for tok in ("77.5%", "12000", "42", "5", "10"):
                self.assertIn(tok, nd["unaccounted_dropped_tokens"])
            for tok in ("88.5%", "22000", "55", "6", "11"):
                self.assertIn(tok, nd["added_tokens"])

            # Real broken range list & real undefined conjunction panel STILL caught
            bad = root / "bad.md"
            bad.write_text(
                """# T

## Results
See Figs. 1–2, 4, and 99. Also Fig. 1a and z show drift.

<!-- FIGURE-PLACEHOLDER: Fig. 1 | status: pending-render -->
**Fig. 1 | Main.**
- **Panel a:** A.
- **Panel b:** B.
<!-- /FIGURE-PLACEHOLDER -->

**Fig. 2 | B.**
**Fig. 4 | D.**
""",
                encoding="utf-8",
            )
            cp_bad = run_cli("preflight", "--draft", str(bad), "--strict-crossrefs", "--json")
            self.assertEqual(cp_bad.returncode, 1)
            blk = " ".join(json.loads(cp_bad.stdout)["HARD_INVARIANTS"]["blockers"])
            self.assertIn("Fig. 99", blk)
            self.assertIn("['z']", blk)

    def test_v081_c2_i1_restore_write_lock_and_symlink_renumber(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            gcfg = root / "global_cfg.json"
            rdir = root / "manuscript_reports"
            rdir.mkdir()
            draft = root / "draft.md"
            draft.write_text("# V1\n", encoding="utf-8")
            bk = rdir / "backups" / "snap1"
            self.assertEqual(run_cli("snapshot", "--files", str(draft), "--out", str(bk)).returncode, 0)
            draft.write_text("# V2\n", encoding="utf-8")

            # Global --read-only blocks restore while --dry-run still works
            self.assertEqual(run_cli("config", "set", "--read-only", "--global-config", str(gcfg)).returncode, 0)
            self.assertEqual(run_cli("restore", "--backup", str(bk), "--dry-run", "--global-config", str(gcfg)).returncode, 0)
            cp_blk_g = run_cli("restore", "--backup", str(bk), "--global-config", str(gcfg))
            self.assertEqual(cp_blk_g.returncode, 1)
            self.assertIn("LOCKED", cp_blk_g.stderr)
            self.assertEqual(draft.read_text(encoding="utf-8"), "# V2\n")

            # Unlock global, lock local manuscript_reports/ -> restore auto-detects local lock & blocks!
            self.assertEqual(run_cli("config", "set", "--allow-all", "--global-config", str(gcfg)).returncode, 0)
            self.assertEqual(
                run_cli("config", "set", "--scope", "local", "--reports-dir", str(rdir), "--allow-manuscript-edits", "false", "--global-config", str(gcfg)).returncode,
                0,
            )
            cp_blk_l = run_cli("restore", "--backup", str(bk), "--global-config", str(gcfg))
            self.assertEqual(cp_blk_l.returncode, 1)
            self.assertEqual(draft.read_text(encoding="utf-8"), "# V2\n")

            # Symlinked draft (docs/draft.md -> ../src/draft.md) respects docs/manuscript_reports/studio_config.json!
            if os.name != "nt":
                src_dir = root / "src"
                docs_dir = root / "docs"
                src_dir.mkdir()
                docs_dir.mkdir()
                real_draft = src_dir / "draft.md"
                orig = "# T\n\n## Results\nSecond [2] then [1].\n\n## References\n\n1. A.\n2. B.\n"
                real_draft.write_text(orig, encoding="utf-8")
                sym_draft = docs_dir / "draft.md"
                sym_draft.symlink_to(real_draft)
                docs_rdir = docs_dir / "manuscript_reports"
                docs_rdir.mkdir()
                self.assertEqual(
                    run_cli("config", "set", "--scope", "local", "--reports-dir", str(docs_rdir), "--allow-manuscript-edits", "false", "--global-config", str(gcfg)).returncode,
                    0,
                )
                cp_sym = run_cli("renumber", "--draft", str(sym_draft), "--citations", "--global-config", str(gcfg))
                self.assertEqual(cp_sym.returncode, 1)
                self.assertIn("removed", cp_sym.stderr)
                self.assertEqual(real_draft.read_text(encoding="utf-8"), orig)

    def test_v081_c3_c4_m8_m3_m4_i2_triage_invalid_audit_text_hash_collision_and_archive_only(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.template.md"
            draft.write_text("# T\n\n## Results\nValue is {{main_auc}}.\n", encoding="utf-8")
            sha = hashlib.sha256(draft.read_bytes()).hexdigest()

            # m4: missing reports-dir JSON includes stable schema keys
            cp_empty = run_cli("inventory", "--reports-dir", str(root / "no_reports"), "--json")
            self.assertEqual(cp_empty.returncode, 0)
            empty_data = json.loads(cp_empty.stdout)
            for k in ("active_priorities", "dependencies", "dangling_dependencies"):
                self.assertIn(k, empty_data)

            # M8: missing --manuscript fails closed (exit 1)
            self.assertEqual(
                run_cli("inventory", "--reports-dir", str(root / "no_reports"), "--manuscript", str(root / "missing.md")).returncode, 1
            )

            # C3 + I2a: inventory --strict --triage-md prints invalid report errors, rejected count, and escapes pipes/backticks
            rdir = root / "manuscript_reports"
            rdir.mkdir()
            (rdir / "01_lit_novelty.md").write_text(
                f"""---
skill: ms-novelty
generated_at: "2026-12-09T02:00:00Z"
manuscript_files:
  - draft.template.md
manuscript_sha256:
  draft.template.md: "{sha}"
target_venue: "Nature"
self_review_status: PASSED
recommendation_count: 2
---

### [LIT-01] Cite `foo|bar` baseline
- **Priority:** HIGH
- **Category:** `add_citation`
- **Target:** `draft.template.md :: Results | `foo``
- **Status:** `proposed`
- **Depends On:** `none`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Missing baseline.
- **Action:** Add citation.
- **Self-Review Check:** `VERIFIED` — ok.

### [LIT-02] Rejected card
- **Priority:** LOW
- **Category:** `add_citation`
- **Target:** `draft.template.md :: Discussion`
- **Status:** `rejected`
- **Depends On:** `none`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Minor.
- **Action:** Optional.
- **Self-Review Check:** `VERIFIED` — ok.

## Self-Review Audit Log
- Checked 2.
""",
                encoding="utf-8",
            )
            (rdir / "02_structure_cohesion.md").write_text(
                f"""---
skill: ms-structure
generated_at: "2026-12-09T02:00:00Z"
manuscript_files:
  - draft.template.md
manuscript_sha256:
  draft.template.md: "{sha}"
target_venue: "Nature"
self_review_status: PASSED
recommendation_count: 1
---

### [STR-01] Missing audit log report
- **Priority:** MEDIUM
- **Category:** `reorder_sections`
- **Target:** `draft.template.md :: Results`
- **Status:** `proposed`
- **Depends On:** `none`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Flow.
- **Action:** Reorder.
- **Self-Review Check:** `VERIFIED` — ok.
""",
                encoding="utf-8",
            )
            cp_tri = run_cli("inventory", "--reports-dir", str(rdir), "--manuscript", str(draft), "--strict", "--triage-md")
            self.assertEqual(cp_tri.returncode, 1)
            self.assertIn("**Invalid reports (1):**", cp_tri.stdout)
            self.assertIn("02_structure_cohesion.md", cp_tri.stdout)
            self.assertIn("Self-Review Audit Log", cp_tri.stdout)
            self.assertIn("**Rejected cards (excluded from active table):** 1", cp_tri.stdout)
            self.assertIn("\\|", cp_tri.stdout)

            # I2b: archive-round --only moves ONLY the named stale file and rejects --only + --keep-file
            self.assertEqual(
                run_cli("archive-round", "--reports-dir", str(rdir), "--only", "02_structure_cohesion.md", "--keep-file", "01_lit_novelty.md").returncode,
                1,
            )
            cp_only = run_cli("archive-round", "--reports-dir", str(rdir), "--only", "02_structure_cohesion.md")
            self.assertEqual(cp_only.returncode, 0, cp_only.stderr)
            self.assertTrue((rdir / "01_lit_novelty.md").is_file())
            self.assertFalse((rdir / "02_structure_cohesion.md").exists())

            # C4: audit-diff non-JSON text mode prints dropped {{placeholder}} blocker explicitly!
            bk = root / "bk"
            self.assertEqual(run_cli("snapshot", "--files", str(draft), "--out", str(bk)).returncode, 0)
            draft.write_text("# T\n\n## Results\nValue removed.\n", encoding="utf-8")
            cp_aud = run_cli("audit-diff", "--before", str(bk), "--draft", str(draft))
            self.assertEqual(cp_aud.returncode, 1)
            self.assertIn("[BLOCKER] Template placeholder(s) dropped", cp_aud.stdout)
            self.assertIn("{{main_auc}}", cp_aud.stdout)

            # m3: hash parent/name collision without --base-dir falls back to full paths (no overwrite)
            p1 = root / "a" / "sub" / "draft.md"
            p2 = root / "b" / "sub" / "draft.md"
            p1.parent.mkdir(parents=True)
            p2.parent.mkdir(parents=True)
            p1.write_text("alpha", encoding="utf-8")
            p2.write_text("beta", encoding="utf-8")
            cp_h = run_cli("hash", str(p1), str(p2), "--json")
            self.assertEqual(cp_h.returncode, 0, cp_h.stderr)
            hdata = json.loads(cp_h.stdout)
            self.assertEqual(len(hdata["manuscript_sha256"]), 2)
            self.assertEqual(len(set(hdata["manuscript_files"])), 2)

    def test_v081_m2_m3_m4_m7_m1_m2_numbers_typed_yaml_flow_pandoc_h1_md_doi_and_math(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "pandoc.template.md"
            nums = root / "numbers.json"
            nums.write_text(
                json.dumps(
                    {
                        "_meta": "ignored",
                        "auroc": 0.9412,
                        "cohorts": [{"n": 50}],
                        "exp-2": 12,
                        "2026_cohort": 99,
                        "empty_dict": {},
                        "empty_list": [],
                        "null_metric": None,
                    }
                ),
                encoding="utf-8",
            )
            # M3 (flow list + ... closer), M4 (Pandoc H1 # Abstract / # Results / # Methods / # References),
            # M2 + I3 ({{auroc:.3f}}, {{cohorts.0.n}}, {{exp-2}}, {{2026_cohort}}), m1 (\\$$), m2 ($5–10 [2] / $5M [1]), M7 ([DOI](https://...))
            draft.write_text(
                """---
title: "Analyze color TODO: yaml"
keywords: [
  "phage",
  "color"
]
...

# Abstract
We analysed {{cohorts.0.n}} genomes and achieved AUROC {{auroc:.3f}} [2].

# Results
Cost was $5–10 [2] (max=$20) and $5M [1] (max=$10M) across {{exp-2}} and {{2026_cohort}}.

$$
a &= b \\\\
c &= d \\\\$$

# Methods
""" + ("methodword " * 50) + """

# References

1. Author A. First paper.

[DOI](https://doi.org/10.1038/first)

2. Author B. Second paper.

[DOI](https://doi.org/10.1126/second)

Notes: trailing prose.
""",
                encoding="utf-8",
            )
            cp = run_cli(
                "preflight", "--draft", str(draft), "--numbers", str(nums), "--spelling", "uk", "--max-main-words", "35", "--json"
            )
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            res = json.loads(cp.stdout)
            self.assertTrue(res["HARD_INVARIANTS"]["passed"], res["HARD_INVARIANTS"]["blockers"])
            self.assertLessEqual(res["word_counts"]["main_body_words"], 35)
            self.assertEqual(res["PLACEHOLDER_STATUS"]["numbers_binding"]["missing_keys"], [])
            self.assertEqual(res["PLACEHOLDER_STATUS"]["numbers_binding"]["null_keys"], [])
            self.assertEqual(res["PLACEHOLDER_STATUS"]["numbers_binding"]["unused_keys"], [])
            self.assertNotIn("Orphaned", " ".join(res["HARD_INVARIANTS"]["warnings"]))

            # M2: digits inside {{exp-2}} and {{2026_cohort}} must NOT leak into numeric tokens
            bk = root / "bk"
            self.assertEqual(run_cli("snapshot", "--files", str(draft), "--out", str(bk)).returncode, 0)
            cp_aud_ok = run_cli("audit-diff", "--before", str(bk), "--draft", str(draft), "--numbers", str(nums), "--strict-no-numeric-change", "--json")
            self.assertEqual(cp_aud_ok.returncode, 0, cp_aud_ok.stdout)

            # M7: renumber keeps final-ref [DOI](https://doi.org/10.1126/second) attached to Author B!
            cp_ren = preview_fixture("renumber", "--draft", str(draft), "--citations")
            self.assertEqual(cp_ren.returncode, 0, cp_ren.stderr)
            updated = draft.read_text(encoding="utf-8")
            self.assertLess(updated.index("1. Author B."), updated.index("https://doi.org/10.1126/second"))
            self.assertLess(updated.index("https://doi.org/10.1126/second"), updated.index("2. Author A."))
            self.assertLess(updated.index("2. Author A."), updated.index("Notes: trailing prose."))

            # M2 + I3: referencing null_metric and empty_dict BOTH fail closed!
            bad_tpl = root / "bad_tpl.md"
            bad_tpl.write_text("# T\n\n## Results\nBad {{null_metric:.2f}} and {{empty_dict}}.\n", encoding="utf-8")
            cp_bad = run_cli("preflight", "--draft", str(bad_tpl), "--numbers", str(nums), "--json")
            self.assertEqual(cp_bad.returncode, 1)
            blk = " ".join(json.loads(cp_bad.stdout)["HARD_INVARIANTS"]["blockers"])
            self.assertIn("bound to null", blk)
            self.assertIn("empty_dict", blk)

            # M3: parse_frontmatter accepts `...` closer and JSON-unescapes quoted Windows-style keys
            rep = root / "08_consistency_audit.md"
            rep.write_text(
                f"""---
skill: ms-consistency
generated_at: "2026-12-09T02:10:00Z"
manuscript_files:
  - "C:\\\\Users\\\\dev\\\\draft.md"
manuscript_sha256:
  "C:\\\\Users\\\\dev\\\\draft.md": "{hashlib.sha256(b'x').hexdigest()}"
target_venue: "Nature"
self_review_status: PASSED
recommendation_count: 0
...

## Recommendations
No changes recommended.

## Self-Review Audit Log
- Checked 0.
""",
                encoding="utf-8",
            )
            cp_val = run_cli("validate", str(rep), "--json")
            self.assertEqual(cp_val.returncode, 0, cp_val.stdout + cp_val.stderr)
            vdata = json.loads(cp_val.stdout)
            self.assertIn("C:\\Users\\dev\\draft.md", vdata["frontmatter"]["manuscript_sha256"])


class TestV082HardeningAndLifecycle(unittest.TestCase):
    def test_v082_c1_m3_m4_m5_m2_m4_pandoc_h1_subsections_formats_cell_plos_yaml_indent_gfm_and_ref_hr(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            nums = root / "numbers.json"
            nums.write_text(json.dumps({"n_genomes": 14200, "acc": 0.942, "delta": 0.125}), encoding="utf-8")

            # C1 + M3 + M5 + m2 + m4: Pandoc H1 with ## subsections inside Abstract/Methods/References,
            # indented `---`/`...` inside YAML block scalar, Python format specs (:, :.1%, :+.2f),
            # escaped backslash before GFM pipe (`\\|`), and numbered footnote below `---` in References.
            pandoc = root / "pandoc.template.md"
            pandoc.write_text(
                """---
title: "UK Study"
abstract: |
  First paragraph in YAML.
  ---
  Second paragraph with color and TODO: yaml-only.
  ...
---

# Abstract
## Background
We analysed {{n_genomes:,}} genomes.
## Results
Accuracy reached {{acc:.1%}} ({{delta:+.2f}} gain) [1].

# Introduction
Short intro sentence.

# Methods
## Data collection
""" + ("methoddata " * 40) + """
## Background
""" + ("methodbg " * 40) + """
## Summary
""" + ("methodsum " * 40) + """

# Results
Main results prose here [1].

| Metric | Value |
|---|---|
| Path \\\\| 0.94 |

# Discussion
Short discussion takeaway.

# References
## Primary literature
1. Author A. Tumor characterization study. Nature (2024).

---

3. Footnote below horizontal rule.
""",
                encoding="utf-8",
            )
            cp = run_cli(
                "preflight", "--draft", str(pandoc), "--numbers", str(nums),
                "--spelling", "uk", "--max-abstract-words", "15", "--max-main-words", "20", "--json",
            )
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            res = json.loads(cp.stdout)
            self.assertTrue(res["HARD_INVARIANTS"]["passed"], res["HARD_INVARIANTS"]["blockers"])
            self.assertGreater(res["word_counts"]["abstract_words"], 0)
            self.assertLessEqual(res["word_counts"]["abstract_words"], 15)
            self.assertLessEqual(res["word_counts"]["main_body_words"], 20)
            self.assertEqual(res["PLACEHOLDER_STATUS"]["numbers_binding"]["missing_keys"], [])
            # m4: footnote `3.` below `---` must NOT trigger an orphaned-ref warning
            self.assertNotIn("Orphaned", " ".join(res["HARD_INVARIANTS"]["warnings"]))

            # C1 (H1 title starting with "Methods:") + M4 (Cell Supplemental Information & PLOS Supporting Information)
            h2_draft = root / "h2.md"
            h2_draft.write_text(
                """# Methods: a fast neural predictor

Unheaded abstract paragraph of ten simple words right here.

## Results
Ten words in main results section of the manuscript draft.

## Discussion
Five words in the discussion.

## Supplemental Information
""" + ("cellsupp " * 40) + """

## Supporting Information
""" + ("plossupp " * 40) + """
""",
                encoding="utf-8",
            )
            cp_h2 = run_cli("preflight", "--draft", str(h2_draft), "--max-main-words", "25", "--json")
            self.assertEqual(cp_h2.returncode, 0, cp_h2.stdout + cp_h2.stderr)
            res_h2 = json.loads(cp_h2.stdout)
            self.assertGreaterEqual(res_h2["word_counts"]["abstract_words"], 8)
            self.assertLessEqual(res_h2["word_counts"]["main_body_words"], 25)

            # M5: parse_frontmatter must also ignore indented `---`/`...` inside YAML block scalars
            rep = root / "08_consistency_audit.md"
            rep.write_text(
                f"""---
skill: ms-consistency
generated_at: "2026-12-09T02:35:00Z"
notes: |
  indented marker:
  ---
  ...
manuscript_files:
  - h2.md
manuscript_sha256:
  h2.md: "{hashlib.sha256(h2_draft.read_bytes()).hexdigest()}"
target_venue: "Cell"
self_review_status: PASSED
recommendation_count: 0
---

## Recommendations
No changes recommended.

## Self-Review Audit Log
- Checked 0.
""",
                encoding="utf-8",
            )
            self.assertEqual(run_cli("validate", str(rep)).returncode, 0)

    def test_v082_c2_m1_m2_m6_m1_m5_renumber_same_refs_skip_indep_archive_only_inventory_and_pipes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text(
                "# Title\n\n## Results\nFirst cite [2], then [1].\n\n## References\n\n1. First Ref.\n2. Second Ref.\n",
                encoding="utf-8",
            )
            # M1: independent-bib Supplement with CRLF must NOT be rewritten on disk when skipped!
            indep_si = root / "SUPPLEMENTARY.md"
            si_bytes = b"# Supplement\r\n\r\nSee [1].\r\n\r\n## References\r\n\r\n1. SI Ref.\r\n"
            indep_si.write_bytes(si_bytes)
            old_mtime = indep_si.stat().st_mtime_ns - 10_000_000_000
            os.utime(indep_si, ns=(old_mtime, old_mtime))

            # C2: --refs pointing to --draft must renumber inline cleanly (both prose AND bibliography!)
            cp_ren = preview_fixture("renumber", "--draft", str(draft), "--refs", str(draft), "--supp", str(indep_si), "--citations")
            self.assertEqual(cp_ren.returncode, 0, cp_ren.stderr)
            updated = draft.read_text(encoding="utf-8")
            self.assertIn("First cite [1], then [2].", updated)
            self.assertLess(updated.index("1. Second Ref."), updated.index("2. First Ref."))
            self.assertEqual(indep_si.read_bytes(), si_bytes)
            self.assertEqual(indep_si.stat().st_mtime_ns, old_mtime)

            # m5: empty --reports-dir "" fails closed & non-default --global-config appears in re-enable hint
            gcfg = root / "custom_global.json"
            self.assertEqual(preview_fixture("renumber", "--draft", str(draft), "--reports-dir", "", "--citations").returncode, 1)
            self.assertEqual(run_cli("config", "set", "--read-only", "--global-config", str(gcfg)).returncode, 0)
            cp_chk = run_cli("config", "check", "--action", "manuscript", "--global-config", str(gcfg))
            self.assertEqual(cp_chk.returncode, 1)
            self.assertIn(f'--global-config "{gcfg}"', cp_chk.stdout)

            # M6: inventory fails closed when --reports-dir is a regular file or broken symlink
            self.assertEqual(run_cli("inventory", "--reports-dir", str(draft), "--strict").returncode, 1)
            if os.name != "nt":
                bad_link = root / "broken_rdir"
                bad_link.symlink_to(root / "no_such_dir")
                self.assertEqual(run_cli("inventory", "--reports-dir", str(bad_link), "--strict").returncode, 1)

            # M2 + m1 + m6: archive-round --only strict checks & inventory --triage-md pre-escaped pipe + stale file names
            rdir = root / "manuscript_reports"
            rdir.mkdir()
            stale_sha = "0" * 64
            (rdir / "01_lit_novelty.md").write_text(
                f"""---
skill: ms-novelty
generated_at: "2026-12-09T02:35:00Z"
manuscript_files:
  - draft.md
manuscript_sha256:
  draft.md: "{stale_sha}"
target_venue: "Nature"
self_review_status: PASSED
recommendation_count: 1
---

### [LIT-01] Fix \\|r\\| >= 0.85 threshold
- **Priority:** HIGH | URGENT
- **Category:** `add_citation`
- **Target:** `draft.md :: Results`
- **Status:** `proposed`
- **Depends On:** `none`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Escaped pipe test.
- **Action:** Check threshold.
- **Self-Review Check:** `VERIFIED` — ok.

## Self-Review Audit Log
- Checked 1.
""",
                encoding="utf-8",
            )
            cp_tri = run_cli("inventory", "--reports-dir", str(rdir), "--manuscript", str(draft), "--triage-md")
            self.assertEqual(cp_tri.returncode, 0, cp_tri.stderr)
            self.assertIn("Fix \\|r\\| >= 0.85", cp_tri.stdout)
            self.assertNotIn("\\\\|r", cp_tri.stdout)
            self.assertIn("HIGH \\| URGENT", cp_tri.stdout)
            self.assertIn("01_lit_novelty.md (draft.md)", cp_tri.stdout)

            # M2: typo filename, non-.md file, and outside-rdir path all fail closed on --only
            (rdir / "studio_config.json").write_text("{}\n", encoding="utf-8")
            self.assertEqual(run_cli("archive-round", "--reports-dir", str(rdir), "--only", "typo.md").returncode, 1)
            self.assertEqual(run_cli("archive-round", "--reports-dir", str(rdir), "--only", "studio_config.json").returncode, 1)
            self.assertEqual(run_cli("archive-round", "--reports-dir", str(rdir), "--only", "../01_lit_novelty.md").returncode, 1)
            self.assertTrue((rdir / "01_lit_novelty.md").is_file())

    def test_v082_i2_end_to_end_studio_cli_lifecycle_and_skill_flag_parity(self) -> None:
        # 1. Programmatic SKILL.md CLI-flag parity check against report_tools.build_parser()
        parser = report_tools.build_parser()
        sub_flags: dict[str, set[str]] = {}
        for act in parser._actions:
            if hasattr(act, "choices") and isinstance(act.choices, dict):
                for sub_name, sub_p in act.choices.items():
                    flags = {opt for a in sub_p._actions for opt in a.option_strings if opt.startswith("--")}
                    sub_flags[sub_name] = flags
                    for nested in sub_p._actions:
                        if hasattr(nested, "choices") and isinstance(nested.choices, dict):
                            for n_name, n_p in nested.choices.items():
                                sub_flags[f"{sub_name} {n_name}"] = {
                                    opt for a in n_p._actions for opt in a.option_strings if opt.startswith("--")
                                }

        cmd_re = re.compile(r'(?:report_tools\.py|\$TOOLS)["\']?[ \t]+([a-z-]+(?:\s+(?:show|check|set))?)((?:[^\n`]|\\\n)*)')
        docs_to_check = [(sname, PLUGIN_ROOT / "skills" / sname / "SKILL.md") for sname in EXPECTED_SKILLS]
        docs_to_check.append(("report_contract.md", PLUGIN_ROOT / "shared" / "references" / "report_contract.md"))
        docs_to_check.append(("README.md", PLUGIN_ROOT / "README.md"))
        for doc_label, doc_path in docs_to_check:
            text = doc_path.read_text(encoding="utf-8")
            for m in cmd_re.finditer(text):
                cmd_key = m.group(1).strip()
                rest = m.group(2)
                if doc_label in {"report_contract.md", "README.md"} and cmd_key == "config" and (
                    rest.startswith(" show|check|set") or not re.search(r"--[a-z]", rest)
                ):
                    continue
                self.assertIn(cmd_key, sub_flags, f"{doc_label}: unknown report_tools.py subcommand '{cmd_key}'")
                for flag in re.findall(r"--[a-z][a-z0-9-]*", rest):
                    self.assertIn(flag, sub_flags[cmd_key], f"{doc_label}: unknown flag '{flag}' for '{cmd_key}'")

        # 2. Compact end-to-end /ms-studio CLI lifecycle chain (hash -> validate -> inventory -> snapshot -> edit -> audit-diff -> renumber -> archive-round)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.template.md"
            draft.write_text("# Title\n\n## Results\nMetric {{auc:.2f}} beats baseline [2] and [1].\n\n## References\n\n1. Ref A.\n2. Ref B.\n", encoding="utf-8")
            nums = root / "numbers.json"
            nums.write_text(json.dumps({"auc": 0.941}), encoding="utf-8")
            rdir = root / "manuscript_reports"
            rdir.mkdir()

            cp_hash = run_cli("hash", str(draft), "--json")
            self.assertEqual(cp_hash.returncode, 0)
            sha = json.loads(cp_hash.stdout)["manuscript_sha256"]["draft.template.md"]

            w1 = rdir / "04_analysis_audit.md"
            w1.write_text(
                f"---\nskill: ms-scrutinize\ngenerated_at: \"2026-12-09T02:36:00Z\"\nmanuscript_files:\n  - draft.template.md\n"
                f"manuscript_sha256:\n  draft.template.md: \"{sha}\"\ntarget_venue: \"Nature\"\nself_review_status: PASSED\n"
                f"recommendation_count: 1\n---\n\n### [SCR-01] Verify baseline\n- **Priority:** HIGH\n- **Category:** `verification_experiment`\n"
                f"- **Target:** `draft.template.md :: Results`\n- **Status:** `proposed`\n- **Depends On:** `none`\n- **Potential Conflicts:** `none`\n"
                f"- **Evidence & Rationale:** Check.\n- **Action:** Run check.\n- **Self-Review Check:** `VERIFIED` — ok.\n\n## Self-Review Audit Log\n- Checked 1.\n",
                encoding="utf-8",
            )
            self.assertEqual(run_cli("validate", str(w1)).returncode, 0)
            self.assertEqual(run_cli("inventory", "--reports-dir", str(rdir), "--manuscript", str(draft), "--strict", "--triage-md").returncode, 0)

            bk = rdir / "backups" / "wave1_bk"
            self.assertEqual(run_cli("snapshot", "--files", str(draft), "--out", str(bk)).returncode, 0)
            self.assertEqual(preview_fixture("renumber", "--draft", str(draft), "--reports-dir", str(rdir), "--citations").returncode, 0)
            self.assertEqual(
                run_cli("audit-diff", "--before", str(bk), "--draft", str(draft), "--numbers", str(nums), "--strict-no-numeric-change").returncode,
                0,
            )
            cp_arc1 = run_cli("archive-round", "--reports-dir", str(rdir), "--label", "wave1", "--json")
            self.assertEqual(cp_arc1.returncode, 0)
            self.assertIn("_wave1", json.loads(cp_arc1.stdout)["archive_dir"])

            # Wave 2 selective --only cleanup
            w2a = rdir / "02_structure_cohesion.md"
            w2b = rdir / "03_prune_cut.md"
            w2a.write_text("# stale w2\n", encoding="utf-8")
            w2b.write_text("# active w2\n", encoding="utf-8")
            self.assertEqual(run_cli("archive-round", "--reports-dir", str(rdir), "--only", "02_structure_cohesion.md").returncode, 0)
            self.assertFalse(w2a.exists())
            self.assertTrue(w2b.is_file())

    def test_v083_m1_pandoc_title_hybrid_h1_h2_and_minor_hardening(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # M1.1: Pandoc H1 with # Title + Authors + # Abstract + # Methods + declarative H1 Results + # Discussion
            p1 = root / "pandoc_title_decl.md"
            p1.write_text(
                """# A Novel Phage Discovery Tool

**Authors:** Jane Doe, John Smith, Alice Chen, Bob Patel, Carol Kim.
**Affiliations:** Department of Computational Biology, Institute of Genomics.

# Abstract
Ten words in the structured abstract paragraph right over here.

# Methods
""" + ("methodword " * 50) + """

# Receptor binding predicts host range
Ten words in the first declarative results section right here.

# Discussion
Five words in the discussion.
""",
                encoding="utf-8",
            )
            cp1 = run_cli("preflight", "--draft", str(p1), "--json")
            self.assertEqual(cp1.returncode, 0, cp1.stdout + cp1.stderr)
            wc1 = json.loads(cp1.stdout)["word_counts"]
            self.assertEqual(wc1["abstract_words"], 10)
            self.assertEqual(wc1["main_body_words"], 15)

            # M1.2: Nature-style Pandoc H1 with # Title + Authors + unheaded abstract + # Results + # Discussion + # Methods
            p2 = root / "nature_h1.md"
            p2.write_text(
                """# Genome-Scale Phage Host Prediction

**Authors:** Jane Doe, John Smith.

Unheaded abstract paragraph containing exactly ten simple English words here.

# Results
Ten words inside the main results section of the draft.

# Discussion
Five words in the discussion.

# Methods
""" + ("methodword " * 50) + "\n",
                encoding="utf-8",
            )
            cp2 = run_cli("preflight", "--draft", str(p2), "--json")
            self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)
            wc2 = json.loads(cp2.stdout)["word_counts"]
            self.assertEqual(wc2["abstract_words"], 10)
            self.assertEqual(wc2["main_body_words"], 15)

            # M1.3 + M1.4 + Minor 6 (US Acknowledgments): H2 manuscript with colon-prefix H1 title + hybrid # Methods & # References
            p3 = root / "hybrid_h2.md"
            p3.write_text(
                """# Summary: global phage diversity across ecosystems

## Introduction
Five words in the introduction.

## Results
Ten words inside the main results section of this paper.

## Acknowledgments
""" + ("thanksword " * 30) + """

# Methods
""" + ("methodword " * 50) + """

# References
1. Ref A.
""",
                encoding="utf-8",
            )
            cp3 = run_cli("preflight", "--draft", str(p3), "--max-main-words", "20", "--json")
            self.assertEqual(cp3.returncode, 0, cp3.stdout + cp3.stderr)
            wc3 = json.loads(cp3.stdout)["word_counts"]
            self.assertEqual(wc3["abstract_words"], 0)
            self.assertEqual(wc3["main_body_words"], 15)

            # Minor 1 (currency ($500) [1] vs ($1,000) [2] & $500; see [1] ($1,000) & $500–$1,000 [2]) + Minor 3 (dup --supp & --supp == --draft)
            p_cur = root / "cur.md"
            p_cur.write_text(
                "# T\n\n## Results\nCosts ($500) [2] vs. ($1,000) [1]. Also $500; see [2] ($1,000) and $500–$1,000 [1].\n\n## References\n\n1. A.\n2. B.\n",
                encoding="utf-8",
            )
            si = root / "SI.md"
            si.write_text("# SI\n\nShared bib cite [2] and [1].\n", encoding="utf-8")
            cp_cur = run_cli("preflight", "--draft", str(p_cur), "--supp", str(si), "--json")
            self.assertEqual(cp_cur.returncode, 0, cp_cur.stdout + cp_cur.stderr)
            self.assertNotIn("Orphaned", " ".join(json.loads(cp_cur.stdout)["HARD_INVARIANTS"]["warnings"]))
            # Passing --supp SI.md twice and --supp draft.md must NOT double-map or drop draft.md!
            cp_ren = preview_fixture("renumber", "--draft", str(p_cur), "--supp", str(si), "--supp", str(si), "--supp", str(p_cur), "--citations")
            self.assertEqual(cp_ren.returncode, 0, cp_ren.stderr)
            self.assertIn("Costs ($500) [1] vs. ($1,000) [2].", p_cur.read_text(encoding="utf-8"))
            self.assertIn("Shared bib cite [1] and [2].", si.read_text(encoding="utf-8"))

            # Minor 2: empty --reports-dir "" fails closed consistently across inventory, archive-round, config
            self.assertEqual(run_cli("inventory", "--reports-dir", "").returncode, 1)
            self.assertEqual(run_cli("archive-round", "--reports-dir", "").returncode, 1)
            self.assertEqual(run_cli("config", "show", "--reports-dir", "").returncode, 1)

            # Minor 4: malformed punctuation-only / empty-spec template tokens fail preflight
            for bad_tok in ("{{...}}", "{{:}}", "{{n_genomes:}}"):
                bt = root / "bad_tok.md"
                bt.write_text(f"# T\n\n## Results\nBad {bad_tok}.\n", encoding="utf-8")
                self.assertEqual(run_cli("preflight", "--draft", str(bt)).returncode, 1, bad_tok)

            # Minor 5: {{key}} inside non-legend FIGURE-PLACEHOLDER design note does NOT fail audit-diff when swapped for rendered image
            ph_ms = root / "ph_tpl.md"
            ph_ms.write_text(
                """# T

## Results
See Fig. 1 and {{main_n}}.

<!-- FIGURE-PLACEHOLDER: Fig. 1 | status: pending-render -->
**Fig. 1 | Main plot.**
- **Panel a:** Plot {{design_only_n}} points.
- **Draft legend:** Summary of {{main_n}} points.
<!-- /FIGURE-PLACEHOLDER -->
""",
                encoding="utf-8",
            )
            bk = root / "bk_ph"
            self.assertEqual(run_cli("snapshot", "--files", str(ph_ms), "--out", str(bk)).returncode, 0)
            ph_ms.write_text(
                """# T

## Results
See Fig. 1 and {{main_n}}.

![Fig. 1](figures/fig1.png)
**Fig. 1 | Main plot.** Summary of {{main_n}} points.
""",
                encoding="utf-8",
            )
            cp_ph = run_cli("audit-diff", "--before", str(bk), "--draft", str(ph_ms))
            self.assertEqual(cp_ph.returncode, 0, cp_ph.stdout + cp_ph.stderr)


class TestV090CrossAgentAndRunStamping(unittest.TestCase):
    def test_v090_four_minor_patches_hybrid_h1_comments_colon_titles_and_currency(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # 1. Hybrid H2 # Methods with ## Background / ## Summary must NOT reset seen_post_body or inflate abstract
            d_hyb = root / "hyb_methods.md"
            d_hyb.write_text(
                """# Title

## Abstract
Ten words in the real abstract of this short manuscript.

## Results
Ten words in the main results section of this paper.

# Methods
## Data acquisition
""" + ("acqword " * 30) + """
## Background
""" + ("bgword " * 30) + """
## Summary
""" + ("sumword " * 30) + """
## Statistical analysis
""" + ("statword " * 30) + """

# References
1. Ref A.
""",
                encoding="utf-8",
            )
            cp_hyb = run_cli("preflight", "--draft", str(d_hyb), "--json")
            self.assertEqual(cp_hyb.returncode, 0, cp_hyb.stdout + cp_hyb.stderr)
            wc_h = json.loads(cp_hyb.stdout)["word_counts"]
            self.assertEqual(wc_h["abstract_words"], 10)
            self.assertEqual(wc_h["main_body_words"], 10)

            # 2. Leading HTML comment before # Title preserves title detection
            d_cmt = root / "comment_title.md"
            d_cmt.write_text(
                """<!-- AUTO-GENERATED from draft.template.md -->
# A Novel Phage Discovery Tool

**Authors:** Jane Doe, John Smith.

# Abstract
Five words in the abstract.

# Methods
""" + ("methodword " * 40) + """

# Receptor binding governs host range
Ten words in declarative results section right over here now.

# Discussion
Five words in the discussion.
""",
                encoding="utf-8",
            )
            cp_cmt = run_cli("preflight", "--draft", str(d_cmt), "--json")
            self.assertEqual(cp_cmt.returncode, 0, cp_cmt.stdout + cp_cmt.stderr)
            wc_c = json.loads(cp_cmt.stdout)["word_counts"]
            self.assertEqual(wc_c["abstract_words"], 5)
            self.assertEqual(wc_c["main_body_words"], 15)

            # 3a. Numbered H1 `# 1. Introduction: ...` & YAML + `# Introduction: ...` stay as Introduction (not preamble!)
            d_num = root / "numbered_intro.md"
            d_num.write_text(
                """# 1. Introduction: global phage ecology
Ten words in the numbered introduction section right over here.

# 2. Results
Ten words in the results section right over here now.

# 3. Discussion
Five words in the discussion.
""",
                encoding="utf-8",
            )
            cp_num = run_cli("preflight", "--draft", str(d_num), "--json")
            self.assertEqual(cp_num.returncode, 0, cp_num.stdout + cp_num.stderr)
            wc_n = json.loads(cp_num.stdout)["word_counts"]
            self.assertEqual(wc_n["abstract_words"], 0)
            self.assertEqual(wc_n["main_body_words"], 25)

            # 3b. 3-word colon H1 title in H2 draft (`# Summary: Phage Atlas` + `## Introduction` + `## Results` + `# References`)
            d_short = root / "short_colon.md"
            d_short.write_text(
                """# Summary: Phage Atlas

## Introduction
Five words in the introduction.

## Results
Ten words inside the main results section of this paper.

# References
1. Ref A.
""",
                encoding="utf-8",
            )
            cp_sh = run_cli("preflight", "--draft", str(d_short), "--json")
            self.assertEqual(cp_sh.returncode, 0, cp_sh.stdout + cp_sh.stderr)
            wc_s = json.loads(cp_sh.stdout)["word_counts"]
            self.assertEqual(wc_s["abstract_words"], 0)
            self.assertEqual(wc_s["main_body_words"], 15)

            # 4. Currency punctuation variants & empty --global-config ""
            d_cur = root / "cur2.md"
            d_cur.write_text(
                "# T\n\n## Results\nA ($500), see [1], vs. ($1,000) [2]. B ($500)[1] vs. ($1,000)[2]. C $500; [1] ($1,000).\n\n## References\n\n1. A.\n2. B.\n",
                encoding="utf-8",
            )
            cp_cur = run_cli("preflight", "--draft", str(d_cur), "--json")
            self.assertEqual(cp_cur.returncode, 0, cp_cur.stdout + cp_cur.stderr)
            self.assertNotIn("Orphaned", " ".join(json.loads(cp_cur.stdout)["HARD_INVARIANTS"]["warnings"]))
            self.assertEqual(run_cli("config", "show", "--global-config", "").returncode, 1)
            self.assertEqual(preview_fixture("renumber", "--draft", str(d_cur), "--global-config", "", "--citations").returncode, 1)

    def test_v090_init_run_stamping_provenance_and_parent_write_lock_inheritance(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text("# T\n\n## Results\nSecond [2] then [1].\n\n## References\n\n1. A.\n2. B.\n", encoding="utf-8")
            sha = hashlib.sha256(draft.read_bytes()).hexdigest()
            reports_root = root / "manuscript_reports"

            # 1. init-run with explicit --agent and --model creates timestamped folder + run_meta.json + collision suffix
            cp1 = run_cli(
                "init-run", "--reports-root", str(reports_root), "--agent", "Claude", "--model", "Claude Opus 4.6", "--json"
            )
            self.assertEqual(cp1.returncode, 0, cp1.stderr)
            m1 = json.loads(cp1.stdout)
            run_dir = Path(m1["run_dir"])
            self.assertTrue(run_dir.is_dir())
            self.assertTrue((run_dir / "run_meta.json").is_file())
            self.assertRegex(m1["run_id"], r"^\d{4}-\d{2}-\d{2}_\d{6}_claude_claude-opus-4\.6$")

            # Env-var auto-detection for Codex
            cp2 = run_cli(
                "init-run", "--reports-root", str(reports_root), "--label", "ms-scrutinize", "--json",
                env_override={"CODEX_CI": "1", "CODEX_MODEL": "gpt-5.4"},
            )
            self.assertEqual(cp2.returncode, 0, cp2.stderr)
            m2 = json.loads(cp2.stdout)
            self.assertIn("_codex_gpt-5.4_ms-scrutinize", m2["run_id"])
            self.assertNotEqual(m1["run_dir"], m2["run_dir"])

            # Fail closed on empty --reports-root or nonexistent parent
            self.assertEqual(run_cli("init-run", "--reports-root", "").returncode, 1)
            self.assertEqual(run_cli("init-run", "--reports-root", str(root / "missing_parent" / "manuscript_reports")).returncode, 1)

            # 2. Report inside <run_dir> validates with optional agent/model/run_id and shows run_id in inventory --triage-md
            rep = run_dir / "11_open_review.md"
            rep.write_text(
                f"""---
skill: ms-open
generated_at: "2026-12-09T03:20:00Z"
agent: "{m1['agent']}"
model: "{m1['model']}"
run_id: "{m1['run_id']}"
manuscript_files:
  - draft.md
manuscript_sha256:
  draft.md: "{sha}"
target_venue: "Nature"
self_review_status: PASSED
recommendation_count: 1
---

### [OPEN-01] Elevate key finding
- **Priority:** HIGH
- **Category:** `hidden_gem`
- **Target:** `draft.md :: Results`
- **Status:** `proposed`
- **Depends On:** `none`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Buried result.
- **Action:** Move to Abstract.
- **Self-Review Check:** `VERIFIED` — checked.

## Self-Review Audit Log
- Checked 1.
""",
                encoding="utf-8",
            )
            self.assertEqual(run_cli("validate", str(rep)).returncode, 0)
            cp_inv = run_cli("inventory", "--reports-dir", str(run_dir), "--strict", "--triage-md")
            self.assertEqual(cp_inv.returncode, 0, cp_inv.stderr)
            self.assertIn(m1["run_id"], cp_inv.stdout)
            self.assertNotIn("Stale reports", cp_inv.stdout)

            # 3. Parent manuscript_reports/studio_config.json lock is automatically inherited by <run_dir>!
            gcfg = root / "gcfg.json"
            self.assertEqual(
                run_cli("config", "set", "--scope", "local", "--reports-dir", str(reports_root), "--allow-manuscript-edits", "false", "--global-config", str(gcfg)).returncode,
                0,
            )
            cp_chk = run_cli("config", "check", "--action", "manuscript", "--reports-dir", str(run_dir), "--global-config", str(gcfg))
            self.assertEqual(cp_chk.returncode, 1)
            self.assertIn(f'--reports-dir "{reports_root.resolve()}"', cp_chk.stdout)

            # renumber AND restore inside <run_dir>/backups/snap1 BOTH respect parent lock!
            bk = run_dir / "backups" / "snap1"
            self.assertEqual(run_cli("snapshot", "--files", str(draft), "--out", str(bk)).returncode, 0)
            self.assertEqual(
                run_cli("renumber", "--draft", str(draft), "--reports-dir", str(run_dir), "--global-config", str(gcfg), "--citations").returncode,
                1,
            )
            self.assertEqual(run_cli("restore", "--backup", str(bk), "--global-config", str(gcfg)).returncode, 1)

    def test_v090_cross_agent_manifests_and_installer(self) -> None:
        root_pj = json.loads((PLUGIN_ROOT / "plugin.json").read_text(encoding="utf-8"))
        for rel in (".claude-plugin/plugin.json", ".codex-plugin/plugin.json"):
            mp = PLUGIN_ROOT / rel
            self.assertTrue(mp.is_file(), f"Missing {rel}")
            sub_pj = json.loads(mp.read_text(encoding="utf-8"))
            self.assertEqual(sub_pj["name"], root_pj["name"])
            self.assertEqual(sub_pj["version"], root_pj["version"])

        codex_pj = json.loads((PLUGIN_ROOT / ".codex-plugin/plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(codex_pj.get("interface", {}).get("displayName"), "Manuscript Studio")
        for mrel, expected_src in (
            (".agents/plugins/marketplace.json", {"source": "local", "path": "./"}),
            (".claude-plugin/marketplace.json", "./"),
        ):
            mpath = PLUGIN_ROOT / mrel
            self.assertTrue(mpath.is_file(), f"Missing {mrel}")
            mdata = json.loads(mpath.read_text(encoding="utf-8"))
            self.assertEqual(mdata["name"], root_pj["name"])
            self.assertTrue(any(p["name"] == root_pj["name"] and p["source"] == expected_src for p in mdata["plugins"]))

        installer = PLUGIN_ROOT / "shared" / "scripts" / "install.py"
        self.assertTrue(installer.is_file())
        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td)
            # Dry-run makes zero changes
            cp_dry = subprocess.run(
                [sys.executable, str(installer), "--target", "all", "--home", str(fake_home), "--dry-run"],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(cp_dry.returncode, 0, cp_dry.stderr)
            self.assertFalse((fake_home / ".claude").exists())

            # Real install creates all 16 skill symlinks for claude & codex + plugin link for antigravity
            cp_inst = subprocess.run(
                [sys.executable, str(installer), "--target", "all", "--home", str(fake_home)],
                capture_output=True, text=True, check=False,
            )
            if os.name == "nt" and cp_inst.returncode != 0 and "Developer Mode" in cp_inst.stderr:
                self.skipTest("Windows host lacks symlink creation privileges")
            self.assertEqual(cp_inst.returncode, 0, cp_inst.stderr)
            for sname in EXPECTED_SKILLS:
                self.assertTrue((fake_home / ".claude" / "skills" / sname / "SKILL.md").is_file())
                self.assertTrue((fake_home / ".codex" / "skills" / sname / "SKILL.md").is_file())
            self.assertTrue((fake_home / ".gemini" / "config" / "plugins" / "manuscript-studio" / "plugin.json").is_file())

            # Idempotent re-run + clean uninstall
            self.assertEqual(
                subprocess.run([sys.executable, str(installer), "--target", "all", "--home", str(fake_home)], capture_output=True).returncode,
                0,
            )
            cp_un = subprocess.run(
                [sys.executable, str(installer), "--target", "all", "--home", str(fake_home), "--uninstall"],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(cp_un.returncode, 0, cp_un.stderr)
            self.assertFalse((fake_home / ".claude" / "skills" / "ms-studio").exists())
            self.assertFalse((fake_home / ".codex" / "skills" / "ms-studio").exists())


class TestV091AuditHardening(unittest.TestCase):
    def test_v091_c1_c2_skill_run_dir_and_symlink_bootstrap_guards(self) -> None:
        # C2: Every SKILL.md must resolve <plugin_dir> via realpath BEFORE its first Read [...] instruction
        for sname in EXPECTED_SKILLS:
            text = (PLUGIN_ROOT / "skills" / sname / "SKILL.md").read_text(encoding="utf-8")
            rp_idx = text.find("realpath")
            read_idx = text.find("Read [")
            self.assertGreater(rp_idx, 0, f"{sname}: missing realpath <plugin_dir> symlink bootstrap")
            self.assertGreater(read_idx, 0, f"{sname}: missing Read [...] instruction")
            self.assertLess(rp_idx, read_idx, f"{sname}: realpath bootstrap must appear BEFORE first Read [...]")

        # Specialists use the common standalone bootstrap and never hardcode flat output paths.
        for sname in SPECIALIST_SKILLS:
            text = (PLUGIN_ROOT / "skills" / sname / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("<run_dir>/", text, f"{sname}: missing <run_dir>/ output path")
            self.assertIn("specialists.md", text, f"{sname}: missing shared standalone guidance")
            self.assertNotRegex(
                text,
                r"manuscript_reports/\d\d_",
                f"{sname}: still hardcodes flat manuscript_reports/0X_*.md path",
            )
            self.assertNotIn("manuscript_reports/history/round_", text, f"{sname}: Wave-2 history path should use <run_dir>/history/round_")

        # C1 orchestrators & m6 docs
        syn = (PLUGIN_ROOT / "skills" / "ms-synthesize" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("<run_dir>/SYNTHESIS_PLAN.md", syn)
        self.assertNotIn("Build `manuscript_reports/SYNTHESIS_PLAN.md`", syn)
        self.assertLess(syn.index("config check"), syn.index("init-run --reports-root"), "ms-synthesize must enforce config check before polish-only init-run")

        rev = (PLUGIN_ROOT / "skills" / "ms-review" / "SKILL.md").read_text(encoding="utf-8")
        self.assertNotIn("manuscript_reports/skill_feedback/", rev)
        self.assertIn("manuscript_reports/*/history/", rev)

        res = (PLUGIN_ROOT / "skills" / "ms-rescue" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("shared report contract", res)

        evo = (PLUGIN_ROOT / "skills" / "ms-evolve" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("<run_dir>/history/skill_feedback_", evo)

        fig = (PLUGIN_ROOT / "skills" / "ms-figures" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn('--action manuscript --reports-dir "<run_dir>"', fig)

        readme = (PLUGIN_ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("/manuscript-studio:ms-studio", readme)

    def test_v091_m1_m4_m5_env_isolation_symlink_lock_inventory_collision_and_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text("# T\n\n## Results\nCite [2] then [1].\n\n## References\n\n1. A.\n2. B.\n", encoding="utf-8")
            sha = hashlib.sha256(draft.read_bytes()).hexdigest()
            reports_root = root / "manuscript_reports"

            # M1: conflicting vendor env vars must match resolved agent, never leak another vendor's model
            mixed_env = {
                "CLAUDECODE": "1",
                "ANTHROPIC_MODEL": "claude-opus-4-6",
                "CODEX_MODEL": "gpt-5.4",
                "GEMINI_MODEL": "gemini-3.1-pro",
            }
            cp_codex = run_cli(
                "init-run", "--reports-root", str(reports_root), "--agent", "codex", "--json",
                env_override=mixed_env,
            )
            self.assertEqual(cp_codex.returncode, 0, cp_codex.stderr)
            self.assertEqual(json.loads(cp_codex.stdout)["model"], "gpt-5.4")

            cp_agy = run_cli(
                "init-run", "--reports-root", str(reports_root), "--agent", "antigravity", "--json",
                env_override=mixed_env,
            )
            self.assertEqual(cp_agy.returncode, 0, cp_agy.stderr)
            self.assertEqual(json.loads(cp_agy.stdout)["model"], "gemini-3.1-pro")

            # M1: whitespace-only --agent / --model fall back to env vars cleanly
            cp_ws = run_cli(
                "init-run", "--reports-root", str(reports_root), "--agent", "   ", "--model", "   ", "--json",
                env_override={"CODEX_CI": "1", "CODEX_MODEL": "gpt-5.4"},
            )
            self.assertEqual(cp_ws.returncode, 0, cp_ws.stderr)
            ws_meta = json.loads(cp_ws.stdout)
            self.assertEqual(ws_meta["agent"], "codex")
            self.assertEqual(ws_meta["model"], "gpt-5.4")

            # m4: deterministic same-second _2 collision suffix AND broken-symlink collision handling
            class _FixedDateTime(dt_mod.datetime):
                @classmethod
                def now(cls, tz=None):
                    return dt_mod.datetime(2026, 12, 9, 10, 11, 12, tzinfo=tz)

            col_root = root / "col_reports"
            col_root.mkdir()
            if os.name != "nt":
                # Pre-create broken symlink at the exact base run_id to verify atomic collision skip
                (col_root / "2026-12-09_101112_claude_opus").symlink_to(root / "nonexistent_target")
            with mock.patch.object(ms_reports.datetime, "datetime", _FixedDateTime):
                cp1 = run_cli("init-run", "--reports-root", str(col_root), "--agent", "claude", "--model", "opus", "--json")
                self.assertEqual(cp1.returncode, 0, cp1.stderr)
                id1 = json.loads(cp1.stdout)["run_id"]
                cp2 = run_cli("init-run", "--reports-root", str(col_root), "--agent", "claude", "--model", "opus", "--json")
                self.assertEqual(cp2.returncode, 0, cp2.stderr)
                id2 = json.loads(cp2.stdout)["run_id"]
            if os.name != "nt":
                self.assertEqual(id1, "2026-12-09_101112_claude_opus_2")
                self.assertEqual(id2, "2026-12-09_101112_claude_opus_3")
            else:
                self.assertEqual(id1, "2026-12-09_101112_claude_opus")
                self.assertEqual(id2, "2026-12-09_101112_claude_opus_2")

            # M5 + m4: missing dir JSON keys, active child run dir disables polish_only_eligible, archived child restores it
            cp_miss = run_cli("inventory", "--reports-dir", str(root / "does_not_exist"), "--json")
            self.assertEqual(cp_miss.returncode, 0, cp_miss.stderr)
            miss_j = json.loads(cp_miss.stdout)
            self.assertIsNone(miss_j["run_meta"])
            self.assertEqual(miss_j["discovered_run_dirs"], [])
            self.assertEqual(miss_j["active_run_dirs"], [])
            self.assertTrue(miss_j["polish_only_eligible"])

            run_dir = Path(ws_meta["run_dir"])
            (run_dir / "11_open_review.md").write_text(
                f"---\nskill: ms-open\ngenerated_at: \"2026-12-09T04:00:00Z\"\nmanuscript_files:\n  - draft.md\n"
                f"manuscript_sha256:\n  draft.md: \"{sha}\"\ntarget_venue: \"Nature\"\nself_review_status: PASSED\n"
                f"recommendation_count: 0\n---\n\n## Recommendations\nNo changes recommended.\n\n## Self-Review Audit Log\n- **Verifier:** fixture-reviewer\n- Checked 0.\n",
                encoding="utf-8",
            )
            cp_parent = run_cli("inventory", "--reports-dir", str(reports_root), "--json")
            self.assertEqual(cp_parent.returncode, 0, cp_parent.stderr)
            pj = json.loads(cp_parent.stdout)
            self.assertFalse(pj["polish_only_eligible"])
            self.assertIn(ws_meta["run_id"], pj["active_run_dirs"])
            self.assertIn(ws_meta["run_id"], pj["discovered_run_dirs"])

            # After archiving the child run, parent reports_root has 0 active child runs -> polish_only_eligible returns True
            self.assertEqual(run_cli("archive-round", "--reports-dir", str(run_dir)).returncode, 0)
            cp_parent2 = run_cli("inventory", "--reports-dir", str(reports_root), "--json")
            self.assertEqual(cp_parent2.returncode, 0, cp_parent2.stderr)
            pj2 = json.loads(cp_parent2.stdout)
            self.assertTrue(pj2["polish_only_eligible"])
            self.assertEqual(pj2["active_run_dirs"], [])
            self.assertIn(ws_meta["run_id"], pj2["discovered_run_dirs"])

            # M4: symlinked <run_dir> still inherits resolved parent manuscript_reports/studio_config.json lock
            gcfg = root / "gcfg.json"
            self.assertEqual(
                run_cli("config", "set", "--scope", "local", "--reports-dir", str(reports_root), "--allow-manuscript-edits", "false", "--global-config", str(gcfg)).returncode,
                0,
            )
            if os.name != "nt":
                ext_link = root / "outside_run_link"
                ext_link.symlink_to(run_dir)
                cp_sym = run_cli("config", "check", "--action", "manuscript", "--reports-dir", str(ext_link), "--global-config", str(gcfg))
                self.assertEqual(cp_sym.returncode, 1)

            # m5: empty --reports-dir "" or --global-config "" fails closed even under --dry-run
            self.assertEqual(run_cli("renumber", "--draft", str(draft), "--reports-dir", "", "--citations", "--dry-run").returncode, 1)
            self.assertEqual(run_cli("renumber", "--draft", str(draft), "--global-config", "", "--citations", "--dry-run").returncode, 1)

    def test_v091_m2_installer_edge_cases(self) -> None:
        installer = PLUGIN_ROOT / "shared" / "scripts" / "install.py"
        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td)

            # --home "" must fail closed
            self.assertEqual(
                subprocess.run([sys.executable, str(installer), "--target", "claude", "--home", ""], capture_output=True).returncode,
                1,
            )

            # --target all --target agents preserves agents alongside all
            cp = subprocess.run(
                [sys.executable, str(installer), "--target", "all", "--target", "agents", "--home", str(fake_home)],
                capture_output=True, text=True, check=False,
            )
            if os.name == "nt" and cp.returncode != 0 and "Developer Mode" in cp.stderr:
                self.skipTest("Windows host lacks symlink creation privileges")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            self.assertTrue((fake_home / ".agents" / "skills" / "ms-studio" / "SKILL.md").is_file())
            self.assertTrue((fake_home / ".claude" / "skills" / "ms-studio" / "SKILL.md").is_file())

            # Non-owned symlink is preserved by --uninstall, while broken symlink is replaced on install
            if os.name != "nt":
                other_dir = fake_home / "other_skill_repo"
                other_dir.mkdir()
                custom_link = fake_home / ".claude" / "skills" / "ms-open"
                custom_link.unlink()
                custom_link.symlink_to(other_dir)
                cp_un = subprocess.run(
                    [sys.executable, str(installer), "--target", "claude", "--home", str(fake_home), "--uninstall"],
                    capture_output=True, text=True, check=False,
                )
                self.assertEqual(cp_un.returncode, 0, cp_un.stderr)
                self.assertTrue(custom_link.is_symlink(), "Uninstall must not delete non-owned symlinks")
                self.assertEqual(custom_link.resolve(), other_dir.resolve())

                # Broken symlink at target is cleanly replaced on install
                broken = fake_home / ".codex" / "skills" / "ms-open"
                broken.unlink()
                broken.symlink_to(fake_home / "deleted_plugin_copy")
                cp_fix = subprocess.run(
                    [sys.executable, str(installer), "--target", "codex", "--home", str(fake_home)],
                    capture_output=True, text=True, check=False,
                )
                self.assertEqual(cp_fix.returncode, 0, cp_fix.stderr)
                self.assertTrue((broken / "SKILL.md").is_file())

            # Non-symlink existing directory at target fails closed on install
            real_dir = fake_home / ".agents" / "skills" / "ms-tool"
            if real_dir.is_symlink():
                real_dir.unlink()
            real_dir.mkdir(parents=True, exist_ok=True)
            cp_refuse = subprocess.run(
                [sys.executable, str(installer), "--target", "agents", "--home", str(fake_home)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(cp_refuse.returncode, 1)
            self.assertTrue(real_dir.is_dir() and not real_dir.is_symlink())

    def test_v091_m3_m2_m3_comments_currency_colon_and_hybrid_h1(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # M3a: Leading single-line comment + Nature unheaded abstract
            p_nat = root / "comment_nature.md"
            p_nat.write_text(
                """<!-- AUTO-GENERATED -->
# Genome-Scale Phage Host Prediction

**Authors:** Jane Doe, John Smith.

Unheaded abstract paragraph containing exactly ten simple English words here.

# Results
Ten words inside the main results section of the draft.

# Discussion
Five words in the discussion.
""",
                encoding="utf-8",
            )
            cp_nat = run_cli("preflight", "--draft", str(p_nat), "--json")
            self.assertEqual(cp_nat.returncode, 0, cp_nat.stdout + cp_nat.stderr)
            wc_nat = json.loads(cp_nat.stdout)["word_counts"]
            self.assertEqual(wc_nat["abstract_words"], 10)
            self.assertEqual(wc_nat["main_body_words"], 15)

            # M3b: Leading multi-line HTML comment + body multi-line HTML comment
            p_ml = root / "multiline_comment.md"
            p_ml.write_text(
                """<!--
AUTO-GENERATED HEADER
DO NOT EDIT DIRECTLY
-->
# A Novel Phage Discovery Tool

**Authors:** Jane Doe.

# Abstract
Five words in the abstract.

# Methods
""" + ("methodword " * 40) + """

# Receptor binding governs host range
<!--
draft internal note with many words that must never count
toward main body words at all
-->
Ten words in declarative results section right over here now.

# Discussion
Five words in the discussion.
""",
                encoding="utf-8",
            )
            cp_ml = run_cli("preflight", "--draft", str(p_ml), "--json")
            self.assertEqual(cp_ml.returncode, 0, cp_ml.stdout + cp_ml.stderr)
            wc_ml = json.loads(cp_ml.stdout)["word_counts"]
            self.assertEqual(wc_ml["abstract_words"], 5)
            self.assertEqual(wc_ml["main_body_words"], 15)

            # m3a: 3-word colon H1 title + single ## Results + # References stays H2
            p_col = root / "short_colon_single_h2.md"
            p_col.write_text(
                """# Summary: Phage Atlas

## Results
Ten words inside the main results section of this paper.

# References
1. Ref A.
""",
                encoding="utf-8",
            )
            cp_col = run_cli("preflight", "--draft", str(p_col), "--json")
            self.assertEqual(cp_col.returncode, 0, cp_col.stdout + cp_col.stderr)
            wc_col = json.loads(cp_col.stdout)["word_counts"]
            self.assertEqual(wc_col["abstract_words"], 0)
            self.assertEqual(wc_col["main_body_words"], 10)

            # m3b: PLOS-style hybrid # Methods before ## Results / ## Discussion must NOT swallow ## Results
            p_plos = root / "plos_hybrid.md"
            p_plos.write_text(
                """# Study Title

## Abstract
Five words in the abstract.

# Methods
## Sample preparation
""" + ("methodword " * 30) + """

## Results
Ten words inside the main results section of this paper.

## Discussion
Five words in the discussion.
""",
                encoding="utf-8",
            )
            cp_plos = run_cli("preflight", "--draft", str(p_plos), "--json")
            self.assertEqual(cp_plos.returncode, 0, cp_plos.stdout + cp_plos.stderr)
            wc_plos = json.loads(cp_plos.stdout)["word_counts"]
            self.assertEqual(wc_plos["abstract_words"], 5)
            self.assertEqual(wc_plos["main_body_words"], 15)

            # m2: directly attached citations after currency ($500[1] (max=$1,000[2]) and $500[1]–$1,000[2])
            p_cur = root / "cur_attached.md"
            p_cur.write_text(
                "# T\n\n## Results\nCost $500[2] (max=$1,000[1]) and range $500[2]–$1,000[1].\n\n## References\n\n1. A.\n2. B.\n",
                encoding="utf-8",
            )
            cp_cur = run_cli("preflight", "--draft", str(p_cur), "--json")
            self.assertEqual(cp_cur.returncode, 0, cp_cur.stdout + cp_cur.stderr)
            self.assertNotIn("Orphaned", " ".join(json.loads(cp_cur.stdout)["HARD_INVARIANTS"]["warnings"]))
            cp_ren = preview_fixture("renumber", "--draft", str(p_cur), "--citations")
            self.assertEqual(cp_ren.returncode, 0, cp_ren.stderr)
            self.assertIn("Cost $500[1] (max=$1,000[2]) and range $500[1]–$1,000[2].", p_cur.read_text(encoding="utf-8"))


class TestV092AuditHardeningAndImprovements(unittest.TestCase):
    def test_v092_c1_bracketed_biochem_citations_and_real_link_refs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text(
                """# Biochemistry Study

## Results

Prior work [2] measured [ATP][2] and [Na+][1] and [sic][1] alongside [docs][9] before validation [1].

## References

1. Validation paper (2025).
2. Prior ATP paper (2024).

[9]: https://example.org/docs
""",
                encoding="utf-8",
            )
            cp_pre = run_cli("preflight", "--draft", str(draft), "--json")
            self.assertEqual(cp_pre.returncode, 0, cp_pre.stdout + cp_pre.stderr)
            pre = json.loads(cp_pre.stdout)
            self.assertTrue(pre["HARD_INVARIANTS"]["passed"], pre["HARD_INVARIANTS"]["blockers"])
            # [docs][9] must NOT trigger missing ref [9] because [9]: is a defined Markdown link ref
            self.assertFalse(any("9" in b for b in pre["HARD_INVARIANTS"]["blockers"]))

            cp_ren = preview_fixture("renumber", "--draft", str(draft), "--citations", "--json")
            self.assertEqual(cp_ren.returncode, 0, cp_ren.stdout + cp_ren.stderr)
            out_txt = draft.read_text(encoding="utf-8")
            self.assertIn("Prior work [1] measured [ATP][1] and [Na+][2] and [sic][2] alongside [docs][9] before validation [2].", out_txt)
            self.assertLess(out_txt.index("1. Prior ATP paper"), out_txt.index("2. Validation paper"))

            # Sole citation after [ATP][2] must NOT be flagged orphaned
            sole = root / "sole.md"
            sole.write_text("# T\n\n## Results\nMeasured [ATP][2] and [Na+][1].\n\n## References\n\n1. A.\n2. B.\n", encoding="utf-8")
            cp_sole = run_cli("preflight", "--draft", str(sole), "--json")
            self.assertEqual(cp_sole.returncode, 0, cp_sole.stdout + cp_sole.stderr)
            self.assertNotIn("Orphaned", " ".join(json.loads(cp_sole.stdout)["HARD_INVARIANTS"]["warnings"]))

    def test_v092_m1_cell_supplemental_and_plos_supporting_parity(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            supp = root / "SUPPLEMENTARY.md"
            draft.write_text(
                """# Cell & PLOS Study

## Results

See Supplemental Figure S1, Supplemental Figure 2, Supplemental Table S1, Supplemental Note 1, and Supporting Fig. 3.
""",
                encoding="utf-8",
            )
            supp.write_text(
                """**Supplemental Figure S1 | First supplemental plot.** Details.

**Supplemental Figure 2 | Second supplemental plot.** Details.

**Supplemental Table S1 | Cohort summary.**

## Supplemental Note 1
Extended derivation.

**Supporting Fig. 3 | Supporting sensitivity curve.** Details.
""",
                encoding="utf-8",
            )
            cp = run_cli("preflight", "--draft", str(draft), "--supp", str(supp), "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            res = json.loads(cp.stdout)
            self.assertTrue(res["HARD_INVARIANTS"]["passed"], res["HARD_INVARIANTS"]["blockers"])

            # Target key normalization matches Supplemental Figure S1 with Supplementary Fig. 1 for conflicts
            sha = hashlib.sha256(draft.read_bytes()).hexdigest()
            rdir = root / "manuscript_reports"
            rdir.mkdir()
            (rdir / "03_prune_cut.md").write_text(
                f"---\nskill: ms-prune\ngenerated_at: \"2026-12-09T05:00:00Z\"\nmanuscript_files:\n  - draft.md\n"
                f"manuscript_sha256:\n  draft.md: \"{sha}\"\ntarget_venue: \"Cell\"\nself_review_status: PASSED\n"
                f"recommendation_count: 1\n---\n\n### [CUT-01] Drop Supplemental Figure S1\n- **Priority:** MEDIUM\n"
                f"- **Category:** `OFF_STORY`\n- **Target:** `SUPPLEMENTARY.md :: Supplemental Figure S1`\n- **Status:** `proposed`\n"
                f"- **Depends On:** `none`\n- **Potential Conflicts:** `none`\n- **Evidence & Rationale:** Tangent.\n"
                f"- **Action:** Shelve.\n- **Self-Review Check:** `VERIFIED` — ok.\n\n## Self-Review Audit Log\n- Checked 1.\n",
                encoding="utf-8",
            )
            (rdir / "09_peer_review.md").write_text(
                f"---\nskill: ms-peer-review\ngenerated_at: \"2026-12-09T05:00:00Z\"\nmanuscript_files:\n  - draft.md\n"
                f"manuscript_sha256:\n  draft.md: \"{sha}\"\ntarget_venue: \"Cell\"\nself_review_status: PASSED\n"
                f"recommendation_count: 1\n---\n\n### [REV-01] Keep Supporting Fig. 1\n- **Priority:** HIGH\n"
                f"- **Category:** `major_revision_blocker`\n- **Target:** `SUPPLEMENTARY.md :: Supporting Fig. 1`\n- **Status:** `proposed`\n"
                f"- **Depends On:** `none`\n- **Potential Conflicts:** `none`\n- **Evidence & Rationale:** Needed.\n"
                f"- **Action:** Keep.\n- **Self-Review Check:** `VERIFIED` — ok.\n\n## Self-Review Audit Log\n- Checked 1.\n",
                encoding="utf-8",
            )
            cp_inv = run_cli("inventory", "--reports-dir", str(rdir), "--manuscript", str(draft), "--strict", "--json")
            self.assertEqual(cp_inv.returncode, 0, cp_inv.stdout + cp_inv.stderr)
            inv = json.loads(cp_inv.stdout)
            self.assertEqual(len(inv["conflicts"]), 1)
            self.assertEqual(set(inv["conflicts"][0]["ids"]), {"CUT-01", "REV-01"})

    def test_v092_m2_html_comments_across_all_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text(
                """<!-- AUTO-GENERATED from draft.template.md on 2026-12-08 -->
<!-- fix $$ equation later -->
<!--
```python
unclosed_fence_in_comment()
-->
# Study

## Results

We analyse 120 genomes <!-- adjust color palette, old Fig. 99 and [99] and TODO: check --> [2].
Prior [2] --> Next [1].

## References

1. Ref 1.
2. Ref 2.
""",
                encoding="utf-8",
            )
            bk = root / "bk"
            self.assertEqual(run_cli("snapshot", "--files", str(draft), "--out", str(bk)).returncode, 0)

            # Preflight under locked UK spelling must pass cleanly despite comments containing color, Fig. 99, [99], TODO, $$, ```
            cp_pre = run_cli("preflight", "--draft", str(draft), "--spelling", "uk", "--json")
            self.assertEqual(cp_pre.returncode, 0, cp_pre.stdout + cp_pre.stderr)
            self.assertTrue(json.loads(cp_pre.stdout)["HARD_INVARIANTS"]["passed"])

            # Updating build-header timestamp inside comment must pass audit-diff --strict-no-numeric-change
            draft.write_text(draft.read_text(encoding="utf-8").replace("2026-12-08", "2026-12-09"), encoding="utf-8")
            cp_aud = run_cli("audit-diff", "--before", str(bk), "--draft", str(draft), "--strict-no-numeric-change", "--spelling", "uk")
            self.assertEqual(cp_aud.returncode, 0, cp_aud.stdout + cp_aud.stderr)

            # Renumber must remap live citations (including before literal --> arrow) while preserving inline comment verbatim!
            cp_ren = preview_fixture("renumber", "--draft", str(draft), "--citations")
            self.assertEqual(cp_ren.returncode, 0, cp_ren.stderr)
            ren_txt = draft.read_text(encoding="utf-8")
            self.assertIn("<!-- adjust color palette, old Fig. 99 and [99] and TODO: check --> [1].", ren_txt)
            self.assertIn("Prior [1] --> Next [2].", ren_txt)

    def test_v092_m3_m5_m11_skill_and_reference_guards(self) -> None:
        for rel in ("shared/references/specialists.md", "skills/ms-synthesize/SKILL.md"):
            txt = (PLUGIN_ROOT / rel).read_text(encoding="utf-8")
            self.assertRegex(txt, r"init-run[^\n]+--agent[^\n]+--model")
        for rel in ("shared/references/report_contract.md","skills/ms-review/SKILL.md","skills/ms-synthesize/SKILL.md"):
            self.assertIn("manuscript_reports/DEFERRED_BACKLOG.md", (PLUGIN_ROOT / rel).read_text(encoding="utf-8"), rel)

        # m11: search_web in report_contract.md §0, cross-agent companion paths in writing_contract.md, Phase 4 all-rejected note in ms-studio
        rc = (PLUGIN_ROOT / "shared" / "references" / "report_contract.md").read_text(encoding="utf-8")
        self.assertIn("`search_web`", rc)
        self.assertIn("`WebSearch`", rc)
        self.assertIn("`web_search`", rc)
        wc = (PLUGIN_ROOT / "shared" / "references" / "writing_contract.md").read_text(encoding="utf-8")
        self.assertIn("~/.claude/skills/", wc)
        self.assertIn("~/.codex/skills/", wc)
        studio = (PLUGIN_ROOT / "skills" / "ms-studio" / "SKILL.md").read_text(encoding="utf-8")
        self.assertNotIn("Wave-2", studio)
        self.assertIn("COMPETITION.md", studio)

    def test_v092_m4_installer_atomic_force_and_status(self) -> None:
        installer = PLUGIN_ROOT / "shared" / "scripts" / "install.py"
        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td)
            claude_skills = fake_home / ".claude" / "skills"
            claude_skills.mkdir(parents=True)

            # Invalid flag combinations fail closed
            self.assertEqual(
                subprocess.run([sys.executable, str(installer), "--target", "claude", "--status", "--uninstall"], capture_output=True).returncode,
                1,
            )
            self.assertEqual(
                subprocess.run([sys.executable, str(installer), "--target", "claude", "--uninstall", "--force"], capture_output=True).returncode,
                1,
            )

            # --status exits 1 when links are missing
            self.assertEqual(
                subprocess.run([sys.executable, str(installer), "--target", "claude", "--home", str(fake_home), "--status"], capture_output=True).returncode,
                1,
            )

            # Collision on first alphabetical skill + live third-party symlink on ms-open -> ZERO partial writes!
            first_dir = claude_skills / "ms-consistency"
            first_dir.mkdir()
            third_party = fake_home / "third_party_ms_open"
            third_party.mkdir()
            if os.name != "nt":
                (claude_skills / "ms-open").symlink_to(third_party)

            cp_fail = subprocess.run(
                [sys.executable, str(installer), "--target", "claude", "--home", str(fake_home)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(cp_fail.returncode, 1)
            # Atomic pre-flight: ms-studio was NOT created!
            self.assertFalse((claude_skills / "ms-studio").exists())
            if os.name != "nt":
                self.assertEqual((claude_skills / "ms-open").resolve(), third_party.resolve())

            # Remove directory collision -> still refuses live third-party symlink without --force (atomic: 0 created!)
            first_dir.rmdir()
            if os.name != "nt":
                cp_tp = subprocess.run(
                    [sys.executable, str(installer), "--target", "claude", "--home", str(fake_home)],
                    capture_output=True, text=True, check=False,
                )
                self.assertEqual(cp_tp.returncode, 1)
                self.assertIn("--force", cp_tp.stderr)
                self.assertFalse((claude_skills / "ms-studio").exists())
                self.assertEqual((claude_skills / "ms-open").resolve(), third_party.resolve())

            # --force succeeds and --status then returns 0
            cp_ok = subprocess.run(
                [sys.executable, str(installer), "--target", "claude", "--home", str(fake_home), "--force"],
                capture_output=True, text=True, check=False,
            )
            if os.name == "nt" and cp_ok.returncode != 0 and "Developer Mode" in cp_ok.stderr:
                self.skipTest("Windows host lacks symlink creation privileges")
            self.assertEqual(cp_ok.returncode, 0, cp_ok.stderr)
            cp_st = subprocess.run(
                [sys.executable, str(installer), "--target", "claude", "--home", str(fake_home), "--status"],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(cp_st.returncode, 0, cp_st.stdout + cp_st.stderr)

    def test_v092_m6_m7_m1_m2_m10_reports_locks_and_restore_security(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text("# T\n\n## Results\nCite [2] then [1].\n\n## References\n\n1. A.\n2. B.\n", encoding="utf-8")
            sha = hashlib.sha256(draft.read_bytes()).hexdigest()
            reports_root = root / "manuscript_reports"

            # M7: whitespace MS_STUDIO_GLOBAL_CONFIG fails closed across config show/check and renumber
            self.assertEqual(run_cli("config", "show", env_override={"MS_STUDIO_GLOBAL_CONFIG": "   "}).returncode, 1)
            self.assertEqual(
                run_cli("config", "check", "--action", "manuscript", env_override={"MS_STUDIO_GLOBAL_CONFIG": "   "}).returncode,
                1,
            )
            self.assertEqual(
                run_cli("renumber", "--draft", str(draft), "--citations", env_override={"MS_STUDIO_GLOBAL_CONFIG": "   "}).returncode,
                1,
            )

            # m1: validate rejects manuscript_files entry missing from manuscript_sha256
            bad_parity = root / "bad_parity.md"
            bad_parity.write_text(
                f"---\nskill: ms-open\ngenerated_at: \"2026-12-09T05:00:00Z\"\nmanuscript_files:\n  - draft.md\n  - SUPPLEMENTARY.md\n"
                f"manuscript_sha256:\n  draft.md: \"{sha}\"\ntarget_venue: \"Nature\"\nself_review_status: PASSED\n"
                f"recommendation_count: 0\n---\n\n## Self-Review Audit Log\n- Checked 0.\n",
                encoding="utf-8",
            )
            cp_v = run_cli("validate", str(bad_parity))
            self.assertEqual(cp_v.returncode, 1)
            self.assertIn("SUPPLEMENTARY.md", cp_v.stdout)

            # m2: inventory does NOT match vanished_dir/draft.md against unrelated live draft.md by basename
            rdir = root / "r_m2"
            rdir.mkdir()
            (rdir / "11_open_review.md").write_text(
                f"---\nskill: ms-open\ngenerated_at: \"2026-12-09T05:00:00Z\"\nmanuscript_files:\n  - vanished_dir/draft.md\n"
                f"manuscript_sha256:\n  vanished_dir/draft.md: \"{sha}\"\ntarget_venue: \"Nature\"\nself_review_status: PASSED\n"
                f"recommendation_count: 0\n---\n\n## Self-Review Audit Log\n- Checked 0.\n",
                encoding="utf-8",
            )
            cp_m2 = run_cli("inventory", "--reports-dir", str(rdir), "--manuscript", str(draft), "--json")
            self.assertEqual(cp_m2.returncode, 0, cp_m2.stderr)
            stale_m2 = json.loads(cp_m2.stdout)["stale_reports"]
            self.assertEqual(len(stale_m2), 1)
            self.assertIn("file not found", stale_m2[0]["changed_files"][0])

            # M6: inventory --triage-md on root manuscript_reports/ surfaces active_run_dirs hint
            cp_init = run_cli("init-run", "--reports-root", str(reports_root), "--agent", "claude", "--model", "claude-opus-4-6", "--json")
            self.assertEqual(cp_init.returncode, 0, cp_init.stderr)
            run_dir = Path(json.loads(cp_init.stdout)["run_dir"])
            (run_dir / "11_open_review.md").write_text(
                f"---\nskill: ms-open\ngenerated_at: \"2026-12-09T05:00:00Z\"\nmanuscript_files:\n  - draft.md\n"
                f"manuscript_sha256:\n  draft.md: \"{sha}\"\ntarget_venue: \"Nature\"\nself_review_status: PASSED\n"
                f"recommendation_count: 0\n---\n\n## Self-Review Audit Log\n- Checked 0.\n",
                encoding="utf-8",
            )
            cp_tri = run_cli("inventory", "--reports-dir", str(reports_root), "--triage-md")
            self.assertEqual(cp_tri.returncode, 0, cp_tri.stderr)
            self.assertIn(run_dir.name, cp_tri.stdout)
            self.assertIn("--reports-dir", cp_tri.stdout)

            # m10: restore rejects backup_rel path escape even under --dry-run
            bk = root / "bk_sec"
            self.assertEqual(run_cli("snapshot", "--files", str(draft), "--out", str(bk)).returncode, 0)
            outside = root / "outside.txt"
            outside.write_text("SECRET\n", encoding="utf-8")
            mf_path = bk / "manifest.json"
            mf = json.loads(mf_path.read_text(encoding="utf-8"))
            mf["files"][0]["backup_rel"] = "../outside.txt"
            mf["files"][0]["sha256"] = hashlib.sha256(outside.read_bytes()).hexdigest()
            mf_path.write_text(json.dumps(mf), encoding="utf-8")
            cp_esc = run_cli("restore", "--backup", str(bk), "--dry-run")
            self.assertEqual(cp_esc.returncode, 1)
            self.assertIn("escapes", cp_esc.stderr)

    def test_v092_m8_m9_m3_m8_and_indep_si_citations(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # M8: PLOS-style hybrid # Methods before declarative ## Results heading counts declarative Results in Main Body
            p_m8 = root / "plos_decl.md"
            p_m8.write_text(
                """# Study

## Abstract
Five words in the abstract.

# Methods
## Sample prep
""" + ("methodword " * 30) + """

## Receptor divergence predicts host range
""" + ("resultword " * 50) + """

## Discussion
Four words in discussion.
""",
                encoding="utf-8",
            )
            cp_m8 = run_cli("preflight", "--draft", str(p_m8), "--json")
            self.assertEqual(cp_m8.returncode, 0, cp_m8.stdout + cp_m8.stderr)
            wc_m8 = json.loads(cp_m8.stdout)["word_counts"]
            self.assertEqual(wc_m8["abstract_words"], 5)
            self.assertEqual(wc_m8["main_body_words"], 54)

            # M9: reversed citation range [3–1] fails preflight AND aborts renumber cleanly
            p_rev = root / "rev_cite.md"
            rev_orig = "# T\n\n## Results\nSee [2] then [3–1] and [1].\n\n## References\n\n1. A.\n2. B.\n3. C.\n"
            p_rev.write_text(rev_orig, encoding="utf-8")
            cp_rpre = run_cli("preflight", "--draft", str(p_rev), "--json")
            self.assertEqual(cp_rpre.returncode, 1)
            self.assertIn("Malformed citation range", " ".join(json.loads(cp_rpre.stdout)["HARD_INVARIANTS"]["blockers"]))
            cp_rren = preview_fixture("renumber", "--draft", str(p_rev), "--citations")
            self.assertEqual(cp_rren.returncode, 1)
            self.assertEqual(p_rev.read_text(encoding="utf-8"), rev_orig)

            # m3: FIGURE-PLACEHOLDER label with descriptive suffix still enforces --max-legend-words
            p_ph = root / "ph_suffix.md"
            p_ph.write_text(
                """# T

## Results
See Fig. 1.

<!-- FIGURE-PLACEHOLDER: Fig. 1 — Overview | status: pending-render -->
**Fig. 1 | Overview.**
- **Draft legend:** """ + ("word " * 40) + """
<!-- /FIGURE-PLACEHOLDER -->
""",
                encoding="utf-8",
            )
            self.assertEqual(run_cli("preflight", "--draft", str(p_ph), "--max-legend-words", "20").returncode, 1)

            # m4: renumber preserves 0o600 permissions AND CRLF line endings
            p_crlf = root / "crlf.md"
            p_crlf.write_bytes(b"# T\r\n\r\n## Results\r\nCite [2] then [1].\r\n\r\n## References\r\n\r\n1. A.\r\n2. B.\r\n")
            if os.name != "nt":
                os.chmod(p_crlf, 0o600)
            cp_crlf = preview_fixture("renumber", "--draft", str(p_crlf), "--citations")
            self.assertEqual(cp_crlf.returncode, 0, cp_crlf.stderr)
            raw_after = p_crlf.read_bytes()
            self.assertIn(b"Cite [1] then [2].\r\n", raw_after)
            if os.name != "nt":
                self.assertEqual(p_crlf.stat().st_mode & 0o777, 0o600)

            # m5: scientific notation 2.5E-4 == 2.5e-4, and structured SHELVED_RESULTS.md preamble does NOT mask dropped numbers
            p_sci = root / "sci.md"
            p_sci.write_text("# T\n\n## Results\nValue P = 2.5E-4 in cohort 2026.\n", encoding="utf-8")
            sh_file = root / "SHELVED_RESULTS.md"
            bk_sci = root / "bk_sci"
            self.assertEqual(run_cli("snapshot", "--files", str(p_sci), str(sh_file), "--out", str(bk_sci)).returncode, 0)
            p_sci.write_text("# T\n\n## Results\nValue P = 2.5e-4 in cohort 2026.\n", encoding="utf-8")
            self.assertEqual(
                run_cli("audit-diff", "--before", str(bk_sci), "--draft", str(p_sci), "--strict-no-numeric-change").returncode,
                0,
            )
            # Drop 2026 from draft while putting 2026 only in SHELVED_RESULTS.md header preamble (not Verbatim Shelved Content)
            p_sci.write_text("# T\n\n## Results\nValue P = 2.5e-4.\n", encoding="utf-8")
            sh_file.write_text(
                "# Shelved Archive (2026)\n\n## [CUT-01] Unrelated\n- **Shelved On:** 2026-12-09\n\n### Verbatim Shelved Content\nUnrelated 99%.\n",
                encoding="utf-8",
            )
            cp_pream = run_cli("audit-diff", "--before", str(bk_sci), "--draft", str(p_sci), "--shelved", str(sh_file), "--json")
            self.assertEqual(cp_pream.returncode, 0, cp_pream.stderr)
            self.assertIn("2026", json.loads(cp_pream.stdout)["numeric_diff"]["unaccounted_dropped_tokens"])

            # m6: currency $50M, [2] (max=$100M) preserves [2]
            p_m6 = root / "cur_m6.md"
            p_m6.write_text("# T\n\n## Results\nFunding was $50M, [2] (max=$100M) and [1].\n\n## References\n\n1. A.\n2. B.\n", encoding="utf-8")
            cp_m6 = run_cli("preflight", "--draft", str(p_m6), "--json")
            self.assertEqual(cp_m6.returncode, 0, cp_m6.stdout + cp_m6.stderr)
            self.assertNotIn("Orphaned", " ".join(json.loads(cp_m6.stdout)["HARD_INVARIANTS"]["warnings"]))

            # m7: leading horizontal rule with Note: + ## Results is NOT swallowed as YAML frontmatter; flow list/map with commas parse cleanly
            p_hr = root / "hr_draft.md"
            p_hr.write_text("---\nNote: draft\n# Title\n\n## Results\nTen words inside the main results section of this paper.\n\n- item\n---\n", encoding="utf-8")
            cp_hr = run_cli("preflight", "--draft", str(p_hr), "--json")
            self.assertEqual(cp_hr.returncode, 0, cp_hr.stdout + cp_hr.stderr)
            self.assertEqual(json.loads(cp_hr.stdout)["word_counts"]["main_body_words"], 11)

            rep_flow = root / "flow_rep.md"
            h64 = "c" * 64
            rep_flow.write_text(
                f'---\nskill: ms-open\ngenerated_at: "2026-12-09T05:00:00Z"\n'
                f'manuscript_files: ["draft, v2.md"]\n'
                f'manuscript_sha256: {{"draft, v2.md": "{h64}"}}\n'
                f'target_venue: "Nature"\nself_review_status: PASSED\nrecommendation_count: 0\n---\n\n## Recommendations\nNo changes recommended.\n\n## Self-Review Audit Log\n- Checked 0.\n',
                encoding="utf-8",
            )
            cp_fl = run_cli("validate", str(rep_flow), "--json")
            self.assertEqual(cp_fl.returncode, 0, cp_fl.stdout + cp_fl.stderr)
            self.assertEqual(json.loads(cp_fl.stdout)["frontmatter"]["manuscript_files"], ["draft, v2.md"])

            # m8: bare author line before unheaded abstract + ## Introduction, AND dual-## References abort on renumber
            p_bare = root / "bare_author.md"
            p_bare.write_text(
                "# Phage Atlas\n\nJane Doe1, John Smith2\n\nUnheaded abstract paragraph containing exactly ten simple English words here.\n\n## Introduction\nFive words in the introduction.\n",
                encoding="utf-8",
            )
            cp_ba = run_cli("preflight", "--draft", str(p_bare), "--json")
            self.assertEqual(cp_ba.returncode, 0, cp_ba.stdout + cp_ba.stderr)
            self.assertEqual(json.loads(cp_ba.stdout)["word_counts"]["abstract_words"], 10)
            self.assertEqual(json.loads(cp_ba.stdout)["word_counts"]["main_body_words"], 5)

            p_dual = root / "dual_refs.md"
            p_dual.write_text(
                "# T\n\n## Results\nCite [1].\n\n## References\n\n1. Main Ref.\n\n## Appendix\nCite [1].\n\n## References\n\n1. App Ref.\n",
                encoding="utf-8",
            )
            cp_dual = preview_fixture("renumber", "--draft", str(p_dual), "--citations")
            self.assertEqual(cp_dual.returncode, 1)
            self.assertIn("Multiple References", cp_dual.stderr)

            # Improvement #4: Independent-bibliography Supplement citation validation in preflight
            p_main = root / "main_si_test.md"
            p_main.write_text("# T\n\n## Results\nCite [1].\n\n## References\n\n1. Main Ref.\n", encoding="utf-8")
            p_si = root / "SUPPLEMENTARY.md"
            p_si.write_text("# SI\n\nCite [2] then [9].\n\n## References\n\n1. Unused SI Ref.\n2. Used SI Ref.\n", encoding="utf-8")
            cp_si = run_cli("preflight", "--draft", str(p_main), "--supp", str(p_si), "--json")
            self.assertEqual(cp_si.returncode, 1)
            si_res = json.loads(cp_si.stdout)["HARD_INVARIANTS"]
            self.assertTrue(any("SUPPLEMENTARY.md" in b and "[9]" in b for b in si_res["blockers"]))
            self.assertTrue(any("SUPPLEMENTARY.md" in w and "Orphaned" in w and "[1]" in w for w in si_res["warnings"]))
            self.assertTrue(any(o["family"] == "citations:SUPPLEMENTARY.md" for o in si_res["sequential_order_issues"]))

    def test_v092_compare_runs_cross_model_consensus(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text("# T\n\n## Results\nBody.\n", encoding="utf-8")
            sha = hashlib.sha256(draft.read_bytes()).hexdigest()
            reports_root = root / "manuscript_reports"

            # Fail closed on missing args or empty path
            self.assertEqual(run_cli("compare-runs").returncode, 1)
            self.assertEqual(run_cli("compare-runs", "--reports-root", "").returncode, 1)
            self.assertEqual(run_cli("compare-runs", "--reports-root", str(root / "no_dir")).returncode, 1)

            def _card(cid: str, prio: str, target: str, title: str) -> str:
                return (
                    f"### [{cid}] {title}\n- **Priority:** {prio}\n- **Category:** `statistical_flaw`\n"
                    f"- **Target:** `{target}`\n- **Status:** `proposed`\n- **Depends On:** `none`\n"
                    f"- **Potential Conflicts:** `none`\n- **Evidence & Rationale:** Evidence.\n"
                    f"- **Action:** Fix.\n- **Self-Review Check:** `VERIFIED` — ok.\n"
                )

            def _rep(skill: str, cards: list[str]) -> str:
                return (
                    f"---\nskill: {skill}\ngenerated_at: \"2026-12-09T05:00:00Z\"\nmanuscript_files:\n  - draft.md\n"
                    f"manuscript_sha256:\n  draft.md: \"{sha}\"\ntarget_venue: \"Nature\"\nself_review_status: PASSED\n"
                    f"recommendation_count: {len(cards)}\n---\n\n" + "\n".join(cards) + "\n## Self-Review Audit Log\n- Checked.\n"
                )

            # Run 1: Claude (active) — flags Fig. 2 (HIGH) and Methods (HIGH unique)
            r1 = Path(json.loads(run_cli("init-run", "--reports-root", str(reports_root), "--agent", "claude", "--model", "claude-opus-4-6", "--json").stdout)["run_dir"])
            (r1 / "04_analysis_audit.md").write_text(
                _rep("ms-scrutinize", [
                    _card("SCR-01", "HIGH", "draft.md :: Fig. 2a", "Collinearity in Fig. 2a"),
                    _card("SCR-02", "HIGH", "draft.md :: Methods", "Unseeded bootstrap in Methods"),
                ]),
                encoding="utf-8",
            )

            # Run 2: Codex (active) — independently flags Fig. 2 (HIGH)
            r2 = Path(json.loads(run_cli("init-run", "--reports-root", str(reports_root), "--agent", "codex", "--model", "gpt-5.4", "--json").stdout)["run_dir"])
            (r2 / "04_analysis_audit.md").write_text(
                _rep("ms-scrutinize", [
                    _card("SCR-01", "HIGH", "draft.md :: Figure 2", "Leverage outlier in Fig. 2"),
                ]),
                encoding="utf-8",
            )

            # Run 3: Antigravity (archived) — also flagged Fig. 2 (MEDIUM)
            r3 = Path(json.loads(run_cli("init-run", "--reports-root", str(reports_root), "--agent", "antigravity", "--model", "gemini-3.1-pro", "--json").stdout)["run_dir"])
            (r3 / "09_peer_review.md").write_text(
                _rep("ms-peer-review", [
                    _card("REV-01", "MEDIUM", "draft.md :: Fig. 2", "Clarify Fig. 2 axis"),
                ]),
                encoding="utf-8",
            )
            self.assertEqual(run_cli("archive-round", "--reports-dir", str(r3)).returncode, 0)

            # Default compare-runs discovers all 3 runs (including archived Run 3)
            cp_all = run_cli("compare-runs", "--reports-root", str(reports_root), "--json")
            self.assertEqual(cp_all.returncode, 0, cp_all.stderr)
            data = json.loads(cp_all.stdout)
            self.assertEqual(data["run_count"], 3)
            self.assertEqual(len(data["consensus_targets"]), 1)
            self.assertEqual(data["consensus_targets"][0]["target_key"], "fig 2")
            self.assertEqual(data["consensus_targets"][0]["run_count"], 3)
            self.assertEqual(len(data["unique_high_findings"]), 1)
            self.assertEqual(data["unique_high_findings"][0]["id"], "SCR-02")

            # --active-only ignores archived Run 3 (only 2 active runs hit fig 2)
            cp_act = run_cli("compare-runs", "--reports-root", str(reports_root), "--active-only", "--json")
            self.assertEqual(cp_act.returncode, 0, cp_act.stderr)
            self.assertEqual(json.loads(cp_act.stdout)["consensus_targets"][0]["run_count"], 2)

            # Markdown output renders cleanly
            cp_md = run_cli("compare-runs", "--run", str(r1), "--run", str(r2))
            self.assertEqual(cp_md.returncode, 0, cp_md.stderr)
            self.assertIn("Cross-Run Comparison (2 run(s))", cp_md.stdout)
            self.assertIn("`fig 2`", cp_md.stdout)
            self.assertIn("Unseeded bootstrap in Methods", cp_md.stdout)


class TestV093AuditHardening(unittest.TestCase):
    def test_v093_c1_m2_supplementary_numbered_and_science_references(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text(
                "# Study\n\n## Results\nWe analyse cohorts [2] and [1].\n\n## References\n\n1. Ref A.\n2. Ref B.\n",
                encoding="utf-8",
            )
            # C1: ## Supplementary References, ## Supplemental References, ## Supporting References must be recognized as independent bibs!
            for heading in ("## Supplementary References", "## Supplemental References", "## Supporting References"):
                si = root / "SUPPLEMENTARY.md"
                si_orig = f"# SI\n\nSI cites [1] and [2].\n\n{heading}\n\n[1] SI Tumor study.\n[2] SI Ref 2.\n"
                si.write_text(si_orig, encoding="utf-8")

                # Preflight under locked UK spelling must NOT flag 'Tumor' inside SI References, and must validate SI's own refs
                cp_pre = run_cli("preflight", "--draft", str(draft), "--supp", str(si), "--spelling", "uk", "--json")
                self.assertEqual(cp_pre.returncode, 0, f"{heading}: {cp_pre.stdout}{cp_pre.stderr}")

                # Renumber on main draft must skip independent-bib SI completely (byte-for-byte untouched!)
                cp_ren = run_cli("renumber", "--draft", str(draft), "--supp", str(si), "--citations", "--dry-run", "--json")
                self.assertEqual(cp_ren.returncode, 0, f"{heading}: {cp_ren.stdout}{cp_ren.stderr}")
                self.assertIn("SUPPLEMENTARY.md", json.loads(cp_ren.stdout)["citations"]["skipped_independent_bib_supplements"])
                self.assertEqual(si.read_text(encoding="utf-8"), si_orig)

            # Independent-bib SI out-of-order warning includes manual review guidance
            si_ooo = root / "SI_OOO.md"
            si_ooo.write_text("# SI\n\nSI cites [2] then [1].\n\n## Supplementary References\n\n1. First.\n2. Second.\n", encoding="utf-8")
            cp_ooo = run_cli("preflight", "--draft", str(draft), "--supp", str(si_ooo), "--json")
            self.assertEqual(cp_ooo.returncode, 0, cp_ooo.stdout + cp_ooo.stderr)
            self.assertTrue(
                any('SI_OOO.md' in w and 'manually' in w for w in json.loads(cp_ooo.stdout)["HARD_INVARIANTS"]["warnings"])
            )

            # M2: ## 2. References and Science ## References and Notes work in both preflight and renumber
            for ref_h in ("## 2. References", "## References and Notes"):
                d_alt = root / "alt_refs.md"
                d_alt.write_text(
                    f"# Study\n\n## Results\nWe analyse [2] then [1].\n\n{ref_h}\n\n1. Author A. Table 99 tumor study.\n2. Author B.\n",
                    encoding="utf-8",
                )
                cp_ap = run_cli("preflight", "--draft", str(d_alt), "--spelling", "uk", "--json")
                self.assertEqual(cp_ap.returncode, 0, f"{ref_h}: {cp_ap.stdout}{cp_ap.stderr}")
                cp_ar = preview_fixture("renumber", "--draft", str(d_alt), "--citations")
                self.assertEqual(cp_ar.returncode, 0, f"{ref_h}: {cp_ar.stderr}")
                self.assertIn("We analyse [1] then [2].", d_alt.read_text(encoding="utf-8"))

    def test_v093_c2_m1_m2_html_comment_renumber_unclosed_and_stray_backticks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # C2a: backticks inside HTML comment + live code span + citations on same line AND multi-line
            d_bt = root / "cmt_bt.md"
            d_bt.write_text(
                """# Study

## Results

<!-- comment with `tick --> live `code` [2] and [1].
<!-- multi-line
old [2] `tick --> live [2] and `code` [1].

## References

1. Ref A.
2. Ref B.
""",
                encoding="utf-8",
            )
            cp_r = preview_fixture("renumber", "--draft", str(d_bt), "--citations")
            self.assertEqual(cp_r.returncode, 0, cp_r.stderr)
            out = d_bt.read_text(encoding="utf-8")
            self.assertIn("<!-- comment with `tick --> live `code` [1] and [2].", out)
            self.assertIn("old [2] `tick --> live [1] and `code` [2].", out)

            # C2b: commented-out reference inside ## References aborts cleanly with ZERO file mutation!
            d_cref = root / "cmt_refs.md"
            cref_orig = "# Study\n\n## Results\nCite [2] then [1].\n\n## References\n\n1. Ref A.\n<!--\n3. Commented out.\n-->\n2. Ref B.\n"
            d_cref.write_text(cref_orig, encoding="utf-8")
            cp_cr = preview_fixture("renumber", "--draft", str(d_cref), "--citations")
            self.assertEqual(cp_cr.returncode, 1)
            self.assertIn("HTML comment found inside References", cp_cr.stderr)
            self.assertEqual(d_cref.read_text(encoding="utf-8"), cref_orig)

            # M1: unclosed HTML comment fails preflight with explicit hard blocker (never silent PASS!)
            d_unc = root / "unclosed_cmt.md"
            d_unc.write_text("# Study\n\n## Results\n<!-- forgot to close\n" + ("word " * 80) + "Fig. 99 [99] TODO: fix\n", encoding="utf-8")
            cp_unc = run_cli("preflight", "--draft", str(d_unc), "--json")
            self.assertEqual(cp_unc.returncode, 1)
            self.assertTrue(any("Unclosed HTML comment" in b for b in json.loads(cp_unc.stdout)["HARD_INVARIANTS"]["blockers"]))

            # m2: stray unclosed backtick earlier on line does NOT disable HTML comment stripping, and inline comment after placeholder tag is stripped
            d_m2 = root / "stray_bt.md"
            d_m2.write_text(
                """# Study

## Results

Stray ` backtick <!-- TODO: Fig. 99 --> and Fig. 1.

<!-- FIGURE-PLACEHOLDER: Fig. 1 | status: pending-render --> <!-- TODO: extra note -->
**Fig. 1 | Main.**
- **Draft legend:** Clean legend.
<!-- /FIGURE-PLACEHOLDER -->
""",
                encoding="utf-8",
            )
            cp_m2 = run_cli("preflight", "--draft", str(d_m2), "--json")
            self.assertEqual(cp_m2.returncode, 0, cp_m2.stdout + cp_m2.stderr)

    def test_v093_m3_m4_m5_m6_m1_m3_m4_m5_all_remaining_fixes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # M4: whitespace MS_STUDIO_GLOBAL_CONFIG prints clean ERROR without Python Traceback!
            cp_cfg = run_cli("config", "show", env_override={"MS_STUDIO_GLOBAL_CONFIG": "   "})
            self.assertEqual(cp_cfg.returncode, 1)
            self.assertIn("ERROR: Config failure:", cp_cfg.stderr)
            self.assertNotIn("Traceback", cp_cfg.stderr)

            # M5: SUPPLEMENTAL.md and SUPPORTING_INFORMATION.md auto-classify as supp in audit-diff
            d_m5 = root / "draft.md"
            s_m5 = root / "SUPPLEMENTAL.md"
            d_m5.write_text("# T\n\n## Results\nAccuracy was 88.8%.\n", encoding="utf-8")
            s_m5.write_text("# Supplemental Information\n", encoding="utf-8")
            bk_m5 = root / "bk_m5"
            self.assertEqual(run_cli("snapshot", "--files", str(d_m5), str(s_m5), "--out", str(bk_m5)).returncode, 0)
            d_m5.write_text("# T\n\n## Results\nSee Supplemental Note 1.\n", encoding="utf-8")
            s_m5.write_text("# Supplemental Information\n\n## Supplemental Note 1\nAccuracy was 88.8%.\n", encoding="utf-8")
            cp_m5 = run_cli("audit-diff", "--before", str(bk_m5), "--draft", str(d_m5), "--strict-no-numeric-change")
            self.assertEqual(cp_m5.returncode, 0, cp_m5.stdout + cp_m5.stderr)

            # M6: em-dash caption separator (**Fig. 1 — Title.**) enforces --max-legend-words and excludes legend from main_body_words
            d_m6 = root / "emdash_cap.md"
            d_m6.write_text(
                "# T\n\n## Results\nTen simple words in the main results body right here. See Fig. 1.\n\n"
                "**Fig. 1 — Main discovery.** " + ("legendword " * 40) + "\n",
                encoding="utf-8",
            )
            cp_m6_ok = run_cli("preflight", "--draft", str(d_m6), "--max-main-words", "20", "--json")
            self.assertEqual(cp_m6_ok.returncode, 0, cp_m6_ok.stdout + cp_m6_ok.stderr)
            wc_m6 = json.loads(cp_m6_ok.stdout)["word_counts"]
            self.assertLessEqual(wc_m6["main_body_words"], 20)
            self.assertEqual(len(wc_m6["legends"]), 1)
            self.assertGreaterEqual(wc_m6["legends"][0]["words"], 40)
            self.assertEqual(run_cli("preflight", "--draft", str(d_m6), "--max-legend-words", "25").returncode, 1)

            # m3: validate rejects duplicate basenames when second path-qualified entry has no hash
            h64 = "d" * 64
            dup_base = root / "dup_base.md"
            dup_base.write_text(
                f"---\nskill: ms-open\ngenerated_at: \"2026-12-09T05:20:00Z\"\nmanuscript_files:\n  - a/draft.md\n  - b/draft.md\n"
                f"manuscript_sha256:\n  a/draft.md: \"{h64}\"\ntarget_venue: \"Nature\"\nself_review_status: PASSED\n"
                f"recommendation_count: 0\n---\n\n## Self-Review Audit Log\n- Checked 0.\n",
                encoding="utf-8",
            )
            self.assertEqual(run_cli("validate", str(dup_base)).returncode, 1)

            # M3 + m4: compare-runs populates started_at/created_at, merges staged Wave 1 + Wave 2 rounds, ignores skill_feedback history, and reports invalid_reports in Markdown
            reports_root = root / "manuscript_reports"
            sha = hashlib.sha256(d_m5.read_bytes()).hexdigest()
            r1 = Path(json.loads(run_cli("init-run", "--reports-root", str(reports_root), "--agent", "claude", "--model", "claude-opus-4-6", "--json").stdout)["run_dir"])
            (r1 / "04_analysis_audit.md").write_text(
                f"---\nskill: ms-scrutinize\ngenerated_at: \"2026-12-09T05:20:00Z\"\nmanuscript_files:\n  - draft.md\n"
                f"manuscript_sha256:\n  draft.md: \"{sha}\"\ntarget_venue: \"Nature\"\nself_review_status: PASSED\n"
                f"recommendation_count: 1\n---\n\n### [SCR-01] Wave-1 finding\n- **Priority:** HIGH\n- **Category:** `statistical_flaw`\n"
                f"- **Target:** `draft.md :: Fig. 3`\n- **Status:** `proposed`\n- **Depends On:** `none`\n- **Potential Conflicts:** `none`\n"
                f"- **Evidence & Rationale:** Ev.\n- **Action:** Fix.\n- **Self-Review Check:** `VERIFIED` — ok.\n\n## Self-Review Audit Log\n- Checked.\n",
                encoding="utf-8",
            )
            self.assertEqual(run_cli("archive-round", "--reports-dir", str(r1), "--label", "wave1").returncode, 0)
            (r1 / "02_structure_cohesion.md").write_text(
                f"---\nskill: ms-structure\ngenerated_at: \"2026-12-09T05:21:00Z\"\nmanuscript_files:\n  - draft.md\n"
                f"manuscript_sha256:\n  draft.md: \"{sha}\"\ntarget_venue: \"Nature\"\nself_review_status: PASSED\n"
                f"recommendation_count: 1\n---\n\n### [STR-01] Wave-2 finding\n- **Priority:** MEDIUM\n- **Category:** `reorder_sections`\n"
                f"- **Target:** `draft.md :: Results`\n- **Status:** `proposed`\n- **Depends On:** `none`\n- **Potential Conflicts:** `none`\n"
                f"- **Evidence & Rationale:** Ev.\n- **Action:** Reorder.\n- **Self-Review Check:** `VERIFIED` — ok.\n\n## Self-Review Audit Log\n- Checked.\n",
                encoding="utf-8",
            )
            self.assertEqual(run_cli("archive-round", "--reports-dir", str(r1), "--label", "wave2").returncode, 0)

            r2 = Path(json.loads(run_cli("init-run", "--reports-root", str(reports_root), "--agent", "codex", "--model", "gpt-5.4", "--json").stdout)["run_dir"])
            (r2 / "04_analysis_audit.md").write_text(
                f"---\nskill: ms-scrutinize\ngenerated_at: \"2026-12-09T05:22:00Z\"\nmanuscript_files:\n  - draft.md\n"
                f"manuscript_sha256:\n  draft.md: \"{sha}\"\ntarget_venue: \"Nature\"\nself_review_status: PASSED\n"
                f"recommendation_count: 1\n---\n\n### [SCR-01] Codex agrees on Fig. 3\n- **Priority:** HIGH\n- **Category:** `statistical_flaw`\n"
                f"- **Target:** `draft.md :: Fig. 3`\n- **Status:** `proposed`\n- **Depends On:** `none`\n- **Potential Conflicts:** `none`\n"
                f"- **Evidence & Rationale:** Ev.\n- **Action:** Fix.\n- **Self-Review Check:** `VERIFIED` — ok.\n\n## Self-Review Audit Log\n- Checked.\n",
                encoding="utf-8",
            )
            (r2 / "11_open_review.md").write_text("# Broken report without frontmatter\n", encoding="utf-8")

            # Folder containing ONLY history/skill_feedback_* (no round_*, no run_meta.json) must be ignored
            fb_only = reports_root / "not_a_run"
            (fb_only / "history" / "skill_feedback_20261209_050000").mkdir(parents=True)
            (fb_only / "history" / "skill_feedback_20261209_050000" / "ms-open.md").write_text("# fb\n", encoding="utf-8")

            cp_cmp = run_cli("compare-runs", "--reports-root", str(reports_root), "--json")
            self.assertEqual(cp_cmp.returncode, 0, cp_cmp.stderr)
            cj = json.loads(cp_cmp.stdout)
            self.assertEqual(cj["run_count"], 2)
            r1_sum = [x for x in cj["runs"] if x["run_id"] == r1.name][0]
            self.assertTrue(bool(r1_sum["started_at"]))
            self.assertEqual(r1_sum["created_at"], r1_sum["started_at"])
            self.assertEqual(r1_sum["report_count"], 2, "Staged Wave 1 + Wave 2 rounds must merge cleanly")
            self.assertEqual(cj["consensus_targets"][0]["target_key"], "fig 3")

            cp_cmp_md = run_cli("compare-runs", "--reports-root", str(reports_root))
            self.assertEqual(cp_cmp_md.returncode, 0, cp_cmp_md.stderr)
            self.assertIn("Invalid reports detected", cp_cmp_md.stdout)
            self.assertIn("11_open_review.md", cp_cmp_md.stdout)

            # m1: install.py atomic pre-flight rejects non-directory parent collision with ZERO partial links!
            installer = PLUGIN_ROOT / "shared" / "scripts" / "install.py"
            fake_home = root / "fake_home_m1"
            (fake_home / ".codex").mkdir(parents=True)
            (fake_home / ".codex" / "skills").write_text("not a dir\n", encoding="utf-8")
            cp_inst = subprocess.run(
                [sys.executable, str(installer), "--target", "claude", "--target", "codex", "--home", str(fake_home)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(cp_inst.returncode, 1)
            self.assertFalse((fake_home / ".claude").exists(), "Atomic pre-flight must create zero links when codex parent is a regular file")

            # m5: ms-synthesize mentions compare-runs for multi-run selection
            self.assertIn("compare-runs", (PLUGIN_ROOT / "skills" / "ms-synthesize" / "SKILL.md").read_text(encoding="utf-8"))


class TestV094AuditHardening(unittest.TestCase):
    def test_v094_c1_c2_m3_renumber_unclosed_blocks_and_ref_comments(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            refs = root / "REFERENCES.md"
            refs_orig = "1. Ref A.\n2. Ref B.\n"
            refs.write_text(refs_orig, encoding="utf-8")

            # C1: unclosed <!--, ```, and $$ in draft (with --refs) or shared-bib supp must abort renumber with ZERO writes!
            for label, bad_body in (
                ("comment", "# T\n\n## Results\nFirst [2] <!-- unclosed\nSecond [1].\n"),
                ("fence", "# T\n\n## Results\nFirst [2]\n```python\nSecond [1].\n"),
                ("math", "# T\n\n## Results\nFirst [2]\n$$\nSecond [1].\n"),
            ):
                d = root / f"unclosed_{label}.md"
                d.write_text(bad_body, encoding="utf-8")
                cp = preview_fixture("renumber", "--draft", str(d), "--refs", str(refs), "--citations")
                self.assertEqual(cp.returncode, 1, label)
                self.assertEqual(d.read_text(encoding="utf-8"), bad_body)
                self.assertEqual(refs.read_text(encoding="utf-8"), refs_orig)

            # C1 on shared-bib Supplement
            d_ok = root / "draft_ok.md"
            d_ok_orig = "# T\n\n## Results\nFirst [2] then [1].\n"
            d_ok.write_text(d_ok_orig, encoding="utf-8")
            s_bad = root / "SI_UNCLOSED.md"
            s_bad_orig = "# SI\n\nFirst [2] <!-- unclosed\nSecond [1].\n"
            s_bad.write_text(s_bad_orig, encoding="utf-8")
            self.assertEqual(
                preview_fixture("renumber", "--draft", str(d_ok), "--refs", str(refs), "--supp", str(s_bad), "--citations").returncode,
                1,
            )
            self.assertEqual(d_ok.read_text(encoding="utf-8"), d_ok_orig)
            self.assertEqual(s_bad.read_text(encoding="utf-8"), s_bad_orig)

            # m5a: unclosed fence in external REFERENCES.md fails BOTH preflight AND renumber
            bad_refs = root / "BAD_REFS.md"
            bad_refs.write_text("```text\n1. Ref A.\n2. Ref B.\n", encoding="utf-8")
            self.assertEqual(run_cli("preflight", "--draft", str(d_ok), "--refs", str(bad_refs)).returncode, 1)
            self.assertEqual(preview_fixture("renumber", "--draft", str(d_ok), "--refs", str(bad_refs), "--citations").returncode, 1)

            # C2: commented-out [old]: url inside header comment MUST stay inside comment (never hoisted to live link_defs!)
            d_c2 = root / "c2_linkdef.md"
            d_c2.write_text(
                "# T\n\n## Results\nCite [2] then [1].\n\n## References\n\n<!--\n[old]: https://old.example.org\n-->\n\n1. Ref A.\n2. Ref B.\n\n<!-- END REFERENCES -->\n",
                encoding="utf-8",
            )
            cp_c2 = preview_fixture("renumber", "--draft", str(d_c2), "--citations")
            self.assertEqual(cp_c2.returncode, 0, cp_c2.stderr)
            c2_out = d_c2.read_text(encoding="utf-8")
            self.assertIn("<!--\n[old]: https://old.example.org\n-->", c2_out)
            self.assertEqual(c2_out.count("[old]: https://old.example.org"), 1)
            # M3a: benign trailing comment after blank line past last entry preserved cleanly!
            self.assertIn("<!-- END REFERENCES -->", c2_out)

            # M3b: inline comment on Reference 1 (or leading comment before Reference 1) aborts cleanly!
            for ref1_line in ("1. Ref A. <!-- check DOI -->", "<!-- note --> 1. Ref A."):
                d_r1 = root / "ref1_cmt.md"
                d_r1.write_text(f"# T\n\n## Results\nCite [2] then [1].\n\n## References\n\n{ref1_line}\n2. Ref B.\n", encoding="utf-8")
                self.assertEqual(preview_fixture("renumber", "--draft", str(d_r1), "--citations").returncode, 1, ref1_line)

    def test_v094_m1_m2_m4_m1_m2_m6_bold_ranges_si_info_refs_and_en_dashes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # M1: bold ranges (**Fig. 1–2**, **Table 1–2**, **Extended Data Fig. 1–2**, **Fig. 1–99**) MUST NOT match captions!
            d_rng = root / "bold_ranges.md"
            d_rng.write_text(
                """# T

## Results

**Fig. 1–2** show primary scaling across thirty simple English words right over here inside the main results paragraph so main body words stay accurate and never collapse to zero.

**Table 1–2** summarize cohort baselines across all strains.

**Extended Data Fig. 1–2** confirm sensitivity.

**Fig. 1 – 2D projection.** Clean en-dash caption title.
**Fig. 2 | Second figure.** Clean caption.
**Table 1 | T1.**
**Table 2 | T2.**
**Extended Data Fig. 1 | ED1.**
**Extended Data Fig. 2 | ED2.**
""",
                encoding="utf-8",
            )
            cp_rng = run_cli("preflight", "--draft", str(d_rng), "--max-legend-words", "20", "--json")
            self.assertEqual(cp_rng.returncode, 0, cp_rng.stdout + cp_rng.stderr)
            wc = json.loads(cp_rng.stdout)["word_counts"]
            self.assertGreaterEqual(wc["main_body_words"], 35)
            self.assertEqual(len(wc["legends"]), 2)

            # Broken bold range **Fig. 1–99** MUST trigger broken cross-ref blocker for Fig. 99!
            d_rng.write_text(d_rng.read_text(encoding="utf-8").replace("**Fig. 1–2**", "**Fig. 1–99**"), encoding="utf-8")
            cp_brk = run_cli("preflight", "--draft", str(d_rng), "--strict-crossrefs", "--json")
            self.assertEqual(cp_brk.returncode, 1)
            self.assertTrue(any("Fig. 99" in b for b in json.loads(cp_brk.stdout)["HARD_INVARIANTS"]["blockers"]))

            # M2: ## Supplementary Information References, ## Supporting Information References, ## STAR Methods References, ## References – Main
            draft_main = root / "main.md"
            draft_main.write_text(
                "# Study\n\n## Results\nWe analyse [2] then [1] (S1 and S2 Figs; S1–S2 Tables).\n\n## References – Main\n\n1. Tumor study A.\n2. Ref B.\n",
                encoding="utf-8",
            )
            for si_h in ("## Supplementary Information References", "## Supporting Information References", "## STAR Methods References"):
                si = root / "SI_INFO.md"
                si_orig = f"**S1 Fig | A.**\n**S2 Fig | B.**\n**S1 Table | TA.**\n**S2 Table | TB.**\n\nSI cites [1].\n\n{si_h}\n\n[1] Tumor paper.\n"
                si.write_text(si_orig, encoding="utf-8")
                cp_p = run_cli("preflight", "--draft", str(draft_main), "--supp", str(si), "--spelling", "uk", "--json")
                self.assertEqual(cp_p.returncode, 0, f"{si_h}: {cp_p.stdout}{cp_p.stderr}")
                cp_r = run_cli("renumber", "--draft", str(draft_main), "--supp", str(si), "--citations", "--dry-run", "--json")
                self.assertEqual(cp_r.returncode, 0, f"{si_h}: {cp_r.stdout}{cp_r.stderr}")
                self.assertIn("SI_INFO.md", json.loads(cp_r.stdout)["citations"]["skipped_independent_bib_supplements"])

            # M4: independent-bib SI with unparseable ref numbering emits warning
            si_unp = root / "SI_UNPARSED.md"
            si_unp.write_text("**S1 Fig | A.**\n**S2 Fig | B.**\n**S1 Table | TA.**\n**S2 Table | TB.**\n\nSI cites [1].\n\n## Supplementary References\n\n1) Nonstandard ref.\n", encoding="utf-8")
            cp_unp = run_cli("preflight", "--draft", str(draft_main), "--supp", str(si_unp), "--json")
            self.assertEqual(cp_unp.returncode, 0, cp_unp.stdout + cp_unp.stderr)
            self.assertTrue(any("SI_UNPARSED.md" in w and "no References entries were parsed" in w for w in json.loads(cp_unp.stdout)["HARD_INVARIANTS"]["warnings"]))

            # m1 (en-dash Panel a – Overview) + m2 (comment opened on closing $$ line) + m6 (HTML5 empty <!--> comment)
            d_misc = root / "misc_m1_m2.md"
            d_misc.write_text(
                """# T

## Results

We analyse Fig. 1a. <!--> <!--->
$$
a = 1
$$ <!-- start comment
TODO: fix color Fig. 99
-->

<!-- FIGURE-PLACEHOLDER: Fig. 1 | status: pending-render -->
**Fig. 1 | Plot.**
- **Panel a – Overview:** Scatter plot.
- **Draft legend:** Clean legend.
<!-- /FIGURE-PLACEHOLDER -->
""",
                encoding="utf-8",
            )
            cp_misc = run_cli("preflight", "--draft", str(d_misc), "--spelling", "uk", "--json")
            self.assertEqual(cp_misc.returncode, 0, cp_misc.stdout + cp_misc.stderr)

    def test_v094_m3_m4_m5b_compare_runs_strict_snapshot_install_and_commented_cards(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text("# T\n\n## Results\nBody.\n", encoding="utf-8")
            sha = hashlib.sha256(draft.read_bytes()).hexdigest()

            # m5b: parse_report ignores HTML-commented cards
            rep_cmt = root / "08_consistency_audit.md"
            rep_cmt.write_text(
                f"---\nskill: ms-consistency\ngenerated_at: \"2026-12-09T05:45:00Z\"\nmanuscript_files:\n  - draft.md\n"
                f"manuscript_sha256:\n  draft.md: \"{sha}\"\ntarget_venue: \"Nature\"\nself_review_status: PASSED\n"
                f"recommendation_count: 0\n---\n\n## Recommendations\nNo changes recommended.\n\n<!--\n### [CON-99] Commented out card\n- **Priority:** HIGH\n-->\n\n## Self-Review Audit Log\n- Checked 0.\n",
                encoding="utf-8",
            )
            self.assertEqual(run_cli("validate", str(rep_cmt)).returncode, 0)

            # m3 + --strict: compare-runs source='active' when active shadows archived, duplicate run_id dirs still reach consensus, --strict exits 1 on invalid report
            reports_root = root / "manuscript_reports"
            r1 = Path(json.loads(run_cli("init-run", "--reports-root", str(reports_root), "--agent", "claude", "--model", "claude-opus-4-6", "--json").stdout)["run_dir"])
            card_rep = (
                f"---\nskill: ms-scrutinize\ngenerated_at: \"2026-12-09T05:45:00Z\"\nmanuscript_files:\n  - draft.md\n"
                f"manuscript_sha256:\n  draft.md: \"{sha}\"\ntarget_venue: \"Nature\"\nself_review_status: PASSED\n"
                f"recommendation_count: 1\n---\n\n### [SCR-01] Check Fig. 4\n- **Priority:** HIGH\n- **Category:** `statistical_flaw`\n"
                f"- **Target:** `draft.md :: Fig. 4`\n- **Status:** `proposed`\n- **Depends On:** `none`\n- **Potential Conflicts:** `none`\n"
                f"- **Evidence & Rationale:** Ev.\n- **Action:** Fix.\n- **Self-Review Check:** `VERIFIED` — ok.\n\n## Self-Review Audit Log\n- Checked 1.\n"
            )
            (r1 / "04_analysis_audit.md").write_text(card_rep, encoding="utf-8")
            self.assertEqual(run_cli("archive-round", "--reports-dir", str(r1)).returncode, 0)
            # Active report of exact same filename shadows archived copy -> source must be 'active', not 'active+archived'
            (r1 / "04_analysis_audit.md").write_text(card_rep, encoding="utf-8")

            # Second explicit run dir with identical run_meta.json run_id -> still counts as 2 distinct runs for consensus!
            r1_copy = root / "copied_run"
            r1_copy.mkdir()
            (r1_copy / "run_meta.json").write_text((r1 / "run_meta.json").read_text(encoding="utf-8"), encoding="utf-8")
            (r1_copy / "04_analysis_audit.md").write_text(card_rep, encoding="utf-8")

            cp_cmp = run_cli("compare-runs", "--run", str(r1), "--run", str(r1_copy), "--strict", "--json")
            self.assertEqual(cp_cmp.returncode, 0, cp_cmp.stderr)
            cj = json.loads(cp_cmp.stdout)
            self.assertEqual(cj["runs"][0]["source"], "active")
            self.assertEqual(cj["consensus_targets"][0]["run_count"], 2)

            # Adding an invalid report causes compare-runs --strict to exit 1 (while non-strict exits 0)
            (r1_copy / "11_open_review.md").write_text("# Broken\n", encoding="utf-8")
            self.assertEqual(run_cli("compare-runs", "--run", str(r1), "--run", str(r1_copy)).returncode, 0)
            self.assertEqual(run_cli("compare-runs", "--run", str(r1), "--run", str(r1_copy), "--strict").returncode, 1)

            # m4: cmd_snapshot fails cleanly on regular-file --out and broken symlink in --files (no Traceback!)
            reg_out = root / "file_not_dir"
            reg_out.write_text("x\n", encoding="utf-8")
            cp_so = run_cli("snapshot", "--files", str(draft), "--out", str(reg_out))
            self.assertEqual(cp_so.returncode, 1)
            self.assertNotIn("Traceback", cp_so.stderr)
            if os.name != "nt":
                bad_sym = root / "broken_input.md"
                bad_sym.symlink_to(root / "no_such_target.md")
                cp_sb = run_cli("snapshot", "--files", str(bad_sym), "--out", str(root / "bk_sym"))
                self.assertEqual(cp_sb.returncode, 1)
                self.assertIn("broken symlink", cp_sb.stderr)

            # m4: install.py --status reports non-directory parent diagnosis AND handles symlink loop on --home cleanly
            installer = PLUGIN_ROOT / "shared" / "scripts" / "install.py"
            fh = root / "fh_status"
            (fh / ".codex").mkdir(parents=True)
            (fh / ".codex" / "skills").write_text("file\n", encoding="utf-8")
            cp_st = subprocess.run(
                [sys.executable, str(installer), "--target", "codex", "--home", str(fh), "--status"],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(cp_st.returncode, 1)
            self.assertIn("parent path is not a directory", cp_st.stdout)
            if os.name != "nt":
                loop_a = root / "loop_a"
                loop_b = root / "loop_b"
                loop_a.symlink_to(loop_b)
                loop_b.symlink_to(loop_a)
                cp_lp = subprocess.run(
                    [sys.executable, str(installer), "--target", "claude", "--home", str(loop_a), "--status"],
                    capture_output=True, text=True, check=False,
                )
                self.assertEqual(cp_lp.returncode, 1)
                self.assertNotIn("Traceback", cp_lp.stderr)


class TestV096AuditHardening(unittest.TestCase):
    def test_v096_c1_m1_m2_m3_m4_ref_headings_bold_anchors_captions_legends_and_ed_shorthand(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # C1: trailing whitespace, trailing inline HTML comment, and ATX closing hashes on References headings
            for ref_h in ("## References   ", "## References <!-- auto -->", "## References ##"):
                d_c1 = root / "c1_refs.md"
                d_c1.write_text(
                    f"# Study\n\n## Results\nWe analyse [2] then [1].\n\n{ref_h}\n\n1. Tumor study A.\n2. Ref B.\n",
                    encoding="utf-8",
                )
                cp_p = run_cli("preflight", "--draft", str(d_c1), "--spelling", "uk", "--json")
                self.assertEqual(cp_p.returncode, 0, f"{ref_h}: {cp_p.stdout}{cp_p.stderr}")
                self.assertLessEqual(json.loads(cp_p.stdout)["word_counts"]["main_body_words"], 10)
                cp_r = preview_fixture("renumber", "--draft", str(d_c1), "--citations")
                self.assertEqual(cp_r.returncode, 0, f"{ref_h}: {cp_r.stderr}")
                self.assertIn("We analyse [1] then [2].", d_c1.read_text(encoding="utf-8"))

            for si_h in (
                "## Supplementary References   ",
                "## Supplementary References <!-- generated -->",
                "## Supplementary References ##",
            ):
                si_c1 = root / "SI_C1.md"
                si_orig = f"# SI\n\nSI cites [1].\n\n{si_h}\n\n1. Tumor SI ref.\n"
                si_c1.write_text(si_orig, encoding="utf-8")
                d_m = root / "d_c1_main.md"
                d_m.write_text("# Main\n\n## Results\nWe analyse [2] then [1].\n\n## References\n\n1. A.\n2. B.\n", encoding="utf-8")
                cp_sp = run_cli("preflight", "--draft", str(d_m), "--supp", str(si_c1), "--spelling", "uk", "--json")
                self.assertEqual(cp_sp.returncode, 0, f"{si_h}: {cp_sp.stdout}{cp_sp.stderr}")
                cp_sr = preview_fixture("renumber", "--draft", str(d_m), "--supp", str(si_c1), "--citations", "--json")
                self.assertEqual(cp_sr.returncode, 0, f"{si_h}: {cp_sr.stdout}{cp_sr.stderr}")
                self.assertIn("SI_C1.md", json.loads(cp_sr.stdout)["citations"]["skipped_independent_bib_supplements"])
                self.assertEqual(si_c1.read_text(encoding="utf-8"), si_orig)

            # M1: bold prose callouts MUST NOT self-define missing anchors!
            d_m1 = root / "bold_prose.md"
            d_m1.write_text(
                """# Study

## Results

**Fig. 99** shows that coverage increases.
**Table 99** lists all baseline cohorts.
**Extended Data Fig. 99** confirms reproducibility.
**ED Fig. 98** shows sensitivity.
**Fig. 88–89** show replicate curves.
""",
                encoding="utf-8",
            )
            cp_m1 = run_cli("preflight", "--draft", str(d_m1), "--strict-crossrefs", "--json")
            self.assertEqual(cp_m1.returncode, 1)
            b_txt = " ".join(json.loads(cp_m1.stdout)["HARD_INVARIANTS"]["blockers"])
            for expected in ("Fig. 99", "Table 99", "Extended Data Fig. 99", "Extended Data Fig. 98", "Fig. 88", "Fig. 89"):
                self.assertIn(expected, b_txt, f"Expected broken-anchor blocker for {expected}; got: {b_txt}")

            # M2 + m1 + m2: en-dash caption starting with a number, uppercase bold range guard, indented caption, and multi-panel **a–b**,
            d_m2 = root / "en_dash_num.md"
            d_m2.write_text(
                """# Study

## Results

See Fig. 1 and Fig. 2.

**Fig. 1 – 100 genomes span five genera.** """
                + ("capword " * 20)
                + """

**a–b**, """
                + ("panelab " * 15)
                + """

**c, d**, """
                + ("panelcd " * 10)
                + """

  **Fig. 2 | Indented caption.** Short caption.
""",
                encoding="utf-8",
            )
            cp_m2 = run_cli("preflight", "--draft", str(d_m2), "--max-legend-words", "100", "--json")
            self.assertEqual(cp_m2.returncode, 0, cp_m2.stdout + cp_m2.stderr)
            res_m2 = json.loads(cp_m2.stdout)
            self.assertEqual(len(res_m2["word_counts"]["legends"]), 2)
            self.assertGreaterEqual(res_m2["word_counts"]["legends"][0]["words"], 45)
            self.assertEqual(run_cli("preflight", "--draft", str(d_m2), "--max-legend-words", "30").returncode, 1)

            # Uppercase bold range **Fig. 1 – 99A** must stay prose and trigger a missing Fig. 99 blocker
            d_m2_rng = root / "upper_bold_rng.md"
            d_m2_rng.write_text("# T\n\n## Results\n**Fig. 1 – 99A** show scaling.\n\n**Fig. 1 | Real.** Caption.\n", encoding="utf-8")
            cp_m2_rng = run_cli("preflight", "--draft", str(d_m2_rng), "--strict-crossrefs", "--json")
            self.assertEqual(cp_m2_rng.returncode, 1)
            self.assertTrue(any("Fig. 99" in b for b in json.loads(cp_m2_rng.stdout)["HARD_INVARIANTS"]["blockers"]))

            # m4c: backticked `$$` inside an unclosed comment on closing $$ line still flags Unclosed HTML comment!
            d_m4c = root / "math_bt_cmt.md"
            d_m4c.write_text("# T\n\n## Results\n$$\na = 1\n$$ <!-- `$$` forgot to close\nFig. 99\n", encoding="utf-8")
            cp_m4c = run_cli("preflight", "--draft", str(d_m4c), "--json")
            self.assertEqual(cp_m4c.returncode, 1)
            self.assertTrue(any("Unclosed HTML comment" in b for b in json.loads(cp_m4c.stdout)["HARD_INVARIANTS"]["blockers"]))

            # M3: heading-style legends (### Fig. 1 | ..., ### Extended Data Fig. 1 | ...) extracted without double-counting images/bold/placeholders
            d_m3 = root / "heading_legends.md"
            d_m3.write_text(
                """# Study

## Results

See Fig. 1, Fig. 2, Fig. 3, and Extended Data Fig. 1.

## Figure Legends

### Fig. 1 | Main heading legend

"""
                + ("mainleg " * 35)
                + """

**a–b**, """
                + ("subpan " * 10)
                + """

### Fig. 2 | Heading above image and bold caption

![Fig. 2](fig2.png)
**Fig. 2 | Bold owner.** Ten words inside bold caption right over here now.

### Fig. 3 | Heading above placeholder

<!-- FIGURE-PLACEHOLDER: Fig. 3 | status: pending-render -->
**Fig. 3 | Placeholder owner.**
- **Draft legend:** Short placeholder legend.
<!-- /FIGURE-PLACEHOLDER -->

## Extended Data Figures

### Extended Data Fig. 1 | ED heading legend

"""
                + ("edleg " * 35)
                + "\n",
                encoding="utf-8",
            )
            cp_m3 = run_cli("preflight", "--draft", str(d_m3), "--json")
            self.assertEqual(cp_m3.returncode, 0, cp_m3.stdout + cp_m3.stderr)
            wc_m3 = json.loads(cp_m3.stdout)["word_counts"]
            self.assertEqual(len(wc_m3["legends"]), 3, wc_m3["legends"])
            self.assertEqual(wc_m3["legends"][0]["source"], "heading")
            self.assertGreaterEqual(wc_m3["legends"][0]["words"], 45)
            self.assertEqual(len(wc_m3["ed_legends"]), 1, wc_m3["ed_legends"])
            self.assertEqual(wc_m3["ed_legends"][0]["source"], "heading")
            self.assertGreaterEqual(wc_m3["ed_legends"][0]["words"], 35)
            self.assertEqual(run_cli("preflight", "--draft", str(d_m3), "--max-legend-words", "30").returncode, 1)
            self.assertEqual(run_cli("preflight", "--draft", str(d_m3), "--max-ed-legend-words", "30").returncode, 1)

            # M4: ED Fig. / ED Figs. / ED Table shorthand in preflight + conflict normalization in inventory
            d_m4 = root / "ed_shorthand.md"
            d_m4.write_text(
                """# Study

## Results

See ED Fig. 6, ED Figs. 6–7, ED Table 1, and Fig. 1 (2nd ed Fig. 1).

**Fig. 1 | Main.** Caption.
**Extended Data Fig. 6 | ED6.** Caption.
**ED Fig. 7 | ED7.** Caption.
**Extended Data Table 1 | EDT1.** Caption.
""",
                encoding="utf-8",
            )
            cp_m4 = run_cli("preflight", "--draft", str(d_m4), "--json")
            self.assertEqual(cp_m4.returncode, 0, cp_m4.stdout + cp_m4.stderr)

            rdir = root / "ed_reports"
            rdir.mkdir()
            sha_m4 = hashlib.sha256(d_m4.read_bytes()).hexdigest()
            (rdir / "05_figures.md").write_text(
                f"---\nskill: ms-figures\ngenerated_at: \"2026-12-09T06:20:00Z\"\nmanuscript_files:\n  - ed_shorthand.md\n"
                f"manuscript_sha256:\n  ed_shorthand.md: \"{sha_m4}\"\ntarget_venue: \"Nature\"\nself_review_status: PASSED\n"
                f"recommendation_count: 1\n---\n\n### [FIG-01] Clarify ED Fig. 6\n- **Priority:** MEDIUM\n- **Category:** `legend_fix`\n"
                f"- **Target:** `ed_shorthand.md :: ED Fig. 6`\n- **Status:** `proposed`\n- **Depends On:** `none`\n"
                f"- **Potential Conflicts:** `none`\n- **Evidence & Rationale:** Ev.\n- **Action:** Fix.\n- **Self-Review Check:** `VERIFIED` — ok.\n\n"
                f"## Self-Review Audit Log\n- Checked 1.\n",
                encoding="utf-8",
            )
            (rdir / "08_consistency_audit.md").write_text(
                f"---\nskill: ms-consistency\ngenerated_at: \"2026-12-09T06:20:00Z\"\nmanuscript_files:\n  - ed_shorthand.md\n"
                f"manuscript_sha256:\n  ed_shorthand.md: \"{sha_m4}\"\ntarget_venue: \"Nature\"\nself_review_status: PASSED\n"
                f"recommendation_count: 1\n---\n\n### [CON-01] Check Extended Data Fig. 6\n- **Priority:** HIGH\n- **Category:** `legend_fix`\n"
                f"- **Target:** `ed_shorthand.md :: Extended Data Fig. 6`\n- **Status:** `proposed`\n- **Depends On:** `none`\n"
                f"- **Potential Conflicts:** `none`\n- **Evidence & Rationale:** Ev.\n- **Action:** Fix.\n- **Self-Review Check:** `VERIFIED` — ok.\n\n"
                f"## Self-Review Audit Log\n- Checked 1.\n",
                encoding="utf-8",
            )
            cp_inv = run_cli("inventory", "--reports-dir", str(rdir), "--strict", "--json")
            self.assertEqual(cp_inv.returncode, 0, cp_inv.stdout + cp_inv.stderr)
            inv_j = json.loads(cp_inv.stdout)
            self.assertTrue(any(c["target_key"] == "extended data fig 6" for c in inv_j["conflicts"]), inv_j["conflicts"])

    def test_v096_c2_m5_m3_m4_m5_snapshot_restore_parse_report_compare_runs_yaml_refs_and_docs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text("# T\n\n## Results\nCite [2] then [1].\n", encoding="utf-8")
            sha = hashlib.sha256(draft.read_bytes()).hexdigest()

            # C2 + m4a: snapshot rejects empty --out / --files, refuses non-empty non-snapshot dir even with --overwrite, and catches invalid paths cleanly
            self.assertEqual(run_cli("snapshot", "--files", str(draft), "--out", "").returncode, 1)
            self.assertEqual(run_cli("snapshot", "--files", str(draft), "--out", "   ").returncode, 1)
            self.assertEqual(run_cli("snapshot", "--files", "", "--out", str(root / "bk_empty")).returncode, 1)
            self.assertEqual(run_cli("restore", "--backup", "").returncode, 1)

            user_dir = root / "user_project"
            precious_dir = user_dir / "files"
            precious_dir.mkdir(parents=True)
            precious = precious_dir / "precious.csv"
            precious.write_text("a,b\n1,2\n", encoding="utf-8")
            if os.name != "nt":
                os.chmod(user_dir, 0o755)
            cp_ov = run_cli("snapshot", "--files", str(draft), "--out", str(user_dir), "--overwrite")
            self.assertEqual(cp_ov.returncode, 1)
            self.assertIn("without manifest.json", cp_ov.stderr)
            self.assertTrue(precious.is_file(), "snapshot --overwrite MUST NEVER delete files/ in a non-snapshot directory!")
            if os.name != "nt":
                self.assertEqual(user_dir.stat().st_mode & 0o777, 0o755, "snapshot MUST NOT chmod a rejected user directory!")

            reg_parent = root / "regular_file"
            reg_parent.write_text("not a dir\n", encoding="utf-8")
            cp_bad_sub = run_cli("snapshot", "--files", str(draft), "--out", str(reg_parent / "sub"))
            self.assertEqual(cp_bad_sub.returncode, 1)
            self.assertNotIn("Traceback", cp_bad_sub.stderr)

            # m4b: compare-runs catches symlink loops cleanly with zero Traceback
            if os.name != "nt":
                la = root / "cmp_loop_a"
                lb = root / "cmp_loop_b"
                la.symlink_to(lb)
                lb.symlink_to(la)
                cp_lp1 = run_cli("compare-runs", "--run", str(la))
                self.assertEqual(cp_lp1.returncode, 1)
                self.assertNotIn("Traceback", cp_lp1.stderr)
                cp_lp2 = run_cli("compare-runs", "--reports-root", str(la))
                self.assertEqual(cp_lp2.returncode, 1)
                self.assertNotIn("Traceback", cp_lp2.stderr)

            # M5: parse_report strips inline HTML comments on card fields AND fails closed on unclosed HTML comments!
            rep_ok = root / "04_analysis_audit.md"
            rep_ok.write_text(
                f"---\nskill: ms-scrutinize\ngenerated_at: \"2026-12-09T06:25:00Z\"\nmanuscript_files:\n  - draft.md\n"
                f"manuscript_sha256:\n  draft.md: \"{sha}\"\ntarget_venue: \"Nature\"\nself_review_status: PASSED\n"
                f"recommendation_count: 1\n---\n\n### [SCR-01] Inline comment card <!-- ok -->\n"
                f"- **Priority:** HIGH <!-- triaged -->\n- **Category:** `statistical_flaw`\n"
                f"- **Target:** `draft.md :: Results`\n- **Status:** `proposed` <!-- human: review -->\n"
                f"- **Depends On:** `none`\n- **Potential Conflicts:** `none`\n"
                f"- **Evidence & Rationale:** Ev.\n- **Action:** Fix.\n- **Self-Review Check:** `VERIFIED` — ok.\n\n"
                f"## Self-Review Audit Log\n- Checked 1.\n",
                encoding="utf-8",
            )
            cp_rok = run_cli("validate", str(rep_ok), "--json")
            self.assertEqual(cp_rok.returncode, 0, cp_rok.stdout + cp_rok.stderr)
            self.assertEqual(len(json.loads(cp_rok.stdout)["cards"]), 1)

            rep_unc = root / "04_unclosed_audit.md"
            rep_unc.write_text(
                f"---\nskill: ms-scrutinize\ngenerated_at: \"2026-12-09T06:25:00Z\"\nmanuscript_files:\n  - draft.md\n"
                f"manuscript_sha256:\n  draft.md: \"{sha}\"\ntarget_venue: \"Nature\"\nself_review_status: PASSED\n"
                f"recommendation_count: 0\n---\n\n<!-- forgot to close\n### [SCR-01] Swallowed card\n\n## Self-Review Audit Log\n- Checked 0.\n",
                encoding="utf-8",
            )
            cp_runc = run_cli("validate", str(rep_unc), "--json")
            self.assertEqual(cp_runc.returncode, 1)
            self.assertTrue(any("Unclosed HTML comment" in e for e in json.loads(cp_runc.stdout)["errors"]))

            # m3: external REFERENCES.md with YAML frontmatter containing a numbered line in a block scalar
            refs_yaml = root / "REFERENCES.md"
            refs_yaml.write_text(
                "---\ntitle: Bibliography\nnotes: |\n  1. Not a reference entry.\n---\n\n1. First Reference.\n2. Second Reference.\n",
                encoding="utf-8",
            )
            cp_ry = preview_fixture("renumber", "--draft", str(draft), "--refs", str(refs_yaml), "--citations")
            self.assertEqual(cp_ry.returncode, 0, cp_ry.stderr)
            ry_out = refs_yaml.read_text(encoding="utf-8")
            self.assertIn("  1. Not a reference entry.", ry_out)
            self.assertLess(ry_out.index("1. Second Reference."), ry_out.index("2. First Reference."))

            # m5: ms-structure Step 1 lists COVER_LETTER.md
            ms_str = (PLUGIN_ROOT / "skills" / "ms-structure" / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("COVER_LETTER.md", ms_str)

    def test_v096_real_world_multi_journal_fixture_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            supp = root / "SUPPLEMENTARY.md"
            refs = root / "REFERENCES.md"
            draft.write_text(
                """---
title: "Multi-Journal Smoke Fixture"
---

# Abstract
Ten simple words inside the abstract of this benchmark paper.

## Results
We analysed phage specificity across cohorts (**Fig. 1–2**; ED Fig. 1; ED Table 1; Supplemental Figure S1; S1 and S2 Figs) [2] and compared baselines [1].

## Discussion
Five words in the discussion.

## Methods
"""
                + ("methodword " * 30)
                + """

## Figure Legends

### Fig. 1 | Main architecture

Overview of the model architecture across twenty simple legend words right here.

**a–b**, Training and validation curves.

**Fig. 2 – 100 phage genomes evaluated.** Distribution of host range across clades.

## Extended Data

### Extended Data Fig. 1 | Cohort sensitivity

Sensitivity analysis across held-out bacterial lineages.

**Extended Data Table 1 | Benchmark summary.** Metrics per dataset.
""",
                encoding="utf-8",
            )
            supp.write_text(
                """# Supplementary Information

**Supplemental Figure S1 | Calibration.** Calibration curve (see also ED Fig. 1 and [1]).

**S2 Fig | Ablation.** Ablation summary.

## Supplementary References   

1. Tumor characterization study. Nature (2025).
""",
                encoding="utf-8",
            )
            refs.write_text("1. Alpha et al. (2024).\n2. Beta et al. (2025).\n", encoding="utf-8")

            cp_pf = run_cli(
                "preflight",
                "--draft", str(draft),
                "--supp", str(supp),
                "--refs", str(refs),
                "--spelling", "uk",
                "--max-abstract-words", "20",
                "--max-main-words", "50",
                "--max-legend-words", "50",
                "--max-ed-legend-words", "50",
                "--json",
            )
            self.assertEqual(cp_pf.returncode, 0, cp_pf.stdout + cp_pf.stderr)
            pj = json.loads(cp_pf.stdout)
            self.assertTrue(pj["HARD_INVARIANTS"]["passed"], pj["HARD_INVARIANTS"]["blockers"])
            self.assertEqual(len(pj["word_counts"]["legends"]), 2)
            self.assertEqual(len(pj["word_counts"]["ed_legends"]), 1)

            cp_rn = run_cli(
                "renumber", "--draft", str(draft), "--supp", str(supp), "--refs", str(refs), "--citations", "--dry-run", "--json"
            )
            self.assertEqual(cp_rn.returncode, 0, cp_rn.stdout + cp_rn.stderr)
            rj = json.loads(cp_rn.stdout)
            self.assertEqual(rj["citations"]["mapping"], {"2": 1, "1": 2})
            self.assertIn("SUPPLEMENTARY.md", rj["citations"]["skipped_independent_bib_supplements"])

            rdir = root / "manuscript_reports" / "2026-12-09_063000_antigravity_gemini"
            rdir.mkdir(parents=True)
            rep = rdir / "04_analysis_audit.md"
            rep.write_text(
                f"---\nskill: ms-scrutinize\ngenerated_at: \"2026-12-09T06:30:00Z\"\nmanuscript_files:\n  - draft.md\n  - SUPPLEMENTARY.md\n"
                f"manuscript_sha256:\n  draft.md: \"{hashlib.sha256(draft.read_bytes()).hexdigest()}\"\n"
                f"  SUPPLEMENTARY.md: \"{hashlib.sha256(supp.read_bytes()).hexdigest()}\"\n"
                f"target_venue: \"Nature\"\nself_review_status: PASSED\nrecommendation_count: 1\n---\n\n"
                f"### [SCR-01] Verify ED Fig. 1 stratification\n- **Priority:** HIGH <!-- review -->\n- **Category:** `verification_experiment`\n"
                f"- **Target:** `draft.md :: ED Fig. 1`\n- **Status:** `proposed` <!-- open -->\n- **Depends On:** `none`\n"
                f"- **Potential Conflicts:** `none`\n- **Evidence & Rationale:** Ev.\n- **Action:** Run check.\n"
                f"- **Self-Review Check:** `VERIFIED` — ok.\n\n## Self-Review Audit Log\n- Checked 1.\n",
                encoding="utf-8",
            )
            self.assertEqual(run_cli("validate", str(rep)).returncode, 0)
            self.assertEqual(
                run_cli("inventory", "--reports-dir", str(rdir), "--manuscript", str(draft), "--manuscript", str(supp), "--strict").returncode,
                0,
            )


class TestV097AuditHardening(unittest.TestCase):
    def test_v097_c1_c2_m5_thousands_leading_zero_year_ranges_and_s_prefixed_supp_refs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # C1 + m5: thousands-formatted [41,198], [3,805], [1,024], [2,005], leading-zero [01], and year range [2020–2025]
            draft = root / "draft.md"
            refs = root / "REFERENCES.md"
            refs_lines = [f"{i}. Reference number {i}." for i in range(1, 31)]
            refs.write_text("\n".join(refs_lines) + "\n", encoding="utf-8")
            draft.write_text(
                "# Study\n\n## Results\n"
                "Stratified into `<200 aa` [41,198] and `≥200 aa` [3,805], with batch [01], sizes [1,024] and [2,005], "
                "spanning [2020–2025]. Real citations appear as [2] and then [1].\n",
                encoding="utf-8",
            )
            cp_pf = run_cli("preflight", "--draft", str(draft), "--refs", str(refs), "--json")
            self.assertEqual(cp_pf.returncode, 0, cp_pf.stdout + cp_pf.stderr)
            self.assertTrue(json.loads(cp_pf.stdout)["HARD_INVARIANTS"]["passed"])

            bk = root / "bk_c1"
            self.assertEqual(run_cli("snapshot", "--files", str(draft), str(refs), "--out", str(bk)).returncode, 0)

            # renumber must remap [2]->[1], [1]->[2] WITHOUT corrupting any non-citation bracketed numbers!
            cp_ren = preview_fixture("renumber", "--draft", str(draft), "--refs", str(refs), "--citations")
            self.assertEqual(cp_ren.returncode, 0, cp_ren.stderr)
            out_d = draft.read_text(encoding="utf-8")
            for literal in ("[41,198]", "[3,805]", "[01]", "[1,024]", "[2,005]", "[2020–2025]"):
                self.assertIn(literal, out_d)
            self.assertIn("Real citations appear as [1] and then [2].", out_d)

            # audit-diff --strict-no-numeric-change passes after pure citation renumber, then FAILS if [1,024] mutates!
            self.assertEqual(
                run_cli("audit-diff", "--before", str(bk), "--draft", str(draft), "--refs", str(refs), "--strict-no-numeric-change").returncode,
                0,
            )
            draft.write_text(out_d.replace("[1,024]", "[9,005]"), encoding="utf-8")
            cp_ad_fail = run_cli("audit-diff", "--before", str(bk), "--draft", str(draft), "--refs", str(refs), "--strict-no-numeric-change", "--json")
            self.assertEqual(cp_ad_fail.returncode, 1)
            ad_j = json.loads(cp_ad_fail.stdout)
            self.assertFalse(ad_j["passed"])
            self.assertIn("1024", ad_j["numeric_diff"]["unaccounted_dropped_tokens"])

            # C2: Supplement with [S1]-[S2]-only ## Supplementary References alongside main-text numeric [1]-[2] citations
            d2 = root / "d_c2.md"
            r2 = root / "REFS_C2.md"
            s2 = root / "SI_C2.md"
            d2.write_text("# Main\n\n## Results\nMain cites [2] then [1].\n", encoding="utf-8")
            r2.write_text("1. Alpha (2024).\n2. Beta (2025).\n", encoding="utf-8")
            s2.write_text(
                "# Supplementary Information\n\nProse cites main [2] and [1] plus [S1].\n\n"
                "## Supplementary References\n\n- **[S1]** Archaeal study A.\n- **[S2]** Archaeal study B.\n",
                encoding="utf-8",
            )
            # Broken main-text citation [99] in s2 MUST be caught by preflight!
            s2_bad = root / "SI_C2_BAD.md"
            s2_bad.write_text(s2.read_text(encoding="utf-8").replace("[1]", "[99]"), encoding="utf-8")
            cp_c2_bad = run_cli("preflight", "--draft", str(d2), "--supp", str(s2_bad), "--refs", str(r2), "--json")
            self.assertEqual(cp_c2_bad.returncode, 1)
            self.assertTrue(any("99" in b for b in json.loads(cp_c2_bad.stdout)["HARD_INVARIANTS"]["blockers"]))

            # Valid s2 passes preflight AND renumber updates [2]->[1], [1]->[2] in s2 while keeping [S1]-[S2] intact!
            self.assertEqual(run_cli("preflight", "--draft", str(d2), "--supp", str(s2), "--refs", str(r2)).returncode, 0)
            cp_c2_ren = preview_fixture("renumber", "--draft", str(d2), "--supp", str(s2), "--refs", str(r2), "--citations", "--json")
            self.assertEqual(cp_c2_ren.returncode, 0, cp_c2_ren.stdout + cp_c2_ren.stderr)
            rj = json.loads(cp_c2_ren.stdout)
            self.assertIn("SI_C2.md", rj["citations"]["updated_supplements"])
            self.assertNotIn("SI_C2.md", rj["citations"]["skipped_independent_bib_supplements"])
            s2_after = s2.read_text(encoding="utf-8")
            self.assertIn("Prose cites main [1] and [2] plus [S1].", s2_after)
            self.assertIn("- **[S1]** Archaeal study A.", s2_after)

            # C2 fail-closed: Supplement with unparseable ## Supplementary References citing numeric [1] MUST abort renumber with ZERO writes!
            d3 = root / "d_c2_unp.md"
            d3_orig = "# Main\n\n## Results\nMain cites [2] then [1].\n"
            d3.write_text(d3_orig, encoding="utf-8")
            r3 = root / "REFS_C2_UNP.md"
            r3_orig = "1. Alpha.\n2. Beta.\n"
            r3.write_text(r3_orig, encoding="utf-8")
            s3 = root / "SI_UNPARSED.md"
            s3_orig = "# SI\n\nProse cites [1].\n\n## Supplementary References\n\n1) Nonstandard ref.\n"
            s3.write_text(s3_orig, encoding="utf-8")
            cp_unp_ren = preview_fixture("renumber", "--draft", str(d3), "--supp", str(s3), "--refs", str(r3), "--citations")
            self.assertEqual(cp_unp_ren.returncode, 1)
            self.assertEqual(d3.read_text(encoding="utf-8"), d3_orig)
            self.assertEqual(r3.read_text(encoding="utf-8"), r3_orig)
            self.assertEqual(s3.read_text(encoding="utf-8"), s3_orig)

    def test_v097_c3_c4_m1_m4_m7_foreign_manifest_corrupt_manifest_symlink_loops_ed_case_dup_paths_and_install_flags(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text("# T\n\n## Results\nBody.\n", encoding="utf-8")
            sha = hashlib.sha256(draft.read_bytes()).hexdigest()

            # C3: foreign manifest.json (e.g. Chrome extension) MUST be refused even with --overwrite!
            ext_dir = root / "chrome_ext"
            (ext_dir / "files").mkdir(parents=True)
            imp_js = ext_dir / "files" / "important.js"
            imp_js.write_text("console.log('keep');\n", encoding="utf-8")
            (ext_dir / "manifest.json").write_text(json.dumps({"manifest_version": 3, "name": "my-ext"}), encoding="utf-8")
            if os.name != "nt":
                os.chmod(ext_dir, 0o755)
            cp_c3 = run_cli("snapshot", "--files", str(draft), "--out", str(ext_dir), "--overwrite")
            self.assertEqual(cp_c3.returncode, 1)
            self.assertIn("non-snapshot or corrupt manifest.json", cp_c3.stderr)
            self.assertTrue(imp_js.is_file())
            if os.name != "nt":
                self.assertEqual(ext_dir.stat().st_mode & 0o777, 0o755)

            # C4: malformed/schema-invalid manifest.json on restore & audit-diff, empty --before "", and symlink loops on 6 subcommands
            for bad_name, bad_payload in (("bad_json", "{not json"), ("bad_schema", '{"wrong": 1}')):
                bd = root / bad_name
                bd.mkdir()
                (bd / "manifest.json").write_text(bad_payload, encoding="utf-8")
                cp_r = run_cli("restore", "--backup", str(bd))
                self.assertEqual(cp_r.returncode, 1)
                self.assertNotIn("Traceback", cp_r.stderr)
                self.assertNotIn("Write-lock", cp_r.stderr)
                cp_a = run_cli("audit-diff", "--before", str(bd), "--draft", str(draft))
                self.assertEqual(cp_a.returncode, 1)
                self.assertNotIn("Traceback", cp_a.stderr)
            cp_empty_before = run_cli("audit-diff", "--before", "", "--draft", str(draft))
            self.assertEqual(cp_empty_before.returncode, 1)
            self.assertNotIn("Traceback", cp_empty_before.stderr)

            if os.name != "nt":
                la = root / "loop97_a"
                lb = root / "loop97_b"
                la.symlink_to(lb)
                lb.symlink_to(la)
                for argv in (
                    ("preflight", "--draft", str(la)),
                    ("audit-diff", "--before", str(la)),
                    ("renumber", "--draft", str(la), "--citations"),
                    ("hash", str(la)),
                    ("validate", str(la)),
                    ("archive-round", "--reports-dir", str(la)),
                ):
                    cp_lp = run_cli(*argv)
                    self.assertEqual(cp_lp.returncode, 1, argv)
                    self.assertNotIn("Traceback", cp_lp.stderr, argv)

            # m1 (case-sensitive ED in _normalize_target_key) + m4 (duplicate paths in hash & inventory --manuscript)
            cp_hdup = run_cli("hash", str(draft), str(draft), "--json")
            self.assertEqual(cp_hdup.returncode, 0, cp_hdup.stderr)
            self.assertEqual(json.loads(cp_hdup.stdout)["manuscript_files"], ["draft.md"])

            rdir = root / "reports_m1_m4"
            rdir.mkdir()
            (rdir / "05_figures.md").write_text(
                f"---\nskill: ms-figures\ngenerated_at: \"2026-12-09T06:40:00Z\"\nmanuscript_files:\n  - draft.md\n"
                f"manuscript_sha256:\n  draft.md: \"{sha}\"\ntarget_venue: \"Nature\"\nself_review_status: PASSED\n"
                f"recommendation_count: 1\n---\n\n### [FIG-01] Check 2nd ed Fig. 1\n- **Priority:** MEDIUM\n- **Category:** `legend_fix`\n"
                f"- **Target:** `draft.md :: 2nd ed Fig. 1`\n- **Status:** `proposed`\n- **Depends On:** `none`\n"
                f"- **Potential Conflicts:** `none`\n- **Evidence & Rationale:** Ev.\n- **Action:** Fix.\n- **Self-Review Check:** `VERIFIED` — ok.\n\n"
                f"## Self-Review Audit Log\n- Checked 1.\n",
                encoding="utf-8",
            )
            (rdir / "08_consistency_audit.md").write_text(
                f"---\nskill: ms-consistency\ngenerated_at: \"2026-12-09T06:40:00Z\"\nmanuscript_files:\n  - draft.md\n"
                f"manuscript_sha256:\n  draft.md: \"{sha}\"\ntarget_venue: \"Nature\"\nself_review_status: PASSED\n"
                f"recommendation_count: 1\n---\n\n### [CON-01] Check Extended Data Fig. 1\n- **Priority:** HIGH\n- **Category:** `legend_fix`\n"
                f"- **Target:** `draft.md :: Extended Data Fig. 1`\n- **Status:** `proposed`\n- **Depends On:** `none`\n"
                f"- **Potential Conflicts:** `none`\n- **Evidence & Rationale:** Ev.\n- **Action:** Fix.\n- **Self-Review Check:** `VERIFIED` — ok.\n\n"
                f"## Self-Review Audit Log\n- Checked 1.\n",
                encoding="utf-8",
            )
            cp_inv = run_cli(
                "inventory", "--reports-dir", str(rdir), "--manuscript", str(draft), "--manuscript", str(draft), "--strict", "--json"
            )
            self.assertEqual(cp_inv.returncode, 0, cp_inv.stdout + cp_inv.stderr)
            inv_j = json.loads(cp_inv.stdout)
            self.assertEqual(inv_j["stale_reports"], [], "Duplicate --manuscript must NOT falsely mark fresh report stale!")
            self.assertEqual(inv_j["conflicts"], [], "'2nd ed Fig. 1' must NOT collide with 'Extended Data Fig. 1'!")

            # m7: programmatic install.py CLI-flag parity check against README.md
            cp_help = subprocess.run(
                [sys.executable, str(PLUGIN_ROOT / "shared" / "scripts" / "install.py"), "--help"],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(cp_help.returncode, 0)
            inst_flags = set(re.findall(r"--[a-z][a-z0-9-]*", cp_help.stdout))
            readme_txt = (PLUGIN_ROOT / "README.md").read_text(encoding="utf-8")
            for m in re.finditer(r"install\.py((?:[^\n`]|\\\n)*)", readme_txt):
                for flag in re.findall(r"--[a-z][a-z0-9-]*", m.group(1)):
                    self.assertIn(flag, inst_flags, f"README.md documents unknown install.py flag '{flag}'")

    def test_v097_m1_m2_m3_m4_m5_m6_m2_m3_m6_ed_placeholder_inline_headings_dash_guards_preamble_backmatter_bullets_and_math_tables(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # M1: <!-- FIGURE-PLACEHOLDER: ED Fig. 1 --> defines anchor and panels even without a bold title line
            d_m1 = root / "ed_ph.md"
            d_m1.write_text(
                "# Study\n\n## Results\nSee ED Fig. 1a.\n\n"
                "<!-- FIGURE-PLACEHOLDER: ED Fig. 1 | status: pending-render -->\n"
                "- **Panel a:** Scatter plot.\n"
                "- **Draft legend:** Short ED legend.\n"
                "<!-- /FIGURE-PLACEHOLDER -->\n",
                encoding="utf-8",
            )
            self.assertEqual(run_cli("preflight", "--draft", str(d_m1)).returncode, 0)
            d_m1_bad = root / "ed_ph_bad.md"
            d_m1_bad.write_text(d_m1.read_text(encoding="utf-8").replace("ED Fig. 1a", "ED Fig. 1z"), encoding="utf-8")
            cp_m1_bad = run_cli("preflight", "--draft", str(d_m1_bad), "--strict-crossrefs", "--json")
            self.assertEqual(cp_m1_bad.returncode, 1)
            self.assertTrue(any("panel" in b.lower() for b in json.loads(cp_m1_bad.stdout)["HARD_INVARIANTS"]["blockers"]))

            # M2 + m2: inline ### Fig. 1 inside Results, ### ED Fig. 1 ###, H2 ## Fig. 2, and caption before code fence
            d_m2 = root / "inline_headings.md"
            d_m2.write_text(
                "# Study\n\n## Results\nTen simple words inside the main results body right here. See Fig. 1, Fig. 2, Fig. 3, and ED Fig. 1.\n\n"
                "### Fig. 1 | Inline heading legend\n\n"
                + ("legone " * 40)
                + "\n\n**a, b, and c**, "
                + ("panabc " * 10)
                + "\n\n**(d)** "
                + ("pand " * 10)
                + "\n\n### ED Fig. 1 ###\n\n"
                + ("edleg " * 35)
                + "\n\n## Fig. 2 | Top-level H2 legend\n\n"
                + ("legtwo " * 35)
                + "\n\n## Discussion\nFive words in the discussion.\n\n"
                "**Fig. 3 | Short caption.** Five legend words here.\n"
                "```python\nx = 1\n```\n"
                "Five post-fence prose words.\n",
                encoding="utf-8",
            )
            cp_m2 = run_cli("preflight", "--draft", str(d_m2), "--max-main-words", "40", "--json")
            self.assertEqual(cp_m2.returncode, 0, cp_m2.stdout + cp_m2.stderr)
            wc_m2 = json.loads(cp_m2.stdout)["word_counts"]
            self.assertLessEqual(wc_m2["main_body_words"], 40, f"Inline/H2 heading legends double-counted: {wc_m2}")
            self.assertEqual(len(wc_m2["legends"]), 3)
            self.assertEqual(len(wc_m2["ed_legends"]), 1)
            self.assertGreaterEqual(wc_m2["legends"][0]["words"], 60)  # m3: includes **a, b, and c** and **(d)**
            self.assertLess(wc_m2["legends"][2]["words"], 12, "Caption before fence must NOT absorb post-fence prose!")

            # M3: en-dash hyphenated/comma-thousands titles & prose range right-endpoint guards
            d_m3 = root / "dash_guards.md"
            d_m3.write_text(
                "# Study\n\n## Results\n"
                "See Fig. 1 – 10.5% higher AUROC, Fig. 2 – 10,000 genomes, Fig. 3 – 12-month survival, and Table 1 – 50% of cohorts.\n\n"
                "**Fig. 1 – 12-month survival across cohorts.** Clean legend one.\n"
                "**Fig. 2 – 10,000 phage genomes evaluated.** Clean legend two.\n"
                "**Fig. 3 – 2-fold increase in recall.** Clean legend three.\n"
                "**Table 1 | Summary.** Clean table.\n",
                encoding="utf-8",
            )
            cp_m3 = run_cli("preflight", "--draft", str(d_m3), "--json")
            self.assertEqual(cp_m3.returncode, 0, cp_m3.stdout + cp_m3.stderr)
            self.assertEqual(len(json.loads(cp_m3.stdout)["word_counts"]["legends"]), 3)

            # M4: standalone **Fig. 1**, heading+image+plain caption, and paired parenthetical dashes on missing anchors
            d_m4 = root / "m4_cases.md"
            d_m4.write_text(
                "# Study\n\n## Results\nSee Fig. 1 and Fig. 2.\n\n"
                "**Fig. 1**\n\n"
                + ("standword " * 35)
                + "\n\n### Fig. 2 | Image then plain caption\n\n![Fig. 2](fig2.png)\n\n"
                + ("plaincap " * 35)
                + "\n",
                encoding="utf-8",
            )
            cp_m4 = run_cli("preflight", "--draft", str(d_m4), "--json")
            self.assertEqual(cp_m4.returncode, 0, cp_m4.stdout + cp_m4.stderr)
            m4_legs = json.loads(cp_m4.stdout)["word_counts"]["legends"]
            self.assertEqual(len(m4_legs), 2, m4_legs)
            self.assertGreaterEqual(m4_legs[0]["words"], 35)
            self.assertGreaterEqual(m4_legs[1]["words"], 35)
            self.assertEqual(run_cli("preflight", "--draft", str(d_m4), "--max-legend-words", "25").returncode, 1)

            d_m4_dash = root / "m4_paired_dash.md"
            d_m4_dash.write_text(
                "# Study\n\n## Results\n"
                "**Fig. 99** – as noted in previous work – remains missing.\n"
                "**Fig. 98** — an unreferenced placeholder — is missing.\n",
                encoding="utf-8",
            )
            cp_m4d = run_cli("preflight", "--draft", str(d_m4_dash), "--strict-crossrefs", "--json")
            self.assertEqual(cp_m4d.returncode, 1)
            b_m4d = " ".join(json.loads(cp_m4d.stdout)["HARD_INVARIANTS"]["blockers"])
            self.assertIn("Fig. 99", b_m4d)
            self.assertIn("Fig. 98", b_m4d)

            # M5: unheaded multi-paragraph preamble (with period-ended affiliation) before ## Introduction
            d_m5 = root / "m5_preamble.md"
            d_m5.write_text(
                "# Phage Atlas\n\nDepartment of Computational Biology, Example University.\n\n"
                + ("absword " * 40)
                + "\n\n## Introduction\nFive words in the introduction.\n\n## Results\nFive words in the results.\n",
                encoding="utf-8",
            )
            cp_m5 = run_cli("preflight", "--draft", str(d_m5), "--json")
            self.assertEqual(cp_m5.returncode, 0, cp_m5.stdout + cp_m5.stderr)
            self.assertEqual(json.loads(cp_m5.stdout)["word_counts"]["abstract_words"], 40)
            self.assertEqual(run_cli("preflight", "--draft", str(d_m5), "--max-abstract-words", "25").returncode, 1)

            # M6 (backmatter headings + bullet-list legends inside Figure Legends/Supplementary Figures, NOT TOC) + m6 (pipes in $$ math)
            d_m6 = root / "m6_backmatter_bullets.md"
            s_m6 = root / "SI_M6.md"
            d_m6.write_text(
                "# Study\n\n## Results\nTen simple words in the main results body right here (Fig. 1; Supplementary Fig. S1).\n\n"
                "$$\n|A| = |B|\n|---|\n|C|D|\n$$\n\n"
                "## Code & Data Availability\n" + ("avail " * 30) + "\n\n"
                "## Resource availability\n" + ("resav " * 30) + "\n\n"
                "## Key resources table\n" + ("krt " * 30) + "\n\n"
                "## Declaration of interests\n" + ("decl " * 30) + "\n\n"
                "## Lead contact\n" + ("lead " * 30) + "\n\n"
                "## Methods\n" + ("meth " * 30) + "\n\n"
                "## Figure Legends\n"
                "- **Figure 1 | Bullet main legend.** Twenty words in bullet legend.\n",
                encoding="utf-8",
            )
            s_m6.write_text(
                "# Supplementary Information\n\n"
                "## Supplementary Figures\n"
                "- **Supplementary Figure S1 | Bullet SI figure.** Calibration curve.\n",
                encoding="utf-8",
            )
            cp_m6 = run_cli("preflight", "--draft", str(d_m6), "--supp", str(s_m6), "--max-main-words", "20", "--json")
            self.assertEqual(cp_m6.returncode, 0, cp_m6.stdout + cp_m6.stderr)
            res_m6 = json.loads(cp_m6.stdout)
            self.assertLessEqual(res_m6["word_counts"]["main_body_words"], 20)
            self.assertEqual(len(res_m6["word_counts"]["legends"]), 1)

            # Verify TOC bullet - **Supplementary Table 99:** did NOT self-define Supplementary Table 99!
            s_m6_toc = root / "SI_M6_TOC.md"
            s_m6_toc.write_text(
                "# Supplementary Information\n\n### Contents\n- **Supplementary Table 99:** External TOC entry only.\n\n"
                "## Supplementary Figures\n"
                "- **Supplementary Figure S1 | Bullet SI figure.** Calibration curve.\n",
                encoding="utf-8",
            )
            d_m6_toc = root / "m6_toc_check.md"
            d_m6_toc.write_text(d_m6.read_text(encoding="utf-8").replace("Supplementary Fig. S1", "Supplementary Table 99"), encoding="utf-8")
            cp_toc = run_cli("preflight", "--draft", str(d_m6_toc), "--supp", str(s_m6_toc), "--strict-crossrefs", "--json")
            self.assertEqual(cp_toc.returncode, 1)
            self.assertTrue(any("Supplementary Table 99" in b for b in json.loads(cp_toc.stdout)["HARD_INVARIANTS"]["blockers"]))


class TestV0100CanonicalFormatAndAdvisoryCrossrefs(unittest.TestCase):
    def test_v0100_advisory_crossrefs_default_vs_strict_crossrefs_on_preflight_and_audit_diff(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text(
                "# Study\n\n## Results\nSee Fig. 99 and Fig. 1z [1].\n\n"
                "<!-- FIGURE-PLACEHOLDER: Fig. 1 | status: pending-render -->\n"
                "**Fig. 1 | Main.**\n"
                "- **Panel a:** Plot.\n"
                "- **Draft legend:** Short legend.\n"
                "<!-- /FIGURE-PLACEHOLDER -->\n\n"
                "## References\n\n1. Ref A.\n",
                encoding="utf-8",
            )
            # Default preflight: cross-ref/panel mismatches are advisory [WARN], NOT hard blockers (exit 0)!
            cp_adv = run_cli("preflight", "--draft", str(draft), "--json")
            self.assertEqual(cp_adv.returncode, 0, cp_adv.stdout + cp_adv.stderr)
            hi_adv = json.loads(cp_adv.stdout)["HARD_INVARIANTS"]
            self.assertTrue(hi_adv["passed"])
            self.assertFalse(hi_adv["strict_crossrefs"])
            self.assertEqual(hi_adv["blockers"], [])
            warn_str = " ".join(hi_adv["warnings"])
            self.assertIn("Fig. 99", warn_str)
            self.assertIn("['z']", warn_str)

            # Opt-in --strict-crossrefs promotes them to hard blockers (exit 1)!
            cp_str = run_cli("preflight", "--draft", str(draft), "--strict-crossrefs", "--json")
            self.assertEqual(cp_str.returncode, 1)
            hi_str = json.loads(cp_str.stdout)["HARD_INVARIANTS"]
            self.assertFalse(hi_str["passed"])
            self.assertTrue(hi_str["strict_crossrefs"])
            blk_str = " ".join(hi_str["blockers"])
            self.assertIn("Fig. 99", blk_str)
            self.assertIn("['z']", blk_str)

            # Same contract on audit-diff: passes by default when numbers unchanged, blocks under --strict-crossrefs!
            bk = root / "bk_v0100"
            self.assertEqual(run_cli("snapshot", "--files", str(draft), "--out", str(bk)).returncode, 0)
            self.assertEqual(
                run_cli("audit-diff", "--before", str(bk), "--draft", str(draft), "--strict-no-numeric-change").returncode,
                0,
            )
            self.assertEqual(
                run_cli("audit-diff", "--before", str(bk), "--draft", str(draft), "--strict-crossrefs").returncode,
                1,
            )

            # Deterministic blockers (e.g., missing citation [99]) STILL fail closed WITHOUT --strict-crossrefs!
            draft_bad_cite = root / "bad_cite.md"
            draft_bad_cite.write_text(draft.read_text(encoding="utf-8").replace("[1]", "[99]"), encoding="utf-8")
            self.assertEqual(run_cli("preflight", "--draft", str(draft_bad_cite)).returncode, 1)

    def test_v0100_end_abstract_delimiter_and_canonical_format_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # 1. Nature-style ## Abstract + <!-- END-ABSTRACT --> + unheaded Introduction paragraphs
            nat = root / "nature_delim.md"
            nat.write_text(
                "# Nature Draft\n\n## Abstract\n"
                + ("absword " * 25)
                + "\n\n<!-- END-ABSTRACT -->\n\n"
                + ("introword " * 60)
                + "\n\n## Results\n"
                + ("resword " * 20)
                + " See Fig. 1.\n\n**Fig. 1 | Canonical caption.** Clean legend.\n\n## References\n\n1. Ref A.\n",
                encoding="utf-8",
            )
            cp_nat = run_cli("preflight", "--draft", str(nat), "--max-abstract-words", "30", "--json")
            self.assertEqual(cp_nat.returncode, 0, cp_nat.stdout + cp_nat.stderr)
            rj = json.loads(cp_nat.stdout)
            self.assertEqual(rj["word_counts"]["abstract_words"], 25)
            self.assertGreaterEqual(rj["word_counts"]["main_body_words"], 80)
            self.assertEqual(rj["HARD_INVARIANTS"]["format_warnings"], [], rj["HARD_INVARIANTS"]["format_warnings"])

            # 2. Non-canonical draft triggers all 6 concise format-conformance warnings while staying non-blocking!
            messy = root / "messy.md"
            messy.write_text(
                "# Messy Draft\n\n## Abstract\n"
                + ("p1word " * 90)
                + "\n\n"
                + ("p2word " * 90)
                + "\n\n"
                + ("p3word " * 90)
                + "\n\n## Results\nSee Fig. 1, Fig. 2, Fig. 3, and ED Fig. 1.\n\n"
                "### Fig. 1 | Heading legend\n\nHeading legend paragraph.\n\n"
                "**Fig. 2**\n\nStandalone bare-bold legend paragraph.\n\n"
                "**Extended Data Fig. 1 | ED.** Legend.\n\n"
                "## Figure Legends\n"
                "- **Figure 3 | Bullet legend.** Bullet legend text.\n\n"
                "## References ##\n\n1. Ref A.\n",
                encoding="utf-8",
            )
            cp_m = run_cli("preflight", "--draft", str(messy), "--json")
            self.assertEqual(cp_m.returncode, 0, cp_m.stdout + cp_m.stderr)
            fwarns = json.loads(cp_m.stdout)["HARD_INVARIANTS"]["format_warnings"]
            joined = " ".join(fwarns)
            self.assertEqual(len(fwarns), 6, fwarns)
            for needle in (
                "heading-style",
                "bullet-list",
                "standalone bare-bold",
                "ED Fig./Table",
                "END-ABSTRACT",
                "ATX closing hashes",
            ):
                self.assertIn(needle, joined, f"Missing format warning for '{needle}' in: {fwarns}")


class TestV0101AuditHardening(unittest.TestCase):
    def test_v0101_m1_m2_i1_m5_format_dash_captions_new_vs_preexisting_blockers_and_contract(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            supp = root / "SUPPLEMENTARY.md"

            # M1: normalizing dash-separated numeric/alphanumeric heading captions to canonical '**... | ...**' passes --strict-no-numeric-change!
            draft.write_text(
                "# Study\n\n## Results\nSee Fig. 1, Fig. 2, Extended Data Fig. 2, and Table 1.\n\n"
                "### Fig. 1 - 2024 Cohort Summary\nLegend one.\n\n"
                "### Fig. 2 – 3D structure\nLegend two.\n\n"
                "### Extended Data Fig. 2 - 5 cohorts\nED legend.\n\n"
                "### Table 1 – 5 cohorts\n| A | B |\n|---|---|\n| 1 | 2 |\n",
                encoding="utf-8",
            )
            supp.write_text(
                "# Supplementary Information\n\n"
                "### Supplementary Fig. S1 - 4 batches\nBatch plot.\n\n"
                "### Supplementary Table 1 – 12 genes\n| Gene | N |\n|---|---|\n| g1 | 12 |\n\n"
                "## Note 1 | Sensitivity check\nClean note.\n",
                encoding="utf-8",
            )
            bk = root / "bk_m1"
            self.assertEqual(run_cli("snapshot", "--files", str(draft), str(supp), "--out", str(bk)).returncode, 0)

            draft.write_text(
                "# Study\n\n## Results\nSee Fig. 1, Fig. 2, Extended Data Fig. 2, and Table 1.\n\n"
                "**Fig. 1 | 2024 Cohort Summary.** Legend one.\n\n"
                "**Fig. 2 | 3D structure.** Legend two.\n\n"
                "**Extended Data Fig. 2 | 5 cohorts.** ED legend.\n\n"
                "**Table 1 | 5 cohorts.**\n| A | B |\n|---|---|\n| 1 | 2 |\n",
                encoding="utf-8",
            )
            supp.write_text(
                "# Supplementary Information\n\n"
                "**Supplementary Fig. S1 | 4 batches.** Batch plot.\n\n"
                "**Supplementary Table 1 | 12 genes.**\n| Gene | N |\n|---|---|\n| g1 | 12 |\n\n"
                "## Supplementary Note 1 | Sensitivity check\nClean note.\n",
                encoding="utf-8",
            )
            cp_ad = run_cli(
                "audit-diff", "--before", str(bk), "--draft", str(draft), "--supp", str(supp),
                "--strict-no-numeric-change", "--json",
            )
            self.assertEqual(cp_ad.returncode, 0, cp_ad.stdout + cp_ad.stderr)
            ad_j = json.loads(cp_ad.stdout)
            self.assertTrue(ad_j["passed"])
            self.assertFalse(ad_j["strict_crossrefs"])
            self.assertEqual(ad_j["new_blockers"], [])
            self.assertEqual(ad_j["preexisting_blockers"], [])

            # I1 + m5: pre-existing TBD shifted down by lines stays in preexisting_blockers (new_blockers == []), while a 2nd TBD appears in new_blockers!
            d_tbd = root / "tbd_draft.md"
            d_tbd.write_text("# Study\n\n## Results\nMetric is 42 (TBD).\n", encoding="utf-8")
            bk_tbd = root / "bk_tbd"
            self.assertEqual(run_cli("snapshot", "--files", str(d_tbd), "--out", str(bk_tbd)).returncode, 0)
            d_tbd.write_text("# Study\n\n## Abstract\nShort abstract.\n\n## Results\nMetric is 42 (TBD).\n", encoding="utf-8")
            cp_pre = run_cli("audit-diff", "--before", str(bk_tbd), "--draft", str(d_tbd), "--strict-no-numeric-change", "--json")
            self.assertEqual(cp_pre.returncode, 1)
            pre_j = json.loads(cp_pre.stdout)
            self.assertEqual(pre_j["new_blockers"], [])
            self.assertEqual(len(pre_j["preexisting_blockers"]), 1)

            d_tbd.write_text("# Study\n\n## Abstract\nShort abstract (TBD).\n\n## Results\nMetric is 42 (TBD).\n", encoding="utf-8")
            cp_new = run_cli("audit-diff", "--before", str(bk_tbd), "--draft", str(d_tbd), "--strict-no-numeric-change", "--json")
            self.assertEqual(cp_new.returncode, 1)
            new_j = json.loads(cp_new.stdout)
            self.assertEqual(len(new_j["preexisting_blockers"]), 1)
            self.assertEqual(len(new_j["new_blockers"]), 1)

            # M2 + m2 + I3 doc guards
            fmt_txt = (PLUGIN_ROOT / "skills" / "ms-format" / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("preexisting_blockers", fmt_txt)
            self.assertIn("new_blockers", fmt_txt)
            self.assertIn("Do NOT repair pre-existing unclosed", fmt_txt)
            self.assertIn("lvert", fmt_txt)
            self.assertIn("lvert", (PLUGIN_ROOT / "shared" / "references" / "manuscript_format.md").read_text(encoding="utf-8"))

    def test_v0101_m3_m4_m1_m3_i2_end_abstract_prose_leaks_format_locs_and_compare_runs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # M3a: <!-- END-ABSTRACT --> inside a multi-line HTML comment MUST NOT split ## Abstract
            d_cmt = root / "abs_cmt.md"
            d_cmt.write_text(
                "# Study\n\n## Abstract\n"
                + ("absone " * 20)
                + "\n<!--\nDraft note mentioning:\n<!-- END-ABSTRACT -->\n-->\n"
                + ("abstwo " * 20)
                + "\n\n## Results\n"
                + ("resword " * 10)
                + "\n",
                encoding="utf-8",
            )
            cp_cmt = run_cli("preflight", "--draft", str(d_cmt), "--json")
            self.assertEqual(cp_cmt.returncode, 0, cp_cmt.stdout + cp_cmt.stderr)
            wc_cmt = json.loads(cp_cmt.stdout)["word_counts"]
            self.assertEqual(wc_cmt["abstract_words"], 40)
            self.assertEqual(wc_cmt["main_body_words"], 10)

            # M3b: top-level <!-- END-ABSTRACT --> inside unheaded preamble Abstract (Nature flagship style)
            d_pre = root / "pre_delim.md"
            d_pre.write_text(
                "# Nature Title\n\nDepartment of Biology, Example University.\n\n"
                + ("absone " * 20)
                + "\n\n"
                + ("abstwo " * 20)
                + "\n\n<!-- END-ABSTRACT -->\n\n"
                + ("introword " * 50)
                + "\n\n## Results\n"
                + ("resword " * 10)
                + "\n",
                encoding="utf-8",
            )
            cp_pre = run_cli("preflight", "--draft", str(d_pre), "--json")
            self.assertEqual(cp_pre.returncode, 0, cp_pre.stdout + cp_pre.stderr)
            wc_pre = json.loads(cp_pre.stdout)["word_counts"]
            self.assertEqual(wc_pre["abstract_words"], 40)
            self.assertEqual(wc_pre["main_body_words"], 60)

            # M4: [CITE] and [REF] hard-block in preflight, while XX (XX chromosomes) does NOT!
            for tok in ("[CITE]", "[REF]"):
                d_lk = root / f"leak_{tok.strip('[]')}.md"
                d_lk.write_text(f"# T\n\n## Results\nNeeds citation {tok}.\n", encoding="utf-8")
                self.assertEqual(run_cli("preflight", "--draft", str(d_lk)).returncode, 1, tok)
            d_xx = root / "xx_ok.md"
            d_xx.write_text("# T\n\n## Results\nXX chromosomes and clinical ED figures 2024 were analysed.\n", encoding="utf-8")
            cp_xx = run_cli("preflight", "--draft", str(d_xx), "--json")
            self.assertEqual(cp_xx.returncode, 0, cp_xx.stdout + cp_xx.stderr)
            # m1: lowercase "ED figures 2024" MUST NOT trigger ED Fig./Table format warning!
            self.assertEqual(json.loads(cp_xx.stdout)["HARD_INVARIANTS"]["format_warnings"], [])

            # m1 + I2: Pandoc all-H1 draft, heading-style Table & Supp Fig, external --refs ATX hashes — all with file:line locations!
            d_p = root / "pandoc_all_h1.md"
            s_p = root / "SI_P.md"
            r_p = root / "REFS_P.md"
            d_p.write_text(
                "# Abstract\nShort abstract.\n\n# Results\nSee Table 1 [1].\n\n### Table 1 | Summary\n| A | B |\n|---|---|\n| 1 | 2 |\n\n# Methods\nMethod text.\n",
                encoding="utf-8",
            )
            s_p.write_text("# Supplementary Information\n\n### Supplementary Fig. S1 | Plot\nCaption.\n", encoding="utf-8")
            r_p.write_text("## References ##\n\n1. Ref A.\n", encoding="utf-8")
            cp_p = run_cli("preflight", "--draft", str(d_p), "--supp", str(s_p), "--refs", str(r_p), "--json")
            self.assertEqual(cp_p.returncode, 0, cp_p.stdout + cp_p.stderr)
            fwarns = " ".join(json.loads(cp_p.stdout)["HARD_INVARIANTS"]["format_warnings"])
            self.assertIn("Pandoc all-H1", fwarns)
            self.assertIn("pandoc_all_h1.md:1", fwarns)
            self.assertIn("pandoc_all_h1.md:7", fwarns)
            self.assertIn("SI_P.md:3", fwarns)
            self.assertIn("REFS_P.md:1", fwarns)

            # m3: compare-runs --reports-root skips empty ms-format & polish run folders
            rroot = root / "manuscript_reports"
            run_cli("init-run", "--reports-root", str(rroot), "--agent", "claude", "--model", "claude-opus-4-6", "--label", "ms-format")
            run_cli("init-run", "--reports-root", str(rroot), "--agent", "codex", "--model", "gpt-5.4", "--label", "polish")
            real_run = Path(
                json.loads(
                    run_cli("init-run", "--reports-root", str(rroot), "--agent", "antigravity", "--model", "gemini-3.1-pro", "--json").stdout
                )["run_dir"]
            )
            sha = hashlib.sha256(d_xx.read_bytes()).hexdigest()
            (real_run / "11_open_review.md").write_text(
                f"---\nskill: ms-open\ngenerated_at: \"2026-12-09T08:00:00Z\"\nmanuscript_files:\n  - xx_ok.md\n"
                f"manuscript_sha256:\n  xx_ok.md: \"{sha}\"\ntarget_venue: \"Nature\"\nself_review_status: PASSED\n"
                f"recommendation_count: 0\n---\n\n## Recommendations\nNo changes recommended.\n\n## Self-Review Audit Log\n- Checked 0.\n",
                encoding="utf-8",
            )
            cp_cmp = run_cli("compare-runs", "--reports-root", str(rroot), "--json")
            self.assertEqual(cp_cmp.returncode, 0, cp_cmp.stderr)
            cj = json.loads(cp_cmp.stdout)
            self.assertEqual(cj["run_count"], 1, cj["runs"])
            self.assertEqual(cj["runs"][0]["run_id"], real_run.name)


class TestV0102AuditHardening(unittest.TestCase):
    def test_v0102_m1_i1_i2_m1_m2_m3_baseline_parity_inline_labels_supp_only_and_format_nits(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # M1a + I1: untouched pre-snapshot SUPPLEMENTARY.md (with TBD) & REFERENCES.md (missing [99]) stay preexisting_blockers when only draft.md is snapshotted!
            draft = root / "draft.md"
            supp = root / "SUPPLEMENTARY.md"
            refs = root / "REFERENCES.md"
            draft.write_text("# Study\n\n## Results\nCites [99] and metric 42.\n", encoding="utf-8")
            supp.write_text("# Supplementary Information\n\nPre-existing TBD marker.\n", encoding="utf-8")
            refs.write_text("1. Real Ref (2024).\n", encoding="utf-8")
            old_ts = os.path.getmtime(supp) - 10
            os.utime(supp, (old_ts, old_ts))
            os.utime(refs, (old_ts, old_ts))

            bk1 = root / "bk_m1a"
            self.assertEqual(run_cli("snapshot", "--files", str(draft), "--out", str(bk1)).returncode, 0)
            cp_ad1 = run_cli(
                "audit-diff", "--before", str(bk1), "--draft", str(draft), "--supp", str(supp), "--refs", str(refs),
                "--strict-no-numeric-change", "--json",
            )
            self.assertEqual(cp_ad1.returncode, 1)
            j1 = json.loads(cp_ad1.stdout)
            self.assertEqual(j1["new_blockers"], [], j1)
            self.assertEqual(len(j1["preexisting_blockers"]), 2, j1)

            # I1: plain-text output tags [BLOCKER (pre-existing)] and [BLOCKER (new)] directly!
            draft.write_text("# Study\n\n## Results\nCites [99] and metric 999.\n", encoding="utf-8")
            cp_txt = run_cli(
                "audit-diff", "--before", str(bk1), "--draft", str(draft), "--supp", str(supp), "--refs", str(refs),
                "--strict-no-numeric-change",
            )
            self.assertEqual(cp_txt.returncode, 1)
            self.assertIn("[BLOCKER (pre-existing)]", cp_txt.stdout)
            self.assertIn("[BLOCKER (new)]", cp_txt.stdout)

            # M1b: snapshotted numbers.json mutated so {{acc}} -> null MUST classify as new_blockers (NOT preexisting_blockers)!
            d_num = root / "draft_num.template.md"
            nums = root / "numbers.json"
            d_num.write_text("# Study\n\n## Results\nAccuracy {{acc}}.\n", encoding="utf-8")
            nums.write_text(json.dumps({"acc": 0.95}), encoding="utf-8")
            bk_num = root / "bk_num"
            self.assertEqual(run_cli("snapshot", "--files", str(d_num), str(nums), "--out", str(bk_num)).returncode, 0)
            nums.write_text(json.dumps({"acc": None}), encoding="utf-8")
            cp_num = run_cli("audit-diff", "--before", str(bk_num), "--draft", str(d_num), "--numbers", str(nums), "--json")
            self.assertEqual(cp_num.returncode, 1)
            jn = json.loads(cp_num.stdout)
            self.assertEqual(jn["preexisting_blockers"], [], jn)
            self.assertEqual(len(jn["new_blockers"]), 1, jn)

            # I2: supp-only snapshot with unmodified pre-snapshot --draft passes audit-diff cleanly!
            d_unmod = root / "draft_unmod.md"
            s_edit = root / "SUPP_ONLY.md"
            d_unmod.write_text("# Study\n\n## Results\nSee Supplementary Fig. S1.\n", encoding="utf-8")
            s_edit.write_text("# Supplementary Information\n\n### Supplementary Fig. S1 | Plot\nCaption.\n", encoding="utf-8")
            os.utime(d_unmod, (old_ts, old_ts))
            bk_so = root / "bk_supp_only"
            self.assertEqual(run_cli("snapshot", "--files", str(s_edit), "--out", str(bk_so)).returncode, 0)
            s_edit.write_text("# Supplementary Information\n\n**Supplementary Fig. S1 | Plot.** Caption.\n", encoding="utf-8")
            cp_so = run_cli(
                "audit-diff", "--before", str(bk_so), "--draft", str(d_unmod), "--supp", str(s_edit),
                "--strict-no-numeric-change", "--json",
            )
            self.assertEqual(cp_so.returncode, 0, cp_so.stdout + cp_so.stderr)
            self.assertTrue(json.loads(cp_so.stdout)["passed"])

            # m1: ### Supplementary Fig. S2 + ![...] + bold caption delegates cleanly; ### Extended Data Fig. 1 in --supp warns!
            s_m1 = root / "SI_M1.md"
            s_m1.write_text(
                "# Supplementary Information\n\n### Supplementary Fig. S2\n\n![Supplementary Fig. S2](s2.png)\n\n"
                "**Supplementary Fig. S2 | After image.** Clean caption.\n\n"
                "### Extended Data Fig. 1 | Supp ED heading\nCaption text.\n",
                encoding="utf-8",
            )
            cp_m1 = run_cli("preflight", "--draft", str(d_unmod), "--supp", str(s_m1), "--json")
            self.assertEqual(cp_m1.returncode, 0, cp_m1.stdout + cp_m1.stderr)
            fws_m1 = " ".join(json.loads(cp_m1.stdout)["HARD_INVARIANTS"]["format_warnings"])
            self.assertIn("SI_M1.md:9", fws_m1)
            self.assertNotIn("SI_M1.md:3", fws_m1)

            # m2: bold-inside-heading (### **Fig. 1 - 2024...**) and bold Note (**Supplementary Note 1 - 2024...**) pass --strict-no-numeric-change!
            d_m2 = root / "draft_m2.md"
            d_m2.write_text(
                "# Study\n\n## Results\nSee Fig. 1 and Supplementary Note 1.\n\n"
                "### **Fig. 1 - 2024 Cohort Summary**\nLegend.\n\n"
                "**Supplementary Note 1 - 2024 Cohort**\nNote text.\n",
                encoding="utf-8",
            )
            bk_m2 = root / "bk_m2"
            self.assertEqual(run_cli("snapshot", "--files", str(d_m2), "--out", str(bk_m2)).returncode, 0)
            d_m2.write_text(
                "# Study\n\n## Results\nSee Fig. 1 and Supplementary Note 1.\n\n"
                "**Fig. 1 | 2024 Cohort Summary.** Legend.\n\n"
                "## Supplementary Note 1 | 2024 Cohort\nNote text.\n",
                encoding="utf-8",
            )
            cp_m2 = run_cli("audit-diff", "--before", str(bk_m2), "--draft", str(d_m2), "--strict-no-numeric-change", "--json")
            self.assertEqual(cp_m2.returncode, 0, cp_m2.stdout + cp_m2.stderr)

            # m3: unsplit ## Summary cites file:line + heading text; hybrid colon-title # Summary: ... does NOT false-trigger Pandoc all-H1!
            d_m3 = root / "hybrid_m3.md"
            d_m3.write_text(
                "# Summary: Global phage atlas across oceans\n\n"
                "## Summary\n" + ("sumone " * 90) + "\n\n" + ("sumtwo " * 90) + "\n\n" + ("sumthree " * 90) + "\n\n"
                "## Receptor diversity governs host range\nTen words in declarative results.\n\n"
                "# Methods\nMethod text.\n\n# References\n1. Ref A.\n",
                encoding="utf-8",
            )
            cp_m3 = run_cli("preflight", "--draft", str(d_m3), "--json")
            self.assertEqual(cp_m3.returncode, 0, cp_m3.stdout + cp_m3.stderr)
            fws_m3 = " ".join(json.loads(cp_m3.stdout)["HARD_INVARIANTS"]["format_warnings"])
            self.assertIn("hybrid_m3.md:3", fws_m3)
            self.assertIn("## Summary", fws_m3)
            self.assertNotIn("Pandoc all-H1", fws_m3)


class TestEvolutionM1M2Hardening(unittest.TestCase):
    def test_evolve_1_write_text_atomic_newlines_and_8_draft_legend_parens(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            p_lf = root / "lf.txt"
            p_crlf = root / "crlf.txt"
            ms_core.write_text_atomic(p_lf, "a\nb\n")
            ms_core.write_text_atomic(p_crlf, "a\r\nb\r\n")
            self.assertEqual(p_lf.read_bytes(), b"a\nb\n")
            self.assertEqual(p_crlf.read_bytes(), b"a\r\nb\r\n")

            # #8: - **Draft legend (290w <= 350w):** parsed identically to - **Draft legend:**
            d = root / "draft.md"
            d.write_text(
                "# Study\n\n## Results\nSee Fig. 1a.\n\n"
                "<!-- FIGURE-PLACEHOLDER: Fig. 1 | status: pending-render -->\n"
                "**Fig. 1 | Title here.**\n"
                "- **Panel a:** Bar chart.\n"
                "- **Draft legend (12w <= 350w):** **a**, Comparison across cohorts.\n"
                "<!-- /FIGURE-PLACEHOLDER -->\n",
                encoding="utf-8",
            )
            cp = run_cli("preflight", "--draft", str(d), "--max-legend-words", "350", "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            legs = json.loads(cp.stdout)["word_counts"]["legends"]
            self.assertEqual(len(legs), 1)
            self.assertEqual(legs[0]["source"], "placeholder")
            self.assertGreater(legs[0]["words"], 3)

    def test_evolve_2_3_integer_cis_bracketed_years_and_placeholder_renumber(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            d = root / "draft.md"
            s = root / "supp.md"
            d.write_text(
                "# Study\n\n## Results\n"
                "Phase 1 [2], Fig. 1 [1, 2], and Borzoi-4 [1, 2] improved AUROC 88 [82, 94] and median 2 [0–5] (He et al., [2026]).\n"
                "See Fig. 1a and Extended Data Fig. 2 [1–2].\n\n"
                "<!-- FIGURE-PLACEHOLDER: Fig. 1 | status: pending-render -->\n"
                "**Fig. 1 | Summary.**\n"
                "- **Panel a:** Flat accuracy (reconciling ref. [2]; code `ref[2]` and `axes[2]`; interval `[2.1%, 37.5%]`; bare [2]).\n"
                "- **Draft legend:** **a**, Summary [2].\n"
                "<!-- /FIGURE-PLACEHOLDER -->\n\n"
                "**Extended Data Fig. 2 | ED.** Legend.\n\n"
                "## References\n\n"
                "1. First ref.\n"
                "2. Second ref.\n",
                encoding="utf-8",
            )
            s.write_text(
                "# Supplement\n\n"
                "| Metric | Value |\n| --- | --- |\n| Score | **32 [21, 50]** |\n\n"
                "Prior work (He et al. [2026]) reported 92 [86, 97].\n",
                encoding="utf-8",
            )
            cp = run_cli("preflight", "--draft", str(d), "--supp", str(s), "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            res = json.loads(cp.stdout)
            self.assertTrue(res["HARD_INVARIANTS"]["passed"], res["HARD_INVARIANTS"]["blockers"])
            warns = " ".join(res["HARD_INVARIANTS"]["warnings"])
            self.assertIn("Possible bracketed publication year '[2026]'", warns)

            # #3 + #2: renumber remaps `ref. [2]` in placeholder prose, leaves inline code `ref[2]`/`axes[2]` intact,
            # remaps `Fig. 1 [1, 2]` & `Extended Data Fig. 2 [1–2]`, preserves CIs, warns on bare [2], respects --no-supp-citations
            cp_ren = preview_fixture("renumber", "--draft", str(d), "--supp", str(s), "--citations", "--no-supp-citations", "--json")
            self.assertEqual(cp_ren.returncode, 0, cp_ren.stdout + cp_ren.stderr)
            ren_data = json.loads(cp_ren.stdout)["citations"]
            self.assertEqual(ren_data["mapping"], {"2": 1, "1": 2})
            self.assertEqual(ren_data["skipped_optout_supplements"], ["supp.md"])
            self.assertEqual(len(ren_data["placeholder_citation_warnings"]), 1)
            self.assertIn("unremapped bracketed number '[2]'", ren_data["placeholder_citation_warnings"][0])
            new_d = d.read_text(encoding="utf-8")
            self.assertIn("Phase 1 [1], Fig. 1 [2, 1], and Borzoi-4 [2, 1]", new_d)
            self.assertIn("AUROC 88 [82, 94] and median 2 [0–5]", new_d)
            self.assertIn("reconciling ref. [1]; code `ref[2]` and `axes[2]`; interval `[2.1%, 37.5%]`", new_d)
            self.assertIn("**Draft legend:** **a**, Summary [1].", new_d)
            self.assertIn("**32 [21, 50]**", s.read_text(encoding="utf-8"))

    def test_evolve_4_5_6_7_pandoc_divs_author_placeholders_spelling_and_external_xrefs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "ok 1.png").write_bytes(b"PNG")
            d = root / "draft.md"
            d.write_text(
                "# Study\n\n## Results\n"
                "We analyzed eQTL Catalogue and MyCustom Catalogue variants [1] (see [AUTHOR TO INSERT: Zenodo DOI]).\n"
                "Unlike Gayoso et al.'s Supplementary Fig. 5b, Fig. S5b of Gayoso et al., external Supplementary Fig. 6, "
                "and Fig. 9a in ref. [1], our Fig. 1 replicates cleanly (inline code `![Fake](not_on_disk.png)` ignored).\n\n"
                ':::figure {#fig1 src="missing_fig.png" width="800" alt="Twenty extra words inside a Pandoc fenced figure attribute line mentioning Fig. 9 and colour"}\n'
                "**Fig. 1 | Main finding.** Legend text.\n"
                ":::\n\n"
                "![Valid image](<ok 1.png>)\n\n"
                "## References\n\n1. Ref A.\n",
                encoding="utf-8",
            )
            cp = run_cli(
                "preflight", "--draft", str(d),
                "--max-main-words", "50",
                "--spelling", "us",
                "--allow-spelling", "MyCustom Catalogue",
                "--strict-crossrefs",
                "--json",
            )
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            res = json.loads(cp.stdout)
            self.assertTrue(res["HARD_INVARIANTS"]["passed"], res["HARD_INVARIANTS"]["blockers"])
            self.assertLessEqual(res["word_counts"]["main_body_words"], 50)
            self.assertEqual(res["word_counts"]["legends"][0]["words"], 6)
            warns = " ".join(res["HARD_INVARIANTS"]["warnings"])
            fws = " ".join(res["HARD_INVARIANTS"]["format_warnings"])
            self.assertIn("Unfilled author placeholder '[AUTHOR TO INSERT: Zenodo DOI]'", warns)
            self.assertIn("Pandoc ':::figure'", fws)
            self.assertIn("missing_fig.png", warns)
            self.assertNotIn("ok 1.png", warns)
            self.assertNotIn("not_on_disk.png", warns)

            # Confirm internal unanchored Supplementary Fig. 7 (with --supp) and unanchored Fig. 7 STILL fail --strict-crossrefs
            s_ext = root / "supp.md"
            s_ext.write_text("# Supplement\n\n**Supplementary Fig. 1 | Valid.** Legend.\n", encoding="utf-8")
            d.write_text(d.read_text(encoding="utf-8").replace("our Fig. 1", "our Fig. 1, Fig. 7, and Supplementary Fig. 7"), encoding="utf-8")
            cp_bad = run_cli(
                "preflight", "--draft", str(d), "--supp", str(s_ext),
                "--spelling", "us", "--allow-spelling", "MyCustom Catalogue", "--strict-crossrefs", "--json",
            )
            self.assertEqual(cp_bad.returncode, 1)
            bad_blockers = " ".join(json.loads(cp_bad.stdout)["HARD_INVARIANTS"]["blockers"])
            self.assertIn("Fig. 7", bad_blockers)
            self.assertIn("Supplementary Fig. 7", bad_blockers)

    def test_evolve_11_default_guarded_supp_notes_and_supp_tables_renumber(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "Supplementary_Tables_Study.xlsx").write_bytes(b"PK")
            d = root / "draft.md"
            s = root / "supp.md"
            d.write_text(
                "# Study\n\n## Results\n"
                "First finding cites [2], Supplementary Note 2 (Supplementary Note 2.1; Section 2.1), "
                "and Supplementary Table 2 (`Table_2_raw.csv`; unlike Gayoso et al.'s Supplementary Table 2).\n"
                "Second finding cites [1], Supplementary Note 1, Supplementary Notes 1–2, and Supplementary Table 1.\n\n"
                "## References\n\n1. Ref One.\n2. Ref Two.\n",
                encoding="utf-8",
            )
            s.write_text(
                "# Supplementary Information\n\n"
                "## Contents\n\n"
                "- **Supplementary Note 1 |** Alpha note (Supplementary Table 1)\n"
                "- **Supplementary Note 2 |** Beta note (Supplementary Table 2)\n\n"
                "## Index of Supplementary Tables\n\n"
                "See `Supplementary_Tables_Study.xlsx`.\n\n"
                "| Table | Title |\n"
                "| --- | --- |\n"
                "| **Supplementary Table 1** | Alpha metrics |\n"
                "| **Supplementary Table 2** | Beta metrics |\n\n"
                "**Supplementary Table 1 | Alpha metrics.** Alpha caption (Supplementary Note 1).\n\n"
                "| Col | Val |\n| --- | --- |\n| A | 10 |\n\n"
                "**Supplementary Table 2 | Beta metrics.** Beta caption (Supplementary Note 2).\n\n"
                "| Col | Val |\n| --- | --- |\n| B | 20 |\n\n"
                "## Supplementary Note 1 | Alpha note\n\n"
                "Alpha details in Supplementary Table 1.\n\n"
                "## Supplementary Note 2 | Beta note\n\n"
                "### 2.1 Beta sub-analysis\n\n"
                "Beta details in Section 2.1 and Supplementary Table 2.\n",
                encoding="utf-8",
            )

            # 1. Preflight emits auto-align hint for out-of-order Supplementary Notes/Tables (and NOT for Main Figs),
            #    while dry run leaves files untouched and reports all 3 families + EXTERNAL_SYNC_REQUIRED
            cp_pf0 = run_cli("preflight", "--draft", str(d), "--supp", str(s), "--json")
            self.assertEqual(cp_pf0.returncode, 0, cp_pf0.stdout + cp_pf0.stderr)
            pf0_warns = json.loads(cp_pf0.stdout)["HARD_INVARIANTS"]["warnings"]
            self.assertTrue(any(
                "Supplementary Note first-appearance order is [2, 1]" in w
                and 'Check numbering and source identity manually.' in w
                for w in pf0_warns
            ), pf0_warns)
            self.assertTrue(any(
                "Supplementary Table first-appearance order is [2, 1]" in w
                and 'Check numbering and source identity manually.' in w
                for w in pf0_warns
            ), pf0_warns)

            # Negative check: out-of-order Main Fig. must NOT get the renumber auto-align hint
            d_fig = root / "fig_order.md"
            d_fig.write_text(
                "# Study\n\n## Results\nSee Fig. 2 then Fig. 1.\n\n"
                "**Figure 1 | One.** A.\n\n**Figure 2 | Two.** B.\n",
                encoding="utf-8",
            )
            cp_pff = run_cli("preflight", "--draft", str(d_fig), "--json")
            self.assertEqual(cp_pff.returncode, 0, cp_pff.stdout + cp_pff.stderr)
            pff_warns = json.loads(cp_pff.stdout)["HARD_INVARIANTS"]["warnings"]
            self.assertTrue(any("Fig. first-appearance order is [2, 1]" in w for w in pff_warns), pff_warns)
            self.assertFalse(any("Run 'report_tools.py renumber' to align." in w for w in pff_warns), pff_warns)

            orig_d, orig_s = d.read_text(encoding="utf-8"), s.read_text(encoding="utf-8")
            cp_dry = run_cli("renumber", "--draft", str(d), "--supp", str(s), "--dry-run", "--json")
            self.assertEqual(cp_dry.returncode, 0, cp_dry.stdout + cp_dry.stderr)
            dry_res = json.loads(cp_dry.stdout)
            self.assertEqual(dry_res["citations"]["mapping"], {"2": 1, "1": 2})
            self.assertEqual(dry_res["supp_notes"]["changed"], {"2": 1, "1": 2})
            self.assertEqual(dry_res["supp_tables"]["changed"], {"2": 1, "1": 2})
            self.assertTrue(any("EXTERNAL_SYNC_REQUIRED" in w and "Supplementary_Tables_Study.xlsx" in w for w in dry_res["external_sync_warnings"]))
            self.assertEqual(d.read_text(encoding="utf-8"), orig_d)
            self.assertEqual(s.read_text(encoding="utf-8"), orig_s)

            # 2. Check all three hypothetical mappings against the test fixture
            cp_live = preview_fixture("renumber", "--draft", str(d), "--supp", str(s), "--json")
            self.assertEqual(cp_live.returncode, 0, cp_live.stdout + cp_live.stderr)
            new_d = d.read_text(encoding="utf-8")
            new_s = s.read_text(encoding="utf-8")
            self.assertIn("cites [1], Supplementary Note 1 (Supplementary Note 1.1; Section 1.1)", new_d)
            self.assertIn("Supplementary Table 1 (`Table_2_raw.csv`; unlike Gayoso et al.'s Supplementary Table 2)", new_d)
            self.assertIn("Supplementary Notes 2 and 1", new_d)
            self.assertIn("### 1.1 Beta sub-analysis", new_s)
            self.assertIn("Beta details in Section 1.1 and Supplementary Table 1.", new_s)
            # Reordered TOC, GFM index rows, table captions+attached tables, and Note blocks!
            self.assertLess(new_s.index("- **Supplementary Note 1 |** Beta note"), new_s.index("- **Supplementary Note 2 |** Alpha note"))
            self.assertLess(new_s.index("| **Supplementary Table 1** | Beta metrics |"), new_s.index("| **Supplementary Table 2** | Alpha metrics |"))
            self.assertLess(new_s.index("**Supplementary Table 1 | Beta metrics.**"), new_s.index("**Supplementary Table 2 | Alpha metrics.**"))
            self.assertLess(new_s.index("| B | 20 |"), new_s.index("| A | 10 |"))
            self.assertLess(new_s.index("## Supplementary Note 1 | Beta note"), new_s.index("## Supplementary Note 2 | Alpha note"))

            # 3. Preflight reports ZERO sequential-order warnings & strict-crossrefs passes!
            cp_pf = run_cli("preflight", "--draft", str(d), "--supp", str(s), "--strict-crossrefs", "--json")
            self.assertEqual(cp_pf.returncode, 0, cp_pf.stdout + cp_pf.stderr)
            self.assertEqual(json.loads(cp_pf.stdout)["HARD_INVARIANTS"]["sequential_order_issues"], [])

            # 4. Re-running default renumber is 100% idempotent
            cp_idem = preview_fixture("renumber", "--draft", str(d), "--supp", str(s), "--json")
            self.assertEqual(cp_idem.returncode, 0, cp_idem.stdout + cp_idem.stderr)
            idem_res = json.loads(cp_idem.stdout)
            self.assertEqual(idem_res["supp_notes"]["status"], "already_sequential")
            self.assertEqual(idem_res["supp_tables"]["status"], "already_sequential")
            self.assertEqual(d.read_text(encoding="utf-8"), new_d)
            self.assertEqual(s.read_text(encoding="utf-8"), new_s)

    def test_evolve_11_fail_closed_guards_and_opt_outs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # A. Ambiguous bare `Section 2.9` (not a defined Note subsection) fails closed with zero mutation
            d_amb = root / "amb_draft.md"
            s_amb = root / "amb_supp.md"
            d_amb.write_text("# Study\n\n## Results\nSee Supplementary Note 2, Section 2.9, and Supplementary Note 1.\n", encoding="utf-8")
            s_amb.write_text("# SI\n\n## Supplementary Note 1 | A\nText.\n\n## Supplementary Note 2 | B\nText.\n", encoding="utf-8")
            cp_amb = preview_fixture("renumber", "--draft", str(d_amb), "--supp", str(s_amb))
            self.assertEqual(cp_amb.returncode, 1)
            self.assertIn("Ambiguous bare 'Section 2.9'", cp_amb.stderr)
            self.assertIn("See Supplementary Note 2", d_amb.read_text(encoding="utf-8"))

            # B. Non-contiguous Note blocks fail closed by default, but succeed with --no-reorder-sections
            d_nc = root / "nc_draft.md"
            s_nc = root / "nc_supp.md"
            d_nc.write_text("# Study\n\n## Results\nSee Supplementary Note 2 then Supplementary Note 1.\n", encoding="utf-8")
            s_nc.write_text(
                "# SI\n\n## Supplementary Note 1 | A\nText.\n\n"
                "## Unrelated Appendix\nMiddle.\n\n"
                "## Supplementary Note 2 | B\nText.\n",
                encoding="utf-8",
            )
            cp_nc_fail = preview_fixture("renumber", "--draft", str(d_nc), "--supp", str(s_nc))
            self.assertEqual(cp_nc_fail.returncode, 1)
            self.assertIn("Non-contiguous Supplementary Note blocks", cp_nc_fail.stderr)
            cp_nc_ok = preview_fixture("renumber", "--draft", str(d_nc), "--supp", str(s_nc), "--no-reorder-sections")
            self.assertEqual(cp_nc_ok.returncode, 0, cp_nc_ok.stdout + cp_nc_ok.stderr)
            self.assertIn("See Supplementary Note 1 then Supplementary Note 2.", d_nc.read_text(encoding="utf-8"))

            # C. --no-supp-tables freezes Supplementary Tables while still renumbering Supplementary Notes
            d_opt = root / "opt_draft.md"
            s_opt = root / "opt_supp.md"
            d_opt.write_text(
                "# Study\n\n## Results\nSee Supplementary Note 2, Supplementary Table 2, Supplementary Note 1, Supplementary Table 1.\n",
                encoding="utf-8",
            )
            s_opt.write_text(
                "# SI\n\n**Supplementary Table 1 | T1.** A.\n\n**Supplementary Table 2 | T2.** B.\n\n"
                "## Supplementary Note 1 | N1\nA.\n\n## Supplementary Note 2 | N2\nB.\n",
                encoding="utf-8",
            )
            cp_opt = preview_fixture("renumber", "--draft", str(d_opt), "--supp", str(s_opt), "--no-supp-tables", "--json")
            self.assertEqual(cp_opt.returncode, 0, cp_opt.stdout + cp_opt.stderr)
            opt_res = json.loads(cp_opt.stdout)
            self.assertEqual(opt_res["supp_notes"]["changed"], {"2": 1, "1": 2})
            self.assertIsNone(opt_res["supp_tables"])
            self.assertIn("Supplementary Note 1, Supplementary Table 2, Supplementary Note 2, Supplementary Table 1", d_opt.read_text(encoding="utf-8"))

            # D. Duplicate Note heading fails closed
            s_dup = root / "dup_supp.md"
            d_dup = root / "dup_draft.md"
            d_dup.write_text("# Study\n\n## Results\nSee Supplementary Note 2 then Supplementary Note 1.\n", encoding="utf-8")
            s_dup.write_text("# SI\n\n## Supplementary Note 1 | A\nX.\n\n## Supplementary Note 2 | B\nY.\n\n## Supplementary Note 2 | Dup\nZ.\n", encoding="utf-8")
            cp_dup = preview_fixture("renumber", "--draft", str(d_dup), "--supp", str(s_dup))
            self.assertEqual(cp_dup.returncode, 1)
            self.assertIn("Duplicate Supplementary Note 2", cp_dup.stderr)

    def test_evolve_11_adversarial_edge_cases(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # 1. Ranges, S-prefixes, link/image paths, internal slugs, plural subsections, external Sections,
            #    HTML comment preservation, fenced-code preservation, missing EOF newline, and author-year References
            d = root / "draft.md"
            s = root / "supp.md"
            d.write_text(
                "# Study\n\n## Results\n"
                "See [Supplementary Note 2](#supplementary-note-2), Supplementary Notes 2.1 and 2.2, Sections 2.1 and 2.2, "
                "and Gayoso et al.'s Section 2.1 alongside Supplementary Note 1.\n"
                "Also see [Table S3](tables/Table S3.csv), ![img](figs/Table S2.png), "
                "Supplementary Tables 3 and 1, Tables S3, S2, and S1, and Supplementary Tables 2–3 show effects.\n\n"
                "## References\n\n"
                "Author, A. (2025). Unnumbered author-year entry.\n",
                encoding="utf-8",
            )
            s.write_text(
                "# SI\n\n"
                "```markdown\n"
                "- **Supplementary Note 2 |** Fenced demo B\n"
                "- **Supplementary Note 1 |** Fenced demo A\n"
                "```\n\n"
                "**Supplementary Table 1 | T1.** First.\n\n"
                "<!-- keep-between-comment -->\n\n"
                "**Supplementary Table 2 | T2.** Second.\n\n"
                "**Supplementary Table 3 | T3.** Third.\n\n"
                "<!-- keep-trailing-comment -->\n\n"
                "## Supplementary Note 1 | Alpha\nText.\n\n"
                "## Supplementary Note 2 | Beta\n\n"
                "### 2.1 Sub A\nA.\n\n"
                "### 2.2 Sub B\nB.\n\n"
                "| Table | Name |\n"
                "| --- | --- |\n"
                "| **Supplementary Table 1** | One |\n"
                "| **Supplementary Table 2** | Two |\n"
                "| **Supplementary Table 3** | Three |",  # intentionally missing EOF newline
                encoding="utf-8",
            )
            cp = preview_fixture("renumber", "--draft", str(d), "--supp", str(s), "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            res = json.loads(cp.stdout)
            self.assertIsNone(res["citations"])  # author-year unnumbered refs untouched
            nd = d.read_text(encoding="utf-8")
            ns = s.read_text(encoding="utf-8")
            self.assertIn("[Supplementary Note 1](#supplementary-note-1)", nd)
            self.assertIn("Supplementary Notes 1.1 and 1.2, Sections 1.1 and 1.2, and Gayoso et al.'s Section 2.1", nd)
            self.assertIn("[Table S1](tables/Table S3.csv)", nd)
            self.assertIn("![img](figs/Table S2.png)", nd)
            self.assertIn("Tables S1, S3, and S2", nd)
            self.assertIn("Supplementary Tables 3 and 1 show effects.", nd)
            # Fenced code block NOT reordered; HTML comments preserved; GFM rows reordered cleanly without gluing lines!
            self.assertIn("```markdown\n- **Supplementary Note 2 |** Fenced demo B\n- **Supplementary Note 1 |** Fenced demo A\n```", ns)
            self.assertIn("<!-- keep-between-comment -->", ns)
            self.assertIn("<!-- keep-trailing-comment -->", ns)
            self.assertIn(
                "| **Supplementary Table 1** | Three |\n| **Supplementary Table 2** | One |\n| **Supplementary Table 3** | Two |",
                ns,
            )

            # Explicit EOF missing-newline test for _reorder_contiguous_lines_by_key (no block move at EOF)
            d_eof = root / "eof_d.md"
            s_eof = root / "eof_s.md"
            d_eof.write_text("# S\n\n## Results\nSee Supplementary Note 2 then Supplementary Note 1.\n", encoding="utf-8")
            s_eof.write_text(
                "# SI\n\n## Supplementary Note 1 | A\nX.\n\n## Supplementary Note 2 | B\nY.\n\n"
                "## Index\n\n- **Supplementary Note 1 |** A\n- **Supplementary Note 2 |** B",
                encoding="utf-8",
            )
            cp_eof = preview_fixture("renumber", "--draft", str(d_eof), "--supp", str(s_eof))
            self.assertEqual(cp_eof.returncode, 0, cp_eof.stdout + cp_eof.stderr)
            ns_eof = s_eof.read_text(encoding="utf-8")
            self.assertIn("- **Supplementary Note 1 |** B\n- **Supplementary Note 2 |** A", ns_eof)
            self.assertFalse(ns_eof.endswith("\n"))

            # Re-parsed draft+SI passes preflight --strict-crossrefs with ZERO sequential_order_issues
            cp_pf = run_cli("preflight", "--draft", str(d), "--supp", str(s), "--strict-crossrefs", "--json")
            self.assertEqual(cp_pf.returncode, 0, cp_pf.stdout + cp_pf.stderr)
            self.assertEqual(json.loads(cp_pf.stdout)["HARD_INVARIANTS"]["sequential_order_issues"], [])

            # 2. Mixed Note heading levels (## vs ###) fail closed
            d_mix = root / "mix_d.md"
            s_mix = root / "mix_s.md"
            d_mix.write_text("# S\n\n## Results\nSee Supplementary Note 2 then Supplementary Note 1.\n", encoding="utf-8")
            s_mix.write_text("# SI\n\n## Supplementary Note 1 | A\nX.\n\n### Supplementary Note 2 | B\nY.\n", encoding="utf-8")
            cp_mix = preview_fixture("renumber", "--draft", str(d_mix), "--supp", str(s_mix))
            self.assertEqual(cp_mix.returncode, 1)
            self.assertIn("Mixed heading levels", cp_mix.stderr)

            # 3. Heading-based Supplementary Tables reorder cleanly with their multi-paragraph bodies
            d_ht = root / "ht_d.md"
            s_ht = root / "ht_s.md"
            d_ht.write_text("# S\n\n## Results\nSee Supplementary Table 2 then Supplementary Table 1.\n", encoding="utf-8")
            s_ht.write_text(
                "# SI\n\n### Supplementary Table 1 | First\n\nCaption one.\n\n"
                "### Supplementary Table 2 | Second\n\nCaption two.\n",
                encoding="utf-8",
            )
            cp_ht = preview_fixture("renumber", "--draft", str(d_ht), "--supp", str(s_ht), "--json")
            self.assertEqual(cp_ht.returncode, 0, cp_ht.stdout + cp_ht.stderr)
            ns_ht = s_ht.read_text(encoding="utf-8")
            self.assertTrue(json.loads(cp_ht.stdout)["supp_tables"]["reordered_sections"])
            self.assertLess(ns_ht.index("### Supplementary Table 1 | Second\n\nCaption two."), ns_ht.index("### Supplementary Table 2 | First\n\nCaption one."))

    def test_v0112_numbers_ledger_cap_and_identity_citation_reporting(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # 1. Non-template manuscript + large numbers.json does NOT bloat unused_keys
            big_nums = root / "numbers.json"
            big_nums.write_text(json.dumps({f"metric_{i:03d}": i for i in range(80)}), encoding="utf-8")
            d_plain = root / "plain.md"
            d_plain.write_text("# Study\n\n## Results\nValue is 42 [1].\n\n## References\n\n1. Ref A.\n", encoding="utf-8")
            cp_plain = run_cli("preflight", "--draft", str(d_plain), "--numbers", str(big_nums), "--json")
            self.assertEqual(cp_plain.returncode, 0, cp_plain.stdout + cp_plain.stderr)
            nb_plain = json.loads(cp_plain.stdout)["PLACEHOLDER_STATUS"]["numbers_binding"]
            self.assertFalse(nb_plain["template_mode"])
            self.assertEqual(nb_plain["total_scalar_keys"], 80)
            self.assertEqual(nb_plain["unused_keys"], [])
            self.assertEqual(nb_plain["unused_count"], 0)
            self.assertFalse(nb_plain["unused_keys_truncated"])
            cp_plain_txt = run_cli("preflight", "--draft", str(d_plain), "--numbers", str(big_nums))
            self.assertIn("Numbers ledger (numbers.json): 80 scalar key(s)", cp_plain_txt.stdout)

            # 2. Template manuscript + >50 unused keys caps unused_keys preview at 50 while reporting exact unused_count
            d_tpl = root / "tpl.md"
            d_tpl.write_text("# Study\n\n## Results\nValue is {{metric_000}} [1].\n\n## References\n\n1. Ref A.\n", encoding="utf-8")
            cp_tpl = run_cli("preflight", "--draft", str(d_tpl), "--numbers", str(big_nums), "--json")
            self.assertEqual(cp_tpl.returncode, 0, cp_tpl.stdout + cp_tpl.stderr)
            nb_tpl = json.loads(cp_tpl.stdout)["PLACEHOLDER_STATUS"]["numbers_binding"]
            self.assertTrue(nb_tpl["template_mode"])
            self.assertEqual(len(nb_tpl["unused_keys"]), 50)
            self.assertEqual(nb_tpl["unused_count"], 79)
            self.assertTrue(nb_tpl["unused_keys_truncated"])

            # 3. Identity-citation renumber reports already_sequential, 0 updated_supplements, and preserves Ref blank lines
            d_seq = root / "seq_d.md"
            s_seq = root / "seq_s.md"
            seq_draft_txt = "# Study\n\n## Results\nFirst [1] then second [2].\n\n## References\n\n1. Ref A.\n\n2. Ref B.\n"
            seq_supp_txt = "# SI\n\nSee main [1].\n"
            d_seq.write_text(seq_draft_txt, encoding="utf-8")
            s_seq.write_text(seq_supp_txt, encoding="utf-8")
            cp_seq = preview_fixture("renumber", "--draft", str(d_seq), "--supp", str(s_seq), "--json")
            self.assertEqual(cp_seq.returncode, 0, cp_seq.stdout + cp_seq.stderr)
            c_seq = json.loads(cp_seq.stdout)["citations"]
            self.assertEqual(c_seq["status"], "already_sequential")
            self.assertEqual(c_seq["changed"], {})
            self.assertEqual(c_seq["updated_supplements"], [])
            self.assertEqual(d_seq.read_text(encoding="utf-8"), seq_draft_txt)
            self.assertEqual(s_seq.read_text(encoding="utf-8"), seq_supp_txt)
            cp_seq_txt = run_cli("renumber", "--draft", str(d_seq), "--supp", str(s_seq), "--dry-run")
            self.assertIn("Citations: already_sequential (2 entries, 0 changes).", cp_seq_txt.stdout)

            # 4. Identity IDs with out-of-order bibliography entries still reorders the bibliography
            d_ord = root / "ord_d.md"
            d_ord.write_text("# Study\n\n## Results\nFirst [1] then second [2].\n\n## References\n\n2. Ref B.\n1. Ref A.\n", encoding="utf-8")
            cp_ord = preview_fixture("renumber", "--draft", str(d_ord), "--citations", "--json")
            self.assertEqual(cp_ord.returncode, 0, cp_ord.stdout + cp_ord.stderr)
            self.assertEqual(json.loads(cp_ord.stdout)["citations"]["status"], "remap")
            ord_after = d_ord.read_text(encoding="utf-8")
            self.assertLess(ord_after.index("1. Ref A."), ord_after.index("2. Ref B."))

    def test_v0112_url_masking_binary_audit_diff_display_lists_and_footnotes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # 1. URL masking: external link + prose display refs, bare URL + [N], bare URL + [TODO], Wikipedia URL
            d_url = root / "url_d.md"
            s_url = root / "url_s.md"
            d_url.write_text(
                "# Study\n\n## Results\n"
                "First Supplementary Table 2, then [Zenodo](https://zenodo.org/record/123) and (Fig. 1 and Supplementary Table 1).\n"
                "External [Supplementary Table 2](https://other.org/t2) stays untouched.\n"
                "Available at (https://example.org/data)[2] and https://a.org[1],https://b.org and https://en.wikipedia.org/wiki/Gene_(biology) [1].\n"
                "Footnote ref[^1].\n\n"
                "[^1]: Breakdown in Supplementary Table 2.\n\n"
                "**Fig. 1 | Main.** Legend.\n\n"
                "## References\n\n"
                "1. Ref A.\n"
                "2. Ref B.\n",
                encoding="utf-8",
            )
            s_url.write_text(
                "# SI\n\n"
                "### Supplementary Table 1 | First\n\n| A |\n|---|\n| 1 |\n\n"
                "### Supplementary Table 2 | Second\n\n| A |\n|---|\n| 2 |\n",
                encoding="utf-8",
            )
            cp_u = preview_fixture("renumber", "--draft", str(d_url), "--supp", str(s_url), "--json")
            self.assertEqual(cp_u.returncode, 0, cp_u.stdout + cp_u.stderr)
            du_after = d_url.read_text(encoding="utf-8")
            self.assertIn("First Supplementary Table 1, then [Zenodo](https://zenodo.org/record/123) and (Fig. 1 and Supplementary Table 2).", du_after)
            self.assertIn("External [Supplementary Table 2](https://other.org/t2) stays untouched.", du_after)
            self.assertIn("(https://example.org/data)[1] and https://a.org[2],https://b.org and https://en.wikipedia.org/wiki/Gene_(biology) [2].", du_after)
            self.assertIn("[^1]: Breakdown in Supplementary Table 1.", du_after)

            d_leak = root / "leak_d.md"
            d_leak.write_text("# Study\n\n## Results\nAvailable at (https://example.com)[TODO: add DOI].\n", encoding="utf-8")
            cp_lk = run_cli("preflight", "--draft", str(d_leak), "--json")
            self.assertEqual(cp_lk.returncode, 1)
            self.assertTrue(any("TODO" in b for b in json.loads(cp_lk.stdout)["HARD_INVARIANTS"]["blockers"]))

            # 2. Binary companions (.png) and versioned companions (cover_letter_*.md, reporting_summary_*.md) in audit-diff
            d_bin = root / "draft_v2.md"
            cl_bin = root / "cover_letter_v2.md"
            rs_bin = root / "reporting_summary_v2.md"
            png_bin = root / "fig1.png"
            d_bin.write_text("# Clean Study\n\n## Results\nEffect was 0.85 [1].\n\n## References\n\n1. Ref A.\n", encoding="utf-8")
            cl_bin.write_text("# Cover Letter\n\nEffect 999.\n", encoding="utf-8")
            rs_bin.write_text("# Reporting Summary\n\nChecklist 777.\n", encoding="utf-8")
            png_bin.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\xff\xfe")
            bk_bin = root / "bk_bin"
            self.assertEqual(run_cli("snapshot", "--files", str(cl_bin), str(rs_bin), str(png_bin), str(d_bin), "--out", str(bk_bin)).returncode, 0)
            cp_bin = run_cli("audit-diff", "--before", str(bk_bin), "--strict-no-numeric-change", "--json")
            self.assertEqual(cp_bin.returncode, 0, cp_bin.stdout + cp_bin.stderr)
            self.assertEqual(Path(json.loads(cp_bin.stdout)["preflight"]["draft"]).name, "draft_v2.md")

            # 3. Range + comma list, PLOS two-pass idempotency, dotted S-subsections, §N.M, wrapped ref year, inline HTML comment guards
            d_lst = root / "lst_d.md"
            s_lst = root / "lst_s.md"
            d_lst.write_text(
                "# Study\n\n## Results\n"
                "First Supplementary Table 4, then (Supplementary Tables 1–2 and 4) and Supplementary Table 3.\n"
                "PLOS order: S1–S4 Tables and S5 Table.\n"
                "Dotted: Supplementary Notes 2.1 and 3.1, Notes S2.1 and S3.1, see §2.1, then Supplementary Note 1.\n"
                "Prose decimals after dotted Note: In Supplementary Note 2.1, 0.05 was used and in Supplementary Note 1.2, 2.5 mg/kg was given.\n"
                "Commented guards: Median 88 <!-- chk --> [82, 94], 95% CI <!-- note --> [2, 3], Gayoso et al.'s <!-- ok --> Supplementary Note 2.\n"
                "Citations: [2] then [1].\n\n"
                "## References\n\n"
                "1. Smith, J. et al. Title.\n"
                "   2024. Nature 625, 100–110.\n"
                "2. Jones, A. et al. Second. 2023. Science.\n",
                encoding="utf-8",
            )
            s_lst.write_text(
                "# SI\n\n"
                "## Supplementary Note 1 | First\nBody 1.\n\n"
                "## Supplementary Note 2 | Second\n<!-- cmt -->### Section 2.1 Sub\nBody 2.\n\n"
                "## Supplementary Note 3 | Third\n### 3.1 Sub\nBody 3.\n\n"
                "### Supplementary Table 1 | T1\n\n| A |\n|---|\n| 1 |\n\n"
                "### Supplementary Table 2 | T2\n\n| A |\n|---|\n| 2 |\n\n"
                "### Supplementary Table 3 | T3\n\n| A |\n|---|\n| 3 |\n\n"
                "### Supplementary Table 4 | T4\n\n| A |\n|---|\n| 4 |\n\n"
                "### Supplementary Table 5 | T5\n\n| A |\n|---|\n| 5 |\n",
                encoding="utf-8",
            )
            cp_lst = preview_fixture("renumber", "--draft", str(d_lst), "--supp", str(s_lst), "--json")
            self.assertEqual(cp_lst.returncode, 0, cp_lst.stdout + cp_lst.stderr)
            dl_after = d_lst.read_text(encoding="utf-8")
            sl_after = s_lst.read_text(encoding="utf-8")
            # Range + conjunction list fully remapped ({4:1, 1:2, 2:3, 3:4, 5:5})
            self.assertIn("First Supplementary Table 1, then (Supplementary Tables 2–3 and 1) and Supplementary Table 4.", dl_after)
            # Dotted subsections + S-prefix + §2.1 remapped ({2:1, 3:2, 1:3}) while prose decimals after comma stay intact
            self.assertIn("Supplementary Notes 1.1 and 2.1, Notes S1.1 and S2.1, see §1.1, then Supplementary Note 3.", dl_after)
            self.assertIn("In Supplementary Note 1.1, 0.05 was used and in Supplementary Note 3.2, 2.5 mg/kg was given.", dl_after)
            # Inline HTML comment guards protected CI and external cross-ref, and remapped heading
            self.assertIn("Median 88 <!-- chk --> [82, 94], 95% CI <!-- note --> [2, 3], Gayoso et al.'s <!-- ok --> Supplementary Note 2.", dl_after)
            self.assertIn("<!-- cmt -->### Section 1.1 Sub", sl_after)
            # Wrapped 2024. stayed attached to Smith (now Ref 2)
            self.assertIn("2. Smith, J. et al. Title.\n   2024. Nature 625, 100–110.", dl_after)
            # Second PLOS pass idempotency on split range (`S1–S3 and S5 Tables`) and comma-only PLOS lists (`S1, S2 Tables`, `S1–S2, S4 Tables`)
            d_plos = root / "plos_d.md"
            s_plos = root / "plos_s.md"
            d_plos.write_text("# P\n\n## Results\nFirst S2 Table, then S1, S2 Tables, S1–S2, S4 Tables, S1–S3 and S5 Tables, and S3 Table.\n", encoding="utf-8")
            s_plos.write_text("# SI\n\n" + "\n\n".join(f"### S{i} Table | T{i}\n\n| A |\n|---|\n| {i} |" for i in range(1, 6)) + "\n", encoding="utf-8")
            cp_p1 = preview_fixture("renumber", "--draft", str(d_plos), "--supp", str(s_plos), "--supp-tables", "--json")
            self.assertEqual(cp_p1.returncode, 0, cp_p1.stdout + cp_p1.stderr)
            dp_after = d_plos.read_text(encoding="utf-8")
            # Mapping: 2->1, 1->2, 4->3, 3->4, 5->5 -> S1, S2 becomes S1, S2 (or S1 and S2); S1–S2, S4 becomes S1–S3; S1–S3 and S5 becomes S1, S2, S4, S5 -> S1, S2, S4, and S5
            self.assertNotIn("S1, S1 Tables", dp_after)
            self.assertIn("First S1 Table,", dp_after)
            cp_p2 = preview_fixture("renumber", "--draft", str(d_plos), "--supp", str(s_plos), "--supp-tables", "--json")
            self.assertEqual(cp_p2.returncode, 0)
            self.assertEqual(json.loads(cp_p2.stdout)["supp_tables"]["status"], "already_sequential")

    def test_v0112_reordering_safety_numeric_gfm_bibtex_telemetry_and_convergence_guards(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # 1. Identity-mapped out-of-order Supplementary Notes still physically reorder, while child sub-bullets/unattached tables do NOT detach
            d_id = root / "id_d.md"
            s_id = root / "id_s.md"
            d_id.write_text("# Study\n\n## Results\nSee Supplementary Note 1 then Supplementary Note 2.\n", encoding="utf-8")
            s_id.write_text(
                "# SI\n\n"
                "- **Supplementary Note 2 |** Second\n"
                "- **Supplementary Note 1 |** First\n"
                "  - 1.1 Child sub-bullet stays attached\n\n"
                "## Supplementary Note 2 | Second\nBody 2.\n\n"
                "## Supplementary Note 1 | First\nBody 1.\n",
                encoding="utf-8",
            )
            cp_id = preview_fixture("renumber", "--draft", str(d_id), "--supp", str(s_id), "--supp-notes", "--json")
            self.assertEqual(cp_id.returncode, 0, cp_id.stdout + cp_id.stderr)
            self.assertTrue(json.loads(cp_id.stdout)["supp_notes"]["reordered_sections"])
            sid_after = s_id.read_text(encoding="utf-8")
            self.assertLess(sid_after.index("## Supplementary Note 1 | First"), sid_after.index("## Supplementary Note 2 | Second"))
            # TOC bullet run with trailing child sub-bullet was NOT reordered (no detachment)
            self.assertIn("- **Supplementary Note 1 |** First\n  - 1.1 Child sub-bullet stays attached", sid_after)

            # Bold caption run followed by an unattached GFM table (>1 blank line) skips reordering safely
            d_bc = root / "bc_d.md"
            s_bc = root / "bc_s.md"
            d_bc.write_text("# S\n\n## Results\nSee Supplementary Table 2 then Supplementary Table 1.\n", encoding="utf-8")
            s_bc.write_text(
                "# SI\n\n"
                "**Supplementary Table 1 | First.**\n\n"
                "**Supplementary Table 2 | Second.**\n\n\n"
                "| Col |\n|---|\n| 2 |\n",
                encoding="utf-8",
            )
            cp_bc = preview_fixture("renumber", "--draft", str(d_bc), "--supp", str(s_bc), "--supp-tables", "--json")
            self.assertEqual(cp_bc.returncode, 0, cp_bc.stdout + cp_bc.stderr)
            self.assertFalse(json.loads(cp_bc.stdout)["supp_tables"]["reordered_sections"])

            # 2. APA leading decimals, 10%-20% dash normalization, GFM table followed by comment/placeholder, BibTeX {{...}} in References, Pandoc div, Chromosome/Patient citations, venue telemetry
            d_num = root / "num_d.md"
            nums_f = root / "numbers.json"
            nums_f.write_text(json.dumps({"n": 100}), encoding="utf-8")
            d_num.write_text(
                "# Short Concise Title\n\n"
                "## Abstract\nSummary sentence here.\n\n"
                "## Results\n\n"
                "### First declarative claim heading\n"
                "Effect was r = .84 (p < .001, range 10%-20%) on Chromosome 2 [1–3] and Patient 2 [1, 3].\n"
                "In Supplementary Note 1.1, 3.5% of cells changed and 0.05 was used.\n"
                "::: {.callout title=\"See [2]\"}\n"
                "Callout text.\n"
                ":::\n\n"
                "| A | B | C |\n"
                "| --- | --- | --- |\n"
                "| 1 | 2 | 3 |\n"
                "<!-- end table -->\n"
                "<!-- FIGURE-PLACEHOLDER: Fig. 1 | status: pending-render -->\n"
                "**Fig. 1 | Main result.**\n"
                "- **Panel a:** Plot.\n"
                "- **Draft legend:** **a**, Summary of Fig. 1a.\n"
                "<!-- /FIGURE-PLACEHOLDER -->\n\n"
                "**Supplementary Note 1 | Orphan.** Uncited note caption.\n\n"
                "## Online Methods\nMethod cites [4].\n\n"
                "## References\n\n"
                "1. Alpha {{Homo sapiens}} study.\n"
                "2. Beta study.\n"
                "   {{DNA}} wrapped title.\n"
                "3. Gamma study.\n"
                "4. Delta methods ref.\n",
                encoding="utf-8",
            )
            cp_pf = run_cli("preflight", "--draft", str(d_num), "--numbers", str(nums_f), "--json")
            self.assertEqual(cp_pf.returncode, 0, cp_pf.stdout + cp_pf.stderr)
            pf_j = json.loads(cp_pf.stdout)
            wc = pf_j["word_counts"]
            self.assertEqual(wc["title_chars"], len("Short Concise Title"))
            self.assertEqual(wc["results_subheading_count"], 1)
            self.assertEqual(wc["results_subheading_max_chars"], len("First declarative claim heading"))
            self.assertEqual(wc["main_ref_count"], 3)
            self.assertEqual(wc["total_ref_count"], 4)

            bk_num = root / "bk_num"
            self.assertEqual(run_cli("snapshot", "--files", str(d_num), "--out", str(bk_num)).returncode, 0)
            # 10%-20% -> 10%–20% passes strict-no-numeric-change
            d_num.write_text(d_num.read_text(encoding="utf-8").replace("10%-20%", "10%–20%"), encoding="utf-8")
            self.assertEqual(run_cli("audit-diff", "--before", str(bk_num), "--draft", str(d_num), "--strict-no-numeric-change").returncode, 0)
            # Mutating prose decimal after dotted Note (3.5% -> 9.9%) MUST also fail strict-no-numeric-change
            d_num_orig = d_num.read_text(encoding="utf-8")
            d_num.write_text(d_num_orig.replace("3.5%", "9.9%"), encoding="utf-8")
            cp_dec = run_cli("audit-diff", "--before", str(bk_num), "--draft", str(d_num), "--strict-no-numeric-change", "--json")
            self.assertEqual(cp_dec.returncode, 1)
            self.assertIn("3.5%", json.loads(cp_dec.stdout)["numeric_diff"]["unaccounted_dropped_tokens"])
            self.assertIn("9.9%", json.loads(cp_dec.stdout)["numeric_diff"]["added_tokens"])
            d_num.write_text(d_num_orig, encoding="utf-8")
            # Mutating APA leading decimal .84 -> .91 MUST fail strict-no-numeric-change
            d_num.write_text(d_num.read_text(encoding="utf-8").replace("r = .84", "r = .91"), encoding="utf-8")
            cp_fail = run_cli("audit-diff", "--before", str(bk_num), "--draft", str(d_num), "--strict-no-numeric-change", "--json")
            self.assertEqual(cp_fail.returncode, 1)
            self.assertIn("0.84", json.loads(cp_fail.stdout)["numeric_diff"]["unaccounted_dropped_tokens"])
            self.assertIn("0.91", json.loads(cp_fail.stdout)["numeric_diff"]["added_tokens"])

            # 3. CI Python 3.9 + convergence/flag skill guards
            ci_txt = (PLUGIN_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
            self.assertIn('"3.9"', ci_txt)
            self.assertIn("Zero recommendations", (PLUGIN_ROOT / "skills" / "ms-open" / "SKILL.md").read_text(encoding="utf-8"))
            self.assertIn("0-Active-Card Convergence Exit", (PLUGIN_ROOT / "skills" / "ms-studio" / "SKILL.md").read_text(encoding="utf-8"))
            syn_txt = (PLUGIN_ROOT / "skills" / "ms-synthesize" / "SKILL.md").read_text(encoding="utf-8")
            for tok in ("--strict-crossrefs", "sequential_order_issues", "--active-only", "--allow-spelling"):
                self.assertIn(tok, syn_txt)
            rc_txt = (PLUGIN_ROOT / "shared" / "references" / "report_contract.md").read_text(encoding="utf-8")
            for tok in ("INTENTIONALLY_DEFERRED_R1", "PRE_FREEZE_RENDER_LOCK", "AUTHOR_SIGNOFF_ONLY", "SETTLED_DECISIONS"):
                self.assertIn(tok, rc_txt)

    def test_v0112_non_md_supp_refs_companions_in_audit_diff(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft_v2.md"
            ed_png = root / "Extended_Data_Fig1.png"
            supp_xlsx = root / "Supplementary_Tables.xlsx"
            supp_csv = root / "Supp_Table_1.csv"
            refs_bib = root / "references.bib"
            draft.write_text("# Clean Study\n\n## Results\nMetric was 0.85 [1].\n\n## References\n\n1. Ref A.\n", encoding="utf-8")
            ed_png.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\xff\xfe")
            supp_xlsx.write_bytes(b"PK\x03\x04\x14\x00\xff\xfe\x00binary")
            supp_csv.write_text("id,val\n1,99999\n", encoding="utf-8")
            refs_bib.write_text("@article{ref1, title={Test}, year={2025}}\n", encoding="utf-8")
            bk = root / "bk"
            self.assertEqual(
                run_cli("snapshot", "--files", str(ed_png), str(supp_xlsx), str(supp_csv), str(refs_bib), str(draft), "--out", str(bk)).returncode,
                0,
            )
            # Mutating non-Markdown Supp_Table_1.csv must NOT trigger UnicodeDecodeError or pollute Markdown numeric_diff
            supp_csv.write_text("id,val\n1,88888\n", encoding="utf-8")
            cp_no_draft = run_cli("audit-diff", "--before", str(bk), "--strict-no-numeric-change", "--json")
            self.assertEqual(cp_no_draft.returncode, 0, cp_no_draft.stdout + cp_no_draft.stderr)
            self.assertEqual(Path(json.loads(cp_no_draft.stdout)["preflight"]["draft"]).name, "draft_v2.md")
            cp_with_draft = run_cli("audit-diff", "--before", str(bk), "--draft", str(draft), "--strict-no-numeric-change", "--json")
            self.assertEqual(cp_with_draft.returncode, 0, cp_with_draft.stdout + cp_with_draft.stderr)

    def test_v0112_compare_runs_active_only_skips_archived_empty_runs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            reports_root = root / "manuscript_reports"
            reports_root.mkdir()
            # Run 1: archived only (no active *.md)
            r_arch = reports_root / "2026-12-09_090000_antigravity_gemini-3.1-pro"
            (r_arch / "history" / "round_20261209_100000_wave1").mkdir(parents=True)
            (r_arch / "run_meta.json").write_text(json.dumps({"run_id": r_arch.name, "agent": "antigravity", "model": "gemini-3.1-pro"}), encoding="utf-8")
            sha = "a" * 64
            rep_body = (
                f"---\nskill: ms-open\ngenerated_at: \"2026-12-09T09:00:00Z\"\n"
                f"manuscript_files:\n  - draft.md\nmanuscript_sha256:\n  draft.md: \"{sha}\"\n"
                f"target_venue: \"Nature Methods\"\nself_review_status: PASSED\nrecommendation_count: 0\n---\n\n"
                f"## Recommendations\nNo changes recommended.\n\n## Self-Review Audit Log\n- **Verifier:** research\n"
            )
            (r_arch / "history" / "round_20261209_100000_wave1" / "11_open_review.md").write_text(rep_body, encoding="utf-8")

            # When all runs are archived, --reports-root --active-only returns 0 runs (no empty rows)
            cp0 = run_cli("compare-runs", "--reports-root", str(reports_root), "--active-only", "--json")
            self.assertEqual(cp0.returncode, 0, cp0.stdout + cp0.stderr)
            self.assertEqual(json.loads(cp0.stdout)["run_count"], 0)

            # Adding 1 active run yields run_count == 1 under --active-only (ignoring archived Run 1)
            r_act = reports_root / "2026-12-12_100000_claude_claude-opus-4-6"
            r_act.mkdir()
            (r_act / "run_meta.json").write_text(json.dumps({"run_id": r_act.name, "agent": "claude", "model": "claude-opus-4-6"}), encoding="utf-8")
            (r_act / "11_open_review.md").write_text(rep_body, encoding="utf-8")
            cp1 = run_cli("compare-runs", "--reports-root", str(reports_root), "--active-only", "--json")
            self.assertEqual(cp1.returncode, 0, cp1.stdout + cp1.stderr)
            d1 = json.loads(cp1.stdout)
            self.assertEqual(d1["run_count"], 1)
            self.assertEqual(d1["runs"][0]["run_id"], r_act.name)

            # Explicit --run still inspects archived run even with --active-only
            cp_exp = run_cli("compare-runs", "--run", str(r_arch), "--active-only", "--json")
            self.assertEqual(cp_exp.returncode, 0)
            self.assertEqual(json.loads(cp_exp.stdout)["run_count"], 1)

    def test_renumber_prints_compact_citation_remap(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text(
                "# Title\n\n## Introduction\n"
                "First [1], then moved [5], then block [2, 3, 4], then tail [7, 8, 9].\n\n"
                "## References\n"
                "1. Ref one.\n"
                "2. Ref two.\n"
                "3. Ref three.\n"
                "4. Ref four.\n"
                "5. Ref five.\n"
                "7. Ref seven.\n"
                "8. Ref eight.\n"
                "9. Ref nine.\n",
                encoding="utf-8",
            )
            cp = run_cli("renumber", "--draft", str(draft), "--citations", "--dry-run")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            self.assertIn("Citations to inspect: 7/8 entries would change (2-4->3-5, 5->2, 7-9->6-8).", cp.stdout)

    def test_audit_diff_separates_vanished_vs_count_reduced_numbers(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            bk = root / "bk"
            draft.write_text(
                "# Title\n\n## Results\n"
                "Repeated effect 0.842 and vanished value 0.193.\n\n"
                "## Methods\n"
                "Echoed effect 0.842 in methods.\n",
                encoding="utf-8",
            )
            self.assertEqual(run_cli("snapshot", "--files", str(draft), "--out", str(bk)).returncode, 0)
            # Prune the duplicate 0.842 (still present in Results) and drop 0.193 completely
            draft.write_text(
                "# Title\n\n## Results\n"
                "Repeated effect 0.842.\n\n"
                "## Methods\n"
                "Methods without echoed metric.\n",
                encoding="utf-8",
            )
            cp_json = run_cli("audit-diff", "--before", str(bk), "--draft", str(draft), "--json")
            self.assertEqual(cp_json.returncode, 0, cp_json.stdout + cp_json.stderr)
            nd = json.loads(cp_json.stdout)["numeric_diff"]
            self.assertEqual(nd["unaccounted_dropped_tokens"], {"0.842": 1, "0.193": 1})
            self.assertEqual(nd["vanished_dropped_tokens"], {"0.193": 1})
            self.assertEqual(nd["count_reduced_dropped_tokens"], {"0.842": 1})

            cp_txt = run_cli("audit-diff", "--before", str(bk), "--draft", str(draft))
            self.assertEqual(cp_txt.returncode, 0, cp_txt.stdout + cp_txt.stderr)
            self.assertIn("unaccounted_drops=2 (vanished=1, still_present_dedup=1)", cp_txt.stdout)
            self.assertIn("Vanished numbers (0 remaining in draft/supp): {'0.193': 1}", cp_txt.stdout)
            self.assertIn("Count-reduced numbers (still present elsewhere): {'0.842': 1}", cp_txt.stdout)

            # --strict-no-numeric-change still blocks on BOTH vanished and count-reduced drops
            cp_strict = run_cli("audit-diff", "--before", str(bk), "--draft", str(draft), "--strict-no-numeric-change")
            self.assertEqual(cp_strict.returncode, 1)

            # Also verify count-reduced-only (vanished == 0) STILL fails --strict-no-numeric-change
            draft.write_text(
                "# Title\n\n## Results\n"
                "Repeated effect 0.842 and preserved value 0.193.\n\n"
                "## Methods\n"
                "Methods without echoed metric.\n",
                encoding="utf-8",
            )
            cp_cr = run_cli("audit-diff", "--before", str(bk), "--draft", str(draft), "--json")
            self.assertEqual(cp_cr.returncode, 0, cp_cr.stdout + cp_cr.stderr)
            nd_cr = json.loads(cp_cr.stdout)["numeric_diff"]
            self.assertEqual(nd_cr["vanished_dropped_tokens"], {})
            self.assertEqual(nd_cr["count_reduced_dropped_tokens"], {"0.842": 1})
            cp_cr_strict = run_cli("audit-diff", "--before", str(bk), "--draft", str(draft), "--strict-no-numeric-change")
            self.assertEqual(cp_cr_strict.returncode, 1)

    def test_density_offload_contract_sync(self) -> None:
        wc = (PLUGIN_ROOT / "shared" / "references" / "writing_contract.md").read_text(encoding="utf-8")
        prune = (PLUGIN_ROOT / "skills" / "ms-prune" / "SKILL.md").read_text(encoding="utf-8")
        struct = (PLUGIN_ROOT / "skills" / "ms-structure" / "SKILL.md").read_text(encoding="utf-8")
        synth = (PLUGIN_ROOT / "skills" / "ms-synthesize" / "SKILL.md").read_text(encoding="utf-8")
        figs = (PLUGIN_ROOT / "skills" / "ms-figures" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("nums/sent >= 2.5", wc)
        self.assertIn("No automatic transfer", wc)
        self.assertIn("--strict-no-numeric-change", wc)
        self.assertIn("No Telegraphic Compression", wc)
        self.assertNotIn("at most 1 headline metric", wc)
        self.assertIn("verbatim additive entries/tables only", wc)
        self.assertIn("count_reduced_dropped_tokens", wc)
        self.assertIn("count_reduced_dropped_tokens", synth)
        self.assertNotIn("Blind Cold-Reader Auditor", synth)
        self.assertIn("Whole-manuscript retest after prose changes", synth)
        self.assertIn("inline excerpt", synth)
        self.assertIn("pre-edit snapshotted", synth)
        self.assertIn("approved lossless moves", synth)
        self.assertIn("build-spec bullets", synth)
        self.assertIn("One visual question per Main panel", figs)
        self.assertIn("disposition tier", prune)
        self.assertIn("adjudication.md", struct)
        self.assertIn("adjudication.md", prune)
        self.assertIn("`LOW_POWER_OR_UNRELIABLE`, `OFF_STORY`, and `DENSITY_OVERLOAD`", prune)
        self.assertIn("[writing_contract.md](../../shared/references/writing_contract.md)", prune)
        self.assertIn("[writing_contract.md](../../shared/references/writing_contract.md)", struct)

    def test_style_diagnostics_excludes_display_refs_from_nums_per_sentence(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            draft = Path(td) / "draft.md"
            draft.write_text(
                "# Title\n\n## Results\n"
                "Model accuracy improved by 12.5% (Fig. 1a; Extended Data Fig. 2b; "
                "Table 1; Supplementary Tables 3, 4; Supplementary Notes 5 and 6; "
                "Supplementary Note 1.2; Eqs. 1 and 2) [1–3]. "
                "In Table 1, 120 genomes exceeded 0.05 while we note 3 caveats in each table 12 rows.\n\n"
                "## References\n1. A.\n2. B.\n3. C.\n",
                encoding="utf-8",
            )
            cp = run_cli("preflight", "--draft", str(draft), "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            payload = json.loads(cp.stdout)
            sd = payload["STYLE_DIAGNOSTICS"]
            # Sent 1 has 1 data number (12.5%); Sent 2 has 4 data numbers (120, 0.05, 3, 12) -> mean = 2.5
            self.assertEqual(sd["sentence_count"], 2)
            self.assertEqual(sd["nums_per_sentence"], 2.5)
            self.assertTrue(payload["HARD_INVARIANTS"]["passed"])
            self.assertTrue(
                any("High Main Body numeric density (nums/sent=2.50 >= 2.5)" in w for w in payload["HARD_INVARIANTS"]["warnings"]),
                payload["HARD_INVARIANTS"]["warnings"],
            )

    def test_preflight_and_audit_diff_density_warning_threshold(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            bk = root / "bk"
            # Below threshold (< 2.5): 2 numbers across 2 sentences -> nums/sent = 1.0 (no density warning)
            draft.write_text(
                "# Study\n\n## Results\nAccuracy rose by 12.5% across cohorts [1]. Control precision stayed at 0.80.\n\n## References\n1. Ref.\n",
                encoding="utf-8",
            )
            cp_low = run_cli("preflight", "--draft", str(draft), "--json")
            self.assertEqual(cp_low.returncode, 0, cp_low.stdout + cp_low.stderr)
            hi_low = json.loads(cp_low.stdout)["HARD_INVARIANTS"]
            self.assertTrue(hi_low["passed"])
            self.assertFalse(any("High Main Body numeric density" in w for w in hi_low["warnings"]), hi_low["warnings"])

            # Snapshot before bumping density >= 2.5 -> audit-diff must emit non-blocking [WARN]
            cp_snap = run_cli("snapshot", "--files", str(draft), "--out", str(bk))
            self.assertEqual(cp_snap.returncode, 0, cp_snap.stdout + cp_snap.stderr)
            draft.write_text(
                "# Study\n\n## Results\nAccuracy rose from 0.61 to 0.78 across 120 samples with 14 controls (0.01) [1]. "
                "Control precision stayed at 0.80 across 30 sites and 5 strata.\n\n## References\n1. Ref.\n",
                encoding="utf-8",
            )
            cp_high = run_cli("preflight", "--draft", str(draft))
            self.assertEqual(cp_high.returncode, 0, cp_high.stdout + cp_high.stderr)
            self.assertIn("[WARN]    High Main Body numeric density", cp_high.stdout)
            cp_ad = run_cli("audit-diff", "--before", str(bk), "--draft", str(draft), "--json")
            self.assertEqual(cp_ad.returncode, 0, cp_ad.stdout + cp_ad.stderr)
            ad_payload = json.loads(cp_ad.stdout)
            self.assertTrue(ad_payload["passed"])
            hi_ad = ad_payload["preflight"]["HARD_INVARIANTS"]
            self.assertTrue(hi_ad["passed"])
            self.assertEqual(hi_ad["format_warnings"], [])
            self.assertTrue(
                any("High Main Body numeric density" in w for w in hi_ad["warnings"]),
                hi_ad["warnings"],
            )

    def test_style_diagnostics_masks_code_urls_templates_and_excludes_zero_body_refs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # 1) Inline code, bare URLs, and {{template:fmt}} must not inflate nums/sent or prose_em_dashes.
            draft = root / "draft.md"
            draft.write_text(
                "# Study\n\n## Results\n"
                "We ran `tool --threads 8 --min-len 100 — demo` on 12 cohorts and deposited data at "
                "https://doi.org/10.1038/s41592-025-02612-3.\n"
                "We analyzed {{n_genomes_2025:0.2f}} genomes across {{n_cohorts_v2}} cohorts with $P = 0.001$.\n",
                encoding="utf-8",
            )
            cp = run_cli("preflight", "--draft", str(draft), "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            payload = json.loads(cp.stdout)
            sd = payload["STYLE_DIAGNOSTICS"]
            # Sent 1 has 1 data number (12); Sent 2 has 1 data number (0.001) -> mean = 1.0, 0 prose em dashes
            self.assertEqual(sd["prose_em_dashes"], 0)
            self.assertEqual(sd["nums_per_sentence"], 1.0)
            self.assertFalse(
                any("High Main Body numeric density" in w for w in payload["HARD_INVARIANTS"]["warnings"]),
                payload["HARD_INVARIANTS"]["warnings"],
            )

            # 2) Abstract + Methods + References stub (Main Body = 0w) must NOT fire density warning or ingest refs.
            stub = root / "stub.md"
            stub.write_text(
                "# Stub\n\n## Abstract\n\nBrief summary.\n\n<!-- END-ABSTRACT -->\n\n"
                "## Methods\n\nRun with parameters 1, 2, 3, 4, 5, 6.\n\n"
                "## References\n\n1. Doe, J. Paper (2025) 10, 100-110.\n2. Roe, R. Study (2026) 20, 200-220.\n",
                encoding="utf-8",
            )
            cp_stub = run_cli("preflight", "--draft", str(stub), "--json")
            self.assertEqual(cp_stub.returncode, 0, cp_stub.stdout + cp_stub.stderr)
            p_stub = json.loads(cp_stub.stdout)
            self.assertEqual(p_stub["word_counts"]["main_body_words"], 0)
            self.assertFalse(
                any("High Main Body numeric density" in w for w in p_stub["HARD_INVARIANTS"]["warnings"]),
                p_stub["HARD_INVARIANTS"]["warnings"],
            )

            # 3) Unsnapshotted modified Supplement warns cleanly without bogus "vs snapshot" dash delta.
            bk = root / "bk"
            supp = root / "SUPPLEMENTARY.md"
            supp.write_text("# SI\n\n## Supplementary Note 1\n\nArchival—note with 42.\n", encoding="utf-8")
            cp_snap = run_cli("snapshot", "--files", str(draft), "--out", str(bk))
            self.assertEqual(cp_snap.returncode, 0, cp_snap.stdout + cp_snap.stderr)
            # Touch supp mtime slightly after snapshot without adding it to snapshot
            supp.write_text("# SI\n\n## Supplementary Note 1\n\nArchival—note with 42 and 99.\n", encoding="utf-8")
            st_s = supp.stat()
            os.utime(supp, (st_s.st_atime + 5, st_s.st_mtime + 5))
            cp_ad = run_cli("audit-diff", "--before", str(bk), "--draft", str(draft), "--supp", str(supp), "--json")
            self.assertEqual(cp_ad.returncode, 0, cp_ad.stdout + cp_ad.stderr)
            ad_warns = json.loads(cp_ad.stdout)["preflight"]["HARD_INVARIANTS"]["warnings"]
            self.assertTrue(any("without being included in 'snapshot --files'" in w for w in ad_warns), ad_warns)
            self.assertFalse(any("prose em dash(es) vs snapshot" in w for w in ad_warns), ad_warns)

            # 4) parse_report rejects non-string/blank manuscript_files entries.
            bad_rep = root / "02_structure_cohesion.md"
            bad_rep.write_text(
                "---\nskill: ms-structure\nrun_id: r1\nagent: codex\nmodel: m\ncreated_at: 2026-01-01T00:00:00Z\n"
                "manuscript_files: [123]\nmanuscript_sha256:\n  draft.md: " + ("a" * 64) + "\n"
                "self_review_status: pass\nrecommendation_count: 0\n---\n\n## Executive Summary\nOk.\n\n## Self-Review Audit Log\nOk.\n",
                encoding="utf-8",
            )
            cp_val = run_cli("validate", str(bad_rep))
            self.assertEqual(cp_val.returncode, 1)
            self.assertIn("non-empty YAML list of non-empty strings", cp_val.stdout + cp_val.stderr)


class TestWholePluginHardeningAudit(unittest.TestCase):
    def test_report_tools_cli_subprocess_smoke(self) -> None:
        cp_help = subprocess.run(
            [sys.executable, str(REPORT_TOOLS), "--help"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(cp_help.returncode, 0, cp_help.stderr)
        self.assertIn("preflight", cp_help.stdout)
        self.assertIn("renumber", cp_help.stdout)

        # A4: top-level --help documents all read-only preflight-verified families for renumber
        self.assertIn(
            "Main/Extended Data/Supplementary Figures and Main/Extended Data Tables",
            " ".join(cp_help.stdout.split()),
        )

        with tempfile.TemporaryDirectory() as td:
            draft = Path(td) / "draft.md"
            draft.write_text("# Study\n\n## Results\nValue 42.1% [1].\n\n## References\n1. Ref A.\n", encoding="utf-8")
            cp_pf = subprocess.run(
                [sys.executable, str(REPORT_TOOLS), "preflight", "--draft", str(draft), "--json"],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(cp_pf.returncode, 0, cp_pf.stderr)
            self.assertTrue(json.loads(cp_pf.stdout)["HARD_INVARIANTS"]["passed"])

    def test_b1_untouched_unsnapshotted_supp_and_draft_vanished_zero(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            supp = root / "SUPPLEMENTARY.md"
            draft.write_text("# Study\n\n## Results\nOffloaded metric 0.842 and kept 0.193 (Supplementary Note 1).\n", encoding="utf-8")
            supp.write_text("## Supplementary Note 1\nFull detail retains 0.842 and 0.777.\n", encoding="utf-8")
            old_ts = supp.stat().st_mtime - 60
            os.utime(supp, (old_ts, old_ts))

            bk = root / "bk"
            self.assertEqual(run_cli("snapshot", "--files", str(draft), "--out", str(bk)).returncode, 0)
            # Offload 0.842 from Main Text while untouched supp still holds 0.842 verbatim
            draft.write_text("# Study\n\n## Results\nKept 0.193 (Supplementary Note 1).\n", encoding="utf-8")
            cp = run_cli("audit-diff", "--before", str(bk), "--draft", str(draft), "--supp", str(supp), "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            nd = json.loads(cp.stdout)["numeric_diff"]
            self.assertEqual(nd["unaccounted_dropped_tokens"], {"0.842": 1})
            self.assertEqual(nd["vanished_dropped_tokens"], {})
            self.assertEqual(nd["count_reduced_dropped_tokens"], {"0.842": 1})
            # --strict-no-numeric-change still fails because net count dropped
            self.assertEqual(
                run_cli("audit-diff", "--before", str(bk), "--draft", str(draft), "--supp", str(supp), "--strict-no-numeric-change").returncode,
                1,
            )

            # Symmetric untouched un-snapshotted --draft case
            draft2 = root / "draft2.md"
            supp2 = root / "supp2.md"
            draft2.write_text("# Study\n\n## Results\nShared metric 0.777 (Supplementary Note 1).\n", encoding="utf-8")
            os.utime(draft2, (old_ts, old_ts))
            supp2.write_text("## Supplementary Note 1\nEchoed 0.777 and extra 0.555.\n", encoding="utf-8")
            bk2 = root / "bk2"
            self.assertEqual(run_cli("snapshot", "--files", str(supp2), "--out", str(bk2)).returncode, 0)
            supp2.write_text("## Supplementary Note 1\nExtra 0.555.\n", encoding="utf-8")
            cp2 = run_cli("audit-diff", "--before", str(bk2), "--draft", str(draft2), "--supp", str(supp2), "--json")
            self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)
            nd2 = json.loads(cp2.stdout)["numeric_diff"]
            self.assertEqual(nd2["vanished_dropped_tokens"], {})
            self.assertEqual(nd2["count_reduced_dropped_tokens"], {"0.777": 1})

    def test_c1_same_basename_supps_and_supp_dedup_in_preflight_and_audit_diff(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            p1, p2 = root / "p1", root / "p2"
            p1.mkdir()
            p2.mkdir()
            (p1 / "fig_p1.png").write_bytes(b"png1")
            (p2 / "fig_p2.png").write_bytes(b"png2")
            s1 = p1 / "supplement.md"
            s2 = p2 / "supplement.md"
            s1.write_text(
                "# Part 1\n\n"
                "<!-- FIGURE-PLACEHOLDER: Supplementary Fig. 1 | status: pending-render -->\n"
                "**Supplementary Fig. 1 | First supp figure.**\n"
                "- **Panel a:** TODO: add scale bar.\n"
                "- **Draft legend:** **a**, Summary.\n"
                "<!-- /FIGURE-PLACEHOLDER -->\n\n"
                "![Part 1](fig_p1.png)\n",
                encoding="utf-8",
            )
            s2.write_text(
                "# Part 2\n\n"
                "Prose paragraph in part 2 with metric 11.1.\n\n"
                "![Part 2](fig_p2.png)\n\n"
                "<!-- FIGURE-PLACEHOLDER: Supplementary Fig. 2 | status: pending-render -->\n"
                "**Supplementary Fig. 2 | Second supp figure.**\n"
                "- **Panel b:** Clean plot.\n"
                "- **Draft legend:** **b**, Summary.\n"
                "<!-- /FIGURE-PLACEHOLDER -->\n",
                encoding="utf-8",
            )
            draft = root / "draft.md"
            draft.write_text(
                "# Study\n\n## Results\nSee Supplementary Fig. 1a and Supplementary Fig. 2b [1].\n\n## References\n1. Ref A.\n",
                encoding="utf-8",
            )
            # Duplicate --supp, --supp equal to --draft, --refs equal to --draft, plus same-basename p1/p2 supps
            cp_pf = run_cli(
                "preflight", "--draft", str(draft),
                "--supp", str(s1), "--supp", str(s2), "--supp", str(s1), "--supp", str(draft),
                "--refs", str(draft), "--strict-crossrefs", "--json",
            )
            self.assertEqual(cp_pf.returncode, 0, cp_pf.stdout + cp_pf.stderr)
            res = json.loads(cp_pf.stdout)
            self.assertTrue(res["HARD_INVARIANTS"]["passed"], res["HARD_INVARIANTS"]["blockers"])
            self.assertEqual(res["HARD_INVARIANTS"]["warnings"], [])
            self.assertEqual(len(res["PLACEHOLDER_STATUS"]["pending_figure_placeholders"]), 2)

            bk = root / "bk"
            self.assertEqual(run_cli("snapshot", "--files", str(draft), str(s1), str(s2), "--out", str(bk)).returncode, 0)
            cp_ad = run_cli(
                "audit-diff", "--before", str(bk), "--draft", str(draft),
                "--supp", str(s1), "--supp", str(s2), "--supp", str(s1), "--supp", str(draft),
                "--refs", str(draft), "--strict-no-numeric-change", "--strict-crossrefs", "--json",
            )
            self.assertEqual(cp_ad.returncode, 0, cp_ad.stdout + cp_ad.stderr)
            self.assertEqual(json.loads(cp_ad.stdout)["preflight"]["HARD_INVARIANTS"]["warnings"], [])

    def test_c2_non_destructive_snapshot_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            supp = root / "supp.md"
            bk = root / "bk"
            draft.write_text("v1 content\n", encoding="utf-8")
            supp.write_text("supp v1\n", encoding="utf-8")
            self.assertEqual(run_cli("snapshot", "--files", str(draft), "--out", str(bk)).returncode, 0)
            orig_manifest = (bk / "manifest.json").read_text(encoding="utf-8")

            draft.write_text("v2 content\n", encoding="utf-8")
            real_copy2 = ms_reports.shutil.copy2
            calls = {"n": 0}

            def _flaky_copy2(src: Any, dst: Any, *a: Any, **kw: Any) -> Any:
                calls["n"] += 1
                if calls["n"] == 2:
                    raise OSError("simulated disk full")
                return real_copy2(src, dst, *a, **kw)

            with mock.patch.object(ms_reports.shutil, "copy2", side_effect=_flaky_copy2):
                cp_fail = run_cli("snapshot", "--files", str(draft), str(supp), "--out", str(bk), "--overwrite")
            self.assertEqual(cp_fail.returncode, 1)
            self.assertIn("ERROR:", cp_fail.stderr)
            # Previous backup & manifest remain intact and no temp staging dirs left behind
            self.assertEqual((bk / "manifest.json").read_text(encoding="utf-8"), orig_manifest)
            self.assertEqual((bk / "files" / "00_draft.md").read_text(encoding="utf-8"), "v1 content\n")
            self.assertFalse(any(p.name.startswith(".files.") for p in bk.iterdir()))
            # Previous snapshot still restores v1 cleanly
            self.assertEqual(run_cli("restore", "--backup", str(bk)).returncode, 0)
            self.assertEqual(draft.read_text(encoding="utf-8"), "v1 content\n")

    def test_b3_placeholder_title_and_draft_legend_leak_checks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            d_bad = root / "bad.md"
            d_bad.write_text(
                "# Study\n\n## Results\nSee Fig. 1a.\n\n"
                "<!-- FIGURE-PLACEHOLDER: Fig. 1 | status: pending-render -->\n"
                "**Fig. 1 | Summary [TODO: finalize title].**\n"
                "- **Panel a:** TODO: add scale bar and TBD colors.\n"
                "- **Draft legend:** **a**, Metric [CITE] with [AUTHOR TO INSERT: n].\n"
                "<!-- /FIGURE-PLACEHOLDER -->\n",
                encoding="utf-8",
            )
            cp_bad = run_cli("preflight", "--draft", str(d_bad), "--json")
            self.assertEqual(cp_bad.returncode, 1)
            res_bad = json.loads(cp_bad.stdout)
            blockers_txt = "\n".join(res_bad["HARD_INVARIANTS"]["blockers"])
            warns_txt = "\n".join(res_bad["HARD_INVARIANTS"]["warnings"])
            self.assertIn("[TODO: finalize title]", blockers_txt)
            self.assertIn("[CITE]", blockers_txt)
            self.assertNotIn("TBD", blockers_txt)
            self.assertIn("[AUTHOR TO INSERT: n]", warns_txt)

            d_ok = root / "ok.md"
            d_ok.write_text(
                "# Study\n\n## Results\nSee Fig. 1a.\n\n"
                "<!-- FIGURE-PLACEHOLDER: Fig. 1 | status: pending-render -->\n"
                "**Fig. 1 | Clean title.**\n"
                "- **Panel a:** TODO: add scale bar and TBD colors.\n"
                "- **Draft legend:** **a**, Clean legend text.\n"
                "<!-- /FIGURE-PLACEHOLDER -->\n",
                encoding="utf-8",
            )
            cp_ok = run_cli("preflight", "--draft", str(d_ok), "--json")
            self.assertEqual(cp_ok.returncode, 0, cp_ok.stdout + cp_ok.stderr)

    def test_c3_c11_c12_unclosed_report_placeholder_backtick_fields_and_init_run_flag(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text("# Study\n", encoding="utf-8")
            sha = hashlib.sha256(draft.read_bytes()).hexdigest()

            r_unclosed = root / "07_figure_studio.md"
            r_unclosed.write_text(
                f"---\nskill: ms-figures\ngenerated_at: \"2026-12-13T00:00:00Z\"\nmanuscript_files:\n  - draft.md\n"
                f"manuscript_sha256:\n  draft.md: \"{sha}\"\ntarget_venue: \"Nature\"\nself_review_status: PASSED\n"
                f"recommendation_count: 1\n---\n\n### [FIG-01] Add Fig. 1\n- **Priority:** HIGH\n- **Category:** `new_figure`\n"
                f"- **Target:** `draft.md :: Fig. 1`\n- **Status:** `proposed`\n- **Depends On:** `none`\n"
                f"- **Potential Conflicts:** `none`\n- **Evidence & Rationale:** Needed.\n"
                f"- **Action:**\n<!-- FIGURE-PLACEHOLDER: Fig. 1 | status: pending-render -->\n**Fig. 1 | Title.**\n"
                f"- **Self-Review Check:** `VERIFIED` — ok.\n\n## Self-Review Audit Log\n- Checked 1.\n",
                encoding="utf-8",
            )
            cp_c3 = run_cli("validate", str(r_unclosed), "--json")
            self.assertEqual(cp_c3.returncode, 1)
            self.assertIn("Unclosed FIGURE-PLACEHOLDER block in report.", json.loads(cp_c3.stdout)["errors"])

            r_bt = root / "01_lit_novelty.md"
            r_bt.write_text(
                f"---\nskill: ms-novelty\ngenerated_at: \"2026-12-13T00:00:00Z\"\nmanuscript_files:\n  - draft.md\n"
                f"manuscript_sha256:\n  draft.md: \"{sha}\"\ntarget_venue: \"Nature\"\nself_review_status: PASSED\n"
                f"recommendation_count: 1\n---\n\n### [LIT-01] Add citation\n- **Priority:** ``\n- **Category:** `add_citation`\n"
                f"- **Target:** `draft.md :: Results`\n- **Status:** ``\n- **Depends On:** `none`\n"
                f"- **Potential Conflicts:** `none`\n- **Evidence & Rationale:** Needed.\n"
                f"- **Action:** Cite.\n- **Self-Review Check:** `VERIFIED` — ok.\n\n## Self-Review Audit Log\n- Checked 1.\n",
                encoding="utf-8",
            )
            cp_c11 = run_cli("validate", str(r_bt), "--json")
            self.assertEqual(cp_c11.returncode, 1)
            errs_c11 = "\n".join(json.loads(cp_c11.stdout)["errors"])
            self.assertIn("Invalid Priority", errs_c11)
            self.assertIn("Invalid Status", errs_c11)

            # C12: init-run reports --reports-root (not --reports-dir)
            cp_c12 = run_cli("init-run", "--reports-root", str(root / "no_parent" / "manuscript_reports"))
            self.assertEqual(cp_c12.returncode, 1)
            self.assertIn("--reports-root", cp_c12.stderr)
            self.assertNotIn("--reports-dir", cp_c12.stderr)

    def test_c4_b8_main_ref_count_link_refs_post_legends_and_paren_diag(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            draft = Path(td) / "draft.md"
            draft.write_text(
                "# Study Title\n\n"
                "## Results\n\n"
                "### Key Subheading\n"
                "Main finding [1] links to [portal][2] with (alpha) and (beta) and (gamma) clauses.\n\n"
                "## Figure Legends\n"
                "**Fig. 1 | Title.** Legend text.\n\n"
                "## Custom Appendix After Legends\n"
                "Appendix mentions [3].\n\n"
                "## References\n\n"
                "1. Ref one.\n"
                "2. Ref two.\n"
                "3. Ref three.\n\n"
                "[2]: https://example.org/portal\n",
                encoding="utf-8",
            )
            cp_j = run_cli("preflight", "--draft", str(draft), "--json")
            self.assertEqual(cp_j.returncode, 0, cp_j.stdout + cp_j.stderr)
            res = json.loads(cp_j.stdout)
            self.assertEqual(res["word_counts"]["main_ref_count"], 1)
            self.assertEqual(res["word_counts"]["total_ref_count"], 3)
            self.assertEqual(res["word_counts"]["results_subheading_count"], 1)
            self.assertEqual(res["STYLE_DIAGNOSTICS"]["high_paren_sentences_ge3"], 1)

            cp_txt = run_cli("preflight", "--draft", str(draft))
            self.assertEqual(cp_txt.returncode, 0, cp_txt.stdout + cp_txt.stderr)
            self.assertIn("paren>=3=1", cp_txt.stdout)

    def test_c5_c6_restore_onto_directory_atomic_cleanup_and_non_utf8_cli_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            bk = root / "bk"
            draft.write_text("# Original\n", encoding="utf-8")
            self.assertEqual(run_cli("snapshot", "--files", str(draft), "--out", str(bk)).returncode, 0)
            draft.unlink()
            draft.mkdir()
            cp_rest = run_cli("restore", "--backup", str(bk))
            self.assertEqual(cp_rest.returncode, 1)
            self.assertIn("ERROR:", cp_rest.stderr)
            self.assertNotIn("Traceback", cp_rest.stderr)
            self.assertFalse(any(".restore." in p.name for p in root.iterdir()))

            # C5: write_text_atomic cleans up temp file when os.replace raises
            target = root / "atomic.txt"
            with mock.patch.object(ms_core.os, "replace", side_effect=OSError("replace boom")):
                with self.assertRaises(OSError):
                    ms_core.write_text_atomic(target, "hello\n")
            self.assertFalse(any(p.name.startswith(".atomic.txt.tmp.") for p in root.iterdir()))

            # C6: non-UTF-8 file fails cleanly with ERROR: and zero traceback
            bad = root / "bad_utf8.md"
            bad.write_bytes(b"\xff\xfe\x80\x81")
            for cmd in (("preflight", "--draft", str(bad)), ("validate", str(bad))):
                cp_bad = run_cli(*cmd)
                self.assertEqual(cp_bad.returncode, 1)
                self.assertIn("ERROR:", cp_bad.stderr)
                self.assertNotIn("Traceback", cp_bad.stderr)

    def test_c7_c9_archive_round_symlinks_and_broken_history_collision(self) -> None:
        if os.name == "nt":
            self.skipTest("POSIX symlink test")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            rdir = root / "manuscript_reports"
            ext = root / "external"
            rdir.mkdir()
            ext.mkdir()
            real_rep = ext / "real_01.md"
            real_rep.write_text("# Report 1\n", encoding="utf-8")
            sym_inside = rdir / "01_lit_novelty.md"
            sym_inside.symlink_to(real_rep)
            rep2 = rdir / "02_structure_cohesion.md"
            rep2.write_text("# Report 2\n", encoding="utf-8")
            sym_outside = ext / "02_structure_cohesion.md"
            sym_outside.symlink_to(rep2)

            # External symlink pointing inside rdir must be rejected
            cp_ext = run_cli("archive-round", "--reports-dir", str(rdir), "--only", str(sym_outside))
            self.assertEqual(cp_ext.returncode, 1)
            self.assertIn("outside --reports-dir", cp_ext.stderr)

            # C9: Broken symlink in history/ matching exact timestamp must be skipped cleanly
            class _FixedDateTime(dt_mod.datetime):
                @classmethod
                def now(cls, tz=None):
                    return dt_mod.datetime(2026, 12, 13, 12, 0, 0, tzinfo=tz)

            hist = rdir / "history"
            hist.mkdir()
            (hist / "round_20261213_120000_w1").symlink_to(root / "does_not_exist")
            with mock.patch.object(ms_reports.datetime, "datetime", _FixedDateTime):
                def selective_archive():
                    return run_cli(
                        "archive-round", "--reports-dir", str(rdir), "--only", str(sym_inside), "--label", "w1", "--json"
                    )
                blocked = selective_archive()
                self.assertEqual(blocked.returncode, 1)
                self.assertIn("linked", blocked.stderr)
                self.assertTrue(sym_inside.is_symlink())
                self.assertEqual(real_rep.read_bytes(), b"# Report 1\n")
                sym_inside.unlink()
                sym_inside.write_bytes(real_rep.read_bytes())
                cp_ok = selective_archive()
            self.assertEqual(cp_ok.returncode, 0, cp_ok.stdout + cp_ok.stderr)
            arc = json.loads(cp_ok.stdout)
            self.assertTrue(arc["archive_dir"].endswith("round_20261213_120000_w1_2"))
            self.assertEqual(arc["moved_files"], ["01_lit_novelty.md"])
            self.assertTrue(rep2.is_file())

    def test_c8_c10_renumber_fenced_refs_and_single_duplicate_heading_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text(
                "# Study\n\n## Results\nCite [2] before [1].\n\n## References\n\n"
                "1. First ref.\n"
                "```text\n"
                "2. Not a duplicate ref entry.\n"
                "```\n"
                "2. Second ref.\n\n"
                "```text\n"
                "1. Trailing fenced numbered item.\n"
                "```\n",
                encoding="utf-8",
            )
            cp = preview_fixture("renumber", "--draft", str(draft), "--citations", "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            out_txt = draft.read_text(encoding="utf-8")
            self.assertIn("Cite [1] before [2].", out_txt)
            self.assertIn("1. Second ref.", out_txt)
            self.assertIn("2. First ref.", out_txt)
            self.assertIn("2. Not a duplicate ref entry.", out_txt)
            self.assertIn("1. Trailing fenced numbered item.", out_txt)

            # C10: same-file duplicate Note/Table headings each report once (not twice)
            d_dup = root / "dup_draft.md"
            s_dup = root / "dup_supp.md"
            d_dup.write_text("# Study\n\n## Results\nSee Supplementary Note 2 and Supplementary Note 1, Supplementary Table 2 and Supplementary Table 1.\n", encoding="utf-8")
            s_dup.write_text(
                "## Supplementary Note 1\nA.\n\n## Supplementary Note 1\nB.\n\n## Supplementary Note 2\nC.\n\n"
                "## Supplementary Table 1\nA.\n\n## Supplementary Table 1\nB.\n\n## Supplementary Table 2\nC.\n",
                encoding="utf-8",
            )
            cp_n = preview_fixture("renumber", "--draft", str(d_dup), "--supp", str(s_dup), "--supp-notes")
            self.assertEqual(cp_n.returncode, 1)
            self.assertEqual(cp_n.stderr.count("Duplicate Supplementary Note 1"), 1, cp_n.stderr)
            cp_t = preview_fixture("renumber", "--draft", str(d_dup), "--supp", str(s_dup), "--supp-tables")
            self.assertEqual(cp_t.returncode, 1)
            self.assertEqual(cp_t.stderr.count("Duplicate Supplementary Table 1"), 1, cp_t.stderr)

    def test_c14_installer_expanduser_and_atomic_replace(self) -> None:
        if os.name == "nt":
            self.skipTest("POSIX symlink test")
        installer = SCRIPTS_DIR / "install.py"
        with tempfile.TemporaryDirectory() as td:
            fake_root = Path(td)
            sub_home = fake_root / "myhome"
            sub_home.mkdir()
            env = os.environ.copy()
            env["HOME"] = str(fake_root)
            cp_tilde = subprocess.run(
                [sys.executable, str(installer), "--target", "claude", "--home", "~/myhome"],
                capture_output=True, text=True, check=False, env=env,
            )
            self.assertEqual(cp_tilde.returncode, 0, cp_tilde.stderr)
            skill_link = sub_home / ".claude" / "skills" / "ms-studio"
            self.assertTrue(skill_link.is_symlink())
            # Replace with third-party symlink and atomically replace via --force
            other_dir = fake_root / "other_skill"
            other_dir.mkdir()
            skill_link.unlink()
            skill_link.symlink_to(other_dir)
            cp_force = subprocess.run(
                [sys.executable, str(installer), "--target", "claude", "--home", "~/myhome", "--force"],
                capture_output=True, text=True, check=False, env=env,
            )
            self.assertEqual(cp_force.returncode, 0, cp_force.stderr)
            self.assertEqual(Path(os.path.realpath(skill_link)), (PLUGIN_ROOT / "skills" / "ms-studio").resolve())
            self.assertFalse(any(".tmp." in p.name for p in (sub_home / ".claude" / "skills").iterdir()))

    def test_r2_high1_renumber_unclosed_placeholder_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # 1. Draft with unclosed FIGURE-PLACEHOLDER under --citations
            d_unc = root / "draft_unc.md"
            d_unc_orig = (
                "# Study\n\n## Results\nCite [2] before [1].\n\n"
                "<!-- FIGURE-PLACEHOLDER: Fig. 1 | status: pending-render -->\n"
                "**Fig. 1 | Unclosed placeholder.**\n\n"
                "## References\n\n1. First.\n2. Second.\n"
            )
            d_unc.write_text(d_unc_orig, encoding="utf-8")
            cp_d = preview_fixture("renumber", "--draft", str(d_unc), "--citations")
            self.assertEqual(cp_d.returncode, 1)
            self.assertIn("Unclosed FIGURE-PLACEHOLDER", cp_d.stderr)
            self.assertEqual(d_unc.read_text(encoding="utf-8"), d_unc_orig)

            # 2. Shared-bib supplement with unclosed FIGURE-PLACEHOLDER under --citations
            d_ok = root / "draft_ok.md"
            s_unc = root / "supp_unc.md"
            d_ok_orig = "# Study\n\n## Results\nCite [2] before [1].\n\n## References\n\n1. First.\n2. Second.\n"
            s_unc_orig = (
                "# Supplementary Information\n\nRef [2] is discussed.\n\n"
                "<!-- FIGURE-PLACEHOLDER: Supplementary Fig. 1 | status: pending-render -->\n"
                "**Supplementary Fig. 1 | Unclosed supp placeholder.**\n"
            )
            d_ok.write_text(d_ok_orig, encoding="utf-8")
            s_unc.write_text(s_unc_orig, encoding="utf-8")
            cp_sc = preview_fixture("renumber", "--draft", str(d_ok), "--supp", str(s_unc), "--citations")
            self.assertEqual(cp_sc.returncode, 1)
            self.assertIn("Unclosed FIGURE-PLACEHOLDER", cp_sc.stderr)
            self.assertEqual(d_ok.read_text(encoding="utf-8"), d_ok_orig)
            self.assertEqual(s_unc.read_text(encoding="utf-8"), s_unc_orig)

            # 3. Unclosed FIGURE-PLACEHOLDER under --supp-notes
            d_n = root / "draft_notes.md"
            s_n = root / "supp_notes.md"
            d_n_orig = "# Study\n\n## Results\nSee Supplementary Note 2 and Supplementary Note 1.\n"
            s_n_orig = (
                "## Supplementary Note 1\nFirst.\n\n## Supplementary Note 2\nSecond.\n\n"
                "<!-- FIGURE-PLACEHOLDER: Supplementary Fig. 1 | status: pending-render -->\n"
                "**Supplementary Fig. 1 | Unclosed in notes.**\n"
            )
            d_n.write_text(d_n_orig, encoding="utf-8")
            s_n.write_text(s_n_orig, encoding="utf-8")
            cp_sn = preview_fixture("renumber", "--draft", str(d_n), "--supp", str(s_n), "--supp-notes")
            self.assertEqual(cp_sn.returncode, 1)
            self.assertIn("Unclosed FIGURE-PLACEHOLDER", cp_sn.stderr)
            self.assertEqual(d_n.read_text(encoding="utf-8"), d_n_orig)
            self.assertEqual(s_n.read_text(encoding="utf-8"), s_n_orig)

    def test_r2_med2_audit_diff_untouched_draft_fallback_guards(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            past_ts = dt_mod.datetime.now(dt_mod.timezone.utc).timestamp() - 600

            # (a) Mismatched older --draft must NOT bypass an edited snapshotted draft
            draft = root / "draft.md"
            old_draft = root / "old_draft.md"
            supp = root / "supplement.md"
            draft.write_text("# Study\n\n## Results\nScore was 99.1%.\n", encoding="utf-8")
            old_draft.write_text("# Old Study\n\n## Results\nScore was 80.0%.\n", encoding="utf-8")
            os.utime(old_draft, (past_ts, past_ts))
            supp.write_text("# Supplement\n\n## Supplementary Note 1\nDetails.\n", encoding="utf-8")

            bk1 = root / "bk1"
            self.assertEqual(run_cli("snapshot", "--out", str(bk1), "--files", str(draft), str(supp)).returncode, 0)
            draft.write_text("# Study\n\n## Results\nTODO: broken edit.\n", encoding="utf-8")
            cp_bad = run_cli("audit-diff", "--before", str(bk1), "--draft", str(old_draft), "--supp", str(supp))
            self.assertEqual(cp_bad.returncode, 1)
            self.assertIn("not included in snapshot", cp_bad.stderr)

            # (b) Untouched un-snapshotted --draft with a newly created tracked --supp succeeds
            draft2 = root / "draft_untouched.md"
            draft2.write_text("# Study\n\n## Results\nMain metric is 42.\n", encoding="utf-8")
            os.utime(draft2, (past_ts, past_ts))
            new_supp = root / "supplement_new.md"
            bk2 = root / "bk2"
            self.assertEqual(run_cli("snapshot", "--out", str(bk2), "--files", str(new_supp)).returncode, 0)
            new_supp.write_text("# Supplement\n\n## Supplementary Note 1\nNew check n = 12.\n", encoding="utf-8")
            cp_ok = run_cli("audit-diff", "--before", str(bk2), "--draft", str(draft2), "--supp", str(new_supp), "--json")
            self.assertEqual(cp_ok.returncode, 0, cp_ok.stdout + cp_ok.stderr)
            res = json.loads(cp_ok.stdout)
            self.assertTrue(res["passed"])
            self.assertTrue(
                any("using it as its own untouched baseline" in w for w in res["preflight"]["HARD_INVARIANTS"]["warnings"])
            )

    def test_restore_missing_backup_is_distinct_from_invalid_link(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text("Original", encoding="utf-8")
            backup = root / "backup"
            self.assertEqual(run_cli("snapshot", "--out", str(backup), "--files", str(draft)).returncode, 0)
            (backup / "files" / "00_draft.md").unlink()
            draft.write_text("Revised", encoding="utf-8")
            for flags in (("--dry-run",), ()):
                with self.subTest(flags=flags):
                    result = run_cli("restore", "--backup", str(backup), *flags)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("ERROR: Backup file missing:", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertEqual(draft.read_text(encoding="utf-8"), "Revised")

    def test_r2_med3_restore_symlink_loop_fails_cleanly(self) -> None:
        if os.name == "nt":
            self.skipTest("POSIX symlink test")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text("# Study\n\n## Results\nHello.\n", encoding="utf-8")
            bk = root / "bk"
            self.assertEqual(run_cli("snapshot", "--out", str(bk), "--files", str(draft)).returncode, 0)

            bk_entry = bk / "files" / "00_draft.md"
            loop_b = bk / "files" / "loop_b"
            bk_entry.unlink()
            bk_entry.symlink_to(loop_b)
            loop_b.symlink_to(bk_entry)

            cp = run_cli("restore", "--backup", str(bk), "--dry-run")
            self.assertEqual(cp.returncode, 1)
            self.assertIn("ERROR: Invalid snapshot backup entry", cp.stderr)
            self.assertNotIn("Traceback", cp.stderr)

    def test_r2_low4_draft_supp_fig_placeholder_spelling_checked(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text(
                "# Study\n\n## Results\nWe analysed colour behaviour across cohorts (Supplementary Fig. 1).\n\n"
                "<!-- FIGURE-PLACEHOLDER: Supplementary Fig. 1 | status: pending-render -->\n"
                "**Supplementary Fig. 1 | Normalized color behavior.**\n"
                "- **Panels a-b**: summary.\n"
                "- **Draft legend:** Normalized color behavior across samples.\n"
                "<!-- /FIGURE-PLACEHOLDER -->\n",
                encoding="utf-8",
            )
            cp = run_cli("preflight", "--draft", str(draft), "--spelling", "uk", "--json")
            self.assertEqual(cp.returncode, 1)
            res = json.loads(cp.stdout)
            blockers = " ".join(res["HARD_INVARIANTS"]["blockers"])
            self.assertNotIn("Unclosed", blockers)
            self.assertIn("color", blockers)
            self.assertIn("behavior", blockers)
            self.assertIn("normalized", blockers)

    def test_r2_low5_low6_replace_and_snapshot_rollback_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # [LOW-6]: non-OSError during snapshot commit rolls back and removes fresh empty out_dir
            draft = root / "draft.md"
            draft.write_text("# Study\n", encoding="utf-8")
            out_dir = root / "fresh_snap"
            with mock.patch.object(ms_reports, "write_text_atomic", side_effect=KeyboardInterrupt("abort")):
                with self.assertRaises(KeyboardInterrupt):
                    run_cli("snapshot", "--out", str(out_dir), "--files", str(draft))
            self.assertFalse(out_dir.exists())

            # [LOW-5]: failing _create_symlink during --force replace preserves existing symlink
            if os.name != "nt":
                import install as ms_install  # type: ignore[import-not-found]

                sub_home = root / "home"
                plugins_dst = sub_home / ".gemini" / "config" / "plugins"
                plugins_dst.mkdir(parents=True)
                other_dir = root / "other"
                other_dir.mkdir()
                existing_link = plugins_dst / "manuscript-studio"
                existing_link.symlink_to(other_dir)
                with mock.patch.object(
                    ms_install, "_create_symlink", side_effect=RuntimeError("WinError 1314")
                ) as mock_create:
                    buf_err = io.StringIO()
                    with contextlib.redirect_stderr(buf_err):
                        rc = ms_install.main(["--target", "antigravity", "--home", str(sub_home), "--force"])
                self.assertEqual(rc, 1)
                self.assertTrue(mock_create.called)
                self.assertTrue(mock_create.call_args.args[1].name.startswith(".manuscript-studio.tmp."))
                self.assertIn("WinError 1314", buf_err.getvalue())
                self.assertTrue(existing_link.is_symlink())
                self.assertEqual(Path(os.path.realpath(existing_link)), other_dir.resolve())


class TestThirdOrderHardening(unittest.TestCase):
    def test_r3_high1_transaction_two_phase_commit_stage_and_commit_rollback(self) -> None:
        import ms_transaction

        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            draft = root / "draft.md"
            supp = root / "supp.md"
            draft_orig = (
                "# Study\r\n\r\n## Results\r\nCite [2] before [1].\r\n\r\n"
                "## References\r\n\r\n1. First ref.\r\n2. Second ref.\r\n"
            )
            supp_orig = "# Supplement\n\nShared ref [2] and [1].\n"
            draft.write_bytes(draft_orig.encode("utf-8"))
            supp.write_bytes(supp_orig.encode("utf-8"))
            if os.name != "nt":
                os.chmod(draft, 0o640)
                os.chmod(supp, 0o640)

            inputs = {path: ms_transaction.revision(path) for path in (draft, supp)}
            changes = {
                draft: ms_transaction.Change.from_bytes(b"Cite [1] before [2].\r\n", inputs[draft].mode),
                supp: ms_transaction.Change.from_bytes(b"Shared ref [1] and [2].\n", inputs[supp].mode),
            }

            # Phase 1 failure: 2nd file fails during staging -> 0 target files mutated, 0 .tmp. files left
            if os.name != "nt":
                real_chmod = os.chmod
                chmod_calls = 0

                def _fail_second_chmod(path, mode):
                    nonlocal chmod_calls
                    chmod_calls += 1
                    if chmod_calls == 2:
                        raise OSError("chmod boom")
                    return real_chmod(path, mode)

                with mock.patch.object(os, "chmod", side_effect=_fail_second_chmod):
                    with self.assertRaisesRegex(OSError, "chmod boom"):
                        ms_transaction.commit(changes, inputs)
                self.assertEqual(draft.read_bytes(), draft_orig.encode("utf-8"))
                self.assertEqual(supp.read_bytes(), supp_orig.encode("utf-8"))
                self.assertFalse(any(".tmp." in p.name for p in root.iterdir()))

            # Phase 2 failure: 1st os.replace commits, 2nd raises -> 1st file restored byte-for-byte (incl. CRLF), 0 .tmp. left
            real_replace = os.replace
            replace_calls = 0

            def _fail_second_replace(src, dst):
                nonlocal replace_calls
                replace_calls += 1
                if replace_calls == 2:
                    raise OSError("replace boom")
                return real_replace(src, dst)

            with mock.patch.object(os, "replace", side_effect=_fail_second_replace):
                with self.assertRaisesRegex(OSError, "replace boom"):
                    ms_transaction.commit(changes, inputs)
            self.assertEqual(draft.read_bytes(), draft_orig.encode("utf-8"))
            self.assertEqual(supp.read_bytes(), supp_orig.encode("utf-8"))
            self.assertFalse(any(".tmp." in p.name for p in root.iterdir()))

            # Clean commit preserves CRLF, LF, and permissions
            ms_transaction.commit(changes, inputs)
            self.assertIn(b"Cite [1] before [2].\r\n", draft.read_bytes())
            self.assertIn(b"Shared ref [1] and [2].\n", supp.read_bytes())
            self.assertNotIn(b"\r\n", supp.read_bytes())
            if os.name != "nt":
                self.assertEqual(draft.stat().st_mode & 0o777, 0o640)
                self.assertEqual(supp.stat().st_mode & 0o777, 0o640)
            self.assertFalse(any(".tmp." in p.name for p in root.iterdir()))

    def test_r3_high2_audit_diff_shelved_dir_and_explicit_shelved_priority(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            legacy = root / "CUT_FINDINGS.md"
            shelved = root / "SHELVED_RESULTS.md"
            shelved_dir = root / "shelved_dir"
            shelved_dir.mkdir()

            draft.write_text("# Study\n\n## Results\nRetention metric was 42.7% and baseline 11.2%.\n", encoding="utf-8")
            legacy.write_text("# Legacy Cut Findings\n\nOld text 5.5%.\n", encoding="utf-8")
            bk = root / "bk"
            self.assertEqual(run_cli("snapshot", "--files", str(draft), str(legacy), "--out", str(bk)).returncode, 0)

            # 1. --shelved pointing to a directory fails cleanly with ERROR:
            cp_dir = run_cli("audit-diff", "--before", str(bk), "--draft", str(draft), "--shelved", str(shelved_dir))
            self.assertEqual(cp_dir.returncode, 1)
            self.assertIn("ERROR: --shelved path is a directory:", cp_dir.stderr)
            self.assertNotIn("Traceback", cp_dir.stderr)

            # 2. Snapshotted legacy CUT_FINDINGS.md must NOT hijack explicit --shelved SHELVED_RESULTS.md
            draft.write_text("# Study\n\n## Results\nBaseline was 11.2%.\n", encoding="utf-8")
            shelved.write_text(
                "# Shelved Results\n\n## [CUT-01] Off-story retention\n\n"
                "### Verbatim Shelved Content\n\nRetention metric was 42.7%.\n",
                encoding="utf-8",
            )
            cp_ok = run_cli(
                "audit-diff", "--before", str(bk), "--draft", str(draft),
                "--shelved", str(shelved), "--strict-no-numeric-change", "--json",
            )
            self.assertEqual(cp_ok.returncode, 0, cp_ok.stdout + cp_ok.stderr)
            res_ok = json.loads(cp_ok.stdout)
            self.assertTrue(res_ok["passed"])
            self.assertIn("42.7%", res_ok["numeric_diff"]["moved_to_shelved_tokens"])

            # 3. Conversely, numbers appended only to legacy CUT_FINDINGS.md must NOT credit explicit --shelved
            bk2 = root / "bk2"
            self.assertEqual(
                run_cli("snapshot", "--files", str(draft), str(legacy), str(shelved), "--out", str(bk2)).returncode, 0
            )
            draft.write_text("# Study\n\n## Results\nSummary only.\n", encoding="utf-8")
            legacy.write_text("# Legacy Cut Findings\n\nOld text 5.5%. Baseline was 11.2%.\n", encoding="utf-8")
            cp_no_hijack = run_cli(
                "audit-diff", "--before", str(bk2), "--draft", str(draft),
                "--shelved", str(shelved), "--strict-no-numeric-change", "--json",
            )
            self.assertEqual(cp_no_hijack.returncode, 1)
            res_nh = json.loads(cp_no_hijack.stdout)
            self.assertIn("11.2%", res_nh["numeric_diff"]["vanished_dropped_tokens"])

            # 4. Without explicit --shelved, BOTH snapshotted CUT_FINDINGS.md and SHELVED_RESULTS.md stay role="shelved"
            legacy.write_text("# Legacy Cut Findings\n\nOld text 5.5%.\n", encoding="utf-8")
            shelved.write_text(
                "# Shelved Results\n\n## [CUT-01] Off-story retention\n\n"
                "### Verbatim Shelved Content\n\nRetention metric was 42.7%.\n\n"
                "## [CUT-02] Baseline\n\n### Verbatim Shelved Content\n\nBaseline was 11.2%.\n",
                encoding="utf-8",
            )
            cp_both = run_cli(
                "audit-diff", "--before", str(bk2), "--draft", str(draft),
                "--strict-no-numeric-change", "--json",
            )
            self.assertEqual(cp_both.returncode, 0, cp_both.stdout + cp_both.stderr)
            res_both = json.loads(cp_both.stdout)
            self.assertTrue(res_both["passed"])
            self.assertIn("11.2%", res_both["numeric_diff"]["moved_to_shelved_tokens"])

    def test_synthesis_keeps_caps_and_review_gates(self) -> None:
        syn = (PLUGIN_ROOT / "skills" / "ms-synthesize" / "SKILL.md").read_text(encoding="utf-8")
        for flag in ("--max-main-words","--max-abstract-words","--strict-crossrefs","review-finish"):
            self.assertIn(flag, syn)
        self.assertNotIn("--skip-polish", syn)

    def test_r3_med2_unhashable_yaml_and_run_meta_fields_do_not_crash(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text("# Study\n", encoding="utf-8")
            sha = hashlib.sha256(draft.read_bytes()).hexdigest()

            rep = root / "01_bad_types.md"
            rep.write_text(
                "---\n"
                "skill:\n  - ms-novelty\n"
                'generated_at: "2026-12-13T00:00:00Z"\n'
                "manuscript_files:\n  - draft.md\n"
                f'manuscript_sha256:\n  draft.md: "{sha}"\n'
                'target_venue: "Nature"\n'
                "self_review_status:\n  - PASSED\n"
                "recommendation_count: 0\n"
                "---\n\n## Recommendations\nNone.\n\n## Self-Review Audit Log\n- Checked.\n",
                encoding="utf-8",
            )
            cp_val = run_cli("validate", str(rep), "--json")
            self.assertEqual(cp_val.returncode, 1)
            self.assertNotIn("Traceback", cp_val.stderr)
            errs = "\n".join(json.loads(cp_val.stdout)["errors"])
            self.assertIn("Unknown specialist skill", errs)
            self.assertIn("Invalid self_review_status", errs)

            rroot = root / "manuscript_reports"
            run_list = rroot / "2026-12-13_000001_claude_listlbl"
            run_dict = rroot / "2026-12-13_000002_codex_dictlbl"
            run_list.mkdir(parents=True)
            run_dict.mkdir(parents=True)
            (run_list / "run_meta.json").write_text(
                json.dumps({"run_id": run_list.name, "agent": "claude", "model": "opus", "label": ["polish"]}),
                encoding="utf-8",
            )
            (run_dict / "run_meta.json").write_text(
                json.dumps({"run_id": run_dict.name, "agent": "codex", "model": "gpt", "label": {"tag": "ms-format"}}),
                encoding="utf-8",
            )
            cp_cmp = run_cli("compare-runs", "--reports-root", str(rroot), "--json")
            self.assertEqual(cp_cmp.returncode, 0, cp_cmp.stdout + cp_cmp.stderr)
            self.assertNotIn("Traceback", cp_cmp.stderr)
            self.assertEqual(json.loads(cp_cmp.stdout)["run_count"], 2)

    def test_r3_med3_config_set_validates_other_scope_before_writing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            rdir = root / "manuscript_reports"
            rdir.mkdir()
            corrupt_global = root / "corrupt_global.json"
            corrupt_global.write_text("{not valid json", encoding="utf-8")

            cp_loc = run_cli(
                "config", "set", "--scope", "local", "--reports-dir", str(rdir),
                "--global-config", str(corrupt_global), "--read-only",
            )
            self.assertEqual(cp_loc.returncode, 1)
            self.assertIn("ERROR: Config failure:", cp_loc.stderr)
            self.assertFalse((rdir / "studio_config.json").exists())

            # Reverse direction: corrupt local config blocks writing fresh global config
            (rdir / "studio_config.json").write_text("{broken", encoding="utf-8")
            fresh_global = root / "fresh_global.json"
            cp_glob = run_cli(
                "config", "set", "--scope", "global", "--reports-dir", str(rdir),
                "--global-config", str(fresh_global), "--read-only",
            )
            self.assertEqual(cp_glob.returncode, 1)
            self.assertIn("ERROR: Config failure:", cp_glob.stderr)
            self.assertFalse(fresh_global.exists())

    def test_r3_med4_restore_non_dir_ancestor_and_two_phase_staging(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            a_file = root / "a.md"
            sub_dir = root / "sub"
            sub_dir.mkdir()
            b_file = sub_dir / "b.md"
            new_file = root / "created_later.md"
            a_file.write_text("orig A\n", encoding="utf-8")
            b_file.write_text("orig B\n", encoding="utf-8")

            bk = root / "bk"
            self.assertEqual(
                run_cli("snapshot", "--files", str(a_file), str(b_file), str(new_file), "--out", str(bk)).returncode, 0
            )

            # 1. Existing non-directory ancestor of orig.parent fails before modifying any file
            a_file.write_text("mutated A\n", encoding="utf-8")
            new_file.write_text("newly created\n", encoding="utf-8")
            b_file.unlink()
            sub_dir.rmdir()
            sub_dir.write_text("blocking file\n", encoding="utf-8")

            for extra in (("--dry-run",), ()):
                cp_anc = run_cli("restore", "--backup", str(bk), *extra)
                self.assertEqual(cp_anc.returncode, 1)
                self.assertIn("ERROR: Restore parent path component is not a directory:", cp_anc.stderr)
                self.assertNotIn("Traceback", cp_anc.stderr)
            self.assertEqual(a_file.read_text(encoding="utf-8"), "mutated A\n")
            self.assertTrue(new_file.is_file())
            self.assertFalse(any(".restore." in p.name for p in root.iterdir()))

            # 2. Two-phase staging: failure on 2nd copy2 rolls back 1st temp file & leaves all targets + existed=False intact
            sub_dir.unlink()
            sub_dir.mkdir()
            b_file.write_text("mutated B\n", encoding="utf-8")
            real_copy2 = ms_reports.shutil.copy2
            copy_calls = 0

            def _fail_second_copy(src, dst, *args, **kwargs):
                nonlocal copy_calls
                copy_calls += 1
                if copy_calls == 2:
                    raise OSError("copy boom")
                return real_copy2(src, dst, *args, **kwargs)

            with mock.patch.object(ms_reports.shutil, "copy2", side_effect=_fail_second_copy):
                cp_stg = run_cli("restore", "--backup", str(bk))
            self.assertEqual(cp_stg.returncode, 1)
            self.assertIn("ERROR: copy boom", cp_stg.stderr)
            self.assertNotIn("Traceback", cp_stg.stderr)
            self.assertEqual(a_file.read_text(encoding="utf-8"), "mutated A\n")
            self.assertEqual(b_file.read_text(encoding="utf-8"), "mutated B\n")
            self.assertTrue(new_file.is_file())
            self.assertFalse(any(".restore." in p.name for p in root.iterdir()))
            self.assertFalse(any(".restore." in p.name for p in sub_dir.iterdir()))

    def test_r3_med5_inventory_multilevel_relative_hash_keys_match_manuscript(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            proj = root / "proj"
            d1 = proj / "v1" / "sub" / "draft.md"
            d2 = proj / "v2" / "sub" / "draft.md"
            d1.parent.mkdir(parents=True)
            d2.parent.mkdir(parents=True)
            d1.write_text("# Draft V1\n", encoding="utf-8")
            d2.write_text("# Draft V2\n", encoding="utf-8")

            cp_h = run_cli("hash", "--base-dir", str(proj), str(d1), str(d2), "--json")
            self.assertEqual(cp_h.returncode, 0, cp_h.stderr)
            shas = json.loads(cp_h.stdout)["manuscript_sha256"]
            self.assertEqual(set(shas.keys()), {"v1/sub/draft.md", "v2/sub/draft.md"})

            # Place reports in an unrelated directory tree so rdir.parent.parent cannot find proj/
            rdir = root / "detached_reports" / "run_01"
            rdir.mkdir(parents=True)
            (rdir / "01_lit_novelty.md").write_text(
                "---\n"
                "skill: ms-novelty\n"
                'generated_at: "2026-12-13T00:00:00Z"\n'
                "manuscript_files:\n  - v1/sub/draft.md\n  - v2/sub/draft.md\n"
                "manuscript_sha256:\n"
                f'  v1/sub/draft.md: "{shas["v1/sub/draft.md"]}"\n'
                f'  v2/sub/draft.md: "{shas["v2/sub/draft.md"]}"\n'
                'target_venue: "Nature"\n'
                "self_review_status: PASSED\n"
                "recommendation_count: 0\n"
                "---\n\n## Recommendations\nNone.\n\n## Self-Review Audit Log\n- Checked.\n",
                encoding="utf-8",
            )
            cp_inv = run_cli(
                "inventory", "--reports-dir", str(rdir), "--manuscript", str(d1), "--manuscript", str(d2), "--json"
            )
            self.assertEqual(cp_inv.returncode, 0, cp_inv.stdout + cp_inv.stderr)
            self.assertEqual(json.loads(cp_inv.stdout)["stale_reports"], [])

            # Mutating d2 marks only v2/sub/draft.md stale (not "file not found")
            d2.write_text("# Draft V2 modified\n", encoding="utf-8")
            cp_inv2 = run_cli(
                "inventory", "--reports-dir", str(rdir), "--manuscript", str(d1), "--manuscript", str(d2), "--json"
            )
            self.assertEqual(cp_inv2.returncode, 0, cp_inv2.stdout + cp_inv2.stderr)
            stale = json.loads(cp_inv2.stdout)["stale_reports"]
            self.assertEqual(len(stale), 1)
            self.assertEqual(stale[0]["changed_files"], ["v2/sub/draft.md"])

    def test_r3_low1_preflight_bracket_stem_sibling_and_src_templates(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            drafts = root / "drafts"
            src_nested = root / "src" / "nested"
            drafts.mkdir(parents=True)
            src_nested.mkdir(parents=True)
            draft = drafts / "paper[v1].md"
            sib_tpl = drafts / "paper[v1].template.md"
            src_tpl = src_nested / "paper[v1].template.md"
            decoy_tpl = src_nested / "paperv.template.md"
            draft.write_text("# Study\n\n## Results\nText.\n", encoding="utf-8")
            sib_tpl.write_text("# Template\n", encoding="utf-8")
            src_tpl.write_text("# Src Template\n", encoding="utf-8")
            decoy_tpl.write_text("# Decoy\n", encoding="utf-8")

            cp = run_cli("preflight", "--draft", str(draft), "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            detected = json.loads(cp.stdout)["PLACEHOLDER_STATUS"]["detected_template_sources"]
            self.assertIn(str(sib_tpl.resolve()), detected)
            self.assertIn(str(src_tpl.resolve()), detected)
            self.assertNotIn(str(decoy_tpl.resolve()), detected)

    def test_r3_low2_installer_broken_symlink_home_rejected(self) -> None:
        if os.name == "nt":
            self.skipTest("POSIX symlink test")
        installer = SCRIPTS_DIR / "install.py"
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            missing_target = root / "does_not_exist"
            bad_home = root / "broken_home"
            bad_home.symlink_to(missing_target)

            for extra in ((), ("--status",)):
                cp = subprocess.run(
                    [sys.executable, str(installer), "--target", "claude", "--home", str(bad_home), *extra],
                    capture_output=True, text=True, check=False,
                )
                self.assertEqual(cp.returncode, 1)
                self.assertIn("ERROR: --home is a broken symlink:", cp.stderr)
                self.assertFalse(missing_target.exists())

            nested_under_broken = bad_home / "nested" / "home"
            cp_anc = subprocess.run(
                [sys.executable, str(installer), "--target", "claude", "--home", str(nested_under_broken)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(cp_anc.returncode, 1)
            self.assertIn("ERROR: --home has a broken symlink ancestor:", cp_anc.stderr)
            self.assertFalse(missing_target.exists())


class TestExternalReviewIngest(unittest.TestCase):
    def test_hash_external_yaml_json_and_disambiguation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            rev_a = root / "codex" / "review.md"
            rev_b = root / "claude" / "review.md"
            rev_a.parent.mkdir(parents=True)
            rev_b.parent.mkdir(parents=True)
            rev_a.write_text("# Codex review\n", encoding="utf-8")
            rev_b.write_text("# Claude review\n", encoding="utf-8")

            cp_yaml = run_cli("hash", "--external", str(rev_a), str(rev_b))
            self.assertEqual(cp_yaml.returncode, 0, cp_yaml.stderr)
            self.assertIn("external_sources:", cp_yaml.stdout)
            self.assertIn("external_sha256:", cp_yaml.stdout)
            self.assertNotIn("manuscript_files:", cp_yaml.stdout)
            self.assertIn('"codex/review.md"', cp_yaml.stdout)
            self.assertIn('"claude/review.md"', cp_yaml.stdout)

            cp_json = run_cli("hash", "--external", "--json", str(rev_a), str(rev_b))
            self.assertEqual(cp_json.returncode, 0, cp_json.stderr)
            payload = json.loads(cp_json.stdout)
            self.assertEqual(payload["external_sources"], ["codex/review.md", "claude/review.md"])
            self.assertEqual(
                payload["external_sha256"]["codex/review.md"],
                hashlib.sha256(rev_a.read_bytes()).hexdigest(),
            )

            cp_miss = run_cli("hash", "--external", str(root / "missing.md"))
            self.assertEqual(cp_miss.returncode, 1)
            self.assertIn("ERROR: File(s) not found:", cp_miss.stderr)

    def test_validate_ms_ingest_valid_empty_and_fail_closed_cases(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            ext = root / "ext_review.md"
            draft.write_text("# Study\n\n## Results\nText.\n", encoding="utf-8")
            ext.write_text("# External Notes\n\nFix baseline.\n", encoding="utf-8")
            d_sha = hashlib.sha256(draft.read_bytes()).hexdigest()
            e_sha = hashlib.sha256(ext.read_bytes()).hexdigest()

            valid_rep = root / "12_external_reviews.md"
            valid_rep.write_text(
                "---\n"
                "skill: ms-ingest\n"
                'generated_at: "2026-12-13T14:30:00Z"\n'
                "manuscript_files:\n  - draft.md\n"
                f'manuscript_sha256:\n  draft.md: "{d_sha}"\n'
                "external_sources:\n  - ext_review.md\n"
                f'external_sha256:\n  ext_review.md: "{e_sha}"\n'
                'target_venue: "Nature Methods"\n'
                "self_review_status: PASSED\n"
                "recommendation_count: 1\n"
                "---\n\n"
                "## Recommendations\n\n"
                "### [EXT-01] Fix synthetic parity check\n"
                "- **Priority:** HIGH\n"
                "- **Category:** `tool_fix`\n"
                "- **Target:** `draft.md :: Results — Section 4`\n"
                "- **Status:** `proposed`\n"
                "- **Depends On:** `none`\n"
                "- **Potential Conflicts:** `none`\n"
                "- **Source:** `ext_review.md :: §1.1`\n"
                "- **Evidence & Rationale:** Verified synthetic array comparison in driver.\n"
                "- **Action:** Replace synthetic self-comparison with real replicate inputs.\n"
                "- **Self-Review Check:** `VERIFIED` — Confirmed against live script.\n\n"
                "## Self-Review Audit Log\n"
                "- Checked 1 item; 1 passed.\n",
                encoding="utf-8",
            )
            cp_ok = run_cli("validate", str(valid_rep), "--json")
            self.assertEqual(cp_ok.returncode, 0, cp_ok.stdout + cp_ok.stderr)
            parsed = json.loads(cp_ok.stdout)
            self.assertTrue(parsed["valid"])
            self.assertEqual(parsed["cards"][0]["fields"]["Source"], "`ext_review.md :: §1.1`")

            # Zero-card converged ms-ingest report also passes
            zero_rep = root / "12_zero.md"
            zero_rep.write_text(
                "---\n"
                "skill: ms-ingest\n"
                'generated_at: "2026-12-13T14:30:00Z"\n'
                "manuscript_files:\n  - draft.md\n"
                f'manuscript_sha256:\n  draft.md: "{d_sha}"\n'
                "external_sources:\n  - ext_review.md\n"
                f'external_sha256:\n  ext_review.md: "{e_sha}"\n'
                'target_venue: "Nature Methods"\n'
                "self_review_status: PASSED\n"
                "recommendation_count: 0\n"
                "---\n\n## Recommendations\nNo changes recommended.\n\n"
                "## Self-Review Audit Log\n- All external points already addressed.\n",
                encoding="utf-8",
            )
            self.assertEqual(run_cli("validate", str(zero_rep)).returncode, 0)

            # Fail-closed cases: missing external_sources/sha, malformed YAML types, bad hash, missing/empty Source, wrong prefix
            base_text = valid_rep.read_text(encoding="utf-8")
            bad_cases = [
                (
                    "missing_ext_meta",
                    base_text.replace(f'external_sources:\n  - ext_review.md\nexternal_sha256:\n  ext_review.md: "{e_sha}"\n', ""),
                    ("external_sources", "external_sha256"),
                ),
                (
                    "empty_ext_sources_list",
                    base_text.replace("external_sources:\n  - ext_review.md\n", "external_sources: []\n"),
                    ("external_sources",),
                ),
                (
                    "non_string_ext_source",
                    base_text.replace("external_sources:\n  - ext_review.md\n", "external_sources:\n  - 123\n"),
                    ("external_sources",),
                ),
                (
                    "non_dict_ext_sha",
                    base_text.replace(f'external_sha256:\n  ext_review.md: "{e_sha}"\n', "external_sha256: []\n"),
                    ("external_sha256",),
                ),
                (
                    "empty_ext_sha_dict",
                    base_text.replace(f'external_sha256:\n  ext_review.md: "{e_sha}"\n', "external_sha256: {}\n"),
                    ("external_sha256",),
                ),
                (
                    "bad_ext_hash",
                    base_text.replace(e_sha, "not-a-sha"),
                    ("Invalid SHA-256 hash",),
                ),
                (
                    "missing_hash_key",
                    base_text.replace(
                        "external_sources:\n  - ext_review.md\n",
                        "external_sources:\n  - ext_review.md\n  - extra.md\n",
                    ),
                    ("no corresponding hash in 'external_sha256'",),
                ),
                (
                    "missing_source_field",
                    base_text.replace("- **Source:** `ext_review.md :: §1.1`\n", ""),
                    ("Missing or empty required field: 'Source'",),
                ),
                (
                    "empty_source_field",
                    base_text.replace("- **Source:** `ext_review.md :: §1.1`\n", "- **Source:** \n"),
                    ("Missing or empty required field: 'Source'",),
                ),
                (
                    "wrong_prefix",
                    base_text.replace("[EXT-01]", "[REV-01]"),
                    ("expected 'EXT-NN'",),
                ),
            ]
            for label, content, expected_errs in bad_cases:
                bp = root / f"bad_{label}.md"
                bp.write_text(content, encoding="utf-8")
                cp_bad = run_cli("validate", str(bp), "--json")
                self.assertEqual(cp_bad.returncode, 1, f"{label}: expected failure")
                errs = "\n".join(json.loads(cp_bad.stdout)["errors"])
                for expected_err in expected_errs:
                    self.assertIn(expected_err, errs, f"{label}: unexpected errors {errs}")

    def test_inventory_and_compare_runs_with_ext_cards_and_conflicts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ms_dir = root / "manuscript"
            ms_dir.mkdir()
            draft = ms_dir / "draft.md"
            draft.write_text("# Study\n\n## Results\nText.\n", encoding="utf-8")
            d_sha = hashlib.sha256(draft.read_bytes()).hexdigest()

            ext_dir = root / "outside_reviews"
            ext_dir.mkdir()
            ext_file = ext_dir / "codex_review.md"
            ext_file.write_text("# Codex Review\n", encoding="utf-8")
            e_sha = hashlib.sha256(ext_file.read_bytes()).hexdigest()

            rdir = ms_dir / "manuscript_reports" / "2026-12-13_143000_antigravity_gemini-3.1-pro"
            rdir.mkdir(parents=True)
            (rdir / "run_meta.json").write_text(
                json.dumps({"run_id": rdir.name, "agent": "antigravity", "model": "gemini-3.1-pro"}),
                encoding="utf-8",
            )
            (rdir / "12_external_reviews.md").write_text(
                "---\n"
                "skill: ms-ingest\n"
                'generated_at: "2026-12-13T14:30:00Z"\n'
                "manuscript_files:\n  - draft.md\n"
                f'manuscript_sha256:\n  draft.md: "{d_sha}"\n'
                "external_sources:\n  - outside_reviews/codex_review.md\n"
                f'external_sha256:\n  outside_reviews/codex_review.md: "{e_sha}"\n'
                'target_venue: "Nature Methods"\n'
                "self_review_status: PASSED\n"
                "recommendation_count: 4\n"
                "---\n\n## Recommendations\n\n"
                "### [EXT-01] Fix parity check\n"
                "- **Priority:** HIGH\n- **Category:** `tool_fix`\n- **Target:** `draft.md :: Fig. 4`\n"
                "- **Status:** `proposed`\n- **Depends On:** `none`\n- **Potential Conflicts:** `none`\n"
                "- **Source:** `codex_review.md :: §1.1`\n"
                "- **Evidence & Rationale:** Verified.\n- **Action:** Fix script.\n- **Self-Review Check:** `VERIFIED`.\n\n"
                "### [EXT-02] Clarify Fig. 4 caption\n"
                "- **Priority:** MEDIUM\n- **Category:** `consistency_fix`\n- **Target:** `draft.md :: Fig. 4`\n"
                "- **Status:** `proposed`\n- **Depends On:** `EXT-01`\n- **Potential Conflicts:** `none`\n"
                "- **Source:** `codex_review.md :: §1.2`\n"
                "- **Evidence & Rationale:** Verified.\n- **Action:** Update caption.\n- **Self-Review Check:** `VERIFIED`.\n\n"
                "### [EXT-03] Trim redundant sensitivity\n"
                "- **Priority:** MEDIUM\n- **Category:** `prune_cut`\n- **Target:** `draft.md :: Fig. 2`\n"
                "- **Status:** `proposed`\n- **Depends On:** `none`\n- **Potential Conflicts:** `none`\n"
                "- **Source:** `codex_review.md :: §2.3`\n"
                "- **Evidence & Rationale:** Verified.\n- **Action:** Move to shelved.\n- **Self-Review Check:** `VERIFIED`.\n\n"
                "### [EXT-04] Add null permutation test\n"
                "- **Priority:** HIGH\n- **Category:** `new_analysis`\n- **Target:** `draft.md :: Fig. 1`\n"
                "- **Status:** `proposed`\n- **Depends On:** `none`\n- **Potential Conflicts:** `none`\n"
                "- **Source:** `codex_review.md :: §2.1`\n"
                "- **Evidence & Rationale:** Verified.\n- **Action:** Run null test.\n- **Self-Review Check:** `VERIFIED`.\n\n"
                "## Self-Review Audit Log\n- Checked 4 items; 4 passed.\n",
                encoding="utf-8",
            )
            (rdir / "03_prune_cut.md").write_text(
                "---\n"
                "skill: ms-prune\n"
                'generated_at: "2026-12-13T14:31:00Z"\n'
                "manuscript_files:\n  - draft.md\n"
                f'manuscript_sha256:\n  draft.md: "{d_sha}"\n'
                'target_venue: "Nature Methods"\n'
                "self_review_status: PASSED\n"
                "recommendation_count: 1\n"
                "---\n\n## Recommendations\n\n"
                "### [CUT-01] Shelf Fig. 4 demo\n"
                "- **Priority:** MEDIUM\n- **Category:** `OFF_STORY`\n- **Target:** `draft.md :: Fig. 4`\n"
                "- **Status:** `proposed`\n- **Depends On:** `EXT-01`\n- **Potential Conflicts:** `none`\n"
                "- **Evidence & Rationale:** Long.\n- **Action:** Shelf.\n- **Self-Review Check:** `VERIFIED`.\n\n"
                "## Self-Review Audit Log\n- Checked 1 item.\n",
                encoding="utf-8",
            )
            (rdir / "05_analysis_expand.md").write_text(
                "---\n"
                "skill: ms-expand\n"
                'generated_at: "2026-12-13T14:32:00Z"\n'
                "manuscript_files:\n  - draft.md\n"
                f'manuscript_sha256:\n  draft.md: "{d_sha}"\n'
                'target_venue: "Nature Methods"\n'
                "self_review_status: PASSED\n"
                "recommendation_count: 1\n"
                "---\n\n## Recommendations\n\n"
                "### [EXP-01] Expand Fig. 2 analysis\n"
                "- **Priority:** MEDIUM\n- **Category:** `new_analysis`\n- **Target:** `draft.md :: Fig. 2`\n"
                "- **Status:** `proposed`\n- **Depends On:** `none`\n- **Potential Conflicts:** `none`\n"
                "- **Evidence & Rationale:** Useful.\n- **Action:** Add curve.\n- **Self-Review Check:** `VERIFIED`.\n\n"
                "## Self-Review Audit Log\n- Checked 1 item.\n",
                encoding="utf-8",
            )
            (rdir / "04_analysis_audit.md").write_text(
                "---\n"
                "skill: ms-scrutinize\n"
                'generated_at: "2026-12-13T14:33:00Z"\n'
                "manuscript_files:\n  - draft.md\n"
                f'manuscript_sha256:\n  draft.md: "{d_sha}"\n'
                'target_venue: "Nature Methods"\n'
                "self_review_status: PASSED\n"
                "recommendation_count: 1\n"
                "---\n\n## Recommendations\n\n"
                "### [SCR-01] Audit Fig. 1 bootstrap\n"
                "- **Priority:** HIGH\n- **Category:** `verification`\n- **Target:** `draft.md :: Fig. 1`\n"
                "- **Status:** `proposed`\n- **Depends On:** `none`\n- **Potential Conflicts:** `none`\n"
                "- **Evidence & Rationale:** Check CI.\n- **Action:** Re-run.\n- **Self-Review Check:** `VERIFIED`.\n\n"
                "## Self-Review Audit Log\n- Checked 1 item.\n",
                encoding="utf-8",
            )

            cp_inv = run_cli("inventory", "--reports-dir", str(rdir), "--manuscript", str(draft), "--external", str(ext_file), "--strict", "--json")
            self.assertEqual(cp_inv.returncode, 0, cp_inv.stdout + cp_inv.stderr)
            inv = json.loads(cp_inv.stdout)
            self.assertEqual(inv["stale_reports"], [])
            self.assertEqual(inv["dangling_dependencies"], [])
            dep_pairs = {(d["from"], d["depends_on"]) for d in inv["dependencies"]}
            self.assertIn(("EXT-02", "EXT-01"), dep_pairs)
            self.assertIn(("CUT-01", "EXT-01"), dep_pairs)

            cmap = {tuple(sorted(c["ids"])): c["type"] for c in inv["conflicts"]}
            self.assertEqual(cmap.get(("CUT-01", "EXT-01")), "scrutinize_vs_cut")
            self.assertEqual(cmap.get(("CUT-01", "EXT-02")), "cut_vs_keep_or_expand")
            self.assertEqual(cmap.get(("EXP-01", "EXT-03")), "cut_vs_keep_or_expand")
            self.assertEqual(cmap.get(("EXT-04", "SCR-01")), "multi_skill_same_target")
            self.assertNotIn(("EXT-01", "EXT-02"), cmap)

            # Verify JSON card item["source"] present on ms-ingest cards and absent on other specialists
            by_file = {r["file"]: r["cards"] for r in inv["reports"]}
            self.assertEqual(by_file["12_external_reviews.md"][0].get("source"), "codex_review.md :: §1.1")
            self.assertNotIn("source", by_file["03_prune_cut.md"][0])

            # Direct _opposing_categories boundary & mutual-exclusion regression checks
            self.assertEqual(ms_reports._opposing_categories("prune_cut", "verification", "EXT-01", "SCR-01"), "scrutinize_vs_cut")
            self.assertEqual(ms_reports._opposing_categories("compute_verification", "OFF_STORY", "EXT-01", "CUT-01"), "scrutinize_vs_cut")
            self.assertEqual(ms_reports._opposing_categories("adjacent_insight", "OFF_STORY", "EXT-01", "CUT-01"), "cut_vs_keep_or_expand")
            self.assertEqual(ms_reports._opposing_categories("prune_cut", "adjacent_insight", "EXT-01", "EXT-02"), "cut_vs_keep_or_expand")
            self.assertIsNone(ms_reports._opposing_categories("remove_bug", "remove_bug", "EXT-01", "EXT-02"))
            self.assertEqual(ms_reports._opposing_categories("cutoff_sensitivity", "new_analysis", "EXT-01", "EXP-01"), "multi_skill_same_target")
            self.assertIsNone(ms_reports._opposing_categories("execute_verification", "consistency_fix", "EXT-01", "EXT-02"))

            # compare-runs picks up 12_external_reviews.md cleanly across runs
            rdir2 = ms_dir / "manuscript_reports" / "2026-12-13_144000_claude_opus"
            rdir2.mkdir(parents=True)
            (rdir2 / "run_meta.json").write_text(
                json.dumps({"run_id": rdir2.name, "agent": "claude", "model": "opus"}),
                encoding="utf-8",
            )
            (rdir2 / "12_external_reviews.md").write_text(
                (rdir / "12_external_reviews.md").read_text(encoding="utf-8"), encoding="utf-8"
            )
            cp_cmp = run_cli("compare-runs", "--reports-root", str(ms_dir / "manuscript_reports"), "--strict", "--json")
            self.assertEqual(cp_cmp.returncode, 0, cp_cmp.stdout + cp_cmp.stderr)
            cmp_data = json.loads(cp_cmp.stdout)
            self.assertEqual(cmp_data["run_count"], 2)
            cons_keys = {c["target_key"] for c in cmp_data["consensus_targets"]}
            self.assertIn("fig 4", cons_keys)

    def test_v0130_ms_ingest_contract_and_manifest_parity(self) -> None:
        ing = (PLUGIN_ROOT / "skills" / "ms-ingest" / "SKILL.md").read_text(encoding="utf-8")
        for tok in (
            "12_external_reviews.md",
            "hash --external",
            "external_sources",
            "external_sha256",
            "NEEDS_4_LEVEL_VERIFICATION",
            "Filtered, Already-Addressed & Disputed External Points",
            "skill_feedback/ms-ingest.md",
            "adjacent_insight",
        ):
            self.assertIn(tok, ing, f"ms-ingest SKILL.md missing {tok}")

        for rel, tok in (
            ("skills/ms-review/SKILL.md", "--external"),
            ("skills/ms-review/SKILL.md", "ms-ingest"),
            ("skills/ms-studio/SKILL.md", "--external"),
            ("skills/ms-synthesize/SKILL.md", "--external"),
            ("skills/ms-synthesize/SKILL.md", "NEEDS_4_LEVEL_VERIFICATION"),
            ("skills/ms-synthesize/SKILL.md", "one writer at a time"),
            ("skills/ms-ingest/SKILL.md", "Chunk long reports"),
            ("shared/references/report_contract.md", "12_external_reviews.md"),
            ("README.md", "/ms-ingest"),
        ):
            self.assertIn(tok, (PLUGIN_ROOT / rel).read_text(encoding="utf-8"), f"{rel} missing {tok}")

        versions = {
            rel: json.loads((PLUGIN_ROOT / rel).read_text(encoding="utf-8"))["version"]
            for rel in ("plugin.json", ".claude-plugin/plugin.json", ".codex-plugin/plugin.json")
        }
        self.assertEqual(set(versions.values()), {"0.24.0"}, f"Manifest version mismatch: {versions}")

    def test_whole_manuscript_gate_contract_and_documented_examples(self) -> None:
        import ms_comprehension as story
        for path in ("README.md", "skills/ms-studio/SKILL.md", "skills/ms-review/SKILL.md",
                     "skills/ms-synthesize/SKILL.md", "shared/references/deep_review.md"):
            body = (PLUGIN_ROOT/path).read_text(encoding="utf-8")
            self.assertIn("comprehension.md", body, path)
            self.assertIn("COMPREHENSION.md", body, path)
        protocol = (PLUGIN_ROOT/"shared/references/comprehension.md").read_text(encoding="utf-8")
        key, reading, check = map(json.loads, re.findall(r"~~~json\n(.*?)\n~~~", protocol, re.S))
        story.validate_key({"blocks": {f"F1.{n}-{n}":{"tier":"main"} for n in (3,5,7,9)}}, key)
        receipt = {"exposure":"blind","history":"unseen","readback":reading}
        story.validate_reader({"id":"W1-0001","worker":1}, receipt)
        story.validate_check("comprehension:W1-0001", check, receipt)
        self.assertEqual(story.issues(check), ["implications"])
        self.assertEqual(len(story.TESTS), 5)

    def test_contribution_protocol_examples_validate_across_the_workflow(self) -> None:
        import ms_contribution as stage
        for skill in ("ms-studio", "ms-review", "ms-open", "ms-structure", "ms-figures",
                      "ms-prune", "ms-novelty", "ms-synthesize"):
            self.assertIn("contribution.md",(PLUGIN_ROOT/"skills"/skill/"SKILL.md").read_text(encoding="utf-8"))
        refs=PLUGIN_ROOT/"shared/references"
        self.assertNotIn("6-move funnel",(refs/"section_guidelines.md").read_text(encoding="utf-8"))
        protocol=(refs/"contribution.md").read_text(encoding="utf-8")
        key, opening, account, hierarchy, proposals, verdict = map(
            json.loads, re.findall(r"~~~json\n(.*?)\n~~~",protocol,re.S))
        with tempfile.TemporaryDirectory() as td:
            manuscript=Path(td)/"test.md"
            from ms_clarity import sections
            manuscript.write_text("\n".join([key["title"]["text"], "## Abstract",key["abstract"]["text"],
                                              "## Results", "First test.", "", "Second test."]
                                             + [""]*10+[key["figure"]["caption"]]),encoding="utf-8")
            sources=[dict(id="F1",path=str(manuscript),role="main"),dict(id="F3",path="plot.svg",role="evidence")]
            plan={"schema":5,"sources":sources,"sections":sections(sources),
                  "blocks":{f"F1.{n}-{n}":{"tier":"main"} for n in (3,5,7)}}
            stage.validate_reference(plan,key,True)
            stage.validate_reader(dict(id="X",opening_read={"stage":"abstract"}),
                                  dict(exposure="blind",opening=opening),key)
            stage.validate_reader(dict(id="Y",after_account={}),dict(contribution=account),key)
            stage.validate_hierarchy(plan,hierarchy,{"W5-0001":{}})
            stage.validate_proposals(proposals,{"C1":{}},key)
            stage.check("abstracts",verdict,{},key)

    def test_v0130_renumber_companion_ref_sync_and_supp_dash_diff_warning(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            supp = root / "SUPPLEMENTARY.md"
            rdir = root / "manuscript_reports" / "run1"
            rdir.mkdir(parents=True)

            # 1) Renumbering shifted citations emits EXTERNAL_SYNC_REQUIRED for companions; sequential does not.
            draft.write_text(
                "# Title\n\n## Abstract\n\nShort abstract.\n\n## Introduction\n\n"
                "First claim [2] then second [1].\n\n## References\n\n"
                "1. Alpha A. Paper one (2024).\n2. Beta B. Paper two (2025).\n",
                encoding="utf-8",
            )
            cp_ren = preview_fixture("renumber", "--draft", str(draft), "--reports-dir", str(rdir), "--citations", "--json")
            self.assertEqual(cp_ren.returncode, 0, cp_ren.stdout + cp_ren.stderr)
            ren_data = json.loads(cp_ren.stdout)
            self.assertTrue(
                any("EXTERNAL_SYNC_REQUIRED" in w and "Citation numbers would change" in w and "Reporting Summary" in w for w in ren_data["external_sync_warnings"]),
                ren_data["external_sync_warnings"],
            )
            cp_ren2 = preview_fixture("renumber", "--draft", str(draft), "--reports-dir", str(rdir), "--citations", "--json")
            self.assertEqual(cp_ren2.returncode, 0, cp_ren2.stdout + cp_ren2.stderr)
            ren_data2 = json.loads(cp_ren2.stdout)
            self.assertFalse(
                any("Citation numbers would change" in w for w in ren_data2["external_sync_warnings"]),
                ren_data2["external_sync_warnings"],
            )

            # 2) audit-diff warns ONLY when a Supplement introduces NEW prose em/spaced-en dashes (not pre-existing or inline code).
            supp.write_text(
                "# Supplementary Information\n\n## Supplementary Note 1\n\n"
                "Pre-existing archival note—kept intact.\n",
                encoding="utf-8",
            )
            bk_dir = rdir / "backups" / "snap1"
            cp_snap = run_cli("snapshot", "--files", str(draft), str(supp), "--out", str(bk_dir))
            self.assertEqual(cp_snap.returncode, 0, cp_snap.stdout + cp_snap.stderr)

            # Adding inline code, ref-title dash, and placeholder spec dash -> zero prose dash warning
            supp.write_text(
                "# Supplementary Information\n\n## Supplementary Note 1\n\n"
                "Pre-existing archival note—kept intact. Code example `a — b` ok.\n\n"
                "<!-- FIGURE-PLACEHOLDER: Supplementary Fig. 1 | status: pending-render -->\n"
                "**Supplementary Fig. 1 | Example.**\n"
                "- **Panel a (Schematic — SVG):** Layout note.\n"
                "<!-- /FIGURE-PLACEHOLDER -->\n\n"
                "## Supplementary References\n\n"
                "1. Doe, J. Study title — subtitle. *J. Test* **1**, 1 (2025).\n",
                encoding="utf-8",
            )
            cp_ok = run_cli("audit-diff", "--before", str(bk_dir), "--draft", str(draft), "--supp", str(supp), "--json")
            self.assertEqual(cp_ok.returncode, 0, cp_ok.stdout + cp_ok.stderr)
            ok_warns = json.loads(cp_ok.stdout)["preflight"]["HARD_INVARIANTS"]["warnings"]
            self.assertFalse(any("prose em dash" in w or "spaced en dash" in w for w in ok_warns), ok_warns)

            # Introducing one new prose em dash and one spaced en dash -> advisory warning emitted
            supp.write_text(
                "# Supplementary Information\n\n## Supplementary Note 1\n\n"
                "Pre-existing archival note—kept intact. New edit—bad and also – bad.\n",
                encoding="utf-8",
            )
            cp_warn = run_cli("audit-diff", "--before", str(bk_dir), "--draft", str(draft), "--supp", str(supp), "--json")
            self.assertEqual(cp_warn.returncode, 0, cp_warn.stdout + cp_warn.stderr)
            warn_list = json.loads(cp_warn.stdout)["preflight"]["HARD_INVARIANTS"]["warnings"]
            self.assertTrue(
                any("SUPPLEMENTARY.md" in w and "+1 prose em dash(es)" in w and "+1 prose spaced en dash(es)" in w for w in warn_list),
                warn_list,
            )


if __name__ == "__main__":
    unittest.main()
