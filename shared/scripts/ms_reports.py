#!/usr/bin/env python3
"""ms_reports.py — Deterministic plumbing for hashing, report validation, inventory, snapshots, archiving, and write-lock config."""

from __future__ import annotations

import argparse
import collections
import datetime
import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from ms_adjudication import dependency_cycle
from ms_core import (
    PLACEHOLDER_CLOSE_RE,
    PLACEHOLDER_OPEN_RE,
    check_unclosed_blocks,
    emit,
    is_valid_snapshot_manifest,
    load_snapshot_manifest,
    mask_spans,
    parse_frontmatter,
    read_text_utf8,
    resolve_path,
    scan_markdown,
    sha256_file,
    write_text_atomic,
)


SKILL_PREFIX_MAP = {
    "ms-novelty": "LIT",
    "ms-structure": "STR",
    "ms-prune": "CUT",
    "ms-scrutinize": "SCR",
    "ms-expand": "EXP",
    "ms-rescue": "RES",
    "ms-figures": "FIG",
    "ms-consistency": "CON",
    "ms-peer-review": "REV",
    "ms-tool": "TOOL",
    "ms-open": "OPEN",
    "ms-ingest": "EXT",
}

REC_ID_RE = re.compile(rf"\b(?:{'|'.join(sorted(SKILL_PREFIX_MAP.values()))})-\d{{2,4}}\b")

REQUIRED_FM_KEYS = [
    "skill",
    "generated_at",
    "manuscript_files",
    "manuscript_sha256",
    "target_venue",
    "self_review_status",
    "recommendation_count",
]

REQUIRED_CARD_FIELDS = [
    "Priority",
    "Category",
    "Target",
    "Status",
    "Depends On",
    "Potential Conflicts",
    "Evidence & Rationale",
    "Action",
    "Self-Review Check",
]
OPTIONAL_CARD_FIELDS = ("Source",)
CANONICAL_CARD_FIELD_SET = set(REQUIRED_CARD_FIELDS) | set(OPTIONAL_CARD_FIELDS)

VALID_PRIORITIES = {"HIGH", "MEDIUM", "LOW"}
VALID_STATUSES = {"proposed", "approved", "rejected"}
VALID_SELF_REVIEW = {"PASSED", "PASSED_WITH_CAVEATS"}
SHA256_HEX_RE = re.compile(r"^[0-9a-fA-F]{64}$")

CARD_HEADING_RE = re.compile(r"^###\s+\[([A-Z]{2,6}-\d{2,4})\]\s+(.+?)\s*$")
CARD_FIELD_RE = re.compile(r"^-\s+\*\*([^*:]+):\*\*\s*(.*)$")

SKIP_NAMES = frozenset({"SYNTHESIS_PLAN.md", "EXPERIMENT_LOG.md", "IMPLEMENTATION_LOG.md", "DEFERRED_BACKLOG.md"})
SKIP_SUBDIRS = frozenset({"deep", "history", "backups", "skill_feedback"})
GENERIC_TARGETS = frozenset({"", "whole manuscript", "general", "none"})


def _load_run_meta(rdir: Path) -> dict[str, Any] | None:
    meta_path = rdir / "run_meta.json"
    if not meta_path.is_file():
        return None
    try:
        loaded = json.loads(read_text_utf8(meta_path))
        return loaded if isinstance(loaded, dict) else None
    except Exception:
        return None


def _first_line(fields: dict[str, str], key: str, default: str = "") -> str:
    raw = fields.get(key)
    if not raw:
        return default
    parts = [p.strip() for p in raw.splitlines() if p.strip()]
    return parts[0] if parts else default


# ---------------------------------------------------------------------------
# Hash helper subcommand
# ---------------------------------------------------------------------------

def cmd_hash(args: argparse.Namespace) -> int:
    files_list: list[str] = []
    sha_map: dict[str, str] = {}
    missing: list[str] = []
    try:
        base = resolve_path(args.base_dir, "--base-dir") if args.base_dir is not None else None
        resolved: list[Path] = []
        seen_hash_paths: set[Path] = set()
        for f in args.files:
            rp = resolve_path(f, "file path")
            if rp not in seen_hash_paths:
                seen_hash_paths.add(rp)
                resolved.append(rp)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    basename_counts = collections.Counter(p.name for p in resolved)
    parent_counts = collections.Counter(f"{p.parent.name}/{p.name}" for p in resolved)

    for p in resolved:
        if not p.is_file():
            missing.append(str(p))
            continue
        if base is not None:
            try:
                key = str(p.relative_to(base)).replace("\\", "/")
            except ValueError:
                key = p.name if basename_counts[p.name] == 1 else str(p).replace("\\", "/")
        elif basename_counts[p.name] > 1:
            p_key = f"{p.parent.name}/{p.name}"
            key = p_key if parent_counts[p_key] == 1 else str(p).replace("\\", "/")
        else:
            key = p.name
        files_list.append(key)
        sha_map[key] = sha256_file(p)

    if missing:
        print(f"ERROR: File(s) not found: {missing}", file=sys.stderr)
        return 1

    use_external = bool(getattr(args, "external", False))
    files_key = "external_sources" if use_external else "manuscript_files"
    sha_key = "external_sha256" if use_external else "manuscript_sha256"
    data = {files_key: files_list, sha_key: sha_map}
    yaml_lines = (
        [f"{files_key}:"]
        + [f"  - {json.dumps(f)}" for f in files_list]
        + [f"{sha_key}:"]
        + [f"  {json.dumps(k)}: {json.dumps(v)}" for k, v in sha_map.items()]
    )
    emit(data, args.json, yaml_lines)
    return 0


# ---------------------------------------------------------------------------
# Report parsing, validation & inventory
# ---------------------------------------------------------------------------

