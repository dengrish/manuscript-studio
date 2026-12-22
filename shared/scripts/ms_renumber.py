#!/usr/bin/env python3
"""ms_renumber.py — Read-only numbering diagnostics. No manuscript writer or patch export."""

from __future__ import annotations

import argparse
import collections
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from ms_core import (
    BRACKET_CITE_RE,
    CAPTION_START_RE,
    HR_RE,
    LINK_REF_DEF_RE,
    MASK_TOKEN_RE,
    _SCRIPT_INDEX_TAG_RE,
    MdLine,
    _destination,
    check_unclosed_blocks,
    collect_link_ref_labels,
    emit,
    extract_figure_placeholders,
    mask_spans,
    resolve_path,
    scan_markdown,
    unmask_spans,
)
from ms_manuscript import (
    CITE_DISPLAY_PATTERNS,
    DISPLAY_LABELS,
    _BOLD_DEF_TAIL,
    _DOTTED_SUB_ATOM,
    _DOTTED_SUB_ITEM,
    _DOTTED_SUB_LIST,
    _DISPLAY_VERB,
    _external_display,
    _LIST_ITEM_GUARD,
    _MAX_RANGE_SPAN,
    _PANDOC_DIV_RE,
    _prose_blocks,
    _readable_blocks,
    _STANDALONE_BOLD_ANCHOR_RE,
    _SUPP_NOTE_SUBSEC_RE,
    _SUPP_PFX,
    _classify_supp_bib,
    _REF_ENTRY_RE,
    _REF_FOOTNOTE_RE,
    _reference_entry_starts,
    _reference_mentions,
    _collect_cited_anchors,
    _collect_defined_anchors,
    _display_link_refs,
    _display_links,
    _displayed_heading,
    _EXTERNAL_DEST,
    _expand_citation_group,
    _expand_num_list,
    _extract_numbered_citations,
    _is_malformed_citation_group,
    _is_non_citation_prefix,
    _interval_table_headers,
    _visible_text,
    _mask_md_links_and_images_for_display,
)
from ms_reports import enforce_manuscript_write_lock


# ---------------------------------------------------------------------------
# Transactional Bijection-Verified Citations Renumbering
# ---------------------------------------------------------------------------

def _compress_citation_nums(nums: list[int]) -> str:
    """Compress only ascending runs in the supplied order, retaining duplicates."""
    pieces: list[str] = []
    i = 0
    while i < len(nums):
        end = i
        while end + 1 < len(nums) and nums[end + 1] == nums[end] + 1 and end - i < _MAX_RANGE_SPAN:
            end += 1
        if end - i >= 2:
            pieces.append(f"{nums[i]}–{nums[end]}")
        else:
            pieces.extend(map(str, nums[i:end+1]))
        i = end + 1
    return "[" + ", ".join(pieces) + "]" if pieces else ""


def _split_inline_refs(scanned: list[MdLine], *, external: bool = False) -> tuple[str, str, str]:
    """Prefer a declared bibliography to any numbered introductory material.

    Headerless --refs files are the only case in which the source itself
    supplies the bibliography boundary. Keep explicit footers outside it.
    """
    first_i = next((i for i, ln in enumerate(scanned) if ln.in_refs), None)
    if first_i is None:
        if not external:
            return "".join(ln.raw for ln in scanned), "", ""
        first_i = 0
        first_entry = next(iter(_reference_entry_starts(scanned, True)), len(scanned))
        last_i = len(scanned)
        for i, ln in enumerate(scanned):
            if ln.is_opaque:
                continue
            if _REF_FOOTNOTE_RE.match(ln.prose_text) or (i > first_entry and HR_RE.match(ln.prose_text)):
                last_i = i
                break
    else:
        last_i = first_i
        while last_i < len(scanned) and scanned[last_i].in_refs:
            last_i += 1
        level = scanned[first_i].heading_level
        if (any(ln.in_refs for ln in scanned[last_i:]) or
                any(0 < ln.heading_level <= level for ln in scanned[first_i + 1:last_i])):
            raise ValueError("Multiple References sections found. Split independent bibliographies before renumbering.")
    return (
        "".join(ln.raw for ln in scanned[:first_i]),
        "".join(ln.raw for ln in scanned[first_i:last_i]),
        "".join(ln.raw for ln in scanned[last_i:]),
    )


def _check_nested_targets(scanned: list[MdLine], changed: dict[int, int], *, external: bool = False) -> None:
    """A number in an entry might belong to the quoted title or to a note.

    It is unsafe either to edit it blindly or to detach it from its target.
    Decline only when a remap could change its meaning. Top-level trailing
    footnotes, in contrast, are ordinary prose and follow the citation map.
    """
    if not changed:
        return
    touched = set(changed) | set(changed.values())
    for line, inner in _reference_mentions(scanned, external=external):
        nums = _expand_citation_group(inner)
        if _is_malformed_citation_group(inner) or touched.intersection(nums):
            raise ValueError(
                f"Ambiguous nested citation [{inner}] at line {line} of the reference source. "
                "Move a citing note to a footnote after the bibliography or mark literal examples as code."
            )


def _is_comment_mask(idx: int, saved: list[str], starts_in_comment: bool) -> bool:
    if idx < 0 or idx >= len(saved):
        return False
    return (starts_in_comment and idx == 0) or saved[idx].startswith("<!--")


def _strip_comment_masks(segment: str, saved: list[str], *, starts_in_comment: bool = False) -> str:
    if "\x00MSK" not in segment:
        return segment
    return MASK_TOKEN_RE.sub(
        lambda m: "" if _is_comment_mask(int(m.group(1)), saved, starts_in_comment) else m.group(0),
        segment,
    )


def _leading_ws_comment_end(line: str, saved: list[str], *, starts_in_comment: bool = False) -> int:
    pos = 0
    n = len(line)
    while pos < n:
        if line[pos] in " \t":
            pos += 1
            continue
        m = MASK_TOKEN_RE.match(line, pos)
        if m and _is_comment_mask(int(m.group(1)), saved, starts_in_comment):
            pos = m.end()
            continue
        break
    return pos


def _parse_ref_entries(refs_text: str, spans: dict[int, tuple[int, int, int, int]] | None = None) -> tuple[str, dict[int, tuple[str, str]], list[str], list[str], list[str]]:
    if spans is None:
        spans = {}
    header_lines: list[str] = []
    entries: dict[int, tuple[str, list[str]]] = {}
    link_defs: list[str] = []
    trailing_lines: list[str] = []
    errors: list[str] = []
    cur_id: int | None = None
    saw_blank_after_entry = False
    in_trailing = False

    ref_cont_id_re = re.compile(
        r"^(?:[<\[]?\s*(?:https?://|doi\s*:|pmid\s*:|pmcid\s*:|arxiv\s*:|biorxiv\s*:|medrxiv\s*:|10\.\d{4,9}/)"
        r"|\[[^\]]+\]\(\s*https?://)",
        re.IGNORECASE,
    )
    scanned_refs, r_unc_f, r_unc_m = scan_markdown(refs_text)
    errors.extend(check_unclosed_blocks(scanned_refs, r_unc_f, r_unc_m, "References"))
    markers = _reference_entry_starts(scanned_refs, True, errors)
    last_entry_idx = max(markers, default=-1)
    for idx, row in enumerate(scanned_refs):
        ln = row.text
        if row.in_frontmatter:
            header_lines.append(ln)
            continue
        if row.in_definition:
            link_defs.append(ln)
            continue
        if row.in_fence or row.in_math:
            if (
                not in_trailing
                and not row.in_math
                and cur_id is not None
                and saw_blank_after_entry
                and not ln.startswith((" ", "\t"))
                and idx > last_entry_idx
            ):
                in_trailing = True
            if in_trailing:
                trailing_lines.append(ln)
            elif cur_id is None:
                header_lines.append(ln)
            else:
                entries[cur_id][1].append(ln)
                spans[cur_id] = (spans[cur_id][0], idx + 1, *spans[cur_id][2:])
                saw_blank_after_entry = False
            continue
        clean_ln = row.clean_text
        has_cmt_here = row.in_comment or clean_ln != ln
        if in_trailing:
            trailing_lines.append(ln)
            continue
        if (
            cur_id is not None
            and saw_blank_after_entry
            and ln.strip()
            and not ln.startswith((" ", "\t"))
            and idx > last_entry_idx
            and not ref_cont_id_re.match(clean_ln.strip())
        ):
            in_trailing = True
            trailing_lines.append(ln)
            continue
        if cur_id is not None and not row.in_comment and HR_RE.match(row.prose_text):
            in_trailing = True
            trailing_lines.append(ln)
            continue
        m_raw = markers.get(idx)
        if has_cmt_here and (cur_id is not None or m_raw or _REF_ENTRY_RE.match(ln) or _REF_ENTRY_RE.match(clean_ln)):
            errors.append(
                f"HTML comment found inside References entries (line {idx + 1} of References block); "
                "check its ownership before using renumber --citations --dry-run."
            )
            continue
        if cur_id is not None and row.heading_level:
            errors.append(f"Subheading '{ln.strip()}' found inside References block; renumber subsections separately.")
            continue
        if m_raw:
            num = int(m_raw.group(2) or m_raw.group(3) or m_raw.group(4))
            if num in entries:
                errors.append(f"Duplicate reference number '{num}' in bibliography.")
                continue
            if num == 0:
                errors.append("Invalid reference number 0 in bibliography.")
                continue
            style = "bracket" if m_raw.group(2) else ("bold_dot" if m_raw.group(3) else "dot")
            entries[num] = (style, [m_raw.group(5)])
            spans[num] = (idx, idx + 1, *m_raw.span(2 if style == "bracket" else 3 if style == "bold_dot" else 4))
            cur_id = num
            saw_blank_after_entry = False
        elif cur_id is None:
            header_lines.append(ln)
        elif not ln.strip():
            saw_blank_after_entry = True
        else:
            entries[cur_id][1].append(ln)
            spans[cur_id] = (spans[cur_id][0], idx + 1, *spans[cur_id][2:])
            saw_blank_after_entry = False
    if not errors and len(entries) != len(markers):
        errors.append("Bibliography boundaries disagree. Move all numbered entries into one section.")
    while header_lines and not header_lines[-1].strip():
        header_lines.pop()
    while trailing_lines and not trailing_lines[-1].strip():
        trailing_lines.pop()
    return "\n".join(header_lines), {k: (st, "\n".join(v)) for k, (st, v) in entries.items()}, link_defs, trailing_lines, errors


def _reorder_bib(
    text: str, entries: dict[int, tuple[str, str]], spans: dict[int, tuple[int, int, int, int]], order: list[int],
    *, link_labels: set[str] | None = None,
) -> str:
    """Permute original entry spans and edit just their numeric tags.

    Preserve blank continuations except before a bare DOI, which the legacy
    grammar attaches directly to its source. Separators,
    link definitions, trailing text, and the final newline stay in their slots.
    """
    lines = text.splitlines(keepends=True)
    scanned = scan_markdown(text)[0]
    if link_labels is None:
        link_labels = collect_link_ref_labels(scanned)
    pieces: list[str] = []
    cursor = 0
    for new_id, (slot, old_id) in enumerate(zip(spans.values(), order), start=1):
        a, b, left, right = spans[old_id]
        if any(ln.in_definition for ln in scanned[a+1:b]):
            raise ValueError(f"Link definition interrupts reference {old_id}. Move it outside the entry.")
        row = lines[a]
        tag = row[left:right]
        if (entries[old_id][0] == "bracket" and tag != str(new_id)
                and (tag in link_labels or str(new_id) in link_labels)):
            raise ValueError(f"Reference [{tag}] would change a Markdown link. Use a nonnumeric link key.")
        body = row[:left] + str(new_id) + row[right:] + "".join(lines[a+1:b])
        # A bare DOI after a paragraph break would leave the numbered
        # Markdown list. Keep the existing DOI attachment convention.
        if not any(ln.is_opaque or ln.protected_spans for ln in scanned[a:b]):
            body = re.sub(r"\n(?:[ \t]*\n)+(?=https?://(?:dx\.)?doi\.org/)", "\n", body, flags=re.I)
        pieces.extend(lines[cursor:slot[0]])
        cursor = slot[1]
        pieces.append(body.rstrip("\r\n") + _end_breaks(lines[cursor-1]))
    pieces.extend(lines[cursor:])
    result = "".join(pieces)
    _, actual, _, _, errors = _parse_ref_entries(result)
    if errors or list(actual.items()) != [(i, entries[n]) for i, n in enumerate(order, 1)]:
        raise ValueError("Bibliography entry ownership changed on readback. Separate ambiguous continuations.")
    return result


_PH_REF_CITE_RE = re.compile(r"(\bref(?:erence)?s?(?:\.\s*|\s+))" + BRACKET_CITE_RE.pattern, re.I)


