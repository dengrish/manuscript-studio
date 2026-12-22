"""Synthetic controls for dispatch 4. No worker receipts represent real reviews."""
import tempfile
import unittest
from pathlib import Path

import test_deep_review as fixture
import ms_adjudication as audit
import ms_clarity as clarity
import ms_contribution as contribution
import ms_review as review


class Headline(unittest.TestCase):
    def setUp(self):
        self.claims = {
            "C1": dict(statement="The mean rose.", blocks=["F1.3-3"]),
            "C2": dict(statement="Treatment prevented all deaths.", blocks=["F1.3-3"]),
        }
        self.mixed = "The mean rose.\n\n**Treatment** prevented all deaths."
        self.proposal = dict(
            role_claims=dict(central=["C1"]),
            abstract_claims={k:["C1"] for k in contribution.VERSIONS},
            abstracts={k:"An alternative for " + k for k in contribution.VERSIONS},
            budget="No abstract cap.", illustration=dict(
                dict.fromkeys(contribution.ILLUSTRATION, "Data show the mean."),
                decision="add", claims=["C1"]))

    def test_embedded_statements_need_links_but_not_every_claim_in_a_paragraph(self):
        roles = {k:dict(absent="Outside scope.") for k in contribution.ROLES}
        central = roles["central"] = dict(account=self.mixed, placement="Keep the caveat.", blocks=["F1.3-3"])
        def verify(version=4):
            contribution.validate_role_claims(dict(roles=roles), self.proposal, self.claims, dispatch_version=version)
        verify(3)
        with self.assertRaisesRegex(ValueError, "C2"):
            verify()
        central["account"] = self.claims["C1"]["statement"]
        verify()
        central["placement"] = self.mixed
        with self.assertRaisesRegex(ValueError, "C2"):
            verify()
        self.proposal["role_claims"]["central"].append("C2")
        verify()
        self.assertEqual(audit.copied_claims("Response X ≥ 10.", {
            "C1":dict(statement="Response X ≥ 1."), "C2":dict(statement="Response X > 10."),
            "C3":dict(statement="Response x ≥ 10.")}), set())

    def test_proposed_and_mapped_original_abstracts_illustrations_and_architectures(self):
        key = dict(abstract=dict(text=self.mixed), figure=dict(absent="By design."))
        def verify():
            contribution.validate_proposals(self.proposal, self.claims, key, 7, dispatch_version=4)
        verify()  # Original intentionally unmapped.
        self.proposal["abstract_claims"]["original"] = ["C1"]
        with self.assertRaisesRegex(ValueError, "C2"):
            verify()
        self.proposal["abstract_claims"]["original"].append("C2")
        for value, error in (("Draft abstract", "placeholder"), ("In this study. " + self.mixed, "C2")):
            self.proposal["abstracts"]["discovery"] = value
            with self.assertRaisesRegex(ValueError, error):
                verify()
        self.proposal["abstract_claims"]["discovery"].append("C2")
        self.proposal["abstract_corrections"] = dict(discovery=dict(C2="Explicitly reject that conclusion."))
        verify()
        self.proposal["illustration"]["mechanism"] = self.mixed
        with self.assertRaisesRegex(ValueError, "C2"):
            verify()
        candidates = {k:dict(argument=k, sequence="Story", tradeoff="Costs", opening="Setting", claims=["C1"])
                      for k in audit.CANDIDATES}
        candidates["impact"]["argument"] = self.mixed
        with self.assertRaisesRegex(ValueError, "C2"):
            audit.validate_candidates(candidates, self.claims, dispatch_version=4)
        candidates["impact"]["claims"].append("C2")
        audit.validate_candidates(candidates, self.claims, dispatch_version=4)

    def test_scope_by_id_and_holds(self):
        hierarchy = dict(roles=dict(central=dict(account=self.mixed)), prior_work=dict(
            C1=dict(status="verified", reason="Equivalent study found.", records=["W5-0001:1"]),
            C2=dict(status="no-match", reason="Index searched.", records=["W5-0001:2"])))
        for row in self.claims.values():
            row.update(basis="Analysis.", scope="Cohort.", counterevidence="Limited.")
        decisions = dict(hierarchy=dict(verdict="pass", priority_scope="no-match"))
        def brief():
            roles = contribution.scientific_roles(hierarchy, dict(role_claims=dict(central=["C1","C2"])),
                                                   set(), decisions)
            return "\n".join(contribution.brief(hierarchy, decisions, dict(scientific_roles=roles),
                                               self.claims, dispatch_version=4))
        value = brief()
        self.assertIn("Prior work for C1** — Comparison with an inspected passage. Equivalent", value)
        self.assertIn("Prior work for C2** — No match within", value)
        for n in (1, 2):
            self.assertIn(f"[W5-0001:{n}](inbox/W5-0001.json)", value)
        decisions["hierarchy"].update(verdict="hold", reason="Blocked.")
        self.assertNotIn("No match within", brief())

    def test_provenance_and_shorter_preference(self):
        for source in ("F99.4-5", "Rows from F99.4-5.", "TBD"):
            row = dict(verdict="pass", source=source, test="Checked", result="Agrees")
            with self.assertRaises(ValueError):
                audit.check("challenge:C2", row, dispatch_version=4, frozen={"F1.3-3"})
            audit.check("claim:C2", dict(row, verdict="hold"), dispatch_version=4, frozen={"F1.3-3"})
        row = dict(verdict="pass", choice="shorter", blind=True, order=["original","shorter"])
        with self.assertRaisesRegex(ValueError, "inference"):
            audit.check("shorter", dict(row, preserved=False), dispatch_version=4)
        audit.check("shorter", dict(row, preserved=True, fidelity="Caveat retained."), dispatch_version=4)
        self.assertIn("withheld claims C2", audit.shorter_choice(row, dict(minimal=dict(claims=["C2"])), {"C2"}))
        self.assertEqual("shorter", audit.shorter_choice(row, dict(
            minimal=dict(claims=["C2"], corrections={"C2":"Withdraw this statement."})), {"C2"}))

    def test_withheld_proposed_wording_and_structure_survive_replay(self):
        w = fixture.Workflow()
        w.setUp()
        self.addCleanup(w.doCleanups)
        w.plan(35)
        for item in w.rows:
            item["to"] = w.p["blocks"][item["ids"][0]]["tier"]
            for field in ("card","destination","heading","target","ripple","cost","provenance"):
                item.pop(field, None)
        w.rows[0]["claim"] = self.claims["C1"]["statement"]
        w.rows[1]["claim"] = self.claims["C2"]["statement"]
        w.before_wave(7)
        w.fill()
        w.publish()
        w.matrix()
        fixture.save(w.d/"placements.json", w.rows)
        path = w.d/"presentation.json"
        data = review.read(path)
        data["abstracts"]["discovery"] = "### Aim\n\nWhy here?\n\n### Results\n\n" + self.mixed
        fixture.save(path, data)
        self.assertIn("C2", w.call("review-advance", fail=True))
        data["abstract_claims"]["discovery"].append("C2")
        fixture.save(path, data)
        w.call("review-advance")
        w.fill()
        for receipt in (w.d/"inbox").glob("W8-*.json"):
            record = review.read(receipt)
            for target, check in record["checks"].items():
                if target == "claim:C2":
                    check.update(verdict="hold", reason="No death records.")
                if target.startswith("abstracts"):
                    check["choice"] = "discovery"
            fixture.save(receipt, record)
        w.call("review-advance")
        w.publish(True)
        self.assertEqual(w.call("review-finish"), w.call("review-finish", "--check"))
        detail = (w.d/"CONTRIBUTION.md").read_text(encoding="utf-8")
        self.assertIn("discovery (withheld claims C2)", detail)
        self.assertIn("Aim\n> \n> Why here?", detail)
        self.assertIn("discovery abstract (C2)", (w.d/"SUMMARY.md").read_text(encoding="utf-8"))


