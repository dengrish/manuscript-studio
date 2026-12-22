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


def absolute_path(raw: str | Path, label: str) -> Path:
    """Preserve the logical route, including links followed by parent steps.

    abspath/normpath silently remove link/.. even where the OS visits
    the link's target first. Do not invent a route through a missing
    directory or accept a different interpretation at a reparse point.
    """
    if not str(raw).strip():
        raise ValueError(f"{label} cannot be empty.")
    try:
        path = Path(raw).absolute()
        if not path.is_absolute():
            raise ValueError(f"Invalid drive-relative {label} '{raw}'.")
        if ".." in path.parts:
            for step in (path, *path.parents):
                if step.name != "..":
                    continue
                traversed = step.parent.resolve(strict=True)
                if not traversed.is_dir() or not step.samefile(traversed.parent):
                    raise ValueError(f"Ambiguous parent traversal in {label} '{raw}'.")
        return path
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"Invalid {label} '{raw}': {exc}") from exc


def resolve_path(raw: str | Path, label: str) -> Path:
    """Resolve existing links strictly, allowing a genuinely absent suffix."""
    path = absolute_path(raw, label)
    try:
        probe = path
        while True:
            try:
                probe.lstat()
            except FileNotFoundError:
                if probe == probe.parent:
                    raise
                probe = probe.parent
            else:
                break
        # A dangling link, cycle or inaccessible ancestor must not look
        # like an absent (and therefore permissive) settings file.
        return probe.resolve(strict=True) / path.relative_to(probe)
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"Invalid {label} '{raw}': {exc}") from exc


def is_named_directory(path: Path, name: str) -> bool:
    """Recognize the conventional sibling by identity, not case folding."""
    if path.name == name:
        return True
    try:
        return path.samefile(path.parent / name)
    except FileNotFoundError:
        return False


def _snapshot_key(path: Path) -> tuple:
    """Identify aliases by inode, including aliases of a missing file's parent."""
    import sys
    import unicodedata

    tail = []
    while True:
        try:
            info = path.stat()
            return info.st_dev, info.st_ino, tuple(reversed(tail))
        except FileNotFoundError:
            if path.parent == path:
                raise
            name = path.name
            # A missing destination has no inode. Refuse ambiguous spellings
            # on platforms with case-insensitive volumes by default.
            if sys.platform == "darwin":
                name = unicodedata.normalize("NFD", name).casefold()
            elif os.name == "nt":
                name = os.path.normcase(name).rstrip(" .")
            tail.append(name)
            path = path.parent


def snapshot_targets(paths: list[Path], backup: Path | None = None) -> set[tuple]:
    """Check all destinations together before staging or reporting a dry run."""
    targets: set[tuple] = set()
    directories: set[tuple] = set()
    backup_key = _snapshot_key(backup) if backup else None
    if backup:
        directories.update(_snapshot_key(p) for p in backup.parents)
    for path in paths:
        if not path.is_absolute() or ".." in path.parts or not path.name:
            raise ValueError(f"Invalid restore target: {path}")
        for parent in path.parents:
            if (parent.exists() or parent.is_symlink()) and not parent.is_dir():
                raise ValueError(f"Restore parent path component is not a directory: {parent} (for target {path})")
            if parent.is_symlink():
                raise ValueError(f"Restore target path changed or ambiguous: {path}")
            key = _snapshot_key(parent)
            if key == backup_key or key in targets:
                raise ValueError(f"Snapshot input and backup or target paths overlap: {path}")
            directories.add(key)
        if path.is_symlink() or path.resolve() != path or (path.exists() and not path.is_file()):
            raise ValueError(f"Invalid or changed restore target: {path}")
        key = _snapshot_key(path)
        if key in targets or key in directories or key == backup_key:
            raise ValueError(f"Invalid or duplicate restore target: {path}")
        targets.add(key)
    return targets


def _snapshot_fields(items: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Duplicate field in snapshot manifest.")
    return result


def load_snapshot_manifest(bk_dir: Path) -> dict[str, Any]:
    """Verify the complete baseline before using or skipping any payload.

    The manifest is trusted local metadata, not an authenticated signature.
    Old snapshots may omit size, permissions and saved lock contexts.
    """
    try:
        return _verified_snapshot(bk_dir.resolve(strict=True))
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"Invalid snapshot at {bk_dir}: {exc}") from exc


