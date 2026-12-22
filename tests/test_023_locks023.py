"""Filesystem identity and failed link publication using temporary files only."""
from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import test_fix_recordfix
from test_manuscript_studio import ms_core, ms_reports, run_cli

import install


class LockPaths(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name).resolve()
        self.cfg = self.root / "global.json"

    def cli(self, *args, expected=0, **kwargs):
        cp = run_cli(*map(str, args), **kwargs)
        self.assertEqual(cp.returncode, expected, cp.stdout + cp.stderr)
        self.assertNotIn("Traceback", cp.stderr)
        return cp

    def toggle(self, path, locked=True):
        self.cli("config", "set", "--scope", "local", "--reports-dir", path,
                 "--read-only" if locked else "--allow-all")

    @unittest.skipIf(os.name == "nt", "POSIX parent traversal")
    def test_inventory_and_restore_use_same_run_via_parent_step(self):
        record = test_fix_recordfix.ReportRecords()
        self.addCleanup(record.doCleanups)
        record.setUp()
        run = record.r
        child = run.parent / "other"
        child.mkdir()
        alias = self.root / "shortcut"
        alias.symlink_to(child, target_is_directory=True)
        alternate = alias / ".." / run.name
        # A distinct directory is what abspath would check.
        decoy = self.root / run.name
        decoy.mkdir()
        self.assertTrue(run.samefile(alternate))
        self.assertFalse(decoy.samefile(alternate))
        self.assertEqual(ms_core.resolve_path(alternate, "run"), run)
        inventory = self.cli("inventory", "--reports-dir", alternate, "--strict", "--json")
        self.assertEqual(json.loads(inventory.stdout)["totals"]["approved"], 1)

        draft = self.root / "draft.md"
        draft.write_bytes(b"before")
        backup = self.root / "backup"
        self.cli("snapshot", "--files", draft, "--out", backup)
        draft.write_bytes(b"after")
        self.toggle(alternate)
        self.assertTrue((run / "studio_config.json").is_file())
        self.assertFalse((decoy / "studio_config.json").exists())
        for path in (run, alternate):
            for action in ("manuscript", "plugin"):
                cp = self.cli("config", "check", "--action", action,
                              "--reports-dir", path, "--json", expected=1)
                self.assertFalse(json.loads(cp.stdout)["allowed"])
            restore = self.cli("restore", "--backup", backup, "--reports-dir", path, expected=1)
            self.assertIn("LOCKED", restore.stderr)
            self.assertEqual(draft.read_bytes(), b"after")
        self.toggle(run, False)
        self.cli("restore", "--backup", backup, "--reports-dir", alternate)
        self.assertEqual(draft.read_bytes(), b"before")

    @unittest.skipIf(os.name == "nt", "POSIX parent traversal")
    def test_global_location_and_initialization(self):
        child = self.root / "records" / "child"
        child.mkdir(parents=True)
        shortcut = self.root / "link"
        shortcut.symlink_to(child, target_is_directory=True)
        parent = shortcut / ".."
        meta = json.loads(self.cli("init-run", "--reports-root", parent, "--json").stdout)
        self.assertEqual(meta["records_schema"], 2)
        self.assertEqual(Path(meta["run_dir"]).parent, child.parent)
        config = parent / self.cfg.name
        self.cli("config", "set", "--read-only", "--global-config", config)
        self.assertTrue((child.parent / self.cfg.name).is_file())
        self.assertFalse(self.cfg.exists())
        cp = self.cli("config", "check", "--action", "manuscript", expected=1,
                      env_override={"MS_STUDIO_GLOBAL_CONFIG": str(config)})
        self.assertIn("LOCKED", cp.stdout)
        self.assertFalse(ms_reports.enforce_manuscript_write_lock(
            target_paths=[], global_config=config)[0])

    @unittest.skipIf(os.name == "nt", "POSIX directory links")
    def test_linked_run_checks_both_parents(self):
        r = self.root / "records" / "run"
        r.mkdir(parents=True)
        meta = r / "run_meta.json"
        meta.write_bytes(b"{}")
        alias = self.root / "manuscript_reports" / "shortcut"
        alias.parent.mkdir()
        alias.symlink_to(r, target_is_directory=True)
        for parent in (alias.parent, r.parent):
            self.toggle(parent)
            self.assertFalse(ms_reports.enforce_manuscript_write_lock(
                target_paths=[], reports_dir=r, extra_reports_dirs=[alias], global_config=self.cfg)[0])
            self.toggle(parent, False)
        self.assertTrue(ms_reports.check_write_allowed("manuscript", self.cfg, alias)[0])

        # Even without run metadata, the link's conventional parent must
        # contribute its lock when reached by a second, indirect link.
        meta.unlink()
        child = alias.parent / "child"
        child.mkdir()
        hop = self.root / "hop"
        hop.symlink_to(child, target_is_directory=True)
        self.toggle(alias.parent)
        self.assertFalse(ms_reports.check_write_allowed(
            "manuscript", self.cfg, hop / ".." / alias.name)[0])

    def test_missing_suffix_is_allowed_but_missing_traversal_is_not(self):
        missing = self.root / "absent"
        suffix = missing / "settings.json"
        self.assertEqual(ms_core.resolve_path(suffix, "settings"), suffix)
        trip = missing / ".." / "reports"
        for path in (trip, missing / ".."):
            self.cli("config", "set", "--read-only", "--scope", "local",
                     "--reports-dir", path, expected=1)
        self.assertEqual(list(self.root.iterdir()), [])
        if os.name != "nt":
            alias = self.root / "broken"
            alias.symlink_to(missing, target_is_directory=True)
            self.cli("config", "check", "--action", "manuscript",
                     "--global-config", alias / "missing.json", expected=1)
            self.cli("config", "show", "--reports-dir", alias / "run", expected=1)

    def test_name_identity_does_not_assume_case_insensitivity(self):
        root = self.root / "manuscript_reports"
        run = root / "run"
        run.mkdir(parents=True)
        self.toggle(root)
        alt = self.root / "Manuscript_Reports"
        if not alt.exists():
            (alt / "run").mkdir(parents=True)
        allowed, _, _ = ms_reports.check_write_allowed("manuscript", self.cfg, alt / "run")
        self.assertEqual(allowed, not root.samefile(alt))


