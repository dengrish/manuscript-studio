"""Section and measurement evidence checks using temporary comparison inputs."""
from pathlib import Path
import tempfile
import unittest

import test_regression as reg
import ms_revision as revision


class Quotations(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.files = []

    def add(self, name, old, current, role="main"):
        a, b = self.root/("old-"+name), self.root/name
        a.write_text(old, encoding="utf-8")
        b.write_text(current, encoding="utf-8")
        self.files.append(dict(role=role, id="F"+str(len(self.files)+1), old=str(a), path=str(b)))
        return b

    def audit(self, evidence, **row):
        data = dict(location="Results", meaning="Measured comparison", status="corrected",
                    approval="Author verified correction", evidence="Study report")
        data.update(row)
        return revision.audit(dict(numeric={k:data for k in evidence["numeric"]}), evidence,
                              False, revision.visible_sources(self.files))

    def test_numeric_links_citations_anchors_and_soft_wraps(self):
        source = ("The [data][47%] support a change. See Fig. 1 and [2].\n\n"
                  "The [dose][3] and [4](dose.md) are measured.\n\n"
                  "95% CI\n[5, 6].\n\nThe rate was [7%][report].\n\n"
                  "[47%]: results.tsv\n[3]: dose.md\n[report]: results.md\n\n"
                  "## References\n\n2. Reference 9.\n")
        self.add("paper.md", source, source)
        for quote in ("47%", "1", "2", "[2]", "3", "9", "7"):
            with self.subTest(quote=quote), self.assertRaises(ValueError):
                self.audit(dict(numeric={"C1.1":dict(value=quote)}, protected={}, retired=[]),
                           status="preserved", file="F1", quote=quote)
        for quote, value in [("4","4"), ("[5, 6]","5"), ("rate was 7%", "7%")]:
            with self.subTest(quote=quote):
                self.assertEqual(self.audit(dict(numeric={"C1.1":dict(value=value)}, protected={}, retired=[]),
                                            status="preserved", file="F1", quote=quote), [])

    def test_automatic_corrections_bind_each_revised_file(self):
        self.add("paper.md", "Heart rate P < 0.05.", "Heart rate P > 0.05.")
        self.add("supp.md", "Pressure P > 0.05.", "Pressure P < 0.05.", "supplement")
        evidence = revision.material(dict(files=self.files), {}, [])
        self.assertTrue(evidence["numeric"])
        self.assertEqual({q["file"] for x in evidence["numeric_operands"].values()
                          for q in x["after_sources"]}, {"F1","F2"})
        quotes = [dict(file="F1", quote="Heart rate P > 0.05."), dict(file="F2", quote="Pressure P < 0.05.")]
        for partial in (quotes[:1],quotes[1:]):
            with self.assertRaises(ValueError):
                self.audit(evidence, quotes=partial)
        self.assertEqual(self.audit(evidence, quotes=quotes), [])

    def test_unchanged_clause_cannot_back_revised_comparison(self):
        self.add("paper.md", "Heart rate P > 0.05. Pressure P < 0.05.",
                 "Heart rate P > 0.05. Pressure P > 0.05.")
        evidence = revision.material(dict(files=self.files), {}, [])
        self.assertTrue(evidence["numeric"])
        for invalid in [dict(quote="Heart rate P > 0.05."), dict(quote="P > 0.05"),
                        dict(quote="P > 0.05", occurrence=1), dict(quote="P > 0.05", occurrence=True)]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.audit(evidence, file="F1", **invalid)
        self.assertEqual(self.audit(evidence, file="F1", quote="Pressure P > 0.05."), [])
        self.assertEqual(self.audit(evidence, file="F1", quote="P > 0.05", occurrence=2), [])

    def test_withdrawal_of_measurement_distinct_from_closing_live_alert(self):
        self.add("paper.md", "A got 31%, B got 24%.", "A got 24%, B got 31%.")
        evidence = revision.material(dict(files=self.files), {}, [])
        self.assertTrue(evidence["numeric"])
        with self.assertRaises(ValueError):
            self.audit(evidence, status="withdrawn")
        with self.assertRaises(ValueError):
            self.audit(evidence, status="withdrawn", file="F1", quote="A got 24%")
        self.assertEqual(self.audit(evidence, status="withdrawn", file="F1", quote="A got 24%, B got 31%."), [])
        old = dict(numeric={"C1.1":dict(value="44%")}, protected={}, retired=[])
        self.assertEqual(self.audit(old, status="withdrawn"), [])

    def test_protected_claim_and_rewrapped_section_conflict(self):
        claim = "The estimate increased."
        protected = [dict(protected=True, ids=["C1"], claim_anchor=claim, qualifier="The effect was uncertain.")]
        phrase = "Independent reviewers did not adjudicate any deaths."
        layout = ("## Results\n\nWe analysed the full cohort.{}\n\n"
                  "## Methods\n\nWe independently read the trial charts.{}\n")
        before = layout.format("\n\n"+phrase,"")
        after = layout.format("","\n\n"+phrase.replace("not ", "not\n"))
        self.add("paper.md", before, after+"\nThe **estimate** increased.\n")
        self.add("notes.md", "Private", "Private", "companion")
        evidence = revision.material(dict(files=self.files), dict(protected=protected), [])
        self.assertEqual(evidence["protected"], {"C1":"unqualified"})
        sides = {side:revision.inventory(self.files,key) for side,key in zip(revision.SIDES,("old","path"))}
        self.assertNotIn("F2", sides["current"])
        self.assertTrue(any(g.get("conflict") for g in revision.counterparts(sides, [])))

    def test_code_listing_gets_a_comparison_locator(self):
        body = "## Algorithm 1\n\n```python\nreturn max(x)\n```\n"
        self.add("paper.md", body, body.replace("max", "min"))
        self.assertTrue(revision.inventory(self.files, "path"))

    def test_only_verified_markdown_can_supply_a_template_value(self):
        template = "## Results\n\nThe study included {{rows.0.n}} people at {{rate:.2f}}.\n"
        old = template.replace("{{rows.0.n}}","132").replace("{{rate:.2f}}","0.20")
        new = old.replace("132", "137")
        self.add("paper.template.md", template, template)
        ledger = '{"rows":[{"n":132}],"rate":0.2}'
        self.add("numbers.json", ledger, ledger.replace("132","137"), "companion")
        output = self.add("paper.md", old, new, "companion")
        self.add("private.md", "Private 137.", "Private 137.", "companion")
        evidence = revision.material(dict(files=self.files), dict(quantities={"EXP-1":[dict(value="137")]}), [])
        self.assertEqual(set(revision.visible_sources(self.files)), {"F1", "F3"})
        for tag in ("F1","F3"):
            self.assertEqual(self.audit(evidence, file=tag, quote="137 people", status="preserved"), [])
        for tag in ("F2","F4"):
            with self.assertRaises(ValueError):
                self.audit(evidence, file=tag, quote="137", status="preserved")
        output.write_text(old, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "stale Markdown render"):
            revision.visible_sources(self.files)
        self.assertEqual(revision.render_map(self.files, "old"), {"F1":"F3"})

    def test_literal_and_numeric_spelling_need_same_occurrence(self):
        body = "The [archive][1e-3] gives 1 × 10⁻³.\n\n[1e-3]: results.tsv"
        self.assertFalse(revision._numeric_quotation(body, "1e-3"))
        self.assertTrue(revision._numeric_quotation(body, "1 × 10⁻³"))
        self.assertTrue(revision._numeric_quotation("$$\nP <\n0.05\n$$", "P < 0.05"))

    def test_logged_measurement_cannot_be_declared_absent_while_present(self):
        self.add("paper.md","Study.","The study included **137** people.")
        item = dict(value="137", experiment="X", source_quote="The study included 137 people.")
        evidence = revision.material(dict(files=self.files), dict(quantities={"X":[item]}), [])
        with self.assertRaisesRegex(ValueError, "still visible"):
            self.audit(evidence, status="withdrawn")
        self.assertFalse(self.audit(evidence, file="F1", status="preserved", quote="137 people"))
        evidence["numeric"]["X.1"]["source_quote"] = "37 people"
        self.assertFalse(self.audit(evidence, status="withdrawn"))

    def test_repeated_numeric_token_cannot_double_as_two_values(self):
        self.add("paper.md", "Study.", "At 5 visits we recorded 5 responses.")
        evidence = dict(numeric={"C1.1":dict(value="5 of 5")}, protected={}, retired=[])
        one = dict(file="F1", quote="5", occurrence=1)
        two = dict(file="F1", quote="5", occurrence=2)
        with self.assertRaises(ValueError):
            self.audit(evidence, status="preserved", quotes=[one,one])
        self.assertFalse(self.audit(evidence, status="preserved", quotes=[one,two]))

    def test_automatic_template_comparison_requires_its_full_operand(self):
        self.add("paper.md", "P < {{bound}}.", "P > {{bound}}.")
        evidence = revision.material(dict(files=self.files), {}, [])
        self.assertTrue(evidence["numeric"])
        with self.assertRaises(ValueError):
            self.audit(evidence, file="F1", quote="{{bound}}")
        self.assertFalse(self.audit(evidence, file="F1", quote="P > {{bound}}"))

    def test_cli_withdrawal_must_address_surviving_swap(self):
        c = reg.Comparison()
        c.setUp()
        self.addCleanup(c.doCleanups)
        c.old += "\nGroup A got 31%, B got 24%.\n"
        c.main.write_text(c.old, encoding="utf-8")
        backup = c.home/"swap"
        c.call("snapshot","--files",c.main,c.supp,c.fig,"--out",backup,"--json")
        c.plan("--before",backup)
        c.old = c.old.replace("31%, B got 24%","24%, B got 31%")
        c.start()
        c.lock()
        data = c.decide()
        row = dict(status="withdrawn", approval="Author", meaning="Groups redefined",
                   location="Results", evidence="The measured rates changed.")
        data["numeric"] = {"change-1":row}
        reg.write(c.decision, data)
        self.assertIn("revised comparison", c.call("regression-finish", fail=True))
        row.update(status="corrected", file="F1", quote="A got 24%, B got 31%")
        reg.write(c.decision, data)
        self.assertEqual(c.call("regression-finish")["state"], "pass")
        self.assertEqual(c.call("regression-check")["state"], "pass")


if __name__ == "__main__":
    unittest.main()