def _verified_snapshot(bk_dir: Path) -> dict[str, Any]:
    manifest_path = bk_dir / "manifest.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError(f"Snapshot manifest not found or linked: {manifest_path}")
    try:
        data = json.loads(read_text_utf8(manifest_path), object_pairs_hook=_snapshot_fields)
    except ValueError as exc:
        raise ValueError(f"Invalid snapshot manifest JSON at {manifest_path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"Invalid snapshot manifest at {manifest_path}: expected JSON object.")
    if (not isinstance(data.get("backup_dir"), str) or not Path(data["backup_dir"]).is_absolute()
            or not isinstance(data.get("created_at"), str) or not data["created_at"].strip()):
        raise ValueError(f"Invalid snapshot manifest at {manifest_path}: missing 'backup_dir' or 'created_at'.")
    contexts = data.get("reports_dirs", [])
    if not isinstance(contexts, list) or not all(isinstance(p, str) and Path(p).is_absolute() for p in contexts):
        raise ValueError(f"Invalid snapshot reports context: {manifest_path}")
    files = data.get("files")
    if not isinstance(files, list) or not files:
        raise ValueError(f"Invalid snapshot manifest at {manifest_path}: missing 'files' list.")
    root = bk_dir / "files"
    if root.is_symlink() or root.resolve() != root or (root.exists() and not root.is_dir()):
        raise ValueError(f"Invalid snapshot backup entry 'files': {root}")
    paths = []
    for idx, entry in enumerate(files):
        if (not isinstance(entry, dict) or not isinstance(entry.get("original_path"), str)
                or not isinstance(entry.get("existed"), bool)):
            raise ValueError(f"Invalid snapshot manifest entry #{idx} at {manifest_path}.")
        orig = Path(entry["original_path"])
        paths.append(orig)
        mode = entry.get("orig_mode")
        size = entry.get("size_bytes", 0)
        if (entry.get("basename", orig.name) != orig.name or type(size) is not int or size < 0
                or (mode is not None and (type(mode) is not int or not 0 <= mode <= 0o777))):
            raise ValueError(f"Invalid snapshot metadata for {orig}")
        if not entry["existed"]:
            if size or any(entry.get(k) is not None for k in ("backup_rel", "sha256", "orig_mode")):
                raise ValueError(f"Contradictory snapshot metadata for absent file: {orig}")
        elif (not isinstance(entry.get("backup_rel"), str) or not isinstance(entry.get("sha256"), str)
              or not re.fullmatch(r"[a-f0-9]{64}", entry["sha256"])):
            raise ValueError(f"Invalid snapshot manifest backup entry #{idx} at {manifest_path}.")

        if "proposed_sha256" in entry or "proposed_mode" in entry:
            proposed = entry.get("proposed_sha256")
            mode = entry.get("proposed_mode")
            if ("proposed_sha256" not in entry
                    or (proposed is not None and
                        (not isinstance(proposed, str) or not re.fullmatch(r"[a-f0-9]{64}", proposed)))
                    or (mode is not None and (proposed is None or type(mode) is not int or not 0 <= mode <= 0o777))):
                raise ValueError(f"Invalid proposed revision for {orig}")

    seen = snapshot_targets(paths, bk_dir)
    journal = bk_dir / "journal.jsonl"
    for metadata in (manifest_path, journal):
        if metadata.is_symlink():
            raise ValueError(f"Linked snapshot metadata: {metadata}")
        if metadata.exists():
            key = _snapshot_key(metadata)
            if key in seen:
                raise ValueError(f"Duplicate or live-linked snapshot metadata: {metadata}")
            seen.add(key)
    for entry in files:
        if not entry["existed"]:
            continue
        rel = Path(entry["backup_rel"])
        if rel.parent != Path("files") or rel.name == "..":
            raise ValueError(f"Backup manifest entry escapes snapshot files directory: {rel}")
        saved = bk_dir / rel
        if saved.is_symlink() or saved.resolve() != saved:
            raise ValueError(f"Invalid snapshot backup entry: {saved}")
        if not saved.is_file():
            raise ValueError(f"Backup file missing: {saved}")
        key = _snapshot_key(saved)
        if key in seen:
            raise ValueError(f"Duplicate or live-linked snapshot backup entry: {saved}")
        seen.add(key)
        if (("size_bytes" in entry and saved.stat().st_size != entry["size_bytes"])
                or sha256_file(saved) != entry["sha256"]):
            raise ValueError(f"Backup integrity mismatch for {saved}. Snapshot disagrees with saved size or digest.")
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
    r"(?:References(?:\s+and\s+Notes)?|Bibliography)(?:(?:\s*[:—–]|\s+-|-(?=\s)).*)?(?:\s+#+)?\s*$",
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
LINK_REF_DEF_RE = re.compile(r"^ {0,3}\[(?!\^)((?:\\.|[^\[\]\\]){1,999})\]:[ \t]*")
HR_RE = re.compile(r"^\s*[-*_]{3,}\s*$")
BRACKET_CITE_RE = re.compile(r"\[\s*(\d+(?:\s*[–-]\s*\d+)?(?:\s*,\s*\d+(?:\s*[–-]\s*\d+)?)*)\s*\]")
MASK_TOKEN_RE = re.compile(r"\x00MSK(\d+)\x00")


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
    in_definition: bool = False
    link_ref: str = ""
    link_destination: str = ""
    display_spans: tuple[tuple[int, int], ...] = ()
    inline_images: tuple[tuple[str, str], ...] = ()
    is_listing: bool = False
    is_fence_delimiter: bool = False
    _numeric_text: str | None = None

    @property
    def numeric_text(self) -> str:
        """Prose with mathematical expressions and split numeric link labels restored."""
        return self.prose_text if self._numeric_text is None else self._numeric_text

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

        # A comment delimiter inside the destination/title of a valid link
        # or inside a matched formula cannot change the next line's state.
        if (strip_comments or mask_comments) and line.startswith("](", i) and _label_start(line, i+1) < i:
            end = _destination_end(line, i+1)
            if end > 0:
                out_parts.append(line[i:end])
                i = end
                continue
        if (strip_comments or mask_comments) and line[i] == "$" and not _escaped(line, i):
            end = _inline_math_end(line, i)
            if end > 0:
                out_parts.append(line[i:end])
                i = end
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


_LIST_MARKER = re.compile(r" {0,3}(?:[-+*]|\d{1,9}[.)])( +|$)")


def _containers(
    line: str, previous: list[int], *, open_new: bool,
) -> tuple[list[int], str, bool]:
    """Peel container prefixes. Zero denotes '>', positive widths list indents.

    A fence body must stay in the same containers. A new list item cannot
    extend a fence in the previous one, even when both use identical markers.
    """
    content = line.expandtabs(4)
    stack: list[int] = []
    for width in previous:
        if width:
            if content.strip() and not content.startswith(" " * width):
                break
            content = content[width:]
        else:
            quote = _QUOTE_RE.match(content)
            if not quote:
                break
            content = content[quote.end():]
        stack.append(width)
    continued = len(stack) == len(previous)
    if open_new:
        while content:
            quote = _QUOTE_RE.match(content)
            if quote:
                stack.append(0)
                content = content[quote.end():]
            else:
                marker = _LIST_MARKER.match(content)
                if not marker or HR_RE.fullmatch(content):
                    break
                padding = len(marker[1])
                indent = marker.start(1) + (padding if 1 <= padding <= 4 else 1)
                stack.append(indent)
                content = content[indent:]
            continued = False
    return stack, content, continued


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


def _normalized_label(label: str) -> str:
    return " ".join(label.split()).casefold()


def _destination(text: str, pos: int) -> tuple[str, int] | None:
    """Parse a Markdown destination, stopping before any title or outer ')'."""
    angled = text.startswith("<", pos)
    pos += int(angled)
    start = pos
    depth = 0
    while pos < len(text):
        c = text[pos]
        if c == "\\" and pos + 1 < len(text) and text[pos + 1] in r"\()<>":
            pos += 2
            continue
        if angled:
            if c in "<\r\n":
                return None
            if c == ">":
                return text[start:pos], pos + 1
        elif c == "\x00":
            # Escapes, angle-delimited targets or code may be masked first.
            token = MASK_TOKEN_RE.match(text, pos)
            if not token:
                return None
            pos = token.end()
            continue
        elif c.isspace() or ord(c) < 32 or c in "<>":
            break
        elif c == "(":
            depth += 1
        elif c == ")":
            if depth == 0:
                break
            depth -= 1
        pos += 1
    if angled or depth or pos == start:
        return None
    return text[start:pos], pos


def _title_end(text: str, pos: int) -> int:
    if pos == len(text) or text[pos] not in "\"'(":
        return -1
    end = ")" if text[pos] == "(" else text[pos]
    pos += 1
    while pos < len(text):
        if text[pos] == end:
            return pos + 1
        if text[pos] == "(" and end == ")":
            return -1
        pos += 2 if text[pos] == "\\" else 1
    return -1


def _destination_end(text: str, start: int) -> int:
    """Exclusive end of a valid inline destination including an optional title."""
    pos = start + 1
    while pos < len(text) and text[pos].isspace():
        pos += 1
    if text.startswith(")", pos):
        return pos + 1
    parsed = _destination(text, pos)
    if parsed is None:
        return -1
    _, pos = parsed
    after = pos
    while pos < len(text) and text[pos].isspace():
        pos += 1
    if pos > after and not text.startswith(")", pos):
        pos = _title_end(text, pos)
        if pos < 0:
            return -1
        while pos < len(text) and text[pos].isspace():
            pos += 1
    return pos + 1 if text.startswith(")", pos) else -1


def _definition(lines: list[str], idx: int) -> tuple[str, str, int] | None:
    """A complete definition at a block start. Consume only verified lines."""
    m = LINK_REF_DEF_RE.match(lines[idx])
    if not m or not m[1].strip():
        return None
    source = lines[idx][m.end():]
    if not source:
        idx += 1
        if idx >= len(lines) or heading_level(lines[idx]) or _FENCE_RE.match(lines[idx]):
            return None
        source = lines[idx].lstrip(" \t")
    parsed = _destination(source, 0)
    if not parsed:
        return None
    target, end = parsed
    suffix = source[end:].strip()
    if suffix and not source[end].isspace():
        return None
    last = idx if suffix else idx + 1
    title = suffix or (lines[last].strip() if last < len(lines) else "")
    if title and title[0] in "\"'(":
        close = _title_end(title, 0)
        if close < 0:
            stop = last + 1
            while (stop < len(lines) and lines[stop].strip() and not heading_level(lines[stop])
                   and not _FENCE_RE.match(lines[stop]) and not _LIST_MARKER.match(lines[stop])):
                stop += 1
            title = "\n".join([title, *lines[last+1:stop]])
            close = _title_end(title, 0)
        if close >= 0 and not title[close:].partition("\n")[0].strip():
            return _normalized_label(m[1]), target, last + title.count("\n", 0, close)
    # A partial title on the destination line invalidates the definition.
    # A malformed *following* line instead belongs to the next paragraph.
    return None if suffix else (_normalized_label(m[1]), target, idx)


# Restrict tag matches to attributes and known flags so scientific prose
# such as "x<y and P>0.1" does not become an invisible HTML element.
_HTML_TAG_RE = re.compile(
    r"""</?[A-Za-z][A-Za-z0-9-]*(?:\s+(?:[A-Za-z_:][\w.:-]*\s*=\s*"""
    r"""(?:[^\s<>"'=`]+|"[^"]*"|'[^']*')|checked|disabled|hidden|open|selected))*\s*/?>""", re.I
)
_SCRIPT_INDEX_TAG_RE = re.compile(r"<(/?)su([bp])(?:\s[^<>]*)?>", re.I)
_LITERAL_CLOSE = {
    "<"+name: re.compile(r"</"+name+r"\s*>", re.I)
    for name in ("pre", "code", "script", "style", "textarea")
}
_INLINE_START = re.compile(r"\\.|`+|<!--|</?[A-Za-z][A-Za-z0-9-]*(?=[\s/>]|$)|\]\(|\$\$?")


def _label_start(line: str, dest: int) -> int:
    """Return the matching inline label start before ]( or dest if unmatched."""
    depth = 1
    for j in range(dest-2, -1, -1):
        if _escaped(line, j):
            continue
        if line[j] == "]":
            depth += 1
        elif line[j] == "[":
            depth -= 1
            if depth == 0:
                return j-1 if j and line[j-1] == "!" and not _escaped(line, j-1) else j
    return dest


def _span_end(text: str, start: int, opener: str) -> int:
    if opener.startswith("`"):
        close = _find_closing_backticks(text, start+len(opener), len(opener))
        return close + len(opener) if close >= 0 else -1
    if opener == "](":
        return _destination_end(text, start)
    tag = _HTML_TAG_RE.match(text, start)
    return tag.end() if tag else -1


def _unescaped(text: str, delimiter: str, start: int) -> int:
    pos = text.find(delimiter, start)
    while pos >= 0 and _escaped(text, pos):
        pos = text.find(delimiter, pos+1)
    return pos


def _inline_math_end(text: str, start: int) -> int:
    """Dollar math uses a nonspace interior and cannot close before a digit.

    This excludes price pairs such as '$5 per item, max=$10' without
    treating a coefficient followed by a space as evidence of currency.
    """
    pos = start + 1
    if pos == len(text) or text[pos].isspace():
        return -1
    close = _unescaped(text, "$", pos)
    if (close <= pos or text[close-1].isspace() or "\n" in text[pos:close]
            or text[close+1:close+2].isdigit() or text.startswith("$$", close)):
        return -1
    return close+1


def _metadata_dollars(text: str) -> set[int]:
    """Two independent link destinations must not form one big math span."""
    protected: set[int] = set()
    if "](" in text:
        for start, end, label, _ in _links(text, None):
            dest = start + len(label) + (3 if text[start] == "!" else 2)
            protected.update(i for i in range(dest, end) if text[i] == "$")
    if "://" in text:
        for url in _BARE_URL_RE.finditer(text):
            protected.update(i for i in range(*url.span()) if text[i] == "$")
    return protected


def _math_ranges(text: str) -> tuple[tuple[int, int], ...]:
    ranges = []
    hidden = _metadata_dollars(text)
    pos = 0
    while True:
        start = _unescaped(text, "$", pos)
        if start < 0:
            return tuple(ranges)
        if start in hidden:
            pos = start+1
            continue
        if text.startswith("$$", start):
            close = _unescaped(text, "$$", start+2)
            if close < 0:
                pos = start+2
                continue
            end = close+2
        else:
            end = _inline_math_end(text, start)
            if end < 0 or end-1 in hidden:
                pos = start+1
                continue
        ranges.append((start, end))
        pos = end


def _soft_math(lines: list[str], idx: int, start: int) -> tuple[int, int] | None:
    """Locate inline math crossing a soft wrap, never crossing a block boundary."""
    line = lines[idx]
    if (start+1 >= len(line) or line[start+1].isspace() or heading_level(line)
            or _unescaped(line, "$", start+1) >= 0 or line.lstrip().startswith("|")):
        return None
    for last in range(idx+1, len(lines)):
        following = lines[last]
        if (not following.strip() or heading_level(following) or _QUOTE_RE.match(following)
                or _FENCE_RE.match(following) or _LIST_MARKER.match(following)
                or HR_RE.fullmatch(following) or following.lstrip().startswith(("|", "<!--"))):
            return None
        close = _unescaped(following, "$", 0)
        if close >= 0:
            if (close and not following[close-1].isspace()
                    and not following[close+1:close+2].isdigit() and not following.startswith("$$", close)):
                return last, close+1
            return None
    return None


def _line_ranges(lines: list[str], idx: int, pending: dict[int, tuple[int, bool]],
                 in_comment: bool, raw_html: set[int], unclosed: dict[int, str],
                 in_math: bool, displays: list[tuple[int, int]], images: list[tuple[str, str]],
                 numeric: dict[int, str]) -> tuple[tuple[tuple[int, int], ...], bool]:
    """Find literal regions that line-local masking alone cannot recognize.

    Work from original offsets. A soft break in a matched span protects just
    that span on both sides, so real citations on either line remain editable.
    Only explicit raw HTML literals can cross blank lines, headings or fences.
    """
    line = lines[idx]
    hidden = _metadata_dollars(line) if "$" in line else set()
    pos, inline_math = pending.pop(idx, (0, False))
    if inline_math:
        numeric[0] = line[:pos]
    ranges = [(0, pos)] if pos else []
    if in_math:
        close = _unescaped(line, "$$", 0)
        pos = len(line) if close < 0 else close+2
        ranges.append((0, pos))
        displays.append((0, pos))
        numeric[0] = line[:pos]
        if close < 0:
            return tuple(ranges), True
    if in_comment:
        close = line.find("-->")
        if close < 0:
            return (), False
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
        if start in hidden:
            continue
        if opener == "$$":
            close = _unescaped(line, "$$", pos)
            pos = len(line) if close < 0 else close+2
            displays.append((start, pos))
            ranges.append((start, pos))
            numeric[start] = line[start:pos]
            if close < 0:
                return tuple(ranges), True
            continue
        if opener == "$":
            end = _inline_math_end(line, start)
            if end > 0 and end-1 not in hidden:
                pos = end
                continue
            soft = _soft_math(lines, idx, start)
            if soft:
                last, end = soft
                ranges.append((start, len(line)))
                numeric[start] = line[start:]
                for k in range(idx+1, last):
                    pending[k] = (len(lines[k]), True)
                pending[last] = (end, True)
                break
            continue
        is_tick = opener.startswith("`")
        is_dest = opener == "]("
        if is_dest:
            start += 1
            if _label_start(line, start) == start:
                continue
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
                        _FENCE_RE.match(_containers(following, [], open_new=True)[1]) or
                        _LIST_MARKER.match(following) or HR_RE.fullmatch(following)):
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
                    pending[last] = (end, False)
                else:
                    raw_html.add(last)
                break
        if is_dest:
            label = _label_start(line, start)
            if line.startswith("![", label):
                target_text = line if last == idx else chunk
                parsed = _destination(target_text[start+1:].lstrip(), 0)
                images.append((line[label+2:start-1], parsed[0] if parsed else ""))
            elif last > idx and BRACKET_CITE_RE.search(line, label, start):
                numeric[label] = line[label+1:start-1]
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
            pending[k] = (len(lines[k]), False)
        pending[last] = (end, False)
        break
    return tuple(ranges), False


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

    containers: list[int] = []
    paragraph = False
    definition_end = -1
    ref_entry = False
    pending: dict[int, tuple[int, bool]] = {}
    raw_html: set[int] = set()
    unclosed: dict[int, str] = {}
    lines = [raw.rstrip("\r\n") for raw in raw_lines]
    for idx0, raw in enumerate(raw_lines):
        lineno = idx0 + 1
        line = lines[idx0]
        if idx0 <= fm_end:
            out.append(MdLine(lineno, line, raw, False, False, False, 0, True, False, line))
            continue
        if idx0 <= definition_end:
            out.append(MdLine(lineno, line, raw, False, False, in_refs, 0, clean_text=line,
                              protected_spans=((0, len(line)),), _prose_text="", in_definition=True))
            continue

        if in_fence:
            _, content, continued = _containers(line, containers, open_new=False)
            if continued:
                close = _FENCE_RE.match(content)
                if (close and close[1][0] == fence_char and
                        len(close[1]) >= fence_len and not close[2].strip()):
                    in_fence = False
                out.append(MdLine(lineno, line, raw, True, False, in_refs, 0, clean_text=line,
                                  is_listing=True, is_fence_delimiter=not in_fence))
                continue
            # A contained fence ends at the boundary of its quote/list item.
            in_fence = False

        if not in_math and not in_comment and idx0 not in pending and idx0 not in raw_html:
            containers, content, continued = _containers(line, containers, open_new=True)
            paragraph = paragraph and continued
            opening = _FENCE_RE.match(content)
            if opening and not (opening[1][0] == "`" and "`" in opening[2]):
                in_fence = True
                fence_char, fence_len = opening[1][0], len(opening[1])
            # Indented code cannot interrupt a paragraph.
            if in_fence or (not paragraph and _INDENT_RE.match(content) and content.strip()):
                paragraph = False
                out.append(MdLine(lineno, line, raw, True, False, in_refs, 0, clean_text=line,
                                  is_listing=True, is_fence_delimiter=in_fence))
                continue
            if not paragraph and "[" in line:
                definition = _definition(lines, idx0)
                if definition:
                    label, target, definition_end = definition
                    out.append(MdLine(lineno, line, raw, False, False, in_refs, 0, clean_text=line,
                                      protected_spans=((0, len(line)),), _prose_text="", in_definition=True,
                                      link_ref=label, link_destination=target))
                    continue

        line_starts_in_comment = in_comment
        starts_in_math = in_math
        displays: list[tuple[int, int]] = []
        images: list[tuple[str, str]] = []
        numeric: dict[int, str] = {}
        if idx0 not in raw_html:
            protected, in_math = _line_ranges(
                lines, idx0, pending, in_comment, raw_html, unclosed, in_math, displays, images, numeric
            )
        if idx0 in raw_html:
            paragraph = False
            out.append(MdLine(lineno, line, raw, True, False, in_refs, 0, clean_text=line,
                              unclosed_literal=unclosed.get(idx0, "")))
            continue
        saved: list[str] = []
        visible = _protect(line, protected, saved)
        visible, in_comment, whole_comment = _strip_html_comments_line(visible, in_comment)
        if whole_comment:
            paragraph = False
            out.append(MdLine(lineno, line, raw, False, False, in_refs, 0, False, True, "", line_starts_in_comment, in_comment))
            continue
        clean_line = unmask_spans(visible, saved)
        # A subscript or superscript stays attached to its base in prose.
        # Otherwise "CO<sub>2</sub> [1, 3]" looks like a point estimate.
        # Keep the index separately observable in numerical comparisons.
        scripts = set()
        for index, (start, _) in enumerate(protected):
            tag = _SCRIPT_INDEX_TAG_RE.fullmatch(saved[index])
            if tag:
                scripts.add(index)
                numeric[start] = "}" if tag[1] else ("_{" if tag[2].lower() == "b" else "^{")
        prose = MASK_TOKEN_RE.sub(lambda m: "" if int(m[1]) in scripts else " ", visible) if protected else clean_line
        numbers = unmask_spans(visible, [numeric.get(a, " ") for a, _ in protected]) if numeric else None
        pure_math = (starts_in_math or in_math) and not prose.strip()
        if pure_math or (len(protected) == 1 and saved[0] == "$$"):
            # Preserve the historical literal view of display-only rows and
            # bare boundary markers. Mixed lines still mask all math content.
            prose = clean_line

        hl = 0 if pure_math or starts_in_math else heading_level(clean_line)
        ref_heading = REF_HEADING_RE.match(prose) if hl else None
        # A visible Setext title may contain inline tags, e.g. CO<sub>2</sub>.
        # Do not let a rule below a numbered entry start a new section.
        if (not hl and not pure_math and not starts_in_math and prose.strip() and not in_comment
                and idx0 + 1 < len(lines) and not _INDENT_RE.match(clean_line)
                and not re.match(r"^ {0,3}(?:[-+*]\s|>|\d+[.)]\s|\[\d+\]|[-*_]{3,}\s*$)", clean_line)):
            underline = _SETEXT_RE.fullmatch(lines[idx0 + 1])
            if underline:
                hl = 1 if underline[1][0] == "=" else 2
                ref_heading = REF_HEADING_RE.match("#"*hl + " " + prose.strip())
        if ref_heading:
            ref_level = min(ref_level, hl) if in_refs else hl
            in_refs = True
            ref_entry = False
        elif in_refs and not pure_math and (0 < hl <= ref_level or re.match(r"^ {0,3}\[\^[^\]]+\]:", prose)
                          or (ref_entry and HR_RE.fullmatch(prose))):
            in_refs = False
            ref_level = 0
            ref_entry = False
        elif in_refs and not pure_math and re.match(r"^ {0,3}(?:[-+*]\s+)?(?:\*\*)?(?:\[[sS]?\d+\]|\d+\.)(?:\*\*)?\s+\S", prose):
            ref_entry = True

        paragraph = bool(clean_line.strip() and not (hl or pure_math or in_math or in_comment
                         or HR_RE.fullmatch(clean_line) or _SETEXT_RE.fullmatch(clean_line)
                         or PLACEHOLDER_OPEN_RE.fullmatch(clean_line.strip())
                         or PLACEHOLDER_CLOSE_RE.fullmatch(clean_line.strip())))
        out.append(MdLine(lineno, line, raw, False, pure_math, in_refs, hl, False, False,
                          clean_line, line_starts_in_comment, in_comment, protected, prose,
                          starts_in_math, in_math, unclosed_literal=unclosed.get(idx0, ""),
                          display_spans=tuple(displays), inline_images=tuple(images), _numeric_text=numbers))

    return out, in_fence, in_math


