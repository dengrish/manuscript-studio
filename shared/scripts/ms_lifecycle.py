"""One active comparison per set of inputs within a reports root."""
from contextlib import contextmanager
from datetime import datetime, timezone
import os
from pathlib import Path

from ms_core import absolute_path, load_snapshot_manifest, sha256_file


@contextmanager
def planning_lock(parent):
    """Serialise sibling plan publication. The OS releases the lock on exit."""
    if os.name == "nt":
        import msvcrt
        marker = parent / ".ms-comparisons.lock"
        if marker.is_symlink() or (marker.exists() and not marker.is_file()):
            raise ValueError(f"Invalid planning lock: {marker}")
        with marker.open("a+b") as handle:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            yield
    else:
        import fcntl
        directory = os.open(parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield
        finally:
            os.close(directory)


def require_available(root, selected):
    from ms_regression import load
    from ms_reports import comparison_pending
    from ms_core import _snapshot_key
    targets = {_snapshot_key(p) for p in selected}
    for run in root.parent.parent.iterdir():
        if run == root.parent or run.is_symlink() or not run.is_dir():
            continue
        if not (run / "run_meta.json").is_file() or not comparison_pending(run):
            continue
        folder = run / "regression"
        if folder.is_symlink():
            raise ValueError(f"Inspect the linked comparison first: {run}")
        for entry in load(folder, "plan.json")["files"]:
            path = Path(entry["path"])
            if path in selected or _snapshot_key(path) in targets:
                raise ValueError(
                    f"Pending comparison for {path}. Run regression-status --reports-dir {run} "
                    "to resume, or explicitly retire that plan with regression-abandon --reason.")


def check_permission(reports, targets, before):
    """Planning and pre-edit authorisation must respect the snapshot's locks too."""
    from ms_reports import _backup_reports, enforce_manuscript_write_lock
    raw = absolute_path(before, "--before")
    backup = raw.resolve(strict=True)
    manifest = load_snapshot_manifest(backup)
    extra = _backup_reports(raw, backup, Path(manifest["backup_dir"]))
    ok, problems = enforce_manuscript_write_lock(
        target_paths=list(targets), reports_dir=reports,
        extra_reports_dirs=[Path(reports).resolve(), *extra,
                            *(Path(p) for p in manifest.get("reports_dirs", []))])
    if not ok:
        raise ValueError(" ".join(problems))


def abandoned(root):
    from ms_review import read
    marker = root / "abandoned.json"
    if not (marker.exists() or marker.is_symlink()):
        return False
    record = read(marker)
    if not (isinstance(record, dict)
            and all(isinstance(record.get(k), str) and record[k].strip() for k in ("at", "reason"))
            and record.get("plan_sha256") == sha256_file(root / "plan.json")):
        raise ValueError(f"Invalid abandonment record: {marker}")
    return True


def retire(root, reason):
    from ms_regression import load, MAX_REPAIRS
    from ms_reports import comparison_pending
    from ms_review import put
    if not reason.strip():
        raise ValueError("Give a nonempty reason for abandoning this comparison.")
    plan = load(root, "plan.json")
    if plan["run"] != root.parent.name or not comparison_pending(root.parent):
        raise ValueError("Only a pending comparison in its original run may be abandoned.")
    for i in range(MAX_REPAIRS+1):
        folder = root / f"round-{i}"
        if folder.is_symlink():
            raise ValueError("Refusing linked round.")
        verdict = folder / "verdict.json"
        if verdict.exists() or verdict.is_symlink():
            if load(folder, "verdict.json")["state"] != "repair":
                # A terminal verdict is sealed before the two output files are
                # published. Retire a stranded partial publication explicitly.
                if all((root/name).is_file() and not (root/name).is_symlink()
                       for name in ("REGRESSION.md","STRENGTHS.md")):
                    raise ValueError("Cannot abandon a completed comparison.")
    record = dict(reason=reason.strip(), at=datetime.now(timezone.utc).isoformat(),
                  plan_sha256=sha256_file(root / "plan.json"))
    put(root / "abandoned.json", record)
    return dict(state="abandoned", **record)