def parse_report(path: Path) -> dict[str, Any]:
    text = read_text_utf8(path)
    fm, body, body_start_line = parse_frontmatter(text)
    errors: list[str] = []
    warnings: list[str] = []

    if fm is None:
        errors.append("Missing YAML frontmatter delimited by '---'.")
        fm = {}
    else:
        for k in REQUIRED_FM_KEYS:
            if k not in fm or fm[k] is None:
                errors.append(f"Missing required frontmatter key: '{k}'.")
        skill = fm.get("skill")
        if skill is not None and (not isinstance(skill, str) or skill not in SKILL_PREFIX_MAP):
            errors.append(
                f"Unknown specialist skill '{skill}' (expected one of {sorted(SKILL_PREFIX_MAP)})."
            )
        srs = fm.get("self_review_status")
        if srs is not None and (not isinstance(srs, str) or srs not in VALID_SELF_REVIEW):
            errors.append(
                f"Invalid self_review_status '{srs}' (expected one of {sorted(VALID_SELF_REVIEW)})."
            )
        if "manuscript_files" in fm:
            if (
                not isinstance(fm["manuscript_files"], list)
                or len(fm["manuscript_files"]) == 0
                or not all(isinstance(x, str) and x.strip() for x in fm["manuscript_files"])
            ):
                errors.append("Frontmatter 'manuscript_files' must be a non-empty YAML list of non-empty strings.")
        if "manuscript_sha256" in fm:
            if not isinstance(fm["manuscript_sha256"], dict) or len(fm["manuscript_sha256"]) == 0:
                errors.append("Frontmatter 'manuscript_sha256' must be a non-empty YAML mapping of file -> sha256.")
            else:
                for fk, hv in fm["manuscript_sha256"].items():
                    if not isinstance(hv, str) or not SHA256_HEX_RE.match(hv):
                        errors.append(f"Invalid SHA-256 hash for '{fk}' in manuscript_sha256: '{hv}'.")
        if (
            isinstance(fm.get("manuscript_files"), list)
            and fm["manuscript_files"]
            and isinstance(fm.get("manuscript_sha256"), dict)
            and fm["manuscript_sha256"]
        ):
            sha_norm = {str(k).replace("\\", "/") for k in fm["manuscript_sha256"]}
            sha_bases = {Path(k).name for k in sha_norm}
            for mf in fm["manuscript_files"]:
                mf_norm = str(mf).replace("\\", "/")
                matched = mf_norm in sha_norm or ("/" not in mf_norm and Path(mf_norm).name in sha_bases)
                if not matched:
                    errors.append(
                        f"Frontmatter 'manuscript_files' entry '{mf}' has no corresponding hash in 'manuscript_sha256'."
                    )
        if skill == "ms-ingest":
            ext_sources = fm.get("external_sources")
            ext_sha = fm.get("external_sha256")
            if not isinstance(ext_sources, list) or len(ext_sources) == 0 or not all(
                isinstance(x, str) and x.strip() for x in ext_sources
            ):
                errors.append("Frontmatter 'external_sources' must be a non-empty YAML list of file paths for ms-ingest.")
            if not isinstance(ext_sha, dict) or len(ext_sha) == 0:
                errors.append("Frontmatter 'external_sha256' must be a non-empty YAML mapping of file -> sha256 for ms-ingest.")
            else:
                for ek, ehv in ext_sha.items():
                    if not isinstance(ehv, str) or not SHA256_HEX_RE.match(ehv):
                        errors.append(f"Invalid SHA-256 hash for '{ek}' in external_sha256: '{ehv}'.")
            if (
                isinstance(ext_sources, list)
                and ext_sources
                and all(isinstance(x, str) and x.strip() for x in ext_sources)
                and isinstance(ext_sha, dict)
                and ext_sha
            ):
                ext_norm = {str(k).replace("\\", "/") for k in ext_sha}
                ext_bases = {Path(k).name for k in ext_norm}
                for ef in ext_sources:
                    ef_norm = ef.replace("\\", "/")
                    matched = ef_norm in ext_norm or ("/" not in ef_norm and Path(ef_norm).name in ext_bases)
                    if not matched:
                        errors.append(
                            f"Frontmatter 'external_sources' entry '{ef}' has no corresponding hash in 'external_sha256'."
                        )

    expected_prefix = SKILL_PREFIX_MAP.get(str(fm.get("skill", "")))
    scanned, unc_f, unc_m = scan_markdown(body)
    errors.extend(check_unclosed_blocks(scanned, unc_f, unc_m, path.name))

    cards: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    has_audit_log = False
    audit_log_lines: list[str] = []
    in_audit_log = False
    in_placeholder = False
    current_card: dict[str, Any] | None = None
    current_field: str | None = None

    for ln in scanned:
        abs_lineno = body_start_line + ln.lineno - 1

        if ln.in_fence:
            if current_card is not None and current_field is not None:
                current_card["fields"][current_field] = (
                    current_card["fields"][current_field] + "\n" + ln.text
                ).strip()
            continue

        if ln.in_comment:
            continue

        line = ln.clean_text
        stripped = line.strip()

        code_masked, _ = mask_spans(line, mask_links=False, mask_urls=False, mask_code=True, mask_math=False)

        if in_placeholder and current_card is not None and current_field is not None:
            current_card["fields"][current_field] = (
                current_card["fields"][current_field] + "\n" + line
            ).strip()
            if PLACEHOLDER_CLOSE_RE.search(code_masked):
                in_placeholder = False
            continue

        if re.match(r"^##\s+Self-Review Audit Log\b", line):
            has_audit_log = True
            in_audit_log = True
            current_card = None
            current_field = None
            continue

        if line.startswith("## ") and not line.startswith("### "):
            in_audit_log = False
            current_card = None
            current_field = None
            continue

        if in_audit_log and stripped:
            audit_log_lines.append(stripped)

        m_card = CARD_HEADING_RE.match(line)
        if m_card:
            in_audit_log = False
            rec_id, title = m_card.group(1), m_card.group(2)
            if rec_id in seen_ids:
                errors.append(f"Duplicate recommendation ID '{rec_id}'.")
            seen_ids.add(rec_id)
            if expected_prefix and not rec_id.startswith(expected_prefix + "-"):
                errors.append(
                    f"[{rec_id}] Prefix does not match skill '{fm.get('skill')}' (expected '{expected_prefix}-NN')."
                )
            current_card = {"id": rec_id, "title": title, "line": abs_lineno, "fields": {}}
            cards.append(current_card)
            current_field = None
            continue

        if line.startswith("### "):
            current_card = None
            current_field = None
            continue

        if current_card is not None:
            m_field = CARD_FIELD_RE.match(line)
            if m_field and m_field.group(1).strip() in CANONICAL_CARD_FIELD_SET:
                fname = m_field.group(1).strip()
                fval = m_field.group(2).strip()
                current_card["fields"][fname] = fval
                current_field = fname
                # Only open multi-line placeholder block if an unbackticked HTML placeholder tag opens on this field
                fval_masked, _ = mask_spans(fval, mask_links=False, mask_urls=False, mask_code=True, mask_math=False)
                if PLACEHOLDER_OPEN_RE.search(fval_masked) and not PLACEHOLDER_CLOSE_RE.search(fval_masked):
                    in_placeholder = True
            elif current_field and stripped:
                current_card["fields"][current_field] = (
                    current_card["fields"][current_field] + "\n" + stripped
                ).strip()
                if PLACEHOLDER_OPEN_RE.search(code_masked) and not PLACEHOLDER_CLOSE_RE.search(code_masked):
                    in_placeholder = True

    if in_placeholder:
        errors.append("Unclosed FIGURE-PLACEHOLDER block in report.")
    if not has_audit_log:
        errors.append("Missing mandatory '## Self-Review Audit Log' section.")
    elif not audit_log_lines:
        errors.append("'## Self-Review Audit Log' section is empty.")

    card_req_fields = list(REQUIRED_CARD_FIELDS) + (["Source"] if fm.get("skill") == "ms-ingest" else [])
    for card in cards:
        cid = card["id"]
        fields = card["fields"]
        for req in card_req_fields:
            if req not in fields or not fields[req].strip():
                errors.append(f"[{cid}] Missing or empty required field: '{req}'.")
        if "Priority" in fields and fields["Priority"].strip():
            prio = _first_line(fields, "Priority").strip("` ").upper()
            if prio not in VALID_PRIORITIES:
                errors.append(f"[{cid}] Invalid Priority '{prio}' (expected HIGH|MEDIUM|LOW).")
        if "Status" in fields and fields["Status"].strip():
            status = _first_line(fields, "Status").strip("` ").lower()
            if status not in VALID_STATUSES:
                errors.append(f"[{cid}] Invalid Status '{status}' (expected proposed|approved|rejected).")

    declared_count = fm.get("recommendation_count")
    if "recommendation_count" in fm and fm["recommendation_count"] is not None:
        if type(declared_count) is not int:
            errors.append(
                f"Frontmatter recommendation_count must be an integer (got {type(declared_count).__name__}: {declared_count!r})."
            )
        elif declared_count != len(cards):
            errors.append(
                f"Frontmatter recommendation_count ({declared_count}) != parsed card count ({len(cards)})."
            )

    return {
        "file": str(path),
        "frontmatter": fm,
        "cards": cards,
        "has_self_review_audit_log": has_audit_log,
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
    }


def _normalize_target_key(target: str) -> str:
    t_raw = re.sub(r"\s+", " ", target.strip().strip("`"))
    left_raw, scope_raw = ([p.strip() for p in t_raw.split("::", 1)] if "::" in t_raw else ("", t_raw))
    left, scope = left_raw.lower(), scope_raw.lower()

    _p = r"(?:[a-z](?:\s*[–-]\s*[a-z])?)?"
    _sp = r"(?:supplementary|supplemental|supporting)"
    ed_patterns = [
        (rf"\b(?:(?i:extended data)|ED)\s+(?i:fig(?:ure)?\.?\s*(\d+){_p})\b", "extended data fig"),
        (r"\b(?:(?i:extended data)|ED)\s+(?i:table\s*(\d+))\b", "extended data table"),
    ]
    for pat, prefix in ed_patterns:
        m = re.search(pat, scope_raw)
        if m:
            return f"{prefix} {m.group(1)}"

    patterns = [
        (rf"\b(?:{_sp} fig(?:ure)?\.?\s*s?(\d+)|fig(?:ure)?\.?\s*s(\d+)|s(\d+)\s+fig){_p}\b", "supplementary fig"),
        (rf"\bfig(?:ure)?\.?\s*(\d+){_p}\b", "fig"),
        (rf"\b(?:{_sp} table\s*s?(\d+)|table\s*s(\d+)|s(\d+)\s+table)\b", "supplementary table"),
        (r"\btable\s*(\d+)\b", "table"),
        (rf"\b(?:{_sp} note\s*s?(\d+)|note\s*s(\d+)|s(\d+)\s+text)\b", "supplementary note"),
    ]
    for pat, prefix in patterns:
        m = re.search(pat, scope)
        if m:
            num = next(g for g in m.groups() if g is not None)
            return f"{prefix} {num}"

    if left and scope in {"methods", "references", "introduction", "abstract", "overview", "summary"}:
        return f"{Path(left).name} :: {scope}"
    return scope


_CUT_CAT_RE = re.compile(r"(?:^|[^a-z0-9])(?:cut|cuts|remove|removed|prune|pruned|pruning|bloat)(?:$|[^a-z0-9])")
_EXT_SCR_CAT_RE = re.compile(
    r"(?:compute_verification|tool_fix|scrutin|(?:^|[^a-z0-9])(?:bug|bugs|debug|debugging)(?:$|[^a-z0-9]))"
)


def _opposing_categories(cat_a: str, cat_b: str, id_a: str, id_b: str) -> str | None:
    pref_a, pref_b = id_a.split("-")[0], id_b.split("-")[0]
    ca, cb = cat_a.strip("` ").lower(), cat_b.strip("` ").lower()
    is_adj_a, is_adj_b = ca == "adjacent_insight", cb == "adjacent_insight"
    is_scr_a = (pref_a in {"SCR", "TOOL"} and not is_adj_a) or (
        pref_a == "EXT" and not is_adj_a and bool(_EXT_SCR_CAT_RE.search(ca))
    )
    is_scr_b = (pref_b in {"SCR", "TOOL"} and not is_adj_b) or (
        pref_b == "EXT" and not is_adj_b and bool(_EXT_SCR_CAT_RE.search(cb))
    )
    # Upward moves should not be classified as cuts by their CUT prefix.
    upward = {"supplement_to_main", "archive_to_main", "archive_to_supplement"}
    if pref_a == "CUT" and ca in upward:
        pref_a = "RES"
    if pref_b == "CUT" and cb in upward:
        pref_b = "RES"
    is_cut_a = not is_scr_a and ((pref_a == "CUT" and not is_adj_a) or bool(_CUT_CAT_RE.search(ca)))
    is_cut_b = not is_scr_b and ((pref_b == "CUT" and not is_adj_b) or bool(_CUT_CAT_RE.search(cb)))
    if (is_scr_a and is_cut_b) or (is_scr_b and is_cut_a):
        return "scrutinize_vs_cut"
    keep_prefixes = {"EXP", "RES", "LIT", "STR", "FIG", "REV", "CON", "OPEN", "EXT"}
    is_keep_a = (pref_a in keep_prefixes or is_adj_a) and not is_cut_a
    is_keep_b = (pref_b in keep_prefixes or is_adj_b) and not is_cut_b
    if (is_cut_a and is_keep_b) or (is_cut_b and is_keep_a):
        return "cut_vs_keep_or_expand"
    if pref_a != pref_b and {pref_a, pref_b} <= (keep_prefixes | {"SCR", "TOOL", "CUT"}):
        return "multi_skill_same_target"
    return None


def cmd_validate(args: argparse.Namespace) -> int:
    try:
        path = resolve_path(args.report, "report path")
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if not path.is_file():
        print(f"ERROR: Report file not found: {path}", file=sys.stderr)
        return 1
    res = parse_report(path)
    lines = [
        f"Report: {path.name}",
        f"Status: {'VALID' if res['valid'] else 'INVALID'}",
        f"Skill:  {res['frontmatter'].get('skill', '<missing>')}",
        f"Cards:  {len(res['cards'])}",
    ]
    if res["errors"]:
        lines.append("Errors:")
        lines.extend(f"  - {e}" for e in res["errors"])
    emit(res, args.json, lines)
    return 0 if res["valid"] else 1


