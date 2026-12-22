"""Synthetic tests of strategic alternatives and the second decision after analysis."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"shared"/"scripts"))
import ms_position as pos
import ms_review as review
import test_deep_review as deep
import test_regression as reg


class ScientificReview(unittest.TestCase):
    def setUp(self):
        self.w=deep.Workflow("test_six_directions_end_to_end")
        self.w.setUp()
        self.addCleanup(self.w.doCleanups)

    def test_six_directions_and_fresh_checks_inside_fixed_budget(self):
        for n in (1,3,7,8,12,20,100,200,300,500):
            blocks={"F1.1-1":dict(tier="main")}
            jobs=review.jobs(n,blocks,review.PRESETS["all"])
            review.story.assign(jobs,n)
            review.contribution.assign(jobs)
            pos.assign(jobs)
            self.assertEqual({j["worker"] for j in jobs}-{0},set(range(1,n+1)))
            six=[j for j in jobs if j["wave"]==6]
            self.assertEqual(set(pos.LENSES),{lens for j in six for lens in j["theses"]})
            if len(six)>=6:
                self.assertTrue(all(len(j["theses"])==1 for j in six))
                self.assertTrue(any("radical" in j["theses"] and j["clean_start"] for j in six))
            plan=dict(schema=6,jobs=jobs,blocks=blocks,skills=[],sections={"F1.L1":{}})
            checks=review.checks_for(plan,{}, {})
            seats=[k for k,tasks in checks.items() if set(pos.CHECKS)&set(tasks)]
            self.assertEqual(len(seats),min(2,len(checks)))
            if len(checks)>=8:
                for k in seats:
                    self.assertFalse(any(t.startswith(("clarity:","abstracts","competition","shorter"))
                                         for t in checks[k]))

    def test_prior_opening_cannot_claim_clean_reconstruction(self):
        w=self.w
        w.plan(8)
        w.before_wave(6)
        j=w.batch()[0]
        self.assertIn("radical",j["theses"])
        self.assertFalse(j["clean_start"])
        result=w.worker(j)
        result["hypotheses"]["radical"]["access"]="evidence-only"
        deep.save(w.d/"inbox"/(j["id"]+".json"),result)
        self.assertIn("unprimed",w.call("review-advance",fail=True))
        self.assertIn("unprimed",str(w.call("review-status")["errors"]))
        result["hypotheses"].pop("hidden")
        deep.save(w.d/"inbox"/(j["id"]+".json"),result)
        self.assertIn("thesis assignments",w.call("review-advance",fail=True))

    def test_real_choice_conflict_and_immutable_frozen_review(self):
        w=self.w
        w.plan(20)
        w.before_wave(8)
        for job in w.batch():
            response=w.worker(job)
            if "position:challenge" in response["checks"]:
                response["checks"]["position:challenge"]["choice"]="hidden"
            deep.save(w.d/"inbox"/(job["id"]+".json"),response)
        result=w.call("review-advance")
        self.assertEqual(result["eligible_theses"],["hidden","incumbent"])
        w.publish(True)
        advice=deep.strategy("hidden")
        advice["dissent"]="The first reader preferred the simpler original."
        deep.save(w.d/"strategy.json",advice)
        passed=w.call("review-finish")
        self.assertEqual(passed["direction"],"hidden")
        self.assertEqual(passed,w.call("review-finish","--check"))
        md=(w.d/"POSITIONING.md").read_text(encoding="utf-8")
        for value in ("hidden","incumbent",advice["dissent"],"Fixture hidden falsifier","Preference — hidden"):
            self.assertIn(value,md)
        self.assertFalse((w.r/"regression").exists())
        self.assertEqual(w.before,{p:p.read_bytes() for p in w.inputs})
        for name in ("strategy.json","theses.json","POSITIONING.md"):
            path=w.d/name
            original=path.read_bytes()
            path.write_text("{}")
            w.call("review-finish","--check",fail=True)
            path.write_bytes(original)

    def test_suppressed_dissent_and_unsafe_recommendation(self):
        w=self.w
        w.plan(20)
        w.before_wave(8)
        for job in w.batch():
            response=w.worker(job)
            if "position:challenge" in response["checks"]:
                response["checks"]["position:challenge"]["ratings"]["hidden"]["supported"]=False
            deep.save(w.d/"inbox"/(job["id"]+".json"),response)
        self.assertEqual(w.call("review-advance")["eligible_theses"],["incumbent"])
        w.publish(True)
        deep.save(w.d/"strategy.json",deep.strategy("hidden"))
        self.assertIn("supported thesis",w.call("review-finish",fail=True))
        self.assertFalse((w.d/"POSITIONING.md").exists())
        deep.save(w.d/"strategy.json",deep.strategy("hold"))
        w.call("review-finish")
        self.assertIn("unresolved",w.call("archive-round","--json","--label","converged",fail=True))
        self.assertIn("**Withheld**",(w.d/"POSITIONING.md").read_text(encoding="utf-8"))

    def test_complete_scientific_briefs_no_cosmetic_duplicates(self):
        base=deep.position_package()
        pos.validate(base,["C1"])
        for missing in (*pos.BRIEF,"claims"):
            obj=deepcopy(base)
            del obj["finalists"]["hidden"][missing]
            with self.assertRaises(ValueError):
                pos.validate(obj,["C1"])
        for key in ("thesis","abstract"):
            obj=deepcopy(base)
            obj["finalists"]["hidden"][key]=obj["finalists"]["incumbent"][key].upper()+"!"
            with self.assertRaises(ValueError):
                pos.validate(obj,["C1"])
        obj=deepcopy(base)
        obj["screen"]["contrarian"].update(status="merge",into="application")
        with self.assertRaises(ValueError):
            pos.validate(obj,["C1"])
        obj["screen"]["contrarian"]["into"]="hidden"
        pos.validate(obj,["C1"])
        with self.assertRaises(ValueError):
            pos.validate(obj,["C2"])

    def test_blind_counterbalancing_and_no_forced_pivot(self):
        finalists=deep.position_package()["finalists"]
        first=deep.compare_position(finalists)
        other=deep.compare_position(finalists,True)
        for bad in (dict(first),dict(other,blind=False),dict(other,order=["hidden"]),
                    dict(other,bias=""),dict(other,choice="contrarian"),dict(other,screen="")):
            with self.assertRaises(ValueError):
                pos.check_comparisons(finalists,[first,bad])
        for key in pos.CRITERIA:
            bad=deepcopy(other)
            del bad["ratings"]["incumbent"][key]
            with self.assertRaises(ValueError):
                pos.check_comparisons(finalists,[first,bad])
        self.assertEqual(pos.check_comparisons(finalists,[first,dict(verdict="hold",reason="Exposed")]),[])
        self.assertEqual(pos.check_comparisons({},[deep.compare_position([])]),[])
        pos.advise(deep.strategy("hold"),[])
        self.assertFalse(pos.eligible(deep.position_package(),dict(
            position=first,**{"claim:C1":{"verdict":"pass"},"challenge:C1":{"verdict":"hold"}})))

    def test_old_schema_five_does_not_require_new_work(self):
        w=self.w
        w.plan(20)
        w.p["schema"]=5
        for job in w.p["jobs"]:
            for key in ("theses","clean_start"):
                job.pop(key,None)
        deep.save(w.d/"plan.json",w.p)
        (w.d/"plan.sha256").write_text(review.sha256_file(w.d/"plan.json"))
        w.before_wave(9)
        w.publish(True)
        passed=w.call("review-finish")
        self.assertIsNone(passed["direction"])
        self.assertEqual(passed,w.call("review-finish","--check"))
        self.assertFalse((w.d/"POSITIONING.md").exists())

    def test_autonomous_incumbent_is_a_bounded_option(self):
        w=self.w
        w.complete(20)
        backup=w.r/"backups"/"edition"
        w.call("snapshot","--out",backup,"--files",*w.inputs,"--json")
        args=["--before",backup,"--draft",w.inputs[0],"--supp",w.inputs[1],
              "--editor","editor","--workers",8,"--authority","autonomous","--approval","Author allowed minor work"]
        w.call("regression-plan",*args,"--thesis","incumbent")
        self.assertEqual(w.call("position-check")["thesis"],"Fixture incumbent thesis")
        deep.save(w.d/"theses.json",{})
        self.assertIn("Changed theses",w.call("position-check",fail=True))

    def test_full_review_pivot_retest_and_archive(self):
        w=self.w
        review_out=w.complete(100,"--parallel",20)
        self.assertEqual(review_out["direction"],"incumbent")
        backup=w.r/"backups"/"controlled"
        w.call("snapshot","--out",backup,"--files",*w.inputs,"--json")
        w.call("regression-plan","--before",backup,"--draft",w.inputs[0],"--supp",w.inputs[1],
               "--editor","editor","--workers",20,"--authority","author","--thesis","pending",
               "--approval","Choose after the matched trial.","--experiment","EXP-01","--tests-claim","EXP-01=C1")
        w.call("position-check",fail=True)
        setup=NewResult("test_reopening_triggers_before_revision_comparison")
        setup.setUp()
        self.addCleanup(setup.doCleanups)
        setup.log=w.r/"EXPERIMENT_LOG.md"
        setup.path=w.r/"regression"/"reassessment.json"
        setup.tested["links"]={"C1":"contradicts"}
        setup.updated()
        decision=w.call("position-check")
        self.assertEqual(decision["choice"],"hidden")
        self.assertEqual(decision["material"],["EXP-01"])
        t=setup.t
        t.main,t.root,t.run_dir=w.inputs[0],w.r/"regression",w.r
        t.start()
        self.assertEqual(len(t.draft["jobs"]),20)
        t.lock()
        data=t.decide()
        t.call("regression-finish",fail=True)
        reg.write(t.decision,dict(data,direction="hidden",alignment="Checked the matched control and limits."))
        w.defer_all()
        final=t.call("regression-finish")
        self.assertEqual(final["state"],"pass")
        report=Path(final["report"]).read_text(encoding="utf-8")
        self.assertIn("Fixture hidden thesis",report)
        self.assertIn("EXP-01",report)
        archived=t.call("archive-round","--json")
        self.assertIn("EXPERIMENT_LOG.md",archived["moved_files"])
        self.assertEqual(t.call("regression-check"),final)
        self.assertEqual(t.call("position-check"),decision)
        (Path(archived["archive_dir"])/"EXPERIMENT_LOG.md").write_text("Altered analysis")
        t.call("regression-check",fail=True)

    def test_review_is_not_permission_to_rewrite(self):
        w=self.w
        w.complete(20)
        backup=w.r/"backups"/"edition"
        w.call("snapshot","--out",backup,"--files",*w.inputs,"--json")
        args=["--before",backup,"--workers",8,"--draft",w.inputs[0],"--supp",w.inputs[1],"--editor","editor"]
        w.call("regression-plan",*args,fail=True)
        for lens in ("hidden","contrarian","pending"):
            w.call("regression-plan",*args,"--thesis",lens,"--authority","autonomous","--approval","Scope",fail=True)
        w.call("regression-plan",*args,"--thesis","hidden","--authority","author","--approval","Use the second finding")
        self.assertEqual(w.call("position-check")["choice"],"hidden")
        (w.d/"POSITIONING.md").write_text("Substitute")
        w.call("position-check",fail=True)


class NewResult(unittest.TestCase):
    def setUp(self):
        t=self.t=reg.Comparison("test_lock_and_budget")
        t.setUp()
        self.addCleanup(t.doCleanups)
        t.plan("--experiment","EXP-01")
        self.log=t.run_dir/"EXPERIMENT_LOG.md"
        self.path=t.root/"reassessment.json"
        self.tested=dict(outcome="FALSIFIED",central=True,verified=True,effect="weakens",
                         reason="The original gain vanished with the independent comparator.",
                         audit="Confirmed from source data.",auditor="data-auditor",links={},
                         independent="New test in the standalone draft.",finding="The comparator erased the apparent gain.")
        self.data=dict(results={"EXP-01":self.tested})
        self.persist()

    def persist(self):
        self.log.write_text("Test outcome.\n<!-- result EXP-01 "+self.tested["outcome"]+" -->\n",encoding="utf-8")
        deep.save(self.path,dict(log_sha256=review.sha256_file(self.log),assessment=self.data))

    def updated(self):
        pitches=deep.position_package()["finalists"]
        for key,pitch in pitches.items():
            pitch.update(claims=["EXP-01"],support={"EXP-01":"A null on the new population."},addresses=["EXP-01"],delta="Narrow the claim to the tested population.",
                         evidence_check="Keep the failed primary comparison visible.")
        checks=[dict(deep.compare_position(pitches,reverse),agent="reader-"+str(i))
                for i,reverse in enumerate((False,True))]
        self.data.update(change="The original population claim failed.",approval="Approved the verified restricted case.",
                         implementation="Reorder the narrative and carry over both controls.",
                         authority="author",selected="hidden",finalists=pitches,comparisons=checks,
                         strategy=deep.strategy("hidden"))
        self.persist()

    def test_reopening_triggers_before_revision_comparison(self):
        t=self.t
        for outcome in ("FALSIFIED","PARTIAL_OR_NARROWED","NULL","UNEXPECTED"):
            self.tested.update(outcome=outcome,effect="unchanged")
            self.persist()
            self.assertIn("Reopen",t.call("position-check",fail=True))
        self.tested.update(outcome="CONFIRMED",effect="strengthens")
        self.persist()
        t.main.write_text(t.old+"New claim")
        self.assertIn("Reopen",t.call("regression-open",fail=True))
        self.assertFalse((t.root/"round-0").exists())

    def test_no_hidden_or_unaccounted_experiments(self):
        self.path.unlink()
        self.log.unlink()
        self.t.call("position-check",fail=True)
        self.tested.update(outcome="CONFIRMED",effect="unchanged")
        self.persist()
        self.assertEqual(self.t.call("position-check")["choice"],"incumbent")
        self.log.write_text("Untracked change.")
        self.t.call("position-check",fail=True)
        for log in ["No markers","<!-- result NEW NULL -->","<!-- result EXP-01 BAD -->",
                    "<!-- result EXP-01 NULL -->\n<!-- result EXP-01 NULL -->"]:
            self.log.write_text(log)
            deep.save(self.path,dict(log_sha256=review.sha256_file(self.log),assessment=self.data))
            self.t.call("position-check",fail=True)

    def test_decisive_negative_result_requires_fresh_readers_and_author(self):
        self.updated()
        base=deepcopy(self.data)
        for bad in (dict(authority="autonomous"),dict(selected="contrarian"),
                    dict(approval=""),dict(comparisons=base["comparisons"][:1]),
                    dict(comparisons=[base["comparisons"][0],dict(base["comparisons"][1],agent="editor")]),
                    dict(comparisons=[base["comparisons"][0],dict(base["comparisons"][1],agent="reader-0")])):
            self.data=dict(base,**bad)
            self.persist()
            self.t.call("position-check",fail=True)
        self.data=deepcopy(base)
        self.data["finalists"]["hidden"]["addresses"]=[]
        self.persist()
        self.t.call("position-check",fail=True)
        self.data=base
        self.data["results"]["EXP-01"]["verified"]=False
        self.persist()
        self.t.call("position-check",fail=True)

    def test_recheck_readers_do_not_judge_their_own_rewrite(self):
        t=self.t
        self.updated()
        self.assertEqual(t.call("position-check")["choice"],"hidden")
        t.start()
        t.fill()
        path=t.folder/"inbox"/"R0002.json"
        deep.save(path,dict(review.read(path),agent="reader-1"))
        t.call("regression-lock",fail=True)
        t.lock()
        data=t.decide()
        t.call("regression-finish",fail=True)
        deep.save(t.decision,dict(data,direction="hidden",alignment="Verified the controls.",auditor="reader-0"))
        t.call("regression-finish",fail=True)
        deep.save(t.decision,dict(data,direction="hidden",alignment="Verified the controls."))
        closed=t.call("regression-finish")
        self.assertEqual(closed["state"],"pass")
        t.call("archive-round","--json")
        self.assertEqual(t.call("regression-check"),closed)
        self.data["approval"]="Changed decision"
        self.persist()
        t.call("regression-check",fail=True)

    def test_unchanged_auxiliary_null_and_falsifier(self):
        self.tested.update(outcome="NULL",central=False,effect="unchanged")
        self.persist()
        original = self.t.call("position-check")
        self.assertEqual(original["material"],[])
        self.tested.update(outcome="NOT_RUN",verified=True)
        self.persist()
        self.t.call("position-check",fail=True)
        self.tested.update(verified=False)
        self.persist()
        self.t.call("position-check",fail=True)
        self.assertIn("supersession",self.t.call("position-check","--renew-approval","Confirmed omitted test",fail=True))
        record = review.read(self.path)
        record["supersession"] = dict(previous=original["preedit"], author="Fixture author",
                approval="Agreed to correct a placeholder.", reinstatements={},
                results={"EXP-01":"The log mistakenly described an unrun test as a null."})
        deep.save(self.path, record)
        self.assertEqual(self.t.call("position-check","--renew-approval","Confirmed omitted test")["choice"],"incumbent")

    def test_changed_synthesis_and_auditor_independence(self):
        self.updated()
        self.data["comparisons"][0]["agent"]="data-auditor"
        self.persist()
        self.t.call("position-check",fail=True)
        self.updated()
        self.tested["auditor"]="editor"
        self.persist()
        self.t.call("position-check",fail=True)
        self.tested["auditor"]="data-auditor"
        self.persist()
        self.t.call("position-check")
        self.t.start()
        self.data["change"]="Changed after candidate freeze."
        self.persist()
        self.t.call("position-check",fail=True)

    def test_unplanned_extra_result_needs_a_permission_record(self):
        self.tested.update(outcome="CONFIRMED",effect="unchanged")
        self.persist()
        self.log.write_text("<!-- result EXP-01 CONFIRMED -->\n<!-- result NEW NULL -->")
        extra=dict(self.tested,central=False,outcome="NULL")
        self.data["results"]["NEW"]=extra
        record=dict(log_sha256=review.sha256_file(self.log),assessment=self.data)
        deep.save(self.path,record)
        self.t.call("position-check",fail=True)
        extra["permission"]="Author approved a follow-up control."
        deep.save(self.path,record)
        self.assertEqual(self.t.call("position-check")["material"],[])
