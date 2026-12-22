"""Section inventory, editorial comparisons and the read-only clarity report."""

from __future__ import annotations

import collections
import html
from pathlib import Path
import re

from ms_core import read_text_utf8, scan_markdown, extract_figure_placeholders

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
    references = False
    figures, build, legends = extract_figure_placeholders(lines, "manuscript")
    # Never hide the remainder of the manuscript behind an unclosed marker.
    if figures and figures[-1].get("unclosed"):
        build = {n for n in build if n <= figures[-1]["start_line"]}
    for i, line in enumerate(lines):
        if line.lineno in build and line.lineno not in legends:
            continue
        label = line.clean_text.strip("*_ :\t")
        if not line.is_opaque:
            if line.heading_level or _LABEL.fullmatch(label):
                references = False
            if re.fullmatch(r"(?:(?:Supplementary|Supplemental) )?(References|Bibliography)", label, re.I):
                references = True
            elif (references and i+1 < len(lines) and
                  re.fullmatch("=+|-+", lines[i+1].text.strip()) and label):
                references = False
        if not (line.in_frontmatter or line.in_comment or line.in_refs or references):
            yield line


def readable(line):
    return not line.is_opaque and not line.text.startswith(("    ", "\t")) and line.clean_text.strip()


def sections(files):
    """Stable line-based sections. No archive, data, or reviewer files are read."""
    indices = {}
    for src in files:
        if src["role"] not in ("main", "supplement"):
            continue
        lines, _, _ = scan_markdown(read_text_utf8(Path(src["path"])))
        headings = {}
        previous = None
        active = {line.lineno: line for line in relevant(lines)}
        bodies = set()
        for line in lines:
            if line.lineno not in active:
                previous = None
                continue
            text = line.clean_text.strip()
            if (not text or line.in_frontmatter or line.in_fence or
                    line.in_comment or line.in_math or line.text.startswith(("    ", "\t"))):
                previous = None
                continue
            if re.fullmatch(r"=+|-+", text) and previous is not None:
                if previous.lineno not in headings or headings[previous.lineno] == "Opening text":
                    headings[previous.lineno] = previous.clean_text.strip()
                bodies.discard(previous.lineno)
                previous = None
                continue
            heading = re.match(r"^#{1,6}\s+(.+)", text)
            label = text.strip("*_ ").rstrip(":").strip()
            if heading:
                headings[line.lineno] = heading[1].rstrip("# ").strip() or text
            elif (text.startswith(("**", "__")) and (_DISPLAY.match(label) or _LABEL.match(label))):
                headings[line.lineno] = label.split("|", 1)[0].strip()[:100]
            elif _LABEL.fullmatch(text) or (_DISPLAY.match(text) and "|" in text):
                headings[line.lineno] = text.split("|", 1)[0].strip()[:100]
            elif not headings:
                headings[line.lineno] = "Opening text"
            if (line.lineno not in headings or headings[line.lineno] == "Opening text"
                    or _DISPLAY.match(label) and "|" in label):
                bodies.add(line.lineno)
            previous = line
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


def validate(plan, rows):
    """Verify coverage and verbatim anchors once, against pre-edit source files."""
    if not isinstance(rows, dict) or set(rows) != set(plan["sections"]):
        missing = set(plan["sections"]) - set(rows if isinstance(rows, dict) else {})
        extra = set(rows if isinstance(rows, dict) else {}) - set(plan["sections"])
        raise ValueError(f"Check clarity coverage. Missing {sorted(missing)}, unexpected {sorted(extra)}.")
    sources = {f["id"]: read_text_utf8(Path(f["path"])).splitlines() for f in plan["sources"]
               if f["role"] in ("main", "supplement")}
    for key, section in plan["sections"].items():
        row = rows[key]
        keep = plan.get("schema", 1) >= 5 and isinstance(row, dict) and "keep" in row
        required = ("takeaway", "original", "preserve") + (("keep",) if keep else ("obstacle", "rewrite"))
        if not isinstance(row, dict) or not all(isinstance(row.get(k), str) and row[k].strip()
                                                for k in required):
            raise ValueError(f"{key}: supply a takeaway, obstacle, original, rewrite and preserve check.")
        lines = sources[section["source"]][section["start"]-1:section["end"]]
        if row["original"] not in "\n".join(lines):
            raise ValueError(f"{key}: original must be an exact excerpt of this section.")
        if plan.get("schema", 1) >= 5:
            excerpt = row["original"].strip()
            parts = [piece.strip() for piece in excerpt.splitlines() if piece.strip()]
            visible = [sources[section["source"]][n-1].strip() for n in section["content"]]
            if not any(piece in value and (piece == value or len(piece.split()) > 1)
                       for piece in parts for value in visible):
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
