"""Conservative source comparison for a mechanical formatting pass.

Start from the entire source, never the projected prose, quantity inventory
or list of successful parses. Unrecognized syntax must survive in place.
"""
from __future__ import annotations

import re
from itertools import zip_longest

from ms_core import MdLine, collect_link_ref_labels, mask_spans, unmask_spans

_DISPLAY = r"(?:Fig(?:ure)?s?\.?|Tables?)\s+S?\d+"
_CAPTION = re.compile(
    rf"^(?:(?:[-+*])\s+)?((?:(?:Extended Data|ED|Supplementary|Supplemental|Supporting)\s+)?"
    rf"(?:Fig(?:ure)?\.?|Table)\s+S?\d+)\s*(?:\||[.:—–-](?=\s))\s*(?=\S)"
)
_EMPHASIS = re.compile(
    r"(?<![\w*_\\])(\*{1,3}|_{1,3})(?=\S)([^*_\n]*?[^\s*_]|[{][{][^{}]+[}][}])\1(?![\w*_])"
)
_CONTROL = re.compile(r"\\(?:leq?|geq?|neq?)\s*(?=[+-]?\.?\d)")
_SCALAR = re.compile(r"(?<![\\$])\$([+−-]?(?:\d+(?:\.\d+)?|\.\d+)%?)\$(?!\$)")
_CI = re.compile(r"(\[\s*[−+-]?\d+),\s*(?=[−+-]?\d+\s*\])")
_MARK = "<!-- END-ABSTRACT -->"
_LIST = re.compile(r"^(?:(?:[-+*]|\d+[.)])(?:[ \t]+|$)|>[ \t]*)")
_RULE = re.compile(r"^[ \t]*\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*$")


def _inline(source: str, links: set[str]) -> str:
    """Fold only documented typography. Keep code, links and tags verbatim."""
    text, spans = mask_spans(source, defined_link_refs=links, mask_comments=True)
    for i, span in enumerate(spans):
        if not span.startswith("$"):
            continue
        # A numeric scalar may acquire inline math delimiters. Do not
        # discard formula structure, multiply signs, case or precision.
        span = _CONTROL.sub(lambda m: m[0].rstrip(), span)
        span = re.sub(r"\s*(<=|>=|!=|[<>≤≥≠])\s*(?=[+-]?\.?\d)", r"\1", span)
        span = re.sub(r"(?<=\d)\s*([−+-])\s*(?=\d)", r"\1", span)
        spans[i] = _SCALAR.sub(r"\1", span)
    text = _EMPHASIS.sub(r"\2", text)
    text = re.sub(rf"\bED(?=\s+{_DISPLAY})", "Extended Data", text)
    text = re.sub(r"\bFigure(?=s?\.?\s+S?\d)", "Fig", text)
    text = re.sub(r"\b(Figs?)\.?(?=\s+S?\d)", r"\1.", text)
    # Numeric typography outside links, URLs, code, math and tags.
    for entity, symbol in (("&le;", "≤"), ("&ge;", "≥"), ("&lt;", "<"),
                           ("&gt;", ">"), ("&minus;", "−"), ("&ne;", "≠")):
        # Only numeric comparisons can use an unescaped angle bracket.
        # Otherwise decoding entities can turn visible words into raw HTML.
        suffix = r"(?=[ \t]*[+−-]?(?:\d|\.\d))" if symbol in ("<", ">") else ""
        text = re.sub(r"(?<!\\)" + entity + suffix, symbol, text)
    text = _CI.sub(r"\1, ", text)
    text = re.sub(r"−\s+(?=\d|\.\d|\x00MSK)", "−", text)
    return unmask_spans(re.sub(r"[ \t]+", " ", text), spans)


def _isolated_caption(lines: list[MdLine], n: int, value: str, links: set[str]) -> bool:
    """Only a standalone caption can lose its bullet without changing a list."""
    if not value.startswith(("- **", "* **", "+ **")) or not _CAPTION.match(_inline(value, links)):
        return False
    if (n > 1 and lines[n-2].text.strip()) or (n < len(lines) and lines[n].text.strip()):
        return False
    for side in (range(n-3, -1, -1), range(n, len(lines))):
        for i in side:
            raw = lines[i].text
            if raw.strip():
                if raw.startswith((" ", "\t")) or _LIST.match(raw):
                    return False
                break
    return True


