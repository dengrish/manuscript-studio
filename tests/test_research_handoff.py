"""Research obligations pass through the public comparison and archive commands."""
from pathlib import Path
import unittest

import test_regression as reg
from test_research import active, finished, fixture, start, scope, update, idea, reserve, submit
import test_deep_review as td


STAFF = {"analyst-a", "verifier-a", "lead"}


def plan_args(w, *extra_files):
    backup = w.r / "backups" / "before-synthesis"
    w.call("snapshot", "--out", backup, "--files", *w.inputs, *extra_files, "--json")
    return ("--before", backup, "--draft", w.inputs[0], "--supp", w.inputs[1],
            "--editor", "editor", "--workers", 8, "--thesis", "incumbent",
            "--authority", "author", "--approval", "Retain the reviewed scope.")


def assess(w, *, extra_log="", **changes):
    """Keep the log and its digest consistent even when substituting a result."""
    row = dict(outcome="CONFIRMED", verified=True, finding="Recount agrees.",
               central=False, effect="unchanged", links={"C1": "confirms"},
               reason="The original comparison stands.", audit="Recounted the fixture.",
               auditor="synthesis-auditor")
    row.update(changes)
    row = {key: value for key, value in row.items() if value is not None}
    log = w.r / "EXPERIMENT_LOG.md"
    log.write_text(f"<!-- result RX-01 {row.get('outcome', 'CONFIRMED')} -->\n"
                   f"{row.get('finding', '')}\n{extra_log}", encoding="utf-8")
    reg.write(w.r / "regression" / "reassessment.json",
              dict(log_sha256=reg.rg.file_hash(log), assessment=dict(results={"RX-01": row})))


def count(value, quote):
    return dict(value=value, entity="Reviewed rows", comparator="Published total",
                endpoint="Count", unit="events", denominator="All rows", direction="Total",
                source="Independent recount", source_quote=quote)


