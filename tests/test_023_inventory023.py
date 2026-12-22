"""Path, version, provenance and lifecycle checks for report discovery."""
from __future__ import annotations

import hashlib
import itertools
import json
import ntpath
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import test_fix_recordfix as fixtures
import test_regression
from test_manuscript_studio import ms_reports as records, run_cli


class Inventory(unittest.TestCase):
    def setUp(self):
        f = fixtures.ReportRecords()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.records = f
        self.cli = f.cli
        self.inv = f.inventory
        self.d = f.draft
        self.g = f.r / "04_analysis_audit.md"
        self.other = f.text.replace("ms-prune", "ms-scrutinize").replace("CUT-01", "SCR-01")
        self.other = self.other.replace("remove", "verify").replace("Depends On:** none", "Depends On:** CUT-01")

    def test_manifest_matches_windows_keys_but_reports_original_paths(self):
        manifest = {
            "manuscript_files": ["./Main.md", "SUPPLEMENTARY.md"],
            "manuscript_sha256": {"main.md": "a" * 64, "Data/Extra.md": "b" * 64},
        }
        errors = []
        with patch.object(os.path, "normcase", ntpath.normcase):
            records._check_manifest(manifest, "manuscript_files", "manuscript_sha256", errors)
        self.assertEqual(len(errors), 2, errors)
        self.assertIn("entry 'SUPPLEMENTARY.md' has no corresponding hash", errors[0])
        self.assertIn("['Data/Extra.md']", errors[1])

    def test_hash_base_dir_order_and_omissions(self):
        f = self.records
        old = f.root / "old" / self.d.name
        old.parent.mkdir()
        old.write_bytes(self.d.read_bytes())
        hashed = run_cli("hash", "--base-dir", str(f.root), str(self.d), str(old))
        self.assertEqual(hashed.returncode, 0)
        existing = f.text[f.text.index("manuscript_files:"):f.text.index("self_review_status:")]
        f.parse(f.text.replace(existing, hashed.stdout))
        for paths in [(old, self.d), (self.d, old)]:
            control = self.inv("--manuscript", paths[0], "--manuscript", paths[1])
            row = control["reports"][0]
            self.assertTrue(row["inputs_verified"])
            self.assertEqual(row["cards"][0]["target_file"], records._path_key(str(self.d)))
        drift = self.inv("--manuscript", old, expected=1)
        self.assertFalse(drift["reports"][0]["inputs_verified"])
        self.assertTrue(drift["stale_reports"])
        self.assertEqual(drift["totals"]["approved"], 0)
        self.d.write_text("Another version", encoding="utf-8")
        self.assertEqual(self.inv("--manuscript", self.d, "--manuscript", old,
                                  expected=1)["stale_reports"][0]["changed_files"], [self.d.name])

    def test_match_sources_against_exhaustive_injections(self):
        # Distinct SHA values must never serve as a path tie breaker.
        paths = [self.records.root / p for p in ("a/d", "b/a/d", "b/d", "other")]
        names = ("d", "a/d", "b/a/d", "b/d", "other", records._path_key(str(paths[0])))
        for size in (1, 2, 3, 4):
            for selected in itertools.combinations(names, size):
                assignments = [dict(zip(selected, chosen)) for chosen in itertools.permutations(paths, size)
                               if all(records._path_key(str(path)) == key or path.as_posix().endswith("/" + key)
                                      for key, path in zip(selected, chosen))]
                given = dict.fromkeys(selected, "x")
                matched, drift = records._match_sources(given, dict.fromkeys(paths, "x"))
                self.assertEqual(not drift, len(assignments) == 1, selected)
                if not drift:
                    self.assertEqual(matched, assignments[0])
        one = {paths[0]: "x", paths[1]: "y"}
        self.assertTrue(records._match_sources({"d": "x"}, one)[1])

    def test_target_identity_and_version_mixing(self):
        f = self.records
        for key in ("draft.md", "./draft.md", str(self.d)):
            self.g.write_text(self.other.replace("draft.md ::", key+" ::"), encoding="utf-8")
            inv = self.inv("--manuscript", self.d)
            self.assertEqual(len(inv["conflicts"]), 1)
            self.assertEqual(len(inv["dependencies"]), 1)
        old = f.root / "old" / self.d.name
        old.parent.mkdir()
        old.write_bytes(self.d.read_bytes())
        self.g.write_text(self.other.replace(json.dumps(str(self.d)), json.dumps(str(old))), encoding="utf-8")
        for args in [(), ("--manuscript", old, "--manuscript", self.d)]:
            inv = self.inv(*args, expected=1)
            self.assertTrue(inv["scope_errors"])
            self.assertFalse(inv["dependencies"])
            self.assertFalse(inv["conflicts"])
        self.g.write_text(self.other.replace(f.digest, "b" * 64), encoding="utf-8")
        self.assertIn("versions", str(self.inv(expected=1)["scope_errors"]))

    def test_card_ids_unique_before_graph(self):
        f = self.records
        self.g.write_text(self.other, encoding="utf-8")
        copy = f.r / "duplicate.md"
        copy.write_text(f.text, encoding="utf-8")
        f.parse(f.text.replace("approved", "rejected"))
        inv = self.inv("--manuscript", self.d, expected=1)
        self.assertEqual(set(inv["invalid_reports"]), {copy.name, f.file.name})
        self.assertEqual(inv["totals"]["approved"], 0)
        self.assertEqual(inv["blocked_ids"], ["SCR-01"])
        self.assertFalse(inv["dependencies"])
        self.assertEqual(inv["dangling_dependencies"][0]["missing_id"], "CUT-01")
        cmp = self.cli("compare-runs", "--run", f.r, "--strict", expected=1)
        self.assertEqual(cmp["runs"][0]["active_card_count"], 0)
        self.assertEqual(cmp["runs"][0]["blocked_ids"], ["SCR-01"])

    def test_external_unavailable_changed_and_current(self):
        f = self.records
        letter = f.root / "reviewer.md"
        letter.write_text("The panel duplicates another plot.", encoding="utf-8")
        ext = run_cli("hash", "--external", "--absolute", str(letter)).stdout
        report = (f.text.replace("ms-prune", "ms-ingest").replace("CUT-", "EXT-")
                  .replace("self_review_status:", ext+"self_review_status:")
                  .replace("- **Action:**", "- **Source:** reviewer.md :: R1\n- **Action:**"))
        f.parse(report)
        args = ["--manuscript", self.d]
        hashed = records.sha256_file
        with patch.object(records, "sha256_file", wraps=hashed) as read_hash:
            unavailable = self.inv(*args, expected=1)
            self.assertNotIn(letter, [x.args[0] for x in read_hash.call_args_list])
        self.assertEqual(unavailable["reports"][0]["external_status"], "unchecked")
        self.assertFalse(unavailable["reports"][0]["inputs_verified"])
        self.assertEqual(unavailable["totals"]["approved"], 0)
        args.extend(["--external", letter])
        control = self.inv(*args)
        self.assertTrue(control["reports"][0]["inputs_verified"])
        self.assertEqual(control["totals"]["approved"], 1)
        letter.write_text("Request withdrawn.", encoding="utf-8")
        drift = self.inv(*args, expected=1)
        self.assertEqual(drift["reports"][0]["external_status"], "stale")
        self.assertEqual(drift["totals"]["approved"], 0)
        self.assertIn("reviewer.md", str(drift["stale_reports"]))
        self.assertFalse(drift["reports"][0]["inputs_verified"])

    def test_pending_specialist_and_explicit_cancellation(self):
        root = self.records.root / "empty"
        folder = Path(self.cli("init-run", "--reports-root", root, "--label", "ms-prune")["run_dir"])
        for path in [root, folder]:
            inv = self.cli("inventory", "--reports-dir", path, "--strict", expected=1)
            self.assertFalse(inv["polish_only_eligible"])
            self.assertEqual(inv["pending_run_dirs"], [str(folder)])
        cmp = self.cli("compare-runs", "--reports-root", root, "--active-only")
        self.assertEqual(cmp["runs"][0]["resume"], "standalone")
        cancelled = self.cli("inventory", "--reports-dir", folder, "--cancel-standalone", "--strict")
        self.assertEqual(cancelled["standalone_state"], "cancelled")
        self.assertTrue(self.cli("inventory", "--reports-dir", root)["polish_only_eligible"])
        self.assertFalse(self.cli("compare-runs", "--reports-root", root, "--active-only")["runs"])
        result = run_cli("inventory", "--reports-dir", str(self.records.r), "--cancel-standalone")
        self.assertNotEqual(result.returncode, 0)

    @unittest.skipIf(os.name == "nt", "Needs local symlink privilege")
    def test_run_spelling_and_linked_report(self):
        f = self.records
        child = f.r.parent / "other"
        child.mkdir()
        alias = f.root / "alias"
        alias.symlink_to(child, target_is_directory=True)
        route = alias / ".." / f.r.name
        self.assertEqual(self.cli("inventory", "--reports-dir", route, "--strict")["totals"]["approved"], 1)
        self.assertEqual(self.cli("compare-runs", "--run", route)["runs"][0]["active_card_count"], 1)
        moved = f.root / "moved"
        f.file.rename(moved)
        f.file.symlink_to(moved)
        invalid = self.inv(expected=1)
        self.assertIn("Linked report", str(invalid["reports"][0]["errors"]))
        self.assertFalse(invalid["polish_only_eligible"])

    def test_reader_comparison_until_disposition(self):
        t = test_regression.Comparison()
        t.setUp()
        self.addCleanup(t.doCleanups)
        root = t.run_dir.parent
        self.assertTrue(self.cli("inventory", "--reports-dir", root)["polish_only_eligible"])
        t.plan()
        self.assertTrue(records.comparison_pending(t.run_dir))
        t.call("position-check")
        t.start()
        for where in (root, t.run_dir):
            inv = self.cli("inventory", "--reports-dir", where, "--manuscript", t.main, "--strict", expected=1)
            self.assertFalse(inv["polish_only_eligible"])
            self.assertEqual(inv["pending_run_dirs"], [str(t.run_dir)])
            self.assertEqual(inv["source_hashes"][str(t.main)], hashlib.sha256(t.main.read_bytes()).hexdigest())
        cmp = self.cli("compare-runs", "--reports-root", root, "--active-only")
        self.assertEqual(cmp["runs"][0]["resume"], "regression-status")
        t.lock()
        t.decide()
        self.assertEqual(t.call("regression-finish")["state"], "pass")
        self.assertFalse(records.comparison_pending(t.run_dir))
        self.assertTrue(self.cli("inventory", "--reports-dir", root)["polish_only_eligible"])

    def test_explicit_abandonment_is_bound_to_the_plan(self):
        t = test_regression.Comparison()
        t.setUp()
        self.addCleanup(t.doCleanups)
        t.plan()
        self.assertTrue(records.comparison_pending(t.run_dir))
        t.call("regression-abandon", "--reason", "The requested edit was withdrawn.")
        inv = self.cli("inventory", "--reports-dir", t.run_dir, "--strict")
        self.assertEqual(inv["comparison_state"], "abandoned")
        self.assertTrue(inv["polish_only_eligible"])
        marker = t.root / "abandoned.json"
        record = json.loads(marker.read_text(encoding="utf-8"))
        marker.write_text(json.dumps(dict(record, plan_sha256="b" * 64)), encoding="utf-8")
        self.assertTrue(records.comparison_pending(t.run_dir))
        self.assertFalse(self.cli("inventory", "--reports-dir", t.run_dir)["polish_only_eligible"])

    def test_frozen_roster_does_not_accept_late_standalone(self):
        from test_deep_review import Workflow
        t = Workflow()
        t.setUp()
        self.addCleanup(t.doCleanups)
        t.complete(8)
        self.assertTrue(t.call("inventory", "--strict", "--json")["report_count"])
        extra = t.r / "late.md"
        extra.write_text(self.records.text.replace("CUT-01", "CUT-99"), encoding="utf-8")
        self.assertTrue(self.cli("inventory", "--reports-dir", t.r, "--strict", expected=1)["scope_errors"])
        cmp = self.cli("compare-runs", "--run", t.r, "--strict", expected=1)
        self.assertTrue(cmp["runs"][0]["scope_errors"])
        self.assertFalse(cmp["runs"][0]["active_card_count"])
        extra.unlink()
        t.call("archive-round", "--label", "reviewed", "--json")
        self.assertEqual(self.cli("compare-runs", "--run", t.r, "--strict")["runs"][0]["report_count"], 10)

    def test_ambiguous_target_requires_exact_file(self):
        f = self.records
        copy = f.root / "nested" / self.d.name
        copy.parent.mkdir()
        copy.write_bytes(self.d.read_bytes())
        both = run_cli("hash", "--absolute", str(self.d), str(copy)).stdout
        report = f.text[:f.text.index("manuscript_files:")] + both + f.text[f.text.index("self_review_status:"):]
        args = ("--manuscript", self.d, "--manuscript", copy)
        f.parse(report)
        inv = self.inv(*args, expected=1)
        self.assertIn("ambiguous Target", str(inv["reports"][0]["errors"]))
        f.parse(report.replace("draft.md ::", str(copy) + " ::"))
        self.assertEqual(self.inv(*args)["totals"]["approved"], 1)

    def test_dependency_across_disjoint_sources(self):
        separate = self.records.root / "other.md"
        separate.write_bytes(self.d.read_bytes())
        self.g.write_text(self.other.replace(json.dumps(str(self.d)), json.dumps(str(separate))),
                          encoding="utf-8")
        inv = self.inv("--manuscript", self.d, "--manuscript", separate, expected=1)
        self.assertIn("no common manuscript source", str(inv["scope_errors"]))
        self.assertFalse(inv["dependencies"])

    def test_cross_run_target_aliases(self):
        other = self.records.r.parent / "other"
        other.mkdir()
        (other / self.records.file.name).write_text(
            self.records.text.replace("draft.md ::", str(self.d) + " ::"), encoding="utf-8")
        cmp = self.cli("compare-runs", "--reports-root", self.records.r.parent, "--strict")
        self.assertEqual(len(cmp["consensus_targets"]), 1)

    def test_interrupted_archive_is_visible(self):
        self.records.file.unlink()
        (self.records.r / "history" / ".pending-archive").mkdir(parents=True)
        inv = self.inv(expected=1)
        self.assertEqual(inv["resume"], "archive-round")
        self.assertFalse(inv["polish_only_eligible"])

    def test_strict_reads_the_signed_action_with_the_live_status(self):
        from test_deep_review import Workflow
        from ms_review import REPORTS
        t = Workflow()
        t.setUp()
        self.addCleanup(t.doCleanups)
        t.complete(12)
        path = t.r / REPORTS["ms-prune"]
        supplied = [arg for p in t.inputs for arg in ("--manuscript", p)]
        inv_args = ("inventory", "--reports-dir", t.r, "--strict", *supplied)
        cmp_args = ("compare-runs", "--run", t.r, "--strict")
        approved = path.read_text(encoding="utf-8").replace("Status:** proposed", "Status:** approved", 1)
        path.write_text(approved, encoding="utf-8")
        self.assertEqual(self.cli(*inv_args)["totals"]["approved"], 1)
        self.assertEqual(self.cli(*cmp_args)["runs"][0]["active_card_count"], 6)
        with patch.object(records, "read_text_utf8", wraps=records.read_text_utf8) as reader:
            self.cli(*inv_args)
            self.assertEqual(sum(call.args[0] == path for call in reader.call_args_list), 1)
        changed = approved.replace("Action:** Transfer", "Action:** Delete all result rows for", 1)
        self.assertNotEqual(changed, approved)
        path.write_text(changed, encoding="utf-8")
        inv = self.cli(*inv_args, expected=1)
        self.assertIn("changed since final approval", str(inv["scope_errors"]))
        self.assertFalse(any(inv["totals"].values()))
        self.assertFalse(any(row["included_in_triage"] for row in inv["reports"]))
        self.assertTrue(all(row["inputs_verified"] for row in inv["reports"]))
        cmp = self.cli(*cmp_args, expected=1)["runs"][0]
        self.assertEqual(cmp["active_card_count"], 0)
        self.assertTrue(cmp["scope_errors"])
        path.write_text(approved.replace("Status:** approved", "Status:** rejected", 1), encoding="utf-8")
        self.assertEqual(self.cli(*inv_args)["totals"]["rejected"], 1)
        self.assertEqual(self.cli(*cmp_args)["runs"][0]["active_card_count"], 5)
        for source in t.inputs:
            source.unlink()
        self.assertEqual(self.cli("inventory", "--reports-dir", t.r, "--strict")["totals"]["rejected"], 1)
        self.assertEqual(self.cli(*cmp_args)["runs"][0]["active_card_count"], 5)

    def test_conflict_aliases_stay_within_their_display_series(self):
        for first, second, n in (
            ("Fig. 2", "Fig. 2a", 1),
            ("Fig. 2", "Supp. Fig. 2", 0),
            ("Supplementary Fig. 2", "Supp. Fig. 2", 1),
            ("Fig. 2", "Figs. 2a–b", 1),
            ("Fig. 2", "Figure 2A", 1),
            ("Extended Data Fig. 2a", "ED Figs. 2a–c", 1),
            ("Extended Data Fig. 2a", "2nd ed Fig. 2", 0),
            ("Extended Data Fig. 2a", "Figs. 2a–c", 0),
            ("Supplementary Fig. 2a", "Supp Figs. 2A–C", 1),
            ("Supp. Table 2", "Tables S2", 1),
            ("ED Table 2", "Supp. Tables 2", 0),
        ):
            with self.subTest(first=first, second=second):
                self.records.parse(self.records.text.replace("Fig. 2", first))
                self.g.write_text(self.other.replace("Fig. 2", second), encoding="utf-8")
                self.assertEqual(len(self.inv("--manuscript", self.d)["conflicts"]), n)