def _heading_redirects(
    source: Path, before: list[MdLine], after: list[MdLine],
) -> dict[str, str | None]:
    """Pair full rendered headings *before* moving any sections.

    GitHub-style automatic IDs remove punctuation and replace spaces with
    hyphens. A repeated title or collision with a generated suffix has no
    stable occurrence number across block moves. Refuse links to such IDs.
    """
    def titles(lines: list[MdLine]) -> list[tuple[int, str]]:
        keys = collect_link_ref_labels(lines)
        result = []
        for ln in lines:
            if ln.heading_level and not ln.is_opaque:
                title = _displayed_heading(ln.heading_text, keys)
                slug = re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")
                result.append((ln.heading_level, slug))
        return result

    old, new = titles(before), titles(after)
    if [n for n, _ in old] != [n for n, _ in new]:
        raise ValueError(f"{source.name}: cannot pair link targets after the heading structure changed.")

    def ambiguous(headings: list[tuple[int, str]]) -> set[str]:
        counts = collections.Counter(key for _, key in headings)
        return {key if i == 0 else f"{key}-{i}"
                for key, n in counts.items() if n > 1 for i in range(n)}

    def explicit_ids(lines: list[MdLine]) -> collections.Counter[str]:
        ids: collections.Counter[str] = collections.Counter()
        for ln in lines:
            if ln.is_opaque or ln.in_definition:
                continue
            if "{#" in ln.text:
                plain, _ = mask_spans(ln.text, mask_comments=True, starts_in_comment=ln.starts_in_comment,
                                      protected_spans=ln.protected_spans)
                ids.update(re.findall(r"\{#([\w.:-]+)(?=[\s}])", plain))
            for a, b in ln.protected_spans:
                tag = ln.text[a:b]
                if re.match(r"<[A-Za-z][\w-]*\s", tag):
                    ids.update(re.findall(r"""\s(?:id|name)\s*=\s*['"]?([\w.:-]+)""", tag, re.I))
        return ids

    bad, unsafe = ambiguous(old), ambiguous(new)
    fixed = explicit_ids(before)
    if fixed != explicit_ids(after):
        raise ValueError(f"{source.name}: a display edit changed an explicit anchor ID.")
    remap: dict[str, str | None] = {key: None for key in bad}
    for key, n in fixed.items():
        remap[key] = key if n == 1 and key not in bad and key not in unsafe else None
    for (_, src), (_, dst) in zip(old, new):
        remap[src] = None if src in bad or dst in unsafe or src in fixed or dst in fixed else dst
    return remap


def _link_targets(scan: list[MdLine]) -> list[tuple[str, str]]:
    """Record hidden keys and destinations in reading order before any move."""
    refs = _display_link_refs(scan)
    targets = []
    if any("href" in ln.text.lower() for ln in scan):
        # Raw HTML has no Markdown label/key contract. Refuse changes to
        # its label, including text on lines between the opening/closing tags.
        raw = "".join(ln.raw for ln in scan if not ln.is_opaque)
        for anchor in re.finditer(r"<a\b[^>]*\bhref\s*=[^>]*>.*?</a\s*>", raw, re.I | re.S):
            targets.append(("HTML link", anchor.group()))
    for block in _prose_blocks(scan):
        if block[0].is_opaque or block[0].in_definition:
            continue
        if not any("[" in line.text for line in block):
            continue
        text, saved = _masked_block(block, refs, capture_links=True)
        for start, split, end, key in _display_links(text, refs):
            target = unmask_spans(text[split:end], saved)
            if key:
                targets.append(("reference", key))
            else:
                targets.append(("inline", target))
            external = refs[key] if key else _EXTERNAL_DEST.match(target[1:-1])
            if external:
                targets.append(("external label", unmask_spans(text[start:split], saved)))
    return targets


def _verify_moved_links(source: Path, before: str, after: str) -> None:
    """A move can permute references but must not hide a link or its definition."""
    if "](" not in before and "]:" not in before:
        return

    def inventory(text: str) -> collections.Counter:
        scan = scan_markdown(text)[0]
        links = collections.Counter(_link_targets(scan))
        links.update((ln.link_ref, ln.link_destination) for ln in scan if ln.link_ref)
        return links

    if inventory(before) != inventory(after):
        raise ValueError(f"{source.name}: a section move changed link ownership. Use --no-reorder-sections.")


def _rewrite_file_fragments(
    originals: dict[Path, str], edits: dict[Path, str], *,
    family: str = "", changed: dict[int, int] | None = None, owners: dict[int, Path] | None = None,
) -> None:
    """Rewrite complete targets in the proposed buffers, with original owners.

    Each display pass supplies its new titles *without* block reordering.
    Therefore a title depending on two independent numberings composes
    correctly, even when two child titles exchange IDs. A final citation
    pass can also change text inside a linked title.
    """
    if not any("](" in text or "]:" in text or "href" in text.lower() for text in originals.values()):
        return
    scans = {p: scan_markdown(txt)[0] for p, txt in edits.items()}
    redirects: dict[Path, dict[str, str | None]] = {}
    for p, scan in scans.items():
        before = scan_markdown(originals[p])[0]
        if family and edits[p] != originals[p] and _link_targets(before) != _link_targets(scan):
            raise ValueError(f"{p.name}: a display edit changed Markdown link ownership. Use stable explicit keys.")
        redirects[p] = _heading_redirects(p, before, scan)

    noun = "note" if family == "supp_note" else "table"
    suffix = "text" if family == "supp_note" else "table"
    canonical = re.compile(
        rf"(?:(?:(?:supplementary|supplemental|supporting)-{noun}-s?|{noun}-s)(\d+)"
        rf"|s(\d+)-{suffix})(?=-|$)", re.I,
    )

    def destination(url: str) -> str:
        if "#" not in url or _EXTERNAL_DEST.match(url):
            return url
        base, _, raw = url.partition("#")
        if not raw:
            return url
        slug = unquote(raw)
        path = unquote(base.partition("?")[0])
        problem = f"{source.name}:{ln.lineno}: ambiguous local fragment {url}. Use a unique heading and a supplied file."
        try:
            dest = (source.parent / path).resolve() if path else source
        except (OSError, RuntimeError, ValueError) as exc:
            raise ValueError(problem) from exc
        targets = redirects.get(dest, {})
        if slug in targets:
            new = targets[slug]
            if new is None:
                raise ValueError(problem)
            if new != slug:
                return base + "#" + new
            return url
        match = canonical.match(slug)
        if changed and match:
            number = 1 if match[1] else 2
            old = int(match[number])
            if old in changed:
                # The existing combined-document shorthand #note-s2 can
                # omit both the file and title. Never guess a title suffix.
                if (not owners or old not in owners or match.end() != len(slug)
                        or (path and owners[old] != dest)):
                    raise ValueError(problem)
                return base + "#" + slug[:match.start(number)] + str(changed[old]) + slug[match.end(number):]
        if any(slug in table and table[slug] != slug for table in redirects.values()):
            raise ValueError(problem)
        return url

    for source, scan in scans.items():
        rows = [ln.raw for ln in scan]
        refs = _display_link_refs(scan)
        for ln in scan:
            i = ln.lineno - 1
            if ln.link_ref:
                old = ln.link_destination
                new = destination(old)
                if old != new:
                    decl = LINK_REF_DEF_RE.match(ln.text)
                    start = decl.end() if decl else 0
                    if not ln.text[start:].strip():
                        i += 1
                        start = 0
                    offset = rows[i].find(old, start)
                    if offset < 0:
                        raise ValueError(f"{source.name}:{ln.lineno}: ambiguous link definition [{ln.link_ref}].")
                    rows[i] = rows[i][:offset] + new + rows[i][offset+len(old):]
                continue
            # A destination split across physical lines is protected as a
            # literal by the scanner. Never leave a stale hidden fragment.
            if not ln.is_opaque and not ln.in_definition:
                for start, end in ln.protected_spans:
                    if start and ln.text[start-1:start+1] == "](" and end == len(ln.text):
                        target = ln.text[start+1:].lstrip()
                        if not target and i+1 < len(scan):
                            target = scan[i+1].text.lstrip()
                        parsed = _destination(target, 0)
                        if parsed and (destination(parsed[0]) != parsed[0] or
                                       (changed and _EXTERNAL_DEST.match(parsed[0]) and
                                        re.search(r"(?i)note|section|table|text|§", ln.text[:start]))):
                            raise ValueError(f"{source.name}:{ln.lineno}: put this link destination on one line.")

        for block in _prose_blocks(scan):
            ln = block[0]
            if ln.is_opaque or ln.in_definition or not any("#" in line.text for line in block):
                continue
            plain, saved = _masked_block(block, refs, capture_links=True)
            for tag in saved:
                if re.match(r"<a\b", tag, re.I):
                    href = re.search(r"""\bhref\s*=\s*['"]?([^'"\s>]+)""", tag, re.I)
                    if href and destination(href[1]) != href[1]:
                        raise ValueError(f"{source.name}:{ln.lineno}: use a Markdown link for {href[1]}.")
            for start, split, end, key in reversed(_display_links(plain, refs)):
                if key or plain.startswith("!", start):
                    continue
                target = plain[split+1:end-1].lstrip()
                parsed = _destination(target, 0)
                if not parsed:
                    continue
                old = parsed[0]
                new = destination(old)
                if old != new:
                    if ln.in_refs:
                        raise ValueError(f"{source.name}:{ln.lineno}: link in bibliography requires review.")
                    offset = plain.index(old, split+1, end)
                    plain = plain[:offset] + new + plain[offset+len(old):]
            body = unmask_spans(plain, saved) + block[-1].raw[len(block[-1].text):]
            lines = body.splitlines(keepends=True)
            if len(lines) != len(block):
                raise ValueError(f"{source.name}:{ln.lineno}: ambiguous line count while retargeting links.")
            rows[ln.lineno-1:block[-1].lineno] = lines
        edits[source] = "".join(rows)


def _masked_block(
    block: list[MdLine], link_refs: set[str] | dict[str, bool], *,
    display_family: str = "", mapping: dict[int, int] | None = None, capture_links: bool = False,
) -> tuple[str, list[str]]:
    """Use physical-line Markdown masks, but match references across soft breaks.

    Append the fully restored values of each physical line's tokens to a
    common table. This avoids collisions between masks numbered from zero.
    """
    parts: list[str] = []
    saved: list[str] = []
    for line in block:
        masked, local = mask_spans(
            line.text, mask_comments=True, starts_in_comment=line.starts_in_comment,
            mask_links=not (display_family or capture_links), mask_urls=not (display_family or capture_links),
            defined_link_refs=link_refs if isinstance(link_refs, set) else None,
            protected_spans=line.protected_spans,
        )

        def relocate(match: re.Match[str]) -> str:
            saved.append(unmask_spans(match.group(), local))
            return f"\x00MSK{len(saved)-1}\x00"

        parts.append(MASK_TOKEN_RE.sub(relocate, masked))
        if line is not block[-1]:
            parts.append(line.raw[len(line.text):])
    text = "".join(parts)
    if display_family:
        text = _mask_md_links_and_images_for_display(
            text, saved, display_family, mapping, refs=link_refs if isinstance(link_refs, dict) else None,
        )
    return text, saved


def _mapped_citation(group: str, mapping: dict[int, int]) -> str:
    """Remap one bracket group, preserving separators, term order and multiplicity."""
    inner = group[1:-1]
    nums = _expand_citation_group(inner)
    if not nums or any(n not in mapping for n in nums):
        return group
    expected = [mapping[n] for n in nums]
    if expected == nums:
        return group

    def term(m: re.Match[str]) -> str:
        a = int(m.group(1))
        if not m.group(2):
            return str(mapping[a])
        b = int(m.group(3))
        seq = [mapping[n] for n in range(a, b + 1)]
        if all(y == x + 1 for x, y in zip(seq, seq[1:])):
            return f"{mapping[a]}{m.group(2)}{mapping[b]}"
        # Multiple terms may refer to separate findings. Splitting one
        # range here would silently change the correspondence.
        if "," in inner:
            raise ValueError(f"Cannot preserve the grouped range in {group}. Use separate brackets for each range.")
        return _compress_citation_nums(seq)[1:-1]

    out = "[" + re.sub(r"(\d+)(?:(\s*[–-]\s*)(\d+))?", term, inner) + "]"
    if _expand_citation_group(out[1:-1]) != expected:
        raise ValueError(f"Rewritten citation {out} cannot be read back unambiguously.")
    return out


def _citation_prefix(segment: str, saved: list[str], *, starts_in_comment: bool) -> str:
    """Match the reader's subscript adjacency without changing the editable source."""
    clean = _strip_comment_masks(segment, saved, starts_in_comment=starts_in_comment)
    return MASK_TOKEN_RE.sub(lambda m: "" if _SCRIPT_INDEX_TAG_RE.fullmatch(saved[int(m[1])]) else m[0], clean)


