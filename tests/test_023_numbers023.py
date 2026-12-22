"""Quantity fidelity across markup, reflow, reassignment and bound values."""
from itertools import permutations
import unittest

import test_fix_numeric as fixture
import ms_manuscript as article


class QuantityProjection(unittest.TestCase):
    def test_numeric_links_are_visible_but_destinations_and_citations_are_not(self):
        for source in (
            "Data [17](a9.tsv), see [8].",
            "Data [17][9], see [8].\n\n[9]: a9.tsv",
            "Data [17](\n<https://ex.org/a/9>\n).",
            "Data [17][], see [8].\n\n[17]: a9.tsv",
            "Data [17], see [8].\n\n[17]: a9.tsv",
            "Data 17 [data][9], see [8].\n\n[9]: a9.tsv",
        ):
            with self.subTest(source=source):
                self.assertEqual(article._extract_numeric_tokens(source), {"17":1})

    def test_reflow_stops_at_breaks_bullets_and_table_rows(self):
        for source, value in (
            ("Observed −\n3.5 mg", "-3.5"), ("Observed −  \n3.5 mg", "3.5"),
            ("Rate 34\n%.", "34%"), ("Rate 34\\\n%.", "34"),
            ("Rate 34\n\n%.", "34"), ("| 34 |\n| % |", "34"),
            ("Group\n- 3", "3"), ("Group\n- −3", "-3"), ("$- 3$", "-3"),
            ("Dose − **3**", "-3"), ("2⁻³", "2^-3"), ("2 ^ {− 3}", "2^-3"),
            (r"$2.5 \times 10^{- 4}\,\%$", "2.5e-4%"), ("2.5 × 10⁻⁴%", "2.5e-4%"),
        ):
            with self.subTest(source=source):
                self.assertEqual(article._extract_numeric_tokens(source), {value:1})

    def test_normalization_and_benign_rewrites(self):
        for old, new in (
            ("*P* ≤ 1E-5", r"$P \leq 1 \times 10^{-5}$"),
            ("P ≥ .05", "P >= 0.05"),
            ("5 µg / mL", "5 μg per ml"),
            ("95% CI [2, 8]", "95% CI\n[2, 8]"),
            ("A (P > .05), B (P < .05).", "B (P < .05), A (P > .05)."),
            ("A scored 17%, B scored 32%, C scored 68%.", "B scored 32%. C scored 68%. A scored 17%."),
            ("A = {{a}}, B = {{b}}.", "B = **{{b}}**. A = {{a}}."),
            ("The rate was 24%.", "We observed a rate of 24%."),
        ):
            with self.subTest(old=old):
                self.assertFalse(article.meaning_changes(old, new))
                self.assertEqual(article._extract_numeric_tokens(old), article._extract_numeric_tokens(new))

    def test_all_permutations_preserve_every_changed_operand_location(self):
        def sentence(labels):
            return ", ".join(f"{letter} scored {v}%" for v, letter in enumerate(labels, 21)) + "."
        labels = "ABCDEF"
        for perm in permutations(labels):
            new = sentence(perm)
            alerts = article.meaning_change_records(sentence(labels), new)
            expected = {a.lower() for a,b in zip(labels, perm) if a != b}
            found = set()
            for row in alerts.values():
                for cue, src in zip(row["after"], row["after_sources"]):
                    self.assertEqual(new[src["start"]:src["end"]], f"{cue[1].upper()} scored {cue[-1]}")
                    found.add(cue[1])
            self.assertEqual(found, expected)

    def test_each_changed_clause_keeps_its_document_and_block(self):
        main = "A (P < .05), B (P > .05)."
        supp = "C (P > .05).\n\nD (P < .05)."
        old = [main, supp]
        new = [main.replace("<", ">"), supp.replace(">", "<")]
        changes = article.meaning_change_records(old, new)
        self.assertEqual(len(changes), 1)
        row = next(iter(changes.values()))
        self.assertEqual([(s["doc"], s["block"], s["start"]) for s in row["after_sources"]],
                         [(0, 0, 3), (1, 0, 3)])
        for old, new in (
            ("A (P < .05), B (P > .05).", "A (P > .05), B (P < .05)."),
            ("P < .05 for A, P > .05 for B.", "P > .05 for A, P < .05 for B."),
            ("A: 5 mg/kg/day, B: 5 mg/L", "A: 5 mg/L, B: 5 mg/kg/day"),
            ("A: P < 1E-5", "A: P > 1e-5"),
            ("A: P < {{n}}", "A: P {{n}}"),
            ("A: P < .05", "A: P .05"),
            ("$$\n< 5\n$$", "$$\n> 5\n$$"),
            ("## Left\nP < .05\n## Right\nP > .05", "## Left\nP > .05\n## Right\nP < .05"),
            ("| A | 17% |\n| B | 12% |", "| B | 17% |\n| A | 12% |"),
            ("A = {{a}} mg/L", "A = {{a}} mg/mL"),
            ("A = {{a}} mg/kg", "A = {{a}}"),
        ):
            with self.subTest(old=old):
                self.assertTrue(article.meaning_changes(old, new))

    def test_template_binding_stops_at_display_boundaries(self):
        source = "{{before}} before $$\nx = {{not_a_key}}\n$$ after {{after:.2f}}"
        self.assertEqual(article._extract_template_placeholders(source), {"{{before}}":1, "{{after:.2f}}":1})
        self.assertEqual(article._extract_template_placeholders("See [value]({{path}})."), {})
        self.assertEqual(article._extract_numeric_tokens("Effect {{x_2:.2f}}."), {})

    def test_missing_ledger_key_adjacent_to_display(self):
        case = fixture.NumericSafety()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.supp.write_text("## Notes\n\n{{n}} before $$\nx = 2\n$$ after {{other}}.\n", encoding="utf-8")
        case.backup()
        for missing in ("n", "other"):
            case.numbers.write_text('{"other":2}' if missing == "n" else '{"n":3}', encoding="utf-8")
            for flag in ("--strict-format", "--strict-no-numeric-change"):
                with self.subTest(missing=missing, flag=flag):
                    case.verify(1, flag)

    def test_table_interval_and_ratio_order(self):
        table = "| Series | 95% CI | Source |\n| --- | --- | --- |\n| Trial | [1, 4] | [3, 5] |"
        self.assertEqual(article._extract_numeric_tokens(table), {"95%":1, "1":1, "4":1})
        self.assertTrue(article.meaning_changes(table, table.replace("[1, 4]", "[4, 1]")))
        self.assertTrue(article.meaning_changes("A 1:10 dilution.", "A 1–10 dilution."))
        self.assertFalse(article.meaning_changes("A 1–10 range.", "A 1-10 range."))
        self.assertFalse(article.meaning_changes("Sources [1, 4].", "Sources [4, 1]."))

    def test_entities_only_affect_rendered_operators(self):
        for source in ("P &lt; 0.05", "P &#60; 0.05", "P &#x3c; 0.05"):
            self.assertEqual(article.numeric_view(source), "P < 0.05")
            self.assertFalse(article.meaning_changes(source, "P < 0.05"))
        self.assertEqual(article._extract_numeric_tokens("Effect &minus; 3%"), {"-3%":1})
        for raw in (chr(96)+"P &lt; 0.05"+chr(96), r"P \&lt; 0.05", "https://example.org/a?x=&gt;1"):
            self.assertEqual(article.numeric_view(raw), raw)
        self.assertFalse(article.meaning_changes("Patients aged &ge;65 years.", "Patients aged ≥65 years."))
        self.assertFalse(article.meaning_changes("A 20%, B 40%.", "B 40%, A 20%."))
        self.assertFalse(article.meaning_changes(r"$5\,\mu\text{g}/\mathrm{mL}$", "5 µg/mL"))
        for old, new in (("Median (IQR) was 5 (1–8).", "Mean (IQR) was 5 (1–8)."),
                         ("Mean±SD 5±2.", "Median±SD 5±2.")):
            self.assertEqual(len(article.meaning_changes(old, new)), 1)

    def test_both_cli_locks_check_values_and_allow_reflow(self):
        for old, new, code in (
            ("P &lt; 0.05.", "P &gt; 0.05.", 1),
            ("P &le; 0.05.", "P ≤ 0.05.", 0),
            ("Effect &minus;0.05.", "Effect 0.05.", 1),
            ("Patients aged ≥65 years.", "Patients aged 65 years.", 1),
            ("All concentrations were <5 mg/mL.", "All concentrations were 5 mg/mL.", 1),
            ("Median (IQR) was 5 (1–8).", "Mean (IQR) was 5 (1–8).", 1),
            (r"Concentration $5\,\mu\text{g}/\mathrm{mL}$.", r"Concentration $5\,\mu\text{g}/\mathrm{L}$.", 1),
            ("A 20%, B 40%.", "B 20%, A 40%.", 1),
            ("Alpha (20%) and beta (40%).", "Beta (20%) and alpha (40%).", 1),
            ("95% CI [2, 8].", "95% CI\n[2, 8].", 0),
            ("95% CI\n[2, 8].", "95% CI\n[4, 6].", 1),
            ("95% CI $[- 0.5, 1.0]$.", "95% CI $[0.5, 1.0]$.", 1),
            ("Dose {{n}} mg/L.", "Dose **{{n}}** mg/L.", 0),
            ("Dose {{n}} mg/L.", "Dose {{n}} mg/mL.", 1),
            ("Effect −{{n}}.", "Effect {{n}}.", 1),
            ("Rate {{n}}%.", "Rate {{n}}.", 1),
            ("P < {{n}}.", "P > {{n}}.", 1),
            ("$$\nP < 0.05\n$$", "$$\nP > 0.05\n$$", 1),
            ("A got 2, B got 3, C got 4.", "B got 2, C got 3, A got 4.", 1),
            ("12 samples from 12 people [data][raw].\n\n[raw]: a.tsv",
             "Samples from people [data][12].\n\n[12]: a.tsv", 1),
        ):
            with self.subTest(old=old):
                case = fixture.NumericSafety()
                case.setUp()
                self.addCleanup(case.doCleanups)
                case.supp.write_text("## Notes\n\n" + old + "\n", encoding="utf-8")
                case.backup()
                case.supp.write_text("## Notes\n\n" + new + "\n", encoding="utf-8")
                for flag in ("--strict-format", "--strict-no-numeric-change"):
                    case.verify(code, flag)


if __name__ == "__main__":
    unittest.main()
