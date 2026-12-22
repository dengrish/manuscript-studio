"""Synthetic review, execution, independent verification and follow-up."""
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_deep_review as td
import ms_research as rs
from ms_research_policy import cost


def fixture(case, *flags):
    w = td.Workflow()
    w.setUp()
    case.addCleanup(w.doCleanups)
    data = w.home / "series.txt"
    data.write_text("1\n2\n", encoding="utf-8")
    w.complete(20, "--evidence", data, *flags)
    return w


def scope(**changes):
    spec = dict(approval="Author approves local fixture checks and follow-ups.",
                coordinator="lead", objective="Verify the count.", scope="Count and perturb.",
                exclusions="No external calls.", stopping_rule="Stop on resolution.",
                inputs=["F4"], claims=["C1"], roots=["RX-01"],
                limit=dict(wall_seconds=1200, cpu_seconds=600), max_experiments=3, services="")
    return dict(spec, **changes)


def start(w, spec, fail=False):
    path = w.home / "scope.json"
    td.save(path, spec)
    return w.call("research-start", "--autonomous-research", "--charter", path, fail=fail)


def active(case, **changes):
    w = fixture(case)
    return w, start(w, scope(**changes))


def idea(key="RX-01", parent=None, **changes):
    spec = dict(id=key, parent=parent, purpose="replication", targets=["C1"], inputs=["F4"],
                impact=4, information=4, feasibility=5, observations={"total":"integer"},
                question="Does the count hold?", protocol="Sum all rows.", comparator="Published total.",
                endpoint="Exact total.", falsifier="Any different total.", stop="One pass.",
                verification="Recompute using an independent implementation.",
                run=dict(wall_seconds=60, cpu_seconds=50), verify=dict(wall_seconds=60, cpu_seconds=50))
    return dict(spec, **changes)


def update(w, *items, after="start", rerank=None, fail=False):
    path = w.home / "batch.json"
    td.save(path, dict(after=after, reason="Reconsider uncertainty.", ideas=list(items),
                       rerank=rerank or {}))
    return w.call("research-update", "--batch", path, fail=fail)


def reserve(w, name="analyst-a", fail=False):
    return w.call("research-next", "--operator", name, fail=fail)


def compare(w, task, script="count.py", fail=False):
    return w.call("research-compare", "--ticket", task["ticket"], "--operator", task["operator"],
                  "--script", script, fail=fail)


def submit(w, task, *, total=3, same=False, execute=False, fail=False, seal=True, **changes):
    verification = task["stage"] == "verify"
    row = dict(operator=task["operator"], ticket=task["ticket"], method="Add inputs.",
               outcome="CONFIRMED", used=cost(dict(wall_seconds=1, cpu_seconds=1)),
               finding="Recount agrees.", limitations="Fixture only.", checks="Two rows.")
    if verification:
        row.update(independent=True, audit="pass")
    row.update(changes)
    if row["outcome"] != "FAILED":
        folder = Path(task["workdir"])
        folder.mkdir(parents=True, exist_ok=True)
        row["script"] = "count.py"
        script = folder / row["script"]
        code = ("n = 0\nfor line in f:\n    n += int(line)" if verification and not same
                else "n = sum(map(int, f.read().splitlines()))")
        script.write_text("import json, sys\nf = open(sys.argv[1])\n" + code +
                          "\njson.dump({'outcome':'CONFIRMED','observations':{'total':n}},"
                          " open('result.json','w'))\n", encoding="utf-8")
        if execute:
            subprocess.run([sys.executable, "-B", str(script), task["sources"][0]["path"]],
                           cwd=folder, check=True, timeout=10)
        else:
            td.save(folder/"result.json", dict(outcome=row["outcome"], observations=dict(total=total)))
        if verification and seal:
            compare(w, task, row["script"])
    path = w.home / "receipt.json"
    td.save(path, row)
    return w.call("research-record", "--receipt", path, fail=fail)


def finished(case):
    w, _ = active(case)
    update(w, idea())
    submit(w, reserve(w), execute=True)
    submit(w, reserve(w, "verifier-a"), execute=True)
    return w, w.call("research-finish", "--reason", "Question resolved.")


