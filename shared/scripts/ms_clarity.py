"""Section inventory, editorial comparisons and the read-only clarity report."""

from __future__ import annotations

import collections
import html
from pathlib import Path
import re

from ms_core import (extract_figure_placeholders, mask_spans, read_text_utf8,
                     scan_markdown, unmask_spans)

_DISPLAY = re.compile(
    r"^(?:(?:Supplementary|Supplemental|Extended Data)\s+)?"
    r"(?:Fig(?:ure)?\.?|Table|Box|Note|Algorithm)\s+[A-Z]?\d+[A-Za-z]?\b", re.I
)
_LABEL = re.compile(
    r"^(?:abstract|summary|introduction|results|discussion|conclusion[s]?|methods|"
    r"online methods|materials and methods|references|supplementary information)$", re.I
)


def relevant(lines):
    """Keep mathematical content. Separate metadata, references and production comments."""
    # The scanner owns the reference level for both ATX and Setext headings.
    # This fallback is only for unnumbered, unheaded journal-style labels.
    plain_references = False
    figures, build, legends = extract_figure_placeholders(lines, "manuscript")
    # Never hide the remainder of the manuscript behind an unclosed marker.
    if figures and figures[-1].get("unclosed"):
        build = {n for n in build if n <= figures[-1]["start_line"]}
    for line in lines:
        if line.lineno in build and line.lineno not in legends:
            continue
        if line.in_frontmatter or line.in_comment or line.in_refs:
            continue
        if not line.is_opaque:
            label = line.prose_text.strip("*_ :\t")
            if line.heading_level or _LABEL.fullmatch(label):
                plain_references = False
            if (not line.heading_level and
                    re.fullmatch(r"(?:(?:Supplementary|Supplemental) )?(References|Bibliography)", label, re.I)):
                plain_references = True
        if not plain_references:
            yield line


def readable(line):
    """Math belongs to the reader even though it is opaque to Markdown edits."""
    return (line.in_math or not line.is_opaque) and bool(line.prose_text.strip())


def sections(files):
    """Stable line-based sections. No archive, data, or reviewer files are read."""
    indices = {}
    for src in files:
        if src["role"] not in ("main", "supplement"):
            continue
        lines, _, _ = scan_markdown(read_text_utf8(Path(src["path"])))
        headings = {}
        bodies = set()
        for line in relevant(lines):
            if not readable(line):
                continue
            n = line.lineno
            if line.in_math:
                # Never interpret a TeX row as a section, reference or display label.
                if not headings:
                    headings[n] = "Opening text"
                bodies.add(n)
                continue
            text = line.prose_text.strip()
            if not _visible_text(line).strip():
                continue  # An image with no alt text needs a visual review.
            if re.fullmatch(r"=+|-+", text):
                continue  # Setext titles are already labelled by the scanner.
            label = (line.heading_text or text).strip("*_ ").rstrip(":").strip()
            display = _DISPLAY.match(label)
            caption = display and label[display.end():].strip("*_ .:|—–-\t")
            if line.heading_level:
                headings[n] = line.heading_text
            elif _LABEL.fullmatch(label):
                headings[n] = label
            elif display and (text.startswith(("**", "__")) or
                              re.match(r"\s*[.|:—–-]", label[display.end():])):
                headings[n] = label.split("|", 1)[0].strip()[:100]
            elif not headings:
                headings[n] = "Opening text"
            if n not in headings or headings[n] == "Opening text" or caption:
                bodies.add(n)
        starts = sorted(headings)
        for start, stop in zip(starts, starts[1:]+[len(lines)+1]):
            content = [n for n in range(start, stop) if n in bodies]
            if not content:  # navigation-only parents belong in the structure review
                continue
            ident = f"{src['id']}.L{start}"
            indices[ident] = dict(source=src["id"], tier=src["role"], title=headings[start],
                                  start=start, end=stop-1, content=content)
    if not any(row["tier"] == "main" for row in indices.values()):
        raise ValueError("No readable main text for the clarity review.")
    return indices


def _visible_text(line):
    """Keep a Markdown link's visible label, never its URL or tooltip."""
    text = line.prose_text
    if line.in_math or "[" not in text:
        return text
    masked, values = mask_spans(text, mask_urls=False)
    for i, value in enumerate(values):
        if value.startswith(("[", "![")):
            # Use the shared scanner to find balanced links. Inline code and
            # math also appear in values, with their own delimiters intact.
            label = re.split(r"\]\(|\]\[", value.lstrip("!")[1:], maxsplit=1)
            if len(label) == 2:
                values[i] = label[0]
    return unmask_spans(masked, values)


def _visible_anchor(lines, body, original):
    """Require one contiguous visible occurrence, including every quoted line.

    Keep the raw excerpt test separate. Removing a comment can join two words
    that never occur together in the source. Never credit a delimiter alone.
    """
    excerpt = original.strip()
    parts = excerpt.splitlines()
    for i, line in enumerate(lines):
        if line.lineno not in body or parts[0] not in line.prose_text:
            continue
        span = lines[i:i+len(parts)]
        if excerpt not in "\n".join(x.text for x in span):
            continue
        visible = [_visible_text(x) if x.lineno in body else "" for x in span]
        if excerpt not in "\n".join(visible):
            continue
        for part, current in zip(parts, visible):
            piece = part.strip()
            if piece and piece != "$$" and (piece == current.strip() or len(piece.split()) > 1):
                return True
    return False


