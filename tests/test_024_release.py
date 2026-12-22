"""Public command and full synthetic handoff checks, including negative controls."""
from __future__ import annotations

import itertools
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import test_regression as fixtures
import test_fix_recordfix as reports
from test_manuscript_studio import run_cli
import ms_regression as rg
import ms_manuscript
import ms_renumber
import install


class ReadOnly(unittest.TestCase):
    def test_removed_command_never_accesses_legacy_inputs(self):
        with patch.object(ms_renumber, "_preview", side_effect=AssertionError("planner ran")):
            for family in ("", "--citations", "--supp-tables", "--supp-notes", "--no-reorder-sections"):
                args = [family] if family else []
                result = run_cli("renumber", "--draft", "does-not-exist.md", *args)
                self.assertEqual(result.returncode, 1)
                self.assertIn("removed",result.stderr)
                self.assertIn("--dry-run",result.stderr)

    def test_previous_measurement_failure_remains_read_only(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draft = root/"a.md"
            supplement = root/"b.md"
            draft.write_bytes(b"# Study\r\n\r\n## Results\r\n\r\nCitations [2], [1], [4], [3].\r\n"
                              b"The 95% CI of the mean was [2, 4].\r\n\r\n## References\r\n\r\n"
                              b"1. A.\r\n2. B.\r\n3. C.\r\n4. D.\r\n")
            supplement.write_bytes(b"## Supplement\n\nOther estimate [2, 4].\n")
            def source():
                return {p.name:(p.stat().st_ino,p.stat().st_mtime_ns,p.read_bytes()) for p in root.iterdir()}
            saved = source()
            args = ["renumber","--draft",str(draft),"--supp",str(supplement),"--json"]
            self.assertEqual(run_cli(*args).returncode,1)
            preview = run_cli(*args,"--dry-run")
            self.assertEqual(preview.returncode,0,preview.stderr)
            obj = json.loads(preview.stdout)
            self.assertTrue(obj["read_only"])
            self.assertFalse(obj["automatic_writes"])
            self.assertIn(str(draft.resolve()),obj["inspect"])
            self.assertIn("manually",obj["notice"])
            self.assertEqual(source(), saved)
            self.assertTrue(list(ms_manuscript._format_content_errors(
                draft, "95% CI of the mean was [2, 4].", "95% CI of the mean was [1, 3].")))

    def test_single_draft_repeated_option(self):
        for command in ["renumber","review-plan","preflight","audit-diff","regression-plan"]:
            cp=run_cli(command,"--draft","first.md","--draft=second.md")
            self.assertEqual(cp.returncode,2)
            self.assertIn("only once",cp.stderr)

    def test_generated_preservation_and_mutations(self):
        # 24 orderings × 4 representations × 6 quantities × 4 mutations.
        cases = 0
        for perm,wrapper,magnitude in itertools.product(itertools.permutations("1234"),
                ("{}","**{}**","*{}*","\x60{}\x60"), ("0.001","1","2.50","9","120","400")):
            group = ", ".join(perm)
            phrase = f"Control < {magnitude} mg/L"
            source = f"See [{group}]. We found no effect. {wrapper.format(phrase)}."
            def check(new):
                return list(ms_manuscript._format_content_errors(Path("example.md"),source,new))
            self.assertFalse(check(source))
            for revised in (source.replace("no effect","an effect"),source.replace("<",">"),
                            source.replace("mg/L","mg/mL"),source.replace(group,", ".join(perm[::-1]))):
                self.assertTrue(check(revised),(source,revised))
                cases += 1
        self.assertEqual(cases,2304)

    def test_uninstall_requires_a_link_to_the_actual_source(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            own = folder/"personal"
            own.mkdir()
            src = folder/"checkout"/"ms-test"
            dst = folder/"runtime"/"ms-test"
            for link in (src,dst):
                link.parent.mkdir()
                try:
                    link.symlink_to(own, target_is_directory=True)
                except OSError as exc:
                    self.skipTest(str(exc))
            plan = [("claude",src,dst)]
            self.assertEqual(install._plan_uninstall(plan),[])
            self.assertEqual(install._inspect_link(src,dst)[0],"other_symlink")
            dst.unlink()
            dst.symlink_to(src, target_is_directory=True)
            self.assertEqual(install._inspect_link(src,dst)[0],"ok")
            self.assertEqual(len(install._plan_uninstall(plan)),1)


class Publication(unittest.TestCase):
    def fixture(self, cls):
        c = cls()
        c.setUp()
        self.addCleanup(c.doCleanups)
        return c

    def locked(self):
        c = self.fixture(fixtures.Comparison)
        c.plan()
        c.start()
        c.lock()
        c.decide()
        return c

    def test_lock_identifies_exact_record_and_malformed_tradeoffs_are_retryable(self):
        a,b = self.locked(),self.locked()
        self.assertNotEqual(a.locked["lock_id"],b.locked["lock_id"])
        wrong = rg.read(a.decision)
        fixtures.write(b.decision,wrong)
        self.assertIn("lock_id",b.call("regression-finish",fail=True))
        self.assertFalse((b.folder/"verdict.json").exists())
        data = b.decide()
        data["axes"]["novelty"]["tradeoff"] = None
        fixtures.write(b.decision,data)
        self.assertIn("tradeoff",b.call("regression-finish",fail=True))
        self.assertFalse((b.folder/"verdict.json").exists())
        b.decide()
        self.assertEqual(b.call("regression-finish")["state"],"pass")
        self.assertEqual(b.call("regression-check")["state"],"pass")

    def test_late_official_report_changes_a_previously_empty_roster(self):
        c=self.locked()
        r=self.fixture(reports.ReportRecords)
        path=c.run_dir/r.file.name
        path.write_bytes(r.file.read_bytes())
        c.call("regression-finish",fail=True)
        self.assertFalse((c.folder/"verdict.json").exists())
        path.rename(c.home/path.name)
        c.call("regression-finish")
        path.write_bytes(r.file.read_bytes())
        c.call("regression-check",fail=True)
        c.call("archive-round","--json","--label","converged",fail=True)

    def test_incomplete_publication_can_be_resumed_or_explicitly_retired(self):
        for resume in (True,False):
            c=self.locked()
            publish = rg.publish_once
            def stop(path,body):
                if path.name=="STRENGTHS.md":
                    raise OSError("interrupted")
                publish(path,body)
            with patch.object(rg,"publish_once",stop):
                self.assertIn("interrupted",c.call("regression-finish",fail=True))
            self.assertTrue((c.folder/"verdict.json").is_file())
            self.assertTrue((c.root/"REGRESSION.md").is_file())
            c.call("regression-check",fail=True)
            if resume:
                self.assertEqual(c.call("regression-finish")["state"],"pass")
                c.call("regression-abandon","--reason","Complete.",fail=True)
            else:
                c.main.write_bytes(b"Different manuscript.")
                c.call("regression-finish",fail=True)
                self.assertEqual(c.call("regression-abandon","--reason","Withdrawn.")["state"],"abandoned")
                c.call("archive-round","--json","--label","converged",fail=True)
                c.call("regression-check",fail=True)

    def test_experiment_veto_survives_free_text_approval_and_reappears_at_resume(self):
        c=self.fixture(fixtures.Comparison)
        r=self.fixture(reports.ReportRecords)
        from ms_review import REPORTS
        path = c.run_dir/REPORTS["ms-expand"]
        content = r.text.replace("ms-prune","ms-expand").replace("CUT-01","EXP-01").replace("`remove`","new_analysis")
        def mark(status):
            path.write_text(content.replace("Status:** approved","Status:** "+status),encoding="utf-8")
        mark("rejected")
        self.assertIn("rejected",c.call("regression-plan",*c.args,"--experiment","EXP-01",fail=True))
        mark("approved")
        c.plan("--experiment","EXP-01")
        mark("rejected")
        self.assertIn("rejected",c.call("position-check",fail=True))
        self.assertIn("rejected",c.call("regression-open",fail=True))
        c.call("archive-round","--json","--label","converged",fail=True)


    def test_prerequisites_are_checked_transitively_at_planning_and_resume(self):
        c = self.fixture(fixtures.Comparison)
        r = self.fixture(reports.ReportRecords)
        from ms_review import REPORTS
        path = c.run_dir/REPORTS["ms-expand"]
        content = r.text.replace("ms-prune","ms-expand").replace("CUT-01","EXP-01").replace("remove","new_analysis")
        head, cards = content.replace("recommendation_count: 1","recommendation_count: 3").split("### [")
        card, footer = ("### ["+cards).split("## Self-Review Audit Log")
        def mark(first):
            series = first
            for i in (2,3):
                series += card.replace("EXP-01",f"EXP-0{i}").replace("Depends On:** none",f"Depends On:** EXP-0{i-1}")
            path.write_text(head+series+"## Self-Review Audit Log"+footer, encoding="utf-8")
        rejected = card.replace("Status:** approved","Status:** rejected")
        for first in (rejected, card.replace("Depends On:** none","Depends On:** EXP-03"),
                      card.replace("Depends On:** none","Depends On:** EXP-99")):
            mark(first)
            err = c.call("regression-plan",*c.args,"--experiment","EXP-03",fail=True)
            self.assertRegex(err,"prerequisites: .*EXP-03")
            self.assertFalse((c.root/"plan.json").exists())
        mark(card)
        c.plan("--experiment","EXP-03")
        mark(rejected)
        for command in ("position-check","regression-open"):
            self.assertRegex(c.call(command,fail=True),"prerequisites: .*EXP-03")

    def test_unplanned_result_cannot_route_around_a_veto_or_reuse_a_verifier(self):
        import test_position
        from ms_review import REPORTS, sha256_file
        f = self.fixture(test_position.NewResult)
        r = self.fixture(reports.ReportRecords)
        path = f.t.run_dir/REPORTS["ms-expand"]
        content = r.text.replace("ms-prune","ms-expand").replace("CUT-01","EXP-02")
        content = content.replace("remove","new_analysis").replace("Status:** approved","Status:** rejected")
        path.write_text(content,encoding="utf-8")
        f.tested.update(outcome="CONFIRMED",effect="unchanged")
        f.data["results"]["EXP-02"]=dict(f.tested,central=False,outcome="NULL",permission="Proceed.")
        f.log.write_text("<!-- result EXP-01 CONFIRMED -->\n<!-- result EXP-02 NULL -->",encoding="utf-8")
        fixtures.write(f.path,dict(log_sha256=sha256_file(f.log),assessment=f.data))
        self.assertIn("rejected", f.t.call("position-check",fail=True))
        self.assertFalse(list(f.t.root.glob("position-*.json")))
        del f.data["results"]["EXP-02"]
        f.tested.update(outcome="FALSIFIED",effect="weakens")
        f.updated()
        f.t.call("position-check")
        for who in ("reader-0","data-auditor"):
            path.write_text(content+"- **Verifier:** "+who+"\n",encoding="utf-8")
            self.assertRegex(f.t.call("position-check",fail=True),"independent|auditor|fresh")
        path.write_text(content+"- **Verifier:** specialist\n",encoding="utf-8")
        f.t.call("position-check")

    def test_conflicting_card_status_is_not_authorisation(self):
        c = self.fixture(fixtures.Comparison)
        r = self.fixture(reports.ReportRecords)
        path = c.run_dir/r.file.name
        path.write_text(r.text.replace("Status:** approved","Status:** approved\n- **Status:** rejected"),
                        encoding="utf-8")
        self.assertIn("Duplicate",c.call("regression-plan",*c.args,fail=True))
