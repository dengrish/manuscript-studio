"""Inspect hypothetical numbering on synthetic fixtures. Check individual evidence associations after a swap."""
import itertools
from pathlib import Path
import tempfile
import unittest

from test_manuscript_studio import preview_fixture, run_cli

NOTES = "See Supplementary Note 2 before Supplementary Note 1."
TABLES = "See Supplementary Table 2 before Supplementary Table 1."


def tables(count=2):
    return "\n\n".join(f"**Supplementary Table {n} | Source {n}.**" for n in range(1, count + 1))


class DisplayIdentities(unittest.TestCase):
    def apply(self, article, supplement, *flags, refused=False):
        with tempfile.TemporaryDirectory() as root:
            a = Path(root) / "main.md"
            b = Path(root) / "supp.md"
            a.write_text("# Study\n\n## Results\n\n" + article, encoding="utf-8")
            b.write_text("# Supplement\n\n" + supplement, encoding="utf-8")
            paths = ["--draft", str(a), "--supp", str(b), "--json"]
            before = [p.read_bytes() for p in (a, b)]
            result = preview_fixture("renumber", *paths, *flags)
            after = [p.read_bytes() for p in (a, b)]
            if refused:
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertEqual(after, before)
                self.assertNotIn("Traceback", result.stderr)
                return
            self.assertEqual(result.returncode, 0, result.stderr)
            check = run_cli("preflight", *paths, "--strict-crossrefs")
            self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
            again = preview_fixture("renumber", *paths, *flags)
            self.assertEqual(again.returncode, 0, again.stderr)
            self.assertEqual([p.read_bytes() for p in (a, b)], after)
            return tuple(p.read_text(encoding="utf-8") for p in (a, b))

    def test_scientific_headings_travel_with_original_note(self):
        for unit, flags in itertools.product(("% saline", " mg/kg", " μmol/L", "-fold response"),
                                              [(), ("--no-reorder-sections",)]):
            with self.subTest(unit=unit, flags=flags):
                notes = "\n\n".join(
                    f"## Supplementary Note {n} | {name}\n\n### {n}.5{unit}\n\n{id_}."
                    for n, name, id_ in [(1, "Alpha", "Low"), (2, "Beta", "High")])
                _, s = self.apply(NOTES, notes, *flags)
                self.assertIn(f"Note 1 | Beta\n\n### 2.5{unit}\n\nHigh.", s)
                self.assertIn(f"Note 2 | Alpha\n\n### 1.5{unit}\n\nLow.", s)

    def test_ambiguous_decimals_do_not_supply_numbering_evidence(self):
        self.apply(NOTES, "## Note S1\n\n### 1.7 per sample\n\n## Note S2", refused=True)
        self.apply(NOTES + " See Section 2.5.", "## Note S1\n\n## Note S2\n\n### 2.5% saline",
                   refused=True)

    def test_prefixed_children_nested_references_and_bold_markers(self):
        for flags in ([], ["--no-reorder-sections"]):
            a, b = self.apply(
                NOTES + " See Supplementary Note S2.1 and §S2.1.3. See Sections S1.1 and S2.1.",
                "## **Supplementary Note 1** | Alpha\n\n### S1.1 Control\n\n"
                "## **Supplementary Note 2** | Beta\n\n### **S2.1** Treated\n\n#### Section S2.1.3 Details", *flags)
            self.assertIn("Supplementary Note S1.1 and §S1.1.3. See Sections S2.1 and S1.1.", a)
            self.assertIn("Note 2** | Alpha\n\n### S2.1 Control", b)
            self.assertIn("Note 1** | Beta\n\n### **S1.1** Treated\n\n#### Section S1.1.3 Details", b)

    def test_ordered_groups_retain_distinct_boundaries(self):
        d, _ = self.apply(
            "First see Supplementary Table 7. A and B appear in Supplementary Tables 1–3 and 4–6, respectively. "
            "C and D appear in Supplementary Tables 1–2 and 3–6, respectively. "
            "See S1–S2\nand S3–S6 Tables, respectively.", tables(7))
        self.assertIn("Tables 2–4 and 5–7, respectively.", d)
        self.assertIn("Tables 2–3 and 4–7, respectively.", d)
        self.assertIn("S2–S3\nand S4–S7 Tables, respectively.", d)

    def test_mapped_list_not_sortable_even_when_all_ids_listed(self):
        d, _ = self.apply(TABLES + " See Tables S1, S2, and S3. Compare Tables S1–S3.", tables(3))
        self.assertIn("See Tables S2, S1, and S3. Compare Tables S2, S1, and S3.", d)

    def test_group_disruption_declined_before_writes(self):
        self.apply(TABLES + " See Supplementary Tables 1–3 and 4–6, respectively.", tables(6), refused=True)

    def test_external_paper_tables_keep_numbers_while_citations_change(self):
        article = (
            "Prior Supplementary Table 1 of [2]. " + TABLES + " Cite [1].\n\n"
            "Compare Supplementary Table 1 of ref. [2]. Compare **Table S1** in reference [2]. "
            "Compare Supplementary Table 1 from [2]. In our Table S1 we observed 3.2.\n\n"
            "## References\n\n1. Alpha.\n2. Beta.")
        d, _ = self.apply(article, tables())
        self.assertIn("Prior Supplementary Table 1 of [1]. See Supplementary Table 1", d)
        self.assertIn("Compare Supplementary Table 1 of ref. [1]. Compare **Table S1** in reference [1].", d)
        self.assertIn("Compare Supplementary Table 1 from [1]. In our Table S2", d)
        self.assertIn("1. Beta.", d)

    def test_section_range_corroborates_intermediate_headings(self):
        d, s = self.apply(NOTES + " See Sections 2.1–2.3.",
                          "## Note S1\n\n## Note S2\n\n### 2.1 Alpha\n\n### 2.2 - Beta\n\n### 2.3 Gamma")
        self.assertIn("Sections 1.1–1.3", d)
        self.assertIn("### 1.2 - Beta", s)

    def test_nested_heading_emphasis_and_setext(self):
        for style in ("*", "_", "__"):
            _, s = self.apply(NOTES + " See Supplementary Note S2.1.",
                              "# Note S1\n\n# Note S2\n\n" + style + "S2.1" + style + " Treated\n-------")
            self.assertIn(style + "S1.1" + style + " Treated\n-------", s)

    def test_display_call_without_a_local_target_at_a_concentration(self):
        self.apply(NOTES + " See Supplementary Note 2.5.",
                   "## Note S1\n\n## Note S2\n\n### 2.5 **mg/kg**", refused=True)

    def test_permutation_oracle_for_ordered_ranges(self):
        # Independent endpoint expansion. Each original term must survive
        # as one group unless the source contains just one term.
        import re
        from ms_renumber import _rewrite_display_family_in_text

        def groups(s):
            return [list(range(int(a), int(b or a) + 1))
                    for a, b in re.findall(r"(\d+)(?:–(\d+))?", s)]

        for permutation in itertools.permutations([1, 2, 3, 4]):
            mapping = dict(enumerate(permutation, 1))
            for term in ("1–2 and 3–4", "1–2 and 3", "1 and 2–4", "1, 2, and 3", "1–2 and 1–2", "1–4"):
                for noun, family in (("Tables", "supp_table"), ("Notes", "supp_note")):
                    text = f"Supplementary {noun} {term}, respectively."
                    expected = [[mapping[n] for n in group] for group in groups(text)]
                    with self.subTest(text=text, mapping=mapping):
                        try:
                            result, _ = _rewrite_display_family_in_text(text, family, mapping, reorder_sections=False)
                        except ValueError:
                            self.assertGreater(len(expected), 1)
                            self.assertTrue(any(y != x + 1 for g in expected for x, y in zip(g, g[1:])))
                            continue
                        actual = groups(result)
                        if len(expected) == 1:
                            actual = [list(itertools.chain.from_iterable(actual))]
                        self.assertEqual(expected, actual)

    def test_isolated_ranges_preserve_attributions_even_across_paragraphs(self):
        d, _ = self.apply(TABLES + "\n\nSee Supplementary Tables 1–2.\n\nThe first is a control. "
                          "See Tables S1–S2 (control then treatment).", tables())
        self.assertIn("Supplementary Tables 2 and 1.\n\nThe first is a control.", d)
        self.assertIn("Tables S2 and S1 (control then treatment).", d)

    def test_comma_lists_before_display_predicates(self):
        d, _ = self.apply(TABLES + "\n\nSee Tables S1, S2 for details. "
                          "Supplementary Tables 1, 2 describe data. See Tables S1, S2 in the supplement.",
                          tables())
        self.assertIn("Tables S2, S1 for details.", d)
        self.assertIn("Supplementary Tables 2, 1 describe data.", d)
        self.assertIn("Tables S2, S1 in the supplement.", d)
        self.apply(TABLES + " See Tables S1, S2 elsewhere.", tables(), refused=True)

    def test_masked_link_can_identify_external_source(self):
        attributed = ("Supplementary Table 1 in [Smith et al.](https://example.test/a). "
                      "Supplementary Table 1 in Ref. [2](https://example.test/a). "
                      "[Smith et al.](https://example.test/a)'s Supplementary Table 1. "
                      "Supplementary Table 1 of Smith and Jones [2]. "
                      "Supplementary Table 1 of Smith (2019). "
                      "Table S1 in [Smith et al.][paper].")
        article = attributed + "\n\n" + TABLES + "\n\n[paper]: https://example.test/a"
        d, _ = self.apply(article, tables(), "--supp-tables")
        self.assertIn(attributed, d)
        self.apply(TABLES + " Table S1, ref. [2], is a control.", tables(), "--supp-tables", refused=True)
        self.assertIn("See Supplementary Table 1 before Supplementary Table 2.", d)

    def test_no_partial_edits_to_links_and_markup(self):
        for phrase in ("[Table S1](supp.md#a) and [2](supp.md#b)",
                       "[Table S1][one] and [2][two].\n\n[one]: supp.md#a\n[two]: supp.md#b",
                       "Supplementary Tables [1](supp.md#a) and [2](supp.md#b)",
                       "Supplementary Table **1**", "**Supplementary Table** 1",
                       "Supplementary **Table 1**"):
            with self.subTest(phrase=phrase):
                self.apply(TABLES + " See " + phrase, tables(), refused=True)

    def test_measurements_after_a_range_do_not_become_list_terms(self):
        order = "First Table S3, then Table S1 and Table S2.\n\n"
        for phrase in ("1–2, 1 and 2 samples", "1–2, 1 and 2 oysters", "1–2, 1 and 2 mg", "1–2, 1 and 2 %",
                       "1–2, 1 and 2 h", "1–2, 1 and 2 μg", "1–2, 1 and 2 mg/dL",
                       "1–2 and 2 independent cohorts", "1 and 2 mg", "1, 3 and 2 patients"):
            with self.subTest(phrase=phrase):
                self.apply(order + "As shown in Supplementary Tables " + phrase + " were used.",
                           tables(3), refused=True)

    def test_reference_to_another_note_is_not_evidence_for_a_decimal(self):
        for name in ("h follow-up", "kb fragment", "copies per cell"):
            with self.subTest(unit=name):
                _, b = self.apply(NOTES + " See Supplementary Note 1.1.",
                                  "## Note S1\n\n### 1.1 Control\n\n## Note S2\n\n### 2.1 " + name)
                self.assertIn("## Note S1\n\n### 2.1 " + name, b)
                self.assertIn("## Note S2\n\n### 2.1 Control", b)
        self.apply(NOTES + " See Supplementary Note 1.1.",
                   "## Note S1\n\n### 1.1 Control\n\n## Note S2\n\n### 2.1 per sample", refused=True)
