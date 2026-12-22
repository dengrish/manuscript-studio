"""Recovery fixtures, including invocation of the printed rollback command."""
from __future__ import annotations

import json
import os
import shlex
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_manuscript_studio import run_cli
import ms_transaction


class SnapshotRecovery(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.draft = self.root / "draft.md"
        self.draft.write_bytes(b"# Results\n\nWe measured 71 samples.\n")
        self.asset = self.root / "chart.bin"
        self.asset.write_bytes(b"\x00\xff\xfe\x80")
        self.bk = self.root / "snapshot's copy"
        self.manifest = self.bk / "manifest.json"
        self.restore = ("restore", "--backup", self.bk)

    def cli(self, *args, fail=False):
        result = run_cli(*map(str, args))
        self.assertEqual(result.returncode, 1 if fail else 0, (result.stderr, result.stdout))
        return result.stderr if fail else result.stdout

    def snapshot(self, *paths):
        return json.loads(self.cli("snapshot", "--out", self.bk, "--json", "--files", *paths))

    def lock(self, directory):
        self.cli("config", "set", "--scope", "local", "--reports-dir", directory, "--read-only")

    def test_digest_check_covers_binary_before_skipping_or_overwriting(self):
        entries = self.snapshot(self.draft, self.asset)["files"]
        for pos, live in enumerate((self.draft, self.asset)):
            with self.subTest(path=live):
                saved = self.bk / entries[pos]["backup_rel"]
                before = saved.read_bytes()
                replacement = before.replace(b"71", b"72") if not pos else before[:2]
                saved.write_bytes(replacement)
                live.write_bytes(replacement)
                for args in ((*self.restore, "--dry-run"), self.restore,
                             ("audit-diff", "--before", self.bk, "--draft", self.draft, "--strict-format"),
                             ("snapshot", "--out", self.bk, "--overwrite", "--files", self.draft)):
                    self.assertIn("integrity mismatch", self.cli(*args, fail=True))
                self.assertEqual(live.read_bytes(), replacement)
                live.write_bytes(before)
                saved.write_bytes(before)
        self.cli(*self.restore)

    def test_contradictory_existence_and_duplicate_keys_never_delete(self):
        self.snapshot(self.draft)
        before = self.manifest.read_text(encoding="utf-8")
        for changed in (before.replace('"existed": true', '"existed": false'),
                        before.replace('"existed": true', '"existed": false, "existed": true'),
                        before.replace('"size_bytes": ', '"size_bytes": false, "other": ')):
            self.manifest.write_text(changed, encoding="utf-8")
            self.cli(*self.restore, "--dry-run", fail=True)
            self.cli(*self.restore, fail=True)
            self.assertTrue(self.draft.is_file())

    def test_existing_empty_and_absent_round_trip(self):
        empty, missing = self.root / "empty", self.root / "missing"
        empty.touch()
        self.snapshot(self.asset, empty, missing)
        self.asset.unlink()
        empty.write_bytes(b"edited")
        missing.write_bytes(b"new")
        self.cli(*self.restore)
        self.assertEqual(self.asset.read_bytes(), b"\x00\xff\xfe\x80")
        self.assertEqual(empty.read_bytes(), b"")
        self.assertFalse(missing.exists())

    def test_aliases_rejected_when_planning_or_discovered_later(self):
        alias = self.root / "alias"
        try:
            os.link(self.draft, alias)
        except OSError:
            self.skipTest("Hard links unavailable")
        self.assertIn("duplicate", self.cli("snapshot", "--out", self.bk, "--files",
                                             self.draft, alias, fail=True))
        self.assertFalse(self.bk.exists())
        alias.unlink()
        entries = self.snapshot(self.draft, alias)["files"]
        os.link(self.draft, alias)
        self.cli(*self.restore, "--dry-run", fail=True)
        self.cli(*self.restore, fail=True)
        self.assertTrue(alias.samefile(self.draft))
        alias.unlink()
        saved = self.bk / entries[0]["backup_rel"]
        saved.unlink()
        os.link(self.draft, saved)
        self.assertIn("linked", self.cli(*self.restore, "--dry-run", fail=True))

    @unittest.skipIf(os.name == "nt", "POSIX command parser")
    def test_quoted_command_retains_external_explicit_context(self):
        reports = self.root / "manuscript_reports" / "run"
        reports.mkdir(parents=True)
        meta = self.snapshot(self.draft, "--reports-dir", reports)
        self.draft.write_bytes(b"edited")
        self.lock(reports)
        self.assertIn("LOCKED", self.cli(*shlex.split(meta["restore_command"])[2:], fail=True))
        self.assertIn("LOCKED", self.cli(*self.restore, "--reports-dir", self.root, fail=True))
        self.assertEqual(self.draft.read_bytes(), b"edited")

    @unittest.skipIf(os.name == "nt", "POSIX links and command parser")
    def test_copying_suggested_command_respects_linked_draft_lock(self):
        docs = self.root / "local"
        docs.mkdir()
        link = docs / "paper.md"
        link.symlink_to(self.draft)
        meta = self.snapshot(self.draft, link)
        self.assertEqual(len(meta["files"]), 1)
        self.draft.write_bytes(b"edited")
        self.lock(docs / "manuscript_reports")
        self.assertIn("LOCKED", self.cli(*shlex.split(meta["restore_command"])[2:], fail=True))
        self.assertEqual(self.draft.read_bytes(), b"edited")

    def test_legacy_record_under_case_variant_backup_path(self):
        run = self.root / "manuscript_reports" / "run"
        path = run / "backups" / "first"
        self.cli("snapshot", "--out", path, "--files", self.draft)
        alt = run / "Backups" / "first"
        if not alt.exists() or not alt.samefile(path):
            self.skipTest("Case-sensitive filesystem")
        manifest = path / "manifest.json"
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data.pop("reports_dirs")
        data["backup_dir"] = str(alt)
        manifest.write_text(json.dumps(data), encoding="utf-8")
        self.draft.write_bytes(b"edited")
        self.cli("restore", "--backup", alt, "--dry-run")
        self.lock(run)
        self.assertIn("LOCKED", self.cli("restore", "--backup", alt, fail=True))
        self.assertEqual(self.draft.read_bytes(), b"edited")

    def interrupted(self):
        self.snapshot(self.draft, self.asset)
        self.draft.write_bytes(b"edited")
        self.asset.write_bytes(b"edited asset")
        real = os.replace

        def fail_after_first(src, dst):
            real(src, dst)
            raise OSError("fault after publication")

        with patch.object(os, "replace", fail_after_first), \
                patch.object(ms_transaction, "_rollback", side_effect=OSError("second fault")):
            err = self.cli(*self.restore, "--reports-dir", self.root / "run", fail=True)
        recovery, = self.root.glob(".ms-recovery-*")
        self.assertIn(str(recovery), err)
        self.assertIn("--dry-run", err)
        return recovery

    def test_journal_preserves_unattempted_or_later_edits(self):
        recovery = self.interrupted()
        command = ("restore", "--backup", recovery)
        proposed = self.draft.read_bytes()
        self.asset.write_bytes(b"other editor")
        self.draft.write_bytes(b"new draft")
        preview = json.loads(self.cli(*command, "--dry-run", "--json"))
        self.assertEqual(preview["recovery_status"][str(self.asset)], "unattempted-diverged")
        self.assertEqual(preview["recovery_status"][str(self.draft)], "diverged")
        self.assertIn("diverged", self.cli(*command, fail=True))
        self.assertEqual(self.asset.read_bytes(), b"other editor")
        self.assertEqual(self.draft.read_bytes(), b"new draft")
        self.draft.write_bytes(proposed)
        self.cli(*command, fail=True)
        self.assertEqual(self.draft.read_bytes(), proposed)
        self.asset.write_bytes(b"edited asset")
        self.cli(*command)
        self.assertEqual(self.draft.read_bytes(), b"edited")
        self.assertEqual(json.loads(self.cli(*command, "--json"))["restored"], [])

    def test_recovery_keeps_original_lock_and_requires_matching_intents(self):
        recovery = self.interrupted()
        self.lock(self.root / "run")
        self.assertIn("LOCKED", self.cli("restore", "--backup", recovery, fail=True))
        (recovery / "journal.jsonl").write_text("{}\n", encoding="utf-8")
        self.cli("restore", "--backup", recovery, "--dry-run", fail=True)
        self.cli("snapshot", "--out", recovery, "--overwrite", "--files", self.draft, fail=True)


    @unittest.skipIf(os.name == "nt", "POSIX parent links")
    def test_backup_follows_parent_steps_and_retains_original_run(self):
        run = self.root / "records" / "run"
        child = run / "child"
        child.mkdir(parents=True)
        alias = self.root / "shortcut"
        alias.symlink_to(child, target_is_directory=True)
        path = alias / ".." / "backups" / "first"
        self.cli("snapshot", "--files", self.draft, "--out", path)
        self.draft.write_bytes(b"edited")
        self.cli("snapshot", "--files", self.draft, "--out", self.root / "backups" / "first")
        self.cli("restore", "--backup", path)
        self.assertIn(b"71", self.draft.read_bytes())
        self.draft.write_bytes(b"later")
        path.rename(self.bk)
        self.lock(run)
        self.assertIn("LOCKED", self.cli(*self.restore, fail=True))
        self.assertEqual(self.draft.read_bytes(), b"later")

    @unittest.skipIf(os.name == "nt", "POSIX links")
    def test_restore_retains_linked_draft_lock_through_private_recovery(self):
        docs = self.root / "docs"
        docs.mkdir()
        alias = docs / "draft.md"
        alias.symlink_to(self.draft)
        self.snapshot(alias, self.asset)
        original = self.draft.read_bytes()
        self.draft.write_bytes(b"edited")
        self.asset.write_bytes(b"edited asset")
        real = os.replace

        def fail(src, dst):
            real(src, dst)
            raise OSError("fault after publication")

        with patch.object(os, "replace", fail), \
                patch.object(ms_transaction, "_rollback", side_effect=OSError("cannot roll back")):
            error = self.cli(*self.restore, fail=True)
        recovery, = self.root.glob(".ms-recovery-*")
        self.assertIn(str(recovery), error)
        self.assertEqual(self.draft.read_bytes(), original)
        self.assertEqual(self.asset.read_bytes(), b"edited asset")
        self.cli("restore", "--backup", recovery, "--dry-run")
        self.lock(docs / "manuscript_reports")
        self.assertIn("LOCKED", self.cli("restore", "--backup", recovery, fail=True))
        self.assertEqual(self.draft.read_bytes(), original)
        self.assertTrue(alias.is_symlink())

    def test_case_variant_legacy_targets_fail_during_preview(self):
        alias = self.root / "DRAFT.md"
        if not alias.exists() or not alias.samefile(self.draft):
            self.skipTest("Case-sensitive filesystem")
        self.snapshot(self.draft)
        data = json.loads(self.manifest.read_text(encoding="utf-8"))
        data["files"].append(dict(original_path=str(alias), basename=alias.name, existed=False))
        self.manifest.write_text(json.dumps(data), encoding="utf-8")
        self.draft.write_bytes(b"edited")
        for extra in (("--dry-run",), ()):
            self.assertIn("duplicate", self.cli(*self.restore, *extra, fail=True))
            self.assertEqual(self.draft.read_bytes(), b"edited")
