"""Repair objections and restored candidates use the actual comparison CLI."""
import unittest
from unittest.mock import patch

import test_regression as reg
import ms_regression as rg


class Recurrence(unittest.TestCase):
    def setUp(self):
        self.c = reg.Comparison()
        self.c.setUp()
        self.addCleanup(self.c.doCleanups)
        self.c.plan("--workers", 3)

    def lock(self, cycle, passage, complaint=None):
        c = self.c
        c.round = cycle
        c.main.write_text(c.old+"\n"+passage+"\n", encoding="utf-8")
        c.key()
        opened = c.call("regression-open")
        self.assertNotIn("reopened_issues", opened)  # Keep older readings private.
        c.folder = c.root/f"round-{cycle}"
        c.draft = rg.load(c.folder, "draft.json")
        c.fill()
        if complaint:
            path = c.folder/"inbox"/"R0001.json"
            row = rg.read(path)
            axis = row["axes"]["impact"]
            axis.update(winner="mixed", reason=complaint)
            if not cycle:
                axis["risk"] = "scientific"
            reg.write(path, row)
        c.locked = c.call("regression-lock")
        self.assertEqual(opened["repeated_rounds"], c.locked["repeated_rounds"])
        return c.locked

    def finish(self, decision, expected):
        reg.write(self.c.decision, decision)
        self.assertEqual(self.c.call("regression-finish")["state"], expected)

    def rejected(self, decision, message):
        reg.write(self.c.decision, decision)
        self.assertIn(message, self.c.call("regression-finish", fail=True))
        self.assertFalse((self.c.folder/"verdict.json").exists())

    def first(self):
        self.lock(0, "Rates for matched cohorts.", "The matching procedure is missing.")
        first = self.c.decide(True)
        first["resolutions"][0].update(risk="scientific", action="rewrite")
        self.finish(first, "repair")

    def test_scientific_continuation_cannot_be_split_and_downgraded(self):
        self.first()
        self.lock(1, "Rates for matched cohorts. See notes.", "The matching procedure is missing.")
        decision = self.c.decide()
        old, new = decision["resolutions"]
        old.update(risk="scientific")
        new.update(status="tradeoff")
        self.rejected(decision, "distinct")
        new["distinct"] = "  "
        self.rejected(decision, "distinct")
        new.pop("distinct")
        new["ids"] += old["ids"]
        decision["resolutions"] = [new]
        self.rejected(decision, "scientific")
        new.update(risk="scientific")
        self.rejected(decision, "trade-offs")
        new.update(status="dismissed", reason="The methods were already specified.",
                   evidence="Checked matching details in the cited protocol.")
        self.finish(decision, "pass")
        self.assertEqual(self.c.call("regression-check")["state"], "pass")

    def test_distinct_objection_in_same_seat_can_be_editorial(self):
        self.first()
        self.lock(1, "Cohorts matched by age.", "The new explanation is verbose.")
        decision = self.c.decide()
        old, new = decision["resolutions"]
        old.update(risk="scientific")
        new.update(status="tradeoff", distinct="This concerns brevity, after clarifying matching.")
        self.finish(decision, "pass")
        self.assertIn(new["distinct"], (self.c.root/"REGRESSION.md").read_text(encoding="utf-8"))

    def test_restored_bytes_cannot_keep_a_stale_fix(self):
        self.first()
        self.lock(1, "Cohorts matched by age.")
        repaired = self.c.decide(True)
        repaired["resolutions"][0].update(risk="scientific", evidence="Age is now explicit.")
        self.finish(repaired, "repair")
        locked = self.lock(2, "Rates for matched cohorts.")
        self.assertEqual(locked["repeated_rounds"], [0])
        self.assertEqual(locked["reopened_issues"], ["0:R0001/impact"])
        decision = self.c.decide()
        decision["resolutions"] = repaired["resolutions"]
        self.rejected(decision, "recheck")
        decision["recheck"] = "Revisited the matching concern against the restored draft."
        self.rejected(decision, "identical candidate bytes")
        decision["resolutions"][0].update(status="dismissed", action="keep",
                reason="The manuscript refers to a sufficient protocol.",
                evidence="Audited the matching method in the referenced protocol.")
        self.finish(decision, "pass")
        self.assertIn(decision["recheck"], (self.c.root/"REGRESSION.md").read_text(encoding="utf-8"))
        self.assertEqual(self.c.call("regression-check")["state"], "pass")

    def test_rollback_requires_recheck_even_without_reader_objections(self):
        for i, passage in enumerate(("Draft A.", "Draft B.")):
            self.lock(i, passage)
            self.finish(self.c.decide(True), "repair")
        self.assertEqual(self.lock(2, "Draft A.")["reopened_issues"], [])
        self.rejected(self.c.decide(), "recheck")

    def test_old_sealed_record_with_unlinked_recurrence_is_only_historical(self):
        c = self.c
        plan = rg.load(c.root, "plan.json")
        del plan["release_scope"]
        reg.write(c.root/"plan.json", dict(data=plan, sha256=rg.digest(plan)))
        self.first()
        self.lock(1, "Rates for matched cohorts. See notes.", "The matching procedure is missing.")
        old = c.decide()
        old["resolutions"][0].update(risk="scientific")
        # Simulate the pre-release adjudicator to create the old seal.
        judge = rg.judge
        def earlier_judge(*args, **kwargs):
            kwargs["historical_gaps"] = []
            return judge(*args, **kwargs)
        with patch.object(rg, "judge", earlier_judge):
            self.finish(old, "pass")
        self.assertEqual(c.call("regression-status")["state"], "historical")
        c.call("regression-check", fail=True)
        c.call("archive-round", "--json", "--label", "converged", fail=True)