def _escape_gfm_pipes(val: str) -> str:
    return re.sub(r"(?<!\\)((?:\\\\)*)\|", r"\1\\|", val).replace("\n", " ")


def _md_code_cell(val: str) -> str:
    s = _escape_gfm_pipes(val.strip())
    if not s:
        return "—"
    ticks = max((len(m.group(0)) for m in re.finditer(r"`+", s)), default=0) + 1
    fence = "`" * ticks
    pad = " " if s.startswith("`") or s.endswith("`") else ""
    return f"{fence}{pad}{s}{pad}{fence}"


def cmd_inventory(args: argparse.Namespace) -> int:
    if str(args.reports_dir).strip() == "":
        print("ERROR: --reports-dir cannot be empty.", file=sys.stderr)
        return 1
    raw_rdir = Path(os.path.abspath(args.reports_dir))
    try:
        _validate_reports_dir(raw_rdir)
        rdir = raw_rdir.resolve()
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    ms_resolved: list[Path] = []
    seen_ms: set[Path] = set()
    for mp in (args.manuscript or []):
        try:
            p = resolve_path(mp, "--manuscript")
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        if not p.is_file():
            print(f"ERROR: Manuscript file not found: {p}", file=sys.stderr)
            return 1
        if p not in seen_ms:
            seen_ms.add(p)
            ms_resolved.append(p)

    if not rdir.is_dir():
        data = {
            "reports_dir": str(rdir),
            "run_meta": None,
            "discovered_run_dirs": [],
            "active_run_dirs": [],
            "report_count": 0,
            "invalid_report_count": 0,
            "invalid_reports": [],
            "reports": [],
            "totals": {"proposed": 0, "approved": 0, "rejected": 0},
            "active_priorities": {"HIGH": 0, "MEDIUM": 0, "LOW": 0},
            "stale_reports": [],
            "conflicts": [],
            "dependencies": [],
            "dangling_dependencies": [],
            "dependency_cycle": [],
            "polish_only_eligible": True,
        }
        emit(data, args.json, [f"No reports directory found at {rdir} (0 reports -> polish-only eligible)."])
        return 0

    report_paths = sorted(p for p in rdir.glob("*.md") if p.name not in SKIP_NAMES and p.is_file())

    live_hashes_exact: dict[str, str] = {}
    live_hashes_basename: dict[str, str] = {}
    ms_basename_counts = collections.Counter(p.name for p in ms_resolved)
    ms_suffix_counts: collections.Counter[str] = collections.Counter()
    ms_suffixes: dict[Path, list[str]] = {}
    for p in ms_resolved:
        parts = p.parts
        sufs = ["/".join(parts[k:]) for k in range(1, len(parts) - 1)]
        ms_suffixes[p] = sufs
        ms_suffix_counts.update(sufs)
    for p in ms_resolved:
        h = sha256_file(p).lower()
        live_hashes_exact[str(p)] = h
        live_hashes_exact[str(p).replace("\\", "/")] = h
        for suf in ms_suffixes[p]:
            if ms_suffix_counts[suf] == 1:
                live_hashes_exact[suf] = h
        if ms_basename_counts[p.name] == 1:
            live_hashes_basename[p.name] = h

    reports_summary: list[dict[str, Any]] = []
    all_active_cards: list[dict[str, Any]] = []
    stale_reports: list[dict[str, Any]] = []
    invalid_reports: list[str] = []
    totals = {"proposed": 0, "approved": 0, "rejected": 0}
    priorities = {"HIGH": 0, "MEDIUM": 0, "LOW": 0}

    for rp in report_paths:
        parsed = parse_report(rp)
        fm = parsed["frontmatter"]
        if not parsed["valid"]:
            invalid_reports.append(rp.name)

        sha_map = fm.get("manuscript_sha256") if isinstance(fm.get("manuscript_sha256"), dict) else {}
        drifted_files: list[str] = []
        for fname, recorded_sha in sha_map.items():
            if not isinstance(recorded_sha, str) or not SHA256_HEX_RE.match(recorded_sha):
                drifted_files.append(f"{fname} (invalid recorded hash)")
                continue
            norm_fn = fname.replace("\\", "/")
            current_sha = live_hashes_exact.get(fname) or live_hashes_exact.get(norm_fn)
            if current_sha is None and "/" not in norm_fn:
                current_sha = live_hashes_basename.get(Path(norm_fn).name)
            if current_sha is None:
                for base_cand in (rdir.parent, rdir.parent.parent, rdir.parent.parent.parent, Path.cwd()):
                    try:
                        cand = (base_cand / norm_fn).resolve()
                    except (OSError, RuntimeError):
                        continue
                    if cand.is_file():
                        current_sha = sha256_file(cand).lower()
                        break
            if current_sha is None:
                drifted_files.append(f"{fname} (file not found)")
            elif current_sha != recorded_sha.lower():
                drifted_files.append(fname)
        if drifted_files:
            stale_reports.append({"report": rp.name, "changed_files": drifted_files})

        card_items = []
        for c in parsed["cards"]:
            flds = c["fields"]
            st = _first_line(flds, "Status", "proposed").strip("` ").lower()
            pr = _first_line(flds, "Priority", "MEDIUM").strip("` ").upper()
            cat = _first_line(flds, "Category", "").strip("` ")
            tgt = _first_line(flds, "Target", "").strip("` ")
            if st in totals:
                totals[st] += 1
            if pr in priorities and st != "rejected":
                priorities[pr] += 1
            item = {
                "report": rp.name,
                "skill": fm.get("skill", ""),
                "id": c["id"],
                "line": c["line"],
                "title": c["title"],
                "priority": pr,
                "category": cat,
                "target": tgt,
                "target_key": _normalize_target_key(tgt),
                "status": st,
                "depends_on": (flds.get("Depends On") or "none").strip("` \n"),
                "declared_conflicts": (flds.get("Potential Conflicts") or "none").strip("` \n"),
            }
            if "Source" in flds:
                item["source"] = flds["Source"].strip("` \n")
            card_items.append(item)
            if st != "rejected":
                all_active_cards.append(item)

        reports_summary.append({
            "file": rp.name,
            "skill": fm.get("skill", "<unknown>"),
            "valid": parsed["valid"],
            "errors": parsed["errors"],
            "self_review_status": fm.get("self_review_status", "<missing>"),
            "card_count": len(card_items),
            "cards": card_items,
            "stale": len(drifted_files) > 0,
        })

    conflicts: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()
    by_target: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for item in all_active_cards:
        if item["target_key"] not in GENERIC_TARGETS:
            by_target[item["target_key"]].append(item)

    for tkey, items in by_target.items():
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                a, b = items[i], items[j]
                pair = tuple(sorted((a["id"], b["id"])))
                if pair in seen_pairs:
                    continue
                ctype = _opposing_categories(a["category"], b["category"], a["id"], b["id"])
                if ctype:
                    seen_pairs.add(pair)
                    conflicts.append({
                        "type": ctype,
                        "target_key": tkey,
                        "ids": [a["id"], b["id"]],
                        "summary": f"{a['id']} ({a['category']}) vs {b['id']} ({b['category']}) on '{tkey}'",
                    })

    id_set = {x["id"] for x in all_active_cards}
    dependencies: list[dict[str, Any]] = []
    dangling_dependencies: list[dict[str, Any]] = []
    seen_deps: set[tuple[str, str]] = set()
    for item in all_active_cards:
        dep = item["depends_on"]
        if dep and dep.lower() != "none":
            for dep_id in REC_ID_RE.findall(dep):
                if (item["id"], dep_id) in seen_deps:
                    continue
                seen_deps.add((item["id"], dep_id))
                if dep_id in id_set:
                    dependencies.append({"from": item["id"], "depends_on": dep_id})
                else:
                    dangling_dependencies.append({"from": item["id"], "missing_id": dep_id})
        dc = item["declared_conflicts"]
        if dc and dc.lower() != "none":
            for ref_id in REC_ID_RE.findall(dc):
                if ref_id in id_set and ref_id != item["id"]:
                    pair = tuple(sorted((item["id"], ref_id)))
                    if pair not in seen_pairs:
                        seen_pairs.add(pair)
                        conflicts.append({
                            "type": "declared_conflict",
                            "target_key": item["target_key"],
                            "ids": list(pair),
                            "summary": f"{item['id']} declares conflict with {ref_id}",
                        })

    graph = {key: [] for key in sorted(id_set)}
    for edge in dependencies:
        graph[edge["from"]].append(edge["depends_on"])
    cycle = dependency_cycle(graph)
    run_meta = _load_run_meta(rdir)

    discovered_run_dirs: list[str] = []
    active_run_dirs: list[str] = []
    if len(reports_summary) == 0:
        for child in sorted(rdir.iterdir()):
            if child.is_dir() and child.name not in SKIP_SUBDIRS:
                has_meta = (child / "run_meta.json").is_file()
                has_md = any(p.is_file() and p.name not in SKIP_NAMES for p in child.glob("*.md"))
                if has_meta or has_md:
                    discovered_run_dirs.append(child.name)
                if has_md or ((child/"deep"/"plan.json").is_file() and not (child/"deep"/"final.json").exists()):
                    active_run_dirs.append(child.name)

    pending_review = (rdir/"deep"/"plan.json").is_file() and not (rdir/"deep"/"final.json").exists()
    data = {
        "reports_dir": str(rdir),
        "pending_review": pending_review,
        "run_meta": run_meta,
        "discovered_run_dirs": discovered_run_dirs,
        "active_run_dirs": active_run_dirs,
        "report_count": len(reports_summary),
        "invalid_report_count": len(invalid_reports),
        "invalid_reports": invalid_reports,
        "polish_only_eligible": len(reports_summary) == 0 and len(active_run_dirs) == 0 and not pending_review,
        "totals": totals,
        "active_priorities": priorities,
        "stale_reports": stale_reports,
        "conflicts": conflicts,
        "dependencies": dependencies,
        "dangling_dependencies": dangling_dependencies,
        "dependency_cycle": cycle,
        "reports": reports_summary,
    }

    run_label = ""
    if run_meta and run_meta.get("run_id"):
        run_label = f" [{run_meta['run_id']}]"

    lines = [
        f"Reports dir: {rdir}{run_label}",
        f"Reports found: {len(reports_summary)} (active cards: {totals['proposed']} proposed, {totals['approved']} approved, {totals['rejected']} rejected)",
    ]
    if len(reports_summary) == 0:
        if pending_review:
            lines.append("Unfinished deep review. Resume it before editing.")
        elif active_run_dirs:
            latest_run = rdir / active_run_dirs[-1]
            lines.append(
                f"Discovered {len(active_run_dirs)} active run subfolder(s) under {rdir}: {', '.join(active_run_dirs)}"
            )
            lines.append(f"Mode hint: Pass --reports-dir \"{latest_run}\" to inspect the latest active run (not polish-only).")
        elif discovered_run_dirs:
            lines.append(
                f"Discovered {len(discovered_run_dirs)} archived/empty run subfolder(s) under {rdir}: {', '.join(discovered_run_dirs)}"
            )
            lines.append("Mode hint: 0 active reports found -> eligible for zero-report /sciwrite + /humanizer polish mode.")
        else:
            lines.append("Mode hint: 0 reports found -> eligible for zero-report /sciwrite + /humanizer polish mode.")
    stale_map = {s["report"]: s["changed_files"] for s in stale_reports}
    for r in reports_summary:
        flag = f" [STALE: {', '.join(stale_map[r['file']])}]" if r["stale"] else ""
        vflag = "" if r["valid"] else f" [INVALID: {len(r['errors'])} errors]"
        lines.append(f"  - {r['file']} ({r['skill']}): {r['card_count']} cards, self-review={r['self_review_status']}{flag}{vflag}")
        if not r["valid"]:
            lines.extend(f"      * {err}" for err in r["errors"])
    if conflicts:
        lines.append(f"Detected conflicts ({len(conflicts)}):")
        lines.extend(f"  ! [{c['type']}] {c['summary']}" for c in conflicts)
    else:
        lines.append("Detected conflicts: 0")
    if dependencies:
        lines.append(f"Dependencies ({len(dependencies)}):")
        lines.extend(f"  -> {d['from']} depends on {d['depends_on']}" for d in dependencies)
    if cycle:
        lines.append("Circular dependency: " + " -> ".join(cycle))
    if dangling_dependencies:
        lines.append(f"Dangling Depends-On references ({len(dangling_dependencies)}):")
        lines.extend(f"  ? {d['from']} depends on missing/rejected {d['missing_id']}" for d in dangling_dependencies)

    if getattr(args, "triage_md", False) and not args.json:
        prio_rank = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
        conflict_map: dict[str, list[str]] = collections.defaultdict(list)
        for c in conflicts:
            a_id, b_id = c["ids"][0], c["ids"][1]
            conflict_map[a_id].append(f"{c['type']}({b_id})")
            conflict_map[b_id].append(f"{c['type']}({a_id})")
        dep_map: dict[str, list[str]] = collections.defaultdict(list)
        for d in dependencies:
            dep_map[d["from"]].append(d["depends_on"])
        for d in dangling_dependencies:
            dep_map[d["from"]].append(f"{d['missing_id']}?")

        md_lines = [
            f"# Manuscript Review Triage Table{run_label} ({len(all_active_cards)} active card(s) across {len(reports_summary)} report(s))",
            "",
            "| Rec-ID | Priority | Status | Source | Category | Target | Conflicts | Depends On | Title |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
        sorted_cards = sorted(
            all_active_cards,
            key=lambda x: (prio_rank.get(x["priority"], 9), x["report"], x["id"]),
        )
        for item in sorted_cards:
            c_str = _escape_gfm_pipes(", ".join(conflict_map.get(item["id"], [])) or "none")
            d_str = _escape_gfm_pipes(", ".join(dep_map.get(item["id"], [])) or "none")
            safe_prio = _escape_gfm_pipes(item["priority"])
            safe_title = _escape_gfm_pipes(item["title"])
            src_ref = f"{item['report']}:{item['line']}"
            md_lines.append(
                f"| {_md_code_cell(item['id'])} | {safe_prio} | {_md_code_cell(item['status'])} | "
                f"{_md_code_cell(src_ref)} | {_md_code_cell(item['category'])} | "
                f"{_md_code_cell(item['target_key'] or item['target'])} | {c_str} | {d_str} | {safe_title} |"
            )
        if len(reports_summary) == 0:
            if active_run_dirs:
                latest_run = rdir / active_run_dirs[-1]
                md_lines.append("")
                md_lines.append(
                    f"> **Active run subfolder(s) found under `{rdir.name}`:** {', '.join(f'`{d}`' for d in active_run_dirs)}. "
                    f'Pass `--reports-dir "{latest_run}"` to inspect the latest active run (not polish-only).'
                )
            elif discovered_run_dirs:
                md_lines.append("")
                md_lines.append(
                    f"> **Archived/empty run subfolder(s) found:** {', '.join(f'`{d}`' for d in discovered_run_dirs)} "
                    "(0 active reports -> eligible for polish-only mode)."
                )
        if cycle:
            md_lines.extend(["", "**Circular dependency** " + " -> ".join(cycle)])
        if totals["rejected"]:
            md_lines.append("")
            md_lines.append(f"**Rejected cards (excluded from active table):** {totals['rejected']}")
        if stale_reports:
            md_lines.append("")
            stale_entries = [f"{s['report']} ({', '.join(s['changed_files'])})" for s in stale_reports]
            md_lines.append(f"**Stale reports:** {', '.join(stale_entries)}")
        if invalid_reports:
            md_lines.append("")
            md_lines.append(f"**Invalid reports ({len(invalid_reports)}):**")
            for r in reports_summary:
                if not r["valid"]:
                    errs = "; ".join(r["errors"]) if r["errors"] else "schema error"
                    md_lines.append(f"- `{r['file']}`: {errs}")
        print("\n".join(md_lines))
    else:
        emit(data, args.json, lines)
    return 1 if (args.strict and (invalid_reports or pending_review or cycle)) else 0


# ---------------------------------------------------------------------------
# Snapshot, Restore & Round Archiving
# ---------------------------------------------------------------------------

def cmd_snapshot(args: argparse.Namespace) -> int:
    if not str(args.out).strip():
        print("ERROR: Snapshot --out cannot be empty.", file=sys.stderr)
        return 1
    raw_out = Path(args.out)
    if raw_out.is_symlink() and not raw_out.exists():
        print(f"ERROR: Snapshot --out is a broken symlink: {raw_out}", file=sys.stderr)
        return 1
    try:
        out_dir = raw_out.resolve()
    except (OSError, RuntimeError) as exc:
        print(f"ERROR: Invalid snapshot --out path '{args.out}': {exc}", file=sys.stderr)
        return 1
    if out_dir.exists() and not out_dir.is_dir():
        print(f"ERROR: Snapshot --out path exists and is not a directory: {out_dir}", file=sys.stderr)
        return 1
    manifest_path = out_dir / "manifest.json"
    has_manifest = False
    if manifest_path.exists() or manifest_path.is_symlink():
        if not manifest_path.is_file() or not is_valid_snapshot_manifest(manifest_path):
            print(
                f"ERROR: Snapshot --out '{out_dir}' contains a non-snapshot or corrupt manifest.json; "
                "refusing to overwrite.",
                file=sys.stderr,
            )
            return 1
        has_manifest = True
    if has_manifest and not args.overwrite:
        print(f"ERROR: Snapshot already exists at {out_dir}. Pass a fresh --out path or --overwrite.", file=sys.stderr)
        return 1
    if out_dir.exists() and not has_manifest and any(out_dir.iterdir()):
        print(
            f"ERROR: Snapshot --out '{out_dir}' is an existing non-empty directory without manifest.json; "
            "pass a dedicated snapshot directory.",
            file=sys.stderr,
        )
        return 1

    seen_paths: set[Path] = set()
    unique_paths: list[Path] = []
    for fstr in args.files:
        if not str(fstr).strip():
            print("ERROR: Snapshot --files cannot contain empty paths.", file=sys.stderr)
            return 1
        raw_p = Path(fstr)
        if raw_p.is_symlink() and not raw_p.exists():
            print(f"ERROR: Snapshot --files path is a broken symlink: {raw_p}", file=sys.stderr)
            return 1
        try:
            src = raw_p.resolve()
        except (OSError, RuntimeError) as exc:
            print(f"ERROR: Invalid snapshot --files path '{fstr}': {exc}", file=sys.stderr)
            return 1
        if src.is_dir():
            print(f"ERROR: Snapshot --files expects file paths, got directory: {src}", file=sys.stderr)
            return 1
        if src not in seen_paths:
            seen_paths.add(src)
            unique_paths.append(src)

    files_dir = out_dir / "files"
    stage_dir = out_dir / f".files.tmp.{os.getpid()}"
    out_existed = out_dir.exists()
    entries: list[dict[str, Any]] = []
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            os.chmod(out_dir, 0o700)
        if stage_dir.exists() or stage_dir.is_symlink():
            if stage_dir.is_dir() and not stage_dir.is_symlink():
                shutil.rmtree(stage_dir)
            else:
                stage_dir.unlink()
        stage_dir.mkdir(parents=False, exist_ok=False)
        if os.name != "nt":
            os.chmod(stage_dir, 0o700)
        for idx, src in enumerate(unique_paths):
            if src.is_file():
                orig_mode = src.stat().st_mode & 0o777
                bname = f"{idx:02d}_{src.name}"
                dst = stage_dir / bname
                shutil.copy2(src, dst)
                if os.name != "nt":
                    os.chmod(dst, 0o600)
                entries.append({
                    "original_path": str(src),
                    "basename": src.name,
                    "backup_rel": f"files/{bname}",
                    "existed": True,
                    "sha256": sha256_file(dst),
                    "size_bytes": dst.stat().st_size,
                    "orig_mode": orig_mode,
                })
            else:
                entries.append({
                    "original_path": str(src),
                    "basename": src.name,
                    "backup_rel": None,
                    "existed": False,
                    "sha256": None,
                    "size_bytes": 0,
                    "orig_mode": None,
                })
    except OSError as exc:
        shutil.rmtree(stage_dir, ignore_errors=True)
        if not out_existed:
            try:
                out_dir.rmdir()
            except OSError:
                pass
        print(f"ERROR: Snapshot failed for '{out_dir}': {exc}", file=sys.stderr)
        return 1

    manifest = {
        "created_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "backup_dir": str(out_dir),
        "files": entries,
    }
    manifest_path = out_dir / "manifest.json"
    old_files_dir: Path | None = None
    moved_new_files = False

    def _cleanup_path(target: Path) -> None:
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target, ignore_errors=True)
        else:
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass

    try:
        if files_dir.exists() or files_dir.is_symlink():
            old_files_dir = out_dir / f".files.old.{os.getpid()}"
            if old_files_dir.exists() or old_files_dir.is_symlink():
                _cleanup_path(old_files_dir)
            os.replace(files_dir, old_files_dir)
        os.replace(stage_dir, files_dir)
        moved_new_files = True
        write_text_atomic(manifest_path, json.dumps(manifest, indent=2) + "\n")
    except BaseException as exc:
        if old_files_dir is not None and (old_files_dir.exists() or old_files_dir.is_symlink()):
            if moved_new_files and (files_dir.exists() or files_dir.is_symlink()):
                _cleanup_path(files_dir)
            try:
                os.replace(old_files_dir, files_dir)
            except OSError:
                pass
        elif moved_new_files and (files_dir.exists() or files_dir.is_symlink()):
            _cleanup_path(files_dir)
        _cleanup_path(stage_dir)
        if not out_existed:
            try:
                out_dir.rmdir()
            except OSError:
                pass
        if not isinstance(exc, OSError):
            raise
        print(f"ERROR: Snapshot commit failed for '{out_dir}': {exc}", file=sys.stderr)
        return 1
    if os.name != "nt":
        try:
            os.chmod(manifest_path, 0o600)
        except OSError:
            pass
    if old_files_dir is not None and (old_files_dir.exists() or old_files_dir.is_symlink()):
        _cleanup_path(old_files_dir)

    cli_path = (Path(__file__).resolve().parent / "report_tools.py").resolve()
    restore_cmd = f'python3 "{cli_path}" restore --backup "{out_dir}"'
    manifest["restore_command"] = restore_cmd
    lines = [
        f"Snapshot created: {out_dir}",
        f"Backed up {sum(1 for e in entries if e['existed'])} existing file(s) ({len(entries)} tracked).",
        f"Rollback command: {restore_cmd}",
    ]
    emit(manifest, args.json, lines)
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    if not str(args.backup).strip():
        print("ERROR: Restore --backup cannot be empty.", file=sys.stderr)
        return 1
    raw_bk = Path(os.path.abspath(args.backup))
    try:
        bk_dir = raw_bk.resolve()
    except (OSError, RuntimeError) as exc:
        print(f"ERROR: Invalid restore --backup path '{args.backup}': {exc}", file=sys.stderr)
        return 1
    try:
        manifest = load_snapshot_manifest(bk_dir)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    extra_rdirs: list[Path] = []
    for bk_cand in (raw_bk, bk_dir):
        if bk_cand.parent.name == "backups":
            extra_rdirs.append(bk_cand.parent.parent)
    try:
        allowed, lock_lines = enforce_manuscript_write_lock(
            target_paths=[Path(e["original_path"]) for e in manifest["files"]],
            reports_dir=getattr(args, "reports_dir", None),
            global_config=getattr(args, "global_config", None),
            extra_reports_dirs=extra_rdirs,
            dry_run=bool(args.dry_run),
        )
    except Exception as exc:
        print(f"ERROR: Write-lock check failed: {exc}", file=sys.stderr)
        return 1
    if not allowed:
        for ll in lock_lines:
            print(ll, file=sys.stderr)
        return 1

    try:
        files_root = (bk_dir / "files").resolve()
    except (OSError, RuntimeError) as exc:
        print(f"ERROR: Invalid snapshot backup entry 'files': {exc}", file=sys.stderr)
        return 1
    resolved_bk_files: dict[int, Path] = {}
    for idx, entry in enumerate(manifest["files"]):
        if not entry["existed"]:
            continue
        orig = Path(entry["original_path"])
        for anc in orig.parents:
            if (anc.exists() or anc.is_symlink()) and not anc.is_dir():
                print(
                    f"ERROR: Restore parent path component is not a directory: {anc} (for target {orig})",
                    file=sys.stderr,
                )
                return 1
        if orig.is_dir():
            print(f"ERROR: Restore target is a directory (refusing to overwrite): {orig}", file=sys.stderr)
            return 1
        backup_path = bk_dir / entry["backup_rel"]
        try:
            # From Python 3.13, non-strict resolution silently stops at symlink loops.
            bk_file = backup_path.resolve(strict=True)
        except FileNotFoundError:
            print(f"ERROR: Backup file missing: {backup_path}", file=sys.stderr)
            return 1
        except (OSError, RuntimeError) as exc:
            print(f"ERROR: Invalid snapshot backup entry '{entry['backup_rel']}': {exc}", file=sys.stderr)
            return 1
        if not bk_file.is_relative_to(files_root):
            print(
                f"ERROR: Backup manifest entry escapes snapshot files directory: {entry['backup_rel']}",
                file=sys.stderr,
            )
            return 1
        if not bk_file.is_file():
            print(f"ERROR: Backup file missing: {bk_file}", file=sys.stderr)
            return 1
        actual = sha256_file(bk_file)
        if actual != entry["sha256"]:
            print(
                f"ERROR: Backup integrity mismatch for {bk_file} (expected {entry['sha256']}, got {actual}).",
                file=sys.stderr,
            )
            return 1
        resolved_bk_files[idx] = bk_file

    restored: list[str] = []
    removed: list[str] = []
    if args.dry_run:
        for entry in manifest["files"]:
            orig = Path(entry["original_path"])
            if entry["existed"]:
                restored.append(str(orig))
            elif orig.is_file():
                removed.append(str(orig))
    else:
        staged: list[tuple[Path, Path]] = []
        to_remove: list[Path] = []
        created_dirs: list[Path] = []
        try:
            for idx, entry in enumerate(manifest["files"]):
                orig = Path(entry["original_path"])
                if entry["existed"]:
                    bk_file = resolved_bk_files[idx]
                    if not orig.parent.exists():
                        cur = orig.parent
                        while not cur.exists() and cur != cur.parent:
                            created_dirs.append(cur)
                            cur = cur.parent
                        orig.parent.mkdir(parents=True, exist_ok=True)
                    tmp_restore = orig.with_name(f".{orig.name}.restore.{os.getpid()}")
                    staged.append((tmp_restore, orig))
                    shutil.copy2(bk_file, tmp_restore)
                    orig_mode = entry.get("orig_mode")
                    if os.name != "nt" and isinstance(orig_mode, int) and not isinstance(orig_mode, bool):
                        os.chmod(tmp_restore, orig_mode)
                elif orig.is_file():
                    to_remove.append(orig)
        except BaseException:
            for tmp_restore, _ in staged:
                try:
                    tmp_restore.unlink(missing_ok=True)
                except OSError:
                    pass
            for d in sorted(set(created_dirs), key=lambda p: len(p.parts), reverse=True):
                try:
                    d.rmdir()
                except OSError:
                    pass
            raise

        committed_idx: set[int] = set()
        try:
            for s_i, (tmp_restore, orig) in enumerate(staged):
                os.replace(tmp_restore, orig)
                committed_idx.add(s_i)
                restored.append(str(orig))
            for orig in to_remove:
                if orig.is_file():
                    orig.unlink()
                    removed.append(str(orig))
        except BaseException:
            for s_i, (tmp_restore, _) in enumerate(staged):
                if s_i not in committed_idx:
                    try:
                        tmp_restore.unlink(missing_ok=True)
                    except OSError:
                        pass
            for d in sorted(set(created_dirs), key=lambda p: len(p.parts), reverse=True):
                try:
                    d.rmdir()
                except OSError:
                    pass
            raise

    result = {
        "backup_dir": str(bk_dir),
        "dry_run": bool(args.dry_run),
        "restored": restored,
        "removed_newly_created": removed,
    }
    lines = [
        f"Restore {'(DRY RUN) ' if args.dry_run else ''}complete from {bk_dir}",
        f"Restored {len(restored)} file(s); removed {len(removed)} newly created file(s).",
    ] + [f"  - restored: {r}" for r in restored] + [f"  - removed:  {rm}" for rm in removed]
    emit(result, args.json, lines)
    return 0


