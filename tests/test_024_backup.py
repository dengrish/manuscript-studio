"""Synthetic backup, rollback and settings tests. No host configuration."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from test_manuscript_studio import SCRIPTS_DIR, ms_reports, run_cli
import ms_transaction


class BackupSafety(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.draft = self.root / "paper.md"
        self.draft.write_bytes(b"# Results\r\n")
        self.figure = self.root / "figure.png"
        self.figure.write_bytes(b"\x00\xff")
        self.absent = self.root / "planned.md"
        self.backup = self.root / "snapshot"
        self.snap = ("snapshot", "--out", self.backup, "--files", self.draft)
        self.restore = ("restore", "--backup", self.backup)

    def cli(self, *args):
        cp = run_cli(*map(str, args), "--json")
        self.assertEqual(cp.returncode, 0, cp.stderr)
        return json.loads(cp.stdout), cp.stderr

    def test_multiple_file_batches_survive_overwrite_and_replay(self):
        for extra in ((), ("--overwrite",)):
            result, _ = self.cli(*self.snap, self.figure, "--files", self.absent, self.draft, *extra)
            self.assertEqual([e["original_path"] for e in result["files"]],
                             list(map(str, (self.draft, self.figure, self.absent))))
            self.assertEqual(len(list((self.backup / "files").iterdir())), 2)
        self.draft.write_bytes(b"new")
        self.figure.unlink()
        self.absent.touch()
        result, _ = self.cli(*self.restore)
        self.assertEqual(result["restored"], [str(self.draft), str(self.figure)])
        self.assertEqual(result["removed_newly_created"], [str(self.absent)])
        self.assertEqual(self.draft.read_bytes(), b"# Results\r\n")
        self.assertEqual(self.figure.read_bytes(), b"\x00\xff")
        self.assertFalse(self.absent.exists())

    def test_noop_restore_keeps_inode_and_reports_real_changes(self):
        _, warning = self.cli(*self.snap, self.figure, self.absent)
        self.assertIn("ACLs", warning)
        self.assertIn("extended attributes", warning)
        os.utime(self.draft, (1_000_000_000, 1_000_000_000))
        before = self.draft.stat()
        self.figure.write_bytes(b"changed")
        for extra in (("--dry-run",), ()):
            result, warning = self.cli(*self.restore, *extra)
            self.assertEqual(result["restored"], [str(self.figure)])
            self.assertEqual(result["unchanged"], [str(self.draft), str(self.absent)])
            self.assertIn("ACLs", warning)
            self.assertEqual(self.figure.read_bytes(), b"changed" if extra else b"\x00\xff")
        with patch.object(os, "replace", side_effect=AssertionError("unnecessary replacement")):
            result, _ = self.cli(*self.restore)
            self.assertFalse(result["restored"])
        after = self.draft.stat()
        self.assertTrue(os.path.samestat(before, after))
        self.assertEqual(before.st_mtime_ns, after.st_mtime_ns)

    @unittest.skipIf(os.name == "nt", "POSIX mode comparison")
    def test_only_mode_changed(self):
        self.draft.chmod(0o640)
        self.cli(*self.snap)
        self.draft.chmod(0o600)
        result, _ = self.cli(*self.restore)
        self.assertEqual(result["restored"], [str(self.draft)])
        self.assertEqual(self.draft.stat().st_mode & 0o777, 0o640)

    def test_skipped_file_still_guards_transaction_and_rollback(self):
        self.cli(*self.snap, self.figure)
        self.figure.write_bytes(b"revised")
        real = os.replace
        replaced = []

        def interfere(src, dst):
            real(src, dst)
            replaced.append(dst)
            if len(replaced) == 1:
                self.draft.write_bytes(b"external edit")

        with patch.object(os, "replace", interfere):
            cp = run_cli(*map(str, self.restore))
        self.assertEqual(cp.returncode, 1)
        self.assertIn("changed since planning", cp.stderr)
        self.assertIn("rollback", cp.stderr)
        self.assertEqual(replaced, [self.figure, self.figure])
        self.assertEqual(self.figure.read_bytes(), b"revised")
        self.assertEqual(self.draft.read_bytes(), b"external edit")
        self.assertFalse(list(self.root.glob(".ms-*")))

    def test_noop_transaction_checks_input_without_staging(self):
        rev = ms_transaction.revision(self.draft)
        changes = {self.draft: ms_transaction.Change.from_bytes(self.draft.read_bytes(), rev.mode)}
        with patch.object(tempfile, "mkdtemp", side_effect=AssertionError("unexpected staging")):
            ms_transaction.commit(changes, {self.draft: rev})
            self.draft.write_bytes(b"drift")
            with self.assertRaisesRegex(OSError, "changed since planning"):
                ms_transaction.commit(changes, {self.draft: rev})

    def test_unchanged_config_keeps_formatting_and_inode(self):
        cfg = self.root / "settings.json"
        raw = b'{ "allow_plugin_edits" : false }\r\n'
        cfg.write_bytes(raw)
        before = cfg.stat()
        result, _ = self.cli("config", "set", "--global-config", cfg, "--allow-plugin-edits", "false")
        self.assertFalse(result["changed"])
        self.assertTrue(os.path.samestat(before, cfg.stat()))
        self.assertEqual(cfg.read_bytes(), raw)

    def test_interrupted_settings_update_releases_lock(self):
        cfg = self.root / "settings.json"
        args = ("config", "set", "--global-config", cfg)
        self.cli(*args, "--read-only")
        before = cfg.read_bytes()
        with patch.object(os, "replace", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.cli(*args, "--allow-all")
        self.assertEqual(cfg.read_bytes(), before)
        self.assertFalse(list(self.root.glob(".ms.tmp.*")))
        result, _ = self.cli(*args, "--allow-plugin-edits", "true")
        self.assertTrue(result["changed"])
        self.assertFalse(result["effective"]["allow_manuscript_edits"])

    @unittest.skipIf(os.name == "nt", "POSIX file links")
    def test_update_does_not_detach_shared_settings(self):
        cfg = self.root / "settings.json"
        self.cli("config", "set", "--global-config", cfg, "--read-only")
        for alias in (self.root / "symlink", self.root / "hardlink"):
            if alias.name == "symlink":
                alias.symlink_to(cfg)
            else:
                os.link(cfg, alias)
            cp = run_cli("config", "set", "--global-config", str(alias), "--allow-all")
            self.assertEqual(cp.returncode, 1)
            self.assertIn("linked settings", cp.stderr)
            self.assertTrue(alias.samefile(cfg))
            self.assertFalse(json.loads(cfg.read_text())["allow_plugin_edits"])

    def test_windows_lock_uses_a_stable_marker(self):
        # Exercise only the lock protocol. Native Windows contention needs
        # its own environment.
        marker = self.root / ".ms-config.lock"
        msvcrt = Mock()
        with patch.object(ms_reports, "os", wraps=os) as win, patch.dict(sys.modules, {"msvcrt": msvcrt}):
            win.name = "nt"
            with ms_reports._config_lock(self.root / "cfg.json"):
                first = marker.stat()
                fd, kind, size = msvcrt.locking.call_args.args
                self.assertEqual((kind, size), (msvcrt.LK_LOCK, 1))
                self.assertTrue(os.path.samestat(first, os.fstat(fd)))
            with self.assertRaises(OSError):
                os.fstat(fd)
            with ms_reports._config_lock(self.root / "cfg.json"):
                self.assertTrue(os.path.samestat(first, marker.stat()))
            with self.assertRaisesRegex(ValueError, "Invalid settings lock"):
                with ms_reports._config_lock(marker):
                    self.fail("Lock marker cannot be a configuration file")

    @unittest.skipIf(os.name == "nt", "POSIX flock timeout")
    def test_settings_contention_does_not_publish_stale_data(self):
        cfg = self.root / "settings.json"
        self.cli("config", "set", "--global-config", cfg, "--read-only")
        before = cfg.read_bytes()
        with patch("fcntl.flock", side_effect=BlockingIOError), \
                patch("time.monotonic", side_effect=[0, 60]):
            cp = run_cli("config", "set", "--global-config", str(cfg), "--allow-all")
        self.assertEqual(cp.returncode, 1)
        self.assertIn("Settings busy", cp.stderr)
        self.assertEqual(cfg.read_bytes(), before)

    @unittest.skipIf(os.name == "nt", "Observes POSIX contention between real CLI processes")
    def test_concurrent_settings_reread_latest_overrides(self):
        # The second CLI reports a real contention event to the parent
        # before the first publishes. No sleep-based scheduling assumptions.
        worker = """
