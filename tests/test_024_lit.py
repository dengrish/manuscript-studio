"""Offline v4 prior-work reconciliation and dispatch v3 replay controls."""
import unittest

import test_deep_review as fixture
from test_023_lit023 import decision, search
import ms_literature as lit


class Reconciliation(unittest.TestCase):
    def setUp(self):
        self.job = dict(id="W5-0001", wave=5, worker=2, literature="Public topics only")
        self.plan = dict(dispatch_version=4, jobs=[self.job])
        self.receipt = dict(exposure="blind", history="unseen", search_access="after-lock",
                            searches=[search("passage")])
        self.received = {"W5-0001": self.receipt}
        self.h = dict(checks=["W5-0001"], prior_work={"C1": decision("verified", "W5-0001:1")})
        self.claims = dict(C1=dict(cards=[], use="supported"))
        self.decisions = dict(hierarchy=dict(verdict="pass", priority_scope="verified"))

    def prior(self):
        lit.validate_prior_work(self.plan, self.h, self.received, {"W5-0001"})

    def late(self, central=()):
        return lit.validate_reconciliation(self.plan, self.h, self.claims, self.received,
                                           self.decisions, central=central)

    def test_corrected_passage_cannot_disappear_even_if_both_credited(self):
        self.receipt["searches"].append(dict(search("passage"), version="v3",
                                            account="The authors withdrew this result."))
        for status in ("verified", "gap"):
            self.h["checks"] = ["W5-0001"] if status == "verified" else []
            ids = ["W5-0001:1"] if status == "verified" else []
            item = self.h["prior_work"]["C1"] = decision(status, *ids)
            with self.assertRaisesRegex(ValueError, "resolutions"):
                self.prior()
            if status == "verified":
                item["records"].append("W5-0001:2")
                with self.assertRaisesRegex(ValueError, "resolutions"):
                    self.prior()
            item["resolutions"] = {"W5-0001:1": "Only evidence of first appearance."}
            with self.assertRaisesRegex(ValueError, "W5-0001:2"):
                self.prior()
            item["resolutions"]["W5-0001:2"] = "The later correction withdraws the result."
            self.prior()
        text = "\n".join(lit.render_prior_work(self.h["prior_work"], self.received, decisions=self.decisions))
        self.assertIn("MOCK:1 · v3", text)
        self.assertIn("The later correction", text)
        self.assertIn("MOCK:1 · v2", text)
        self.plan["dispatch_version"] = 3
        self.h.update(checks=["W5-0001"], prior_work={"C1": decision("verified", "W5-0001:1")})
        self.prior()

    def test_independent_and_directed_records_on_same_job(self):
        self.job.update(ingest_after_lock=True)
        self.receipt.update(external_access="after-lock", searches=[search("blocked"), search("passage")])
        with self.assertRaisesRegex(ValueError, "phase"):
            self.prior()
        self.receipt["searches"][0].update(phase="first")
        self.receipt["searches"][1].update(phase="directed")
        self.h["prior_work"]["C1"].update(records=["W5-0001:2"],
                                          resolutions={"W5-0001:1": "A later request succeeded."})
        with self.assertRaisesRegex(ValueError, "records"):
            self.prior()
        self.h.update(checks=[], prior_work={"C1": dict(decision("gap"), resolutions={
            "W5-0001:1": "No literature route available.", "W5-0001:2": "Referee lead only."})})
        self.prior()
        self.claims["C1"].update(literature="source", source_checks={"claim": ["W5-0001:2"]})
        lit.validate_sources(self.h, self.claims, {}, self.received, dispatch_version=4)
        self.receipt["searches"].append(dict(search("passage"), phase="first"))
        with self.assertRaisesRegex(ValueError, "phase"):
            self.prior()

    def test_reused_reader_can_still_verify_wording(self):
        self.job["prior_exposure"] = ["W2-0001"]
        self.receipt.update(exposure="informed")
        for access in ("after-lock", "source-only"):
            self.receipt.update(search_access=access)
            with self.assertRaisesRegex(ValueError, "records"):
                self.prior()
            self.claims["C1"].update(literature="source", source_checks={"claim": ["W5-0001:1"]})
            lit.validate_sources(self.h, self.claims, {}, self.received, dispatch_version=4)
        self.assertIn("directed check", lit.source_line("W5-0001:1", self.received))

    def test_prior_negative_late_discovery_registration_holds_and_scope(self):
        self.receipt["searches"] = [search("no-match")]
        self.h["prior_work"]["C1"] = decision("no-match", "W5-0001:1")
        self.decisions["hierarchy"].update(priority_scope="no-match")
        self.prior()
        self.received["W7-0001"] = dict(search_access="source-only", searches=[search("passage")])
        self.received["W8-0001"] = dict(search_access="source-only", searches=[search("metadata", "C999")])
        with self.assertRaisesRegex(ValueError, "C999"):
            self.late()
        self.received["W8-0001"]["searches"][0].update(claim="C1")
        h = self.decisions["hierarchy"]
        with self.assertRaisesRegex(ValueError, "search_resolutions"):
            self.late()
        reasons = h["search_resolutions"] = {
            "W7-0001:1": dict(effect="consistent", reason="Uses a different design."),
            "W8-0001:1": dict(effect="unrelated", reason="Identifier for the study of another design.")}
        with self.assertRaisesRegex(ValueError, "unrelated"):
            self.late()
        reasons["W7-0001:1"]["effect"] = "unrelated"
        self.assertEqual(self.late(), {})
        reasons["W7-0001:1"].update(effect="hold", reason="Direct equivalent under the same assumptions.")
        with self.assertRaisesRegex(ValueError, "central"):
            self.late(["C1"])
        h.update(verdict="hold")
        with self.assertRaisesRegex(ValueError, "priority_scope"):
            self.late()
        for wrong in ("verified", "true", None):
            h["priority_scope"] = wrong
            with self.assertRaisesRegex(ValueError, "priority_scope"):
                self.late()
        h.pop("priority_scope")
        self.assertIn("W7-0001:1", self.late()["C1"])
        evidence = "\n".join(lit.render_prior_work(self.h["prior_work"], self.received, decisions=self.decisions))
        self.assertIn("Direct equivalent", evidence)
        self.assertIn("MOCK:1 · v2", evidence)
        self.assertNotIn("C1 · no-match", evidence)
        del reasons["W8-0001:1"]
        with self.assertRaisesRegex(ValueError, "search_resolutions"):
            self.late()
        self.decisions["hierarchy"] = dict(verdict="hold", recused=True, reason="Prior exposure.")
        self.assertIn("recusal", self.late()["C1"])

    def test_cross_specialist_citations_and_numbering(self):
        for code in ("AddCitation", "aDd-CiTation", "replaceSECONDARYCitation", "CROSSREF_OR_CITATION"):
            cards = {"CON-01": dict(fields={"Category": code})}
            with self.subTest(category=code), self.assertRaisesRegex(ValueError, "Link citation"):
                lit.validate_sources(self.h, self.claims, cards, self.received, dispatch_version=4)
            claim = dict(cards=["CON-01"], use="supported", source_checks={"CON-01": ["W5-0001:1"]})
            lit.validate_sources(self.h, {"C1": claim}, cards, self.received, dispatch_version=4)
            with self.assertRaisesRegex(ValueError, "Link citation"):
                lit.validate_sources(self.h, {"C1": dict(claim, use="withhold")}, cards,
                                     self.received, dispatch_version=4)
        cards = {"CON-01": dict(fields={"Category": "crossref_only"})}
        lit.validate_sources(self.h, self.claims, cards, self.received, dispatch_version=4)

    def test_wave8_source_objection_survives_finish_and_replay(self):
        w = fixture.Workflow()
        w.setUp()
        self.addCleanup(w.doCleanups)
        w.plan(20)
        for move in w.rows:
            move["to"] = w.p["blocks"][move["ids"][0]]["tier"]
            for field in ("card", "destination", "heading", "target", "ripple", "cost", "provenance"):
                move.pop(field, None)
        w.before_wave(7)
        w.fill()
        w.publish()
        w.matrix()
        fixture.save(w.d/"placements.json", w.rows)
        matrix = fixture.review.read(w.d/"claims.json")
        matrix["claims"]["C2"].update(depends=["C1"])
        fixture.save(w.d/"claims.json", matrix)
        w.call("review-advance")
        w.fill()
        for path in (w.d/"inbox").glob("W8-*.json"):
            agent = fixture.review.read(path)
            if "hierarchy" in agent["checks"]:
                break
        agent.update(search_access="source-only", searches=[dict(search("passage"), source="MOCK:42")])
        fixture.save(path, agent)
        self.assertIn("search_resolutions", w.call("review-advance", fail=True))
        agent["checks"]["hierarchy"].update(
            verdict="hold", priority_scope="gap", reason="Withdrawn result.", affected_claims=[],
            search_resolutions={agent["id"] + ":1": dict(effect="hold", reason="Correction overlaps C1.")})
        fixture.save(path, agent)
        w.call("review-advance")
        w.publish(True)
        self.assertEqual(w.call("review-finish"), w.call("review-finish", "--check"))
        verified = fixture.review.read(w.d/"final.json")["verified_claims"]
        self.assertNotIn("C1", verified)
        self.assertNotIn("C2", verified)
        self.assertIn("C3", verified)
        body = (w.d/"CONTRIBUTION.md").read_text(encoding="utf-8")
        self.assertIn("Correction overlaps C1.", body)
        self.assertIn("MOCK:42 · v2", body)

    def test_hold_requires_a_scope_for_priority_and_named_claims(self):
        self.decisions["hierarchy"] = dict(verdict="hold", reason="C1 priority lacks support.")
        with self.assertRaisesRegex(ValueError, "affected_claims"):
            self.late()
        self.decisions["hierarchy"].update(affected_claims=["C1"])
        self.assertIn("C1 priority lacks support", self.late()["C1"])
        self.decisions["hierarchy"].update(affected_claims=["C999"])
        with self.assertRaisesRegex(ValueError, "affected_claims"):
            self.late()
        self.decisions["hierarchy"] = dict(verdict="hold", reason="Revise presentation.")
        self.assertEqual(self.late(), {})
        self.claims["C1"]["literature"] = "priority"
        with self.assertRaisesRegex(ValueError, "affected_claims"):
            self.late()
        self.decisions["hierarchy"].update(affected_claims=[])
        self.assertEqual(self.late(), {})
        self.decisions["hierarchy"].update(recused=True)
        self.assertIn("C1", self.late())

    def test_placeholder_and_date_errors(self):
        for change in (dict(date="9999-12-31"), dict(locator="unknown"), dict(source="TBD"), dict(version="?")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.receipt.update(searches=[dict(search("passage"), **change)])
                self.prior()


if __name__ == "__main__":
    unittest.main()
