#!/usr/bin/env python3
"""report_tools.py — Zero-dependency deterministic tooling for manuscript-studio.

Subcommands:
  validate       Validate a specialist report against shared/references/report_contract.md
  inventory      Scan manuscript_reports/, check SHA-256 staleness, and detect conflicts
  snapshot       Save a SHA-256-verified pre-edit backup of manuscript files
  restore        Restore files from a snapshot after verifying backup SHA-256 hashes
  preflight      Audit Markdown manuscript (HARD_INVARIANTS vs PLACEHOLDER_STATUS vs STYLE_DIAGNOSTICS)
  audit-diff     Compare post-edit bundle against a snapshot (+ SHELVED_RESULTS.md conservation)
  renumber       Bijection-verified sequential renumbering of numbered citations & Supp Notes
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
# Lightweight YAML-subset frontmatter parser (stdlib only)
# ---------------------------------------------------------------------------

def parse_frontmatter(text: str) -> tuple[dict[str, Any] | None, str]:
    """Parse simple YAML frontmatter (scalars, string lists, 1-level maps)."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, text
    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        return None, text

    fm_lines = lines[1:end_idx]
    body = "\n".join(lines[end_idx + 1 :])
    data: dict[str, Any] = {}
    current_key: str | None = None
    current_mode: str | None = None  # "list" or "map"

    def _clean_scalar(raw: str) -> Any:
        # Strip inline comment outside quotes
        val = raw.strip()
        if not val:
            return ""
        if (val.startswith('"') and '"' in val[1:]) or (val.startswith("'") and "'" in val[1:]):
            q = val[0]
            end_q = val.find(q, 1)
            return val[1:end_q]
        if " #" in val:
            val = val.split(" #", 1)[0].strip()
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
        if indent == 0:
            if ":" not in raw_line:
                continue
            key, rest = raw_line.split(":", 1)
            key = key.strip()
            rest_s = rest.strip()
            if rest_s == "" or rest_s.startswith("#"):
                current_key = key
                current_mode = None
                data[key] = None
            elif rest_s.startswith("[") and rest_s.endswith("]"):
                inner = rest_s[1:-1].strip()
                data[key] = [_clean_scalar(x) for x in inner.split(",") if x.strip()] if inner else []
                current_key = None
                current_mode = None
            else:
                data[key] = _clean_scalar(rest_s)
                current_key = None
                current_mode = None
        else:
            if current_key is None:
                continue
            if stripped.startswith("- "):
                if current_mode is None:
                    data[current_key] = []
                    current_mode = "list"
                if isinstance(data[current_key], list):
                    data[current_key].append(_clean_scalar(stripped[2:]))
            elif ":" in stripped:
                if current_mode is None:
                    data[current_key] = {}
                    current_mode = "map"
                if isinstance(data[current_key], dict):
                    k, v = stripped.split(":", 1)
                    data[current_key][k.strip().strip('"').strip("'")] = _clean_scalar(v)

    return data, body


# ---------------------------------------------------------------------------
# Report parsing, validation & inventory
# ---------------------------------------------------------------------------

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

VALID_PRIORITIES = {"HIGH", "MEDIUM", "LOW"}
VALID_STATUSES = {"proposed", "approved", "rejected"}
VALID_SELF_REVIEW = {"PASSED", "PASSED_WITH_CAVEATS"}

CARD_HEADING_RE = re.compile(r"^###\s+\[([A-Z]{2,6}-\d{2,4})\]\s+(.+?)\s*$")
CARD_FIELD_RE = re.compile(r"^-\s+\*\*([^*:]+):\*\*\s*(.*)$")


def parse_report(path: Path) -> dict[str, Any]:
    text = read_text_utf8(path)
    fm, body = parse_frontmatter(text)
    errors: list[str] = []
    warnings: list[str] = []

    if fm is None:
        errors.append("Missing YAML frontmatter delimited by '---'.")
        fm = {}
    else:
        for k in REQUIRED_FM_KEYS:
            if k not in fm or fm[k] is None:
                errors.append(f"Missing required frontmatter key: '{k}'.")
        srs = fm.get("self_review_status")
        if srs is not None and srs not in VALID_SELF_REVIEW:
            errors.append(
                f"Invalid self_review_status '{srs}' (expected one of {sorted(VALID_SELF_REVIEW)})."
            )
        if "manuscript_files" in fm and not isinstance(fm["manuscript_files"], list):
            errors.append("Frontmatter 'manuscript_files' must be a YAML list.")
        if "manuscript_sha256" in fm and not isinstance(fm["manuscript_sha256"], dict):
            errors.append("Frontmatter 'manuscript_sha256' must be a YAML mapping of file -> sha256.")

    # Parse recommendation cards outside code fences
    cards: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    has_audit_log = False
    in_fence = False
    fence_char = ""
    current_card: dict[str, Any] | None = None
    current_field: str | None = None

    for lineno, line in enumerate(body.splitlines(), start=1):
        stripped = line.strip()
        m_fence = re.match(r"^(`{3,}|~{3,})", stripped)
        if m_fence:
            tok = m_fence.group(1)[0]
            if not in_fence:
                in_fence = True
                fence_char = tok
            elif tok == fence_char:
                in_fence = False
                fence_char = ""
            continue
        if in_fence:
            continue

        if re.match(r"^##\s+Self-Review Audit Log\b", line):
            has_audit_log = True
            current_card = None
            current_field = None
            continue

        if line.startswith("## ") and not line.startswith("### "):
            current_card = None
            current_field = None
            continue

        m_card = CARD_HEADING_RE.match(line)
        if m_card:
            rec_id, title = m_card.group(1), m_card.group(2)
            if rec_id in seen_ids:
                errors.append(f"Duplicate recommendation ID '{rec_id}'.")
            seen_ids.add(rec_id)
            current_card = {
                "id": rec_id,
                "title": title,
                "line": lineno,
                "fields": {},
            }
            cards.append(current_card)
            current_field = None
            continue

        if current_card is not None:
            m_field = CARD_FIELD_RE.match(line)
            if m_field:
                fname = m_field.group(1).strip()
                fval = m_field.group(2).strip()
                current_card["fields"][fname] = fval
                current_field = fname
            elif current_field and stripped and not line.startswith("### "):
                # Continuation line for multiline field value
                current_card["fields"][current_field] = (
                    current_card["fields"][current_field] + " " + stripped
                ).strip()

    if not has_audit_log:
        errors.append("Missing mandatory '## Self-Review Audit Log' section.")

    # Validate each card's fields
    for card in cards:
        cid = card["id"]
        fields = card["fields"]
        for req in REQUIRED_CARD_FIELDS:
            if req not in fields or not fields[req].strip():
                errors.append(f"[{cid}] Missing or empty required field: '{req}'.")
        prio = fields.get("Priority", "").strip("` ").upper()
        if prio and prio not in VALID_PRIORITIES:
            errors.append(f"[{cid}] Invalid Priority '{prio}' (expected HIGH|MEDIUM|LOW).")
        status = fields.get("Status", "").strip("` ").lower()
        if status and status not in VALID_STATUSES:
            errors.append(f"[{cid}] Invalid Status '{status}' (expected proposed|approved|rejected).")

    declared_count = fm.get("recommendation_count")
    if isinstance(declared_count, int) and declared_count != len(cards):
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
    # Normalize figure/table/section references for conflict grouping
    t = re.sub(r"\s+", " ", t)
    m_fig = re.search(r"\b(extended data fig\.?|supplementary fig\.?|fig\.?|figure)\s*(\d+[a-z]?)", t)
    if m_fig:
        kind = m_fig.group(1).replace("figure", "fig").rstrip(".")
        num = re.sub(r"[a-z]$", "", m_fig.group(2))
        return f"{kind} {num}"
    if "::" in t:
        _, right = t.split("::", 1)
        return right.strip()
    return t