def cmd_archive_round(args: argparse.Namespace) -> int:
    try:
        rdir = resolve_path(args.reports_dir, "--reports-dir")
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if not rdir.is_dir():
        print(f"ERROR: Reports directory not found: {rdir}", file=sys.stderr)
        return 1
    if (rdir/"deep"/"plan.json").is_file() and not (rdir/"deep"/"final.json").is_file():
        print("ERROR: Finish the review before archiving its reports.", file=sys.stderr)
        return 1
    # Comparison records live outside the active reports. A frozen review alone
    # cannot certify a revised draft. Preserve read-only and no-change archives.
    try:
        from ms_regression import verify_archive
        compared = verify_archive(rdir, (args.label or "").strip().casefold())
        if not compared and (rdir/"deep"/"plan.json").is_file() and (args.label or "").strip().casefold()=="converged":
            from ms_review import close, load_plan, location
            deep = location(str(rdir))
            plan = load_plan(deep, live=False)
            if plan["schema"] >= 3:
                verified = close(deep, load_plan(deep), check_only=True)
                if verified.get("coherent") is False:
                    raise ValueError("Editorial conflicts unresolved. Use --label reviewed.")
                if verified.get("direction")=="hold":
                    raise ValueError("Scientific direction unresolved. Use --label reviewed.")
                if verified["comprehension"]["verdict"] != "pass":
                    raise ValueError("Whole-manuscript comprehension did not pass. Use --label reviewed.")
    except (ValueError, KeyError, TypeError, IndexError, RuntimeError, AttributeError, OSError) as exc:
        print(f"ERROR: Cannot record convergence or archive the revision. {exc}", file=sys.stderr)
        return 1
    only_raw = getattr(args, "only", None) or []
    keep_raw = args.keep_file or []
    if only_raw and keep_raw:
        print("ERROR: Cannot combine --only and --keep-file.", file=sys.stderr)
        return 1
    if only_raw:
        available_md = {p.name: p for p in rdir.glob("*.md") if p.is_file()}
        only_names: list[str] = []
        for raw_item in only_raw:
            if not str(raw_item).strip():
                print("ERROR: --only cannot contain empty file names.", file=sys.stderr)
                return 1
            op = Path(raw_item)
            try:
                op_parent_resolved = op.parent.resolve() if op.parent != Path(".") else None
            except (OSError, RuntimeError) as exc:
                print(f"ERROR: Invalid --only path '{raw_item}': {exc}", file=sys.stderr)
                return 1
            if op_parent_resolved is not None and op_parent_resolved != rdir:
                print(f"ERROR: --only path '{raw_item}' is outside --reports-dir '{rdir}'.", file=sys.stderr)
                return 1
            if op.name not in available_md:
                print(f"ERROR: --only file '{raw_item}' not found among active *.md files in {rdir}.", file=sys.stderr)
                return 1
            if op.name not in only_names:
                only_names.append(op.name)
        only_set = set(only_names)
        to_move = sorted(available_md[n] for n in only_set)
        keep_set = set(available_md) - only_set
    else:
        keep_set = {Path(k).name for k in keep_raw}
        to_move = sorted(p for p in rdir.glob("*.md") if p.is_file() and p.name not in keep_set)
    if not to_move:
        data = {"reports_dir": str(rdir), "archive_dir": None, "moved_files": [], "kept_files": sorted(keep_set)}
        emit(data, args.json, [f"No report/log files to archive in {rdir}."])
        return 0

    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")
    suffix = f"_{re.sub(r'[^A-Za-z0-9_-]+', '_', args.label)}" if args.label else ""
    hist_root = rdir / "history"
    hist_root.mkdir(parents=True, exist_ok=True)
    base_name = f"round_{ts}{suffix}"
    dest = hist_root / base_name
    counter = 2
    while True:
        try:
            dest.mkdir(parents=False, exist_ok=False)
            break
        except FileExistsError:
            dest = hist_root / f"{base_name}_{counter}"
            counter += 1

    moved: list[str] = []
    for p in to_move:
        shutil.move(str(p), str(dest / p.name))
        moved.append(p.name)

    data = {"reports_dir": str(rdir), "archive_dir": str(dest), "moved_files": moved, "kept_files": sorted(keep_set)}
    lines = [f"Archived {len(moved)} report/log file(s) to {dest}"] + [f"  - {m}" for m in moved]
    if keep_set:
        lines.append(f"Kept active: {sorted(keep_set)}")
    emit(data, args.json, lines)
    return 0


