"""Section inventory, editorial comparisons and the read-only clarity report."""

from __future__ import annotations

import collections
import html
from pathlib import Path
import re

from ms_core import (_placeholder_events, collect_link_ref_labels, extract_figure_placeholders, mask_spans,
                     read_text_utf8, scan_markdown, unmask_spans, visible_link_text)
from ms_manuscript import _is_end_abstract, opening_abstract, section_label

_DISPLAY = re.compile(
    r"^(?:(?:Supplementary|Supplemental|Extended Data)\s+)?"
    r"(?:Fig(?:ure)?\.?|Table|Box|Note|Algorithm)\s+[A-Z]?\d+[A-Za-z]?\b", re.I
)
_LABEL = re.compile(
    r"^(?:abstract|structured abstract|summary|introduction|results|discussion|conclusion[s]?|methods|"
    r"online methods|materials and methods|references|supplementary information)$", re.I
)
_LEGENDS = re.compile(r"(?:(?:supplementary|supplemental|extended data)\s+)?"
                      r"(?:figures?(?: and tables?)?|tables?)\s+(?:legends?|captions?)", re.I)
_RULE = re.compile(r" {0,3}(?:(?:\*\s*){3,}|(?:_\s*){3,}|(?:-\s*){3,})")


def relevant(lines):
    """Keep mathematical content. Separate metadata, references and production comments."""
    # The scanner owns the reference level for both ATX and Setext headings.
    # This fallback is only for unnumbered, unheaded journal-style labels.
    fallback_level = None
    resumed = False
    _, build, legends = extract_figure_placeholders(lines, "manuscript")
    for line in lines:
        # Only paired markers establish a build region. An unmatched directive
        # is still production metadata, but never suppress adjacent evidence.
        markers, adjacent = _placeholder_events(line)
        if markers:
            if not (adjacent or line.display_spans):
                continue
        elif line.lineno in build and line.lineno not in legends:
            continue
        if line.in_frontmatter or line.in_comment or line.in_definition:
            continue
        if not line.is_opaque:
            label = (section_label(line) or line.prose_text).strip("*_ :\t")
            if re.fullmatch(r"(?:(?:Supplementary|Supplemental) )?(References|Bibliography)", label, re.I):
                resumed = False
                fallback_level = None if line.in_refs else (line.heading_level or 7)
            elif _LEGENDS.fullmatch(label):
                # Journal layouts can switch back to captions without any
                # Markdown heading, even underneath a real References heading.
                resumed = line.in_refs
                fallback_level = None
            elif fallback_level is not None and (0 < line.heading_level <= fallback_level
                                                  or (not line.heading_level and _LABEL.fullmatch(label))):
                fallback_level = None
        if not line.in_refs:
            resumed = False
        if fallback_level is None and (not line.in_refs or resumed):
            yield line


def caption(label):
    """A heading naming only the item is navigation, not a substantive caption."""
    label = label.strip("*_ :\t")
    display = _DISPLAY.match(label)
    return bool(display and label[display.end():].strip("*_ .:|—–-\t"))


def listing(line):
    """Expose code content for reading only. Never parse it as manuscript prose."""
    return line.is_listing and not line.is_fence_delimiter and bool(line.text.strip())


def readable(line):
    """Math and listings can be read even though they are opaque to Markdown edits."""
    return listing(line) or ((line.in_math or not line.is_opaque) and bool(line.numeric_text.strip()))


def sections(files, *, allow_empty=False):
    """Stable line-based sections. No archive, data, or reviewer files are read."""
    indices = {}
    for src in files:
        if src["role"] not in ("main", "supplement"):
            continue
        lines, _, _ = scan_markdown(read_text_utf8(Path(src["path"])))
        definitions = collect_link_ref_labels(lines)
        opening = opening_abstract(lines)
        if not opening:
            # A delimiter still separates an unlabelled opening from its body.
            opening = next(((1, ln.lineno-1) for ln in lines if _is_end_abstract(ln)), None)
        headings = {}
        bodies = set()
        for line in relevant(lines):
            if not readable(line):
                continue
            n = line.lineno
            # A delimiter may leave the introduction without a heading.
            # Do not let its lines serve as anchors for the preceding abstract.
            after = opening and n > opening[1] and (not headings or next(reversed(headings)) <= opening[1])
            if line.in_math or listing(line):
                if not headings or after:
                    headings[n] = "Introduction" if after else "Opening text"
                bodies.add(n)
                continue
            text = line.prose_text.strip()
            visible = visible_text(line, definitions).strip()
            if not visible:
                continue  # Images need a separate visual review.
            if re.fullmatch(r"=+|-+", text) or _RULE.fullmatch(line.clean_text):
                continue  # Setext titles are already labelled by the scanner.
            heading = section_label(line, definitions)
            label = (heading or visible).strip("*_ ").rstrip(":").strip()
            display = _DISPLAY.match(label)
            if heading:
                headings[n] = heading
            elif display and (text.startswith(("**", "__")) or
                              re.match(r"\s*[.|:—–-]", label[display.end():])):
                headings[n] = label.split("|", 1)[0].strip()[:100]
            else:
                if not headings or after:
                    headings[n] = "Introduction" if after else "Opening text"
                bodies.add(n)
            if caption(label):
                bodies.add(n)
        starts = sorted(headings)
        for start, stop in zip(starts, starts[1:]+[len(lines)+1]):
            if opening and opening[0] <= start <= opening[1]:
                stop = min(stop, opening[1]+1)
            content = [n for n in range(start, stop) if n in bodies]
            if not content:  # navigation-only parents belong in the structure review
                continue
            ident = f"{src['id']}.L{start}"
            indices[ident] = dict(source=src["id"], tier=src["role"], title=headings[start],
                                  start=start, end=stop-1, content=content)
    if not allow_empty and not any(row["tier"] == "main" for row in indices.values()):
        raise ValueError("No readable main text for the clarity review.")
    return indices


