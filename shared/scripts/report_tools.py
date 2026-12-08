#!/usr/bin/env python3
"""report_tools.py — Zero-dependency deterministic tooling for manuscript-studio.

Subcommands:
  hash           Emit YAML manuscript_files + manuscript_sha256 block for report frontmatter
  validate       Validate a specialist report against shared/references/report_contract.md
  inventory      Scan manuscript_reports/, check SHA-256 staleness, and detect conflicts
  snapshot       Save a SHA-256-verified pre-edit backup of manuscript files
  restore        Restore files from a snapshot after verifying backup SHA-256 hashes
  preflight      Audit Markdown manuscript (HARD_INVARIANTS vs PLACEHOLDER_STATUS vs STYLE_DIAGNOSTICS)
  audit-diff     Compare post-edit bundle against a snapshot (+ SHELVED_RESULTS.md conservation)
  renumber       Transactional bijection-verified renumbering of citations, Supp Notes, figures & tables
  archive-round  Archive a completed round of reports into manuscript_reports/history/
"""

from __future__ import annotations

import argparse
import collections
import datetime
import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Basic I/O & hashing helpers
# ---------------------------------------------------------------------------

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def read_text_utf8(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def emit(data: dict[str, Any], as_json: bool, lines: list[str]) -> None:
    if as_json:
        print(json.dumps(data, indent=2, sort_keys=False))
    else:
        print("\n".join(lines))


# ---------------------------------------------------------------------------
# CommonMark fence parser & inline masking helpers
# ---------------------------------------------------------------------------

def strip_fenced_code_and_track(text: str) -> tuple[list[tuple[int, str]], bool]:
    """Return non-fenced lines with 1-based line numbers and unclosed-fence flag.

    Implements CommonMark fence length and info-string rules so a 4-backtick
    outer fence containing a 3-backtick inner snippet does not close early.
    """
    out: list[tuple[int, str]] = []
    in_fence = False
    fence_char = ""
    fence_len = 0
    for i, line in enumerate(text.splitlines(), start=1):
        m = re.match(r"^\s*(`{3,}|~{3,})(.*)$", line)
        if m:
            tok = m.group(1)
            ch = tok[0]
            rest = m.group(2)
            if not in_fence:
                # Backtick fence info strings cannot contain backticks
                if ch == "`" and "`" in rest:
                    out.append((i, line))
                    continue
                in_fence = True
                fence_char = ch
                fence_len = len(tok)
                continue
            elif ch == fence_char and len(tok) >= fence_len and not rest.strip():
                in_fence = False
                fence_char = ""
                fence_len = 0
                continue
        if not in_fence:
            out.append((i, line))
    return out, in_fence


def _mask_spans(line: str, *, mask_links: bool = True, mask_urls: bool = True, mask_code: bool = True, mask_math: bool = True) -> tuple[str, list[str]]:
    """Temporarily replace code, math, links, and URLs with sentinel tokens."""
    saved: list[str] = []

    def _save(m: re.Match[str]) -> str:
        saved.append(m.group(0))
        return f"\x00MSK{len(saved) - 1}\x00"

    res = line
    if mask_code:
        # Multi-backtick then single-backtick inline code spans
        res = re.sub(r"(`+)([^`]+?)\1", _save, res)
    if mask_math:
        # Display math $$...$$ then inline math $...$ (not escaped \$)
        res = re.sub(r"(?<!\\)\$\$(.+?)(?<!\\)\$\$", _save, res)
        res = re.sub(r"(?<!\\)\$(?!\s)([^$\n]+?)(?<!\s)(?<!\\)\$", _save, res)
    if mask_links:
        # Image links, inline links [text](url), and reference-style links [text][ref]
        res = re.sub(r"!?\[[^\]]*\]\([^)]+\)", _save, res)
        res = re.sub(r"\[[^\]]+\]\[[^\]]+\]", _save, res)
    if mask_urls:
        res = re.sub(r"https?://\S+", _save, res)
    return res, saved


def _unmask_spans(line: str, saved: list[str]) -> str:
    res = line
    for idx in range(len(saved) - 1, -1, -1):
        res = res.replace(f"\x00MSK{idx}\x00", saved[idx])
    return res


# ---------------------------------------------------------------------------
# Lightweight YAML-subset frontmatter parser (stdlib only)
# ---------------------------------------------------------------------------

def _strip_unquoted_comment(raw: str) -> str:
    in_s = False
    in_d = False
    for i, ch in enumerate(raw):
        if ch == "'" and not in_d:
            in_s = not in_s
        elif ch == '"' and not in_s:
            in_d = not in_d
        elif ch == "#" and not in_s and not in_d and (i == 0 or raw[i - 1].isspace()):
            return raw[:i].rstrip()
    return raw.strip()


def _split_yaml_kv(line: str) -> tuple[str, str] | None:
    """Split a YAML key: value line safely even with quoted Windows paths (C:\\...)."""
    s = line.strip()
    if not s:
        return None
    if s[0] in ("'", '"'):
        q = s[0]
        end_q = s.find(q, 1)
        if end_q != -1:
            after = s[end_q + 1 :].lstrip()
            if after.startswith(":"):
                return s[1:end_q], after[1:]
    # Prefer ': ' or trailing ':' to avoid splitting Windows drive letters C:\
    m = re.match(r"^([^:]+?):(?:\s+(.*)|())$", s)
    if m:
        return m.group(1).strip(), (m.group(2) if m.group(2) is not None else "")
    if ":" in s:
        k, v = s.split(":", 1)
        return k.strip(), v
    return None


def parse_frontmatter(text: str) -> tuple[dict[str, Any] | None, str, int]:
    """Parse simple YAML frontmatter (scalars, lists at indent 0 or indented, 1-level maps).

    Returns (frontmatter_dict_or_None, body_text, body_start_line_1based).
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, text, 1
    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        return None, text, 1

    fm_lines = lines[1:end_idx]
    body = "\n".join(lines[end_idx + 1 :])
    body_start_line = end_idx + 2  # 1-based line number of first line of body
    data: dict[str, Any] = {}
    current_key: str | None = None
    current_mode: str | None = None  # "list" or "map"

    def _clean_scalar(raw: str) -> Any:
        val = _strip_unquoted_comment(raw).strip()
        if not val:
            return ""
        if (val.startswith('"') and val.endswith('"') and len(val) >= 2) or (
            val.startswith("'") and val.endswith("'") and len(val) >= 2
        ):
            return val[1:-1]
        if re.fullmatch(r"-?\d+", val):
            return int(val)
        if val.lower() in {"true", "false"}:
            return val.lower() == "true"
        return val

    for raw_line in fm_lines:
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))

        # Support valid YAML indent-0 sequences immediately under a parent key
        if stripped.startswith("- ") and current_key is not None and (indent > 0 or current_mode in (None, "list")):
            if current_mode is None:
                data[current_key] = []
                current_mode = "list"
            if isinstance(data[current_key], list):
                data[current_key].append(_clean_scalar(stripped[2:]))
            continue

        if indent == 0:
            kv = _split_yaml_kv(raw_line)
            if kv is None:
                continue
            key, rest = kv
            rest_clean = _strip_unquoted_comment(rest)
            if rest_clean == "":
                current_key = key
                current_mode = None
                data[key] = None
            elif rest_clean == "{}":
                data[key] = {}
                current_key = None
                current_mode = None
            elif rest_clean.startswith("[") and rest_clean.endswith("]"):
                inner = rest_clean[1:-1].strip()
                data[key] = [_clean_scalar(x) for x in inner.split(",") if x.strip()] if inner else []
                current_key = None
                current_mode = None
            else:
                data[key] = _clean_scalar(rest_clean)
                current_key = None
                current_mode = None
        else:
            if current_key is None:
                continue
            kv = _split_yaml_kv(stripped)
            if kv is not None:
                if current_mode is None:
                    data[current_key] = {}
                    current_mode = "map"
                if isinstance(data[current_key], dict):
                    k, v = kv
                    data[current_key][k] = _clean_scalar(v)

    return data, body, body_start_line


# ---------------------------------------------------------------------------
# Hash helper subcommand
# ---------------------------------------------------------------------------

def cmd_hash(args: argparse.Namespace) -> int:
    files_list: list[str] = []
    sha_map: dict[str, str] = {}
    missing: list[str] = []
    base = Path(args.base_dir).resolve() if args.base_dir else None

    for fstr in args.files:
        p = Path(fstr).resolve()
        if not p.is_file():
            missing.append(str(p))
            continue
        if base is not None:
            try:
                key = str(p.relative_to(base)).replace("\\", "/")
            except ValueError:
                key = p.name
        else:
            key = p.name
        files_list.append(key)
        sha_map[key] = sha256_file(p)

    if missing:
        print(f"ERROR: File(s) not found: {missing}", file=sys.stderr)
        return 1

    data = {"manuscript_files": files_list, "manuscript_sha256": sha_map}
    yaml_lines = ["manuscript_files:"] + [f"  - {f}" for f in files_list] + ["manuscript_sha256:"] + [
        f'  {k}: "{v}"' for k, v in sha_map.items()
    ]
    emit(data, args.json, yaml_lines)
    return 0


# ---------------------------------------------------------------------------
# Report parsing, validation & inventory
# ---------------------------------------------------------------------------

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
}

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
CANONICAL_CARD_FIELD_SET = set(REQUIRED_CARD_FIELDS)

VALID_PRIORITIES = {"HIGH", "MEDIUM", "LOW"}
VALID_STATUSES = {"proposed", "approved", "rejected"}
VALID_SELF_REVIEW = {"PASSED", "PASSED_WITH_CAVEATS"}
SHA256_HEX_RE = re.compile(r"^[0-9a-fA-F]{64}$")

CARD_HEADING_RE = re.compile(r"^###\s+\[([A-Z]{2,6}-\d{2,4})\]\s+(.+?)\s*$")
CARD_FIELD_RE = re.compile(r"^-\s+\*\*([^*:]+):\*\*\s*(.*)$")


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
        if skill is not None and skill not in SKILL_PREFIX_MAP:
            errors.append(
                f"Unknown specialist skill '{skill}' (expected one of {sorted(SKILL_PREFIX_MAP)})."
            )
        srs = fm.get("self_review_status")
        if srs is not None and srs not in VALID_SELF_REVIEW:
            errors.append(
                f"Invalid self_review_status '{srs}' (expected one of {sorted(VALID_SELF_REVIEW)})."
            )
        if "manuscript_files" in fm and not isinstance(fm["manuscript_files"], list):
            errors.append("Frontmatter 'manuscript_files' must be a YAML list.")
        if "manuscript_sha256" in fm:
            if not isinstance(fm["manuscript_sha256"], dict):
                errors.append("Frontmatter 'manuscript_sha256' must be a YAML mapping of file -> sha256.")
            else:
                for fk, hv in fm["manuscript_sha256"].items():
                    if not isinstance(hv, str) or not SHA256_HEX_RE.match(hv):
                        errors.append(f"Invalid SHA-256 hash for '{fk}' in manuscript_sha256: '{hv}'.")

    expected_prefix = SKILL_PREFIX_MAP.get(str(fm.get("skill", "")))

    # Parse recommendation cards, preserving fenced code & figure placeholders inside active fields
    cards: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    has_audit_log = False
    audit_log_lines: list[str] = []
    in_audit_log = False
    in_fence = False
    fence_char = ""
    fence_len = 0
    in_placeholder = False
    current_card: dict[str, Any] | None = None
    current_field: str | None = None

    for idx, line in enumerate(body.splitlines()):
        abs_lineno = body_start_line + idx
        stripped = line.strip()

        # Track fenced code blocks using CommonMark rules
        m_fence = re.match(r"^\s*(`{3,}|~{3,})(.*)$", line)
        if m_fence:
            tok = m_fence.group(1)
            ch = tok[0]
            rest = m_fence.group(2)
            if not in_fence:
                if not (ch == "`" and "`" in rest):
                    in_fence = True
                    fence_char = ch
                    fence_len = len(tok)
                    if current_card is not None and current_field is not None:
                        current_card["fields"][current_field] = (
                            current_card["fields"][current_field] + "\n" + line
                        ).strip()
                    continue
            elif ch == fence_char and len(tok) >= fence_len and not rest.strip():
                in_fence = False
                fence_char = ""
                fence_len = 0
                if current_card is not None and current_field is not None:
                    current_card["fields"][current_field] = (
                        current_card["fields"][current_field] + "\n" + line
                    ).strip()
                continue

        if in_fence:
            if current_card is not None and current_field is not None:
                current_card["fields"][current_field] = (
                    current_card["fields"][current_field] + "\n" + line
                ).strip()
            continue

        # Track unfenced FIGURE-PLACEHOLDER blocks embedded inside a card's Action
        if current_card is not None and current_field is not None:
            if PLACEHOLDER_OPEN_RE.search(line):
                current_card["fields"][current_field] = (
                    current_card["fields"][current_field] + "\n" + line
                ).strip()
                if not PLACEHOLDER_CLOSE_RE.search(line):
                    in_placeholder = True
                continue
            if in_placeholder:
                current_card["fields"][current_field] = (
                    current_card["fields"][current_field] + "\n" + line
                ).strip()
                if PLACEHOLDER_CLOSE_RE.search(line):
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
            current_card = {
                "id": rec_id,
                "title": title,
                "line": abs_lineno,
                "fields": {},
            }
            cards.append(current_card)
            current_field = None
            continue

        if current_card is not None:
            m_field = CARD_FIELD_RE.match(line)
            if m_field and m_field.group(1).strip() in CANONICAL_CARD_FIELD_SET:
                fname = m_field.group(1).strip()
                fval = m_field.group(2).strip()
                current_card["fields"][fname] = fval
                current_field = fname
            elif current_field and stripped and not line.startswith("### "):
                current_card["fields"][current_field] = (
                    current_card["fields"][current_field] + "\n" + stripped
                ).strip()

    if not has_audit_log:
        errors.append("Missing mandatory '## Self-Review Audit Log' section.")
    elif not audit_log_lines:
        errors.append("'## Self-Review Audit Log' section is empty.")

    # Validate each card's fields
    for card in cards:
        cid = card["id"]
        fields = card["fields"]
        for req in REQUIRED_CARD_FIELDS:
            if req not in fields or not fields[req].strip():
                errors.append(f"[{cid}] Missing or empty required field: '{req}'.")
        prio = fields.get("Priority", "").splitlines()[0].strip("` ").upper() if fields.get("Priority") else ""
        if prio and prio not in VALID_PRIORITIES:
            errors.append(f"[{cid}] Invalid Priority '{prio}' (expected HIGH|MEDIUM|LOW).")
        status = fields.get("Status", "").splitlines()[0].strip("` ").lower() if fields.get("Status") else ""
        if status and status not in VALID_STATUSES:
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
    t = target.strip().strip("`").lower()
    t = re.sub(r"\s+", " ", t)
    # Match display items specifically from most specific to general
    m_ed_fig = re.search(r"\bextended data fig(?:ure)?\.?\s*(\d+)", t)
    if m_ed_fig:
        return f"extended data fig {m_ed_fig.group(1)}"
    m_supp_fig = re.search(r"\b(?:supplementary fig(?:ure)?\.?\s*s?|fig(?:ure)?\.?\s*s|s)(\d+)(?:\s*fig\b)?", t)
    if m_supp_fig and re.search(r"\b(?:supplementary fig|fig(?:ure)?\.?\s*s\d|s\d+\s*fig)", t):
        return f"supplementary fig {m_supp_fig.group(1)}"
    m_fig = re.search(r"\bfig(?:ure)?\.?\s*(\d+)", t)
    if m_fig:
        return f"fig {m_fig.group(1)}"
    m_ed_tbl = re.search(r"\bextended data table\s*(\d+)", t)
    if m_ed_tbl:
        return f"extended data table {m_ed_tbl.group(1)}"
    m_supp_tbl = re.search(r"\b(?:supplementary table\s*s?|table\s*s)(\d+)", t)
    if m_supp_tbl:
        return f"supplementary table {m_supp_tbl.group(1)}"
    m_tbl = re.search(r"\btable\s*(\d+)", t)
    if m_tbl:
        return f"table {m_tbl.group(1)}"
    m_note = re.search(r"\b(?:supplementary note|note\s*s)\s*(\d+)", t)
    if m_note:
        return f"supplementary note {m_note.group(1)}"

    if "::" in t:
        left, right = [p.strip() for p in t.split("::", 1)]
        # Keep file prefix for generic section names that exist in both Main and Supplement
        if right in {"methods", "references", "introduction", "abstract", "overview", "summary"} and left:
            return f"{Path(left).name} :: {right}"
        return right
    return t


def _opposing_categories(cat_a: str, cat_b: str, id_a: str, id_b: str) -> str | None:
    pref_a = id_a.split("-")[0]
    pref_b = id_b.split("-")[0]
    ca = cat_a.strip("` ").lower()
    cb = cat_b.strip("` ").lower()
    is_cut_a = pref_a == "CUT" or "cut" in ca or "remove" in ca or "prune" in ca or "bloat" in ca
    is_cut_b = pref_b == "CUT" or "cut" in cb or "remove" in cb or "prune" in cb or "bloat" in cb
    keep_prefixes = {"EXP", "RES", "LIT", "STR", "FIG", "REV", "CON", "TOOL"}
    is_keep_a = pref_a in keep_prefixes and not is_cut_a
    is_keep_b = pref_b in keep_prefixes and not is_cut_b
    if (is_cut_a and is_keep_b) or (is_cut_b and is_keep_a):
        return "cut_vs_keep_or_expand"
    if (pref_a in {"SCR", "TOOL"} and is_cut_b) or (pref_b in {"SCR", "TOOL"} and is_cut_a):
        return "scrutinize_vs_cut"
    if pref_a != pref_b and {pref_a, pref_b} <= (keep_prefixes | {"SCR"}):
        return "multi_skill_same_target"
    return None


def cmd_validate(args: argparse.Namespace) -> int:
    path = Path(args.report).resolve()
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
        for e in res["errors"]:
            lines.append(f"  - {e}")
    emit(res, args.json, lines)
    return 0 if res["valid"] else 1


def cmd_inventory(args: argparse.Namespace) -> int:
    rdir = Path(args.reports_dir).resolve()
    if not rdir.is_dir():
        data = {
            "reports_dir": str(rdir),
            "report_count": 0,
            "invalid_report_count": 0,
            "reports": [],
            "totals": {"proposed": 0, "approved": 0, "rejected": 0},
            "stale_reports": [],
            "conflicts": [],
            "polish_only_eligible": True,
        }
        emit(data, args.json, [f"No reports directory found at {rdir} (0 reports -> polish-only eligible)."])
        return 0

    skip_names = {"SYNTHESIS_PLAN.md", "EXPERIMENT_LOG.md", "IMPLEMENTATION_LOG.md", "DEFERRED_BACKLOG.md"}
    report_paths = sorted(
        p for p in rdir.glob("*.md") if p.name not in skip_names and p.is_file()
    )

    live_hashes: dict[str, str] = {}
    for mp in args.manuscript or []:
        p = Path(mp).resolve()
        if p.is_file():
            h = sha256_file(p).lower()
            live_hashes[p.name] = h
            live_hashes[str(p)] = h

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
            current_sha = live_hashes.get(fname) or live_hashes.get(Path(fname).name)
            if current_sha is None:
                for base_cand in (rdir.parent, rdir.parent.parent, Path.cwd()):
                    cand = (base_cand / fname).resolve()
                    if cand.is_file():
                        current_sha = sha256_file(cand).lower()
                        break
            if current_sha and current_sha != recorded_sha.lower():
                drifted_files.append(fname)
        if drifted_files:
            stale_reports.append({"report": rp.name, "changed_files": drifted_files})

        card_items = []
        for c in parsed["cards"]:
            st = c["fields"].get("Status", "proposed").splitlines()[0].strip("` ").lower()
            pr = c["fields"].get("Priority", "MEDIUM").splitlines()[0].strip("` ").upper()
            cat = c["fields"].get("Category", "").splitlines()[0].strip("` ")
            tgt = c["fields"].get("Target", "").splitlines()[0].strip("` ")
            if st in totals:
                totals[st] += 1
            if pr in priorities and st != "rejected":
                priorities[pr] += 1
            item = {
                "report": rp.name,
                "skill": fm.get("skill", ""),
                "id": c["id"],
                "title": c["title"],
                "priority": pr,
                "category": cat,
                "target": tgt,
                "target_key": _normalize_target_key(tgt),
                "status": st,
                "depends_on": c["fields"].get("Depends On", "none").splitlines()[0].strip("` "),
                "declared_conflicts": c["fields"].get("Potential Conflicts", "none").splitlines()[0].strip("` "),
            }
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

    # Detect conflicts across active cards
    conflicts: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()
    by_target: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for item in all_active_cards:
        if item["target_key"] and item["target_key"] not in {"whole manuscript", "general", "none"}:
            by_target[item["target_key"]].append(item)

    for tkey, items in by_target.items():
        if len(items) < 2:
            continue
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
    for item in all_active_cards:
        dc = item["declared_conflicts"]
        if dc and dc.lower() != "none":
            for ref_id in re.findall(r"[A-Z]{2,6}-\d{2,4}", dc):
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

    data = {
        "reports_dir": str(rdir),
        "report_count": len(reports_summary),
        "invalid_report_count": len(invalid_reports),
        "invalid_reports": invalid_reports,
        "polish_only_eligible": len(reports_summary) == 0,
        "totals": totals,
        "active_priorities": priorities,
        "stale_reports": stale_reports,
        "conflicts": conflicts,
        "reports": reports_summary,
    }

    lines = [
        f"Reports dir: {rdir}",
        f"Reports found: {len(reports_summary)} (active cards: {totals['proposed']} proposed, {totals['approved']} approved, {totals['rejected']} rejected)",
    ]
    if len(reports_summary) == 0:
        lines.append("Mode hint: 0 reports found -> eligible for zero-report /sciwrite + /humanizer polish mode.")
    for r in reports_summary:
        flag = " [STALE]" if r["stale"] else ""
        vflag = "" if r["valid"] else f" [INVALID: {len(r['errors'])} errors]"
        lines.append(f"  - {r['file']} ({r['skill']}): {r['card_count']} cards, self-review={r['self_review_status']}{flag}{vflag}")
    if conflicts:
        lines.append(f"Detected conflicts ({len(conflicts)}):")
        for c in conflicts:
            lines.append(f"  ! [{c['type']}] {c['summary']}")
    else:
        lines.append("Detected conflicts: 0")

    emit(data, args.json, lines)
    if args.strict and invalid_reports:
        return 1
    return 0


# ---------------------------------------------------------------------------
# Snapshot & Restore (deduplicated, permission-preserving)
# ---------------------------------------------------------------------------

def cmd_snapshot(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).resolve()
    files_dir = out_dir / "files"
    files_dir.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        os.chmod(out_dir, 0o700)
        os.chmod(files_dir, 0o700)

    seen_paths: set[Path] = set()
    entries: list[dict[str, Any]] = []
    idx = 0
    for fstr in args.files:
        src = Path(fstr).resolve()
        if src in seen_paths:
            continue
        seen_paths.add(src)
        if src.is_file():
            orig_mode = src.stat().st_mode & 0o777
            bname = f"{idx:02d}_{src.name}"
            dst = files_dir / bname
            shutil.copy2(src, dst)
            if os.name != "nt":
                os.chmod(dst, 0o600)
            digest = sha256_file(dst)
            entries.append({
                "original_path": str(src),
                "basename": src.name,
                "backup_rel": f"files/{bname}",
                "existed": True,
                "sha256": digest,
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
        idx += 1

    manifest = {
        "created_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "backup_dir": str(out_dir),
        "files": entries,
    }
    manifest_path = out_dir / "manifest.json"
    write_text_atomic(manifest_path, json.dumps(manifest, indent=2) + "\n")
    if os.name != "nt":
        os.chmod(manifest_path, 0o600)

    restore_cmd = f'python3 "{Path(__file__).resolve()}" restore --backup "{out_dir}"'
    manifest["restore_command"] = restore_cmd
    lines = [
        f"Snapshot created: {out_dir}",
        f"Backed up {sum(1 for e in entries if e['existed'])} existing file(s) ({len(entries)} tracked).",
        f"Rollback command: {restore_cmd}",
    ]
    emit(manifest, args.json, lines)
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    bk_dir = Path(args.backup).resolve()
    manifest_path = bk_dir / "manifest.json"
    if not manifest_path.is_file():
        print(f"ERROR: Snapshot manifest not found: {manifest_path}", file=sys.stderr)
        return 1
    manifest = json.loads(read_text_utf8(manifest_path))

    for entry in manifest["files"]:
        if not entry["existed"]:
            continue
        bk_file = bk_dir / entry["backup_rel"]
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

    restored: list[str] = []
    removed: list[str] = []
    for entry in manifest["files"]:
        orig = Path(entry["original_path"])
        if entry["existed"]:
            bk_file = bk_dir / entry["backup_rel"]
            if not args.dry_run:
                orig.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(bk_file, orig)
                orig_mode = entry.get("orig_mode")
                if os.name != "nt" and isinstance(orig_mode, int):
                    os.chmod(orig, orig_mode)
            restored.append(str(orig))
        else:
            if orig.is_file():
                if not args.dry_run:
                    orig.unlink()
                removed.append(str(orig))

    result = {
        "backup_dir": str(bk_dir),
        "dry_run": bool(args.dry_run),
        "restored": restored,
        "removed_newly_created": removed,
    }
    lines = [
        f"Restore {'(DRY RUN) ' if args.dry_run else ''}complete from {bk_dir}",
        f"Restored {len(restored)} file(s); removed {len(removed)} newly created file(s).",
    ]
    for r in restored:
        lines.append(f"  - restored: {r}")
    for rm in removed:
        lines.append(f"  - removed:  {rm}")
    emit(result, args.json, lines)
    return 0


# ---------------------------------------------------------------------------
# Markdown parsing, preflight & audit-diff
# ---------------------------------------------------------------------------

UK_US_PAIRS = [
    ("analyse", "analyze"),
    ("analysed", "analyzed"),
    ("analysing", "analyzing"),
    ("artefact", "artifact"),
    ("artefacts", "artifacts"),
    ("behaviour", "behavior"),
    ("behaviours", "behaviors"),
    ("behavioural", "behavioral"),
    ("catalogue", "catalog"),
    ("catalogues", "catalogs"),
    ("colour", "color"),
    ("colours", "colors"),
    ("coloured", "colored"),
    ("characterise", "characterize"),
    ("characterised", "characterized"),
    ("characterising", "characterizing"),
    ("characterisation", "characterization"),
    ("favour", "favor"),
    ("favoured", "favored"),
    ("generalise", "generalize"),
    ("generalised", "generalized"),
    ("generalisation", "generalization"),
    ("grey", "gray"),
    ("labelled", "labeled"),
    ("labelling", "labeling"),
    ("modelled", "modeled"),
    ("modelling", "modeling"),
    ("neighbour", "neighbor"),
    ("neighbours", "neighbors"),
    ("neighbouring", "neighboring"),
    ("normalise", "normalize"),
    ("normalised", "normalized"),
    ("normalising", "normalizing"),
    ("normalisation", "normalization"),
    ("optimise", "optimize"),
    ("optimised", "optimized"),
    ("optimising", "optimizing"),
    ("optimisation", "optimization"),
    ("organise", "organize"),
    ("organised", "organized"),
    ("organisation", "organization"),
    ("prioritise", "prioritize"),
    ("prioritisation", "prioritization"),
    ("recognise", "recognize"),
    ("standardise", "standardize"),
    ("standardised", "standardized"),
    ("standardisation", "standardization"),
    ("summarise", "summarize"),
    ("summarised", "summarized"),
    ("tumour", "tumor"),
    ("tumours", "tumors"),
    ("visualise", "visualize"),
    ("visualised", "visualized"),
    ("visualising", "visualizing"),
    ("visualisation", "visualization"),
    ("centre", "center"),
    ("centres", "centers"),
    ("centred", "centered"),
]

# Proper-noun institutional phrases exempt from UK/US spelling blocks
PROPER_NOUN_SPELLING_EXEMPT_RE = re.compile(
    r"\b(?:National\s+Centers?\s+for\s+[A-Z][A-Za-z\s]+|Centers?\s+for\s+Disease\s+Control|"
    r"(?:Wellcome|Sanger|Broad|EMBL|European|Medical|Research|Genomics?|Cancer)\s+[A-Z][a-z]*\s*Cent(?:re|er)s?|"
    r"[A-Z][a-z]+\s+Cent(?:re|er)\s+for\s+[A-Z][A-Za-z]+)\b"
)

AI_TELL_PATTERNS = [
    r"\bdelve[sd]?\b",
    r"\btapestry\b",
    r"\bpivotal\b",
    r"\bstands as a testament\b",
    r"\btestament to\b",
    r"\bunderscores? the importance\b",
    r"\bshowcas(?:e|es|ed|ing)\b",
    r"\bmeticulously\b",
    r"\bat its core\b",
    r"\bthe real question is\b",
    r"\blet's dive in\b",
    r"\bit is worth noting that\b",
    r"\bit is important to note that\b",
    r"\bexciting times\b",
    r"\bevolving landscape\b",
    r"\bmarking a (?:pivotal|crucial)\b",
]

PLACEHOLDER_OPEN_RE = re.compile(
    r"<!--\s*FIGURE-PLACEHOLDER:\s*([^|>]+?)(?:\|\s*status:\s*([^>]+?))?\s*-->",
    re.IGNORECASE,
)
PLACEHOLDER_CLOSE_RE = re.compile(r"<!--\s*/FIGURE-PLACEHOLDER\s*-->", re.IGNORECASE)
PROSE_LEAK_RE = re.compile(
    r"(\[AUTHOR ADVISORY[^\]]*\]|\[TODO[^\]]*\]|\bTODO:|\bFIXME\b|\bTBD\b)"
)
REF_HEADING_RE = re.compile(r"^#{1,3}\s+(?:References|Bibliography)\b", re.IGNORECASE)
CAPTION_START_RE = re.compile(
    r"^\*\*(?:Extended Data\s+|Supplementary\s+)?(?:Fig(?:ure)?\.?|Table)\s*S?\d+\s*(?:\||\.|:)",
    re.IGNORECASE,
)


def _expand_panel_letters(spec: str) -> list[str]:
    letters: list[str] = []
    for part in re.split(r"[,&]|\band\b", spec, flags=re.IGNORECASE):
        part = part.strip()
        m_rng = re.fullmatch(r"([a-zA-Z])\s*[–-]\s*([a-zA-Z])", part)
        if m_rng:
            a, b = ord(m_rng.group(1).lower()), ord(m_rng.group(2).lower())
            if a <= b and (b - a) <= 25:
                letters.extend(chr(c) for c in range(a, b + 1))
        elif re.fullmatch(r"[a-zA-Z]", part):
            letters.append(part.lower())
    return letters


def extract_figure_placeholders(text: str, filename: str) -> tuple[list[dict[str, Any]], set[int], set[int]]:
    """Extract <!-- FIGURE-PLACEHOLDER: ... --> blocks.

    Returns (placeholders, all_placeholder_lines, draft_legend_lines).
    """
    placeholders: list[dict[str, Any]] = []
    placeholder_lines: set[int] = set()
    legend_lines: set[int] = set()
    lines, _ = strip_fenced_code_and_track(text)
    active: dict[str, Any] | None = None
    in_draft_legend = False

    for lineno, line in lines:
        if active is None:
            m_open = PLACEHOLDER_OPEN_RE.search(line)
            if m_open:
                active = {
                    "file": filename,
                    "label": m_open.group(1).strip(),
                    "status": (m_open.group(2) or "pending-render").strip(),
                    "start_line": lineno,
                    "end_line": lineno,
                    "panels": [],
                    "title": "",
                    "draft_legend": "",
                    "raw_lines": [line],
                }
                placeholder_lines.add(lineno)
                in_draft_legend = False
                if PLACEHOLDER_CLOSE_RE.search(line):
                    placeholders.append(active)
                    active = None
        else:
            placeholder_lines.add(lineno)
            active["end_line"] = lineno
            active["raw_lines"].append(line)

            if PLACEHOLDER_CLOSE_RE.search(line):
                placeholders.append(active)
                active = None
                in_draft_legend = False
                continue

            if not active["title"] and CAPTION_START_RE.match(line.strip()):
                active["title"] = line.strip()
                legend_lines.add(lineno)
                in_draft_legend = False
                continue

            m_panel = re.match(r"^\s*-\s+\*\*Panels?\s+([a-zA-Z0-9,\s–&-]+?)\s*:?\*\*", line)
            if m_panel:
                active["panels"].extend(_expand_panel_letters(m_panel.group(1)))
                in_draft_legend = False
                continue

            m_leg = re.match(r"^\s*-\s+\*\*Draft legend\s*:?\*\*\s*(.*)$", line, re.IGNORECASE)
            if m_leg:
                active["draft_legend"] = m_leg.group(1).strip()
                legend_lines.add(lineno)
                in_draft_legend = True
                continue

            if in_draft_legend:
                if re.match(r"^\s*-\s+\*\*[^*]+\*\*", line):
                    in_draft_legend = False
                elif line.strip():
                    active["draft_legend"] = (active["draft_legend"] + " " + line.strip()).strip()
                    legend_lines.add(lineno)

    if active is not None:
        active["unclosed"] = True
        placeholders.append(active)
    return placeholders, placeholder_lines, legend_lines


def _count_words(text: str) -> int:
    cleaned = re.sub(r"!\[[^\]]*\]\([^)]+\)", " ", text)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    # Strip bracketed numeric citations [1], [2, 3], [4–6]
    cleaned = re.sub(r"\[\d+(?:\s*[–-]\s*\d+)?(?:\s*,\s*\d+(?:\s*[–-]\s*\d+)?)*\]", " ", cleaned)
    cleaned = re.sub(r"[*_`#>|]", " ", cleaned)
    return len(re.findall(r"[A-Za-z0-9]+(?:[.,'’–-][A-Za-z0-9]+)*", cleaned))


def _split_markdown_sections(text: str) -> list[dict[str, Any]]:
    """Split a Markdown document into top-level sections by ## headings (or H1 # References)."""
    lines, _ = strip_fenced_code_and_track(text)
    sections: list[dict[str, Any]] = []
    cur_heading = "__PREAMBLE__"
    cur_lines: list[tuple[int, str]] = []

    for lineno, line in lines:
        m = re.match(r"^##\s+(.+?)\s*$", line)
        m_h1_ref = re.match(r"^#\s+(References|Bibliography)\s*$", line, re.IGNORECASE)
        if (m and not line.startswith("###")) or m_h1_ref:
            sections.append({"heading": cur_heading, "lines": cur_lines})
            cur_heading = (m.group(1) if m else m_h1_ref.group(1)).strip()  # type: ignore[union-attr]
            cur_lines = []
        else:
            cur_lines.append((lineno, line))
    sections.append({"heading": cur_heading, "lines": cur_lines})
    return sections


def _classify_section(heading: str) -> str:
    h = heading.lower().strip()
    if h == "__preamble__":
        return "preamble"
    # Check specific backmatter / companion summaries BEFORE generic 'summary' -> abstract
    if re.search(
        r"\b(reporting summary|acknowledgements?|author contributions?|competing interests?|"
        r"data availability|code availability|ethics|funding|inclusion and ethics|peer review information)\b",
        h,
    ):
        return "backmatter"
    if re.search(r"\b(author summary|one-sentence summary|significance statement|highlights|etoc)\b", h):
        return "companion_summary"
    if re.search(r"\b(abstract|summary)\b", h):
        return "abstract"
    if re.search(r"\b(introduction|background)\b", h):
        return "intro"
    if re.search(r"\b(main|results?\s+and\s+discussion|results)\b", h):
        return "results"
    if re.search(r"\b(discussion|conclusions?|limitations of the study)\b", h):
        return "discussion"
    if re.search(r"\b(methods|online methods|star methods|materials and methods)\b", h):
        return "methods"
    if re.search(r"\b(figure legends?|legends|extended data figure legends?)\b", h):
        return "legends"
    if re.search(r"\b(references|bibliography)\b", h):
        return "references"
    return "other"


def _extract_prose_only(lines: list[tuple[int, str]], placeholder_lines: set[int]) -> str:
    """Keep body prose paragraphs; drop placeholder specs, images, tables, headings, and full captions."""
    out: list[str] = []
    in_caption = False
    for lineno, line in lines:
        if lineno in placeholder_lines:
            in_caption = False
            continue
        s = line.strip()
        if not s:
            in_caption = False
            out.append("")
            continue
        if s.startswith("#") or s.startswith("|") or s.startswith("![") or re.fullmatch(r"[-*_]{3,}", s):
            in_caption = False
            continue
        if CAPTION_START_RE.match(s):
            in_caption = True
            continue
        if in_caption:
            # Skip wrapped continuation lines of inline captions
            continue
        out.append(line)
    return "\n".join(out)


def _extract_legends(text: str, placeholders: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract (main_legends, ed_legends) from captions and FIGURE-PLACEHOLDER blocks."""
    main_legends: list[dict[str, Any]] = []
    ed_legends: list[dict[str, Any]] = []
    lines, _ = strip_fenced_code_and_track(text)
    _, ph_lines, _ = extract_figure_placeholders(text, "")

    i = 0
    while i < len(lines):
        lineno, line = lines[i]
        if lineno in ph_lines:
            i += 1
            continue
        s = line.strip()
        m_main = re.match(r"^\*\*(Fig\.?\s*\d+|Figure\s*\d+)\s*(?:\||\.|:)", s)
        m_ed = re.match(r"^\*\*(Extended Data Fig(?:ure)?\.?\s*\d+)\s*(?:\||\.|:)", s, re.IGNORECASE)
        if m_main or m_ed:
            is_ed = bool(m_ed)
            label = (m_ed or m_main).group(1)  # type: ignore[union-attr]
            para = [s]
            j = i + 1
            while j < len(lines) and lines[j][0] not in ph_lines:
                nxt = lines[j][1].strip()
                if not nxt:
                    # Allow single blank line if next paragraph starts with bold panel letter (**a**,)
                    if j + 1 < len(lines) and re.match(r"^\*\*[a-zA-Z]\*\*[.,:\s]", lines[j + 1][1].strip()):
                        j += 1
                        continue
                    break
                if nxt.startswith(("#", "![", "<!--")) or CAPTION_START_RE.match(nxt):
                    break
                para.append(nxt)
                j += 1
            entry = {"label": label, "words": _count_words(" ".join(para)), "line": lineno, "source": "caption"}
            (ed_legends if is_ed else main_legends).append(entry)
            i = j
            continue
        i += 1

    for ph in placeholders:
        combined = " ".join(x for x in (ph.get("title", ""), ph.get("draft_legend", "")) if x).strip()
        if not combined:
            continue
        if re.match(r"^(?:Fig\.?|Figure)\s*\d+$", ph["label"], re.IGNORECASE):
            main_legends.append({
                "label": ph["label"],
                "words": _count_words(combined),
                "line": ph["start_line"],
                "source": "placeholder",
            })
        elif re.match(r"^Extended Data Fig(?:ure)?\.?\s*\d+$", ph["label"], re.IGNORECASE):
            ed_legends.append({
                "label": ph["label"],
                "words": _count_words(combined),
                "line": ph["start_line"],
                "source": "placeholder",
            })

    return main_legends, ed_legends


def _expand_num_list(spec: str, allow_s_prefix: bool = False) -> list[tuple[str, str]]:
    """Expand '1, 2 and 4', '1–3', '1a–c', 'S1–S3' into [(num_str, panel_letter_or_empty)]."""
    results: list[tuple[str, str]] = []
    # Split on commas or 'and'
    parts = re.split(r"\s*,\s*|\s+and\s+", spec.strip(), flags=re.IGNORECASE)
    for part in parts:
        part = part.strip()
        if not part:
            continue
        # Range of numbers like 1–3 or S1–S3
        m_rng = re.fullmatch(r"([sS]?)(\d+)\s*[–-]\s*([sS]?)(\d+)", part)
        if m_rng:
            a, b = int(m_rng.group(2)), int(m_rng.group(4))
            if a <= b and (b - a) <= 50:
                for n in range(a, b + 1):
                    results.append((str(n), ""))
            continue
        # Single number with optional panel range/letters like 2a, 2a–c, 2a,b
        m_single = re.fullmatch(r"([sS]?)(\d+)([a-zA-Z](?:\s*[–-]\s*[a-zA-Z])?)?", part)
        if m_single:
            num = m_single.group(2)
            p_raw = m_single.group(3) or ""
            if p_raw:
                for pl in _expand_panel_letters(p_raw):
                    results.append((num, pl))
            else:
                results.append((num, ""))
    return results


def _collect_defined_anchors(
    texts: list[tuple[str, str]], placeholders: list[dict[str, Any]]
) -> tuple[dict[str, set[str]], dict[tuple[str, str], set[str]]]:
    """Return (anchors_by_bucket, placeholder_panels_by_(bucket, num))."""
    anchors: dict[str, set[str]] = {
        "fig": set(),
        "ed_fig": set(),
        "supp_fig": set(),
        "table": set(),
        "ed_table": set(),
        "supp_table": set(),
        "supp_note": set(),
    }
    ph_panels: dict[tuple[str, str], set[str]] = {}

    for ph in placeholders:
        lbl = ph["label"].strip()
        m_ed = re.match(r"^Extended Data Fig(?:ure)?\.?\s*(\d+)\b", lbl, re.IGNORECASE)
        m_sf = re.match(r"^(?:Supplementary Fig(?:ure)?\.?\s*[sS]?|Fig(?:ure)?\.?\s*[sS])(\d+)\b", lbl, re.IGNORECASE)
        m_plos_f = re.match(r"^[sS](\d+)\s+Fig\b", lbl, re.IGNORECASE)
        m_f = re.match(r"^Fig(?:ure)?\.?\s*(\d+)\b", lbl, re.IGNORECASE)
        bucket, num = None, None
        if m_ed:
            bucket, num = "ed_fig", m_ed.group(1)
        elif m_sf:
            bucket, num = "supp_fig", m_sf.group(1)
        elif m_plos_f:
            bucket, num = "supp_fig", m_plos_f.group(1)
        elif m_f:
            bucket, num = "fig", m_f.group(1)
        if bucket and num:
            anchors[bucket].add(num)
            if ph.get("panels"):
                ph_panels[(bucket, num)] = set(ph["panels"])

    for _, text in texts:
        lines, _ = strip_fenced_code_and_track(text)
        in_refs = False
        for _, line in lines:
            if REF_HEADING_RE.match(line):
                in_refs = True
                continue
            if in_refs and re.match(r"^#{1,2}\s+", line):
                in_refs = False
            if in_refs:
                continue
            s = line.strip()
            for pat, bucket in [
                (r"(?:^#+\s*|^\*\*|!\[)Extended Data Fig(?:ure)?\.?\s*(\d+)\b", "ed_fig"),
                (r"(?:^#+\s*|^\*\*|!\[)(?:Supplementary Fig(?:ure)?\.?\s*[sS]?|Fig(?:ure)?\.?\s*[sS])(\d+)\b", "supp_fig"),
                (r"(?:^#+\s*|^\*\*|!\[)[sS](\d+)\s+Fig\b", "supp_fig"),
                (r"(?:^#+\s*|^\*\*|!\[)Fig(?:ure)?\.?\s*(\d+)\b", "fig"),
                (r"(?:^#+\s*|^\*\*)Extended Data Table\s*(\d+)\b", "ed_table"),
                (r"(?:^#+\s*|^\*\*)(?:Supplementary Table\s*[sS]?|Table\s*[sS])(\d+)\b", "supp_table"),
                (r"(?:^#+\s*|^\*\*)[sS](\d+)\s+Table\b", "supp_table"),
                (r"(?:^#+\s*|^\*\*)Table\s*(\d+)\b", "table"),
                (r"(?:^#+\s*|^\*\*)(?:Supplementary Note\s*[sS]?|Note\s*[sS])(\d+)\b", "supp_note"),
                (r"(?:^#+\s*|^\*\*)[sS](\d+)\s+Text\b", "supp_note"),
            ]:
                for m in re.finditer(pat, s, re.IGNORECASE):
                    anchors[bucket].add(m.group(1))
    return anchors, ph_panels


def _collect_cited_anchors(
    text: str, placeholder_lines: set[int]
) -> tuple[dict[str, set[str]], dict[tuple[str, str], set[str]]]:
    """Extract all cited display items & panel letters outside References/code/placeholder specs."""
    cited: dict[str, set[str]] = {
        "fig": set(),
        "ed_fig": set(),
        "supp_fig": set(),
        "table": set(),
        "ed_table": set(),
        "supp_table": set(),
        "supp_note": set(),
    }
    cited_panels: dict[tuple[str, str], set[str]] = collections.defaultdict(set)
    lines, _ = strip_fenced_code_and_track(text)
    in_refs = False
    num_list_re = r"([sS]?\d+(?:[a-zA-Z](?:\s*[–-]\s*[a-zA-Z])?)?(?:\s*[–-]\s*[sS]?\d+)?(?:\s*(?:,|and)\s*[sS]?\d+(?:[a-zA-Z](?:\s*[–-]\s*[a-zA-Z])?)?(?:\s*[–-]\s*[sS]?\d+)?)*)"

    for lineno, line in lines:
        if lineno in placeholder_lines:
            continue
        if REF_HEADING_RE.match(line):
            in_refs = True
            continue
        if in_refs and re.match(r"^#{1,2}\s+", line):
            in_refs = False
        if in_refs:
            continue
        s = line.strip()
        if s.startswith(("#", "![")):
            continue
        # For inline captions, strip only the caption's own opening anchor (**Fig. 1 |) so internal cross-refs are still audited
        work = re.sub(r"^\*\*(?:Extended Data\s+|Supplementary\s+)?(?:Fig(?:ure)?\.?|Table)\s*S?\d+\s*(?:\||\.|:)", "", line, flags=re.IGNORECASE)
        masked, _ = _mask_spans(work)

        for pat, bucket in [
            (rf"\bExtended Data Fig(?:ure)?s?\.?\s+{num_list_re}", "ed_fig"),
            (rf"\bExtended Data Tables?\s+{num_list_re}", "ed_table"),
            (rf"\bSupplementary Fig(?:ure)?s?\.?\s+{num_list_re}", "supp_fig"),
            (rf"\bFig(?:ure)?s?\.?\s+(S\d+(?:[a-zA-Z](?:\s*[–-]\s*[a-zA-Z])?)?(?:\s*(?:,|–|-|and)\s*S?\d+[a-zA-Z]?)*)", "supp_fig"),
            (r"\bS(\d+)\s+Fig\b", "supp_fig"),
            (rf"\bSupplementary Tables?\s+{num_list_re}", "supp_table"),
            (r"\bTables?\s+(S\d+(?:\s*(?:,|–|-|and)\s*S?\d+)*)", "supp_table"),
            (r"\bS(\d+)\s+Table\b", "supp_table"),
            (rf"\bSupplementary Notes?\s+{num_list_re}", "supp_note"),
            (r"\bNotes?\s+(S\d+(?:\s*(?:,|–|-|and)\s*S?\d+)*)", "supp_note"),
            (r"\bS(\d+)\s+Text\b", "supp_note"),
            (rf"\bFig(?:ure)?s?\.?\s+{num_list_re}", "fig"),
            (rf"\bTables?\s+{num_list_re}", "table"),
        ]:
            for m in re.finditer(pat, masked):
                for num, pl in _expand_num_list(m.group(1)):
                    cited[bucket].add(num)
                    if pl:
                        cited_panels[(bucket, num)].add(pl)
            masked = re.sub(pat, " ", masked)
    return cited, cited_panels


def _expand_citation_group(inner: str) -> list[int]:
    nums: list[int] = []
    for part in inner.split(","):
        part = part.strip()
        m_rng = re.fullmatch(r"(\d+)\s*[–-]\s*(\d+)", part)
        if m_rng:
            a, b = int(m_rng.group(1)), int(m_rng.group(2))
            if 1 <= a <= b and (b - a) <= 50:
                nums.extend(range(a, b + 1))
        elif re.fullmatch(r"\d+", part):
            v = int(part)
            if v >= 1:
                nums.append(v)
            else:
                return []  # [0] is an array index, not a bibliographic citation
    return nums


CITATION_NON_CITE_PREFIX_RE = re.compile(
    r"(?:[A-Za-z0-9_]|(?:CI|IQR|range|interval|set|in|∈|⊂|=|≈|≤|≥)\s*)$",
    re.IGNORECASE,
)


def _iter_citation_matches(line: str) -> list[tuple[int, int, str, list[int]]]:
    """Find genuine bracketed citation spans in a line, ignoring code, math, links, and intervals."""
    masked, _ = _mask_spans(line, mask_links=True, mask_urls=True, mask_code=True, mask_math=True)
    # Build index map from masked string is unnecessary if we work on masked and unmask, so return spans on masked
    out: list[tuple[int, int, str, list[int]]] = []
    for m in re.finditer(r"\[(\d+(?:\s*[–-]\s*\d+)?(?:\s*,\s*\d+(?:\s*[–-]\s*\d+)?)*)\]", masked):
        prefix = masked[: m.start()]
        if prefix and CITATION_NON_CITE_PREFIX_RE.search(prefix):
            continue
        nums = _expand_citation_group(m.group(1))
        if not nums:
            continue
        out.append((m.start(), m.end(), m.group(1), nums))
    return out


def _extract_numbered_citations(text: str) -> list[int]:
    """Extract numbered citations like [1], [2, 3], [4–6] outside References, code, math, and placeholders."""
    lines, _ = strip_fenced_code_and_track(text)
    _, ph_lines, _ = extract_figure_placeholders(text, "")
    in_refs = False
    found: list[int] = []
    for lineno, line in lines:
        if lineno in ph_lines:
            continue
        if REF_HEADING_RE.match(line):
            in_refs = True
            continue
        if in_refs and re.match(r"^#{1,2}\s+", line):
            in_refs = False
        if in_refs or re.match(r"^\s*\[\d+\]:", line):
            continue
        for _, _, _, nums in _iter_citation_matches(line):
            found.extend(nums)
    return found


def _extract_reference_ids(texts: list[tuple[str, str, bool]]) -> set[int]:
    """Extract defined reference numbers from (name, text, is_external_refs_file) tuples."""
    ids: set[int] = set()
    for _, text, is_ext_refs in texts:
        lines, _ = strip_fenced_code_and_track(text)
        has_refs_heading = any(REF_HEADING_RE.match(ln) for _, ln in lines)
        in_refs = is_ext_refs and not has_refs_heading
        for _, line in lines:
            if REF_HEADING_RE.match(line):
                in_refs = True
                continue
            if in_refs and re.match(r"^#{1,2}\s+", line) and not REF_HEADING_RE.match(line):
                in_refs = False
            if in_refs:
                m = re.match(r"^\s*(?:\[(\d+)\]|\*\*(\d+)\.\*\*|(\d+)\.)\s+\S", line)
                if m:
                    ids.add(int(m.group(1) or m.group(2) or m.group(3)))
    return ids


def _split_gfm_cells(row: str) -> list[str]:
    """Split a GFM table row respecting escaped pipes (\\|) and inline code spans."""
    s = row.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith(r"\|"):
        s = s[:-1]
    cells: list[str] = []
    cur: list[str] = []
    in_code = False
    i = 0
    while i < len(s):
        ch = s[i]
        if ch == "\\" and i + 1 < len(s) and s[i + 1] == "|" and not in_code:
            cur.append("|")
            i += 2
            continue
        if ch == "`":
            in_code = not in_code
            cur.append(ch)
            i += 1
            continue
        if ch == "|" and not in_code:
            cells.append("".join(cur))
            cur = []
            i += 1
            continue
        cur.append(ch)
        i += 1
    cells.append("".join(cur))
    return cells


def _check_gfm_tables(text: str) -> list[str]:
    issues: list[str] = []
    lines, _ = strip_fenced_code_and_track(text)
    i = 0
    while i < len(lines) - 1:
        ln, row = lines[i]
        sep_ln, nxt = lines[i + 1]
        if "|" in row and re.match(r"^\s*\|?[\s:-]+\|[\s|:-]*$", nxt):
            header_cols = len(_split_gfm_cells(row))
            sep_cols = len(_split_gfm_cells(nxt))
            if sep_cols != header_cols:
                issues.append(
                    f"Line {sep_ln}: GFM table separator has {sep_cols} columns (expected {header_cols} from header at line {ln})."
                )
            j = i + 2
            while j < len(lines) and "|" in lines[j][1] and lines[j][1].strip():
                data_cols = len(_split_gfm_cells(lines[j][1]))
                if data_cols != header_cols:
                    issues.append(
                        f"Line {lines[j][0]}: GFM table row has {data_cols} columns (expected {header_cols} from header at line {ln})."
                    )
                j += 1
            i = j
            continue
        i += 1
    return issues


def _compute_style_diagnostics(prose: str) -> dict[str, Any]:
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", prose)
    em_dashes = len(re.findall(r"—", cleaned))
    spaced_en_dashes = len(re.findall(r" – ", cleaned))

    # Split paragraphs/bullets first so unpunctuated lines don't merge into giant fake sentences
    sent_lengths: list[int] = []
    num_counts: list[int] = []
    high_paren_sents = 0
    for block in re.split(r"\n\s*\n+", cleaned):
        block = block.strip()
        if not block:
            continue
        protected = re.sub(
            r"\b(Fig|Figs|Eq|Ref|al|vs|e\.g|i\.e|Dr|Mr|Ms|No|St|spp|sp|approx|Ext|Suppl|Supplementary Fig)\.",
            r"\1<DOT>",
            block,
        )
        for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\"'*])", protected):
            s = s.replace("<DOT>", ".").strip()
            if not s:
                continue
            w = _count_words(s)
            if w < 3:
                continue
            sent_lengths.append(w)
            # Strip bracketed citations before counting inline statistics
            s_no_cite = re.sub(r"\[\d+(?:\s*[–-]\s*\d+)?(?:\s*,\s*\d+(?:\s*[–-]\s*\d+)?)*\]", " ", s)
            nums = re.findall(r"(?<![A-Za-z0-9_])\d+(?:,\d{3})*(?:\.\d+)?(?:%|×\s*10\^?-?\d+|e[+-]?\d+)?", s_no_cite)
            num_counts.append(len(nums))
            if len(re.findall(r"\([^)]{3,}\)", s)) >= 3:
                high_paren_sents += 1

    mean_len = round(sum(sent_lengths) / len(sent_lengths), 1) if sent_lengths else 0.0
    max_len = max(sent_lengths) if sent_lengths else 0
    over_60w = sum(1 for w in sent_lengths if w > 60)
    pct_le_20w = round(100.0 * sum(1 for w in sent_lengths if w <= 20) / len(sent_lengths), 1) if sent_lengths else 0.0
    nums_per_sent = round(sum(num_counts) / len(num_counts), 2) if num_counts else 0.0

    choppy_triplets = 0
    run = 0
    for w in sent_lengths:
        if w <= 18:
            run += 1
            if run == 3:
                choppy_triplets += 1
        else:
            run = 0

    ai_hits: list[str] = []
    for pat in AI_TELL_PATTERNS:
        matches = re.findall(pat, cleaned, re.IGNORECASE)
        if matches:
            ai_hits.append(f"{matches[0]} ({len(matches)}x)")

    return {
        "sentence_count": len(sent_lengths),
        "mean_sentence_words": mean_len,
        "max_sentence_words": max_len,
        "sentences_over_60w": over_60w,
        "pct_sentences_le_20w": pct_le_20w,
        "choppy_le_18w_triplets": choppy_triplets,
        "nums_per_sentence": nums_per_sent,
        "high_paren_sentences_ge3": high_paren_sents,
        "prose_em_dashes": em_dashes,
        "prose_spaced_en_dashes": spaced_en_dashes,
        "ai_tell_hits": ai_hits,
    }


SUPERSCRIPT_MAP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")


def _extract_numeric_tokens(text: str, *, shelved_content_only: bool = False) -> collections.Counter[str]:
    """Extract normalized numeric tokens for conservation auditing.

    - Excludes ## References / # References bibliography sections
    - Excludes FIGURE-PLACEHOLDER design bullets (keeps only title + Draft legend)
    - Normalizes Unicode minus (− -> -) and superscript scientific notation (10⁻⁴ -> 1e-4)
    - When shelved_content_only=True, ignores SHELVED_RESULTS.md metadata headers
    """
    lines, _ = strip_fenced_code_and_track(text)
    _, ph_lines, legend_lines = extract_figure_placeholders(text, "")
    tokens: collections.Counter[str] = collections.Counter()
    in_refs = False
    in_shelved_meta = False

    for lineno, line in lines:
        if REF_HEADING_RE.match(line):
            in_refs = True
            continue
        if in_refs and re.match(r"^#{1,2}\s+", line):
            in_refs = False
        if in_refs:
            continue

        if lineno in ph_lines and lineno not in legend_lines:
            continue

        if shelved_content_only:
            if re.match(r"^##\s+\[[A-Z]+-\d+\]", line):
                in_shelved_meta = True
                continue
            if re.match(r"^###\s+Verbatim Shelved Content\b", line, re.IGNORECASE):
                in_shelved_meta = False
                continue
            if in_shelved_meta and re.match(r"^-\s+\*\*(?:Shelved On|Original Location|Category|Rationale|Associated)\b", line):
                continue

        # Normalize Unicode minus to ASCII minus and superscript exponents
        cleaned = line.replace("\u2212", "-").replace("\u2013", "–")
        cleaned = re.sub(
            r"(\d+(?:\.\d+)?)\s*[×xX]\s*10(?:\^?\{?([-+]?\d+)\}?|([⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+))",
            lambda m: f"{m.group(1)}e{(m.group(2) or m.group(3).translate(SUPERSCRIPT_MAP))}",
            cleaned,
        )
        cleaned = re.sub(
            r"(?<![A-Za-z0-9_.])10(?:\^\{?([-+]?\d+)\}?|([⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+))",
            lambda m: f"1e{(m.group(1) or m.group(2).translate(SUPERSCRIPT_MAP))}",
            cleaned,
        )
        # Strip image/link URLs
        cleaned = re.sub(r"(!?\[[^\]]*\])\([^)]+\)", r"\1", cleaned)
        # Strip bracketed numeric citations
        cleaned = re.sub(r"\[\d+(?:\s*[–-]\s*\d+)?(?:\s*,\s*\d+(?:\s*[–-]\s*\d+)?)*\]", " ", cleaned)
        # Strip singular and plural/range display-item numbers (Figs. 1 and 2, Tables S1–S3, etc.)
        cleaned = re.sub(
            r"\b(?:Extended Data\s+|Supplementary\s+)?(?:Fig(?:ure)?s?\.?|Tables?|Notes?)\s+"
            r"[sS]?\d+[a-z]?(?:\s*(?:,|–|-|and)\s*[sS]?\d+[a-z]?)*\b",
            " ",
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(r"\bS\d+\s+(?:Fig|Table|Text)\b", " ", cleaned, flags=re.IGNORECASE)
        for m in re.finditer(r"(?<![A-Za-z0-9_.])(-?\d+(?:,\d{3})*(?:\.\d+)?(?:[eE][+-]?\d+)?%?)", cleaned):
            tok = m.group(1).replace(",", "")
            tokens[tok] += 1
    return tokens


def _extract_template_placeholders(text: str) -> collections.Counter[str]:
    lines, _ = strip_fenced_code_and_track(text)
    counts: collections.Counter[str] = collections.Counter()
    for _, line in lines:
        masked, _ = _mask_spans(line, mask_links=False, mask_urls=False, mask_code=True, mask_math=True)
        counts.update(re.findall(r"\{\{[A-Za-z0-9_.:-]+\}\}", masked))
    return counts


def _check_malformed_template_tokens(text: str) -> bool:
    """Detect unmatched {{ or }} outside code fences, inline code, and LaTeX math."""
    lines, _ = strip_fenced_code_and_track(text)
    for _, line in lines:
        masked, _ = _mask_spans(line, mask_links=False, mask_urls=False, mask_code=True, mask_math=True)
        stripped = re.sub(r"\{\{[A-Za-z0-9_.:-]+\}\}", "", masked)
        if "{{" in stripped or "}}" in stripped:
            return True
    return False


def _has_own_references(text: str) -> bool:
    lines, _ = strip_fenced_code_and_track(text)
    return any(REF_HEADING_RE.match(ln) for _, ln in lines)


def run_preflight_analysis(
    draft_path: Path,
    supp_paths: list[Path],
    refs_path: Path | None,
    max_main_words: int = 0,
    max_abstract_words: int = 0,
    max_legend_words: int = 0,
    max_ed_legend_words: int = 0,
    spelling: str = "auto",
) -> dict[str, Any]:
    draft_text = read_text_utf8(draft_path)
    supp_texts = [(p.name, read_text_utf8(p)) for p in supp_paths if p.is_file()]
    refs_text = read_text_utf8(refs_path) if (refs_path and refs_path.is_file()) else None

    blockers: list[str] = []
    warnings: list[str] = []

    # 1. Code fences & GFM tables
    _, unclosed_draft = strip_fenced_code_and_track(draft_text)
    if unclosed_draft:
        blockers.append(f"{draft_path.name}: Unclosed Markdown code fence.")
    for issue in _check_gfm_tables(draft_text):
        blockers.append(f"{draft_path.name}: {issue}")
    for sname, stext in supp_texts:
        _, unclosed_s = strip_fenced_code_and_track(stext)
        if unclosed_s:
            blockers.append(f"{sname}: Unclosed Markdown code fence.")
        for issue in _check_gfm_tables(stext):
            blockers.append(f"{sname}: {issue}")

    # 2. Figure placeholders
    draft_phs, draft_ph_lines, _ = extract_figure_placeholders(draft_text, draft_path.name)
    all_phs = list(draft_phs)
    supp_ph_lines_map: dict[str, set[int]] = {}
    for sname, stext in supp_texts:
        sphs, sph_lines, _ = extract_figure_placeholders(stext, sname)
        all_phs.extend(sphs)
        supp_ph_lines_map[sname] = sph_lines
    for ph in all_phs:
        if ph.get("unclosed"):
            blockers.append(f"{ph['file']} line {ph['start_line']}: Unclosed FIGURE-PLACEHOLDER block for '{ph['label']}'.")

    # 3. Prose advisory / TODO leaks across draft, supplements, and refs (outside code fences & figure placeholders)
    draft_lines, _ = strip_fenced_code_and_track(draft_text)
    for fname, flines, fph_lines in (
        [(draft_path.name, draft_lines, draft_ph_lines)]
        + [(sn, strip_fenced_code_and_track(st)[0], supp_ph_lines_map[sn]) for sn, st in supp_texts]
        + ([(refs_path.name, strip_fenced_code_and_track(refs_text)[0], set())] if (refs_path and refs_text) else [])
    ):
        for lineno, line in flines:
            if lineno in fph_lines:
                continue
            masked, _ = _mask_spans(line, mask_links=False, mask_urls=True, mask_code=True, mask_math=True)
            m = PROSE_LEAK_RE.search(masked)
            if m:
                blockers.append(f"{fname} line {lineno}: Literal advisory/placeholder leak '{m.group(1)}'.")

    # 4. Template token syntax (safe with LaTeX math & code) & sibling *.template.md detection
    if _check_malformed_template_tokens(draft_text):
        blockers.append(f"{draft_path.name}: Malformed or unmatched '{{{{...}}}}' template token.")
    sibling_templates = [str(p) for p in draft_path.parent.glob(f"{draft_path.stem}.template.md")]
    if (draft_path.parent.parent / "src").is_dir():
        sibling_templates.extend(
            str(p) for p in (draft_path.parent.parent / "src").glob(f"**/{draft_path.stem}.template.md")
        )

    # 5. Cross-reference anchors & placeholder panel checks (draft + supplements)
    all_named_texts = [(draft_path.name, draft_text)] + supp_texts
    defined, ph_panels = _collect_defined_anchors(all_named_texts, all_phs)
    label_names = {
        "fig": "Fig.",
        "ed_fig": "Extended Data Fig.",
        "supp_fig": "Supplementary Fig.",
        "table": "Table",
        "ed_table": "Extended Data Table",
        "supp_table": "Supplementary Table",
        "supp_note": "Supplementary Note",
    }
    has_supp_files = len(supp_texts) > 0
    for fname, ftext, fph_lines in [(draft_path.name, draft_text, draft_ph_lines)] + [
        (sn, st, supp_ph_lines_map[sn]) for sn, st in supp_texts
    ]:
        cited, cited_panels = _collect_cited_anchors(ftext, fph_lines)
        for bucket, nums in cited.items():
            for num in sorted(nums, key=lambda x: int(x) if x.isdigit() else 9999):
                if num not in defined[bucket]:
                    if bucket in {"supp_fig", "supp_table", "supp_note"} and not has_supp_files:
                        warnings.append(
                            f"{fname}: '{label_names[bucket]} {num}' cited but no --supp file was provided to verify it."
                        )
                    elif defined[bucket] or bucket in {"fig", "ed_fig", "table", "ed_table", "supp_fig", "supp_table", "supp_note"}:
                        blockers.append(
                            f"{fname}: Cross-reference '{label_names[bucket]} {num}' has no matching anchor or FIGURE-PLACEHOLDER."
                        )
        # Panel-level check against FIGURE-PLACEHOLDERs declaring explicit panel lists
        for (bucket, num), pl_set in sorted(cited_panels.items()):
            if (bucket, num) in ph_panels:
                bad_panels = sorted(pl_set - ph_panels[(bucket, num)])
                if bad_panels:
                    blockers.append(
                        f"{fname}: '{label_names[bucket]} {num}' cites undefined panel(s) {bad_panels} "
                        f"(placeholder defines {sorted(ph_panels[(bucket, num)])})."
                    )

    # 6. Numbered citation integrity (including shared-bib Supplements)
    cited_refs = _extract_numbered_citations(draft_text)
    for _, stext in supp_texts:
        if not _has_own_references(stext):
            cited_refs.extend(_extract_numbered_citations(stext))
    ref_sources: list[tuple[str, str, bool]] = [(draft_path.name, draft_text, False)]
    if refs_path and refs_text is not None:
        ref_sources.append((refs_path.name, refs_text, True))
    defined_refs = _extract_reference_ids(ref_sources)
    if cited_refs and defined_refs:
        missing_refs = sorted(set(cited_refs) - defined_refs)
        orphaned_refs = sorted(defined_refs - set(cited_refs))
        if missing_refs:
            blockers.append(f"Cited reference number(s) missing from References: {missing_refs}.")
        if orphaned_refs:
            warnings.append(f"Orphaned reference number(s) not cited in draft/shared-bib Supplement: {orphaned_refs}.")
    elif cited_refs and not defined_refs:
        warnings.append(
            "Numbered citations found in prose but no References entries were parsed (pass --refs if external)."
        )

    # 7. Section word counts & active hard caps
    sections = _split_markdown_sections(draft_text)
    abstract_words = 0
    main_body_words = 0
    main_prose_chunks: list[str] = []
    spelling_prose_chunks: list[str] = []

    has_intro = any(_classify_section(s["heading"]) == "intro" for s in sections)
    has_abstract = any(_classify_section(s["heading"]) == "abstract" for s in sections)
    seen_post_body = False  # True once Methods, References, Legends, or Backmatter starts

    for sec in sections:
        role = _classify_section(sec["heading"])
        prose = _extract_prose_only(sec["lines"], draft_ph_lines)
        if role != "references" and prose.strip():
            spelling_prose_chunks.append(prose)

        if role in {"methods", "legends", "references", "backmatter"}:
            seen_post_body = True
            continue

        if role == "preamble":
            # Support unheaded Nature Summary+Intro immediately under # Title
            if not has_abstract and prose.strip():
                paras = [
                    p.strip()
                    for p in re.split(r"\n\s*\n", prose)
                    if p.strip() and not re.match(r"^\*\*(?:Authors?|Affiliations?|Correspondence|Keywords)\b", p.strip(), re.IGNORECASE)
                ]
                if len(paras) >= 2 and not has_intro:
                    abstract_words += _count_words(paras[0])
                    rest = "\n\n".join(paras[1:])
                    main_body_words += _count_words(rest)
                    main_prose_chunks.append(rest)
                elif len(paras) == 1:
                    abstract_words += _count_words(paras[0])
        elif role == "abstract":
            paras = [p.strip() for p in re.split(r"\n\s*\n", prose) if p.strip()]
            if paras:
                if len(paras) > 1 and not has_intro:
                    abstract_words += _count_words(paras[0])
                    intro_rest = "\n\n".join(paras[1:])
                    main_body_words += _count_words(intro_rest)
                    main_prose_chunks.append(intro_rest)
                else:
                    abstract_words += _count_words(prose)
        elif role in {"intro", "results", "discussion"}:
            main_body_words += _count_words(prose)
            main_prose_chunks.append(prose)
        elif role == "other" and not seen_post_body and prose.strip():
            # Declarative claim-based ## Results headings before Methods/References count as Main Body
            main_body_words += _count_words(prose)
            main_prose_chunks.append(prose)

    if max_abstract_words > 0 and abstract_words > max_abstract_words:
        blockers.append(f"Abstract word count ({abstract_words}) exceeds hard cap ({max_abstract_words}).")
    if max_main_words > 0 and main_body_words > max_main_words:
        blockers.append(f"Main body word count ({main_body_words}) exceeds hard cap ({max_main_words}).")

    main_legends, ed_legends = _extract_legends(draft_text, draft_phs)
    if max_legend_words > 0:
        for leg in main_legends:
            if leg["words"] > max_legend_words:
                blockers.append(
                    f"Legend '{leg['label']}' ({leg['words']}w, line {leg['line']}) exceeds hard cap ({max_legend_words}w)."
                )
    if max_ed_legend_words > 0:
        for leg in ed_legends:
            if leg["words"] > max_ed_legend_words:
                blockers.append(
                    f"Extended Data Legend '{leg['label']}' ({leg['words']}w, line {leg['line']}) exceeds hard cap ({max_ed_legend_words}w)."
                )

    # 8. UK/US spelling consistency across draft + non-ref supplements (masking inline code, URLs, proper nouns)
    for sn, stext in supp_texts:
        s_secs = _split_markdown_sections(stext)
        for sec in s_secs:
            if _classify_section(sec["heading"]) != "references":
                sp_prose = _extract_prose_only(sec["lines"], supp_ph_lines_map[sn])
                if sp_prose.strip():
                    spelling_prose_chunks.append(sp_prose)

    body_prose = "\n\n".join(main_prose_chunks) if main_prose_chunks else _extract_prose_only(draft_lines, draft_ph_lines)
    raw_spelling_prose = "\n\n".join(spelling_prose_chunks) if spelling_prose_chunks else body_prose
    cleaned_spelling_lines = []
    for ln in raw_spelling_prose.splitlines():
        m_ln, _ = _mask_spans(ln, mask_links=True, mask_urls=True, mask_code=True, mask_math=True)
        m_ln = PROPER_NOUN_SPELLING_EXEMPT_RE.sub(" ", m_ln)
        cleaned_spelling_lines.append(m_ln)
    spelling_prose = "\n".join(cleaned_spelling_lines)

    uk_hits: list[str] = []
    us_hits: list[str] = []
    for uk, us in UK_US_PAIRS:
        if re.search(rf"\b{uk}\b", spelling_prose, re.IGNORECASE):
            uk_hits.append(uk)
        if re.search(rf"\b{us}\b", spelling_prose, re.IGNORECASE):
            us_hits.append(us)
    if spelling == "uk" and us_hits:
        blockers.append(f"US spelling found under locked UK spelling: {sorted(set(us_hits))}.")
    elif spelling == "us" and uk_hits:
        blockers.append(f"UK spelling found under locked US spelling: {sorted(set(uk_hits))}.")
    elif spelling == "auto" and uk_hits and us_hits:
        blockers.append(
            f"Mixed UK/US spelling detected (UK: {sorted(set(uk_hits))[:5]}; US: {sorted(set(us_hits))[:5]})."
        )

    style_diag = _compute_style_diagnostics(body_prose)

    return {
        "draft": str(draft_path),
        "word_counts": {
            "abstract_words": abstract_words,
            "main_body_words": main_body_words,
            "legends": main_legends,
            "ed_legends": ed_legends,
        },
        "HARD_INVARIANTS": {
            "passed": len(blockers) == 0,
            "blocker_count": len(blockers),
            "blockers": blockers,
            "warnings": warnings,
        },
        "PLACEHOLDER_STATUS": {
            "pending_figure_placeholders": [
                {
                    "file": p["file"],
                    "label": p["label"],
                    "status": p["status"],
                    "line": p["start_line"],
                    "panels": p["panels"],
                }
                for p in all_phs
            ],
            "detected_template_sources": sibling_templates,
        },
        "STYLE_DIAGNOSTICS": style_diag,
    }


def _format_preflight_lines(res: dict[str, Any], header: str) -> list[str]:
    hi = res["HARD_INVARIANTS"]
    ps = res["PLACEHOLDER_STATUS"]
    sd = res["STYLE_DIAGNOSTICS"]
    wc = res["word_counts"]
    lines = [
        header,
        f"Words: Abstract={wc['abstract_words']}w | Main Body={wc['main_body_words']}w | Main Legends={len(wc['legends'])} | ED Legends={len(wc.get('ed_legends', []))}",
        f"HARD_INVARIANTS: {'PASS' if hi['passed'] else 'FAIL'} ({hi['blocker_count']} blocker(s), {len(hi['warnings'])} warning(s))",
    ]
    for b in hi["blockers"]:
        lines.append(f"  [BLOCKER] {b}")
    for w in hi["warnings"]:
        lines.append(f"  [WARN]    {w}")
    lines.append(f"PLACEHOLDER_STATUS: {len(ps['pending_figure_placeholders'])} pending figure placeholder(s)")
    for ph in ps["pending_figure_placeholders"]:
        lines.append(f"  - {ph['label']} ({ph['status']}) at {ph['file']}:{ph['line']} panels={ph['panels']}")
    if ps["detected_template_sources"]:
        lines.append(f"  - Detected sibling template source(s): {ps['detected_template_sources']}")
    lines.append(
        "STYLE_DIAGNOSTICS (Human-Only, Non-Blocking): "
        f"mean={sd['mean_sentence_words']}w, max={sd['max_sentence_words']}w, >60w={sd['sentences_over_60w']}, "
        f"<=20w={sd['pct_sentences_le_20w']}%, choppy_triplets={sd['choppy_le_18w_triplets']}, "
        f"nums/sent={sd['nums_per_sentence']}, em_dashes={sd['prose_em_dashes']}, spaced_en={sd['prose_spaced_en_dashes']}"
    )
    if sd["ai_tell_hits"]:
        lines.append(f"  - AI-tell hits (human triage): {', '.join(sd['ai_tell_hits'])}")
    return lines


def cmd_preflight(args: argparse.Namespace) -> int:
    draft = Path(args.draft).resolve()
    if not draft.is_file():
        print(f"ERROR: Draft file not found: {draft}", file=sys.stderr)
        return 1
    supps = [Path(p).resolve() for p in (args.supp or [])]
    refs = Path(args.refs).resolve() if args.refs else None
    res = run_preflight_analysis(
        draft,
        supps,
        refs,
        max_main_words=args.max_main_words,
        max_abstract_words=args.max_abstract_words,
        max_legend_words=args.max_legend_words,
        max_ed_legend_words=args.max_ed_legend_words,
        spelling=args.spelling,
    )
    emit(res, args.json, _format_preflight_lines(res, f"Preflight: {draft.name}"))
    return 0 if res["HARD_INVARIANTS"]["passed"] else 1


def _classify_filename_role(path: Path) -> str:
    stem = path.stem.lower()
    name = path.name.lower()
    if name in {"shelved_results.md", "cut_findings.md"}:
        return "shelved"
    if re.match(r"^(?:references|refs|bibliography)(?:[._-].*)?$", stem):
        return "refs"
    if re.match(r"^(?:supplementary|supplement|supp|si|extended_data|appendix)(?:[._-].*)?$", stem):
        return "supp"
    if name in {"cover_letter.md", "figure_spec.md", "numbers.json", "response_to_reviewers.md"} or path.suffix.lower() != ".md":
        return "companion"
    return "draft_candidate"


def cmd_audit_diff(args: argparse.Namespace) -> int:
    bk_dir = Path(args.before).resolve()
    manifest_path = bk_dir / "manifest.json"
    if not manifest_path.is_file():
        print(f"ERROR: Snapshot manifest not found: {manifest_path}", file=sys.stderr)
        return 1
    manifest = json.loads(read_text_utf8(manifest_path))

    after_dir = Path(args.after).resolve() if args.after else None
    before_nums: collections.Counter[str] = collections.Counter()
    after_nums: collections.Counter[str] = collections.Counter()
    before_tpl: collections.Counter[str] = collections.Counter()
    after_tpl: collections.Counter[str] = collections.Counter()

    draft_after: Path | None = Path(args.draft).resolve() if args.draft else None
    supp_after: list[Path] = [Path(p).resolve() for p in (args.supp or [])]
    refs_after: Path | None = Path(args.refs).resolve() if args.refs else None
    shelved_path: Path | None = Path(args.shelved).resolve() if args.shelved else None
    shelved_was_snapshotted = False
    shelved_before_nums: collections.Counter[str] = collections.Counter()
    shelved_after_nums: collections.Counter[str] = collections.Counter()
    shelved_before_tpl: collections.Counter[str] = collections.Counter()
    shelved_after_tpl: collections.Counter[str] = collections.Counter()
    tracked_live_paths: set[Path] = set()
    extra_warnings: list[str] = []

    for entry in manifest["files"]:
        orig = Path(entry["original_path"])
        live = (after_dir / orig.name) if (after_dir and after_dir.is_dir()) else orig
        tracked_live_paths.add(live.resolve())
        role = _classify_filename_role(orig)

        if shelved_path is not None and live.resolve() == shelved_path.resolve():
            role = "shelved"
        elif draft_after is not None and live.resolve() == draft_after.resolve():
            role = "draft"
        elif refs_after is not None and live.resolve() == refs_after.resolve():
            role = "refs"
        elif live.resolve() in {p.resolve() for p in supp_after}:
            role = "supp"

        before_text = read_text_utf8(bk_dir / entry["backup_rel"]) if entry["existed"] else ""
        after_text = read_text_utf8(live) if live.is_file() else ""

        if role == "shelved":
            shelved_was_snapshotted = True
            if shelved_path is None:
                shelved_path = live
            shelved_before_nums += _extract_numeric_tokens(before_text, shelved_content_only=True)
            shelved_after_nums += _extract_numeric_tokens(after_text, shelved_content_only=True)
            shelved_before_tpl += _extract_template_placeholders(before_text)
            shelved_after_tpl += _extract_template_placeholders(after_text)
            continue

        if role in {"refs", "companion"}:
            if role == "refs" and refs_after is None and live.is_file():
                refs_after = live
            continue

        if role == "supp":
            if live.is_file() and live.resolve() not in {p.resolve() for p in supp_after}:
                supp_after.append(live)
        elif role in {"draft", "draft_candidate"} and draft_after is None and live.is_file():
            draft_after = live

        before_nums += _extract_numeric_tokens(before_text)
        after_nums += _extract_numeric_tokens(after_text)
        before_tpl += _extract_template_placeholders(before_text)
        after_tpl += _extract_template_placeholders(after_text)

    # Include any newly created --supp files not present in the original snapshot
    for sp in supp_after:
        if sp.is_file() and sp.resolve() not in tracked_live_paths:
            stext = read_text_utf8(sp)
            after_nums += _extract_numeric_tokens(stext)
            after_tpl += _extract_template_placeholders(stext)

    # Handle SHELVED_RESULTS.md / legacy CUT_FINDINGS.md if not tracked in snapshot
    if not shelved_was_snapshotted:
        if shelved_path is None and draft_after is not None:
            for cand_name in ("SHELVED_RESULTS.md", "CUT_FINDINGS.md"):
                cand = draft_after.parent / cand_name
                if cand.is_file():
                    shelved_path = cand
                    break
        if shelved_path is not None and shelved_path.is_file():
            # Only treat unsnapshotted shelved file as newly created if mtime >= snapshot creation
            try:
                snap_dt = datetime.datetime.strptime(manifest["created_at"], "%Y-%m-%dT%H:%M:%SZ").replace(
                    tzinfo=datetime.timezone.utc
                )
                file_mtime = datetime.datetime.fromtimestamp(shelved_path.stat().st_mtime, tz=datetime.timezone.utc)
                if file_mtime >= snap_dt - datetime.timedelta(seconds=2):
                    stext = read_text_utf8(shelved_path)
                    shelved_after_nums = _extract_numeric_tokens(stext, shelved_content_only=True)
                    shelved_after_tpl = _extract_template_placeholders(stext)
                else:
                    extra_warnings.append(
                        f"'{shelved_path.name}' pre-dates snapshot and was not included in snapshot --files; "
                        "ignoring its historical numbers for conservation accounting."
                    )
            except Exception:
                pass

    newly_shelved_nums = shelved_after_nums - shelved_before_nums
    dropped_from_ms = before_nums - after_nums
    moved_to_shelved = dropped_from_ms & newly_shelved_nums
    unaccounted_drops = dropped_from_ms - newly_shelved_nums
    added_in_after = after_nums - before_nums

    newly_shelved_tpl = shelved_after_tpl - shelved_before_tpl
    dropped_tpl_raw = before_tpl - after_tpl
    moved_tpl_to_shelved = dropped_tpl_raw & newly_shelved_tpl
    unaccounted_dropped_tpl = dropped_tpl_raw - newly_shelved_tpl
    added_tpl = after_tpl - before_tpl

    if draft_after is None or not draft_after.is_file():
        print(
            "ERROR: Could not identify a live Markdown draft file for audit-diff. Pass --draft explicitly.",
            file=sys.stderr,
        )
        return 1

    preflight_res = run_preflight_analysis(
        draft_after,
        supp_after,
        refs_after,
        max_main_words=args.max_main_words,
        max_abstract_words=args.max_abstract_words,
        max_legend_words=args.max_legend_words,
        max_ed_legend_words=args.max_ed_legend_words,
        spelling=args.spelling,
    )
    preflight_res["HARD_INVARIANTS"]["warnings"].extend(extra_warnings)

    if unaccounted_dropped_tpl:
        preflight_res["HARD_INVARIANTS"]["blockers"].append(
            f"Dropped {{{{placeholder}}}} template tokens not accounted for in shelved archive: {dict(unaccounted_dropped_tpl)}."
        )
        preflight_res["HARD_INVARIANTS"]["blocker_count"] = len(preflight_res["HARD_INVARIANTS"]["blockers"])
        preflight_res["HARD_INVARIANTS"]["passed"] = False

    if args.strict_no_numeric_change and (unaccounted_drops or added_in_after or moved_to_shelved):
        preflight_res["HARD_INVARIANTS"]["blockers"].append(
            f"Strict zero-number-mutation violation: dropped={dict(dropped_from_ms)}, added={dict(added_in_after)}."
        )
        preflight_res["HARD_INVARIANTS"]["blocker_count"] = len(preflight_res["HARD_INVARIANTS"]["blockers"])
        preflight_res["HARD_INVARIANTS"]["passed"] = False

    result = {
        "before_snapshot": str(bk_dir),
        "draft_after": str(draft_after),
        "shelved_file": str(shelved_path) if shelved_path else None,
        "numeric_diff": {
            "unaccounted_dropped_tokens": dict(unaccounted_drops),
            "moved_to_shelved_tokens": dict(moved_to_shelved),
            "added_tokens": dict(added_in_after),
        },
        "template_placeholder_diff": {
            "dropped": dict(unaccounted_dropped_tpl),
            "moved_to_shelved": dict(moved_tpl_to_shelved),
            "added": dict(added_tpl),
        },
        "preflight": preflight_res,
        "passed": preflight_res["HARD_INVARIANTS"]["passed"],
    }

    lines = _format_preflight_lines(
        preflight_res,
        f"Audit-Diff: {'PASS' if result['passed'] else 'FAIL'} ({draft_after.name})",
    )
    lines.append(
        f"Numeric diff: unaccounted_drops={sum(unaccounted_drops.values())}, "
        f"moved_to_shelved={sum(moved_to_shelved.values())}, added={sum(added_in_after.values())}"
    )
    if unaccounted_drops:
        lines.append(f"  - Unaccounted dropped numbers: {dict(unaccounted_drops)}")
    if added_in_after:
        lines.append(f"  - Added numbers (verify against EXPERIMENT_LOG.md): {dict(added_in_after)}")
    emit(result, args.json, lines)
    return 0 if result["passed"] else 1


# ---------------------------------------------------------------------------
# Transactional Bijection-Verified Sequential Renumbering
# ---------------------------------------------------------------------------

def _compress_citation_nums(nums: list[int]) -> str:
    uniq = sorted(set(nums))
    if not uniq:
        return ""
    ranges: list[str] = []
    start = prev = uniq[0]
    for n in uniq[1:]:
        if n == prev + 1:
            prev = n
        else:
            ranges.append(f"{start}–{prev}" if prev - start >= 2 else (f"{start}, {prev}" if prev > start else f"{start}"))
            start = prev = n
    ranges.append(f"{start}–{prev}" if prev - start >= 2 else (f"{start}, {prev}" if prev > start else f"{start}"))
    return "[" + ", ".join(ranges) + "]"


def _split_inline_refs(text: str) -> tuple[str, str, str]:
    """Return (before_refs, refs_heading_and_body, after_refs)."""
    lines = text.splitlines(keepends=True)
    ref_start = None
    ref_end = len(lines)
    for i, ln in enumerate(lines):
        if ref_start is None and REF_HEADING_RE.match(ln):
            ref_start = i
        elif ref_start is not None and re.match(r"^#{1,2}\s+", ln) and not REF_HEADING_RE.match(ln):
            ref_end = i
            break
    if ref_start is None:
        return text, "", ""
    return "".join(lines[:ref_start]), "".join(lines[ref_start:ref_end]), "".join(lines[ref_end:])


def _parse_ref_entries(refs_text: str) -> tuple[str, dict[int, tuple[str, str]]]:
    """Parse numbered references; return (header, {id: (style, body_text)})."""
    lines = refs_text.splitlines()
    header_lines: list[str] = []
    entries: dict[int, tuple[str, list[str]]] = {}
    cur_id: int | None = None
    for ln in lines:
        m = re.match(r"^(\s*(?:\[(\d+)\]|\*\*(\d+)\.\*\*|(\d+)\.)\s+)(.*)$", ln)
        if m:
            num = int(m.group(2) or m.group(3) or m.group(4))
            style = "bracket" if m.group(2) else ("bold_dot" if m.group(3) else "dot")
            entries[num] = (style, [m.group(5)])
            cur_id = num
        elif cur_id is None:
            header_lines.append(ln)
        else:
            if ln.strip():
                entries[cur_id][1].append(ln)
    return "\n".join(header_lines), {k: (st, "\n".join(v)) for k, (st, v) in entries.items()}


def _rewrite_citations_in_prose(text: str, mapping: dict[int, int]) -> str:
    """Rewrite bracketed citations while protecting code fences, inline code, math, links, and intervals."""
    out_lines: list[str] = []
    in_fence = False
    fence_char = ""
    fence_len = 0
    for line in text.splitlines(keepends=True):
        mf = re.match(r"^\s*(`{3,}|~{3,})(.*)$", line)
        if mf:
            tok = mf.group(1)
            ch = tok[0]
            rest = mf.group(2)
            if not in_fence and not (ch == "`" and "`" in rest):
                in_fence, fence_char, fence_len = True, ch, len(tok)
                out_lines.append(line)
                continue
            elif in_fence and ch == fence_char and len(tok) >= fence_len and not rest.strip():
                in_fence, fence_char, fence_len = False, "", 0
                out_lines.append(line)
                continue
        if in_fence or re.match(r"^\s*\[\d+\]:", line):
            out_lines.append(line)
            continue

        masked, saved = _mask_spans(line, mask_links=True, mask_urls=True, mask_code=True, mask_math=True)

        def _repl(m: re.Match[str]) -> str:
            prefix = masked[: m.start()]
            if prefix and CITATION_NON_CITE_PREFIX_RE.search(prefix):
                return m.group(0)
            old_nums = _expand_citation_group(m.group(1))
            if not old_nums or any(n not in mapping for n in old_nums):
                return m.group(0)
            return _compress_citation_nums([mapping[n] for n in old_nums])

        rewritten = re.sub(
            r"\[(\d+(?:\s*[–-]\s*\d+)?(?:\s*,\s*\d+(?:\s*[–-]\s*\d+)?)*)\]",
            _repl,
            masked,
        )
        out_lines.append(_unmask_spans(rewritten, saved))
    return "".join(out_lines)


def _rewrite_display_mentions_in_text(
    text: str,
    pattern: str,
    mapping: dict[int, int],
    *,
    skip_refs: bool = True,
    s_prefix: bool = False,
) -> str:
    """Rewrite singular, plural, and range display-item mentions safely outside code fences & References."""
    out_lines: list[str] = []
    in_fence = False
    fence_char = ""
    fence_len = 0
    in_refs = False

    def _remap_list(num_spec: str) -> str:
        # Remap individual numbers and ranges while preserving delimiters/panel letters
        def _repl_part(pm: re.Match[str]) -> str:
            # Handle numeric range like 1–3
            if pm.group("r1") is not None:
                a, b = int(pm.group("r1")), int(pm.group("r2"))
                if a <= b and (b - a) <= 50:
                    mapped = [mapping.get(n, n) for n in range(a, b + 1)]
                    pfx = pm.group("sp1") or ("S" if s_prefix else "")
                    uniq = sorted(set(mapped))
                    if len(uniq) >= 3 and uniq == list(range(uniq[0], uniq[-1] + 1)):
                        return f"{pfx}{uniq[0]}–{pfx if pm.group('sp2') else ''}{uniq[-1]}"
                    return ", ".join(f"{pfx}{n}" for n in uniq)
            n = int(pm.group("n"))
            new_n = mapping.get(n, n)
            pfx = pm.group("sp") or ""
            panel = pm.group("panel") or ""
            return f"{pfx}{new_n}{panel}"

        tok_re = re.compile(
            r"(?P<sp1>[sS]?)(?P<r1>\d+)\s*[–-]\s*(?P<sp2>[sS]?)(?P<r2>\d+)"
            r"|(?P<sp>[sS]?)(?P<n>\d+)(?P<panel>[a-zA-Z](?:\s*[–-]\s*[a-zA-Z])?)?"
        )
        return tok_re.sub(_repl_part, num_spec)

    for line in text.splitlines(keepends=True):
        mf = re.match(r"^\s*(`{3,}|~{3,})(.*)$", line)
        if mf:
            tok = mf.group(1)
            ch = tok[0]
            rest = mf.group(2)
            if not in_fence and not (ch == "`" and "`" in rest):
                in_fence, fence_char, fence_len = True, ch, len(tok)
                out_lines.append(line)
                continue
            elif in_fence and ch == fence_char and len(tok) >= fence_len and not rest.strip():
                in_fence, fence_char, fence_len = False, "", 0
                out_lines.append(line)
                continue
        if in_fence:
            out_lines.append(line)
            continue
        if skip_refs:
            if REF_HEADING_RE.match(line):
                in_refs = True
                out_lines.append(line)
                continue
            if in_refs and re.match(r"^#{1,2}\s+", line):
                in_refs = False
            if in_refs:
                out_lines.append(line)
                continue

        masked, saved = _mask_spans(line, mask_links=True, mask_urls=True, mask_code=True, mask_math=True)
        rewritten = re.sub(
            pattern,
            lambda m: f"{m.group(1)}{_remap_list(m.group(2))}",
            masked,
        )
        out_lines.append(_unmask_spans(rewritten, saved))
    return "".join(out_lines)


def _reorder_supp_note_sections(stext: str) -> str:
    """Physically reorder consecutive ##/### Supplementary Note N blocks in ascending order."""
    lines = stext.splitlines(keepends=True)
    note_hdr_re = re.compile(r"^(#{2,3})\s+(?:Supplementary Note\s*[sS]?|Note\s*[sS])(\d+)\b", re.IGNORECASE)
    # Partition file into preamble, note blocks, and trailing non-note sections
    note_indices: list[tuple[int, int, int]] = []  # (line_idx, level, note_num)
    for idx, ln in enumerate(lines):
        m = note_hdr_re.match(ln)
        if m:
            note_indices.append((idx, len(m.group(1)), int(m.group(2))))
    if len(note_indices) < 2:
        return stext

    first_start = note_indices[0][0]
    base_level = note_indices[0][1]
    # Find end of last note block (next heading of <= base_level that is NOT a note heading)
    end_of_notes = len(lines)
    last_start = note_indices[-1][0]
    for idx in range(last_start + 1, len(lines)):
        mh = re.match(r"^(#+)\s+", lines[idx])
        if mh and len(mh.group(1)) <= base_level and not note_hdr_re.match(lines[idx]):
            end_of_notes = idx
            break

    # Only reorder if every heading of <= base_level between first_start and end_of_notes is a note heading
    blocks: list[tuple[int, str]] = []
    for k, (start_i, _, num) in enumerate(note_indices):
        stop_i = note_indices[k + 1][0] if k + 1 < len(note_indices) else end_of_notes
        blk = "".join(lines[start_i:stop_i])
        if not blk.endswith("\n\n"):
            blk = blk.rstrip("\n") + "\n\n"
        blocks.append((num, blk))

    blocks_sorted = sorted(blocks, key=lambda x: x[0])
    preamble = "".join(lines[:first_start])
    trailing = "".join(lines[end_of_notes:])
    rebuilt = preamble + "".join(b for _, b in blocks_sorted).rstrip("\n") + "\n"
    if trailing:
        rebuilt += "\n" + trailing.lstrip("\n")
    return rebuilt


def cmd_renumber(args: argparse.Namespace) -> int:
    if not (args.citations or args.supp_notes or args.figures or args.tables):
        print("ERROR: Specify at least one of --citations, --supp-notes, --figures, or --tables.", file=sys.stderr)
        return 1

    draft_path = Path(args.draft).resolve()
    if not draft_path.is_file():
        print(f"ERROR: Draft file not found: {draft_path}", file=sys.stderr)
        return 1
    supp_paths = [Path(p).resolve() for p in (args.supp or [])]
    refs_path = Path(args.refs).resolve() if args.refs else None

    # Transactional in-memory working buffer (all-or-nothing writes!)
    buffers: dict[Path, str] = {draft_path: read_text_utf8(draft_path)}
    for sp in supp_paths:
        if not sp.is_file():
            print(f"ERROR: Supplement file not found: {sp}", file=sys.stderr)
            return 1
        buffers[sp] = read_text_utf8(sp)
    if refs_path is not None:
        if not refs_path.is_file():
            print(f"ERROR: References file not found: {refs_path}", file=sys.stderr)
            return 1
        buffers[refs_path] = read_text_utf8(refs_path)

    changes: dict[str, Any] = {
        "dry_run": bool(args.dry_run),
        "citations": None,
        "supp_notes": None,
        "figures": None,
        "tables": None,
        "advisories": [],
    }

    # 1. Citations
    if args.citations:
        dtext = buffers[draft_path]
        before_refs, inline_refs, after_refs = _split_inline_refs(dtext)
        prose_for_scan = before_refs + "\n" + after_refs
        cited_order: list[int] = []
        for n in _extract_numbered_citations(prose_for_scan):
            if n not in cited_order:
                cited_order.append(n)

        if refs_path is not None:
            refs_header, ref_entries = _parse_ref_entries(buffers[refs_path])
            refs_in_draft = False
        elif inline_refs:
            refs_header, ref_entries = _parse_ref_entries(inline_refs)
            refs_in_draft = True
        else:
            print("ERROR: --citations requested but no References section or --refs file found.", file=sys.stderr)
            return 1

        missing = [n for n in cited_order if n not in ref_entries]
        if missing:
            print(f"ERROR: Cited reference(s) missing from bibliography: {missing}. Aborting.", file=sys.stderr)
            return 1

        new_order = list(cited_order) + [k for k in sorted(ref_entries) if k not in cited_order]
        mapping = {old_id: new_idx for new_idx, old_id in enumerate(new_order, start=1)}

        new_before = _rewrite_citations_in_prose(before_refs, mapping)
        new_after = _rewrite_citations_in_prose(after_refs, mapping)

        rebuilt_lines = [refs_header] if refs_header.strip() else []
        if rebuilt_lines and rebuilt_lines[-1] != "":
            rebuilt_lines.append("")
        for new_idx, old_id in enumerate(new_order, start=1):
            style, body_txt = ref_entries[old_id]
            prefix = f"[{new_idx}] " if style == "bracket" else (f"**{new_idx}.** " if style == "bold_dot" else f"{new_idx}. ")
            rebuilt_lines.append(f"{prefix}{body_txt}")
        new_refs_block = "\n".join(rebuilt_lines).rstrip() + "\n"

        if refs_in_draft:
            buffers[draft_path] = new_before + new_refs_block + ("\n" + new_after if new_after.strip() else "")
        else:
            # Preserve any stub ## References AND everything after it (e.g., ## Online Methods)!
            buffers[draft_path] = new_before + inline_refs + new_after
            buffers[refs_path] = new_refs_block

        skipped_indep_supps: list[str] = []
        updated_supps: list[str] = []
        for sp in supp_paths:
            stext = buffers[sp]
            if _has_own_references(stext):
                skipped_indep_supps.append(sp.name)
                continue
            scited = set(_extract_numbered_citations(stext))
            unmapped = sorted(scited - set(mapping))
            if unmapped:
                print(
                    f"ERROR: Shared-bib supplement {sp.name} cites unmapped reference IDs: {unmapped}. Aborting.",
                    file=sys.stderr,
                )
                return 1
            buffers[sp] = _rewrite_citations_in_prose(stext, mapping)
            updated_supps.append(sp.name)

        changes["citations"] = {
            "mapping": {str(k): v for k, v in mapping.items()},
            "updated_supplements": updated_supps,
            "skipped_independent_bib_supplements": skipped_indep_supps,
        }

    # 2. Supplementary Notes
    if args.supp_notes:
        if not supp_paths:
            print("ERROR: --supp-notes requires at least one --supp file.", file=sys.stderr)
            return 1
        dtext = buffers[draft_path]
        note_list_re = r"([sS]?\d+(?:\s*(?:,|–|-|and)\s*[sS]?\d+)*)"
        note_order: list[int] = []
        dlines, _ = strip_fenced_code_and_track(dtext)
        in_refs = False
        for _, ln in dlines:
            if REF_HEADING_RE.match(ln):
                in_refs = True
                continue
            if in_refs and re.match(r"^#{1,2}\s+", ln):
                in_refs = False
            if in_refs:
                continue
            masked, _ = _mask_spans(ln)
            for m in re.finditer(rf"\b(?:Supplementary Notes?|Notes?\s*S)\s*{note_list_re}", masked, re.IGNORECASE):
                for num_str, _ in _expand_num_list(m.group(1)):
                    n = int(num_str)
                    if n not in note_order:
                        note_order.append(n)

        defined_notes: set[int] = set()
        for sp in supp_paths:
            for _, ln in strip_fenced_code_and_track(buffers[sp])[0]:
                m = re.match(r"^(?:#{2,3}\s+|\*\*)(?:Supplementary Note\s*[sS]?|Note\s*[sS])(\d+)\b", ln.strip(), re.IGNORECASE)
                if m:
                    defined_notes.add(int(m.group(1)))

        missing_notes = [n for n in note_order if n not in defined_notes]
        if missing_notes:
            print(f"ERROR: Cited Supplementary Note(s) missing in --supp: {missing_notes}. Aborting.", file=sys.stderr)
            return 1

        full_order = list(note_order) + [n for n in sorted(defined_notes) if n not in note_order]
        note_map = {old_n: new_n for new_n, old_n in enumerate(full_order, start=1)}

        note_pat = rf"(\b(?:Supplementary Notes?|Notes?\s*S)\s*){note_list_re}"
        buffers[draft_path] = _rewrite_display_mentions_in_text(buffers[draft_path], note_pat, note_map, skip_refs=True)
        for sp in supp_paths:
            rewritten = _rewrite_display_mentions_in_text(buffers[sp], note_pat, note_map, skip_refs=True)
            buffers[sp] = _reorder_supp_note_sections(rewritten)
        changes["supp_notes"] = {"mapping": {str(k): v for k, v in note_map.items()}}

    # 3. Figures (Main Fig. N, Extended Data Fig. N, Supplementary Fig. N / Fig. SN)
    if args.figures:
        fig_results: dict[str, Any] = {}
        all_named = [(draft_path.name, buffers[draft_path])] + [(sp.name, buffers[sp]) for sp in supp_paths]
        all_phs = []
        for fn, ft in all_named:
            phs, _, _ = extract_figure_placeholders(ft, fn)
            all_phs.extend(phs)
        defined, _ = _collect_defined_anchors(all_named, all_phs)

        num_list_re = r"([sS]?\d+(?:[a-zA-Z](?:\s*[–-]\s*[a-zA-Z])?)?(?:\s*(?:,|–|-|and)\s*[sS]?\d+(?:[a-zA-Z](?:\s*[–-]\s*[a-zA-Z])?)?)*)"
        families = [
            ("ed_fig", "Extended Data Fig.", rf"(\bExtended Data Fig(?:ure)?s?\.?\s+){num_list_re}", False),
            ("supp_fig", "Supplementary Fig.", rf"(\bSupplementary Fig(?:ure)?s?\.?\s+){num_list_re}", False),
            ("fig", "Fig.", rf"((?<!Extended Data )(?<!Supplementary )\bFig(?:ure)?s?\.?\s+)(?!S\d){num_list_re}", False),
        ]
        # Scan order of first appearance in draft prose (outside placeholders & References)
        _, d_ph_lines, _ = extract_figure_placeholders(buffers[draft_path], draft_path.name)
        d_lines, _ = strip_fenced_code_and_track(buffers[draft_path])
        for bucket, label, pat, s_pfx in families:
            if not defined[bucket]:
                continue
            order: list[int] = []
            in_refs = False
            for lineno, ln in d_lines:
                if lineno in d_ph_lines:
                    continue
                if REF_HEADING_RE.match(ln):
                    in_refs = True
                    continue
                if in_refs and re.match(r"^#{1,2}\s+", ln):
                    in_refs = False
                if in_refs or ln.strip().startswith(("#", "![")) or CAPTION_START_RE.match(ln.strip()):
                    continue
                masked, _ = _mask_spans(ln)
                for m in re.finditer(pat, masked):
                    for num_str, _ in _expand_num_list(m.group(2)):
                        n = int(num_str)
                        if n not in order:
                            order.append(n)
            def_ints = sorted(int(x) for x in defined[bucket] if x.isdigit())
            missing = [n for n in order if n not in def_ints]
            if missing:
                print(f"ERROR: Cited {label} {missing} missing anchor definition. Aborting.", file=sys.stderr)
                return 1
            full = list(order) + [n for n in def_ints if n not in order]
            fmap = {old_n: new_n for new_n, old_n in enumerate(full, start=1)}
            if any(k != v for k, v in fmap.items()):
                for p in [draft_path] + supp_paths:
                    buffers[p] = _rewrite_display_mentions_in_text(buffers[p], pat, fmap, skip_refs=True, s_prefix=s_pfx)
                    if bucket == "supp_fig":
                        s_pat = r"(\bFig(?:ure)?s?\.?\s+)(S\d+(?:[a-zA-Z](?:\s*[–-]\s*[a-zA-Z])?)?(?:\s*(?:,|–|-|and)\s*S?\d+[a-zA-Z]?)*)"
                        buffers[p] = _rewrite_display_mentions_in_text(buffers[p], s_pat, fmap, skip_refs=True, s_prefix=True)
                if re.search(r"!\[[^\]]*\]\([^)]+\)", buffers[draft_path]):
                    changes["advisories"].append(
                        f"Renumbered {label} ({fmap}): check rendered image file paths (![...](...)) for filename sync."
                    )
            fig_results[bucket] = {str(k): v for k, v in fmap.items()}
        changes["figures"] = fig_results

    # 4. Tables (Main Table N, Extended Data Table N, Supplementary Table N / Table SN)
    if args.tables:
        tbl_results: dict[str, Any] = {}
        all_named = [(draft_path.name, buffers[draft_path])] + [(sp.name, buffers[sp]) for sp in supp_paths]
        defined, _ = _collect_defined_anchors(all_named, [])
        num_list_re = r"([sS]?\d+(?:\s*(?:,|–|-|and)\s*[sS]?\d+)*)"
        tfamilies = [
            ("ed_table", "Extended Data Table", rf"(\bExtended Data Tables?\s+){num_list_re}"),
            ("supp_table", "Supplementary Table", rf"(\bSupplementary Tables?\s+){num_list_re}"),
            ("table", "Table", rf"((?<!Extended Data )(?<!Supplementary )\bTables?\s+)(?!S\d){num_list_re}"),
        ]
        d_lines, _ = strip_fenced_code_and_track(buffers[draft_path])
        for bucket, label, pat in tfamilies:
            if not defined[bucket]:
                continue
            order = []
            in_refs = False
            for _, ln in d_lines:
                if REF_HEADING_RE.match(ln):
                    in_refs = True
                    continue
                if in_refs and re.match(r"^#{1,2}\s+", ln):
                    in_refs = False
                if in_refs or ln.strip().startswith("#") or CAPTION_START_RE.match(ln.strip()):
                    continue
                masked, _ = _mask_spans(ln)
                for m in re.finditer(pat, masked):
                    for num_str, _ in _expand_num_list(m.group(2)):
                        n = int(num_str)
                        if n not in order:
                            order.append(n)
            def_ints = sorted(int(x) for x in defined[bucket] if x.isdigit())
            missing = [n for n in order if n not in def_ints]
            if missing:
                print(f"ERROR: Cited {label} {missing} missing anchor definition. Aborting.", file=sys.stderr)
                return 1
            full = list(order) + [n for n in def_ints if n not in order]
            tmap = {old_n: new_n for new_n, old_n in enumerate(full, start=1)}
            if any(k != v for k, v in tmap.items()):
                for p in [draft_path] + supp_paths:
                    buffers[p] = _rewrite_display_mentions_in_text(buffers[p], pat, tmap, skip_refs=True)
                    if bucket == "supp_table":
                        st_pat = r"(\bTables?\s+)(S\d+(?:\s*(?:,|–|-|and)\s*S?\d+)*)"
                        buffers[p] = _rewrite_display_mentions_in_text(buffers[p], st_pat, tmap, skip_refs=True, s_prefix=True)
            tbl_results[bucket] = {str(k): v for k, v in tmap.items()}
        changes["tables"] = tbl_results

    # Commit all writes atomically ONLY after every validation passed
    if not args.dry_run:
        for path, content in buffers.items():
            write_text_atomic(path, content)

    lines = [f"Renumber {'(DRY RUN) ' if args.dry_run else ''}complete on {draft_path.name}."]
    if changes["citations"]:
        lines.append(f"  Citations remapped: {len(changes['citations']['mapping'])} entries.")
    if changes["supp_notes"]:
        lines.append(f"  Supplementary Notes remapped: {changes['supp_notes']['mapping']}")
    if changes["figures"]:
        lines.append(f"  Figures remapped: {changes['figures']}")
    if changes["tables"]:
        lines.append(f"  Tables remapped: {changes['tables']}")
    for adv in changes["advisories"]:
        lines.append(f"  [ADVISORY] {adv}")
    emit(changes, args.json, lines)
    return 0


# ---------------------------------------------------------------------------
# Round Archiving (collision-safe, skip empty, optional --keep-file)
# ---------------------------------------------------------------------------

def cmd_archive_round(args: argparse.Namespace) -> int:
    rdir = Path(args.reports_dir).resolve()
    if not rdir.is_dir():
        print(f"ERROR: Reports directory not found: {rdir}", file=sys.stderr)
        return 1
    keep_set = {Path(k).name for k in (args.keep_file or [])}
    to_move = sorted(p for p in rdir.glob("*.md") if p.is_file() and p.name not in keep_set)
    if not to_move:
        data = {"reports_dir": str(rdir), "archive_dir": None, "moved_files": [], "kept_files": sorted(keep_set)}
        emit(data, args.json, [f"No report/log files to archive in {rdir}."])
        return 0

    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")
    suffix = f"_{re.sub(r'[^A-Za-z0-9_-]+', '_', args.label)}" if args.label else ""
    hist_root = rdir / "history"
    base_name = f"round_{ts}{suffix}"
    dest = hist_root / base_name
    counter = 2
    while dest.exists():
        dest = hist_root / f"{base_name}_{counter}"
        counter += 1
    dest.mkdir(parents=True, exist_ok=False)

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
# CLI entrypoint
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Deterministic tooling for manuscript-studio.")
    sub = p.add_subparsers(dest="command", required=True)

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
    p_inv.add_argument("--json", action="store_true")
    p_inv.set_defaults(func=cmd_inventory)

    p_snap = sub.add_parser("snapshot", help="Create SHA-256-verified pre-edit snapshot.")
    p_snap.add_argument("--files", nargs="+", required=True)
    p_snap.add_argument("--out", required=True)
    p_snap.add_argument("--json", action="store_true")
    p_snap.set_defaults(func=cmd_snapshot)

    p_rest = sub.add_parser("restore", help="Restore files from a snapshot.")
    p_rest.add_argument("--backup", required=True)
    p_rest.add_argument("--dry-run", action="store_true")
    p_rest.add_argument("--json", action="store_true")
    p_rest.set_defaults(func=cmd_restore)

    p_pre = sub.add_parser("preflight", help="Run HARD_INVARIANTS, PLACEHOLDER_STATUS & STYLE_DIAGNOSTICS checks.")
    p_pre.add_argument("--draft", required=True)
    p_pre.add_argument("--supp", action="append", default=[])
    p_pre.add_argument("--refs")
    p_pre.add_argument("--max-main-words", type=int, default=0)
    p_pre.add_argument("--max-abstract-words", type=int, default=0)
    p_pre.add_argument("--max-legend-words", type=int, default=0)
    p_pre.add_argument("--max-ed-legend-words", type=int, default=0)
    p_pre.add_argument("--spelling", choices=["auto", "uk", "us"], default="auto")
    p_pre.add_argument("--json", action="store_true")
    p_pre.set_defaults(func=cmd_preflight)

    p_aud = sub.add_parser("audit-diff", help="Audit post-edit files against pre-edit snapshot + SHELVED_RESULTS.md.")
    p_aud.add_argument("--before", required=True, help="Snapshot backup directory.")
    p_aud.add_argument("--after", help="Optional override directory for edited files.")
    p_aud.add_argument("--draft", help="Explicit live draft path (overrides filename auto-detection).")
    p_aud.add_argument("--shelved", help="Path to SHELVED_RESULTS.md (or legacy CUT_FINDINGS.md).")
    p_aud.add_argument("--supp", action="append", default=[])
    p_aud.add_argument("--refs")
    p_aud.add_argument("--max-main-words", type=int, default=0)
    p_aud.add_argument("--max-abstract-words", type=int, default=0)
    p_aud.add_argument("--max-legend-words", type=int, default=0)
    p_aud.add_argument("--max-ed-legend-words", type=int, default=0)
    p_aud.add_argument("--spelling", choices=["auto", "uk", "us"], default="auto")
    p_aud.add_argument("--strict-no-numeric-change", action="store_true", help="Fail if any numeric token changed (polish-only mode).")
    p_aud.add_argument("--json", action="store_true")
    p_aud.set_defaults(func=cmd_audit_diff)

    p_ren = sub.add_parser("renumber", help="Transactional bijection-verified renumbering of citations, Supp Notes, figures & tables.")
    p_ren.add_argument("--draft", required=True)
    p_ren.add_argument("--supp", action="append", default=[])
    p_ren.add_argument("--refs")
    p_ren.add_argument("--citations", action="store_true")
    p_ren.add_argument("--supp-notes", action="store_true")
    p_ren.add_argument("--figures", action="store_true")
    p_ren.add_argument("--tables", action="store_true")
    p_ren.add_argument("--dry-run", action="store_true")
    p_ren.add_argument("--json", action="store_true")
    p_ren.set_defaults(func=cmd_renumber)

    p_arc = sub.add_parser("archive-round", help="Move completed round reports into manuscript_reports/history/.")
    p_arc.add_argument("--reports-dir", required=True)
    p_arc.add_argument("--label", default="")
    p_arc.add_argument("--keep-file", action="append", default=[], help="Filename(s) to keep active (e.g., DEFERRED_BACKLOG.md).")
    p_arc.add_argument("--json", action="store_true")
    p_arc.set_defaults(func=cmd_archive_round)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
