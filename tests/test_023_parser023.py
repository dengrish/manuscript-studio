"""Public scanner projections must agree with the source that can be changed."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared" / "scripts"))
from ms_core import (
    BRACKET_CITE_RE, check_unclosed_blocks, collect_link_ref_labels, extract_figure_placeholders,
    iter_images, mask_spans, scan_markdown, unmask_spans, visible_link_text,
)


class ScannerBoundaries(unittest.TestCase):
    def assert_citations(self, text, expected):
        scan = scan_markdown(text)
        self.assertEqual(check_unclosed_blocks(*scan, "draft.md"), [])
        refs = collect_link_ref_labels(scan[0])
        found = []
        for ln in scan[0]:
            if ln.is_opaque or ln.in_refs:
                continue
            prose, _ = mask_spans(ln.prose_text, defined_link_refs=refs)
            masked, saved = mask_spans(
                ln.text, defined_link_refs=refs, mask_comments=True,
                protected_spans=ln.protected_spans, starts_in_comment=ln.starts_in_comment,
            )
            self.assertEqual(unmask_spans(masked, saved), ln.text)
            self.assertEqual(BRACKET_CITE_RE.findall(prose), BRACKET_CITE_RE.findall(masked))
            found.extend(BRACKET_CITE_RE.findall(masked))
        self.assertEqual(found, expected)
        return scan[0]

    def test_indented_continuation_after_prose_vs_blank(self):
        for indent in ("\t", "    ", "       "):
            text = "We found\n" + indent + "a loss [19].\n\n" + indent + "literal [23]."
            lines = self.assert_citations(text, ["19"])
            self.assertFalse(lines[1].in_fence)
            self.assertTrue(lines[3].is_listing)
            self.assertFalse(lines[3].is_fence_delimiter)

    def test_list_fence_containers(self):
        for prefix, continuation in (("- ", "  "), ("1. ", "   "), ("> - ", ">   "),
                                      ("- > ", "  > "), ("* 1. ", "     ")):
            fence = prefix + "~~~py\n" + continuation + "[1]\n" + continuation + "~~~\n"
            lines = self.assert_citations(fence + "\n[9]\n\n" + fence, ["9"])
            self.assertEqual([x.is_fence_delimiter for x in lines[:3]], [True, False, True])
        self.assert_citations("- ~~~py\n  [1]\n\nOutside [9].", ["9"])
        self.assert_citations("- text\n\n    [9]\n\n      [1]", ["9"])

    def test_definition_must_be_complete_and_begin_a_block(self):
        text = ("Smith\n[2]: estimates differed [7].\n\n[TODO]: color [9].\n\n"
                "Paragraph\n[3]: data.pdf\n\n[3] [2]. [ATP][CITE]\n\n"
                "[4]:\n  <my data (1).pdf>\n  \"Index [5]\"\n"
                "[x]: path(1).png 'also [6]'\n\n[4] [view][x] [7]")
        lines = self.assert_citations(text, ["2", "7", "9", "3", "3", "2", "7"])
        self.assertEqual(collect_link_ref_labels(lines), {"4", "x"})
        self.assertEqual(sum(ln.in_definition for ln in lines), 4)
        self.assertIn("[CITE]", mask_spans("[ATP][CITE]")[0])
        self.assertNotIn("[CITE]", mask_spans("[ATP][CITE]", defined_link_refs={"cite"})[0])

    def test_reference_title_may_wrap_but_may_not_swallow_a_paragraph(self):
        self.assert_citations('[1]: data.md "caption\ncontinued [2]"\n\nSee [1] and [3].', ["3"])
        self.assert_citations('[1]: data.md "incomplete\n\nVisible [2].', ["1", "2"])

    def test_metadata_dollars_do_not_pair_across_live_citations(self):
        self.assert_citations("[a](price$USD.md) [2] [b](cost$x.csv) https://site/a$$b [3]", ["2", "3"])

    def test_labels_keep_measurements_but_never_hidden_ids(self):
        line = "Read [23][1], [4](<data>), [five](a(34).pdf) and [6]."
        self.assertEqual(visible_link_text(line, {"1"}), "Read 23, 4, five and [6].")
        padded = visible_link_text(line, {"1"}, padded=True)
        self.assertEqual(len(padded), len(line))
        self.assertEqual(padded.index("23"), line.index("23"))
        self.assertNotIn("34", padded)
        self.assertEqual(self.assert_citations("[23](\n  <data[1].tsv>) [2]", ["2"])[0].numeric_text, "23")
        self.assert_citations(line + "\n\n[1]: x.pdf", ["6"])

    def test_only_real_images_are_reported(self):
        text = ("[![Fig. 1][z]](proof.pdf)\n![Fig. 2](<chart (2).png> \"x\")\n"
                "![Fig. 3](\n  chart(3).png \"text\")\n![Fig. 4][absent]\n"
                "[doc](doc.md \"![Fig. 5](fake)\")\n<code>![Fig. 6](fake)</code>\n"
                "\x60span\n![Fig. 7](fake)\nend\x60\n\\![Fig. 8](fake)\n\n[z]: real.png")
        self.assertEqual(list(iter_images(scan_markdown(text)[0])), [
            (1, "Fig. 1", "real.png"), (2, "Fig. 2", "chart (2).png"), (3, "Fig. 3", "chart(3).png"),
        ])

    def test_display_edges_and_comment_state(self):
        text = ("Before [ 1 ] $$ x=[2]\n[3]\n [4] $$ <!-- hide [5]\n"
                "--> [6] $$ a=[7] $$ [8].\n[doc](doc.pdf \"<!--\") [9].")
        lines = self.assert_citations(text, ["1", "6", "8", "9"])
        self.assertIn("x=[2]", lines[0].numeric_text)
        self.assertNotIn("[2]", lines[0].prose_text)
        self.assertTrue(lines[2].ends_in_comment)

    def test_dollars_and_prices(self):
        self.assert_citations(r"$C=\$5$, [9] then ($p < 0.05$).", ["9"])
        self.assert_citations("$2 x \\in [1,2]$ and $2 x \\in\n[3,4]$ [5].", ["5"])
        self.assert_citations(r"Price $500[2] (max=$1,000[1]). $2(x+1) [3]$.", ["2", "1"])
        self.assert_citations(r"\\$[1]$ [2] \$ [3]", ["2", "3"])

    def test_reference_sections_exit_on_visible_titles_and_footnotes(self):
        self.assert_citations("# Bibliography-based work\n## Results\n[1]\n## References\n[2] Source\n\n"
                              "Methods for CO<sub>2</sub>\n---\n[3]\n## References\n1. Source\n"
                              "$$\n---\n$$\n[4] Local\n[^note]: See [5].", ["1", "3", "5"])
        self.assert_citations("## References\n[1] local\n---\n[2]\n## Methods References\n[3] local", ["2"])

    def test_placeholder_delimiters_and_wrapped_title(self):
        start = "<!-- FIGURE-PLACEHOLDER: Fig. 1 -->"
        end = "<!-- /FIGURE-PLACEHOLDER -->"
        title = "**Fig. 1 | Results for\n{{N}} adults.**\n"
        scan = scan_markdown(start + "\n" + title + "- **Panel a:** [TODO]\n" + end)
        figures, covered, legend = extract_figure_placeholders(scan[0], "draft")
        self.assertEqual(covered, {1, 2, 3, 4, 5})
        self.assertEqual(legend, {2, 3})
        self.assertIn("{{N}}", figures[0]["title"])
        scan = scan_markdown(start + "\n- **Panel a:**\n[9]\n" + start.replace("1", "2")
                             + "\n- **Panel b:**\n" + end)
        figures, covered, _ = extract_figure_placeholders(scan[0], "draft")
        self.assertEqual([x["panels"] for x in figures], [["a"], ["b"]])
        self.assertNotIn(3, covered)
        self.assertIn("Nested", str(check_unclosed_blocks(*scan, "draft.md")))
        self.assertIn("Unmatched", str(check_unclosed_blocks(*scan_markdown(end), "draft.md")))
        fake = "Sample <code>" + start + "</code> [1].\n\nThen <code>" + end + "</code>."
        self.assertFalse(extract_figure_placeholders(self.assert_citations(fake, ["1"]), "draft")[0])


if __name__ == "__main__":
    unittest.main()