class ResearchHandoff(unittest.TestCase):
    def test_review_only_plan_blocks_implicit_escalation_to_revision(self):
        w = fixture(self, "--review-only")
        self.assertIn("review-only", w.call("regression-plan", *plan_args(w), fail=True))

    def test_original_locks_follow_research_to_synthesis_using_real_paths(self):
        w = td.Workflow()
        w.setUp()
        self.addCleanup(w.doCleanups)
        data = w.home/"counts.txt"
        data.write_text("1\n2\n", encoding="utf-8")
        alias = w.home/"alias"
        reports = alias/"manuscript_reports"
        reports.mkdir(parents=True)
        draft = w.inputs[0]
        link = alias/"linked.md"
        try:
            link.symlink_to(draft)
        except OSError:
            self.skipTest("Links unavailable on this host")
        w.inputs[0] = link
        w.complete(20, "--archive", w.inputs[2], "--evidence", data)
        start(w, scope())
        update(w, idea())
        submit(w, reserve(w))
        submit(w, reserve(w, "second"))
        w.call("research-finish", "--reason", "Done.")
        w.inputs[0] = draft
        args = plan_args(w)
        lock = reports/"studio_config.json"
        td.save(lock, {"allow_manuscript_edits":False})
        w.call("regression-plan", *args, fail=True)
        self.assertFalse((w.r/"regression").exists())
        lock.unlink()
        w.call("regression-plan", *args)
        assess(w)
        td.save(lock, {"allow_manuscript_edits":False})
        w.call("position-check", fail=True)
        self.assertEqual(w.call("research-status")["next"], "closed")
        lock.unlink()
        self.assertEqual(w.call("position-check")["choice"], "incumbent")

    def test_read_only_archive_rechecked_before_approval_but_not_offline_replay(self):
        w = fixture(self)
        source = w.inputs[2]
        start(w, scope(inputs=["F3"]))
        update(w, idea(inputs=["F3"]))
        submit(w, reserve(w))
        submit(w, reserve(w, "second"))
        w.call("research-finish", "--reason", "Done.")
        w.call("regression-plan", *plan_args(w))
        assess(w)
        original = source.read_bytes()
        source.write_bytes(original + b"Different denominator.\n")
        self.assertIn("Research input changed", w.call("position-check", fail=True))
        self.assertEqual(w.call("research-status")["next"], "closed")
        source.write_bytes(original)
        self.assertEqual(w.call("position-check")["state"], "ready")

    def test_open_research_blocks_comparison_and_even_reviewed_archive(self):
        w, _ = active(self)
        inventory = w.call("inventory", "--json")
        self.assertEqual(inventory["resume"], "research-status")
        self.assertEqual(inventory["pending_run_dirs"], [str(w.r)])
        self.assertFalse(inventory["polish_only_eligible"])
        w.call("inventory", "--strict", "--json", fail=True)
        w.call("archive-round", "--label", "reviewed", "--json", fail=True)
        w.call("regression-plan", *plan_args(w), fail=True)
        self.assertFalse((w.r / "regression").exists())
        self.assertFalse(w.call("review-status").get("archived"))

    def test_research_without_synthesis_can_be_reviewed_but_not_converged(self):
        w, _ = finished(self)
        w.defer_all()
        error = w.call("archive-round", "--label", "converged", "--json", fail=True)
        self.assertIn("research", error.lower())
        archived = w.call("archive-round", "--label", "reviewed", "--json")
        deps = reg.rg.read(Path(archived["archive_dir"]) / "manifest.json")["dependencies"]
        for name in ("research/plan.json", "research/final.json"):
            self.assertEqual(deps[name], reg.rg.file_hash(w.r / name))
        self.assertTrue(w.call("review-status")["archived"])
        (w.r / "research" / "final.json").write_text("{}", encoding="utf-8")
        w.call("review-status", fail=True)

    def test_automatic_import_cannot_be_downgraded_retargeted_or_reopened(self):
        w, _ = finished(self)
        script = w.home / "analysis.py"
        script.write_text("print('fixture')\n", encoding="utf-8")
        args = plan_args(w, script)
        for extra in (("--optional-experiment", "RX-01"),
                      ("--tests-claim", "RX-01=new"),
                      ("--experiment", "RX-01", "--tests-claim", "RX-01=C2"),
                      ("--experiment", "RX-01", "--companion", script, "--stage1-script", script)):
            with self.subTest(extra=extra):
                w.call("regression-plan", *args, *extra, fail=True)
                self.assertFalse((w.r / "regression").exists())
        w.call("regression-plan", *args)
        plan = reg.rg.load(w.r / "regression", "plan.json")
        self.assertTrue(plan["research_seal"])
        self.assertTrue(STAFF.issubset(plan["excluded"]))
        self.assertEqual(plan["position"]["experiments"], ["RX-01"])
        self.assertEqual(plan["position"]["targets"], {"RX-01": ["C1"]})
        self.assertEqual(plan["position"]["optional"], [])

    def test_position_requires_the_sealed_result_and_an_independent_audit(self):
        w, _ = finished(self)
        w.call("regression-plan", *plan_args(w))
        w.call("position-check", fail=True)
        for change in (dict(finding=None), dict(finding="Different conclusion."),
                       dict(verified=None), dict(verified=False),
                       dict(outcome=None), dict(outcome="NULL"),
                       *(dict(auditor=name) for name in sorted(STAFF | {"Analyst-A"}))):
            with self.subTest(change=change):
                assess(w, **change)
                w.call("position-check", fail=True)
        assess(w)
        log = w.r/"EXPERIMENT_LOG.md"
        path = w.r/"regression"/"reassessment.json"
        log.write_text("<!-- result RX-01 CONFIRMED -->\nDifferent finding.\n", encoding="utf-8")
        reg.write(path, dict(reg.rg.read(path), log_sha256=reg.rg.file_hash(log)))
        w.call("position-check", fail=True)
        # A plausible extra marker and matching assessment cannot extend the approved roster.
        assess(w)
        path = w.r / "regression" / "reassessment.json"
        data = reg.rg.read(path)
        rows = data["assessment"]["results"]
        rows["RX-02"] = dict(rows["RX-01"], permission="Perform another check.")
        log = w.r / "EXPERIMENT_LOG.md"
        with log.open("a", encoding="utf-8") as handle:
            handle.write("<!-- result RX-02 CONFIRMED -->\nRecount agrees.\n")
        reg.write(path, dict(data, log_sha256=reg.rg.file_hash(log)))
        w.call("position-check", fail=True)
        self.assertFalse(list((w.r / "regression").glob("position-*.json")))
        assess(w)
        approved = w.call("position-check")
        self.assertEqual(approved["choice"], "incumbent")
        self.assertIn("synthesis-auditor", approved["reviewers"])
        research = w.r / "research"
        # Removing the entire tree must not turn a bound comparison into a legacy run.
        research.rename(w.home / "removed")
        w.call("position-check", fail=True)
        w.call("regression-status", fail=True)
        (w.home / "removed").rename(research)
        self.assertEqual(w.call("position-check"), approved)
        (research / "final.json").write_text("{}", encoding="utf-8")
        w.call("position-check", fail=True)
        w.call("archive-round", "--label", "reviewed", "--json", fail=True)

    def test_log_cannot_add_a_measurement_to_a_qualitative_research_finding(self):
        w, _ = finished(self)
        w.call("regression-plan", *plan_args(w))
        extra = "The external sample had 117 events."
        assess(w, extra_log=extra, quantities=[count("117", extra)])
        self.assertIn("sealed research finding", w.call("position-check", fail=True))
        assess(w, extra_log=extra)
        self.assertIn("register logged measurements", w.call("position-check", fail=True))

    def test_counts_must_come_from_the_sealed_line_only_for_imports(self):
        w, _ = active(self)
        update(w, idea())
        finding = "The table totals 3 events."
        for name in ("analyst-a", "verifier-a"):
            submit(w, reserve(w, name), finding=finding)
        w.call("research-finish", "--reason", "Verified total.")
        w.call("regression-plan", *plan_args(w), "--experiment", "EXP-02", "--tests-claim", "EXP-02=new")
        other = "The separate analysis found 3 events."
        assess(w, finding=finding, quantities=[count("3", other)],
               extra_log=other+"\n<!-- result EXP-02 CONFIRMED -->\nAdditional check.\n"+other+"\n")
        path = w.r / "regression" / "reassessment.json"
        data = reg.rg.read(path)
        rows = data["assessment"]["results"]
        rows["EXP-02"] = dict(rows["RX-01"], finding="Additional check.", auditor="another-auditor",
                              links={}, independent="Separate experiment.")
        reg.write(path, data)
        self.assertIn("sealed research finding", w.call("position-check", fail=True))
        rows["RX-01"]["quantities"] = [count("3", finding)]
        reg.write(path, data)
        result = w.call("position-check")
        self.assertEqual(result["quantities"]["RX-01"][0]["source_quote"], finding)
        self.assertEqual(result["quantities"]["EXP-02"][0]["source_quote"], other)

    def test_withheld_independent_attempts_still_require_gate_two(self):
        for failure in (False, True):
            with self.subTest(failed=failure):
                w, _ = active(self, claims=[])
                update(w, idea(targets=[]))
                if failure:
                    submit(w, reserve(w), outcome="FAILED")
                else:
                    submit(w, reserve(w))
                    submit(w, reserve(w, "verifier-a"), total=4, finding="Count differs.")
                final = w.call("research-finish", "--reason", "No independent match.")
                item = final["experiments"]["RX-01"]
                self.assertFalse(item["verified"])
                w.call("regression-plan", *plan_args(w))
                assess(w, finding=item["finding"], outcome=item["outcome"], verified=False,
                       links={}, independent="Independent of the original claims.")
                self.assertIn("Reopen", w.call("position-check", fail=True))
                path = w.r / "regression" / "reassessment.json"
                data = reg.rg.read(path)
                options = td.position_package()["finalists"]
                for option in options.values():
                    option.update(addresses=["RX-01"], delta="Omit disputed work.",
                                  support={"C1":"Original comparison."}, evidence_check="Existing support only.")
                checks = [dict(td.compare_position(options, reverse), agent=f"fresh-{i}")
                          for i, reverse in enumerate((False, True))]
                data["assessment"].update(finalists=options, comparisons=checks, strategy=td.strategy(),
                                          authority="author", selected="incumbent", approval="Keep original.",
                                          change="Inconclusive follow-up.", implementation="Withhold follow-up.")
                row = data["assessment"]["results"]["RX-01"]
                row["finding"] = "Discard the dissent."
                reg.write(path, data)
                self.assertIn("assessment differs", w.call("position-check", fail=True))
                row["finding"] = item["finding"]
                options["hidden"]["addresses"] = []
                reg.write(path, data)
                w.call("position-check", fail=True)
                options["hidden"]["addresses"] = ["RX-01"]
                checks[0]["agent"] = "Analyst-A"
                reg.write(path, data)
                w.call("position-check", fail=True)
                checks[0]["agent"] = "fresh-0"
                reg.write(path, data)
                self.assertEqual(w.call("position-check")["material"], ["RX-01"])

    def test_research_staff_cannot_read_or_judge_the_revision(self):
        w, _ = finished(self)
        w.call("regression-plan", *plan_args(w))
        assess(w)
        w.call("position-check")
        c = reg.Comparison()
        c.run_dir, c.root, c.round = w.r, w.r / "regression", 0
        c.main, c.supp = w.inputs[:2]
        c.old = c.main.read_text(encoding="utf-8")
        c.start()
        c.fill()
        seat = c.folder / "inbox" / "R0001.json"
        original = reg.rg.read(seat)
        reg.write(seat, dict(original, agent="analyst-a"))
        w.call("regression-lock", fail=True)
        reg.write(seat, original)
        readers = c.fresh()
        readers["whole1"]["agent"] = "verifier-a"
        reg.write(c.folder / "readers.json", readers)
        w.call("regression-lock", fail=True)
        c.lock()
        decision = c.decide()
        w.defer_all()
        reg.write(c.decision, dict(decision, auditor="lead"))
        w.call("regression-finish", fail=True)
        reg.write(c.decision, decision)
        final = w.call("regression-finish")
        self.assertEqual(final["state"], "pass")
        archive = w.call("archive-round", "--label", "converged", "--json")
        self.assertIn("EXPERIMENT_LOG.md", archive["moved_files"])
        self.assertEqual(w.call("regression-check"), final)