def _placeholder_events(ln: MdLine) -> tuple[list[re.Match[str]], bool]:
    """Expose directives in source order without treating code samples as delimiters."""
    text = ln.prose_text
    if ln.is_opaque or "<!--" not in text:
        return [], False
    exposed, _ = mask_spans(text)
    found = sorted(
        (m for rx in (PLACEHOLDER_OPEN_RE, PLACEHOLDER_CLOSE_RE)
         for m in rx.finditer(exposed) if not _escaped(exposed, m.start())),
        key=lambda m: m.start(),
    )
    other_text = PLACEHOLDER_CLOSE_RE.sub("", PLACEHOLDER_OPEN_RE.sub("", exposed))
    return found, bool(other_text.strip())


def check_unclosed_blocks(
    scanned: list[MdLine], unclosed_fence: bool, unclosed_math: bool, filename: str
) -> list[str]:
    """Report unclosed fences, $$ math, raw HTML literals and HTML comments."""
    issues: list[str] = []
    pending_marker = False
    for ln in scanned:
        markers, _ = _placeholder_events(ln)
        for marker in markers:
            opening = marker.re is PLACEHOLDER_OPEN_RE
            if opening == pending_marker:
                issue = "Nested" if opening else "Unmatched closing"
                issues.append(f"{filename}:{ln.lineno}: {issue} FIGURE-PLACEHOLDER marker.")
            pending_marker = opening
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
    """Collect normalized keys of complete link definitions in a scanned document."""
    return {ln.link_ref for ln in scanned if ln.link_ref}