def _rewrite_citations_in_prose(
    text: str,
    mapping: dict[int, int],
    defined_link_refs: set[str] | None = None,
    *,
    filename: str = "",
    placeholder_warnings: list[str] | None = None,
    line_offset: int = 0,
) -> str:
    scanned, _, _ = scan_markdown(text)
    _, ph_lines, leg_lines = extract_figure_placeholders(scanned, filename)
    link_refs = defined_link_refs if defined_link_refs is not None else collect_link_ref_labels(scanned)
    headers = _interval_table_headers(scanned)
    out: list[str] = []
    for block in _prose_blocks(scanned):
        ln = block[0]
        if (
            ln.is_opaque
            or ln.in_refs
            or _PANDOC_DIV_RE.match(ln.clean_text.strip())
            or ln.in_definition
        ):
            out.extend(line.raw for line in block)
            continue
        ending = block[-1].raw[len(block[-1].text):]
        if ln.lineno in ph_lines and ln.lineno not in leg_lines:
            # Remap explicit `ref. [N]` / `refs. [N, M]` in placeholder prose while keeping inline code intact;
            # warn if any other bare `[N]` outside code/math maps to a changed citation ID.
            ph_masked, ph_saved = _masked_block(block, link_refs)
            remapped_spans: list[tuple[int, int]] = []

            def _ph_ref_repl(m: re.Match[str]) -> str:
                old_nums = _expand_citation_group(m.group(2))
                if not old_nums or any(n not in mapping for n in old_nums):
                    # An invalid sibling cannot leave a known reference stale.
                    if any(mapping.get(n, n) != n for term in m.group(2).split(",")
                           for n in _expand_citation_group(term)):
                        raise ValueError(f"{filename}: cannot safely remap placeholder citation {m.group()}.")
                    return m.group(0)
                remapped_spans.append((m.start(), m.end()))
                return m.group(1) + _mapped_citation(m.group()[len(m.group(1)):], mapping)

            ph_rewritten = _PH_REF_CITE_RE.sub(_ph_ref_repl, ph_masked)
            if placeholder_warnings is not None:
                for m_bare in BRACKET_CITE_RE.finditer(ph_masked):
                    if any(s <= m_bare.start() and m_bare.end() <= e for s, e in remapped_spans):
                        continue
                    ph_pfx = _citation_prefix(ph_masked[: m_bare.start()], ph_saved, starts_in_comment=ln.starts_in_comment)
                    if _is_non_citation_prefix(ph_pfx, m_bare.group(1), ph_masked[m_bare.end():], headers.get(ln.lineno, ())):
                        continue
                    nums_b = _expand_citation_group(m_bare.group(1))
                    if nums_b and all(n in mapping for n in nums_b) and any(mapping[n] != n for n in nums_b):
                        abs_ln = ln.lineno + line_offset + ph_masked.count("\n", 0, m_bare.start())
                        loc = f"{filename}:{abs_ln}" if filename else f"line {abs_ln}"
                        placeholder_warnings.append(
                            f"{loc}: FIGURE-PLACEHOLDER contains unremapped bracketed number '[{m_bare.group(1)}]' "
                            f"(changed citation mapping -> {_compress_citation_nums([mapping[n] for n in nums_b])}); verify manually."
                        )
            out.append(unmask_spans(ph_rewritten, ph_saved) + ending)
            continue
        masked, saved = _masked_block(block, link_refs)

        def _repl(m: re.Match[str]) -> str:
            pfx = _citation_prefix(masked[: m.start()], saved, starts_in_comment=ln.starts_in_comment)
            if _is_non_citation_prefix(pfx, m.group(1), masked[m.end():], headers.get(ln.lineno, ())):
                return m.group(0)
            return _mapped_citation(m.group(), mapping)

        rewritten = BRACKET_CITE_RE.sub(_repl, masked)
        out.append(unmask_spans(rewritten, saved) + ending)
    return "".join(out)


def _measurement_brackets(scan: list[MdLine], refs: set[str]) -> list[str]:
    """Second check on displayed labels, independent of the citation grammar.

    A link can carry the interval label. A hard break or quote marker can
    separate the label from its bounds. Refuse an ambiguous edit even if the
    first-appearance scanner and the writer misclassified it in the same way.
    """
    lines = []
    for line in scan:
        if line.is_opaque or line.in_refs or line.in_definition or not line.prose_text.strip():
            lines.append("|")
            continue
        visible = _visible_text(line.prose_text, refs)
        lines.append(re.sub(r"^(?:\s*>)+", "", visible.rstrip("\\ ")))
    flat = " ".join(" ".join(lines).replace("*", "").replace("_", "").split())
    return re.findall(
        r"(?:\b(?:C\.?I|(?-i:CIs)|CrI|IQR|intervals?|limits?|bounds?|(?<!host )(?<!host-)ranges?"
        r"|standard deviations?|\d+ *[×x] *\d+ kernel)\b"
        r"(?: \(?[\d.]+ ?%\)?)?(?: (?:of|is|was|are|were))?[\]):,= .]*|[∈⊂≈=] *)"
        r"(\[ *\d+ *[,–-] *\d+ *\])", flat, re.I,
    )


def _verify_citations(path: Path, before: str, after: str, mapping: dict[int, int], *, draft: bool) -> None:
    """Read back individual groups under the manuscript scanner, including repetitions."""
    def groups(text: str, remap: bool) -> tuple[list[str], list[list[int] | str]]:
        scan, f, m = scan_markdown(text)
        _, ph, legends = extract_figure_placeholders(scan, path.name)
        refs = collect_link_ref_labels(scan)
        result: list[list[int] | str] = []
        headers = _interval_table_headers(scan)
        for block in _readable_blocks(scan, ph, legends):
            masked = "\n".join(mask_spans(line.prose_text, defined_link_refs=refs)[0] for line in block)
            for match in BRACKET_CITE_RE.finditer(masked):
                inner = match.group(1)
                nums = _expand_citation_group(inner)
                if not nums or _is_non_citation_prefix(
                    masked[:match.start()], inner, masked[match.end():], headers.get(block[0].lineno, ())
                ):
                    result.append(match.group())  # measurements must remain byte-identical
                    continue
                if remap:
                    if any(n not in mapping for n in nums):
                        raise ValueError(f"{path.name}: previously unmapped citation {match.group()}.")
                    nums = [mapping[n] for n in nums]
                result.append(nums)
        ids, bad = _extract_numbered_citations(scan, ph, legends)
        if bad or check_unclosed_blocks(scan, f, m, path.name):
            raise ValueError(f"{path.name}: invalid citation or Markdown after renumbering.")
        if draft and not remap and list(dict.fromkeys(ids)) != list(range(1, len(set(ids)) + 1)):
            raise ValueError(f"{path.name}: nonsequential citations after moving displays.")
        return _measurement_brackets(scan, refs), result

    original_bounds, expected = groups(before, True)
    new_bounds, observed = groups(after, False)
    if original_bounds != new_bounds:
        raise ValueError(f"{path.name}: possible numerical interval changed. Clarify measurements and references.")
    if expected != observed:
        raise ValueError(f"{path.name}: citation identities changed on readback. Check numeric links, intervals or ambiguous brackets.")


_SUPP_NOTE_HEADING_RE = re.compile(
    rf"^(?P<hashes>#{{1,6}})\s+(?:{_SUPP_PFX}\s+Note\s*[sS]?|Note\s*[sS]|(?P<stext>[sS]))(?P<num>\d+)(?(stext)\s+Text\b|(?!\.\d)\b)",
    re.IGNORECASE,
)
_SUPP_NOTE_DEF_BOLD_RE = re.compile(
    rf"^\*\*(?:{_SUPP_PFX}\s+Note\s*[sS]?|Note\s*[sS]|(?P<stext>[sS]))(?P<num>\d+)(?(stext)\s+Text|){_BOLD_DEF_TAIL}",
    re.IGNORECASE,
)
_BARE_SECTION_SUBSEC_RE = re.compile(
    rf"(?:(\bSections\s+|§§\s*){_DOTTED_SUB_LIST}|(\bSection\s+|§\s*)({_DOTTED_SUB_ITEM}{_LIST_ITEM_GUARD}))\b",
    re.IGNORECASE,
)
_SUPP_TABLE_DEF_HEADING_RE = re.compile(
    rf"^(?P<hashes>#{{1,6}})\s+(?:{_SUPP_PFX}\s+Table\s*[sS]?|Table\s*[sS]|(?P<stab>[sS]))(?P<num>\d+)(?(stab)\s+Table\b|(?!\.\d)\b)",
    re.IGNORECASE,
)
_SUPP_TABLE_DEF_BOLD_RE = re.compile(
    rf"^\*\*(?:{_SUPP_PFX}\s+Table\s*[sS]?|Table\s*[sS]|(?P<stab>[sS]))(?P<num>\d+)(?(stab)\s+Table|){_BOLD_DEF_TAIL}",
    re.IGNORECASE,
)
_SUPP_NOTE_TOC_BULLET_RE = re.compile(
    rf"^\s*[-*]\s+(?:\*\*|\[)?(?:{_SUPP_PFX}\s+Note\s*[sS]?|Note\s*[sS]|(?P<stext>[sS]))(?P<num>\d+)(?(stext)\s+Text\b|(?!\.\d)\b)",
    re.IGNORECASE,
)
_SUPP_TABLE_TOC_BULLET_RE = re.compile(
    rf"^\s*[-*]\s+(?:\*\*|\[)?(?:{_SUPP_PFX}\s+Table\s*[sS]?|Table\s*[sS]|(?P<stab>[sS]))(?P<num>\d+)(?(stab)\s+Table\b|(?!\.\d)\b)",
    re.IGNORECASE,
)
_SUPP_TABLE_GFM_ROW_RE = re.compile(
    rf"^\s*\|\s*(?:\*\*|\[)?(?:{_SUPP_PFX}\s+Table\s*[sS]?|Table\s*[sS]|(?P<stab>[sS]))(?P<num>\d+)(?(stab)\s+Table|)(?:\*\*|\]\([^)]*\))?\s*\|",
    re.IGNORECASE,
)
_EXT_ARTIFACT_FILE_RE = re.compile(
    r"(?<![A-Za-z0-9_./-])([A-Za-z0-9_./-]+\.(?:xlsx|xls|csv|tsv|py|ipynb))(?![A-Za-z0-9_])",
    re.IGNORECASE,
)


_DISPLAY_TERM_RE = re.compile(r"[sS]?\d+(?:\s*[–-]\s*[sS]?\d+)?")


def _mapped_display_term(term: str, targets: list[int]) -> tuple[str, int]:
    """Preserve spelling and soft breaks for intact terms. Split only within a term."""
    if len(targets) == 1 or all(b == a + 1 for a, b in zip(targets, targets[1:])):
        endpoints = iter((targets[0], targets[-1]))
        return re.sub(r"\d+", lambda _m: str(next(endpoints)), term), 1

    # A formerly contiguous range can now be an explicit list. Keep the
    # source sequence, including any displacements inside a larger run.
    prefix = re.search("[sS]", term)
    s = prefix.group() if prefix else ""
    dash = "-" if "-" in term else "–"
    tokens = []
    i = 0
    while i < len(targets):
        j = i
        while j + 1 < len(targets) and targets[j + 1] == targets[j] + 1:
            j += 1
        token = f"{s}{targets[i]}"
        if i < j:
            token += f"{dash}{s}{targets[j]}"
        tokens.append(token)
        i = j + 1
    conj = ", and " if len(tokens) > 2 else " and "
    return ", ".join(tokens[:-1]) + conj + tokens[-1], len(tokens)


def _remap_display_match(
    match: re.Match[str], text: str, mapping: dict[int, int], patterns: list[str]
) -> str:
    """Map each source term independently, then reparse under the reader's grammar."""
    spec = match.group(1)
    terms = list(_DISPLAY_TERM_RE.finditer(spec))
    pfx, sfx = text[match.start():match.start(1)], text[match.end(1):match.end()]
    if not terms:
        raise ValueError(f"Unsupported display list {spec!r}.")
    replacements = []
    expected = []
    split = False
    for term in terms:
        issues: list[str] = []
        nums = _expand_num_list(term.group(), issues)
        if issues or not nums or any(panel or int(n) not in mapping for n, panel in nums):
            raise ValueError(f"Unmapped display or invalid range in {match.group()!r}.")
        targets = [mapping[int(n)] for n, _ in nums]
        # Even a solitary range can carry later ordered attribution.
        # Always keep its original sequence, including displaced items.
        value, count = _mapped_display_term(term.group(), targets)
        replacements.append(value)
        split |= count > 1
        expected.append(targets)

    def verify(new: str, groups: list[list[int]]) -> str:
        for pattern in patterns:
            check = re.fullmatch(pattern, new, re.I)
            if check:
                ids = [[int(n) for n, _ in _expand_num_list(item.group())]
                       for item in _DISPLAY_TERM_RE.finditer(check.group(1))]
                if ids == groups or (len(groups) == 1 and [n for group in ids for n in group] == groups[0]):
                    return new
        raise ValueError(f"Cannot preserve the targets of {match.group()!r} as {new!r}.")

    if split and len(terms) > 1:
        # Flattening one group into the list makes ordered attribution
        # ambiguous. In PLOS suffix lists, repeat the noun per group.
        if pfx or not re.fullmatch(r"\s+(?:Tables|Texts)", sfx, re.I):
            raise ValueError(f"Cannot preserve the grouping of {match.group()!r}. Spell out each reference.")
        for i, ids in enumerate(expected):
            noun = sfx if len(ids) > 1 else sfx[:-1]
            replacements[i] = verify(replacements[i] + noun, [ids])
        sfx = ""
    if split and len(terms) == 1:
        pfx = re.sub(r"\b(Table|Note)(\s+[sS]?)$", r"\1s\2", pfx, flags=re.IGNORECASE)
        sfx = re.sub(r"^(\s+)(Table|Text)\b", r"\1\2s", sfx, flags=re.IGNORECASE)
    pieces = iter(replacements)
    new_spec = _DISPLAY_TERM_RE.sub(lambda _m: next(pieces), spec)
    result = pfx + new_spec + sfx
    return result if split and len(terms) > 1 else verify(result, expected)


def _check_dotted_range(spec: str, mapping: dict[int, int]) -> None:
    for m in re.finditer(rf"({_DOTTED_SUB_ATOM})\s*[–-]\s*({_DOTTED_SUB_ATOM})", spec):
        a, b = [tuple(map(int, x.lstrip("sS").split("."))) for x in m.groups()]
        if a > b or (a[0] != b[0] and any(k != v and (a[0] <= k <= b[0] or a[0] <= v <= b[0])
                                        for k, v in mapping.items())):
            raise ValueError(f"Ambiguous cross-note or reversed range {m.group()!r}. Spell out each reference.")


