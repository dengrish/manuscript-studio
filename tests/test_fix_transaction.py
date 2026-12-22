"""Fault injection against snapshot, restore and the shared transaction engine."""
from __future__ import annotations

from contextlib import redirect_stderr
from io import StringIO
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_manuscript_studio import run_cli
import ms_reports
from ms_transaction import Change, commit, revision


class TransactionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.backup = self.root / "backup"
        self.a = self.root / "draft.md"
        self.b = self.root / "refs.md"
        self.new = self.root / "new"
        self.a.write_bytes(b"\xef\xbb\xbf# Study\r\n\r\nRead [2] then [1].\r\n")
        self.b.write_bytes(b"1. First.\n2. Second.\n")
        self.before = (self.a.read_bytes(), self.b.read_bytes())
        self.renumber = ("renumber", "--draft", str(self.a), "--refs", str(self.b), "--citations")
        self.snapshot = ("snapshot", "--files", str(self.a), str(self.b), str(self.new),
                         "--out", str(self.backup))
        self.restore = ("restore", "--backup", str(self.backup))

    def success(self, *args):
        result = run_cli(*args)
        self.assertEqual(result.returncode, 0, result.stderr)

    def assert_clean(self):
        self.assertFalse(list(self.root.rglob(".ms-*")))

    def byte_plan(self):
        inputs = {path: revision(path) for path in (self.a, self.b)}
        changes = {
            self.a: Change.from_bytes(b"\xef\xbb\xbf# Revised\r\n\r\nRead [2] then [1].\r\n", inputs[self.a].mode),
            self.b: Change.from_bytes(b"1. First.\n2. Revised.\n", inputs[self.b].mode),
        }
        return changes, inputs

    def test_bad_snapshot_copy_preserves_previous_generation(self):
        self.success(*self.snapshot)
        self.a.write_text("changed", encoding="utf-8")
        real = shutil.copy2

        def corrupt(src, dst):
            real(src, dst)
            Path(dst).write_bytes(b"bad")

        with patch.object(shutil, "copy2", corrupt):
            result = run_cli(*self.snapshot, "--overwrite")
        self.assertEqual(result.returncode, 1)
        self.assertIn("copy does not match", result.stderr)
        self.assertEqual(len(list((self.backup / "files").iterdir())), 2)
        self.success(*self.restore)
        self.assertEqual(self.a.read_bytes(), self.before[0])

    def test_manifest_swap_interrupt_never_breaks_snapshot(self):
        with patch.object(ms_reports, "write_text_atomic", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                run_cli(*self.snapshot)
        self.assertFalse(self.backup.exists())
        self.success(*self.snapshot)
        self.a.write_bytes(b"new")
        with patch.object(ms_reports, "write_text_atomic", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                run_cli(*self.snapshot, "--overwrite")
        self.success(*self.restore)
        self.assertEqual(self.a.read_bytes(), self.before[0])
        real = os.replace

        def interrupt_after(src, dst):
            real(src, dst)
            if dst == self.backup / "manifest.json":
                raise KeyboardInterrupt

        self.a.write_bytes(b"new")
        with patch.object(os, "replace", interrupt_after):
            with self.assertRaises(KeyboardInterrupt):
                run_cli(*self.snapshot, "--overwrite")
        self.a.write_bytes(b"other")
        self.success(*self.restore)
        self.assertEqual(self.a.read_bytes(), b"new")

    def test_restore_failure_rolls_back_both_then_retries(self):
        self.success(*self.snapshot)
        self.a.write_text("edited", encoding="utf-8")
        self.b.write_text("revised", encoding="utf-8")
        self.new.write_text("new", encoding="utf-8")
        real = os.replace

        def fail_second(src, dst):
            if dst == self.b:
                raise OSError("second")
            real(src, dst)

        with patch.object(os, "replace", fail_second):
            self.assertEqual(run_cli(*self.restore).returncode, 1)
        self.assertEqual(self.a.read_text(encoding="utf-8"), "edited")
        self.assertEqual(self.b.read_text(encoding="utf-8"), "revised")
        self.assertEqual(self.new.read_text(encoding="utf-8"), "new")
        self.assert_clean()
        self.success(*self.restore)
        self.assertEqual((self.a.read_bytes(), self.b.read_bytes()), self.before)
        self.assertFalse(self.new.exists())

    def test_deletion_interrupt_recovers_removals_replacements_and_absence(self):
        other = self.root / "other"
        self.success("snapshot", "--out", str(self.backup), "--files",
                     *map(str, [self.a, self.b, other, self.new]))
        self.a.write_text("edited", encoding="utf-8")
        self.b.unlink()
        self.new.write_text("new", encoding="utf-8")
        other.write_text("also new", encoding="utf-8")
        real = Path.unlink

        def interrupt_after(path, *args, **kwargs):
            real(path, *args, **kwargs)
            if path == self.new:
                raise KeyboardInterrupt

        with patch.object(Path, "unlink", interrupt_after):
            with self.assertRaises(KeyboardInterrupt):
                run_cli(*self.restore)
        self.assertEqual(self.a.read_text(encoding="utf-8"), "edited")
        self.assertFalse(self.b.exists())
        self.assertEqual(self.new.read_text(encoding="utf-8"), "new")
        self.assertEqual(other.read_text(encoding="utf-8"), "also new")
        self.assert_clean()

    def test_commit_interrupt_after_replace(self):
        if os.name != "nt":
            self.a.chmod(0o640)
            self.b.chmod(0o600)
        changes, inputs = self.byte_plan()
        real = os.replace
        seen = []

        def interrupt_after(src, dst):
            real(src, dst)
            seen.append(dst)
            if len(seen) == 1:
                raise KeyboardInterrupt

        with patch.object(os, "replace", interrupt_after), redirect_stderr(StringIO()) as warnings:
            with self.assertRaises(KeyboardInterrupt):
                commit(changes, inputs)
        self.assertIn("metadata", warnings.getvalue())
        self.assertEqual(seen, [self.a, self.a])
        self.assertEqual((self.a.read_bytes(), self.b.read_bytes()), self.before)
        self.assertEqual({path: revision(path) for path in inputs}, inputs)
        self.assert_clean()
        with redirect_stderr(StringIO()) as warnings:
            commit(changes, inputs)
        self.assertIn("metadata", warnings.getvalue())
        for path, change in changes.items():
            self.assertEqual(path.read_bytes(), change.source)
            self.assertEqual(revision(path), change.after)
        self.assert_clean()

    def test_double_failure_leaves_verified_recovery_for_byte_commit_and_restore(self):
        self.success(*self.snapshot)
        real = os.replace
        for operation in ("commit", "restore"):
            with self.subTest(operation=operation):
                if operation == "restore":
                    self.a.write_text("edited", encoding="utf-8")
                    self.b.write_text("another edit", encoding="utf-8")
                before = (self.a.read_bytes(), self.b.read_bytes())
                seen = []

                def fail_after_first(src, dst):
                    seen.append(dst)
                    if len(seen) > 1:
                        raise OSError("simulated failure")
                    real(src, dst)

                with patch.object(os, "replace", fail_after_first):
                    if operation == "restore":
                        result = run_cli(*self.restore)
                        self.assertEqual(result.returncode, 1)
                        error = result.stderr
                    else:
                        with redirect_stderr(StringIO()) as stderr, self.assertRaisesRegex(OSError, "simulated failure"):
                            commit(*self.byte_plan())
                        error = stderr.getvalue()
                self.assertEqual(seen, [self.a, self.b, self.a])
                self.assertIn("Rollback failed", error)
                recovery, = (p for p in self.root.glob(".ms-recovery-*") if str(p) in error)
                log = [json.loads(row) for row in (recovery / "journal.jsonl").read_text(encoding="utf-8").splitlines()]
                self.assertEqual([x["target"] for x in log], [str(self.a), str(self.b)])
                self.success("restore", "--backup", str(recovery), "--dry-run")
                self.success("restore", "--backup", str(recovery))
                self.assertEqual((self.a.read_bytes(), self.b.read_bytes()), before)

    def test_unwritten_input_change_invalidates_whole_plan(self):
        self.new.write_bytes(b"Supplement without citations")
        changes, inputs = self.byte_plan()
        inputs[self.new] = revision(self.new)
        self.new.write_bytes(b"concurrent edit")
        with self.assertRaisesRegex(OSError, "changed since planning"):
            commit(changes, inputs)
        self.assertEqual((self.a.read_bytes(), self.b.read_bytes()), self.before)
        self.assertEqual(self.new.read_bytes(), b"concurrent edit")
        self.assert_clean()

    def test_restore_rechecks_manifest_after_staging(self):
        self.success(*self.snapshot)
        self.a.write_bytes(b"edited")
        self.b.write_bytes(b"revised")
        manifest = self.backup / "manifest.json"
        changed = manifest.read_bytes() + b"\n"
        real = shutil.copy2

        def race(src, dst):
            real(src, dst)
            manifest.write_bytes(changed)

        with patch.object(shutil, "copy2", race), patch.object(os, "replace", wraps=os.replace) as replace:
            failed = run_cli(*self.restore)
        self.assertEqual(failed.returncode, 1)
        self.assertIn("changed since planning", failed.stderr)
        self.assertIn(str(manifest), failed.stderr)
        replace.assert_not_called()
        self.assertEqual((self.a.read_bytes(), self.b.read_bytes()), (b"edited", b"revised"))
        self.assertEqual(manifest.read_bytes(), changed)
        self.assert_clean()

    def test_between_replacements_race_preserves_other_editor(self):
        self.success(*self.snapshot)
        self.a.write_bytes(b"edited")
        self.b.write_bytes(b"revised")
        real = os.replace
        seen = []

        def race(src, dst):
            real(src, dst)
            seen.append(dst)
            if len(seen) == 1:
                self.b.write_bytes(b"other edit")

        with patch.object(os, "replace", race):
            failed = run_cli(*self.restore)
        self.assertEqual(failed.returncode, 1)
        self.assertIn("changed since planning", failed.stderr)
        self.assertEqual(seen, [self.a, self.a])
        self.assertEqual(self.a.read_bytes(), b"edited")
        self.assertEqual(self.b.read_bytes(), b"other edit")
        self.assert_clean()

    def test_restore_staging_corruption_cannot_reach_target(self):
        self.success(*self.snapshot)
        self.a.write_text("edited", encoding="utf-8")
        real = shutil.copy2

        def corrupt(src, dst):
            real(src, dst)
            Path(dst).write_bytes(b"bad")

        with patch.object(shutil, "copy2", corrupt):
            self.assertEqual(run_cli(*self.restore).returncode, 1)
        self.assertEqual(self.a.read_text(encoding="utf-8"), "edited")
        self.assert_clean()

    @unittest.skipIf(os.name == "nt", "Long POSIX basename")
    def test_long_basename_supported(self):
        long_path = self.root / ("d" * 250 + ".md")
        self.a.rename(long_path)
        self.success("snapshot", "--out", str(self.backup), "--files", str(long_path))
        self.success("renumber", "--draft", str(long_path), "--refs", str(self.b), "--citations", "--dry-run")
        self.assertEqual(long_path.read_bytes(), self.before[0])
        long_path.write_bytes(b"edited")
        self.success(*self.restore)
        self.assertEqual(long_path.read_bytes(), self.before[0])
        self.assert_clean()

    def test_abrupt_exit_leaves_replayable_journal(self):
        self.success(*self.snapshot)
        self.a.write_bytes(b"edited")
        self.b.write_bytes(b"revised")
        # Exit the disposable child between OS replacement and Python cleanup.
        script = """
import os
import report_tools
import sys
replace = os.replace
def stop_after_replace(src, dst):
    replace(src, dst)
    os._exit(73)
os.replace = stop_after_replace
sys.exit(report_tools.main(sys.argv[1:]))
"""
        result = subprocess.run([sys.executable, "-B", "-c", script, *self.restore],
                                cwd=Path(ms_reports.__file__).parent, capture_output=True,
                                env=dict(os.environ, MS_STUDIO_GLOBAL_CONFIG=str(self.root / "cfg")))
        self.assertEqual(result.returncode, 73, result.stderr)
        self.assertEqual(self.a.read_bytes(), self.before[0])
        self.assertEqual(self.b.read_bytes(), b"revised")
        recovery, = self.root.glob(".ms-recovery-*")
        self.assertEqual(json.loads((recovery / "journal.jsonl").read_text(encoding="utf-8"))["target"], str(self.a))
        self.success("restore", "--backup", str(recovery))
        self.assertEqual((self.a.read_bytes(), self.b.read_bytes()), (b"edited", b"revised"))
        self.success(*self.restore)
        self.assertEqual((self.a.read_bytes(), self.b.read_bytes()), self.before)

    def test_source_changes_after_copy_blocks_publication(self):
        real = shutil.copy2

        def race(src, dst):
            real(src, dst)
            if src == self.b:
                self.a.write_bytes(b"other edit")

        with patch.object(shutil, "copy2", race):
            result = run_cli(*self.snapshot)
        self.assertEqual(result.returncode, 1)
        self.assertIn("changed since planning", result.stderr)
        self.assertFalse(self.backup.exists())
        self.assertEqual(self.a.read_bytes(), b"other edit")

    def test_renumber_refuses_writes_but_previews_mapping(self):
        paths = (self.a, self.b)
        for path in paths:
            os.utime(path, (1_000_000_000, 1_000_000_000))

        def metadata():
            return [(s.st_ino, s.st_mode, s.st_mtime_ns) for s in map(Path.stat, paths)]

        original = metadata()
        for dry_run in (False, True):
            with self.subTest(dry_run=dry_run):
                if dry_run:
                    result = run_cli(*self.renumber, "--dry-run", "--json")
                    self.assertEqual(result.returncode, 0, result.stderr)
                    plan = json.loads(result.stdout)
                    self.assertTrue(plan["dry_run"])
                    self.assertEqual(plan["citations"]["mapping"], {"1": 2, "2": 1})
                else:
                    result = run_cli(*self.renumber)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("Automatic renumbering has been removed", result.stderr)
                self.assertEqual((self.a.read_bytes(), self.b.read_bytes()), self.before)
                self.assertEqual(metadata(), original)
                self.assertEqual(set(self.root.iterdir()), set(paths))

    def test_mixed_line_endings_retained_by_preview_and_restore(self):
        mixed = b"# Study\r\n\nRead [2] then [1].\r\n"
        self.a.write_bytes(mixed)
        self.success(*self.renumber, "--dry-run")
        self.assertEqual(self.a.read_bytes(), mixed)
        self.success(*self.snapshot)
        self.a.write_bytes(b"edited\n")
        self.success(*self.restore)
        self.assertEqual(self.a.read_bytes(), mixed)
