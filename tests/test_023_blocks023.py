"""Physical renumbering must not transfer data or attachments between owners."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_manuscript_studio import preview_fixture, run_cli

import ms_renumber as renumber


CAPTIONS = "**Supplementary Table 1 | Alpha.**\n\n**Supplementary Table 2 | Beta.**"
TABLES = "See Supplementary Table 2 before Supplementary Table 1."
NOTES = "See Supplementary Note 2 before Supplementary Note 1."


class PhysicalOrder(unittest.TestCase):
    def rewrite(self, text, supplement):
        with tempfile.TemporaryDirectory() as td:
            main = Path(td) / "main.md"
            supp = Path(td) / "supp.md"
            main.write_text(text, encoding="utf-8")
            supp.write_text(supplement, encoding="utf-8")
            once = None
            for _ in range(2):
                run = preview_fixture("renumber", "--draft", str(main), "--supp", str(supp), "--json")
                self.assertEqual(run.returncode, 0, run.stderr + run.stdout)
                pair = main.read_bytes(), supp.read_bytes()
                if once is not None:
                    self.assertEqual(once, pair)
                once = pair
            return main.read_text(encoding="utf-8"), supp.read_text(encoding="utf-8")

    def test_identity_data_code_and_ranked_bullets_are_byte_stable(self):
        src = ("See Supplementary Table 1 then Supplementary Table 2. See Table 1.\n\n"
               "**Table 1 | Blank sources repeat the previous source.**\n\n"
               "| Source | Reading | Hits |\n|---|---|---|\n"
               "| Supplementary Table 2 | Primary | 9 |\n"
               "| Supplementary Table 1 | Primary | 6 |\n| | Repeat | 5 |\n\n"
               "In decreasing yield\n\n- Supplementary Table 2\n- Supplementary Table 1\n\n"
               "Example `sample\n| Supplementary Table 2 | 9 |\n| Supplementary Table 1 | 6 |`.")
        self.assertEqual(self.rewrite(src, CAPTIONS), (src, CAPTIONS))

    def test_data_references_renumber_without_reranking(self):
        data = ("\n\n**Table 1 | Ranked.**\n\n| Source | Yield |\n|---|---|\n"
                "| Supplementary Table 1 | 90% |\n| Supplementary Table 2 | 10% |")
        main, _ = self.rewrite(TABLES + " See Table 1." + data, CAPTIONS)
        self.assertTrue(main.endswith("| Supplementary Table 2 | 90% |\n| Supplementary Table 1 | 10% |"))

    def test_image_source_and_table_follow_caption(self):
        for image in ["![Alpha](a.svg)\n", ""]:
            a = image + "**Supplementary Table 1 | Alpha.**"
            b = ("![Beta](b.svg)\n**Supplementary Table 2 | Beta.**\n\n"
                 "<!-- Beta source -->\n\n| Value |\n|---|\n| Beta |")
            _, result = self.rewrite(TABLES, a + "\n\n" + b)
            self.assertEqual(result, b.replace("Table 2", "Table 1") + "\n\n" + a.replace("Table 1", "Table 2"))

    def test_unresolved_boundaries_are_left_in_place(self):
        a, b = CAPTIONS.split("\n\n")
        for lead in ("<!-- source for Alpha -->\n\n", "![Alpha](a.svg)\n\n",
                     "<img src='alpha.svg'>\n", "[![Alpha](a.svg)](elsewhere)\n",
                     "| Result |\n|---|\n| Alpha |\n\n"):
            with self.subTest(lead=lead):
                _, result = self.rewrite(TABLES, lead + CAPTIONS)
                self.assertEqual(result, lead + a.replace("Table 1", "Table 2") +
                                 "\n\n" + b.replace("Table 2", "Table 1"))

    def test_heading_blocks_stay_under_their_divs(self):
        a = "::: {#alpha}\n\n## Supplementary Note 1 | Alpha\n\nAlpha.\n\n:::"
        b = "::: {#beta}\n\n## Supplementary Note 2 | Beta\n\nBeta.\n\n:::"
        _, result = self.rewrite(NOTES, a + "\n\n" + b)
        self.assertEqual(result, a.replace("Note 1", "Note 2") + "\n\n" + b.replace("Note 2", "Note 1"))

    def test_positive_indexes_and_negative_lookalikes(self):
        head = "## Index of Supplementary Tables\n\n| Table | Title |\n|---|---|\n"
        rows = "| Supplementary Table 2 | Z |\n| Supplementary Table 1 | X |"
        bullet = "## Contents\n\n- Supplementary Table 2\n- Supplementary Table 1"
        for source in (head + rows, bullet):
            after, changed = renumber._reorder_family_blocks_in_text(source, "supp_table")
            self.assertTrue(changed)
            self.assertEqual(after.splitlines()[-2:], source.splitlines()[-2:][::-1])
            self.assertFalse(after.endswith("\n"))
        for source in (
            head + rows + "\n| | Follow-up |", head.replace("Title", "Yield") + rows,
            "## Results\n\n**Table 1 | Ranked.**\n\n" + (head + rows).split("\n\n")[1].replace(
                "Supplementary Table 2", "**Supplementary Table 2**").replace(
                "Supplementary Table 1", "**Supplementary Table 1**"),
            bullet + "\n\n  - Child of the second item", bullet.replace("- Supplementary Table 2",
                                                                        "<!-- Beta -->\n- Supplementary Table 2"),
            bullet.replace("Contents", "Results"), "```md\n" + head + rows + "\n```",
            "## Index\n\nStart `sample\n" + (head + rows).split("\n\n")[1] + "`.",
        ):
            with self.subTest(source=source):
                self.assertEqual(renumber._reorder_family_blocks_in_text(source, "supp_table"), (source, False))

    def test_nested_captions_move_only_with_their_own_section(self):
        def section(n, t, label):
            return (f"## Supplementary Note {n} | {label}\n\n"
                    f"### Nested {label}\n\n"
                    f"![{label}]({label}.svg)\n**Supplementary Table {t} | {label}.**\n\n"
                    f"| Value |\n|---|\n| {label} |")

        src = section(1, 1, "Alpha") + "\n\n" + section(2, 2, "Beta")
        _, output = self.rewrite(NOTES + " See Supplementary Table 1 then Supplementary Table 2.", src)
        self.assertEqual(output, section(1, 2, "Beta") + "\n\n" + section(2, 1, "Alpha"))

    def test_unheaded_index_retains_line_endings_and_ordered_children_stay_put(self):
        head = "| Table | Name |\r\n|---|---|\r\n"
        a = "| **Supplementary Table 2** | Alpha |"
        b = "| **Supplementary Table 1** | Beta |"
        after, changed = renumber._reorder_family_blocks_in_text(head + a + "\r\n" + b, "supp_table")
        self.assertTrue(changed)
        self.assertEqual(after, head + b + "\r\n" + a)
        child = "**Supplementary Note 2 | Alpha.**\n\n**Supplementary Note 1 | Beta.**\n\n### 1.1 Child"
        self.assertEqual(renumber._reorder_family_blocks_in_text(child, "supp_note"), (child, False))

    def test_figure_after_last_note_keeps_its_image(self):
        src = ("## Supplementary Note 2 | Alpha\n\n## Supplementary Note 1 | Beta\n\n"
               "![Other](figure.svg)\n## Figure 1 | Separate evidence")
        self.assertEqual(renumber._reorder_family_blocks_in_text(src, "supp_note"), (src, False))

    def test_readback_detects_transferred_data_even_when_ids_are_intact(self):
        a, b = CAPTIONS.split("\n\n")
        src = a + "\n\n| Alpha |\n\n" + b + "\n\n| Beta |"
        damaged = b + "\n\n| Alpha |\n\n" + a + "\n\n| Beta |"
        with patch.object(renumber, "_reorder_bold_caption_blocks_in_text", return_value=damaged):
            self.assertEqual(renumber._reorder_family_blocks_in_text(src, "supp_table"), (src, False))


if __name__ == "__main__":
    unittest.main()