# ---------------------------------------------------------------------------
# Write-Lock Configuration (global & per-manuscript read-only toggles)
# ---------------------------------------------------------------------------

DEFAULT_STUDIO_CONFIG: dict[str, bool] = {
    "allow_manuscript_edits": True,
    "allow_plugin_edits": True,
}


def _default_global_config() -> Path:
    return Path(__file__).resolve().parents[2] / "studio_config.json"


def _default_global_config_path() -> Path:
    if "MS_STUDIO_GLOBAL_CONFIG" in os.environ:
        env_override = os.environ["MS_STUDIO_GLOBAL_CONFIG"].strip()
        if not env_override:
            raise ValueError("MS_STUDIO_GLOBAL_CONFIG environment variable is set but empty.")
        return Path(os.path.abspath(env_override))
    return _default_global_config()


def _load_config_file(path: Path | None) -> dict[str, bool]:
    if path is None:
        return {}
    if path.is_symlink() and not path.exists():
        raise ValueError(f"Broken symlink at config path: {path}")
    if path.exists() and not path.is_file():
        raise ValueError(f"Config path is not a regular file: {path}")
    if not path.exists():
        return {}
    raw = json.loads(read_text_utf8(path))
    if not isinstance(raw, dict):
        raise ValueError(f"Config file must be a JSON object: {path}")
    unknown = sorted(set(raw) - set(DEFAULT_STUDIO_CONFIG))
    if unknown:
        raise ValueError(
            f"Unknown config key(s) in {path}: {unknown} (allowed: {sorted(DEFAULT_STUDIO_CONFIG)})."
        )
    out: dict[str, bool] = {}
    for k in DEFAULT_STUDIO_CONFIG:
        if k in raw:
            if not isinstance(raw[k], bool):
                raise ValueError(f"Config key '{k}' in {path} must be a boolean (true/false).")
            out[k] = raw[k]
    return out