class Reading(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"study.md"

    def plan(self, body):
        self.path.write_text(body, encoding="utf-8")
        sources = [dict(id="F1", role="main", path=str(self.path))]
        return dict(schema=7, dispatch_version=4, sources=sources,
                    sections=clarity.sections(sources), blocks=review.blocks(sources))

    def test_openings(self):
        main = ("# Trial\n## Abstract\nThe mean rose.\n## Results\nNo replication.\n"
                "**Fig. 1 | Original result.**\nA -> B\n**Fig. 2 | Simulation.**\nC -> D\n")
        key = dict(title=dict(text="# Trial"), abstract=dict(text="The mean rose."))
        plan = self.plan(main)
        def verify(figure):
            contribution.opening_sources(plan, dict(key, figure=figure), main)
        def span(i, j):
            return dict(lines=[i,j], confirmed="Checked.", text="\n".join(main.splitlines()[i-1:j]))
        for figure in (dict(absent="No figures."), dict(source="F2"), span(6,6), span(8,9), span(5,5), span(6,9)):
            with self.subTest(figure=figure), self.assertRaisesRegex(ValueError, "figure"):
                verify(figure)
        verify(span(6,7))
        verify(dict(unavailable="Only a draft."))
        main = "# Trial\n## Abstract\nThe mean rose.\n## Results\nFig. 1 shows a comparison."
        plan = self.plan(main)
        verify(dict(absent="Discussion of someone else's figure."))
        with self.assertRaisesRegex(ValueError, "figure"):
            verify(span(5,5))
        main += "\n![Example](one.svg)"
        plan = self.plan(main)
        with self.assertRaisesRegex(ValueError, "figure"):
            verify(dict(absent="No display."))
        main += "\n**Fig. 1 | Original result.**"
        plan = self.plan(main)
        plan["sources"].extend(dict(role="evidence", id="F"+str(n), path=str(self.path.parent/name))
                               for n, name in enumerate(("one.svg", "two.svg"), 2))
        verify(dict(source="F2", caption=main.splitlines()[-1]))
        with self.assertRaisesRegex(ValueError, "linked"):
            verify(dict(source="F3", caption=main.splitlines()[-1]))
        main = "# Trial\n## Methods\nTest.\n## Results\nNo replication."
        plan = self.plan(main)
        key["abstract"] = span(2,5)
        with self.assertRaisesRegex(ValueError, "abstract"):
            verify(dict(absent="By design."))

    def test_reference_transitions_and_visible_evidence(self):
        for refs in ("## **References**", "References", "## References"):
            for legends in ("Figure legends", "**Figure legends**", "## Figure legends"):
                plan = self.plan("# Trial\nFinding.\n\n" + refs + "\n1. A title.\n\n" + legends +
                                 "\n\n**Figure 1.** A control was omitted.\n")
                content = [n for s in plan["sections"].values() for n in s["content"]]
                self.assertIn(9, content)
                self.assertNotIn(5, content)
                self.assertIn("F1.9-9", plan["blocks"])
                self.assertNotIn("F1.5-5", plan["blocks"])
        plan = self.plan("# Title\nFinding.\n\n***\n\nSee [source](doc.md).\n")
        row = dict(takeaway="Scope.", preserve="Keep controls.")
        for item in (dict(original="***", keep="Clear."), dict(original="See [source](doc.md).",
                     rewrite="See [source](other.md).", obstacle="Identification.")):
            with self.assertRaisesRegex(ValueError, "visible"):
                clarity.validate(plan, {"F1.L1":dict(row, **item)})
