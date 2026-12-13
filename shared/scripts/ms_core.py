#!/usr/bin/env python3
"""ms_core.py — Shared I/O, single-pass Markdown scanner, span masking, and YAML frontmatter parser."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import stat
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
    orig_mode: int | None = None
    if os.name != "nt":
        try:
            orig_mode = stat.S_IMODE(path.stat().st_mode)
        except OSError:
            orig_mode = None
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    try:
        with tmp.open("w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        if orig_mode is not None:
            os.chmod(tmp, orig_mode)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def emit(data: dict[str, Any], as_json: bool, lines: list[str]) -> None:
    if as_json:
        print(json.dumps(data, indent=2, sort_keys=False))
    else:
        print("\n".join(lines))


def resolve_path(raw: str, label: str) -> Path:
    if not str(raw).strip():
        raise ValueError(f"{label} cannot be empty.")
    try:
        return Path(raw).resolve()
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"Invalid {label} '{raw}': {exc}") from exc


def load_snapshot_manifest(bk_dir: Path) -> dict[str, Any]:
    manifest_path = bk_dir / "manifest.json"
    if not manifest_path.is_file():
        raise ValueError(f"Snapshot manifest not found: {manifest_path}")
    try:
        data = json.loads(read_text_utf8(manifest_path))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid snapshot manifest JSON at {manifest_path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"Invalid snapshot manifest at {manifest_path}: expected JSON object.")
    if not isinstance(data.get("backup_dir"), str) or not isinstance(data.get("created_at"), str):
        raise ValueError(f"Invalid snapshot manifest at {manifest_path}: missing 'backup_dir' or 'created_at'.")
    files = data.get("files")
    if not isinstance(files, list):
        raise ValueError(f"Invalid snapshot manifest at {manifest_path}: missing 'files' list.")
    for idx, entry in enumerate(files):
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("original_path"), str)
            or not isinstance(entry.get("existed"), bool)
        ):
            raise ValueError(f"Invalid snapshot manifest entry #{idx} at {manifest_path}.")
        if entry["existed"] and (
            not isinstance(entry.get("backup_rel"), str) or not isinstance(entry.get("sha256"), str)
        ):
            raise ValueError(f"Invalid snapshot manifest backup entry #{idx} at {manifest_path}.")
    return data


def is_valid_snapshot_manifest(manifest_path: Path) -> bool:
    try:
        load_snapshot_manifest(manifest_path.parent)
        return True
    except ValueError:
        return False


def heading_level(line: str) -> int:
    m = re.match(r"^(#{1,6})\s+", line)
    return len(m.group(1)) if m else 0


# ---------------------------------------------------------------------------
# Single-pass CommonMark fence, display-math & References scanner
# ---------------------------------------------------------------------------

REF_HEADING_RE = re.compile(
    r"^(#{1,3})\s+(?:\d+[.)]\s+)?"
    r"(?:(?:(?:Supplementary|Supplemental|Supporting)(?:\s+(?:Information|Materials?))?|Extended Data|(?:Online|STAR)\s+Methods|Methods)\s+)?"
    r"(?:References(?:\s+and\s+Notes)?|Bibliography)(?:\s*[:—–-].*)?(?:\s+#+)?\s*$",
    re.IGNORECASE,
)
PLACEHOLDER_OPEN_RE = re.compile(
    r"<!--\s*FIGURE-PLACEHOLDER:\s*([^|>]+?)(?:\|\s*status:\s*([^>]+?))?\s*-->",
    re.IGNORECASE,
)
PLACEHOLDER_CLOSE_RE = re.compile(r"<!--\s*/FIGURE-PLACEHOLDER\s*-->", re.IGNORECASE)
CAPTION_SEP = (
    r"(?:\*\*\s*(?:\||\.|:|—(?![^.]*?\s+—\s+)|[–-]\s+(?![^.]*?\s+[–-]\s+))"
    r"|\s*(?:\||\.|:|—|[–-]\s+(?![sS]?\d+[a-zA-Z]?(?:\s*(?:[–-]|,(?!\d{3}(?!\d))|\band\b|&)\s*[sS]?\d+[a-zA-Z]?)*\*\*)))"
)
CAPTION_START_RE = re.compile(
    rf"^\*\*(?:(?:(?:Extended Data|(?-i:ED))\s+|(?:Supplementary|Supplemental|Supporting)\s+)?(?:Fig(?:ure)?\.?|Table)\s*S?\d+|(?:(?:Supplementary|Supplemental|Supporting)\s+Note\s*S?|Note\s*S)\d+|S\d+\s+(?:Fig|Table|Text)){CAPTION_SEP}",
    re.IGNORECASE,
)
_PANEL_SEQ = r"[a-zA-Z](?:\s*(?:,\s*(?:and\b|&)|[–-]|,|&|\band\b)\s*[a-zA-Z])*"
PANEL_CONT_RE = re.compile(rf"^\*\*(?:\({_PANEL_SEQ}\)|{_PANEL_SEQ})[.,:]?\*\*")
_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
LINK_REF_DEF_RE = re.compile(r"^\s*\[([^\]]+)\]:\s+\S")
HR_RE = re.compile(r"^\s*[-*_]{3,}\s*$")
BRACKET_CITE_RE = re.compile(r"\[(\d+(?:\s*[–-]\s*\d+)?(?:\s*,\s*\d+(?:\s*[–-]\s*\d+)?)*)\]")
MASK_TOKEN_RE = re.compile(r"\x00MSK(\d+)\x00")
_DD_MATH_RE = re.compile(r"(?<!\\)(?:\\\\)*\$\$")


@dataclasses.dataclass(frozen=True)
class MdLine:
    lineno: int
    text: str
    raw: str
    in_fence: bool
    in_math: bool
    in_refs: bool
    heading_level: int
    in_frontmatter: bool = False
    in_comment: bool = False
    clean_text: str = ""
    starts_in_comment: bool = False
    ends_in_comment: bool = False

    @property
    def is_opaque(self) -> bool:
        return self.in_fence or self.in_math or self.in_frontmatter or self.in_comment


def _find_closing_backticks(line: str, start: int, run_len: int) -> int:
    """Find the start index of a matching CommonMark backtick run of exact length `run_len`, or -1."""
    n = len(line)
    pos = start
    while pos < n:
        idx = line.find("`", pos)
        if idx == -1:
            return -1
        j = idx
        while j < n and line[j] == "`":
            j += 1
        if (j - idx) == run_len:
            return idx
        pos = j
    return -1


def _scan_code_and_comments_line(
    line: str,
    starts_in_comment: bool,
    *,
    mask_code: bool,
    mask_comments: bool,
    strip_comments: bool,
    saved: list[str] | None = None,
) -> tuple[str, bool, bool]:
    """Single left-to-right CommonMark scanner for inline code spans and non-placeholder HTML comments.

    Ensures backticks inside HTML comments never swallow '-->', real code spans protect '<!--',
    and stray unclosed backticks do not disable subsequent comment handling.
    Returns (processed_text, ends_in_comment, saw_comment).
    """
    out_parts: list[str] = []
    i = 0
    n = len(line)
    cur_in_comment = starts_in_comment
    saw_comment = starts_in_comment

    def _emit_masked(seg: str) -> None:
        assert saved is not None
        saved.append(seg)
        out_parts.append(f"\x00MSK{len(saved) - 1}\x00")

    while i < n:
        if cur_in_comment:
            close_idx = line.find("-->", i)
            if close_idx == -1:
                seg = line[i:]
                if mask_comments and not strip_comments and saved is not None:
                    _emit_masked(seg)
                elif not strip_comments:
                    out_parts.append(seg)
                i = n
                break
            seg = line[i : close_idx + 3]
            if mask_comments and not strip_comments and saved is not None:
                _emit_masked(seg)
            elif not strip_comments:
                out_parts.append(seg)
            i = close_idx + 3
            cur_in_comment = False
            continue

        if line[i] == "`":
            j = i
            while j < n and line[j] == "`":
                j += 1
            run_len = j - i
            close_bt = _find_closing_backticks(line, j, run_len)
            if close_bt != -1:
                span = line[i : close_bt + run_len]
                if mask_code and saved is not None:
                    _emit_masked(span)
                else:
                    out_parts.append(span)
                i = close_bt + run_len
            else:
                out_parts.append(line[i:j])
                i = j
            continue

        if (strip_comments or mask_comments) and line.startswith("<!--", i):
            rem = line[i:]
            m_ph = PLACEHOLDER_OPEN_RE.match(rem) or PLACEHOLDER_CLOSE_RE.match(rem)
            if m_ph:
                out_parts.append(m_ph.group(0))
                i += m_ph.end()
                continue
            saw_comment = True
            if line.startswith("<!-->", i) or line.startswith("<!--->", i):
                end_empty = i + (5 if line.startswith("<!-->", i) else 6)
                seg = line[i:end_empty]
                if mask_comments and not strip_comments and saved is not None:
                    _emit_masked(seg)
                i = end_empty
                continue
            close_idx = line.find("-->", i + 4)
            if close_idx == -1:
                seg = line[i:]
                if mask_comments and not strip_comments and saved is not None:
                    _emit_masked(seg)
                cur_in_comment = True
                break
            seg = line[i : close_idx + 3]
            if mask_comments and not strip_comments and saved is not None:
                _emit_masked(seg)
            i = close_idx + 3
            continue

        out_parts.append(line[i])
        i += 1

    return "".join(out_parts), cur_in_comment, saw_comment


def _strip_html_comments_line(line: str, in_comment: bool) -> tuple[str, bool, bool]:
    """Strip non-placeholder HTML comments from a single line while preserving inline code spans.

    Returns (clean_text, ends_in_comment, whole_line_is_comment).
    """
    if not in_comment and "<!--" not in line:
        return line, False, False
    clean, cur_in_comment, saw_comment = _scan_code_and_comments_line(
        line, in_comment, mask_code=False, mask_comments=False, strip_comments=True
    )
    whole_comment = saw_comment and not clean.strip()
    return clean, cur_in_comment, whole_comment


def scan_markdown(text: str) -> tuple[list[MdLine], bool, bool]:
    """Scan Markdown once, tracking YAML frontmatter, code fences, HTML comments, $$ display math, and References blocks.

    Returns (lines, unclosed_fence, unclosed_math).
    """
    raw_lines = text.splitlines(keepends=True)
    fm_end = -1
    if raw_lines and raw_lines[0].strip() == "---":
        yaml_key_re = re.compile(r"""^(?:[A-Za-z0-9_.-]+|"[^"]+"|'[^']+')\s*:(?:\s*(.*))?$""")
        has_yaml_key = False
        valid_fm = True
        allow_top_list = False
        for i in range(1, len(raw_lines)):
            st = raw_lines[i].strip()
            if not raw_lines[i].startswith((" ", "\t")) and st in {"---", "..."}:
                if has_yaml_key and valid_fm:
                    fm_end = i
                break
            if not st:
                continue
            if re.match(r"^#{2,6}\s+", st):
                valid_fm = False
                break
            mk = yaml_key_re.match(st)
            if mk and not raw_lines[i].startswith((" ", "\t")):
                has_yaml_key = True
                rest_val = _strip_unquoted_comment(mk.group(1) or "").strip()
                allow_top_list = rest_val == ""
            elif raw_lines[i].startswith((" ", "\t")):
                continue
            elif st.startswith("#"):
                # Single-# comment inside YAML, reject '# Abstract'/'# Results'/'# Methods' Markdown headings
                if re.match(r"^#\s+(?:Abstract|Summary|Introduction|Results?|Discussion|Methods|References)\b", st, re.IGNORECASE):
                    valid_fm = False
                    break
                continue
            elif st.startswith("- ") and allow_top_list:
                continue
            elif st.startswith(("]", "}")):
                allow_top_list = False
                continue
            else:
                valid_fm = False
                break

    out: list[MdLine] = []
    in_fence = False
    fence_char = ""
    fence_len = 0
    in_math = False
    in_comment = False
    in_refs = False
    ref_level = 0

    for idx0, raw in enumerate(raw_lines):
        lineno = idx0 + 1
        line = raw.rstrip("\r\n")
        if idx0 <= fm_end:
            out.append(MdLine(lineno, line, raw, False, False, False, 0, True, False, line))
            continue

        line_starts_in_comment = in_comment
        if not in_fence and not in_math:
            clean_line, next_in_comment, whole_comment = _strip_html_comments_line(line, in_comment)
            if whole_comment:
                in_comment = next_in_comment
                out.append(MdLine(lineno, line, raw, False, False, in_refs, 0, False, True, "", line_starts_in_comment, in_comment))
                continue
        else:
            clean_line, next_in_comment = line, in_comment

        mf = _FENCE_RE.match(clean_line)
        if mf:
            tok, rest = mf.group(1), mf.group(2)
            ch = tok[0]
            if not in_fence and not in_math:
                if not (ch == "`" and "`" in rest):
                    in_fence, fence_char, fence_len = True, ch, len(tok)
                    in_comment = False
                    out.append(MdLine(lineno, line, raw, True, False, in_refs, 0, False, False, line))
                    continue
            elif in_fence and ch == fence_char and len(tok) >= fence_len and not rest.strip():
                in_fence, fence_char, fence_len = False, "", 0
                out.append(MdLine(lineno, line, raw, True, False, in_refs, 0, False, False, line))
                continue

        if in_fence:
            out.append(MdLine(lineno, line, raw, True, False, in_refs, 0, False, False, line))
            continue

        # Detect multi-line $$ display math (including $$\begin{aligned} ... \end{aligned}$$)
        # while ignoring $$ inside inline backtick code spans and HTML comments
        code_masked, code_saved = mask_spans(clean_line, mask_links=False, mask_urls=False, mask_code=True, mask_math=False)
        dd_matches = list(_DD_MATH_RE.finditer(code_masked))
        if len(dd_matches) % 2 == 1:
            was_in_math = in_math
            in_math = not in_math
            if was_in_math and not in_math:
                tail = unmask_spans(code_masked[dd_matches[-1].end() :], code_saved)
                _, next_in_comment, _ = _strip_html_comments_line(tail, False)
            in_comment = next_in_comment
            out.append(MdLine(lineno, line, raw, False, True, in_refs, 0, False, False, clean_line, line_starts_in_comment, in_comment))
            continue

        if in_math:
            out.append(MdLine(lineno, line, raw, False, True, in_refs, 0, False, False, line, line_starts_in_comment, in_comment))
            continue

        in_comment = next_in_comment
        hl = heading_level(clean_line)
        m_ref = REF_HEADING_RE.match(clean_line.strip())
        if m_ref:
            in_refs = True
            ref_level = len(m_ref.group(1))
        elif in_refs and 0 < hl <= ref_level:
            in_refs = False
            ref_level = 0

        out.append(MdLine(lineno, line, raw, False, False, in_refs, hl, False, False, clean_line, line_starts_in_comment, in_comment))

    return out, in_fence, in_math


