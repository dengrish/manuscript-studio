"""Synthetic report integrity checks for discovery, live verification and history."""
from pathlib import Path
import json
import os
import unittest
from unittest.mock import patch

import test_fix_recordfix as fixtures
from test_manuscript_studio import ms_reports as records, run_cli


class ReportIntegrity(unittest.TestCase):
    def setUp(self):
        f = fixtures.ReportRecords()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.f = f
        self.cli = f.cli
        self.reviewed = f.text.replace("- Reviewed both", "- **Verifier:** Reader-A\n- Reviewed both")

    def fresh(self, label="ms-prune"):
        meta = self.cli("init-run", "--reports-root", self.f.root / "jobs", "--label", label)
        return Path(meta["run_dir"])

    def test_incomplete_metadata_and_empty_workflow_dirs_never_waive_pending(self):
        folder = self.fresh()
        for sub in ("deep", "regression"):
            (folder / sub).mkdir()
        meta = folder / "run_meta.json"
        original = meta.read_bytes()
        for content in (original, b"{", b"[]", b"{}", b'{"records_schema":2}', None):
            if content is None:
                meta.unlink()
            else:
                meta.write_bytes(content)
            for path in (folder, folder.parent):
                result = self.cli("inventory", "--reports-dir", path, "--strict", expected=1)
                self.assertFalse(result["polish_only_eligible"])
                self.assertEqual(result["pending_run_dirs"], [str(folder)])
            result = self.cli("compare-runs", "--reports-root", folder.parent, "--strict",
                              "--active-only", expected=1)
            self.assertEqual(result["pending_run_dirs"], [str(folder)])
        self.assertEqual(self.f.inventory()["totals"]["approved"], 1)  # legacy flat folder

    def test_live_external_coverage_and_no_report_authorized_reads(self):
        folder = self.fresh("ms-peer-review")
        letter = self.f.root / "peer.md"
        letter.write_bytes(self.f.draft.read_bytes())  # distinct file, same content
        ext = run_cli("hash", "--absolute", "--external", str(letter)).stdout
        body = (self.reviewed.replace("ms-prune", "ms-peer-review").replace("CUT-", "REV-")
                .replace("self_review_status:", ext + "self_review_status:").replace("approved", "rejected"))
        path = folder / "09_peer_review.md"
        path.write_text(body, encoding="utf-8")
        args = ("--reports-dir", folder, "--manuscript", self.f.draft)
        with patch.object(records, "sha256_file", wraps=records.sha256_file) as check:
            missing = self.cli("inventory", *args, "--strict", expected=1)
            self.assertEqual(missing["unchecked_external"], [path.name])
            self.assertNotIn(letter, [x.args[0] for x in check.call_args_list])
        live = (*args, "--external", letter)
        self.assertTrue(self.cli("inventory", *live, "--strict")["reports"][0]["inputs_verified"])
        letter.write_text("Updated request", encoding="utf-8")
        stale = self.cli("inventory", *live, "--strict", expected=1)
        self.assertEqual(stale["reports"][0]["external_status"], "stale")
        self.assertFalse(stale["totals"]["rejected"])
        for supplied in (args, live):
            self.assertEqual(run_cli("archive-round", *map(str, supplied), "--label", "rejected").returncode, 1)
        letter.write_bytes(self.f.draft.read_bytes())
        self.assertTrue(self.cli("archive-round", *live, "--label", "rejected")["sources_verified"])

    def test_aliased_inputs_and_merged_citations(self):
        alias = self.f.root / "alias.md"
        os.link(self.f.draft, alias)
        with self.assertRaisesRegex(ValueError, "physical source"):
            records.verify_standalone_reports([self.f.file], [self.f.draft], [alias])
        sources = ["A.md", "B.md"]
        for sep in (", ", "\n"):
            with self.assertRaisesRegex(ValueError, "semicolons"):
                records._check_external_card("A.md :: R1" + sep + "B.md :: R2", sources)
        self.assertEqual(records._check_external_card("A.md :: R1; B.md :: R2", sources), set(sources))

    def test_wrapped_and_ambiguous_locators_and_fenced_examples(self):
        f = self.f
        f.parse(f.text.replace("Fig. 2", "Suppl. Fig. 2"))
        other = f.r / "04_analysis_audit.md"
        scr = (f.text.replace("ms-prune", "ms-scrutinize").replace("CUT-", "SCR-")
               .replace("remove", "verify"))
        other.write_text(scr.replace(":: Fig. 2", "::\n  Supplementary Fig. 2"), encoding="utf-8")
        self.assertEqual(f.inventory()["conflicts"][0]["type"], "scrutinize_vs_cut")
        self.assertIn("Suppl. Fig. 2", run_cli("inventory", "--reports-dir", str(f.r), "--triage-md").stdout)
        other.write_text(scr, encoding="utf-8")
        f.parse(f.text.replace("Fig. 2", "Fig. 3").replace("Conflicts:** none",
                                                       "Conflicts:** none\n~~~\nSCR-01\n~~~"))
        self.assertFalse(f.inventory()["conflicts"])
        copy = f.root / "nested" / f.draft.name
        copy.parent.mkdir()
        copy.write_bytes(f.draft.read_bytes())
        manifest = run_cli("hash", "--absolute", str(f.draft), str(copy)).stdout
        f.parse(f.text[:f.text.index("manuscript_files:")] + manifest +
                f.text[f.text.index("self_review_status:"):].replace("draft.md ::", "draft.md\n   ::"))
        self.assertIn("ambiguous Target", str(f.inventory(expected=1)["reports"][0]["errors"]))

    def test_disputed_controls_and_copied_provenance(self):
        run = self.fresh()
        report = run / self.f.file.name
        for text in (self.reviewed.replace("Reader-A", "[pending]"),
                     self.reviewed.replace("skill:", r'"self\x5freview_status": FAILED' + "\nskill:"),
                     self.reviewed.replace("Reviewed both graphics.", "No independent review was performed."),
                     self.reviewed.replace("## Self-Review", "- [x] **Status:** rejected\n## Self-Review"),
                     self.reviewed.replace("skill:", "run_id: another-run\nskill:"),
                     self.reviewed.replace("draft.md :: Fig. 2", "draft.md ::")):
            report.write_text(text, encoding="utf-8")
            inv = self.cli("inventory", "--reports-dir", run, "--strict", expected=1)
            self.assertFalse(inv["totals"]["approved"])
        report.write_text(self.reviewed, encoding="utf-8")
        self.assertEqual(self.cli("inventory", "--reports-dir", run, "--strict")["totals"]["approved"], 1)

    def test_blocked_prerequisites_are_transitive_and_cycles_stay_visible(self):
        f = self.f
        other = f.r / "04_analysis_audit.md"
        other.write_text(f.text.replace("ms-prune", "ms-scrutinize").replace("CUT-", "SCR-")
                         .replace("On:** none", "On:** CUT-01"), encoding="utf-8")
        for dep in ("SCR-01", "LIT-01"):
            f.parse(f.text.replace("On:** none", "On:** " + dep))
            inv = f.inventory(expected=1)
            self.assertFalse(inv["totals"]["approved"])
            self.assertEqual(inv["blocked_ids"], ["CUT-01", "SCR-01"])
            self.assertEqual(bool(inv["dependency_cycle"]), dep == "SCR-01")
            cmp = self.cli("compare-runs", "--run", f.r, "--strict", expected=1)
            self.assertFalse(cmp["unique_high_findings"])
            self.assertEqual(cmp["runs"][0]["blocked_ids"], inv["blocked_ids"])

    def test_damaged_rejection_cannot_resurrect_approval(self):
        run = self.fresh()
        path = run / self.f.file.name
        for label in ("reviewed", "rejected"):
            body = self.reviewed if label == "reviewed" else self.reviewed.replace("approved", "rejected")
            path.write_text(body, encoding="utf-8")
            archive = self.cli("archive-round", "--reports-dir", run, "--label", label,
                               "--manuscript", self.f.draft)
            manifest = Path(archive["archive_dir"]) / "manifest.json"
            plugin = Path(__file__).resolve().parents[1] / "plugin.json"
            self.assertEqual(json.loads(manifest.read_text(encoding="utf-8"))["check_version"],
                             json.loads(plugin.read_text(encoding="utf-8"))["version"])
        last = Path(archive["archive_dir"])
        compare = ("compare-runs", "--run", run, "--strict")
        self.assertFalse(self.cli(*compare)["unique_high_findings"])
        self.assertNotEqual(run_cli(*map(str, compare), "--run", str(last)).returncode, 0)
        (last / path.name).unlink()
        for replacement in (None, self.reviewed):
            if replacement:
                (last / path.name).write_text(replacement, encoding="utf-8")
            failed = self.cli(*compare, expected=1)
            self.assertTrue(failed["runs"][0]["scope_errors"])
            self.assertFalse(failed["unique_high_findings"])
            self.assertFalse(self.cli(*compare, "--active-only")["unique_high_findings"])
