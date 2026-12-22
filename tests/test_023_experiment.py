"""Synthetic approval, measurement and private checkpoint regressions."""
from copy import deepcopy
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import test_position as fixtures
from test_position import deep, pos, reg

rg = reg.rg
FINDING = "The external sample had 117 positives among 1,000 observations (11.7%)."


def quantity(value="11.7%", quote=FINDING):
    return dict(value=value, entity="external sample", comparator="none", endpoint="positive rate",
                unit="%", denominator="1,000 observations", direction="rate",
                source="Independent result log", source_quote=quote)


class ExperimentChecks(unittest.TestCase):
    def fixture(self, cls=fixtures.NewResult):
        case = cls()
        case.setUp()
        self.addCleanup(case.doCleanups)
        return case

    def numerical(self):
        f = self.fixture()
        f.tested.update(central=False, outcome="CONFIRMED", effect="unchanged", finding=FINDING,
                        quantities=[quantity("117 of 1,000"),quantity()])
        f.log.write_text("<!-- result EXP-01 CONFIRMED -->\n"+FINDING+"\n", encoding="utf-8")
        reg.write(f.path,dict(log_sha256=rg.file_hash(f.log),assessment=f.data))
        return f

    def test_missing_strategic_check_after_material_result(self):
        f = self.fixture()
        f.updated()
        for key in ("test","risk","rival","rival_reason","focus"):
            with self.subTest(key=key):
                record = deepcopy(f.data)
                del (record["strategy"] if key!="focus" else record["comparisons"][1])[key]
                reg.write(f.path,dict(log_sha256=rg.file_hash(f.log),assessment=record))
                f.t.call("position-check",fail=True)
        self.assertFalse(list(f.t.root.glob("position-*.json")))

    def test_skipped_and_changed_approval_block_open_even_when_well_formed(self):
        f = self.fixture()
        t = f.t
        f.updated()
        t.main.write_text(t.old+"New claim.\n", encoding="utf-8")
        t.key()
        self.assertIn("position-check",t.call("regression-open",fail=True))
        t.main.write_text(t.old,encoding="utf-8")
        gate = t.call("position-check")
        self.assertEqual(gate,t.call("position-check"))
        t.main.write_text(t.old+"New claim.\n", encoding="utf-8")
        f.data["selected"] = "incumbent"
        f.persist()
        self.assertIn("before editing",t.call("position-check","--renew-approval","Requested",fail=True))
        self.assertIn("pre-edit",t.call("regression-open",fail=True))
        self.assertFalse((t.root/"round-0").exists())
        t.main.write_text(t.old,encoding="utf-8")
        self.assertIn("renew-approval",t.call("position-check",fail=True))
        second = t.call("position-check","--renew-approval","Author confirmed new limits.")
        self.assertEqual(second["choice"],"incumbent")
        self.assertNotEqual(second["preedit"],gate["preedit"])
        f.data["selected"] = "hidden"
        f.persist()
        self.assertIn("pre-edit",t.call("regression-open",fail=True))
        f.data["selected"] = "incumbent"
        f.persist()
        t.start()
        self.assertEqual(second,t.call("position-check"))
        (t.root/"position-000000.json").unlink()
        self.assertIn("Broken pre-edit",t.call("regression-status",fail=True))

    def test_coherent_evidence_substitution_after_precheck(self):
        f = self.numerical()
        t = f.t
        t.call("position-check")
        t.main.write_text(t.old+"New control.\n",encoding="utf-8")
        t.key()
        rewrite = lambda text: text.replace("117","711").replace("11.7%","71.1%")
        f.log.write_text(rewrite(f.log.read_text(encoding="utf-8")),encoding="utf-8")
        f.path.write_text(rewrite(f.path.read_text(encoding="utf-8")),encoding="utf-8")
        reg.write(f.path,dict(rg.read(f.path),log_sha256=rg.file_hash(f.log)))
        self.assertIn("pre-edit decision",t.call("regression-open",fail=True))

    def test_renewal_keeps_earlier_reviewers_out_of_all_comparison_roles(self):
        f = self.fixture()
        f.updated()
        t = f.t
        initial = t.call("position-check")
        for i,row in enumerate(f.data["comparisons"]):
            row["agent"] = f"replacement-{i}"
        f.tested["auditor"] = "new-compute-auditor"
        f.persist()
        latest = t.call("position-check","--renew-approval","Author confirmed replacement checks.")
        expected = set(initial["reviewers"]) | {"replacement-0","replacement-1","new-compute-auditor"}
        self.assertEqual(set(latest["reviewers"]),expected)
        self.assertEqual(rg.load(t.root,"position-000001.json")["reviewers"],sorted(expected))
        record = dict(gate=latest["unchanged_gate"],direction="hidden",alignment="Draft aligned.",
                      auditor="data-auditor",approval="Agreed",search="Figures and supplements.",
                      quote="A worked example.")
        reg.write(t.root/"unchanged.json",record)
        self.assertIn("independent auditor",t.call("archive-round","--json","--label","converged",fail=True))
        t.start()
        t.fill()
        seat = t.folder/"inbox"/"R0002.json"
        reg.write(seat,dict(rg.read(seat),agent="reader-0"))
        t.call("regression-lock",fail=True)
        t.fill()
        answers = t.fresh()
        answers["whole1"]["agent"] = "reader-1"
        reg.write(t.folder/"readers.json",answers)
        self.assertIn("Fresh retests",t.call("regression-lock",fail=True))
        t.lock()
        decision = dict(t.decide(),direction="hidden",alignment="Reviewed controls.")
        reg.write(t.decision,dict(decision,auditor="data-auditor"))
        t.call("regression-finish",fail=True)
        reg.write(t.decision,decision)
        self.assertEqual(t.call("regression-finish")["state"],"pass")
        self.assertEqual(t.call("regression-check")["state"],"pass")

    def test_pivot_and_prior_obligations_survive_together(self):
        f = self.numerical()
        t = f.t
        gate = t.call("position-check")
        prior = dict(evidence=dict(quantities=dict(C1=[{"value":"7"}])))
        self.assertEqual(set(rg.evidence_bundle(prior,gate)["quantities"]), {"EXP-01","C1"})
        self.assertEqual(set(prior["evidence"]["quantities"]), {"C1"})
        bad = FINDING.replace("11.7%", "71.1%")
        t.old += "\n"+bad+"\n"
        t.start()
        t.lock()
        data = t.decide()
        expected = t.locked["evidence"]["numeric"]
        self.assertEqual(set(expected), {"EXP-01.1","EXP-01.2"})
        data.update(direction="incumbent",alignment="Added external estimate.")
        reg.write(t.decision,data)
        self.assertIn("EXP-01.2",t.call("regression-finish",fail=True))
        data["numeric"] = {key:dict(status="preserved", evidence="Compared counts.",meaning="Same endpoint",
                                      location="Results",file="F1",quote=bad) for key in expected}
        reg.write(t.decision,data)
        self.assertIn("EXP-01.2",t.call("regression-finish",fail=True))

    def test_numerical_reconciliation_positive_control(self):
        f = self.numerical()
        t = f.t
        t.call("position-check")
        t.old += "\n"+FINDING+"\n"
        t.start()
        t.lock()
        data = t.decide()
        data.update(direction="incumbent",alignment="Added the external estimate.")
        data["numeric"] = {key:dict(status="preserved", evidence="Compared counts.",meaning="Same endpoint",
                                      location="Results",file="F1",quote=FINDING)
                           for key in t.locked["evidence"]["numeric"]}
        reg.write(t.decision,data)
        result = t.call("regression-finish")
        self.assertEqual(result["state"],"pass")
        t.call("archive-round","--json")
        self.assertEqual(result,t.call("regression-check"))

    def test_no_edit_must_account_for_new_measured_values(self):
        f = self.numerical()
        t = f.t
        gate = t.call("position-check")
        record = dict(gate=gate["unchanged_gate"],direction="incumbent",alignment="Result omitted.",
                      auditor="unused",approval="Agreed",search="Figures and supplements.",quote="A worked example.")
        reg.write(t.root/"unchanged.json",record)
        self.assertIn("EXP-01.1",t.call("archive-round","--json","--label","converged",fail=True))

    def test_missing_quantity_wrong_experiment_and_partial_number(self):
        log = "<!-- result X CONFIRMED -->\nExternal rate 11.7%.\n<!-- result Y NULL -->\nOther rate 0.0%."
        for values in ([], [quantity(quote="Other rate 0.0%")], [quantity("11", "11")],
                       [quantity("11.7","External rate 11.7")], [quantity("11.7%","11.7")]):
            results = dict(X=dict(finding="External rate 11.7%.",verified=True,quantities=values),
                           Y=dict(finding="No increase.",verified=True,
                                  quantities=[quantity("0.0%", "Other rate 0.0%")]))
            with self.subTest(values=values),self.assertRaises(ValueError):
                rg.experiment_quantities(log, results)
        results["X"]["quantities"] = [quantity(quote="External rate 11.7%")]
        self.assertEqual(set(rg.experiment_quantities(log,results)),{"X","Y"})
        del results["Y"]["quantities"]
        with self.assertRaisesRegex(ValueError, "Y: register logged measurements"):
            rg.experiment_quantities(log,results)
        metadata = log.replace("Other rate 0.0%", "Tool version 2.0")
        results["Y"]["non_result_numbers"] = "Only the tool version number."
        self.assertEqual(set(rg.experiment_quantities(metadata,results)),{"X"})

    def test_select_repeated_source_occurrence(self):
        source = "<!-- result X CONFIRMED -->\nRate 11.7%.\n\nRate 11.7%."
        value = quantity(quote="Rate 11.7%.")
        results = dict(X=dict(finding="Rate 11.7%.",verified=True,quantities=[value]))
        with self.assertRaises(ValueError):
            rg.experiment_quantities(source,results)
        value["source_occurrence"] = 2
        self.assertEqual(rg.experiment_quantities(source,results)["X"][0]["source_occurrence"],2)

    def test_predeclared_optional_retention_only(self):
        edges = dict(C1=dict(depends=[]), C2=dict(depends=["C1"]), C3=dict(depends=[]))
        base = dict(experiments=["X"], choice="incumbent", targets={"X":["C1"]},
                    claims=["C1","C2"], graph=edges, optional=["X"])
        item = dict(effect="unchanged",reason="Optional robustness test exceeded budget.",audit="None.",
                    central=False, verified=False, outcome="NOT_RUN", links={"C1":"unresolved"},
                    retention_basis={"C1":"Independent estimate on the original sample only."})
        def check(plan, row):
            return pos.reconsider(plan, {"X":row["outcome"]},dict(results={"X":row}),set())
        self.assertFalse(check(base,item)["material"])
        for plan,row in ((dict(base,optional=[]),item),(dict(base,claims=["C2"]),item),
                         (base,dict(item,retention_basis={"C1":" "})),(base,dict(item,central=True)),
                         (base,dict(item,links={"C1":"contradicts"})),
                         (base,dict(item,links={"C1":"confirms"})),
                         (base,dict(item,outcome="NULL",auditor="new")),
                         (base,dict(item,retention_basis={"C2":"Depends on prior estimate."}))):
            with self.subTest(plan=plan,row=row),self.assertRaises(ValueError):
                check(plan,row)
        ordinary = dict(item)
        ordinary.pop("retention_basis")
        with self.assertRaisesRegex(ValueError, "Reopen"):
            check(base,ordinary)
        t = self.fixture(reg.Comparison)
        t.call("regression-plan",*t.args,"--optional-experiment","X",fail=True)
        t.plan("--experiment","X","--optional-experiment","X")
        self.assertEqual(rg.load(t.root,"plan.json")["position"]["optional"],["X"])

    def test_script_patch_requires_approval_and_remains_bound(self):
        f = self.fixture()
        t = self.fixture(reg.Comparison)
        script = t.home/"analysis.py"
        script.write_text("print(1)\n",encoding="utf-8")
        backup = t.home/"prior"
        t.call("snapshot","--files",t.main,t.supp,t.fig,script,"--out",backup,"--json")
        extra = ["--before",backup,"--companion",script,"--experiment","EXP-01"]
        for wrong in (t.main,t.supp,t.fig,t.home/"absent.py"):
            t.call("regression-plan",*t.args,*extra,"--stage1-script",wrong,fail=True)
        t.plan(*extra,"--stage1-script",script)
        f.path,f.log = t.root/"reassessment.json",t.run_dir/"EXPERIMENT_LOG.md"
        f.updated()
        script.write_text("print(2)\n",encoding="utf-8")
        self.assertIn("audit_inputs",t.call("position-check",fail=True))
        f.tested["audit_inputs"] = dict(log_sha256=rg.file_hash(f.log), scripts={"F4":rg.file_hash(script)})
        f.persist()
        t.call("position-check")
        t.main.write_text(t.old+"New claim.\n",encoding="utf-8")
        t.key()
        script.write_text("print(3)\n",encoding="utf-8")
        self.assertIn("script",t.call("regression-open",fail=True))
        t.main.write_text(t.old,encoding="utf-8")
        self.assertIn("audit",t.call("position-check","--renew-approval","Confirmed",fail=True))
        script.write_text("print(2)\n",encoding="utf-8")
        t.main.write_text(t.old+"New claim.\n",encoding="utf-8")
        self.assertEqual(t.call("regression-open")["state"],"reading")

    def test_atomic_publication_and_retries(self):
        link = os.link
        for filename in ("plan.json","position-000000.json","draft.json"):
            for exception in (OSError("interrupted"), KeyboardInterrupt()):
                with self.subTest(file=filename,exception=exception):
                    t = self.fixture(reg.Comparison)
                    if filename=="plan.json":
                        args,destination = ["regression-plan",*t.args], t.root
                    elif filename=="draft.json":
                        t.plan()
                        t.main.write_text(t.old+"More context.", encoding="utf-8")
                        t.key()
                        args,destination = ["regression-open"], t.root/"round-0"
                    else:
                        f = self.fixture()
                        f.updated()
                        t = f.t
                        args,destination = ["position-check"], t.root/filename
                    def fault(src,dst,*a,**kw):
                        if Path(dst).name==filename:
                            raise exception
                        return link(src,dst,*a,**kw)
                    with patch.object(os,"link",fault):
                        if isinstance(exception,KeyboardInterrupt):
                            with self.assertRaises(KeyboardInterrupt):
                                t.call(*args)
                        else:
                            self.assertIn("interrupted",t.call(*args,fail=True))
                    self.assertFalse(destination.exists())
                    self.assertFalse(list(destination.parent.glob(".comparison-*")))
                    t.call(*args)

    def test_mathematical_distinctions_and_exclusion_warning(self):
        for a,b in (("f'(x)","f(x)"),("f''(x)","f'(x)"),("n!","n"),("5‰","5"),("5‱","5‰")):
            with self.subTest(a=a,b=b):
                self.assertNotEqual(pos.scientific_key(a),pos.scientific_key(b))
        self.assertEqual(pos.scientific_key("Same result!"),pos.scientific_key("Same result."))
        package = deep.position_package()
        package["screen"]["contrarian"].update(claims=["C2"],reason="Refuted by the initial analysis.")
        report = pos.render(package,deep.strategy(),{"challenge:C2":{"verdict":"hold"}},{},["incumbent"])
        self.assertIn("final review withheld C2",report)
        self.assertIn("Refuted by the initial analysis.",report)

    def test_wave_seven_rejects_withheld_prerequisites_and_wrong_claim(self):
        package = deep.position_package()
        claims = {"C1":dict(use="supported", depends=["C2"],statement="The control reproduced."),
                  "C2":dict(use="withhold",depends=[],statement="The controls were matched.")}
        with self.assertRaisesRegex(ValueError,"prerequisites"):
            pos.validate(package,claims,7)
        # A previously sealed Wave 7 can still be replayed as originally checked.
        pos.validate(package,claims,7,historical=True)
        claims["C2"]["use"] = "supported"
        pos.validate(package,claims,7)
        package["finalists"]["hidden"]["thesis"] = claims["C2"]["statement"]
        with self.assertRaisesRegex(ValueError, "cite the repeated"):
            pos.validate(package,claims,7)
        package["finalists"]["hidden"]["claims"] = ["C2"]
        package["screen"]["hidden"]["claims"] = ["C2"]
        pos.validate(package,claims,7)


if __name__=="__main__":
    unittest.main()
