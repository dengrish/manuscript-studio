"""Synthetic comparisons only. No live dispatch or manuscript access."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"shared"/"scripts"))
import report_tools as cli
import ms_regression as rg
import test_deep_review as deep


def write(path, obj):
    path.write_text(json.dumps(obj),encoding="utf-8")


class Comparison(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name).resolve()
        env=patch.dict(os.environ,MS_STUDIO_GLOBAL_CONFIG=str(self.home/"global.json"))
        env.start()
        self.addCleanup(env.stop)
        self.run_dir=Path(self.call("init-run","--reports-root",self.home/"manuscript_reports","--json")["run_dir"])
        self.root=self.run_dir/"regression"
        self.main=self.home/"first paper.md"
        self.supp=self.home/"support.md"
        self.fig=self.home/"plot.png"
        self.old=("# Matched cohorts\n\n## Abstract\n\nThe matched rates differed.\n\n"
                  "## Introduction\n\nA worked example.\n\n## Results\n\nThe rate was 3 in 20.\n"
                  "\n**Figure 1. Matched groups.**\n")
        self.main.write_text(self.old,encoding="utf-8")
        self.supp.write_text("## Notes\n\nThe comparator was matched.")
        self.fig.write_bytes(b"\xff\x01\x02")
        self.backup=self.run_dir/"backups"/"first"
        self.call("snapshot","--files",self.main,self.supp,self.fig,"--out",self.backup,"--json")
        self.args=["--before",self.backup,"--draft",self.main,"--supp",self.supp,
                   "--figure",self.fig,"--editor","editor","--workers",8]
        self.round=0

    def call(self, cmd, *args, fail=False):
        if cmd not in ("init-run","snapshot"):
            args=("--reports-dir",self.run_dir,*args)
        out,err=StringIO(),StringIO()
        with redirect_stdout(out),redirect_stderr(err):
            code=cli.main([cmd,*map(str,args)])
        if fail:
            self.assertNotEqual(code,0,out.getvalue())
            return err.getvalue()+out.getvalue()
        self.assertEqual(code,0,err.getvalue())
        return json.loads(out.getvalue())

    def plan(self,*args):
        return self.call("regression-plan",*self.args,*args)

    def key(self):
        lines=self.main.read_text(encoding="utf-8").splitlines()
        key=dict({k:"Revised "+k for k in (*deep.story.PARTS,*deep.advance.QUESTIONS)},quote=lines[0])
        if lines[0] in ("# Fixture", "# Evidence"):
            key["openings"]=dict(abstract=dict(text=lines[2], lines=[3,3], confirmed="Unheaded summary."))
            if lines[0]=="# Fixture":
                opening=rg.load(self.root,"plan.json").get("opening_figure")
                kind="caption" if opening else "text"
                if opening or "→" in lines[4]:
                    key["openings"]["figure"]={kind:lines[4], "lines":[5,5], "confirmed":"Checked figure."}
        write(self.root/f"key-{self.round}.json",key)

    def start(self):
        paper=self.old
        if not any(f["role"]=="figure" for f in rg.load(self.root,"plan.json")["files"]):
            paper=paper.replace("**Figure 1. Matched groups.**","")
        self.main.write_text(paper+f"\nAdditional context, revision {self.round}.\n", encoding="utf-8")
        self.key()
        status=self.call("regression-open")
        self.folder=self.root/f"round-{self.round}"
        self.draft=rg.load(self.folder,"draft.json")
        self.assertEqual(status["cycle"],self.round)
        self.assertNotIn('"current"',json.dumps(status["pending"]))
        return status

    def fresh(self):
        receipts = {}
        for role in rg.FRESH:
            row=dict(agent=f"new-{self.round}-{role}",gate=self.draft["gate"],exposure="blind",history="unseen")
            if role in deep.advance.OPENINGS:
                item=self.draft["evidence"].get("openings",{}).get(role,{})
                if "absent" in item:
                    receipts[role]=dict(gate=row["gate"],absent="No first display in this revision.")
                    continue
                row["opening"]=dict(stage=role, complete=True, unclear=[],breakdown="No difficulty.",
                    rendered=self.draft["evidence"].get("first_figure") if role=="figure" else None,
                    answers={k:"My inference about "+k for k in deep.advance.OPENINGS[role]})
            else:
                row["readback"]=dict(account="Controls require a matched comparison.",breakdown="No gap.",
                    parts={k:"The author's "+k for k in deep.story.PARTS},unclear=[],complete=True)
                row["contribution"]=dict({k:"Recalled "+k for k in deep.advance.QUESTIONS},unclear=[],
                    recall={k:"Matched control "+k for k in deep.advance.RECALL})
            receipts[role]=row
        return receipts

    def fill(self, bad=False, recuse=False):
        if "components" in self.draft:
            write(self.folder/"readers.json",self.fresh())
        for tag,task in self.draft["jobs"].items():
            pick=task["current"]
            row=dict(id=tag,agent="agent-"+tag,gate=self.draft["gate"],order=task["order"],
                     exposure="informed" if self.round else "blind",reason="The scope is clearer.")
            if recuse and tag=="R0003":
                row.update(exposure="compromised",reason="Prior judgment visible.")
            else:
                row.update(A="One example.",B="A different example.",choice=pick,losses=[],
                           search="Checked the first definition and limitations.",
                           axes={a:dict(winner="tie",A="Methods, line 1",B="Methods, line 2",
                                        reason="Same caveat.") for a in task["axes"]})
                if bad and tag=="R0001":
                    other="A" if pick=="B" else "B"
                    row.update(choice=other,reason="Intro loses its example.")
                    row["axes"]["story"]["winner"]=other
                    row["losses"].append(dict(stronger=other,axis="story",A="Intro, L1", B="Intro, L2",
                                              impact="Example absent.",repair="Keep the example."))
            write(self.folder/"inbox"/(tag+".json"),row)

    def lock(self,bad=False,recuse=False):
        self.fill(bad,recuse)
        self.locked=self.call("regression-lock")
        return self.locked["issues"]

    def decide(self,fix=False):
        data=dict(auditor=f"judge-{self.round}",fresh={k:f"new-{self.round}-{k}" for k in self.locked["fresh_required"]},
                  choice="revised",reason="The revised scope is justified.",
                  strengths="Protect the explanation at L3.",prior="No earlier record.",
                  tradeoffs="Longer introduction.",repair=fix,resolutions=[],
                  checks={k:dict(status="pass",evidence="Tested independently.") for k in rg.CHECKS},
                  axes={k:dict(outcome="better" if k=="story" else "same",reason="Verified both versions.")
                        for k in rg.AXES})
        if "components" in self.draft:
            data["checks"]["readability"]["hierarchy"]="The controls support the comparison."
            data["assessments"]={}
            openings=self.draft["evidence"].get("openings",{})
            if "absent" in openings.get("figure",{}):
                data["fresh"].pop("figure",None)
            data["counterparts"]="Confirmed headings and checked both versions for missing support."
            for tag in data["fresh"]:
                parts = ({"opening":deep.advance.OPENINGS[tag]} if tag in deep.advance.OPENINGS else
                         {"comprehension":deep.story.TESTS,"advance":deep.advance.TESTS})
                for prefix, names in parts.items():
                    item=openings.get(tag,{})
                    basis=item.get("text",item.get("caption",self.main.read_text(encoding="utf-8").splitlines()[0]))
                    data["assessments"][prefix+":"+tag] = dict(verdict="pass",basis=rg.revision.visible_quote(basis.splitlines()[0]),
                        assessment={key:dict(reason="Explained the "+key,grade="clear") for key in names})
            for field,items in (("retirements",self.locked["evidence"]["retired"]),
                                ("withdrawals",self.locked["evidence"]["protected"])):
                data[field]={k:dict(status="removed",approval="Author confirmed.",search="All mentions.",
                                    reason="Obsolete claim retired.") for k in items}
        for i in self.locked["issues"]:
            earlier=not i.startswith(f"{self.round}:")
            data["resolutions"].append(dict(ids=[i],risk="editorial",
                action="restore" if earlier or fix else "keep",evidence="Compared sections 1 and 2.",
                reason="The example is necessary.",status="fixed" if earlier else "repair" if fix else "dismissed"))
        self.decision=self.folder/"decision.json"
        if (self.run_dir/"deep"/"theses.json").exists():
            data.update(direction="incumbent",alignment="Verified the original question.")
        if self.locked.get("lock_id"):
            data["lock_id"]=self.locked["lock_id"]
        write(self.decision,data)
        return data

    def test_worker_budget_and_counterbalance(self):
        for n,budget in [(20,8),(100,20),(200,30),(300,40),(500,60)]:
            self.assertEqual(rg.suggested(n),budget)
            for offset in range(8):
                scopes=dict(previous=list(range(97)),current=list(range(102)))
                work=rg.schedule(dict(workers=budget,nonce=str(offset)),scopes)
                self.assertEqual(len(work),budget)
                for role in rg.ROLES:
                    entries=[v for v in work.values() if v["role"]==role]
                    first=sum(v["current"]==v["order"][0] for v in entries)
                    self.assertLessEqual(abs(2*first-len(entries)),1)
                    self.assertEqual(set(rg.AXES),{d for j in entries for d in j["axes"]})
                    for k,units in scopes.items():
                        seen={x for j in entries for label,lines in j["scope"].items()
                              if (label==j["current"])==(k=="current") for x in lines}
                        self.assertEqual(seen,set(units))

    def test_comparison_repair_and_status_after_archive(self):
        self.plan()
        self.call("regression-open",fail=True)
        self.start()
        self.assertIn("Lock",self.call("regression-lock",fail=True))
        self.assertEqual(len(self.lock(bad=True)),3)
        self.decide(True)
        self.assertEqual(self.call("regression-finish")["state"],"repair")
        self.call("archive-round","--json",fail=True)
        self.assertIn("actual revision",self.call("regression-open",fail=True))
        self.round=1
        self.start()
        self.assertEqual(len(self.lock()),3)
        self.decide()
        before=self.main.read_bytes()
        final=self.call("regression-finish")
        self.assertEqual(final["state"],"pass")
        self.assertEqual(final["cycles"],1)
        self.assertEqual(final,self.call("regression-check"))
        self.assertEqual(before,self.main.read_bytes())
        self.assertEqual(self.call("regression-status"),final)
        report=Path(final["report"]).read_text(encoding="utf-8")
        for value in ["Example absent.","previous 1","fixed","Which draft",*rg.AXES]:
            self.assertIn(value,report)
        self.assertIn("Protect",Path(final["strengths"]).read_text(encoding="utf-8"))
        (self.run_dir/"IMPLEMENTATION_LOG.md").write_text("Approved.")
        self.assertEqual(self.call("archive-round","--json")["moved_files"],["IMPLEMENTATION_LOG.md"])
        self.assertEqual(final,self.call("regression-check"))

    def test_cap_withholds_instead_of_passing_or_looping(self):
        self.plan()
        for i in range(3):
            self.round=i
            self.start()
            self.lock(True)
            decision=self.decide(True)
            # Each reviewer raises the same objection again. Keep its IDs together.
            rows=[r for r in decision["resolutions"] if r["status"]=="repair"]
            for row in rows:
                suffix=row["ids"][0].split(":",1)[1]
                row["ids"]=[f"{j}:{suffix}" for j in range(i+1)]
            write(self.decision,dict(decision,resolutions=rows))
            outcome=self.call("regression-finish")
            self.assertEqual(outcome["state"],"repair" if i<2 else "withheld")
        self.call("regression-check",fail=True)
        self.call("regression-open",fail=True)
        self.call("archive-round","--label","converged","--json",fail=True)
        self.call("archive-round","--label","reviewed","--json")
        self.assertFalse((self.root/"round-3").exists())

    def test_broken_snapshot_and_changed_frozen_copy(self):
        self.main.write_text("Already edited")
        self.call("regression-plan",*self.args,fail=True)
        self.main.write_text(self.old)
        self.plan()
        saved=Path(rg.load(self.root,"plan.json")["files"][0]["old"])
        saved.write_text("Substitute")
        self.assertIn("Corrupt original",self.call("regression-status",fail=True))

    def test_reviewer_identity_blinding_and_immutable_lock(self):
        self.plan()
        self.start()
        self.fill()
        path=self.folder/"inbox"/"R0002.json"
        rec=rg.read(path)
        for override in [dict(agent="editor"),dict(agent="agent-R0001"),dict(agent="coordinator"),
                         dict(exposure="informed"),dict(gate="old"),dict(order=rec["order"][::-1]),
                         dict(axes={}),dict(A=""),dict(choice="revised")]:
            write(path,dict(rec,**override))
            self.call("regression-lock",fail=True)
        write(path,rec)
        self.call("regression-lock")
        write(path,dict(rec,reason="Influenced by earlier reviews"))
        self.assertIn("Locked readings",self.call("regression-status",fail=True))

    def test_separate_judge_no_silent_drops_and_no_backdated_fixes(self):
        self.plan()
        self.start()
        self.lock(True)
        base=self.decide()
        for bad in (dict(auditor="editor"),dict(auditor="agent-R0001"),dict(axes={}),
                    dict(prior=""),dict(strengths=""),dict(checks={}),dict(resolutions=[]),
                    dict(resolutions=[dict(r,status="fixed",action="restore") for r in base["resolutions"]]),
                    dict(resolutions=[dict(r,status="tradeoff",risk="scientific") for r in base["resolutions"]])):
            with self.subTest(bad=bad):
                write(self.decision,dict(base,**bad))
                self.call("regression-finish",fail=True)
        base["checks"]["science"].update(status="hold")
        write(self.decision,base)
        self.assertEqual(self.call("regression-finish")["state"],"withheld")
        self.call("regression-check",fail=True)

    def test_previous_strengths_released_only_after_lock(self):
        prior=self.home/"STRENGTHS.md"
        prior.write_text("Previously favored example")
        self.plan("--prior",prior)
        early=self.start()
        self.assertNotIn("STRENGTHS",json.dumps(early))
        self.lock()
        self.assertEqual(self.locked["previous_strengths"],str(prior))
        prior.write_text("Changed history")
        self.call("regression-finish",fail=True)

    def test_draft_drift_and_tampered_final_check(self):
        self.plan()
        self.start()
        self.lock()
        data=self.decide()
        self.supp.write_text("Substituted")
        self.call("regression-finish",fail=True)
        self.supp.write_text("## Notes\n\nThe comparator was matched.")
        self.call("regression-finish")
        self.fig.write_bytes(b"\xffaltered")
        self.call("archive-round","--json",fail=True)
        self.fig.write_bytes(b"\xff\x01\x02")
        write(self.decision,dict(data,reason="Altered"))
        self.call("regression-check",fail=True)
        write(self.decision,data)
        (self.root/"REGRESSION.md").write_text("Different report")
        self.call("regression-check",fail=True)

    def test_compromised_reader_cannot_vote_or_pass(self):
        self.plan()
        self.start()
        self.lock(recuse=True)
        self.decide()
        self.assertEqual(self.call("regression-finish")["state"],"withheld")

    def test_lock_and_budget(self):
        self.call("regression-plan",*self.args,"--workers",2,fail=True)
        write(self.run_dir/"studio_config.json",{"allow_manuscript_edits":False})
        self.assertIn("lock",self.call("regression-plan",*self.args,fail=True).lower())
        self.assertFalse(self.root.exists())

    def test_review_only_and_synthesis_are_separate(self):
        case=deep.Workflow("test_six_directions_end_to_end")
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.complete(20)
        self.run_dir=case.r
        self.root=case.r/"regression"
        self.assertFalse(self.root.exists())
        self.main,self.supp,_=case.inputs
        self.backup=case.r/"backups"/"first"
        self.call("snapshot","--out",self.backup,"--files",self.main,self.supp,"--json")
        (case.r/"SYNTHESIS_PLAN.md").write_text("Example")
        original=self.main.read_bytes()
        self.main.write_bytes(original+b"Edits")
        self.call("archive-round","--json",fail=True)
        self.main.write_bytes(original)
        self.args=["--before",self.backup,"--draft",self.main,"--editor","author","--workers",8]
        self.call("regression-plan",*self.args,fail=True)
        self.args.extend(["--thesis","incumbent","--authority","author","--approval","Approved the current direction."])
        self.plan("--supp",self.supp)
        self.start()
        self.fill()
        path=self.folder/"inbox"/"R0001.json"
        write(path,dict(rg.read(path),agent="stub-1"))
        self.assertIn("independent identity",self.call("regression-lock",fail=True))
        self.lock()
        self.decide()
        case.defer_all()
        passed=self.call("regression-finish")
        self.assertEqual(passed["state"],"pass")
        self.call("archive-round","--json")
        self.assertEqual(self.call("regression-check"),passed)


    def test_fresh_not_informed_and_no_identity_recycling(self):
        self.plan()
        self.start()
        self.lock(True)
        initial=self.decide(True)
        for readers in [{}, dict(initial["fresh"],whole1="editor"),
                        dict(initial["fresh"],title="judge-0"), dict(initial["fresh"],abstract="agent-R0002"),
                        dict(initial["fresh"],whole1=initial["fresh"]["whole2"])]:
            write(self.decision,dict(initial,fresh=readers))
            self.call("regression-finish",fail=True)
        write(self.decision,initial)
        self.call("regression-finish")
        self.round=1
        self.start()
        self.fill()
        path=self.folder/"inbox"/"R0002.json"
        rec=rg.read(path)
        for bad in (dict(exposure="blind"),dict(agent="new-panel-reader")):
            write(path,dict(rec,**bad))
            self.call("regression-lock",fail=True)
        write(path,rec)
        self.locked=self.call("regression-lock")
        updated=self.decide()
        write(self.decision,dict(updated,fresh=initial["fresh"]))
        self.call("regression-finish",fail=True)
        write(self.decision,dict(updated,auditor=initial["auditor"]))
        self.call("regression-finish",fail=True)
        write(self.decision,updated)
        self.assertEqual(self.call("regression-finish")["state"],"pass")

    def test_only_figure_change_and_explicit_editorial_tradeoff(self):
        self.plan()
        self.fig.write_bytes(b"revised")
        self.key()
        self.call("regression-open")
        self.folder=self.root/"round-0"
        self.draft=rg.load(self.folder,"draft.json")
        self.lock(True)
        self.assertEqual(self.locked["fresh_required"],list(rg.FRESH))
        data=self.decide()
        for row in data["resolutions"]:
            row.update(status="tradeoff")
        data["axes"]["story"]["outcome"]="mixed"
        data["axes"]["figures"]["outcome"]="better"
        write(self.decision,data)
        self.call("regression-finish",fail=True)
        data["axes"]["story"]["tradeoff"]="Less context on the plot but a clearer effect estimate."
        write(self.decision,data)
        self.assertEqual(self.call("regression-finish")["state"],"pass")

    def test_correctness_regression_forbids_signoff_despite_votes(self):
        self.plan()
        self.start()
        self.lock()
        data=self.decide()
        data["axes"]["correctness"].update(outcome="mixed",tradeoff="Missing comparator.")
        write(self.decision,data)
        self.assertEqual(self.call("regression-finish")["state"],"withheld")
        self.call("regression-check",fail=True)

    def test_missing_coverage_holds_and_no_convergence_by_default(self):
        self.plan()
        self.start()
        self.lock()
        data=self.decide()
        data.update(choice="tie")
        data["checks"]["readability"].update(status="hold",evidence="No independent retest.")
        write(self.decision,data)
        result=self.call("regression-finish")
        self.assertEqual(result["state"],"withheld")
        self.assertIn("readability",result["problems"])
        self.assertIn("net improvement not established",result["problems"])


    def test_scientific_loss_cannot_hide_inside_an_editorial_tradeoff(self):
        self.plan()
        self.start()
        self.fill(bad=True)
        path=self.folder/"inbox"/"R0001.json"
        rec=rg.read(path)
        rec["losses"][0].update(axis="correctness",impact="An uncertainty interval vanished.")
        write(path,rec)
        self.locked=self.call("regression-lock")
        data=self.decide()
        self.assertIn("scientific review",self.call("regression-finish",fail=True))
        for row in data["resolutions"]:
            if row["ids"][0].endswith("/correctness"):
                row.update(risk="scientific",status="open")
        write(self.decision,data)
        self.assertEqual(self.call("regression-finish")["state"],"withheld")

    def test_gate_on_new_supplement_and_no_op_exit(self):
        future=self.home/"planned.md"
        self.call("snapshot","--files",self.main,self.supp,self.fig,future,"--out",self.backup.parent/"more","--json")
        self.plan("--before",self.backup.parent/"more","--supp",future)
        self.call("regression-open",fail=True)
        self.assertFalse(rg.verify_archive(self.run_dir,"reviewed"))
        future.write_text("## Added\n\nA complete analysis.")
        self.call("archive-round","--label","reviewed","--json",fail=True)
        self.key()
        self.call("regression-open")
        self.folder=self.root/"round-0"
        self.draft=rg.load(self.folder,"draft.json")
        self.lock()
        self.assertEqual(set(self.locked["fresh_required"]),set(rg.FRESH))
        self.decide()
        self.assertEqual(self.call("regression-finish")["state"],"pass")

    def test_instructions_and_receipt_sample_match_the_validator(self):
        doc=(ROOT/"shared"/"references"/"regression.md").read_text(encoding="utf-8")
        for skill in ["ms-studio","ms-synthesize"]:
            body=(ROOT/"skills"/skill/"SKILL.md").read_text(encoding="utf-8")
            for key in ["regression.md","regression-check","--regression-workers","STRENGTHS.md"]:
                self.assertIn(key,body)
        self.assertTrue(all(f"| {k} |" in doc for k in rg.AXES))
        sample=json.loads(doc.split("~~~json")[1].split("~~~")[0])
        task=dict(axes=["comprehension"],role="strengths",order="AB")
        rg.check_response("R0003",task,sample,"<gate>",set(),{})
