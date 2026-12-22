"""Public preflight behavior for Markdown evidence, images and figure placeholders."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from test_manuscript_studio import run_cli
from ms_manuscript import run_preflight_analysis


class TestPreflightEvidence(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.draft = self.root / "draft.md"

    def check(self, body, *, strict=True, supp=(), refs=None, **options):
        self.draft.write_text("# Study\n\n## Results\n\n" + body + "\n", encoding="utf-8")
        result = run_preflight_analysis(self.draft, list(supp), refs, strict_crossrefs=strict, **options)
        self.errors = " ".join(result["HARD_INVARIANTS"]["blockers"])
        self.advice = " ".join(result["HARD_INVARIANTS"]["warnings"])
        return result

    def test_definitions_must_be_complete_and_start_a_block(self):
        refs = "\n\n## References\n\n1. Source."
        for sep in (" ", "\n"):
            self.check("We extended Smith" + sep + "[2]: estimates differed [7]. [TODO fix]\n\n"
                       "We replicated [2]." + refs)
            self.assertIn("missing from References: [2, 7]", self.errors)
            self.assertIn("[TODO fix]", self.errors)
        self.check("[TODO]: color this panel and cite [9] in Fig. 8." + refs,
                   spelling="uk", max_main_words=1)
        for message in ("[TODO]", "Fig. 8", "missing from References: [9]", "hard cap", "US spelling"):
            self.assertIn(message, self.errors)
        self.check("Read [ATP][CITE].")
        self.assertIn("[CITE]", self.errors)
        self.check("Read [ATP][CITE] and [2].\n\n[CITE]: reference.pdf\n"
                   '[2]:\n  <local document.pdf>\n  "color [TODO] [7] Fig. 9"' + refs, spelling="uk")
        self.assertFalse(self.errors, self.errors)

    def test_bibliography_scope(self):
        self.draft.write_text("# Bibliography-based results\n\n## Results\n\nFig. 2 [3] color.\n\n"
                              "## References\n\n1. First.\n\n---\n\n## Methods References\n\n"
                              "1. Second.\n\nMethods for CO<sub>2</sub>\n---\n\nSee [4].\n",
                              encoding="utf-8")
        cp = run_cli("preflight", "--draft", str(self.draft), "--strict-crossrefs", "--spelling", "uk", "--json")
        self.assertEqual(cp.returncode, 1, cp.stderr)
        errors = " ".join(json.loads(cp.stdout)["HARD_INVARIANTS"]["blockers"])
        for message in ("Fig. 2", "missing from References: [3, 4]", "US spelling", "Duplicate reference number 1"):
            self.assertIn(message, errors)

    def test_invalid_images_cannot_supply_a_figure_or_raise_an_asset_warning(self):
        for image in (
            "![Fig. 1][missing]", "![Fig. 1]", "![Fig. 1](fake.png", r"\![Fig. 1](fake.png)",
            '[doc](doc.md "![Fig. 1](fake.png)")', "Example \x60A\n![Fig. 1](fake.png)\nB\x60.",
            "Before <code>![Fig. 1](fake.png)</code> after.", "<!-- ![Fig. 1](fake.png) -->",
            "## References\n\n1. Source. ![Fig. 1](fake.png)",
            'Example \x60A\n:::figure {src="fake.png"}\nB\x60.',
            '[doc](doc.md "![Fig. 1][plot]")\n\n[plot]: fake.png',
        ):
            with self.subTest(image=image):
                self.check("See Fig. 1.\n\n" + image)
                self.assertIn("Fig. 1' has no matching anchor", self.errors)
                self.assertNotIn("Missing local figure", self.advice)

    def test_images_share_validation_and_resolve_per_file(self):
        for image in (
            '![Fig. 1](missing(v1).png "title")',
            '![Figure 1](\n  <missing(v1).png>\n  "title")',
            '![Fig. 1][Plot]\n\n[plot]: missing(v1).png "title"',
            '[![Fig. 1][plot]](readme.md)\n\n[plot]: missing(v1).png',
            '![Fig. 1][]\n\n[Fig. 1]:\n  <missing(v1).png>\n  "title"',
            '![Fig. 1]\n\n[Fig. 1]: missing(v1).png',
        ):
            with self.subTest(image=image):
                self.check("See Fig. 1.\n\n" + image)
                self.assertFalse(self.errors, self.errors)
                self.assertIn("draft.md:7 (missing(v1).png)", self.advice)
        sub = self.root / "supp"
        sub.mkdir()
        (sub / "local (A).png").write_bytes(b"fixture")
        si = sub / "SI.md"
        si.write_text("![Supplementary Fig. S1][plot]\n\n[plot]: local%20(A).png#v1\n", encoding="utf-8")
        self.check("See Supplementary Fig. 1.\n\n[plot]: unrelated.png", supp=[si])
        self.assertFalse(self.errors, self.errors)
        self.assertNotIn("Missing local figure", self.advice)
        self.check("See Fig. 1.\n\n![Fig. 1][plot]", supp=[si])
        self.assertIn("Fig. 1' has no matching anchor", self.errors)

    def test_placeholder_identity_and_panel_scope(self):
        ph = ("<!-- FIGURE-PLACEHOLDER: Fig. 1 -->\n**Figure 1 | Plot.**\n"
              "- **Panel a:** [TODO] ![Fig. 2](never.png)\n"
              "- **Draft legend:** Measurement.\n<!-- /FIGURE-PLACEHOLDER -->")
        self.check("See Fig. 1a, c failed.\n\n" + ph)
        self.assertIn("undefined panel(s) ['c']", self.errors)
        self.assertNotIn("[TODO]", self.errors)
        self.assertNotIn("never.png", self.advice)
        self.check("See Fig. 1a, p < 0.1 and Fig. 1A, E. coli.\n\n" + ph)
        self.assertFalse(self.errors, self.errors)
        wrong = ph.replace("Figure 1", "Figure 2")
        self.check("See Fig. 1a and Fig. 2.\n\n" + wrong)
        self.assertIn("does not match enclosed title 'Fig. 2'", self.errors)
        self.assertIn("Fig. 2' has no matching anchor", self.errors)
        self.check("See Fig. 1a.\n\n" + wrong.replace("Figure 2", "Fig.\n2"))
        self.assertIn("does not match enclosed title 'Fig. 2'", self.errors)
        self.check("See Fig. 1a.\n\n" + wrong, strict=False)
        self.assertFalse(self.errors, self.errors)
        self.assertIn("does not match enclosed title", self.advice)
        for header in ("## References", "## Contents"):
            self.check("See Fig. 1.\n\n" + header + "\n\n" + ph)
            self.assertIn("Fig. 1' has no matching anchor", self.errors)
        si = self.root / "SI.md"
        si.write_text(ph.replace("PLACEHOLDER: Fig. 1", "PLACEHOLDER: Supplementary Fig. 1"), encoding="utf-8")
        self.check("See Supplementary Fig. 1.\n", supp=[si])
        self.assertIn("SI.md line 2", self.errors)
        si.write_text(si.read_text(encoding="utf-8").replace("**Figure 1", "**S1 Fig"), encoding="utf-8")
        self.check("See Supplementary Fig. 1.\n", supp=[si])
        self.assertFalse(self.errors, self.errors)

    def test_missing_explicit_inputs_block_in_the_api_too(self):
        self.check("See Supplementary Fig. 1 [1].", supp=[self.root / "SI.md"], refs=self.root / "refs.md")
        self.assertIn("Supplement file not found", self.errors)
        self.assertIn("References file not found", self.errors)