def _validate_reports_dir(
    reports_dir: Path | None, *, require_parent: bool = False, flag: str = "--reports-dir"
) -> None:
    if reports_dir is None:
        return
    if reports_dir.is_symlink() and not reports_dir.exists():
        raise ValueError(f"Broken symlink at {flag}: {reports_dir}")
    if reports_dir.exists() and not reports_dir.is_dir():
        raise ValueError(f"{flag} is not a directory: {reports_dir}")
    if require_parent and not reports_dir.exists() and not reports_dir.parent.is_dir():
        raise ValueError(f"Parent directory of {flag} does not exist: {reports_dir.parent}")


def _slugify_run_part(raw: str, fallback: str, max_len: int = 40) -> str:
    s = re.sub(r"[^a-z0-9._-]+", "-", raw.strip().lower())
    s = re.sub(r"-{2,}", "-", s).strip(".-_")
    return s[:max_len].strip(".-_") or fallback


def _detect_agent_and_model(agent_arg: str | None, model_arg: str | None) -> tuple[str, str]:
    clean_agent = (agent_arg or "").strip()
    clean_model = (model_arg or "").strip()
    agent = clean_agent or (os.environ.get("MS_STUDIO_AGENT") or "").strip()
    if not agent:
        if any(os.environ.get(k) for k in ("CLAUDECODE", "CLAUDE_CODE", "CLAUDE_CODE_ENTRYPOINT")):
            agent = "claude"
        elif any(os.environ.get(k) for k in ("CODEX_CI", "CODEX_SANDBOX", "CODEX_THREAD_ID", "OPENAI_CODEX")):
            agent = "codex"
        elif any(os.environ.get(k) for k in ("ANTIGRAVITY_AGENT", "GEMINI_CLI")):
            agent = "antigravity"
        else:
            agent = "agent"
    agent_slug = _slugify_run_part(agent, "agent", 24)

    vendor_model_envs: dict[str, tuple[str, ...]] = {
        "claude": ("ANTHROPIC_MODEL", "CLAUDE_MODEL"),
        "codex": ("CODEX_MODEL", "OPENAI_MODEL"),
        "antigravity": ("GEMINI_MODEL",),
    }
    model = clean_model or (os.environ.get("MS_STUDIO_MODEL") or "").strip()
    if not model:
        env_keys = vendor_model_envs.get(
            agent_slug,
            ("ANTHROPIC_MODEL", "CLAUDE_MODEL", "CODEX_MODEL", "OPENAI_MODEL", "GEMINI_MODEL"),
        )
        for k in env_keys:
            val = (os.environ.get(k) or "").strip()
            if val:
                model = val
                break
    return agent_slug, _slugify_run_part(model or "unknown", "unknown", 40)


def cmd_init_run(args: argparse.Namespace) -> int:
    if str(args.reports_root).strip() == "":
        print("ERROR: --reports-root cannot be empty.", file=sys.stderr)
        return 1
    raw_root = Path(os.path.abspath(args.reports_root))
    try:
        _validate_reports_dir(raw_root, require_parent=True, flag="--reports-root")
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    agent, model = _detect_agent_and_model(args.agent, args.model)
    ts_utc = datetime.datetime.now(datetime.timezone.utc)
    stamp = ts_utc.strftime("%Y-%m-%d_%H%M%S")
    label_slug = _slugify_run_part(args.label, "", 24) if args.label else ""

    parts = [stamp, agent]
    if model and model != agent:
        parts.append(model)
    if label_slug:
        parts.append(label_slug)
    base_id = "_".join(parts)

    raw_root.mkdir(parents=True, exist_ok=True)
    run_id = base_id
    run_dir = raw_root / run_id
    counter = 2
    while True:
        try:
            run_dir.mkdir(parents=False, exist_ok=False)
            break
        except FileExistsError:
            run_id = f"{base_id}_{counter}"
            run_dir = raw_root / run_id
            counter += 1

    meta = {
        "run_id": run_id,
        "started_at": ts_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "agent": agent,
        "model": model,
        "label": label_slug or None,
        "reports_root": str(raw_root.resolve()),
        "run_dir": str(run_dir.resolve()),
    }
    write_text_atomic(run_dir / "run_meta.json", json.dumps(meta, indent=2) + "\n")

    lines = [
        f"Run initialized: {run_dir.resolve()}",
        f"Run ID: {run_id}",
        "Frontmatter provenance block:",
        f"agent: {json.dumps(agent)}",
        f"model: {json.dumps(model)}",
        f"run_id: {json.dumps(run_id)}",
    ]
    emit(meta, args.json, lines)
    return 0