def check_unclosed_blocks(
    scanned: list[MdLine], unclosed_fence: bool, unclosed_math: bool, filename: str
) -> list[str]:
    """Return blocking issue strings for any unclosed code fence, $$ math block, or HTML comment."""
    issues: list[str] = []
    if unclosed_fence:
        issues.append(f"{filename}: Unclosed Markdown code fence.")
    if unclosed_math:
        issues.append(f"{filename}: Unclosed '$$' display math block.")
    if scanned and scanned[-1].ends_in_comment:
        issues.append(f"{filename}: Unclosed HTML comment ('<!--').")
    return issues


def collect_link_ref_labels(scanned: list[MdLine]) -> set[str]:
    """Collect lowercase Markdown link reference definition labels ([label]: url) in a scanned document."""
    labels: set[str] = set()
    for ln in scanned:
        if ln.is_opaque:
            continue
        m = LINK_REF_DEF_RE.match(ln.clean_text)
        if m:
            labels.add(m.group(1).strip().lower())
    return labels


# ---------------------------------------------------------------------------
# Inline span masking (code, inline math, links, URLs)
# ---------------------------------------------------------------------------

_PURE_NUM_CITE_RE = re.compile(r"^\d+(?:\s*[–-]\s*\d+)?(?:\s*,\s*\d+(?:\s*[–-]\s*\d+)?)*$")


