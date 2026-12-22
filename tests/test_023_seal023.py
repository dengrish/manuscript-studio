"""Synthetic review workflows, including a digest-only replay of old seals."""
import json
import unittest
from unittest.mock import patch

import test_deep_review as fx
import ms_review as review


def replace(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


class ReportCoverage(unittest.TestCase):
    def workflow(self):
        w = fx.Workflow("test_six_directions_end_to_end")
        w.setUp()
        self.addCleanup(w.doCleanups)
        return w

    def drafts(self, w, *args):
        w.plan(12, *args)
        w.before_wave(7)
        w.fill()
        w.publish()
        w.matrix()
        fx.save(w.d/"placements.json", w.rows)

    def rejected(self, w, issue):
        self.assertIn(issue.lower(), str(w.call("review-status")["errors"]).lower())
        self.assertIn(issue.lower(), w.call("review-advance", fail=True).lower())
        self.assertFalse((w.d/"wave-7.json").exists())

    def finalize(self, w):
        self.assertEqual(w.call("review-status")["errors"], [])
        w.call("review-advance")
        w.fill()
        w.call("review-advance")
        w.publish(True)

    def test_validate_immutable_contract_before_draft_seal(self):
        w = self.workflow()
        self.drafts(w)
        p = w.d/"drafts"/review.REPORTS["ms-prune"]
        body = p.read_text(encoding="utf-8")
        for old, new, problem in (
                ("Priority:** HIGH", "Priority:** Urgent", "Priority"),
                ("- **Potential Conflicts:** none", "", "Potential Conflicts"),
                ("Category:** main_to_supplement", "Category:** main_to_supplement\nunclear", "Category"),
                ("- **Status:** proposed", "- **Status**: rejected", "Status"),
                ("- **Action:** Transfer", "- **Action**: Transfer", "Action"),
                ("target_venue: Test Journal", "target_venue: Unknown", "venue"),
                (w.p["sources"][0]["sha256"], "f"*64, "frozen"),
                (json.dumps(str(w.inputs[0])), json.dumps(w.inputs[0].name), "frozen")):
            with self.subTest(problem=problem):
                replace(p, old, new)
                self.rejected(w, problem)
                p.write_text(body, encoding="utf-8")
        replace(p, "- **Self-Review Check:** Pending", "")
        self.finalize(w)
        self.assertEqual(w.call("review-finish")["cards"], 6)
        self.assertEqual(w.call("review-status")["state"], "closed")

    def test_dispositions_follow_actual_verification(self):
        w = self.workflow()
        self.drafts(w)
        name = review.REPORTS["ms-prune"]
        p = w.d/"drafts"/name
        for old, new, issue in (
                ("PENDING", "PASSED", "PENDING"), ("PENDING", "PASSED_WITH_CAVEATS", "PENDING"),
                ("Pending", "VERIFIED — already done.", "Self-Review Check"),
                ("Pending", "Pending, VERIFIED", "Self-Review Check"),
                ("Status:** proposed", "Status:** approved", "proposed"),
                ("Status:** proposed", "Status:** rejected", "proposed")):
            with self.subTest(draft=new):
                replace(p, old, new)
                self.rejected(w, issue)
                replace(p, new, old)
        replace(p, "Pending", "`PENDING`")
        self.finalize(w)
        target = w.r/name
        for value in ("approved", "rejected"):
            replace(target, "Status:** proposed", "Status:** "+value)
            self.assertIn("proposed", w.call("review-finish", fail=True))
            self.assertFalse((w.d/"final.json").exists())
            replace(target, "Status:** "+value, "Status:** proposed")

        readers = [review.read(path) for path in (w.d/"inbox").glob("W8-*.json")]
        for skill in ("ms-novelty", "ms-prune"):
            p = w.r/review.REPORTS[skill]
            reader, = [r for r in readers if skill in r["checks"]]
            line = "- **Verifier:** "+reader["agent"]
            original = p.read_text(encoding="utf-8")
            for bad in ("", "- **Verifier:** coordinator", "- **Verifier:** W8-9999",
                        "- **Verifier:** someone-else"):
                replace(p, line, bad)
                self.assertIn("Verifier", w.call("review-finish", fail=True))
                p.write_text(original, encoding="utf-8")
            replace(p, line, "- **Verifier:** "+reader["id"])
        w.call("review-finish")
        self.assertEqual(w.call("inventory", "--json")["totals"]["approved"], 0)
        replace(target, "Status:** proposed", "Status:** approved")
        w.call("review-finish", "--check")
        self.assertEqual(w.call("inventory", "--json")["totals"]["approved"], 1)

    def test_ambiguous_targets_require_an_exact_or_unique_path(self):
        w = self.workflow()
        alt = w.home/"subdir"/w.inputs[0].name
        alt.parent.mkdir()
        alt.write_bytes(w.inputs[1].read_bytes())
        w.inputs[1] = alt
        self.drafts(w)
        name = review.REPORTS["ms-prune"]
        field = "Target:** "
        original = field+str(w.inputs[0])+" :: "+w.rows[0]["claim"]
        ambiguous = field+w.inputs[0].name+" :: Results"
        exact = field+str(w.inputs[0])+" :: Results"
        replace(w.d/"drafts"/name, original, ambiguous)
        self.rejected(w, "ambiguous Target")
        replace(w.d/"drafts"/name, ambiguous, exact)
        self.finalize(w)
        replace(w.r/name, original, ambiguous)
        self.assertIn("ambiguous Target", w.call("review-finish", fail=True))
        replace(w.r/name, ambiguous, exact)
        w.call("review-finish")
        manuscript_args = [arg for path in w.inputs for arg in ("--manuscript", path)]
        self.assertEqual(w.call("inventory", "--json", "--strict", *manuscript_args)["invalid_reports"], [])

    def test_external_source_draft_must_match_unique_manifest_entry(self):
        w = self.workflow()
        a, b = w.home/"first"/"peer.md", w.home/"other"/"peer.md"
        for path in (a, b):
            path.parent.mkdir()
            path.write_text("Explain the sample.", encoding="utf-8")
        self.drafts(w, "--external", a, "--external", b)
        claims = review.read(w.d/"claims.json")
        claims["claims"]["C1"]["cards"].append("EXT-01")
        fx.save(w.d/"claims.json", claims)
        name = review.REPORTS["ms-ingest"]
        p = w.d/"drafts"/name
        card = """### [EXT-01] Clarify the count
- **Priority:** HIGH
- **Category:** prose_clarity
- **Target:** draft β.md :: Results
- **Status:** proposed
- **Depends On:** none
- **Potential Conflicts:** none
- **Evidence & Rationale:** Lines 3–5 need clarity.
- **Action:** Explain the denominator."""
        replace(p, "recommendation_count: 0", "recommendation_count: 1")
        replace(p, "No changes recommended.", card)
        self.rejected(w, "Source")
        for source in ("other.md", "peer.md"):
            key = "- **Source:** "+source+" :: R1"
            replace(p, card, card+"\n"+key)
            self.rejected(w, "Source")
            replace(p, "\n"+key, "")
        full = card+f"\n- **Source:** {a} :: R1; {b} :: R2"
        replace(p, card, full)
        self.finalize(w)
        replace(w.r/name, "recommendation_count: 0", "recommendation_count: 1")
        replace(w.r/name, "No changes recommended.", full+"\n- **Self-Review Check:** VERIFIED — Read both.")
        self.assertEqual(w.call("review-finish")["cards"], 7)

    def test_zero_card_matrix_scope_and_noncard_prose_are_frozen(self):
        w = self.workflow()
        self.drafts(w)
        name = review.REPORTS["ms-novelty"]
        table = ("## Prior-Art Overlap Matrix\n\n| Claim | Prior | Level | Next |\n|---|---|---|---|\n"
                 "| C1 | MOCK:1 | Previously reported | Qualify |\n\n"
                 "~~~md\n## Self-Review Audit Log\n- **Status:** proposed\n~~~\n"
                 "The effect was uncertain.\n\n## Recommendations")
        replace(w.d/"drafts"/name, "## Recommendations", table)
        self.finalize(w)
        p = w.r/name
        self.assertIn("findings", w.call("review-finish", fail=True))
        replace(p, "## Recommendations", table)
        for old, new in (("Previously reported", "Distinct in searched sources"),
                         ("uncertain.", "significant."),
                         ("Status:** proposed", "Status:** rejected"),
                         ("skill: ms-novelty", "skill: ms-novelty\nscope: Other cohort")):
            replace(p, old, new)
            self.assertIn("findings", w.call("review-finish", fail=True))
            replace(p, new, old)
        replace(p, "2026-01-01", "2026-02-02")
        replace(p, "## Self-Review Audit Log\n- Simulated", "## Self-Review Audit Log\n### Reader\n- Simulated")
        report = w.call("review-finish")
        replace(w.r/review.REPORTS["ms-prune"], "Status:** proposed", "Status:** approved")
        self.assertEqual(report, w.call("review-finish", "--check"))
        replace(p, "Status:** proposed", "Status:** rejected")
        w.call("review-finish", "--check", fail=True)

    def test_verifier_line_cannot_absorb_an_unreviewed_finding(self):
        w = self.workflow()
        self.drafts(w)
        self.finalize(w)
        path = w.r/review.REPORTS["ms-prune"]
        line = "VERIFIED — Checked by fixture."
        injection = line+"\nThe estimate is now conclusive."
        replace(path, line, injection)
        self.assertIn("findings", w.call("review-finish", fail=True))
        replace(path, injection, line)
        w.call("review-finish")
        w.call("archive-round", "--label", "reviewed", "--json")
        self.assertTrue(w.call("review-status")["archived"])
        w.inputs[0].write_text("Later revision", encoding="utf-8")
        self.assertEqual(w.call("review-finish", "--check")["changed_or_missing_sources"], ["F1"])

    def test_changed_during_publication(self):
        w = self.workflow()
        w.plan(12)
        w.before_wave(9)
        w.publish(True)
        p = w.r/review.REPORTS["ms-prune"]
        publish = review.publish_once

        def update(output, body):
            publish(output, body)
            if output.name == "SUMMARY.md":
                replace(p, "Test support.", "Unsupported.")

        with patch.object(review, "publish_once", update):
            self.assertIn("changed during publication", w.call("review-finish", fail=True))
        self.assertFalse((w.d/"final.json").exists())
        replace(p, "Unsupported.", "Test support.")
        w.call("review-finish")
        w.call("review-finish", "--check")

    def test_historical_only_uses_versioned_seal(self):
        # Exercise the historical digest path independently of current reader rules.
        for version in (0, 2, 3):
            w = self.workflow()
            w.plan()
            plan = review.read(w.d/"plan.json")
            plan.pop("dispatch_version")
            if version:
                plan["dispatch_version"] = version
            fx.save(w.d/"plan.json", plan)
            sha = review.sha256_file(w.d/"plan.json")
            (w.d/"plan.sha256").write_text(sha, encoding="utf-8")
            self.assertEqual(w.call("review-status")["state"], "historical-incomplete")
            w.call("review-advance", fail=True)
            w.publish()
            w.matrix()
            w.hierarchy()
            fx.save(w.d/"placements.json", w.rows)
            seal = {"plan":sha, "reports":{}}
            for skill in plan["skills"]:
                name = review.REPORTS[skill]
                text = (w.d/"drafts"/name).read_text(encoding="utf-8").replace("PENDING", "PASSED")
                text = text.replace("Pending", "VERIFIED")
                text = text.replace("## Recommendations",
                                    "~~~md\n- **Status:** proposed\n~~~\n## Recommendations")
                text += "\n## Self-Review Audit Log\n- Reviewed.\n"
                (w.r/name).write_text(text, encoding="utf-8")
                if version:
                    first, rest = text.split("## Recommendations")
                    sealed = first+"## Recommendations"+rest.replace("- **Status:** proposed", "")
                else:
                    sealed = text.replace("- **Status:** proposed", "")
                seal["reports"][skill] = review.digest(sealed)
            gate = review.digest([sha, review.read(w.d/"story.json"), review.read(w.d/"advance.json")])
            prior = {"story":gate}
            for wave in range(1,9):
                if wave == 6:
                    prior["hierarchy"] = review.digest(review.read(w.d/"hierarchy.json"))
                if wave == 7:
                    for key in ("claims","architectures","theses","presentation","placements","clarity"):
                        prior[key] = review.digest(review.read(w.d/(key+".json")))
                    prior["shorter"] = review.sha256_file(w.d/"SHORTER.md")
                    prior["drafts"] = {s:review.sha256_file(w.d/"drafts"/review.REPORTS[s])
                                       for s in plan["skills"]}
                rows = [{"id":j["id"], "gate":gate} for j in plan["jobs"] if j["wave"] == wave]
                for row in rows:
                    fx.save(w.d/"inbox"/(row["id"]+".json"), row)
                prior[str(wave)] = review.digest(rows)
                wavefile = w.d/f"wave-{wave}.json"
                fx.save(wavefile, {"digests":prior})
                gate = review.sha256_file(wavefile)
            seal["wave8"] = gate
            for key in ("priorities","strategy"):
                fx.save(w.d/(key+".json"), {})
                seal[key] = review.digest({})
            for name in review.review_outputs(plan):
                (w.d/name).write_text("Historical advice", encoding="utf-8")
                seal[name] = review.sha256_file(w.d/name)
            fx.save(w.d/"final.json", seal)
            result = w.call("review-finish", "--check")
            self.assertTrue(result["historical_only"])
            self.assertNotIn("eligible_theses", result)
            self.assertEqual(result, w.call("review-status"))
            inventory = w.call("inventory", "--strict", "--json")
            self.assertTrue(inventory["historical_record"]["historical_only"])
            self.assertEqual(inventory["totals"]["proposed"], 0)
            self.assertFalse(inventory["polish_only_eligible"])
            from test_manuscript_studio import run_cli
            def compare():
                return run_cli("compare-runs", "--run", str(w.r), "--strict", "--json")
            checked = compare()
            self.assertEqual(checked.returncode, 0)
            self.assertEqual(json.loads(checked.stdout)["runs"][0]["source"], "historical")
            report = w.r/review.REPORTS["ms-prune"]
            original = report.read_bytes()
            replace(report, "Transfer evidence", "Altered title")
            self.assertIn("Historical reports changed", w.call("inventory", "--strict", "--json", fail=True))
            corrupt = compare()
            self.assertEqual(corrupt.returncode, 1)
            self.assertFalse(json.loads(corrupt.stdout)["runs"][0]["active_card_count"])
            report.write_bytes(original)
            w.call("review-finish", fail=True)
            with self.assertRaisesRegex(ValueError, "Historical"):
                review.close(w.d, plan, True)
            if version:
                # A changed fenced line is detectable under 0.22, even with live Status.
                replace(w.r/review.REPORTS["ms-prune"], "Status:** proposed", "Status:** rejected")
                w.call("review-status", fail=True)
            else:
                self.assertIn("fenced", " ".join(result["limitations"]))
                history = w.r/"history"/"round_20260101_120000_reviewed"
                history.mkdir(parents=True)
                for name in review.REPORTS.values():
                    if (w.r/name).exists():
                        (w.r/name).rename(history/name)
                w.inputs[0].write_text("Later revision", encoding="utf-8")
                archived = w.call("review-status")
                self.assertTrue(archived["historical_only"] and archived["archived"])
                self.assertEqual(archived["changed_or_missing_sources"], ["F1"])
                fx.save(w.d/"inbox"/"W3-0001.json", {"gate":"changed"})
                w.call("review-finish", "--check", fail=True)