# ---------------------------------------------------------------------------
# Inline span masking (code, inline math, links, URLs)
# ---------------------------------------------------------------------------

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


def _links(line: str, definitions: set[str] | None, *, images_only: bool = False) -> list[tuple[int, int, str, str | None]]:
    """Ranges, label and reference key (None for inline destinations)."""
    spans: list[tuple[int, int, str, str | None]] = []
    stack: list[int] = []
    i = 0
    while i < len(line):
        if line[i] == "\\":
            i += 2
            continue
        if line[i] == "[":
            stack.append(i)
        elif line[i] == "]" and stack:
            start = stack.pop()
            label = line[start+1:i]
            key = None
            end = -1
            if line.startswith("(", i+1):
                end = _destination_end(line, i+1)
            elif definitions and line.startswith("[", i+1):
                close = line.find("]", i+2)
                if close >= 0:
                    key = _normalized_label(line[i+2:close] or label)
                    if key in definitions:
                        end = close+1
            if end < 0 and definitions and not line.startswith("[", i+1):
                key = _normalized_label(label)
                if key in definitions:
                    end = i+1
            if end >= 0:
                if start and line[start-1] == "!" and not _escaped(line, start-1):
                    start -= 1
                elif images_only:
                    i = end
                    continue
                while spans and spans[-1][0] >= start:
                    spans.pop()
                spans.append((start, end, label, key))
                i = end
                continue
        i += 1
    return spans