_BARE_URL_RE = re.compile(r"https?://[^\s<>\"'\x00]+")


def mask_bare_urls(line: str, saved: list[str]) -> str:
    """Mask bare HTTP(S) URLs cleanly without swallowing closing ')' of Markdown links, '[N]' citations, or '[TODO]' markers."""
    if "http://" not in line and "https://" not in line:
        return line
    chunks: list[str] = []
    cur = 0
    pos = 0
    while True:
        m = _BARE_URL_RE.search(line, pos)
        if m is None:
            break
        st = m.start()
        raw = m.group(0)
        scheme_end = raw.find("://") + 3
        paren_depth = 0
        end_rel = len(raw)
        for i, ch in enumerate(raw):
            if ch == "(":
                paren_depth += 1
            elif ch == ")":
                if paren_depth == 0:
                    end_rel = i
                    break
                paren_depth -= 1
            elif ch == "[":
                if i > scheme_end:
                    end_rel = i
                    break
            elif ch in {"]", ">"}:
                if i > scheme_end:
                    end_rel = i
                    break
        while end_rel > scheme_end and raw[end_rel - 1] in ".,;:!?":
            end_rel -= 1
        if end_rel <= scheme_end:
            pos = m.end()
            continue
        url_txt = raw[:end_rel]
        chunks.append(line[cur:st])
        saved.append(url_txt)
        chunks.append(f"\x00MSK{len(saved) - 1}\x00")
        cur = st + end_rel
        pos = cur
    if cur == 0:
        return line
    chunks.append(line[cur:])
    return "".join(chunks)


