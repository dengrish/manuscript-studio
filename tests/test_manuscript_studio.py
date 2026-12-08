#!/usr/bin/env python3
"""Automated regression & packaging test suite for manuscript-studio."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
REPORT_TOOLS = PLUGIN_ROOT / "shared" / "scripts" / "report_tools.py"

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
    "ms-synthesize",
]

SPECIALIST_SKILLS = [s for s in EXPECTED_SKILLS if s != "ms-synthesize"]


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(REPORT_TOOLS), *args],
        capture_output=True,
        text=True,
        check=False,
    )


class TestPluginPackaging(unittest.TestCase):
    def test_plugin_json_schema(self) -> None:
        pj = json.loads((PLUGIN_ROOT / "plugin.json").read_text(encoding="utf-8"))
        unknown = set(pj.keys()) - ALLOWED_PLUGIN_FIELDS
        self.assertEqual(unknown, set(), f"Unknown top-level fields in plugin.json: {unknown}")
        self.assertEqual(pj["name"], PLUGIN_ROOT.name)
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
                self.assertIn("report_tools.py", text, f"{sname}: missing report_tools.py validate command")

    def test_contract_regression_guards(self) -> None:
        # C2: ms-novelty self-review must use TypeName `self` (read-only prompt), NOT offline `research`
        nov = (PLUGIN_ROOT / "skills" / "ms-novelty" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("TypeName `self`", nov)
        self.assertNotIn("TypeName `research`", nov)
        # M9/M10: ms-synthesize links cleanly to ../ms-figures/SKILL.md and avoids legacy analysis-gate / Pass-2 phrasing
        syn = (PLUGIN_ROOT / "skills" / "ms-synthesize" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("[ms-figures](../ms-figures/SKILL.md)", syn)
        self.assertNotIn("Pass-2", syn)
        for sname in ("ms-scrutinize", "ms-figures"):
            txt = (PLUGIN_ROOT / "skills" / sname / "SKILL.md").read_text(encoding="utf-8")
            self.assertNotIn("analysis-gate", txt)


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
            cp_bad = run_cli("preflight", "--draft", str(draft), "--supp", str(supp), "--json")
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

    def test_renumber_external_refs_transactional_and_supp_reordering(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            refs = root / "REFERENCES.md"
            supp = root / "SUPPLEMENTARY.md"
            bad_supp = root / "SUPPLEMENTARY_BAD.md"

            draft_orig = """# Nature Study

## Results

First cite [3], code `arr[1]`, interval CI [1, 3], then [1, 3] (Supplementary Notes 2 and 1).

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
            cp_fail = run_cli(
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
                "--supp-notes",
            )
            self.assertEqual(cp_fail.returncode, 1)
            self.assertEqual(draft.read_text(encoding="utf-8"), draft_orig)
            self.assertEqual(refs.read_text(encoding="utf-8"), refs_orig)
            self.assertEqual(supp.read_text(encoding="utf-8"), supp_orig)

            # Now succeed cleanly without bad_supp
            cp_ok = run_cli(
                "renumber",
                "--draft",
                str(draft),
                "--refs",
                str(refs),
                "--supp",
                str(supp),
                "--citations",
                "--supp-notes",
                "--json",
            )
            self.assertEqual(cp_ok.returncode, 0, cp_ok.stdout + cp_ok.stderr)
            new_draft = draft.read_text(encoding="utf-8")
            # C1: ## Online Methods MUST be preserved!
            self.assertIn("## Online Methods", new_draft)
            self.assertIn("Methods cite [3] and use Supplementary Note 1.", new_draft)
            # C5: Inline code and CI interval untouched!
            self.assertIn("code `arr[1]`, interval CI [1, 3], then [1, 2]", new_draft)
            # C10: Plural Supplementary Notes remapped AND physical sections reordered in SUPPLEMENTARY.md!
            self.assertIn("(Supplementary Notes 1 and 2)", new_draft)
            new_supp = supp.read_text(encoding="utf-8")
            pos_n1 = new_supp.index("## Supplementary Note 1")
            pos_n2 = new_supp.index("## Supplementary Note 2")
            self.assertLess(pos_n1, pos_n2)
            self.assertIn("Original note 2 citing [1].", new_supp[pos_n1:pos_n2])
            self.assertIn("Original note 1 citing [2].", new_supp[pos_n2:])

    def test_renumber_figures_and_tables(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            supp = root / "SUPPLEMENTARY.md"
            draft.write_text(
                """# Study

## Results

First we show Fig. 2a and Table 2, followed by Fig. 1 and Table 1, plus Extended Data Fig. 2 then Extended Data Fig. 1 (Supplementary Table 2 before Supplementary Table 1).

**Fig. 1 | Old first.**
<!-- FIGURE-PLACEHOLDER: Fig. 2 | status: pending-render -->
**Fig. 2 | Old second.**
<!-- /FIGURE-PLACEHOLDER -->

**Extended Data Fig. 1 | Old ED 1.**
**Extended Data Fig. 2 | Old ED 2.**
**Table 1 | Old Table 1.**
**Table 2 | Old Table 2.**
""",
                encoding="utf-8",
            )
            supp.write_text(
                """**Supplementary Table 1 | Old ST1.**
**Supplementary Table 2 | Old ST2.**
""",
                encoding="utf-8",
            )
            cp = run_cli("renumber", "--draft", str(draft), "--supp", str(supp), "--figures", "--tables", "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            res = json.loads(cp.stdout)
            self.assertEqual(res["figures"]["fig"], {"2": 1, "1": 2})
            self.assertEqual(res["figures"]["ed_fig"], {"2": 1, "1": 2})
            self.assertEqual(res["tables"]["table"], {"2": 1, "1": 2})
            self.assertEqual(res["tables"]["supp_table"], {"2": 1, "1": 2})
            nd = draft.read_text(encoding="utf-8")
            self.assertIn("First we show Fig. 1a and Table 1, followed by Fig. 2 and Table 2", nd)
            self.assertIn("<!-- FIGURE-PLACEHOLDER: Fig. 1 | status: pending-render -->", nd)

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
            cp1 = run_cli("archive-round", "--reports-dir", str(rdir), "--keep-file", "DEFERRED_BACKLOG.md", "--json")
            self.assertEqual(cp1.returncode, 0)
            self.assertTrue((rdir / "DEFERRED_BACKLOG.md").is_file())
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
            cp = run_cli("renumber", "--draft", str(draft), "--supp", str(supp_indep), "--citations", "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            res = json.loads(cp.stdout)
            self.assertEqual(res["citations"]["skipped_independent_bib_supplements"], ["SUPPLEMENTARY_INDEP.md"])
            self.assertIn("Cite [1].", supp_indep.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
