"""Synthetic regressions for final claim eligibility and review publication."""
import unittest
from unittest.mock import patch

import test_deep_review as fixture
import ms_adjudication as audit
import ms_review as review


class ClaimSupport(unittest.TestCase):
    def workflow(self, stage=7):
        w = fixture.Workflow()
        self.addCleanup(w.doCleanups)
        w.setUp()
        w.plan(35)
        w.before_wave(stage)
        if stage == 7:
            w.fill()
            w.publish()
            w.matrix()
            fixture.save(w.d/"placements.json", w.rows)
        return w

    def test_withheld_assertion_and_separate_correction(self):
        w = self.workflow()
        matrix = review.read(w.d/"claims.json")
        matrix["claims"]["C3"].update(use="withhold", disposition="Unresolved. Do not promote.",
                         cards=["CUT-03", "CUT-01"], corrections={"CUT-01": "Withdraw the overstatement."})
        fixture.save(w.d/"claims.json", matrix)
        w.call("review-advance")
        w.fill()
        self.assertEqual(w.call("review-advance")["withhold"], ["CUT-03"])
        w.publish(True)
        self.assertIn("withheld for reuse", w.call("review-finish", fail=True))
        w.publish(True, skip=["CUT-03"])
        priorities = review.read(w.d/"priorities.json")
        priorities.update(top=[dict(id="CUT-03", why="Unsupported")])
        fixture.save(w.d/"priorities.json", priorities)
        self.assertIn("verified recommendation", w.call("review-finish", fail=True))
        priorities.update(top=[dict(id="CUT-01", why="Correct the text")])
        fixture.save(w.d/"priorities.json", priorities)
        w.call("review-finish")
        self.assertNotIn("C3", review.read(w.d/"final.json")["verified_claims"])
        self.assertIn("CUT-01 · corrections only", (w.d/"claims.md").read_text(encoding="utf-8"))
        w.call("review-finish", "--check")

    def test_partial_and_unlinked_source_claims(self):
        w = self.workflow()
        matrix = review.read(w.d/"claims.json")
        rows = matrix["claims"]
        transfer = dict(w.rows[2], ids=w.rows[2]["ids"] + w.rows[3]["ids"])
        rows["C4"]["cards"] = []
        cards = [r["card"] for r in w.rows if r["card"] != "CUT-04"]

        def validate():
            audit.validate_claims(w.p, matrix, {"W3-0001": {}}, cards, [transfer])
        with self.assertRaisesRegex(ValueError, "C4"):
            validate()
        transfer["excluded_claims"] = {"C4": "Keep in supplement."}
        with self.assertRaisesRegex(ValueError, "context"):
            validate()
        transfer["context_blocks"] = {w.rows[3]["ids"][0]: "Section title only."}
        validate()
        del transfer["context_blocks"], transfer["excluded_claims"]
        rows["C4"]["cards"] = ["CUT-03"]
        validate()
        rows["C4"]["context"] = {"CUT-03": "Comparison only."}
        rows["C3"]["corrections"] = {"CUT-03": "Remove."}
        with self.assertRaisesRegex(ValueError, "affirmative"):
            validate()
        rows["C3"]["corrections"] = {"CUT-01": "No such link."}
        with self.assertRaisesRegex(ValueError, "referenced ID"):
            validate()
        del rows["C3"]["corrections"]
        rows["C1١"] = rows.pop("C4")
        with self.assertRaisesRegex(ValueError, "Invalid claim ID"):
            validate()

    def test_noncanonical_dependencies_do_not_disappear(self):
        for field in ("cut-01", "CUT-01, con-01", "CUT-01, CUT-01", "CUT-1"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                review.check_dependencies({"CON-01": {"fields": {
                    "Status": "proposed", "Depends On": field}}}, complete=False)

    def test_direct_and_inherited_holds_preserve_evidence_and_advisories(self):
        w = self.workflow()
        matrix = review.read(w.d/"claims.json")
        matrix["claims"]["C2"]["depends"] = ["C1"]
        fixture.save(w.d/"claims.json", matrix)
        pitches = review.read(w.d/"theses.json")
        pitches["screen"]["application"]["claims"] = ["C2"]
        fixture.save(w.d/"theses.json", pitches)
        candidates = review.read(w.d/"architectures.json")
        candidates["clarity"]["corrections"] = {"C1": "Withdraw C1", "C2": "Remove downstream conclusion"}
        fixture.save(w.d/"architectures.json", candidates)
        w.call("review-advance")
        w.fill()
        for path in (w.d/"inbox").glob("W8-*.json"):
            agent = review.read(path)
            if "challenge:C1" in agent["checks"]:
                agent["checks"]["challenge:C1"].update(verdict="hold", reason="Evidence disputed.")
            if "claim:C2" in agent["checks"]:
                agent["checks"]["claim:C2"].update(result="Direct check passed independently.")
            fixture.save(path, agent)
        status = w.call("review-advance")
        self.assertEqual(set(status["withhold"]), {"CUT-01", "CUT-02"})
        w.publish(True, skip=status["withhold"])
        w.call("review-finish")
        self.assertEqual(review.read(w.d/"final.json")["verified_claims"], ["C3", "C4", "C5", "C6"])
        report = (w.d/"claims.md").read_text(encoding="utf-8")
        self.assertEqual(report.count("Final use — withheld"), 2)
        for expected in ("Direct check passed independently.", "Unsupported prerequisites C1",
                         "screen application", "Evidence disputed."):
            self.assertIn(expected, report)
        self.assertIn("impact (withheld claims C1, C2)", (w.d/"SUMMARY.md").read_text(encoding="utf-8"))
        self.assertIn("illustration (C1)", (w.d/"SUMMARY.md").read_text(encoding="utf-8"))
        self.assertIn("Correction only · C1", (w.d/"COMPETITION.md").read_text(encoding="utf-8"))
        self.assertIn("withheld", (w.d/"CONTRIBUTION.md").read_text(encoding="utf-8").lower())
        w.call("review-finish", "--check")

    def test_disputed_keep_excluded_from_both_counts(self):
        w = self.workflow()
        keep = w.rows[1]
        keep.update(to="main")
        del keep["card"]
        fixture.save(w.d/"placements.json", w.rows)
        w.publish()
        w.matrix()
        w.call("review-advance")
        w.fill()
        for path in (w.d/"inbox").glob("W8-*.json"):
            agent = review.read(path)
            key = "placement:" + keep["ids"][0]
            if key in agent["checks"]:
                agent["checks"][key].update(verdict="hold", reason="Unsupported keep")
                fixture.save(path, agent)
        w.call("review-advance")
        w.publish(True)
        counts = w.call("review-finish")["placement_summary"]
        self.assertEqual(counts.get("kept", 0), 0)
        self.assertEqual(counts["disputed keeps"], 1)
        self.assertIn("| Main | 0 |", (w.d/"PLACEMENT.md").read_text(encoding="utf-8"))

    def test_interrupted_publication_recovers_only_unchanged_generated_pages(self):
        w = self.workflow(stage=9)
        w.publish(True)
        put = review.put

        def interrupted(path, content):
            if path.name == "final.json":
                raise OSError("simulated interrupt")
            put(path, content)

        with patch.object(review, "put", interrupted):
            self.assertIn("simulated interrupt", w.call("review-finish", fail=True))
        old = (w.d/"POSITIONING.md").read_bytes()
        strategy = review.read(w.d/"strategy.json")
        strategy["reason"] = "Updated after the interrupted publication."
        fixture.save(w.d/"strategy.json", strategy)
        manual = w.d/"SUMMARY.md"
        original_summary = manual.read_bytes()
        manual.write_text("Author notes", encoding="utf-8")
        self.assertIn("Edited review output", w.call("review-finish", fail=True))
        self.assertEqual(manual.read_text(encoding="utf-8"), "Author notes")
        self.assertEqual((w.d/"POSITIONING.md").read_bytes(), old)
        manual.write_bytes(original_summary)
        w.call("review-finish")
        self.assertIn(strategy["reason"], manual.read_text(encoding="utf-8"))
        self.assertEqual(next(w.d.glob(".interrupted-review-*/POSITIONING.md")).read_bytes(), old)
        w.call("review-finish", "--check")

    def test_change_during_publication_cannot_be_sealed(self):
        w = self.workflow(stage=9)
        w.publish(True)
        publish = review.publish_once

        def update(path, content):
            publish(path, content)
            if path.name == "SUMMARY.md":
                p = w.d/"priorities.json"
                fixture.save(p, dict(review.read(p), preserve="Keep the assumptions."))

        with patch.object(review, "publish_once", update):
            self.assertIn("priorities.json changed during publication", w.call("review-finish", fail=True))
        self.assertFalse((w.d/"final.json").exists())
        w.call("review-finish")
        self.assertIn("Keep the assumptions.", (w.d/"SUMMARY.md").read_text(encoding="utf-8"))
        w.call("review-finish", "--check")

    def test_claim_receipt_cannot_supply_a_derived_review(self):
        with self.assertRaisesRegex(ValueError, "direct_review"):
            audit.check("claim:C1", dict(verdict="hold", reason="No evidence", source="S",
                                        test="Rebuild", result="Failed", direct_review={"verdict": "pass"}))
