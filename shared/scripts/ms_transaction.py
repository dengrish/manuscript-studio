"""Recoverable file changes for manuscript commands.

Each replacement is atomic. The set as a whole is not. Before the first
mutation, write a private snapshot readable by "restore" and log each intent
before attempting it. Catchable interruptions trigger rollback. A hard kill
can leave a .ms-recovery-* snapshot and a journal for manual inspection.
Digest checks detect drift but cannot exclude a concurrent writer between
the last check and the OS operation. Do not edit the files concurrently.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import shutil
import stat
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

from ms_core import _snapshot_fields, sha256_file, snapshot_targets


class Revision(NamedTuple):
    digest: str | None
    mode: int | None


MISSING = Revision(None, None)


def warn_metadata() -> None:
    # copy2 support varies by platform. The manifest does not record
    # these attributes and byte-for-byte recovery cannot establish them.
    print("WARNING: Back up special metadata separately. Snapshots and file changes "
          "cover contents, presence and ordinary POSIX rwx bits only. Replacement or "
          "rollback may lose ACLs, extended attributes (including Finder tags), "
          "ownership, timestamps and hard links.", file=sys.stderr)


def revision(path: Path, raw: bytes | None = None) -> Revision:
    """Fingerprint a regular file, optionally using the exact bytes parsed."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        if raw is not None:
            raise OSError(f"File disappeared while reading: {path}")
        return MISSING
    if not stat.S_ISREG(info.st_mode):
        raise OSError(f"Expected a regular file: {path}")
    mode = None if os.name == "nt" else info.st_mode & 0o777
    digest = sha256_file(path) if raw is None else hashlib.sha256(raw).hexdigest()
    return Revision(digest, mode)


def require_revision(path: Path, expected: Revision) -> None:
    try:
        canonical = path.resolve()
    except RuntimeError as exc:
        raise OSError(f"Invalid file path: {path}") from exc
    if path != canonical or revision(path) != expected:
        raise OSError(f"File changed since planning or copy verification failed: {path}")


class Change(NamedTuple):
    source: Path | bytes | None  # None means remove
    after: Revision

    @classmethod
    def from_bytes(cls, data: bytes, mode: int | None) -> Change:
        return cls(data, Revision(hashlib.sha256(data).hexdigest(), mode))


def _stage(path: Path, change: Change) -> None:
    if isinstance(change.source, bytes):
        path.write_bytes(change.source)
    else:
        shutil.copy2(change.source, path)
    if os.name != "nt" and change.after.mode is not None:
        os.chmod(path, change.after.mode)
    require_revision(path, change.after)


def _rollback(path: Path, before: Revision, after: Revision, saved: Path, tmp: Path) -> None:
    # The OS may have committed the operation even if it raised an exception.
    if revision(path) == before:
        return
    if before == MISSING:
        require_revision(path, after)
        path.unlink()
    else:
        _stage(tmp, Change(saved, before))
        require_revision(path, after)  # preserve an intervening external edit
        os.replace(tmp, path)
    require_revision(path, before)


def reports_context(
    raw_targets: list[Path], reports_dir: str | Path | None = None, extra: tuple[Path, ...] = (),
) -> list[str]:
    """Freeze all original and physical local lock contexts for later recovery."""
    from ms_core import absolute_path, resolve_path

    contexts = list(extra)
    if reports_dir is not None:
        contexts.append(absolute_path(reports_dir, "--reports-dir"))
    for target in raw_targets:
        raw = absolute_path(target, "target")
        contexts.extend((raw.parent / "manuscript_reports",
                         resolve_path(raw.parent, "target parent") / "manuscript_reports",
                         resolve_path(raw, "target").parent / "manuscript_reports"))
    return sorted({str(p) for c in contexts for p in (c, resolve_path(c, "reports directory"))})


def restore_hint(backup: Path, reports_dir: Path | None = None) -> str:
    """Quote a command for POSIX shells or PowerShell. Other roots travel in the manifest."""
    import shlex

    cli = Path(__file__).resolve().with_name("report_tools.py")
    args = [str(cli), "restore", "--backup", str(backup)]
    if reports_dir is not None:
        args.extend(("--reports-dir", str(reports_dir)))
    if os.name == "nt":
        return "python " + " ".join("'" + arg.replace("'", "''") + "'" for arg in args)
    return shlex.join(["python3", *args])