class Research(unittest.TestCase):
    def test_from_local_run_to_frozen_summary(self):
        w, result = finished(self)
        self.assertTrue(result["experiments"]["RX-01"]["verified"])
        self.assertEqual(result["used"]["cpu_seconds"], 2)
        self.assertEqual(result, w.call("research-status"))
        self.assertEqual(w.before, {p:p.read_bytes() for p in w.inputs})
        start(w, scope(), fail=True)
        reserve(w, fail=True)
        path = w.r/"research"/"SUMMARY.md"
        path.write_text("Changed", encoding="utf-8")
        w.call("research-status", fail=True)

    def test_requires_authority_after_review(self):
        w = fixture(self)
        w.call("research-start", "--charter", w.home/"ghost.json", fail=True)
        for kwargs in ({"max_experiments":True}, {"inputs":["F8"]}, {"claims":["UNKNOWN"]},
                       {"roots":["F4"]}, {"approval":" "},
                       {"limit":dict(cpu_seconds=2)}, {"limit":dict(wall_seconds=2, api_calls=4)}):
            start(w, scope(**kwargs), fail=True)
        self.assertFalse((w.r/"research").exists())
        self.assertIn("review-only", start(fixture(self, "--review-only"), scope(), fail=True))

    def test_locks_and_drift_before_launch(self):
        w, _ = active(self)
        update(w, idea())
        td.save(w.root/"studio_config.json", {"allow_manuscript_edits":False})
        reserve(w, fail=True)
        self.assertNotEqual(w.call("research-status")["next"], "run")
        (w.root/"studio_config.json").unlink()
        (w.home/"series.txt").write_text("1\n", encoding="utf-8")
        reserve(w, fail=True)
        self.assertFalse(w.call("research-finish", "--reason", "Inputs changed.")["experiments"])

    def test_followup_changes_priorities_after_verified_null(self):
        w, _ = active(self, roots=["RX-01","RX-02"], max_experiments=2)
        update(w, idea("RX-03"), fail=True)
        update(w, idea(targets=["C2"]), fail=True)
        update(w, idea(inputs=["F1"]), fail=True)
        result = update(w, idea("RX-02", impact=3), idea())
        self.assertEqual(result["choice"], "RX-01")
        for name in ("lead", "stub-1", "W5-0001"):
            reserve(w, name, fail=True)
        packet = reserve(w)
        self.assertEqual(packet["reserved"]["cpu_seconds"], 100)
        self.assertEqual(w.call("research-status")["resume"], packet)
        reserve(w, "another", fail=True)
        submit(w, packet, ticket="stale", fail=True)
        submit(w, packet, outcome="NULL", finding="No change.")
        w.call("research-record", "--receipt", w.home/"receipt.json", fail=True)
        update(w, fail=True)
        reserve(w, "Analyst-A", fail=True)
        check = reserve(w, "verifier-a")
        self.assertEqual(check["stage"], "verify")
        self.assertNotIn("No change.", json.dumps(check))
        status = submit(w, check, outcome="NULL", finding="No change.")
        self.assertTrue(status["experiments"]["RX-01"]["verified"])
        self.assertEqual(status["next"], "update")
        follow = idea("RX-03", "RX-01", purpose="falsification")
        update(w, follow, after="RX-01", fail=True)
        new = {"RX-02":dict(impact=2,information=2,feasibility=4,reason="Less useful after null.")}
        update(w, follow, rerank=new, fail=True)
        revised = update(w, follow, after="RX-01", rerank=new)
        self.assertEqual(revised["choice"], "RX-03")
        submit(w, reserve(w, "analyst-b"))
        submit(w, reserve(w, "verifier-b"))
        reserve(w, "third", fail=True)
        end = w.call("research-finish", "--reason", "Count reached.")
        self.assertEqual(end["deferred"][0]["id"], "RX-02")
        self.assertIn("Less useful after null.", (w.r/"research"/"SUMMARY.md").read_text(encoding="utf-8"))
        self.assertEqual(end["experiments"]["RX-03"]["parent"], "RX-01")
        self.assertEqual(end["experiments"]["RX-01"]["outcome"], "NULL")

    def test_independent_reproduction_and_diagnostic_only(self):
        w, _ = active(self)
        update(w, idea())
        submit(w, reserve(w))
        check = reserve(w, "check")
        submit(w, check, independent=False, seal=False, fail=True)
        result = submit(w, check, total=4)
        self.assertFalse(result["experiments"]["RX-01"]["verified"])
        update(w, idea("RX-02","RX-01",purpose="exploration"), after="RX-01", fail=True)
        update(w, idea("RX-02","RX-01"), after="RX-01")
        submit(w, reserve(w, "worker2"))
        status = submit(w, reserve(w, "check2"), same=True)
        self.assertEqual(status["experiments"]["RX-02"]["reason"], "Same implementation")
        update(w, idea("RX-03","RX-02"), after="RX-02")
        submit(w, reserve(w, "worker3"))
        final = submit(w, reserve(w, "check3"), audit="hold")
        self.assertFalse(any(row["verified"] for row in final["experiments"].values()))
        self.assertEqual(final["next"], "finish")

    def test_failure_is_accounted_and_visible(self):
        w, _ = active(self, max_experiments=1)
        update(w, idea())
        result = submit(w, reserve(w), outcome="FAILED", finding="Missing subgroup.")
        self.assertEqual(result["next"], "finish")
        self.assertEqual(result["used"]["cpu_seconds"], 1)
        end = w.call("research-finish", "--reason", "No suitable rows.")
        self.assertFalse(end["experiments"]["RX-01"]["verified"])
        self.assertIn("Missing subgroup.", (w.r/"research"/"journal"/"00000003.json").read_text(encoding="utf-8"))

    def test_reserve_verification_and_block_unapproved_resource(self):
        w, _ = active(self, roots=["RX-01","RX-02","RX-03"])
        state = update(w, idea(verify=dict(wall_seconds=10,cpu_seconds=551)),
                       idea("RX-02",run=dict(wall_seconds=10,gpu_seconds=1)),
                       idea("RX-03",run=dict(wall_seconds=10,api_calls=1,cost_cents=1)))
        self.assertEqual(state["next"], "finish")
        self.assertEqual({k for r in state["ranked"] for k in r["blocked"]},
                         {"cpu_seconds","gpu_seconds","api_calls","cost_cents"})
        reserve(w, fail=True)
        self.assertEqual(len(w.call("research-finish", "--reason", "No fit.")["deferred"]), 3)

    def test_overrun_never_becomes_evidence(self):
        w, _ = active(self)
        update(w, idea())
        task = reserve(w)
        submit(w, task, used=dict(cpu_seconds=-1), fail=True)
        status = submit(w, task, used=cost(dict(cpu_seconds=51)))
        self.assertEqual(status["overrun"], ["cpu_seconds"])
        self.assertEqual(status["next"], "finish")
        reserve(w, "independent", fail=True)
        self.assertFalse(status["experiments"]["RX-01"]["verified"])
        self.assertEqual(status["used"]["cpu_seconds"], 51)

    def test_clock_expiration_and_resume_do_not_reset_the_budget(self):
        with patch.object(rs, "clock", return_value=1000) as clock:
            w, _ = active(self, limit=dict(wall_seconds=120,cpu_seconds=100))
            update(w, idea())
            packet = reserve(w)
            clock.return_value = 999
            w.call("research-status", fail=True)
            clock.return_value = 1010
            status = submit(w, packet)
            self.assertEqual(status["used"]["wall_seconds"], 10)
            self.assertEqual(status["next"], "verify")
            clock.return_value = 1061
            self.assertEqual(w.call("research-status")["next"], "finish")
            reserve(w, "verifier", fail=True)
            end = w.call("research-finish", "--reason", "Check time expired.")
            self.assertFalse(end["experiments"]["RX-01"]["verified"])

    def test_stop_active_job_explicitly(self):
        w, _ = active(self)
        update(w, idea())
        task = reserve(w)
        args = ("research-finish","--reason","Cancelled.")
        w.call(*args, fail=True)
        w.call(*args, "--cancel-ticket", "stale", fail=True)
        end = w.call(*args, "--cancel-ticket", task["ticket"])
        self.assertEqual(end["used"]["cpu_seconds"], 50)
        self.assertFalse(end["experiments"]["RX-01"]["verified"])

    def test_artifacts_bound_to_the_actual_run(self):
        w, _ = finished(self)
        root = w.r/"research"
        for path in (root/"work"/"RX-01"/"run"/"result.json",
                     root/"work"/"RX-01"/"verify"/"count.py", root/"journal"/"00000001.json",
                     root/"plan.json", w.r/"research-started.json"):
            saved = path.read_bytes()
            path.write_bytes(b"{}")
            w.call("research-status", fail=True)
            path.write_bytes(saved)
        self.assertEqual(w.call("research-status")["next"], "closed")

    def test_expired_or_changed_data_prevent_resume(self):
        with patch.object(rs, "clock", return_value=100) as clock:
            w, _ = active(self)
            update(w, idea())
            task = reserve(w)
            status = w.call("research-status")
            self.assertEqual(status["available"]["cpu_seconds"], 500)
            self.assertEqual(status["ranked"], [])
            self.assertIn("exclusions", status["resume"]["restrictions"])
            data = w.home/"series.txt"
            data.write_text("4\n", encoding="utf-8")
            self.assertNotIn("resume", w.call("research-status"))
            data.write_text("1\n2\n", encoding="utf-8")
            clock.return_value = task["expires"] + 30
            expired = w.call("research-status")
            self.assertNotIn("resume", expired)
            self.assertTrue(expired["expired"])
            closed = w.call("research-finish","--reason","Stopped.", "--cancel-ticket",task["ticket"])
            self.assertEqual(closed["overrun"], ["wall_seconds"])
            self.assertTrue(closed["unmetered"])

    def test_no_linked_resume_directory(self):
        w, _ = active(self)
        update(w, idea())
        output = Path(reserve(w)["workdir"])
        output.parent.mkdir()
        try:
            output.symlink_to(w.home, target_is_directory=True)
        except OSError:
            self.skipTest("Links unavailable on this host")
        w.call("research-status", fail=True)

    def test_conflicting_interpretation_cannot_pass_even_with_matching_totals(self):
        w, _ = active(self)
        update(w, idea())
        submit(w, reserve(w), finding="Total was 300.")
        result = submit(w, reserve(w, "independent"), finding="Total was 3.")
        self.assertFalse(result["experiments"]["RX-01"]["verified"])
        w.call("research-finish","--reason","Review the conflicting claims.")
        report = (w.r/"research"/"SUMMARY.md").read_text(encoding="utf-8")
        self.assertIn("Total was 300.", report)
        self.assertIn("Total was 3.", report)

    def test_interrupted_initial_publication_only_recovers_before_first_update(self):
        w = fixture(self)
        with patch.object(rs, "put", side_effect=OSError("interrupted")):
            start(w, scope(), fail=True)
        self.assertEqual(w.call("research-status")["next"], "update")
        update(w, idea())
        pin = w.r/"research-started.json"
        self.assertTrue(pin.is_file())
        pin.unlink()
        reserve(w, fail=True)

    def test_ordered_journal_cannot_be_replaced_by_a_previous_event(self):
        w, _ = active(self)
        update(w, idea())
        submit(w, reserve(w), outcome="FAILED")
        events = sorted((w.r/"research"/"journal").iterdir())
        self.assertEqual(len(events), 3)
        events[-1].write_bytes(events[0].read_bytes())
        reserve(w, "another", fail=True)
        w.call("research-status", fail=True)

    def test_no_overlapping_sessions_for_same_sources(self):
        w, _ = active(self)
        second = w.call("init-run", "--reports-root", w.root, "--label", "other", "--json")
        w.r = Path(second["run_dir"])
        w.d = w.r/"deep"
        w.complete(20, "--evidence", w.home/"series.txt")
        self.assertIn("Pending research", start(w, scope(), fail=True))
        self.assertFalse((w.r/"research").exists())

    def test_documented_charter_and_budget_with_no_approved_network(self):
        import re
        guide = (td.PLUGIN/"shared"/"references"/"research.md").read_text(encoding="utf-8")
        charter, batch, output, receipt = [json.loads(data) for data in
                                          re.findall(r"~~~json\n(.*?)\n~~~", guide, re.S)]
        w = fixture(self)
        start(w, charter)
        td.save(w.home/"batch.json", batch)
        w.call("research-update", "--batch", w.home/"batch.json")
        task = reserve(w, receipt["operator"])
        self.assertEqual(task["limit"]["api_calls"], 0)
        receipt["ticket"] = task["ticket"]
        receipt.pop("script")
        submit(w, task, total=output["observations"]["total"], **receipt)
        status = submit(w, reserve(w, "fresh-worker"), finding=receipt["finding"])
        self.assertTrue(status["experiments"]["RX-01"]["verified"])
        self.assertEqual(status["used"]["cpu_seconds"], 2)

    def test_locked_alias_or_retargeted_input_cannot_launch(self):
        for index in ("draft","evidence"):
            w = td.Workflow()
            w.setUp()
            self.addCleanup(w.doCleanups)
            table = w.home/"counts.txt"
            table.write_text("1\n2\n", encoding="utf-8")
            alias = w.home/"locked"
            reports = alias/"manuscript_reports"
            reports.mkdir(parents=True)
            selected = table if index == "evidence" else w.inputs[0]
            link = alias/selected.name
            try:
                link.symlink_to(selected)
            except OSError:
                self.skipTest("Links unavailable on this host")
            if index == "draft":
                w.inputs[0] = link
            w.complete(20, "--archive", w.inputs[2], "--evidence", link if index=="evidence" else table)
            lock = reports/"studio_config.json"
            td.save(lock, {"allow_manuscript_edits":False})
            start(w, scope(), fail=True)
            lock.unlink()
            start(w, scope())
            update(w, idea())
            td.save(lock, {"allow_manuscript_edits":False})
            reserve(w, fail=True)
            lock.unlink()
            other = w.home/"other.txt"
            other.write_bytes(selected.read_bytes())
            link.unlink()
            link.symlink_to(other)
            reserve(w, fail=True)

    def test_spent_ticket_not_restored_by_truncating_the_journal(self):
        import os
        w, _ = active(self, max_experiments=1)
        if os.name == "posix":
            self.assertEqual((w.r/"research").stat().st_mode & 0o077, 0)
        update(w, idea())
        reserve(w)
        (w.r/"research"/"journal"/"00000002.json").unlink()
        w.call("research-status", fail=True)
        reserve(w,"retry",fail=True)

    def test_recover_committed_reservation_before_acknowledgement(self):
        w, _ = active(self)
        update(w, idea())
        with patch.object(rs, "anchor", side_effect=OSError("interrupted")):
            reserve(w, fail=True)
        task = w.call("research-status")["resume"]
        self.assertEqual(task["operator"], "analyst-a")
        reserve(w, "another", fail=True)
        submit(w, task)
        self.assertEqual(w.call("research-status")["next"], "verify")

    def test_deleted_closure_cannot_reopen_budget(self):
        w, _ = finished(self)
        (w.r/"research"/"final.json").unlink()
        w.call("research-status", fail=True)
        update(w, idea("RX-02","RX-01"), after="RX-01", fail=True)

    def test_freeze_starting_set_and_observations(self):
        w, _ = active(self, roots=["RX-01", "RX-02"])
        update(w, idea(), fail=True)
        for schema in ({}, {"count":"string"}, {"":"text"}, {"a":True}):
            update(w, idea(observations=schema), idea("RX-02"), fail=True)
        update(w, idea(), idea("RX-02", impact=3))
        submit(w, reserve(w))
        submit(w, reserve(w, "second"))
        revised = {"RX-02":dict(impact=2, information=2, feasibility=4, reason="Reconsidered.")}
        update(w, idea("RX-03"), after="RX-01", rerank=revised, fail=True)
        self.assertEqual(w.call("research-status")["next"], "update")

    def test_verifier_commits_before_inspection_and_cannot_rewrite(self):
        w, _ = active(self)
        update(w, idea())
        submit(w, reserve(w))
        task = reserve(w, "second")
        submit(w, task, seal=False, fail=True)
        status = w.call("research-status")
        self.assertEqual(status["next"], "compare")
        self.assertNotIn("comparison", status)
        self.assertNotIn("Recount agrees.", json.dumps(status["resume"]))
        result = Path(task["workdir"])/"result.json"
        original = result.read_bytes()
        for values in ({}, {"total":None}, {"total":True}, {"total":"3"}, {"total":3,"late":4}):
            td.save(result, dict(outcome="CONFIRMED",observations=values))
            compare(w, task, fail=True)
        result.write_bytes(original)
        compare(w, dict(task,operator="analyst-a"), fail=True)
        compare(w, dict(task,ticket="stale"), fail=True)
        first = compare(w, task)
        self.assertEqual(first["comparison"]["finding"], "Recount agrees.")
        compare(w, task, fail=True)
        self.assertEqual(w.call("research-status")["comparison"], first["comparison"])
        td.save(result, dict(outcome="CONFIRMED",observations={"total":4}))
        w.call("research-record", "--receipt", w.home/"receipt.json", fail=True)
        result.write_bytes(original)
        final = w.call("research-record", "--receipt", w.home/"receipt.json")
        self.assertTrue(final["experiments"]["RX-01"]["verified"])

    def test_cosmetic_copy_cannot_pass_as_independent(self):
        w, _ = active(self)
        update(w, idea())
        submit(w, reserve(w))
        task = reserve(w, "second")
        submit(w, task, same=True, seal=False, fail=True)
        file = Path(task["workdir"])/"count.py"
        original = file.read_text(encoding="utf-8")
        file.write_text("# Empty\n", encoding="utf-8")
        compare(w, task, fail=True)
        file.write_text("# Rephrased\n\n" + original.replace("n = sum", "n=sum"), encoding="utf-8")
        compare(w, task)
        final = w.call("research-record", "--receipt", w.home/"receipt.json")
        row = final["experiments"]["RX-01"]
        self.assertFalse(row["verified"])
        self.assertEqual(row["reason"], "Same implementation")

    def test_expiry_only_accepts_completed_work(self):
        for sealed in (False, True):
            with patch.object(rs, "clock", return_value=1000) as clock:
                w, _ = active(self)
                update(w, idea())
                submit(w, reserve(w))
                task = reserve(w, "second")
                submit(w, task, seal=False, fail=True)
                if sealed:
                    compare(w, task)
                clock.return_value = task["expires"]
                status = w.call("research-status")
                self.assertEqual(status["next"], "record")
                self.assertNotIn("resume", status)
                self.assertTrue(status["receipt_only"])
                self.assertFalse(status["expired"])
                if sealed:
                    result = w.call("research-record", "--receipt", w.home/"receipt.json")
                    self.assertTrue(result["experiments"]["RX-01"]["verified"])
                else:
                    self.assertTrue(status["failure_required"])
                    compare(w, task, fail=True)
                    result = submit(w, task, outcome="FAILED", audit="hold")
                    self.assertFalse(result["experiments"]["RX-01"]["verified"])

    def test_interruption_cannot_hide_sealed_conflict(self):
        w, _ = active(self)
        update(w, idea())
        submit(w, reserve(w))
        task = reserve(w, "second")
        submit(w, task, total=7, outcome="FALSIFIED", seal=False, fail=True)
        compare(w, task)
        submit(w, task, outcome="FAILED", audit="hold", used=cost({}), fail=True)
        final = w.call("research-finish", "--reason", "Review interrupted.", "--cancel-ticket",task["ticket"])
        self.assertEqual(final["used"]["cpu_seconds"], 51)
        row = final["experiments"]["RX-01"]
        self.assertFalse(row["verified"])
        self.assertIn("disagree", row["finding"])
        self.assertEqual(row["evidence"][-1]["outcome"], "FALSIFIED")
        self.assertIn("work/RX-01/verify/result.json", (w.r/"research"/"SUMMARY.md").read_text(encoding="utf-8"))
        self.assertEqual(w.call("research-status"), final)

    def test_agreement_on_prose_cannot_promote_an_unmeasured_number(self):
        for kind, text, verified in (("integer", "The table totals 117 events.", False),
                                     ("integer", "Totals of 3 and 3.", False),
                                     ("integer", "Frequency was 3%.", False),
                                     ("percent", "Frequency was 3%.", True)):
            w, _ = active(self)
            update(w, idea(observations={"total":kind}))
            submit(w, reserve(w), execute=True, finding=text)
            check = submit(w, reserve(w, "second"), execute=True, finding=text)
            row = check["experiments"]["RX-01"]
            self.assertEqual(row["verified"], verified)
            if not verified:
                self.assertIn("unmeasured", row["reason"])

    def test_source_signature_does_not_depend_on_python_token_ids(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as home:
            path = Path(home)/"demo.py"
            path.write_text("# Heading\nx = 1\nprint(f'#{x}')  # Report\n", encoding="utf-8")
            self.assertEqual(rs.implementation(path), rs.digest("x=1print(f'#{x}')"))
            path.write_text("x=1\nprint(f'#{x}')\n", encoding="utf-8")
            self.assertEqual(rs.implementation(path), rs.digest("x=1print(f'#{x}')"))

    def test_journal_rechecks_bytes_without_the_sealing_lexer(self):
        w, _ = active(self)
        update(w, idea())
        primary = reserve(w)
        submit(w, primary)
        task = reserve(w, "second")
        submit(w, task, seal=False, fail=True)
        compare(w, task)
        with patch.object(rs, "implementation", side_effect=AssertionError("Lexer changed")):
            w.call("research-record", "--receipt", w.home/"receipt.json")
            result = w.call("research-finish", "--reason", "Done.")
            self.assertTrue(result["experiments"]["RX-01"]["verified"])
            self.assertEqual(w.call("research-status"), result)
            script = Path(primary["workdir"])/"count.py"
            script.write_bytes(script.read_bytes() + b"# later change")
            w.call("research-status", fail=True)
