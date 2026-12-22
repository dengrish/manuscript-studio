"""Synthetic card, audit and draft cases. No network or manuscript inputs."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

import test_fix_recordfix as fixtures
from test_manuscript_studio import ms_reports as records, run_cli


class CardIntake(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.ReportRecords()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.file, self.text = fixture.file, fixture.text
        self.parse = fixture.parse
        self.fixture = fixture
        self.audit = "## Self-Review Audit Log"

    def test_duplicates_are_line_specific(self):
        key = json.dumps(str(self.fixture.draft))
        digest = json.dumps(self.fixture.digest)
        line = f"  {key}: {digest}"
        for before, after in (
            ("self_review_status:", "'self_review_status': FAILED\nself_review_status:"),
            ("self_review_status:", "self-review-status: FAILED\nself_review_status:"),
            (line, f'  {key}: "wrong"\n{line}'),
            ("manuscript_sha256:\n" + line, f'manuscript_sha256: {{{key}: "wrong", {key}: {digest}}}'),
            ("skill: ms-prune", 'skill: ms-prune\n"sk\\u0069ll": ms-prune'),
        ):
            with self.subTest(after=after):
                result = self.parse(self.text.replace(before, after))
                self.assertFalse(result["valid"])
                self.assertRegex(" ".join(result["errors"]), r"line [0-9]+")
        good = self.text.replace("manuscript_sha256:\n" + line, f'manuscript_sha256: {{{key}: {digest}}} # saved')
        self.assertTrue(self.parse(good)["valid"])
        self.assertFalse(self.parse(self.text.replace("manuscript_files:", "manuscript_files:\n  - " + key))["valid"])
        self.assertFalse(self.parse(self.text.replace(line, line + f"\n  other.md: {digest}"))["valid"])

    def test_conflicting_controls_and_literal_examples(self):
        for item in ("- **Status**: rejected", "- **Depends On**: SCR-09", "- _depends_on:_ none",
                     "  - **cAtEgory:** archive_to_main", "- **Self-Review Check**: FAILED",
                     "* STATUS: rejected", "- **Status:** rejected", "Depends on = SCR-09",
                     "- **Status** rejected", "- **Depends On** SCR-09"):
            with self.subTest(item=item):
                bad = self.parse(self.text.replace(self.audit, item + "\n" + self.audit))
                self.assertFalse(bad["valid"])
                self.assertRegex(" ".join(bad["card_errors"]), r"line [0-9]+")
        marker = "Retain the caveat"
        good = self.text.replace(marker, "Example in code\n~~~md\n- **Status**: rejected\n"
                                 "- **Verifier:** none\n~~~\n`- **Depends On**: SCR-09`\n" + marker)
        result = self.parse(good)
        self.assertTrue(result["valid"], result["errors"])
        self.assertEqual(len(result["status_lines"]), 1)
        self.assertIn("SCR-09", records.report_seal_text(self.file))

    def test_audit_and_recommendation_boundaries(self):
        verified = self.text.replace(self.audit, self.audit + "\n### Checks by reviewer")
        parsed = self.parse(verified)
        self.assertTrue(parsed["valid"], parsed["errors"])
        self.assertIsNone(parsed["audit_verifier"])
        self.assertIn("Verifier", " ".join(parsed["warnings"]))
        for bad in (
            verified.replace("- Reviewed both graphics.", "Verifier unavailable. No checks done."),
            verified.replace("- Reviewed both graphics.", "## Findings\n- Checked."),
            verified + "\n## Self-Review Audit Log\n- Checked.",
            verified + "\n## Recommendations\n",
            verified.replace("### [CUT", "## Findings\n### [CUT"),
            verified.replace("### [CUT", "No changes recommended.\n### [CUT"),
            verified.replace("### [CUT", "## Self-Review Audit Log\n### [CUT"),
        ):
            with self.subTest(text=bad):
                self.assertFalse(self.parse(bad)["valid"])

    def test_new_standalone_verifier_attribution(self):
        root = self.fixture.root / "independent"
        init = run_cli("init-run", "--reports-root", str(root), "--label", "ms-prune", "--json")
        self.assertEqual(init.returncode, 0, init.stderr)
        path = Path(json.loads(init.stdout)["run_dir"]) / self.file.name
        verified = self.text.replace(self.audit, self.audit + "\n### Checks\n- **Verifier:** reader 2")
        path.write_text(verified, encoding="utf-8")
        check = run_cli("validate", str(path), "--json")
        self.assertEqual(check.returncode, 0, check.stdout)
        self.assertEqual(json.loads(check.stdout)["audit_verifier"], "reader 2")
        for bad in (self.text, verified.replace("reader 2", "none"),
                    verified.replace("reader 2", "`pending`"), verified + "- **Verifier:** second\n",
                    verified.replace("reader 2", "<independent reader ID>"),
                    verified.replace("## Recommendations\n", ""), verified.replace("ms-prune", "ms-tool")):
            with self.subTest(text=bad):
                path.write_text(bad, encoding="utf-8")
                self.assertFalse(records.parse_report(path)["valid"])

    def test_draft_checks_immutable_fields_and_retains_reviewed_prose(self):
        findings = "## Findings\n### Review\nA failed control.\n~~~\n## Self-Review Audit Log\n~~~\n"
        draft = self.text.split(self.audit)[0].split("- **Self-Review Check:")[0]
        draft = draft.replace("PASSED", "PENDING").replace("## Recommendations", findings + "## Recommendations")

        def parse(text):
            return records.parse_report(self.file, _text=text, draft=True)

        result = parse(draft)
        self.assertTrue(result["valid"], result["errors"])
        self.assertFalse(self.parse(draft)["valid"])
        scope = draft.replace("target_venue:", "scope: |\n  Evidence A\ntarget_venue:")
        self.assertNotEqual(parse(scope)["frontmatter"], parse(scope.replace("Evidence A", "Evidence B"))["frontmatter"])
        follow_up = parse(draft + "- **Self-Review Check:** Pending\n\nRevised result.")
        self.assertIn("Revised result.", follow_up["review_lines"])
        self.assertIn("A failed control.", result["review_lines"])
        self.assertIn(self.audit, result["review_lines"])
        self.assertNotIn("- **Priority:** HIGH", result["review_lines"])
        self.assertEqual(records.card_category(result["cards"][0]["fields"]), "remove")
        for before, after in (
            ("HIGH", "CRITICAL"), ("HIGH", "HIGH\n  LOW"), ("`remove`", "supplement_to_main\n  Note."),
            ("`remove`", "SUPPLEMENT_TO_MAIN"), ("`remove`", "archive-to-main"),
            ("- **Potential Conflicts:** none", ""), ("## Recommendations", ""),
            ("- **Priority:** HIGH", "- **Priority:**\n  HIGH"), ("count: 1", "count: 0")
        ):
            with self.subTest(after=after):
                self.assertFalse(parse(draft.replace(before, after))["valid"])

    def test_external_source_is_an_unambiguous_manifest_reference(self):
        listed = ["old/reviewer.md", "new/reviewer.md", "review β.md"]
        header = "external_sources: " + json.dumps(listed) + "\nexternal_sha256: " + json.dumps(
            {key: self.fixture.digest for key in listed})
        body = self.text.replace("CUT-01", "EXT-01").replace("ms-prune", "ms-ingest\n" + header)
        source = "- **Source:** `old/reviewer.md :: A1; review β.md :: B`"
        good = body.replace("- **Action:**", source + "\n- **Action:**")
        for draft in (True, False):
            for value, expected in ((source, True), (source.replace("; ", "`; `"), True),
                                    ("", False), (source.replace("old/", ""), False),
                                    (source.replace(" :: B", ""), False),
                                    (source.replace("review β.md", "unlisted.md"), False)):
                with self.subTest(value=value, draft=draft):
                    parsed = records.parse_report(self.file, _text=good.replace(source, value), draft=draft)
                    self.assertEqual(parsed["valid"], expected, parsed["errors"])
                    if expected:
                        field = parsed["cards"][0]["fields"]["Source"]
                        self.assertEqual(records._check_external_card(field, listed), {listed[0], listed[2]})