def mask_spans(
    line: str,
    *,
    mask_links: bool = True,
    mask_urls: bool = True,
    mask_code: bool = True,
    mask_math: bool = True,
    mask_comments: bool = False,
    starts_in_comment: bool = False,
    defined_link_refs: set[str] | None = None,
) -> tuple[str, list[str]]:
    """Temporarily replace code, HTML comments, math, links, and URLs with sentinel tokens."""
    saved: list[str] = []

    def _save(m: re.Match[str]) -> str:
        saved.append(m.group(0))
        return f"\x00MSK{len(saved) - 1}\x00"

    def _save_inline_math(m: re.Match[str]) -> str:
        inner = m.group(1)
        # Preserve currency prose ("$5 per run ... $10", "$50/sample ... $100", "$5–10 [1] ... $20", "$50M, [2] ... $100M", "($500), see [1] ($1,000)", "$500[1]–$1,000[2]")
        if re.match(
            r"^\d[\d,.]*(?:[–-]\d[\d,.]*)?(?:[kKmMbB](?!\w))?"
            r"(?:\s+[a-zA-Z]|/[a-zA-Z]|\s+[\[(]|\)(?:[\s,;.]|\[)|[;,]\s+(?:[a-zA-Z]|[\[(])|\[\d+(?:\s*[–-]\s*\d+)?(?:\s*,\s*\d+)*\]|[–-]$)",
            inner,
        ) or re.search(r"\b(?:Fig|Table|Note|Supplementary|Supplemental|Supporting)\b", inner):
            return m.group(0)
        saved.append(m.group(0))
        return f"\x00MSK{len(saved) - 1}\x00"

    def _save_ref_link(m: re.Match[str]) -> str:
        ref_lbl = m.group(2).strip()
        if defined_link_refs is not None and _PURE_NUM_CITE_RE.match(ref_lbl):
            if ref_lbl.lower() not in defined_link_refs:
                return m.group(0)
        saved.append(m.group(0))
        return f"\x00MSK{len(saved) - 1}\x00"

    res = line
    if mask_code or mask_comments:
        res, _, _ = _scan_code_and_comments_line(
            res,
            starts_in_comment if mask_comments else False,
            mask_code=mask_code,
            mask_comments=mask_comments,
            strip_comments=False,
            saved=saved,
        )
    if mask_math:
        res = re.sub(r"(?<!\\)(?:\\\\)*\$\$(.+?)(?<!\\)(?:\\\\)*\$\$", _save, res)
        res = re.sub(r"(?<!\\)(?:\\\\)*\$(?!\s)([^$\n]+?)(?<!\s)(?<!\\)(?:\\\\)*\$", _save_inline_math, res)
    if mask_links:
        res = re.sub(r"!?\[[^\]]*\]\([^)]+\)", _save, res)
        # Mask Markdown reference links [label][ref], but NOT adjacent numeric citations [1][2]
        # and NOT biochemistry/editorial bracket notation like [ATP][2] unless [2]: is actually defined.
        res = re.sub(r"\[(?![\d,\s–-]+\])([^\]]+)\]\[([^\]]+)\]", _save_ref_link, res)
    if mask_urls:
        res = mask_bare_urls(res, saved)
    return res, saved