def _mask_links(line: str, saved: list[str], definitions: set[str] | None) -> str:
    """Mask only resolved links. Block definitions were marked by scan_markdown."""
    if "[" not in line:
        return line
    return _protect(line, tuple((a, b) for a, b, _, _ in _links(line, definitions)), saved)


def visible_link_text(text: str, defined_link_refs: set[str] | None = None, *, padded: bool = False) -> str:
    """Retain visible link labels without their brackets, URLs, keys or image metadata.

    Use on scanned prose, where block definitions have already been excluded.
    A visible numeric label must not subsequently look like a bare citation.
    """
    if "[" not in text:
        return text
    plain, saved = mask_spans(text, mask_links=False, mask_urls=False)
    if padded:
        # Keep original coordinates, including when a link label contains code.
        plain = MASK_TOKEN_RE.sub(lambda m: "_" * len(unmask_spans(m.group(), saved)), plain)
        chars = list(text)
        for start, end, _, _ in _links(plain, defined_link_refs, images_only=True):
            chars[start:end] = " " * (end-start)
        for start, end, label, _ in _links(plain, defined_link_refs):
            if plain[start] == "!":
                chars[start:end] = " " * (end-start)
            else:
                chars[start] = " "
                offset = start + 1 + len(label)
                chars[offset:end] = " " * (end-offset)
        return "".join(chars)
    parts = []
    last = 0
    for start, end, label, _ in _links(plain, defined_link_refs):
        if "![" in label:
            for a, b, _, _ in reversed(_links(label, defined_link_refs, images_only=True)):
                label = label[:a] + " " + label[b:]
        parts.extend((plain[last:start], " " if plain[start] == "!" else label))
        last = end
    return unmask_spans("".join(parts) + plain[last:], saved)


