"""Bibliography ownership, protected rows and the identity of citing notes."""
import json
from pathlib import Path
import tempfile
import unittest

from test_manuscript_studio import preview_fixture, run_cli

PROSE = "# Study\n\nSee [2] then [1].[^n]\n\n"
BIB = "## References\n\n1. Alpha.\n2. Beta.\n"
SWAPPED = "## References\n\n1. Beta.\n2. Alpha.\n"


class BibliographyOwnership(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)

    def inputs(self, draft, *, refs=None, supp=None):
        self.args = ["--json"]
        self.paths = {}
        for role, body in (("draft", draft), ("refs", refs), ("supp", supp)):
            if body is not None:
                path = self.paths[role] = self.root / (role + ".md")
                path.write_bytes(body.encode("utf-8"))
                self.args.extend(["--" + role, str(path)])

    def snapshot(self):
        return {k: v.read_bytes().decode("utf-8") for k, v in self.paths.items()}

    def renumber(self, *, reject=""):
        before = self.snapshot()
        result = preview_fixture("renumber", *self.args, "--citations")
        if reject:
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn(reject, result.stderr)
            self.assertEqual(before, self.snapshot())
            return
        self.assertEqual(result.returncode, 0, result.stderr)
        once = self.snapshot()
        again = preview_fixture("renumber", *self.args, "--citations")
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertEqual(once, self.snapshot())
        self.preflight()
        return once

    def preflight(self, *, reject=""):
        result = run_cli("preflight", *self.args)
        self.assertEqual(result.returncode, int(bool(reject)), result.stderr + result.stdout)
        blockers = json.loads(result.stdout)["HARD_INVARIANTS"]["blockers"]
        if reject:
            self.assertIn(reject, "\n".join(blockers))

    def test_external_preamble_and_bibliography_have_separate_numbering(self):
        intro = "# Inclusion criteria\n\n1. Screen.\n2. Validate.\n\n---\n\n"
        for heading in ("## References", "References\n----------"):
            with self.subTest(heading=heading):
                self.inputs(PROSE, refs=intro + BIB.replace("## References", heading))
                data = self.renumber()
                self.assertEqual(data["refs"], intro + SWAPPED.replace("## References", heading))
                self.assertEqual(data["draft"], PROSE.replace("[2] then [1]", "[1] then [2]"))

    def test_footnotes_do_not_move_with_entries(self):
        foot = "\n[^n]: Alpha is ref. [1]. Beta is ref. [2].\n"
        si = "# SI\n\nSee [1] and [2].[^n]\n\n## Supplementary References\n\n- **[S1]** Local.\n"
        self.inputs(PROSE + BIB + foot, supp=si + foot)
        before = str(self.root / "before")
        snap = run_cli("snapshot", "--files", *(str(p) for p in self.paths.values()), "--out", before)
        self.assertEqual(snap.returncode, 0, snap.stderr)
        data = self.renumber()
        audit = run_cli("audit-diff", "--before", before, *self.args, "--strict-crossrefs", "--strict-no-numeric-change")
        self.assertEqual(audit.returncode, 0, audit.stderr + audit.stdout)
        corrected = "\n[^n]: Alpha is ref. [2]. Beta is ref. [1].\n"
        self.assertTrue(data["draft"].endswith(SWAPPED + corrected))
        self.assertEqual(data["supp"], si.replace("[1] and [2]", "[2] and [1]") + corrected)
        self.inputs(PROSE + BIB + foot.replace("[2]", "[8]"))
        self.preflight(reject="missing from References: [8]")
        for source in (BIB, BIB.split("\n\n")[1]):
            with self.subTest(source=source):
                self.inputs(PROSE, refs=source + foot)
                data = self.renumber()
                self.assertTrue(data["refs"].endswith("1. Beta.\n2. Alpha.\n" + corrected))

    def test_values_inside_protected_blocks_never_define_entries(self):
        math = "$$\n[0] = \\varnothing\n2. x = y\n$$\n"
        text = "## References and Notes\n\n1. Derivation.\n" + math + "2. Beta.\n"
        self.inputs(PROSE + text)
        data = self.renumber()
        self.assertTrue(data["draft"].endswith("1. Beta.\n2. Derivation.\n" + math))
        self.inputs(PROSE + BIB.replace("2. Beta.\n", "2. Derivation.\n\n" + math))
        data = self.renumber()
        self.assertTrue(data["draft"].endswith("1. Derivation.\n\n" + math + "2. Alpha.\n"))
        si = "# SI\n\nSee [1].\n\n## Supplementary References\n\n- **[S1]** Local.\n" + math
        self.inputs(PROSE + BIB, supp=si)
        self.assertEqual(self.renumber()["supp"], si.replace("See [1]", "See [2]"))

    def test_citing_notes_change_or_decline_without_corruption(self):
        note = "## References and Notes\n\n1. Alpha.\n2. Details in ref. [1].\n"
        self.inputs(PROSE + note)
        self.renumber(reject="nested citation")
        self.inputs(PROSE + note.replace("[1]", "[3]") + "3. Other.\n")
        self.assertIn("1. Details in ref. [3].", self.renumber()["draft"])
        self.inputs(PROSE + note.replace("[1]", "[7]"))
        self.preflight(reject="Invalid or missing nested reference [7]")
        self.inputs(PROSE, refs=note)
        self.renumber(reject="nested citation")
        self.inputs(PROSE + BIB, supp="## Supplementary References\n\n- **[S1]** See [1].\n")
        self.renumber(reject="nested citation")
        self.inputs(PROSE + note.replace("ref. [1]", "`ref. [1]`"))
        self.assertIn("1. Details in `ref. [1]`.", self.renumber()["draft"])

    def test_literal_continuations_keep_their_parent(self):
        for style in ("[{}]", "{}.", "**{}.**"):
            with self.subTest(style=style):
                literal = "First.\nExplain `sample\n[1] = 2`.\n"
                self.inputs(PROSE + "## References\n\n" + style.format(1) + " " + literal + style.format(2) + " Beta.\n")
                data = self.renumber()
                self.assertTrue(data["draft"].endswith(style.format(1) + " Beta.\n" + style.format(2) + " " + literal))

    def test_bracket_entry_cannot_change_a_shortcut_link(self):
        refs = "[1]: https://example.org/source\n\n## References\n\n[1] Alpha.\n[2] Beta.\n"
        self.inputs(PROSE, refs=refs)
        self.renumber(reject="would change a Markdown link")
        self.inputs(PROSE, refs=refs.replace("[1]:", "[alpha]:"))
        self.assertIn("[1] Beta.\n[2] Alpha.", self.renumber()["refs"])

    def test_years_and_invalid_zero_are_not_compressed(self):
        refs = "1. Smith. Lancet.\n2024. Article.\n2. Beta.\n"
        self.inputs(PROSE, refs=refs)
        self.renumber(reject="Ambiguous publication year")
        self.inputs(PROSE, refs=refs + "2025. Second date.\n")
        self.preflight(reject="Ambiguous publication year")
        self.renumber(reject="Ambiguous publication year")
        self.inputs(PROSE, refs=refs.replace("2024.", "  2024."))
        self.assertEqual(self.renumber()["refs"], "1. Beta.\n2. Smith. Lancet.\n  2024. Article.\n")
        self.inputs(PROSE + BIB + "0. Missing identifier.\n")
        self.renumber(reject="Invalid reference number 0")

    def test_cannot_join_numbering_namespaces_accidentally(self):
        self.inputs(PROSE + BIB + "\n---\n\n## Methods References\n\n1. Duplicate.\n")
        self.preflight(reject="Duplicate reference number 1")
        self.renumber(reject="Multiple References sections")
        self.inputs(PROSE + "## References\n\nSee external REFERENCES.md.", refs="## References\n")
        self.preflight(reject="Empty References")
        self.inputs(PROSE + BIB, refs="3. More.\n")
        self.preflight(reject="Multiple numbered bibliography sources")
        self.renumber(reject="both supply bibliographies")
        self.inputs(PROSE, refs=BIB + "\n## Appendix\n\n## Methods References\n\n1. Duplicate.\n")
        self.renumber(reject="Multiple References sections")
