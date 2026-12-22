"""Destination identity through display, section and bibliography edits."""

import tempfile
import unittest
from pathlib import Path

from test_manuscript_studio import preview_fixture, run_cli

NOTES = "See Supplementary Note 2 before Supplementary Note 1."
TABLES = "See Supplementary Table 2 before Supplementary Table 1."
CAPTIONS = "**Supplementary Table 1 | Alpha.**\n\n**Supplementary Table 2 | Beta.**"
CHILDREN = ("## Supplementary Note 1 | Alpha\n\n### Section 1.1 Methods\n\nAlpha cohort.\n\n"
            "## Supplementary Note 2 | Beta\n\n### Section 2.1 Methods\n\nBeta cohort.")


class LinkRemaps(unittest.TestCase):
    def edit(self, prose, appendix, *flags, refuse=False):
        with tempfile.TemporaryDirectory() as folder:
            d, s = (Path(folder) / name for name in ("draft.md", "supp.md"))
            d.write_text("# Study\n\n## Results\n\n" + prose + "\n", encoding="utf-8")
            s.write_text("# Supplement\n\n" + appendix + "\n", encoding="utf-8")
            args = ("--draft", str(d), "--supp", str(s), *flags)
            original = d.read_bytes(), s.read_bytes()
            call = preview_fixture("renumber", *args)
            self.assertEqual(call.returncode, int(refuse), call.stdout + call.stderr)
            if refuse:
                self.assertEqual(original, (d.read_bytes(), s.read_bytes()))
                return
            result = d.read_bytes(), s.read_bytes()
            again = preview_fixture("renumber", *args)
            self.assertEqual(0, again.returncode, again.stderr)
            self.assertEqual(result, (d.read_bytes(), s.read_bytes()))
            return d.read_text(encoding="utf-8"), s.read_text(encoding="utf-8")

    def test_symmetric_children(self):
        for flags in [(), ("--no-reorder-sections",)]:
            main, supp = self.edit(
                NOTES + ' Beta in [Section 2.1](supp.md#section-21-methods "Beta"). '
                'Alpha in [Section 1.1](<supp.md#section-11-methods>).', CHILDREN, *flags,
            )
            self.assertIn('Beta in [Section 1.1](supp.md#section-11-methods "Beta")', main)
            self.assertIn("Alpha in [Section 2.1](<supp.md#section-21-methods>)", main)
            self.assertIn("### Section 1.1 Methods\n\nBeta cohort.", supp)
            self.assertIn("### Section 2.1 Methods\n\nAlpha cohort.", supp)

    def test_composed_heading(self):
        main, supp = self.edit(
            "See [Supplementary Note 2](supp.md#supplementary-note-2-validation-in-table-s2) "
            "before Supplementary Note 1. " + TABLES,
            "## Supplementary Note 1 Control\n\n## Supplementary Note 2 Validation in Table S2\n\n" + CAPTIONS,
        )
        self.assertIn("[Supplementary Note 1](supp.md#supplementary-note-1-validation-in-table-s1)", main)
        self.assertIn("## Supplementary Note 1 Validation in Table S1", supp)

    def test_reference_keys(self):
        main, supp = self.edit(
            "See [S2 Text][] then [S1 Text]. Also [S2 Text][second].\n\n"
            "[S2 Text]: supp.md#beta\n[S1 Text]: supp.md#alpha\n[second]:\n  <supp.md#s2-text>",
            "## S1 Text\n\n### Alpha\n\nFirst.\n\n## S2 Text\n\n### Beta\n\nSecond.",
        )
        self.assertIn("[S1 Text][S2 Text] then [S2 Text][S1 Text]", main)
        self.assertIn("[S1 Text][second]", main)
        self.assertIn("[S2 Text]: supp.md#beta\n[S1 Text]: supp.md#alpha", main)
        self.assertIn("[second]:\n  <supp.md#s1-text>", main)
        self.assertIn("## S1 Text\n\n### Beta\n\nSecond.", supp)

    def test_external_references_and_literals(self):
        external = ("[Table S1][  ExT   KEY ] [Table S1][] [Table S1] "
                    "[Table S1](https://example.org/a_(b)#table-s1)")
        protected = ('\x60[Table S1](#table-s1)\x60 <!-- [Table S1](#table-s1) --> '
                     '![Table S1](figure.svg#table-s1)')
        main, _ = self.edit(
            external + "\n\n" + TABLES + "\n\n" + protected +
            "\n\n[ext key]:\n  <https://example.org/a>\n[Table S1]: https://example.org/b", CAPTIONS,
        )
        self.assertIn(external, main)
        self.assertIn(protected, main)
        self.assertIn("See Supplementary Table 1 before Supplementary Table 2.", main)

    def test_duplicate_children_ambiguous_suffix_and_wrong_owner(self):
        self.edit(NOTES + " [details](supp.md#methods-1)",
                  CHILDREN.replace("Section 1.1 ", "").replace("Section 2.1 ", ""), refuse=True)
        self.edit(NOTES + " [details](wrong.md#section-21-methods)", CHILDREN, refuse=True)
        self.edit(NOTES + " [details](supp.md#supplementary-note-2-other)", CHILDREN, refuse=True)

    def test_citation_in_linked_heading(self):
        main, _ = self.edit(
            "See [2] then [1]. [Details](#validation-from-2).\n\n"
            "## Validation from [2]\n\nCohort B.\n\n## References\n\n1. First.\n2. Second.", "Background.",
        )
        self.assertIn("[Details](#validation-from-1)", main)
        self.assertIn("## Validation from [1]\n\nCohort B.", main)

    def test_partial_links_and_created_shortcut(self):
        main, _ = self.edit(
            NOTES + " See [Beta\nmethods](supp.md#section-21-methods).", CHILDREN,
        )
        self.assertIn("[Beta\nmethods](supp.md#section-11-methods)", main)
        self.edit(NOTES + " See [Beta](\nsupp.md#section-21-methods).", CHILDREN, refuse=True)
        self.edit(NOTES + " See [Note S2].\n\n[Note S1]: supp.md#alpha", CHILDREN, refuse=True)

    def test_user_slug_and_protected_link_in_same_paragraph(self):
        literal = "\x60[See](supp.md#section-21-methods)\x60"
        main, _ = self.edit(
            NOTES + " " + literal + " [See](supp.md#section-21-methods).", CHILDREN,
        )
        self.assertIn(literal + " [See](supp.md#section-11-methods)", main)

    def test_key_uses_checked_after_both_maps(self):
        main, _ = self.edit(
            "See [S2 Text][] then [S1 Text][]. " + TABLES + "\n\n"
            "[S2 Text]: supp.md#s2-text-validation-in-table-s2\n[S1 Text]: supp.md#s1-text",
            "## S1 Text\n\nFirst.\n\n## S2 Text Validation in Table S2\n\nSecond.\n\n" + CAPTIONS,
        )
        self.assertIn("[S1 Text][S2 Text] then [S2 Text][S1 Text]", main)
        self.assertIn("[S2 Text]: supp.md#s1-text-validation-in-table-s1", main)

    def test_explicit_anchor_collision(self):
        main = NOTES + " See [details](supp.md#section-21-methods)."
        extra = '\n\n<a id="section-11-methods"></a>'
        self.edit(main, CHILDREN + extra, refuse=True)
        main, _ = self.edit(NOTES + " See [details](supp.md#beta).",
                            CHILDREN.replace("Beta cohort.", "Beta cohort. {#beta}"))
        self.assertIn("[details](supp.md#beta)", main)

    def test_external_html_is_not_relabelled(self):
        main = '<a href="https://example.org">Section 2.1</a>. ' + NOTES
        self.edit(main, CHILDREN, refuse=True)

    def test_strict_preflight_requires_actual_external_link(self):
        with tempfile.TemporaryDirectory() as folder:
            draft = Path(folder) / "draft.md"
            for prose, expected in [
                ("[ATP][Fig. 8]", 1),
                ("[Supplementary Table 99][x]\n\n[x]: https://example.org/a", 0),
                ("[S1 Text][]\n\n[S1 Text]: https://example.org/a", 0),
            ]:
                draft.write_text("# Study\n\n## Results\n\n" + prose + "\n", encoding="utf-8")
                result = run_cli("preflight", "--strict-crossrefs", "--draft", str(draft))
                self.assertEqual(expected, result.returncode, result.stdout + result.stderr)