class InstallerRollback(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name).resolve()
        self.src = self.root / "source"
        self.prior = self.root / "third-party"
        self.dst = self.root / "link"
        self.src.mkdir()
        self.prior.mkdir()
        try:
            self.dst.symlink_to(self.prior.name, target_is_directory=True)
        except OSError as exc:
            if getattr(exc, "winerror", None) == 1314:
                self.skipTest("Directory symlink privilege required")
            raise
        self.link = os.readlink(self.dst)

    def test_windows_publication_failure_and_retry(self):
        # Exercise the Windows publication branch without changing the
        # host OS seen by pathlib. Only paths in the fixture are modified.
        with mock.patch.object(install, "os", wraps=os) as win:
            win.name = "nt"
            for fault in (OSError("cannot publish"), KeyboardInterrupt()):
                with mock.patch.object(win, "replace", side_effect=fault):
                    with self.assertRaises(type(fault)):
                        install._replace_link(self.src, self.dst)
                self.assertEqual(os.readlink(self.dst), self.link)
                self.assertEqual(set(self.root.iterdir()), {self.dst, self.src, self.prior})
            install._replace_link(self.src, self.dst)
        self.assertTrue(self.dst.samefile(self.src))
        self.assertTrue(self.prior.is_dir())
        self.assertEqual(set(self.root.iterdir()), {self.dst, self.src, self.prior})

    def test_interruption_after_rename_reinstates_link(self):
        rename = Path.rename

        def rename_then_interrupt(path, target):
            result = rename(path, target)
            if path == self.dst:
                raise KeyboardInterrupt
            return result

        with mock.patch.object(install, "os", wraps=os) as win, mock.patch.object(
                Path, "rename", rename_then_interrupt):
            win.name = "nt"
            with self.assertRaises(KeyboardInterrupt):
                install._replace_link(self.src, self.dst)
        self.assertEqual(os.readlink(self.dst), self.link)
        self.assertEqual(set(self.root.iterdir()), {self.dst, self.src, self.prior})

    def test_in_place_case_alias_does_not_remove_source_link(self):
        alias = self.root.with_name(self.root.name.upper())
        if not alias.exists() or not alias.samefile(self.root):
            self.skipTest("Case-insensitive filesystem required")
        alias_link = alias / self.dst.name
        plan = [("agents", self.dst, alias_link), ("codex", self.dst, self.dst)]
        self.assertEqual(len(install._unique_plan(plan)), 1)
        self.assertEqual(install._plan_uninstall(plan), [])
        self.assertEqual(install._plan_install(plan, force=False)[0][1], "noop")

    def test_intervening_change_keeps_recoverable_link(self):
        def collision(staged, dst):
            dst.write_bytes(b"other")
            raise OSError("publication failed")

        with mock.patch.object(install, "os", wraps=os) as win:
            win.name = "nt"
            win.replace.side_effect = collision
            with self.assertRaisesRegex(RuntimeError, "Original link retained") as caught:
                install._replace_link(self.src, self.dst)
        self.assertEqual(self.dst.read_bytes(), b"other")
        [prior] = self.root.glob(".link.previous.*")
        self.assertEqual(os.readlink(prior), self.link)
        self.assertIn(str(prior), str(caught.exception))
        self.assertFalse(list(self.root.glob(".link.tmp.*")))
