#!/usr/bin/env python3
"""ms_reports.py — Deterministic plumbing for hashing, report validation, inventory, snapshots, archiving, and write-lock config."""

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
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from ms_adjudication import dependency_cycle
from ms_core import (
    PLACEHOLDER_CLOSE_RE,
    PLACEHOLDER_OPEN_RE,
    absolute_path,
    check_unclosed_blocks,
    emit,
    is_named_directory,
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

REC_ID_RE = re.compile(rf"\b(?:{'|'.join(sorted(SKILL_PREFIX_MAP.values()))})-[0-9]{{2,4}}\b")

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

CARD_HEADING_RE = re.compile(r"^###\s+\[([A-Z]{2,6}-[0-9]{2,4})\]\s+(.+?)\s*$")
CARD_FIELD_RE = re.compile(r"^-\s+\*\*([^*:]+):\*\*\s*(.*)$")

SKIP_NAMES = frozenset({"SYNTHESIS_PLAN.md", "EXPERIMENT_LOG.md", "IMPLEMENTATION_LOG.md", "DEFERRED_BACKLOG.md"})
SKIP_SUBDIRS = frozenset({"deep", "history", "backups", "skill_feedback", "regression", "research"})
GENERIC_TARGETS = frozenset({"", "whole manuscript", "general", "none"})


def _load_run_meta(rdir: Path) -> dict[str, Any] | None:
    """Absence in legacy folders is distinct from an unreadable modern record."""
    from ms_review import read
    meta_path = rdir / "run_meta.json"
    if not meta_path.exists() and not meta_path.is_symlink():
        if re.fullmatch(r"\d{4}-\d\d-\d\d_\d{6}_.+_(?:" +
                        "|".join(SKILL_PREFIX_MAP) + r")(?:_\d+)?", rdir.name):
            raise ValueError(f"Missing {meta_path} in a labelled specialist run.")
        return None
    try:
        meta = read(meta_path)
        if not isinstance(meta, dict):
            raise ValueError("expected an object")
        required = ["run_id", "agent", "model"]
        if "records_schema" in meta:
            if type(meta["records_schema"]) is not int or meta["records_schema"] != 2:
                raise ValueError("unsupported records_schema")
            required.extend(("started_at", "run_dir", "reports_root"))
            if "label" not in meta:
                raise ValueError("missing label")
        for key in required:
            if not isinstance(meta.get(key), str) or not meta[key].strip():
                raise ValueError(f"missing or invalid {key}")
        if meta.get("label") is not None and not isinstance(meta["label"], str):
            raise ValueError("invalid label")
        return meta
    except (ValueError, OSError, RecursionError) as exc:
        raise ValueError(f"Invalid {meta_path}: {exc}") from exc


def _unquote_token(token: str) -> str:
    token = token.strip()
    if re.fullmatch(r"`[^`\r\n]*`", token):
        return token[1:-1].strip()
    return token


def card_status(fields: dict[str, str]) -> str:
    """One decision only. Never coerce an invalid decision to proposed."""
    raw = fields.get("Status", "")
    if isinstance(raw, str) and len(raw.splitlines()) == 1:
        status = _unquote_token(raw).lower()
        if status in VALID_STATUSES:
            return status
    raise ValueError(f"Invalid Status {raw!r} (expected one line, proposed|approved|rejected).")


def card_category(fields: dict[str, str]) -> str:
    """A single code shared by inventory, placement and transfer checks."""
    raw = fields.get("Category", "")
    token = _unquote_token(raw)
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", token) or raw not in (token, "`" + token + "`"):
        raise ValueError(f"Invalid Category {raw!r} (expected a single-line category code).")
    # Transfer and architecture codes carry additional checks in the
    # coordinated review. An alternate spelling cannot evade those checks.
    tiers = ("main", "supplement", "archive")
    reserved = {f"{a}_to_{b}" for a in tiers for b in tiers if a != b} | {"full_rearchitecture"}
    for canonical in reserved:
        if _field_key(canonical) == _field_key(token) and token != canonical:
            raise ValueError(f"Noncanonical Category {raw!r}. Use {canonical!r}.")
    return token


def _check_manifest(fm: dict[str, Any], names: str, hashes: str, errors: list[str]) -> None:
    """Check declared identities only. No path in report text grants read access."""
    files, digests = fm.get(names), fm.get(hashes)
    ok = isinstance(files, list) and files and all(isinstance(k, str) and k.strip() for k in files)
    if not ok:
        errors.append(f"Frontmatter '{names}' must be a non-empty YAML list of non-empty strings.")
    if not isinstance(digests, dict) or not digests:
        errors.append(f"Frontmatter '{hashes}' must be a non-empty YAML mapping of file -> sha256.")
        return
    for key, value in digests.items():
        if not isinstance(value, str) or not SHA256_HEX_RE.fullmatch(value):
            errors.append(f"Invalid SHA-256 hash for '{key}' in {hashes}: '{value}'.")
    if not ok:
        return
    # Match platform-normalized identities but quote the report's own spelling.
    declared = [_path_key(name) for name in files]
    available = {_path_key(key): key for key in digests}
    if len(available) != len(digests) or len(set(declared)) != len(declared):
        errors.append(f"Duplicate path in '{names}' or '{hashes}'.")
    # Prefer literal matches. Older reports sometimes put a basename in
    # the file list and its absolute path in the hash map.
    unmatched = set(available).difference(declared)
    for original, name in zip(files, declared):
        if name in available:
            continue
        choices = [k for k in unmatched if k.rsplit("/", 1)[-1] == name]
        if len(choices) == 1:
            unmatched.remove(choices[0])
        else:
            errors.append(f"Frontmatter '{names}' entry '{original}' has no corresponding hash in '{hashes}'"
                          " or the basename is ambiguous.")
    if unmatched:
        errors.append(f"Unlisted files in '{hashes}': {sorted(available[k] for k in unmatched)}.")


def _check_external_card(raw: str, sources: list[str]) -> set[str]:
    """Return original manifest paths for the cited reviews, without opening files."""
    listed = {_path_key(s): s for s in sources}
    if len(listed) != len(sources):
        raise ValueError("Duplicate path in external_sources.")
    matches = set()
    for ref in _unquote_token(raw).split(";"):
        name, _, locator = _unquote_token(ref).partition("::")
        name = _unquote_token(name)
        if not name or not _unquote_token(locator) or "`" in name or "::" in locator:
            raise ValueError("Source requires 'file :: locator' per reference, separated by semicolons.")
        name = _path_key(name)
        if name in listed:
            matches.add(listed[name])
            continue
        choices = [s for key, s in listed.items() if key.rsplit("/", 1)[-1] == name]
        if len(choices) != 1:
            raise ValueError(f"Unknown or ambiguous Source {name!r}. Use an exact external_sources path.")
        matches.add(choices[0])
    return matches


def _field_key(name: str) -> str:
    return re.sub(r"[\W_]", "", name.casefold())


_CARD_NAMES = {_field_key(k): k for k in CANONICAL_CARD_FIELD_SET}


def _suspect_control(line: str) -> str | None:
    """Catch reformatted control bullets rather than folding them into prose."""
    line = re.sub(r"^\s*(?:[-+*]|\d+[.)])\s+\[[xX ]\]\s+", "", line)
    label = re.match(r"^\s*(?:[-+*]|\d+[.)])?\s*([^:：=]{1,48})[:：=]", line)
    if not label:
        # A bold control without a colon still looks like a decision.
        label = re.match(r"^\s*(?:[-+*]\s+)?(?:\*\*|__)(.{1,48}?)(?:\*\*|__)(?:\s|$)", line)
    return _CARD_NAMES.get(_field_key(label[1])) if label else None


def _report_run(path: Path) -> Path:
    run = path.parent
    if run.name.startswith("round_") and run.parent.name == "history":
        run = run.parent.parent
    return run


def parse_dependencies(raw: str) -> list[str]:
    """Parse the whole field. Recognize code spans, [IDs] and Markdown lists."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Missing Depends On (expected none or a list of IDs).")
    value = _unquote_token(raw)
    if value.lower() == "none":
        return []
    deps: list[str] = []
    for line in value.splitlines():
        # A bullet is a separator, never part of a free-form expression.
        line = _unquote_token(re.sub(r"^[-*+]\s+", "", line.strip()))
        for part in line.split(","):
            token = _unquote_token(part)
            if token.startswith("[") and token.endswith("]"):
                token = token[1:-1]
            if not REC_ID_RE.fullmatch(token):
                raise ValueError(f"Invalid Depends On entry {part!r} (expected none or canonical IDs).")
            if token in deps:
                raise ValueError(f"Duplicate Depends On entry {token!r}.")
            deps.append(token)
    return deps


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
        if base is not None and not base.is_dir():
            raise ValueError(f"--base-dir is not a directory: {base}")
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

    used_keys = set()
    for p in resolved:
        if not p.is_file():
            missing.append(str(p))
            continue
        if getattr(args, "absolute", False):
            key = str(p)
        elif base is not None:
            try:
                key = str(p.relative_to(base)).replace("\\", "/")
            except ValueError:
                key = p.name if basename_counts[p.name] == 1 else str(p).replace("\\", "/")
        elif basename_counts[p.name] > 1:
            p_key = f"{p.parent.name}/{p.name}"
            key = p_key if parent_counts[p_key] == 1 else str(p).replace("\\", "/")
        else:
            key = p.name
        if _path_key(key) in used_keys:
            print(f"ERROR: Ambiguous hash key {key!r}. Use --absolute or rename the files.", file=sys.stderr)
            return 1
        used_keys.add(_path_key(key))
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

def report_seal_text(path: Path) -> str:
    """Only live Status fields may change after sign-off. Seal examples, prose and code."""
    return _report_with_seal(path)[1]


def _report_with_seal(path: Path) -> tuple[dict[str, Any], str]:
    """Bind the cards that enter triage to the very bytes checked against the seal."""
    text = read_text_utf8(path)
    parsed = parse_report(path, _text=text)
    if not parsed["valid"]:
        raise ValueError(f"{path.name}: {parsed['errors']}")
    lines = text.splitlines(keepends=True)
    for n in parsed["status_lines"]:
        # Preserve the newline as in the original seal. Only canonical spellings
        # are mutable. A look-alike inside a code block must stay in the seal.
        lines[n - 1] = re.sub(r"^- \*\*Status:\*\*[^\n]*$", "", lines[n - 1])
    return parsed, "".join(lines)


def parse_report(path: Path, *, _text: str | None = None, draft: bool = False) -> dict[str, Any]:
    """Validate a report. Draft mode waives only pending verification steps."""
    try:
        text = read_text_utf8(path) if _text is None else _text
        fm, body, body_start_line = parse_frontmatter(
            text, reserved_keys=(*REQUIRED_FM_KEYS, "external_sources", "external_sha256")
        )
    except (OSError, ValueError) as exc:
        error = f"Cannot read report {path.name}: {exc}"
        return {"file": str(path), "frontmatter": {}, "cards": [], "has_self_review_audit_log": False,
                "valid": False, "errors": [error], "card_errors": [error], "warnings": [], "read_error": True,
                "review_lines": [], "audit_verifier": None}
    card_errors: list[str] = []
    status_lines: list[int] = []
    errors: list[str] = []
    warnings: list[str] = []
    try:
        meta = (_load_run_meta(_report_run(path)) or {}) if not draft else {}
    except ValueError as exc:
        errors.append(str(exc))
        meta = {}
    modern = meta.get("records_schema") == 2
    standalone = meta.get("label") if modern and meta.get("label") in SKILL_PREFIX_MAP else None
    if fm is None:
        errors.append("Missing YAML frontmatter delimited by '---'.")
        fm = {}
    else:
        # A YAML-only escape can disguise a second decision key from the
        # JSON-compatible parser. Path keys inside hash maps remain literal.
        if any("\\" in key for key in fm):
            errors.append("Unsupported escape in top-level report frontmatter key.")
        for k in REQUIRED_FM_KEYS:
            if k not in fm or fm[k] is None:
                errors.append(f"Missing required frontmatter key: '{k}'.")
        for k in ("generated_at", "target_venue"):
            if k in fm and not (isinstance(fm[k], str) and fm[k].strip()):
                errors.append(f"Frontmatter '{k}' must be a non-empty string.")
        skill = fm.get("skill")
        if skill is not None and (not isinstance(skill, str) or skill not in SKILL_PREFIX_MAP):
            errors.append(f"Unknown specialist skill '{skill}' (expected one of {sorted(SKILL_PREFIX_MAP)}).")
        if standalone and skill != standalone:
            errors.append(f"Expected specialist '{standalone}' in this standalone run.")
        if modern:
            for key in ("run_id", "agent", "model"):
                if key in fm and fm[key] != meta[key]:
                    errors.append(f"Report {key} differs from run_meta.json.")
        srs = fm.get("self_review_status")
        allowed = VALID_SELF_REVIEW | ({"PENDING"} if draft else set())
        if srs is not None and (not isinstance(srs, str) or srs not in allowed):
            errors.append(f"Invalid self_review_status '{srs}' (expected one of {sorted(allowed)}).")
        _check_manifest(fm, "manuscript_files", "manuscript_sha256", errors)
        if skill == "ms-ingest" or "external_sources" in fm or "external_sha256" in fm:
            _check_manifest(fm, "external_sources", "external_sha256", errors)

    expected_prefix = SKILL_PREFIX_MAP.get(str(fm.get("skill", "")))
    scanned, unc_f, unc_m = scan_markdown(body)
    errors.extend(check_unclosed_blocks(scanned, unc_f, unc_m, path.name))

    cards: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    has_audit_log = False
    audit_log_lines: list[str] = []
    audit_verifier = None
    in_audit_log = False
    in_recommendations = False
    has_recommendations = False
    explicit_clean = False
    in_placeholder = False
    current_card: dict[str, Any] | None = None
    current_field: str | None = None
    field_lines: dict[tuple[str, str], int] = {}
    # Reviewed non-card findings belong to the same scan as the cards.
    # Preserve raw examples here so headings and controls inside them
    # cannot truncate the comparison with the final publication.
    review_lines: list[str] = []

    for ln in scanned:
        abs_lineno = body_start_line + ln.lineno - 1
        if ln.in_comment:
            continue
        # Only the single verification line may change. Subsequent
        # findings (including code) stay in the reviewed account.
        if current_field == "Self-Review Check":
            current_field = None
        if ln.in_fence or ln.in_math or ln.in_frontmatter:
            if (current_card is not None and current_field is not None
                    and current_field != "Potential Conflicts"):
                current_card["fields"][current_field] += "\n" + ln.text
            elif not in_audit_log:
                review_lines.append(ln.text)
            continue

        line = ln.clean_text
        stripped = line.strip()
        code_masked, _ = mask_spans(ln.prose_text, mask_links=False, mask_urls=False, mask_code=True, mask_math=False)

        if in_placeholder and current_card is not None and current_field is not None:
            current_card["fields"][current_field] += "\n" + line
            if PLACEHOLDER_OPEN_RE.search(code_masked):
                card_errors.append(f"Nested FIGURE-PLACEHOLDER at line {abs_lineno}.")
            if PLACEHOLDER_CLOSE_RE.search(code_masked):
                in_placeholder = False
            continue

        if 0 < ln.heading_level <= 2:
            current_card = current_field = None
            in_audit_log = ln.heading_level == 2 and ln.heading_text.casefold() == "self-review audit log"
            in_recommendations = ln.heading_level == 2 and ln.heading_text.casefold() == "recommendations"
            if in_audit_log:
                if has_audit_log:
                    errors.append(f"Duplicate Self-Review Audit Log section at line {abs_lineno}.")
                has_audit_log = True
                continue
            if in_recommendations:
                if has_recommendations:
                    errors.append(f"Duplicate Recommendations section at line {abs_lineno}.")
                if cards:
                    errors.append("Cards before ## Recommendations.")
                has_recommendations = True
            if re.match(r"^\s*#{1,2}\s+\[[A-Za-z]{2,}[-–][0-9]", line):
                card_errors.append(f"Malformed card heading at line {abs_lineno}: {stripped!r}")
            review_lines.append(ln.text)
            continue

        m_card = CARD_HEADING_RE.match(line)
        if not m_card and re.match(r"^\s*#{1,6}\s+\[[A-Za-z]{2,}[-–][0-9]", line):
            card_errors.append(f"Malformed card heading at line {abs_lineno}: {stripped!r}")
            current_card = current_field = None
            continue
        if in_recommendations and re.fullmatch(r"(?:No changes recommended|None)\.?", stripped, re.I):
            if explicit_clean:
                errors.append(f"Duplicate no-changes declaration at line {abs_lineno}.")
            explicit_clean = True
            continue
        if m_card:
            if in_audit_log or (has_recommendations and not in_recommendations):
                card_errors.append(f"Card outside ## Recommendations at line {abs_lineno}.")
            rec_id, title = m_card.group(1), m_card.group(2)
            if rec_id in seen_ids:
                card_errors.append(f"Duplicate recommendation ID '{rec_id}' at line {abs_lineno}.")
            seen_ids.add(rec_id)
            if expected_prefix and not rec_id.startswith(expected_prefix + "-"):
                errors.append(f"[{rec_id}] Prefix does not match skill '{fm.get('skill')}' "
                              f"(expected '{expected_prefix}-NN').")
            current_card = {"id": rec_id, "title": title, "line": abs_lineno, "fields": {}}
            cards.append(current_card)
            current_field = None
            continue

        if in_audit_log:
            if not ln.heading_level and stripped:
                audit_log_lines.append(stripped)
                field = CARD_FIELD_RE.match(line)
                if field and field[1] == "Verifier":
                    if audit_verifier is not None:
                        errors.append(f"Duplicate audit Verifier at line {abs_lineno}.")
                    audit_verifier = _unquote_token(field[2])
                    if not re.search(r"\w", audit_verifier) or re.match(
                        r"(?i)(?:<[^>]+>$|\W*(?:n/?a|none|pending|unknown|tbd|missing|unavailable|"
                        r"not assigned|not run|not available)\b)", audit_verifier
                    ):
                        errors.append(f"Missing audit Verifier at line {abs_lineno}.")
                elif re.match(r"^\s*[-+*]\s*[*_]*verifier\b", code_masked, re.I):
                    errors.append(f"Noncanonical audit Verifier at line {abs_lineno}.")
                elif _suspect_control(code_masked) in {"Status", "Depends On"}:
                    errors.append(f"Decision field outside a recommendation at line {abs_lineno}.")
            continue

        if ln.heading_level == 3:
            current_card = current_field = None
        if current_card is None:
            if (in_recommendations or cards) and _suspect_control(code_masked) in {"Status", "Depends On"}:
                errors.append(f"Decision field outside a recommendation at line {abs_lineno}.")
            review_lines.append(ln.text)
            continue

        cid = current_card["id"]
        m_field = CARD_FIELD_RE.match(line)
        if m_field and m_field[1] in CANONICAL_CARD_FIELD_SET:
            fname = m_field[1]
            fval = m_field[2].strip()
            if fname in current_card["fields"]:
                card_errors.append(f"[{cid}] Duplicate {fname} field at line {abs_lineno}.")
                current_field = None
                continue
            if fname == "Status":
                if not ln.text.startswith("- **Status:**") or ln.ends_in_comment or ln.starts_in_comment:
                    card_errors.append(f"[{cid}] Noncanonical Status field at line {abs_lineno}.")
                status_lines.append(abs_lineno)
            if fname in {"Status", "Category", "Priority"} and not fval:
                where = card_errors if fname == "Status" else errors
                where.append(f"[{cid}] {fname} must be on its field line {abs_lineno}.")
            field_lines[cid, fname] = abs_lineno
            current_card["fields"][fname] = fval
            current_field = fname
        elif suspect := _suspect_control(code_masked):
            card_errors.append(f"[{cid}] Noncanonical {suspect} field at line {abs_lineno}.")
            continue
        elif current_field and stripped:
            current_card["fields"][current_field] += "\n" + stripped
        else:
            review_lines.append(ln.text)
            continue
        if PLACEHOLDER_OPEN_RE.search(code_masked) and not PLACEHOLDER_CLOSE_RE.search(code_masked):
            if current_field not in {"Action", "Evidence & Rationale"}:
                card_errors.append(f"[{cid}] Placeholder outside Action or Evidence at line {abs_lineno}.")
            else:
                in_placeholder = True

    if in_placeholder:
        errors.append("Unclosed FIGURE-PLACEHOLDER block in report.")
    if not has_recommendations and (draft or standalone):
        errors.append("Missing '## Recommendations' section.")
    if not draft:
        if not has_audit_log:
            errors.append("Missing mandatory '## Self-Review Audit Log' section.")
        elif not audit_log_lines:
            errors.append("'## Self-Review Audit Log' section is empty.")
        else:
            audit = re.sub(r"[*_`]", "", " ".join(audit_log_lines))
            if re.search(
                r"\b(?:no (?:independent )?(?:reviewer|verifier|verification|review)"
                r"(?=[.!;,]|$|\s+(?:was|is|available|assigned|performed|done|used|checked)\b)"
                r"|no checks? (?:done|performed)"
                r"|(?:verifier|reviewer|verification|independent review)\s*:?\s*(?:was |is )?"
                r"(?:unavailable|missing|skipped|not (?:available|assigned|performed|run)))\b",
                audit, re.I
            ):
                errors.append("Audit log reports unavailable or missing verification.")
            if audit_verifier is None:
                issue = "Audit log has no '- **Verifier:** <reviewer>' attribution."
                (errors if standalone else warnings).append(issue)

    card_req_fields = [k for k in REQUIRED_CARD_FIELDS if not draft or k != "Self-Review Check"]
    if fm.get("skill") == "ms-ingest":
        card_req_fields.append("Source")
    for card in cards:
        cid = card["id"]
        fields = card["fields"]
        for req in card_req_fields:
            if req not in fields or not fields[req].strip():
                errors.append(f"[{cid}] Missing or empty required field: '{req}'.")
        if fields.get("Priority"):
            prio = _unquote_token(fields["Priority"]).upper()
            if prio not in VALID_PRIORITIES:
                errors.append(f"[{cid}] Invalid Priority '{prio}' at line {field_lines[cid, 'Priority']} "
                              "(expected HIGH|MEDIUM|LOW).")
        if fields.get("Category"):
            try:
                card_category(fields)
            except ValueError as exc:
                card_errors.append(f"[{cid}] Line {field_lines[cid, 'Category']}: {exc}")
        if fields.get("Target"):
            target = _logical_target(fields)
            name, sep, locator = target.partition("::")
            if (sep or modern or draft) and (not name.strip("` ") or not locator.strip("` ")):
                card_errors.append(f"[{cid}] Target requires 'file :: locator'.")
        sources = fm.get("external_sources")
        if (fields.get("Source")
                and isinstance(sources, list) and all(isinstance(s, str) for s in sources)):
            try:
                _check_external_card(fields["Source"], sources)
            except ValueError as exc:
                card_errors.append(f"[{cid}] Line {field_lines[cid, 'Source']}: {exc}")
        try:
            status = card_status(fields)
        except ValueError as exc:
            card_errors.append(f"[{cid}] Line {field_lines.get((cid, 'Status'), card['line'])}: {exc}")
            status = None
        try:
            parse_dependencies(fields.get("Depends On", ""))
        except ValueError as exc:
            card_errors.append(f"[{cid}] Line {field_lines.get((cid, 'Depends On'), card['line'])}: {exc}")
        check = fields.get("Self-Review Check", "")
        if not draft and status != "rejected" and not re.match(r"^(?:`VERIFIED`|VERIFIED)(?=$|[\s.,:;—–-])", check):
            errors.append(f"[{cid}] Actionable card requires VERIFIED in Self-Review Check.")

    errors.extend(card_errors)
    if not cards and not explicit_clean:
        errors.append("Zero-card report must state 'No changes recommended.' under ## Recommendations.")
    if cards and explicit_clean:
        errors.append("Report contains both cards and a no-changes declaration.")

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
        "review_lines": review_lines,
        "audit_verifier": audit_verifier,
        "valid": len(errors) == 0,
        "errors": errors,
        "card_errors": card_errors,
        "status_lines": status_lines,
        "warnings": warnings,
    }


def _normalize_target_key(target: str) -> str:
    t_raw = re.sub(r"\s+", " ", target.strip().strip("`"))
    left_raw, scope_raw = ([p.strip() for p in t_raw.split("::", 1)] if "::" in t_raw else ("", t_raw))
    left, scope = left_raw.lower(), scope_raw.lower()

    # Resolve panel ranges to the parent item. Keep ED case-sensitive so
    # ordinary edition references ("2nd ed Fig. 1") stay in the main series.
    _p = r"(?:[a-z](?:\s*[–—−-]\s*[a-z])?)?"
    _sp = r"(?:supplementary|supplemental|supporting|suppl?\.?)"
    _fig = r"fig(?:ure)?s?\.?"
    ed_patterns = [
        (rf"\b(?:(?i:extended data)|ED)\s+(?i:{_fig}\s*(\d+){_p})\b", "extended data fig"),
        (rf"\b(?:(?i:extended data)|ED)\s+(?i:tables?\s*(\d+){_p})\b", "extended data table"),
    ]
    for pat, prefix in ed_patterns:
        m = re.search(pat, scope_raw)
        if m:
            return f"{prefix} {m.group(1)}"

    patterns = [
        (rf"\b(?:{_sp} {_fig}\s*s?(\d+)|{_fig}\s*s(\d+)|s(\d+)\s+fig(?:ure)?s?){_p}\b", "supplementary fig"),
        (rf"\b{_fig}\s*(\d+){_p}\b", "fig"),
        (rf"\b(?:{_sp} tables?\s*s?(\d+)|tables?\s*s(\d+)|s(\d+)\s+tables?){_p}\b", "supplementary table"),
        (rf"\btables?\s*(\d+){_p}\b", "table"),
        (rf"\b(?:{_sp} notes?\s*s?(\d+)|notes?\s*s(\d+)|s(\d+)\s+text)\b", "supplementary note"),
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
    if res.get("read_error"):
        print(f"ERROR: {res['errors'][0]}", file=sys.stderr)
    lines = [
        f"Report: {path.name}",
        f"Status: {'VALID' if res['valid'] else 'INVALID'}",
        f"Skill:  {res['frontmatter'].get('skill', '<missing>')}",
        f"Cards:  {len(res['cards'])}",
    ]
    if res["errors"]:
        lines.append("Errors:")
        lines.extend(f"  - {e}" for e in res["errors"])
    if res["warnings"]:
        lines.append("Warnings:")
        lines.extend(f"  - {w}" for w in res["warnings"])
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


def _report_files(folder: Path) -> list[Path]:
    # Include dangling links as invalid reports. Never follow one for intake.
    return sorted(p for p in folder.glob("*.md") if p.name not in SKIP_NAMES
                  and (p.is_symlink() or p.is_file()))


def _archived_reports(folder: Path) -> bool:
    history = folder / "history"
    return not history.is_symlink() and any(
        not sub.is_symlink() and sub.is_dir() and _report_files(sub)
        for sub in history.glob("round_*")
    )


def _standalone_state(folder: Path) -> str:
    from ms_review import read
    meta = _load_run_meta(folder) or {}
    label = meta.get("label")
    if not isinstance(label, str) or label not in SKILL_PREFIX_MAP:
        return ""
    if _report_files(folder) or _archived_reports(folder):
        return "published"
    cancel = folder / "standalone_cancelled.json"
    if cancel.exists() and not cancel.is_symlink():
        try:
            record = read(cancel)
            if (isinstance(record, dict) and record.get("run_id") == folder.name
                    and record.get("label") == label and record.get("at")):
                return "cancelled"
        except (ValueError, OSError):
            pass
    return "pending"


def _cancel_standalone(folder: Path) -> None:
    from ms_review import put
    meta = _load_run_meta(folder) or {}
    if (meta.get("run_id") != folder.name or meta.get("run_dir") != str(folder)
            or (folder / "run_meta.json").is_symlink()
            or (folder / "history").exists() or _standalone_state(folder) != "pending"):
        raise ValueError("Cancel only an unpublished standalone specialist in its original init-run folder.")
    put(folder / "standalone_cancelled.json", {
        "run_id": folder.name, "label": meta["label"],
        "at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    })


def _comparison_state(folder: Path) -> str:
    """Discover local checkpoints only. Full integrity replay belongs to regression-check."""
    from ms_lifecycle import abandoned
    from ms_regression import MAX_REPAIRS, load
    root = folder / "regression"
    if root.is_symlink():
        return "pending"
    plan = root / "plan.json"
    if not (plan.is_symlink() or plan.exists() or (root / "round-0").exists()):
        return ""
    try:
        frozen = load(root, "plan.json")
        if frozen["run"] != folder.name:
            return "pending"
        if abandoned(root):
            return "abandoned"
        if not (root / "round-0").exists():
            return "archived" if has_unchanged_archive(folder) else "pending"
        if not all(p.is_file() and not p.is_symlink()
                   for p in (root / "REGRESSION.md", root / "STRENGTHS.md")):
            return "pending"
        for cycle in range(MAX_REPAIRS + 1):
            current = root / f"round-{cycle}"
            if current.is_symlink():
                return "pending"
            state = load(current, "verdict.json")["state"]
            if state != "repair":
                return state if state in ("pass", "withheld", "historical") else "pending"
        return "pending"
    except (ValueError, OSError, TypeError, KeyError, AttributeError):
        return "pending"


def comparison_pending(folder: Path) -> bool:
    return _comparison_state(folder) == "pending"


def _research_state(folder: Path) -> str:
    """Discover a checkpoint locally. A final marker alone proves no result."""
    root = folder / "research"
    if root.is_symlink():
        return "pending"
    if not root.exists():
        pin = folder / "research-started.json"
        return "pending" if pin.exists() or pin.is_symlink() else ""
    final = root / "final.json"
    if not root.is_dir() or final.is_symlink() or not final.is_file():
        return "pending"
    return "recorded"


def _run_status(folder: Path) -> dict[str, Any]:
    """Return discovery hints. Presence of checkpoints is not new approval."""
    deep = folder / "deep"
    history = folder / "history"
    comparison = _comparison_state(folder)
    research = _research_state(folder)
    metadata_error = None
    try:
        standalone = _standalone_state(folder)
    except ValueError as exc:
        metadata_error = str(exc)
        standalone = "unknown"
    pending = ""
    interrupted = history / ".pending-archive"
    plan, final = deep / "plan.json", deep / "final.json"
    active = bool(_report_files(folder))
    archived = not active and _archived_reports(folder)
    if metadata_error:
        pending = "metadata"
    elif history.is_symlink() or interrupted.exists() or interrupted.is_symlink():
        pending = "archive-round"
    elif (deep.is_symlink() or plan.is_symlink() or final.is_symlink()
          or (plan.exists() and not final.is_file())
          or (final.exists() and not (active or archived))):
        pending = "review-status"
    elif research == "pending":
        pending = "research-status"
    elif comparison == "pending":
        pending = "regression-status"
    elif standalone == "pending":
        pending = "standalone"
    state = ("pending" if pending else "active" if active
             else "archived" if archived else comparison or standalone or "empty")
    return {"state": state, "pending_review": bool(pending), "resume": pending or None,
            "metadata_error": metadata_error,
            "research_state": research or None,
            "comparison_state": comparison or None, "standalone_state": standalone or None}


def _pending_review(folder: Path) -> bool:
    return _run_status(folder)["pending_review"]


def _resume_hint(folder: Path, status: dict[str, Any]) -> str:
    action = status["resume"]
    if action == "metadata":
        return f'{status["metadata_error"]} Restore the original run metadata before triage.'
    if action == "standalone":
        return (f'Unfinished standalone review in {folder}. Resume the specialist or explicitly '
                f'cancel an empty job with inventory --reports-dir "{folder}" --cancel-standalone.')
    return f'Unfinished review in {folder}. Resume with {action} --reports-dir "{folder}" before editing.'


def _logical_target(fields: dict[str, str]) -> str:
    """Unfold soft line breaks without collapsing spaces inside filenames."""
    return re.sub(r"\s*[\r\n]+\s*", " ", fields.get("Target", "")).strip("` ")


def _target_file(target: str) -> str:
    return target.split("::", 1)[0].strip("` ").replace("\\", "/") if "::" in target else ""


def _path_key(name: str) -> str:
    # Headers are data. Drop harmless ./ components, never resolve links, remove
    # parent steps or probe paths beyond the caller's explicit authorisation.
    return os.path.normcase(Path(name.replace("\\", "/")).as_posix()).replace("\\", "/")


def _path_matches(name: str, candidate: str) -> bool:
    if name == candidate:
        return True
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        return False
    return candidate.endswith("/" + name)


def _match_sources(recorded: dict, live: dict[Path, str]) -> tuple[dict[str, Path], list[str]]:
    """Match by path only. Longer suffixes have priority, never an arbitrary digest match.

    A pair of suffix candidate sets is disjoint or nested. Taking unique matches
    most specific first therefore recovers every unique injection, including
    {draft.md, old/draft.md}. Refuse collisions and ambiguous alternatives.
    """
    matches: dict[str, Path] = {}
    drift = []
    remaining = set(live)
    for raw in sorted(recorded, key=lambda x: -len(_path_key(str(x)))):
        name = _path_key(str(raw))
        candidates = [p for p in remaining if _path_matches(name, _path_key(str(p)))]
        if len(candidates) != 1:
            why = "ambiguous path" if candidates else "file not found or already matched"
            drift.append(f"{raw} ({why} in supplied set)")
            continue
        path = candidates[0]
        remaining.remove(path)
        matches[name] = path
        if live[path] != str(recorded[raw]).lower():
            drift.append(str(raw))
    return matches, drift


def resolve_targets(parsed: dict, source: dict, matched: dict) -> tuple[dict, dict]:
    """Apply identical path and ambiguity rules to frozen and live report sets.

    A coordinated report supplies the exact absolute manifest. Standalone
    inventories can additionally map recorded paths to user-supplied files.
    """
    paths, hashes = {}, {}
    for name, value in source.items():
        key = _path_key(str(name))
        identity = _path_key(str(matched[key])) if key in matched else key
        if key in paths or identity in hashes:
            parsed["errors"].append(f"Ambiguous duplicate manuscript path {name}.")
            parsed["valid"] = False
        paths[key] = identity
        hashes[identity] = str(value).lower()
    targets = {}
    for card in parsed["cards"]:
        cid = card["id"]
        raw = _target_file(_logical_target(card["fields"]))
        if not raw:
            continue
        key = _path_key(raw)
        candidates = {v for k, v in paths.items() if _path_matches(key, k) or _path_matches(key, v)}
        if key in paths:
            targets[cid] = paths[key]
        elif len(candidates) == 1:
            targets[cid] = candidates.pop()
        elif len(candidates) > 1:
            parsed["errors"].append(f"{cid}: ambiguous Target file {raw}. Use an exact manuscript key.")
            parsed["valid"] = False
        else:
            targets[cid] = key  # May legitimately point to a script or display asset.
    return targets, hashes


def _inventory_records(report_paths: list[Path], manuscripts: list[Path], external: list[Path],
                       *, sealed: dict[Path, dict] | None = None) -> list[dict[str, Any]]:
    """Parse a report set before counting any approval or following any edge."""
    seen = set()
    for path in manuscripts + external:
        stat = path.stat()
        identity = stat.st_dev, stat.st_ino
        if identity in seen:
            raise ValueError(f"Repeated physical source {path}. Supply distinct manuscript and external files.")
        seen.add(identity)
    live = {p: sha256_file(p).lower() for p in manuscripts}
    letters = {p: sha256_file(p).lower() for p in external}
    records = []
    owners: dict[str, list[dict]] = collections.defaultdict(list)
    for path in report_paths:
        if path.is_symlink():
            parsed = parse_report(path, _text="")
            parsed["errors"] = [f"Linked report: {path.name}. Use an independent regular file."]
            parsed["valid"] = False
        else:
            parsed = sealed[path] if sealed is not None else parse_report(path)
        fm = parsed["frontmatter"]
        source = fm.get("manuscript_sha256")
        source = source if isinstance(source, dict) else {}
        matched, drift = _match_sources(source, live) if live else ({}, [])
        ext = fm.get("external_sha256")
        ext_matches: dict[str, Path] = {}
        ext_state = "not_applicable"
        if fm.get("skill") == "ms-ingest" or "external_sources" in fm or "external_sha256" in fm:
            ext_state = "unchecked"
            if letters and isinstance(ext, dict) and ext:
                ext_matches, ext_drift = _match_sources(ext, letters)
                drift.extend(f"external: {msg}" for msg in ext_drift)
                ext_state = "stale" if ext_drift else "verified"

        for card in parsed["cards"]:
            owners[card["id"]].append(parsed)
        targets, hashes = resolve_targets(parsed, source, matched)
        parsed.update(matched_paths=set(matched.values()), matched_external=set(ext_matches.values()),
                      drifted_files=drift, external_status=ext_state, targets=targets,
                      live_hashes=live, external_hashes=letters, sources=hashes,
                      version=hashlib.sha256(json.dumps(sorted(hashes.items())).encode("utf-8")).hexdigest())
        records.append(parsed)

    for cid, copies in owners.items():
        if len(copies) > 1:
            for record in copies:
                record["errors"].append(f"Duplicate recommendation ID {cid} in the report set.")
                record["valid"] = False
    return records


def _scope_errors(records: list[dict[str, Any]]) -> list[str]:
    """Detect incompatible versions before constructing a single active graph."""
    digests: dict[str, set[str]] = collections.defaultdict(set)
    by_name: dict[str, set[str]] = collections.defaultdict(set)
    eligible = [r for r in records if r["valid"] and not r["drifted_files"]]
    bundles = [r["sources"] for r in eligible]
    for sources in bundles:
        for path, digest in sources.items():
            digests[path].add(digest)
            by_name[path.split("/")[-1]].add(path)
    errors = [f"Conflicting manuscript versions for {path}." for path, values in digests.items() if len(values) > 1]
    for name, paths in by_name.items():
        if len(paths) > 1 and not any(paths <= sources.keys() for sources in bundles):
            errors.append(f"Mixed source paths for {name}: {sorted(paths)}. Supply unambiguous "
                          "manuscript paths and separate reports on different versions.")
    # A shared folder alone cannot establish that an ID refers to a card on
    # another document. Separately scoped specialists can share an explicit
    # bundle or at least one frozen source without requiring identical inputs.
    owners = {card["id"]: row["sources"] for row in eligible for card in row["cards"]}
    for row in eligible:
        for card in row["cards"]:
            fields = card["fields"]
            if card_status(fields) == "rejected":
                continue
            for dep in parse_dependencies(fields["Depends On"]):
                if dep in owners and row["sources"].keys().isdisjoint(owners[dep]):
                    errors.append(f"{card['id']} and {dep} have no common manuscript source. "
                                  "Inspect the dependency before combining reports.")
    return errors


def _blocked_ids(graph: dict[str, list[str]]) -> list[str]:
    """Only unblock a card after every prerequisite has itself become usable."""
    dependants: dict[str, list[str]] = collections.defaultdict(list)
    remaining = {cid: len(deps) for cid, deps in graph.items()}
    for cid, deps in graph.items():
        for dep in deps:
            dependants[dep].append(cid)
    ready = [cid for cid, n in remaining.items() if not n]
    while ready:
        for user in dependants[ready.pop()]:
            remaining[user] -= 1
            if not remaining[user]:
                ready.append(user)
    # Missing and rejected IDs never enter the queue. Neither do cycles.
    return sorted(cid for cid, n in remaining.items() if n)


def _active_graph(records: list[dict]) -> dict[str, list[str]]:
    return {card["id"]: parse_dependencies(card["fields"]["Depends On"])
            for row in records if row["valid"] for card in row["cards"]
            if card_status(card["fields"]) != "rejected"}


def verify_standalone_reports(reports: list[Path], manuscripts: list[Path], external: list[Path],
                              *, require_live: bool = True) -> dict[str, Any]:
    """Check all declared roles against explicit paths. Never infer permission from a manifest."""
    records = _inventory_records(reports, manuscripts, external)
    for path, row in zip(reports, records):
        if not row["valid"] or row["drifted_files"]:
            raise ValueError(f"Invalid or stale report {path.name}. Check inventory --strict before disposition.")
    graph = _active_graph(records)
    if _blocked_ids(graph):
        raise ValueError("Active dependency cycle or missing prerequisite. Check inventory --strict.")
    matched = set().union(*(row["matched_paths"] for row in records))
    cited = set().union(*(row["matched_external"] for row in records))
    if matched != set(manuscripts) or cited != set(external) or _scope_errors(records):
        raise ValueError("Unmatched or mixed manuscript or external source. Check inventory --strict.")
    missing = not manuscripts or any(row["external_status"] == "unchecked" for row in records)
    if missing and (require_live or manuscripts or external):
        raise ValueError("Supply --manuscript and any --external sources to verify this disposition.")
    hashes = {**records[0]["live_hashes"], **records[0]["external_hashes"]} if records else {}
    return dict(sources_verified=not missing, sources={str(p): digest for p, digest in hashes.items()})


def _authorised_inputs(raw_paths: list, flag: str) -> list[Path]:
    paths = list(dict.fromkeys(resolve_path(raw, flag) for raw in raw_paths))
    for path in paths:
        if not path.is_file():
            raise ValueError(f"{flag} file not found: {path}")
    return paths


def _check_review_roster(folder: Path) -> tuple[Path, dict[Path, dict], dict | None]:
    """Check local publication records without opening manuscript or reviewer inputs."""
    from ms_review import REPORTS, digest, historical_record, load_plan, read, report_folder
    deep = folder / "deep"
    for path in (deep / "plan.json", deep / "plan.sha256"):
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Missing or linked plan record: {path}")
    plan = load_plan(deep, live=False)
    sealed = read(deep / "final.json")
    if set(plan["skills"]) != set(sealed["reports"]):
        raise ValueError("Frozen specialists differ from the final roster.")
    directory = report_folder(folder, plan)
    if directory == folder and _research_state(folder):
        # Archived reviews already passed this replay in _check_archive_set.
        from ms_research import handoff
        if handoff(folder) is None:
            raise ValueError("Missing research record during roster verification.")
    if sealed.get("plan") != sha256_file(deep / "plan.json"):
        raise ValueError("Plan changed since final approval.")
    if plan.get("dispatch_version", 0) < 4:
        return directory, {}, historical_record(deep, plan)
    if plan["dispatch_version"] != 4:
        raise ValueError("Unsupported review dispatch version.")
    checked = {}
    for skill in plan["skills"]:
        path = directory / REPORTS[skill]
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Missing or linked report: {path}")
        parsed, content = _report_with_seal(path)
        if digest(content) != sealed["reports"][skill]:
            raise ValueError(f"{path.name} changed since final approval.")
        checked[path] = parsed
    return directory, checked, None


def _is_archive_folder(folder: Path) -> bool:
    return folder.parent.name == "history" and (
        folder.name.startswith("round_") or folder.name == ".pending-archive")


def _checked_history(folder: Path) -> list[Path]:
    """Validate every manifested round before merging any earlier advice."""
    rounds = []
    seen = set()
    for path in (folder / "history").glob("round_*"):
        if path.is_symlink() or not path.is_dir():
            raise ValueError(f"Linked or invalid archive round: {path}")
        markers = (path / n for n in ("manifest.json", "manifest.sha256", ".round-sequence"))
        if any(p.exists() or p.is_symlink() for p in markers):
            manifest = _round_manifest(path)
            _check_archive_set(path, manifest)
            if manifest["sequence"] in seen:
                raise ValueError(f"Duplicate archive sequence: {path}")
            seen.add(manifest["sequence"])
        rounds.append(path)
    return sorted(rounds, key=_round_order)


def cmd_inventory(args: argparse.Namespace) -> int:
    try:
        raw = absolute_path(args.reports_dir, "--reports-dir")
        _validate_reports_dir(raw)
        rdir = resolve_path(raw, "--reports-dir")
        if _is_archive_folder(rdir):
            raise ValueError("Inspect history with compare-runs --run on the original run folder.")
        ms_resolved = _authorised_inputs(args.manuscript or [], "--manuscript")
        external = _authorised_inputs(getattr(args, "external", None) or [], "--external")
        if set(ms_resolved).intersection(external):
            raise ValueError("Supply separate manuscript and external source paths.")
        if getattr(args, "cancel_standalone", False):
            _cancel_standalone(rdir)
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    status = _run_status(rdir)
    sealed = None
    historical = None
    scope_errors = []
    if not status["pending_review"] and (rdir / "deep" / "final.json").is_file():
        try:
            directory, sealed, historical = _check_review_roster(rdir)
            if directory != rdir:
                sealed = {}
        except (ValueError, OSError, TypeError, KeyError, AttributeError) as exc:
            scope_errors.append(f"Check the sealed review with review-status: {exc}")
    report_paths = sorted(sealed) if sealed is not None else _report_files(rdir)
    try:
        records = _inventory_records(report_paths, ms_resolved, external, sealed=sealed)
    except (ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    scope_errors.extend(_scope_errors(records))
    seen_ms = set(ms_resolved)
    matched_paths: set[Path] = set()
    matched_external: set[Path] = set()
    unchecked_external = []
    read_failed = False
    reports_summary: list[dict[str, Any]] = []
    all_active_cards: list[dict[str, Any]] = []
    stale_reports: list[dict[str, Any]] = []
    invalid_reports: list[str] = []
    totals = {"proposed": 0, "approved": 0, "rejected": 0}
    priorities = {"HIGH": 0, "MEDIUM": 0, "LOW": 0}

    for rp, parsed in zip(report_paths, records):
        fm = parsed["frontmatter"]
        if not parsed["valid"]:
            invalid_reports.append(rp.name)
        read_failed |= bool(parsed.get("read_error"))
        report_paths_matched = parsed["matched_paths"]
        matched_paths.update(report_paths_matched)
        matched_external.update(parsed["matched_external"])
        drifted_files = parsed["drifted_files"]
        ext_missing = parsed["external_status"] == "unchecked"
        if ext_missing:
            unchecked_external.append(rp.name)
        eligible = (parsed["valid"] and not scope_errors and not drifted_files
                    and not (ext_missing and ms_resolved) and not status["pending_review"])
        if drifted_files:
            stale_reports.append({"report": rp.name, "changed_files": drifted_files})

        card_items = []
        for c in parsed["cards"]:
            flds = c["fields"]
            st = card_status(flds) if not parsed["card_errors"] else "invalid"
            pr = _first_line(flds, "Priority", "MEDIUM").strip("` ").upper()
            cat = card_category(flds) if parsed["valid"] else _first_line(flds, "Category", "").strip("` ")
            tgt = _logical_target(flds)
            if eligible and st in totals:
                totals[st] += 1
            if eligible and pr in priorities and st != "rejected":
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
                "target_file": parsed["targets"].get(c["id"], ""),
                "target_key": _normalize_target_key(tgt),
                "status": st,
                "depends_on": (flds.get("Depends On") or "none").strip("` \n"),
                "dependency_ids": parse_dependencies(flds["Depends On"]) if parsed["valid"] else [],
                "declared_conflicts": (flds.get("Potential Conflicts") or "none").strip("` \n"),
            }
            if "Source" in flds:
                item["source"] = flds["Source"].strip("` \n")
            card_items.append(item)
            if eligible and st != "rejected":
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
            "inputs_verified": bool(ms_resolved and parsed["valid"] and not drifted_files and not ext_missing),
            "external_status": parsed["external_status"],
            "manuscript_version": parsed["version"],
            "warnings": parsed.get("warnings", []),
            "audit_verifier": parsed.get("audit_verifier"),
            "included_in_triage": eligible,
            "unmatched_manuscripts": sorted(map(str, seen_ms - report_paths_matched)),
        })

    unmatched = sorted(map(str, seen_ms - matched_paths)) if report_paths else []
    unmatched_external = sorted(map(str, set(external) - matched_external))
    conflicts: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()
    sources = {rp.name: row["sources"] for rp, row in zip(report_paths, records)}
    by_target: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for item in all_active_cards:
        if item["target_key"] not in GENERIC_TARGETS:
            by_target[item["target_key"]].append(item)

    for tkey, items in by_target.items():
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                a, b = items[i], items[j]
                # Supplementary and Extended Data references may point to a
                # shared display item from both the main and supporting file.
                if sources[a["report"]].keys().isdisjoint(sources[b["report"]]):
                    continue
                if a["target_file"] != b["target_file"] and (
                    not tkey.startswith(("supplementary ", "extended data "))
                    or Path(a["target_file"]).name == Path(b["target_file"]).name
                ):
                    continue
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
        for dep_id in item["dependency_ids"]:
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

    graph = {item["id"]: item["dependency_ids"] for item in all_active_cards}
    cycle = dependency_cycle(graph)
    blocked_ids = _blocked_ids(graph)
    blocked_set = set(blocked_ids)
    for item in all_active_cards:
        if item["id"] in blocked_set:
            item["blocked"] = True
            totals[item["status"]] -= 1
            priorities[item["priority"]] -= 1
    all_active_cards = [item for item in all_active_cards if item["id"] not in blocked_set]
    run_meta = None if status["metadata_error"] else _load_run_meta(rdir)

    discovered_run_dirs: list[str] = []
    active_run_dirs: list[str] = []
    run_status = {}
    pending_folders = {}
    if status["pending_review"]:
        pending_folders[str(rdir)] = status
    for child in sorted(rdir.iterdir()) if rdir.is_dir() else []:
        if child.name in SKIP_SUBDIRS or not child.is_dir():
            continue
        child_status = _run_status(child)
        if child_status["state"] != "empty" or (child / "run_meta.json").is_file():
            run_status[child.name] = child_status
            discovered_run_dirs.append(child.name)
        if child_status["state"] in ("active", "pending"):
            active_run_dirs.append(child.name)
        if child_status["pending_review"]:
            pending_folders[str(child)] = child_status
    pending_review = bool(pending_folders)
    issues = [_resume_hint(Path(name), row) for name, row in pending_folders.items()]
    if historical:
        issues.append("Historical review seals verified. No active advice or current approval.")
    if blocked_ids:
        issues.append("Blocked by missing, rejected or cyclic prerequisites: " + ", ".join(blocked_ids))
    if unchecked_external:
        issues.append("External sources unchecked for " + ", ".join(unchecked_external)
                      + ". Supply each authorised --external file to verify intake.")
    if unmatched_external:
        issues.append("No matching intake for supplied external file(s): " + ", ".join(unmatched_external))
    issues.extend(scope_errors)
    hashes = records[0]["live_hashes"] if records else {p: sha256_file(p) for p in ms_resolved}
    external_hashes = records[0]["external_hashes"] if records else {}
    data = {
        "reports_dir": str(rdir),
        **status,
        "pending_review": pending_review,
        "pending_run_dirs": list(pending_folders),
        "run_status": run_status,
        "source_hashes": {str(path): sha for path, sha in hashes.items()},
        "external_hashes": {str(path): sha for path, sha in external_hashes.items()},
        "scope_errors": scope_errors,
        "unchecked_external": unchecked_external,
        "unmatched_external": unmatched_external,
        "unmatched_manuscripts": unmatched,
        "hash_check_requested": bool(ms_resolved),
        "run_meta": run_meta,
        "discovered_run_dirs": discovered_run_dirs,
        "active_run_dirs": active_run_dirs,
        "report_count": len(reports_summary),
        "invalid_report_count": len(invalid_reports),
        "invalid_reports": invalid_reports,
        "historical_record": historical,
        "polish_only_eligible": not (reports_summary or active_run_dirs or pending_review or scope_errors
                                     or external or historical),
        "totals": totals,
        "active_priorities": priorities,
        "stale_reports": stale_reports,
        "conflicts": conflicts,
        "dependencies": dependencies,
        "dangling_dependencies": dangling_dependencies,
        "dependency_cycle": cycle,
        "blocked_ids": blocked_ids,
        "reports": reports_summary,
    }

    run_label = ""
    if run_meta and run_meta.get("run_id"):
        run_label = f" [{run_meta['run_id']}]"

    lines = [
        f"Reports dir: {rdir}{run_label}",
        f"Reports found: {len(reports_summary)} (active cards: {totals['proposed']} proposed, {totals['approved']} approved, {totals['rejected']} rejected)",
    ]
    if reports_summary and not ms_resolved:
        lines.append("Source hashes unchecked. Supply each authorised --manuscript path to check staleness.")
    if issues or invalid_reports or stale_reports or unmatched:
        lines.append("Resolve all inventory issues before treating a zero active count as a disposition.")
    if unmatched:
        lines.append("No matching report for supplied manuscript(s): " + ", ".join(unmatched))
    lines.extend(issues)
    if status["state"] in ("cancelled", "abandoned", "archived"):
        lines.append(f'Run state: {status["state"]}.')
    if not reports_summary and not issues:
        if active_run_dirs:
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
        lines.extend(f"      ! {warn}" for warn in r["warnings"])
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
                f"{_md_code_cell(item['target'])} | {c_str} | {d_str} | {safe_title} |"
            )
        if issues or invalid_reports or stale_reports or unmatched:
            md_lines.extend(["", "**Resolve all inventory issues before acting on card totals.**"])
        if reports_summary and not ms_resolved:
            md_lines.extend(["", "Source hashes unchecked. Supply each authorised --manuscript path."])
        if unmatched:
            md_lines.extend(["", "**No matching report for supplied manuscript(s):** " + ", ".join(unmatched)])
        for issue in issues:
            md_lines.extend(["", f"**{issue}**"])
        for row in reports_summary:
            md_lines.extend(f"- {row['file']}: {warning}" for warning in row["warnings"])
        if not reports_summary and not issues:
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
                    for c in r["cards"]:
                        md_lines.append(f"  - Excluded [{c['id']}] {_escape_gfm_pipes(c['priority'])} "
                                        f"{_escape_gfm_pipes(c['title'])}")
        print("\n".join(md_lines))
    else:
        emit(data, args.json, lines)
    blocked = (invalid_reports or pending_review or blocked_ids or unmatched or stale_reports or scope_errors
               or unmatched_external or (ms_resolved and unchecked_external))
    return 1 if read_failed or (args.strict and blocked) else 0


# ---------------------------------------------------------------------------
# Snapshot, Restore & Round Archiving
# ---------------------------------------------------------------------------

def _backup_reports(*paths: Path) -> tuple[Path, ...]:
    """Apply a conventional run-level lock even for alternate case or links."""
    parents = (directory for p in paths for directory in (p.parent, resolve_path(p.parent, "backup parent")))
    return tuple(d.parent for d in parents if is_named_directory(d, "backups"))


def cmd_snapshot(args: argparse.Namespace) -> int:
    import secrets
    from ms_core import snapshot_targets
    from ms_transaction import MISSING, reports_context, require_revision, restore_hint, revision, warn_metadata

    try:
        raw_out = absolute_path(args.out, "Snapshot --out")
        out_dir = resolve_path(raw_out, "snapshot --out")
        context = getattr(args, "reports_dir", None)
        reports = absolute_path(context, "--reports-dir") if context is not None else None
        if reports is not None:
            _validate_reports_dir(reports)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if out_dir.exists() and not out_dir.is_dir():
        print(f"ERROR: Snapshot --out path exists and is not a directory: {out_dir}", file=sys.stderr)
        return 1
    manifest_path = out_dir / "manifest.json"
    files_dir = out_dir / "files"
    if files_dir.is_symlink() or manifest_path.is_symlink():
        print(f"ERROR: Snapshot files and manifest cannot be symlinks: {out_dir}", file=sys.stderr)
        return 1

    # The manifest is the only commit point. New files are never referenced
    # by the previous manifest, even on --overwrite or process interruption.
    before = revision(manifest_path)
    has_manifest = before != MISSING
    try:
        old = load_snapshot_manifest(out_dir)["files"] if has_manifest else []
    except ValueError as exc:
        print(f"ERROR: Snapshot --out '{out_dir}' contains a non-snapshot or corrupt manifest.json; "
              f"refusing to overwrite. {exc}", file=sys.stderr)
        return 1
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
    journal = out_dir / "journal.jsonl"
    if any("proposed_sha256" in e for e in old) or journal.exists() or journal.is_symlink():
        print(f"ERROR: Refusing to overwrite a recovery record at {out_dir}.", file=sys.stderr)
        return 1

    raw_targets = []
    unique_paths: dict[Path, None] = {}
    for fstr in args.files:
        raw_p = Path(fstr)
        if raw_p.is_symlink() and not raw_p.exists():
            print(f"ERROR: Snapshot --files path is a broken symlink: {raw_p}", file=sys.stderr)
            return 1
        try:
            src = resolve_path(fstr, "snapshot --files")
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        if src.is_dir():
            print(f"ERROR: Snapshot --files expects file paths, got directory: {src}", file=sys.stderr)
            return 1
        raw_targets.append(raw_p)
        unique_paths[src] = None
    try:
        snapshot_targets(list(unique_paths), out_dir)
        contexts = reports_context(raw_targets, reports)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    generation = secrets.token_hex(12)
    out_existed = out_dir.exists()
    files_existed = files_dir.exists()
    entries: list[dict[str, Any]] = []
    allocated: set[Path] = set()
    try:
        originals = {src: revision(src) for src in unique_paths}
        if any(original != MISSING for original in originals.values()):
            warn_metadata()
        out_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.name != "nt":
            os.chmod(out_dir, 0o700)
        files_dir.mkdir(mode=0o700, exist_ok=has_manifest)
        # Compare actual identities once even a new backup parent exists.
        contexts = reports_context([], extra=tuple(map(Path, contexts)) + _backup_reports(raw_out, out_dir))
        for idx, (src, initial) in enumerate(originals.items()):
            rel = None
            size = 0
            if initial != MISSING:
                bname = f"{idx:02d}_{src.name}"
                if has_manifest or len(os.fsencode(bname)) > 240:
                    bname = f"{idx:02d}_{generation}"
                dst = files_dir / bname
                with dst.open("xb"):
                    allocated.add(dst)
                shutil.copy2(src, dst)
                if os.name != "nt":
                    os.chmod(dst, 0o600)
                size = dst.stat().st_size
                rel = f"files/{bname}"
            entries.append({
                "original_path": str(src), "basename": src.name, "backup_rel": rel,
                "existed": initial != MISSING, "sha256": initial.digest,
                "size_bytes": size, "orig_mode": initial.mode,
            })
        manifest = {
            "created_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "backup_dir": str(out_dir),
            "reports_dirs": contexts,
            "files": entries,
        }
        for entry in entries:
            src = Path(entry["original_path"])
            if entry["existed"]:
                dst = out_dir / entry["backup_rel"]
                if dst.resolve() != dst or sha256_file(dst) != originals[src].digest:
                    raise OSError(f"Snapshot copy does not match source: {src}")
            require_revision(src, originals[src])
        require_revision(manifest_path, before)
        write_text_atomic(manifest_path, json.dumps(manifest, indent=2) + "\n")
    except BaseException as exc:
        # A signal can arrive *after* the manifest rename. Do not remove
        # files if a published manifest might already point at them.
        try:
            if revision(manifest_path) == before:
                for dst in allocated:
                    dst.unlink(missing_ok=True)
                if not files_existed and files_dir.is_dir():
                    files_dir.rmdir()
                if not out_existed and out_dir.is_dir():
                    out_dir.rmdir()
            else:
                print(f"WARNING: Manifest changed. Inspect the snapshot at {out_dir}.", file=sys.stderr)
        except OSError as cleanup:
            print(f"WARNING: Check snapshot staging files at {out_dir}: {cleanup}", file=sys.stderr)
        if not isinstance(exc, (OSError, ValueError)):
            raise
        print(f"ERROR: Snapshot failed for '{out_dir}': {exc}", file=sys.stderr)
        return 1
    if os.name != "nt":
        try:
            os.chmod(manifest_path, 0o600)
        except OSError:
            pass
    # Only retire verified files from the previous generation. Never
    # recursively delete an entire directory on the strength of a manifest.
    for idx, entry in enumerate(old):
        if not entry["existed"]:
            continue
        stale = out_dir / entry["backup_rel"]
        if stale.parent != files_dir or not stale.name.startswith(f"{idx:02d}_") or stale in allocated:
            continue
        try:
            if not stale.is_symlink() and stale.is_file() and sha256_file(stale) == entry["sha256"]:
                stale.unlink()
        except OSError as exc:
            print(f"WARNING: Previous backup retained at {stale}: {exc}", file=sys.stderr)

    restore_cmd = restore_hint(out_dir, reports)
    manifest["restore_command"] = restore_cmd
    lines = [
        f"Snapshot created: {out_dir}",
        f"Backed up {sum(1 for e in entries if e['existed'])} existing file(s) ({len(entries)} tracked).",
        f"Rollback command: {restore_cmd}",
    ]
    emit(manifest, args.json, lines)
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    from ms_transaction import Change, MISSING, Revision, commit, recovery_plan, reports_context, revision, warn_metadata

    try:
        raw_bk = absolute_path(args.backup, "Restore --backup")
        bk_dir = resolve_path(raw_bk, "restore --backup")
        manifest_path = bk_dir / "manifest.json"
        before = revision(manifest_path)
        manifest = load_snapshot_manifest(bk_dir)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    targets = [Path(e["original_path"]) for e in manifest["files"]]
    reports = getattr(args, "reports_dir", None)
    try:
        # Keep the run even when the backup was moved, and keep each linked
        # input's original parent even when the restore command is copied.
        extra = _backup_reports(raw_bk, bk_dir, Path(manifest["backup_dir"]))
        extra += tuple(Path(p) for p in manifest.get("reports_dirs", []))
        contexts = reports_context(targets, reports, extra)
        allowed, lock_lines = enforce_manuscript_write_lock(
            target_paths=targets,
            reports_dir=reports,
            global_config=getattr(args, "global_config", None),
            extra_reports_dirs=[Path(p) for p in contexts],
            dry_run=bool(args.dry_run),
        )
    except Exception as exc:
        print(f"ERROR: Write-lock check failed: {exc}", file=sys.stderr)
        return 1
    if not allowed:
        for ll in lock_lines:
            print(ll, file=sys.stderr)
        return 1

    inputs = {path: revision(path) for path in targets}
    journal = bk_dir / "journal.jsonl"
    journal_before = revision(journal)
    try:
        recovery = recovery_plan(bk_dir, manifest["files"], inputs)
    except (ValueError, RuntimeError) as exc:
        print(f"ERROR: Cannot read recovery journal: {exc}", file=sys.stderr)
        return 1
    divergent = [str(p) for p, status in recovery.items() if status.endswith("diverged")]
    if divergent and not args.dry_run:
        print("ERROR: Recovery target diverged. Inspect manually before recovery: "
              + ", ".join(divergent), file=sys.stderr)
        return 1

    # Stage restorations first, then removals. Only journaled recovery has
    # a known proposed revision. Ordinary snapshots intentionally roll back
    # later edits, including newly created files tracked as originally absent.
    changes = {}
    restored: list[str] = []
    removed: list[str] = []
    unchanged: list[str] = []
    for orig, entry in zip(targets, manifest["files"]):
        if recovery and recovery[orig] != "proposed":
            continue
        if not entry["existed"]:
            if inputs[orig] != MISSING:
                removed.append(str(orig))
            else:
                unchanged.append(str(orig))
            continue
        bk_file = bk_dir / entry["backup_rel"]
        mode = entry.get("orig_mode")
        if os.name == "nt":
            mode = None
        elif mode is None:
            mode = bk_file.stat().st_mode & 0o777
        saved = Revision(entry["sha256"], mode)
        if inputs[orig] == saved:
            unchanged.append(str(orig))
            continue
        changes[orig] = Change(bk_file, saved)
        restored.append(str(orig))
    for path in removed:
        changes[Path(path)] = Change(None, MISSING)
    if not args.dry_run:
        inputs[manifest_path] = before
        inputs[journal] = journal_before
        commit(changes, inputs, reports_dirs=contexts)
    elif changes:
        warn_metadata()

    result = {
        "backup_dir": str(bk_dir),
        "dry_run": bool(args.dry_run),
        "restored": restored,
        "removed_newly_created": removed,
        "unchanged": unchanged,
    }
    lines = [
        f"Restore {'(DRY RUN) ' if args.dry_run else ''}complete from {bk_dir}",
        f"Restored {len(restored)} file(s), removed {len(removed)} newly created file(s), "
        f"left {len(unchanged)} path(s) unchanged.",
    ] + [f"  - restored: {r}" for r in restored] + [f"  - removed:  {rm}" for rm in removed]
    if recovery:
        result["recovery_status"] = {str(p): state for p, state in recovery.items()}
        result["blocked_by_divergence"] = divergent
        lines.extend(f"  - {state}: {p}" for p, state in recovery.items())
        if divergent:
            lines.append("WARNING: Restore blocked by divergent files. Inspect manually.")
    emit(result, args.json, lines)
    return 0


def _round_order(folder: Path) -> tuple[int, str, str, int]:
    """New rounds have explicit order. The order of old same-second labels is unknowable."""
    marker = folder / ".round-sequence"
    if marker.is_symlink() or (marker.exists() and not marker.is_file()):
        raise OSError(f"Invalid archive sequence file: {marker}")
    if marker.is_file():
        value = read_text_utf8(marker).strip()
        if not re.fullmatch(r"[1-9][0-9]{0,20}", value):
            raise OSError(f"Malformed archive sequence: {marker}")
        return int(value), "", "", 0
    stamp = folder.name[:21]  # round_YYYYMMDD_HHMMSS
    label = folder.name[21:]
    suffix = re.search(r"_([0-9]+)$", label)
    return 0, stamp, label[:suffix.start()] if suffix else label, int(suffix[1]) if suffix else 1


def _archive_hash(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing, linked or nonregular archive input: {path}")
    return sha256_file(path)


def _archive_dependencies(folder: Path) -> dict[str, str]:
    """Record the exact evidence roots. The original seals bind their own inputs."""
    deep, reg = folder / "deep", folder / "regression"
    if deep.is_symlink() or reg.is_symlink():
        raise ValueError("Refusing linked review or comparison directory.")
    dependencies = {}
    research = _research_state(folder)
    if research == "pending":
        raise ValueError(f"Pending research. Run research-status --reports-dir {folder} before archiving.")
    if research:
        # Keep this local. Calling review_report_dir here would recurse when
        # checking an archived record, whose source files may have evolved.
        from ms_research import handoff
        if handoff(folder) is None:
            raise ValueError("Missing research record during archive verification.")
        for key in ("research/plan.json", "research/final.json"):
            dependencies[key] = _archive_hash(folder / key)
    paths = [deep / k for k in ("plan.json", "final.json", "receipts.json")]
    paths.extend(reg / k for k in ("plan.json", "reassessment.json", "unchanged.json", "abandoned.json"))
    paths.extend(reg.glob("position-*.json"))
    paths.extend(reg.glob("noedit-*.json"))
    for d in reg.glob("round-*"):
        if d.is_symlink():
            raise ValueError(f"Refusing linked comparison round: {d}")
        paths.append(d / "verdict.json")
    dependencies.update({p.relative_to(folder).as_posix(): _archive_hash(p)
                         for p in paths if p.exists() or p.is_symlink()})
    return dependencies


def _round_manifest(directory: Path, *, pending: bool = False) -> dict:
    from ms_review import read
    path = directory / "manifest.json"
    seal = directory / "manifest.sha256"
    if directory.is_symlink() or seal.is_symlink() or not seal.is_file() or (
        read_text_utf8(seal).strip() != _archive_hash(path)
    ):
        raise ValueError(f"Missing, linked or changed archive manifest: {path}")
    data = read(path)
    if (not isinstance(data, dict) or data.get("schema") != 1
            or data.get("run") != directory.parent.parent.name
            or data.get("sequence") != _round_order(directory)[0]
            or not data.get("sequence") or not isinstance(data.get("files"), dict)
            or not data["files"] or not isinstance(data.get("dependencies"), dict)
            or (not pending and directory.name != data.get("round"))):
        raise ValueError(f"Invalid or misplaced archive manifest: {path}")
    return data


def _check_archive_set(directory: Path, manifest: dict) -> None:
    files = {p.name: _archive_hash(p) for p in directory.glob("*.md")}
    if files != manifest["files"]:
        raise ValueError(f"Changed or incomplete archived report set: {directory}")
    if _archive_dependencies(directory.parent.parent) != manifest["dependencies"]:
        raise ValueError(f"Review or comparison evidence changed since archival: {directory}")


def _recorded_rounds(folder: Path):
    history = folder / "history"
    if history.is_symlink():
        raise ValueError(f"Refusing linked archive directory {history}")
    pending = history / ".pending-archive"
    if pending.exists() or pending.is_symlink():
        raise ValueError("Incomplete archive. Retry archive-round before continuing.")
    for d in history.glob("round_*"):
        if not d.is_symlink() and d.is_dir() and any(
                p.exists() or p.is_symlink() for p in (d / "manifest.json", d / "manifest.sha256")):
            yield d, _round_manifest(d)


def review_report_dir(folder: Path) -> Path:
    """Resolve the complete review, never a latest-per-filename history merge."""
    matches = [(d, m) for d, m in _recorded_rounds(folder)
               if "deep/final.json" in m["dependencies"] or "regression/plan.json" in m["dependencies"]]
    if not matches:
        return folder
    if len(matches) != 1 or any(p.name not in SKIP_NAMES for p in folder.glob("*.md")):
        raise ValueError("Mixed active and archived reports or ambiguous review archive.")
    directory, manifest = matches[0]
    _check_archive_set(directory, manifest)
    return directory


def has_unchanged_archive(folder: Path) -> bool:
    """A closed, unchanged comparison can be archived without opening round 0."""
    path = folder / "regression" / "plan.json"
    if not path.is_file() or (folder / "regression").is_symlink():
        return False
    directory = review_report_dir(folder)
    return directory != folder and _round_manifest(directory).get("unchanged_regression_plan_sha256") == _archive_hash(path)


def _recover_archive(folder: Path) -> None:
    """Restore a pending move without replacing any intervening edits."""
    import secrets
    pending = folder / "history" / ".pending-archive"
    if not pending.exists() and not pending.is_symlink():
        return
    record = _round_manifest(pending, pending=True)
    metadata = {".round-sequence", "manifest.json", "manifest.sha256"}
    for moved in list(pending.iterdir()):
        if moved.name in metadata:
            continue
        if not moved.match("*.md") or _archive_hash(moved) != record["files"].get(moved.name):
            raise ValueError(f"Archive recovery needs manual inspection. Preserve {pending} and {folder}.")
        original = folder / moved.name
        # Both directories are on the same filesystem. An exclusive link also
        # permits recovery after interruption between this operation and unlink.
        if original.is_symlink() or (original.exists() and not original.samefile(moved)):
            raise ValueError(f"Archive interrupted. Preserve both {original} and {moved} and reconcile before retry.")
        if not original.exists():
            os.link(moved, original)
        moved.unlink()
    if not record["files"].keys() <= {p.name for p in folder.glob("*.md") if p.is_file() and not p.is_symlink()}:
        raise ValueError(f"Missing files during recovery. Reconcile {pending} and {folder} before retry.")
    # Retire the intact journal before removing only our own control files.
    retired = pending.with_name(".archive-recovered-" + secrets.token_hex(12))
    pending.rename(retired)
    for name in metadata:
        (retired / name).unlink()
    retired.rmdir()


def _publish_archive(folder: Path, label: str, record: dict) -> Path:
    """Stage an intact journal, move and verify the reports, then publish by rename."""
    import tempfile
    history = folder / "history"
    sequence = 1 + max((_round_order(p)[0] for p in history.glob("round_*")
                        if p.is_dir() and not p.is_symlink()), default=0)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")
    suffix = f"_{re.sub(r'[^A-Za-z0-9_-]+', '_', label)}" if label else ""
    base = f"round_{stamp}{suffix}"
    dest = history / base
    counter = 2
    while dest.exists() or dest.is_symlink():
        dest = history / f"{base}_{counter}"
        counter += 1
    pending = history / ".pending-archive"
    record.update(schema=1, run=folder.name, round=dest.name, sequence=sequence, label=label)
    with tempfile.TemporaryDirectory(dir=history, prefix=".archive-start-") as tmp:
        stage = Path(tmp) / "journal"
        stage.mkdir()
        write_text_atomic(stage / ".round-sequence", f"{sequence}\n")
        write_text_atomic(stage / "manifest.json", json.dumps(record, indent=2, sort_keys=True) + "\n")
        write_text_atomic(stage / "manifest.sha256", _archive_hash(stage / "manifest.json") + "\n")
        stage.rename(pending)
    try:
        for name, digest in record["files"].items():
            src = folder / name
            if _archive_hash(src) != digest:
                raise ValueError(f"Changed during archival: {src}")
            src.rename(pending / name)
        if _round_manifest(pending, pending=True) != record:
            raise ValueError("Pending archive metadata changed before publication.")
        _check_archive_set(pending, record)
        if record.get("sources_verified"):
            for path, digest in record["sources"].items():
                if _archive_hash(Path(path)) != digest:
                    raise ValueError(f"Source changed during archival: {path}")
        if any(p.name not in record["kept_files"] for p in folder.glob("*.md")):
            raise ValueError("Reports changed during archival.")
        pending.rename(dest)
    except BaseException:
        _recover_archive(folder)
        raise
    return dest


def _unchanged_convergence(deep: Path, plan: dict, verified: dict) -> None:
    from ms_review import read
    if verified.get("unresolved_objections"):
        raise ValueError("Unresolved scientific objections. Use --label reviewed.")
    if plan.get("dispatch_version",0) >= 4:
        from ms_transfers import check_unchanged_protection
        main = next(Path(f["path"]) for f in plan["sources"] if f["role"]=="main")
        check_unchanged_protection(read(deep / "placements.json"), read_text_utf8(main))
    if verified.get("coherent") is False:
        raise ValueError("Editorial conflicts unresolved. Use --label reviewed.")
    if verified.get("direction") == "hold":
        raise ValueError("Scientific direction unresolved. Use --label reviewed.")
    if (verified.get("comprehension") or {}).get("verdict") != "pass":
        raise ValueError("Whole-manuscript comprehension did not pass. Use --label reviewed.")
    # An eligible alternate thesis cannot repair an unsupported assertion in
    # the unchanged manuscript. Include failed challenges and inherited holds.
    claims = read(deep / "claims.json")["claims"]
    blocked = {k.split(":")[1] for k in verified["unresolved"] + verified["dropped"]
               if k.startswith(("claim:", "challenge:"))}
    if plan["schema"] >= 6:
        blocked.update(set(claims) - set(read(deep / "final.json")["verified_claims"]))
    retained = sorted(k for k in blocked if any(
        plan["blocks"][b]["tier"] in ("main", "supplement") for b in claims[k]["blocks"]))
    if retained:
        raise ValueError(f"Scientific checks unresolved for {retained}. Use --label reviewed.")


def _unchanged_cards(folder: Path, reports: list[Path], plan: dict | None) -> dict[str, str]:
    """Record structured dispositions, never infer completion from an approval or a log sentence."""
    from ms_regression import load
    from ms_review import read, receipts
    cards = {card["id"]: card["fields"] for path in reports for card in parse_report(path)["cards"]}
    resolved = {key: "rejected" for key, fields in cards.items() if card_status(fields) == "rejected"}
    root = folder / "regression"
    proof = folder / "deep" / "receipts.json"
    if plan and proof.is_file():
        # verify_archive already checked receipts on a planned unchanged synthesis.
        # A review-only decision may also explicitly decline or defer all moves.
        if not (root / "plan.json").is_file():
            receipts(proof.parent, plan, proof)
        for key, item in read(proof).items():
            if item["state"] not in ("deferred", "rejected"):
                raise ValueError(f"{key}: an applied transfer requires a revision comparison.")
            resolved.setdefault(key, item["state"])
    if cards.keys() - resolved.keys() and (root / "reassessment.json").is_file():
        # verify_archive checked the planned experiment roster, actual outcomes,
        # audit and approved decision. Matching an ID alone cannot settle an edit.
        requested = load(root, "plan.json")["position"]["experiments"]
        results = read(root / "reassessment.json")["assessment"]["results"]
        analyses = {"verify_experiment", "sensitivity_check", "false_falsification_check", "leakage_audit",
                    "external_validation", "mechanistic_analysis", "baseline_benchmark", "ablation_study",
                    "boundary_failure_analysis", "scaling_case_study", "optional_external_experiment",
                    "compute_verification", "new_analysis", "rebuttal_experiment", "novelty_analysis",
                    "rescue_candidate"}
        done = {key for key in requested if key in cards and key not in resolved
                and _unquote_token(cards[key]["Category"]) in analyses
                and results[key]["outcome"] != "NOT_RUN" and results[key]["verified"] is True}
        for key in done:
            if set(parse_dependencies(cards[key]["Depends On"])) <= done:
                resolved[key] = "verified experiment"
    pending = sorted(cards.keys() - resolved.keys())
    if pending:
        raise ValueError(f"Unchanged manuscript has unresolved cards: {pending}. "
                         "Record actual author decisions or use --label reviewed.")
    return resolved


def _standalone_disposition(args, reports: list[Path], label: str) -> dict:
    """Only explicit paths authorise live source reads outside the report set."""
    manuscripts = _authorised_inputs(getattr(args, "manuscript", []), "--manuscript")
    external = _authorised_inputs(getattr(args, "external", []), "--external")
    return verify_standalone_reports(reports, manuscripts, external, require_live=label == "rejected")


def _archive_round(args: argparse.Namespace) -> dict:
    from ms_lifecycle import planning_lock
    folder = resolve_path(args.reports_dir, "--reports-dir")
    if not folder.is_dir():
        raise ValueError(f"Reports directory not found: {folder}")
    if folder.parent.name=="history" and folder.name.startswith("round_"):
        raise ValueError("Select the active run, never an archived report directory.")
    if (folder / "run_meta.json").is_file():
        # Research and comparison plans use this same lock. Hold it from
        # before discovery through the final rename, outside the history lock.
        with planning_lock(folder.parent):
            return _archive_local(args, folder)
    return _archive_local(args, folder)


def _archive_local(args: argparse.Namespace, folder: Path) -> dict:
    from ms_lifecycle import planning_lock
    from ms_regression import verify_archive
    from ms_review import close, load_plan
    history = folder / "history"
    if history.is_symlink():
        raise ValueError(f"Refusing linked archive directory {history}")
    if (history / ".pending-archive").exists() or (history / ".pending-archive").is_symlink():
        with planning_lock(history):
            _recover_archive(folder)
    only = getattr(args, "only", []) or []
    if only and args.keep_file:
        raise ValueError("Cannot combine --only and --keep-file.")
    available = {p.name: p for p in folder.glob("*.md")}
    if only:
        names = set()
        for item in only:
            p = Path(item)
            if p.parent != Path(".") and resolve_path(p.parent, "--only") != folder:
                raise ValueError(f"--only path '{item}' is outside --reports-dir '{folder}'.")
            if p.name not in available:
                raise ValueError(f"--only file '{item}' not found among active *.md files in {folder}.")
            names.add(p.name)
    else:
        keep = {"DEFERRED_BACKLOG.md"} | {Path(k).name for k in args.keep_file or []}
        names = set(available) - keep
    label = (args.label or "").strip().casefold()
    disposition = label in {"reviewed", "rejected", "converged"}
    dependencies = _archive_dependencies(folder)
    deep = folder / "deep"
    reviewed = "deep/plan.json" in dependencies
    comparison = "regression/plan.json" in dependencies
    if "research/plan.json" in dependencies and not comparison and label != "reviewed":
        raise ValueError("Research requires a checked synthesis or archive with --label reviewed.")
    if reviewed and "deep/final.json" not in dependencies:
        raise ValueError("Finish the review before archiving its reports.")
    if not reviewed and "deep/final.json" in dependencies:
        raise ValueError("Missing review plan.")
    if _standalone_state(folder) == "pending":
        raise ValueError("Finish or explicitly cancel the pending standalone review.")
    if (reviewed or comparison or disposition) and set(available) - names - {"DEFERRED_BACKLOG.md"}:
        raise ValueError("Archive the complete report and log set together.")
    digests = {name: _archive_hash(available[name]) for name in sorted(names)}
    record = dict(files=digests, kept_files=sorted(set(available) - names), dependencies=dependencies)
    compared = verify_archive(folder, label)
    if not compared and comparison and label != "reviewed" and "regression/unchanged.json" in dependencies:
        # A successful no-edit reconciliation may just have sealed its auditor.
        # Admit only that exact addition. Do not refresh any earlier dependencies.
        from ms_review import digest, read
        audit = read(folder / "regression" / "unchanged.json")
        key = "regression/noedit-" + digest(audit) + ".json"
        if key not in dependencies and (folder / key).exists():
            expected = _archive_hash(folder / key)
            if read(folder / key) != audit:
                raise ValueError("No-edit reconciliation changed while archiving.")
            dependencies[key] = expected
    reports = [available[n] for n in digests if n not in SKIP_NAMES]
    abandoned = "regression/abandoned.json" in dependencies
    if reviewed:
        plan = load_plan(deep, live=not (compared or abandoned))
        verified = close(deep, plan, check_only=True, historical=(label == "reviewed"))
        if not compared and label == "converged":
            _unchanged_convergence(deep, plan, verified)
        record.update(review_schema=plan["schema"], sources={s["path"]: s["sha256"] for s in plan["sources"]},
                      sources_verified=not (compared or abandoned), historical_only=verified.get("historical_only", False))
    elif label == "converged" and not (compared or (comparison and "EXPERIMENT_LOG.md" in digests)):
        raise ValueError("Convergence requires a verified review or comparison. Use --label reviewed.")
    elif reports:
        # Keep selective maintenance available for malformed legacy files.
        # Plain notes in a flat directory do not constitute a report disposition.
        supplied = getattr(args, "manuscript", []) or getattr(args, "external", [])
        if disposition or supplied or (not only and ((folder / "run_meta.json").exists() or
                any(read_text_utf8(p).lstrip().startswith("---") for p in reports))):
            record.update(_standalone_disposition(args, reports, label))
    if label == "converged" and not compared and reports:
        record["card_dispositions"] = _unchanged_cards(folder, reports, plan if reviewed else None)
    if label == "rejected":
        statuses = {card_status(card["fields"]) for path in reports for card in parse_report(path)["cards"]}
        if statuses != {"rejected"}:
            raise ValueError("A rejected disposition requires at least one rejection and no active cards.")
    if comparison and not (compared or abandoned):
        record["unchanged_regression_plan_sha256"] = dependencies["regression/plan.json"]
    result = dict(reports_dir=str(folder), archive_dir=None, moved_files=list(digests), kept_files=record["kept_files"])
    if not names:
        return result
    if (reviewed or comparison) and review_report_dir(folder) != folder:
        raise ValueError("This review is already archived. Use a fresh run.")
    record["check_version"] = "0.25.0"
    if "sources_verified" in record:
        result["sources_verified"] = record["sources_verified"]
    if record.get("historical_only"):
        result["historical_only"] = True
    history.mkdir(exist_ok=True)
    with planning_lock(history):
        result["archive_dir"] = str(_publish_archive(folder, args.label, record))
    return result


def cmd_archive_round(args: argparse.Namespace) -> int:
    try:
        data = _archive_round(args)
    except (ValueError, KeyError, TypeError, IndexError, RuntimeError, AttributeError, OSError) as exc:
        print(f"ERROR: Cannot record convergence or archive the revision. {exc}", file=sys.stderr)
        return 1
    moved = data["moved_files"]
    if moved:
        lines = [f"Archived {len(moved)} report/log file(s) to {data['archive_dir']}"] + [f"  - {m}" for m in moved]
        if data.get("sources_verified") is False:
            lines.append("The original live sources were not reverified.")
        if data.get("historical_only"):
            lines.append("Historical record only. This confers no current approval.")
    else:
        lines = [f"No report/log files to archive in {data['reports_dir']}."]
    if data["kept_files"]:
        lines.append(f"Kept active: {data['kept_files']}")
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
        env_override = os.environ["MS_STUDIO_GLOBAL_CONFIG"]
        if not env_override.strip():
            raise ValueError("MS_STUDIO_GLOBAL_CONFIG environment variable is set but empty.")
        return absolute_path(env_override, "MS_STUDIO_GLOBAL_CONFIG")
    return _default_global_config()


def _load_config_file(path: Path | None) -> dict[str, bool]:
    if path is None:
        return {}
    if path.is_symlink() and not path.exists():
        raise ValueError(f"Broken symlink at config path: {path}")
    resolve_path(path, "config path")
    try:
        path.stat()
    except FileNotFoundError:
        return {}
    if not path.is_file():
        raise ValueError(f"Config path is not a regular file: {path}")

    def unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        values: dict[str, Any] = {}
        for key, value in pairs:
            if key in values:
                raise ValueError(f"Duplicate config key {key!r} in {path}")
            values[key] = value
        return values

    raw = json.loads(read_text_utf8(path), object_pairs_hook=unique_keys)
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
    resolve_path(reports_dir, flag)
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
    try:
        raw_root = absolute_path(args.reports_root, "--reports-root")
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
        "records_schema": 2,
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
        # A run link can have two distinct parents with independent
        # policies. Also resolve the link's *container*, which may itself
        # be reached through a link/.. hop or an alternate spelling.
        seen_parents: set[Path] = set()
        physical = resolve_path(reports_dir, "--reports-dir")
        parents = [physical.parent]
        if reports_dir.name != "..":
            parents.insert(0, reports_dir.parent)
        for parent_dir in parents:
            resolved = resolve_path(parent_dir, "reports parent")
            if resolved in seen_parents:
                continue
            if (has_run_meta or is_named_directory(parent_dir, "manuscript_reports")
                    or is_named_directory(resolved, "manuscript_reports")):
                seen_parents.add(resolved)
                p_cfg = parent_dir / "studio_config.json"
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
        "parent_overrides_by_path": {str(p): ov for p, ov in parent_entries if ov},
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
    for parent, overrides in state["parent_overrides_by_path"].items():
        lines.append(f"  Parent overrides: {overrides} ({parent})")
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
    gpath = absolute_path(global_config, "--global-config") if global_config else None
    candidate_rdirs: list[Path] = []
    seen: set[str] = set()

    def _add(p: Path) -> None:
        logical = absolute_path(p, "reports directory")
        # Never deduplicate by resolved run alone. Two links can impose
        # distinct parent locks on the same physical run.
        if str(logical) not in seen:
            seen.add(str(logical))
            candidate_rdirs.append(logical)

    if reports_dir is not None:
        _add(Path(reports_dir))
    for extra in (extra_reports_dirs or []):
        _add(extra)
    for tp in target_paths:
        raw_parent = absolute_path(tp, "manuscript target").parent
        res_parent = resolve_path(tp, "manuscript target").parent
        for parent in (raw_parent, res_parent):
            _add(parent / "manuscript_reports")

    if not candidate_rdirs:
        allowed, _, lines = check_write_allowed("manuscript", gpath, None)
        return allowed, ([] if allowed else lines)

    for rdir in candidate_rdirs:
        allowed, _, lines = check_write_allowed("manuscript", gpath, rdir)
        if not allowed:
            return False, lines
    return True, []


@contextmanager
def _config_lock(path: Path):
    """Lock a stable object. Atomic publication replaces the config inode."""
    resolve_path(path, "config path")
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        import msvcrt
        marker = path.parent / ".ms-config.lock"
        if (path == marker or marker.is_symlink() or
                (marker.exists() and (not marker.is_file() or marker.stat().st_nlink > 1))):
            raise ValueError(f"Invalid settings lock: {marker}")
        # Keep the marker. Unlinking it would split waiters across files.
        with marker.open("a+b") as handle:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            yield
    else:
        import fcntl
        import time

        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            deadline = time.monotonic() + 5
            while True:
                try:
                    fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise ValueError(f"Settings busy at {path.parent}. Retry the update.") from None
                    time.sleep(0.025)
            yield
        finally:
            os.close(directory)


def cmd_config(args: argparse.Namespace) -> int:
    if args.reports_dir is not None and str(args.reports_dir).strip() == "":
        print("ERROR: --reports-dir cannot be empty.", file=sys.stderr)
        return 1
    if args.global_config is not None and str(args.global_config).strip() == "":
        print("ERROR: --global-config cannot be empty.", file=sys.stderr)
        return 1
    try:
        global_path = absolute_path(args.global_config, "--global-config") if args.global_config else _default_global_config_path()
        reports_dir = absolute_path(args.reports_dir, "--reports-dir") if args.reports_dir else None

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

            changes: dict[str, bool] = {}
            if args.read_only or args.allow_all:
                changes.update(dict.fromkeys(DEFAULT_STUDIO_CONFIG, bool(args.allow_all)))
            if ms_bool is not None:
                changes["allow_manuscript_edits"] = ms_bool
            if pl_bool is not None:
                changes["allow_plugin_edits"] = pl_bool
            if not changes:
                print(
                    "ERROR: Specify --read-only, --allow-all, --allow-manuscript-edits true|false, "
                    "or --allow-plugin-edits true|false.",
                    file=sys.stderr,
                )
                return 1

            with _config_lock(target_path):
                # Replacing a linked file would silently detach a shared policy.
                # Linked directories are fine and use the same physical lock.
                if target_path.is_symlink() or (target_path.exists() and target_path.stat().st_nlink > 1):
                    raise ValueError(f"Cannot replace linked settings file: {target_path}")
                state = _effective_config(global_path, reports_dir)
                previous = state[f"{args.scope}_overrides"]
                current = {**DEFAULT_STUDIO_CONFIG, **previous}
                updated = {**current, **changes}
                existed = target_path.exists()
                changed = not existed or updated != current
                if changed:
                    if existed:
                        from ms_transaction import warn_metadata
                        warn_metadata()
                    write_text_atomic(target_path, json.dumps(updated, indent=2) + "\n")
                    state = _effective_config(global_path, reports_dir)
            state["changed"] = changed
            state.pop("_parent_entries", None)
            state["written_path"] = str(target_path)
            lines = [
                f"{'Updated' if changed else 'Unchanged'} {args.scope} config: {target_path}",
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
            for parent, overrides in state["parent_overrides_by_path"].items():
                lines.append(f"Parent config: {parent} ({overrides})")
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
            root_p = resolve_path(raw_root, "--reports-root")
        except (ValueError, OSError, RuntimeError) as exc:
            print(f"ERROR: Invalid --reports-root path '{raw_root}': {exc}", file=sys.stderr)
            return 1
        if not root_p.is_dir():
            print(f"ERROR: --reports-root directory not found: {root_p}", file=sys.stderr)
            return 1
        for child in sorted(root_p.iterdir()):
            if child.is_dir() and child.name not in SKIP_SUBDIRS:
                has_meta = (child / "run_meta.json").is_file()
                has_md = bool(_report_files(child))
                pending = _pending_review(child)
                if active_only and not (has_md or pending):
                    continue
                has_hist = (not (child / "history").is_symlink()
                            and any((child / "history").glob("round_*")))
                if has_meta and not has_md and not has_hist and not pending:
                    meta_obj = _load_run_meta(child)
                    lbl = meta_obj.get("label") if meta_obj is not None else None
                    if isinstance(lbl, str) and lbl in {"ms-format", "polish"}:
                        continue
                if has_meta or has_md or has_hist or pending:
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
            rp = resolve_path(rr, "--run")
        except (ValueError, OSError, RuntimeError) as exc:
            print(f"ERROR: Invalid --run path '{rr}': {exc}", file=sys.stderr)
            return 1
        if not rp.is_dir():
            print(f"ERROR: Run directory not found: {rp}", file=sys.stderr)
            return 1
        if rp not in seen_dirs:
            seen_dirs.add(rp)
            run_dirs.append(rp)

    runs_summary: list[dict[str, Any]] = []
    target_hits: dict[tuple[str, str, str], dict[str, list[dict[str, Any]]]] = collections.defaultdict(
        lambda: collections.defaultdict(list)
    )
    all_high_cards: list[dict[str, Any]] = []
    read_failed = False
    for rdir in run_dirs:
        if _is_archive_folder(rdir):
            print("ERROR: Use the original run folder, not an archived round, for compare-runs.", file=sys.stderr)
            return 1
        status = _run_status(rdir)
        pending = status["pending_review"]
        sealed_dir = None
        sealed = None
        historical = None
        roster_errors = []
        if not pending and (rdir / "deep" / "final.json").is_file():
            try:
                sealed_dir, sealed, historical = _check_review_roster(rdir)
            except (ValueError, OSError, TypeError, KeyError, AttributeError) as exc:
                roster_errors.append(f"Check the sealed review with review-status: {exc}")
        meta = {} if status["metadata_error"] else (_load_run_meta(rdir) or {})
        run_id = str(meta.get("run_id") or rdir.name)
        agent = str(meta.get("agent") or "unknown")
        model = str(meta.get("model") or "unknown")
        started_at = str(meta.get("started_at") or meta.get("created_at") or "")

        # Merge latest report per filename across archived rounds (oldest->newest) and active reports
        # so staged Wave-1 + Wave-2 /ms-studio runs compare all specialist reports without double-counting.
        active_mds = (_report_files(rdir) if sealed is None else
                      sorted(sealed) if sealed_dir == rdir else [])
        by_name: dict[str, tuple[Path, str]] = {}
        if sealed_dir and sealed_dir != rdir and not active_only:
            for cp in sealed:
                by_name[cp.name] = (cp, sealed_dir.name)
        elif not sealed_dir and not active_only and not pending and not roster_errors:
            try:
                for cand_round in _checked_history(rdir):
                    for cp in _report_files(cand_round):
                        by_name[cp.name] = (cp, cand_round.name)
            except (OSError, ValueError, TypeError, KeyError) as exc:
                if isinstance(exc, OSError):
                    read_failed = True
                    print(f"ERROR: {exc}", file=sys.stderr)
                roster_errors.append(f"Archive integrity check failed: {exc}")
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
        report_errors: dict[str, list[str]] = {}
        records = _inventory_records(report_paths, [], [], sealed=sealed)
        scope_errors = roster_errors + _scope_errors(records)
        graph = _active_graph(records)
        blocked_ids = _blocked_ids(graph)
        blocked_set = set(blocked_ids)
        for rp, parsed in zip(report_paths, records):
            if not parsed["valid"]:
                invalid_files.append(rp.name)
                report_errors[rp.name] = parsed["errors"]
                read_failed |= bool(parsed.get("read_error"))
                continue
            if pending or scope_errors:
                continue
            version = parsed["version"]
            for c in parsed["cards"]:
                flds = c["fields"]
                st = card_status(flds)
                if st == "rejected" or c["id"] in blocked_set:
                    continue
                pr = _first_line(flds, "Priority", "MEDIUM").strip("` ").upper()
                tgt = _logical_target(flds)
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
                    "category": card_category(flds),
                    "target_key": tkey,
                    "target_file": parsed["targets"].get(c["id"], ""),
                    "manuscript_version": version,
                    "title": c["title"],
                }
                if tkey not in GENERIC_TARGETS:
                    target_hits[(card_rec["target_file"], version, tkey)][str(rdir)].append(card_rec)
                if pr == "HIGH":
                    all_high_cards.append(card_rec)

        runs_summary.append({
            "run_id": run_id,
            "run_dir": str(rdir),
            "agent": agent,
            "model": model,
            "started_at": started_at,
            "created_at": started_at,
            "source": "pending" if pending else "historical" if historical else source,
            "historical_record": historical,
            **status,
            "blocked_ids": blocked_ids,
            "dependency_cycle": dependency_cycle(graph),
            "scope_errors": scope_errors,
            "report_errors": report_errors,
            "report_count": len(report_paths),
            "active_card_count": active_cards,
            "priorities": prio_counts,
            "invalid_reports": invalid_files,
        })

    consensus_targets: list[dict[str, Any]] = []
    consensus_keys: set[tuple[str, str, str]] = set()
    for key, by_run in target_hits.items():
        if len(by_run) >= 2:
            consensus_keys.add(key)
            source_file, version, tkey = key
            high_cnt = sum(1 for cards in by_run.values() for c in cards if c["priority"] == "HIGH")
            consensus_targets.append({
                "target_key": tkey,
                "target_file": source_file,
                "manuscript_version": version,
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

    unique_high = [c for c in all_high_cards
                   if (c["target_file"], c["manuscript_version"], c["target_key"]) not in consensus_keys]
    counts = collections.Counter(r["run_id"] for r in runs_summary)
    warnings = [f"Repeated run ID {rid}. Copied directories may share provenance."
                for rid, n in counts.items() if n > 1]
    pending_runs = [r["run_dir"] for r in runs_summary if r["pending_review"]]

    data = {
        "run_count": len(runs_summary),
        "runs": runs_summary,
        "consensus_targets": consensus_targets,
        "unique_high_findings": unique_high,
        "pending_run_dirs": pending_runs,
        "warnings": warnings,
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
    for warning in warnings:
        lines.append(f"**Warning** {warning}")
    for row in runs_summary:
        if row["pending_review"]:
            lines.append(_resume_hint(Path(row["run_dir"]), row))
        if row["blocked_ids"]:
            lines.append(f'{row["run_id"]}: blocked by prerequisites: {", ".join(row["blocked_ids"])}')
        lines.extend(f'{row["run_id"]}: {error}' for error in row["scope_errors"])
    lines.append("Target overlap requires matching source paths and manuscript hashes. It does not establish independent agreement.")
    if consensus_targets:
        lines.append(f"## Target overlap (flagged by >=2 runs: {len(consensus_targets)})")
        lines.append("")
        lines.append("| File · version | Target | Runs | HIGH | Flagged By (IDs) |")
        lines.append("|---|---|---|---|---|")
        for ct in consensus_targets:
            by_str = "; ".join(
                f"{_escape_gfm_pipes(x['model'])} ({', '.join(x['ids'])})" for x in ct["runs"]
            )
            file_version = f"{ct['target_file'] or '(unspecified)'} · {ct['manuscript_version'][:12]}"
            lines.append(f"| {_md_code_cell(file_version)} | {_md_code_cell(ct['target_key'])} | {ct['run_count']} | {ct['high_count']} | {by_str} |")
    else:
        lines.append("Target overlap (flagged by >=2 runs): 0")
    if unique_high:
        lines.append("")
        lines.append(f"## Run-Unique HIGH Findings ({len(unique_high)})")
        for u in unique_high:
            lines.append(
                f"- [{u['id']}] ({u['agent']}/{u['model']}) "
                f"`{u['target_file'] or '(unspecified)'} · {u['manuscript_version'][:12]}` "
                f"`{u['target_key'] or 'general'}`: {u['title']}"
            )
    invalid_runs = [r for r in runs_summary if r["invalid_reports"] or r["scope_errors"] or r["blocked_ids"]]
    if invalid_runs:
        lines.append("")
        lines.append(f"**Invalid reports detected across {len(invalid_runs)} run(s):**")
        for r in invalid_runs:
            lines.append(f"- `{r['run_id']}`: {', '.join(f'`{f}`' for f in r['invalid_reports'])}")
    emit(data, args.json, lines)
    return 1 if read_failed or (getattr(args, "strict", False) and (invalid_runs or pending_runs)) else 0
