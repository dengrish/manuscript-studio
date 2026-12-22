"""Synthetic source, reading order, provenance and advisory preference checks."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared" / "scripts"))
import ms_adjudication as audit
import ms_clarity as clarity
import ms_comprehension as story
import ms_contribution as contribution
import ms_review as review


class SourceInventory(unittest.TestCase):
    def plan(self, body):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        source = Path(tmp.name) / "main.md"
        source.write_text(body, encoding="utf-8")
        files = [dict(id="F1", role="main", path=str(source))]
        return dict(schema=7, sources=files, sections=clarity.sections(files), blocks=review.blocks(files))

    def test_scanner_controls_references_in_both_inventories(self):
        for heading in ("## Additional findings", "Additional findings\n-------------------",
                        "Additional findings\n==================="):
            body = ("# Title\nIntro.\n\n## References\n\n### Books\n\n1. A book.\n\n"
                    + heading + "\n\nFailure in two cohorts.\n")
            plan = self.plan(body)
            self.assertEqual(["Title", "Additional findings"], [s["title"] for s in plan["sections"].values()])
            end = len(body.splitlines())
            self.assertEqual(["F1.1-2", f"F1.{end}-{end}"], list(plan["blocks"]))

    def test_math_is_one_source_range_and_does_not_create_headings(self):
        eq = "$$\n### Formula\n    x > 0\n$$"
        for text in (eq, "The result is\n" + eq, eq + "\nunder the stated assumptions."):
            body = "# Title\n## Abstract\n" + text + "\n## Lemma\n" + eq
            plan = self.plan(body)
            self.assertEqual(["Abstract", "Lemma"], [s["title"] for s in plan["sections"].values()])
            end = 2 + len(text.splitlines())
            self.assertEqual(list(range(3, end + 1)), plan["sections"]["F1.L2"]["content"])

            def verify(excerpt, **kwargs):
                key = dict(title={"text": "# Title"}, abstract=dict(text=excerpt, **kwargs), figure={})
                contribution.opening_sources(plan, key, body)

            verify(text)
            verify(text, lines=[3, end], confirmed="Checked against the source.")
            with self.assertRaises(ValueError):
                verify(text.splitlines()[0])
            with self.assertRaises(ValueError):
                verify(text.splitlines()[0], lines=[3, 3], confirmed="First line only.")
            mid = body.splitlines().index("    x > 0") + 1
            with self.assertRaises(ValueError):
                verify("    x > 0", lines=[mid, mid], confirmed="Fragment.")

    def test_single_line_display_in_a_bold_abstract_heading(self):
        body = "# Paper\n## **Abstract**\nA finding.\n$$x > 0$$\n## Methods\nProof."
        plan = self.plan(body)
        key = dict(title={"text": "# Paper"}, abstract=dict(text="A finding.\n$$x > 0$$"), figure={})
        contribution.opening_sources(plan, key, body)
        key["abstract"] = dict(text="A finding.", lines=[3, 3], confirmed="Incomplete.")
        with self.assertRaisesRegex(ValueError, "display equations"):
            contribution.opening_sources(plan, key, body)

    def test_adjacent_captions_and_navigation(self):
        plan = self.plan("# Title\n**Figure 1.** Mean signal was lower.\n**Figure 2** Signal rose.\n"
                         "Table 1: Estimates.\n## Navigation\n## Methods\nBlinded assessment.")
        self.assertEqual([[2], [3], [4], [7]], [s["content"] for s in plan["sections"].values()])

    def test_verbatim_anchor_requires_visible_content_throughout(self):
        body = "# Title\nNo larger effect. <!-- author reminder -->\nA second line.\n$$\nx > 0\n$$"
        body += '\n[Visible label](target "hidden metadata")'
        plan = self.plan(body)
        def verify(excerpt):
            row = dict(takeaway="Scope.", original=excerpt, preserve="Null result.", keep="Explicit.")
            clarity.validate(plan, {"F1.L1": row})
        for valid in ("Visible label", "No larger effect.", "A second line.", "$$\nx > 0\n$$"):
            verify(valid)
        for hidden in ("hidden metadata", "author reminder", "No larger effect. <!-- author reminder -->",
                       "author reminder -->\nA second line.", "$$"):
            with self.subTest(hidden=hidden), self.assertRaisesRegex(ValueError, "visible"):
                verify(hidden)


class ReadingProtocol(unittest.TestCase):
    def setUp(self):
        self.key = dict(reference=dict.fromkeys(contribution.QUESTIONS, "Control."), blocks=["B1"],
                        abstract={}, title={}, figure={})
        self.hierarchy = dict(roles={name: {"absent": "No claim."} for name in contribution.ROLES},
                              closest="Prior test.", difference="New comparator.", revision="Narrowed.",
                              checks=["W5-0001"])
        self.proposal = dict(abstracts=dict(contribution="Result x > 0.", problem="Result x < 0.",
                                            discovery="Result X > 0."),
                             abstract_claims={k:["C2"] for k in contribution.VERSIONS},
                             illustration=dict(dict.fromkeys(contribution.ILLUSTRATION, "Sample."),
                                               decision="add", claims=["C2"]),
                             budget="No cap.")

    def test_first_message_has_no_component_questions(self):
        jobs = [dict(id="W1-0001", wave=1, worker=1)]
        story.assign(jobs, 2)
        contribution.assign(jobs)
        first = jobs[0]["whole_read"]
        self.assertEqual({"source", "prompt"}, set(first))
        self.assertNotRegex(first["prompt"], "problem|approach|discover|implication|result|contribut")
        self.assertEqual(set(story.PARTS), set(jobs[0]["after_account"]["parts"]))

    def test_prior_art_requires_literature_work_before_exposure_or_a_hold(self):
        jobs = [dict(id="W5-0001", wave=5, skills=["ms-ingest"])]
        received = {"W5-0001": {}}
        plan = dict(schema=7, jobs=jobs, blocks={})
        for skills in (["ms-ingest"], ["ms-peer-review"]):
            jobs[0].update(skills=skills)
            with self.assertRaises(ValueError):
                contribution.validate_hierarchy(plan, self.hierarchy, received)
        contribution.validate_hierarchy(plan, self.hierarchy, received, historical=True)
        jobs[0].update(skills=["ms-ingest", "ms-novelty"], ingest_after_lock=True)
        for exposure in ("exposed", None):
            received["W5-0001"].update(external_access=exposure)
            with self.assertRaises(ValueError):
                contribution.validate_hierarchy(plan, self.hierarchy, received)
        received["W5-0001"].update(external_access="after-lock")
        contribution.validate_hierarchy(plan, self.hierarchy, received)
        gap = dict(self.hierarchy, prior_gap="Could not search.", checks=[])
        contribution.validate_hierarchy(plan, gap, received)
        row = dict(verdict="pass", evidence="A", priority="B", comparison="C", placement="D")
        with self.assertRaisesRegex(ValueError, "prior work gap"):
            contribution.check("hierarchy", row, received, dict(central={}, prior_gap=gap["prior_gap"]))
        contribution.check("hierarchy", dict(row, verdict="hold"), received, dict(central={}, prior_gap="Gap."))

    def test_proposals_preserve_signs_and_case_but_reject_cosmetic_variants(self):
        def verify(**changes):
            contribution.validate_proposals(dict(self.proposal, **changes), ["C2"], self.key, 7)
        verify()
        # A mathematical factorial changes the condition. A question mark does not.
        verify(abstracts=dict(self.proposal["abstracts"], problem="Result x > 0!"))
        for variation in ("Result x > 0?", "Result x > zero?"):
            with self.assertRaisesRegex(ValueError, "distinct"):
                verify(abstracts=dict(self.proposal["abstracts"], problem=variation))
        verify(abstract_corrections={"problem":{"C2":"Withdraws claim."}})
        for correction in ({"problem":{"C1":"Other claim."}}, {"typo":{}}, {"problem":{"C2":""}}):
            with self.assertRaises(ValueError):
                verify(abstract_corrections=correction)
        with self.assertRaises(ValueError):
            verify(illustration=dict(self.proposal["illustration"], corrections={"C3":"Unmapped."}))

    def test_held_vote_and_recusal_do_not_create_disagreement(self):
        verdict = dict(verdict="pass", reason="Reason.", tradeoff="Scope.", choice="problem")
        decisions = {"hierarchy":dict(verdict, evidence="A", priority="B", placement="C"),
                     "illustration":dict(verdict, mechanism="A", fidelity="B", comparison="C"),
                     "abstracts":verdict, "claim:C1":{"verdict":"hold"}, "claim:C2":{"verdict":"pass"}}
        failed = audit.ineligible_claims({"C1":{"depends":[]}, "C2":{"depends":["C1"]}}, decisions)
        self.proposal.update(abstract_corrections={"discovery":{"C2":"Withdrawn."}})
        def render(other):
            return contribution.render(dict(jobs=[], schema=7), self.key, self.hierarchy, self.proposal, {},
                                       dict(decisions, **{"abstracts:challenge":other}),
                                       dict(verdict="hold", openings={}, contribution=dict(verdict="hold", excluded=[])),
                                       ineligible=failed)
        for other in (dict(verdict="hold", reason="Exposed.", recused=True),
                      dict(verdict="hold", reason="Uncertain.", tradeoff="Scope."), verdict):
            report = render(other)
            self.assertNotIn("Readers disagree", report)
            self.assertIn("problem (withheld claims C2)", report)
            self.assertIn("Correction only · C2", report)
            self.assertEqual(report.count("Relies on withheld claims"), 3)
        self.assertIn("Readers disagree", render(dict(verdict, choice="contribution")))
