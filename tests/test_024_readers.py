"""Reader-facing changes, opening availability and actual A/B coverage."""
from copy import deepcopy
import unittest

import test_regression as reg
from ms_revision import opening_material, reader_jobs

rg = reg.rg


class ActivePacket(unittest.TestCase):
    def setUp(self):
        c = self.c = reg.Comparison()
        c.setUp()
        self.addCleanup(c.doCleanups)

    def revise_key(self, **fields):
        c = self.c
        c.key()
        path = c.root/f"key-{c.round}.json"
        reg.write(path,dict(rg.read(path),**fields))

    def open(self):
        c = self.c
        status = c.call("regression-open")
        c.folder = c.root/f"round-{c.round}"
        c.draft = rg.load(c.folder, "draft.json")
        return status

    def change(self, replacement=None, **extra):
        return {"F3":dict(approval="Agreed.", reason="Updated opening.", replacement=replacement, **extra)}

    def test_withdrawal_changes_packet_without_any_file_change(self):
        c = self.c
        c.plan()
        plan = rg.load(c.root, "plan.json")
        self.assertTrue(rg.unchanged_packet(c.root, plan))
        self.revise_key(first_figure=None, figure_changes=self.change())
        self.assertFalse(rg.unchanged_packet(c.root, plan))
        c.call("archive-round","--json","--label","converged",fail=True)
        self.open()
        evidence = c.draft["evidence"]
        self.assertEqual(evidence["reader_files"],dict(previous=["F1","F2","F3"],current=["F1","F2"]))
        self.assertIn("unavailable",evidence["openings"]["figure"])  # Stale caption left behind.
        c.fill()
        self.assertIn("unavailable", c.call("regression-lock",fail=True))
        answers = c.fresh()
        answers["figure"] = dict(gate=c.draft["gate"],absent="Withdrawn.")
        reg.write(c.folder/"readers.json", answers)
        self.assertIn("absent", c.call("regression-lock",fail=True))

    def test_regenerating_only_a_retired_file_does_not_open_a_repair(self):
        c = self.c
        replacement = c.home/"new.svg"
        snapshot = c.home/"original"
        c.call("snapshot","--files",c.main,c.supp,c.fig,replacement,"--out",snapshot,"--json")
        c.plan("--before",snapshot,"--figure",replacement)
        replacement.write_text("<svg/>")
        self.revise_key(first_figure="F4",figure_changes=self.change("F4"))
        self.open()
        c.lock(True)
        c.decide(True)
        self.assertEqual(c.call("regression-finish")["state"],"repair")
        c.round=1
        self.revise_key(first_figure="F4",figure_changes=self.change("F4"))
        c.fig.write_bytes(b"An inactive copy")
        self.assertIn("actual revision", c.call("regression-open",fail=True))
        self.assertFalse((c.root/"round-1").exists())
        c.main.write_text(c.old+"Revised explanation.")
        self.open()

    def test_private_changes_call_for_recheck_when_the_same_reader_packet_returns(self):
        c = self.c
        private = c.home/"private.md"
        private.write_text("First audit")
        snapshot = c.home/"original"
        c.call("snapshot","--files",c.main,c.supp,c.fig,private,"--out",snapshot,"--json")
        c.plan("--before",snapshot,"--companion",private)
        c.start()
        c.lock(True)
        decision = c.decide(True)
        decision.update(companions={"F4":dict(comparison="Checked.", evidence="Read the report.")})
        reg.write(c.decision, decision)
        self.assertEqual(c.call("regression-finish")["state"],"repair")
        c.round=1
        private.write_text("Second audit")
        self.revise_key()
        self.assertEqual(self.open()["repeated_rounds"],[0])
        c.lock()
        self.assertTrue(c.locked["reopened_issues"])

    def test_title_and_references_only_supplement_are_assigned_to_sections(self):
        c = self.c
        c.supp.write_text("## References\n\n1. Smith.\n")
        snapshot = c.home/"original"
        c.call("snapshot","--files",c.main,c.supp,c.fig,"--out",snapshot,"--json")
        c.plan("--before",snapshot)
        c.supp.write_text("## References\n\n1. Jones.\n")
        c.main.write_text(c.old.replace("Matched cohorts","Unmatched cohorts"))
        self.revise_key()
        self.open()
        for side in ("previous","current"):
            seen = set()
            for row in c.draft["jobs"].values():
                if row["role"]=="sections":
                    for label, scope in row["scope"].items():
                        if (label==row["current"])==(side=="current"):
                            seen.update(scope)
            self.assertTrue({"F1.L1-1", "F2.L1-3"} <= seen, seen)

    def test_no_readable_supplement_is_not_silently_excluded(self):
        c = self.c
        c.plan()
        c.supp.write_text("<!-- No display -->")
        self.assertIn("F2", c.call("regression-map",fail=True))

    def test_positive_opening_assessment_requires_its_own_excerpt(self):
        c = self.c
        c.plan()
        c.start()
        c.lock()
        decision = c.decide()
        for tag in ("title", "abstract", "figure"):
            altered = deepcopy(decision)
            altered["assessments"]["opening:"+tag]["basis"]="## Introduction"
            reg.write(c.decision, altered)
            self.assertIn("opening:"+tag, c.call("regression-finish",fail=True))
        reg.write(c.decision, decision)
        self.assertEqual(c.call("regression-finish"),c.call("regression-check"))

    def test_cannot_read_missing_title_abstract_or_figure(self):
        c = self.c
        c.plan()
        c.main.write_text("## Introduction\n\nOnly an introduction.\n")
        self.revise_key()
        self.open()
        answers = c.fresh()
        key = c.draft["evidence"]["openings"]
        for stage in ("title", "abstract", "figure"):
            with self.assertRaisesRegex(ValueError,"unavailable"):
                reader_jobs({stage:answers[stage]}, c.draft["gate"], ["F3"], openings=key)
        c.fill()
        self.assertIn("unavailable",c.call("regression-lock",fail=True))
        reg.write(c.folder/"readers.json",{})
        self.assertEqual(set(c.call("regression-lock")["retests_pending"]),set(rg.FRESH))

    def test_inline_figure_can_precede_a_separate_rendered_asset(self):
        c = self.c
        c.plan()
        c.main.write_text(c.old+"A → B.\n", encoding="utf-8")
        lines = c.main.read_text(encoding="utf-8").splitlines()
        item = dict(text="\n".join(lines[-2:]), lines=[len(lines)-1,len(lines)], confirmed="Caption and diagram.")
        self.revise_key(first_figure=None,figure_changes=self.change(retained=True),openings={"figure":item})
        self.open()
        evidence = c.draft["evidence"]
        self.assertIsNone(evidence["first_figure"])
        self.assertEqual(evidence["figure"],["F3"])
        c.fill()
        bad = c.fresh()
        bad["figure"]["opening"]["rendered"]="F3"
        reg.write(c.folder/"readers.json",bad)
        c.call("regression-lock",fail=True)
        c.lock()
        c.decide()
        self.assertEqual(c.call("regression-finish")["state"],"pass")
        self.assertEqual(c.call("regression-check")["state"],"pass")

    def test_rendered_opening_can_change_when_all_tracked_files_are_identical(self):
        c = self.c
        other = c.home/"other.svg"
        other.write_text("<svg/>")
        snapshot = c.home/"original"
        c.call("snapshot","--files",c.main,c.supp,c.fig,other,"--out",snapshot,"--json")
        c.plan("--before",snapshot,"--figure",other)
        self.revise_key(first_figure="F4",figure_changes=self.change("F4",retained=True))
        plan = rg.load(c.root,"plan.json")
        self.assertFalse(rg.unchanged_packet(c.root,plan))
        self.open()
        self.assertEqual(c.draft["files"],{f["id"]:f["hash"] for f in plan["files"]})
        self.assertEqual(c.draft["evidence"]["reader_files"]["current"],["F1","F2","F4","F3"])
        c.lock()
        c.decide()
        self.assertEqual(c.call("regression-finish"),c.call("regression-check"))

    def test_declared_missing_display_with_image_is_unavailable_not_absent(self):
        c = self.c
        c.main.write_text("# Study\n\n## Abstract\n\nRates changed.\n\n![Plot](figure.svg)")
        roster = [dict(id="F1",role="main",path=str(c.main))]
        reference = dict(openings=dict(figure=dict(unavailable="Image unavailable.")))
        key = opening_material(roster,reference,None)
        self.assertIn("unavailable",key["figure"])
        with self.assertRaisesRegex(ValueError,"absent"):
            reader_jobs({"figure":dict(gate="g",absent="No figures.")},"g",[],openings=key)

    def test_prior_inline_opening_does_not_promote_a_later_rendered_file(self):
        c = self.c
        plan = dict(approval_version=1,inline_opening=True,opening_figure=None,
                    files=[dict(id="F2",role="figure",hash="old")])
        reference = dict(first_figure=None,openings=dict(figure=dict(
            text="A → B.",lines=[5,5],confirmed="Opening diagram.")))
        evidence = dict(figure=["F2"])
        rg.freeze_figures(plan,evidence,reference)
        self.assertIsNone(evidence["first_figure"])
        self.assertEqual(evidence["figure"],["F2"])

    def test_no_binary_proof_of_unverified_opening(self):
        material = opening_material([dict(id="F3",role="companion",reader=True)],{},None)
        self.assertTrue(all("unavailable" in item for item in material.values()))

    def test_legacy_recurrence_still_uses_sealed_files(self):
        files = {"F1":"hash"}
        self.assertEqual(rg.reader_identity({"schema":2},{"files":files}),files)