def _subsection_targets(spec: str, children: dict[int, set[str]]) -> set[str]:
    """Include actual intermediate headings in a same-parent subsection range."""
    ids = {atom.group().lstrip("sS") for atom in re.finditer(_DOTTED_SUB_ATOM, spec)}
    for pair in re.finditer(rf"({_DOTTED_SUB_ATOM})\s*[–-]\s*({_DOTTED_SUB_ATOM})", spec):
        a, b = [v.lstrip("sS").rsplit(".", 1) for v in pair.groups()]
        if a[0] != b[0]:
            continue
        for child in children.get(int(a[0].split(".", 1)[0]), set()):
            parent, n = child.rsplit(".", 1)
            if parent == a[0] and int(a[1]) < int(n) < int(b[1]):
                ids.add(child)
    return ids


def _check_display_tail(text: str, end: int, matched: str) -> None:
    # An unparsed panel, slash list, or truncated continuation would leave
    # stale numbers. Do not silently rewrite the initial matching substring.
    source_tail = text[end:]
    if re.match(
        r"[*_]*\]?(?:\x00MSK\d+\x00)?\s*(?:,\s*(?:and\s+)?|(?:and|or|&)\s+)"
        r"\[[sS]?\d+(?:\.\d+)*\]\x00MSK\d+\x00", source_tail, re.I,
    ):
        raise ValueError(f"Unqualified linked number after {matched!r}. Include the display label in each link.")
    tail = re.sub(r"(?:[*_~]+|\x00MSK\d+\x00)", "", source_tail)
    if re.match(r"\s*,\s*ref(?:erence)?s?\.?\s*\[\d", tail, re.I):
        raise ValueError(f"Ambiguous source of {matched!r}. Use 'of ref.' for another paper's display.")
    if re.search(r"\b(?:Tables|Notes|Sections)\b|§§", matched, re.I):
        # Never leave half of a comma list stale. A decimal after a
        # subsection is a separate measurement, not an integer continuation.
        if re.match(r"\s*,\s*S?\d+(?!\d|\.\d|,\d{3}|:\d|%)", tail, re.I):
            raise ValueError(f"Ambiguous list after {matched!r}. Spell out each reference.")
        # After a complete range, comma-separated bare numbers can be
        # independent measurements even when "and" made the list parse.
        if (re.search(r"[–-]\s*S?\d+\s*,\s*\d+(?![\d.])(?=\s*(?:,|and\b|&))", matched, re.I)
                and re.match(r"\s+\w", tail)
                and not re.match(_DISPLAY_VERB, tail, re.I)):
            raise ValueError(f"Ambiguous bare numbers after a range in {matched!r}. Repeat the display label.")
        # The list parser may have accepted an entire following measurement
        # ("Tables 1–2, 1 and 2 mg"). Refuse the edit instead of changing it.
        if (re.search(r"(?<![S\d])\d+$", matched, re.I) and re.search(r",|&|\band\b", matched, re.I)
                and (_MEASUREMENT_TAIL_RE.match(tail) or re.match(
                    r"\s+(?:(?:independent|different|additional|more|other|new)\s+)?"
                    r"(?:patients?|cohorts?|samples?|groups?|cells?|cases?|subjects?|participants?|"
                    r"isolates?|genomes?|sequences?|replicates?|trials?|specimens?|controls?)\b", tail, re.I,
                ))):
            raise ValueError(f"Possible measurement at the end of {matched!r}. Separate quantities from display lists.")
    if re.match(
        r"(?:[a-z]|\.\d|\s*,\s*[sS]?\d+(?:[a-z]\b|(?=[,;–—-]|\.(?!\d)|\s+and\b|$))"
        r"|\s*,?\s*(?:/|[–—-]|&|\b(?:to|or|and|through|versus|vs)\b\.?)\s*[sS]?\d)",
        tail, re.I,
    ):
        raise ValueError(f"Unsupported display continuation after {matched!r}. Spell out each reference.")


# ATX and Setext titles, including identifier-only and whole-title bold.
# An unqualified decimal is a candidate, not proof of section numbering.
_NOTE_CHILD_RE = re.compile(
    r"^(?:#{1,6}\s+)?[*_]{0,3}"
    rf"(?P<label>Section\s+|§\s*|{_SUPP_PFX}\s+Note\s*|Note\s*(?=S))?"
    r"[*_]{0,3}(?P<marked>S?)(?P<id>(?P<root>[1-9]\d*)(?:\.\d+)+)(?![^\W_]|\.\d)",
    re.I,
)
_MEASUREMENT_TAIL_RE = re.compile(
    r"^[\s*_`$]*(?:[%‰°±×/<>≤≥=~]|[-–−]\s*\d|-(?:fold|log|[a-z])"
    r"|(?:[fpnuµμmcdkMG]?(?:g|l|m|s|mol|Hz|J|W|Pa|V|A|Gy)|IU|bp|ppm|ppb"
    r"|percent|fold|times|hours?|minutes?|days?|years?|weeks?|months?|grams?|litres?"
    r"|h|kb|kcal|kDa|Å|copies|million|miles?|RMSD)\b"
    r"|[a-zµμ]+\s*/\s*[a-zµμ])", re.I,
)


def _note_child(title: str, owner: int) -> re.Match[str] | None:
    m = _NOTE_CHILD_RE.match(title)
    if not m or int(m.group("root")) != owner:
        return None
    if not m.group("label") and not m.group("marked") and _MEASUREMENT_TAIL_RE.match(title[m.end():]):
        return None
    return m


def _heading_identities(scanned: list[MdLine], family: str, mapping: dict[int, int]) -> list[tuple[int, str]]:
    """Read back headings before any movement, preserving nesting and multiplicity."""
    pattern = _SUPP_NOTE_HEADING_RE if family == "supp_note" else _SUPP_TABLE_DEF_HEADING_RE
    identities = []
    blocks, _, _, _, _ = _find_heading_blocks(scanned, pattern)
    for blk in blocks:
        owner = blk["num"]
        root = str(mapping.get(owner, owner))
        identities.append((blk["level"], root))
        if family == "supp_note":
            for j in range(blk["start_idx"] + 1, blk["end_idx"]):
                ln = scanned[j]
                if ln.is_opaque or ln.in_refs or ln.heading_level <= blk["level"]:
                    continue
                m = _note_child(ln.heading_text, owner)
                if m:
                    identities.append((ln.heading_level, root + m.group("id")[len(str(owner)):]))
    return identities


def _find_heading_blocks(
    scanned: list[MdLine], heading_re: re.Pattern[str], *, collect_subsecs: bool = False
) -> tuple[list[dict[str, Any]], list[tuple[int, int]], dict[int, set[str]], list[tuple[int, str]], bool]:
    """Locate heading-delimited blocks, duplicate IDs, child subsections, contiguity breaks, and mixed-level flag."""
    blocks: list[dict[str, Any]] = []
    seen_ids: dict[int, int] = {}
    dups: list[tuple[int, int]] = []
    subsecs: dict[int, set[str]] = collections.defaultdict(set)

    for idx, ln in enumerate(scanned):
        if ln.is_opaque or ln.in_refs or ln.heading_level <= 0:
            continue
        s = "#" * ln.heading_level + " " + ln.heading_text.removeprefix("**")
        m = heading_re.match(s)
        if m:
            lvl = ln.heading_level
            num = int(m.group("num"))
            if num in seen_ids:
                dups.append((num, ln.lineno))
            else:
                seen_ids[num] = ln.lineno
            blocks.append({"num": num, "level": lvl, "start_idx": idx, "start_line": ln.lineno, "end_idx": len(scanned)})

    block_start_set = {b["start_idx"] for b in blocks}
    for blk in blocks:
        lvl = blk["level"]
        end_idx = len(scanned)
        for j in range(blk["start_idx"] + 1, len(scanned)):
            ln = scanned[j]
            if ln.is_opaque:
                continue
            if j in block_start_set or (0 < ln.heading_level <= lvl):
                end_idx = j
                break
        blk["end_idx"] = end_idx
        if collect_subsecs and lvl < 6:
            for j in range(blk["start_idx"] + 1, end_idx):
                ln = scanned[j]
                if ln.is_opaque or ln.in_refs or ln.heading_level <= lvl:
                    continue
                ms = _note_child(ln.heading_text, blk["num"])
                if ms:
                    subsecs[blk["num"]].add(ms.group("id"))

    mixed_levels = len({b["level"] for b in blocks}) > 1
    non_contig: list[tuple[int, str]] = []
    if len(blocks) >= 2 and not mixed_levels:
        dom_lvl = blocks[0]["level"]
        for j in range(blocks[0]["start_idx"] + 1, blocks[-1]["start_idx"]):
            ln = scanned[j]
            if ln.is_opaque:
                continue
            if 0 < ln.heading_level <= dom_lvl and j not in block_start_set:
                non_contig.append((ln.lineno, ln.clean_text.strip()))
    return blocks, dups, subsecs, non_contig, mixed_levels


def _unclosed_placeholder_errors(phs: list[dict[str, Any]]) -> list[str]:
    return [
        f"{ph['file']} line {ph['start_line']}: Unclosed FIGURE-PLACEHOLDER block for '{ph['label']}'."
        for ph in phs
        if ph.get("unclosed")
    ]


