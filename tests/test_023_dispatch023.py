"""Simulated coordination checks, including old task-to-reader mappings."""
import itertools
import os
import unittest

import test_deep_review as fixture
import ms_review as review


class Dispatch(unittest.TestCase):
    def workflow(self):
        w = fixture.Workflow("test_six_directions_end_to_end")
        w.setUp()
        self.addCleanup(w.doCleanups)
        return w

    def test_external_card_scope_and_blind_order(self):
        for size in (8, 9, 10, 11, 20):
            with self.subTest(workers=size):
                w = self.workflow()
                data, a, b = [w.home/n for n in ("data.tsv", "a.md", "b.md")]
                for path in (data, a, b):
                    path.write_text("A1. Fixture", encoding="utf-8")
                w.plan(size, "--external", a, "--external", b, "--evidence", data, "--parallel", size)
                self.assertEqual(w.p["dispatch_version"], 4)
                for job in w.p["jobs"]:
                    if job["wave"] == 8:
                        self.assertTrue(job["inputs_pending"])
                        self.assertFalse(job["inputs"])
                    if job.get("ingest_after_lock"):
                        self.assertEqual(job["inputs_after_lock"], ["F4", "F5", "F6"])
                w.before_wave(7)
                w.fill()
                w.publish()
                fixture.save(w.d/"placements.json", w.rows)
                w.matrix()
                path = w.d/"drafts"/review.REPORTS["ms-ingest"]
                card = """### [EXT-01] Check the cohort
- **Priority:** HIGH
- **Category:** prose_clarity
- **Target:** draft β.md :: Results
- **Status:** proposed
- **Depends On:** none
- **Potential Conflicts:** none
- **Evidence & Rationale:** Lines 3–5 omit the source.
- **Action:** Clarify the count.
- **Self-Review Check:** Pending
- **Source:** `a.md :: A1`"""
                text = path.read_text(encoding="utf-8").replace("recommendation_count: 0",
                                                               "recommendation_count: 1")
                path.write_text(text.replace("No changes recommended.", card), encoding="utf-8")
                matrix = review.read(w.d/"claims.json")
                matrix["claims"]["C1"]["cards"].append("EXT-01")
                fixture.save(w.d/"claims.json", matrix)
                jobs = w.call("review-advance")["next_batch"]
                for job in jobs:
                    self.assertNotIn("inputs_pending", job)
                    self.assertIn("F4", job["inputs"])
                    if "ms-ingest" in job["verify"]:
                        self.assertEqual(job["inputs"], ["F4", "F5", "F6"])
                    elif "EXT-01" in job["verify"]:
                        self.assertEqual(job["inputs"], ["F4", "F5"])
                    else:
                        self.assertEqual(job["inputs"], ["F4"])
                    if "EXT-01" in job["verify"]:
                        self.assertEqual(job["external_by_card"], {"EXT-01": ["F5"]})
                    if "ms-ingest" in job["skills"]:
                        self.assertEqual(job["inputs_after_lock"], job["inputs"])
                        if size > 8:
                            self.assertNotIn("ms-novelty", job["skills"])
                            self.assertNotIn("hierarchy", job["verify"])
                    if "abstracts:challenge" in job["verify"]:
                        self.assertEqual(job["read_first"][0], "abstracts:challenge")
                        if size in (9, 10):
                            self.assertTrue(job["overlap_risk"])
                if size == 20:
                    self.assertTrue(any(j["inputs"] == ["F4", "F5"] for j in jobs))

    def test_five_workers_reserve_an_unexposed_searcher(self):
        w = self.workflow()
        w.plan(5)
        search, = [j for j in w.p["jobs"] if j["wave"] == 5]
        self.assertNotIn("prior_exposure", search)
        self.assertEqual(search["worker"], 4)
        w.before_wave(5)
        self.assertEqual(w.batch()[0]["worker"], search["worker"])

    def test_reserve_fresh_radical_reader_when_an_opening_can_move(self):
        for workers in (*range(8, 18), 100, 200):
            with self.subTest(workers=workers):
                counts = review.allocate(workers, blocks=1, sections=1, skills=10)
                jobs = review.jobs(workers, {"F1.3-3": {"tier": "main"}}, review.PRESETS["all"], counts)
                review.story.assign(jobs, workers)
                review.contribution.assign(jobs)
                review.position.assign(jobs)
                opening = [j for j in jobs if "opening_read" in j]
                self.assertEqual({j["opening_read"]["stage"] for j in opening},
                                 {"abstract", "title", "figure"})
                self.assertFalse(any(j["wave"] in (3, 5, 8) or "whole_read" in j for j in opening))
                first = [j for j in jobs if j["wave"] == 1]
                if len(first) > 1:
                    self.assertTrue(any("whole_read" not in j and "opening_read" not in j for j in first))
                radical = next(j for j in jobs if "radical" in j.get("theses", []))
                self.assertEqual(radical["clean_start"], workers >= 12)
                if 12 <= workers <= 16:
                    self.assertNotIn("opening_read", radical)
                    self.assertTrue(any(j["wave"] == 7 for j in opening))

    def test_coordinator_cannot_verify_own_priority_account(self):
        w = self.workflow()
        w.plan(1)
        w.before_wave(5)
        job, = w.batch()
        self.assertEqual(job["known_access"], ["search_access"])
        path = w.d/"inbox"/(job["id"]+".json")
        exposed = w.worker(job)
        reset = dict(exposed, exposure="informed", search_access="after-lock")
        fixture.save(path, reset)
        self.assertIn("search_access", str(w.call("review-status")["errors"]))
        self.assertIn("search_access", w.call("review-advance", fail=True))
        with self.assertRaisesRegex(ValueError, "coordinator"):
            review.contribution.validate_search(job, reset)
        fixture.save(path, exposed)
        w.call("review-advance")
        w.fill()
        w.hierarchy()
        path = w.d/"hierarchy.json"
        gap = review.read(path)
        endorsed = dict(gap, checks=[job["id"]], prior_work={
            "C1": dict(status="verified", records=[job["id"]+":1"], reason="Inspected the passage.")})
        endorsed.pop("prior_gap")
        fixture.save(path, endorsed)
        self.assertIn("prior work", w.call("review-advance", fail=True))
        fixture.save(path, gap)
        w.call("review-advance")
        w.fill()
        w.publish()
        w.matrix()
        fixture.save(w.d/"placements.json", w.rows)
        path = w.d/"claims.json"
        matrix = review.read(path)
        matrix["claims"]["C1"]["literature"] = "priority"
        fixture.save(path, matrix)
        self.assertIn("withhold priority", w.call("review-advance", fail=True))
        matrix["claims"]["C1"]["use"] = "withhold"
        fixture.save(path, matrix)
        # A separate, non-priority result can still support the proposed theses.
        pitches = fixture.position_package()
        for rows in pitches.values():
            for row in rows.values():
                row["claims"] = ["C2"]
        fixture.save(w.d/"theses.json", pitches)
        w.call("review-advance")
        w.fill()
        final = w.call("review-advance")
        self.assertEqual(final["withhold"], ["CUT-01"])
        w.publish(True, skip=final["withhold"])
        self.assertEqual(w.call("review-finish"), w.call("review-finish", "--check"))
        confirmed = review.read(w.d/"final.json")["verified_claims"]
        self.assertNotIn("C1", confirmed)
        self.assertIn("C2", confirmed)

    def test_section_capacity_against_small_independent_oracle(self):
        # If each of two readers can take at most eight units, try every split.
        for n in range(1, 7):
            for sizes in itertools.combinations_with_replacement(range(1, 9), n):
                if sum(sizes) > 16:
                    continue
                fits = any(sum(sizes) - 8 <= sum(group) <= 8
                           for j in range(n + 1) for group in itertools.combinations(sizes, j))
                units = dict(enumerate(sizes))
                jobs = review.audit.section_schedule(units, ("a", "b"))
                self.assertEqual(sorted(jobs["a"] + jobs["b"]), list(units))
                self.assertEqual(max(sum(units[k] for k in ks) for ks in jobs.values()) <= 8, fits)

    def test_linked_archives_require_explicit_scope(self):
        for kind in ("hard", "symbolic"):
            with self.subTest(link=kind):
                w = self.workflow()
                other = w.home/"elsewhere.md"
                other.write_text("Private material", encoding="utf-8")
                linked = w.home/"CUT_FINDINGS.md"
                try:
                    if kind == "hard":
                        os.link(other, linked)
                    else:
                        linked.symlink_to(other)
                except (NotImplementedError, OSError) as exc:
                    self.skipTest(str(exc))
                args = ("review-plan", "--draft", w.inputs[0], "--venue", "Test", "--workers", 8)
                self.assertIn("--archive", w.call(*args, fail=True))
                self.assertFalse(w.d.exists())
                self.assertIn("Repeated input", w.call(*args, "--archive", linked,
                                                       "--external", other, fail=True))
                w.call(*args, "--archive", linked)
                self.assertEqual(len(review.read(w.d/"plan.json")["sources"]), 2)

    def test_caption_only_blocks_get_placement_checks(self):
        for sep in (".", " |", " —"):
            w = self.workflow()
            for path in w.inputs[1:]:
                path.write_text("# Material\n\n## Supplementary Figure 1" + sep
                                + " Replication failed.\n", encoding="utf-8")
            w.call("review-plan", "--draft", w.inputs[0], "--supp", w.inputs[1],
                   "--venue", "Test", "--workers", 12)
            plan = review.read(w.d/"plan.json")
            tasks = list(itertools.chain.from_iterable(review.checks_for(plan, {}, {}).values()))
            for block in ("F2.3-3", "F3.3-3"):
                self.assertEqual(tasks.count("placement:" + block), 1)

    def test_full_context_and_eligible_load_differ(self):
        def plan(sizes, extra=""):
            w = self.workflow()
            text = "".join(f"## Section {i}\n\n" + "signal "*n + "\n\n"
                           for i, n in enumerate(sizes))
            w.inputs[0].write_text(text + extra, encoding="utf-8")
            w.call("review-plan", "--draft", w.inputs[0], "--workers", 60,
                   "--venue", "Test", "--no-archive")
            return review.read(w.d/"plan.json")

        short = plan([200]*3)
        long = plan([200]*3, "## References\n\n" + "reference "*15000)
        self.assertEqual(short["section_load"], long["section_load"])
        self.assertEqual(short["allocation"], long["allocation"])
        self.assertGreater(long["main_words"], short["main_words"] + 14999)
        current = plan([1900, 1900, 1400, 1400, 900])
        self.assertEqual(sorted(current["reading_load"]["clarity_units"].values()), [8, 8])
        # Do not silently reassign a sealed schema 7, dispatch 2 plan.
        old = dict(current, dispatch_version=2)
        load = review.reading_load(old, review.checks_for(old, {}, {}))
        self.assertEqual(sorted(load["clarity_units"].values()), [7, 9])
        self.assertEqual(len(plan([2100]*3)["reading_load"]["clarity_units"]), 3)
        self.assertTrue(plan([4100])["reading_load"]["heavy_sections"])


if __name__ == "__main__":
    unittest.main()
