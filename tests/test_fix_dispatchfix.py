"""Simulated coordination checks. No external searches or live reviewers."""
import json
import unittest
from unittest.mock import patch

import test_deep_review as fixture
import ms_review as review


class Dispatch(unittest.TestCase):
    def workflow(self):
        w = fixture.Workflow("test_six_directions_end_to_end")
        w.setUp()
        self.addCleanup(w.doCleanups)
        return w

    def test_interrupted_init_is_retryable(self):
        w = self.workflow()
        put = review.put

        def fail_checksum(path, data):
            if path.name == "plan.sha256":
                raise OSError("checksum failure")
            put(path, data)

        with patch.object(review, "put", fail_checksum):
            self.assertIn("checksum failure", w.call("review-plan", "--draft", w.inputs[0],
                          "--venue", "Example", "--workers", 8, fail=True))
        self.assertFalse(w.d.exists())
        self.assertFalse(list(w.r.glob(".review-init-*")))
        w.plan(8)
        self.assertEqual(review.load_plan(w.d), w.p)
        w.call("review-plan", "--draft", w.inputs[0], "--venue", "Example", "--workers", 9, fail=True)
        self.assertEqual(review.load_plan(w.d), w.p)

    def test_reconstruction_reuse_is_disclosed(self):
        for seats in range(1, 5):
            with self.subTest(seats=seats):
                w = self.workflow()
                w.plan(seats)
                w.before_wave(3)
                job = w.batch()[0]
                rec = w.worker(job)
                path = w.d / "inbox" / (job["id"]+".json")
                self.assertEqual(bool(job.get("prior_exposure")), seats < 4)
                if seats < 4:
                    fixture.save(path, dict(rec, exposure="blind"))
                    self.assertIn("reused reviewer", str(w.call("review-status")["errors"]))
                    self.assertIn("reused reviewer", w.call("review-advance", fail=True))
                    self.assertEqual(rec["exposure"], "compromised")
                else:
                    self.assertEqual(rec["exposure"], "blind")
                fixture.save(path, rec)
                self.assertEqual(w.call("review-advance")["wave"], 4)

    def test_distinct_and_bundled_literature_and_ingestion(self):
        for size in (8, 100):
            w = self.workflow()
            evidence = w.home / "evidence.tsv"
            external = w.home / "review.md"
            evidence.write_text("measures", encoding="utf-8")
            external.write_text("suggestions", encoding="utf-8")
            w.plan(size, "--external", external, "--evidence", evidence, "--parallel", 100)
            ids = {x["role"]: x["id"] for x in w.p["sources"]}
            self.assertNotIn("literature", w.batch()[0])
            self.assertNotIn("parts", w.batch()[0]["whole_read"])
            self.assertIn("parts", w.batch()[0]["after_account"])
            w.before_wave(5)
            jobs = w.batch()
            ingest, = [j for j in jobs if "ms-ingest" in j["skills"]]
            self.assertEqual(set(ingest["inputs"]), {ids["external"], ids["evidence"]})
            for job in jobs:
                if job != ingest:
                    self.assertEqual(job["inputs"], [])
                if "ms-novelty" in job["skills"]:
                    self.assertIn("installed literature search", job["literature"])
            self.assertEqual(ingest["ingest_after_lock"], size == 8)
            answer = w.worker(ingest)
            if size == 8:
                bad = dict(answer)
                del bad["external_access"]
                with self.assertRaisesRegex(ValueError, "external_access"):
                    review.check_result(ingest, bad, {}, ingest["gate"])
                with self.assertRaisesRegex(ValueError, "external_access"):
                    review.check_result(ingest, dict(answer, external_access="exposed"), {}, ingest["gate"])
            else:
                self.assertNotIn("literature", ingest)
            w.fill()
            self.assertEqual(w.call("review-advance")["wave"], 6)
            w.fill()
            w.hierarchy()
            if size > 8:
                hierarchy = review.read(w.d/"hierarchy.json")
                fixture.save(w.d/"hierarchy.json", dict(hierarchy, checks=[ingest["id"]]))
                self.assertIn("prior work", w.call("review-advance", fail=True))
                fixture.save(w.d/"hierarchy.json", hierarchy)
            self.assertEqual(w.call("review-advance")["wave"], 7)

    def test_exact_external_paths_even_when_hash_map_unchanged(self):
        w = self.workflow()
        ext = w.home / "opinion.md"
        ext.write_text("check", encoding="utf-8")
        w.plan(8, "--external", ext)
        w.before_wave(9)
        w.publish(True)
        path = w.r / review.REPORTS["ms-ingest"]
        original = path.read_text(encoding="utf-8")
        path.write_text(original.replace(json.dumps(str(ext)), json.dumps(ext.name), 1), encoding="utf-8")
        w.call("review-finish", fail=True)
        path.write_text(original, encoding="utf-8")
        w.call("review-finish")
        self.assertEqual(w.call("review-status")["state"], "closed")
        (w.d/"SUMMARY.md").unlink()
        self.assertIn("SUMMARY.md", w.call("review-status", fail=True))

    def test_unsealed_diagnostics_share_gate_rules_and_real_perspective(self):
        w = self.workflow()
        w.plan(20)
        w.before_wave(8)
        w.fill()
        folder = w.d/"inbox"
        challenge = next(x for x in folder.glob("W8-*.json")
                         if "position:challenge" in review.read(x)["checks"])
        data = review.read(challenge)
        del data["checks"]["position:challenge"]["focus"]
        fixture.save(challenge, data)
        self.assertIn("novelty", str(w.call("review-status")["errors"]))
        data["checks"]["position:challenge"]["focus"] = "Source priority"
        fixture.save(challenge, data)
        abstract, other = (next(x for x in folder.glob("W8-*.json")
                                if name in review.read(x)["checks"])
                           for name in ("abstracts", "abstracts:challenge"))
        answer = review.read(other)
        answer["checks"]["abstracts:challenge"]["order"] = review.read(abstract)["checks"]["abstracts"]["order"]
        fixture.save(other, answer)
        result = w.call("review-status")
        self.assertEqual(result["pending_this_wave"], 0)
        self.assertIn("Vary", str(result["errors"]))
        self.assertIn("Vary", w.call("review-advance", fail=True))
        self.assertFalse((w.d/"wave-8.json").exists())
        answer["checks"]["abstracts:challenge"]["order"].reverse()
        fixture.save(other, answer)
        self.assertEqual(w.call("review-status")["errors"], [])
        self.assertFalse((w.d/"wave-8.json").exists())

    def test_no_concentration_at_panel_boundaries(self):
        for n in (20, 35, 79, 80, 81, 179, 180, 181):
            blocks = {str(i):dict(tier="main") for i in range(60)}
            skills = sorted(review.PRESETS["all"])
            jobs = review.jobs(n, blocks, skills, review.allocate(n, 60, 45, 0, len(skills)))
            plan = dict(schema=7, workers=n, jobs=jobs, blocks=blocks, skills=skills,
                        sections={str(i):{} for i in range(45)})
            work = review.checks_for(plan, {str(i):{} for i in range(45)},
                                     {str(i):dict(risk="headline") for i in range(45)})
            loads = []
            for targets in work.values():
                blind = {k.split(":")[0] for k in targets} & {
                    "position", "competition", "abstracts", "shorter", "clarity"}
                self.assertLessEqual(len(blind), 1)
                loads.append(sum(k.startswith("clarity:") for k in targets))
                self.assertFalse(any("challenge:"+k[6:] in targets for k in targets if k.startswith("claim:")))
            self.assertEqual(sum(loads), 45)
            self.assertLessEqual(max(loads), 9 if n == 20 else 8)
            self.assertEqual(sum(bool(set(row) & set(review.position.CHECKS)) for row in work.values()),
                             2 if n < 80 else 4 if n < 180 else 6)

    def test_reading_estimate_is_visible_before_dispatch(self):
        sizes = []
        for words in (25, 2500):
            w = self.workflow()
            w.inputs[0].write_text("".join(f"## Section {n}\n\n" + "signal "*words + "\n\n"
                                             for n in range(32)) + "**Fig. 1.** Changes by condition.\n", encoding="utf-8")
            info = w.call("review-plan", "--draft", w.inputs[0], "--workers", 80, "--venue", "Example")
            estimate = info["reading_load"]
            self.assertGreaterEqual(estimate["main_words"], 32*words)
            self.assertEqual(estimate["display_sections"], 1)
            self.assertFalse(estimate["overlapping_reads"])
            sizes.append(info["assignments"][-1])
        self.assertGreater(sizes[1], sizes[0])


if __name__ == "__main__":
    unittest.main()
