"""Numerical audit, comparison evidence and conflicting routing controls."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

import test_regression as regression
import ms_manuscript as article
import ms_revision as revision


class NumericSafety(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name).resolve()
        self.draft = d / "paper.md"
        self.supp = d / "supplement.md"
        self.numbers = d / "numbers.json"
        self.shelf = d / "SHELVED_RESULTS.md"
        self.snap = d / "snapshot"
        self.draft.write_text("## Results\n\nFindings [1].\n\n## References\n\n1. Source.\n", encoding="utf-8")
        self.supp.write_text("### Methods\n\n*P* < 0.05.\n", encoding="utf-8")
        self.numbers.write_text('{"n":3,"other":2}', encoding="utf-8")
        self.shelf.write_text("", encoding="utf-8")

    def cli(self, expected, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = regression.cli.main([*map(str, args), "--json"])
        self.assertEqual(code, expected, out.getvalue() + err.getvalue())
        return json.loads(out.getvalue())

    def backup(self, bindings=True):
        self.cli(0, "snapshot", "--files", self.draft, self.supp, self.shelf,
                 *([self.numbers] if bindings else []), "--out", self.snap)

    def verify(self, code, mode="--strict-format"):
        return self.cli(code, "audit-diff", "--before", self.snap, "--draft", self.draft,
                        "--supp", self.supp, "--numbers", self.numbers, mode)

    def test_independent_markdown_scans_with_shared_inventory(self):
        self.backup()
        self.verify(0)
        self.supp.write_text("### Methods\n\n$P$ > **0.05**.\n", encoding="utf-8")
        res = self.verify(1, "--strict-no-numeric-change")
        self.assertIn("relation p 0.05", res["numeric_diff"]["meaning_checks"][0])
        self.assertFalse(article.meaning_changes(["P < 0.05", ""], ["", "*P* < 0.05"]))
        self.assertFalse(article.meaning_changes(["", "## References\nP < 0.05"], ["", ""]))

    def test_emphasis_swaps_signs_and_controls(self):
        for label in ("*P*", "$P$", "_P_", "__P__", "**P**"):
            self.assertTrue(article.meaning_changes(label + " <\n 0.05", label + " > 0.05"))
        self.assertTrue(article.meaning_changes("**A** got 24%, **B** got 31%.",
                                                "**A** got 31%, **B** got 24%."))
        self.assertFalse(article.meaning_changes("**A** got 24%, **B** got 31%.",
                                                 "B got 31%, **A** got 24%."))
        for signed in ("− 3", "−3", "−**3**", "− **3**", "−$3$", "−_3_"):
            self.assertEqual(article._extract_numeric_tokens("Gain was " + signed), {"-3": 1})
        self.assertEqual(article._extract_numeric_tokens("- 3"), {"3": 1})
        self.assertEqual(article._extract_numeric_tokens("$3*4$"), {"3": 1, "4": 1})
        self.assertEqual(article._extract_numeric_tokens("2.5 × 10^{−3}"), {"2.5e-3": 1})

    def test_strict_format_versus_ordinary_shelving(self):
        self.supp.write_text("### Methods\n\nThere were 710 patients in {{n}} regions.\n", encoding="utf-8")
        self.backup()
        self.supp.write_text("### Methods\n\nThere were 710 patients in {{n}} of {{n}} regions.\n", encoding="utf-8")
        self.assertEqual(self.verify(1)["template_placeholder_diff"]["added"], {"{{n}}": 1})
        self.supp.write_text("### Methods\n\nDescription.\n", encoding="utf-8")
        self.shelf.write_text("There were 710 patients in {{n}} regions.\n", encoding="utf-8")
        strict = self.verify(1)
        self.assertIn("710", strict["numeric_diff"]["moved_to_shelved_tokens"])
        self.assertIn("{{n}}", strict["template_placeholder_diff"]["moved_to_shelved"])
        self.verify(0, "--strict-no-numeric-change")

    def test_binding_resolution_and_order(self):
        body = "### Methods\n\n{{n}} and {{rows.0.x:.2f}} on days 71 and 94."
        self.supp.write_text(body, encoding="utf-8")
        self.numbers.write_text('{"n":3,"rows":[{"x":0.1}]}', encoding="utf-8")
        self.backup()
        self.numbers.write_text('{"rows":[{"x":0.1}],"unused":8,"n":3}', encoding="utf-8")
        self.verify(0)
        self.supp.write_text(body.replace("71 and 94", "94 and 71"), encoding="utf-8")
        self.verify(1)
        self.supp.write_text(body.replace("{{n}} and {{rows.0.x:.2f}}", "{{rows.0.x:.2f}} and {{n}}"), encoding="utf-8")
        self.verify(1)
        self.supp.write_text(body, encoding="utf-8")
        self.numbers.write_text('{"rows":[{"x":0.1000000000000000001}],"n":5}', encoding="utf-8")
        self.assertEqual(self.verify(1)["changed_bindings"], ["{{n}}", "{{rows.0.x:.2f}}"])

    def test_unsnapshotted_binding_warning(self):
        self.supp.write_text("### Methods\n\n{{n}}.", encoding="utf-8")
        self.backup(bindings=False)
        warnings = self.verify(0)["preflight"]["HARD_INVARIANTS"]["warnings"]
        self.assertTrue(any("Untracked template bindings" in s for s in warnings))

    def test_reference_content_in_standalone_and_embedded_bibliographies(self):
        refs = self.draft.with_name("references.md")
        self.draft.write_text("## Results\n\nFindings [1].", encoding="utf-8")
        refs.write_text("## References ##\n\n1. Source 1995.\n", encoding="utf-8")
        self.cli(0, "snapshot", "--files", self.draft, refs, "--out", self.snap)
        def verify(code):
            return self.cli(code, "audit-diff", "--before", self.snap, "--draft", self.draft,
                            "--refs", refs, "--strict-format")
        refs.write_text("# References\n\n1. Source 1995.\n", encoding="utf-8")
        verify(0)
        refs.write_text("# References\n\n1. Source 1997.\n", encoding="utf-8")
        self.assertIn("reference content", str(verify(1)["new_blockers"]))
        refs.write_text("# References\n\n1. Other author 1995.\n", encoding="utf-8")
        self.assertIn("reference content", str(verify(1)["new_blockers"]))

    def test_embedded_references_and_interleaved_tokens(self):
        self.supp.write_text("### Methods\n\n{{n}} then 31.", encoding="utf-8")
        self.backup()
        draft = self.draft.read_text(encoding="utf-8")
        self.draft.write_text(draft.replace("Source.", "Edited source."), encoding="utf-8")
        self.assertIn("embedded reference content", str(self.verify(1)["new_blockers"]))
        self.draft.write_text(draft, encoding="utf-8")
        self.supp.write_text("### Methods\n\n31 then {{n}}.", encoding="utf-8")
        self.assertIn("template order", str(self.verify(1)["new_blockers"]))

    def test_numeric_excerpt_is_a_complete_signed_token(self):
        entry = dict(file="F1", quote="12", evidence="Source", meaning="Count", location="Results",
                     status="preserved")
        evidence = dict(numeric={"C1.1":dict(value="12")}, protected={}, retired=[])
        def check(source):
            return revision.audit(dict(numeric={"C1.1":entry}), evidence, False, {"F1":source})
        self.assertEqual(check("**12** participants"), [])
        for bad in ("112 participants", "12.5 participants", "−12 participants", "− **12**",
                    "12,000", "12%", "12e-6", "GSE12", "[reference](12.png)"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check(bad)

    def test_bare_mantissa_and_bare_count_are_not_complete_values(self):
        def check(value, quote, source):
            entry = dict(file="F1", quote=quote, evidence="Source", meaning="Count",
                         location="Results", status="preserved")
            evidence = dict(numeric={"C1.1":dict(value=value)}, protected={}, retired=[])
            return revision.audit(dict(numeric={"C1.1":entry}), evidence, False, {"F1":source})
        for expr, expected, fragment in (
            ("12 × 10^{−3}", "12e-3", "12"), ("12 x 10^-3", "12e-3", "12"),
            ("12 × 10⁻³", "12e-3", "12"), (r"$12 \times 10^{-3}$", "12e-3", "12"),
            ("12 × 10⁻³", "12e-3", "10⁻³"), ("10^12", "1e12", "12"),
            ("10⁻³", "1e-3", "10"), ("12 %", "12%", "12"), ("12\u202f%", "12%", "12"),
            (r"$12\,\%$", "12%", "12"), ("12 × 10⁻³ %", "12e-3%", "12 × 10⁻³"),
        ):
            with self.subTest(expr=expr, fragment=fragment):
                source = expr + " participants"
                self.assertEqual(check(expected, expr, source), [])
                with self.assertRaises(ValueError):
                    check(fragment, fragment, source)
                with self.assertRaises(ValueError):
                    check("12", expr, source)

    def test_regression_swap_reconciliation_across_quotations(self):
        c = regression.Comparison()
        c.setUp()
        self.addCleanup(c.doCleanups)
        c.old += "\nGroup **A** got 31%, **B** got 24%.\n"
        c.main.write_text(c.old, encoding="utf-8")
        backup = c.home/"snap"
        c.call("snapshot","--files",c.main,c.supp,c.fig,"--out",backup,"--json")
        c.plan("--before",backup)
        c.old = c.old.replace("31%, **B** got 24%","24%, **B** got 31%")
        c.start()
        c.lock()
        data = c.decide()
        self.assertIn("swap",c.locked["evidence"]["numeric"]["change-1"])
        row = dict(status="preserved", meaning="Different patient groups", location="Results",
                   evidence="Source readback", false_positive="These labels refer to separate cohorts.")
        for quote in ("The rate was 3 in 20.", "**A** got 24%"):
            data["numeric"] = {"change-1":dict(row, file="F1", quote=quote)}
            regression.write(c.decision, data)
            self.assertIn("revised comparison", c.call("regression-finish",fail=True))
        row["quotes"] = [dict(file="F1", quote=s) for s in ("**A** got 24%", "**B** got 31%")]
        data["numeric"] = {"change-1":row}
        regression.write(c.decision, data)
        self.assertEqual(c.call("regression-finish")["state"], "pass")
        self.assertEqual(c.call("regression-check")["state"], "pass")

    def test_comparator_unit_and_statistic_operands(self):
        for initial, revised in (("P < 0.05", "P > 0.05"), ("mean 8", "median 8"), ("16 mg","16 kg")):
            old = self.supp.with_name("old.md")
            old.write_text("### Methods\n\n"+initial, encoding="utf-8")
            self.supp.write_text("### Methods\n\n"+revised, encoding="utf-8")
            files = [dict(old=str(p), path=str(q), id=i, role=r) for p,q,i,r in (
                     (self.draft, self.draft, "F1", "main"), (old,self.supp,"F2","supplement"))]
            evidence = revision.material(dict(files=files), {}, [])
            row = dict(status="corrected", file="F2", quote=revised, approval="Source correction",
                       evidence="Evidence", meaning="Corrected", location="Methods")
            def check():
                return revision.audit(dict(numeric={"change-1":row}), evidence, False,
                                      {"F2":initial+" and "+revised})
            self.assertFalse(check())
            row["quote"] = initial
            with self.assertRaises(ValueError):
                check()
            row.update(status="preserved", quote=revised)
            with self.assertRaises(ValueError):
                check()

    def test_competing_headings_keep_components_together(self):
        left = {"p":{("line","xx"),("heading","A")}, "q":{("line","yy"),("heading","B")}}
        right = {"r":{("line","yy"),("heading","A")}, "s":{("line","xx"),("heading","B")}}
        sides = dict(previous=left,current=right)
        self.assertEqual(revision.counterparts(sides, []),
                         [dict(previous=["p","q"], current=["r","s"], unmatched=True, conflict=True)])
        manual = dict(previous=["p"], current=["r"], reason="Confirmed heading match.")
        self.assertEqual(revision.counterparts(sides, [manual]),
                         [manual, dict(previous=["q"], current=["s"])])


if __name__ == "__main__":
    unittest.main()