def _opposing_categories(cat_a: str, cat_b: str, id_a: str, id_b: str) -> str | None:
    pref_a = id_a.split("-")[0]
    pref_b = id_b.split("-")[0]
    ca = cat_a.strip("` ").lower()
    cb = cat_b.strip("` ").lower()
    is_cut_a = pref_a == "CUT" or "cut" in ca or "remove" in ca or "prune" in ca or "bloat" in ca
    is_cut_b = pref_b == "CUT" or "cut" in cb or "remove" in cb or "prune" in cb or "bloat" in cb
    is_keep_a = pref_a in {"EXP", "RES", "LIT", "STR", "FIG"} and not is_cut_a
    is_keep_b = pref_b in {"EXP", "RES", "LIT", "STR", "FIG"} and not is_cut_b
    if (is_cut_a and is_keep_b) or (is_cut_b and is_keep_a):
        return "cut_vs_keep_or_expand"
    if (pref_a == "SCR" and is_cut_b) or (pref_b == "SCR" and is_cut_a):
        return "scrutinize_vs_cut"
    if pref_a != pref_b and {pref_a, pref_b} <= {"STR", "LIT", "EXP", "RES", "FIG", "SCR"}:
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
            "reports": [],
            "totals": {"proposed": 0, "approved": 0, "rejected": 0},
            "stale_reports": [],
            "conflicts": [],
            "polish_only_eligible": True,
        }
        emit(data, args.json, [f"No reports directory found at {rdir} (0 reports -> polish-only eligible)."])
        return 0

    skip_names = {"SYNTHESIS_PLAN.md", "EXPERIMENT_LOG.md", "IMPLEMENTATION_LOG.md"}
    report_paths = sorted(
        p for p in rdir.glob("*.md") if p.name not in skip_names and p.is_file()
    )

    # Build lookup of live manuscript hashes
    live_hashes: dict[str, str] = {}
    for mp in args.manuscript or []:
        p = Path(mp).resolve()
        if p.is_file():
            h = sha256_file(p)
            live_hashes[p.name] = h
            live_hashes[str(p)] = h

    reports_summary: list[dict[str, Any]] = []
    all_active_cards: list[dict[str, Any]] = []
    stale_reports: list[dict[str, Any]] = []
    totals = {"proposed": 0, "approved": 0, "rejected": 0}
    priorities = {"HIGH": 0, "MEDIUM": 0, "LOW": 0}

    for rp in report_paths:
        parsed = parse_report(rp)
        fm = parsed["frontmatter"]
        # Check staleness against manuscript files
        sha_map = fm.get("manuscript_sha256") if isinstance(fm.get("manuscript_sha256"), dict) else {}
        drifted_files: list[str] = []
        for fname, recorded_sha in sha_map.items():
            if not isinstance(recorded_sha, str) or len(recorded_sha) < 12:
                continue
            current_sha = live_hashes.get(fname) or live_hashes.get(Path(fname).name)
            if current_sha is None:
                cand = (rdir.parent / fname).resolve()
                if cand.is_file():
                    current_sha = sha256_file(cand)
            if current_sha and current_sha != recorded_sha:
                drifted_files.append(fname)
        if drifted_files:
            stale_reports.append({"report": rp.name, "changed_files": drifted_files})

        card_items = []
        for c in parsed["cards"]:
            st = c["fields"].get("Status", "proposed").strip("` ").lower()
            pr = c["fields"].get("Priority", "MEDIUM").strip("` ").upper()
            cat = c["fields"].get("Category", "").strip("` ")
            tgt = c["fields"].get("Target", "").strip("` ")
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
                "depends_on": c["fields"].get("Depends On", "none").strip("` "),
                "declared_conflicts": c["fields"].get("Potential Conflicts", "none").strip("` "),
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

    # Also capture explicitly declared conflicts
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
    return 0


# ---------------------------------------------------------------------------
# Snapshot & Restore
# ---------------------------------------------------------------------------

def cmd_snapshot(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).resolve()
    files_dir = out_dir / "files"
    files_dir.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        os.chmod(out_dir, 0o700)
        os.chmod(files_dir, 0o700)

    entries: list[dict[str, Any]] = []
    for idx, fstr in enumerate(args.files):
        src = Path(fstr).resolve()
        if src.is_file():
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
            })
        else:
            entries.append({
                "original_path": str(src),
                "basename": src.name,
                "backup_rel": None,
                "existed": False,
                "sha256": None,
                "size_bytes": 0,
            })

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

    # First verify every backup file SHA-256 before touching any live file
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
    ("behaviour", "behavior"),
    ("behavioural", "behavioral"),
    ("colour", "color"),
    ("coloured", "colored"),
    ("characterise", "characterize"),
    ("characterised", "characterized"),
    ("characterising", "characterizing"),
    ("favour", "favor"),
    ("favoured", "favored"),
    ("generalise", "generalize"),
    ("generalised", "generalized"),
    ("labelled", "labeled"),
    ("labelling", "labeling"),
    ("modelling", "modeling"),
    ("neighbour", "neighbor"),
    ("neighbouring", "neighboring"),
    ("normalise", "normalize"),
    ("normalised", "normalized"),
    ("normalising", "normalizing"),
    ("optimise", "optimize"),
    ("optimised", "optimized"),
    ("optimising", "optimizing"),
    ("organise", "organize"),
    ("organised", "organized"),
    ("prioritise", "prioritize"),
    ("recognise", "recognize"),
    ("standardise", "standardize"),
    ("standardised", "standardized"),
    ("summarise", "summarize"),
    ("summarised", "summarized"),
    ("visualise", "visualize"),
    ("visualised", "visualized"),
    ("visualising", "visualizing"),
    ("centre", "center"),
    ("centred", "centered"),
]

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
    r"(\[AUTHOR ADVISORY[^\]]*\]|\[TODO[^\]]*\]|\bFIXME\b|\bTBD\b)"
)