def unmask_spans(line: str, saved: list[str]) -> str:
    res = line
    for idx in range(len(saved) - 1, -1, -1):
        res = res.replace(f"\x00MSK{idx}\x00", saved[idx])
    return res


# ---------------------------------------------------------------------------
# Figure placeholder block parser
# ---------------------------------------------------------------------------

def expand_panel_letters(spec: str) -> list[str]:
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


def extract_figure_placeholders(
    scanned: list[MdLine], filename: str
) -> tuple[list[dict[str, Any]], set[int], set[int]]:
    """Extract <!-- FIGURE-PLACEHOLDER: ... --> blocks.

    Returns (placeholders, all_placeholder_lines, draft_legend_lines).
    """
    placeholders: list[dict[str, Any]] = []
    placeholder_lines: set[int] = set()
    legend_lines: set[int] = set()
    active: dict[str, Any] | None = None
    in_draft_legend = False

    panel_re = re.compile(
        r"^\s*-\s+\*\*Panels?\s+([a-zA-Z](?:\s*(?:,\s*and\s*|,\s*|\band\b|&|–|-)\s*[a-zA-Z])*)"
        r"(?:\s*\([^)]*\))?(?:\s*[:—–-][^*]*)?\*\*",
        re.IGNORECASE,
    )

    for ln in scanned:
        if ln.is_opaque:
            continue
        line = ln.clean_text
        code_masked, _ = mask_spans(line, mask_links=False, mask_urls=False, mask_code=True, mask_math=False)
        if active is None:
            m_open = PLACEHOLDER_OPEN_RE.search(code_masked)
            if m_open:
                active = {
                    "file": filename,
                    "label": m_open.group(1).strip(),
                    "status": (m_open.group(2) or "pending-render").strip(),
                    "start_line": ln.lineno,
                    "end_line": ln.lineno,
                    "panels": [],
                    "title": "",
                    "draft_legend": "",
                }
                placeholder_lines.add(ln.lineno)
                in_draft_legend = False
                if PLACEHOLDER_CLOSE_RE.search(code_masked):
                    placeholders.append(active)
                    active = None
            continue

        placeholder_lines.add(ln.lineno)
        active["end_line"] = ln.lineno
        if PLACEHOLDER_CLOSE_RE.search(code_masked):
            placeholders.append(active)
            active = None
            in_draft_legend = False
            continue

        if not active["title"] and CAPTION_START_RE.match(line.strip()):
            active["title"] = line.strip()
            legend_lines.add(ln.lineno)
            in_draft_legend = False
            continue

        m_panel = panel_re.match(line)
        if m_panel:
            active["panels"].extend(expand_panel_letters(m_panel.group(1)))
            in_draft_legend = False
            continue

        m_leg = re.match(r"^\s*-\s+\*\*Draft legend(?:\s*\([^)]*\))?\s*:?\*\*\s*(.*)$", line, re.IGNORECASE)
        if m_leg:
            active["draft_legend"] = m_leg.group(1).strip()
            legend_lines.add(ln.lineno)
            in_draft_legend = True
            continue

        if in_draft_legend:
            if re.match(r"^\s*-\s+\*\*[^*]+\*\*", line):
                in_draft_legend = False
            elif line.strip():
                active["draft_legend"] = (active["draft_legend"] + " " + line.strip()).strip()
                legend_lines.add(ln.lineno)

    if active is not None:
        active["unclosed"] = True
        placeholders.append(active)
    return placeholders, placeholder_lines, legend_lines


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
    """Split a YAML key: value line safely including quoted or Windows paths (C:\\...)."""
    s = line.strip()
    if not s:
        return None
    if s[0] in ("'", '"'):
        q = s[0]
        i = 1
        end_q = -1
        while i < len(s):
            if q == '"' and s[i] == "\\" and i + 1 < len(s):
                i += 2
                continue
            if s[i] == q:
                end_q = i
                break
            i += 1
        if end_q != -1:
            after = s[end_q + 1 :].lstrip()
            if after.startswith(":"):
                if q == '"':
                    try:
                        key = json.loads(s[: end_q + 1])
                    except Exception:
                        key = s[1:end_q]
                else:
                    key = s[1:end_q]
                return key, after[1:]
    if re.match(r"^[A-Za-z]:\\", s):
        idx = s.find(": ")
        if idx != -1:
            return s[:idx].strip(), s[idx + 2 :]
    m = re.match(r"^(.+?):(?:\s+(.*)|())$", s)
    if m:
        return m.group(1).strip(), (m.group(2) if m.group(2) is not None else "")
    if ":" in s:
        k, v = s.split(":", 1)
        return k.strip(), v
    return None


