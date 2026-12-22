#!/usr/bin/env python3
"""ms_renumber.py — Transactional, bijection-verified sequential renumbering (citations, Supplementary Notes, Supplementary Tables)."""

from __future__ import annotations

import argparse
import collections
import os
import re
import sys
from pathlib import Path
from typing import Any

from ms_core import (
    BRACKET_CITE_RE,
    CAPTION_START_RE,
    HR_RE,
    LINK_REF_DEF_RE,
    MASK_TOKEN_RE,
    MdLine,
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
    _EXT_XREF_PREFIX_RE,
    _EXT_XREF_SUFFIX_RE,
    _LIST_ITEM_GUARD,
    _MAX_RANGE_SPAN,
    _PANDOC_DIV_RE,
    _prose_blocks,
    _readable_blocks,
    _STANDALONE_BOLD_ANCHOR_RE,
    _SUPP_NOTE_SUBSEC_RE,
    _SUPP_PFX,
    _classify_supp_bib,
    _collect_cited_anchors,
    _collect_defined_anchors,
    _expand_citation_group,
    _expand_num_list,
    _extract_numbered_citations,
    _is_non_citation_prefix,
    _mask_md_links_and_images_for_display,
)
from ms_reports import enforce_manuscript_write_lock


# ---------------------------------------------------------------------------
# Transactional Bijection-Verified Citations Renumbering
# ---------------------------------------------------------------------------

def _compress_citation_nums(nums: list[int]) -> str:
    uniq = sorted(nums)
    if not uniq:
        return ""
    ranges: list[str] = []
    start = prev = uniq[0]
    for n in uniq[1:]:
        if n == prev + 1 and n - start <= _MAX_RANGE_SPAN:
            prev = n
        else:
            ranges.append(f"{start}–{prev}" if prev - start >= 2 else (f"{start}, {prev}" if prev > start else f"{start}"))
            start = prev = n
    ranges.append(f"{start}–{prev}" if prev - start >= 2 else (f"{start}, {prev}" if prev > start else f"{start}"))
    return "[" + ", ".join(ranges) + "]"