def _effective_config(global_path: Path, reports_dir: Path | None) -> dict[str, Any]:
    g_ov = _load_config_file(global_path)
    local_path = (reports_dir / "studio_config.json") if reports_dir is not None else None
    l_ov = _load_config_file(local_path) if local_path is not None else {}

    parent_entries: list[tuple[Path, dict[str, bool]]] = []
    if reports_dir is not None:
        has_run_meta = (reports_dir / "run_meta.json").is_file()
        seen_parents: set[str] = set()
        for parent_dir in (reports_dir.parent, reports_dir.resolve().parent):
            if has_run_meta or parent_dir.name == "manuscript_reports":
                pkey = os.path.abspath(parent_dir)
                if pkey not in seen_parents:
                    seen_parents.add(pkey)
                    p_cfg = Path(pkey) / "studio_config.json"
                    parent_entries.append((p_cfg, _load_config_file(p_cfg)))

    merged_p_ov: dict[str, bool] = {}
    for k in DEFAULT_STUDIO_CONFIG:
        vals = [ov[k] for _, ov in parent_entries if k in ov]
        if vals:
            merged_p_ov[k] = all(vals)

    effective: dict[str, bool] = {}
    for k, default in DEFAULT_STUDIO_CONFIG.items():
        effective[k] = bool(g_ov.get(k, default) and merged_p_ov.get(k, default) and l_ov.get(k, default))

    primary_parent_path = next((str(p) for p, ov in parent_entries if ov), None)
    if primary_parent_path is None and parent_entries:
        primary_parent_path = str(parent_entries[0][0])

    return {
        "effective": effective,
        "global_config_path": str(global_path),
        "parent_local_config_path": primary_parent_path,
        "parent_local_config_paths": [str(p) for p, ov in parent_entries if ov],
        "local_config_path": str(local_path) if local_path is not None else None,
        "global_overrides": g_ov,
        "parent_local_overrides": merged_p_ov,
        "local_overrides": l_ov,
        "_parent_entries": [(str(p), ov) for p, ov in parent_entries],
    }


def _parse_bool_flag(raw: str) -> bool:
    v = raw.strip().lower()
    if v in {"true", "1", "yes", "on"}:
        return True
    if v in {"false", "0", "no", "off"}:
        return False
    raise ValueError(f"Expected true|false, got '{raw}'.")


def check_write_allowed(
    action: str, global_path: Path | None = None, reports_dir: Path | None = None
) -> tuple[bool, dict[str, Any], list[str]]:
    """Fail-closed programmatic write-lock check shared by cmd_config and mutating CLI commands."""
    gpath = global_path if global_path is not None else _default_global_config_path()
    _validate_reports_dir(reports_dir)
    state = _effective_config(gpath, reports_dir)
    parent_entries = state.pop("_parent_entries", [])
    eff = state["effective"]
    key = "allow_manuscript_edits" if action == "manuscript" else "allow_plugin_edits"
    allowed = eff[key]
    res = {"action": action, "key": key, "allowed": allowed, **state}
    if allowed:
        return True, res, [f"ALLOWED: {action} edits are enabled ({key}=true)."]

    flag = "--allow-manuscript-edits true" if action == "manuscript" else "--allow-plugin-edits true"
    cli_path = (Path(__file__).resolve().parent / "report_tools.py").resolve()
    default_global = _default_global_config()
    re_cmds: list[str] = []
    if state["global_overrides"].get(key) is False:
        g_extra = f' --global-config "{gpath}"' if gpath != default_global else ""
        re_cmds.append(f'python3 "{cli_path}" config set {flag} --scope global{g_extra}')
    for p_cfg_str, p_ov in parent_entries:
        if p_ov.get(key) is False:
            re_cmds.append(f'python3 "{cli_path}" config set {flag} --scope local --reports-dir "{Path(p_cfg_str).parent}"')
    if state["local_overrides"].get(key) is False and reports_dir is not None:
        re_cmds.append(f'python3 "{cli_path}" config set {flag} --scope local --reports-dir "{reports_dir}"')
    lines = [
        f"LOCKED: {action} edits are disabled ({key}=false).",
        f"  Global overrides: {state['global_overrides'] or '{}'} ({state['global_config_path']})",
        f"  Local overrides:  {state['local_overrides'] or '{}'} ({state['local_config_path'] or 'none'})",
    ]
    if state.get("parent_local_overrides"):
        lines.append(
            f"  Parent overrides: {state['parent_local_overrides']} ({state['parent_local_config_path']})"
        )
    lines.extend(f"  To re-enable: {c}" for c in re_cmds)
    return False, res, lines


def enforce_manuscript_write_lock(
    *,
    target_paths: list[Path],
    reports_dir: str | Path | None = None,
    global_config: str | Path | None = None,
    extra_reports_dirs: list[Path] | None = None,
    dry_run: bool = False,
) -> tuple[bool, list[str]]:
    """Unified fail-closed write-lock gate shared by all manuscript-mutating CLI commands."""
    if global_config is not None and str(global_config).strip() == "":
        raise ValueError("--global-config cannot be empty.")
    if reports_dir is not None and str(reports_dir).strip() == "":
        raise ValueError("--reports-dir cannot be empty.")
    if dry_run:
        return True, []
    gpath = Path(os.path.abspath(global_config)) if global_config else None
    candidate_rdirs: list[Path] = []
    seen: set[str] = set()

    def _add(p: Path) -> None:
        key = os.path.abspath(p)
        if key not in seen:
            seen.add(key)
            candidate_rdirs.append(Path(key))

    if reports_dir is not None:
        _add(Path(reports_dir))
    for extra in (extra_reports_dirs or []):
        if extra.exists() or extra.is_symlink():
            _add(extra)
    for tp in target_paths:
        raw_parent = Path(os.path.abspath(tp)).parent
        res_parent = tp.resolve().parent
        for parent in (raw_parent, res_parent):
            cand = parent / "manuscript_reports"
            if cand.exists() or cand.is_symlink():
                _add(cand)

    if not candidate_rdirs:
        allowed, _, lines = check_write_allowed("manuscript", gpath, None)
        return allowed, ([] if allowed else lines)

    for rdir in candidate_rdirs:
        allowed, _, lines = check_write_allowed("manuscript", gpath, rdir)
        if not allowed:
            return False, lines
    return True, []


def cmd_config(args: argparse.Namespace) -> int:
    if args.reports_dir is not None and str(args.reports_dir).strip() == "":
        print("ERROR: --reports-dir cannot be empty.", file=sys.stderr)
        return 1
    if args.global_config is not None and str(args.global_config).strip() == "":
        print("ERROR: --global-config cannot be empty.", file=sys.stderr)
        return 1
    try:
        global_path = Path(os.path.abspath(args.global_config)) if args.global_config else _default_global_config_path()
        reports_dir = Path(os.path.abspath(args.reports_dir)) if args.reports_dir else None

        if args.config_cmd == "set":
            if args.read_only and args.allow_all:
                raise ValueError("Cannot pass both --read-only and --allow-all.")
            ms_bool = _parse_bool_flag(args.allow_manuscript_edits) if args.allow_manuscript_edits is not None else None
            pl_bool = _parse_bool_flag(args.allow_plugin_edits) if args.allow_plugin_edits is not None else None
            if args.read_only and (ms_bool is True or pl_bool is True):
                raise ValueError("Conflicting flags: --read-only cannot be combined with 'true' override.")
            if args.allow_all and (ms_bool is False or pl_bool is False):
                raise ValueError("Conflicting flags: --allow-all cannot be combined with 'false' override.")

            if args.scope == "local":
                if reports_dir is None:
                    print("ERROR: --scope local requires --reports-dir <manuscript_reports_dir>.", file=sys.stderr)
                    return 1
                _validate_reports_dir(reports_dir, require_parent=True)
                target_path = reports_dir / "studio_config.json"
            else:
                _validate_reports_dir(reports_dir)
                target_path = global_path

            current = dict(DEFAULT_STUDIO_CONFIG)
            current.update(_load_config_file(target_path))

            changed = False
            if args.read_only:
                current["allow_manuscript_edits"] = False
                current["allow_plugin_edits"] = False
                changed = True
            if args.allow_all:
                current["allow_manuscript_edits"] = True
                current["allow_plugin_edits"] = True
                changed = True
            if ms_bool is not None:
                current["allow_manuscript_edits"] = ms_bool
                changed = True
            if pl_bool is not None:
                current["allow_plugin_edits"] = pl_bool
                changed = True
            if not changed:
                print(
                    "ERROR: Specify --read-only, --allow-all, --allow-manuscript-edits true|false, "
                    "or --allow-plugin-edits true|false.",
                    file=sys.stderr,
                )
                return 1

            _effective_config(global_path, reports_dir)
            write_text_atomic(target_path, json.dumps(current, indent=2) + "\n")
            state = _effective_config(global_path, reports_dir)
            state.pop("_parent_entries", None)
            state["written_path"] = str(target_path)
            lines = [
                f"Updated {args.scope} config: {target_path}",
                f"Effective allow_manuscript_edits = {state['effective']['allow_manuscript_edits']}",
                f"Effective allow_plugin_edits     = {state['effective']['allow_plugin_edits']}",
            ]
            emit(state, args.json, lines)
            return 0

        _validate_reports_dir(reports_dir)
        if args.config_cmd == "show":
            state = _effective_config(global_path, reports_dir)
            state.pop("_parent_entries", None)
            eff = state["effective"]
            lines = [
                f"Effective allow_manuscript_edits = {eff['allow_manuscript_edits']}",
                f"Effective allow_plugin_edits     = {eff['allow_plugin_edits']}",
                f"Global config: {state['global_config_path']} ({state['global_overrides'] or 'defaults'})",
            ]
            if state.get("parent_local_overrides"):
                lines.append(
                    f"Parent config: {state['parent_local_config_path']} ({state['parent_local_overrides']})"
                )
            if state["local_config_path"]:
                lines.append(f"Local config:  {state['local_config_path']} ({state['local_overrides'] or 'defaults'})")
            emit(state, args.json, lines)
            return 0

        allowed, res, lines = check_write_allowed(args.action, global_path, reports_dir)
        emit(res, args.json, lines)
        return 0 if allowed else 1
    except Exception as exc:
        print(f"ERROR: Config failure: {exc}", file=sys.stderr)
        return 1