def _plan_display_family_renumber(
    family: str,
    draft_path: Path,
    supp_paths: list[Path],
    buffers: dict[Path, str],
    *,
    no_reorder: bool,
) -> dict[str, Any]:
    """Compute first-appearance bijection for supp_note / supp_table and validate strict fail-closed preconditions."""
    label = DISPLAY_LABELS[family]
    all_paths = [draft_path] + list(supp_paths)
    scans: dict[Path, list[MdLine]] = {}
    ph_maps: dict[Path, tuple[list[dict[str, Any]], set[int], set[int]]] = {}
    all_phs: list[dict[str, Any]] = []
    for p in all_paths:
        sc, unc_f, unc_m = scan_markdown(buffers[p])
        unc_errs = check_unclosed_blocks(sc, unc_f, unc_m, p.name)
        if unc_errs:
            return {"status": "error", "mapping": {}, "errors": unc_errs}
        phs, ph_l, leg_l = extract_figure_placeholders(sc, p.name)
        unc_ph_errs = _unclosed_placeholder_errors(phs)
        if unc_ph_errs:
            return {"status": "error", "mapping": {}, "errors": unc_ph_errs}
        scans[p] = sc
        ph_maps[p] = (phs, ph_l, leg_l)
        all_phs.extend(phs)

    errors: list[str] = []
    d_cited, _, d_order = _collect_cited_anchors(scans[draft_path], ph_maps[draft_path][1], ph_maps[draft_path][2], errors)
    obs_order = d_order[family]
    locations: dict[tuple[str, str, str], list[str]] = {}
    defined, _ = _collect_defined_anchors(
        [scans[p] for p in all_paths], all_phs, locations=locations, filenames=list(map(str, all_paths))
    )
    by_id: dict[int, list[str]] = collections.defaultdict(list)
    owners: dict[int, Path] = {}
    for (bucket, n, kind), places in locations.items():
        if bucket == family:
            by_id[int(n)].extend(places)
            if kind == "heading":
                owners[int(n)] = Path(places[0].rsplit(":", 1)[0])
    for n, places in by_id.items():
        if len(places) > 1:
            errors.append(f"Duplicate {label} {n} definition in {', '.join(places)}.")
    def_ints = sorted(int(x) for x in defined[family] if x.isdigit())

    full = list(obs_order) + [n for n in def_ints if n not in obs_order]
    mapping = {old: new for new, old in enumerate(full, start=1)}
    needs_reorder = False
    identity = all(k == v for k, v in mapping.items())
    if identity and obs_order:
        if not no_reorder:
            for p in all_paths:
                _, did_reord = _reorder_family_blocks_in_text(buffers[p], family)
                if did_reord:
                    needs_reorder = True
                    break

    all_cited_ints: set[int] = {int(x) for x in d_cited[family] if x.isdigit()}
    for sp in supp_paths:
        sc_cited, _, _ = _collect_cited_anchors(scans[sp], ph_maps[sp][1], ph_maps[sp][2], errors)
        all_cited_ints.update(int(x) for x in sc_cited[family] if x.isdigit())

    if not def_ints and all_cited_ints:
        errors.append(
            f"Cannot safely renumber {label}s (observed order {obs_order}): no defined anchors found "
            "(pass --supp if defined in a Supplement file)."
        )
    else:
        missing_defs = sorted(all_cited_ints - set(def_ints))
        if missing_defs:
            errors.append(f"Cannot safely renumber {label}s: cited ID(s) {missing_defs} lack defined anchors.")

    safe_section_map: dict[str, str] = {}
    if family == "supp_note":
        all_subsecs: dict[int, set[str]] = collections.defaultdict(set)
        bare_children: dict[tuple[Path, str], MdLine] = {}
        quantities: set[str] = set()
        cited_children: set[str] = set()
        note_line_sets: dict[Path, set[int]] = {}
        for p in all_paths:
            blocks, _, subsecs, non_contig, mixed_lvl = _find_heading_blocks(
                scans[p], _SUPP_NOTE_HEADING_RE, collect_subsecs=True
            )
            owned_lines: set[int] = set()
            for blk in blocks:
                for j in range(blk["start_idx"], blk["end_idx"]):
                    owned_lines.add(j)
                    ln = scans[p][j]
                    if (not obs_order or ln.is_opaque or ln.in_refs or ln.heading_level <= blk["level"]
                            or mapping.get(blk["num"], blk["num"]) == blk["num"]):
                        continue
                    child = _note_child(ln.heading_text, blk["num"])
                    if not child:
                        possible = _NOTE_CHILD_RE.match(ln.heading_text)
                        if possible and int(possible.group("root")) == blk["num"]:
                            quantities.add(possible.group("id"))
                        continue
                    if not child.group("label") and not child.group("marked"):
                        bare_children[p, child.group("id")] = ln
            note_line_sets[p] = owned_lines
            for k, vals in subsecs.items():
                all_subsecs[k].update(vals)
            if obs_order and not no_reorder and mixed_lvl:
                errors.append(
                    f"{p.name}: Mixed heading levels across {label} definitions; "
                    "normalize heading levels or pass --no-reorder-sections."
                )
            if obs_order and not no_reorder and non_contig:
                nc_ln, nc_hdr = non_contig[0]
                errors.append(
                    f"{p.name} line {nc_ln}: Non-contiguous {label} blocks interrupted by '{nc_hdr}'; "
                    "pass --no-reorder-sections or move sections manually."
                )

        # Collect non-Note numbered section roots across draft AND non-Note parts of Supplements
        non_note_numbered_roots: set[int] = set()
        for p in all_paths:
            owned = note_line_sets.get(p, set())
            for idx, ln in enumerate(scans[p]):
                if idx in owned or ln.is_opaque or ln.in_refs:
                    continue
                if ln.heading_level > 0:
                    m_dh = re.match(r"^(?:\*\*|__)?(?:Section\s+|§\s*)?S?(\d+)(?:\.\d+)*\b", ln.heading_text, re.I)
                    if m_dh:
                        non_note_numbered_roots.add(int(m_dh.group(1)))

        # Check bare `Section N.M` (including plural/range lists) for subsection ambiguity, respecting external-paper exclusions
        for p in all_paths:
            lrefs = _display_link_refs(scans[p])
            for block in _prose_blocks(scans[p]):
                ln = block[0]
                if ln.is_opaque or ln.in_refs:
                    continue
                if _PANDOC_DIV_RE.match(ln.clean_text.strip()):
                    continue
                masked, saved = _masked_block(block, lrefs, display_family=family)
                for ref in _SUPP_NOTE_SUBSEC_RE.finditer(masked):
                    if _external_display(
                        _strip_comment_masks(masked[:ref.start()], saved, starts_in_comment=ln.starts_in_comment),
                        _strip_comment_masks(masked[ref.end():], saved), saved,
                    ):
                        continue
                    cited_children.update(_subsection_targets(ref.group(2) or ref.group(4), all_subsecs))
                for m_sec in _BARE_SECTION_SUBSEC_RE.finditer(masked):
                    st, en = m_sec.start(), m_sec.end()
                    if _external_display(
                        _strip_comment_masks(masked[:st], saved, starts_in_comment=ln.starts_in_comment),
                        _strip_comment_masks(masked[en:], saved), saved,
                    ):
                        continue
                    sec_pfx = m_sec.group(1) if m_sec.group(1) is not None else m_sec.group(3)
                    sec_spec = m_sec.group(2) if m_sec.group(2) is not None else m_sec.group(4)
                    for sec_id in sorted(_subsection_targets(sec_spec, all_subsecs)):
                        root_n = int(sec_id.split(".", 1)[0])
                        if mapping.get(root_n, root_n) != root_n:
                            if sec_id in all_subsecs.get(root_n, set()) and root_n not in non_note_numbered_roots:
                                safe_section_map[sec_id] = f"{mapping[root_n]}.{sec_id.split('.', 1)[1]}"
                            else:
                                ref_lbl = sec_pfx.strip()
                                errors.append(
                                    f"{p.name} line {ln.lineno}: Ambiguous bare '{ref_lbl} {sec_id}' while remapping "
                                    f"{label} {root_n} -> {mapping[root_n]}; qualify as '{label} {sec_id}' or pass --no-supp-notes."
                                )
        # Never infer a section number merely from a matching integer
        # part. Require a callout for this exact ID. An adjacent note's
        # numbering cannot establish that a decimal is a subsection.
        cited_children.update(safe_section_map)
        for sec_id in sorted(cited_children & quantities):
            if sec_id not in all_subsecs.get(int(sec_id.split(".")[0]), set()):
                errors.append(f"Ambiguous {label} {sec_id}: apparent subsection heading is a measurement.")
        for (p, sec_id), ln in bare_children.items():
            if sec_id in cited_children:
                continue
            errors.append(
                f"{p.name} line {ln.lineno}: Ambiguous decimal heading '{sec_id}'. "
                f"Use 'Section {sec_id}' for a subsection, rephrase a measurement or pass --no-supp-notes."
            )
    elif family == "supp_table":
        for p in all_paths:
            _, _, _, t_non_contig, t_mixed_lvl = _find_heading_blocks(
                scans[p], _SUPP_TABLE_DEF_HEADING_RE, collect_subsecs=False
            )
            if obs_order and not no_reorder and t_mixed_lvl:
                errors.append(
                    f"{p.name}: Mixed heading levels across {label} headings; "
                    "normalize heading levels or pass --no-reorder-sections."
                )
            if obs_order and not no_reorder and t_non_contig:
                nc_ln, nc_hdr = t_non_contig[0]
                errors.append(
                    f"{p.name} line {nc_ln}: Non-contiguous {label} heading blocks interrupted by '{nc_hdr}'; "
                    "pass --no-reorder-sections or move sections manually."
                )
    if not errors and not obs_order:
        return {"status": "noop", "mapping": {}, "errors": [], "safe_section_map": {}}
    if not errors and identity and not needs_reorder:
        return {"status": "already_sequential", "mapping": mapping, "errors": [], "safe_section_map": {}, "needs_reorder": False}
    return {
        "status": "error" if errors else "remap",
        "mapping": mapping,
        "obs_count": len(obs_order),
        "errors": errors,
        "safe_section_map": safe_section_map,
        "owners": owners,
        "needs_reorder": needs_reorder,
    }


_INDEX_HEADING = re.compile(
    r"(?:(?:table of )?contents|index|(?:list|index) of (?:supplementary |supplemental |supporting )?"
    r"(?:notes|tables)|(?:supplementary )?(?:notes?|tables?) index):?", re.I,
)


def _standalone_line(ln: MdLine) -> bool:
    # clean_text includes protected fragments such as the *middle* of a
    # multiline code span. A sortable record must occupy one complete line.
    return not (ln.is_opaque or ln.in_refs or ln.in_definition or ln.heading_level
                or ln.protected_spans or ln.display_spans or ln.starts_in_comment
                or ln.ends_in_comment or ln.text != ln.clean_text)


def _previous_nonblank(scanned: list[MdLine], i: int) -> int:
    i -= 1
    while i >= 0 and not scanned[i].text.strip():
        i -= 1
    return i


def _is_table_index(scanned: list[MdLine], i: int, j: int, in_index: bool) -> bool:
    """Identify a complete table-name directory, never a subrun of data rows."""
    from ms_manuscript import _split_gfm_cells

    if i < 2 or not all(_standalone_line(ln) for ln in scanned[i-2:i]):
        return False
    if j < len(scanned) and scanned[j].text.strip() and not scanned[j].heading_level:
        return False
    header = [c.strip().strip("*").lower() for c in _split_gfm_cells(scanned[i-2].text)]
    sep = _split_gfm_cells(scanned[i-1].text)
    if (len(header) < 2 or len(header) != len(sep)
            or not all(re.fullmatch(r":?-+:?", c.strip()) for c in sep)
            or header[0] not in {"table", "supplementary table"}
            or header[1] not in {"name", "title", "description", "caption"}
            or any(c not in {"page", "file", "link"} for c in header[2:])):
        return False
    # The canonical two-column directory also occurs at the end of a
    # supplement without its own heading. Require labelled bold/link entries
    # there. A captioned table, even inside Contents, is never such a directory.
    prev = _previous_nonblank(scanned, i-2)
    if prev >= 0 and not scanned[prev].heading_level:
        prev_line = scanned[prev]
        if (prev_line.is_opaque or prev_line.text.lstrip().startswith(("|", "!", "<", "**", ":::"))
                or prev == i-3):
            return False
    if not in_index and (len(header) != 2 or header[1] not in {"name", "title"}):
        return False
    for ln in scanned[i:j]:
        cells = _split_gfm_cells(ln.text)
        if len(cells) != len(header) or not any(ch.isalpha() for ch in cells[1]):
            return False
        if not in_index and not cells[0].strip().startswith(("**", "[")):
            return False
    return True


def _reorder_contiguous_lines_by_key(text: str, key_re: re.Pattern[str]) -> str:
    """Only explicit flat contents lists and complete name indexes may move."""
    scanned, _, _ = scan_markdown(text)
    out = [ln.raw for ln in scanned]
    in_index = False
    captioned = False
    i = 0
    while i < len(scanned):
        ln = scanned[i]
        if ln.heading_level:
            in_index = bool(_INDEX_HEADING.fullmatch(ln.heading_text.strip("* ")))
            captioned = bool(_SUPP_TABLE_DEF_HEADING_RE.match("# " + ln.heading_text.lstrip("*"))
                             or re.match(r"(?:Extended Data )?Table [0-9]", ln.heading_text, re.I))
        elif not ln.is_opaque and (CAPTION_START_RE.match(ln.clean_text.strip())
                                   or _STANDALONE_BOLD_ANCHOR_RE.match(ln.clean_text.strip())):
            in_index = False
            captioned = True
        if not _standalone_line(ln) or not key_re.match(ln.text):
            i += 1
            continue
        j = i
        items = []
        while j < len(scanned) and _standalone_line(scanned[j]):
            match = key_re.match(scanned[j].text)
            if not match:
                break
            items.append((int(match["num"]), scanned[j].text))
            j += 1
        keys = [key for key, _ in items]
        if keys != sorted(keys) and len(keys) == len(set(keys)):
            if key_re == _SUPP_TABLE_GFM_ROW_RE:
                safe = not captioned and _is_table_index(scanned, i, j, in_index)
            else:
                # A nested item, lazy continuation or comment can belong to
                # the last bullet even after a blank. Do not sort a sublist.
                end = j
                while end < len(scanned) and not scanned[end].text.strip():
                    end += 1
                safe = (in_index and not _preceding_attachment(scanned, i)
                        and all(s.startswith(("-", "*")) for _, s in items)
                        and (end == len(scanned) or scanned[end].heading_level
                             or re.match(r"^[-*+]\s+", scanned[end].text)))
            if safe:
                out[i:j] = [s + _end_breaks(ln.raw) for (_, s), ln in zip(sorted(items), scanned[i:j])]
        i = j
    return "".join(out)


def _end_breaks(text: str) -> str:
    return text[len(text.rstrip("\r\n")):]


def _preceding_attachment(scanned: list[MdLine], start: int) -> bool:
    p = _previous_nonblank(scanned, start)
    if p < 0:
        return False
    line = scanned[p]
    return (line.in_comment or line.ends_in_comment or "![" in line.text
            or line.text.lstrip().startswith(("[^", "<", "{#"))
            or bool(re.search(r"<(?:img|a|div|figure|picture|table|section)\b|<!--", line.text, re.I))
            or bool(_PANDOC_DIV_RE.match(line.text.strip())))


def _reorder_heading_blocks_in_text(text: str, heading_re: re.Pattern[str]) -> str:
    """Physically reorder whole sibling sections only, retaining the original slot separators."""
    scanned, _, _ = scan_markdown(text)
    blocks, dups, _, non_contig, mixed_lvl = _find_heading_blocks(scanned, heading_re, collect_subsecs=False)
    if dups or non_contig or mixed_lvl or len(blocks) < 2:
        return text
    nums = [b["num"] for b in blocks]
    if nums == sorted(nums):
        return text
    for b in blocks:
        ln = scanned[b["start_idx"]]
        if (ln.text[:1].isspace() or ln.is_listing or ln.in_definition
                or _preceding_attachment(scanned, b["start_idx"])):
            return text
    first_start = blocks[0]["start_idx"]
    last_end = blocks[-1]["end_idx"]
    if last_end < len(scanned) and _preceding_attachment(scanned, last_end):
        return text  # do not take a pre-heading image from the following section
    # A wrapper may open before the first heading or close after the last.
    # A bold parent between two subheadings need not interrupt the ATX tree.
    for ln in scanned[first_start:last_end]:
        if not ln.is_opaque and not ln.heading_level:
            s = ln.clean_text.strip()
            if (_PANDOC_DIV_RE.match(s) or re.search(r"</?(?:div|section|figure|details|table)\b", s, re.I)
                    or _SUPP_NOTE_DEF_BOLD_RE.match(s)):
                return text
    raw_lines = [ln.raw for ln in scanned]
    chunks = ["".join(raw_lines[b["start_idx"]:b["end_idx"]]) for b in blocks]
    ordered = [chunk.rstrip("\r\n") for _, chunk in sorted(zip(nums, chunks))]
    raw_lines[first_start:last_end] = [body + _end_breaks(slot) for body, slot in zip(ordered, chunks)]
    return "".join(raw_lines)


