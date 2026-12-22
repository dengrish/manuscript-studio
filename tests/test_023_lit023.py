"""Public search evidence in coordinated reviews. Synthetic records only."""
import unittest

import test_deep_review as fixture
import ms_literature as lit

review = fixture.review
contribution = fixture.advance


def search(kind, cid="C1"):
    record = dict(claim=cid, query="paired comparisons", date="2025-03-01", route="Local fixture",
                  scope="Synthetic papers", limits="No network.", fallback="None available.",
                  outcome=kind, account="Independent first account.")
    if kind == "no-match":
        record.update(control="Known item returned using a broader query.")
    elif kind != "blocked":
        record.update(source="MOCK:1")
        if kind != "metadata":
            record.update(version="v2", published="2024-02-29", locator="Paragraph 1")
    return record


def decision(status, *ids):
    return dict(status=status, reason="Checked the archived scope.", records=list(ids))


class Literature(unittest.TestCase):
    def setUp(self):
        self.job = dict(id="W5-0001", wave=5, skills=["ms-novelty"], literature="Public topics only")
        self.receipt = dict(exposure="blind", history="unseen", search_access="after-lock",
                            searches=[search("passage")])
        self.verified = dict(prior_work={"C1": decision("verified", "W5-0001:1")})

    def test_receipt_requires_provenance(self):
        for kind in ("blocked", "no-match", "metadata", "abstract", "passage"):
            record = search(kind)
            lit.validate_search(self.job, dict(self.receipt, searches=[record]))
            for k in record:
                with self.subTest(kind=kind, missing=k), self.assertRaises(ValueError):
                    lit.validate_search(self.job, dict(self.receipt, searches=[dict(record, **{k: ""})]))
        for changes in (dict(date="2025-02-29"), dict(published="2025-04"), dict(published="202502"),
                        dict(claim="C1١"), dict(outcome="unavailable"), dict(search_status="blocked")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                lit.validate_search(self.job, dict(self.receipt, searches=[dict(search("passage"), **changes)]))
        for changes in (dict(searches=[]), dict(search_access="exposed"), dict(search_access="source-only"),
                        dict(search_status="unavailable")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                lit.validate_search(self.job, dict(self.receipt, **changes))
        with self.assertRaises(ValueError):
            lit.validate_search(dict(self.job, wave=1), self.receipt)

    def test_citation_and_priority_links(self):
        cards = {"LIT-01": dict(fields={"Category": "`add_citation`"})}
        claim = dict(cards=["LIT-01"], use="supported", literature="source",
                     source_checks={"claim": ["W5-0001:1"], "LIT-01": ["W5-0001:1"]})

        def validate(c=claim, receipt=self.receipt):
            lit.validate_sources(self.verified, {"C1": c, "C2": dict(cards=[])}, cards, {"W5-0001": receipt})

        validate()
        validate(receipt=dict(self.receipt, searches=[search("abstract")]))
        for receipt in (dict(self.receipt, exposure="compromised"),
                        dict(self.receipt, searches=[search("passage", "C2")]),
                        dict(self.receipt, searches=[search("metadata")]),
                        dict(self.receipt, searches=[search("no-match")])):
            with self.assertRaises(ValueError):
                validate(receipt=receipt)
        for links in ({}, {"claim": ["W5-0001:1"]}, {"LIT-01": ["W5-0001:1"]}):
            with self.assertRaises(ValueError):
                validate(c=dict(claim, source_checks=links))
        with self.assertRaises(ValueError):
            validate(c=dict(cards=[]))  # A literature citation isn't an editorial exception.
        gap = dict(prior_work={"C1": decision("gap")})
        claims = {"C1": dict(cards=[], literature="priority", use="supported")}
        with self.assertRaisesRegex(ValueError, "withhold priority"):
            lit.validate_sources(gap, claims, {}, {})
        claims["C1"]["use"] = "withhold"
        lit.validate_sources(gap, claims, {}, {})

    def test_claim_specific_gaps_legacy_and_compromised_reader(self):
        hierarchy = dict(self.verified, roles={k: dict(absent="Not relevant.") for k in contribution.ROLES},
                         closest="Baseline", difference="Narrow comparison", revision="Qualify",
                         checks=["W5-0001"])
        plan = dict(schema=7, dispatch_version=3, jobs=[self.job])
        received = {"W5-0001": dict(self.receipt, searches=[search("passage"), search("blocked", "C2")])}
        with self.assertRaisesRegex(ValueError, "C2"):
            contribution.validate_hierarchy(plan, hierarchy, received)
        hierarchy["prior_work"]["C2"] = decision("gap")
        contribution.validate_hierarchy(plan, hierarchy, received)
        with self.assertRaisesRegex(ValueError, "role_claims"):
            contribution.validate_hierarchy(plan, dict(hierarchy, role_claims={}), received)
        with self.assertRaisesRegex(ValueError, "central"):
            extra = dict(account="Narrow comparison", placement="Main", blocks=["A"], claims=["C1"])
            contribution.validate_hierarchy(plan, dict(hierarchy, roles=dict(hierarchy["roles"], central=extra)), received)
        self.assertEqual(lit.priority_scope(hierarchy, dict(role_claims={"central": ["C1"]})), "verified")
        self.assertEqual(lit.priority_scope(hierarchy, dict(role_claims={"central": ["C1", "C2"]})), "gap")
        self.assertEqual(lit.priority_scope(hierarchy, dict(role_claims={"central": ["C3"]})), "gap")
        for change in (dict(exposure="compromised"), dict(history="exposed"), dict(external_access="exposed")):
            with self.assertRaises(ValueError):
                contribution.validate_hierarchy(plan, hierarchy, {"W5-0001": dict(self.receipt, **change)})
        # A v2 record had no typed search fields. Replay it under the original rules.
        hierarchy.pop("prior_work")
        contribution.validate_hierarchy(dict(plan, dispatch_version=2), hierarchy, {"W5-0001": {}})
        with self.assertRaises(ValueError):
            contribution.validate_hierarchy(plan, hierarchy, {"W5-0001": {}})

    def test_same_fixture_blocked_recovered_and_scoped_negative(self):
        for scenario in ("blocked", "recovered", "no-match"):
            with self.subTest(scenario=scenario):
                self.workflow(scenario)

    def workflow(self, scenario):
        w = fixture.Workflow()
        w.setUp()
        self.addCleanup(w.doCleanups)
        w.plan(20)
        w.before_wave(5)
        jobs = w.batch()
        self.assertGreaterEqual(len(jobs), 2)
        for index, job in enumerate(jobs):
            row = w.worker(job)
            path = w.d/"inbox"/(job["id"]+".json")
            if not index:
                malformed = dict(row)
                del malformed["searches"]
                fixture.save(path, malformed)
                self.assertIn("searches", str(w.call("review-status")["errors"]))
            kind = "passage" if scenario == "recovered" and index else (
                "no-match" if scenario == "no-match" else "blocked")
            fixture.save(path, dict(row, searches=[search(kind)]))
        w.call("review-advance")
        w.fill()
        w.hierarchy()
        path = w.d/"hierarchy.json"
        h = review.read(path)
        # Ordinary completion cannot credit a blocked job or upgrade a scoped negative.
        self.assertIn("prior work", w.call("review-advance", fail=True))
        if scenario == "blocked":
            h.update(checks=[], prior_gap="No permitted route.", prior_work={"C1": decision("gap")})
        elif scenario == "recovered":
            h["checks"] = ["W5-0002"]
            h["prior_work"]["C1"] = decision("verified", "W5-0002:1")
            fixture.save(path, h)
            self.assertIn("resolutions", w.call("review-advance", fail=True))
            h["prior_work"]["C1"]["resolutions"] = {"W5-0001:1": "Second reader opened the primary study."}
        else:
            h["prior_work"]["C1"] = decision("no-match", "W5-0001:1")
        fixture.save(path, h)
        w.call("review-advance")
        w.fill()
        w.publish()
        fixture.save(w.d/"placements.json", w.rows)
        w.matrix()
        w.call("review-advance")
        pending = w.batch()
        for job in pending:
            row = w.worker(job)
            fixture.save(w.d/"inbox"/(job["id"]+".json"), row)
            if "hierarchy" in row["checks"]:
                target = w.d/"inbox"/(job["id"]+".json")
        if scenario != "recovered":
            self.assertIn("prior work gap" if scenario == "blocked" else "priority_scope",
                          w.call("review-advance", fail=True))
            record = review.read(target)
            record["checks"]["hierarchy"].update(
                verdict="hold" if scenario == "blocked" else "pass",
                priority_scope="gap" if scenario == "blocked" else "no-match")
            fixture.save(target, record)
        w.call("review-advance")
        w.publish(True)
        w.call("review-finish")
        w.call("review-finish", "--check")
        text = (w.d/"CONTRIBUTION.md").read_text(encoding="utf-8")
        if scenario == "recovered":
            self.assertIn("[W5-0002:1](inbox/W5-0002.json) · MOCK:1 · v2 · 2024-02-29 · Paragraph 1", text)
        self.assertIn({"blocked": "No permitted route.", "recovered": "Second reader opened",
                       "no-match": "Priority remains unestablished."}[scenario], text)
