"""Release decisions have the same prerequisites on first pass, repair and replay."""
import hashlib
from pathlib import Path
import unittest

import test_deep_review as deep
import test_regression as reg
import ms_regression as rg


class Release(unittest.TestCase):
    def fixture(self, cls):
        case = cls()
        case.setUp()
        self.addCleanup(case.doCleanups)
        return case

    def prepare(self, *, applied=True, moves=True, tracked=False):
        c = self.fixture(reg.Comparison)

        class Workflow(deep.Workflow):
            def complete(self):
                if not applied:
                    self.with_protected_statement()
                self.plan(20)
                if not moves:
                    for row in self.rows:
                        row.update(protected=False, to=self.p["blocks"][row["ids"][0]]["tier"])
                        row.pop("card")
                self.before_wave(9)
                self.publish(True)
                self.call("review-finish")
                c.run_dir, c.root, c.main, c.supp = self.r, self.r/"regression", *self.inputs[:2]
                c.backup = self.r/"backups"/"comparison"
                c.call("snapshot","--files",*self.inputs,"--out",c.backup,"--json")
                c.args = ["--before",c.backup,"--draft",c.main,"--supp",c.supp,"--editor","editor",
                          "--workers",8,"--authority","author","--thesis","incumbent","--approval","Approved."]
                c.plan(*(["--companion",self.inputs[2]] if tracked else []))
                c.call("position-check")

        w = self.fixture(Workflow)
        if applied:
            w.edited()
        else:
            w.complete()
            w.proof = w.d/"receipts.json"
            w.edits = {row["card"]:dict(state="deferred", reason="Out of scope.")
                       for row in w.rows if row.get("card")}
            c.main.write_bytes(c.main.read_bytes()+b"\nSome background.\n")
        return w, c

    def decide(self, c):
        c.key()
        c.call("regression-open")
        c.folder = c.root/f"round-{c.round}"
        c.draft = rg.load(c.folder,"draft.json")
        c.lock()
        data = c.decide()
        if c.locked["evidence"].get("companions"):
            data["companions"] = {"F3":dict(comparison="Appended the accepted moves.",
                                             evidence="Checked the source and archive blocks.")}
            reg.write(c.decision,data)
        return data

    def test_move_obligations_survive_missing_file_and_repair(self):
        w, c = self.prepare()
        w.proof.rename(w.d/"unfiled.json")
        for cycle in (0,1):
            c.round = cycle
            if cycle:
                c.main.write_bytes(c.main.read_bytes()+b"\nMore background.\n")
            decision = self.decide(c)
            self.assertEqual(c.locked["evidence"]["required_receipts"],sorted(w.edits))
            error = c.call("regression-finish",fail=True)
            self.assertIn("CUT-03",error)
            self.assertIn("receipts.json",error)
            self.assertFalse((c.folder/"verdict.json").exists())
            if not cycle:
                reg.write(c.decision,dict(decision,repair=True))
                self.assertEqual(c.call("regression-finish")["state"],"repair")
        reg.write(w.proof,{k:v for k,v in w.edits.items() if k!="CUT-01"})
        c.call("regression-finish",fail=True)
        reg.write(w.proof,w.edits)
        self.assertEqual(c.call("regression-finish")["state"],"pass")
        self.assertEqual(c.call("regression-check")["state"],"pass")

    def test_all_deferred_and_genuine_no_move(self):
        for moves in (False,True):
            with self.subTest(moves=moves):
                w, c = self.prepare(applied=False,moves=moves)
                self.decide(c)
                if moves:
                    self.assertIn("receipts.json",c.call("regression-finish",fail=True))
                    reg.write(w.proof,w.edits)
                self.assertEqual(c.call("regression-finish")["state"],"pass")
                c.call("archive-round","--json","--label","converged")
                self.assertEqual(c.call("regression-check")["state"],"pass")
                if moves:
                    w.proof.unlink()
                    c.call("regression-check",fail=True)

    def test_specialist_bytes_and_triage_survive_report_relocation(self):
        w, c = self.prepare()
        self.decide(c)
        name = deep.review.REPORTS["ms-prune"]
        source = w.r/name
        before = source.read_bytes()
        rejected = before.replace(b"Status:** proposed",b"Status:** rejected",1)
        self.assertNotEqual(before,rejected)
        source.write_bytes(rejected)
        self.assertIn("reject",c.call("regression-finish",fail=True))
        source.write_bytes(before)
        self.assertEqual(c.call("regression-finish")["state"],"pass")
        source.write_bytes(rejected)
        c.call("regression-check",fail=True)
        c.call("archive-round","--json","--label","converged",fail=True)
        source.write_bytes(before)
        moved = Path(c.call("archive-round","--json","--label","converged")["archive_dir"])
        self.assertEqual(c.call("regression-check")["state"],"pass")
        (moved/name).write_bytes(rejected)
        c.call("regression-check",fail=True)
        (moved/name).write_bytes(before)
        other = moved/deep.review.REPORTS["ms-novelty"]
        other.write_bytes(other.read_bytes()+b"New finding.\n")
        c.call("regression-check",fail=True)

    def test_accepted_archive_prefix_is_exact_but_later_history_can_grow(self):
        for tracked in (False,True):
            with self.subTest(tracked=tracked):
                w, c = self.prepare(tracked=tracked)
                self.decide(c)
                archive = w.inputs[2]
                accepted = archive.read_bytes()
                self.assertEqual(c.call("regression-finish")["state"],"pass")
                stamp = rg.load(c.folder,"verdict.json")["release"]["archives"][str(archive)]
                self.assertEqual(stamp,dict(size=len(accepted),sha256=hashlib.sha256(accepted).hexdigest()))
                archive.write_bytes(w.before[archive])
                c.call("regression-check",fail=True)
                c.call("archive-round","--json","--label","converged",fail=True)
                archive.write_bytes(accepted+b"\nAdditional history.\n")
                c.call("archive-round","--json","--label","converged")
                archive.write_bytes(accepted+b"\n## [CUT-02] Later run\n")
                self.assertEqual(c.call("regression-check")["state"],"pass")
                changed = accepted.replace(b"## [CUT-02] Example",b"## [CUT-02] Changed")
                self.assertNotEqual(accepted,changed)
                archive.write_bytes(changed)
                c.call("regression-check",fail=True)
                archive.write_bytes(accepted[:-1])
                c.call("regression-check",fail=True)

    def test_unchanged_planned_synthesis_needs_dispositions_before_convergence(self):
        w, c = self.prepare(applied=False)
        c.main.write_bytes(w.before[c.main])
        args = ("archive-round","--json","--label","converged")
        self.assertIn("receipts.json",c.call(*args,fail=True))
        reg.write(w.proof,w.edits)
        self.assertTrue(c.call(*args)["moved_files"])

    def test_prior_receipt_only_verdict_is_historical(self):
        w, c = self.prepare()
        plan = rg.load(c.root,"plan.json")
        del plan["release_scope"]
        reg.write(c.root/"plan.json",dict(data=plan,sha256=rg.digest(plan)))
        self.decide(c)
        self.assertEqual(c.call("regression-finish")["state"],"pass")
        # Reconstruct the prior release contract without touching the actual reviewer inputs.
        readings = rg.load(c.folder,"readings.json")
        whole = sum(task["role"]=="whole" for task in c.draft["jobs"].values())
        result = dict(state="pass",problems=[],decision=rg.read(c.decision),issues={},
                      preferences=f"revised {whole}",transfers=rg.file_hash(w.proof))
        old = dict(chain=rg.digest([readings,result]),state="pass")
        reg.write(c.folder/"verdict.json",dict(data=old,sha256=rg.digest(old)))
        self.assertEqual(c.call("regression-status")["state"],"historical")
        self.assertIn("historical",c.call("regression-check",fail=True))
        c.call("archive-round","--json","--label","converged",fail=True)

    def test_standalone_specialist_at_signoff_but_not_personal_notes(self):
        import json
        import test_fix_recordfix as records

        c = self.fixture(reg.Comparison)
        report = self.fixture(records.ReportRecords)
        path = c.run_dir/report.file.name
        text = report.text.replace(json.dumps(str(report.draft)),json.dumps(str(c.main)))
        text = text.replace(report.digest,rg.file_hash(c.main))
        path.write_text(text,encoding="utf-8")
        notes = c.run_dir/"notes.md"
        notes.write_text("Personal notes.",encoding="utf-8")
        c.plan()
        c.start()
        c.lock()
        c.decide()
        self.assertEqual(c.call("regression-finish")["state"],"pass")
        notes.write_text("Later thoughts.",encoding="utf-8")
        self.assertEqual(c.call("regression-check")["state"],"pass")
        path.write_text(text.replace("approved","rejected"),encoding="utf-8")
        c.call("regression-check",fail=True)
        path.write_text(text,encoding="utf-8")
        notes.rename(c.home/"notes.md")  # The archive itself requires a complete report-only roster.
        moved = Path(c.call("archive-round","--json")["archive_dir"])
        self.assertEqual(c.call("regression-check")["state"],"pass")
        (moved/path.name).write_text(text.replace("approved","rejected"),encoding="utf-8")
        c.call("regression-check",fail=True)