def _records(lines: list[MdLine], table_lines: set[int], *, allow_marker: bool):
    """Emit (line, semantic unit) in source order. Never hash away distinctions."""
    links = collect_link_ref_labels(lines)
    levels = []
    prose = []
    skip = 0
    ruler = 0
    in_list = list_break = False
    list_indent = ""

    def flush():
        if prose:
            yield prose[0][0], ("text", _inline(" ".join(t for _, t in prose), links))
            prose.clear()

    for line in lines:
        n, raw = line.lineno, line.text
        if n == skip:
            continue
        value = raw.strip(" \t")
        if allow_marker and value == _MARK and not (line.in_fence or line.in_frontmatter
                                                    or line.in_math or line.starts_in_comment):
            continue
        # An unindented paragraph detached by a blank line is different
        # from a lazy continuation. Indentation after the break also decides
        # which item owns a paragraph, including in nested lists.
        indent = raw[:len(raw)-len(raw.lstrip(" \t"))]
        if in_list and not value:
            list_break = True
        if in_list and value:
            # Track changes in indentation across every kind of block. An
            # indented heading, table or literal can still belong to an item.
            if list_break or indent != list_indent:
                yield from flush()
                yield n, ("list paragraph" if list_break else "list indent", indent)
            if list_break and not indent:
                in_list = False
            list_break = False
            list_indent = indent
        # Classify ownership *before* any caption, table or literal shortcut.
        # Those paths can all consume the line that starts a list.
        marker = _LIST.match(value)
        if marker and (indent or in_list or not _isolated_caption(lines, n, value, links)):
            yield from flush()
            yield n, ("container", indent, marker[0])
            in_list = True
            list_indent = indent
        if (line.is_opaque or line.in_definition or line.starts_in_comment or line.ends_in_comment
                or "<!--" in raw or "\x00" in raw):
            yield from flush()
            yield n, ("literal", raw)
            continue
        if n in table_lines:
            yield from flush()
            # Preserve pipes, escaped pipes, explicit empty cells and row
            # boundaries. Only ruler lengths, alignment and padding vary.
            if n - 1 not in table_lines:
                ruler = n + 1
            if n == ruler and _RULE.fullmatch(raw) and "|" in raw:
                yield n, ("ruler", len(re.findall("-+", raw)))
            else:
                # Keep escaped pipes literally and never turn a separated
                # backslash and a cell boundary into an escape.
                row = value if "\\" in value else re.sub(r"[ \t]*\|[ \t]*", "|", value)
                yield n, ("row", row)
            continue
        if not value:
            continue
        if line.heading_level and not indent and not marker:
            in_list = False
        if line.heading_level:
            if (not re.match(r"^#{1,6}(?:\s|$)", value) and n < len(lines)
                    and re.fullmatch(r" {0,3}(?:=+|-+)[ \t]*", lines[n].text)):
                skip = n + 1  # Setext underline paired by the Markdown scanner.
            value = line.heading_text
        # Only a structural caption can shed its bullet or heading marker.
        if line.heading_level or value.startswith(("**", "- **", "* **", "+ **")):
            title = _inline(value, links)
            if _CAPTION.match(title):
                yield from flush()
                prose.append((n, _CAPTION.sub(r"\1 | ", title)))
                continue
        if line.heading_level:
            yield from flush()
            while levels and levels[-1] >= line.heading_level:
                levels.pop()
            levels.append(line.heading_level)
            yield n, ("heading", len(levels), title)
            continue
        if value.startswith((":::", "---")):
            yield from flush()
            yield n, ("container", indent, "")
        prose.append((n, value))
        if raw.endswith(("  ", "\\")):
            yield from flush()
            yield n, ("hard break",)
    yield from flush()


def content_change(left: list[MdLine], right: list[MdLine], old_rows: set[int], new_rows: set[int]) -> str:
    """Return a location for the first unapproved change, without echoing private text."""
    # The format workflow may add one exposed, standalone abstract delimiter.
    add_marker = (not any(_MARK in line.text for line in left)
                  and sum(line.text.count(_MARK) for line in right) == 1)
    old = _records(left, old_rows, allow_marker=False)
    new = _records(right, new_rows, allow_marker=add_marker)
    for a, b in zip_longest(old, new):
        if a is None or b is None or a[1] != b[1]:
            where = f"line {b[0]}" if b else "end of file"
            origin = f"line {a[0]}" if a else "end of file"
            return f"Source content or structure changed beyond mechanical formatting near {where} (was {origin})."
    return ""
