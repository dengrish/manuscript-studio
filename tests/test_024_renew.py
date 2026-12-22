"""Role separation and explicit evidence corrections in renewed pre-edit approvals."""
from copy import deepcopy
import unittest

import test_position as fixtures
from test_position import deep, pos, reg
import ms_renewal as renewal

rg = reg.rg
RENEW = ("position-check", "--renew-approval", "Author approved the reviewed change.")


class Renewal(unittest.TestCase):
    def fixture(self, cls=fixtures.NewResult):
        case = cls()
        case.setUp()
        self.addCleanup(case.doCleanups)
        return case

    def test_cross_role_reuse_and_approval_only(self):
        f = self.fixture()
        f.updated()
        old = f.t.call("position-check")
        f.data["approval"] += " Administrative correction."
        f.persist()
        changed = f.t.call(*RENEW)
        self.assertNotEqual(old["preedit"], changed["preedit"])
        self.assertEqual(changed, f.t.call("position-check"))
        check = f.data["comparisons"][0]
        check["agent"], f.tested["auditor"] = f.tested["auditor"], check["agent"]
        f.persist()
        self.assertIn("roles", f.t.call(*RENEW, fail=True))
        f.tested["auditor"] = "fresh-auditor"
        f.persist()
        self.assertIn("roles", f.t.call(*RENEW, fail=True))
        check["agent"] = "new-reader"
        f.persist()
        f.t.call(*RENEW)
        check["agent"] = "reader-0"
        f.persist()
        self.assertIn("fresh independent", f.t.call(*RENEW, fail=True))

    def test_new_material_needs_new_readers_and_attested_packet(self):
        f = self.fixture()
        f.updated()
        f.t.call("position-check")
        f.data["finalists"]["hidden"]["thesis"] = "Different conclusion after review."
        f.persist()
        self.assertIn("packet_sha256", f.t.call(*RENEW, fail=True))
        key = renewal.packet(rg.read(f.path), {})
        checks = f.data["comparisons"]
        for row in checks:
            row["packet_sha256"] = key
        f.persist()
        self.assertIn("fresh independent", f.t.call(*RENEW, fail=True))
        for row in checks:
            row["agent"] += "-new"
        f.persist()
        self.assertEqual(f.t.call(*RENEW), f.t.call("position-check"))
        f.data["finalists"]["incumbent"]["abstract"] += " Modified."
        f.persist()
        self.assertIn("packet_sha256", f.t.call(*RENEW, fail=True))

    def test_script_change_cannot_be_approved_by_whitespace(self):
        f = self.fixture()
        t = self.fixture(reg.Comparison)
        script = t.home/"audit.py"
        script.write_text("print(1)\n", encoding="utf-8")
        backup = t.home/"stage1"
        t.call("snapshot","--files",t.main,t.supp,t.fig,script,"--out",backup,"--json")
        t.plan("--before",backup,"--companion",script,"--experiment","EXP-01","--stage1-script",script)
        f.path,f.log = t.root/"reassessment.json",t.run_dir/"EXPERIMENT_LOG.md"
        f.updated()
        f.tested["audit_inputs"] = dict(log_sha256=rg.file_hash(f.log), scripts={"F4":rg.file_hash(script)})
        f.persist()
        t.call("position-check")
        script.write_text("print(2)\n", encoding="utf-8")
        f.data["approval"] += " "
        f.persist()
        self.assertIn("audit_inputs",t.call(*RENEW, fail=True))
        scripts = {"F4":rg.file_hash(script)}
        f.tested["audit_inputs"]["scripts"] = scripts
        f.persist()
        self.assertIn("packet_sha256", t.call(*RENEW, fail=True))
        key = renewal.packet(rg.read(f.path), scripts)
        for row in f.data["comparisons"]:
            row.update(agent=row["agent"]+"-fresh",packet_sha256=key)
        f.persist()
        self.assertEqual(t.call(*RENEW), t.call("position-check"))

    def test_optional_future_script_absence_is_sealed(self):
        f = self.fixture()
        t = self.fixture(reg.Comparison)
        script = t.home/"optional.py"
        backup = t.home/"stage1"
        t.call("snapshot","--files",t.main,t.supp,t.fig,script,"--out",backup,"--json")
        t.plan("--before",backup,"--companion",script,"--experiment","EXP-01",
               "--optional-experiment","EXP-01","--stage1-script",script)
        f.path,f.log = t.root/"reassessment.json",t.run_dir/"EXPERIMENT_LOG.md"
        f.tested.update(effect="unchanged", central=False, verified=False, outcome="NOT_RUN")
        f.persist()
        self.assertEqual(t.call("position-check")["unused_scripts"], ["F4"])
        self.assertIsNone(rg.load(t.root,"position-000000.json")["scripts"]["F4"])
        script.write_text("print(1)\n", encoding="utf-8")
        self.assertIn("script", t.call("regression-status", fail=True))

    def test_confirmed_noedit_auditor_stays_exposed(self):
        f = self.fixture()
        f.updated()
        t = f.t
        gate = t.call("position-check")
        path = t.root/"unchanged.json"
        reg.write(path,dict(gate=gate["unchanged_gate"],direction=gate["choice"],
                  alignment="The draft covers the controls.",auditor="agent-R0001",
                  approval="Agreed",search="Figures and supplements.",quote="A worked example."))
        self.assertFalse(rg.verify_archive(t.run_dir,"converged"))
        path.unlink()
        self.assertEqual(renewal.noedit_auditors(t.root), {"agent-R0001"})
        t.start()
        t.fill()
        t.call("regression-lock",fail=True)

    def test_expired_export_cannot_erase_an_accepted_refutation(self):
        f = self.fixture()
        w = self.fixture(deep.Workflow)
        w.plan(20)
        for row in w.rows:
            row.update(protected=False, to=w.p["blocks"][row["ids"][0]]["tier"])
            row.pop("card")
        w.before_wave(9)
        w.publish(True)
        w.call("review-finish")
        backup = w.r/"backups"/"comparison"
        w.call("snapshot","--out",backup,"--files",*w.inputs,"--json")
        w.call("regression-plan","--before",backup,"--draft",w.inputs[0],"--supp",w.inputs[1],
               "--editor","editor","--workers",8,"--authority","author","--thesis","incumbent",
               "--approval","Proceed with the current objective.","--experiment","EXP-01",
               "--tests-claim","EXP-01=C2")
        f.path,f.log = w.r/"regression"/"reassessment.json",w.r/"EXPERIMENT_LOG.md"
        f.tested.update(outcome="CONFIRMED",effect="unchanged",links={"C2":"confirms"},
                        reason="Control confirms secondary finding.",finding="Secondary finding reproduced.")
        f.persist()
        old_log, old_file = f.log.read_bytes(), rg.read(f.path)
        f.updated()
        f.data["results"]["NEW"] = dict(f.tested, outcome="FALSIFIED",effect="weakens",
            links={"C1":"contradicts"},permission="Author requested replication.",
            reason="The larger study reverses the estimate.",finding="The primary claim was refuted.")
        for brief in f.data["finalists"].values():
            brief.update(addresses=["NEW"],claims=["NEW"],support={"NEW":"The headline must be revised."})
        f.log.write_text(f.log.read_text()+"<!-- result NEW FALSIFIED -->\n")
        reg.write(f.path,dict(log_sha256=rg.sha256_file(f.log),assessment=f.data))
        old = w.call("position-check")
        self.assertIn("C1", old["retired"])
        f.log.write_bytes(old_log)
        reg.write(f.path,old_file)
        self.assertIn("supersession", w.call(*RENEW, fail=True))
        old_file["supersession"] = dict(previous=old["preedit"], author="Fixture author",
            approval="Withdrawal approved after review.",results={"NEW":"Misidentified sample."},
            reinstatements={})
        reg.write(f.path,old_file)
        self.assertIn("C1", w.call(*RENEW, fail=True))
        old_file["supersession"]["reinstatements"] = {"C1":"The conflicting sample belongs to another study."}
        reg.write(f.path,old_file)
        self.assertIn("audit_inputs", w.call(*RENEW, fail=True))
        old_file["assessment"]["results"]["EXP-01"]["audit_inputs"] = dict(
            log_sha256=old_file["log_sha256"], scripts={})
        reg.write(f.path,old_file)
        corrected = w.call(*RENEW)
        self.assertIn("unchanged_gate", corrected)
        self.assertEqual(corrected, w.call("position-check"))
        self.assertIn("unchanged",w.call("archive-round","--json","--label","converged",fail=True))

    def test_link_change_needs_transitive_reinstatement(self):
        previous = dict(retired=["C1","C2"], assessment_data=dict(assessment=dict(results={
            "E":dict(outcome="FALSIFIED",links={"C1":"contradicts"})})))
        current = deepcopy(previous["assessment_data"])
        current["assessment"]["results"]["E"]["links"] = {}
        current["supersession"] = dict(author="Author",approval="Verified independence.",
                previous=rg.digest(previous),results={"E":"Wrong cohort."},reinstatements={"C1":"Primary valid."})
        with self.assertRaisesRegex(ValueError, "C2"):
            renewal.corrections([previous], current, [])
        current["supersession"]["reinstatements"]["C2"] = "Restored prerequisite."
        renewal.corrections([previous], current, [])

    def test_retired_statement_cannot_be_reissued_as_new_evidence(self):
        f = self.fixture()
        f.updated()
        graph = {"C1":dict(depends=[]), "C2":dict(depends=["C1"])}
        base = dict(experiments=["EXP-01"],choice="incumbent",graph=graph,claims=list(graph))
        f.tested["links"] = {"C1":"contradicts"}
        claims = {"C2":dict(statement="The primary result holds across all sites.")}
        for field in ("thesis", "abstract"):
            data = deepcopy(f.data)
            data["finalists"]["hidden"][field] = claims["C2"]["statement"]
            with self.assertRaisesRegex(ValueError, "C2"):
                pos.reconsider(base, {"EXP-01":"FALSIFIED"}, data, set(), claims=claims)

    def test_held_interpretation_is_not_a_blanket_veto(self):
        package = deep.position_package()
        data = {"hierarchy":dict(verdict="hold"),"claim:C1":dict(verdict="pass"),
                "position":deep.compare_position(package["finalists"])}
        central = "Reversal persists beyond this cohort."
        args = dict(hierarchy=dict(roles=dict(central=dict(account=central))),
                    presentation=dict(role_claims={"central":["C1"]}))
        pitch = package["finalists"]["hidden"]
        pitch["roles"] = ["central"]
        self.assertEqual(pos.eligible(package,data,7,**args),["incumbent"])
        pitch.update(roles=[],thesis=central)
        self.assertEqual(pos.eligible(package,data,7,**args),["incumbent"])
        data["hierarchy"]["verdict"] = "pass"
        self.assertEqual(pos.eligible(package,data,7,**args),["hidden","incumbent"])

    def test_legacy_replay_does_not_authorise_new_versions(self):
        f = self.fixture()
        f.updated()
        root = f.t.root
        plan = rg.checked_plan(root)
        plan.pop("approval_version")
        state = rg._assessed_direction(root, plan)
        state["reviewers"].sort()
        old = dict(reviewers=state["reviewers"], record=state["record"], scripts={},
                   previous=None, stamp=rg.digest([plan, state, {}]))
        rg.saved(root, "position-000000.json", old)
        self.assertEqual(rg.scientific_direction(root,plan)["preedit"], rg.digest(old))
        f.data["approval"] += " Changed."
        f.persist()
        with self.assertRaisesRegex(ValueError, "historical"):
            rg.scientific_direction(root,plan,approve=True,renew="Requested")

    def test_noedit_cannot_declare_a_visible_retirement_absent(self):
        f = self.fixture()
        t = f.t
        plan = rg.checked_plan(t.root)
        plan["position"]["graph"] = {"C1":dict(statement="A worked example.")}
        strategy = dict(choice="incumbent",retired=["C1"],material=["EXP-01"],reviewers=[])
        reg.write(t.root/"unchanged.json",dict(gate=rg.unchanged_gate(plan,strategy),direction="incumbent",
                alignment="Unchanged.",auditor="unused",approval="Agreed",search="Figures and supplements.",
                quote="A worked example.",retirements=dict(C1=dict(status="absent",reason="No longer used.",
                approval="Agreed",search="Entire paper."))))
        with self.assertRaisesRegex(ValueError,"still visible"):
            rg.check_unchanged(t.root, plan, strategy)

    def test_archive_includes_only_accepted_noedit_audit(self):
        f = self.fixture()
        f.updated()
        t = f.t
        gate = t.call("position-check")
        path = t.root/"unchanged.json"
        row = dict(gate=gate["unchanged_gate"],direction=gate["choice"],
                   alignment="The draft covers the controls.",auditor="unused",
                   approval="Agreed",search="Figures and supplements.",quote="A worked example.")
        reg.write(path,dict(row, quote="Missing quote."))
        t.call("archive-round","--json","--label","converged",fail=True)
        self.assertFalse(renewal.noedit_auditors(t.root))
        reg.write(path,row)
        release = t.call("archive-round","--json","--label","converged")
        manifest = rg.read(rg.Path(release["archive_dir"])/"manifest.json")
        name = "regression/noedit-"+rg.digest(row)+".json"
        self.assertEqual(manifest["dependencies"][name],rg.file_hash(t.run_dir/name))
        self.assertEqual(t.call("position-check"),dict(gate,state="archived"))

    def test_deferred_noedit_review_grants_no_approval(self):
        f = self.fixture()
        f.updated()
        t = f.t
        gate = t.call("position-check")
        reg.write(t.root/"unchanged.json",dict(gate=gate["unchanged_gate"], auditor="unused"))
        t.call("archive-round","--json","--label","converged",fail=True)
        t.call("archive-round","--json","--label","reviewed")
        self.assertFalse(renewal.noedit_auditors(t.root))
        self.assertEqual(t.call("position-check")["state"], "archived")
