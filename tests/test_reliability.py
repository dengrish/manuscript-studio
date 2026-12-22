"""Adversarial fixtures for the 0.21 evidence and revision gates. No live workers."""
from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"shared"/"scripts"))
import ms_adjudication as audit
import ms_manuscript as article
import ms_position as pos
import ms_regression as rg
import ms_review as review
import ms_revision as rev
import ms_transfers as transfers
import test_deep_review as deep
import test_regression as regression


class Reliability(unittest.TestCase):
    def comparison(self):
        c=regression.Comparison("test_lock_and_budget")
        c.setUp()
        self.addCleanup(c.doCleanups)
        return c

    def workflow(self):
        w=deep.Workflow("test_six_directions_end_to_end")
        w.setUp()
        self.addCleanup(w.doCleanups)
        return w

    def test_worker_budget_one_to_five_hundred(self):
        blocks={"F1.3-3":{"tier":"main"}}
        for n in range(1,501):
            slots=review.allocate(n)
            plan=dict(schema=7,workers=n,blocks=blocks,sections={"s":{}},skills=[],
                      jobs=[dict(id=str(k),wave=8) for k in range(slots[-1])])
            assigned=audit.balanced_checks(plan,[],{},[],[])
            judges=[row for row in assigned.values() if set(pos.CHECKS).intersection(row)]
            self.assertEqual(len(judges),min(len(assigned),6 if n>=180 else 4 if n>=80 else 2))
            self.assertTrue(all(len(set(row)&set(pos.CHECKS))==1 for row in judges))
            self.assertEqual(sum(slots),max(n,8))
            if n>=80:
                self.assertFalse(any(t.startswith(("clarity:","competition","abstracts","shorter"))
                                     for row in judges for t in row))

    def test_200_panel_summary_and_mutation(self):
        w=self.workflow()
        w.plan(200,"--parallel",100)
        w.before_wave(8)
        readings=[j for j in w.batch() if "perspective" in j]
        self.assertEqual(len({j["worker"] for j in readings}),6)
        self.assertEqual({j["perspective"] for j in readings},set(pos.PERSPECTIVES.values()))
        self.assertEqual({j["order_index"] for j in readings},set(range(6)))
        w.fill()
        w.call("review-advance")
        w.publish(True)
        bad=deep.strategy()
        bad["rival"]="incumbent"
        deep.save(w.d/"strategy.json",bad)
        w.call("review-finish",fail=True)
        self.assertFalse((w.d/"POSITIONING.md").exists())
        deep.save(w.d/"strategy.json",deep.strategy())
        w.call("review-finish")
        summary=(w.d/"SUMMARY.md").read_text(encoding="utf-8")
        for text in ("Author decision brief","Closest alternative","Fixture hidden thesis","Open risk","Decisive test"):
            self.assertIn(text,summary[:1200])
        trace=(w.d/"claims.md").read_text(encoding="utf-8")
        for marker in ("thesis hidden","structure clarity","abstract problem","figure proposal","placement supplement"):
            self.assertIn(marker,trace)
        self.assertIn("6 completed thesis comparisons",(w.d/"POSITIONING.md").read_text(encoding="utf-8"))
        self.assertFalse((w.r/"regression").exists())

    def test_last_judge_can_veto(self):
        pack=deep.position_package()
        for lens in ("radical","application"):
            pack["finalists"][lens]=dict(pack["finalists"]["hidden"])
        keys=list(pack["finalists"])
        votes=[dict(deep.compare_position(keys),order=pos.rotated(keys,i)) for i in range(6)]
        self.assertEqual(len({tuple(v["order"]) for v in votes}),6)
        votes[-1]["ratings"]["hidden"]["supported"]=False
        self.assertNotIn("hidden",pos.check_comparisons(keys,votes,True))
        for bad in [dict(order=keys),dict(focus=""),dict(order=keys[:-1])]:
            with self.assertRaises(ValueError):
                pos.check_comparisons(keys,[*votes[:-1],dict(votes[-1],**bad)],True)

    def test_screen_progression_and_eligibility(self):
        p=deep.position_package()
        claims={"C1":dict(use="supported"),"C2":dict(use="withhold")}
        pos.validate(p,claims,7)
        p["screen"]["application"]["close_call"]=True
        with self.assertRaisesRegex(ValueError,"countercase"):
            pos.validate(p,claims,7)
        p["screen"]["application"]["countercase"]="A practical claim rests on the same negative control."
        p["finalists"]["hidden"]["claims"]=["C2"]
        with self.assertRaisesRegex(ValueError,"withheld"):
            pos.validate(p,claims,7)
        claims["C2"]["use"]="supported"
        with self.assertRaisesRegex(ValueError,"screen"):
            pos.validate(p,claims,7)
        p["screen"]["hidden"]["claims"]=["C2"]
        pos.validate(p,claims,7)
        for k in list(p["finalists"]):
            del p["finalists"][k]
            p["screen"][k].update(status="hold")
            pos.validate(p,claims,7)

    def test_claim_graph_cycle_and_challenge_propagation(self):
        w=self.workflow()
        w.plan(20)
        w.matrix()
        obj=review.read(w.d/"claims.json")
        claims=obj["claims"]
        for n in (2,3,4):
            claims["C"+str(n)]["depends"]=["C"+str(n-1)]
        def validate():
            audit.validate_claims(w.p,obj,{"W3-0001":{}},[r["card"] for r in w.rows],w.rows)
        for bad in [["C3"],["C1"],["C9"],["C5","C5"],None]:
            claims["C1"]["depends"]=bad
            with self.assertRaises(ValueError):
                validate()
        claims["C1"]["depends"]=[]
        claims["C1"]["quantities"]=[{"value":"5"}]
        with self.assertRaises(ValueError):
            validate()
        claims["C1"]["quantities"]=[]
        validate()
        for how in ("hold","withhold"):
            claims["C1"]["use"]="withhold" if how=="withhold" else "supported"
            verdicts={"claim:"+k:dict(verdict="pass") for k in claims}
            if how=="hold":
                verdicts["challenge:C1"]=dict(verdict="hold")
            audit.propagate_claims(claims,verdicts)
            self.assertEqual([k for k in claims if verdicts["claim:"+k]["verdict"]=="hold"],["C2","C3","C4"])

    def test_predeclared_claim_cannot_be_substituted(self):
        w=self.workflow()
        w.complete(20)
        backup=w.r/"backups"/"frozen"
        w.call("snapshot","--out",backup,"--files",*w.inputs,"--json")
        args=["--before",backup,"--draft",w.inputs[0],"--supp",w.inputs[1],"--editor","author",
              "--workers",6,"--authority","author","--thesis","incumbent","--approval","Approved",
              "--experiment","EXP-01"]
        for bad in [[],["--tests-claim","EXP-01=C20"],["--tests-claim","EXP-02=C1"]]:
            w.call("regression-plan",*args,*bad,fail=True)
        w.call("regression-plan",*args,"--tests-claim","EXP-01=C1")
        self.assertEqual(rg.load(w.r/"regression","plan.json")["position"]["targets"],{"EXP-01":["C1"]})

    def test_old_and_dependent_superiority_claims_retire(self):
        base=dict(claims=["C1","C2","C3"],choice="incumbent",experiments=["TEST"],targets={"TEST":["C1"]},
                  graph={"C1":{"depends":[]},"C2":{"depends":["C1"]},"C3":{"depends":[]}})
        item=dict(outcome="FALSIFIED",effect="weakens",verified=True,central=True,auditor="checker",
                  audit="Recounted.",reason="Failed independently.",finding="The apparent gain vanished.",
                  links={"C1":"contradicts"})
        opts=deep.position_package()["finalists"]
        for k,row in opts.items():
            row.update(addresses=["TEST"],delta="Retract superiority.",evidence_check="Show null.",
                       claims=["TEST","C3"],support={"TEST":"Null.","C3":"Verified control."})
        obj=dict(results={"TEST":item},selected="hidden",strategy=deep.strategy("hidden"),finalists=opts,
                 comparisons=[dict(deep.compare_position(opts,i==1),agent=str(i)) for i in range(2)],
                 approval="Author approved.",authority="author",implementation="Remove the old claim.",
                 change="A different conclusion.")
        def check():
            return pos.reconsider(base,{"TEST":item["outcome"]},obj,set())
        for outcome in ("FALSIFIED","PARTIAL_OR_NARROWED","NULL","UNEXPECTED"):
            item.update(outcome=outcome)
            self.assertEqual(check()["retired"],["C1","C2"])
            for stale in ("C1","C2"):
                row=opts["hidden"]
                row.update(claims=[stale],support={stale:"Old claim."})
                with self.assertRaises(ValueError):
                    check()
                row.update(claims=["TEST"],support={"TEST":"New null."})
        item.update(outcome="NULL",effect="unchanged")
        for bad in ({"C2":"narrows"},{"C1":"confirms"},{"C4":"narrows"},{}):
            item["links"]=bad
            with self.assertRaises(ValueError):
                check()

    def test_schema_six_original_schedule_survives(self):
        w=self.workflow()
        w.plan(100)
        w.p["schema"]=6
        deep.save(w.d/"plan.json",w.p)
        (w.d/"plan.sha256").write_text(review.sha256_file(w.d/"plan.json"))
        w.before_wave(9)
        w.publish(True)
        self.assertEqual(w.call("review-finish"),w.call("review-finish","--check"))
        self.assertIn("2 completed thesis comparisons",(w.d/"POSITIONING.md").read_text(encoding="utf-8"))

    def test_mapping_on_rotated_equal_size_sections(self):
        c=self.comparison()
        c.plan("--workers",30)
        plan=rg.load(c.root,"plan.json")
        old=Path(plan["files"][0]["old"])
        for shift in (1,3,6,25):
            def render(indices):
                return "\n\n".join(f"## Question {i}\n\nDetailed biological evidence for comparison {i}." for i in indices)
            old.write_text(render(range(60)))
            c.main.write_text(render([*range(shift,60),*range(shift)]))
            scopes, paired=rg.alignment(c.root,plan,0)
            jobs=rg.schedule(plan,scopes,paired)
            checked=set()
            for row in jobs.values():
                if row["role"]!="sections":
                    continue
                left,right=[row["scope"][label] for label in ("AB" if row["current"]=="B" else "BA")]
                for doc,units in ((old,left),(c.main,right)):
                    lines=doc.read_text().splitlines()
                    markers={lines[int(u.split(".L")[1].split("-")[0])-1] for u in units if u.startswith("F1.")}
                    if doc==old:
                        baseline=markers
                    else:
                        self.assertEqual(baseline,markers)
                        checked.update(markers)
            self.assertEqual(len(checked),60)

    def test_split_merge_rename_and_ambiguity(self):
        left={"p":{("line","xx"),("line","yy")},"q":{("body","zz")},"r":{("body","other")}}
        right={"x":{("line","xx")},"renamed":{("line","yy"),("body","zz")},"z":set()}
        pairs=rev.counterparts(dict(previous=left,current=right),[])
        self.assertEqual(pairs,[dict(previous=["p","q"],current=["x","renamed"]),
                                dict(unmatched=True,previous=["r"],current=["z"])])
        for bad in (dict(previous=["gone"],current=[],reason="Unknown"),
                    dict(previous=[],current=[],reason="Empty"),dict(previous=["r"],current=["z"])):
            with self.assertRaises(ValueError):
                rev.counterparts(dict(previous=left,current=right),[bad])

    def test_map_command_and_binding(self):
        c=self.comparison()
        c.plan()
        c.main.write_text("## Entirely different\n\nA full rewrite.")
        preview=c.call("regression-map")
        self.assertTrue(any(x.get("unmatched") for x in preview["components"]))
        side=lambda k:[i for i in preview["scopes"][k] if i.startswith("F1.")]
        group=dict(previous=side("previous"),current=side("current"),reason="Both questions now use the same test.")
        deep.save(c.root/"map-0.json",[group,group])
        c.call("regression-map",fail=True)
        deep.save(c.root/"map-0.json",[group])
        self.assertIn(group,c.call("regression-map")["components"])
        c.key()
        c.call("regression-open")
        path=c.root/"round-0"/"draft.json"
        draft=rg.load(path.parent,path.name)
        draft["components"]=[]
        deep.save(path,dict(data=draft,sha256=review.digest(draft)))
        c.call("regression-status",fail=True)

    def test_numeric_meaning_independent_of_order(self):
        for a,b in (("P < 0.05","P > 0.05"),("p ≤ 1e-3","p ≥ 1e-3"),
                    ("Mean rate 4.2","Median rate 4.2"),("5 mg","5 kg"),
                    ("A got 31%, B got 24%","A got 24%, B got 31%")):
            self.assertEqual(article._extract_numeric_tokens(a),article._extract_numeric_tokens(b))
            self.assertTrue(article.meaning_changes(a,b),(a,b))
        for a,b in (("p ≤ 0.01","p <= 0.01"),("A got 31%, B got 24%","B got 24%, A got 31%"),
                    ("The rate was 24%.","We observed a rate of 24%."),
                    ("~~~\nP < 0.05\n~~~","~~~\nP > 0.05\n~~~")):
            self.assertEqual(article.meaning_changes(a,b),[],(a,b))

    def test_strict_numeric_cli_and_soft_warning(self):
        c=self.comparison()
        c.main.write_text(c.old+"\nA got 31%, B got 24%. P < 0.05.\n")
        backup=c.home/"numeric"
        c.call("snapshot","--files",c.main,"--out",backup,"--json")
        c.main.write_text(c.old+"\nA got 24%, B got 31%. P > 0.05.\n")
        for strict in (True,False):
            output=StringIO()
            args=["audit-diff","--before",str(backup),"--draft",str(c.main),"--json"]
            with redirect_stdout(output),redirect_stderr(StringIO()):
                code=regression.cli.main(args+(["--strict-no-numeric-change"] if strict else []))
            data=json.loads(output.getvalue())
            self.assertEqual(len(data["numeric_diff"]["meaning_checks"]),2)
            self.assertEqual(any("numeric meaning" in x for x in data["blockers"]),strict)
            if strict:
                self.assertNotEqual(code,0)
            else:
                self.assertTrue(any("numeric meaning" in x for x in data["preflight"]["HARD_INVARIANTS"]["warnings"]))

    def test_numeric_and_withdrawal_receipts(self):
        evidence=dict(numeric={"C1.1":{"value":"31%"}},protected={"x":"absent"},retired=["C2"])
        entry=dict(status="preserved",quote="A got 31%",file="F2",location="Table",
                   evidence="Checked the source",meaning="Group A, same rate and denominator.")
        disposition=dict(reason="New evidence",search="All comparisons",approval="Author confirmed",status="removed")
        record=dict(numeric={"C1.1":entry},withdrawals={"x":disposition},retirements={"C2":disposition})
        docs={"F2":"A got 31% and B got 24%"}
        self.assertEqual(rev.audit(record,evidence,False,docs),[])
        for bad in (dict(quote="B got 24%"),dict(file="F1"),dict(quote="B got 31%"),
                    dict(status="corrected"),dict(status="withdrawn"),dict(meaning="")):
            with self.assertRaises(ValueError):
                rev.audit(dict(record,numeric={"C1.1":dict(entry,**bad)}),evidence,False,docs)
        for key in ("numeric","withdrawals","retirements"):
            bad=deepcopy(record)
            bad.pop(key)
            with self.assertRaises(ValueError):
                rev.audit(bad,evidence,False,docs)
        evidence["protected"]["z"]="unqualified"
        self.assertIn("missing qualifier z",rev.audit(record,evidence,False,docs))

    def test_protected_keeps_and_visible_repeated_anchors(self):
        w=self.workflow()
        w.plan()
        for row in w.rows:
            row["to"]=w.p["blocks"][row["ids"][0]]["tier"]
            row.pop("card")
            row["protected"]=row["to"]=="supplement"
        def validate():
            review.validate_placements(w.p,w.rows,{"W7-0001":{}})
        validate()
        item=next(r for r in w.rows if r["protected"])
        marker=item["ids"][0]
        claim=item["claim_anchor"]
        caveat=item["qualifier"]
        self.assertEqual(transfers.protection_status([item],claim+" "+caveat),{})
        for main in (claim+"\n\n"+caveat,claim+"\n<!-- "+caveat+" -->",
                     claim+" "+caveat+"\n\n"+claim,claim+"\n~~~\n"+caveat+"\n~~~"):
            self.assertEqual(transfers.protection_status([item],main),{marker:"unqualified"})
        self.assertEqual(transfers.protection_status([item],"Gone"),{marker:"absent"})
        item["qualifier"]=""
        with self.assertRaisesRegex(ValueError,"qualifier"):
            validate()

    def test_readability_cannot_override_a_miss(self):
        c=self.comparison()
        c.plan()
        c.start()
        c.fill()
        rows=c.fresh()
        rows["whole2"]["readback"]["unclear"]=["connection"]
        deep.save(c.folder/"readers.json",rows)
        c.locked=c.call("regression-lock")
        data=c.decide()
        self.assertIn("erase",c.call("regression-finish",fail=True))
        check=data["assessments"]["comprehension:whole2"]
        check["assessment"]["connection"]["grade"]="missed"
        check.update(verdict="hold",breakdown="Different populations",repair="Explain split.",retest="Fresh account")
        deep.save(c.decision,data)
        result=c.call("regression-finish")
        self.assertEqual(result["state"],"withheld")
        self.assertIn("comprehension:whole2",result["problems"])

    def test_retested_contribution_and_openings(self):
        c=self.comparison()
        c.plan()
        c.start()
        c.lock()
        data=c.decide()
        for key,part in (("opening:abstract","significance"),("advance:whole2","memory"),
                         ("opening:figure","mechanism"),("opening:title","promise")):
            bad=deepcopy(data)
            bad["assessments"][key]["assessment"][part]["grade"]="partial"
            deep.save(c.decision,bad)
            c.call("regression-finish",fail=True)
        for bad in (dict(assessments={}),dict(assessments={"title":{}})):
            deep.save(c.decision,dict(data,**bad))
            c.call("regression-finish",fail=True)
        data["axes"]["comprehension"].update(outcome="worse",tradeoff="More technical explanation")
        deep.save(c.decision,data)
        self.assertIn("comprehension",c.call("regression-finish")["problems"])

    def test_reader_identities_stale_gate_and_lock(self):
        c=self.comparison()
        c.plan()
        c.start()
        c.fill()
        path=c.folder/"readers.json"
        path.unlink()
        self.assertIn("readers.json",c.call("regression-lock",fail=True))
        for tag,overrides in (("whole2",dict(agent="new-0-title")),("abstract",dict(agent="editor")),
                              ("whole1",dict(contribution={})),("title",dict(gate="old")),
                              ("whole1",dict(readback={})),("abstract",dict(opening={})),
                              ("whole1",dict(agent="agent-R0003"))):
            answers=c.fresh()
            answers[tag].update(overrides)
            deep.save(path,answers)
            c.call("regression-lock",fail=True)
        deep.save(path,c.fresh())
        c.call("regression-lock")
        changed=c.fresh()
        changed["whole2"]["readback"]["account"]="Rewritten."
        deep.save(path,changed)
        self.assertIn("Locked",c.call("regression-status",fail=True))

    def test_exposed_incomplete_and_missing_readers(self):
        for kind in ("missing","exposed","incomplete"):
            c=self.comparison()
            c.plan()
            c.start()
            c.fill()
            answers=c.fresh()
            if kind=="missing":
                del answers["title"]
            if kind=="exposed":
                answers["whole1"]["history"]="exposed"
            if kind=="incomplete":
                answers["abstract"]["opening"]["complete"]=False
            deep.save(c.folder/"readers.json",answers)
            c.locked=c.call("regression-lock")
            data=c.decide()
            if kind=="missing":
                del data["fresh"]["title"]
                del data["assessments"]["opening:title"]
                deep.save(c.decision,data)
            self.assertEqual(c.call("regression-finish")["state"],"withheld")

    def test_reference_must_precede_reading(self):
        c=self.comparison()
        c.plan()
        c.main.write_text(c.old+"New information.")
        c.call("regression-open",fail=True)
        c.key()
        key=c.root/"key-0.json"
        saved=review.read(key)
        for bad in (dict(quote="Invented source."),dict(prior="")):
            deep.save(key,dict(saved,**bad))
            c.call("regression-open",fail=True)
        deep.save(key,saved)
        c.call("regression-open")
        deep.save(key,dict(saved,prior="Revised after unblinding"))
        self.assertIn("reference changed",c.call("regression-status",fail=True))

    def test_legacy_comparison_preserves_its_contract(self):
        c=self.comparison()
        c.plan()
        path=c.root/"plan.json"
        data=rg.load(c.root,"plan.json")
        for k in ("schema","evidence"):
            del data[k]
        for k in ("graph","targets"):
            del data["position"][k]
        deep.save(path,dict(data=data,sha256=review.digest(data)))
        c.start()
        self.assertNotIn("components",c.draft)
        c.lock()
        c.decide()
        self.assertIn("ERROR",c.call("regression-check",fail=True))
        verified=c.call("regression-finish")
        self.assertEqual(verified,c.call("regression-check"))

    def test_numeric_alert_reaches_final_release(self):
        c=self.comparison()
        c.old=c.old+"\nGroup A got 31%, B got 24%.\n"
        c.main.write_text(c.old)
        backup=c.home/"snap"
        c.call("snapshot","--files",c.main,c.supp,c.fig,"--out",backup,"--json")
        c.plan("--before",backup)
        c.old=c.old.replace("31%, B got 24%","24%, B got 31%")
        c.start()
        c.lock()
        data=c.decide()
        self.assertIn("swap",c.locked["evidence"]["numeric"]["change-1"])
        self.assertIn("Reconcile",c.call("regression-finish",fail=True))
        data["numeric"]={"change-1":dict(meaning="The arms are reversed.",status="hold",location="Table",
                                        evidence="Verified the original results.")}
        deep.save(c.decision,data)
        final=c.call("regression-finish")
        self.assertEqual(final["state"],"withheld")
        self.assertIn("change-1",final["problems"])

    def test_transfer_requires_evidence_reconciliation(self):
        w=self.workflow()
        w.edited()
        del w.edits["CUT-02"]["meaning"]
        deep.save(w.proof,w.edits)
        self.assertIn("meaning",w.audit(fail=True))

    def test_figure_omission_is_conditional(self):
        c=self.comparison()
        c.plan()
        c.start()
        answers=c.fresh()
        gate=c.draft["gate"]
        answers["figure"]=dict(gate=gate,absent="A theorem-only paper.")
        with self.assertRaises(ValueError):
            rev.reader_jobs(answers,gate,["F3"])
        self.assertEqual(len(rev.reader_jobs(answers,gate,[])),4)

    def test_docs_examples_new_claim_register(self):
        root=deep.PLUGIN/"shared"/"references"
        matrix=json.loads((root/"adjudication.md").read_text(encoding="utf-8").split("~~~json")[1].split("~~~")[0])
        claims=audit.validate_claims(dict(schema=7,blocks={"F1.3-3":{}}),matrix,
                                    {"W3-0001":{}},["CON-01","STR-01"],[])
        proposal=json.loads((root/"contribution.md").read_text(encoding="utf-8").split("## Wave 7 alternatives")[1]
                            .split("~~~json")[1].split("~~~")[0])
        deep.advance.validate_proposals(proposal,claims,dict(abstract={},figure={"text":"Plot"}),7)
        proposal["abstract_claims"]["problem"]=["C2"]
        with self.assertRaises(ValueError):
            deep.advance.validate_proposals(proposal,claims,dict(abstract={},figure={"text":"Plot"}),7)
