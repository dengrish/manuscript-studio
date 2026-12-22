"""Regression cases for visible Markdown preflight on small synthetic manuscripts."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared" / "scripts"))
import ms_manuscript as ms


class TestVisiblePreflight(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write(self, name, data):
        path = self.root / name
        path.write_text(data, encoding="utf-8")
        return path

    def check(self, data, *, refs=None, supp=None, numbers=None, **options):
        result = ms.run_preflight_analysis(
            self.write("draft.md", data),
            [self.write("supp.md", supp)] if supp is not None else [],
            self.write("refs.md", refs) if refs is not None else None,
            numbers_path=self.write("numbers.json", numbers) if numbers is not None else None,
            check_local_images=False, strict_crossrefs=True, **options,
        )
        self.errors = " ".join(result["HARD_INVARIANTS"]["blockers"])
        self.advice = " ".join(result["HARD_INVARIANTS"]["warnings"])
        return result["word_counts"]

    def test_multirow_prose_and_original_line_numbers(self):
        for br in ("\n", " "):
            self.check(
                f"## Results\n\nHere.\n[TODO fix{br}value] [AUTHOR{br}TO INSERT approval].\n"
                f"See [1, 2–3,{br}4] and Supplementary Note{br}2.\n",
                refs="1. First\n3. Third\n",
                supp="## Supplementary Note 1\n",
            )
            self.assertIn("draft.md line 4: Literal", self.errors)
            self.assertIn("[TODO fix value]", self.errors)
            self.assertIn("[AUTHOR TO INSERT approval]", self.advice)
            self.assertIn("[2, 4]", self.errors)
            self.assertIn("Supplementary Note 2", self.errors)

    def test_block_boundaries_and_placeholder_exemptions(self):
        self.check(
            "## Results\n\n[TODO fix\n\nvalue]\n\nSee [1,\n## 2]\n"
            "Supplementary Note\n\n8.\n\n- [TODO fix\n- value]\n\n"
            "See [1,\n\n6].\n\n"
            "<!-- FIGURE-PLACEHOLDER: Fig. 1 -->\n"
            "**Fig. 1 | Plot.**\n"
            "- **Panel a:** [TODO fix\n  value] [99]\n"
            "- **Draft legend:** See [1].\n"
            "<!-- /FIGURE-PLACEHOLDER -->\n",
            refs="1. Source\n", supp="## Supplementary Note 1\n",
        )
        self.assertFalse(self.errors, self.errors)
        self.check(
            "<!-- FIGURE-PLACEHOLDER: Fig. 1 -->\n"
            "**Fig. 1 | Plot.**\n"
            "- **Draft legend:** [TODO fix\n  value] [1,\n  2].\n"
            "<!-- /FIGURE-PLACEHOLDER -->\n",
            refs="1. Source\n",
        )
        self.assertIn("line 3: Literal", self.errors)
        self.assertIn("missing from References: [2]", self.errors)

    def test_opaque_literals_versus_live_text(self):
        self.check(
            "## Results\n\nUse \x60[TODO fix\nvalue] [3] Fig. 9 color\x60 with [1].\n\n"
            "    print([2])\n\n> ~~~\n> [3]\n> ~~~\n\n"
            "![nested [2]](color.png) [info](report[2].pdf)\n"
            "[1][]\n\n[1]: <color[9].png>\n\n"
            "## References\n1. Source\n\n  ## Methods\n[8].\n",
            spelling="uk",
        )
        self.assertIn("missing from References: [8]", self.errors)
        for excluded in ("color", "Literal", "Fig. 9"):
            self.assertNotIn(excluded, self.errors)

    def test_explicit_empty_duplicate_and_unparsed_bibliographies(self):
        for refs in ("", "## References\n", "  \n<!-- archived -->\n"):
            self.check("Text [1].", refs=refs)
            self.assertIn("Empty References", self.errors)
        self.check("Text [1].")
        self.assertFalse(self.errors)
        self.assertIn("pass --refs", self.advice)
        self.check("Text [1].", refs="1. A\n\n[1] B\n")
        self.assertIn("Duplicate reference number 1 at refs.md:1, refs.md:3", self.errors)
        self.check("Text [1].", refs="1. A", supp="SI [1].\n\n## References\n1. B")
        self.assertFalse(self.errors, self.errors)
        self.check("Text [1].", refs="1. A", supp="SI [1].\n\n## References\n1. B\n1. C")
        self.assertIn("Duplicate reference number 1 at supp.md:4, supp.md:5", self.errors)
        self.check("Text [1].", refs="1. A", supp="SI [1].\n\n## References\n1) B")
        self.assertFalse(self.errors, self.errors)
        self.assertIn("no References entries were parsed", self.advice)

    def test_zero_and_citation_ranges(self):
        self.check("See [1, 0,\n4].", refs="1. Source")
        self.assertIn("zero ID", self.errors)
        self.assertIn("missing from References: [4]", self.errors)
        self.check("Plain [1]. 95% CI\n[0, 4] and 2 [0,\n5].", refs="1. Source")
        self.assertFalse(self.errors, self.errors)
        self.check("See [1–52].", refs="".join(f"{i}. Source\n" for i in range(1, 53)))
        self.assertFalse(self.errors, self.errors)
        self.check("See [1–20000].")
        self.assertIn("invalid span", self.errors)

    def test_nonfinite_and_template_boundaries(self):
        for bad in ("NaN", "Infinity", "-Infinity", "1e400", "-1e9999", '{"a":1,"a":2}'):
            self.check("{{n}}", numbers='{"n":' + bad + '}')
            self.assertIn("Invalid --numbers JSON", self.errors)
        for bad in ("{{{n}}}", "{{n}}}", "{{{n}}", "{{a{{n}}"):
            self.check(bad)
            self.assertIn("Malformed", self.errors, bad)
        self.check("{{n}}{{m}} $x_{{{f}}}$ \x60{{{y}}}\x60", numbers='{"n":0, "m":1}')
        self.assertFalse(self.errors, self.errors)

    def test_reversed_display_and_additional_panels(self):
        self.check("Fig. 1b–a")
        self.assertIn("Reversed panel range", self.errors)
        self.assertIn("Fig. 1' has no matching anchor", self.errors)
        self.check(
            "Fig. 1a,c show convergence.\n\n"
            "<!-- FIGURE-PLACEHOLDER: Fig. 1 -->\n"
            "**Fig. 1 | Plot.**\n- **Panels a–b:** details.\n"
            "<!-- /FIGURE-PLACEHOLDER -->"
        )
        self.assertIn("['c']", self.errors)
        self.check("Extended Data Figs. 1–2, 4–6.\n\nFig. 1a, p values. Figs. 1–2, 120 genomes.\n")
        self.assertIn("Extended Data Fig. 5", self.errors)
        self.assertNotIn("120", self.errors)

    def test_display_range_span_and_internal_targets(self):
        self.check("Supplementary Tables 1–52.", supp="## Supplementary Table 1\n## Supplementary Table 52\n")
        self.assertIn("Supplementary Table 35", self.errors)
        self.check("Supplementary Tables 1–10002.", supp="## Supplementary Table 1\n")
        self.assertIn("oversized", self.errors)
        self.check("Supplementary Tables 2–1.", supp="## Supplementary Table 1\n## Supplementary Table 2\n")
        self.assertIn("Reversed", self.errors)
        self.check("Supplementary Note\n5.")
        self.assertFalse(self.errors, self.errors)
        self.assertIn("no --supp", self.advice)

    def test_heading_calls_duplicate_and_uncited_roots(self):
        self.check(
            "## Why Fig. 7 matters\n\nSee Supplementary Note 3.\n",
            supp=(
                "## Contents\n**Supplementary Note 3 | Later**\n"
                "## Supplementary Note 1 | See Supplementary Table 7\n"
                "### Supplementary Note 1.1 | Subsection\n"
                "## Supplementary Note 2\n## Supplementary Note 2\n"
                "### Supplementary Note 3.1 | Subsection\n"
            ),
        )
        self.assertIn("Fig. 7", self.errors)
        self.assertIn("Supplementary Table 7", self.errors)
        self.assertIn("Supplementary Note 3", self.errors)
        self.assertIn("Duplicate Supplementary Note 2", self.advice)
        self.assertNotIn("Duplicate Supplementary Note 1", self.advice)
        self.assertIn("Uncited Supplementary Note anchor(s) in supplied files: 1, 2", self.advice)

    def test_unicode_words_visible_titles_and_links(self):
        for text in ("The naïve café grew.", "α β γ δ", "The nai\u0308ve cafe\u0301 grew."):
            counts = self.check("# **Biology** matters!\n\n## Results\n" + text, max_main_words=4)
            self.assertEqual(counts["main_body_words"], 4)
            self.assertEqual(counts["title_chars"], 16)
            self.assertFalse(self.errors, self.errors)
        counts = self.check(
            "## Results\n![Test](x.png) We saw [color](y.png).\n", spelling="uk", max_main_words=1,
        )
        self.assertEqual(counts["main_body_words"], 3)
        self.assertIn("US spelling", self.errors)
        self.assertIn("hard cap", self.errors)
        counts = self.check(
            "## Results\nGWAS\nCatalog [variant][x] ![color](color.png)\n\n[x]: color.png\n",
            spelling="uk", max_main_words=3,
        )
        self.assertEqual(counts["main_body_words"], 3)
        self.assertFalse(self.errors, self.errors)

    def test_images_still_declare_anchors_and_link_labels_remain_visible(self):
        self.check(
            "## Results\n\n![Fig. 1](a.png) See Fig. 1 and Fig. 2.\n"
            "Literal \x60![Fig. 2](b.png)\x60. [TODO check](details.md)\n"
        )
        self.assertNotIn("Fig. 1", self.errors)
        self.assertIn("Fig. 2", self.errors)
        self.assertIn("TODO check", self.errors)

    def test_heading_aliases_and_dotted_ranges(self):
        for heading in ("Materials & Methods", "STAR★Methods"):
            counts = self.check(
                f"## Results\nOne word.\n\n  ## {heading}\nTwelve extra words.\n",
                max_main_words=2,
            )
            self.assertEqual(counts["main_body_words"], 2)
        self.check("See Supplementary Note 2.4–2.1.", supp="## Supplementary Note 2\n")
        self.assertIn("Reversed", self.errors)
