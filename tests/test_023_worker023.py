"""Synthetic reviewer disclosures, coverage and comparison records for dispatch v3."""
import unittest

import test_deep_review as fixture
import ms_adjudication as audit
import ms_review as review


class WorkerReceipts(unittest.TestCase):
    def workflow(self, n):
        w = fixture.Workflow("test_six_directions_end_to_end")
        w.setUp()
        self.addCleanup(w.doCleanups)
        w.plan(n, "--parallel", n)
        return w

    def blocked(self, w, wave, reason):
        self.assertIn(reason, str(w.call("review-status")["errors"]))
        self.assertIn(reason, w.call("review-advance", fail=True))
        self.assertFalse((w.d / f"wave-{wave}.json").exists())

    def test_worker_cannot_supply_derived_holds_or_override_abstract_order(self):
        w = self.workflow(20)
        w.before_wave(8)
        w.fill()
        records = {p: review.read(p) for p in (w.d / "inbox").glob("W8-*.json")}
        for key in ("claims", "claim:C1", "CUT-01", "abstracts:challenge"):
            with self.subTest(target=key):
                path = next(p for p, r in records.items() if key in r["checks"])
                receipt = review.read(path)
                row = receipt["checks"][key]
                if key == "abstracts:challenge":
                    row["order"].reverse()
                row["recused"] = True
                fixture.save(path, receipt)
                self.blocked(w, 8, "recused")
                fixture.save(path, records[path])
        path = next(p for p, r in records.items() if "claims" in r["checks"])
        fixture.save(path, dict(records[path], exposure="compromised", history="exposed",
                                summary="Previous verdict visible.", checks={}))
        status = w.call("review-status")
        self.assertIn("claims", str(status["errors"]))
        self.assertIn(dict(job=path.stem, target="claims", action="independent coverage needed"),
                      status["recheck"])
        self.assertIn("Mandatory coverage", w.call("review-advance", fail=True))
        self.assertFalse((w.d / "wave-8.json").exists())

    def test_one_missing_target_blocks_full_coverage_but_not_partial_status(self):
        plan = {"skills": ["ms-novelty", "ms-structure"]}
        claims = {"claims": {"verdict": "pass"}}
        self.assertEqual(review.blocking_checks(plan, claims), plan["skills"])
        self.assertEqual(review.blocking_checks(plan, claims, partial=True), [])
        claims["claims"]["recused"] = True
        self.assertEqual(review.blocking_checks(plan, claims, partial=True), ["claims"])
        held = review.adjudications(dict(id="W8-0001", exposure="compromised", checks={},
                                         summary="Saw previous ratings."), ["claim:C1"], {}, {})
        self.assertEqual(held["claim:C1"]["verdict"], "hold")
        self.assertIs(held["claim:C1"]["recused"], True)

    def test_plan_must_preserve_assignment_lineage_and_final_separation(self):
        w = self.workflow(4)
        search = next(j for j in w.p["jobs"] if j["wave"] == 5)
        previous = search.pop("prior_exposure")
        with self.assertRaisesRegex(ValueError, "prior_exposure"):
            review.gates(w.d, w.p)
        search["prior_exposure"] = previous
        final = w.p["jobs"][-1]
        final["worker"] = search["worker"]
        final["prior_exposure"] = [j["id"] for j in w.p["jobs"][:-1] if j["worker"] == search["worker"]]
        with self.assertRaisesRegex(ValueError, "fresh worker"):
            review.gates(w.d, w.p)

    def test_reused_literature_reader_cannot_erase_history(self):
        w = self.workflow(4)
        w.before_wave(2)
        first, = w.batch()
        fixture.save(w.d / "inbox" / (first["id"] + ".json"),
                     dict(w.worker(first), exposure="compromised", history="exposed"))
        for wave in (3, 4, 5):
            self.assertEqual(w.call("review-advance")["wave"], wave)
            if wave < 5:
                w.fill()
        search, = w.batch()
        self.assertEqual(first["worker"], search["worker"])
        self.assertEqual(search["known_access"], ["history"])
        record = w.worker(search)
        path = w.d / "inbox" / (search["id"] + ".json")
        fixture.save(path, dict(record, history="unseen", exposure="informed"))
        self.blocked(w, 5, "earlier access")
        fixture.save(path, record)
        w.call("review-advance")
        w.fill()
        w.hierarchy()
        file = w.d / "hierarchy.json"
        hierarchy = review.read(file)
        hierarchy.pop("prior_gap")
        hierarchy.update(checks=[search["id"]], prior_work={
            "C1": dict(status="verified", records=[search["id"]+":1"], reason="Checked prior work.")})
        fixture.save(file, hierarchy)
        self.blocked(w, 6, "prior work")
        hierarchy.update(checks=[], prior_gap="Previous decision was visible.",
                         prior_work={"C1": dict(status="gap", records=[], reason="No independent search.")})
        fixture.save(file, hierarchy)
        self.assertEqual(w.call("review-advance")["wave"], 7)

    def test_disclosed_access_follows_worker_but_ordinary_reuse_remains_possible(self):
        w = self.workflow(4)
        w.before_wave(5)
        job, = w.batch()
        prior, = job["prior_exposure"]
        response = w.worker(job)
        self.assertEqual(response["exposure"], "informed")
        agents = {job["worker"]: response["agent"]}
        for field, value in (("external_access", "after-lock"), ("history", "after-lock"),
                             ("search_access", "source-only"), ("search_access", "exposed")):
            with self.subTest(field=field, value=value):
                records = {prior: {field: value}, "other": {"history": "exposed"}}
                valid = dict(response, exposure="compromised", **{field: "exposed"})
                with self.assertRaisesRegex(ValueError, "earlier access"):
                    review.check_result(job, response, agents, job["gate"], prior=records, dispatch_version=3)
                review.check_result(job, valid, agents, job["gate"], prior=records, dispatch_version=3)
        review.check_result(job, response, agents, job["gate"],
                            prior={prior: {"history": "unseen"}}, dispatch_version=3)

    def test_invalid_unicode_stops_before_seal_and_extra_memory_cannot_break_publication(self):
        w = self.workflow(20)
        first = next(j for j in w.batch() if j.get("whole_read"))
        record = w.worker(first)
        path = w.d / "inbox" / (first["id"] + ".json")
        fixture.save(path, dict(record, summary=chr(0xD800)))
        self.blocked(w, 1, "UTF-8")
        record["contribution"]["memory"] = None
        fixture.save(path, record)
        w.before_wave(9)
        w.publish(True)
        self.assertEqual(w.call("review-finish"), w.call("review-finish", "--check"))
        self.assertIn("See prompted recall", (w.d / "CONTRIBUTION.md").read_text(encoding="utf-8"))

    def test_coordinator_json_must_render_before_sealing(self):
        w = self.workflow(8)
        w.before_wave(7)
        w.fill()
        w.publish()
        fixture.save(w.d / "placements.json", w.rows)
        w.matrix()
        path = w.d / "claims.json"
        matrix = review.read(path)
        for value in (chr(0xDC00), float("inf")):
            matrix["claims"]["C1"]["statement"] = value
            fixture.save(path, matrix)
            self.blocked(w, 7, "finite JSON values")
        matrix["claims"]["C1"]["statement"] = "Valid qualification."
        fixture.save(path, matrix)
        self.assertEqual(w.call("review-advance")["wave"], 8)

    def test_independent_comparisons_reject_unblinded_and_flag_distinct_hybrids(self):
        w = self.workflow(20)
        w.before_wave(8)
        w.fill()
        records = {p: review.read(p) for p in (w.d / "inbox").glob("W8-*.json")}
        first = next(r["checks"]["competition"] for r in records.values() if "competition" in r["checks"])
        for key, update, error in (
                ("competition", dict(blind=False), "exposure"),
                ("competition:challenge", dict(order=first["order"]), "Vary"),
                ("competition:challenge", dict(order=["original"] * 4), "order"),
                ("shorter", dict(choice="hybrid"), "parts"),
                ("shorter", dict(blind=None), "exposure")):
            with self.subTest(target=key, update=update):
                path = next(p for p, r in records.items() if key in r["checks"])
                response = review.read(path)
                response["checks"][key].update(update)
                fixture.save(path, response)
                self.blocked(w, 8, error)
                fixture.save(path, records[path])
        for path, response in records.items():
            for key, parts in (("competition", {"impact": "Opening", "clarity": "Control"}),
                               ("competition:challenge", {"original": "Opening", "minimal": "Control"})):
                if key in response["checks"]:
                    response["checks"][key].update(choice="hybrid", faithful=list(parts), parts=parts)
            if "shorter" in response["checks"]:
                response["checks"]["shorter"].update(choice="hybrid", parts=dict(
                    original="Control", shorter="Opening"))
            fixture.save(path, response)
        self.assertEqual(w.call("review-status")["errors"], [])
        w.call("review-advance")
        w.publish(True)
        self.assertEqual(w.call("review-finish"), w.call("review-finish", "--check"))
        comparison = (w.d / "COMPETITION.md").read_text(encoding="utf-8")
        self.assertIn("Readers disagree.", comparison)
        self.assertIn("which versions are faithful", comparison)
        self.assertIn("**From the original** Control", comparison)

    def test_legacy_comparison_needs_no_new_fields(self):
        row = dict(verdict="pass", reason="The longer version preserves the qualification.", choice="original")
        audit.check("shorter", row, dispatch_version=2)
        with self.assertRaisesRegex(ValueError, "blind"):
            audit.check("shorter", row, dispatch_version=3)
        audit.check("shorter", dict(row, verdict="hold", blind=False), dispatch_version=3)


if __name__ == "__main__":
    unittest.main()
