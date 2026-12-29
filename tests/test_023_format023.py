"""Word caps, section identity and GFM row checks share reader-visible boundaries."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from test_manuscript_studio import run_cli
import ms_manuscript as ms


class TestSectionAndTableCaps(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.draft = Path(tmp.name) / "draft.md"
        self.supp = Path(tmp.name) / "supp.md"

    def check(self, text, **opts):
        self.draft.write_text(text, encoding="utf-8")
        result = ms.run_preflight_analysis(self.draft, [], None, **opts)
        self.errors = "\n".join(result["HARD_INVARIANTS"]["blockers"])
        return result["word_counts"]

    def test_pipe_escaping_even_in_inline_code(self):
        prefix = "## Results\n\n| Metric | Value |\n|---|---|\n"
        for ticks in ("", "`", "``"):
            for count in range(4):
                with self.subTest(ticks=ticks, slashes=count):
                    cell = ticks + "A" + "\\" * count + "|B" + ticks
                    self.check(prefix + "| " + cell + " | 42 |\n")
                    if count % 2:
                        self.assertFalse(self.errors, self.errors)
                    else:
                        self.assertIn("Line 5: GFM table row has 3 columns", self.errors)
        self.check(prefix + "A | value\\|\n")
        self.assertFalse(self.errors, self.errors)

    def test_row_with_no_pipes_does_not_end_the_table(self):
        for quote in ("", "> "):
            rows = ["A | B", ":-- | --:", "X | 1", "Y", "Z | 2 | 3"]
            table = "\n".join(quote + row for row in rows)
            self.check("## Results\n" + table + "\n\nNow prose | really | here.")
            self.assertIn("Line 5: GFM table row has 1 column", self.errors)
            self.assertIn("Line 6: GFM table row has 3 columns", self.errors)
            self.assertNotIn("Line 8:", self.errors)

    def test_tables_excluded_with_and_without_outer_pipes(self):
        rows = ["Arm | Size | Dose | Rate", "--- | --- | --- | ---",
                "Primary | 10 | 50 | 4", "Control | 12 | 40 | 3"]
        for left in ("", "| "):
            for right in ("", " |"):
                table = "\n".join(left + row + right for row in rows)
                counts = self.check("## Results\nWe report one result.\n\n" + table +
                                    "\n### Next\nOne more.\n", max_main_words=6)
                self.assertEqual(counts["main_body_words"], 6)
                self.assertFalse(self.errors, self.errors)
        counts = self.check("## Results\n| Metric |\n|---|\nValue\n- A list item.\n")
        self.assertEqual(counts["main_body_words"], 3)
        self.assertFalse(self.errors, self.errors)

    def test_heading_with_pipes_interrupts_table(self):
        for gap in ("", "\n"):
            counts = self.check("## Results\nA | B\n:-- | --:\nX | 1\n" + gap +
                                "## Discussion | one | two\nThree more words.")
            self.assertEqual(counts["main_body_words"], 3)
            self.assertFalse(self.errors, self.errors)

    def test_pipe_at_start_of_prose_not_a_table(self):
        for wrap in (" ", "\n"):
            words = "A difference of" + wrap + "|Δ| > 3 determined which models passed screening."
            counts = self.check("# Study\n## Abstract\n" + words +
                                "\n## Results\n" + words, max_abstract_words=8, max_main_words=8)
            self.assertEqual(counts["abstract_words"], 10)
            self.assertEqual(counts["main_body_words"], 10)
            self.assertIn("Abstract word count (10)", self.errors)
            self.assertIn("Main body word count (10)", self.errors)
        self.check("## Results\n\n```\nA | B\n---|---\nX | 1 | 2\n```\n")
        self.assertFalse(self.errors, self.errors)

    def test_opening_summary_is_not_a_closing_summary(self):
        for heading in ("## Abstract", "## Structured Abstract", "## **Summary**",
                        "Summary\n---", "**Abstract:**", "## [Abstract][key]"):
            text = ("# Title\n\n" + heading + "\nOne finding.\n\n### Validation\n"
                    "The effect vanished.\n## Introduction\nPrior comparisons.\n"
                    "## Summary\nThe bound holds for every order.\n\n[key]: title.md\n")
            counts = self.check(text, max_main_words=7, max_abstract_words=4)
            self.assertEqual(counts["abstract_words"], 5, heading)
            self.assertEqual(counts["main_body_words"], 8, heading)
            self.assertIn("Main body word count (8)", self.errors)
            self.assertIn("Abstract word count (5)", self.errors)
        text = "# Study\n## Results\nOne finding.\n## Summary\nThe effect vanished.\n"
        self.assertIsNone(ms.opening_abstract(ms.scan_markdown(text)[0]))
        counts = self.check(text)
        self.assertEqual(counts["main_body_words"], 5)
        self.assertEqual(counts["abstract_words"], 0)

    def test_front_metadata_precedes_native_summary(self):
        for author in ("Authors: Jane Doe", "**Authors:** Jane Doe", "Jane Doe"):
            counts = self.check("# A title\n" + author +
                                "\n## Summary\nShort message.\n## Results\nFull message.")
            self.assertEqual(counts["abstract_words"], 2)
            self.assertEqual(counts["main_body_words"], 2)

    def test_html_entity_author_bylines_precede_opening_abstract(self):
        for author in (
            "**Jane Doe**<sup>1</sup> & **John Smith**<sup>1,2,3&#42;</sup>",
            "**Jane Doe**<sup>1,&dagger;</sup> &amp; **John Q. Smith**<sup>2,&#42;</sup>",
            "Jane Doe<sup>1,2,\\*</sup>, John Smith<sup>2</sup>",
        ):
            text = (
                "# A title\n"
                + author
                + "\n<sup>1</sup>Department of Biology, Example University.\n"
                + "<sup>&#42;</sup>Correspondence: Jane Doe\n"
                + "## Abstract\nShort message.\n<!-- END-ABSTRACT -->\n"
                + "Opening line.\n## Results\nFull message."
            )
            scanned = ms.scan_markdown(text)[0]
            self.assertEqual(ms.opening_abstract(scanned), (5, 6), author)
            counts = self.check(text)
            self.assertEqual(counts["abstract_words"], 2, author)
            self.assertEqual(counts["main_body_words"], 4, author)
        # Bold corresponding-author headers with leading footnote markers also precede opening abstracts.
        for corr in (
            "<sup>&dagger;</sup> **Corresponding author:** Jane Doe",
            "__Corresponding authors:__ Jane Doe",
        ):
            text = (
                "# A title\nJane Doe\n" + corr
                + "\n## Abstract\nShort message.\n<!-- END-ABSTRACT -->\nOpening line.\n## Results\nFull message."
            )
            self.assertEqual(ms.opening_abstract(ms.scan_markdown(text)[0]), (4, 5), corr)
        # Non-matching repeated &-separated bylines must fail in linear time without backtracking.
        self.assertFalse(ms._is_preamble_meta("Jane Doe" + "      &amp; Jane Doe" * 12 + " x"))
        # Real prose before an Abstract heading must still prevent misclassifying it as opening.
        prose_before = (
            "# A title\nThis opening paragraph reports our primary finding.\n"
            "## Abstract\nLate summary.\n## Results\nFull message."
        )
        self.assertIsNone(ms.opening_abstract(ms.scan_markdown(prose_before)[0]))

    def test_subordinate_headings_and_explicit_boundaries(self):
        text = ("# Abstract\nOne finding.\n## Validation\nThe effect vanished.\n"
                "```\n<!-- END-ABSTRACT -->\n```\n"
                "### Another test\nNo advantage.\n<!-- END-ABSTRACT -->\n"
                "Opening question.\n# Results\nOne effect.\n")
        scanned = ms.scan_markdown(text)[0]
        self.assertEqual(ms.opening_abstract(scanned), (1, 9))
        counts = self.check(text, max_abstract_words=7, max_main_words=4)
        self.assertEqual(counts["abstract_words"], 7)
        self.assertEqual(counts["main_body_words"], 4)
        self.assertFalse(self.errors, self.errors)
        self.assertIsNone(ms.opening_abstract(ms.scan_markdown(
            "# Study\n\n```\n## Abstract\n```\n* Summary\n")[0]))

    def test_explicit_end_takes_precedence_over_bold_subheadings(self):
        text = ("# Trial\n**Abstract:**\nTraining improved.\n**Results**\nNo benefit.\n"
                "<!-- END-ABSTRACT -->\nOpening question.\n## Results\nFull report.")
        self.assertEqual(ms.opening_abstract(ms.scan_markdown(text)[0]), (2, 5))
        counts = self.check(text, max_abstract_words=3)
        self.assertIn("Abstract word count", self.errors)
        self.assertEqual(counts["main_body_words"], 4)

    def test_reference_ids_are_not_visible_words(self):
        counts = self.check("## Results\nSee [this result][hidden].\n\n"
                            "[hidden]: https://example.test/other\n", max_main_words=3)
        self.assertEqual(counts["main_body_words"], 3)
        self.assertFalse(self.errors, self.errors)

    def test_extended_data_cap_and_provenance_via_cli(self):
        main = "# Trial\n\n## Results\nSee Extended Data Fig. 1.\n"
        for caption in (
            "**Extended Data Fig. 1 | Peak classification.** All reports show no change in activity across three sites.",
            "### Extended Data Fig. 1 | Peak classification.\nAll reports show no change in activity across three sites.",
            "<!-- FIGURE-PLACEHOLDER: Extended Data Fig. 1 -->\n"
            "**Extended Data Fig. 1 | Peak classification.**\n"
            "- **Draft legend:** All reports show no change in activity across three sites.\n"
            "<!-- /FIGURE-PLACEHOLDER -->",
        ):
            ed = "\n## Extended Data\n\n" + caption + "\n"
            self.supp.write_text(ed, encoding="utf-8")
            for separate in (False, True):
                self.draft.write_text(main + ("" if separate else ed), encoding="utf-8")
                args = ["--supp", str(self.supp)] if separate else []
                cp = run_cli("preflight", "--draft", str(self.draft), *args,
                             "--max-ed-legend-words", "8", "--json")
                self.assertEqual(cp.returncode, 1, cp.stderr or cp.stdout)
                result = json.loads(cp.stdout)
                self.assertIn("Extended Data Legend", " ".join(result["HARD_INVARIANTS"]["blockers"]))
                legend, = result["word_counts"]["ed_legends"]
                self.assertEqual(legend["words"], 16, caption)
                if separate:
                    self.assertEqual(legend["file"], self.supp.name)
                    self.assertEqual(legend["line"], 4)

    def test_multiple_supplements_have_separate_ed_legends(self):
        self.draft.write_text("## Results\nWe report one result.", encoding="utf-8")
        other = self.draft.with_name("more.md")
        self.supp.write_text("# Extended Data\n- **Extended Data Fig. 1 | Peak.**\n"
                             "All samples changed.\n", encoding="utf-8")
        other.write_text("Extended Data Fig. 2 | Curve.\n---\n\nHere are the results.\n\n"
                         "**Supplementary Fig. S1 | Other.** This remains separate.\n",
                         encoding="utf-8")
        result = ms.run_preflight_analysis(self.draft, [self.supp, other, other], None,
                                           max_ed_legend_words=8, max_legend_words=1)
        counts = result["word_counts"]
        self.assertEqual(counts["main_body_words"], 4)
        self.assertFalse(counts["legends"])
        self.assertEqual([(leg["file"], leg["words"]) for leg in counts["ed_legends"]],
                         [("supp.md", 8), ("more.md", 9)])
        error, = result["HARD_INVARIANTS"]["blockers"]
        self.assertIn("more.md: Extended Data Legend", error)

    def test_separate_items_do_not_replace_the_previous_caption(self):
        counts = self.check("## Extended Data Fig. 1 | Peak classification.\n\n"
                            "**Fig. 1 | Control.** No effect.", max_ed_legend_words=5)
        self.assertIn("Extended Data Legend", self.errors)
        self.assertEqual(counts["ed_legends"][0]["words"], 6)
        self.assertEqual(len(counts["legends"]), 1)
        counts = self.check("## Extended Data Fig. 1\n\n"
                            "**Extended Data Fig. 1 | Control.** No effect.")
        self.assertEqual(len(counts["ed_legends"]), 1)
        self.assertEqual(counts["ed_legends"][0]["source"], "caption")

    def test_wrapped_legend_stops_at_table(self):
        counts = self.check("## Extended Data\n\n**Extended Data Fig. 1 | Peak.**\n"
                            "|Δ| increased in all sites.\n"
                            "Column | Value\n--- | ---\nA | 10\n", max_ed_legend_words=9)
        self.assertEqual(counts["ed_legends"][0]["words"], 10)
        self.assertIn("Extended Data Legend", self.errors)
