#!/usr/bin/env python3
"""Zero-dependency cross-agent installer for manuscript-studio (Antigravity, Claude Code, OpenAI Codex)."""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
from pathlib import Path

from ms_core import resolve_path

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
SKILLS_DIR = PLUGIN_ROOT / "skills"


def _plugin_name() -> str:
    pj = PLUGIN_ROOT / "plugin.json"
    if pj.is_file():
        try:
            name = json.loads(pj.read_text(encoding="utf-8")).get("name")
            if isinstance(name, str) and name.strip():
                return name.strip()
        except Exception:
            pass
    return PLUGIN_ROOT.name


def _discover_skills() -> list[Path]:
    return sorted(p for p in SKILLS_DIR.iterdir() if p.is_dir() and (p / "SKILL.md").is_file())


def _target_skill_dirs(targets: list[str], home: Path) -> list[tuple[str, Path]]:
    mapping = {
        "claude": home / ".claude" / "skills",
        "codex": home / ".codex" / "skills",
        "agents": home / ".agents" / "skills",
    }
    resolved: list[tuple[str, Path]] = []
    seen: set[str] = set()
    expanded = [x for t in targets for x in (["antigravity", "claude", "codex"] if t == "all" else [t])]
    pname = _plugin_name()
    for t in expanded:
        if t in seen:
            continue
        seen.add(t)
        if t == "antigravity":
            resolved.append(("antigravity", home / ".gemini" / "config" / "plugins" / pname))
        elif t in mapping:
            resolved.append((t, mapping[t]))
    return resolved


def _create_symlink(src: Path, dst: Path) -> None:
    try:
        dst.symlink_to(src, target_is_directory=src.is_dir())
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            raise RuntimeError(
                f"Cannot create Windows symlink '{dst}' without Developer Mode or an elevated shell. "
                "Enable Windows Developer Mode or run in an Administrator terminal."
            ) from exc
        raise


def _replace_link(src: Path, dst: Path) -> None:
    """Stage before touching the old link and retain it across publication."""
    token = secrets.token_hex(10)
    staged = dst.with_name(f".{dst.name}.tmp.{token}")
    prior = dst.with_name(f".{dst.name}.previous.{token}")
    _create_symlink(src, staged)
    try:
        if not dst.is_symlink():
            raise RuntimeError(f"Destination is no longer a symlink: {dst}")
        if os.name != "nt":
            os.replace(staged, dst)
            return
        # Windows cannot replace a directory symlink in place. Rename
        # the link (including its original relative target) next door
        # so rollback need not create another symlink or touch the target.
        try:
            dst.rename(prior)
            os.replace(staged, dst)
        except BaseException as failure:
            # Even the initial rename can be interrupted after completing.
            if not prior.is_symlink():
                raise
            try:
                if dst.exists() or dst.is_symlink():
                    raise FileExistsError(f"Destination reappeared: {dst}")
                prior.rename(dst)
            except OSError as recovery:
                raise RuntimeError(
                    f"Cannot update {dst} ({failure}) or restore it ({recovery}). "
                    f"Original link retained at {prior}."
                ) from failure
            raise
        prior.unlink()
    finally:
        staged.unlink(missing_ok=True)


def _same_location(a: Path, b: Path) -> bool:
    # Mac volumes can resolve two different spellings to the same inode.
    try:
        ia, ib = a.stat(), b.stat()
        if not ia.st_ino or not ib.st_ino:
            return a.resolve(strict=True) == b.resolve(strict=True)
        return os.path.samestat(ia, ib)
    except (FileNotFoundError, NotADirectoryError):
        return False


def _direct_link(src: Path, dst: Path) -> bool:
    """Matching the resolved endpoint alone could remove an unrelated link."""
    target = dst.parent / os.readlink(dst)
    return (target.name == src.name and _same_location(target.parent, src.parent)
            and _same_location(dst, src))


def _inspect_link(src: Path, dst: Path) -> tuple[str, str]:
    """Return (state, detail) without mutating disk.

    States: 'ok', 'missing', 'broken_symlink', 'other_symlink', 'non_symlink'.
    """
    if dst.is_symlink():
        if dst.name == src.name and _same_location(dst.parent, src.parent) and dst.exists():
            return "ok", f"ok (already installed in place): {dst}"
        if not dst.exists():
            return "broken_symlink", f"broken symlink: {dst} -> {os.readlink(dst)}"
        if _direct_link(src, dst):
            return "ok", f"ok (already linked): {dst} -> {src}"
        return "other_symlink", f"live third-party symlink: {dst} -> {os.readlink(dst)}"
    if dst.exists():
        if _same_location(dst, src):
            return "ok", f"ok (already installed in place): {dst}"
        return "non_symlink", f"existing non-symlink path: {dst}"
    return "missing", f"missing: {dst}"


