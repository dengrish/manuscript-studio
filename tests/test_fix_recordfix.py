"""Reporting and archive regression tests on isolated temporary runs."""
from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_manuscript_studio import ms_reports as records, run_cli


class ReportRecords(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.draft = self.root / "draft.md"
        self.draft.write_text("Version one\n", encoding="utf-8")
        self.r = self.root / "manuscript_reports" / "review1"
        self.r.mkdir(parents=True)
        self.file = self.r / "03_prune_cut.md"
        self.digest = hashlib.sha256(self.draft.read_bytes()).hexdigest()
        self.text = f"""---
skill: ms-prune
generated_at: 2026-04-04
manuscript_files:
  - {json.dumps(str(self.draft))}
manuscript_sha256:
  {json.dumps(str(self.draft))}: "{self.digest}"
self_review_status: PASSED
target_venue: Example
recommendation_count: 1
---

## Recommendations
### [CUT-01] Remove extra graphic
- **Priority:** HIGH
- **Category:** `remove`
- **Target:** `draft.md :: Fig. 2`
- **Status:** approved
- **Depends On:** none
- **Potential Conflicts:** none
- **Evidence & Rationale:** Duplicates a plot.
  Check the full legend as well.
- **Action:** Remove only one panel.
  Retain the caveat in the adjacent paragraph.
- **Self-Review Check:** `VERIFIED` — Compared both plots.
## Self-Review Audit Log
- Reviewed both graphics.
"""
        self.parse(self.text)

    def parse(self, body):
        self.file.write_text(body, encoding="utf-8")
        return records.parse_report(self.file)

    def cli(self, *args, expected=0):
        cp = run_cli(*map(str, args), "--json")
        self.assertEqual(cp.returncode, expected, cp.stdout + cp.stderr)
        return json.loads(cp.stdout)

    def inventory(self, *args, expected=0):
        return self.cli("inventory", "--reports-dir", self.r, "--strict", *args, expected=expected)

    def test_decisions_are_single_line_and_unique(self):
        for status in ("approved\n- **Status:** rejected", "rejected\n- **Status:** approved",
                       "rejected\nNote from author", "proposed\n  - **Status:** rejected",
                       "approved\n- **status:** proposed", "\n  proposed"):
            with self.subTest(status=status):
                self.assertTrue(self.parse(self.text.replace("approved", status))["card_errors"])
                inv = self.inventory(expected=1)
                self.assertFalse(any(inv["totals"].values()))
                self.assertFalse(any(inv["active_priorities"].values()))
        parsed = self.parse(self.text.replace("approved", "`rejected` <!-- author note -->"))
        self.assertTrue(parsed["valid"], parsed["errors"])
        self.assertEqual(self.inventory()["totals"]["rejected"], 1)
        self.assertIn("Retain", parsed["cards"][0]["fields"]["Action"])

    def test_status_lookalike_in_code_stays_sealed(self):
        text = self.text.replace("Remove only one panel.",
                                 "Only an example\n```\n- **Status:** approved\n```")
        self.assertTrue(self.parse(text)["valid"])
        sealed = records.report_seal_text(self.file)
        self.parse(text.replace("approved", "rejected", 1))
        self.assertEqual(records.report_seal_text(self.file), sealed)
        self.parse(text.replace("approved", "rejected"))
        self.assertNotEqual(records.report_seal_text(self.file), sealed)

    def test_whole_field_dependencies(self):
        self.assertEqual(records.parse_dependencies("`[CUT-02], [FIG-03]`"), ["CUT-02", "FIG-03"])
        self.assertEqual(records.parse_dependencies(" - `LIT-01`\n  - SCR-02"), ["LIT-01", "SCR-02"])
        for dep in ("PR-01", "CUT-1", "cut-02", "[CUT-02], SCR-١٢", "none, CUT-01",
                    "CUT-02, [CUT-02]", "CUT-02 and prose", "CUT-02, bad", "CUT-02,",
                    "CUT-02\n- **Depends On:** none"):
            with self.subTest(dep=dep):
                self.assertTrue(self.parse(self.text.replace("none", dep, 1))["card_errors"])

    def test_invalid_zero_cards_failed_marker_duplicate_action_empty_log(self):
        text = self.text
        clean = (text[:text.index("### [CUT")] + "No changes recommended.\n"
                 + text[text.index("## Self-Review"):]).replace("count: 1", "count: 0")
        self.assertTrue(self.parse(clean)["valid"])
        for broken in (clean.replace("No changes recommended.", "### [CUT-1] Extra"),
                       clean.replace("## Self-Review", "### [CUT-1] Extra\n## Self-Review"),
                       clean.replace("No changes recommended.", ""),
                       text.replace("VERIFIED", "FAILED"),
                       text.replace("Remove only", "Try.\n- **Action:** Remove only"),
                       text[:text.index("## Self-Review")].replace(
                           "### [CUT", "## Self-Review Audit Log\n### [CUT")):
            with self.subTest(broken=broken):
                self.assertFalse(self.parse(broken)["valid"])

    def test_explicit_target_mismatch(self):
        self.assertEqual(self.inventory("--manuscript", self.draft)["stale_reports"], [])
        other = self.root / "v2" / self.draft.name
        other.parent.mkdir()
        other.write_text("New version", encoding="utf-8")
        inv = self.inventory("--manuscript", other, expected=1)
        self.assertEqual(inv["unmatched_manuscripts"], [str(other)])
        self.assertTrue(inv["stale_reports"])

    def test_pending_and_archived_state(self):
        self.file.unlink()
        regression = self.r / "regression"
        regression.mkdir()
        (regression / "STRENGTHS.md").write_text("Private", encoding="utf-8")
        self.assertTrue(self.inventory()["polish_only_eligible"])
        (self.r / "deep").mkdir()
        (self.r / "deep" / "plan.json").write_text("{}", encoding="utf-8")
        archived = self.r / "old"
        archived.mkdir()
        (archived / "run_meta.json").write_text("{}", encoding="utf-8")
        self.assertFalse(self.inventory(expected=1)["polish_only_eligible"])
        triage = run_cli("inventory", "--reports-dir", str(self.r), "--triage-md")
        self.assertIn("Unfinished", triage.stdout)
        self.assertNotIn("eligible for polish", triage.stdout)
        compare = self.cli("compare-runs", "--reports-root", self.r.parent, "--active-only")
        self.assertEqual(compare["pending_run_dirs"], [str(self.r)])
        self.assertFalse(compare["consensus_targets"])

    def test_target_overlap_scoped_to_file_and_version(self):
        other = self.r.parent / "review2" / self.file.name
        other.parent.mkdir()
        for body in (self.text.replace("draft.md ::", "supp.md ::"),
                     self.text.replace(self.digest, "b" * 64)):
            other.write_text(body, encoding="utf-8")
            comparison = self.cli("compare-runs", "--reports-root", self.r.parent)
            self.assertFalse(comparison["consensus_targets"])
            self.assertEqual(len(comparison["unique_high_findings"]), 2)
        other.write_text(self.text.replace("Fig. 2", "Fig. 2a"), encoding="utf-8")
        self.assertEqual(len(self.cli("compare-runs", "--reports-root", self.r.parent)["consensus_targets"]), 1)
        other.write_text(self.text.replace("VERIFIED", "FAILED"), encoding="utf-8")
        comparison = self.cli("compare-runs", "--reports-root", self.r.parent, "--strict", expected=1)
        self.assertFalse(comparison["consensus_targets"])
        self.assertEqual(len(comparison["unique_high_findings"]), 1)

    def test_unreadable_report_does_not_hide_siblings(self):
        (self.r / "broken.md").write_bytes(b"\xff")
        inv = self.inventory(expected=1)
        self.assertEqual(inv["invalid_reports"], ["broken.md"])
        self.assertEqual(inv["totals"]["approved"], 1)
        comparison = self.cli("compare-runs", "--run", self.r, expected=1)
        self.assertIn("broken.md", comparison["runs"][0]["report_errors"])
        self.assertEqual(len(comparison["unique_high_findings"]), 1)

    def test_settings_duplicates_and_overrides(self):
        cfg = self.r / "studio_config.json"
        for first, last in (("true", "false"), ("false", "true")):
            cfg.write_text('{"allow_manuscript_edits":%s,"allow_manuscript_edits":%s}' %
                           (first, last), encoding="utf-8")
            result = run_cli("config", "check", "--action", "manuscript", "--reports-dir", str(self.r))
            self.assertEqual(result.returncode, 1)
            self.assertIn("Duplicate config key", result.stderr)
            self.assertIn(str(cfg), result.stderr)
        cfg.write_text("{}", encoding="utf-8")
        parent = self.r.parent / cfg.name
        parent.write_text('{"allow_manuscript_edits":false}', encoding="utf-8")
        state = self.cli("config", "show", "--reports-dir", self.r)
        self.assertIs(state["parent_overrides_by_path"][str(parent)]["allow_manuscript_edits"], False)

    def test_archive_uses_sequence_not_label_or_suffix(self):
        with mock.patch.object(records.datetime, "datetime") as dt:
            dt.now.return_value.strftime.return_value = "20260401_100000"
            for i, label in enumerate(["reviewed"] + ["final"] * 10):
                self.parse(self.text.replace("extra graphic", f"extra graphic {i}"))
                self.cli("archive-round", "--reports-dir", self.r, "--label", label)
        compared = self.cli("compare-runs", "--run", self.r)
        self.assertEqual(compared["unique_high_findings"][0]["title"], "Remove extra graphic 10")
        marker = next((self.r / "history").glob("round_*/.round-sequence"))
        marker.write_text("corrupt", encoding="utf-8")
        failed = run_cli("compare-runs", "--run", str(self.r))
        self.assertEqual(failed.returncode, 1)
        self.assertIn("Malformed archive sequence", failed.stderr)
        self.assertNotIn("Traceback", failed.stderr)
