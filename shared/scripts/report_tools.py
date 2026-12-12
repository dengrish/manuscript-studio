#!/usr/bin/env python3
"""report_tools.py — Zero-dependency deterministic CLI for manuscript-studio.

Thin CLI dispatcher backed by four focused modules in this directory:
  - ms_core.py       : I/O, single-pass Markdown scanner, span masking, YAML frontmatter
  - ms_reports.py    : init-run, hash, validate, inventory, compare-runs, snapshot, restore, archive-round, config
  - ms_manuscript.py : strictly read-only preflight & audit-diff (incl. sequential order checks)
  - ms_renumber.py   : transactional sequential renumbering (citations, Supplementary Notes, Supplementary Tables)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from ms_manuscript import cmd_audit_diff, cmd_preflight  # noqa: E402
from ms_renumber import cmd_renumber  # noqa: E402
from ms_reports import (  # noqa: E402
    cmd_archive_round,
    cmd_compare_runs,
    cmd_config,
    cmd_hash,
    cmd_init_run,
    cmd_inventory,
    cmd_restore,
    cmd_snapshot,
    cmd_validate,
)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Deterministic tooling for manuscript-studio.")
    sub = p.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser(
        "init-run",
        help="Create a timestamped, agent/model-labeled run folder under manuscript_reports/.",
    )
    p_init.add_argument("--reports-root", required=True, help="Root manuscript_reports directory.")
    p_init.add_argument("--agent", help="Agent runtime name (e.g., antigravity, claude, codex).")
    p_init.add_argument("--model", help="Active model identifier (e.g., gemini-3.1-pro, claude-opus-4-6, gpt-5.4).")
    p_init.add_argument("--label", help="Optional short tag (e.g., skill name or preset).")
    p_init.add_argument("--json", action="store_true")
    p_init.set_defaults(func=cmd_init_run)

    p_hash = sub.add_parser("hash", help="Compute SHA-256 frontmatter block for manuscript files.")
    p_hash.add_argument("files", nargs="+")
    p_hash.add_argument("--base-dir", help="Optional base dir for relative keys.")
    p_hash.add_argument("--json", action="store_true")
    p_hash.set_defaults(func=cmd_hash)

    p_val = sub.add_parser("validate", help="Validate a specialist report Markdown file.")
    p_val.add_argument("report", help="Path to report .md file.")
    p_val.add_argument("--json", action="store_true")
    p_val.set_defaults(func=cmd_validate)

    p_inv = sub.add_parser("inventory", help="Inventory reports and detect cross-report conflicts.")
    p_inv.add_argument("--reports-dir", required=True)
    p_inv.add_argument("--manuscript", action="append", default=[], help="Live manuscript file(s) for SHA-256 staleness check.")
    p_inv.add_argument("--strict", action="store_true", help="Exit 1 if any report fails schema validation.")
    p_inv.add_argument("--triage-md", action="store_true", help="Print compact priority-grouped Markdown triage table.")
    p_inv.add_argument("--json", action="store_true")
    p_inv.set_defaults(func=cmd_inventory)

    p_cmp = sub.add_parser(
        "compare-runs",
        help="Compare multiple timestamped agent/model run folders to surface cross-model consensus and unique HIGH findings.",
    )
    p_cmp.add_argument("--reports-root", help="Root manuscript_reports directory to auto-discover run subfolders.")
    p_cmp.add_argument("--run", action="append", default=[], help="Explicit run directory to compare (repeatable).")
    p_cmp.add_argument("--active-only", action="store_true", help="Inspect only active (unarchived) reports in each run.")
    p_cmp.add_argument("--strict", action="store_true", help="Exit 1 if any compared run contains schema-invalid reports.")
    p_cmp.add_argument("--json", action="store_true")
    p_cmp.set_defaults(func=cmd_compare_runs)

    p_snap = sub.add_parser("snapshot", help="Create SHA-256-verified pre-edit snapshot.")
    p_snap.add_argument("--files", nargs="+", required=True)
    p_snap.add_argument("--out", required=True)
    p_snap.add_argument("--overwrite", action="store_true", help="Overwrite an existing snapshot at --out.")
    p_snap.add_argument("--json", action="store_true")
    p_snap.set_defaults(func=cmd_snapshot)

    p_rest = sub.add_parser("restore", help="Restore files from a snapshot.")
    p_rest.add_argument("--backup", required=True)
    p_rest.add_argument("--reports-dir", help="Optional manuscript_reports dir for local write-lock check.")
    p_rest.add_argument("--global-config", help="Optional override path for global studio_config.json.")
    p_rest.add_argument("--dry-run", action="store_true")
    p_rest.add_argument("--json", action="store_true")
    p_rest.set_defaults(func=cmd_restore)

    p_pre = sub.add_parser(
        "preflight",
        help="Run read-only HARD_INVARIANTS (incl. sequential order checks), PLACEHOLDER_STATUS & STYLE_DIAGNOSTICS.",
    )
    p_pre.add_argument("--draft", required=True)
    p_pre.add_argument("--supp", action="append", default=[])
    p_pre.add_argument("--refs")
    p_pre.add_argument("--numbers", help="Optional numbers.json to verify {{placeholder}} key bindings.")
    p_pre.add_argument("--max-main-words", type=int, default=0)
    p_pre.add_argument("--max-abstract-words", type=int, default=0)
    p_pre.add_argument("--max-legend-words", type=int, default=0)
    p_pre.add_argument("--max-ed-legend-words", type=int, default=0)
    p_pre.add_argument("--spelling", choices=["auto", "uk", "us"], default="auto")
    p_pre.add_argument("--allow-spelling", action="append", default=[], help="Proper-noun term(s) exempt from UK/US spelling checks (repeatable).")
    p_pre.add_argument("--strict-crossrefs", action="store_true", help="Promote advisory display-item cross-reference & panel mismatches to hard blockers.")
    p_pre.add_argument("--json", action="store_true")
    p_pre.set_defaults(func=cmd_preflight)

    p_aud = sub.add_parser("audit-diff", help="Audit post-edit files against pre-edit snapshot + SHELVED_RESULTS.md.")
    p_aud.add_argument("--before", required=True, help="Snapshot backup directory.")
    p_aud.add_argument("--after", help="Optional override directory for edited files.")
    p_aud.add_argument("--draft", help="Explicit live draft path (overrides filename auto-detection).")
    p_aud.add_argument("--shelved", help="Path to SHELVED_RESULTS.md (or legacy CUT_FINDINGS.md).")
    p_aud.add_argument("--supp", action="append", default=[])
    p_aud.add_argument("--refs")
    p_aud.add_argument("--numbers", help="Optional numbers.json to verify {{placeholder}} key bindings.")
    p_aud.add_argument("--max-main-words", type=int, default=0)
    p_aud.add_argument("--max-abstract-words", type=int, default=0)
    p_aud.add_argument("--max-legend-words", type=int, default=0)
    p_aud.add_argument("--max-ed-legend-words", type=int, default=0)
    p_aud.add_argument("--spelling", choices=["auto", "uk", "us"], default="auto")
    p_aud.add_argument("--allow-spelling", action="append", default=[], help="Proper-noun term(s) exempt from UK/US spelling checks (repeatable).")
    p_aud.add_argument("--strict-crossrefs", action="store_true", help="Promote advisory display-item cross-reference & panel mismatches to hard blockers.")
    p_aud.add_argument("--strict-no-numeric-change", action="store_true", help="Fail if any numeric token changed (polish-only mode).")
    p_aud.add_argument("--json", action="store_true")
    p_aud.set_defaults(func=cmd_audit_diff)

    p_ren = sub.add_parser(
        "renumber",
        help="Transactional bijection-verified sequential renumbering of citations, Supplementary Notes, and Supplementary Tables (all three by default; main/ED figures stay read-only via preflight).",
    )
    p_ren.add_argument("--draft", required=True)
    p_ren.add_argument("--supp", action="append", default=[])
    p_ren.add_argument("--refs")
    p_ren.add_argument("--reports-dir", help="Optional manuscript_reports dir for local write-lock check.")
    p_ren.add_argument("--global-config", help="Optional override path for global studio_config.json.")
    p_ren.add_argument("--citations", action="store_true", help="Renumber numbered citations (if no family flag is given, citations + supp-notes + supp-tables all run by default).")
    p_ren.add_argument("--supp-notes", action="store_true", help="Renumber and reorder Supplementary Notes (enabled by default when no family flag is given).")
    p_ren.add_argument("--supp-tables", action="store_true", help="Renumber and reorder Supplementary Tables (enabled by default when no family flag is given).")
    p_ren.add_argument("--no-citations", action="store_true", help="Skip numbered citations in default mode.")
    p_ren.add_argument("--no-supp-notes", action="store_true", help="Skip Supplementary Notes in default mode.")
    p_ren.add_argument("--no-supp-tables", action="store_true", help="Skip Supplementary Tables in default mode.")
    p_ren.add_argument("--no-reorder-sections", action="store_true", help="Rewrite Supplementary Note/Table labels without physically reordering blocks or TOC/index rows.")
    p_ren.add_argument("--no-supp-citations", action="store_true", help="Skip rewriting numbered citations inside --supp files (e.g., author-year Supplements containing numeric brackets).")
    p_ren.add_argument("--dry-run", action="store_true")
    p_ren.add_argument("--json", action="store_true")
    p_ren.set_defaults(func=cmd_renumber)

    p_arc = sub.add_parser("archive-round", help="Move completed round reports into manuscript_reports/history/.")
    p_arc.add_argument("--reports-dir", required=True)
    p_arc.add_argument("--label", default="")
    p_arc.add_argument("--keep-file", action="append", default=[], help="Filename(s) to keep active (e.g., DEFERRED_BACKLOG.md).")
    p_arc.add_argument("--only", action="append", default=[], help="Archive ONLY the named filename(s), keeping all other reports active.")
    p_arc.add_argument("--json", action="store_true")
    p_arc.set_defaults(func=cmd_archive_round)

    p_cfg = sub.add_parser("config", help="View, check, or toggle manuscript/plugin write locks (read-only mode).")
    cfg_sub = p_cfg.add_subparsers(dest="config_cmd", required=True)

    p_cfg_show = cfg_sub.add_parser("show", help="Show effective manuscript/plugin write-lock settings.")
    p_cfg_show.add_argument("--reports-dir", help="Optional manuscript_reports dir for local overrides.")
    p_cfg_show.add_argument("--global-config", help="Optional override path for global studio_config.json.")
    p_cfg_show.add_argument("--json", action="store_true")
    p_cfg_show.set_defaults(func=cmd_config)

    p_cfg_chk = cfg_sub.add_parser("check", help="Exit 0 if edits are allowed, 1 if locked.")
    p_cfg_chk.add_argument("--action", choices=["manuscript", "plugin"], required=True)
    p_cfg_chk.add_argument("--reports-dir", help="Optional manuscript_reports dir for local overrides.")
    p_cfg_chk.add_argument("--global-config", help="Optional override path for global studio_config.json.")
    p_cfg_chk.add_argument("--json", action="store_true")
    p_cfg_chk.set_defaults(func=cmd_config)

    p_cfg_set = cfg_sub.add_parser("set", help="Enable or disable manuscript and/or plugin edits.")
    p_cfg_set.add_argument("--scope", choices=["global", "local"], default="global")
    p_cfg_set.add_argument("--reports-dir", help="Required for --scope local.")
    p_cfg_set.add_argument("--global-config", help="Optional override path for global studio_config.json.")
    p_cfg_set.add_argument("--allow-manuscript-edits", help="true|false")
    p_cfg_set.add_argument("--allow-plugin-edits", help="true|false")
    p_cfg_set.add_argument("--read-only", action="store_true", help="Disable both manuscript and plugin edits.")
    p_cfg_set.add_argument("--allow-all", action="store_true", help="Enable both manuscript and plugin edits.")
    p_cfg_set.add_argument("--json", action="store_true")
    p_cfg_set.set_defaults(func=cmd_config)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
