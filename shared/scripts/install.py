#!/usr/bin/env python3
"""Zero-dependency cross-agent installer for manuscript-studio (Antigravity, Claude Code, OpenAI Codex)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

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


def _link_path(src: Path, dst: Path, *, dry_run: bool) -> str:
    if dst.is_symlink():
        cur_target = Path(os.path.realpath(dst))
        if cur_target == src.resolve():
            return f"ok (already linked): {dst} -> {src}"
        if not dry_run:
            dst.unlink()
            _create_symlink(src, dst)
        return f"updated: {dst} -> {src}"
    if dst.exists():
        if dst.resolve() == src.resolve():
            return f"ok (already installed in place): {dst}"
        raise RuntimeError(f"Refusing to overwrite existing non-symlink path: {dst}")
    if not dry_run:
        dst.parent.mkdir(parents=True, exist_ok=True)
        _create_symlink(src, dst)
    return f"linked: {dst} -> {src}"


def _unlink_if_owned(src: Path, dst: Path, *, dry_run: bool) -> str | None:
    if not dst.is_symlink():
        return None
    if Path(os.path.realpath(dst)) != src.resolve():
        return None
    if not dry_run:
        dst.unlink()
    return f"removed: {dst}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Install or uninstall manuscript-studio skills/plugin links for Antigravity, Claude Code, and OpenAI Codex."
    )
    parser.add_argument(
        "--target",
        action="append",
        choices=["antigravity", "claude", "codex", "agents", "all"],
        required=True,
        help="Target runtime(s) to link (repeatable; 'all' links antigravity + claude + codex).",
    )
    parser.add_argument("--home", help="Optional override for home directory (defaults to ~).")
    parser.add_argument("--uninstall", action="store_true", help="Remove symlinks pointing to this plugin.")
    parser.add_argument("--dry-run", action="store_true", help="Preview actions without modifying disk.")
    args = parser.parse_args(argv)

    if args.home is not None and not args.home.strip():
        print("ERROR: --home cannot be empty.", file=sys.stderr)
        return 1
    home = Path(args.home).resolve() if args.home is not None else Path.home()
    skills = _discover_skills()
    if not skills:
        print(f"ERROR: No skills found in {SKILLS_DIR}", file=sys.stderr)
        return 1

    actions: list[str] = []
    try:
        for name, dest in _target_skill_dirs(args.target, home):
            if name == "antigravity":
                if args.uninstall:
                    msg = _unlink_if_owned(PLUGIN_ROOT, dest, dry_run=args.dry_run)
                    if msg:
                        actions.append(f"[{name}] {msg}")
                else:
                    actions.append(f"[{name}] {_link_path(PLUGIN_ROOT, dest, dry_run=args.dry_run)}")
            else:
                for sk in skills:
                    link_dst = dest / sk.name
                    if args.uninstall:
                        msg = _unlink_if_owned(sk, link_dst, dry_run=args.dry_run)
                        if msg:
                            actions.append(f"[{name}] {msg}")
                    else:
                        actions.append(f"[{name}] {_link_path(sk, link_dst, dry_run=args.dry_run)}")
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