def _reorder_bold_caption_blocks_in_text(text: str, bold_def_re: re.Pattern[str]) -> str:
    """Move an optional image, caption, source comments and body as one unit."""
    scanned, _, _ = scan_markdown(text)
    raw_lines = [ln.raw for ln in scanned]
    n = len(scanned)
    blocks: list[dict[str, int]] = []
    i = 0
    while i < n:
        ln = scanned[i]
        match = bold_def_re.match(ln.text) if _standalone_line(ln) else None
        if not match:
            i += 1
            continue
        start = i
        if (i and len(scanned[i-1].inline_images) == 1
                and scanned[i-1].protected_spans == ((0, len(scanned[i-1].text.rstrip())),)
                and not (scanned[i-1].is_opaque or scanned[i-1].in_refs)
                and (i == 1 or not scanned[i-2].text.strip() or scanned[i-2].heading_level)):
            start -= 1
        j = i + 1
        while j < n:
            cl = scanned[j]
            s = cl.clean_text.strip()
            if (not _standalone_line(cl) or not s or s.startswith(("#", "|", "<", "![", "[^"))
                    or _PANDOC_DIV_RE.match(s) or HR_RE.match(s) or CAPTION_START_RE.match(s)
                    or _STANDALONE_BOLD_ANCHOR_RE.match(s)):
                break
            j += 1
        # A source comment is unambiguous only between caption and table.
        # Two blank lines, an exotic wrapper or an unattached comment ends
        # the block. The boundary checks below then leave the run in place.
        k = j
        while k < n:
            if not scanned[k].text.strip():
                k += 1
            if (k >= n or not scanned[k].in_comment or scanned[k].starts_in_comment
                    or not re.fullmatch(r"<!--(?:(?!-->).)*-->", scanned[k].text.strip())):
                break
            k += 1
        while k < n and _standalone_line(scanned[k]) and scanned[k].text.startswith("|"):
            k += 1
            j = k
        blocks.append({"num": int(match["num"]), "start": start, "end": j})
        i = j

    if len(blocks) < 2:
        return text

    runs = [[blocks[0]]]
    for blk in blocks[1:]:
        prev = runs[-1][-1]
        if all(not ln.text.strip() for ln in scanned[prev["end"]:blk["start"]]):
            runs[-1].append(blk)
        else:
            runs.append([blk])

    out = list(raw_lines)
    for run in runs:
        nums = [b["num"] for b in run]
        if len(set(nums)) != len(nums) or nums == sorted(nums):
            continue
        start = run[0]["start"]
        if (_preceding_attachment(scanned, start)
                or any(a["end"] == b["start"] for a, b in zip(run, run[1:]))):
            continue
        # A table above a caption could be its body. A sheet of entries
        # immediately above the first caption is safe only as a full index.
        p = _previous_nonblank(scanned, start)
        if (p >= 0 and scanned[p].heading_level and re.match(
                r"(?:Supplementary |Extended Data )?(?:Fig(?:ure)?\.?|Table)\s*S?\d+",
                scanned[p].heading_text.lstrip("*"), re.I)):
            continue
        if p >= 0 and scanned[p].text.strip().startswith("|"):
            first = p
            while first and _SUPP_TABLE_GFM_ROW_RE.match(scanned[first-1].text):
                first -= 1
            if (not _SUPP_TABLE_GFM_ROW_RE.match(scanned[p].text)
                    or not _is_table_index(scanned, first, p+1, in_index=True)):
                continue
        if start and scanned[start-1].text.strip() and not scanned[start-1].heading_level:
            continue
        probe = run[-1]["end"]
        while probe < n and not scanned[probe].text.strip():
            probe += 1
        if probe < n:
            pl = scanned[probe]
            if pl.is_opaque or not (pl.heading_level or HR_RE.match(pl.text)):
                continue
            if pl.heading_level > 2 or re.match(r"(?:Section\s+)?S?\d+\.\d", pl.heading_text, re.I):
                continue  # possible child of the final item
        for slot, block in zip(run, sorted(run, key=lambda b: b["num"])):
            body = "".join(raw_lines[block["start"]:block["end"]])
            # Replace by line, not slice, so indices of later slots stay valid.
            out[slot["start"]] = body.rstrip("\r\n") + _end_breaks(raw_lines[slot["end"]-1])
            for i in range(slot["start"] + 1, slot["end"]):
                out[i] = ""
    return "".join(out)


def _display_ownership(text: str) -> dict[tuple[str, ...], list[tuple[Any, ...]]]:
    """Independently read back ordered content by heading ancestry and caption.

    Work on physical text *after* identifier rewrites. The reordering parser's
    block ends are deliberately not reused. Even a protected line or a source
    comment must retain the same owner. Index permutations are a separate step.
    """
    lines = scan_markdown(text)[0]
    contents: dict[tuple[str, ...], list[tuple[Any, ...]]] = collections.defaultdict(list)
    headings: list[tuple[int, str]] = []
    caption = ""
    boundary = 0
    for i, ln in enumerate(lines):
        if not ln.text.strip():
            continue
        # A move across a wrapper edge can change an item's ancestry even
        # when neither its heading nor any line of its body has changed.
        if (_PANDOC_DIV_RE.match(ln.text.strip())
                or re.match(r"\s*</?(?:div|section|figure|details|table)\b", ln.text, re.I)
                or "FIGURE-PLACEHOLDER" in ln.text):
            boundary += 1
        if ln.heading_level:
            while headings and headings[-1][0] >= ln.heading_level:
                headings.pop()
            headings.append((ln.heading_level, ln.text))
            caption = ""
        elif not ln.is_opaque:
            s = ln.prose_text.strip()
            if HR_RE.match(s):
                caption = ""
            if CAPTION_START_RE.match(s) or _STANDALONE_BOLD_ANCHOR_RE.match(s):
                caption = ln.text
            if ln.text.startswith("![") and i+1 < len(lines):
                nxt = lines[i+1].text
                if CAPTION_START_RE.match(nxt) or _STANDALONE_BOLD_ANCHOR_RE.match(nxt):
                    caption = nxt
        owner = tuple(title for _, title in headings) + (caption,)
        contents[owner].append((boundary, ln.text, ln.heading_level, ln.in_refs, ln.in_definition,
                                ln.in_fence, ln.in_math, ln.in_comment, ln.is_listing,
                                ln.protected_spans, ln.display_spans, ln.inline_images))
    return contents


def _reorder_family_blocks_in_text(text: str, family: str) -> tuple[str, bool]:
    """Reorder supported siblings. Preserve physical order on uncertain ownership."""
    if family not in ("supp_note", "supp_table"):
        return text, False
    note = family == "supp_note"
    heading = _SUPP_NOTE_HEADING_RE if note else _SUPP_TABLE_DEF_HEADING_RE
    bold = _SUPP_NOTE_DEF_BOLD_RE if note else _SUPP_TABLE_DEF_BOLD_RE
    result = _reorder_heading_blocks_in_text(text, heading)
    result = _reorder_bold_caption_blocks_in_text(result, bold)
    if result != text and _display_ownership(result) != _display_ownership(text):
        result = text
    if not note:
        result = _reorder_contiguous_lines_by_key(result, _SUPP_TABLE_GFM_ROW_RE)
    result = _reorder_contiguous_lines_by_key(result, _SUPP_NOTE_TOC_BULLET_RE if note else _SUPP_TABLE_TOC_BULLET_RE)
    return result, result != text


def _rewrite_display_family_in_text(
    text: str,
    family: str,
    mapping: dict[int, int],
    *,
    safe_section_map: dict[str, str] | None = None,
    reorder_sections: bool = True,
) -> tuple[str, bool]:
    """Single-pass bijection rewrite of Supplementary Note / Table labels & cross-refs + optional block reordering.

    Returns (rewritten_text, actually_reordered).
    """
    scanned, _, _ = scan_markdown(text)
    link_refs = _display_link_refs(scanned, strict=True)
    fam_patterns = [pat for pat, bucket in CITE_DISPLAY_PATTERNS if bucket == family]

    note_owner_by_idx: dict[int, tuple[int, int]] = {}
    if family == "supp_note":
        blocks, _, _, _, _ = _find_heading_blocks(scanned, _SUPP_NOTE_HEADING_RE, collect_subsecs=False)
        for blk in blocks:
            for j in range(blk["start_idx"] + 1, blk["end_idx"]):
                note_owner_by_idx[j] = (blk["num"], blk["level"])

    out_lines: list[str] = []
    for block in _prose_blocks(scanned):
        ln = block[0]
        idx = ln.lineno - 1
        if (ln.is_opaque or ln.in_refs or _PANDOC_DIV_RE.match(ln.clean_text.strip())
                or re.match(r"^\s*\[(?!\^)[^\]]+\]:", ln.clean_text)):
            out_lines.extend(line.raw for line in block)
            continue
        ending = block[-1].raw[len(block[-1].text):]
        masked, saved = _masked_block(block, link_refs, display_family=family, mapping=mapping)

        repls: list[tuple[int, int, str]] = []
        excluded: list[tuple[int, int]] = []

        def _overlaps(st: int, en: int) -> bool:
            return any(not (en <= hs or st >= he) for hs, he, _ in repls) or any(
                not (en <= es or st >= ee) for es, ee in excluded
            )

        def _is_ext_xref(st: int, en: int) -> bool:
            pfx_c = _strip_comment_masks(masked[:st], saved, starts_in_comment=ln.starts_in_comment)
            sfx_c = _strip_comment_masks(masked[en:], saved, starts_in_comment=ln.starts_in_comment)
            return _external_display(pfx_c, sfx_c, saved)

        # 0. Explicit definition headers/captions (tolerates leading spaces/HTML comments and `Note2` spacing)
        lead_off = _leading_ws_comment_end(masked, saved, starts_in_comment=ln.starts_in_comment)
        trimmed = masked[lead_off:]
        heading_re = _SUPP_NOTE_HEADING_RE if family == "supp_note" else _SUPP_TABLE_DEF_HEADING_RE
        bold_re = _SUPP_NOTE_DEF_BOLD_RE if family == "supp_note" else _SUPP_TABLE_DEF_BOLD_RE
        offset = lead_off
        if ln.heading_level:
            # Mirror declaration discovery for Setext and bold ATX titles.
            opening = re.match(r"^(?:#{1,6}\s+)?(?:\*\*)?", trimmed).end()
            m_def = heading_re.match("# " + trimmed[opening:])
            offset += opening - 2
        else:
            m_def = bold_re.match(trimmed)
        if m_def:
            old_d = int(m_def.group("num"))
            if old_d in mapping:
                nst, nen = offset + m_def.start("num"), offset + m_def.end("num")
                repls.append((nst, nen, str(mapping[old_d])))

        # 1. Change only the root digits, retaining S, emphasis and nesting.
        if family == "supp_note" and idx in note_owner_by_idx and ln.heading_level > note_owner_by_idx[idx][1]:
            owner_n, _ = note_owner_by_idx[idx]
            m_ch = _note_child(trimmed, owner_n)
            # Markup around a unit (for example inline code) may be
            # opaque in the masked copy. Require the visible title too.
            if _note_child(ln.heading_text, owner_n) is None:
                m_ch = None
            if m_ch and owner_n in mapping:
                cst, cen = lead_off + m_ch.start("root"), lead_off + m_ch.end("root")
                if not _overlaps(cst, cen):
                    repls.append((cst, cen, str(mapping[owner_n])))

        # 2. Explicit `Supplementary Note(s) 7.2` / `Notes S2.1 and S3.1` / `2.1–2.3` subsection references
        if family == "supp_note":
            for m_sub in _SUPP_NOTE_SUBSEC_RE.finditer(masked):
                st, en = m_sub.start(), m_sub.end()
                if _overlaps(st, en):
                    continue
                if _is_ext_xref(st, en):
                    excluded.append((st, en))
                    continue

                def _sub_atom_repl(ma: re.Match[str]) -> str:
                    raw_atom = ma.group(0)
                    s_lead = raw_atom[0] if raw_atom and raw_atom[0] in "sS" else ""
                    core = raw_atom[1:] if s_lead else raw_atom
                    root_s, tail_s = core.split(".", 1)
                    rn = int(root_s)
                    return f"{s_lead}{mapping[rn]}.{tail_s}" if rn in mapping else raw_atom

                sub_pfx = m_sub.group(1) if m_sub.group(1) is not None else m_sub.group(3)
                sub_spec = m_sub.group(2) if m_sub.group(2) is not None else m_sub.group(4)
                _check_dotted_range(sub_spec, mapping)
                _check_display_tail(masked, en, m_sub.group())
                new_list = re.sub(_DOTTED_SUB_ATOM, _sub_atom_repl, sub_spec)
                repls.append((st, en, f"{sub_pfx}{new_list}"))

        # 3. Standard plural & singular Supplementary Note / Table patterns (single-pass non-overlapping)
        for pat in fam_patterns:
            for m in re.finditer(pat, masked, re.IGNORECASE):
                st, en = m.start(), m.end()
                if _overlaps(st, en):
                    continue
                if _is_ext_xref(st, en):
                    excluded.append((st, en))
                    continue
                if en == m.end(1):
                    _check_display_tail(masked, en, m.group())
                repls.append((st, en, _remap_display_match(m, masked, mapping, fam_patterns)))

        # 4. Safe unambiguous bare `Section(s) 7.2` / `§7.2` references (including heading text)
        if family == "supp_note" and safe_section_map:
            for m_sec in _BARE_SECTION_SUBSEC_RE.finditer(masked):
                st, en = m_sec.start(), m_sec.end()
                if _overlaps(st, en):
                    continue
                if _is_ext_xref(st, en):
                    excluded.append((st, en))
                    continue

                def _sec_atom_repl(ma: re.Match[str]) -> str:
                    raw_atom = ma.group(0)
                    s_lead = raw_atom[0] if raw_atom and raw_atom[0] in "sS" else ""
                    core = raw_atom[1:] if s_lead else raw_atom
                    return f"{s_lead}{safe_section_map[core]}" if core in safe_section_map else raw_atom

                sec_pfx = m_sec.group(1) if m_sec.group(1) is not None else m_sec.group(3)
                sec_spec = m_sec.group(2) if m_sec.group(2) is not None else m_sec.group(4)
                _check_dotted_range(sec_spec, mapping)
                _check_display_tail(masked, en, m_sec.group())
                new_list = re.sub(_DOTTED_SUB_ATOM, _sec_atom_repl, sec_spec)
                if new_list != sec_spec:
                    repls.append((st, en, f"{sec_pfx}{new_list}"))

        # A marker or link splitting the label and number can hide a
        # display from the normal grammar. Detect those additional targets
        # without attempting to reformat the Markdown.
        if any(ch in masked for ch in "*_["):
            loose = re.sub(r"[*_\[\]]", " ", masked)
            for pattern in fam_patterns:
                for m in re.finditer(pattern, loose, re.I):
                    if _overlaps(*m.span()) or _is_ext_xref(*m.span()):
                        continue
                    if any(mapping.get(int(n), int(n)) != int(n) for n, _ in _expand_num_list(m[1])):
                        raise ValueError(f"Markup splits the display label {m.group()!r}. Enclose the complete reference.")

        if repls:
            repls.sort(key=lambda t: t[0])
            chunks: list[str] = []
            cur = 0
            for st, en, rep in repls:
                chunks.append(masked[cur:st])
                chunks.append(rep)
                cur = en
            chunks.append(masked[cur:])
            rewritten = "".join(chunks)
            out_lines.append(unmask_spans(rewritten, saved) + ending)
        else:
            out_lines.append(unmask_spans(masked, saved) + ending)

    before_reorder = "".join(out_lines)
    if before_reorder != text:
        after_scan, _, _ = scan_markdown(before_reorder)
        if _heading_identities(scanned, family, mapping) != _heading_identities(after_scan, family, {}):
            raise ValueError(f"Unverified {DISPLAY_LABELS[family]} heading or nested identifier. Check formatting.")
    if not reorder_sections:
        return before_reorder, False
    return _reorder_family_blocks_in_text(before_reorder, family)