def visible_text(line, definitions=None):
    """Project a scanned line onto the text of its resolved links."""
    if line.in_math or listing(line):
        return line.prose_text
    return visible_link_text(line.numeric_text, definitions)


def _anchor_view(line, definitions):
    """Same-length projection so a match in a URL cannot borrow a nearby label."""
    if line.in_math or listing(line):
        return line.text
    raw = line.text
    if line.protected_spans or line.starts_in_comment or "<!--" in raw:
        masked, saved = mask_spans(raw, mask_links=False, mask_urls=False, mask_math=False,
                                   mask_code=False, mask_comments=True,
                                   starts_in_comment=line.starts_in_comment,
                                   protected_spans=line.protected_spans)
        raw = unmask_spans(masked, [" " * len(item) for item in saved])
    view = visible_link_text(raw, definitions, padded=True)
    if line.display_spans:
        chars = list(view)
        for start, end in line.display_spans:
            chars[start:end] = line.text[start:end]
        return "".join(chars)
    return view


def _visible_anchor(lines, body, original, definitions):
    """Check a single exact source occurrence and the text it makes visible.

    Each nonblank quoted line must contribute visible content. The quote
    may include link syntax, but never anchor the review on hidden metadata,
    a delimiter alone or a single arbitrary word inside a longer line.
    """
    raw = "\n".join(line.text for line in lines)
    excerpt = original.strip()
    parts = excerpt.splitlines()
    views = {}
    start = raw.find(excerpt)
    index = line_start = 0
    while start >= 0:
        while start > line_start + len(lines[index].text):
            line_start += len(lines[index].text) + 1
            index += 1
        offset = start - line_start
        meaningful = False
        for line, part in zip(lines[index:index+len(parts)], parts):
            if part.strip() and not line.is_fence_delimiter:
                if line.lineno not in body or part not in line.clean_text:
                    break
                if line.lineno not in views:
                    views[line.lineno] = _anchor_view(line, definitions)
                view = views[line.lineno]
                piece = view[offset:offset+len(part)].strip()
                if not piece or (not line.in_math and not listing(line) and _RULE.fullmatch(view)):
                    break
                if piece != "$$" and (piece == view.strip() or len(piece.split()) > 1):
                    meaningful = True
            offset = 0
        else:
            if meaningful:
                return True
        start = raw.find(excerpt, start+1)
    return False


def _wording(value, definitions):
    """Compare visible language without destinations, comments or image metadata."""
    scanned = scan_markdown(value)[0]
    return " ".join(
        _anchor_view(line, definitions) for line in scanned if readable(line)
        and (listing(line) or line.in_math or not _RULE.fullmatch(line.clean_text))
    ).split()


def validate(plan, rows):
    """Verify coverage and verbatim anchors once, against pre-edit source files."""
    if not isinstance(rows, dict) or set(rows) != set(plan["sections"]):
        missing = set(plan["sections"]) - set(rows if isinstance(rows, dict) else {})
        extra = set(rows if isinstance(rows, dict) else {}) - set(plan["sections"])
        raise ValueError(f"Check clarity coverage. Missing {sorted(missing)}, unexpected {sorted(extra)}.")
    sources = {f["id"]: scan_markdown(read_text_utf8(Path(f["path"])))[0] for f in plan["sources"]
               if f["role"] in ("main", "supplement")}
    definitions = {key: collect_link_ref_labels(lines) for key, lines in sources.items()}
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
            if not _visible_anchor(lines, set(section["content"]), row["original"], definitions[section["source"]]):
                raise ValueError(f"{key}: anchor the assessment in visible section content.")
        if keep:
            if "rewrite" in row or "obstacle" in row:
                raise ValueError(f"{key}: keep with evidence or compare a revision.")
            continue
        if row["original"].split() == row["rewrite"].split():
            raise ValueError(f"{key}: supply distinct alternative wording for comparison.")
        if plan.get("dispatch_version", 4) >= 4:
            names = definitions[section["source"]]
            alternative = _wording(row["rewrite"], names)
            if not alternative or alternative == _wording(row["original"], names):
                raise ValueError(f"{key}: supply distinct visible alternative wording.")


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