def strip_fenced_code_and_track(text: str) -> tuple[list[tuple[int, str]], bool]:
    """Return non-fenced lines with 1-based line numbers and unclosed-fence flag."""
    out: list[tuple[int, str]] = []
    in_fence = False
    fence_char = ""
    for i, line in enumerate(text.splitlines(), start=1):
        m = re.match(r"^\s*(`{3,}|~{3,})", line)
        if m:
            tok = m.group(1)[0]
            if not in_fence:
                in_fence = True
                fence_char = tok
            elif tok == fence_char:
                in_fence = False
                fence_char = ""
            continue
        if not in_fence:
            out.append((i, line))
    return out, in_fence


def extract_figure_placeholders(text: str, filename: str) -> tuple[list[dict[str, Any]], set[int]]:
    """Extract <!-- FIGURE-PLACEHOLDER: ... --> blocks and the line numbers they span."""
    placeholders: list[dict[str, Any]] = []
    placeholder_lines: set[int] = set()
    lines, _ = strip_fenced_code_and_track(text)
    active: dict[str, Any] | None = None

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
                    "draft_legend": "",
                    "raw_lines": [line],
                }
                placeholder_lines.add(lineno)
        else:
            placeholder_lines.add(lineno)
            active["end_line"] = lineno
            active["raw_lines"].append(line)
            m_panel = re.match(r"^\s*-\s+\*\*Panel\s+([a-zA-Z])\s*:?\*\*", line)
            if m_panel:
                active["panels"].append(m_panel.group(1).lower())
            m_leg = re.match(r"^\s*-\s+\*\*Draft legend\s*:?\*\*\s*(.+)$", line, re.IGNORECASE)
            if m_leg:
                active["draft_legend"] = m_leg.group(1).strip()
            if PLACEHOLDER_CLOSE_RE.search(line):
                placeholders.append(active)
                active = None

    if active is not None:
        active["unclosed"] = True
        placeholders.append(active)
    return placeholders, placeholder_lines


def _count_words(text: str) -> int:
    # Strip markdown links, inline code markers, emphasis symbols
    cleaned = re.sub(r"!\[[^\]]*\]\([^)]+\)", " ", text)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"[*_`#>|]", " ", cleaned)
    return len(re.findall(r"\b[\w'-]+\b", cleaned))


def _split_markdown_sections(text: str, placeholder_lines: set[int]) -> list[dict[str, Any]]:
    """Split a Markdown document into top-level sections by ## headings."""
    lines, _ = strip_fenced_code_and_track(text)
    sections: list[dict[str, Any]] = []
    cur_heading = "__PREAMBLE__"
    cur_lines: list[tuple[int, str]] = []

    for lineno, line in lines:
        m = re.match(r"^##\s+(.+?)\s*$", line)
        if m and not line.startswith("###"):
            sections.append({"heading": cur_heading, "lines": cur_lines})
            cur_heading = m.group(1).strip()
            cur_lines = []
        else:
            cur_lines.append((lineno, line))
    sections.append({"heading": cur_heading, "lines": cur_lines})
    return sections


def _classify_section(heading: str) -> str:
    h = heading.lower().strip()
    if h == "__preamble__":
        return "preamble"
    if re.search(r"\b(abstract|summary)\b", h):
        return "abstract"
    if re.search(r"\b(introduction|background)\b", h):
        return "intro"
    if re.search(r"\b(results?\s+and\s+discussion|results)\b", h):
        return "results"
    if re.search(r"\b(discussion|conclusions?)\b", h):
        return "discussion"
    if re.search(r"\b(methods|online methods|star methods|materials and methods)\b", h):
        return "methods"
    if re.search(r"\b(figure legends?|legends|extended data figure legends?)\b", h):
        return "legends"
    if re.search(r"\b(references|bibliography)\b", h):
        return "references"
    if re.search(r"\b(acknowledgements?|author contributions?|competing interests?|data availability|code availability|ethics|reporting summary)\b", h):
        return "backmatter"
    return "other"


def _extract_prose_only(lines: list[tuple[int, str]], placeholder_lines: set[int]) -> str:
    """Keep body prose paragraphs; drop placeholder specs, images, tables, headings, captions."""
    out: list[str] = []
    for lineno, line in lines:
        if lineno in placeholder_lines:
            continue
        s = line.strip()
        if not s:
            out.append("")
            continue
        if s.startswith("#") or s.startswith("|") or s.startswith("![") or s.startswith("---"):
            continue
        if re.match(r"^\*\*(?:Fig\.?|Figure|Extended Data Fig\.?|Supplementary Fig\.?|Table)\s+\S+\s*\|", s):
            continue
        out.append(line)
    return "\n".join(out)