def _split_inline_refs(scanned: list[MdLine]) -> tuple[str, str, str]:
    first_i = next((i for i, ln in enumerate(scanned) if ln.in_refs), None)
    if first_i is None:
        return "".join(ln.raw for ln in scanned), "", ""
    last_i = first_i
    while last_i < len(scanned) and scanned[last_i].in_refs:
        last_i += 1
    return (
        "".join(ln.raw for ln in scanned[:first_i]),
        "".join(ln.raw for ln in scanned[first_i:last_i]),
        "".join(ln.raw for ln in scanned[last_i:]),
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

    ref_entry_re = re.compile(r"^(\s*(?:\[(\d+)\]|\*\*(\d+)\.\*\*|(\d+)\.)\s+)(.*)$")
    ref_cont_id_re = re.compile(
        r"^(?:[<\[]?\s*(?:https?://|doi\s*:|pmid\s*:|pmcid\s*:|arxiv\s*:|biorxiv\s*:|medrxiv\s*:|10\.\d{4,9}/)"
        r"|\[[^\]]+\]\(\s*https?://)",
        re.IGNORECASE,
    )
    all_lines = refs_text.splitlines()
    scanned_refs, r_unc_f, r_unc_m = scan_markdown(refs_text)
    errors.extend(check_unclosed_blocks(scanned_refs, r_unc_f, r_unc_m, "References"))
    seen_first_entry = False
    last_entry_idx = -1
    scan_base_indent: int | None = None
    scan_saw_blank = False
    for i, l in enumerate(all_lines):
        if i < len(scanned_refs) and (scanned_refs[i].in_comment or scanned_refs[i].in_frontmatter or scanned_refs[i].in_fence):
            continue
        clean_i = scanned_refs[i].clean_text if i < len(scanned_refs) else l
        if seen_first_entry and HR_RE.match(clean_i):
            break
        if not clean_i.strip():
            scan_saw_blank = True
            continue
        indent_i = len(clean_i) - len(clean_i.lstrip(" \t"))
        if seen_first_entry and not scan_saw_blank and scan_base_indent is not None and indent_i > scan_base_indent:
            continue
        if ref_entry_re.match(clean_i):
            if scan_base_indent is None:
                scan_base_indent = indent_i
            seen_first_entry = True
            scan_saw_blank = False
            last_entry_idx = i
        else:
            scan_saw_blank = False

    base_indent: int | None = None
    for idx, ln in enumerate(all_lines):
        if idx < len(scanned_refs) and scanned_refs[idx].in_frontmatter:
            header_lines.append(ln)
            continue
        if idx < len(scanned_refs) and scanned_refs[idx].in_fence:
            if (
                not in_trailing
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
        clean_ln = scanned_refs[idx].clean_text if idx < len(scanned_refs) else ln
        is_full_cmt = idx < len(scanned_refs) and scanned_refs[idx].in_comment
        has_cmt_here = is_full_cmt or (clean_ln != ln)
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
            if not has_cmt_here and LINK_REF_DEF_RE.match(ln):
                link_defs.append(ln)
                continue
            in_trailing = True
            trailing_lines.append(ln)
            continue
        if not has_cmt_here and LINK_REF_DEF_RE.match(ln):
            link_defs.append(ln)
            continue
        if cur_id is not None and not is_full_cmt and HR_RE.match(clean_ln):
            in_trailing = True
            trailing_lines.append(ln)
            continue
        indent_ln = len(ln) - len(ln.lstrip(" \t"))
        is_indented_cont = (
            cur_id is not None
            and not saw_blank_after_entry
            and base_indent is not None
            and bool(ln.strip())
            and indent_ln > base_indent
        )
        m_raw = None if is_indented_cont else ref_entry_re.match(ln)
        m_clean = None if (is_indented_cont or is_full_cmt) else ref_entry_re.match(clean_ln)
        if has_cmt_here and (cur_id is not None or m_raw is not None or m_clean is not None):
            errors.append(
                f"HTML comment found inside References entries (line {idx + 1} of References block); "
                "remove or uncomment it before running renumber --citations."
            )
            continue
        if cur_id is not None and re.match(r"^#{1,6}\s+", clean_ln):
            errors.append(f"Subheading '{ln.strip()}' found inside References block; renumber subsections separately.")
            continue
        if m_raw:
            num = int(m_raw.group(2) or m_raw.group(3) or m_raw.group(4))
            if num in entries:
                errors.append(f"Duplicate reference number '{num}' in bibliography.")
                continue
            if base_indent is None:
                base_indent = indent_ln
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
    while header_lines and not header_lines[-1].strip():
        header_lines.pop()
    while trailing_lines and not trailing_lines[-1].strip():
        trailing_lines.pop()
    return "\n".join(header_lines), {k: (st, "\n".join(v)) for k, (st, v) in entries.items()}, link_defs, trailing_lines, errors


def _reorder_bib(
    text: str, entries: dict[int, tuple[str, str]], spans: dict[int, tuple[int, int, int, int]], order: list[int],
) -> str:
    """Permute original entry spans and edit just their numeric tags.

    Preserve blank continuations except before a bare DOI, which the legacy
    grammar attaches directly to its source. Separators,
    link definitions, trailing text, and the final newline stay in their slots.
    """
    lines = text.splitlines(keepends=True)
    pieces: list[str] = []
    cursor = 0
    for new_id, (slot, old_id) in enumerate(zip(spans.values(), order), start=1):
        a, b, left, right = spans[old_id]
        if any(LINK_REF_DEF_RE.match(row) for row in lines[a+1:b]):
            raise ValueError(f"Link definition interrupts reference {old_id}. Move it outside the entry.")
        row = lines[a]
        body = row[:left] + str(new_id) + row[right:] + "".join(lines[a+1:b])
        # A bare DOI after a paragraph break would leave the numbered
        # Markdown list. Keep the existing DOI attachment convention.
        if not any(row.lstrip().startswith(("```", "~~~")) for row in lines[a:b]):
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


_PH_REF_CITE_RE = re.compile(
    r"(\brefs?(?:\.\s*|\s+))\[(\d+(?:\s*[–-]\s*\d+)?(?:\s*,\s*\d+(?:\s*[–-]\s*\d+)?)*)\]",
    re.IGNORECASE,
)


def _rewrite_file_fragments(
    source: Path, text: str, family: str, changed: dict[int, int], owners: dict[int, Path]
) -> str:
    """Resolve canonical links against the original heading owners, never the updated file order.

    Reference-style labels can themselves be keys. Unsupported local anchors
    (including HTML and explicit IDs) require a manual edit, not a guess.
    """
    if not changed:
        return text
    noun = "note" if family == "supp_note" else "table"
    suffix = "text" if family == "supp_note" else "table"
    fragment = re.compile(
        rf"#(?:(?:(?:supplementary|supplemental|supporting)-{noun}-s?|{noun}-s)(\d+)"
        rf"|s(\d+)-{suffix}(?=-|\b))[\w-]*", re.I,
    )
    link = re.compile(r"\]\(\s*([^\s()<>#]+)?(#[\w-]+)\s*\)")
    scanned, _, _ = scan_markdown(text)
    out = []
    for line in scanned:
        if line.is_opaque:
            out.append(line.raw)
            continue
        row = line.raw
        targets = {m.start(2): m for m in link.finditer(row)}
        edits = []
        for frag in fragment.finditer(row):
            number = 1 if frag.group(1) else 2
            old = int(frag.group(number))
            if old not in changed:
                continue
            if re.search(r"(?:\b[\w+.-]+:)?//[^<>\s\"']*$", row[:frag.start()]):
                continue
            target = targets.get(frag.start())
            if (not target or line.in_refs or any(a <= frag.start() < b for a, b in line.protected_spans)
                    or target.group(2).lower() != frag.group().lower()):
                raise ValueError(f"{source.name}:{line.lineno}: ambiguous local fragment {frag.group()}. Use an inline Markdown link.")
            if not target.group(1) and number == 1:
                continue  # Local canonical slugs are handled by the display masker.
            dest = (source.parent / target.group(1)).resolve() if target.group(1) else source
            if target.group(1) and owners.get(old) != dest:
                raise ValueError(f"{source.name}:{line.lineno}: cannot verify target {target.group(1)}{frag.group()}. Supply the defining file.")
            # A fragment inside a literal is not a link. Refuse to edit if
            # the inline parser cannot find it outside code and comments.
            plain, _ = mask_spans(line.text, mask_comments=True, starts_in_comment=line.starts_in_comment,
                                  mask_links=False, mask_urls=False, protected_spans=line.protected_spans)
            if plain.count(target.group()) != row.count(target.group()):
                raise ValueError(f"{source.name}:{line.lineno}: ambiguous protected link to {frag.group()}.")
            edits.append((frag.start(number), frag.end(number), str(changed[old])))
        if LINK_REF_DEF_RE.match(row) and re.search(rf"\b(?:{_SUPP_PFX}\s+{noun}\s*s?|{noun}\s*s)\d+", row.split("]:")[0], re.I):
            raise ValueError(f"{source.name}:{line.lineno}: a display label is a Markdown link key. Use a stable key.")
        for a, b, replacement in reversed(edits):
            row = row[:a] + replacement + row[b:]
        out.append(row)
    return "".join(out)


def _masked_block(
    block: list[MdLine], link_refs: set[str], *, display_family: str = "", mapping: dict[int, int] | None = None,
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
            mask_links=not display_family, mask_urls=not display_family,
            defined_link_refs=link_refs,
            protected_spans=line.protected_spans,
        )
        if display_family:
            masked = _mask_md_links_and_images_for_display(masked, local, display_family, mapping)

        def relocate(match: re.Match[str]) -> str:
            saved.append(unmask_spans(match.group(), local))
            return f"\x00MSK{len(saved)-1}\x00"

        parts.append(MASK_TOKEN_RE.sub(relocate, masked))
        if line is not block[-1]:
            parts.append(line.raw[len(line.text):])
    return "".join(parts), saved


_ORDER_CUE = re.compile(
    r"\b(?:respective(?:ly)?|former|latter|corresponding(?:ly)?|order|sequence|sequentially|"
    r"compare[ds]?|comparison|ordered|versus|vs|paired|pairwise|first and second)\b", re.I
)


def _ordered_context(text: str, start: int, end: int) -> bool:
    left = re.split(r"[.!?]\s+", text[:start])[-1]
    right = re.split(r"[.!?](?:\s+|$)", text[end:])[0]
    return bool(_ORDER_CUE.search(left + " " + right))


def _mapped_citation(nums: list[int], ordered: bool) -> str:
    out = "[" + ", ".join(map(str, nums)) + "]" if ordered else _compress_citation_nums(nums)
    if _expand_citation_group(out[1:-1]) != (nums if ordered else sorted(nums)):
        raise ValueError(f"Rewritten citation {out} cannot be read back unambiguously.")
    return out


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
    out: list[str] = []
    for block in _prose_blocks(scanned):
        ln = block[0]
        if (
            ln.is_opaque
            or ln.in_refs
            or _PANDOC_DIV_RE.match(ln.clean_text.strip())
            or re.match(r"^\s*\[(?!\^)[^\]]+\]:", ln.clean_text)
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
                    return m.group(0)
                remapped_spans.append((m.start(), m.end()))
                return m.group(1) + _compress_citation_nums([mapping[n] for n in old_nums])

            ph_rewritten = _PH_REF_CITE_RE.sub(_ph_ref_repl, ph_masked)
            if placeholder_warnings is not None:
                for m_bare in BRACKET_CITE_RE.finditer(ph_masked):
                    if any(s <= m_bare.start() and m_bare.end() <= e for s, e in remapped_spans):
                        continue
                    ph_pfx = _strip_comment_masks(ph_masked[: m_bare.start()], ph_saved, starts_in_comment=ln.starts_in_comment)
                    if _is_non_citation_prefix(ph_pfx, m_bare.group(1)):
                        continue
                    nums_b = _expand_citation_group(m_bare.group(1))
                    if nums_b and all(n in mapping for n in nums_b) and any(mapping[n] != n for n in nums_b):
                        abs_ln = ln.lineno + line_offset
                        loc = f"{filename}:{abs_ln}" if filename else f"line {abs_ln}"
                        placeholder_warnings.append(
                            f"{loc}: FIGURE-PLACEHOLDER contains unremapped bracketed number '[{m_bare.group(1)}]' "
                            f"(changed citation mapping -> {_compress_citation_nums([mapping[n] for n in nums_b])}); verify manually."
                        )
            out.append(unmask_spans(ph_rewritten, ph_saved) + ending)
            continue
        masked, saved = _masked_block(block, link_refs)

        def _repl(m: re.Match[str]) -> str:
            pfx = _strip_comment_masks(masked[: m.start()], saved, starts_in_comment=ln.starts_in_comment)
            if _is_non_citation_prefix(pfx, m.group(1)):
                return m.group(0)
            old_nums = _expand_citation_group(m.group(1))
            if not old_nums or any(n not in mapping for n in old_nums):
                return m.group(0)
            return _mapped_citation([mapping[n] for n in old_nums], _ordered_context(masked, m.start(), m.end()))

        rewritten = BRACKET_CITE_RE.sub(_repl, masked)
        out.append(unmask_spans(rewritten, saved) + ending)
    return "".join(out)


def _verify_citations(path: Path, before: str, after: str, mapping: dict[int, int], *, draft: bool) -> None:
    """Read back individual groups under the manuscript scanner, including repetitions."""
    def groups(text: str, remap: bool) -> list[list[int]]:
        scan, f, m = scan_markdown(text)
        _, ph, legends = extract_figure_placeholders(scan, path.name)
        refs = collect_link_ref_labels(scan)
        result = []
        for block in _readable_blocks(scan, ph, legends):
            masked = "\n".join(mask_spans(line.prose_text, defined_link_refs=refs)[0] for line in block)
            for match in BRACKET_CITE_RE.finditer(masked):
                if _is_non_citation_prefix(masked[:match.start()], match.group(1)):
                    continue
                nums = _expand_citation_group(match.group(1))
                if not nums:
                    continue
                if remap:
                    if any(n not in mapping for n in nums):
                        raise ValueError(f"{path.name}: previously unmapped citation {match.group()}.")
                    nums = [mapping[n] for n in nums]
                    if not _ordered_context(masked, match.start(), match.end()):
                        nums.sort()
                result.append(nums)
        ids, bad = _extract_numbered_citations(scan, ph, legends)
        if bad or check_unclosed_blocks(scan, f, m, path.name):
            raise ValueError(f"{path.name}: invalid citation or Markdown after renumbering.")
        if draft and not remap and list(dict.fromkeys(ids)) != list(range(1, len(set(ids)) + 1)):
            raise ValueError(f"{path.name}: nonsequential citations after moving displays.")
        return result

    if groups(before, True) != groups(after, False):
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


def _format_display_num_list(spec: str, mapping: dict[int, int], *, ordered: bool = True) -> tuple[str, int] | None:
    """Remap a display-item number spec (e.g. '5–7', '2, 5, and 6', 'S1–S3') via bijection; returns (text, token_count)."""
    expanded = _expand_num_list(spec)
    if not expanded or any(pl for _, pl in expanded):
        return None
    old_nums: list[int] = []
    for num_str, _ in expanded:
        if not num_str.isdigit():
            return None
        n = int(num_str)
        if n not in mapping:
            return None
        old_nums.append(n)

    m_s = re.search(r"\b([sS])\d", spec)
    s_pfx = m_s.group(1) if m_s else ""
    # Always preserve S-prefix on range endpoints so `Tables S1–S3` / `S1–S3 Tables` re-parse cleanly.
    s_pfx_end = s_pfx
    # Preserve ASCII hyphen when input explicitly used `-`; default to canonical en-dash `–` when compressing lists.
    dash = "-" if ("-" in spec and "–" not in spec) else "–"
    had_range = ("–" in spec) or ("-" in spec)
    m_conj = re.search(r"(\s*,\s*and\s+|\s+and\s+|\s*&\s*)", spec, re.IGNORECASE)
    conj = m_conj.group(1) if m_conj else ", "

    mapped = [mapping[n] for n in old_nums]
    if len(mapped) == 1:
        return f"{s_pfx}{mapped[0]}", 1

    if ordered and not had_range:
        # Keep all separators, soft breaks, repeated references and S-prefixes.
        return re.sub(r"\d+", lambda m: str(mapping[int(m.group())]), spec), len(mapped)
    uniq = mapped if ordered else sorted(mapped)
    runs: list[tuple[int, int]] = []
    for n in uniq:
        if runs and n == runs[-1][1] + 1 and n - runs[-1][0] <= _MAX_RANGE_SPAN:
            runs[-1] = (runs[-1][0], n)
        else:
            runs.append((n, n))

    toks: list[str] = []
    for a, b in runs:
        if a == b:
            toks.append(f"{s_pfx}{a}")
        elif b == a + 1:
            if had_range and len(uniq) == 2:
                toks.append(f"{s_pfx}{a}{dash}{s_pfx_end}{b}")
            else:
                toks.append(f"{s_pfx}{a}")
                toks.append(f"{s_pfx}{b}")
        else:
            toks.append(f"{s_pfx}{a}{dash}{s_pfx_end}{b}")

    if len(toks) == 1:
        return toks[0], 1
    need_conj = (m_conj is None) and (had_range or any(dash in t for t in toks) or bool(s_pfx))
    if len(toks) == 2:
        if m_conj:
            c2 = " and " if "and" in conj.lower() else conj
            return f"{toks[0]}{c2}{toks[1]}", 2
        if need_conj:
            return f"{toks[0]} and {toks[1]}", 2
        return f"{toks[0]}, {toks[1]}", 2
    joiner = ", and " if need_conj else conj
    return ", ".join(toks[:-1]) + joiner + toks[-1], len(toks)


def _remap_display_match(
    match: re.Match[str], text: str, mapping: dict[int, int], patterns: list[str]
) -> str:
    """Reparse each replacement under the reader's grammar before assembling the file."""
    spec = match.group(1)
    for start, end in re.findall(r"(\d+)\s*[–-]\s*[sS]?(\d+)", spec):
        if not 0 <= int(end) - int(start) <= _MAX_RANGE_SPAN:
            raise ValueError(f"Reversed or oversized display range {spec!r}.")
    expected = [mapping.get(int(num)) for num, _ in _expand_num_list(spec)]
    if None in expected:
        raise ValueError(f"Unmapped display in {match.group()!r}.")
    # Compact ranges and exhaustive inventories can denote sets. Never
    # sort a partial explicit list or erase duplicates or correspondence.
    exhaustive = len(expected) >= 3 and len(expected) == len(mapping) == len(set(expected))
    ordered = (
        (not re.search("[–-]", spec) and not exhaustive)
        or len(set(expected)) != len(expected)
        or _ordered_context(text, match.start(), match.end())
    )
    formatted = _format_display_num_list(spec, mapping, ordered=ordered)
    if formatted is None:
        raise ValueError(f"Unsupported display list {spec!r}.")
    new_spec, n_toks = formatted
    pfx, sfx = text[match.start():match.start(1)], text[match.end(1):match.end()]
    if n_toks > 1:
        pfx = re.sub(r"\b(Table|Note)(\s+[sS]?)$", r"\1s\2", pfx, flags=re.IGNORECASE)
        sfx = re.sub(r"^(\s+)(Table|Text)\b", r"\1\2s", sfx, flags=re.IGNORECASE)
    new_text = pfx + new_spec + sfx
    for pattern in patterns:
        check = re.fullmatch(pattern, new_text, re.I)
        if check:
            targets = [int(n) for n, _ in _expand_num_list(check.group(1))]
            if targets == (expected if ordered else sorted(expected)):
                return new_text
    raise ValueError(f"Cannot preserve the targets of {match.group()!r} as {new_text!r}.")


def _check_dotted_range(spec: str, mapping: dict[int, int]) -> None:
    for m in re.finditer(rf"({_DOTTED_SUB_ATOM})\s*[–-]\s*({_DOTTED_SUB_ATOM})", spec):
        a, b = [tuple(map(int, x.lstrip("sS").split("."))) for x in m.groups()]
        if a > b or (a[0] != b[0] and any(k != v and (a[0] <= k <= b[0] or a[0] <= v <= b[0])
                                        for k, v in mapping.items())):
            raise ValueError(f"Ambiguous cross-note or reversed range {m.group()!r}. Spell out each reference.")


def _check_display_tail(text: str, end: int, matched: str) -> None:
    # An unparsed panel, slash list, or truncated continuation would leave
    # stale numbers. Do not silently rewrite the initial matching substring.
    tail = re.sub(r"(?:[*_~]+|\x00MSK\d+\x00)", "", text[end:])
    if re.match(
        r"(?:[a-z]|\.\d|\s*,\s*[sS]?\d+(?:[a-z]\b|(?=[,;–—-]|\.(?!\d)|\s+and\b|$))"
        r"|\s*,?\s*(?:/|[–—-]|&|\b(?:to|or|and|through|versus|vs)\b\.?)\s*[sS]?\d)",
        tail, re.I,
    ):
        raise ValueError(f"Unsupported display continuation after {matched!r}. Spell out each reference.")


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
            sub_re = re.compile(rf"^#{{{lvl + 1},6}}\s+(?:Section\s+|§\s*)?({blk['num']}\.\d+(?:\.\d+)*)\b", re.IGNORECASE)
            for j in range(blk["start_idx"] + 1, end_idx):
                ln = scanned[j]
                if ln.is_opaque or ln.in_refs:
                    continue
                ms = sub_re.match(ln.clean_text.strip())
                if ms:
                    subsecs[blk["num"]].add(ms.group(1))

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
        note_line_sets: dict[Path, set[int]] = {}
        for p in all_paths:
            blocks, _, subsecs, non_contig, mixed_lvl = _find_heading_blocks(
                scans[p], _SUPP_NOTE_HEADING_RE, collect_subsecs=True
            )
            owned_lines: set[int] = set()
            for blk in blocks:
                for j in range(blk["start_idx"], blk["end_idx"]):
                    owned_lines.add(j)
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
                    m_dh = re.match(r"^#+\s+(?:Section\s+|§\s*)?(\d+)(?:\.\d+)*\b", ln.clean_text.strip(), re.IGNORECASE)
                    if m_dh:
                        non_note_numbered_roots.add(int(m_dh.group(1)))

        # Check bare `Section N.M` (including plural/range lists) for subsection ambiguity, respecting external-paper exclusions
        for p in all_paths:
            lrefs = collect_link_ref_labels(scans[p])
            for block in _prose_blocks(scans[p]):
                ln = block[0]
                if ln.is_opaque or ln.in_refs:
                    continue
                if _PANDOC_DIV_RE.match(ln.clean_text.strip()):
                    continue
                masked, saved = _masked_block(block, lrefs, display_family=family)
                for m_sec in _BARE_SECTION_SUBSEC_RE.finditer(masked):
                    st, en = m_sec.start(), m_sec.end()
                    if (_EXT_XREF_PREFIX_RE.search(_strip_comment_masks(masked[:st], saved, starts_in_comment=ln.starts_in_comment))
                            or _EXT_XREF_SUFFIX_RE.search(_strip_comment_masks(masked[en:], saved))):
                        continue
                    sec_pfx = m_sec.group(1) if m_sec.group(1) is not None else m_sec.group(3)
                    sec_spec = m_sec.group(2) if m_sec.group(2) is not None else m_sec.group(4)
                    for m_id in re.finditer(_DOTTED_SUB_ATOM, sec_spec):
                        sec_id = m_id.group(0).lstrip("sS")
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


def _reorder_contiguous_lines_by_key(text: str, key_re: re.Pattern[str]) -> str:
    """Reorder contiguous non-fenced/non-comment runs of >=2 identically indented lines by numeric key."""
    scanned, _, _ = scan_markdown(text)
    if not scanned:
        return text
    raw_lines = [ln.raw for ln in scanned]
    n = len(scanned)
    out = list(raw_lines)
    i = 0
    changed = False
    while i < n:
        ln = scanned[i]
        if ln.is_opaque or ln.in_refs:
            i += 1
            continue
        m = key_re.match(ln.clean_text)
        if not m:
            i += 1
            continue
        base_indent = len(ln.raw) - len(ln.raw.lstrip(" \t"))
        j = i
        items: list[tuple[int, int, str]] = []
        while j < n:
            lj = scanned[j]
            if lj.is_opaque or lj.in_refs:
                break
            if (len(lj.raw) - len(lj.raw.lstrip(" \t"))) != base_indent:
                break
            mj = key_re.match(lj.clean_text)
            if not mj:
                break
            items.append((int(mj.group("num")), j, raw_lines[j]))
            j += 1
        if len(items) >= 2:
            # Safety check: if a deeper-indented continuation or sub-bullet follows the last line in this run,
            # skip reordering so child content is never detached onto the wrong item.
            probe = j
            while probe < n and (not scanned[probe].raw.strip() or scanned[probe].in_comment):
                probe += 1
            has_trailing_child = probe < n and (
                (len(scanned[probe].raw) - len(scanned[probe].raw.lstrip(" \t"))) > base_indent
                or (key_re != _SUPP_TABLE_GFM_ROW_RE and probe == j and not scanned[probe].heading_level
                    and not re.match(r"^\s*(?:[-*+] |\d+[.)] )", scanned[probe].raw))
            )
            keys = [k for k, _, _ in items]
            if not has_trailing_child and len(set(keys)) == len(keys) and keys != sorted(keys):
                changed = True
                missing_eof_nl = (j == n) and (not raw_lines[j - 1].endswith(("\n", "\r\n")))
                sorted_lines = [line if line.endswith(("\n", "\r\n")) else (line + "\n") for _, _, line in sorted(items, key=lambda t: t[0])]
                if missing_eof_nl:
                    sorted_lines[-1] = sorted_lines[-1].rstrip("\r\n")
                out[i:j] = sorted_lines
        i = j
    return "".join(out) if changed else text


def _end_breaks(text: str) -> str:
    return text[len(text.rstrip("\r\n")):]


def _reorder_heading_blocks_in_text(text: str, heading_re: re.Pattern[str]) -> str:
    """Physically reorder contiguous heading-delimited blocks into sorted 1..K order."""
    scanned, _, _ = scan_markdown(text)
    blocks, dups, _, non_contig, mixed_lvl = _find_heading_blocks(scanned, heading_re, collect_subsecs=False)
    if dups or non_contig or mixed_lvl or len(blocks) < 2:
        return text
    nums = [b["num"] for b in blocks]
    if nums == sorted(nums):
        return text
    raw_lines = [ln.raw for ln in scanned]
    first_start = blocks[0]["start_idx"]
    last_end = blocks[-1]["end_idx"]
    prefix = "".join(raw_lines[:first_start])
    suffix = "".join(raw_lines[last_end:])

    def _chunk_text(blk: dict[str, Any]) -> str:
        return "".join(raw_lines[blk["start_idx"] : blk["end_idx"]]).rstrip("\r\n")

    ordered_chunks = [_chunk_text(b) for b in sorted(blocks, key=lambda b: b["num"])]
    # Preserve the physical separators at each slot, including no newline at EOF.
    separators = [_end_breaks("".join(raw_lines[b["start_idx"]:b["end_idx"]])) for b in blocks]
    return prefix + "".join(chunk + sep for chunk, sep in zip(ordered_chunks, separators)) + suffix


def _reorder_bold_caption_blocks_in_text(text: str, bold_def_re: re.Pattern[str]) -> str:
    """Physically reorder contiguous bold caption blocks (with attached GFM tables) by 1..K without dropping comments."""
    scanned, _, _ = scan_markdown(text)
    raw_lines = [ln.raw for ln in scanned]
    n = len(scanned)
    blocks: list[dict[str, Any]] = []
    i = 0
    while i < n:
        ln = scanned[i]
        if ln.is_opaque or ln.in_refs:
            i += 1
            continue
        s = ln.clean_text.strip()
        if s.startswith("|") or re.match(r"^[-*]\s+", s) or _PANDOC_DIV_RE.match(s):
            i += 1
            continue
        m_b = bold_def_re.match(s)
        if not m_b:
            i += 1
            continue
        bnum = int(m_b.group("num"))
        j = i + 1
        while j < n:
            cl = scanned[j]
            if cl.is_opaque or cl.in_refs:
                break
            cs = cl.clean_text.strip()
            if not cs:
                break
            if cs.startswith("#") or _PANDOC_DIV_RE.match(cs) or bold_def_re.match(cs):
                break
            j += 1
        # Carry standalone source comments *with* the table, never across
        # a caption boundary. Two consecutive blanks still signal a break.
        # Consume this tentative gap only after finding a pipe table.
        k = j
        gap_ok = True
        while k < n and not scanned[k].in_fence:
            if not scanned[k].raw.strip():
                k += 1
                if k < n and not scanned[k].raw.strip():
                    gap_ok = False
                    break
            if (k >= n or not scanned[k].in_comment or scanned[k].starts_in_comment
                    or not re.fullmatch(r"<!--(?:(?!-->).)*-->", scanned[k].raw.strip())):
                break
            k += 1
        if (
            k < n
            and gap_ok
            and not (scanned[k].is_opaque or scanned[k].in_refs)
            and scanned[k].clean_text.strip().startswith("|")
        ):
            while (
                k < n
                and not (scanned[k].is_opaque or scanned[k].in_refs)
                and scanned[k].clean_text.strip().startswith("|")
            ):
                k += 1
            j = k
        blocks.append({"num": bnum, "start": i, "end": j})
        i = j

    if len(blocks) < 2:
        return text

    # Partition into strictly contiguous runs (ONLY blank non-comment lines allowed in gaps)
    runs: list[list[dict[str, Any]]] = [[blocks[0]]]
    for blk in blocks[1:]:
        prev = runs[-1][-1]
        gap_ok = all(
            (not scanned[g].in_comment) and (not scanned[g].raw.strip())
            for g in range(prev["end"], blk["start"])
        )
        if gap_ok:
            runs[-1].append(blk)
        else:
            runs.append([blk])

    changed = False
    pieces: list[str] = []
    cursor = 0
    for run in runs:
        nums = [b["num"] for b in run]
        if len(run) < 2 or len(set(nums)) != len(nums) or nums == sorted(nums):
            continue
        # Safety check: if a non-heading/non-comment attached block (prose, unattached table, image, or fence)
        # immediately follows the last block in this run, skip reordering so we never detach content onto the wrong item.
        probe = run[-1]["end"]
        while probe < n and (scanned[probe].in_comment or not scanned[probe].raw.strip()):
            probe += 1
        if probe < n:
            pl = scanned[probe]
            ps = pl.clean_text.strip()
            if (
                not pl.in_comment
                and pl.heading_level == 0
                and not CAPTION_START_RE.match(ps)
                and not _STANDALONE_BOLD_ANCHOR_RE.match(ps)
                and not HR_RE.match(ps)
            ):
                continue
        changed = True
        pieces.append("".join(raw_lines[cursor : run[0]["start"]]))
        sorted_chunks = ["".join(raw_lines[b["start"] : b["end"]]).rstrip("\r\n") for b in sorted(run, key=lambda b: b["num"])]
        for idx, (chunk, slot) in enumerate(zip(sorted_chunks, run)):
            cursor = slot["end"]
            pieces.append(chunk + _end_breaks(raw_lines[cursor - 1]))
            if idx + 1 < len(run):
                pieces.append("".join(raw_lines[cursor:run[idx + 1]["start"]]))
    if not changed:
        return text
    pieces.append("".join(raw_lines[cursor:]))
    return "".join(pieces)


def _reorder_family_blocks_in_text(text: str, family: str) -> tuple[str, bool]:
    result_text = text
    if family == "supp_note":
        result_text = _reorder_heading_blocks_in_text(result_text, _SUPP_NOTE_HEADING_RE)
        result_text = _reorder_bold_caption_blocks_in_text(result_text, _SUPP_NOTE_DEF_BOLD_RE)
        result_text = _reorder_contiguous_lines_by_key(result_text, _SUPP_NOTE_TOC_BULLET_RE)
    elif family == "supp_table":
        result_text = _reorder_contiguous_lines_by_key(result_text, _SUPP_TABLE_GFM_ROW_RE)
        result_text = _reorder_contiguous_lines_by_key(result_text, _SUPP_TABLE_TOC_BULLET_RE)
        result_text = _reorder_heading_blocks_in_text(result_text, _SUPP_TABLE_DEF_HEADING_RE)
        result_text = _reorder_bold_caption_blocks_in_text(result_text, _SUPP_TABLE_DEF_BOLD_RE)
    return result_text, (result_text != text)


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
    link_refs = collect_link_ref_labels(scanned)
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
            return bool(_EXT_XREF_PREFIX_RE.search(pfx_c) or _EXT_XREF_SUFFIX_RE.search(sfx_c))

        # 0. Explicit definition headers/captions (tolerates leading spaces/HTML comments and `Note2` spacing)
        lead_off = _leading_ws_comment_end(masked, saved, starts_in_comment=ln.starts_in_comment)
        trimmed = masked[lead_off:]
        if family == "supp_note":
            m_def = (_SUPP_NOTE_HEADING_RE.match(trimmed) if ln.heading_level > 0 else None) or _SUPP_NOTE_DEF_BOLD_RE.match(trimmed)
        else:
            m_def = (_SUPP_TABLE_DEF_HEADING_RE.match(trimmed) if ln.heading_level > 0 else None) or _SUPP_TABLE_DEF_BOLD_RE.match(trimmed)
        if m_def:
            old_d = int(m_def.group("num"))
            if old_d in mapping:
                nst, nen = lead_off + m_def.start("num"), lead_off + m_def.end("num")
                repls.append((nst, nen, str(mapping[old_d])))

        # 1. Child subsection heading inside a Note block (e.g. `### 7.2 Sub-analysis` or `### Section 7.2`)
        if family == "supp_note" and idx in note_owner_by_idx and ln.heading_level > note_owner_by_idx[idx][1]:
            owner_n, _ = note_owner_by_idx[idx]
            m_ch = re.match(rf"^(#+\s+(?:Section\s+|§\s*)?)({owner_n})(\.\d+(?:\.\d+)*\b)", trimmed, re.IGNORECASE)
            if m_ch and owner_n in mapping:
                cst, cen = lead_off + m_ch.start(), lead_off + m_ch.end()
                if not _overlaps(cst, cen):
                    repls.append((cst, cen, f"{m_ch.group(1)}{mapping[owner_n]}{m_ch.group(3)}"))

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
            f"EXTERNAL_SYNC_REQUIRED: Citation numbers changed ({len(changed_cites)} entries: {_format_int_remap(changed_cites)}); "
            "verify companion files (Reporting Summary, Cover Letter, DEFERRED_BACKLOG.md) for explicit ref. N / Ref. [N] pointers."
        )
    if changed_tables:
        pairs = ", ".join(f"{k}->{v}" for k, v in sorted(changed_tables.items()))
        artifacts = sorted(found_files)[:8]
        art_note = f" Detected external artifacts: {artifacts}." if artifacts else ""
        warnings.append(
            f"EXTERNAL_SYNC_REQUIRED: Supplementary Table numbers changed ({pairs}); verify Excel workbooks, "
            f"numbered CSV/TSV filenames, plotting scripts, and verification harnesses match the new numbering.{art_note}"
        )
    if changed_notes:
        pairs = ", ".join(f"{k}->{v}" for k, v in sorted(changed_notes.items()))
        warnings.append(
            f"EXTERNAL_SYNC_REQUIRED: Supplementary Note numbers changed ({pairs}); verify any external README, "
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


def cmd_renumber(args: argparse.Namespace) -> int:
    try:
        return _renumber(args)
    except ValueError as exc:
        print(f"ERROR: Cannot safely renumber: {exc}", file=sys.stderr)
        return 1


def _renumber(args: argparse.Namespace) -> int:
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
            dry_run=bool(args.dry_run),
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

    # Decode and fingerprint a single read. A second read could accidentally
    # pair stale text with the digest of a newer edit.
    from ms_transaction import Change, commit, revision
    buffers: dict[Path, str] = {}
    inputs = {}
    encodings = {}
    line_endings = {}
    for path in [draft_path, *supp_paths] + ([refs_path] if refs_path is not None else []):
        if not path.is_file():
            kind = "References" if path == refs_path else ("Draft" if path == draft_path else "Supplement")
            print(f"ERROR: {kind} file not found: {path}", file=sys.stderr)
            return 1
        raw = path.read_bytes()
        inputs[path] = revision(path, raw)
        encodings[path] = "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8"
        decoded = raw.decode(encodings[path])
        line_endings[path] = re.findall(r"\r\n|\r|\n", decoded)
        buffers[path] = decoded.replace("\r\n", "\n").replace("\r", "\n")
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
            for p in [draft_path] + supp_paths:
                before_txt = buffers[p]
                linked = _rewrite_file_fragments(p, before_txt, fam_key, fam_changed, plan["owners"])
                after_txt, did_reorder = _rewrite_display_family_in_text(
                    linked,
                    fam_key,
                    fam_mapping,
                    safe_section_map=plan.get("safe_section_map"),
                    reorder_sections=(not no_reorder),
                )
                if did_reorder:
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
            if _parse_ref_entries(inline_refs)[1] or any(ln.in_refs for ln in scan_markdown(after_refs)[0]):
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
                _, ref_entries, _, _, parse_errs = _parse_ref_entries(buffers[refs_path], spans)
                refs_in_draft = False
            elif inline_refs:
                if any(ln.in_refs for ln in scan_markdown(after_refs)[0]):
                    print(
                        f"ERROR: Multiple References sections found in {draft_path.name}; "
                        "split independent Appendix or Methods References bibliography into a separate file before renumbering.",
                        file=sys.stderr,
                    )
                    return 1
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
                if changed_cites or refs_reordered:
                    new_refs_block = _reorder_bib(inline_refs if refs_in_draft else buffers[refs_path], ref_entries, spans, new_order)
                    if refs_in_draft:
                        inline_refs = new_refs_block
                    else:
                        buffers[refs_path] = new_refs_block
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

    changes = {}
    for path, content in buffers.items():
        if content == original_buffers[path]:
            continue
        endings = line_endings[path]
        if len(set(endings)) > 1:
            if len(endings) != content.count("\n"):
                print(f"ERROR: Cannot safely preserve mixed line endings after reflow: {path}", file=sys.stderr)
                return 1
            by_line = iter(endings)
            content = re.sub("\n", lambda _: next(by_line), content)
        elif endings:
            content = content.replace("\n", endings[0])
        changes[path] = Change.from_bytes(content.encode(encodings[path]), inputs[path].mode)
    if not args.dry_run:
        commit(changes, inputs)

    result: dict[str, Any] = {
        "dry_run": bool(args.dry_run),
        "citations": cites_result,
        "supp_notes": notes_result,
        "supp_tables": tables_result,
        "external_sync_warnings": external_sync_warnings,
    }
    mode_tag = "(DRY RUN) " if args.dry_run else ""
    lines = [f"Renumber {mode_tag}complete on {draft_path.name}."]
    if cites_result is not None:
        if cites_result["status"] == "already_sequential":
            lines.append(f"  Citations: already_sequential ({len(mapping)} entries, 0 changes).")
        elif cites_result["status"] == "normalized":
            lines.append(f"  Citations: normalized ({len(mapping)} entries, 0 ID changes).")
        elif changed_cites:
            lines.append(
                f"  Citations remapped: {len(changed_cites)}/{len(mapping)} entries changed ({_format_int_remap(changed_cites)})."
            )
        else:
            lines.append(f"  Citations: reordered bibliography ({len(mapping)} entries, 0 ID changes).")
        if updated_supps:
            lines.append(f"  Updated shared-bib supplements: {updated_supps}")
        if skipped_indep_supps:
            lines.append(f"  Skipped independent-bib supplements: {skipped_indep_supps}")
        if skipped_optout_supps:
            lines.append(f"  Skipped supplements (--no-supp-citations): {skipped_optout_supps}")
        for pw in placeholder_warnings:
            lines.append(f"  [WARN] {pw}")
    if notes_result is not None:
        if changed_notes:
            pairs = ", ".join(f"{k}->{v}" for k, v in sorted(changed_notes.items()))
            lines.append(f"  Supplementary Notes remapped ({pairs}); files={notes_result['updated_files']}.")
        elif notes_result.get("reordered_sections"):
            lines.append(f"  Supplementary Notes: reordered sections (0 ID changes); files={notes_result['updated_files']}.")
        else:
            lines.append(f"  Supplementary Notes: {notes_result['status']} (0 changes).")
    if tables_result is not None:
        if changed_tables:
            pairs = ", ".join(f"{k}->{v}" for k, v in sorted(changed_tables.items()))
            lines.append(f"  Supplementary Tables remapped ({pairs}); files={tables_result['updated_files']}.")
        elif tables_result.get("reordered_sections"):
            lines.append(f"  Supplementary Tables: reordered sections (0 ID changes); files={tables_result['updated_files']}.")
        else:
            lines.append(f"  Supplementary Tables: {tables_result['status']} (0 changes).")
    for ew in external_sync_warnings:
        lines.append(f"  [WARN] {ew}")
    emit(result, args.json, lines)
    return 0
