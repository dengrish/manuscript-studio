"""Resumption and retirement use real sibling runs, including OS aliases."""
import os
from pathlib import Path
import subprocess
import sys
import unittest

import test_regression as reg


class Lifecycle(unittest.TestCase):
    def setUp(self):
        c = self.c = reg.Comparison()
        c.setUp()
        self.addCleanup(c.doCleanups)
        self.old = c.run_dir
        self.other = Path(c.call("init-run", "--reports-root", c.run_dir.parent, "--json")["run_dir"])

    def test_sibling_requires_explicit_retirement(self):
        c = self.c
        c.plan()
        c.call("position-check")
        c.start()
        c.run_dir = self.other
        backup = self.other/"backups"/"second"
        c.call("snapshot", "--files", c.main, "--out", backup, "--json")
        args = ["--before", backup, "--draft", c.main, "--workers", 3, "--editor", "writer"]
        self.assertIn("Pending comparison", c.call("regression-plan", *args, fail=True))
        self.assertFalse((self.other/"regression").exists())
        c.run_dir = self.old
        c.call("regression-abandon", "--reason", "   ", fail=True)
        self.assertTrue(c.call("regression-status")["pending"])
        before = {p:p.read_bytes() for p in (c.main, c.root/"plan.json", c.folder/"draft.json")}
        c.call("regression-abandon", "--reason", "Changed scope.")
        self.assertEqual(c.call("regression-status")["state"], "abandoned")
        for command in ("regression-open", "regression-check", "position-check", "regression-finish"):
            self.assertIn("abandoned", c.call(command, fail=True))
        c.call("archive-round", "--label", "converged", "--json", fail=True)
        self.assertTrue(all(path.read_bytes()==body for path,body in before.items()))
        c.run_dir = self.other
        c.call("regression-plan", *args)

    def test_cannot_retire_a_closed_comparison(self):
        c = self.c
        c.plan()
        c.start()
        c.lock()
        c.decide()
        c.call("regression-finish")
        c.call("regression-abandon", "--reason", "Not pending", fail=True)
        self.assertEqual(c.call("regression-check")["state"], "pass")

    def test_position_respects_backup_run_lock(self):
        c = self.c
        c.run_dir = self.other
        c.plan()
        reg.write(self.old/"studio_config.json", {"allow_manuscript_edits":False})
        self.assertIn("lock", c.call("position-check",fail=True).lower())

    def test_narrow_output_does_not_report_committed_change_as_failure(self):
        paper = self.c.home/"研究.md"
        refs = paper.with_name("references.md")
        paper.write_bytes(b"# Study\n\nRead [2] then [1].\n")
        refs.write_bytes(b"1. First.\n2. Second.\n")
        backup = self.other/"backups"/"narrow"
        self.c.call("snapshot", "--files", paper, refs, "--out", backup, "--json")
        paper.write_bytes(b"edited")
        refs.write_bytes(b"revised")
        cmd = [sys.executable, "-B", reg.cli.__file__, "restore", "--backup", str(backup)]
        r = subprocess.run(cmd, capture_output=True, env=dict(os.environ,PYTHONIOENCODING="cp1252"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(b"Restored 2 file(s)", r.stdout)
        self.assertEqual(refs.read_bytes(), b"1. First.\n2. Second.\n")
        self.assertEqual(paper.read_bytes(), b"# Study\n\nRead [2] then [1].\n")

    def test_closed_unchanged_plan_cannot_be_reopened(self):
        c = self.c
        c.plan()
        (c.run_dir/"SYNTHESIS_PLAN.md").write_bytes(b"Keep the existing draft.")
        archived = Path(c.call("archive-round", "--label", "reviewed", "--json")["archive_dir"])
        for command in ("regression-status", "position-check"):
            self.assertEqual(c.call(command)["state"], "archived")
        c.call("position-check", "--renew-approval", "Cannot renew here", fail=True)
        c.main.write_bytes(b"More information.")
        c.key()
        for cmd in ("regression-open", "regression-map", "regression-check"):
            self.assertIn("archived", c.call(cmd, fail=True))
        self.assertFalse((c.root/"round-0").exists())
        (archived/"SYNTHESIS_PLAN.md").write_bytes(b"Replaced.")
        c.call("regression-status", fail=True)

    def test_ambiguous_template_keys_block_preflight_and_fidelity(self):
        from ms_manuscript import _format_bindings
        from test_manuscript_studio import run_cli
        c = self.c
        numbers = c.home/"numbers.json"
        for key, nested in (("age.median", {"median": 40}), ("age.0", [40])):
            token = "{{"+key+"}}"
            c.main.write_text("Estimate "+token+".", encoding="utf-8")
            reg.write(numbers, {key:30, "age":nested})
            r = run_cli("preflight", "--draft", str(c.main), "--numbers", str(numbers), "--json")
            self.assertEqual(r.returncode, 1)
            self.assertIn("ambiguous flattened key", r.stdout)
            with self.assertRaisesRegex(ValueError, "ambiguous flattened key"):
                _format_bindings(numbers, {token})

    def test_disjoint_inputs_allowed_but_shared_supplement_blocked(self):
        c = self.c
        c.plan()
        c.run_dir = self.other
        other = c.home/"second.md"
        other.write_bytes(c.main.read_bytes())
        backup = self.other/"backups"/"second"
        c.call("snapshot", "--files", other, c.supp, "--out", backup, "--json")
        args = ["--before", backup, "--draft", other, "--workers", 3, "--editor", "writer"]
        self.assertIn("Pending comparison", c.call("regression-plan", *args, "--supp", c.supp, fail=True))
        c.call("regression-plan", *args)
