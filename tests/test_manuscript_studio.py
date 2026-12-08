#!/usr/bin/env python3
"""Automated regression & packaging test suite for manuscript-studio."""

from __future__ import annotations

import json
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

    def test_global_rules_no_frontmatter(self) -> None:
        rules = (PLUGIN_ROOT / "rules" / "AGENTS.md").read_text(encoding="utf-8")
        self.assertFalse(rules.lstrip().startswith("---"), "rules/AGENTS.md must not have YAML frontmatter")
        self.assertIn("/ms-scrutinize", rules)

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

            # Verify every relative markdown link resolves to an existing file
            for m in re.finditer(r"\[[^\]]+\]\((\.\./[^)#]+)\)", text):
                rel = m.group(1)
                resolved = (skill_md.parent / rel).resolve()
                self.assertTrue(resolved.is_file(), f"{sname}: broken relative link '{rel}' -> {resolved}")

            if sname in SPECIALIST_SKILLS:
                self.assertIn("Self-Review", text, f"{sname}: missing mandatory self-review step")
                self.assertIn("report_tools.py", text, f"{sname}: missing report_tools.py validate command")


class TestReportToolsValidateAndInventory(unittest.TestCase):
    def _make_report(
        self,
        skill: str,
        prefix: str,
        sha: str,
        cards_md: str,
        count: int,
        include_log: bool = True,
    ) -> str:
        log_block = "\n## Self-Review Audit Log\n- **Verifier:** Fresh read-only subagent\n- **Items Checked:** 1\n" if include_log else ""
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

    def test_validate_pass_and_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            card = """### [LIT-01] Add Smith et al. (2025)
- **Priority:** HIGH
- **Category:** `add_citation`
- **Target:** `draft.md :: Results — Section 2`
- **Status:** `proposed`
- **Depends On:** `none`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Direct prior work on phage tail clustering (DOI: 10.1038/example).
- **Action:** Cite Smith et al. (2025) in Results §2.
- **Self-Review Check:** `VERIFIED` — DOI and abstract checked.
"""
            good = root / "01_lit_novelty.md"
            good.write_text(self._make_report("ms-novelty", "LIT", "a" * 64, card, 1), encoding="utf-8")
            cp = run_cli("validate", str(good), "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            self.assertTrue(json.loads(cp.stdout)["valid"])

            # Missing Self-Review Audit Log must fail
            no_log = root / "bad_nolog.md"
            no_log.write_text(self._make_report("ms-novelty", "LIT", "a" * 64, card, 1, include_log=False), encoding="utf-8")
            self.assertEqual(run_cli("validate", str(no_log)).returncode, 1)

            # Duplicate IDs must fail
            dup = root / "bad_dup.md"
            dup.write_text(self._make_report("ms-novelty", "LIT", "a" * 64, card + "\n" + card, 2), encoding="utf-8")
            self.assertEqual(run_cli("validate", str(dup)).returncode, 1)

            # Zero-card report with audit log passes
            zero = root / "zero.md"
            zero.write_text(self._make_report("ms-novelty", "LIT", "a" * 64, "No changes recommended.", 0), encoding="utf-8")
            self.assertEqual(run_cli("validate", str(zero)).returncode, 0)

    def test_inventory_conflicts_staleness_and_polish_only(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text("# Title\n\n## Results\nBody text.\n", encoding="utf-8")
            rdir = root / "manuscript_reports"

            # Empty/nonexistent -> polish-only eligible
            cp0 = run_cli("inventory", "--reports-dir", str(rdir), "--json")
            self.assertEqual(cp0.returncode, 0)
            self.assertTrue(json.loads(cp0.stdout)["polish_only_eligible"])

            rdir.mkdir()
            import hashlib
            real_sha = hashlib.sha256(draft.read_bytes()).hexdigest()

            cut_card = """### [CUT-01] Shelve noisy sensitivity analysis
- **Priority:** HIGH
- **Category:** `OFF_STORY`
- **Target:** `draft.md :: Results — Section 2`
- **Status:** `approved`
- **Depends On:** `none`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Off-story tangent.
- **Action:** Move to SHELVED_RESULTS.md.
- **Self-Review Check:** `VERIFIED` — no dependencies.
"""
            exp_card = """### [EXP-01] Expand sensitivity analysis across 3 new cohorts
- **Priority:** MEDIUM
- **Category:** `external_validation`
- **Target:** `draft.md :: Results — Section 2`
- **Status:** `proposed`
- **Depends On:** `none`
- **Potential Conflicts:** `none`
- **Evidence & Rationale:** Strengthens generalizability.
- **Action:** Run cohort script.
- **Self-Review Check:** `VERIFIED` — cohort files exist.
"""
            (rdir / "03_prune_cut.md").write_text(
                self._make_report("ms-prune", "CUT", real_sha, cut_card, 1), encoding="utf-8"
            )
            (rdir / "05_analysis_expand.md").write_text(
                self._make_report("ms-expand", "EXP", "0" * 64, exp_card, 1), encoding="utf-8"
            )

            cp = run_cli("inventory", "--reports-dir", str(rdir), "--manuscript", str(draft), "--json")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            inv = json.loads(cp.stdout)
            self.assertEqual(inv["report_count"], 2)
            self.assertEqual(inv["totals"]["approved"], 1)
            self.assertEqual(inv["totals"]["proposed"], 1)
            self.assertEqual(len(inv["stale_reports"]), 1)
            self.assertEqual(inv["stale_reports"][0]["report"], "05_analysis_expand.md")
            self.assertEqual(len(inv["conflicts"]), 1)
            self.assertEqual(inv["conflicts"][0]["type"], "cut_vs_keep_or_expand")


class TestSnapshotPreflightAuditRenumberArchive(unittest.TestCase):
    def test_snapshot_restore_and_tamper_detection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            shelved = root / "SHELVED_RESULTS.md"
            draft.write_text("Original content 42.5%.\n", encoding="utf-8")
            bk = root / "backup"

            cp_snap = run_cli("snapshot", "--files", str(draft), str(shelved), "--out", str(bk), "--json")
            self.assertEqual(cp_snap.returncode, 0, cp_snap.stderr)

            # Modify draft and create SHELVED_RESULTS.md
            draft.write_text("Modified content 99.9%.\n", encoding="utf-8")
            shelved.write_text("## [CUT-01] Shelved\n", encoding="utf-8")

            cp_rest = run_cli("restore", "--backup", str(bk), "--json")
            self.assertEqual(cp_rest.returncode, 0, cp_rest.stderr)
            self.assertEqual(draft.read_text(encoding="utf-8"), "Original content 42.5%.\n")
            self.assertFalse(shelved.exists(), "Newly created file should be removed on restore")

            # Tamper with backup file -> restore must fail closed
            bk_file = next((bk / "files").iterdir())
            bk_file.write_text("CORRUPTED", encoding="utf-8")
            self.assertEqual(run_cli("restore", "--backup", str(bk)).returncode, 1)

    def test_preflight_placeholders_hard_vs_style(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text(
                """# Study Title

## Abstract

We analyze 120 genomes and observe a 2.4-fold effect (P = 0.001) [1].

## Introduction

Prior work studied host range [1]. We test receptor divergence across 120 genomes.

## Results

Receptor divergence predicts host switching in our cohort (Fig. 1a and Fig. 2b) — a delve into biology.

**Fig. 1 | Receptor divergence across clades.** Panel **a** shows divergence across n = 120 genomes (two-sided Mann–Whitney test, P = 0.001).

<!-- FIGURE-PLACEHOLDER: Fig. 2 | status: pending-render -->
**Fig. 2 | Cross-cohort validation of host-switching signal.**
*(Figure placeholder — pending final render; TODO fill final font size)*
- **Panel a:** Scatter plot of divergence vs host range (`data/cohort.tsv`).
- **Panel b:** Forest plot across 5 cohorts with 95% CIs.
- **Draft legend:** Cross-cohort validation across n = 120 genomes (two-sided test, P = 0.004).
<!-- /FIGURE-PLACEHOLDER -->

## Discussion

Our results demonstrate consistent predictive power across cohorts [1].

## References

1. Author A. Title. Journal (2024).
""",
                encoding="utf-8",
            )

            cp = run_cli(
                "preflight",
                "--draft",
                str(draft),
                "--max-main-words",
                "100",
                "--max-abstract-words",
                "30",
                "--max-legend-words",
                "40",
                "--spelling",
                "us",
                "--json",
            )
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            res = json.loads(cp.stdout)
            self.assertTrue(res["HARD_INVARIANTS"]["passed"])
            # Placeholder Fig. 2 recognized as valid anchor and listed in PLACEHOLDER_STATUS
            phs = res["PLACEHOLDER_STATUS"]["pending_figure_placeholders"]
            self.assertEqual(len(phs), 1)
            self.assertEqual(phs[0]["label"], "Fig. 2")
            self.assertEqual(phs[0]["panels"], ["a", "b"])
            # Style diagnostics detected em dash and AI tell without failing HARD_INVARIANTS
            self.assertEqual(res["STYLE_DIAGNOSTICS"]["prose_em_dashes"], 1)
            self.assertTrue(any("delve" in h.lower() for h in res["STYLE_DIAGNOSTICS"]["ai_tell_hits"]))

            # Now introduce hard blockers inside Results: mixed UK spelling + broken Fig. 9 + prose [TODO] leak + missing [99]
            updated = draft.read_text(encoding="utf-8").replace(
                "## Discussion",
                "We analyse Fig. 9 here [TODO] and cite [99].\n\n## Discussion",
            )
            draft.write_text(updated, encoding="utf-8")
            cp_bad = run_cli("preflight", "--draft", str(draft), "--spelling", "us", "--json")
            self.assertEqual(cp_bad.returncode, 1)
            blockers_joined = " ".join(json.loads(cp_bad.stdout)["HARD_INVARIANTS"]["blockers"])
            self.assertIn("Fig. 9", blockers_joined)
            self.assertIn("TODO", blockers_joined)
            self.assertIn("99", blockers_joined)
            self.assertIn("analyse", blockers_joined)

    def test_audit_diff_shelved_conservation_and_template_lock(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.template.md"
            shelved = root / "SHELVED_RESULTS.md"
            draft.write_text(
                """# Title

## Results

Core finding reaches {{main_auc}} (84.2%, n = 120).
Side finding had 61.7% accuracy (n = 15).
""",
                encoding="utf-8",
            )
            bk = root / "bk"
            self.assertEqual(run_cli("snapshot", "--files", str(draft), str(shelved), "--out", str(bk)).returncode, 0)

            # Shelve the side finding into SHELVED_RESULTS.md
            draft.write_text(
                """# Title

## Results

Core finding reaches {{main_auc}} (84.2%, n = 120).
""",
                encoding="utf-8",
            )
            shelved.write_text(
                """## [CUT-01] Side finding
### Verbatim Shelved Content
Side finding had 61.7% accuracy (n = 15).
""",
                encoding="utf-8",
            )
            cp = run_cli("audit-diff", "--before", str(bk), "--shelved", str(shelved), "--json")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            res = json.loads(cp.stdout)
            self.assertEqual(res["numeric_diff"]["unaccounted_dropped_tokens"], {})
            self.assertIn("61.7%", res["numeric_diff"]["moved_to_shelved_tokens"])
            self.assertIn("15", res["numeric_diff"]["moved_to_shelved_tokens"])

            # Dropping a {{placeholder}} must fail HARD_INVARIANTS
            draft.write_text("# Title\n\n## Results\n\nCore finding reaches 0.91 (84.2%, n = 120).\n", encoding="utf-8")
            cp_tpl = run_cli("audit-diff", "--before", str(bk), "--shelved", str(shelved), "--json")
            self.assertEqual(cp_tpl.returncode, 1)
            self.assertIn("{{main_auc}}", json.loads(cp_tpl.stdout)["template_placeholder_diff"]["dropped"])

    def test_strict_no_numeric_change_and_legacy_cut_findings(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            draft.write_text("# Title\n\n## Results\n\nAccuracy was 84.2% (n = 120). Side check: 19.5%.\n", encoding="utf-8")
            bk = root / "bk"
            self.assertEqual(run_cli("snapshot", "--files", str(draft), "--out", str(bk)).returncode, 0)

            # Mutating 84.2% -> 84.3% under --strict-no-numeric-change must fail
            draft.write_text("# Title\n\n## Results\n\nAccuracy was 84.3% (n = 120). Side check: 19.5%.\n", encoding="utf-8")
            cp_strict = run_cli("audit-diff", "--before", str(bk), "--strict-no-numeric-change", "--json")
            self.assertEqual(cp_strict.returncode, 1)

            # Auto-detect legacy CUT_FINDINGS.md
            draft.write_text("# Title\n\n## Results\n\nAccuracy was 84.2% (n = 120).\n", encoding="utf-8")
            (root / "CUT_FINDINGS.md").write_text("## Cut\nSide check: 19.5%.\n", encoding="utf-8")
            cp_legacy = run_cli("audit-diff", "--before", str(bk), "--json")
            self.assertEqual(cp_legacy.returncode, 0, cp_legacy.stdout + cp_legacy.stderr)
            res = json.loads(cp_legacy.stdout)
            self.assertEqual(res["numeric_diff"]["unaccounted_dropped_tokens"], {})
            self.assertIn("19.5%", res["numeric_diff"]["moved_to_shelved_tokens"])

    def test_renumber_citations_and_supp_notes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root / "draft.md"
            supp_shared = root / "SUPPLEMENTARY_SHARED.md"
            supp_indep = root / "SUPPLEMENTARY_INDEP.md"

            draft.write_text(
                """# Title

## Results

First cite [3], then [1, 3], see Supplementary Note 2 before Supplementary Note 1.

## References

1. First Original Ref.
2. Uncited Ref.
3. Third Original Ref.
""",
                encoding="utf-8",
            )
            supp_shared.write_text(
                """## Supplementary Note 1
Details citing [3].

## Supplementary Note 2
More details citing [1].
""",
                encoding="utf-8",
            )
            supp_indep.write_text(
                """## Supplementary Note 3
Independent ref [1].

## References

1. Independent SI Ref.
""",
                encoding="utf-8",
            )

            cp = run_cli(
                "renumber",
                "--draft",
                str(draft),
                "--supp",
                str(supp_shared),
                "--supp",
                str(supp_indep),
                "--citations",
                "--supp-notes",
                "--json",
            )
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            data = json.loads(cp.stdout)
            self.assertEqual(data["citations"]["mapping"], {"3": 1, "1": 2, "2": 3})
            self.assertEqual(data["citations"]["skipped_independent_bib_supplements"], ["SUPPLEMENTARY_INDEP.md"])
            self.assertEqual(data["supp_notes"]["mapping"], {"2": 1, "1": 2, "3": 3})

            new_draft = draft.read_text(encoding="utf-8")
            self.assertIn("First cite [1], then [1, 2], see Supplementary Note 1 before Supplementary Note 2.", new_draft)
            self.assertIn("1. Third Original Ref.", new_draft)
            self.assertIn("2. First Original Ref.", new_draft)
            # Independent-bib supplement kept its own citation [1] intact
            self.assertIn("Independent ref [1].", supp_indep.read_text(encoding="utf-8"))

    def test_archive_round(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            rdir = Path(td) / "manuscript_reports"
            (rdir / "backups" / "bk1").mkdir(parents=True)
            (rdir / "01_lit_novelty.md").write_text("# Lit\n", encoding="utf-8")
            (rdir / "SYNTHESIS_PLAN.md").write_text("# Plan\n", encoding="utf-8")
            (rdir / "IMPLEMENTATION_LOG.md").write_text("# Log\n", encoding="utf-8")

            cp = run_cli("archive-round", "--reports-dir", str(rdir), "--label", "r1", "--json")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = json.loads(cp.stdout)
            self.assertEqual(len(res["moved_files"]), 3)
            self.assertEqual(list(rdir.glob("*.md")), [])
            self.assertTrue((rdir / "backups" / "bk1").is_dir())
            self.assertTrue((Path(res["archive_dir"]) / "IMPLEMENTATION_LOG.md").is_file())


if __name__ == "__main__":
    unittest.main()