# ---------------------------------------------------------------------------
# Cross-Run Comparison (Multi-Agent / Multi-Model Consensus Triage)
# ---------------------------------------------------------------------------

def cmd_compare_runs(args: argparse.Namespace) -> int:
    raw_root = getattr(args, "reports_root", None)
    raw_runs = getattr(args, "run", None) or []
    if raw_root is not None and not str(raw_root).strip():
        print("ERROR: --reports-root cannot be empty.", file=sys.stderr)
        return 1
    if not raw_root and not raw_runs:
        print("ERROR: Provide --reports-root <manuscript_reports> and/or --run <run_dir>.", file=sys.stderr)
        return 1

    active_only = bool(getattr(args, "active_only", False))
    run_dirs: list[Path] = []
    seen_dirs: set[Path] = set()

    if raw_root:
        try:
            root_p = Path(raw_root).resolve()
        except (OSError, RuntimeError) as exc:
            print(f"ERROR: Invalid --reports-root path '{raw_root}': {exc}", file=sys.stderr)
            return 1
        if not root_p.is_dir():
            print(f"ERROR: --reports-root directory not found: {root_p}", file=sys.stderr)
            return 1
        for child in sorted(root_p.iterdir()):
            if child.is_dir() and child.name not in SKIP_SUBDIRS:
                has_meta = (child / "run_meta.json").is_file()
                has_md = any(p.is_file() and p.name not in SKIP_NAMES for p in child.glob("*.md"))
                if active_only and not has_md:
                    continue
                has_hist = (child / "history").is_dir() and any(
                    (r.is_dir() and r.name.startswith("round_") and any(p.is_file() and p.name not in SKIP_NAMES for p in r.glob("*.md")))
                    for r in (child / "history").iterdir()
                )
                if has_meta and not has_md and not has_hist:
                    meta_obj = _load_run_meta(child)
                    lbl = meta_obj.get("label") if meta_obj is not None else None
                    if isinstance(lbl, str) and lbl in {"ms-format", "polish"}:
                        continue
                if has_meta or has_md or has_hist:
                    try:
                        rc = child.resolve()
                    except (OSError, RuntimeError):
                        continue
                    if rc not in seen_dirs:
                        seen_dirs.add(rc)
                        run_dirs.append(rc)

    for rr in raw_runs:
        if not str(rr).strip():
            print("ERROR: --run path cannot be empty.", file=sys.stderr)
            return 1
        try:
            rp = Path(rr).resolve()
        except (OSError, RuntimeError) as exc:
            print(f"ERROR: Invalid --run path '{rr}': {exc}", file=sys.stderr)
            return 1
        if not rp.is_dir():
            print(f"ERROR: Run directory not found: {rp}", file=sys.stderr)
            return 1
        if rp not in seen_dirs:
            seen_dirs.add(rp)
            run_dirs.append(rp)

    runs_summary: list[dict[str, Any]] = []
    target_hits: dict[str, dict[str, list[dict[str, Any]]]] = collections.defaultdict(
        lambda: collections.defaultdict(list)
    )
    all_high_cards: list[dict[str, Any]] = []

    for rdir in run_dirs:
        meta = _load_run_meta(rdir) or {}
        run_id = str(meta.get("run_id") or rdir.name)
        agent = str(meta.get("agent") or "unknown")
        model = str(meta.get("model") or "unknown")
        started_at = str(meta.get("started_at") or meta.get("created_at") or "")

        # Merge latest report per filename across archived rounds (oldest->newest) and active reports
        # so staged Wave-1 + Wave-2 /ms-studio runs compare all specialist reports without double-counting.
        active_mds = sorted(p for p in rdir.glob("*.md") if p.is_file() and p.name not in SKIP_NAMES)
        by_name: dict[str, tuple[Path, str]] = {}
        if not active_only and (rdir / "history").is_dir():
            rounds = sorted(p for p in (rdir / "history").iterdir() if p.is_dir() and p.name.startswith("round_"))
            for cand_round in rounds:
                cand_mds = sorted(p for p in cand_round.glob("*.md") if p.is_file() and p.name not in SKIP_NAMES)
                for cp in cand_mds:
                    by_name[cp.name] = (cp, cand_round.name)
        for ap in active_mds:
            by_name[ap.name] = (ap, "__active__")
        report_paths = [by_name[k][0] for k in sorted(by_name)]
        used_active = any(src_tag == "__active__" for _, src_tag in by_name.values())
        used_archived_rounds = sorted({src_tag for _, src_tag in by_name.values() if src_tag != "__active__"})
        if not report_paths:
            source = "empty"
        elif used_active and used_archived_rounds:
            source = "active+archived"
        elif used_active:
            source = "active"
        elif len(used_archived_rounds) == 1:
            source = f"archived:{used_archived_rounds[0]}"
        else:
            source = f"archived:{len(used_archived_rounds)}_rounds"

        prio_counts = {"HIGH": 0, "MEDIUM": 0, "LOW": 0}
        active_cards = 0
        invalid_files: list[str] = []
        for rp in report_paths:
            parsed = parse_report(rp)
            if not parsed["valid"]:
                invalid_files.append(rp.name)
            for c in parsed["cards"]:
                flds = c["fields"]
                st = _first_line(flds, "Status", "proposed").strip("` ").lower()
                if st == "rejected":
                    continue
                pr = _first_line(flds, "Priority", "MEDIUM").strip("` ").upper()
                tgt = _first_line(flds, "Target", "").strip("` ")
                tkey = _normalize_target_key(tgt)
                active_cards += 1
                if pr in prio_counts:
                    prio_counts[pr] += 1
                card_rec = {
                    "run_id": run_id,
                    "agent": agent,
                    "model": model,
                    "id": c["id"],
                    "priority": pr,
                    "category": _first_line(flds, "Category", "").strip("` "),
                    "target_key": tkey,
                    "title": c["title"],
                }
                if tkey not in GENERIC_TARGETS:
                    target_hits[tkey][str(rdir)].append(card_rec)
                if pr == "HIGH":
                    all_high_cards.append(card_rec)

        runs_summary.append({
            "run_id": run_id,
            "run_dir": str(rdir),
            "agent": agent,
            "model": model,
            "started_at": started_at,
            "created_at": started_at,
            "source": source,
            "report_count": len(report_paths),
            "active_card_count": active_cards,
            "priorities": prio_counts,
            "invalid_reports": invalid_files,
        })

    consensus_targets: list[dict[str, Any]] = []
    consensus_keys: set[str] = set()
    for tkey, by_run in target_hits.items():
        if len(by_run) >= 2:
            consensus_keys.add(tkey)
            high_cnt = sum(1 for cards in by_run.values() for c in cards if c["priority"] == "HIGH")
            consensus_targets.append({
                "target_key": tkey,
                "run_count": len(by_run),
                "high_count": high_cnt,
                "runs": [
                    {
                        "run_id": cards[0]["run_id"],
                        "run_dir": rkey,
                        "agent": cards[0]["agent"],
                        "model": cards[0]["model"],
                        "ids": [c["id"] for c in cards],
                        "priorities": [c["priority"] for c in cards],
                        "titles": [c["title"] for c in cards],
                    }
                    for rkey, cards in sorted(by_run.items(), key=lambda kv: (kv[1][0]["run_id"], kv[0]))
                ],
            })
    consensus_targets.sort(key=lambda x: (-x["run_count"], -x["high_count"], x["target_key"]))

    unique_high = [c for c in all_high_cards if c["target_key"] not in consensus_keys]

    data = {
        "run_count": len(runs_summary),
        "runs": runs_summary,
        "consensus_targets": consensus_targets,
        "unique_high_findings": unique_high,
    }

    lines = [
        f"# Cross-Run Comparison ({len(runs_summary)} run(s))",
        "",
        "| Run ID | Agent | Model | Source | Reports | Active Cards | HIGH / MED / LOW |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in runs_summary:
        p = r["priorities"]
        lines.append(
            f"| {_md_code_cell(r['run_id'])} | {_escape_gfm_pipes(r['agent'])} | "
            f"{_escape_gfm_pipes(r['model'])} | {_md_code_cell(r['source'])} | "
            f"{r['report_count']} | {r['active_card_count']} | {p['HIGH']} / {p['MEDIUM']} / {p['LOW']} |"
        )
    lines.append("")
    if consensus_targets:
        lines.append(f"## Consensus Targets (flagged by >=2 runs: {len(consensus_targets)})")
        lines.append("")
        lines.append("| Target | Runs | HIGH | Flagged By (IDs) |")
        lines.append("|---|---|---|---|")
        for ct in consensus_targets:
            by_str = "; ".join(
                f"{_escape_gfm_pipes(x['model'])} ({', '.join(x['ids'])})" for x in ct["runs"]
            )
            lines.append(f"| {_md_code_cell(ct['target_key'])} | {ct['run_count']} | {ct['high_count']} | {by_str} |")
    else:
        lines.append("Consensus targets (flagged by >=2 runs): 0")
    if unique_high:
        lines.append("")
        lines.append(f"## Run-Unique HIGH Findings ({len(unique_high)})")
        for u in unique_high:
            lines.append(
                f"- [{u['id']}] ({u['agent']}/{u['model']}) `{u['target_key'] or 'general'}`: {u['title']}"
            )
    invalid_runs = [r for r in runs_summary if r["invalid_reports"]]
    if invalid_runs:
        lines.append("")
        lines.append(f"**Invalid reports detected across {len(invalid_runs)} run(s):**")
        for r in invalid_runs:
            lines.append(f"- `{r['run_id']}`: {', '.join(f'`{f}`' for f in r['invalid_reports'])}")
    emit(data, args.json, lines)
    return 1 if (getattr(args, "strict", False) and invalid_runs) else 0
