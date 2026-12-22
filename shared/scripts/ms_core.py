#!/usr/bin/env python3
"""ms_core.py — Shared I/O, Markdown scanner, span masking, and YAML frontmatter parser."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import secrets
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
    # A full target basename may already be at NAME_MAX. Stage a short,
    # exclusive sibling to preserve atomic replacement and avoid collisions.
    tmp = path.with_name(f".ms.tmp.{secrets.token_hex(10)}")
    fh = tmp.open("x", encoding="utf-8", newline="")
    try:
        with fh:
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


_ATX_RE = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+|$)")
_SETEXT_RE = re.compile(r"^ {0,3}(=+|-+)[ \t]*$")


def heading_level(line: str) -> int:
    m = _ATX_RE.match(line)
    return len(m.group(1)) if m else 0


# ---------------------------------------------------------------------------
# Markdown fence, display-math & References scanner
# ---------------------------------------------------------------------------

REF_HEADING_RE = re.compile(
    r"^ {0,3}(#{1,6})\s+(?:\d+[.)]\s+)?"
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
_FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_QUOTE_RE = re.compile(r" {0,3}>[ \t]?")
_INDENT_RE = re.compile(r"^(?: {4}| {0,3}\t)")
LINK_REF_DEF_RE = re.compile(r"^ {0,3}\[(?!\^)([^\]]+)\]:[ \t]*(?:\S|$)")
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
    protected_spans: tuple[tuple[int, int], ...] = ()
    _prose_text: str | None = None
    starts_in_math: bool = False
    ends_in_math: bool = False
    unclosed_literal: str = ""

    @property
    def prose_text(self) -> str:
        """Comment-free text with cross-line literals and definition targets blanked."""
        return self.clean_text if self._prose_text is None else self._prose_text

    @property
    def heading_text(self) -> str:
        """Title of an ATX or single-line Setext heading, without delimiters."""
        if not self.heading_level:
            return ""
        m = _ATX_RE.match(self.clean_text)
        if not m:
            return self.clean_text.strip()
        return re.sub(r"[ \t]+#+[ \t]*$", "", self.clean_text[m.end(1):]).strip()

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

        if line[i] == "\\" and i+1 < n and line[i+1] in "\\`<":
            out_parts.append(line[i:i+2])
            i += 2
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


def _quote_content(line: str, limit: int | None = None) -> tuple[int, str]:
    """Strip up to limit blockquote markers, preserving code indentation."""
    depth = pos = 0
    while limit is None or depth < limit:
        m = _QUOTE_RE.match(line, pos)
        if not m:
            break
        pos = m.end()
        depth += 1
    return depth, line[pos:]


def _protect(line: str, spans: tuple[tuple[int, int], ...], saved: list[str]) -> str:
    """Replace disjoint ranges of the original line before inline parsing."""
    if not spans:
        return line
    parts = []
    pos = 0
    for start, end in spans:
        parts.append(line[pos:start])
        parts.append(f"\x00MSK{len(saved)}\x00")
        saved.append(line[start:end])
        pos = end
    return "".join(parts) + line[pos:]


def _destination_end(text: str, start: int) -> int:
    """Exclusive end of a parenthesized destination, including title if present."""
    depth = 1
    quote = ""
    pos = start + 1
    while pos < len(text):
        c = text[pos]
        if c == "\\":
            pos += 2
            continue
        if quote:
            if c == quote:
                quote = ""
        elif c == "<":
            quote = ">"
        elif c in "\"'" and text[pos-1].isspace():
            quote = c
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return pos + 1
        pos += 1
    return -1


# Restrict tag matches to attributes and known flags so scientific prose
# such as "x<y and P>0.1" does not become an invisible HTML element.
_HTML_TAG_RE = re.compile(
    r"""</?[A-Za-z][A-Za-z0-9-]*(?:\s+(?:[A-Za-z_:][\w.:-]*\s*=\s*"""
    r"""(?:[^\s<>"'=`]+|"[^"]*"|'[^']*')|checked|disabled|hidden|open|selected))*\s*/?>""", re.I
)
_LITERAL_CLOSE = {
    "<"+name: re.compile(r"</"+name+r"\s*>", re.I)
    for name in ("pre", "code", "script", "style", "textarea")
}
_INLINE_START = re.compile(r"\\.|`+|<!--|</?[A-Za-z][A-Za-z0-9-]*(?=[\s/>]|$)|\]\(")


def _label_start(line: str, dest: int) -> int:
    """Return the matching inline label start before ]( or dest if unmatched."""
    depth = 1
    for j in range(dest-2, -1, -1):
        if line[j] == "]":
            depth += 1
        elif line[j] == "[":
            depth -= 1
            if depth == 0:
                return j-1 if j and line[j-1] == "!" else j
    return dest


def _span_end(text: str, start: int, opener: str) -> int:
    if opener.startswith("`"):
        close = _find_closing_backticks(text, start+len(opener), len(opener))
        return close + len(opener) if close >= 0 else -1
    if opener == "](":
        return _destination_end(text, start)
    tag = _HTML_TAG_RE.match(text, start)
    return tag.end() if tag else -1


def _line_ranges(lines: list[str], idx: int, pending: dict[int, int],
                 in_comment: bool, raw_html: set[int], unclosed: dict[int, str]) -> tuple[tuple[int, int], ...]:
    """Find literal regions that line-local masking alone cannot recognize.

    Work from original offsets. A soft break in a matched span protects just
    that span on both sides, so real citations on either line remain editable.
    Only explicit raw HTML literals can cross blank lines, headings or fences.
    """
    line = lines[idx]
    pos = pending.pop(idx, 0)
    ranges = [(0, pos)] if pos else []
    if not pos and not in_comment:
        definition = LINK_REF_DEF_RE.match(line)
        if definition:
            end = idx
            if not line[definition.end(1)+2:].strip() and idx+1 < len(lines):
                following = lines[idx+1]
                if not following.strip() or heading_level(following) or _FENCE_RE.match(following):
                    return ()
                end += 1
                pending[end] = len(following)
            if end+1 < len(lines) and re.fullmatch(r""" {0,3}(?:"[^"]*"|'[^']*'|\(.*\))[ \t]*""", lines[end+1]):
                pending[end+1] = len(lines[end+1])
            return ((0, len(line)),)
    if in_comment:
        close = line.find("-->")
        if close < 0:
            return ()
        pos = close + 3

    while pos < len(line):
        token = _INLINE_START.search(line, pos)
        if not token:
            break
        start, pos = token.span()
        opener = token.group()
        if opener.startswith("\\"):
            continue
        if opener == "<!--":
            close = line.find("-->", start + 2)
            if close < 0:
                break
            pos = close + 3
            continue
        is_tick = opener.startswith("`")
        is_dest = opener == "]("
        if is_dest:
            start += 1
        last = idx
        end = _span_end(line, start, opener)
        if end < 0:
            if heading_level(line):
                continue
            if not (is_tick or is_dest) and ">" in line[start:] and not re.search(r"""["']""", line[start:]):
                continue  # Malformed tag or an inequality, not a split attribute.
            stop = idx+1
            while stop < len(lines):
                following = lines[stop]
                if (not following.strip() or heading_level(following) or
                        _FENCE_RE.match(_quote_content(following)[1]) or
                        (not is_tick and LINK_REF_DEF_RE.match(following))):
                    break
                stop += 1
            if stop == idx+1:
                continue
            chunk = "\n".join(lines[idx:stop])
            close = _span_end(chunk, start, opener)
            if close < 0:
                continue
            last += chunk.count("\n", 0, close)
            end = close - chunk.rfind("\n", 0, close) - 1
        literal = _LITERAL_CLOSE.get(opener.lower())
        if literal and not lines[last][:end].endswith("/>"):
            # Raw HTML may span empty lines, headings and Markdown fences.
            close = literal.search(lines[last], end)
            while not close and last+1 < len(lines):
                last += 1
                close = literal.search(lines[last])
            if not close:
                unclosed[idx] = opener + ">"
                end = len(lines[last])
            else:
                end = close.end()
            if not line[:start].strip() and (last > idx or not line[end:].strip()):
                raw_html.add(idx)
            if last > idx:
                ranges.append((start, len(line)))
                raw_html.update(range(idx+1, last))
                if lines[last][end:].strip():
                    pending[last] = end
                else:
                    raw_html.add(last)
                break
        if is_dest:
            label = _label_start(line, start)
            # Do not let a numeric label on a multiline destination turn
            # into a citation. Image alt text can contain nested labels.
            if (line.startswith("![", label) or
                    (last > idx and BRACKET_CITE_RE.search(line, label, start))):
                while ranges and ranges[-1][0] >= label:
                    ranges.pop()
                if not ranges or ranges[-1][1] <= label:
                    start = label
                if last == idx:
                    ranges.append((start, end))
        if last == idx:
            if not is_tick and not is_dest:
                ranges.append((start, end))
            pos = end
            continue
        ranges.append((start, len(line)))
        for k in range(idx+1, last):
            pending[k] = len(lines[k])
        pending[last] = end
        break
    return tuple(ranges)


def scan_markdown(text: str) -> tuple[list[MdLine], bool, bool]:
    """Track frontmatter, code, comments, display math, inline literals, and reference sections.

    Returns (lines, unclosed_fence, unclosed_math).
    """
    raw_lines = text.splitlines(keepends=True)
    fm_end = -1
    if raw_lines and raw_lines[0].strip() == "---":
        yaml_key_re = re.compile(r"""^(?:[A-Za-z0-9_.-]+|"[^"]+"|'[^']+')\s*:(?:\s*(.*))?$""")
        has_yaml_key = False
        valid_fm = True
        allow_top_list = False
        block_scalar = False
        for i in range(1, len(raw_lines)):
            st = raw_lines[i].strip()
            if not raw_lines[i].startswith((" ", "\t")) and st in {"---", "..."}:
                if has_yaml_key and valid_fm:
                    fm_end = i
                break
            if not st:
                continue
            indented = raw_lines[i].startswith((" ", "\t"))
            if indented and block_scalar:
                # A block scalar can contain Markdown headings and rules.
                continue
            if re.match(r"^#{2,6}\s+", st):
                valid_fm = False
                break
            mk = yaml_key_re.match(st)
            if indented:
                continue
            block_scalar = False
            if mk:
                has_yaml_key = True
                rest_val = _strip_unquoted_comment(mk.group(1) or "").strip()
                block_scalar = bool(re.fullmatch(r"[|>](?:[1-9][+-]?|[+-][1-9]?)?", rest_val))
                allow_top_list = rest_val == ""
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

    fence_depth = 0
    pending: dict[int, int] = {}
    raw_html: set[int] = set()
    unclosed: dict[int, str] = {}
    lines = [raw.rstrip("\r\n") for raw in raw_lines]
    for idx0, raw in enumerate(raw_lines):
        lineno = idx0 + 1
        line = lines[idx0]
        if idx0 <= fm_end:
            out.append(MdLine(lineno, line, raw, False, False, False, 0, True, False, line))
            continue

        if in_fence:
            depth, content = _quote_content(line, fence_depth)
            if depth == fence_depth:
                close = _FENCE_RE.match(content)
                if (close and close[1][0] == fence_char and
                        len(close[1]) >= fence_len and not close[2].strip()):
                    in_fence = False
                out.append(MdLine(lineno, line, raw, True, False, in_refs, 0, clean_text=line))
                continue
            # A quoted fence cannot extend past its containing blockquote.
            in_fence = False

        if not in_math and not in_comment and idx0 not in pending and idx0 not in raw_html:
            depth, content = _quote_content(line)
            opening = _FENCE_RE.match(content)
            if opening and not (opening[1][0] == "`" and "`" in opening[2]):
                in_fence, fence_depth = True, depth
                fence_char, fence_len = opening[1][0], len(opening[1])
            if in_fence or (_INDENT_RE.match(content) and content.strip()):
                out.append(MdLine(lineno, line, raw, True, False, in_refs, 0, clean_text=line))
                continue

        line_starts_in_comment = in_comment
        protected = () if in_math or idx0 in raw_html else _line_ranges(
            lines, idx0, pending, in_comment, raw_html, unclosed
        )
        if idx0 in raw_html:
            out.append(MdLine(lineno, line, raw, True, False, in_refs, 0, clean_text=line,
                              unclosed_literal=unclosed.get(idx0, "")))
            continue
        saved: list[str] = []
        visible = _protect(line, protected, saved)
        if not in_math:
            visible, next_in_comment, whole_comment = _strip_html_comments_line(visible, in_comment)
            if whole_comment:
                in_comment = next_in_comment
                out.append(MdLine(lineno, line, raw, False, False, in_refs, 0, False, True, "", line_starts_in_comment, in_comment))
                continue
        else:
            next_in_comment = in_comment
        clean_line = unmask_spans(visible, saved)
        prose = MASK_TOKEN_RE.sub(" ", visible) if protected else clean_line

        # Ignore $$ inside code, destinations and HTML comments.
        code_masked, code_saved = mask_spans(prose, mask_links=False, mask_urls=False, mask_code=True, mask_math=False)
        dd_matches = list(_DD_MATH_RE.finditer(code_masked))
        if len(dd_matches) % 2 == 1:
            in_math = not in_math
            if not in_math:
                tail = unmask_spans(code_masked[dd_matches[-1].end() :], code_saved)
                cleaned, next_in_comment, _ = _strip_html_comments_line(tail, False)
                clean_line = clean_line[:len(clean_line)-len(tail)] + cleaned
            in_comment = next_in_comment
            out.append(MdLine(lineno, line, raw, False, True, in_refs, 0, False, False, clean_line, line_starts_in_comment, in_comment,
                              starts_in_math=not in_math, ends_in_math=in_math))
            continue

        if in_math:
            out.append(MdLine(lineno, line, raw, False, True, in_refs, 0, False, False, line, line_starts_in_comment, in_comment,
                              starts_in_math=True, ends_in_math=True))
            continue

        in_comment = next_in_comment
        hl = heading_level(clean_line)
        ref_heading = REF_HEADING_RE.match(clean_line)
        # Mark the title line itself. A horizontal rule after a numbered
        # entry, list item or quoted block does not start a new section.
        if (not hl and clean_line.strip() and not in_comment and not protected and
                idx0 + 1 < len(lines) and
                not re.match(r"^ {0,3}(?:[-+*]\s|>|\d+[.)]\s|\[\d+\]|[-*_]{3,}\s*$)", clean_line)):
            underline = _SETEXT_RE.fullmatch(lines[idx0 + 1])
            if underline:
                hl = 1 if underline[1][0] == "=" else 2
                ref_heading = REF_HEADING_RE.match("#"*hl + " " + clean_line.strip())
        if ref_heading:
            # Nested bibliography headings cannot lower the exit threshold
            # of the surrounding bibliography.
            ref_level = min(ref_level, hl) if in_refs else hl
            in_refs = True
        elif in_refs and 0 < hl <= ref_level:
            in_refs = False
            ref_level = 0

        out.append(MdLine(lineno, line, raw, False, False, in_refs, hl, False, False,
                          clean_line, line_starts_in_comment, in_comment, protected, prose,
                          unclosed_literal=unclosed.get(idx0, "")))

    return out, in_fence, in_math


def check_unclosed_blocks(
    scanned: list[MdLine], unclosed_fence: bool, unclosed_math: bool, filename: str
) -> list[str]:
    """Report unclosed fences, $$ math, raw HTML literals and HTML comments."""
    issues: list[str] = []
    for ln in scanned:
        if ln.unclosed_literal:
            issues.append(f"{filename}:{ln.lineno}: Unclosed HTML literal {ln.unclosed_literal}.")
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


def _mask_links(line: str, saved: list[str], definitions: set[str] | None) -> str:
    """Mask balanced links and images without confusing [ATP][2] or [1][2] with links."""
    if "[" not in line:
        return line
    if LINK_REF_DEF_RE.match(line):
        return _protect(line, ((0, len(line)),), saved)
    spans: list[tuple[int, int]] = []
    stack: list[int] = []
    i = 0
    while i < len(line):
        if line[i] == "[":
            stack.append(i)
        elif line[i] == "]" and stack:
            start = stack.pop()
            label = line[start+1:i].strip().lower()
            end = -1
            if line.startswith("(", i+1):
                end = _destination_end(line, i+1)
            elif line.startswith("[", i+1):
                close = line.find("]", i+2)
                if close >= 0:
                    target = line[i+2:close].strip().lower() or label
                    # A numeric reference needs a matching definition. Without
                    # one, keep adjacent biomedical notation and citations.
                    if ((definitions is not None and target in definitions) or
                            (not _PURE_NUM_CITE_RE.fullmatch(target)
                             and not _PURE_NUM_CITE_RE.fullmatch(label))):
                        end = close+1
            if end < 0 and definitions and label in definitions:
                end = i+1  # shortcut reference
            if end >= 0:
                if start and line[start-1] == "!":
                    start -= 1
                while spans and spans[-1][0] >= start:
                    spans.pop()
                spans.append((start, end))
                i = end
                continue
        i += 1
    return _protect(line, tuple(spans), saved)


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
    protected_spans: tuple[tuple[int, int], ...] = (),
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

    res = _protect(line, protected_spans, saved)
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
        # Even backslash runs leave the bracket unescaped.
        res = re.sub(r"\\(?:\\|[\[\]])", _save, res)
        res = _HTML_TAG_RE.sub(_save, res)
        res = _mask_links(res, saved, defined_link_refs)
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
    escaped = False
    for i, ch in enumerate(raw):
        if escaped:
            escaped = False
            continue
        if in_d and ch == "\\":
            escaped = True
            continue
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
