"""Fixture-only tests. A simulated response is not a review by a live agent."""
from __future__ import annotations

from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import itertools
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN/"shared"/"scripts"))
import report_tools as cli
import ms_review as review
import ms_reports


def save(path, data):
    path.write_text(json.dumps(data),encoding="utf-8")


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name).resolve()
        environ=patch.dict(os.environ, MS_STUDIO_GLOBAL_CONFIG=str(self.home/"global.json"))
        environ.start()
        self.addCleanup(environ.stop)
        self.inputs=[self.home/n for n in ("draft β.md","SUPPLEMENTARY.md","SHELVED_RESULTS.md")]
        self.transfers=list(itertools.permutations(review.TIERS,2))
        for tier,path in zip(review.TIERS,self.inputs):
            text=[f"{tier} evidence for {dst}, {i+1} observations."
                  for i,(src,dst) in enumerate(self.transfers) if tier==src]
            path.write_text("# Fixture\n\n"+"\n\n".join(text)+"\n",encoding="utf-8")
        self.before={p:p.read_bytes() for p in self.inputs}
        self.root=self.home/"manuscript_reports"
        meta=self.call("init-run","--reports-root",self.root,"--json")
        self.r=Path(meta["run_dir"])
        self.d=self.r/"deep"

    def call(self, cmd, *args, fail=False):
        if cmd=="config":
            args=(args[0],"--reports-dir",self.r,*args[1:])
        elif cmd!="init-run":
            args=("--reports-dir",self.r,*args)
        out,err=StringIO(),StringIO()
        with redirect_stdout(out),redirect_stderr(err):
            try:
                code=cli.main([cmd]+list(map(str,args)))
            except SystemExit as exc:
                code=exc.code
        if fail:
            self.assertNotEqual(code,0,out.getvalue())
            return err.getvalue()+out.getvalue()
        self.assertEqual(code,0,err.getvalue()+out.getvalue())
        return json.loads(out.getvalue())

    def plan(self,n=12,*extras):
        info=self.call("review-plan","--workers",n,"--draft",self.inputs[0],"--supp",self.inputs[1],
                       "--venue","Test Journal",*extras)
        self.p=review.read(self.d/"plan.json")
        self.rows=[]
        for i,(src,dst) in enumerate(self.transfers,1):
            key=list(self.p["blocks"])[i-1]
            self.assertEqual(self.p["blocks"][key]["tier"],src)
            self.rows.append(dict(ids=[key],claim="Fixture "+key,to=dst,
                 options=dict(main="Inform the headline.",supplement="Retain detailed methods.",
                              archive="Retain supporting provenance."),
                 protected=i==1, qualifier="The effect was uncertain.",status="verified",
                 evidence=["W7-0001"],card=f"CUT-{i:02}",target=dst+" §1",cost="10 words",
                 ripple="Checked figures, references, definitions and downstream prose.",
                 provenance="Checked the source estimate."))
        return info

    def worker(self,j):
        receipt=dict(id=j["id"],agent="stub-"+str(j["worker"]) if j["worker"] else "coordinator",
                     gate=j["gate"],summary="Test response",evidence="Illustrative data",
                     exposure="informed" if j["wave"]>5 else "blind",findings=[])
        if j["wave"]==8:
            receipt.update(checks={key:dict(verdict="pass",reason="Checked fixture.") for key in j["verify"]})
            for target in j["verify"]:
                if target.startswith("clarity:"):
                    receipt["checks"][target].update(choice="rewrite",preserved=True,readback="The estimate is uncertain.",
                                                    fidelity="The comparison and scope were preserved.")
            if "shorter" in j["verify"]:
                receipt["checks"]["shorter"].update(choice="original",reason="The alternative obscures the null result.")
        return receipt

    def batch(self):
        return self.call("review-status")["next_batch"]

    def fill(self):
        for _ in range(1024):
            pending=self.batch()
            if not pending:
                break
            for j in pending:
                save(self.d/"inbox"/(j["id"]+".json"),self.worker(j))
        else:
            self.fail("Batch made no progress")

    def publish(self,final=False,skip=()):
        folder=self.r if final else self.d/"drafts"
        if not final and "sections" in self.p:
            rows={}
            sources={f["id"]:Path(f["path"]).read_text(encoding="utf-8").splitlines()
                     for f in self.p["sources"] if f["role"] in ("main","supplement")}
            for key,sec in self.p["sections"].items():
                lines=sources[sec["source"]][sec["start"]-1:sec["end"]]
                original=next(x for x in lines if x and not x.startswith("#"))
                rows[key]=dict(takeaway="Report how many observations were available.",
                               obstacle="The terse wording obscures which records were included.",
                               original=original,rewrite="The analysis included the following observations. "+original,
                               preserve="Keep the original denominator and its unit.")
            save(self.d/"clarity.json",rows)
        if not final and self.p.get("shorter_version"):
            (self.d/"SHORTER.md").write_text(
                "## Candidate\nThe experiment did not distinguish the treatments.\n"
                "## Changes and costs\nMerge two paragraphs. Main goes from 60 to 48 words.\n"
                "## Scientific trade-offs\nThe stronger control needs a clearer explanation.\n",
                encoding="utf-8")
        for skill in self.p["skills"]:
            hashes=review.manuscript_hashes(self.p)
            # Exercise absolute paths and separate YAML source hashes.
            def manifest(keys,values):
                return keys+":\n"+"".join("  - "+json.dumps(k)+"\n" for k in values)
            def digests(keys,values):
                return keys+":\n"+"".join("  "+json.dumps(k)+": "+json.dumps(v)+"\n" for k,v in values.items())
            text="---\nskill: "+skill+"\ngenerated_at: 2026-01-01\n"
            text+=manifest("manuscript_files",hashes)+digests("manuscript_sha256",hashes)
            if skill=="ms-ingest":
                ext={x["path"]:x["sha256"] for x in self.p["sources"] if x["role"]=="external"}
                text+=manifest("external_sources",ext)+digests("external_sha256",ext)
            rows=[r for r in self.rows if r.get("card") and r["card"] not in skip] if skill=="ms-prune" else []
            text+="target_venue: Test Journal\nself_review_status: "+("PASSED" if final else "PENDING")
            text+=f"\nrecommendation_count: {len(rows)}\n---\n\n## Recommendations\n"
            for row in rows:
                src=self.p["blocks"][row["ids"][0]]["tier"]
                text+="\n### ["+row["card"]+"] Transfer evidence\n"
                fields=["HIGH",src+"_to_"+row["to"],row["claim"],"proposed","none","none","Test support.",
                        "Transfer "+row["claim"],"Checked by fixture." if final else "Pending"]
                for key,val in zip(ms_reports.REQUIRED_CARD_FIELDS,fields):
                    text+=f"- **{key}:** {val}\n"
            if final:
                text+="\n## Self-Review Audit Log\n- Simulated verification in a fixture.\n"
            (folder/review.REPORTS[skill]).write_text(text,encoding="utf-8")

    def before_wave(self,k):
        for wave in range(1,k):
            self.fill()
            if wave==7:
                self.publish()
                save(self.d/"placements.json",self.rows)
                (self.d/"claims.md").write_text("Claim matrix for fixtures.",encoding="utf-8")
            self.call("review-advance")

    def complete(self,n=12,*args):
        self.plan(n,*args)
        self.before_wave(9)
        self.publish(True)
        return self.call("review-finish")

    def test_six_directions_end_to_end(self):
        result=self.complete()
        self.assertEqual(result["cards"],6)
        self.assertEqual(result["placement_summary"],{x+" to "+y:1 for x,y in self.transfers})
        self.assertEqual(result,self.call("review-finish","--check"))
        self.assertTrue((self.d/"SUMMARY.md").is_file())
        inv=self.call("inventory","--strict","--json")
        self.assertFalse(inv["polish_only_eligible"])
        self.assertFalse(inv["stale_reports"])
        self.assertEqual(inv["report_count"],10)
        self.assertEqual({p:p.read_bytes() for p in self.inputs},self.before)

    def test_small_seats(self):
        result=self.complete(1,"--preset","writing")
        self.assertEqual((result["workers"],result["jobs"]),(1,8))
        self.assertEqual(self.call("review-status")["distinct_recorded"],1)

    def test_full_review_with_300_workers(self):
        ext=self.home/"outside.md"
        ext.write_text("Test review",encoding="utf-8")
        r=self.complete(300,"--parallel",20,"--tool","--external",ext)
        self.assertEqual((r["workers"],r["jobs"]),(300,300))
        self.assertEqual(len(list((self.d/"inbox").glob("*.json"))),300)
        self.assertEqual(self.call("inventory","--strict","--json")["report_count"],12)

    def test_count_allocation_including_small_and_large(self):
        for n in (*range(1,151),200,201,300,500,1000):
            counts=review.allocate(n)
            self.assertEqual(sum(counts),max(8,n))
            self.assertGreaterEqual(min(counts),1)
            jobs=review.jobs(n,{"K":{"tier":"main"}},set(review.REPORTS))
            self.assertEqual(set(j["worker"] for j in jobs)-{0},set(range(1,n+1)))
            self.assertEqual(len(set(j["id"] for j in jobs)),len(jobs))
            self.assertTrue({j["worker"] for j in jobs if j["wave"]==8}.isdisjoint(
                            j["worker"] for j in jobs if j["wave"]!=8))
            self.assertEqual({s for j in jobs for s in j["skills"]},set(review.REPORTS))

    def test_input_validation(self):
        for extra in [(),("--workers",0),("--workers",-1),("--workers","a"),
                      ("--workers","2.5"),("--workers",6,"--parallel",0),
                      ("--workers",4,"--supp",self.inputs[0])]:
            self.call("review-plan","--draft",self.inputs[0],"--venue","Test",*extra,fail=True)
            self.assertFalse(self.d.exists())

    def test_preset_keeps_placement_and_8_waves(self):
        for preset in review.PRESETS:
            data=self.call("review-plan","--draft",self.inputs[0],"--workers",15,"--venue","Test",
                           "--preset",preset)
            self.assertIn("ms-prune",data["skills"])
            self.assertEqual(len(data["assignments"]),8)
            self.r=Path(self.call("init-run","--reports-root",self.root,"--json")["run_dir"])

    def test_pending_never_polish(self):
        self.plan(4)
        self.assertFalse(self.call("inventory","--json")["polish_only_eligible"])
        self.r=self.root
        self.assertFalse(self.call("inventory","--json")["polish_only_eligible"])

    def test_batched_resume(self):
        self.plan(100,"--parallel",3)
        first=self.batch()
        self.assertEqual(len(first),3)
        save(self.d/"inbox"/(first[0]["id"]+".json"),self.worker(first[0]))
        self.assertEqual(self.batch()[0],first[1])
        self.assertEqual(self.call("review-status")["distinct_recorded"],1)
        self.call("review-advance",fail=True)
        self.call("review-finish",fail=True)
        self.assertFalse((self.d/"wave-1.json").exists())
        self.before_wave(3)
        self.assertEqual(self.call("review-status")["wave"],3)

    def test_plan_is_immutable(self):
        self.plan()
        self.call("review-plan","--draft",self.inputs[0],"--workers",4,"--venue","x",fail=True)
        save(self.d/"plan.json",{})
        self.call("review-status",fail=True)

    def test_stale_input_and_missing_file(self):
        self.plan()
        self.inputs[1].write_text("Changed.")
        self.call("review-status",fail=True)
        self.inputs[1].unlink()
        self.call("review-advance",fail=True)

    def test_bad_config_and_review_only(self):
        save(self.root/"studio_config.json",{"wrong":"value"})
        self.call("review-plan","--draft",self.inputs[0],"--workers",4,"--venue","x",fail=True)
        save(self.root/"studio_config.json",{"allow_manuscript_edits":False})
        self.complete(2)
        self.assertFalse(self.call("config","show","--json")["effective"]["allow_manuscript_edits"])

    def test_unrelated_folder_and_symlink(self):
        original=self.r
        self.r=self.home
        self.call("review-plan","--draft",self.inputs[0],"--workers",5,"--venue","Test",fail=True)
        self.r=original
        try:
            self.d.symlink_to(self.home,target_is_directory=True)
        except OSError:
            self.skipTest("directory links unavailable")
        self.call("review-plan","--draft",self.inputs[0],"--workers",5,"--venue","Test",fail=True)

    def test_agent_reuse_and_wrong_gate(self):
        self.plan(100)
        one,two=self.batch()[:2]
        data=self.worker(one)
        save(self.d/"inbox"/(one["id"]+".json"),data)
        data["id"]=two["id"]
        path=self.d/"inbox"/(two["id"]+".json")
        save(path,data)
        self.assertIn("conflicting worker",self.call("review-advance",fail=True))
        save(path,dict(self.worker(two),gate="stale"))
        self.assertIn("gate",self.call("review-advance",fail=True))
        save(path,dict(self.worker(two),exposure=None))
        self.assertIn("exposure",self.call("review-advance",fail=True))

    def test_premature_response(self):
        self.plan()
        save(self.d/"inbox"/"W8-0001.json",{})
        self.call("review-status",fail=True)

    def test_receipt_tampering(self):
        self.plan(8)
        self.before_wave(4)
        path=self.d/"inbox"/"W1-0001.json"
        save(path,dict(review.read(path),summary="New summary"))
        self.assertIn("changed",self.call("review-advance",fail=True))

    def test_malformed_json(self):
        self.plan()
        path=self.d/"inbox"/"W1-0001.json"
        for text in ['{"id":"a","id":"a"}','[]','{}','{','42']:
            path.write_text(text)
            self.call("review-advance",fail=True)

    def test_ledger_rejects_bad_placements(self):
        self.plan()
        evidence={"W7-0001":{}}
        check=lambda rs:review.validate_placements(self.p,rs,evidence)
        self.assertEqual(len(check(self.rows)),6)
        for rows in [self.rows[:-1],self.rows+[self.rows[0]],[],{},None]:
            with self.assertRaises(ValueError):
                check(rows)
        variants=[
            (0,{"ids":[self.rows[1]["ids"][0]]}), (0,{"ids":["mystery"]}),
            (0,{"ids":[self.rows[i]["ids"][0] for i in [0,2]]}),
            (0,{"to":"archive"}), (0,{"qualifier":""}), (0,{"to":"main"}),
            (0,{"card":"RES-01"}), (1,{"card":"CUT-01"}), (0,{"claim":""}),
            (1,{"options":{"main":"yes","supplement":"no"}}),
            (1,{"options":{t:"keep" for t in review.TIERS}}),
            (1,{"evidence":["W99"]}), (2,{"status":"untested"}), (4,{"status":"stale"}),
            (5,{"status":"limited"}), (3,{"target":""}), (2,{"cost":""}),
            (1,{"protected":1}), (5,{"protected":True,"to":"archive","card":None})]
        for i,changes in variants:
            rows=list(self.rows)
            rows[i]=dict(rows[i],**changes)
            with self.subTest(i=i,changes=changes),self.assertRaises(ValueError):
                check(rows)

    def test_claim_matrix_is_required_and_frozen(self):
        self.plan()
        self.before_wave(7)
        self.fill()
        self.publish()
        save(self.d/"placements.json",self.rows)
        self.assertIn("claim matrix",self.call("review-advance",fail=True))
        path=self.d/"claims.md"
        path.write_text("Core scientific claim.")
        self.call("review-advance")
        self.assertIn("claims",set(k for item in self.batch() for k in item["verify"]))
        path.write_text("Post hoc revised claim.")
        self.assertIn("changed",self.call("review-status",fail=True))

    def test_no_archive_means_no_discovery(self):
        self.inputs[2].write_bytes(b"\xff")
        self.call("review-plan","--workers",15,"--draft",self.inputs[0],"--supp",self.inputs[1],
                  "--venue","Test Journal","--no-archive")
        self.p=review.read(self.d/"plan.json")
        self.assertEqual(len(self.p["sources"]),2)
        self.assertTrue(self.p["archive_excluded"])
        self.assertTrue(self.batch())

    def test_keep_only_is_valid(self):
        self.plan(8)
        for row in self.rows:
            row.update(protected=False,to=self.p["blocks"][row["ids"][0]]["tier"])
            row.pop("card")
        self.before_wave(9)
        self.publish(True)
        info=self.call("review-finish")
        self.assertEqual(info["cards"],0)
        self.assertEqual(info["placement_summary"]["kept"],6)
        self.assertEqual(info["placement_summary"]["main to archive"],0)

    def test_extra_receipt_after_close(self):
        self.complete()
        save(self.d/"inbox"/"ghost.json",{})
        self.call("review-finish","--check",fail=True)

    def test_adjudicator_requires_every_check(self):
        self.plan(8)
        self.before_wave(8)
        j=self.batch()[0]
        self.assertEqual(len(j["verify"]),len(self.p["skills"])+6+6+2+len(self.p["sections"]))
        for bad in [{},{"other":{}},None]:
            save(self.d/"inbox"/(j["id"]+".json"),dict(self.worker(j),checks=bad))
            self.call("review-advance",fail=True)
        self.assertFalse((self.d/"wave-8.json").exists())

    def verdicts(self,details):
        self.plan(8)
        self.before_wave(8)
        j=self.batch()[0]
        r=self.worker(j)
        for k,v in details.items():
            r["checks"][k]["verdict"]=v
        save(self.d/"inbox"/(j["id"]+".json"),r)
        self.call("review-advance")

    def test_rejected_and_held_cards(self):
        self.verdicts({"CUT-01":"hold","CUT-06":"drop"})
        self.publish(True)
        self.assertIn("independent pass",self.call("review-finish",fail=True))
        self.publish(True,skip=("CUT-01","CUT-06"))
        result=self.call("review-finish")
        self.assertEqual(result["unresolved"],["CUT-01"])
        self.assertEqual(result["dropped"],["CUT-06"])
        self.assertEqual(result["cards"],4)

    def test_disputed_placement_blocks_signoff(self):
        self.verdicts({"placement:F1.3-3":"hold"})
        self.publish(True)
        self.assertIn("Disputed placement",self.call("review-finish",fail=True))

    def test_final_actions_cannot_change(self):
        self.plan()
        self.before_wave(9)
        self.rows[0]["claim"]="New decision never reviewed"
        self.publish(True)
        self.assertIn("material change",self.call("review-finish",fail=True))

    def test_recheck_blocks_changed_prose(self):
        self.complete()
        file=self.r/review.REPORTS["ms-prune"]
        file.write_text(file.read_text()+"Unreviewed text.\n")
        self.assertIn("changed",self.call("review-finish","--check",fail=True))

    def test_dangling_dependency(self):
        self.plan()
        self.before_wave(7)
        self.fill()
        self.publish()
        def missing(root):
            p=root/review.REPORTS["ms-prune"]
            p.write_text(p.read_text().replace("Depends On:** none","Depends On:** CUT-99",1))
        missing(self.d/"drafts")
        save(self.d/"placements.json",self.rows)
        (self.d/"claims.md").write_text("Claim matrix.")
        self.call("review-advance")
        self.fill()
        self.call("review-advance")
        self.publish(True)
        missing(self.r)
        self.assertIn("dependency",self.call("review-finish",fail=True))

    def edited(self):
        self.complete()
        self.proof=self.d/"receipts.json"
        lines={t:[] for t in review.TIERS}
        output={}
        for i,(src,dst) in enumerate(self.transfers,1):
            card=f"CUT-{i:02}"
            phrase=f"{src} evidence for {dst}, {i} observations."
            if dst=="archive":
                lines["archive"].extend([f"## [{card}] Example","### Verbatim Shelved Content"])
            if src=="archive":
                lines["archive"].append(f"Restored [{card}] to {dst} after checking the data.")
            lines[dst].append(phrase)
            output[card]=dict(state="applied",reason="Approved",anchors=[phrase])
        output["CUT-01"]["qualifier"]="The effect was uncertain."
        lines["main"].append(output["CUT-01"]["qualifier"])
        for t,p in zip(review.TIERS,self.inputs):
            existing=p.read_text() if t=="archive" else ""
            p.write_text(existing+"\n\n".join(lines[t])+"\n")
        save(self.proof,output)
        self.edits=output

    def audit(self,fail=False):
        return self.call("review-receipts","--receipts",self.proof,fail=fail)

    def test_applied_six_moves(self):
        self.edited()
        before=[x.read_bytes() for x in self.inputs]
        self.assertEqual(self.audit()["states"],{"applied":6})
        self.assertEqual(before,[x.read_bytes() for x in self.inputs])

    def test_move_receipt_protections(self):
        self.edited()
        for tier,old,new in [(0,"The effect was uncertain.",""),
                             (0,"archive evidence","Unrelated"),
                             (2,"Restored [CUT-05]","Proposed [CUT-05]"),
                             (2,"### Verbatim Shelved Content","### Summary"),
                             (2,"# Fixture","# Erased"),
                             (2,"## [CUT-04]","## [CUT-01]")]:
            p=self.inputs[tier]
            pristine=p.read_text()
            p.write_text(pristine.replace(old,new,1))
            self.audit(fail=True)
            p.write_text(pristine)
        self.edits["CUT-02"]["anchors"]=["main evidence"]
        save(self.proof,self.edits)
        archive=self.inputs[2]
        archive.write_text(archive.read_text().replace("2 observations.","200 observations."))
        self.assertIn("verbatim",self.audit(fail=True))

    def test_user_rejection_and_deferral(self):
        self.edited()
        report=self.r/review.REPORTS["ms-prune"]
        report.write_text(report.read_text().replace("Status:** proposed","Status:** rejected",1))
        self.assertIn("rejected move",self.audit(fail=True))
        # Simulate the editor respecting Gate 1 on a fresh copy.
        for p in self.inputs:
            p.write_bytes(self.before[p])
        deferred={k:dict(state="deferred",reason="Scope") for k in self.edits}
        save(self.proof,deferred)
        self.assertEqual(self.audit()["states"],{"deferred":6})
        deferred["CUT-01"]["state"]="rejected"
        save(self.proof,deferred)
        self.assertEqual(self.audit()["states"],{"deferred":5,"rejected":1})
        del deferred["CUT-01"]
        save(self.proof,deferred)
        self.assertIn("receipt",self.audit(fail=True))


    def test_premature_archive_and_strict_inventory(self):
        self.plan()
        self.assertIn("Finish the review",self.call("archive-round","--json",fail=True))
        self.assertIn("pending_review",self.call("inventory","--strict","--json",fail=True))

    def test_preview_and_signoff_history(self):
        self.complete()
        preview=self.d/"PLACEMENT.md"
        text=preview.read_text(encoding="utf-8")
        self.assertIn("| Main | 0 | 1 | 1 |",text)
        self.assertIn("The effect was uncertain.",text)
        for src,dst in self.transfers:
            self.assertIn(src+" → "+dst,text)
        preview.write_text(text+"changed",encoding="utf-8")
        self.assertIn("changed",self.call("review-finish","--check",fail=True))

    def test_wide_package_and_evidence_hashes(self):
        paths=[self.home/x for x in ("extra.md","old.md","archive.md","plot.pdf")]
        for p in paths:
            p.write_bytes(b"Test paragraph"+(b"\xff" if p.suffix==".pdf" else b""))
        self.call("review-plan","--workers",15,"--venue","Test Journal","--draft",self.inputs[0],
                  "--supp",self.inputs[1],"--supp",paths[0],"--archive",paths[1],
                  "--archive",paths[2],"--evidence",paths[3])
        self.p=review.read(self.d/"plan.json")
        # Only the two chosen archives have been included.
        self.assertEqual(len(review.manuscript_hashes(self.p)),5)
        self.assertEqual(list(self.p["blocks"])[-2:],["F4.1-1","F5.1-1"])
        self.assertNotIn(str(self.inputs[2]),review.manuscript_hashes(self.p))
        paths[3].write_bytes(b"Edited")
        self.assertIn("changed",self.call("review-status",fail=True))

    def test_cli_out_of_process(self):
        import subprocess
        args=[sys.executable,"-B",str(PLUGIN/"shared"/"scripts"/"report_tools.py")]
        result=subprocess.run(args+["review-plan","--workers","200","--draft",str(self.inputs[0]),
                            "--venue","Test Journal","--reports-dir",str(self.r),"--parallel","5"],
                              cwd=self.home,check=True,capture_output=True,encoding="utf-8")
        allocation=json.loads(result.stdout)
        self.assertEqual(sum(allocation["assignments"]),200)
        self.assertEqual(len(self.batch()),5)
        self.assertTrue(all(j["wave"]==1 for j in self.batch()))
        self.assertTrue(all(key.startswith("F1.") for j in self.batch() for key in j["focus"]))

    def test_current_user_documentation(self):
        read=lambda rel:(PLUGIN/rel).read_text(encoding="utf-8")
        for path in ["README.md","skills/ms-studio/SKILL.md","skills/ms-review/SKILL.md"]:
            doc=read(path)
            self.assertIn("--workers",doc)
            self.assertIn("--parallel",doc)
            self.assertNotIn("--deep",doc)
        for stale in ("--one-wave","--wave 1","--wave 2","--single-synth","staged 4-phase"):
            self.assertNotIn(stale,read("README.md"))
        for src,dst in self.transfers:
            for path in ["shared/references/placement.md","skills/ms-prune/SKILL.md",
                         "skills/ms-synthesize/SKILL.md"]:
                self.assertIn(f"{src}_to_{dst}", read(path))
        contract=read("shared/references/report_contract.md")
        for name,path in review.REPORTS.items():
            self.assertIn(path,contract)
            self.assertIn(name,contract)

    def test_500_simulated_workers(self):
        r=self.complete(500,"--parallel",30)
        self.assertEqual((r["workers"],r["jobs"]),(500,500))
        status=self.call("review-status")
        self.assertEqual(status["distinct_recorded"],500)
        self.assertEqual(status["state"],"closed")
        self.assertFalse(status["next_batch"])

    def test_shorter_attempt_mandatory_even_without_word_limit(self):
        self.plan(4,"--preset","science")
        self.before_wave(7)
        self.fill()
        self.publish()
        save(self.d/"placements.json",self.rows)
        (self.d/"claims.md").write_text("Claim matrix.")
        path=self.d/"SHORTER.md"
        text=path.read_text()
        path.unlink()
        self.assertIn("SHORTER.md",self.call("review-advance",fail=True))
        for bad in ["Only an outline",text.replace("## Candidate","## Proposed"),
                    text.split("## Changes")[0], text+"## Candidate\nMore\n",
                    text.split("## Scientific")[0]+"## Scientific trade-offs\n  \n"]:
            path.write_text(bad)
            self.assertIn("SHORTER.md",self.call("review-advance",fail=True))
        path.write_text(text)
        self.call("review-advance")
        self.assertIn("shorter",self.batch()[0]["verify"])
        path.write_text(text+"New claim")
        self.assertIn("changed",self.call("review-status",fail=True))

    def test_shorter_comparison_is_independent_and_original_can_win(self):
        self.complete(20)
        text=(self.d/"SUMMARY.md").read_text(encoding="utf-8")
        self.assertIn("(SHORTER.md)",text)
        self.assertIn("**original**",text)
        self.assertIn("obscures the null result",text)
        self.assertEqual(self.before,{p:p.read_bytes() for p in self.inputs})

    def test_shorter_comparison_requires_preference_or_reasoned_hold(self):
        self.plan(8)
        self.before_wave(8)
        job=self.batch()[0]
        record=self.worker(job)
        check=record["checks"]["shorter"]
        del check["choice"]
        path=self.d/"inbox"/(job["id"]+".json")
        save(path,record)
        self.assertIn("give a choice",self.call("review-advance",fail=True))
        check["verdict"]="hold"
        save(path,record)
        self.call("review-advance")
        self.publish(True)
        self.assertIn("shorter",self.call("review-finish")["unresolved"])

    def test_preexisting_plan_remains_resumable(self):
        self.plan(12)
        del self.p["shorter_version"]
        del self.p["sections"]
        save(self.d/"plan.json",self.p)
        (self.d/"plan.sha256").write_text(review.sha256_file(self.d/"plan.json"))
        self.before_wave(9)
        self.publish(True)
        self.call("review-finish")
        self.assertFalse((self.d/"SHORTER.md").exists())

    def test_clarity_locations(self):
        main = """---
title: A fixture
---
# Example
## Abstract
A compact statement.

## Results
### Repeated
Some evidence.
```text
### Fenced
```
<!--
## Hidden
-->
$$
### Formula
$$
### Repeated
Other evidence.
**Figure 1 | Example.** A caption.
## Methods
Study design.
**Table 2 | Units**
First column.
"""
        self.inputs[0].write_text(main,encoding="utf-8")
        self.inputs[1].write_text("Notes\n=====\n\nNote A\n------\n\nExplanation.\n",encoding="utf-8")
        info=self.call("review-plan","--workers",100,"--draft",self.inputs[0],
                       "--supp",self.inputs[1],"--venue","Test Journal")
        self.assertEqual(list(info["sections"]),
                         ["F1.L4","F1.L5","F1.L8","F1.L9","F1.L20","F1.L22","F1.L23","F1.L25","F2.L1","F2.L4"])
        self.assertEqual(info["sections"]["F1.L9"]["end"],19)
        self.assertEqual(info["sections"]["F1.L20"]["title"],"Repeated")
        self.assertEqual(info["sections"]["F2.L4"]["title"],"Note A")
        plan=review.read(self.d/"plan.json")
        jobs=[key for j in plan["jobs"] if j["wave"]==7 for key in j["clarity"]]
        self.assertCountEqual(jobs,info["sections"].keys())

    def test_clarity_required_across_presets(self):
        for preset in review.PRESETS:
            data=self.call("review-plan","--draft",self.inputs[0],"--supp",self.inputs[1],
                           "--workers",1,"--venue","Test","--preset",preset)
            self.assertEqual(set(data["sections"]),{"F1.L1","F2.L1"})
            self.assertIn("ms-structure",data["skills"])
            self.r=Path(self.call("init-run","--reports-root",self.root,"--json")["run_dir"])

    def test_clarity_rejects_missing_sections_nonverbatim_quotes_and_noop_edits(self):
        self.plan()
        self.before_wave(7)
        self.fill()
        self.publish()
        save(self.d/"placements.json",self.rows)
        (self.d/"claims.md").write_text("Fixture claims.")
        path=self.d/"clarity.json"
        entries=review.read(path)
        key="F1.L1"
        path.unlink()
        self.assertIn("clarity.json",self.call("review-advance",fail=True))
        for bad in [{},[],dict(entries,unknown={}),{key:entries[key]}]:
            save(path,bad)
            self.assertIn("coverage",self.call("review-advance",fail=True))
        for change in (dict(takeaway=" "),dict(obstacle=""),dict(preserve=None),
                       dict(original=entries["F2.L1"]["original"]),dict(rewrite=entries[key]["original"]+" ")):
            save(path,{**entries,key:{**entries[key],**change}})
            self.assertIn(key,self.call("review-advance",fail=True))
        save(path,entries)
        self.call("review-advance")
        self.assertTrue(any("clarity:"+key in j["verify"] for j in self.batch()))
        entries[key]["rewrite"]="An unreviewed new proposal."
        save(path,entries)
        self.assertIn("changed",self.call("review-status",fail=True))

    def test_clarity_needs_independent_readback_and_fidelity(self):
        self.plan(8)
        self.before_wave(8)
        j=self.batch()[0]
        path=self.d/"inbox"/(j["id"]+".json")
        key="clarity:F1.L1"
        for change in (dict(choice="neither"),dict(choice="hybrid"),dict(readback=""),dict(fidelity=None),
                       dict(preserved=False),dict(preserved="yes"),dict(preserved=None)):
            record=self.worker(j)
            record["checks"][key].update(change)
            save(path,record)
            self.assertIn(key,self.call("review-advance",fail=True))
        record=self.worker(j)
        record["checks"][key].update(choice="hybrid",hybrid="Keep the estimate. Explain what it measures.")
        record["checks"]["clarity:F2.L1"].update(choice="original",preserved=False,
                fidelity="The alternative changes the denominator.")
        save(path,record)
        self.call("review-advance")
        self.publish(True)
        self.assertEqual(self.call("review-finish")["clarity"],{"hybrid":1,"original":1})
        report=(self.d/"CLARITY.md").read_text(encoding="utf-8")
        self.assertIn("Explain what it measures.",report)
        self.assertIn("Meaning changed. Retain the original.",report)

    def test_clarity_longer_explanation_and_output_integrity(self):
        self.inputs[0].write_text("# Example\n\nThe rate was 20%.\n\nSecond observation.\n",encoding="utf-8")
        self.plan(20)
        self.before_wave(7)
        self.fill()
        self.publish()
        save(self.d/"placements.json",self.rows)
        (self.d/"claims.md").write_text("Fixture claims.")
        path=self.d/"clarity.json"
        rows=review.read(path)
        rows["F1.L1"].update(rewrite="One in five tests succeeded (20%).",
                             obstacle="The reader has to convert the percentage mentally.",
                             preserve="The proportion is unchanged.")
        save(path,rows)
        self.call("review-advance")
        self.fill()
        self.call("review-advance")
        self.publish(True)
        self.assertEqual(self.call("review-finish")["clarity"],{"rewrite":2})
        report=self.d/"CLARITY.md"
        self.assertIn("One in five tests succeeded",report.read_text(encoding="utf-8"))
        self.assertIn("(CLARITY.md)",(self.d/"SUMMARY.md").read_text(encoding="utf-8"))
        report.write_text("New unaudited interpretation.")
        self.assertIn("changed",self.call("review-finish","--check",fail=True))

    def test_clarity_unresolved_is_visible(self):
        self.verdicts({"clarity:F1.L1":"hold","clarity:F2.L1":"drop"})
        self.publish(True)
        result=self.call("review-finish")
        self.assertEqual(result["clarity"],{"hold":1,"drop":1})
        self.assertEqual(result["unresolved"],["clarity:F1.L1"])
        self.assertEqual(result["dropped"],["clarity:F2.L1"])

    def test_shorter_only_plan_remains_resumable(self):
        self.plan(8)
        del self.p["sections"]
        for job in self.p["jobs"]:
            job.pop("clarity",None)
        save(self.d/"plan.json",self.p)
        (self.d/"plan.sha256").write_text(review.sha256_file(self.d/"plan.json"))
        self.before_wave(9)
        self.publish(True)
        self.assertIsNone(self.call("review-finish")["clarity"])
        self.assertFalse((self.d/"CLARITY.md").exists())
        self.call("review-finish","--check")