def recovery_plan(backup: Path, entries: list[dict], inputs: dict[Path, Revision]) -> dict[Path, str]:
    """Only undo a journaled attempt still matching its proposed revision."""
    journal = backup / "journal.jsonl"
    if not any("proposed_sha256" in e for e in entries):
        if journal.exists() or journal.is_symlink():
            raise ValueError(f"Recovery journal without matching manifest: {journal}")
        return {}
    if (not all("proposed_sha256" in e for e in entries)
            or journal.is_symlink() or not journal.is_file()):
        raise ValueError(f"Incomplete recovery manifest or journal at {backup}. Inspect manually.")
    rows = journal.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(rows):
        row = json.loads(line, object_pairs_hook=_snapshot_fields)
        if (i >= len(entries) or row != {"attempt": i, "target": entries[i]["original_path"]}
                or type(row["attempt"]) is not int):
            raise ValueError(f"Invalid recovery intent #{i} at {journal}. Inspect manually.")
    status = {}
    for i, entry in enumerate(entries):
        path = Path(entry["original_path"])
        now = inputs[path]
        if now == Revision(entry.get("sha256"), entry.get("orig_mode")):
            status[path] = "original" if i < len(rows) else "unattempted"
        elif i >= len(rows):
            status[path] = "unattempted-diverged"
        elif now == Revision(entry["proposed_sha256"], entry.get("proposed_mode", now.mode)):
            status[path] = "proposed"
        else:
            status[path] = "diverged"
    return status


def commit(changes: dict[Path, Change], inputs: dict[Path, Revision], *,
           reports_dirs: list[str] | None = None) -> None:
    """Publish in mapping order and check even the inputs not being rewritten."""
    try:
        snapshot_targets(list(inputs))
    except (ValueError, RuntimeError) as exc:
        raise OSError(str(exc)) from exc
    created_dirs: list[Path] = []
    staging: dict[Path, Path] = {}
    recovery = None
    retain = False
    attempted: list[tuple[int, Path]] = []
    try:
        for path, expected in inputs.items():
            require_revision(path, expected)
        # No-op targets still participate in drift detection, but replacing
        # their inodes would discard metadata and create needless undo work.
        changes = {p: change for p, change in changes.items() if change.after != inputs[p]}
        if not changes:
            return
        warn_metadata()
        for path in changes:
            if path.parent in staging:
                continue
            for directory in reversed(path.parents):
                if not directory.exists():
                    directory.mkdir()
                    created_dirs.append(directory)
            # Same filesystem as the target, including across mount points.
            staging[path.parent] = Path(tempfile.mkdtemp(prefix=".ms-stage-", dir=path.parent))
        recovery = Path(tempfile.mkdtemp(prefix=".ms-recovery-", dir=next(iter(changes)).parent))
        files = recovery / "files"
        files.mkdir()
        entries = []
        for i, (path, change) in enumerate(changes.items()):
            old = inputs[path]
            saved = files / str(i)
            if old != MISSING:
                shutil.copyfile(path, saved)
                if sha256_file(saved) != old.digest:
                    raise OSError(f"Recovery copy does not match planned revision: {path}")
            entries.append({
                "original_path": str(path), "basename": path.name, "existed": old != MISSING,
                "orig_mode": old.mode, "sha256": old.digest,
                "size_bytes": saved.stat().st_size if old != MISSING else 0,
                "backup_rel": f"files/{i}" if old != MISSING else None,
                "proposed_sha256": change.after.digest, "proposed_mode": change.after.mode,
            })
            if change.source is not None:
                _stage(staging[path.parent] / str(i), change)

        manifest = {"backup_dir": str(recovery), "files": entries, "reports_dirs": reports_dirs or [],
                    "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat()}
        with (recovery / "manifest.json").open("x", encoding="utf-8") as fh:
            json.dump(manifest, fh, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        for path, expected in inputs.items():
            require_revision(path, expected)
        with (recovery / "journal.jsonl").open("x", encoding="utf-8") as journal:
            for i, (path, change) in enumerate(changes.items()):
                tmp = staging[path.parent] / str(i)
                if change.source is not None:
                    require_revision(tmp, change.after)
                journal.write(json.dumps({"attempt": i, "target": str(path)}) + "\n")
                journal.flush()
                os.fsync(journal.fileno())
                require_revision(path, inputs[path])
                attempted.append((i, path))
                if change.source is None:
                    path.unlink()
                else:
                    os.replace(tmp, path)
                require_revision(path, change.after)
        for path, expected in inputs.items():
            require_revision(path, changes[path].after if path in changes else expected)
    except BaseException:
        # Keep *all* originals until every attempted step has been reversed.
        retain = bool(attempted)
        failed = False
        for i, path in reversed(attempted):
            try:
                _rollback(path, inputs[path], changes[path].after,
                          recovery / "files" / str(i), staging[path.parent] / f"undo-{i}")
            except BaseException as exc:
                failed = True
                print(f"WARNING: Rollback failed for '{path}': {exc}", file=sys.stderr)
        retain = failed
        if failed:
            print(f"ERROR: Recovery snapshot retained at {recovery}. Inspect journal.jsonl, "
                  f"manifest.json and current files first. Preview: {restore_hint(recovery)} --dry-run",
                  file=sys.stderr)
        raise
    finally:
        for directory in staging.values():
            shutil.rmtree(directory, ignore_errors=True)
        if recovery is not None and not retain:
            shutil.rmtree(recovery, ignore_errors=True)
        for directory in reversed(created_dirs):
            try:
                directory.rmdir()
            except OSError:
                pass
