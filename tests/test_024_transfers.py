"""Use disposable coordinated reviews and actual log/revision validators."""
from pathlib import Path
import tempfile
import unittest

import test_023_close023 as close
import test_023_experiment as experiment
import test_deep_review as deep
import test_regression as reg
import ms_revision as revision
import ms_transfers as transfers


class Evidence(unittest.TestCase):
    def fixture(self, cls):
        case = cls()
        case.setUp()
        self.addCleanup(case.doCleanups)
        return case

    def test_css_opacity_requires_a_complete_value(self):
        for value in (".0", "00", "0.00%", "00.0 !important", "0e1", "+0", "0/**/"):
            self.assertNotIn("Maybe",transfers.evidence_text(f'<i style="color:red; opacity: {value};">Maybe</i>'))
        for value in ("0.99", "0.01", "0.5 !important", ".02", "1", "3%", "0.002e2"):
            self.assertIn("Maybe",transfers.evidence_text(f'<i style="opacity:{value}">Maybe</i>'))

    def test_same_paragraph_visibility(self):
        row = dict(ids=["F1.3-3"], protected=True, claim_anchor="The estimate increased.",
                   qualifier="The effect was uncertain.")
        for wrapper in ("<span hidden>{}</span>", "<del>{}</del>", "~~{}~~", "~{}~",
                        '<span style="display: none">{}</span>', '<b aria-hidden="true">{}</b>',
                        '<span hidden><span>Note</span>\n{}</span>'):
            with self.subTest(wrapper=wrapper):
                para = row["claim_anchor"]+" "+wrapper.format(row["qualifier"])
                with self.assertRaisesRegex(ValueError, "unqualified"):
                    transfers.check_unchanged_protection([row], para)
        for wrapper in ("**{}**", "<em>{}</em>", "[{}](notes.md)"):
            transfers.check_unchanged_protection([row], row["claim_anchor"]+" "+wrapper.format(row["qualifier"]))
        with self.assertRaisesRegex(ValueError, "absent"):
            transfers.check_unchanged_protection([row], row["qualifier"])

    def test_same_physical_line_in_two_headings_and_overlapping_sets(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"paper.md"
            path.write_text("# Parent\n\nA separate sentence.\n\n## Child\n\nA shared line.\n", encoding="utf-8")
            plan = dict(sources=[dict(id="F1", role="main", path=str(path))],
                        blocks={"F3.3-3":dict(tier="archive")})
            row = dict(destination="F1", ids=["F3.3-3"], protected=False, to="main")
            for other in ([], ["A separate sentence."]):
                used = {}
                def check(key, heading, anchors):
                    return transfers.verify(plan, dict(row, card=key, heading=heading),
                                            dict(source_action="restored", meaning="Compared source.",
                                                 anchors=anchors), {path:""}, used=used)
                check("CUT-01", "# Parent", ["A shared line."]+other)
                with self.assertRaisesRegex(ValueError, "already used"):
                    check("CUT-02", "## Child", ["A shared line."])

    def test_protected_unchanged_archive(self):
        w = self.fixture(deep.Workflow)
        main = w.inputs[0]
        main.write_text(main.read_text(encoding="utf-8").replace("A → B.", "A → B. The estimate increased."),
                        encoding="utf-8")
        w.plan(20)
        for row in w.rows:
            row.update(to=w.p["blocks"][row["ids"][0]]["tier"])
            row.pop("card")
        w.before_wave(9)
        w.publish(True)
        w.call("review-finish")
        self.assertIn("unqualified", w.call("archive-round", "--label", "converged", "--json", fail=True))
        w.call("archive-round", "--label", "reviewed", "--json")

    def test_original_challenge_survives_supplement_only_edit(self):
        class Held(deep.Workflow):
            def matrix(self):
                super().matrix()
                path = self.d/"claims.json"
                matrix = deep.review.read(path)
                matrix["claims"]["C2"]["risk"] = "consequential"
                deep.save(path, matrix)

            def worker(self, job):
                result = super().worker(job)
                check = result.get("checks", {}).get("challenge:C2")
                if check:
                    check.update(verdict="hold", reason="Matching disputed.", result="No records.")
                return result

        w, t = self.fixture(Held), self.fixture(reg.Comparison)
        main = w.inputs[0]
        claim = "The comparison used matched controls."
        lines = main.read_text(encoding="utf-8").splitlines()
        lines[4] = claim+" A → B."
        main.write_text("\n".join(lines)+"\n", encoding="utf-8")
        w.plan(20)
        for row in w.rows:
            row.update(protected=False, to=w.p["blocks"][row["ids"][0]]["tier"])
            row.pop("card")
        w.rows[1]["claim"] = claim
        w.before_wave(9)
        w.publish(True)
        self.assertIn("challenge:C2", w.call("review-finish")["unresolved"])
        t.run_dir, t.root, t.main, t.supp = w.r, w.r/"regression", *w.inputs[:2]
        t.backup = w.r/"backups"/"comparison"
        t.call("snapshot", "--out", t.backup, "--files", *w.inputs, "--json")
        t.args = ["--before", t.backup, "--draft", t.main, "--supp", t.supp, "--editor", "editor",
                  "--workers", 8, "--thesis", "incumbent", "--authority", "author", "--approval", "Approved."]
        t.plan()
        t.call("position-check")
        t.supp.write_bytes(t.supp.read_bytes()+b"\nSome background.\n")
        decision = close.Release().decide(t)
        self.assertEqual(t.locked["evidence"]["holds"]["C2"]["blocks"], ["F1.5-5"])
        self.assertIn("C2", t.call("regression-finish", fail=True))
        item = dict(status="removed", reason="Checked matching.", search="Every occurrence.", approval="Author.")
        decision["holds"] = {"C2":item}
        reg.write(t.decision, decision)
        self.assertIn("visible", t.call("regression-finish", fail=True))
        item.update(status="supported", file="F1", quote=claim, evidence="Matching log, table A.")
        reg.write(t.decision, decision)
        self.assertEqual(t.call("regression-finish")["state"], "pass")
        self.assertEqual(t.call("regression-check")["state"], "pass")

    def test_log_and_draft_require_the_same_comparison(self):
        for source, changed in (("P > 0.05.", "P < 0.05."), ("Dose 5 mg.", "Dose 5 g."),
                                ("Dose 5 mg.", "Dose 5 mg/kg."), ("Rate 5‰.", "Rate 5."),
                                ("Recovery 8 of 10.", "Recovery 10 of 8."),
                                ("Recovery 8/10.", "Recovery 8–10."), ("Mean 5.", "Median 5."),
                                ("5 < x.", "5 > x."), ("Gain −1.2.", "Gain +1.2.")):
            with self.subTest(source=source, changed=changed):
                def assess(value, finding):
                    row = dict(finding=finding, verified=True, quantities=[experiment.quantity(value, source)])
                    return reg.rg.experiment_quantities("<!-- result X CONFIRMED -->\n"+source, {"X":row})
                with self.assertRaises(ValueError):
                    assess(changed, changed)
                with self.assertRaises(ValueError):
                    assess(source, changed)
                item = assess(source, source)["X"][0]
                evidence = dict(approval_version=1, numeric={"X.1":item}, protected={}, retired=[])
                for visual in (False, True):
                    def check(quote, status="preserved"):
                        row = dict(file="F1", quote=quote, meaning="Same", location="Results", status=status,
                                   evidence="Test report", visual_check="Read the axis.", approval="Author.")
                        return revision.audit(dict(numeric={"X.1":row}), evidence, False,
                                              {"F1":True if visual else quote})
                    self.assertFalse(check(source))
                    with self.assertRaises(ValueError):
                        check(changed)
                    self.assertFalse(check(changed, "corrected"))

    def test_fragment_does_not_hide_unit_or_operator(self):
        for source, changed, quote in (("P > 0.05.", "P < 0.05.", "0.05"),
                                       ("Dose 5 mg.", "Dose 5 g.", "5"),
                                       ("Dose 5 mg.", "~~Dose 5 mg.~~", "5")):
            item = experiment.quantity(quote, source)
            evidence = dict(approval_version=1, numeric={"X.1":item}, protected={}, retired=[])
            row = dict(file="F1", quote=quote, meaning="Same", location="Results", status="preserved",
                       evidence="Test report")
            with self.assertRaises(ValueError):
                revision.audit(dict(numeric={"X.1":row}), evidence, False, {"F1":changed})

    def test_compatible_alternate_ratio_typography(self):
        item = experiment.quantity("8 out of 10", "Recovery 8 of 10.")
        evidence = dict(approval_version=1, numeric={"X.1":item}, protected={}, retired=[])
        row = dict(file="F1", quote="8/10", meaning="Same", location="Results", status="preserved",
                   evidence="Test report")
        self.assertFalse(revision.audit(dict(numeric={"X.1":row}), evidence, False, {"F1":"Recovery 8/10."}))

    def test_retired_statement_needs_explicit_corrective_context(self):
        phrase = "The treatment improved survival."
        limit = "The repeat analysis refuted this claim."
        evidence = dict(approval_version=1, numeric={}, retired=["C1"], protected={},
                        retired_statements={"C1":phrase})
        row = dict(status="removed", reason="Review", search="All mentions", approval="Author.")
        def verify(body):
            return revision.audit(dict(retirements={"C1":row}), evidence, False, {"F1":body})
        with self.assertRaisesRegex(ValueError, "still visible"):
            verify(phrase)
        row.update(status="context", qualifier=limit, evidence="Repeat results", quote=phrase, file="F1")
        for body in (phrase, phrase+"\n\n"+limit, phrase+" "+limit+"\n\n"+phrase):
            with self.assertRaisesRegex(ValueError, "qualify"):
                verify(body)
        self.assertFalse(verify(phrase+" "+limit))

    def test_inherited_and_unmapped_holds(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"paper.md"
            path.write_text("A secondary finding.", encoding="utf-8")
            review = dict(blocks={"F1.1-1":dict(tier="main"), "F2.1-1":dict(tier="archive")},
                          sources=[dict(id="F1",path=str(path))])
            claims = {"C1":dict(statement="Failed premise.", blocks=["F2.1-1"]),
                      "C2":dict(statement="A secondary finding.", blocks=["F1.1-1"], depends=["C1"])}
            approved = dict(unresolved=["challenge:C1"], dropped=[], unresolved_objections={
                "objection:W8-0001:1":dict(claims=[], reason="Check the design.")})
            holds = revision.initial_holds(review, claims, approved, [])
            self.assertEqual(set(holds), {"C2", "objection:W8-0001:1"})
            self.assertIn("depends on C1", holds["C2"]["reasons"])

    def test_ratio_numerator_cannot_borrow_a_new_denominator(self):
        evidence = dict(approval_version=1, numeric={"X.1":experiment.quantity("8","8 of 10")},
                        protected={}, retired=[])
        row = dict(file="F1", quote="8", meaning="Same", location="Results", status="preserved",
                   evidence="Test report")
        with self.assertRaises(ValueError):
            revision.audit(dict(numeric={"X.1":row}), evidence, False, {"F1":"8 of 17."})
        self.assertFalse(revision.audit(dict(numeric={"X.1":row}), evidence, False, {"F1":"8/10."}))
