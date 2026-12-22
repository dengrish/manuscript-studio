"""Lossless scientific handoff on synthetic assignments and receipts."""
from pathlib import Path
import unittest
from unittest.mock import patch

import test_deep_review as fx
import ms_review as review


def finding(claim, verdict="dispute", **opts):
    return dict(claim=claim, verdict=verdict, source="Fixture rows 1–8", test="Recount",
                outcome="Only six distinct eligible observations.", **opts)


class Objections(unittest.TestCase):
    def workflow(self, n=20):
        w = fx.Workflow("test_six_directions_end_to_end")
        w.setUp()
        self.addCleanup(w.doCleanups)
        w.plan(n, "--parallel", n)
        return w

    def final(self, w):
        state = w.call("review-advance")
        w.publish(True, skip=state["withhold"])
        result = w.call("review-finish")
        self.assertEqual(result, w.call("review-finish", "--check"))
        self.assertEqual(state["unresolved_objections"], result["unresolved_objections"])
        return review.read(w.d/"final.json"), (w.d/"SUMMARY.md").read_text(encoding="utf-8")

    def test_silent_hold_any_wave_and_late_dissent(self):
        w = self.workflow()
        worker = w.worker

        def dissent(job):
            row = worker(job)
            if job["id"].endswith("-0001"):
                row["findings"] = [finding("Unrelated", "keep"), finding("C1", "hold")]
                if job["wave"] == 8:
                    row["findings"].extend([finding("Uncatalogued contrast"),
                                            finding("Other result", claims=["C3"])])
            return row

        with patch.object(w, "worker", dissent):
            w.before_wave(8)
            w.fill()
        self.assertEqual(len(w.call("review-status")["objections"]), 10)
        final, summary = self.final(w)
        issues = final["unresolved_objections"]
        for wave in range(1, 9):
            ref = f"W{wave}-0001:2"
            self.assertEqual(issues["objection:"+ref]["claims"], ["C1"])
            self.assertIn(f"[{ref}](inbox/W{wave}-0001.json)", summary)
        self.assertIn("Unmapped", issues["objection:W8-0001:3"]["reason"])
        self.assertIn("Only six distinct eligible observations.", summary)
        self.assertEqual(final["verified_claims"], ["C2", "C4", "C5", "C6"])
        self.assertEqual(final["direction"], "hold")
        self.assertIn("10 unresolved", summary)

    def test_resolution_or_exclusion_needs_independent_evidence(self):
        w = self.workflow()
        w.before_wave(3)
        job = w.batch()[0]
        fx.save(w.d/"inbox"/(job["id"]+".json"), dict(w.worker(job), findings=[
            finding("C1"), finding("Outside the scope"), finding("C2")]))
        for wave in range(3, 8):
            w.fill()
            if wave == 6:
                w.hierarchy()
            if wave != 7:
                w.call("review-advance")
        w.publish()
        fx.save(w.d/"placements.json", w.rows)
        w.matrix()
        path = w.d/"claims.json"
        matrix = review.read(path)
        routes = {"W3-0001:1": dict(claims=["C2"], disposition="resolved", reason="Repeat count."),
                  "W3-0001:2": dict(claims=[], disposition="excluded", reason="Different assay."),
                  "W3-0001:3": dict(claims=["C2"], disposition="resolved", reason="Rechecked.")}
        fx.save(path, dict(matrix, objections=routes))
        self.assertIn("retain named claims", w.call("review-advance", fail=True))
        routes["W3-0001:1"]["claims"] = ["C1"]
        fx.save(path, dict(matrix, objections=routes))
        jobs = w.call("review-advance")["next_batch"]
        for job in jobs:
            record = w.worker(job)
            for key, check in record["checks"].items():
                if key.startswith("objection:"):
                    self.assertIn("objections_after_lock", job)
                    if key.endswith(":3"):
                        check.update(verdict="hold", reason="Different eligibility rules.")
                    else:
                        check.update(source="Fixture rows 1–8", test="Recount", result="Confirmed")
            fx.save(w.d/"inbox"/(job["id"]+".json"), record)
        verifier = next(j for j in jobs if "objection:W3-0001:1" in j["verify"])
        path = w.d/"inbox"/(verifier["id"]+".json")
        record = review.read(path)
        check = record["checks"]["objection:W3-0001:1"]
        del check["source"]
        fx.save(path, record)
        self.assertIn("source", w.call("review-advance", fail=True))
        check["source"] = "Rows 1–8"
        fx.save(path, record)
        final, summary = self.final(w)
        self.assertEqual(list(final["unresolved_objections"]), ["objection:W3-0001:3"])
        self.assertIn("C1", final["verified_claims"])
        self.assertNotIn("C2", final["verified_claims"])
        self.assertIn("**excluded**", summary)
        self.assertIn("**resolved**", summary)
        self.assertIn("Different eligibility rules.", summary)

    def test_stale_returns_are_not_missing_workers(self):
        w = self.workflow()
        job = w.batch()[0]
        fx.save(w.d/"inbox"/(job["id"]+".json"), dict(w.worker(job), gate="stale"))
        report = w.call("review-status")
        self.assertNotIn(job["id"], [j["id"] for j in report["next_batch"]])
        self.assertEqual(report["invalid_returns"][0]["job"], job["id"])
        self.assertEqual(report["distinct_recorded"], 1)
        w.call("review-advance", fail=True)

    def test_existing_modes_and_symlinked_drafts(self):
        w = self.workflow()
        w.r = Path(w.call("init-run", "--reports-root", w.root, "--label", "ms-prune", "--json")["run_dir"])
        args = ("review-plan", "--draft", w.inputs[0], "--venue", "Test", "--workers", 8)
        self.assertIn("unlabelled", w.call(*args, fail=True))
        w.r = Path(w.call("init-run", "--reports-root", w.root, "--json")["run_dir"])
        (w.r/"regression").mkdir()
        self.assertIn("comparison", w.call(*args, fail=True))
        w.r = Path(w.call("init-run", "--reports-root", w.root, "--json")["run_dir"])
        alias = w.home/"alias"
        alias.mkdir()
        link = alias/"linked.md"
        try:
            link.symlink_to(w.inputs[0])
        except (NotImplementedError, OSError):
            self.skipTest("symlinks unavailable")
        self.assertIn("--archive", w.call("review-plan", "--draft", link, "--venue", "Test", "--workers", 8, fail=True))
        w.call("review-plan", "--draft", link, "--no-archive", "--venue", "Test", "--workers", 8)

    def test_dispatch_three_uses_history_only(self):
        w = self.workflow()
        w.before_wave(9)
        w.publish(True)
        w.call("review-finish")
        # Dispatch 3 uses the same content digests. Verify them without replaying v4 rules.
        historical = dict(w.p, dispatch_version=3)
        with patch.object(review, "load_plan", return_value=historical):
            status = w.call("review-status")
            self.assertTrue(status["historical_only"])
            self.assertNotIn("eligible_theses", status)
            self.assertEqual(status, w.call("review-finish", "--check"))
            w.call("review-finish", fail=True)
            w.call("review-advance", fail=True)
            with self.assertRaisesRegex(ValueError, "Historical"):
                review.close(w.d, historical, True)
            (w.d/"SUMMARY.md").write_text("Altered.", encoding="utf-8")
            self.assertIn("Historical output", w.call("review-status", fail=True))

    def test_staffing_estimates_and_balanced_external_checks(self):
        w = self.workflow(200)
        # Repeated assignments are a planning signal, never extra independent votes.
        estimate = w.p["reading_load"]
        self.assertGreater(estimate["repeated_assignments"], 0)
        self.assertEqual(estimate["reused_seats"], [])
        self.assertEqual(len(estimate["verification_tasks"]),w.p["allocation"][-1])
        cards = {prefix+str(i):{} for prefix in ("EXT-", "LIT-") for i in range(40)}
        work = review.checks_for(w.p,cards,{})
        ext = {k for k,v in work.items() if any(t.startswith("EXT-") for t in v)}
        lit = {k for k,v in work.items() if any(t.startswith("LIT-") for t in v)}
        self.assertTrue(ext.isdisjoint(lit))
        self.assertGreater(min(len(ext),len(lit)), 4)
        self.assertCountEqual([key for v in work.values() for key in v if key in cards], list(cards))


if __name__ == "__main__":
    unittest.main()