def validate(plan, rows):
    """Verify coverage and verbatim anchors once, against pre-edit source files."""
    if not isinstance(rows, dict) or set(rows) != set(plan["sections"]):
        missing = set(plan["sections"]) - set(rows if isinstance(rows, dict) else {})
        extra = set(rows if isinstance(rows, dict) else {}) - set(plan["sections"])
        raise ValueError(f"Check clarity coverage. Missing {sorted(missing)}, unexpected {sorted(extra)}.")
    sources = {f["id"]: scan_markdown(read_text_utf8(Path(f["path"])))[0] for f in plan["sources"]
               if f["role"] in ("main", "supplement")}
    for key, section in plan["sections"].items():
        row = rows[key]
        keep = plan.get("schema", 1) >= 5 and isinstance(row, dict) and "keep" in row
        required = ("takeaway", "original", "preserve") + (("keep",) if keep else ("obstacle", "rewrite"))
        if not isinstance(row, dict) or not all(isinstance(row.get(k), str) and row[k].strip()
                                                for k in required):
            raise ValueError(f"{key}: supply a takeaway, obstacle, original, rewrite and preserve check.")
        lines = sources[section["source"]][section["start"]-1:section["end"]]
        if row["original"] not in "\n".join(line.text for line in lines):
            raise ValueError(f"{key}: original must be an exact excerpt of this section.")
        if plan.get("schema", 1) >= 5:
            if not _visible_anchor(lines, set(section["content"]), row["original"]):
                raise ValueError(f"{key}: anchor the assessment in visible section content.")
        if keep:
            if "rewrite" in row or "obstacle" in row:
                raise ValueError(f"{key}: keep with evidence or compare a revision.")
            continue
        if row["original"].split() == row["rewrite"].split():
            raise ValueError(f"{key}: supply distinct alternative wording for comparison.")


def check_comparison(key, check):
    if check["verdict"] != "pass":
        return
    if check.get("choice") not in ("original", "rewrite", "hybrid"):
        raise ValueError(f"{key}: prefer the original, rewrite or a hybrid.")
    if type(check.get("preserved")) is not bool:
        raise ValueError(f"{key}: record whether the alternative preserves meaning.")
    if not check["preserved"] and check["choice"] != "original":
        raise ValueError(f"{key}: a meaning-changing alternative cannot be preferred.")
    fields = ["readback", "fidelity"]
    if check["choice"] == "hybrid":
        fields.append("hybrid")
    for field in fields:
        if not isinstance(check.get(field), str) or not check[field].strip():
            raise ValueError(f"{key}: missing independent {field}.")


def outcome(check):
    return check["choice"] if check["verdict"] == "pass" else check["verdict"]


def counts(plan, decisions):
    return collections.Counter(outcome(decisions["clarity:"+key]) for key in plan["sections"])


def render(plan, rows, decisions):
    """The report contains local editorial evidence, never automatic edit instructions."""
    def quote(text):
        # Do not activate embedded images, links or HTML from source excerpts.
        return "\n".join("> " + html.escape(line, quote=False).replace("[", "&#91;")
                         for line in text.splitlines())

    tally = counts(plan, decisions)
    lines = ["# Section clarity review", "",
             "Independent preferences and unresolved comparisons. Length is secondary to understanding "
             "and scientific accuracy. Only separately approved recommendations can change the manuscript.", "",
             " · ".join(f"{key.title()} {tally[key]}" for key in ("original","rewrite","hybrid","hold","drop")),
             "", "[Review summary](SUMMARY.md) · [Frozen source index](plan.json)", ""]
    for key, section in plan["sections"].items():
        row, check = rows[key], decisions["clarity:"+key]
        location = f"{key}–{section['end']} · {section['tier']}"
        title = html.escape(section["title"], quote=False).replace("[", "&#91;")
        lines.extend([f"## {title}", "", f"{location} · **{outcome(check)}**", ""])
        if check["verdict"]=="pass" and not check["preserved"]:
            lines.extend(["**Meaning changed. Retain the original.**", ""])
        for label, value in (("Intended takeaway", row["takeaway"]), ("Reader difficulty", row.get("obstacle")),
                             ("Reason to keep", row.get("keep")),
                             ("Original", row["original"]), ("Alternative", row.get("rewrite")),
                             ("Meaning to preserve", row["preserve"]), ("Reader's account", check.get("readback")),
                             ("Scientific check", check.get("fidelity")), ("Reason", check["reason"]),
                             ("Combined version", check.get("hybrid") if outcome(check)=="hybrid" else None)):
            if isinstance(value, str) and value.strip():
                lines.extend([f"**{label}**", "", quote(value), ""])
    return "\n".join(lines)