def _scan_external_artifact_refs(
    draft_path: Path,
    supp_paths: list[Path],
    buffers: dict[Path, str],
    changed_tables: dict[int, int],
    changed_notes: dict[int, int],
    changed_cites: dict[int, int] | None = None,
) -> list[str]:
    """Identify external workbooks, companion docs, and scripts that may need manual sync after renumbering."""
    if not changed_tables and not changed_notes and not changed_cites:
        return []
    found_files: set[str] = set()
    if changed_tables or changed_notes:
        _rel_art_re = re.compile(r"(?:\.xlsx?$|table|supp|verify|build|source[_-]?data)", re.IGNORECASE)
        for p in [draft_path] + list(supp_paths):
            for m in _EXT_ARTIFACT_FILE_RE.finditer(buffers.get(p, "")):
                tok = m.group(1)
                if _rel_art_re.search(Path(tok).name):
                    found_files.add(tok)

        # Non-intrusive sibling scan across draft AND supplement directories
        check_dirs: list[Path] = []
        for base_p in [draft_path] + list(supp_paths):
            if base_p.parent not in check_dirs:
                check_dirs.append(base_p.parent)
            for sub in ("tables", "tables/csv", "source_data", "scripts"):
                for root_d in (base_p.parent, base_p.parent.parent):
                    cand = root_d / sub
                    if cand.is_dir() and cand not in check_dirs:
                        check_dirs.append(cand)
        changed_tbl_ids = set(changed_tables.keys())
        for d in check_dirs:
            try:
                for entry in sorted(d.iterdir()):
                    if not entry.is_file():
                        continue
                    name = entry.name
                    if name.lower().endswith((".xlsx", ".xls")):
                        found_files.add(name)
                    elif changed_tbl_ids:
                        m_tn = re.search(r"(?:^|[_-])(?:Supplementary_)?Table[_-]?S?(\d+)(?:[_.-]|$)", name, re.IGNORECASE)
                        if m_tn and int(m_tn.group(1)) in changed_tbl_ids:
                            found_files.add(name)
            except OSError:
                continue

    warnings: list[str] = []
    if changed_cites:
        warnings.append(
            f"EXTERNAL_SYNC_REQUIRED: Citation numbers would change ({len(changed_cites)} entries: {_format_int_remap(changed_cites)}). "
            "If applied, verify companion files (Reporting Summary, Cover Letter, DEFERRED_BACKLOG.md) for explicit ref. N / Ref. [N] pointers."
        )
    if changed_tables:
        pairs = ", ".join(f"{k}->{v}" for k, v in sorted(changed_tables.items()))
        artifacts = sorted(found_files)[:8]
        art_note = f" Detected external artifacts: {artifacts}." if artifacts else ""
        warnings.append(
            f"EXTERNAL_SYNC_REQUIRED: Supplementary Table numbers would change ({pairs}). If applied, verify Excel workbooks, "
            f"numbered CSV/TSV filenames, plotting scripts, and verification harnesses match the proposed numbering.{art_note}"
        )
    if changed_notes:
        pairs = ", ".join(f"{k}->{v}" for k, v in sorted(changed_notes.items()))
        warnings.append(
            f"EXTERNAL_SYNC_REQUIRED: Supplementary Note numbers would change ({pairs}). If applied, verify any external README, "
            "rebuttal notes, or scripts referencing Supplementary Note numbers stay aligned."
        )
    return warnings


def _format_int_remap(changed: dict[int, int]) -> str:
    """Render an integer old->new mapping compactly by collapsing constant-offset consecutive runs."""
    items = sorted(changed.items())
    if not items:
        return ""
    parts: list[str] = []
    run_start_old, run_start_new = items[0]
    prev_old, prev_new = items[0]
    for old, new in items[1:]:
        if old == prev_old + 1 and new == prev_new + 1:
            prev_old, prev_new = old, new
        else:
            if run_start_old == prev_old:
                parts.append(f"{run_start_old}->{run_start_new}")
            else:
                parts.append(f"{run_start_old}-{prev_old}->{run_start_new}-{prev_new}")
            run_start_old, run_start_new = old, new
            prev_old, prev_new = old, new
    if run_start_old == prev_old:
        parts.append(f"{run_start_old}->{run_start_new}")
    else:
        parts.append(f"{run_start_old}-{prev_old}->{run_start_new}-{prev_new}")
    return ", ".join(parts)


def _locations(before: dict[Path, str], after: dict[Path, str]) -> dict[str, list[list[int]]]:
    """Original one-based inclusive line ranges to inspect, never replacement text."""
    from difflib import SequenceMatcher
    result = {}
    for path, original in before.items():
        if original == after[path]:
            continue
        lines = original.splitlines(keepends=True)
        other = after[path].splitlines(keepends=True)
        result[str(path)] = [
            [i + 1, j] if i < j else [max(i, 1), max(1, min(i + 1, len(lines)))]
            for tag, i, j, _, _ in SequenceMatcher(None, lines, other).get_opcodes()
            if tag != "equal"
        ]
    return result


def cmd_renumber(args: argparse.Namespace) -> int:
    if not args.dry_run:
        print("ERROR: Automatic renumbering has been removed. Use preflight to check numbering "
              "or renumber --dry-run for a read-only diagnostic. No files were written.",
              file=sys.stderr)
        return 1
    try:
        return _preview(args)
    except ValueError as exc:
        print(f"ERROR: Cannot safely renumber: {exc}", file=sys.stderr)
        return 1


