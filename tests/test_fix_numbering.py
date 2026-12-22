"""Semantic renumbering tests. Every refusal must leave all inputs unchanged."""

import re
import tempfile
import unittest
from pathlib import Path

from test_manuscript_studio import preview_fixture, run_cli

ORDER = "See Supplementary Table 2 then Supplementary Table 1.\n\n"
BIB = "\n\n## References\n\n1. Alpha\n\n2. Beta\n"


def captions(n=2):
    return "\n\n".join(f"**Supplementary Table {i} | Data {i}.**" for i in range(1, n+1))


class Numbering(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.d = self.root / "main.md"
        self.s = self.root / "supp.md"
        self.r = self.root / "refs.md"

    def snapshots(self):
        return {file.name: file.read_bytes() for file in self.root.glob("*.md")}

    def apply(self, *args, fail=False):
        cmd = ["renumber", "--draft", str(self.d), "--json", *map(str, args)]
        before = self.snapshots()
        result = preview_fixture(*cmd)
        self.assertEqual(result.returncode, int(fail), result.stderr + result.stdout)
        if fail:
            self.assertTrue(result.stderr)
            self.assertEqual(before, self.snapshots())
            return
        once = self.snapshots()
        again = preview_fixture(*cmd)
        self.assertEqual(again.returncode, 0, again.stderr + again.stdout)
        self.assertEqual(once, self.snapshots())

    def test_lists_order_wrap_and_repetitions(self):
        self.s.write_text(captions(), encoding="utf-8")
        self.d.write_text(ORDER + "Alpha and Beta in Supplementary Tables 1\nand 2, respectively.\n"
                          "Compare Supplementary Tables 1, 2, and 1.", encoding="utf-8")
        self.apply("--supp", self.s)
        self.assertIn("Tables 2\nand 1, respectively.", self.d.read_text(encoding="utf-8"))
        self.assertIn("Tables 2, 1, and 2.", self.d.read_text(encoding="utf-8"))

    def test_long_ranges(self):
        for n in (51, 52):
            self.s.write_text(captions(n), encoding="utf-8")
            self.d.write_text(ORDER + f"See Supplementary Tables 1–{n}.", encoding="utf-8")
            self.apply("--supp", self.s)
            self.assertIn(f"Tables 2, 1, and 3–{n}.", self.d.read_text(encoding="utf-8"))
            self.assertFalse(self.s.read_bytes().endswith(b"\n"))

    def test_unsafe_continuations(self):
        self.s.write_text(captions(), encoding="utf-8")
        for spec in ("Tables S2/S1", "Supplementary Tables 2a and 1b", "Supplementary Tables 2–1",
                     "Supplementary Tables 1 versus 2", "Supplementary Tables 1, or 2",
                     "Supplementary Tables 1 and **2**", "Supplementary Tables 1, 2a",
                     "Supplementary Tables 1 **and** 2"):
            with self.subTest(spec=spec):
                self.d.write_text(ORDER + "See " + spec + ".", encoding="utf-8")
                self.apply("--supp", self.s, fail=True)

    def test_rendered_caption_source_and_body_travel_together(self):
        self.d.write_text(ORDER + "Alpha and Beta in Supplementary Tables 1\nand 2, respectively.\n"
                          "\n$$\nR_{[1]} = 4 + 8\n$$\n\n    print([1])\n", encoding="utf-8")
        original = self.d.read_bytes()
        for commented in [(True, True), (False, True), (True, False)]:
            self.d.write_bytes(original)
            parts = []
            for n, marked in enumerate(commented, 1):
                source = f"<!-- source {n} -->\n\n" if marked else ""
                parts.append(f"**Supplementary Table {n} | Data {n}.**\n\n{source}| x |\n|---|\n| v-{n} |")
            self.s.write_text("\n\n".join(parts), encoding="utf-8")
            self.apply("--supp", self.s)
            self.assertEqual(self.s.read_text(encoding="utf-8"), parts[1].replace("Table 2", "Table 1")
                             + "\n\n" + parts[0].replace("Table 1", "Table 2"))
            self.assertIn("R_{[1]} = 4 + 8", self.d.read_text(encoding="utf-8"))
            self.assertIn("    print([1])", self.d.read_text(encoding="utf-8"))

    def test_comment_table_footnote(self):
        self.d.write_text(ORDER, encoding="utf-8")
        self.s.write_text("\n\n".join(
            f"{caption}\n\n<!-- source {i} -->\n\n| x |\n|---|\n| value-{i} |\n\n[^x{i}]: comment {i}"
            for i, caption in enumerate(captions().split("\n\n"), 1)
        ), encoding="utf-8")
        self.apply("--supp", self.s)
        for block in self.s.read_text(encoding="utf-8").split("**Supplementary Table ")[1:]:
            n = int(re.search(r"Data (\d+)", block).group(1))
            self.assertIn(f"| value-{n} |", block)
            self.assertIn(f"[^x{n}]: comment {n}", block)
            self.assertEqual(block.count("value-"), 1)

    def test_blank_child_and_lowercase_sections(self):
        self.d.write_text("See Note S2 then Note S1. See Section 1.1.\n\n## Results in section 2.1\n", encoding="utf-8")
        self.s.write_text("- Note S1\n- Note S2\n\n   Child of Beta\n\n"
                          "## Note S1\n\n### 1.1 Alpha\n\n## Note S2\n\n### 2.1 Beta", encoding="utf-8")
        self.apply("--supp", self.s)
        self.assertIn("- Note S1\n\n   Child of Beta", self.s.read_text(encoding="utf-8"))
        self.assertIn("## Results in section 1.1", self.d.read_text(encoding="utf-8"))
        self.d.write_text("See Note S2 then Note S1. Supplementary Notes 1.1–2.1.", encoding="utf-8")
        self.apply("--supp", self.s, fail=True)

    def test_trailing_code_and_link_targets(self):
        protected = ("    print([1])\n\n> ~~~\n> demo [1]\n> ~~~\n\n"
                     "One \x60multi\n[1]\x60.\n\n[fig]: <stats[1].pdf>\n\n"
                     "<img src=\"stats[1].pdf\"> and \\[1] and [foo](\nstats[1].pdf)")
        self.d.write_text("See [2] then [1].\n\n" + protected + BIB, encoding="utf-8")
        self.apply("--citations")
        self.assertIn(protected, self.d.read_text(encoding="utf-8"))
        self.assertIn("See [1] then [2].", self.d.read_text(encoding="utf-8"))

    def test_ambiguous_link_and_dual_bib(self):
        self.d.write_text("See [2] then [1].\n\nUse [1][] here.\n\n[1]: <stats[1].pdf>" + BIB, encoding="utf-8")
        self.apply("--citations", fail=True)
        self.d.write_text("See [2] then [1]." + BIB, encoding="utf-8")
        self.r.write_text(BIB, encoding="utf-8")
        self.apply("--refs", self.r, fail=True)
        self.d.write_text("See [2] then [1].\n\n## References\n", encoding="utf-8")
        self.apply("--refs", self.r)
        self.assertIn("1. Beta", self.r.read_text(encoding="utf-8"))

    def test_long_cite_and_raw_bib(self):
        self.d.write_text("See [1–51, 52].\n", encoding="utf-8")
        self.r.write_text("\n".join(f"{i}. A{i}" for i in range(1,53)), encoding="utf-8")
        self.apply("--refs", self.r)
        self.d.write_text("See [2] then [1].\n", encoding="utf-8")
        self.r.write_text("1.   Alpha\n\n   Spaced\n\n2.  Beta", encoding="utf-8")
        self.apply("--refs", self.r)
        self.assertEqual(self.r.read_text(encoding="utf-8"), "1.  Beta\n\n2.   Alpha\n\n   Spaced")

    def test_citations_after_moving_captions(self):
        self.d.write_text(ORDER + "**Supplementary Table 1 | Alpha.** [1]\n\n"
                          "**Supplementary Table 2 | Beta.** [2]" + BIB, encoding="utf-8")
        self.apply()
        self.assertIn("Table 1 | Beta.** [1]", self.d.read_text(encoding="utf-8"))
        self.assertIn("1. Beta", self.d.read_text(encoding="utf-8"))

    def test_cross_file_links_heading_six(self):
        self.d.write_text("See [Note S2](refs.md#note-s2) before [Note S1](supp.md#note-s1).", encoding="utf-8")
        self.s.write_text("###### Note S1", encoding="utf-8")
        self.r.write_text("###### Note S2", encoding="utf-8")
        self.apply("--supp", self.s, "--supp", self.r)
        self.assertIn("[Note S1](refs.md#note-s1)", self.d.read_text(encoding="utf-8"))
        self.assertEqual(self.r.read_text(encoding="utf-8"), "###### Note S1")
        self.d.write_text("See Note S2 before Note S1.\n\n<a href=\"#note-s2\">See</a>", encoding="utf-8")
        self.apply("--supp", self.s, "--supp", self.r, fail=True)

    def test_sequential_missing_duplicate(self):
        self.d.write_text("See Table S1.", encoding="utf-8")
        self.s.write_text(captions(1), encoding="utf-8")
        self.r.write_text(captions(1), encoding="utf-8")
        self.apply("--supp", self.s, "--supp", self.r, fail=True)
        self.d.write_text("See Table S1 then Table S2.", encoding="utf-8")
        self.apply("--supp", self.s, fail=True)

    def test_in_that_order(self):
        self.d.write_text("See [2] then [1].\n\nAlpha and Beta [1, 2] in that order." + BIB, encoding="utf-8")
        self.apply("--citations")
        self.assertIn("Alpha and Beta [2, 1] in that order.", self.d.read_text(encoding="utf-8"))

    def test_pandoc_div_does_not_detach_table(self):
        self.d.write_text(ORDER, encoding="utf-8")
        one, two = captions().split("\n\n")
        self.s.write_text(one + "\n\n| x |\n|---|\n| alpha |\n\n" + two +
                          "\n\n::: {#tbl-Beta}\n\n| x |\n|---|\n| beta |\n\n:::\n", encoding="utf-8")
        self.apply("--supp", self.s)
        self.assertIn("Data 2.**\n\n::: {#tbl-Beta}", self.s.read_text(encoding="utf-8"))

    def test_plos_fragments(self):
        for suffix, noun in [("Text", "Note"), ("Table", "Table")]:
            slug = suffix.lower()
            self.d.write_text(f"See {noun} S2 before {noun} S1. [Details](supp.md#s1-{slug})", encoding="utf-8")
            self.s.write_text(f"## S1 {suffix}\n\nAlpha\n\n## S2 {suffix}\n\nBeta [more](#s1-{slug})", encoding="utf-8")
            self.apply("--supp", self.s)
            self.assertIn(f"(supp.md#s2-{slug})", self.d.read_text(encoding="utf-8"))
            self.assertIn(f"## S2 {suffix}\n\nAlpha", self.s.read_text(encoding="utf-8"))
            self.assertIn(f"(#s2-{slug})", self.s.read_text(encoding="utf-8"))

    def test_explicit_sequence(self):
        self.d.write_text(ORDER + "Find them in Supplementary Tables 1, 2, and 3 in that sequence.", encoding="utf-8")
        self.s.write_text(captions(3), encoding="utf-8")
        self.apply("--supp", self.s)
        self.assertIn("Tables 2, 1, and 3 in that sequence.", self.d.read_text(encoding="utf-8"))
