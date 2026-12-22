"""Audit synthetic edits through both CLI locks and exercise the independent guard."""
from itertools import permutations, product
from pathlib import Path
import unittest

import test_fix_numeric as fixture
import ms_manuscript as ms


def changes(old, new):
    return list(ms._format_content_errors(Path("example.md"), old, new))


class Fidelity(unittest.TestCase):
    def pair(self, old, new, numeric=1, formatted=1):
        case = fixture.NumericSafety()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.supp.write_text("## Notes\n\n" + old + "\n", encoding="utf-8")
        case.backup()
        case.supp.write_text("## Notes\n\n" + new + "\n", encoding="utf-8")
        case.verify(numeric, "--strict-no-numeric-change")
        return case.verify(formatted)

    def test_scientific_content_is_not_mechanical_formatting(self):
        for old, new in (
            ("We observed no benefit.", "We observed a benefit."),
            ("This is an association.", "This causes disease."),
            ("See [the analysis](a.md).", "See [the analysis](b.md)."),
            ("See [the analysis][raw].\n\n[raw]: a.md", "See [the analysis][raw].\n\n[raw]: b.md"),
            ("The fitted form is $f'(x)$.", "The fitted form is $f(x)$."),
            ("<!-- Verify consent -->", "<!-- Consent confirmed -->"),
            ("~~~\nx = 2 ** 3\n~~~", "~~~\nx = 2 * 3\n~~~"),
            ("### A\n#### B\n### C\nResult.", "### A\n#### B\n#### C\nResult."),
            ("Fig. 1a is decisive.", "Fig. 1b is decisive."),
            ("### Methods\nNo exclusion.", "### Methods\nExclusion."),
        ):
            with self.subTest(old=old):
                self.pair(old, new, 0)
        data = self.pair("[AUTHOR TO INSERT: consent]", "All participants consented.", 0)
        self.assertIn("author-only", str(data["new_blockers"]))
        self.assertTrue(changes("---\ntitle: Effect\n---", "---\ntitle: Cause\n---"))

    def test_list_nesting_preserves_group_ownership(self):
        for marker in ("-", "*", "1.", "2)", ">"):
            sample = f"{marker} Treated\n  - Increased symptoms\n{marker} Controls\n  - Decreased symptoms"
            self.assertFalse(changes(sample,sample))
            self.assertTrue(changes(sample,sample.replace(f"{marker} Controls",f"  {marker} Controls")))
        self.pair("- Treated\n  - Increased symptoms\n- Controls\n  - Decreased symptoms",
                  "- Treated\n  - Increased symptoms\n  - Controls\n  - Decreased symptoms",0)

    def test_escaped_text_must_not_turn_into_tags(self):
        for raw in ("Result <span hidden>not </span>significant.", "Response <WT> cells."):
            escaped = raw.replace("<","&lt;").replace(">","&gt;")
            self.pair(escaped, raw, 0)
            self.assertTrue(changes(raw, escaped))
        self.pair("P &lt; 0.05.", "P < 0.05.", 0, 0)

    def test_list_continuations_preserve_scope(self):
        base = "- Group A\n\n  Failure observed.\n\n- Group B"
        loose = base.replace("  Failure","Failure")
        self.pair(base,loose,0)
        self.pair(loose,loose.replace("A\n\n","A\n"),0)
        self.assertTrue(changes(base,base.replace("- Group A","-   Group A")))
        self.assertFalse(changes(base,base.replace("Failure observed","Failure\n  observed")))

    def test_list_ownership_survives_nested_blocks(self):
        for block in ("### Safety","**Safety**","<!-- verified -->","| Arm | Dose |\n  |---|---|\n  | A | low |"):
            for br in ("\n","\n\n"):
                sample = "- Group A\n\n  "+block+br+"  Failure observed.\n\n- Group B"
                moved = sample.replace("  Failure","Failure")
                self.assertTrue(changes(sample,moved),(block,br))
                self.assertFalse(changes(sample,sample))
        self.pair("- Group A\n\n  ### Safety\n\n  Failure observed.\n\n- Group B",
                  "- Group A\n\n  ### Safety\n\nFailure observed.\n\n- Group B",0)

    def test_caption_and_literal_shortcuts_keep_list_ownership(self):
        for first in ("- **Table 1 | Treatment group.**", "- **Fig. 1 | Trial.**",
                      "- Group A <!-- checked -->", "-", ">Group A"):
            for block in ("", "  ### Endpoint\n\n"):
                sample = first+"\n\n"+block+"  Failure observed.\n\n- Group B"
                moved = sample.replace("  Failure","Failure")
                self.assertTrue(changes(sample,moved),(first,block))
                self.assertFalse(changes(sample,sample))
        self.pair("- **Table 1 | Treatment group.**\n\n  ### Endpoint\n\n  Failure observed.\n\n- Group B",
                  "- **Table 1 | Treatment group.**\n\n  ### Endpoint\n\nFailure observed.\n\n- Group B",0)
        self.assertFalse(changes("- **Fig. 1 | Group.**\n\nResults.", "**Fig. 1 | Group.**\n\nResults."))

    def test_ordered_citation_targets(self):
        case = fixture.NumericSafety()
        case.setUp()
        self.addCleanup(case.doCleanups)
        doc = ("## Results\n\nSee [1, 2, 3]. This claim uses {}.\n\n"
               "## References\n\n1. A.\n2. B.\n3. C.\n")
        case.draft.write_text(doc.format("[1–3]"), encoding="utf-8")
        case.backup()
        for value in ("[1, 3]", "[1, 3, 2]", "[1, 2, 2, 3]"):
            case.draft.write_text(doc.format(value), encoding="utf-8")
            self.assertIn("ordered citation targets", str(case.verify(1)["new_blockers"]))
        for p in permutations("1234"):
            group = "[" + ", ".join(p) + "]"
            self.assertEqual(bool(changes("See [1, 2, 3, 4]", "See " + group)), p != tuple("1234"))
        self.assertTrue(changes("See [1, 2] and [3].", "See [1] and [2, 3]."))

    def test_numeric_mutations(self):
        for old, new in (
            (r"$P\leq0.05$.", r"$P\geq0.05$."),
            ("We observed − $0.4$.", "We observed $0.4$."),
            ("The fit scaled as x⁻³.", "The fit scaled as x³."),
            ("Compare log₂.", "Compare log₁₀."),
            ("Compare x₂.", "Compare x²."),
            ("At pH7.4.", "At pH8.4."),
            ("$-3 < x < 5$.", "$-3 > x < 5$."),
            ("$y=1+2x$.", "$y=1-2x$."),
            ("Ratio 2/8.", "Ratio 2–8."),
            ("Among 8 of 10.", "Among 10 of 8."),
            ("Take a 5-mg tablet.", "Take a 5-g tablet."),
            ("A 0.500 probability.", "A 0.50 probability."),
            ("Response was 71% in treated patients and 52% in controls.",
             "Response was 71% in controls and 52% in treated patients."),
            ("Supplementary Tables 1–2 and 3 biological replicates.",
             "Supplementary Tables 1–2 and 4 biological replicates."),
        ):
            with self.subTest(old=old):
                self.pair(old, new)
        heading = "### Men\n\n#### Survival\n\nP {} 0.05.\n\n### Women\n\n#### Survival\n\nP {} 0.05."
        self.pair(heading.format("<", ">"), heading.format(">", "<"))

    def test_citation_ambiguity_and_intervals(self):
        for text in ("95% CI of the mean was [2, 4].",
                     "95% CIs were [−2, 0] and [2, 4].",
                     "| Arm | Reference interval | Source |\n|---|---|---|\n| A | [2, 4] | [3, 6] |"):
            with self.subTest(text=text):
                self.pair(text, text.replace("[2, 4]", "[3, 5]"))
                self.assertIn("4", ms._extract_numeric_tokens(text))
        for text in ("A study [2, 4].", "The confidence intervals in Smith and Jones [2, 4], respectively."):
            self.assertEqual(ms._extract_numeric_tokens(text), {})
        self.assertEqual(ms._extract_numeric_tokens("95% CI [1,100]. Size [41,198]."),
                         {"95%": 1, "1": 1, "100": 1, "41198": 1})

    def test_scoped_table_cells_and_row_permutations(self):
        table = "| Arm | Dose (mg) | Rate |\n|---|---|---|\n| A | 5 | 12% |"
        self.pair(table, table.replace("mg", "µg"))
        self.pair(table, table.replace("Dose (mg) | Rate", "Rate | Dose (mg)"))
        for values in (("5 mg", "5 g", "5 µg"), ("P < .05", "P > .05", "P ≤ .05")):
            def build(order, permutation):
                return ("| Arm | Value |\n|---|---|\n"
                        + "\n".join(f"| {k} | {values[permutation[k]]} |" for k in order))
            initial = tuple(range(3))
            doc = build(initial, initial)
            for order, perm in product(permutations(initial), repeat=2):
                moved = build(order, perm)
                self.assertEqual(bool(ms.meaning_changes(doc, moved)), perm != initial, moved)
                self.assertEqual(bool(changes(doc, moved)), doc != moved)
        self.assertTrue(changes(table + "\n| - | - | - |", table + "\n| - | -- | - |"))

    def test_supported_mechanical_changes(self):
        for old, new in (
            ("## Methods ##", "Methods\n---"),
            ("#### Methods ###", "### Methods"),
            ("See ED Fig. 1.", "See Extended Data Fig. 1."),
            ("### Figure 1. Trial.\nEffect of 5 mg.", "**Fig. 1 | Trial.** Effect of 5 mg."),
            ("Dose {{n}} mg.", "Dose **{{n}}** mg."),
            ("[AUTHOR TO INSERT: consent]", "[AUTHOR TO INSERT:\nconsent]"),
            ("P &le; 0.05.", "P ≤ 0.05."),
            (r"$P\leq 0.05$.", r"$P\leq0.05$."),
            ("The estimate was −0.4.", "The estimate was − $0.4$."),
            ("95% CI [1,100].", "95% CI [1, 100]."),
            ("The fit used R².\n\nWe saw 10 events.", "The fit used R². We saw 10 events."),
            ("The difference was $5 − 3$.", "The difference was $5−3$."),
            ("| A | B |\n|--|--|\n| I | 1 |", "|A|B|\n|---|---:|\n|I|1|"),
        ):
            with self.subTest(old=old):
                self.pair(old, new, 0, 0)
        self.pair("The rate was 24%.", "We observed a rate of 24%.", 0)

    def test_reflow_cannot_hide_a_word_change(self):
        words = "There was no evidence of clinical benefit".split()
        original = " ".join(words)
        for separators in product((" ", "\n"), repeat=len(words)-1):
            wrapped = words[0] + "".join(s+w for s,w in zip(separators, words[1:]))
            self.assertFalse(changes(original, wrapped))
            self.assertTrue(changes(original, wrapped.replace("no", "some")))


if __name__ == "__main__":
    unittest.main()