def iter_images(scanned: list[MdLine]):
    """Yield (line number, alt text, destination) for exposed, resolved images."""
    definitions: dict[str, str] = {}
    for ln in scanned:
        if ln.link_ref:
            definitions.setdefault(ln.link_ref, ln.link_destination)
    refs = set(definitions)
    for ln in scanned:
        if ln.is_opaque or ln.in_definition:
            continue
        for alt, target in ln.inline_images:
            yield ln.lineno, alt, target
        if "![" in ln.prose_text and refs:
            plain, saved = mask_spans(ln.prose_text, mask_links=False, mask_urls=False)
            for start, _, label, key in _links(plain, refs, images_only=True):
                if key and plain[start] == "!":
                    yield ln.lineno, unmask_spans(label, saved), definitions[key]


def _escaped(text: str, idx: int) -> bool:
    pos = idx
    while pos and text[pos-1] == "\\":
        pos -= 1
    return bool((idx-pos) % 2)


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
    if mask_math and "$" in res:
        res = _protect(res, _math_ranges(res), saved)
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

    in_title = False
    for ln in scanned:
        if ln.is_opaque or ln.in_definition:
            continue
        line = ln.prose_text
        markers, adjacent = _placeholder_events(ln)
        if markers:
            if adjacent:
                # A line containing a real sentence and a delimiter is prose.
                legend_lines.add(ln.lineno)
            for marker in markers:
                in_title = in_draft_legend = False
                if marker.re is PLACEHOLDER_OPEN_RE:
                    if active is not None:
                        # Keep invalid blocks distinct. Suppress no text of
                        # the interrupted block, even for advisory-only tools.
                        active["unclosed"] = True
                        placeholders.append(active)
                    active = {
                        "file": filename,
                        "label": marker.group(1).strip(),
                        "status": (marker.group(2) or "pending-render").strip(),
                        "start_line": ln.lineno,
                        "end_line": ln.lineno,
                        "panels": [],
                        "title": "",
                        "draft_legend": "",
                    }
                elif active is not None:
                    active["end_line"] = ln.lineno
                    placeholder_lines.update(range(active["start_line"], ln.lineno+1))
                    placeholders.append(active)
                    active = None
            continue
        if active is None:
            continue
        active["end_line"] = ln.lineno
        if in_title and (not line.strip() or re.match(r"^\s*[-+*]\s+", line)):
            in_title = False
        if in_title or (not active["title"] and CAPTION_START_RE.match(line.strip())):
            active["title"] = (active["title"] + " " + line.strip()).strip()
            legend_lines.add(ln.lineno)
            in_title = True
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
                if q == "'" and s.startswith("''", i):
                    i += 2
                    continue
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
                    key = s[1:end_q].replace("''", "'")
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


