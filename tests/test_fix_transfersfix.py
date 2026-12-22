"""Transfer integrity under triage, dependency chains and Markdown boundaries."""
import unittest

import test_deep_review as fixture
import ms_transfers as transfers


class Transfers(unittest.TestCase):
    def workflow(self, cls=fixture.Workflow):
        w = cls()
        self.addCleanup(w.doCleanups)
        w.setUp()
        w.edited()
        return w

    def test_receipt_requires_applied_chain(self):
        class Chain(fixture.Workflow):
            def publish(self, final=False, skip=()):
                super().publish(final, skip)
                p = (self.r if final else self.d/"drafts") / fixture.review.REPORTS["ms-prune"]
                first, marker, rest = p.read_text(encoding="utf-8").partition("### [CUT-03]")
                self.assertTrue(marker)
                p.write_text(first + marker + rest.replace("Depends On:** none","Depends On:** CUT-02",1), encoding="utf-8")

        w = self.workflow(Chain)
        self.assertEqual(w.audit()["states"], {"applied":6})
        # The supporting record really was omitted, so physical checks alone cannot catch this.
        main, _, archive = w.inputs
        text = w.before[main].decode().splitlines()[4]
        main.write_text(main.read_text(encoding="utf-8")+"\n"+text+"\n", encoding="utf-8")
        first, rest = archive.read_text(encoding="utf-8").split("## [CUT-02]")
        archive.write_text(first+"## [CUT-04]"+rest.split("## [CUT-04]")[1], encoding="utf-8")
        for state in ("rejected", "deferred"):
            w.edits["CUT-02"] = dict(state=state,reason="Not now.")
            fixture.save(w.proof,w.edits)
            self.assertIn("CUT-03: prerequisite CUT-02",w.audit(fail=True))

    def test_dependency_through_nontransfer(self):
        cards = {k:dict(fields={"Depends On":v}) for k,v in
                 (("CUT-03","STR-01"),("STR-01","CUT-02"),("CUT-02","none"))}
        receipts = {"CUT-03":dict(state="applied"),"CUT-02":dict(state="deferred")}
        with self.assertRaisesRegex(ValueError,"CUT-03: prerequisite CUT-02"):
            transfers.implementation_checks(cards,receipts)
        receipts["CUT-02"]["state"] = "applied"
        self.assertEqual(transfers.implementation_checks(cards,receipts), {"CUT-03":["STR-01"]})

    def test_declined_transfers_cannot_have_happened(self):
        w = self.workflow()
        for card in w.edits:
            for state in ("rejected","deferred"):
                with self.subTest(card=card, state=state):
                    fixture.save(w.proof,{**w.edits,card:dict(state=state,reason="Skipped.")})
                    self.assertIn(f"{card}: {state} receipt contradicts", w.audit(fail=True))
        declined = {key:dict(state="deferred", reason="Skipped.") for key in w.edits}
        fixture.save(w.proof,declined)
        self.assertIn("contradicts",w.audit(fail=True))
        self.assertIn("snapshot", w.call("review-receipts","--receipts",w.proof,fail=True))
        for path in w.inputs:
            path.write_bytes(w.before[path])
        main = w.inputs[0]
        self.assertEqual(w.call("review-receipts","--receipts",w.proof)["states"], {"deferred":6})
        main.write_text(main.read_text(encoding="utf-8")+"\nThe estimate increased. The effect was uncertain.\n", encoding="utf-8")
        self.assertNotIn("warning",w.audit())
        main.write_text(main.read_text(encoding="utf-8").replace("1 observations.","1 observation."), encoding="utf-8")
        self.assertIn("CUT-01",w.audit()["diff_audit"])

    def test_visible_prose_required_for_summary_and_qualifier(self):
        w = self.workflow()
        main = w.inputs[0]
        original = main.read_text(encoding="utf-8")
        for separator in ("\n## Section\n","\nNext\n----\n","\n**Methods**\n","\n- ","\n1. ","\n> "):
            main.write_text(original.replace("increased. The effect", "increased."+separator+"The effect"), encoding="utf-8")
            self.assertIn("qualifier",w.audit(fail=True))
        fixture.save(w.proof,{**w.edits,"CUT-01":dict(w.edits["CUT-01"],source_action="summarized",
                                                       summary="Some limited support.")})
        for hidden in ("<!-- Some limited support. -->", "~~~\nSome limited support.\n~~~",
                       '[Results](source "Some limited support.")', "## References\nSome limited support.",
                       "    Some limited support."):
            main.write_text(original+"\n"+hidden+"\n", encoding="utf-8")
            self.assertIn("visible source summary",w.audit(fail=True))
        main.write_text(original.replace("increased. The effect", "increased.\nThe\neffect")
                        +"\nSome limited\nsupport.\n", encoding="utf-8")
        self.assertEqual(w.audit()["states"], {"applied":6})

    def test_normalize_before_comparing_quotes(self):
        row = dict(ids=["F1.4-4"], protected=True, claim_anchor="Response increased")
        for qualifier in ("Response  increased", "Response\nincreased again", "Response increased."):
            with self.assertRaisesRegex(ValueError,"separate"):
                transfers.protection_status([dict(row,qualifier=qualifier)],"Response increased")

    def test_only_real_headings(self):
        prose = "Some original prose."
        for body in (prose+"\n", "~~~\n"+prose+"\n~~~\n","<!-- "+prose+" -->"):
            with self.assertRaisesRegex(ValueError,"heading"):
                transfers.section(body,prose)
        for marker in ("## Heading", "Subtitle\n--------", "**Results**", "Methods"):
            body = "Before\n"+marker+"\nAfter\n# Next\nLater"
            self.assertIn("Before", transfers.section(body,"@opening"))
            self.assertNotIn("After", transfers.section(body,"@opening"))
            content = transfers.section(body,marker.splitlines()[0])
            self.assertIn("After",content)
            self.assertNotIn("Later",content)

    def test_ambiguous_source_and_novel_whole_line(self):
        w = self.workflow()
        main, supp, _ = w.inputs
        old = transfers.snapshot(w.backup,w.p)
        quote = w.edits["CUT-01"]["anchors"][0]
        old[supp] += "This sentence contains "+quote+" in passing."
        transfers.verify(w.p,w.rows[0],w.edits["CUT-01"],old)
        old[main] += "\n"+quote+"\n"
        main.write_text(main.read_text(encoding="utf-8")+"\n"+quote+"\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError,"ambiguous repeated source"):
            transfers.verify(w.p,w.rows[0],w.edits["CUT-01"],old)
        key = w.rows[0]["ids"][0]
        record = dict(w.edits["CUT-01"],source_review={key:"Opening copy removed, final copy retained."})
        flagged = {}
        transfers.verify(w.p,w.rows[0],record,old,flagged)
        self.assertIn("CUT-01",flagged)

    def test_archive_headers_and_restoration_records_are_visible(self):
        w = self.workflow()
        archive = w.inputs[2]
        original = archive.read_text(encoding="utf-8")
        for marker in ("### Verbatim Shelved Content", "Restored [CUT-05] to main"):
            archive.write_text(original.replace(marker, "<!-- "+marker+" -->", 1), encoding="utf-8")
            w.audit(fail=True)
        archive.write_text(original, encoding="utf-8")
        self.assertEqual(w.audit()["states"], {"applied":6})

    def reassessed(self, use=None, dependent=False):
        import test_position

        class Reassessment(fixture.Workflow):
            def matrix(self):
                super().matrix()
                path = self.d/"claims.json"
                matrix = fixture.review.read(path)
                claims = matrix["claims"]
                if use:
                    # A different verified claim supports promotion from the same source.
                    claims["C7"] = dict(claims["C3"], statement="The source also gives the cohort size.")
                    claims["C3"][use] = {"CUT-03":"Quote the failed claim only to explain its exclusion."}
                if dependent:
                    claims["C4"]["depends"] = ["C3"]
                fixture.save(path,matrix)

            def complete(self):
                super().complete()
                backup = self.r/"backups"/"controlled"
                self.call("snapshot","--out",backup,"--files",*self.inputs,"--json")
                self.call("regression-plan","--before",backup,"--draft",self.inputs[0],"--supp",self.inputs[1],
                          "--editor","editor","--workers",20,"--authority","author","--thesis","pending",
                          "--approval","Choose after the matched trial.","--experiment","EXP-01",
                          "--tests-claim","EXP-01=C3")
                case = test_position.NewResult()
                case.setUp()
                self.addCleanup(case.doCleanups)
                case.log = self.r/"EXPERIMENT_LOG.md"
                case.path = self.r/"regression"/"reassessment.json"
                case.tested["links"] = {"C3":"contradicts"}
                case.updated()
                self.assertEqual(self.call("position-check")["retired"], ["C3","C4"] if dependent else ["C3"])

        return self.workflow(Reassessment)

    def test_retirement_blocks_applied_promotion_but_allows_deferral(self):
        w = self.reassessed()
        error = w.audit(fail=True)
        for word in ("retired", "CUT-03", "C3"):
            self.assertIn(word,error)
        main, supp, _ = w.inputs
        text = w.edits["CUT-03"]["anchors"][0]
        main.write_text(main.read_text(encoding="utf-8").replace(text,""), encoding="utf-8")
        supp.write_text(supp.read_text(encoding="utf-8")+"\n"+text+"\n", encoding="utf-8")
        w.edits["CUT-03"] = dict(state="deferred", reason="Withdrawn after the matched trial.")
        fixture.save(w.proof,w.edits)
        self.assertEqual(w.audit()["states"],{"applied":5,"deferred":1})

    def test_retirement_still_allows_reviewed_context_or_correction(self):
        for use in ("context","corrections"):
            w = self.reassessed(use)
            self.assertEqual(w.audit()["states"],{"applied":6})
            (w.r/"EXPERIMENT_LOG.md").write_text("Changed.", encoding="utf-8")
            self.assertIn("log changed", w.audit(fail=True))

    def test_retired_premise_blocks_separate_transfer_of_dependent_claim(self):
        w = self.reassessed("context", dependent=True)
        self.assertIn("CUT-04: cannot apply a transfer or prerequisite asserting retired claim C4",w.audit(fail=True))

    def test_retirement_inherited_by_prerequisites(self):
        claims = {"C1":dict(cards=[]), "C2":dict(cards=["STR-01"], depends=["C1"])}
        with self.assertRaisesRegex(ValueError, "STR-01.*retired claim C2"):
            transfers.check_retired(claims,["C1"],{"STR-01"})
        transfers.check_retired(claims,["C1"],{"CUT-03"})