def _check_parent_chain(dst: Path) -> str | None:
    """Return an error string if any existing ancestor of dst.parent is not a directory."""
    cur = dst.parent
    checked: set[Path] = set()
    while cur not in checked:
        checked.add(cur)
        if cur.exists() or cur.is_symlink():
            if not cur.is_dir():
                return f"parent path is not a directory: {cur}"
            return None
        if cur.parent == cur:
            break
        cur = cur.parent
    return None


def _unique_plan(plan: list[tuple[str, Path, Path]]) -> list[tuple[str, Path, Path]]:
    """Deduplicate aliased directories, keeping different leaf links distinct."""
    unique: list[tuple[str, Path, Path]] = []
    destinations: dict[tuple, Path] = {}
    for name, src, dst in plan:
        try:
            info = dst.parent.stat()
            key = ((info.st_dev, info.st_ino, dst.name) if info.st_ino
                   else (dst.parent.resolve(), dst.name))
        except (FileNotFoundError, NotADirectoryError):
            key = (dst.parent.resolve(), dst.name)
        source = src.resolve()
        if key in destinations:
            if source != destinations[key] and not _same_location(source, destinations[key]):
                raise RuntimeError(f"Conflicting sources for {dst}: {destinations[key]} and {source}.")
            continue
        destinations[key] = source
        unique.append((name, src, dst))
    return unique


def _retired_links(plan: list[tuple[str, Path, Path]]) -> list[tuple[str, Path, Path]]:
    """Find obsolete same-name skill links directly into this checkout, even if dangling."""
    retired: list[tuple[str, Path, Path]] = []
    folders: dict[Path, str] = {}
    current = set()
    for name, src, dst in plan:
        if name != "antigravity":
            folders.setdefault(dst.parent, name)
            current.add(dst.name)
    for folder, name in folders.items():
        if not folder.is_dir() or _same_location(folder, SKILLS_DIR):
            continue
        for dst in sorted(folder.glob("ms-*")):
            if dst.name in current or not dst.is_symlink():
                continue
            src = SKILLS_DIR / dst.name
            target = folder / os.readlink(dst)
            # Do not follow a third party's indirect symlink, rename or alias.
            if target.name == dst.name and _same_location(target.parent, SKILLS_DIR):
                retired.append((name, src, dst))
    return retired


def _plan_install(plan: list[tuple[str, Path, Path]], *, force: bool) -> list[tuple[str, str, Path, Path, str]]:
    """Pre-validate every destination atomically before making any filesystem change."""
    ops: list[tuple[str, str, Path, Path, str]] = []
    errors: list[str] = []
    seen_parent_errs: set[tuple[str, str]] = set()
    for name, src, dst in _unique_plan(plan):
        p_err = _check_parent_chain(dst)
        if p_err is not None:
            key = (name, p_err)
            if key not in seen_parent_errs:
                seen_parent_errs.add(key)
                errors.append(f"[{name}] Cannot install under {p_err}.")
            continue
        state, detail = _inspect_link(src, dst)
        if state == "ok":
            ops.append((name, "noop", src, dst, detail))
        elif state == "missing":
            ops.append((name, "create", src, dst, f"linked: {dst} -> {src}"))
        elif state == "broken_symlink":
            ops.append((name, "replace", src, dst, f"updated (replaced broken link): {dst} -> {src}"))
        elif state == "other_symlink":
            if force:
                ops.append((name, "replace", src, dst, f"updated (--force): {dst} -> {src}"))
            else:
                errors.append(f"[{name}] Refusing to overwrite {detail} (pass --force to replace).")
        else:
            errors.append(f"[{name}] Refusing to overwrite {detail}.")
    if errors:
        raise RuntimeError("\n".join(errors))
    return ops