def _split_yaml_flow(inner: str) -> list[str]:
    """Split a YAML flow sequence/mapping body on top-level commas outside quotes."""
    parts: list[str] = []
    cur: list[str] = []
    in_s = False
    in_d = False
    i = 0
    while i < len(inner):
        ch = inner[i]
        if in_d and ch == "\\" and i + 1 < len(inner):
            cur.append(inner[i : i + 2])
            i += 2
            continue
        if ch == "'" and not in_d:
            in_s = not in_s
            cur.append(ch)
        elif ch == '"' and not in_s:
            in_d = not in_d
            cur.append(ch)
        elif ch == "," and not in_s and not in_d:
            seg = "".join(cur).strip()
            if seg:
                parts.append(seg)
            cur = []
        else:
            cur.append(ch)
        i += 1
    seg = "".join(cur).strip()
    if seg:
        parts.append(seg)
    return parts


def parse_frontmatter(text: str) -> tuple[dict[str, Any] | None, str, int]:
    """Parse simple YAML frontmatter (scalars, lists, 1-level maps).

    Returns (frontmatter_dict_or_None, body_text, body_start_line_1based).
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, text, 1
    end_idx = next(
        (i for i in range(1, len(lines)) if not lines[i].startswith((" ", "\t")) and lines[i].strip() in {"---", "..."}),
        None,
    )
    if end_idx is None:
        return None, text, 1

    fm_lines = lines[1:end_idx]
    body = "\n".join(lines[end_idx + 1 :])
    data: dict[str, Any] = {}
    current_key: str | None = None
    current_mode: str | None = None

    def _clean_scalar(raw: str) -> Any:
        val = _strip_unquoted_comment(raw).strip()
        if not val:
            return ""
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
            if val[0] == '"':
                try:
                    return json.loads(val)
                except Exception:
                    return val[1:-1]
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
                current_key, current_mode, data[key] = key, None, None
            elif rest_clean.startswith("{") and rest_clean.endswith("}"):
                inner = rest_clean[1:-1].strip()
                if not inner:
                    data[key] = {}
                else:
                    parsed_map: dict[str, Any] = {}
                    for item in _split_yaml_flow(inner):
                        ikv = _split_yaml_kv(item)
                        if ikv is not None:
                            parsed_map[ikv[0]] = _clean_scalar(ikv[1])
                    data[key] = parsed_map
                current_key, current_mode = None, None
            elif rest_clean.startswith("[") and rest_clean.endswith("]"):
                inner = rest_clean[1:-1].strip()
                data[key] = [_clean_scalar(x) for x in _split_yaml_flow(inner)] if inner else []
                current_key, current_mode = None, None
            else:
                data[key] = _clean_scalar(rest_clean)
                current_key, current_mode = None, None
        elif current_key is not None:
            kv = _split_yaml_kv(stripped)
            if kv is not None:
                if current_mode is None:
                    data[current_key] = {}
                    current_mode = "map"
                if isinstance(data[current_key], dict):
                    k, v = kv
                    data[current_key][k] = _clean_scalar(v)

    return data, body, end_idx + 2
