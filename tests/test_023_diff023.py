"""Audit the right documents against a complete, uncontaminated baseline."""
import json
import os
from pathlib import Path
import tempfile
import unittest

from test_manuscript_studio import run_cli


class DiffAudit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.draft = self.root / "paper.md"
        self.supp = self.root / "supplement.md"
        self.snap = self.root / "backup"
        self.pair("There were 71 samples.", "We included 38 specimens.")

    def pair(self, main, supp):
        self.draft.write_text("## Results\n\n" + main + "\n", encoding="utf-8")
        self.supp.write_text("## Methods\n\n" + supp + "\n", encoding="utf-8")

    def snapshot(self, *additional):
        result = run_cli("snapshot", "--files", str(self.draft), str(self.supp),
                         *map(str, additional), "--out", str(self.snap), "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)["files"]

    def audit(self, code, *args):
        result = run_cli("audit-diff", "--before", str(self.snap), *map(str, args), "--json")
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result

    def test_bad_text_baseline_even_when_it_matches_live_file(self):
        files = self.snapshot()
        self.pair("There were 72 samples.", "We included 38 specimens.")
        self.audit(1, "--strict-format")
        saved = self.snap / files[0]["backup_rel"]
        saved.write_bytes(self.draft.read_bytes())
        for flags in ([], ["--strict-format"], ["--strict-no-numeric-change"]):
            result = self.audit(1, *flags)
            self.assertIn("Unreliable audit baseline", result.stderr)
            self.assertIn("integrity mismatch", result.stderr)
            self.assertEqual(result.stdout, "")

    def test_bad_binary_baseline_even_if_companion_is_not_scored(self):
        image = self.root / "figure.png"
        image.write_bytes(b"\x89PNG\xff")
        files = self.snapshot(image)
        image.write_bytes(b"\x89PNG\xfe")
        self.audit(0, "--strict-format")
        (self.snap / files[2]["backup_rel"]).write_bytes(b"")
        self.assertIn("Unreliable audit baseline", self.audit(1, "--strict-format").stderr)

    def test_unrelated_numbers_do_not_cancel_across_files(self):
        self.snapshot()
        self.pair("There were 38 samples.", "We included 71 specimens.")
        for flags, code in (([], 0), (["--strict-format"], 1), (["--strict-no-numeric-change"], 1)):
            data = json.loads(self.audit(code, *flags).stdout)
            self.assertEqual(data["numeric_diff"]["added_tokens"], {})
            messages = str(data["numeric_diff"]["meaning_checks"])
            self.assertIn("cross-file", messages)
            self.assertIn("paper.md", messages)
            self.assertIn("supplement.md", messages)

    def test_opposing_relations_survive_pooling(self):
        self.pair("Heart rate: P > 0.05.", "Blood pressure: P < 0.05.")
        self.snapshot()
        self.pair("Heart rate: P < 0.05.", "Blood pressure: P > 0.05.")
        for flag in ("--strict-format", "--strict-no-numeric-change"):
            data = json.loads(self.audit(1, flag).stdout)
            diff = data["numeric_diff"]
            self.assertTrue(diff["meaning_checks"])
            changed = {Path(diff["meaning_documents"][loc["doc"]])
                       for record in diff["meaning_records"].values() for loc in record["after_sources"]}
            self.assertEqual(changed, {self.draft, self.supp})

    def test_verbatim_move_and_unrelated_mutations(self):
        self.pair("The study ended. There were 71 samples.", "We included 38 specimens.")
        self.snapshot()
        self.pair("The study ended.", "We included 38 specimens. There were\n71 samples.")
        self.audit(0, "--strict-no-numeric-change")
        self.audit(1, "--strict-format")
        self.pair("The study ended.", "We included 38 specimens. There were 71 events.")
        self.audit(1, "--strict-no-numeric-change")

    def test_passage_can_excuse_only_the_actual_move(self):
        self.pair("There were 71 samples. We had 71 events.", "Some details.")
        self.snapshot()
        self.pair("Methods follow.", "Some details. There were 71 samples. We had 71 withdrawals.")
        self.audit(1, "--strict-no-numeric-change")
        self.pair("Methods follow.", "Some details. There were 71 samples. We had 71 events.")
        self.audit(0, "--strict-no-numeric-change")

    def test_template_and_binding_changes(self):
        numbers = self.root / "values.json"
        numbers.write_text('{"n":1, "m":2}', encoding="utf-8")
        self.pair("There were {{n}} patients.", "We considered {{m}} trials.")
        self.snapshot(numbers)
        numbers.write_text('{"n":2, "m":2}', encoding="utf-8")
        for flag in ("--strict-format", "--strict-no-numeric-change"):
            result = json.loads(self.audit(1, flag, "--numbers", numbers).stdout)
            self.assertEqual(result["changed_bindings"], ["{{n}}"])
            self.assertEqual(result["template_binding_comparison"], "changed")
        untracked = json.loads(self.audit(0, "--strict-format").stdout)
        self.assertEqual(untracked["template_binding_comparison"], "not checked")
        numbers.write_text('{"n":1, "m":2}', encoding="utf-8")
        self.pair("There were {{m}} patients.", "We considered {{n}} trials.")
        self.audit(1, "--strict-no-numeric-change", "--numbers", numbers)

    def test_shelf_needs_real_content_and_preserved_inequality(self):
        shelf = self.root / "SHELVED_RESULTS.md"
        self.pair("There were {{n}} patients. P > 0.05.", "Full protocol.")
        self.snapshot(shelf)
        self.pair("Details archived.", "Full protocol.")
        head = "## [CUT-01] Study\n\nRationale {{n}}\n\n### Verbatim Shelved Content\n\n"
        shelf.write_text(head + "P > 0.05.", encoding="utf-8")
        data = json.loads(self.audit(1).stdout)
        self.assertEqual(data["template_placeholder_diff"]["dropped"], {"{{n}}": 1})
        shelf.write_text(head + "There were {{n}} patients. P < 0.05.", encoding="utf-8")
        self.audit(1, "--strict-no-numeric-change")
        shelf.write_text(head + "There were {{n}} patients. P > 0.05.", encoding="utf-8")
        self.audit(0, "--strict-no-numeric-change")

    def test_distinct_baselines_cannot_share_one_override(self):
        other = self.root / "other" / self.supp.name
        other.parent.mkdir()
        other.write_bytes(self.supp.read_bytes())
        self.snapshot(other)
        self.audit(0, "--draft", self.draft, "--supp", self.supp, "--supp", other, "--strict-format")
        problem = self.audit(1, "--after", self.root, "--strict-format")
        self.assertIn("one live audit input", problem.stderr)

    def test_override_cannot_read_the_baseline_as_live_content(self):
        files = self.snapshot()
        after = self.root / "after"
        after.mkdir()
        for path in (self.draft, self.supp):
            (after / path.name).write_bytes(path.read_bytes())
        result = json.loads(self.audit(0, "--after", after, "--strict-format").stdout)
        self.assertEqual({Path(item["path"]).parent for item in result["audit_scope"]}, {after})
        saved = self.snap / files[0]["backup_rel"]
        self.assertIn("overlaps", self.audit(1, "--draft", saved).stderr)
        (after / self.draft.name).unlink()
        try:
            os.link(saved, after / self.draft.name)
        except OSError:
            self.skipTest("Hard links not available")
        self.assertIn("overlaps", self.audit(1, "--after", after, "--strict-format").stderr)

    def test_nonstandard_supplement_reports_scope(self):
        extra = self.root / "tables.md"
        extra.write_text("A total of 18 samples.", encoding="utf-8")
        self.snapshot(extra)
        extra.write_text("A total of 20 samples.", encoding="utf-8")
        data = json.loads(self.audit(0, "--draft", self.draft, "--strict-format").stdout)
        self.assertIn("Outside manuscript audit scope", str(data["preflight"]["HARD_INVARIANTS"]["warnings"]))
        self.audit(1, "--draft", self.draft, "--supp", extra, "--strict-format")

    def test_missing_and_untracked_sources_distinguished(self):
        self.supp.write_text("Plain prose only.", encoding="utf-8")
        self.snapshot()
        self.supp.unlink()
        data = json.loads(self.audit(1, "--strict-format").stdout)
        self.assertIn("removed a snapshotted source", str(data["new_blockers"]))
        extra = self.root / "new.md"
        extra.write_text("Additional notes.", encoding="utf-8")
        result = json.loads(self.audit(0, "--supp", extra).stdout)
        self.assertIn({"path": str(extra), "role": "supp", "live": True, "baseline": "untracked"}, result["audit_scope"])


if __name__ == "__main__":
    unittest.main()