def _preview(args: argparse.Namespace) -> int:
    try:
        draft_path = resolve_path(args.draft, "--draft")
        refs_path = resolve_path(args.refs, "--refs") if args.refs is not None else None
        resolved_supps = [resolve_path(raw_sp, "--supp") for raw_sp in (args.supp or [])]
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    raw_draft = Path(args.draft)
    if not draft_path.is_file():
        print(f"ERROR: Draft file not found: {draft_path}", file=sys.stderr)
        return 1
    raw_targets = [raw_draft] + [Path(p) for p in (args.supp or [])] + ([Path(args.refs)] if args.refs else [])
    try:
        allowed, lock_lines = enforce_manuscript_write_lock(
            target_paths=raw_targets,
            reports_dir=getattr(args, "reports_dir", None),
            global_config=getattr(args, "global_config", None),
            dry_run=True,
        )
    except Exception as exc:
        print(f"ERROR: Write-lock check failed: {exc}", file=sys.stderr)
        return 1
    if not allowed:
        for ll in lock_lines:
            print(ll, file=sys.stderr)
        return 1
    if refs_path is not None and refs_path == draft_path:
        refs_path = None
    supp_paths: list[Path] = []
    seen_supps: set[Path] = set()
    for sp in resolved_supps:
        if sp == draft_path or (refs_path is not None and sp == refs_path):
            continue
        if sp not in seen_supps:
            seen_supps.add(sp)
            supp_paths.append(sp)

    req_cites = bool(getattr(args, "citations", False))
    req_notes = bool(getattr(args, "supp_notes", False))
    req_tables = bool(getattr(args, "supp_tables", False))
    any_explicit = req_cites or req_notes or req_tables
    if any_explicit:
        do_cites = req_cites and not bool(getattr(args, "no_citations", False))
        do_notes = req_notes and not bool(getattr(args, "no_supp_notes", False))
        do_tables = req_tables and not bool(getattr(args, "no_supp_tables", False))
    else:
        do_cites = not bool(getattr(args, "no_citations", False))
        do_notes = not bool(getattr(args, "no_supp_notes", False))
        do_tables = not bool(getattr(args, "no_supp_tables", False))
    no_reorder = bool(getattr(args, "no_reorder_sections", False))

    buffers: dict[Path, str] = {}
    for path in [draft_path, *supp_paths] + ([refs_path] if refs_path is not None else []):
        if not path.is_file():
            kind = "References" if path == refs_path else ("Draft" if path == draft_path else "Supplement")
            print(f"ERROR: {kind} file not found: {path}", file=sys.stderr)
            return 1
        buffers[path] = path.read_text(encoding="utf-8-sig")
    original_buffers = dict(buffers)

    # Display moves change the first appearance of citations. Finalize them first.
    notes_result: dict[str, Any] | None = None
    tables_result: dict[str, Any] | None = None
    changed_notes: dict[int, int] = {}
    changed_tables: dict[int, int] = {}

    for do_fam, fam_key in ((do_notes, "supp_note"), (do_tables, "supp_table")):
        if not do_fam:
            continue
        plan = _plan_display_family_renumber(fam_key, draft_path, supp_paths, buffers, no_reorder=no_reorder)
        if plan["status"] == "error":
            for err in plan["errors"]:
                print(f"ERROR: {err} Aborting.", file=sys.stderr)
            return 1
        fam_mapping: dict[int, int] = plan["mapping"]
        fam_changed = {k: v for k, v in fam_mapping.items() if k != v}
        updated_files: list[str] = []
        any_reordered = False
        if plan["status"] == "remap" and (fam_changed or plan.get("needs_reorder")):
            # Pair old/new headings in place, then move whole blocks.
            edits = dict(buffers)
            for p in [draft_path] + supp_paths:
                edits[p], _ = _rewrite_display_family_in_text(
                    buffers[p], fam_key, fam_mapping,
                    safe_section_map=plan.get("safe_section_map"),
                    reorder_sections=False,
                )
            _rewrite_file_fragments(buffers, edits, family=fam_key, changed=fam_changed, owners=plan["owners"])
            for p, before_txt in buffers.items():
                after_txt, did_reorder = edits[p], False
                if p == refs_path and before_txt != after_txt:
                    raise ValueError(f"{p.name}: display links in the external bibliography require review.")
                if not no_reorder and p != refs_path:
                    after_txt, did_reorder = _reorder_family_blocks_in_text(after_txt, fam_key)
                if did_reorder:
                    _verify_moved_links(p, edits[p], after_txt)
                    any_reordered = True
                if after_txt != before_txt:
                    buffers[p] = after_txt
                    updated_files.append(p.name)

            # Transactional post-rewrite self-check BEFORE writing anything to disk
            post_scans: list[list[MdLine]] = []
            post_phs: list[dict[str, Any]] = []
            post_d_order: list[int] = []
            for p in [draft_path] + supp_paths:
                psc, _, _ = scan_markdown(buffers[p])
                pphs, pph_l, pleg_l = extract_figure_placeholders(psc, p.name)
                post_scans.append(psc)
                post_phs.extend(pphs)
                if p == draft_path:
                    _, _, pdo = _collect_cited_anchors(psc, pph_l, pleg_l)
                    post_d_order = pdo[fam_key]
            post_def, _ = _collect_defined_anchors(post_scans, post_phs)
            post_def_ints = {int(x) for x in post_def[fam_key] if x.isdigit()}
            expected_post = list(range(1, int(plan.get("obs_count", len(post_d_order))) + 1))
            missing_post = sorted((set(post_d_order) | set(fam_mapping.values())) - post_def_ints)
            if post_d_order != expected_post or missing_post:
                print(
                    f"ERROR: Post-renumber verification failed for {DISPLAY_LABELS[fam_key]} "
                    f"(order={post_d_order}, expected={expected_post}, missing_anchors={missing_post}). Aborting with zero writes.",
                    file=sys.stderr,
                )
                return 1
        fam_payload = {
            "status": plan["status"],
            "mapping": {str(k): v for k, v in fam_mapping.items()},
            "changed": {str(k): v for k, v in fam_changed.items()},
            "updated_files": updated_files,
            "reordered_sections": any_reordered,
        }
        if fam_key == "supp_note":
            notes_result = fam_payload
            changed_notes = fam_changed
        else:
            tables_result = fam_payload
            changed_tables = fam_changed

    draft_scan, d_unc_f, d_unc_m = scan_markdown(buffers[draft_path])
    unclosed_errs = check_unclosed_blocks(draft_scan, d_unc_f, d_unc_m, draft_path.name)
    if unclosed_errs:
        for ue in unclosed_errs:
            print(f"ERROR: {ue} Aborting.", file=sys.stderr)
        return 1

    # Capture the post-move source for citation verification.
    cite_inputs = dict(buffers)
    cites_result: dict[str, Any] | None = None
    mapping: dict[int, int] = {}
    changed_cites: dict[int, int] = {}
    updated_supps: list[str] = []
    skipped_indep_supps: list[str] = []
    skipped_optout_supps: list[str] = []
    placeholder_warnings: list[str] = []

    if do_cites:
        draft_link_refs = collect_link_ref_labels(draft_scan)
        before_refs, inline_refs, after_refs = _split_inline_refs(draft_scan)
        spans: dict[int, tuple[int, int, int, int]] = {}
        if refs_path is not None and inline_refs:
            _, local_entries, _, _, local_errors = _parse_ref_entries(inline_refs)
            if local_entries or local_errors:
                raise ValueError(f"{draft_path.name} and --refs {refs_path.name} both supply bibliographies. Use one numbered source.")
        d_phs, d_ph_lines, d_leg_lines = extract_figure_placeholders(draft_scan, draft_path.name)
        d_unc_ph = _unclosed_placeholder_errors(d_phs)
        if d_unc_ph:
            for ue in d_unc_ph:
                print(f"ERROR: {ue} Aborting.", file=sys.stderr)
            return 1
        draft_cited_raw, draft_malformed = _extract_numbered_citations(draft_scan, d_ph_lines, d_leg_lines)
        if draft_malformed:
            for m_ln, m_inner in draft_malformed:
                print(f"ERROR: Malformed citation range '[{m_inner}]' in {draft_path.name} line {m_ln}. Aborting.", file=sys.stderr)
            return 1
        cited_order: list[int] = []
        for n in draft_cited_raw:
            if n not in cited_order:
                cited_order.append(n)

        has_refs_source = (refs_path is not None) or bool(inline_refs)
        if not has_refs_source and not any_explicit and not cited_order:
            # Default multi-family mode on a draft with no References section and no citations: skip citations cleanly
            do_cites = False
        else:
            if refs_path is not None:
                r_scan, r_unc_f, r_unc_m = scan_markdown(buffers[refs_path])
                r_unclosed = check_unclosed_blocks(r_scan, r_unc_f, r_unc_m, refs_path.name)
                if r_unclosed:
                    for ue in r_unclosed:
                        print(f"ERROR: {ue} Aborting.", file=sys.stderr)
                    return 1
                refs_prefix, refs_block, refs_suffix = _split_inline_refs(r_scan, external=True)
                _, ref_entries, _, _, parse_errs = _parse_ref_entries(refs_block, spans)
                refs_in_draft = False
            elif inline_refs:
                _, ref_entries, _, _, parse_errs = _parse_ref_entries(inline_refs, spans)
                refs_in_draft = True
            else:
                print("ERROR: No References section or --refs file found.", file=sys.stderr)
                return 1

            if parse_errs:
                for pe in parse_errs:
                    print(f"ERROR: {pe}", file=sys.stderr)
                return 1

            if not any_explicit and not cited_order and not ref_entries:
                # Default multi-family mode on an author-year draft with an unnumbered References heading: leave untouched
                do_cites = False
            else:
                missing = [n for n in cited_order if n not in ref_entries]
                if missing:
                    print(f"ERROR: Cited reference(s) missing from bibliography: {missing}. Aborting.", file=sys.stderr)
                    return 1

                new_order = list(cited_order) + [k for k in sorted(ref_entries) if k not in cited_order]
                mapping = {old_id: new_idx for new_idx, old_id in enumerate(new_order, start=1)}

                new_before = _rewrite_citations_in_prose(
                    before_refs, mapping, defined_link_refs=draft_link_refs, filename=draft_path.name, placeholder_warnings=placeholder_warnings
                )
                after_offset = len(before_refs.splitlines()) + len(inline_refs.splitlines())
                new_after = _rewrite_citations_in_prose(
                    after_refs,
                    mapping,
                    defined_link_refs=draft_link_refs,
                    filename=draft_path.name,
                    placeholder_warnings=placeholder_warnings,
                    line_offset=after_offset,
                )

                changed_cites = {k: v for k, v in mapping.items() if k != v}
                refs_reordered = list(ref_entries.keys()) != new_order
                _check_nested_targets(draft_scan, changed_cites)
                if changed_cites or refs_reordered:
                    if refs_in_draft:
                        inline_refs = _reorder_bib(inline_refs, ref_entries, spans, new_order, link_labels=draft_link_refs)
                    else:
                        _check_nested_targets(scan_markdown(refs_block)[0], changed_cites, external=True)
                        refs_labels = collect_link_ref_labels(r_scan)
                        new_refs_block = _reorder_bib(refs_block, ref_entries, spans, new_order, link_labels=refs_labels)
                        # Preamble lists have independent numbering. Preserve
                        # them verbatim and decline ambiguous cross-references.
                        if refs_prefix:
                            _check_nested_targets(scan_markdown(refs_prefix)[0], changed_cites, external=True)
                        new_suffix = _rewrite_citations_in_prose(
                            refs_suffix, mapping, defined_link_refs=refs_labels,
                            filename=refs_path.name, placeholder_warnings=placeholder_warnings,
                            line_offset=len((refs_prefix + refs_block).splitlines()),
                        )
                        _verify_citations(refs_path, refs_suffix, new_suffix, mapping, draft=False)
                        buffers[refs_path] = refs_prefix + new_refs_block + new_suffix
                buffers[draft_path] = new_before + inline_refs + new_after

                _verify_citations(draft_path, cite_inputs[draft_path], buffers[draft_path], mapping, draft=True)
                no_supp_cites = bool(getattr(args, "no_supp_citations", False))
                for sp in supp_paths:
                    if no_supp_cites:
                        skipped_optout_supps.append(sp.name)
                        continue
                    sscan, s_unc_f, s_unc_m = scan_markdown(buffers[sp])
                    bib_mode = _classify_supp_bib(sscan)
                    if bib_mode == "independent_numeric":
                        skipped_indep_supps.append(sp.name)
                        continue
                    s_unclosed = check_unclosed_blocks(sscan, s_unc_f, s_unc_m, sp.name)
                    if s_unclosed:
                        for ue in s_unclosed:
                            print(f"ERROR: {ue} Aborting.", file=sys.stderr)
                        return 1
                    sphs, sph, sleg = extract_figure_placeholders(sscan, sp.name)
                    s_unc_ph = _unclosed_placeholder_errors(sphs)
                    if s_unc_ph:
                        for ue in s_unc_ph:
                            print(f"ERROR: {ue} Aborting.", file=sys.stderr)
                        return 1
                    _check_nested_targets(sscan, changed_cites)
                    scited_raw, smal = _extract_numbered_citations(sscan, sph, sleg)
                    if smal:
                        for m_ln, m_inner in smal:
                            print(f"ERROR: Malformed citation range '[{m_inner}]' in {sp.name} line {m_ln}. Aborting.", file=sys.stderr)
                        return 1
                    if bib_mode == "unparsed_refs":
                        if scited_raw:
                            print(
                                f"ERROR: Supplement {sp.name} has a References heading with no parseable reference entries "
                                f"while citing numeric references {sorted(set(scited_raw))[:10]}; cannot tell whether citations "
                                "are shared or independent. Aborting.",
                                file=sys.stderr,
                            )
                            return 1
                        skipped_indep_supps.append(sp.name)
                        continue
                    scited = set(scited_raw)
                    unmapped = sorted(scited - set(mapping))
                    if unmapped:
                        print(f"ERROR: Shared-bib supplement {sp.name} cites unmapped reference IDs: {unmapped}. Aborting.", file=sys.stderr)
                        return 1
                    new_sp_buf = _rewrite_citations_in_prose(
                        buffers[sp], mapping, defined_link_refs=collect_link_ref_labels(sscan), filename=sp.name, placeholder_warnings=placeholder_warnings
                    )
                    _verify_citations(sp, buffers[sp], new_sp_buf, mapping, draft=False)
                    if new_sp_buf != buffers[sp]:
                        buffers[sp] = new_sp_buf
                        updated_supps.append(sp.name)

                cites_any_text_change = (
                    buffers[draft_path] != cite_inputs[draft_path]
                    or (not refs_in_draft and buffers[refs_path] != original_buffers[refs_path])
                    or bool(updated_supps)
                )
                cites_status = (
                    "remap"
                    if (changed_cites or refs_reordered)
                    else ("normalized" if cites_any_text_change else "already_sequential")
                )
                cites_result = {
                    "status": cites_status,
                    "mapping": {str(k): v for k, v in mapping.items()},
                    "changed": {str(k): v for k, v in changed_cites.items()},
                    "updated_supplements": updated_supps,
                    "skipped_independent_bib_supplements": skipped_indep_supps,
                    "skipped_optout_supplements": skipped_optout_supps,
                    "placeholder_citation_warnings": placeholder_warnings,
                }

    if buffers != cite_inputs:
        _rewrite_file_fragments(cite_inputs, buffers)

    # A later family may move an earlier family's first mention. Never
    # commit a layout which requires another invocation to become stable.
    if buffers != original_buffers:
        for enabled, family in ((do_notes, "supp_note"), (do_tables, "supp_table")):
            if enabled:
                final = _plan_display_family_renumber(family, draft_path, supp_paths, buffers, no_reorder=no_reorder)
                if final["status"] not in {"already_sequential", "noop"}:
                    raise ValueError(f"{DISPLAY_LABELS[family]} references are unstable after other edits. Check block boundaries or use --no-reorder-sections.")

    external_sync_warnings = _scan_external_artifact_refs(
        draft_path, supp_paths, buffers, changed_tables, changed_notes, changed_cites
    )

    notice = ("Read-only estimate. Ambiguous numbers can be measurements or citations. "
              "Check the original sources and every affected location manually. All mappings, changes and warnings below are hypothetical. No files were written.")
    result: dict[str, Any] = {
        "dry_run": True,
        "read_only": True,
        "automatic_writes": False,
        "notice": notice,
        "inspect": _locations(original_buffers, buffers),
        "citations": cites_result,
        "supp_notes": notes_result,
        "supp_tables": tables_result,
        "external_sync_warnings": external_sync_warnings,
    }
    mode_tag = "(DRY RUN) "
    lines = [notice, f"Numbering preview {mode_tag}for {draft_path.name}."]
    for path, spans in result["inspect"].items():
        lines.append(f"  Inspect original lines in {path}: {spans}")
    if cites_result is not None:
        if cites_result["status"] == "already_sequential":
            lines.append(f"  Citations: already_sequential ({len(mapping)} entries, 0 changes).")
        elif cites_result["status"] == "normalized":
            lines.append(f"  Citations would be normalized ({len(mapping)} entries, 0 ID changes).")
        elif changed_cites:
            lines.append(
                f"  Citations to inspect: {len(changed_cites)}/{len(mapping)} entries would change ({_format_int_remap(changed_cites)})."
            )
        else:
            lines.append(f"  Citations would require bibliography reordering ({len(mapping)} entries, 0 ID changes).")
        if updated_supps:
            lines.append(f"  Shared-bib supplements to inspect: {updated_supps}")
        if skipped_indep_supps:
            lines.append(f"  Skipped independent-bib supplements: {skipped_indep_supps}")
        if skipped_optout_supps:
            lines.append(f"  Skipped supplements (--no-supp-citations): {skipped_optout_supps}")
        for pw in placeholder_warnings:
            lines.append(f"  [WARN] {pw}")
    if notes_result is not None:
        if changed_notes:
            pairs = ", ".join(f"{k}->{v}" for k, v in sorted(changed_notes.items()))
            lines.append(f"  Supplementary Notes would change ({pairs}) in files={notes_result['updated_files']}.")
        elif notes_result.get("reordered_sections"):
            lines.append(f"  Supplementary Notes would need reordering (0 ID changes) in files={notes_result['updated_files']}.")
        else:
            lines.append(f"  Supplementary Notes: {notes_result['status']} (0 changes).")
    if tables_result is not None:
        if changed_tables:
            pairs = ", ".join(f"{k}->{v}" for k, v in sorted(changed_tables.items()))
            lines.append(f"  Supplementary Tables would change ({pairs}) in files={tables_result['updated_files']}.")
        elif tables_result.get("reordered_sections"):
            lines.append(f"  Supplementary Tables would need reordering (0 ID changes) in files={tables_result['updated_files']}.")
        else:
            lines.append(f"  Supplementary Tables: {tables_result['status']} (0 changes).")
    for ew in external_sync_warnings:
        lines.append(f"  [WARN] {ew}")
    emit(result, args.json, lines)
    return 0