def _extract_legends(text: str, placeholders: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Extract Main figure legends from bold caption blocks and FIGURE-PLACEHOLDER draft legends."""
    legends: list[dict[str, Any]] = []
    lines, _ = strip_fenced_code_and_track(text)
    _, ph_lines = extract_figure_placeholders(text, "")

    # 1. Inline/dedicated bold caption paragraphs: **Fig. N | ...**
    i = 0
    while i < len(lines):
        lineno, line = lines[i]
        if lineno in ph_lines:
            i += 1
            continue
        m = re.match(r"^\*\*(Fig\.?\s*\d+|Figure\s*\d+)\s*\|", line.strip())
        if m:
            label = m.group(1)
            para = [line.strip()]
            j = i + 1
            while j < len(lines) and lines[j][1].strip() and lines[j][0] not in ph_lines:
                if lines[j][1].strip().startswith(("#", "**Fig", "**Figure", "**Extended Data", "![", "<!--")):
                    break
                para.append(lines[j][1].strip())
                j += 1
            full = " ".join(para)
            legends.append({"label": label, "words": _count_words(full), "line": lineno, "source": "caption"})
            i = j
            continue
        i += 1

    # 2. Draft legends inside FIGURE-PLACEHOLDER blocks (Main Figs only)
    for ph in placeholders:
        if re.match(r"^(?:Fig\.?|Figure)\s*\d+$", ph["label"], re.IGNORECASE) and ph.get("draft_legend"):
            legends.append({
                "label": ph["label"],
                "words": _count_words(ph["draft_legend"]),
                "line": ph["start_line"],
                "source": "placeholder",
            })

    return legends


def _collect_defined_anchors(texts: list[tuple[str, str]], placeholders: list[dict[str, Any]]) -> dict[str, set[str]]:
    anchors: dict[str, set[str]] = {
        "fig": set(),
        "ed_fig": set(),
        "supp_fig": set(),
        "table": set(),
        "supp_table": set(),
        "supp_note": set(),
    }
    for ph in placeholders:
        lbl = ph["label"].strip()
        m = re.match(r"^(Extended Data Fig\.?|Supplementary Fig\.?|Fig\.?|Figure)\s*([S]?\d+)", lbl, re.IGNORECASE)
        if m:
            kind = m.group(1).lower()
            num = m.group(2).lstrip("S")
            if "extended" in kind:
                anchors["ed_fig"].add(num)
            elif "supplementary" in kind or m.group(2).startswith("S"):
                anchors["supp_fig"].add(num)
            else:
                anchors["fig"].add(num)

    for _, text in texts:
        lines, _ = strip_fenced_code_and_track(text)
        for _, line in lines:
            s = line.strip()
            for m in re.finditer(r"(?:^#+\s*|^\*\*|!\[)(Extended Data Fig(?:ure)?\.?)\s*(\d+)", s, re.IGNORECASE):
                anchors["ed_fig"].add(m.group(2))
            for m in re.finditer(r"(?:^#+\s*|^\*\*|!\[)(Supplementary Fig(?:ure)?\.?|Fig(?:ure)?\.?\s*S)\s*(\d+)", s, re.IGNORECASE):
                anchors["supp_fig"].add(m.group(2))
            for m in re.finditer(r"(?:^#+\s*|^\*\*|!\[)(?:Fig(?:ure)?\.?)\s*(\d+)\b", s, re.IGNORECASE):
                if not re.search(r"(?:Extended Data|Supplementary)\s+Fig", s[: m.start() + 20], re.IGNORECASE):
                    anchors["fig"].add(m.group(1))
            for m in re.finditer(r"(?:^#+\s*|^\*\*)(?:Supplementary Table|Table\s*S)\s*(\d+)", s, re.IGNORECASE):
                anchors["supp_table"].add(m.group(1))
            for m in re.finditer(r"(?:^#+\s*|^\*\*)Table\s*(\d+)\b", s, re.IGNORECASE):
                if not re.search(r"Supplementary\s+Table", s[: m.start() + 20], re.IGNORECASE):
                    anchors["table"].add(m.group(1))
            for m in re.finditer(r"(?:^#+\s*|^\*\*)(?:Supplementary Note|Note\s*S)\s*(\d+)\b", s, re.IGNORECASE):
                anchors["supp_note"].add(m.group(1))
    return anchors


def _collect_cited_anchors(text: str, placeholder_lines: set[int]) -> dict[str, set[str]]:
    cited: dict[str, set[str]] = {
        "fig": set(),
        "ed_fig": set(),
        "supp_fig": set(),
        "table": set(),
        "supp_table": set(),
        "supp_note": set(),
    }
    lines, _ = strip_fenced_code_and_track(text)
    for lineno, line in lines:
        if lineno in placeholder_lines:
            continue
        s = line.strip()
        if s.startswith(("#", "![")) or re.match(r"^\*\*(?:Fig|Figure|Extended Data|Supplementary|Table)\b", s):
            continue
        # Scan in order from most specific to general, blanking matched spans
        masked = line
        for pat, bucket in [
            (r"\bExtended Data Fig(?:ure)?s?\.?\s*(\d+)", "ed_fig"),
            (r"\bSupplementary Fig(?:ure)?s?\.?\s*(\d+)", "supp_fig"),
            (r"\bFig(?:ure)?s?\.?\s*S(\d+)", "supp_fig"),
            (r"\bSupplementary Tables?\s*(\d+)", "supp_table"),
            (r"\bTables?\s*S(\d+)", "supp_table"),
            (r"\bSupplementary Notes?\s*(\d+)", "supp_note"),
            (r"\bNotes?\s*S(\d+)", "supp_note"),
            (r"\bFig(?:ure)?s?\.?\s*(\d+)", "fig"),
            (r"\bTables?\s*(\d+)", "table"),
        ]:
            for m in re.finditer(pat, masked):
                cited[bucket].add(m.group(1))
            masked = re.sub(pat, " ", masked)
    return cited


def _expand_citation_group(inner: str) -> list[int]:
    nums: list[int] = []
    for part in inner.split(","):
        part = part.strip()
        m_rng = re.fullmatch(r"(\d+)\s*[–-]\s*(\d+)", part)
        if m_rng:
            a, b = int(m_rng.group(1)), int(m_rng.group(2))
            if a <= b and (b - a) <= 50:
                nums.extend(range(a, b + 1))
        elif re.fullmatch(r"\d+", part):
            nums.append(int(part))
    return nums


def _extract_numbered_citations(text: str) -> list[int]:
    """Extract numbered citations like [1], [2, 3], [4–6] outside References & code fences."""
    lines, _ = strip_fenced_code_and_track(text)
    in_refs = False
    found: list[int] = []
    for _, line in lines:
        if re.match(r"^##+\s+(?:References|Bibliography)\b", line, re.IGNORECASE):
            in_refs = True
            continue
        if in_refs and re.match(r"^##\s+", line):
            in_refs = False
        if in_refs:
            continue
        # Skip markdown links [text](url) and reference-style definitions [1]: url
        if re.match(r"^\s*\[\d+\]:", line):
            continue
        cleaned = re.sub(r"\[[^\]]+\]\([^)]+\)", " ", line)
        for m in re.finditer(r"\[(\d+(?:\s*[–-]\s*\d+)?(?:\s*,\s*\d+(?:\s*[–-]\s*\d+)?)*)\]", cleaned):
            found.extend(_expand_citation_group(m.group(1)))
    return found


def _extract_reference_ids(texts: list[str]) -> set[int]:
    ids: set[int] = set()
    for text in texts:
        lines, _ = strip_fenced_code_and_track(text)
        in_refs = False
        # Treat dedicated REFERENCES*.md as in_refs from line 1 if no ## References heading
        has_refs_heading = any(
            re.match(r"^##+\s+(?:References|Bibliography)\b", ln, re.IGNORECASE) for _, ln in lines
        )
        if not has_refs_heading:
            # Check if file looks like a standalone numbered reference list
            numbered_lines = sum(
                1 for _, ln in lines if re.match(r"^\s*(?:\[(\d+)\]|(\d+)\.)\s+\S", ln)
            )
            if numbered_lines >= 2:
                in_refs = True
        for _, line in lines:
            if re.match(r"^##+\s+(?:References|Bibliography)\b", line, re.IGNORECASE):
                in_refs = True
                continue
            if in_refs and re.match(r"^##\s+", line) and not re.match(
                r"^##\s+(?:References|Bibliography)\b", line, re.IGNORECASE
            ):
                in_refs = False
            if in_refs:
                m = re.match(r"^\s*(?:\[(\d+)\]|(\d+)\.)\s+\S", line)
                if m:
                    ids.add(int(m.group(1) or m.group(2)))
    return ids


def _check_gfm_tables(text: str) -> list[str]:
    issues: list[str] = []
    lines, _ = strip_fenced_code_and_track(text)
    i = 0
    while i < len(lines) - 1:
        ln, row = lines[i]
        _, nxt = lines[i + 1]
        if "|" in row and re.match(r"^\s*\|?[\s:-]+\|[\s|:-]*$", nxt):
            header_cols = len([c for c in row.strip().strip("|").split("|")])
            j = i + 2
            while j < len(lines) and "|" in lines[j][1] and lines[j][1].strip():
                data_cols = len([c for c in lines[j][1].strip().strip("|").split("|")])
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
    # Strip markdown emphasis/links for sentence splitting
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", prose)
    em_dashes = len(re.findall(r"—", cleaned))
    spaced_en_dashes = len(re.findall(r" – ", cleaned))

    # Split into approximate sentences
    protected = re.sub(r"\b(Fig|Figs|Eq|Ref|al|vs|e\.g|i\.e|Dr|Mr|Ms|No|St|Supplementary Fig)\.", r"\1<DOT>", cleaned)
    raw_sents = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\"'*])", protected)
    sent_lengths: list[int] = []
    num_counts: list[int] = []
    high_paren_sents = 0
    for s in raw_sents:
        s = s.replace("<DOT>", ".").strip()
        if not s:
            continue
        w = _count_words(s)
        if w < 3:
            continue
        sent_lengths.append(w)
        nums = re.findall(r"(?<![A-Za-z0-9_])\d+(?:\.\d+)?(?:%|×10\^?-?\d+|e[+-]?\d+)?", s)
        num_counts.append(len(nums))
        if len(re.findall(r"\([^)]{3,}\)", s)) >= 3:
            high_paren_sents += 1

    mean_len = round(sum(sent_lengths) / len(sent_lengths), 1) if sent_lengths else 0.0
    max_len = max(sent_lengths) if sent_lengths else 0
    over_60w = sum(1 for w in sent_lengths if w > 60)
    pct_le_20w = round(100.0 * sum(1 for w in sent_lengths if w <= 20) / len(sent_lengths), 1) if sent_lengths else 0.0
    nums_per_sent = round(sum(num_counts) / len(num_counts), 2) if num_counts else 0.0

    # Choppy <=18w triplets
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


def _extract_numeric_tokens(text: str) -> collections.Counter[str]:
    """Extract normalized numeric tokens for conservation auditing."""
    lines, _ = strip_fenced_code_and_track(text)
    _, ph_lines = extract_figure_placeholders(text, "")
    tokens: collections.Counter[str] = collections.Counter()
    for lineno, line in lines:
        # Include draft legend from placeholders, skip placeholder HTML comment header
        if PLACEHOLDER_OPEN_RE.search(line) or PLACEHOLDER_CLOSE_RE.search(line):
            continue
        # Remove markdown image/link URLs so path digits don't pollute stats
        cleaned = re.sub(r"(!?\[[^\]]*\])\([^)]+\)", r"\1", line)
        # Remove bracketed citations like [1], [2, 3], [4-6]
        cleaned = re.sub(r"\[\d+(?:\s*[–-]\s*\d+)?(?:\s*,\s*\d+(?:\s*[–-]\s*\d+)?)*\]", " ", cleaned)
        # Remove Fig./Table/Note anchor indices
        cleaned = re.sub(
            r"\b(?:Extended Data |Supplementary )?(?:Fig(?:ure)?s?\.?|Tables?|Notes?)\s*S?\d+[a-z]?\b",
            " ",
            cleaned,
            flags=re.IGNORECASE,
        )
        # Remove leading numbered reference list indices
        cleaned = re.sub(r"^\s*(?:\[\d+\]|\d+\.)\s+", " ", cleaned)
        for m in re.finditer(r"(?<![A-Za-z0-9_.])(-?\d+(?:,\d{3})*(?:\.\d+)?(?:[eE][+-]?\d+)?%?)", cleaned):
            tok = m.group(1).replace(",", "")
            tokens[tok] += 1
    return tokens


def _extract_template_placeholders(text: str) -> collections.Counter[str]:
    return collections.Counter(re.findall(r"\{\{[^{}\n]+\}\}", text))


def run_preflight_analysis(
    draft_path: Path,
    supp_paths: list[Path],
    refs_path: Path | None,
    max_main_words: int = 0,
    max_abstract_words: int = 0,
    max_legend_words: int = 0,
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
    draft_phs, draft_ph_lines = extract_figure_placeholders(draft_text, draft_path.name)
    all_phs = list(draft_phs)
    for sname, stext in supp_texts:
        sphs, _ = extract_figure_placeholders(stext, sname)
        all_phs.extend(sphs)
    for ph in all_phs:
        if ph.get("unclosed"):
            blockers.append(f"{ph['file']} line {ph['start_line']}: Unclosed FIGURE-PLACEHOLDER block for '{ph['label']}'.")

    # 3. Prose advisory / TODO leaks (outside code fences & figure placeholders)
    draft_lines, _ = strip_fenced_code_and_track(draft_text)
    for lineno, line in draft_lines:
        if lineno in draft_ph_lines:
            continue
        m = PROSE_LEAK_RE.search(line)
        if m:
            blockers.append(f"{draft_path.name} line {lineno}: Literal advisory/placeholder leak '{m.group(1)}'.")

    # 4. Template token syntax & sibling *.template.md detection
    cleaned_no_ph = re.sub(r"\{\{[^{}\n]+\}\}", "", draft_text)
    if "{{" in cleaned_no_ph or "}}" in cleaned_no_ph:
        blockers.append(f"{draft_path.name}: Malformed or unmatched '{{{{...}}}}' template token.")
    sibling_templates = [
        str(p) for p in draft_path.parent.glob(f"{draft_path.stem}.template.md")
    ] + [
        str(p) for p in (draft_path.parent.parent / "src").glob(f"**/{draft_path.stem}.template.md")
    ] if (draft_path.parent.parent / "src").is_dir() else [
        str(p) for p in draft_path.parent.glob(f"{draft_path.stem}.template.md")
    ]

    # 5. Cross-reference anchors
    all_named_texts = [(draft_path.name, draft_text)] + supp_texts
    defined = _collect_defined_anchors(all_named_texts, all_phs)
    cited = _collect_cited_anchors(draft_text, draft_ph_lines)
    label_names = {
        "fig": "Fig.",
        "ed_fig": "Extended Data Fig.",
        "supp_fig": "Supplementary Fig.",
        "table": "Table",
        "supp_table": "Supplementary Table",
        "supp_note": "Supplementary Note",
    }
    for bucket, nums in cited.items():
        for num in sorted(nums, key=lambda x: int(x) if x.isdigit() else 9999):
            if num not in defined[bucket]:
                # Only block if any anchor of that family is defined OR if a supp/main item is cited
                if defined[bucket] or bucket in {"fig", "table", "supp_note"}:
                    blockers.append(
                        f"{draft_path.name}: Cross-reference '{label_names[bucket]} {num}' has no matching anchor or FIGURE-PLACEHOLDER."
                    )

    # 6. Numbered citation integrity
    cited_refs = _extract_numbered_citations(draft_text)
    ref_sources = [draft_text] + ([refs_text] if refs_text else [])
    defined_refs = _extract_reference_ids(ref_sources)
    if cited_refs and defined_refs:
        missing_refs = sorted(set(cited_refs) - defined_refs)
        orphaned_refs = sorted(defined_refs - set(cited_refs))
        if missing_refs:
            blockers.append(f"Cited reference number(s) missing from References: {missing_refs}.")
        if orphaned_refs:
            warnings.append(f"Orphaned reference number(s) not cited in draft: {orphaned_refs}.")

    # 7. Section word counts & active hard caps
    sections = _split_markdown_sections(draft_text, draft_ph_lines)
    abstract_words = 0
    main_body_words = 0
    main_prose_chunks: list[str] = []
    spelling_prose_chunks: list[str] = []

    for sec in sections:
        role = _classify_section(sec["heading"])
        prose = _extract_prose_only(sec["lines"], draft_ph_lines)
        if role != "references" and prose.strip():
            spelling_prose_chunks.append(prose)
        if role == "abstract":
            paras = [p.strip() for p in re.split(r"\n\s*\n", prose) if p.strip()]
            if paras:
                # Handle Nature-style unheaded intro when Abstract section has >=2 paragraphs and no ## Introduction
                has_intro = any(_classify_section(s["heading"]) == "intro" for s in sections)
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

    if max_abstract_words > 0 and abstract_words > max_abstract_words:
        blockers.append(f"Abstract word count ({abstract_words}) exceeds hard cap ({max_abstract_words}).")
    if max_main_words > 0 and main_body_words > max_main_words:
        blockers.append(f"Main body word count ({main_body_words}) exceeds hard cap ({max_main_words}).")

    legends = _extract_legends(draft_text, draft_phs)
    if max_legend_words > 0:
        for leg in legends:
            if leg["words"] > max_legend_words:
                blockers.append(
                    f"Legend '{leg['label']}' ({leg['words']}w, line {leg['line']}) exceeds hard cap ({max_legend_words}w)."
                )

    # 8. UK/US spelling consistency (all non-reference author prose)
    body_prose = "\n\n".join(main_prose_chunks) if main_prose_chunks else _extract_prose_only(draft_lines, draft_ph_lines)
    spelling_prose = "\n\n".join(spelling_prose_chunks) if spelling_prose_chunks else body_prose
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
            "legends": legends,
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
        spelling=args.spelling,
    )
    hi = res["HARD_INVARIANTS"]
    ps = res["PLACEHOLDER_STATUS"]
    sd = res["STYLE_DIAGNOSTICS"]
    wc = res["word_counts"]
    lines = [
        f"Preflight: {draft.name}",
        f"Words: Abstract={wc['abstract_words']}w | Main Body={wc['main_body_words']}w | Legends={len(wc['legends'])}",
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
    emit(res, args.json, lines)
    return 0 if hi["passed"] else 1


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

    draft_after: Path | None = None
    supp_after: list[Path] = [Path(p).resolve() for p in (args.supp or [])]
    refs_after: Path | None = Path(args.refs).resolve() if args.refs else None
    shelved_path: Path | None = Path(args.shelved).resolve() if args.shelved else None
    shelved_before_nums: collections.Counter[str] = collections.Counter()
    shelved_after_nums: collections.Counter[str] = collections.Counter()

    for entry in manifest["files"]:
        orig = Path(entry["original_path"])
        live = (after_dir / orig.name) if (after_dir and after_dir.is_dir()) else orig
        bname_lower = orig.name.lower()
        is_shelved = bname_lower in {"shelved_results.md", "cut_findings.md"}
        if is_shelved and shelved_path is None:
            shelved_path = live

        before_text = read_text_utf8(bk_dir / entry["backup_rel"]) if entry["existed"] else ""
        after_text = read_text_utf8(live) if live.is_file() else ""

        if is_shelved:
            shelved_before_nums += _extract_numeric_tokens(before_text)
            shelved_after_nums += _extract_numeric_tokens(after_text)
            continue

        if draft_after is None and live.is_file() and not any(
            k in bname_lower for k in ("supp", "ref", "bib", "shelved", "cut_findings")
        ):
            draft_after = live
        elif "supp" in bname_lower and live.is_file() and live not in supp_after:
            supp_after.append(live)
        elif ("ref" in bname_lower or "bib" in bname_lower) and live.is_file() and refs_after is None:
            refs_after = live

        before_nums += _extract_numeric_tokens(before_text)
        after_nums += _extract_numeric_tokens(after_text)
        before_tpl += _extract_template_placeholders(before_text)
        after_tpl += _extract_template_placeholders(after_text)

    # Auto-detect SHELVED_RESULTS.md or legacy CUT_FINDINGS.md next to draft if not tracked in snapshot
    if shelved_path is None and draft_after is not None:
        for cand_name in ("SHELVED_RESULTS.md", "CUT_FINDINGS.md"):
            cand = draft_after.parent / cand_name
            if cand.is_file():
                shelved_path = cand
                shelved_after_nums = _extract_numeric_tokens(read_text_utf8(cand))
                break
    elif shelved_path is not None and shelved_path.is_file() and not shelved_after_nums:
        shelved_after_nums = _extract_numeric_tokens(read_text_utf8(shelved_path))

    newly_shelved_nums = shelved_after_nums - shelved_before_nums
    dropped_from_ms = before_nums - after_nums
    moved_to_shelved = dropped_from_ms & newly_shelved_nums
    unaccounted_drops = dropped_from_ms - newly_shelved_nums
    added_in_after = after_nums - before_nums

    dropped_tpl = before_tpl - after_tpl
    added_tpl = after_tpl - before_tpl

    preflight_res = (
        run_preflight_analysis(
            draft_after,
            supp_after,
            refs_after,
            max_main_words=args.max_main_words,
            max_abstract_words=args.max_abstract_words,
            max_legend_words=args.max_legend_words,
            spelling=args.spelling,
        )
        if draft_after
        else {"HARD_INVARIANTS": {"passed": True, "blocker_count": 0, "blockers": [], "warnings": []}}
    )

    if dropped_tpl:
        preflight_res["HARD_INVARIANTS"]["blockers"].append(
            f"Dropped {{{{placeholder}}}} template tokens: {dict(dropped_tpl)}."
        )
        preflight_res["HARD_INVARIANTS"]["blocker_count"] = len(preflight_res["HARD_INVARIANTS"]["blockers"])
        preflight_res["HARD_INVARIANTS"]["passed"] = False

    if args.strict_no_numeric_change and (unaccounted_drops or added_in_after):
        preflight_res["HARD_INVARIANTS"]["blockers"].append(
            f"Strict zero-number-mutation violation: dropped={dict(unaccounted_drops)}, added={dict(added_in_after)}."
        )
        preflight_res["HARD_INVARIANTS"]["blocker_count"] = len(preflight_res["HARD_INVARIANTS"]["blockers"])
        preflight_res["HARD_INVARIANTS"]["passed"] = False

    result = {
        "before_snapshot": str(bk_dir),
        "draft_after": str(draft_after) if draft_after else None,
        "shelved_file": str(shelved_path) if shelved_path else None,
        "numeric_diff": {
            "unaccounted_dropped_tokens": dict(unaccounted_drops),
            "moved_to_shelved_tokens": dict(moved_to_shelved),
            "added_tokens": dict(added_in_after),
        },
        "template_placeholder_diff": {
            "dropped": dict(dropped_tpl),
            "added": dict(added_tpl),
        },
        "preflight": preflight_res,
        "passed": preflight_res["HARD_INVARIANTS"]["passed"],
    }

    hi = preflight_res["HARD_INVARIANTS"]
    lines = [
        f"Audit-Diff: {'PASS' if result['passed'] else 'FAIL'} ({hi['blocker_count']} blocker(s))",
        f"Numeric diff: unaccounted_drops={sum(unaccounted_drops.values())}, "
        f"moved_to_shelved={sum(moved_to_shelved.values())}, added={sum(added_in_after.values())}",
    ]
    if unaccounted_drops:
        lines.append(f"  - Unaccounted dropped numbers: {dict(unaccounted_drops)}")
    if added_in_after:
        lines.append(f"  - Added numbers (verify against EXPERIMENT_LOG.md): {dict(added_in_after)}")
    for b in hi["blockers"]:
        lines.append(f"  [BLOCKER] {b}")
    emit(result, args.json, lines)
    return 0 if result["passed"] else 1


# ---------------------------------------------------------------------------
# Bijection-Verified Sequential Renumbering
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
        if ref_start is None and re.match(r"^##\s+(?:References|Bibliography)\b", ln, re.IGNORECASE):
            ref_start = i
        elif ref_start is not None and re.match(r"^##\s+", ln):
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
        m = re.match(r"^(\s*(?:\[(\d+)\]|(\d+)\.)\s+)(.*)$", ln)
        if m:
            num = int(m.group(2) or m.group(3))
            style = "bracket" if m.group(2) else "dot"
            entries[num] = (style, [m.group(4)])
            cur_id = num
        elif cur_id is None:
            header_lines.append(ln)
        else:
            if ln.strip():
                entries[cur_id][1].append(ln)
    return "\n".join(header_lines), {k: (st, "\n".join(v)) for k, (st, v) in entries.items()}


def _rewrite_citations_in_prose(text: str, mapping: dict[int, int]) -> str:
    def _repl(m: re.Match[str]) -> str:
        old_nums = _expand_citation_group(m.group(1))
        if not old_nums:
            return m.group(0)
        new_nums = [mapping[n] for n in old_nums]
        return _compress_citation_nums(new_nums)

    # Do not rewrite markdown links [text](url) or code fences
    out_lines: list[str] = []
    in_fence = False
    fence_char = ""
    for line in text.splitlines(keepends=True):
        mf = re.match(r"^\s*(`{3,}|~{3,})", line)
        if mf:
            tok = mf.group(1)[0]
            if not in_fence:
                in_fence, fence_char = True, tok
            elif tok == fence_char:
                in_fence, fence_char = False, ""
            out_lines.append(line)
            continue
        if in_fence or re.match(r"^\s*\[\d+\]:", line):
            out_lines.append(line)
            continue
        # Protect [label](url) links before replacing citation brackets
        links: list[str] = []
        def _save_link(lm: re.Match[str]) -> str:
            links.append(lm.group(0))
            return f"\x00LINK{len(links)-1}\x00"
        protected = re.sub(r"\[[^\]]+\]\([^)]+\)", _save_link, line)
        rewritten = re.sub(
            r"\[(\d+(?:\s*[–-]\s*\d+)?(?:\s*,\s*\d+(?:\s*[–-]\s*\d+)?)*)\]",
            _repl,
            protected,
        )
        for idx, orig_link in enumerate(links):
            rewritten = rewritten.replace(f"\x00LINK{idx}\x00", orig_link)
        out_lines.append(rewritten)
    return "".join(out_lines)


def cmd_renumber(args: argparse.Namespace) -> int:
    if not args.citations and not args.supp_notes:
        print("ERROR: Specify at least one of --citations or --supp-notes.", file=sys.stderr)
        return 1

    draft_path = Path(args.draft).resolve()
    supp_paths = [Path(p).resolve() for p in (args.supp or [])]
    refs_path = Path(args.refs).resolve() if args.refs else None

    draft_text = read_text_utf8(draft_path)
    changes: dict[str, Any] = {"dry_run": bool(args.dry_run), "citations": None, "supp_notes": None}

    if args.citations:
        before_refs, inline_refs, after_refs = _split_inline_refs(draft_text)
        prose_for_scan = before_refs + "\n" + after_refs
        cited_order: list[int] = []
        for n in _extract_numbered_citations(prose_for_scan):
            if n not in cited_order:
                cited_order.append(n)

        if refs_path and refs_path.is_file():
            refs_raw = read_text_utf8(refs_path)
            refs_header, ref_entries = _parse_ref_entries(refs_raw)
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

        # Build strict bijection (cited first in order of appearance, then any uncited retained at end)
        mapping: dict[int, int] = {}
        new_order: list[int] = list(cited_order) + [k for k in sorted(ref_entries) if k not in cited_order]
        for new_idx, old_id in enumerate(new_order, start=1):
            mapping[old_id] = new_idx

        new_before = _rewrite_citations_in_prose(before_refs, mapping)
        new_after = _rewrite_citations_in_prose(after_refs, mapping)
        rebuilt_lines = [refs_header] if refs_header.strip() else []
        if rebuilt_lines and not rebuilt_lines[-1] == "":
            rebuilt_lines.append("")
        for new_idx, old_id in enumerate(new_order, start=1):
            style, body_txt = ref_entries[old_id]
            prefix = f"[{new_idx}] " if style == "bracket" else f"{new_idx}. "
            rebuilt_lines.append(f"{prefix}{body_txt}")
        new_refs_block = "\n".join(rebuilt_lines).rstrip() + "\n"

        if refs_in_draft:
            draft_text = new_before + new_refs_block + ("\n" + new_after if new_after.strip() else "")
        else:
            draft_text = new_before
            if not args.dry_run:
                write_text_atomic(refs_path, new_refs_block)  # type: ignore[arg-type]

        skipped_indep_supps: list[str] = []
        updated_supps: list[str] = []
        for sp in supp_paths:
            stext = read_text_utf8(sp)
            if re.search(r"^##+\s+(?:References|Bibliography)\b", stext, re.IGNORECASE | re.MULTILINE):
                skipped_indep_supps.append(sp.name)
                continue
            scited = set(_extract_numbered_citations(stext))
            unmapped = sorted(scited - set(mapping))
            if unmapped:
                print(
                    f"ERROR: Shared-bib supplement {sp.name} cites unmapped reference IDs: {unmapped}.",
                    file=sys.stderr,
                )
                return 1
            if not args.dry_run:
                write_text_atomic(sp, _rewrite_citations_in_prose(stext, mapping))
            updated_supps.append(sp.name)

        changes["citations"] = {
            "mapping": {str(k): v for k, v in mapping.items()},
            "updated_supplements": updated_supps,
            "skipped_independent_bib_supplements": skipped_indep_supps,
        }

    if args.supp_notes:
        if not supp_paths:
            print("ERROR: --supp-notes requires at least one --supp file.", file=sys.stderr)
            return 1
        note_order: list[int] = []
        for m in re.finditer(r"\b(?:Supplementary Note|Note\s*S)\s*(\d+)\b", draft_text):
            n = int(m.group(1))
            if n not in note_order:
                note_order.append(n)
        supp_texts_map = {sp: read_text_utf8(sp) for sp in supp_paths}
        defined_notes: set[int] = set()
        for stext in supp_texts_map.values():
            for m in re.finditer(r"^##+\s+(?:Supplementary Note|Note\s*S)\s*(\d+)\b", stext, re.MULTILINE):
                defined_notes.add(int(m.group(1)))
        missing_notes = [n for n in note_order if n not in defined_notes]
        if missing_notes:
            print(f"ERROR: Cited Supplementary Note(s) missing in --supp: {missing_notes}.", file=sys.stderr)
            return 1
        full_order = list(note_order) + [n for n in sorted(defined_notes) if n not in note_order]
        note_map = {old_n: new_n for new_n, old_n in enumerate(full_order, start=1)}

        def _repl_notes(txt: str) -> str:
            return re.sub(
                r"\b(Supplementary Note|Note\s*S)(\s*)(\d+)\b",
                lambda m: f"{m.group(1)}{m.group(2)}{note_map.get(int(m.group(3)), int(m.group(3)))}",
                txt,
            )

        draft_text = _repl_notes(draft_text)
        for sp, stext in supp_texts_map.items():
            if not args.dry_run:
                write_text_atomic(sp, _repl_notes(stext))
        changes["supp_notes"] = {"mapping": {str(k): v for k, v in note_map.items()}}

    if not args.dry_run:
        write_text_atomic(draft_path, draft_text)

    lines = [f"Renumber {'(DRY RUN) ' if args.dry_run else ''}complete on {draft_path.name}."]
    if changes["citations"]:
        lines.append(f"  Citations remapped: {len(changes['citations']['mapping'])} entries.")
    if changes["supp_notes"]:
        lines.append(f"  Supplementary Notes remapped: {changes['supp_notes']['mapping']}")
    emit(changes, args.json, lines)
    return 0


# ---------------------------------------------------------------------------
# Round Archiving
# ---------------------------------------------------------------------------

def cmd_archive_round(args: argparse.Namespace) -> int:
    rdir = Path(args.reports_dir).resolve()
    if not rdir.is_dir():
        print(f"ERROR: Reports directory not found: {rdir}", file=sys.stderr)
        return 1
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")
    suffix = f"_{re.sub(r'[^A-Za-z0-9_-]+', '_', args.label)}" if args.label else ""
    dest = rdir / "history" / f"round_{ts}{suffix}"
    dest.mkdir(parents=True, exist_ok=True)

    moved: list[str] = []
    for p in sorted(rdir.glob("*.md")):
        if p.is_file():
            shutil.move(str(p), str(dest / p.name))
            moved.append(p.name)

    data = {"reports_dir": str(rdir), "archive_dir": str(dest), "moved_files": moved}
    lines = [
        f"Archived {len(moved)} report/log file(s) to {dest}",
    ] + [f"  - {m}" for m in moved]
    emit(data, args.json, lines)
    return 0


# ---------------------------------------------------------------------------
# CLI entrypoint
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Deterministic tooling for manuscript-studio.")
    sub = p.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", help="Validate a specialist report Markdown file.")
    p_val.add_argument("report", help="Path to report .md file.")
    p_val.add_argument("--json", action="store_true")
    p_val.set_defaults(func=cmd_validate)

    p_inv = sub.add_parser("inventory", help="Inventory reports and detect cross-report conflicts.")
    p_inv.add_argument("--reports-dir", required=True)
    p_inv.add_argument("--manuscript", action="append", default=[], help="Live manuscript file(s) for SHA-256 staleness check.")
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
    p_pre.add_argument("--spelling", choices=["auto", "uk", "us"], default="auto")
    p_pre.add_argument("--json", action="store_true")
    p_pre.set_defaults(func=cmd_preflight)

    p_aud = sub.add_parser("audit-diff", help="Audit post-edit files against pre-edit snapshot + SHELVED_RESULTS.md.")
    p_aud.add_argument("--before", required=True, help="Snapshot backup directory.")
    p_aud.add_argument("--after", help="Optional override directory for edited files.")
    p_aud.add_argument("--shelved", help="Path to SHELVED_RESULTS.md (or legacy CUT_FINDINGS.md).")
    p_aud.add_argument("--supp", action="append", default=[])
    p_aud.add_argument("--refs")
    p_aud.add_argument("--max-main-words", type=int, default=0)
    p_aud.add_argument("--max-abstract-words", type=int, default=0)
    p_aud.add_argument("--max-legend-words", type=int, default=0)
    p_aud.add_argument("--spelling", choices=["auto", "uk", "us"], default="auto")
    p_aud.add_argument("--strict-no-numeric-change", action="store_true", help="Fail if any numeric token changed (polish-only mode).")
    p_aud.add_argument("--json", action="store_true")
    p_aud.set_defaults(func=cmd_audit_diff)

    p_ren = sub.add_parser("renumber", help="Bijection-verified sequential renumbering of citations / Supp Notes.")
    p_ren.add_argument("--draft", required=True)
    p_ren.add_argument("--supp", action="append", default=[])
    p_ren.add_argument("--refs")
    p_ren.add_argument("--citations", action="store_true")
    p_ren.add_argument("--supp-notes", action="store_true")
    p_ren.add_argument("--dry-run", action="store_true")
    p_ren.add_argument("--json", action="store_true")
    p_ren.set_defaults(func=cmd_renumber)

    p_arc = sub.add_parser("archive-round", help="Move completed round reports into manuscript_reports/history/.")
    p_arc.add_argument("--reports-dir", required=True)
    p_arc.add_argument("--label", default="")
    p_arc.add_argument("--json", action="store_true")
    p_arc.set_defaults(func=cmd_archive_round)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
