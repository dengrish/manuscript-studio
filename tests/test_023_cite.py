"""Ordered citation identities, bracketed measurements and malformed siblings."""
from __future__ import annotations

import itertools
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

from test_manuscript_studio import preview_fixture, run_cli

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared" / "scripts"))
from ms_core import scan_markdown
from ms_manuscript import _extract_numbered_citations, _extract_numeric_tokens
from ms_renumber import _mapped_citation, _verify_citations


BIB = "\n\n## References\n\n1. Original.\n2. Correction.\n3. Follow-up.\n"


class CitationIdentity(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.draft = Path(td.name) / "main.md"

    def remap(self, body, *, refuse=False):
        self.draft.write_text("# Report\n\n## Results\n\n" + body + BIB, encoding="utf-8")
        before = self.draft.read_bytes()
        args = ("renumber", "--draft", str(self.draft), "--citations")
        cp = preview_fixture(*args)
        if refuse:
            self.assertEqual(cp.returncode, 1, cp.stderr + cp.stdout)
            self.assertNotIn("Traceback", cp.stderr)
            self.assertEqual(self.draft.read_bytes(), before)
            return
        self.assertEqual(cp.returncode, 0, cp.stderr + cp.stdout)
        once = self.draft.read_bytes()
        again = preview_fixture(*args)
        self.assertEqual(again.returncode, 0, again.stderr + again.stdout)
        self.assertEqual(self.draft.read_bytes(), once)
        return self.draft.read_text(encoding="utf-8")

    def test_order_survives_abbreviations_soft_wraps_and_next_sentences(self):
        out = self.remap(
            "We follow the update [2]. For old and new, respectively, see refs. [1, 2].\n"
            "The two reports [1, 2] differ. Only the latter is reliable.\n"
            "Check [1,\n2, 1]. Another ordered citation [1–3]."
        )
        self.assertIn("refs. [2, 1]", out)
        self.assertIn("reports [2, 1]", out)
        self.assertIn("Check [2,\n1, 2]", out)
        self.assertIn("citation [2, 1, 3]", out)
        entries = dict(re.findall(r"^(\d+)\. (.*)$", out, re.M))
        pair = re.search(r"reports \[(\d+), (\d+)\]", out)
        self.assertEqual([entries[key] for key in pair.groups()], ["Original.", "Correction."])

    def test_title_design_and_legend_all_preserve_order(self):
        out = self.remap(
            "See [2], [1] and [3], Fig. 1.\n\n"
            "<!-- FIGURE-PLACEHOLDER: Fig. 1 -->\n"
            "**Fig. 1 | Based on [1, 2].**\n"
            "- **Panel a:** Compare refs.\n  [1, 2] with references [1, 2] and bare [1, 2].\n"
            "- **Draft legend:** Data [1, 2].\n"
            "<!-- /FIGURE-PLACEHOLDER -->"
        )
        self.assertIn("Based on [2, 1]", out)
        self.assertIn("refs.\n  [2, 1] with references [2, 1] and bare [1, 2]", out)
        self.assertIn("Data [2, 1]", out)

    def test_measurements_prices_and_biological_citations(self):
        amounts = (
            "The 95% confidence interval [1, 2] excludes zero. The 95% CI [1, 2] agrees.\n"
            "The **95% credible interval**\n[1, 2], IQR [1, 2], and 1.5 [1, 2] agree.\n"
            "Intervals [1, 2] and [1, 3] are reported. Bound [1, 2] (90% prediction interval).\n"
            r"Require $2 x \in [1,2]$ and $2x \in [1,2]$."
        )
        out = self.remap("Cite [3], [1], [2].\n\n" + amounts +
                         "\n\nSee host range [1, 2], in cis [1, 2], cost $2 [1] and $4 [2].")
        self.assertIn(amounts, out)
        self.assertIn("host range [2, 3], in cis [2, 3], cost $2 [2] and $4 [3]", out)

    def test_ambiguous_intervals_and_grouping_refuse_transactionally(self):
        for case in ("The [confidence interval](guide.md) [1, 2].",
                     "> 95% CI  \n> [1, 2].", "Possible range [1, 2].",
                     "Refs. [1–2, 3], respectively."):
            with self.subTest(case=case):
                self.remap("See [2] then [1], [3].\n\n" + case, refuse=True)

    def test_mixed_zero_padding_cannot_hide_missing_sibling(self):
        for bad in ("04", "3–04", "04–6"):
            self.draft.write_text("We tried [1, 3–2,\n" + bad + ", 7]." + BIB, encoding="utf-8")
            cp = run_cli("preflight", "--draft", str(self.draft), "--json")
            self.assertEqual(cp.returncode, 1, cp.stdout + cp.stderr)
            blockers = " ".join(json.loads(cp.stdout)["HARD_INVARIANTS"]["blockers"])
            self.assertIn("Malformed citation range", blockers)
            self.assertIn("missing from References: [7]", blockers)
        self.remap("See [1, 04, 2] then [3].", refuse=True)
        control = "Batch [01] and [01–04]. Sizes [41,198] and [1,024]. From [2020–2025]. CI [0, 4]."
        self.assertIn(control, self.remap("See [2] then [1] then [3]. " + control))

    def test_colon_continuation_is_not_a_definition(self):
        out = self.remap("We extended Smith\n[2]: estimates differed [1]. We replicated [2]. See [3].")
        self.assertIn("Smith\n[1]: estimates differed [2]. We replicated [1]. See [3].", out)

    def test_partial_placeholder_mapping_refused(self):
        self.remap(
            "See [2], [1] and [3], Fig. 1.\n\n"
            "<!-- FIGURE-PLACEHOLDER: Fig. 1 -->\n"
            "**Fig. 1 | Example.**\n"
            "- **Panel a:** Compare refs. [1, 99].\n"
            "<!-- /FIGURE-PLACEHOLDER -->", refuse=True,
        )

    def test_numeric_audit_ignores_only_reference_remap(self):
        self.draft.write_text(
            "See [3], [1], [2]. The 95% confidence\ninterval [1, 2] excludes zero. Related work [1, 2]." + BIB,
            encoding="utf-8",
        )
        snapshot = str(self.draft.parent / "before")
        cp = run_cli("snapshot", "--files", str(self.draft), "--out", snapshot)
        self.assertEqual(cp.returncode, 0, cp.stderr + cp.stdout)
        cp = preview_fixture("renumber", "--draft", str(self.draft), "--citations")
        self.assertEqual(cp.returncode, 0, cp.stderr + cp.stdout)
        args = ("audit-diff", "--draft", str(self.draft), "--before", snapshot, "--strict-no-numeric-change")
        cp = run_cli(*args)
        self.assertEqual(cp.returncode, 0, cp.stderr + cp.stdout)
        text = self.draft.read_text(encoding="utf-8")
        self.draft.write_text(text.replace("interval [1, 2]", "interval [1, 3]"), encoding="utf-8")
        cp = run_cli(*args)
        self.assertEqual(cp.returncode, 1, cp.stderr + cp.stdout)
        self.assertNotIn("Traceback", cp.stderr)

    def test_readback_rejects_order_loss_and_changed_measurements(self):
        a = "See [2] then [1]. Source [1, 2]. CI [1, 2]."
        for b in ("See [1] then [2]. Source [1, 2]. CI [1, 2].",
                  "See [1] then [2]. Source [2, 1]. CI [2, 3]."):
            with self.assertRaises(ValueError):
                _verify_citations(self.draft, a, b, {1: 2, 2: 1}, draft=True)

    def test_interval_qualifiers_and_units(self):
        measurements = [
            "The median (IQR) was 1.5 mg [1, 2] mg.",
            "The 95% CI was approximately [1,2].",
            "The 95% CI for participants aged >10 was [1, 3].",
            "95% CI (mg): [1, 2].",
            "Adjusted mean 1.5 mg (95% CI, mg) [1, 2].",
            "The credible interval spanned [1, 2] mg.",
            "Ages [1, 3] years.",
            "95% CI: A [1, 2], B [2, 3].",
            "The interval for A was [1,2] and that for B was [2,3].",
            "At 1.5 mg [1, 2] the estimate was significant.",
            "We modelled the 3-dimensional vector [1, 2, 3].",
        ]
        for body in measurements:
            with self.subTest(body=body):
                scan = scan_markdown(body)[0]
                self.assertEqual(_extract_numbered_citations(scan, set(), set()), ([], []))
                self.assertIn("1", _extract_numeric_tokens(body))
        text = "\n\n".join(measurements)
        out = self.remap("See [2], [1], [3].\n\n" + text +
                         "\n\nAt day 2 [1, 2] we fitted a model [2, 3].")
        self.assertIn(text, out)
        self.assertIn("day 2 [2, 1] we fitted a model [1, 3].", out)

    def test_table_interval_and_source_cells_have_different_roles(self):
        tables = [
            "| Population | 95% CI | Source |\n|---|---|---|\n"
            "| Control | [1, 2] | [2, 3] |\n| Treated | [1, 3] | [2, 3] |",
            "Arm | Mean | IQR (mg) | Refs.\n---|---:|---|---\n"
            r"A \| B | 2 | [1, 3] | [2, 3]",
            "| Endpoint | Effect | References |\n|---|---|---|\n"
            "| Median (IQR) | [1, 3] | [2, 3] |",
        ]
        for table in tables:
            with self.subTest(table=table):
                scan = scan_markdown(table)[0]
                expected = [2, 3] * table.count("[2, 3]")
                self.assertEqual(_extract_numbered_citations(scan, set(), set()), (expected, []))
                self.assertIn("1", _extract_numeric_tokens(table))
                self.assertNotEqual(_extract_numeric_tokens(table),
                                    _extract_numeric_tokens(table.replace("[1, 3]", "[1, 4]")))
                out = self.remap("See [2], [1], [3].\n\n" + table)
                self.assertIn(table.replace("[2, 3]", "[1, 3]"), out)

    def test_script_indices_are_not_point_estimates(self):
        for label in ("CO<sub>2</sub>", "R<SUP>2</SUP>", 'SO<sub class="index">2</sub>'):
            with self.subTest(label=label):
                body = f"The concentration of {label} [1, 3]."
                scan = scan_markdown(body)[0]
                self.assertEqual(_extract_numbered_citations(scan, set(), set()), ([1, 3], []))
                self.assertEqual(scan[0].raw, body)
                self.assertEqual([body[a:b] for a, b in scan[0].protected_spans],
                                 re.findall(r"<[^>]*>", label))
                self.assertEqual(_extract_numeric_tokens(body), {"2": 1})
                out = self.remap("See [2] then [1], [3]. " + body)
                self.assertIn(f"{label} [2, 3]", out)

    def test_permutation_and_repetition_oracle(self):
        for perm in itertools.permutations(range(1, 5)):
            mapping = dict(enumerate(perm, 1))
            for group, expected in (("[ 1, 2,\n1, 3, 4 ]", (perm[0], perm[1], perm[0], perm[2], perm[3])),
                                    ("[1–4]", perm)):
                rewritten = _mapped_citation(group, mapping)
                observed = []
                for item in rewritten[1:-1].split(","):
                    ends = list(map(int, item.split("–")))
                    observed.extend(range(ends[0], ends[-1] + 1))
                self.assertEqual(observed, list(expected))
                self.assertEqual(_extract_numbered_citations(scan_markdown("See " + rewritten)[0], set(), set()),
                                 (list(expected), []))