import fcntl, sys, report_tools
flock = fcntl.flock
def observe(fd, flags):
    try:
        flock(fd, flags)
    except BlockingIOError:
        print("waiting", flush=True)
        raise
fcntl.flock = observe
sys.exit(report_tools.main(sys.argv[1:]))
"""
        for scope in ("local", "global"):
            with self.subTest(scope=scope):
                cfg = self.root / f"{scope}.json"
                args = ["config", "set", "--scope", scope, "--global-config", str(cfg)]
                if scope == "local":
                    args += ["--reports-dir", str(self.root / "reports")]
                    cfg = self.root / "reports" / "studio_config.json"
                publish = ms_reports.write_text_atomic
                other = None

                def compete(path, text):
                    nonlocal other
                    other = subprocess.Popen(
                        [sys.executable, "-B", "-c", worker, *args, "--allow-manuscript-edits", "false"],
                        cwd=SCRIPTS_DIR, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    )
                    self.assertEqual(other.stdout.readline().strip(), "waiting")
                    publish(path, text)

                try:
                    with patch.object(ms_reports, "write_text_atomic", compete):
                        self.cli(*args, "--allow-plugin-edits", "false")
                finally:
                    if other:
                        _, errors = other.communicate(timeout=10)
                        self.assertEqual(other.returncode, 0, errors)
                self.assertEqual(json.loads(cfg.read_text()), {
                    "allow_plugin_edits": False, "allow_manuscript_edits": False,
                })
