"""Archive publication, precise replay and unchanged-science gates."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import test_deep_review as deep
import test_fix_recordfix as records
import ms_reports


class ArchiveRound(unittest.TestCase):
    def fixture(self, cls):
        case = cls()
        case.setUp()
        self.addCleanup(case.doCleanups)
        return case

    def test_scientific_hold_in_unchanged_zero_card_review(self):
        w = self.fixture(deep.Workflow)
        w.plan(20)
        for row in w.rows:
            row.update(protected=False, to=w.p["blocks"][row["ids"][0]]["tier"])
            row.pop("card")
        w.before_wave(8)
        for job in w.batch():
            response = w.worker(job)
            if "claim:C2" in response["checks"]:
                response["checks"]["claim:C2"].update(verdict="hold", reason="Denominator disputed.")
            deep.save(w.d / "inbox" / (job["id"] + ".json"), response)
        w.call("review-advance")
        w.publish(True)
        summary = w.call("review-finish")
        self.assertIn("claim:C2", summary["unresolved"])
        self.assertEqual(summary["cards"], 0)
        self.assertIn("C2", w.call("archive-round", "--label", "Converged", "--json", fail=True))
        saved = w.call("archive-round", "--label", "reviewed", "--json")
        self.assertEqual(len(saved["moved_files"]), 10)
        self.assertTrue(w.call("review-status")["archived"])

    def test_no_proposals_can_converge_but_did_not_reject_anything(self):
        w = self.fixture(deep.Workflow)
        w.plan(20)
        for row in w.rows:
            row.update(protected=False, to=w.p["blocks"][row["ids"][0]]["tier"])
            row.pop("card")
        w.before_wave(9)
        w.publish(True)
        self.assertEqual(w.call("review-finish")["cards"], 0)
        self.assertIn("one rejection", w.call("archive-round", "--label", "rejected", "--json", fail=True))
        saved = w.call("archive-round", "--label", "converged", "--json")
        self.assertEqual(len(saved["moved_files"]), 10)

    def test_one_round_exact_set_and_status_immutable_after_archive(self):
        w = self.fixture(deep.Workflow)
        w.complete(20)
        name = deep.review.REPORTS["ms-prune"]
        w.call("archive-round", "--only", name, "--json", fail=True)
        out = w.call("archive-round", "--label", "reviewed", "--json")
        d = Path(out["archive_dir"])
        manifest = deep.review.read(d / "manifest.json")
        self.assertEqual(set(manifest["files"]), set(out["moved_files"]))
        self.assertEqual(manifest["sources"], {s["path"]: s["sha256"] for s in w.p["sources"]})
        self.assertTrue(w.call("review-finish", "--check")["archived"])
        self.assertEqual(w.call("review-status")["state"], "closed")
        report = d / name
        before = report.read_bytes()
        report.write_bytes(before.replace(b"Status:** proposed", b"Status:** rejected", 1))
        self.assertNotEqual(before, report.read_bytes())
        w.call("review-status", fail=True)
        report.write_bytes(before)
        extra = d / "unexpected.md"
        extra.write_bytes(before)
        w.call("review-status", fail=True)
        extra.rename(w.r / name)
        w.call("review-status", fail=True)
        (w.r / name).unlink()
        self.assertEqual(ms_reports.review_report_dir(w.r), d)
        (d / "manifest.json").write_text("{}", encoding="utf-8")
        w.call("review-status", fail=True)

    def test_no_disposition_of_invalid_active_or_stale_reports(self):
        r = self.fixture(records.ReportRecords)
        cli = records.run_cli
        args = ["archive-round", "--reports-dir", str(r.r), "--label", "rejected"]
        full = args + ["--manuscript", str(r.draft), "--json"]
        self.assertEqual(cli(*full).returncode, 1)
        r.parse(r.text.replace("approved", "rejected"))
        self.assertEqual(cli(*args).returncode, 1)
        malformed = r.r / "truncated.md"
        malformed.write_text(r.text.partition("- **Self-Review Check:")[0], encoding="utf-8")
        self.assertEqual(cli(*full).returncode, 1)
        self.assertTrue(malformed.exists())
        malformed.unlink()
        r.draft.write_text("changed", encoding="utf-8")
        self.assertEqual(cli(*full).returncode, 1)
        r.draft.write_text("Version one\n", encoding="utf-8")
        backlog = r.r / "DEFERRED_BACKLOG.md"
        backlog.write_text("do not move", encoding="utf-8")
        result = cli(*full)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)["sources_verified"])
        self.assertEqual(backlog.read_text(encoding="utf-8"), "do not move")

    @unittest.skipIf(os.name == "nt", "Symlink privileges vary on Windows.")
    def test_linked_report_is_never_relocated(self):
        r = self.fixture(records.ReportRecords)
        other = r.root / r.file.name
        r.file.rename(other)
        r.file.symlink_to(os.path.relpath(other, r.r))
        args = ["archive-round", "--reports-dir", str(r.r), "--only", r.file.name]
        self.assertEqual(records.run_cli(*args).returncode, 1)
        self.assertTrue(r.file.samefile(other))

    def test_partial_moves_rollback_and_retry(self):
        for exception in (OSError("test failure"), KeyboardInterrupt()):
            with self.subTest(exception=exception):
                self.interrupted(exception, False)

    def test_conflicting_edit_preserved_on_recovery(self):
        self.interrupted(OSError("test failure"), True)

    def interrupted(self, exception, edit):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            first, second = root / "a.md", root / "b.md"
            first.write_text("first", encoding="utf-8")
            second.write_text("last", encoding="utf-8")
            rename = Path.rename

            def interrupt(src, dst):
                result = rename(src, dst)
                if src == first:
                    if edit:
                        first.write_text("new approval", encoding="utf-8")
                    raise exception
                return result

            args = ["archive-round", "--reports-dir", str(root), "--json"]
            with patch.object(Path, "rename", interrupt):
                if isinstance(exception, KeyboardInterrupt):
                    with self.assertRaises(KeyboardInterrupt):
                        deep.cli.main(args)
                else:
                    self.assertEqual(records.run_cli(*args).returncode, 1)
            history = root / "history"
            self.assertFalse(list(history.glob("round_*")))
            if edit:
                self.assertEqual(records.run_cli(*args).returncode, 1)
                self.assertEqual(first.read_text(encoding="utf-8"), "new approval")
                self.assertEqual((history / ".pending-archive" / first.name).read_text(encoding="utf-8"), "first")
                first.rename(root / "retained-edit.txt")
            else:
                self.assertEqual(first.read_text(encoding="utf-8"), "first")
            retry = records.run_cli(*args)
            self.assertEqual(retry.returncode, 0, retry.stderr)
            archived = Path(json.loads(retry.stdout)["archive_dir"])
            self.assertEqual((archived / first.name).read_text(encoding="utf-8"), "first")
            self.assertEqual((archived / second.name).read_text(encoding="utf-8"), "last")

    def test_scientific_use_drops_challenges_and_inherited_holds(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            claims = {"C1": {"blocks": ["A"]}, "C2": {"blocks": ["B"]}}
            deep.save(d / "claims.json", {"claims": claims})
            plan = {"schema": 7, "blocks": {"A": {"tier": "archive"}, "B": {"tier": "supplement"}}}
            verified = dict(comprehension={"verdict": "pass"}, unresolved=["claim:C1"], dropped=[])
            # A disputed archived alternative alone cannot invalidate current assertions.
            deep.save(d / "final.json", {"verified_claims": ["C2"]})
            ms_reports._unchanged_convergence(d, plan, verified)
            for updates in (dict(unresolved=["challenge:C2"]), dict(dropped=["claim:C2"])):
                with self.assertRaisesRegex(ValueError, "C2"):
                    ms_reports._unchanged_convergence(d, plan, dict(verified, **updates))
            # The final verified set excludes dependent claims and withheld conclusions.
            deep.save(d / "final.json", {"verified_claims": []})
            with self.assertRaisesRegex(ValueError, "C2"):
                ms_reports._unchanged_convergence(d, plan, verified)

    def test_recovery_after_second_fault_and_stale_manuscript_check(self):
        r = self.fixture(records.ReportRecords)
        r.parse(r.text.replace("approved", "rejected"))
        args = ["archive-round", "--reports-dir", str(r.r), "--label", "rejected",
                "--manuscript", str(r.draft), "--json"]
        marker = r.r / "history" / ".pending-archive"
        rename = Path.rename

        def interrupt(src, dst):
            if src == marker:
                raise OSError("publication failed")
            return rename(src, dst)

        with patch.object(Path, "rename", interrupt), patch.object(os, "link", side_effect=OSError("cannot restore")):
            self.assertEqual(records.run_cli(*args).returncode, 1)
        self.assertTrue((marker / r.file.name).is_file())
        self.assertFalse(r.file.exists())
        self.assertTrue(ms_reports._pending_review(r.r))
        r.draft.write_text("changed", encoding="utf-8")
        self.assertEqual(records.run_cli(*args).returncode, 1)
        self.assertFalse(marker.exists())
        self.assertTrue(r.file.exists())
        self.assertFalse(list((r.r / "history").glob("round_*")))
        r.draft.write_text("Version one\n", encoding="utf-8")
        self.assertEqual(records.run_cli(*args).returncode, 0)

    def test_explicit_decisions_not_approvals_settle_unchanged_review(self):
        w = self.fixture(deep.Workflow)
        w.with_protected_statement()
        w.complete(20)
        pruning = w.r / deep.review.REPORTS["ms-prune"]
        pruning.write_bytes(pruning.read_bytes().replace(b"Status:** proposed", b"Status:** approved"))
        (w.r / "IMPLEMENTATION_LOG.md").write_text("Everything deferred.", encoding="utf-8")
        args = ("archive-round", "--label", "converged", "--json")
        self.assertIn("CUT-02", w.call(*args, fail=True))
        items = {r["card"]: dict(state="deferred", reason="The author postponed this move.") for r in w.rows}
        proof = w.d / "receipts.json"
        deep.save(proof, {k: v for k, v in items.items() if k != "CUT-02"})
        w.call(*args, fail=True)
        items["CUT-02"]["state"] = "rejected"
        deep.save(proof, items)
        archive = Path(w.call(*args)["archive_dir"])
        result = deep.review.read(archive / "manifest.json")
        self.assertEqual(result["card_dispositions"], {k: v["state"] for k, v in items.items()})

    def test_unchanged_experiment_needs_the_planned_verified_work(self):
        from test_position import NewResult

        f = self.fixture(NewResult)
        r = self.fixture(records.ReportRecords)
        text = r.text.replace(json.dumps(str(r.draft)), json.dumps(str(f.t.main)))
        text = text.replace(r.digest, deep.review.sha256_file(f.t.main))
        text = text.replace("ms-prune", "ms-expand").replace("CUT-01", "EXP-01")
        text = text.replace("Remove extra graphic", "Check comparator")
        text = text.replace("Remove only one panel.", "Measure the comparison again.")
        path = f.t.run_dir / deep.review.REPORTS["ms-expand"]
        args = ("archive-round", "--label", "converged", "--manuscript", f.t.main, "--json")
        f.tested.update(outcome="NOT_RUN", verified=False, central=False, effect="unchanged")
        f.persist()
        f.t.call("position-check")
        path.write_text(text.replace("`remove`", "`baseline_benchmark`"), encoding="utf-8")
        self.assertIn("EXP-01", f.t.call(*args, fail=True))
        f.tested.update(outcome="CONFIRMED", verified=True)
        f.persist()
        f.t.call("position-check", "--renew-approval", "Approved the completed comparator.")
        path.write_text(text, encoding="utf-8")
        self.assertIn("unresolved cards", f.t.call(*args, fail=True))
        text = text.replace("`remove`", "`baseline_benchmark`")
        path.write_text(text.replace("EXP-01", "EXP-02"), encoding="utf-8")
        self.assertIn("EXP-02", f.t.call(*args, fail=True))
        path.write_text(text, encoding="utf-8")
        archive = Path(f.t.call(*args)["archive_dir"])
        result = deep.review.read(archive / "manifest.json")
        self.assertEqual(result["card_dispositions"], {"EXP-01": "verified experiment"})