def parse_frontmatter(
    text: str, *, reserved_keys: tuple[str, ...] = ()
) -> tuple[dict[str, Any] | None, str, int]:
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

    # Do not let a later assignment replace a decision or a digest.
    # Only top-level control names have punctuation/case aliases. Hash
    # keys are paths, so case and punctuation can be significant.
    def _control_name(key: str) -> str:
        return re.sub(r"[\W_]", "", key.casefold())

    controls = {_control_name(k): k for k in reserved_keys}

    def _new_key(mapping: dict[str, Any], key: str, n: int) -> None:
        if not key.strip() or key == "<<":
            raise ValueError(f"Invalid frontmatter key {key!r} at line {n}.")
        if key in mapping:
            raise ValueError(f"Duplicate frontmatter key {key!r} at line {n}.")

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
            return val[1:-1].replace("''", "'")
        if re.fullmatch(r"-?\d+", val):
            return int(val)
        if val.lower() in {"true", "false"}:
            return val.lower() == "true"
        return val

    for n, raw_line in enumerate(fm_lines, start=2):
        stripped = raw_line.strip()
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        if (indent or not stripped) and current_mode == "block":
            # Preserve optional metadata literally for draft-to-final checks.
            data[current_key] += "\n" + raw_line
            continue
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("- ") and current_key is not None:
            if current_mode not in (None, "list"):
                raise ValueError(f"Mixed frontmatter list and mapping at line {n}.")
            if current_mode is None:
                data[current_key] = []
                current_mode = "list"
            if isinstance(data[current_key], list):
                data[current_key].append(_clean_scalar(stripped[2:]))
            continue

        if indent == 0:
            kv = _split_yaml_kv(raw_line)
            if kv is None or stripped.startswith("- "):
                raise ValueError(f"Malformed frontmatter item at line {n}.")
            key, rest = kv
            _new_key(data, key, n)
            expected = controls.get(_control_name(key))
            if expected and expected != key:
                raise ValueError(f"Noncanonical frontmatter key {key!r} at line {n}. Use {expected!r}.")
            rest_clean = _strip_unquoted_comment(rest).strip()
            if re.fullmatch(r"[|>](?:[1-9][+-]?|[+-][1-9]?)?", rest_clean):
                if expected:
                    raise ValueError(f"Use a single-line value for {key!r} at line {n}.")
                current_key, current_mode, data[key] = key, "block", rest_clean
            elif rest_clean == "":
                current_key, current_mode, data[key] = key, None, None
            elif rest_clean.startswith("{") and rest_clean.endswith("}"):
                inner = rest_clean[1:-1].strip()
                if not inner:
                    data[key] = {}
                else:
                    parsed_map: dict[str, Any] = {}
                    for item in _split_yaml_flow(inner):
                        ikv = _split_yaml_kv(item)
                        if ikv is None:
                            raise ValueError(f"Malformed frontmatter mapping at line {n}.")
                        _new_key(parsed_map, ikv[0], n)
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
        else:
            kv = _split_yaml_kv(stripped)
            if kv is None or current_key is None or current_mode not in (None, "map"):
                raise ValueError(f"Unexpected frontmatter indentation at line {n}.")
            if current_mode is None:
                data[current_key] = {}
                current_mode = "map"
            k, v = kv
            _new_key(data[current_key], k, n)
            data[current_key][k] = _clean_scalar(v)

    return data, body, end_idx + 2
