"""Regression and convergence checks on disposable synthesis runs."""
from pathlib import Path
import unittest

import test_deep_review as deep
import test_position as pos
import test_regression as reg
import ms_regression as rg


class ReleaseChecks(unittest.TestCase):
    def fixture(self, cls):
        case = cls()
        case.setUp()
        self.addCleanup(case.doCleanups)
        return case

    def test_scientific_risk_persists_when_a_new_auditor_regroups_issues(self):
        c = self.fixture(reg.Comparison)
        c.plan()
        c.start()
        c.fill(bad=True)
        path = c.folder/"inbox"/"R0001.json"
        receipt = rg.read(path)
        other = "B" if receipt["choice"]=="A" else "A"
        receipt["axes"]["novelty"].update(winner=receipt["choice"], reason="Uncredited prior result.")
        # An explicit scientific flag counts even if the reader otherwise prefers that aspect.
        receipt["axes"]["impact"].update(winner=other, risk="scientific")
        reg.write(path, receipt)
        c.locked = c.call("regression-lock")
        self.assertEqual(c.locked["scientific_required"], ["0:R0001/impact"])
        first = c.decide(True)
        self.assertIn("scientific",c.call("regression-finish",fail=True))
        for row in first["resolutions"]:
            if row["ids"][0].endswith(("/novelty","/impact")):
                row.update(risk="scientific", action="rewrite")
        reg.write(c.decision, first)
        self.assertEqual(c.call("regression-finish")["state"], "repair")
        c.round=1
        c.start()
        issues = c.lock()
        self.assertEqual(c.locked["scientific_required"], ["0:R0001/impact","0:R0001/novelty"])
        decision = c.decide()
        resolution = dict(ids=list(issues), risk="editorial", action="keep", status="tradeoff",
                          reason="Shorter.", evidence="New version number.")
        decision["resolutions"]=[resolution]
        reg.write(c.decision, decision)
        self.assertIn("scientific", c.call("regression-finish",fail=True))
        resolution.update(risk="scientific", status="dismissed", reason="The earlier result used a different cohort.",
                          evidence="Checked populations in Table 2 and the cited article.")
        reg.write(c.decision, decision)
        self.assertEqual(c.call("regression-finish")["state"], "pass")
        self.assertEqual(c.call("regression-check")["state"], "pass")

    def test_retest_deficits_visible_before_lock_and_in_final_verdict(self):
        c = self.fixture(reg.Comparison)
        c.plan()
        c.start()
        c.fill()
        answers = c.fresh()
        answers["whole1"]["history"]="exposed"
        answers["abstract"]["opening"]["complete"]=False
        reg.write(c.folder/"readers.json", answers)
        self.assertEqual(set(c.call("regression-status")["retests_pending"]), {"whole1","abstract"})
        c.locked = c.call("regression-lock")
        self.assertEqual(set(c.locked["retests_pending"]), {"whole1","abstract"})
        c.decide()
        status = c.call("regression-finish")
        self.assertEqual(status["state"], "withheld")
        report = Path(status["report"]).read_text(encoding="utf-8")
        self.assertIn("readability · hold", report)
        self.assertNotIn("readability · pass", report)
        self.assertIn("whole1 exposed", report)
        self.assertIn("abstract incomplete", report)
        c.call("regression-check", fail=True)

    def test_rotated_components_preserve_native_reading_order_on_both_sides(self):
        scopes = dict(previous=["a","b","c"], current=["x","y","z"])
        components = [dict(previous=[a], current=[b]) for a,b in zip("abc","yzx")]
        for seed in range(4):
            task = rg.schedule(dict(nonce=str(seed<<4),workers=3),scopes,components)["R0002"]
            for label, sequence in task["scope"].items():
                self.assertEqual(sequence, scopes["current" if task["current"]==label else "previous"])

    def test_conflicting_components_require_coverage_from_assigned_section_reader(self):
        c = self.fixture(reg.Comparison)
        c.plan("--workers",3)
        c.main.write_text(c.old.replace("A worked example.","TEMP").replace(
            "The rate was 3 in 20.","A worked example.").replace("TEMP","The rate was 3 in 20."), encoding="utf-8")
        c.key()
        c.call("regression-open")
        c.folder=c.root/"round-0"
        c.draft=rg.load(c.folder,"draft.json")
        c.fill()
        path=c.folder/"inbox"/"R0002.json"
        sections=c.draft["jobs"]["R0002"]["coverage"]
        self.assertEqual(set(sections), {"A","B"})
        self.assertIn("conflicting",c.call("regression-lock",fail=True))
        receipt=rg.read(path)
        receipt["coverage"]={label:{unit:"Checked the population and comparator." for unit in units}
                             for label,units in sections.items()}
        reg.write(path,receipt)
        self.assertTrue(c.call("regression-lock")["unmatched"])

    def test_require_known_rendered_figure_and_bind_replacement_by_local_id(self):
        w = self.fixture(deep.Workflow)
        fig = w.home/"first.svg"
        fig.write_text("<svg><text>baseline</text></svg>", encoding="utf-8")
        replacement = w.home/"replacement.svg"
        w.plan(20,"--evidence",fig)
        advance = rg.read(w.d/"advance.json")
        advance["figure"] = dict(source="F4",caption=advance["figure"]["text"],lines=[5,5],confirmed="Caption")
        reg.write(w.d/"advance.json",advance)
        w.before_wave(9)
        w.publish(True)
        w.call("review-finish")
        c = self.fixture(reg.Comparison)
        c.run_dir, c.root, c.main, c.supp = w.r, w.r/"regression", *w.inputs[:2]
        c.backup = w.r/"backups"/"controlled"
        c.call("snapshot","--out",c.backup,"--files",*w.inputs,fig,replacement,"--json")
        c.args = ["--before",c.backup,"--draft",c.main,"--supp",c.supp,"--editor","author","--workers",8,
                  "--thesis","incumbent","--authority","author","--approval","Approved the current direction."]
        self.assertIn("--figure", c.call("regression-plan",*c.args,"--figure",replacement,fail=True))
        c.plan("--figure",fig,"--figure",replacement)
        plan = rg.load(c.root,"plan.json")
        self.assertEqual(plan["opening_figure"],"F3")
        # A copied pre-fix plan that omitted the original should require a new comparison.
        legacy = dict(plan,files=plan["files"][:2])
        del legacy["opening_figure"]
        reg.write(c.root/"plan.json",dict(data=legacy,sha256=rg.digest(legacy)))
        self.assertIn("Legacy comparison omitted",c.call("regression-status",fail=True))
        reg.write(c.root/"plan.json",dict(data=plan,sha256=rg.digest(plan)))
        replacement.write_text("<svg><text>revision</text></svg>", encoding="utf-8")
        c.key()
        key = rg.read(c.root/"key-0.json")
        key["first_figure"]="F4"
        reg.write(c.root/"key-0.json",key)
        self.assertIn("figure_changes",c.call("regression-open",fail=True))
        key["figure_changes"]={"F3":dict(approval="Agreed",reason="Replacement in revised text.",replacement="F4")}
        reg.write(c.root/"key-0.json",key)
        c.call("regression-open")
        c.folder=c.root/"round-0"
        c.draft=rg.load(c.folder,"draft.json")
        c.fill()
        answers = c.fresh()
        answers["figure"]["opening"]["rendered"]="F3"
        reg.write(c.folder/"readers.json",answers)
        c.call("regression-lock",fail=True)
        answers["figure"]["opening"]["rendered"]="F4"
        reg.write(c.folder/"readers.json",answers)
        c.locked=c.call("regression-lock")
        c.decide()
        w.defer_all()
        self.assertEqual(c.call("regression-finish")["state"],"pass")
        fig.write_text("<svg/>", encoding="utf-8")
        c.call("archive-round","--json","--label","converged",fail=True)

    def test_removal_requires_disposition_before_no_figure_retest(self):
        c = self.fixture(reg.Comparison)
        c.plan()
        c.fig.unlink()
        c.main.write_text(c.old.replace("**Figure 1. Matched groups.**", ""))
        c.key()
        self.assertIn("figure_changes",c.call("regression-open",fail=True))
        key = rg.read(c.root/"key-0.json")
        key["figure_changes"]={"F3":dict(approval="Agreed",reason="The visual was redundant.",replacement=None)}
        reg.write(c.root/"key-0.json",key)
        c.call("regression-open")
        c.folder=c.root/"round-0"
        c.draft=rg.load(c.folder,"draft.json")
        c.fill()
        answers = c.fresh()
        answers["figure"]=dict(gate=c.draft["gate"],absent="Removal approved in the revised key.")
        reg.write(c.folder/"readers.json", answers)
        self.assertFalse(c.call("regression-lock")["retests_pending"])

    def test_retired_claim_blocks_unchanged_convergence_and_reviewed_replays_log(self):
        w = self.fixture(deep.Workflow)
        w.plan(12)
        for row in w.rows:
            row.update(protected=False,to=w.p["blocks"][row["ids"][0]]["tier"])
            row.pop("card")
        w.before_wave(9)
        w.publish(True)
        w.call("review-finish")
        backup = w.r/"backups"/"controlled"
        w.call("snapshot","--out",backup,"--files",*w.inputs,"--json")
        w.call("regression-plan","--before",backup,"--draft",w.inputs[0],"--supp",w.inputs[1],
               "--editor","editor","--workers",20,"--authority","author","--thesis","pending",
               "--approval","Choose after the matched trial.","--experiment","EXP-01","--tests-claim","EXP-01=C1")
        s = self.fixture(pos.NewResult)
        s.log = w.r/"EXPERIMENT_LOG.md"
        s.path = w.r/"regression"/"reassessment.json"
        s.tested["links"]={"C1":"contradicts"}
        s.updated()
        decision = w.call("position-check")
        self.assertIn("C1",decision["retired"])
        self.assertIn("unchanged",w.call("archive-round","--json","--label","converged",fail=True))
        record = dict(gate=decision["unchanged_gate"],direction=decision["choice"],alignment="Current thesis",
                      auditor="unused",approval="Agreed",search="Figures and supplements.",
                      quote=w.inputs[0].read_text(encoding="utf-8").splitlines()[0])
        reg.write(w.r/"regression"/"unchanged.json",record)
        self.assertIn("retired", w.call("archive-round","--json","--label","converged",fail=True))
        arch = w.call("archive-round","--json","--label","reviewed")
        self.assertEqual(dict(decision,state="archived"),w.call("position-check"))
        (Path(arch["archive_dir"])/"EXPERIMENT_LOG.md").write_text("Altered", encoding="utf-8")
        w.call("position-check",fail=True)

    def test_routine_confirmation_can_converge_and_replay(self):
        s = self.fixture(pos.NewResult)
        s.tested.update(outcome="CONFIRMED",effect="unchanged")
        s.persist()
        decision = s.t.call("position-check")
        self.assertNotIn("unchanged_gate", decision)
        s.t.call("archive-round","--json","--label","converged")
        self.assertEqual(dict(decision,state="archived"), s.t.call("position-check"))

    def test_material_unchanged_release_requires_current_evidence_and_visible_anchor(self):
        s = self.fixture(pos.NewResult)
        s.updated()
        decision = s.t.call("position-check")
        s.t.main.write_text(s.t.old+"Edited", encoding="utf-8")
        self.assertIn("before editing",s.t.call("position-check",fail=True))
        s.t.main.write_text(s.t.old, encoding="utf-8")
        record = dict(gate=decision["unchanged_gate"],direction=decision["choice"],alignment="The paper only reports controls.",
                      auditor="independent",approval="Agreed",search="Read through results and displays.",
                      quote="A worked example.")
        for invalid in [dict(quote="Absent"),dict(gate="old"),dict(auditor="editor"),dict(direction="incumbent")]:
            reg.write(s.t.root/"unchanged.json",dict(record,**invalid))
            s.t.call("archive-round","--json","--label","converged",fail=True)
        reg.write(s.t.root/"unchanged.json",record)
        s.t.call("archive-round","--json","--label","converged")
        self.assertEqual(dict(decision,state="archived"),s.t.call("position-check"))


    def test_schema_six_replay_then_new_comparison_requires_reviewed_dependency_map(self):
        class EarlierReview(deep.Workflow):
            def matrix(self):
                super().matrix()
                path = self.d/"claims.json"
                matrix = rg.read(path)
                for claim in matrix["claims"].values():
                    for field in ("depends","use","quantities"):
                        claim.pop(field)
                reg.write(path,matrix)

            def worker(self,job):
                record = super().worker(job)
                for check in record.get("checks",{}).values():
                    check.pop("focus",None)
                return record

        w = self.fixture(EarlierReview)
        w.plan(20)
        w.p["schema"]=6
        reg.write(w.d/"plan.json",w.p)
        (w.d/"plan.sha256").write_text(rg.file_hash(w.d/"plan.json"), encoding="utf-8")
        w.before_wave(9)
        w.publish(True)
        self.assertEqual(w.call("review-finish"),w.call("review-finish","--check"))
        backup = w.r/"backups"/"legacy"
        w.call("snapshot","--out",backup,"--files",*w.inputs,"--json")
        args = ["--before",backup,"--draft",w.inputs[0],"--supp",w.inputs[1],
                "--editor","editor","--workers",8,"--authority","author","--thesis","pending",
                "--approval","Choose after analysis.","--experiment","EXP-01","--tests-claim","EXP-01=C1"]
        self.assertIn("--claim-dependencies",w.call("regression-plan",*args,fail=True))
        graph = {cid:dict(depends=[],basis="Rechecked measurement.")
                 for cid in rg.read(w.d/"final.json")["verified_claims"]}
        graph["C2"]["depends"]=["C1"]
        path = w.r/"claim-dependencies.json"
        reg.write(path,graph)
        w.call("regression-plan",*args,"--claim-dependencies",path)
        s = self.fixture(pos.NewResult)
        s.log = w.r/"EXPERIMENT_LOG.md"
        s.path = w.r/"regression"/"reassessment.json"
        s.tested["links"]={"C1":"contradicts"}
        s.updated()
        self.assertEqual(w.call("position-check")["retired"],["C1","C2"])

    def test_legacy_dependencies_checked_and_propagated(self):
        c = self.fixture(reg.Comparison)
        claims = ["C1","C2"]
        path = c.home/"dependencies.json"
        with self.assertRaises(ValueError):
            rg.legacy_dependencies(claims,None)
        for depends in [["C1"],["C2"],["C3"],None]:
            reg.write(path,dict(C1=dict(depends=depends,basis="Full review."),
                                C2=dict(depends=["C1"],basis="Uses C1.")))
            with self.assertRaises(ValueError):
                rg.legacy_dependencies(claims,path)
        reg.write(path,dict(C1=dict(depends=[],basis="Root measurement."),C2=dict(depends=["C1"],basis="Uses C1.")))
        self.assertEqual(rg.position.adverse_closure(rg.legacy_dependencies(claims,path),{"C1"}),set(claims))

    def test_legacy_plan_cannot_ignore_falsification(self):
        c = self.fixture(reg.Comparison)
        c.plan()
        plan=rg.load(c.root,"plan.json")
        del plan["position"]
        reg.write(c.root/"plan.json",dict(data=plan,sha256=rg.digest(plan)))
        (c.run_dir/"EXPERIMENT_LOG.md").write_text("<!-- result EXP-01 FALSIFIED -->", encoding="utf-8")
        self.assertIn("experiment log", c.call("archive-round","--json","--label","converged",fail=True))
        c.call("archive-round","--json","--label","reviewed")
        self.assertIn("experiment log", c.call("archive-round","--json","--label","converged",fail=True))

    def test_replacement_at_either_rank_retires_original_even_on_disk(self):
        plan = dict(files=[dict(id=k,role="figure",hash="abc") for k in ("F3","F4")])
        for old in ("F3","F4"):
            row = dict(reason="Updated panel.",approval="Approved.",replacement="F5")
            evidence = dict(figure=["F3","F4","F5"])
            rg.freeze_figures(plan,evidence,dict(figure_changes={old:row}))
            self.assertNotIn(old,evidence["figure"])
            self.assertEqual(evidence["first_figure"],"F5" if old=="F3" else "F3")

    def test_withdrawn_figure_cannot_support_numeric_receipt(self):
        c = self.fixture(reg.Comparison)
        c.old=c.old+"\nGroup A got 31%, B got 24%.\n"
        c.main.write_text(c.old, encoding="utf-8")
        backup=c.home/"snap"
        c.call("snapshot","--files",c.main,c.supp,c.fig,"--out",backup,"--json")
        c.plan("--before",backup)
        c.main.write_text(c.old.replace("31%, B got 24%","24%, B got 31%").replace(
            "**Figure 1. Matched groups.**",""), encoding="utf-8")
        c.key()
        key = rg.read(c.root/"key-0.json")
        key["figure_changes"]={"F3":dict(approval="Agreed",reason="Retired plot retained on disk.",replacement=None)}
        reg.write(c.root/"key-0.json",key)
        c.call("regression-open")
        c.folder=c.root/"round-0"
        c.draft=rg.load(c.folder,"draft.json")
        self.assertFalse(c.draft["evidence"]["figure"])
        self.assertEqual(c.draft["files"]["F3"],rg.file_hash(c.fig))
        c.lock()
        data=c.decide()
        data["numeric"]={"change-1":dict(meaning="Updated arms",location="Table",evidence="Rechecked.",
                status="corrected",approval="Agreed",file="F3",visual_check="Checked",quote="Group A got 24%, B got 31%.")}
        reg.write(c.decision,data)
        self.assertIn("unknown or missing revised source", c.call("regression-finish",fail=True))
        c.fig.write_text("changed", encoding="utf-8")
        c.call("regression-status",fail=True)

    def test_stale_transfer_blocks_pass_and_permitted_context_receipt_is_sealed(self):
        import test_fix_transfersfix as transfers
        for use in (None, "context"):
            fixtures=self.fixture(transfers.Transfers)
            w=fixtures.reassessed(use)
            c=self.fixture(reg.Comparison)
            c.run_dir,c.root,c.main=w.r,w.r/"regression",w.inputs[0]
            c.key()
            c.call("regression-open")
            c.folder=c.root/"round-0"
            c.draft=rg.load(c.folder,"draft.json")
            c.lock()
            decision=c.decide()
            decision.update(direction="hidden",alignment="Reviewed the controls.")
            reg.write(c.decision,decision)
            if not use:
                self.assertIn("retired",c.call("regression-finish",fail=True))
                self.assertFalse((c.folder/"verdict.json").exists())
            else:
                self.assertEqual(c.call("regression-finish")["state"], "pass")
                c.call("archive-round","--json")
                self.assertEqual(c.call("regression-check")["state"], "pass")
                w.proof.unlink()
                c.call("regression-check",fail=True)