def _plan_uninstall(plan: list[tuple[str, Path, Path]]) -> list[tuple[str, str, Path, Path, str]]:
    ops: list[tuple[str, str, Path, Path, str]] = []
    plan = _unique_plan(plan)
    for name, src, dst in plan:
        if dst.name == src.name and _same_location(dst.parent, src.parent):
            continue  # In-place checkout, even if a source skill is itself a link.
        if dst.is_symlink() and dst.exists() and _direct_link(src, dst):
            ops.append((name, "unlink", src, dst, f"removed: {dst}"))
    for name, src, dst in _retired_links(plan):
        ops.append((name, "unlink", src, dst, f"removed retired skill link: {dst}"))
    return ops


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Install, check status of, or uninstall manuscript-studio links for Antigravity, Claude Code, and OpenAI Codex."
    )
    parser.add_argument(
        "--target",
        action="append",
        choices=["antigravity", "claude", "codex", "agents", "all"],
        required=True,
        help="Target runtime(s) to link (repeatable; 'all' links antigravity + claude + codex).",
    )
    parser.add_argument("--home", help="Optional override for home directory (defaults to ~).")
    parser.add_argument("--uninstall", action="store_true", help="Remove links to this checkout, including retired skills. In-place clones are retained.")
    parser.add_argument("--status", action="store_true", help="Check link health across targets (read-only; exits 1 if any link is missing or unhealthy).")
    parser.add_argument("--force", action="store_true", help="Allow replacing live third-party symlinks during install (never deletes non-symlink paths).")
    parser.add_argument("--dry-run", action="store_true", help="Preview actions without modifying disk.")
    args = parser.parse_args(argv)

    if args.status and (args.uninstall or args.force):
        print("ERROR: --status cannot be combined with --uninstall or --force.", file=sys.stderr)
        return 1
    if args.uninstall and args.force:
        print("ERROR: --force only applies to install, not --uninstall.", file=sys.stderr)
        return 1
    if args.home is not None and not args.home.strip():
        print("ERROR: --home cannot be empty.", file=sys.stderr)
        return 1
    try:
        if args.home is not None:
            raw_home = Path(args.home).expanduser()
            for p in (raw_home, *raw_home.parents):
                if p.is_symlink() and not p.exists():
                    kind = "is a broken symlink" if p == raw_home else "has a broken symlink ancestor"
                    print(f"ERROR: --home {kind}: {p}", file=sys.stderr)
                    return 1
        else:
            raw_home = Path.home()
        home = resolve_path(raw_home, "home")
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"ERROR: Invalid --home path '{args.home}': {exc}", file=sys.stderr)
        return 1
    skills = _discover_skills()
    if not skills:
        print(f"ERROR: No skills found in {SKILLS_DIR}", file=sys.stderr)
        return 1

    plan: list[tuple[str, Path, Path]] = []
    for name, dest in _target_skill_dirs(args.target, home):
        if name == "antigravity":
            plan.append((name, PLUGIN_ROOT, dest))
        else:
            for sk in skills:
                plan.append((name, sk, dest / sk.name))

    try:
        plan = _unique_plan(plan)
        retired = [] if args.uninstall else _retired_links(plan)
    except (OSError, RuntimeError) as exc:
        print(f"ERROR: Cannot inspect destinations: {exc}", file=sys.stderr)
        return 1
    if args.status:
        unhealthy = len(retired)
        for name, src, dst in retired:
            print(f"  [{name}] retired skill link: {dst} -> {src}")
        print(f"manuscript-studio link status ({len(skills)} skills from {PLUGIN_ROOT}):")
        for name, src, dst in plan:
            p_err = _check_parent_chain(dst)
            if p_err is not None:
                unhealthy += 1
                print(f"  [{name}] unhealthy ({p_err}): {dst}")
                continue
            state, detail = _inspect_link(src, dst)
            if state != "ok":
                unhealthy += 1
            print(f"  [{name}] {detail}")
        return 0 if unhealthy == 0 else 1

    actions = [f"[{name}] retired skill link retained: {dst} (use --uninstall to remove owned links)"
               for name, _, dst in retired]
    try:
        ops = _plan_uninstall(plan) if args.uninstall else _plan_install(plan, force=bool(args.force))
        for name, op, src, dst, msg in ops:
            if not args.dry_run:
                if op == "create":
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    _create_symlink(src, dst)
                elif op == "replace":
                    _replace_link(src, dst)
                elif op == "unlink":
                    dst.unlink()
            actions.append(f"[{name}] {msg}")
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    prefix = "(DRY RUN) " if args.dry_run else ""
    print(f"{prefix}manuscript-studio installer ({len(skills)} skills from {PLUGIN_ROOT}):")
    if actions:
        for a in actions:
            print(f"  {a}")
    else:
        print("  (no changes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
