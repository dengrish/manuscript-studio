#!/usr/bin/env python3
"""ms_manuscript.py — Strictly read-only manuscript preflight and audit-diff analysis."""

from __future__ import annotations

import argparse
import collections
import datetime
import glob
import json
import math
import unicodedata
import re
import sys
from pathlib import Path
from typing import Any, Iterator

from ms_core import (
    BRACKET_CITE_RE,
    CAPTION_SEP,
    CAPTION_START_RE,
    HR_RE,
    MASK_TOKEN_RE,
    MdLine,
    PANEL_CONT_RE,
    check_unclosed_blocks,
    collect_link_ref_labels,
    emit,
    expand_panel_letters,
    extract_figure_placeholders,
    load_snapshot_manifest,
    mask_bare_urls,
    mask_spans,
    read_text_utf8,
    resolve_path,
    scan_markdown,
    unmask_spans,
)


# ---------------------------------------------------------------------------
# Constants: spelling, AI tells, display-item patterns, citations
# ---------------------------------------------------------------------------

UK_US_PAIRS = [
    ("analyse", "analyze"), ("analysed", "analyzed"), ("analysing", "analyzing"),
    ("artefact", "artifact"), ("artefacts", "artifacts"),
    ("behaviour", "behavior"), ("behaviours", "behaviors"), ("behavioural", "behavioral"),
    ("catalogue", "catalog"), ("catalogues", "catalogs"),
    ("colour", "color"), ("colours", "colors"), ("coloured", "colored"),
    ("characterise", "characterize"), ("characterised", "characterized"),
    ("characterising", "characterizing"), ("characterisation", "characterization"),
    ("favour", "favor"), ("favoured", "favored"),
    ("generalise", "generalize"), ("generalised", "generalized"), ("generalisation", "generalization"),
    ("grey", "gray"),
    ("labelled", "labeled"), ("labelling", "labeling"),
    ("modelled", "modeled"), ("modelling", "modeling"),
    ("neighbour", "neighbor"), ("neighbours", "neighbors"), ("neighbouring", "neighboring"),
    ("normalise", "normalize"), ("normalised", "normalized"),
    ("normalising", "normalizing"), ("normalisation", "normalization"),
    ("optimise", "optimize"), ("optimised", "optimized"),
    ("optimising", "optimizing"), ("optimisation", "optimization"),
    ("organise", "organize"), ("organised", "organized"), ("organisation", "organization"),
    ("prioritise", "prioritize"), ("prioritisation", "prioritization"),
    ("recognise", "recognize"),
    ("standardise", "standardize"), ("standardised", "standardized"), ("standardisation", "standardization"),
    ("summarise", "summarize"), ("summarised", "summarized"),
    ("tumour", "tumor"), ("tumours", "tumors"),
    ("visualise", "visualize"), ("visualised", "visualized"),
    ("visualising", "visualizing"), ("visualisation", "visualization"),
    ("centre", "center"), ("centres", "centers"), ("centred", "centered"),
]

_PROPER_TAIL = r"(?:[A-Z][a-z]+(?:\s+(?:for|of|and|the|in)\s+|\s+))*[A-Z][a-z]+"
PROPER_NOUN_SPELLING_EXEMPT_RE = re.compile(
    rf"\b(?:National\s+Centers?\s+for\s+{_PROPER_TAIL}|Centers?\s+for\s+Disease\s+Control|"
    r"(?:Wellcome|Sanger|Broad|EMBL|European|Medical|Research|Genomics?|Cancer|Biotechnology|Clinical|Comprehensive)\s+"
    r"(?:[A-Z][a-z]+\s+)*Cent(?:re|er)s?|"
    rf"[A-Z][a-z]+\s+Cent(?:re|er)\s+for\s+{_PROPER_TAIL}|"
    r"(?:eQTL|ENCODE|GWAS)\s+Catalog(?:ue)?s?|Catalogue\s+of\s+Somatic\s+Mutations)\b"
)

AI_TELL_PATTERNS = [
    r"\bdelve[sd]?\b", r"\btapestry\b", r"\bpivotal\b",
    r"\bstands as a testament\b", r"\btestament to\b", r"\bunderscores? the importance\b",
    r"\bshowcas(?:e|es|ed|ing)\b", r"\bmeticulously\b", r"\bat its core\b",
    r"\bthe real question is\b", r"\blet's dive in\b", r"\bit is worth noting that\b",
    r"\bit is important to note that\b", r"\bexciting times\b", r"\bevolving landscape\b",
    r"\bmarking a (?:pivotal|crucial)\b",
]

PROSE_LEAK_RE = re.compile(r"(\[AUTHOR\s+ADVISORY[^\]]*\]|\[TODO[^\]]*\]|\[CITE\]|\[REF\]|\bTODO:|\bFIXME\b|\bTBD\b)")
AUTHOR_PLACEHOLDER_RE = re.compile(r"(\[AUTHOR\s+TO\s+INSERT\b[^\]]*\])", re.IGNORECASE)
_PANDOC_DIV_RE = re.compile(r"^:{3,}(?:\s*$|\s+.*|\s*[A-Za-z_{].*)$")
_PANDOC_FIG_DIV_RE = re.compile(r"^:{3,}\s*figure\b(.*)$", re.IGNORECASE)
_PANDOC_SRC_ATTR_RE = re.compile(r'\bsrc\s*=\s*["\']([^"\']+)["\']', re.IGNORECASE)
_MD_IMG_RE = re.compile(r"!\[[^\]]*\]\((?:<([^>\n]+)>|([^)\s]+))(?:\s+[^)]*)?\)")
SUPERSCRIPT_MAP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")

# Unified read-only display-item patterns (Nature, Science/Cell, PLOS)
# Singular labels match ONE item/range/panel-list (preventing "Fig. 1, 120 genomes" or "Table 1, 5 cohorts").
# Plural labels disallow comma-only continuation after ranges ("Figs. 1–2, 120 genomes") and require comma-only lists
# without "and"/"&" to terminate cleanly at punctuation/EOS (preventing "Figs. 1, 2, 120 genomes").
# Panel continuations require an anchored panel letter, same case, and reject stats/bio tokens ("p-value", "e.g.", "E. coli", "R^2", "N/A").
_PTAIL_GUARD = (
    r"(?!\w|[-–]\w|\.[A-Za-z]|\.\s+[a-z]|[\^/(]|\s*[=<>≈≤≥~]"
    r"|\s+(?:cells?|values?|tests?|scores?|ax(?:is|es)|chromosomes?|strains?|types?|groups?|samples?|isolates?|genes?|clades?)\b)"
)
_DISPLAY_VERB = r"\s+(?:show|summari[sz]e|illustrate|compare|give|depict|present|demonstrate|display|highlight|report|are|provide|indicate|confirm|reveal|contain|list|describe)s?\b"
_PTAIL_COMMA_END = rf"(?=[,;)\]]|\.(?![A-Za-z]|\s+[a-z])|\s+(?:and\b|&)|{_DISPLAY_VERB}|$)"
_LO_PTAIL = (
    rf"(?:"
    rf"(?:\s*,\s*and\s+|\s+and\s+|\s*&\s*)(?-i:[b-z])(?:\s*[–-]\s*(?-i:[b-z]))?{_PTAIL_GUARD}"
    rf"|\s*,\s*(?-i:[b-z])(?:\s*[–-]\s*(?-i:[b-z]))?{_PTAIL_COMMA_END}"
    rf")*"
)
_HI_PTAIL = (
    rf"(?:"
    rf"(?:\s*,\s*and\s+|\s+and\s+|\s*&\s*)(?!I\s+[a-z])(?-i:[B-Z])(?:\s*[–-]\s*(?-i:[B-Z]))?{_PTAIL_GUARD}"
    rf"|\s*,\s*(?-i:[B-Z])(?:\s*[–-]\s*(?-i:[B-Z]))?{_PTAIL_COMMA_END}"
    rf")*"
)


_RANGE_END_GUARD = r"(?!\d|\.\d|,\d{3}(?!\d)|:\d|%|-[A-Za-z]|\s+[A-Za-zµμ]{1,5}/[A-Za-z])"
_LIST_ITEM_GUARD = _RANGE_END_GUARD
_LIST_COMMA_END = r"(?=[;)\]]|,(?!\d)|\.(?!\d)|:(?!\d)|$)"


def _fig_range(pfx: str) -> str:
    return (
        rf"{pfx}\d+(?:"
        rf"(?-i:[a-z])\s*[–-]\s*(?:{pfx}\d+)?(?-i:[a-z])(?!\w){_LO_PTAIL}"
        rf"|(?-i:[A-Z])\s*[–-]\s*(?:{pfx}\d+)?(?-i:[A-Z])(?!\w){_HI_PTAIL}"
        rf"|\s*[–-]\s*{pfx}\d+(?:[a-zA-Z](?!\w)|{_RANGE_END_GUARD})"
        rf")"
    )


def _fig_nonrange(pfx: str) -> str:
    return (
        rf"{pfx}\d+(?:"
        rf"(?-i:[a-z])(?!\w){_LO_PTAIL}"
        rf"|(?-i:[A-Z])(?!\w){_HI_PTAIL}"
        rf"|(?!\d)"
        rf")"
    )


def _fig_single(pfx: str) -> str:
    return rf"(?:{_fig_range(pfx)}|{_fig_nonrange(pfx)})"


def _num_range(pfx: str) -> str:
    return rf"{pfx}\d+\s*[–-]\s*{pfx}\d+{_RANGE_END_GUARD}"


def _num_nonrange(pfx: str) -> str:
    return rf"{pfx}\d+(?!\d)"


def _num_only_single(pfx: str) -> str:
    return rf"{pfx}\d+(?:\s*[–-]\s*{pfx}\d+{_RANGE_END_GUARD})?(?!\d)"


def _plural_list(first_nonrange: str, first_range: str, next_atom: str) -> str:
    guarded_next = rf"{next_atom}{_LIST_ITEM_GUARD}"
    # A second explicit range is distinguishable from a bare measurement
    # after a range ("Figs. 1–2, 42"). Never consume the latter as a target.
    another_range = rf"(?=[sS]?\d+[A-Za-z]?\s*[–-]){guarded_next}"
    return (
        rf"({first_range}(?:(?:\s*,\s*{guarded_next})*(?:\s*,\s*and\s+|\s+and\s+|\s*&\s*){guarded_next}"
        rf"|(?:\s*,\s*{another_range})+(?:{_LIST_COMMA_END}|(?={_DISPLAY_VERB})))?"
        rf"|{first_nonrange}(?:(?:\s*,\s*{guarded_next})*(?:\s*,\s*and\s+|\s+and\s+|\s*&\s*){guarded_next}"
        rf"|(?:\s*,\s*{guarded_next})+{_LIST_COMMA_END})?)"
    )


_MAIN_FIG_ATOM = _fig_single("")
_SUPP_FIG_ATOM = _fig_single("[sS]?")
_REQ_S_FIG_ATOM = _fig_single("[sS]")
_MAIN_NUM_ATOM = _num_only_single("")
_SUPP_NUM_ATOM = _num_only_single("[sS]?")
_REQ_S_NUM_ATOM = _num_only_single("[sS]")
_PLOS_NEXT = rf"(?:{_num_range('[sS]?')}|{_num_nonrange('[sS]?')})"
_PLOS_PLURAL_SPEC = (
    rf"({_num_range('[sS]')}(?:(?:\s*,\s*{_PLOS_NEXT})*(?:\s*,\s*and\s+|\s+and\s+|\s*&\s*){_PLOS_NEXT}|(?:\s*,\s*{_PLOS_NEXT})+)?"
    rf"|{_num_nonrange('[sS]')}(?:(?:\s*,\s*{_PLOS_NEXT})*(?:\s*,\s*and\s+|\s+and\s+|\s*&\s*){_PLOS_NEXT}|(?:\s*,\s*{_PLOS_NEXT})+))"
)

DISPLAY_LABELS = {
    "fig": "Fig.",
    "ed_fig": "Extended Data Fig.",
    "supp_fig": "Supplementary Fig.",
    "table": "Table",
    "ed_table": "Extended Data Table",
    "supp_table": "Supplementary Table",
    "supp_note": "Supplementary Note",
}

_SUPP_PFX = r"(?:Supplementary|Supplemental|Supporting)"
_ED_PFX = r"(?:Extended\s+Data|(?-i:ED))"

# Order matters: more specific prefixes (Extended Data|ED / Supplementary|Supplemental|Supporting / S-prefix) precede generic Fig./Table
CITE_DISPLAY_PATTERNS: list[tuple[str, str]] = [
    (rf"\b{_ED_PFX}\s+Fig(?:ure)?s\.?\s+{_plural_list(_fig_nonrange(''), _fig_range(''), _MAIN_FIG_ATOM)}", "ed_fig"),
    (rf"\b{_ED_PFX}\s+Fig(?:ure)?\.?\s+({_MAIN_FIG_ATOM})", "ed_fig"),
    (rf"\b{_ED_PFX}\s+Tables\s+{_plural_list(_num_nonrange(''), _num_range(''), _MAIN_NUM_ATOM)}", "ed_table"),
    (rf"\b{_ED_PFX}\s+Table\s+({_MAIN_NUM_ATOM})", "ed_table"),
    (rf"\b{_SUPP_PFX}\s+Fig(?:ure)?s\.?\s+{_plural_list(_fig_nonrange('[sS]?'), _fig_range('[sS]?'), _SUPP_FIG_ATOM)}", "supp_fig"),
    (rf"\b{_SUPP_PFX}\s+Fig(?:ure)?\.?\s+({_SUPP_FIG_ATOM})", "supp_fig"),
    (rf"\bFig(?:ure)?s\.?\s+{_plural_list(_fig_nonrange('[sS]'), _fig_range('[sS]'), _SUPP_FIG_ATOM)}", "supp_fig"),
    (rf"\bFig(?:ure)?\.?\s+({_REQ_S_FIG_ATOM})", "supp_fig"),
    (rf"(?<![–-])(?<![–-]\s)\b{_PLOS_PLURAL_SPEC}\s+Figs\.?\b", "supp_fig"),
    (r"\bS(\d+)\s+Fig\b", "supp_fig"),
    (rf"\b{_SUPP_PFX}\s+Tables\s+{_plural_list(_num_nonrange('[sS]?'), _num_range('[sS]?'), _SUPP_NUM_ATOM)}", "supp_table"),
    (rf"\b{_SUPP_PFX}\s+Table\s+({_SUPP_NUM_ATOM})", "supp_table"),
    (rf"\bTables\s+{_plural_list(_num_nonrange('[sS]'), _num_range('[sS]'), _SUPP_NUM_ATOM)}", "supp_table"),
    (rf"\bTable\s+({_REQ_S_NUM_ATOM})", "supp_table"),
    (rf"(?<![–-])(?<![–-]\s)\b{_PLOS_PLURAL_SPEC}\s+Tables\b", "supp_table"),
    (r"\bS(\d+)\s+Table\b", "supp_table"),
    (rf"\b{_SUPP_PFX}\s+Notes\s+{_plural_list(_num_nonrange('[sS]?'), _num_range('[sS]?'), _SUPP_NUM_ATOM)}", "supp_note"),
    (rf"\b{_SUPP_PFX}\s+Note\s+({_SUPP_NUM_ATOM})", "supp_note"),
    (rf"\bNotes\s+{_plural_list(_num_nonrange('[sS]'), _num_range('[sS]'), _SUPP_NUM_ATOM)}", "supp_note"),
    (rf"\bNote\s+({_REQ_S_NUM_ATOM})", "supp_note"),
    (rf"(?<![–-])(?<![–-]\s)\b{_PLOS_PLURAL_SPEC}\s+Texts\b", "supp_note"),
    (r"\bS(\d+)\s+Text\b", "supp_note"),
    (rf"\bFig(?:ure)?s\.?\s+{_plural_list(_fig_nonrange(''), _fig_range(''), _MAIN_FIG_ATOM)}", "fig"),
    (rf"\bFig(?:ure)?\.?\s+({_MAIN_FIG_ATOM})", "fig"),
    (rf"\bTables\s+{_plural_list(_num_nonrange(''), _num_range(''), _MAIN_NUM_ATOM)}", "table"),
    (rf"\bTable\s+({_MAIN_NUM_ATOM})", "table"),
]

_DOTTED_SUB_ATOM = r"[sS]?[1-9]\d*\.\d+(?:\.\d+)*"
_DOTTED_SUB_ITEM = rf"{_DOTTED_SUB_ATOM}(?:\s*[–-]\s*{_DOTTED_SUB_ATOM})?"
_DOTTED_SUB_NEXT = rf"{_DOTTED_SUB_ITEM}{_LIST_ITEM_GUARD}"
_DOTTED_SUB_LIST = (
    rf"({_DOTTED_SUB_ITEM}(?:(?:\s*,\s*{_DOTTED_SUB_NEXT})*(?:\s*,\s*and\s+|\s+and\s+|\s*&\s*){_DOTTED_SUB_NEXT}"
    rf"|(?:\s*,\s*{_DOTTED_SUB_NEXT})+{_LIST_COMMA_END})?)"
)
_SUPP_NOTE_SUBSEC_RE = re.compile(
    rf"\b(?:((?:{_SUPP_PFX}\s+Notes\s+(?:[sS](?=\d))?|Notes\s+[sS](?=\d))){_DOTTED_SUB_LIST}"
    rf"|((?:{_SUPP_PFX}\s+Note\s+(?:[sS](?=\d))?|Note\s+[sS](?=\d)))({_DOTTED_SUB_ITEM}{_LIST_ITEM_GUARD}))\b",
    re.IGNORECASE,
)

_BOLD_DEF_TAIL = rf"(?:{CAPTION_SEP}|\*\*\s*$)"
_STANDALONE_BOLD_ANCHOR_RE = re.compile(
    rf"^\*\*(?:(?:{_ED_PFX}|{_SUPP_PFX})\s+(?:Fig(?:ure)?\.?|Table|Note)\s*S?\d+|(?:Fig(?:ure)?\.?|Table|Note)\s*S?\d+|S\d+\s+(?:Fig|Table|Text))\*\*\s*$",
    re.IGNORECASE,
)
_LEGEND_LIST_HEADING_RE = re.compile(
    r"^(?:\d+[.)]\s+)?"
    r"(?:(?:(?:main|extended data|supplementary|supplemental|supporting)\s+)?(?:figure\s+)?legends?"
    r"|(?:main|extended data|supplementary|supplemental|supporting)\s+(?:figures?|tables?)"
    r"|figures?|tables?)(?:\s*[:—–-].*)?(?:\s+#+)?\s*$",
    re.IGNORECASE,
)

DEF_ANCHOR_PATTERNS: list[tuple[str, str]] = [
    (rf"(?:^#+\s*|!\[){_ED_PFX} Fig(?:ure)?\.?\s*(\d+)\b", "ed_fig"),
    (rf"^\*\*{_ED_PFX} Fig(?:ure)?\.?\s*(\d+){_BOLD_DEF_TAIL}", "ed_fig"),
    (rf"(?:^#+\s*|!\[)(?:{_SUPP_PFX} Fig(?:ure)?\.?\s*[sS]?|Fig(?:ure)?\.?\s*[sS])(\d+)\b", "supp_fig"),
    (rf"^\*\*(?:{_SUPP_PFX} Fig(?:ure)?\.?\s*[sS]?|Fig(?:ure)?\.?\s*[sS])(\d+){_BOLD_DEF_TAIL}", "supp_fig"),
    (r"(?:^#+\s*|!\[)[sS](\d+)\s+Fig\b", "supp_fig"),
    (rf"^\*\*[sS](\d+)\s+Fig{_BOLD_DEF_TAIL}", "supp_fig"),
    (r"(?:^#+\s*|!\[)Fig(?:ure)?\.?\s*(\d+)\b", "fig"),
    (rf"^\*\*Fig(?:ure)?\.?\s*(\d+){_BOLD_DEF_TAIL}", "fig"),
    (rf"^#+\s*{_ED_PFX} Table\s*(\d+)\b", "ed_table"),
    (rf"^\*\*{_ED_PFX} Table\s*(\d+){_BOLD_DEF_TAIL}", "ed_table"),
    (rf"^#+\s*(?:{_SUPP_PFX} Table\s*[sS]?|Table\s*[sS])(\d+)\b", "supp_table"),
    (rf"^\*\*(?:{_SUPP_PFX} Table\s*[sS]?|Table\s*[sS])(\d+){_BOLD_DEF_TAIL}", "supp_table"),
    (r"^#+\s*[sS](\d+)\s+Table\b", "supp_table"),
    (rf"^\*\*[sS](\d+)\s+Table{_BOLD_DEF_TAIL}", "supp_table"),
    (r"^#+\s*Table\s*(\d+)\b", "table"),
    (rf"^\*\*Table\s*(\d+){_BOLD_DEF_TAIL}", "table"),
    (rf"^#+\s*(?:{_SUPP_PFX} Note\s*[sS]?|Note\s*[sS])(\d+)\b", "supp_note"),
    (rf"^\*\*(?:{_SUPP_PFX} Note\s*[sS]?|Note\s*[sS])(\d+){_BOLD_DEF_TAIL}", "supp_note"),
    (r"^#+\s*[sS](\d+)\s+Text\b", "supp_note"),
    (rf"^\*\*[sS](\d+)\s+Text{_BOLD_DEF_TAIL}", "supp_note"),
]


# ---------------------------------------------------------------------------
# Words, sections, legends & GFM tables
# ---------------------------------------------------------------------------

def _prose_blocks(scanned: list[MdLine]) -> Iterator[list[MdLine]]:
    """Partition *all* source lines, merging soft continuations only.

    Both preflight and renumber use these boundaries. Keep the physical lines
    for diagnostics and rewriting. Callers still skip opaque and exempt rows.
    """
    block: list[MdLine] = []
    for ln in scanned:
        s = ln.clean_text.strip()
        isolated = (
            ln.is_opaque or ln.heading_level or not s or s.startswith(("|", "<!--"))
            or HR_RE.match(s) or _PANDOC_DIV_RE.match(s)
            or re.match(r"^\[(?!\^)[^\]]+\]:", s)
        )
        starts = (
            isolated or re.match(r"^(?:[-+*]|\d+[.)])\s+|^>", s)
            or CAPTION_START_RE.match(s) or _STANDALONE_BOLD_ANCHOR_RE.match(s)
        )
        if block and (
            starts or block[-1].lineno + 1 != ln.lineno
            or block[-1].in_refs != ln.in_refs
            or block[-1].text.endswith(("  ", "\\"))
        ):
            yield block
            block = []
        if isolated:
            yield [ln]
        else:
            block.append(ln)
    if block:
        yield block


def _readable_blocks(
    scanned: list[MdLine], ph_lines: set[int], legend_lines: set[int], *, include_refs: bool = False
) -> Iterator[list[MdLine]]:
    # Preserve line-number gaps, including omitted placeholder instructions.
    yield from _prose_blocks([
        ln for ln in scanned
        if not ln.is_opaque and (include_refs or not ln.in_refs)
        and (ln.lineno not in ph_lines or ln.lineno in legend_lines)
        and not _PANDOC_DIV_RE.match(ln.clean_text.strip())
        and not re.match(r"^\s*\[(?!\^)[^\]]+\]:", ln.clean_text)
    ])


def _visible_text(text: str, link_refs: set[str] | None = None, *, prose_only: bool = False) -> str:
    """Retain visible link labels and adjacent text, never count image metadata.

    For word telemetry keep inline code and maths as before. Spelling and
    editorial checks ignore these spans. Block boundaries are handled outside.
    """
    masked, saved = mask_spans(
        text, defined_link_refs=link_refs or set(),
        mask_code=prose_only, mask_math=prose_only,
    )
    visible = []
    for span in saved:
        if span.startswith("["):
            # A label may itself contain brackets. Find the matching closer.
            depth = 1
            for i, char in enumerate(span[1:], 1):
                if char == "[":
                    depth += 1
                elif char == "]":
                    depth -= 1
                    if depth == 0:
                        # Keep editorial marker delimiters even inside a link.
                        visible.append(span[:i + 1] if prose_only else span[1:i])
                        break
            else:
                visible.append(" ")
        else:
            visible.append(" ")
    return unmask_spans(masked, visible)


def _displayed_heading(text: str, link_refs: set[str]) -> str:
    heading = _visible_text(text, link_refs)
    return re.sub(r"(?<!\w)(\*{1,3}|_{1,3}|\x60+|~~)(?=\S)(.+?)(?<=\S)\1(?!\w)", r"\2", heading)


def _count_words(text: str) -> int:
    cleaned = BRACKET_CITE_RE.sub(" ", _visible_text(text))
    # Keep one word for decomposed accents and for scripts with combining marks.
    cleaned = "".join(c for c in unicodedata.normalize("NFC", cleaned) if not unicodedata.category(c).startswith("M"))
    return len(re.findall(r"[^\W_]+(?:[.,'’–-][^\W_]+)*", cleaned))


def _looks_like_doc_title_h1(heading: str, role: str) -> bool:
    if re.match(r"^\d+[.)]\s+", heading):
        return False
    return role == "other" or (bool(re.search(r"[:—-]", heading)) and len(heading.split()) >= 4)


def _first_non_comment_idx(lines: list[MdLine]) -> int | None:
    for i, ln in enumerate(lines):
        if ln.in_comment:
            continue
        if ln.clean_text.strip():
            return i
    return None


_METHODS_SUBSEC_START_RE = re.compile(
    r"^(?:data|sample|statistical|model|computational|experimental|sequencing|alignment|"
    r"cohort|preprocessing|evaluation|benchmark|software|code|training|validation|simulation|protocol)\b",
    re.IGNORECASE,
)


def _split_sections(scanned: list[MdLine]) -> list[dict[str, Any]]:
    has_fm = any(ln.in_frontmatter for ln in scanned)
    non_fm = [ln for ln in scanned if not ln.in_fence and not ln.in_frontmatter]
    first_nonempty_idx = _first_non_comment_idx(non_fm)

    core_roles = {"abstract", "intro", "results", "discussion"}
    hybrid_h1_roles = {"methods", "legends", "references", "backmatter"}

    first_is_title_h1 = False
    first_h1_role = "other"
    if first_nonempty_idx is not None and non_fm[first_nonempty_idx].heading_level == 1:
        fh = non_fm[first_nonempty_idx].heading_text
        first_h1_role = _classify_section(fh)
        first_is_title_h1 = _looks_like_doc_title_h1(fh, first_h1_role)

    later_h1_roles: set[str] = set()
    later_h1_core = 0
    h1_rec_eff = 0
    h1_core_eff = 0
    h2_roles: list[str] = []
    for i, ln in enumerate(non_fm):
        if ln.heading_level == 1:
            r = _classify_section(ln.heading_text)
            if i != first_nonempty_idx:
                later_h1_roles.add(r)
                if r in core_roles:
                    later_h1_core += 1
            if not (i == first_nonempty_idx and first_is_title_h1):
                if r != "other":
                    h1_rec_eff += 1
                if r in core_roles:
                    h1_core_eff += 1
        elif ln.heading_level == 2:
            h2_roles.append(_classify_section(ln.heading_text))

    h2_core = sum(1 for r in h2_roles if r in core_roles)
    h1_wins_over_h2 = (
        h2_core == 0
        or h1_core_eff >= 2
        or (h1_core_eff == 1 and later_h1_core >= 1 and h2_core <= 1)
    )
    split_level = 1 if ((h1_rec_eff >= 2 and h1_wins_over_h2) or (h1_rec_eff == 1 and not h2_roles)) else 2
    keep_first_h1_in_preamble = (
        split_level == 1
        and first_is_title_h1
        and (
            (not has_fm and first_h1_role not in {"intro", "results"})
            or (first_h1_role == "other" and bool(later_h1_roles & {"abstract", "intro", "results"}))
            or (first_h1_role != "other" and first_h1_role in later_h1_roles)
        )
    )

    sections: list[dict[str, Any]] = []
    cur_heading = "__PREAMBLE__"
    cur_heading_line = 1
    cur_level = 0
    cur_lines: list[MdLine] = []
    in_hybrid_h1 = False
    hybrid_pre_body = False
    hybrid_has_later_results = False
    seen_body_h2 = False
    for i, ln in enumerate(non_fm):
        if split_level == 2 and ln.heading_level == 1 and i != first_nonempty_idx:
            h1_role = _classify_section(ln.heading_text)
            if h1_role in hybrid_h1_roles:
                sections.append({"heading": cur_heading, "heading_line": cur_heading_line, "level": cur_level, "lines": cur_lines})
                cur_heading = ln.heading_text
                cur_heading_line = ln.lineno
                cur_level = 1
                cur_lines = []
                in_hybrid_h1 = True
                hybrid_pre_body = (h1_role == "methods" and not seen_body_h2)
                hybrid_has_later_results = hybrid_pre_body and any(
                    non_fm[k].heading_level == 2 and _classify_section(non_fm[k].heading_text) == "results"
                    for k in range(i + 1, len(non_fm))
                )
                continue
            in_hybrid_h1 = False
            hybrid_pre_body = False
        if split_level == 2 and in_hybrid_h1 and ln.heading_level == 2:
            h2_txt = ln.heading_text
            h2_r = _classify_section(h2_txt)
            if h2_r in {"results", "discussion"} or (
                hybrid_pre_body
                and not hybrid_has_later_results
                and h2_r == "other"
                and len(h2_txt.split()) >= 5
                and not _METHODS_SUBSEC_START_RE.match(h2_txt)
            ):
                in_hybrid_h1 = False
                hybrid_pre_body = False
        if ln.heading_level == split_level and not in_hybrid_h1:
            if i == first_nonempty_idx and keep_first_h1_in_preamble:
                cur_lines.append(ln)
                continue
            sections.append({"heading": cur_heading, "heading_line": cur_heading_line, "level": cur_level, "lines": cur_lines})
            cur_heading = ln.heading_text
            cur_heading_line = ln.lineno
            cur_level = split_level
            if split_level == 2 and _classify_section(cur_heading) in {"results", "discussion"}:
                seen_body_h2 = True
            cur_lines = []
        else:
            cur_lines.append(ln)
    sections.append({"heading": cur_heading, "heading_line": cur_heading_line, "level": cur_level, "lines": cur_lines})
    return sections


def _classify_section(heading: str) -> str:
    h = re.sub(r"\s+#+$", "", heading.lower().strip())
    if h == "__preamble__":
        return "preamble"
    h_clean = re.sub(r"^\d+[.)]\s+", "", h)
    if re.match(
        r"^(?:reporting summary|acknowledge?ments?|author contributions?|competing interests?|"
        r"declaration of interests?|resource availability|key resources table|lead contact|"
        r"(?:data|code)\s+availability|(?:data|code)\s+(?:and|&)\s+(?:code|data)\s+availability|"
        r"ethics(?:\s+(?:statement|approval))?|"
        r"funding|inclusion and ethics|peer review information|additional information)(?:\s*[:—–-].*)?$",
        h_clean,
    ):
        return "backmatter"
    if re.match(
        r"^(?:author summary|one-sentence summary|significance statement|highlights|etoc(?:\s+blurb)?)(?:\s*[:—–-].*)?$",
        h_clean,
    ):
        return "companion_summary"
    if re.match(r"^(?:abstract|summary|structured abstract)(?:\s*[:—–-].*)?$", h_clean):
        return "abstract"
    if re.match(r"^(?:introduction|background)(?:\s*[:—–-].*)?$", h_clean):
        return "intro"
    if re.match(r"^(?:main|results?\s+and\s+discussion|results?)(?:\s*[:—–-].*)?$", h_clean):
        return "results"
    if re.match(r"^(?:discussion|conclusions?|limitations of the study)(?:\s*[:—–-].*)?$", h_clean):
        return "discussion"
    if re.match(r"^(?:online\s+|star(?:\s+|\s*★\s*)|materials\s+(?:and|&)\s+|experimental\s+)?methods(?:\s*[:—–-].*)?$", h_clean):
        return "methods"
    if re.match(
        r"^(?:(?:main|extended data|supplementary|supplemental|supporting)\s+)?(?:figure\s+)?legends?(?:\s*[:—–-].*)?$|"
        r"^(?:extended data(?:\s+(?:figures?|tables?))?|(?:supplementary|supplemental|supporting)\s+(?:information|materials?|figures?|tables?|notes?|data)|(?:main\s+)?(?:figures?|tables?))(?:\s*[:—–-].*)?$",
        h_clean,
    ):
        return "legends"
    if re.match(
        r"^(?:(?:(?:supplementary|supplemental|supporting)(?:\s+(?:information|materials?))?|extended data|(?:online|star)\s+methods|methods)\s+)?(?:references(?:\s+and\s+notes)?|bibliography)(?:\s*[:—–-].*)?$",
        h_clean,
    ):
        return "references"
    return "other"


def _legend_list_section_lines(scanned: list[MdLine]) -> set[int]:
    """Return line numbers inside dedicated Figure/Table Legend sections (excluding Contents sub-blocks)."""
    in_leg_sec = False
    leg_level = 0
    in_contents = False
    contents_level = 0
    lines: set[int] = set()
    for ln in scanned:
        if ln.is_opaque or ln.in_refs:
            continue
        if ln.heading_level > 0:
            htxt = ln.heading_text
            if in_contents and ln.heading_level <= contents_level:
                in_contents = False
            if in_leg_sec and ln.heading_level <= leg_level:
                in_leg_sec = False
            if _LEGEND_LIST_HEADING_RE.match(htxt):
                in_leg_sec = True
                leg_level = ln.heading_level
                in_contents = False
                continue
            if in_leg_sec and re.match(r"^(?:table of )?contents\b", htxt, re.IGNORECASE):
                in_contents = True
                contents_level = ln.heading_level
                continue
        if in_leg_sec and not in_contents:
            lines.add(ln.lineno)
    return lines


def _extract_prose_only(lines: list[MdLine], excluded_lines: set[int]) -> str:
    out: list[str] = []
    in_caption = False
    i = 0
    while i < len(lines):
        ln = lines[i]
        if ln.is_opaque or ln.lineno in excluded_lines:
            if not ln.in_comment:
                in_caption = False
            i += 1
            continue
        raw_txt = ln.prose_text
        s = raw_txt.strip()
        if not s:
            if in_caption and i + 1 < len(lines) and PANEL_CONT_RE.match(lines[i + 1].clean_text.strip()):
                i += 1
                continue
            in_caption = False
            out.append("")
            i += 1
            continue
        if ln.heading_level or s.startswith("|") or _PANDOC_DIV_RE.match(s) or HR_RE.match(s):
            in_caption = False
            i += 1
            continue
        if CAPTION_START_RE.match(s) or _STANDALONE_BOLD_ANCHOR_RE.match(s):
            in_caption = True
            i += 1
            continue
        if not in_caption:
            out.append(raw_txt)
        i += 1
    return "\n".join(out)


def _extract_legends(
    scanned: list[MdLine],
    placeholders: list[dict[str, Any]],
    ph_lines: set[int],
    legend_list_lines: set[int] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], set[int]]:
    main_legends: list[dict[str, Any]] = []
    ed_legends: list[dict[str, Any]] = []
    used_lines: set[int] = set()
    leg_list_set = legend_list_lines if legend_list_lines is not None else _legend_list_section_lines(scanned)

    def _is_cap_start(text: str, lineno: int) -> bool:
        if CAPTION_START_RE.match(text) or _STANDALONE_BOLD_ANCHOR_RE.match(text):
            return True
        if lineno in leg_list_set and re.match(r"^[-*]\s+", text):
            stripped = re.sub(r"^[-*]\s+", "", text)
            if CAPTION_START_RE.match(stripped) or _STANDALONE_BOLD_ANCHOR_RE.match(stripped):
                return True
        return False

    def _collect_legend_body(start_idx: int, para: list[str]) -> int:
        j = start_idx
        while j < len(scanned):
            cln = scanned[j]
            if cln.in_fence or cln.in_frontmatter or cln.in_math or cln.in_refs or cln.lineno in ph_lines:
                break
            if cln.in_comment:
                j += 1
                continue
            nxt = cln.clean_text.strip()
            if not nxt:
                k = j + 1
                while k < len(scanned) and scanned[k].in_comment:
                    k += 1
                if (
                    k < len(scanned)
                    and not scanned[k].in_fence
                    and not scanned[k].in_frontmatter
                    and not scanned[k].in_math
                    and not scanned[k].in_refs
                    and scanned[k].lineno not in ph_lines
                    and PANEL_CONT_RE.match(scanned[k].clean_text.strip())
                ):
                    j = k
                    continue
                break
            if nxt.startswith(("#", "![", "<!--", "|")) or _PANDOC_DIV_RE.match(nxt) or HR_RE.match(nxt) or _is_cap_start(nxt, cln.lineno):
                break
            para.append(nxt)
            used_lines.add(cln.lineno)
            j += 1
        return j

    def _skip_blank_and_comments(idx: int) -> int:
        j = idx
        while j < len(scanned):
            cln = scanned[j]
            if cln.in_fence or cln.in_frontmatter or cln.in_math or cln.in_refs or cln.lineno in ph_lines:
                break
            if cln.in_comment or not cln.clean_text.strip():
                j += 1
                continue
            break
        return j

    i = 0
    while i < len(scanned):
        ln = scanned[i]
        if ln.is_opaque or ln.in_refs or ln.lineno in ph_lines:
            i += 1
            continue
        s = ln.clean_text.strip()
        s_cap = re.sub(r"^[-*]\s+", "", s) if (ln.lineno in leg_list_set and re.match(r"^[-*]\s+", s)) else s

        m_main = re.match(rf"^\*\*(Fig\.?\s*\d+|Figure\s*\d+){CAPTION_SEP}", s_cap, re.IGNORECASE)
        m_ed = re.match(rf"^\*\*({_ED_PFX} Fig(?:ure)?\.?\s*\d+){CAPTION_SEP}", s_cap, re.IGNORECASE)
        m_bare_main = None if (m_main or m_ed) else re.match(r"^\*\*(Fig\.?\s*\d+|Figure\s*\d+)\*\*\s*$", s_cap, re.IGNORECASE)
        m_bare_ed = None if (m_main or m_ed or m_bare_main) else re.match(
            rf"^\*\*({_ED_PFX} Fig(?:ure)?\.?\s*\d+)\*\*\s*$", s_cap, re.IGNORECASE
        )
        m_h_main = None if (m_main or m_ed or m_bare_main or m_bare_ed) else re.match(
            r"^#{2,4}\s+(Fig\.?\s*\d+|Figure\s*\d+)(?:\s*(?:\||\.|:|—|[–-]\s+)|(?:\s+#+)?\s*$)", s, re.IGNORECASE
        )
        m_h_ed = None if (m_main or m_ed or m_bare_main or m_bare_ed or m_h_main) else re.match(
            rf"^#{{2,4}}\s+({_ED_PFX} Fig(?:ure)?\.?\s*\d+)(?:\s*(?:\||\.|:|—|[–-]\s+)|(?:\s+#+)?\s*$)", s, re.IGNORECASE
        )

        if m_main or m_ed:
            is_ed = bool(m_ed)
            label = (m_ed or m_main).group(1)  # type: ignore[union-attr]
            para = [s_cap]
            used_lines.add(ln.lineno)
            j = _collect_legend_body(i + 1, para)
            entry = {"label": label, "words": _count_words(" ".join(para)), "line": ln.lineno, "source": "caption", "text": " ".join(para)}
            (ed_legends if is_ed else main_legends).append(entry)
            i = j
            continue

        if m_bare_main or m_bare_ed or m_h_main or m_h_ed:
            is_heading = bool(m_h_main or m_h_ed)
            is_ed = bool(m_bare_ed or m_h_ed)
            label = (m_bare_ed or m_bare_main or m_h_ed or m_h_main).group(1)  # type: ignore[union-attr]
            j = _skip_blank_and_comments(i + 1)
            # Defer if immediately followed by a placeholder or bold caption; if followed by an image, peek past it
            if j < len(scanned):
                nxt_ln = scanned[j]
                if nxt_ln.lineno in ph_lines:
                    i += 1
                    continue
                if not nxt_ln.in_fence and not nxt_ln.in_frontmatter and not nxt_ln.in_math and not nxt_ln.in_refs:
                    first_nxt = nxt_ln.clean_text.strip()
                    if _is_cap_start(first_nxt, nxt_ln.lineno):
                        i += 1
                        continue
                    if first_nxt.startswith("!["):
                        k = j + 1
                        while k < len(scanned):
                            k = _skip_blank_and_comments(k)
                            if k < len(scanned) and not scanned[k].in_fence and not scanned[k].in_math and scanned[k].clean_text.strip().startswith("!["):
                                k += 1
                                continue
                            break
                        if k < len(scanned):
                            kln = scanned[k]
                            if kln.lineno in ph_lines or (
                                not kln.in_fence
                                and not kln.in_frontmatter
                                and not kln.in_math
                                and not kln.in_refs
                                and _is_cap_start(kln.clean_text.strip(), kln.lineno)
                            ):
                                i += 1
                                continue
                        j = k
            head_txt = re.sub(r"\s+#+$", "", re.sub(r"^#{2,4}\s+", "", s)) if is_heading else s_cap
            para = [head_txt]
            used_lines.add(ln.lineno)
            j = _collect_legend_body(j, para)
            entry = {
                "label": label,
                "words": _count_words(" ".join(para)),
                "line": ln.lineno,
                "source": "heading" if is_heading else "caption",
                "text": " ".join(para),
            }
            (ed_legends if is_ed else main_legends).append(entry)
            i = j
            continue
        i += 1

    for ph in placeholders:
        combined = " ".join(x for x in (ph.get("title", ""), ph.get("draft_legend", "")) if x).strip()
        if not combined:
            continue
        entry = {"label": ph["label"], "words": _count_words(combined), "line": ph["start_line"], "source": "placeholder", "text": combined}
        if re.match(r"^(?:Fig\.?|Figure)\s*\d+\b", ph["label"], re.IGNORECASE):
            main_legends.append(entry)
        elif re.match(rf"^{_ED_PFX} Fig(?:ure)?\.?\s*\d+\b", ph["label"], re.IGNORECASE):
            ed_legends.append(entry)
    return main_legends, ed_legends, used_lines


def _split_gfm_cells(row: str) -> list[str]:
    s = row.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        bs = 0
        k = len(s) - 2
        while k >= 0 and s[k] == "\\":
            bs += 1
            k -= 1
        if bs % 2 == 0:
            s = s[:-1]

    cells: list[str] = []
    cur: list[str] = []
    code_delim_len = 0
    i = 0
    while i < len(s):
        ch = s[i]
        if ch == "\\" and i + 1 < len(s) and code_delim_len == 0:
            if s[i + 1] == "|":
                cur.append("|")
                i += 2
                continue
            if s[i + 1] == "\\":
                cur.append("\\\\")
                i += 2
                continue
        if ch == "`":
            j = i
            while j < len(s) and s[j] == "`":
                j += 1
            run_len = j - i
            if code_delim_len == 0:
                code_delim_len = run_len
            elif run_len == code_delim_len:
                code_delim_len = 0
            cur.append(s[i:j])
            i = j
            continue
        if ch == "|" and code_delim_len == 0:
            cells.append("".join(cur))
            cur = []
            i += 1
            continue
        cur.append(ch)
        i += 1
    cells.append("".join(cur))
    return cells


def _check_gfm_tables(scanned: list[MdLine]) -> list[str]:
    issues: list[str] = []
    lines = [ln for ln in scanned if not ln.is_opaque]
    i = 0
    while i < len(lines) - 1:
        ln, nxt = lines[i], lines[i + 1]
        if (
            nxt.lineno == ln.lineno + 1
            and "|" in ln.clean_text
            and not ln.clean_text.lstrip().startswith("<!--")
            and re.match(r"^\s*\|?[\s:-]+\|[\s|:-]*$", nxt.clean_text)
        ):
            header_cols = len(_split_gfm_cells(ln.clean_text))
            sep_cols = len(_split_gfm_cells(nxt.clean_text))
            if sep_cols != header_cols:
                issues.append(f"Line {nxt.lineno}: GFM table separator has {sep_cols} columns (expected {header_cols} from line {ln.lineno}).")
            j = i + 2
            while (
                j < len(lines)
                and lines[j].lineno == lines[j - 1].lineno + 1
                and "|" in lines[j].clean_text
                and lines[j].clean_text.strip()
                and not lines[j].clean_text.lstrip().startswith("<!--")
            ):
                data_cols = len(_split_gfm_cells(lines[j].clean_text))
                if data_cols != header_cols:
                    issues.append(f"Line {lines[j].lineno}: GFM table row has {data_cols} columns (expected {header_cols} from line {ln.lineno}).")
                j += 1
            i = j
            continue
        i += 1
    return issues


# ---------------------------------------------------------------------------
# Display-item anchor & sequential order inspection (read-only)
# ---------------------------------------------------------------------------

# Limit work on nonsensical or malicious ranges. Never silently treat a
# rejected span as just its endpoints in a write plan.
_MAX_RANGE_SPAN = 10_000


def _expand_num_list(spec: str, issues: list[str] | None = None) -> list[tuple[str, str]]:
    def panels(num: str, raw: str) -> list[tuple[str, str]]:
        letters = expand_panel_letters(raw)
        if not letters:
            if issues is not None:
                issues.append(f"Reversed panel range {num}{raw}.")
            letters = [raw[0].lower(), raw[-1].lower()]
        return [(num, letter) for letter in letters]

    results: list[tuple[str, str]] = []
    parts = re.split(r"\s*,\s*and\s+|\s*,\s*|\s+and\s+|\s*&\s*", spec.strip(), flags=re.IGNORECASE)
    last_num: str | None = None
    for part in parts:
        part = part.strip()
        if not part:
            continue
        m_rng = re.fullmatch(r"([sS]?)(\d+)([a-zA-Z]?)\s*[–-]\s*([sS]?)(\d+)([a-zA-Z]?)", part)
        if m_rng:
            a, b = int(m_rng.group(2)), int(m_rng.group(5))
            pa, pb = m_rng.group(3), m_rng.group(6)
            if a == b and pa and pb:
                results.extend(panels(str(a), f"{pa}-{pb}"))
                last_num = str(a)
            elif a <= b and (b - a) <= _MAX_RANGE_SPAN:
                for n in range(a, b + 1):
                    pl = pa.lower() if (n == a and pa) else (pb.lower() if (n == b and pb) else "")
                    results.append((str(n), pl))
                last_num = str(b)
            else:
                if issues is not None:
                    issues.append(f"Reversed or oversized display range {part} (maximum span {_MAX_RANGE_SPAN}).")
                results.append((str(a), pa.lower()))
                if b != a or pb.lower() != pa.lower():
                    results.append((str(b), pb.lower()))
                last_num = str(b)
            continue
        m_single = re.fullmatch(r"([sS]?)(\d+)([a-zA-Z](?:\s*[–-]\s*[a-zA-Z])?)?", part)
        if m_single:
            num = m_single.group(2)
            last_num = num
            p_raw = m_single.group(3) or ""
            if p_raw:
                results.extend(panels(num, p_raw))
            else:
                results.append((num, ""))
            continue
        if last_num is not None and re.fullmatch(r"[a-zA-Z](?:\s*[–-]\s*[a-zA-Z])?", part):
            results.extend(panels(last_num, part))
    return results


def _contents_lines(scanned: list[MdLine]) -> set[int]:
    """A contents list is neither a set of declarations nor body callouts."""
    rows: set[int] = set()
    in_contents = False
    for ln in scanned:
        if ln.is_opaque or ln.in_refs:
            continue
        if ln.heading_level:
            in_contents = bool(re.fullmatch(
                r"(?:table of )?contents\s*:?", ln.heading_text, re.I
            ))
        elif in_contents:
            rows.add(ln.lineno)
    return rows


def _display_source(ln: MdLine, legend_list: set[int]) -> str:
    s = ln.prose_text.strip()
    if ln.heading_level:
        # Normalize Setext and ATX for shared declaration patterns.
        return "# " + re.sub(r"^(?:#{1,6}\s+)?(?:\*\*)?", "", s)
    if ln.lineno in legend_list:
        return re.sub(r"^[-*]\s+", "", s)
    return s


def _collect_defined_anchors(
    scanned_files: list[list[MdLine]], placeholders: list[dict[str, Any]],
    *, locations: dict[tuple[str, str, str], list[str]] | None = None,
    filenames: list[str] | None = None,
) -> tuple[dict[str, set[str]], dict[tuple[str, str], set[str]]]:
    anchors: dict[str, set[str]] = {k: set() for k in DISPLAY_LABELS}
    ph_panels: dict[tuple[str, str], set[str]] = {}

    for ph in placeholders:
        lbl = ph["label"].strip()
        for pat, bucket in [
            (rf"^{_ED_PFX} Fig(?:ure)?\.?\s*(\d+)\b", "ed_fig"),
            (rf"^(?:{_SUPP_PFX} Fig(?:ure)?\.?\s*[sS]?|Fig(?:ure)?\.?\s*[sS])(\d+)\b", "supp_fig"),
            (r"^[sS](\d+)\s+Fig\b", "supp_fig"),
            (r"^Fig(?:ure)?\.?\s*(\d+)\b", "fig"),
        ]:
            m = re.match(pat, lbl, re.IGNORECASE)
            if m:
                if locations is not None:
                    locations.setdefault((bucket, m.group(1), "placeholder"), []).append(
                        f"{ph['file']}:{ph['start_line']}"
                    )
                anchors[bucket].add(m.group(1))
                if ph.get("panels"):
                    ph_panels[(bucket, m.group(1))] = set(ph["panels"])
                break

    for i, scanned in enumerate(scanned_files):
        leg_list_lines = _legend_list_section_lines(scanned)
        contents = _contents_lines(scanned)
        for ln in scanned:
            if ln.is_opaque or ln.in_refs or ln.lineno in contents:
                continue
            s = _display_source(ln, leg_list_lines)
            s, _ = mask_spans(s, mask_links=False, mask_urls=False)
            # Inline image alt text can declare a figure, although the
            # scanner deliberately excludes the image from ordinary prose.
            for start, end in ln.protected_spans:
                if ln.text.startswith("![", start):
                    s += " " + ln.text[start:end].split("](", 1)[0] + "]"
            for pat, bucket in DEF_ANCHOR_PATTERNS:
                for m in re.finditer(pat, s, re.IGNORECASE):
                    if re.match(r"\.\d", s[m.end(1):]):
                        continue  # Subsections do not supply a missing root.
                    anchors[bucket].add(m.group(1))
                    if locations is not None:
                        # Image + caption + placeholder often describe one figure.
                        kind = "image" if m.group().startswith("![") else "heading" if ln.heading_level else "caption"
                        name = filenames[i] if filenames else f"file {i + 1}"
                        locations.setdefault((bucket, m.group(1), kind), []).append(f"{name}:{ln.lineno}")
    return anchors, ph_panels


_MD_INLINE_IMG_RE = re.compile(r"!\[[^\]]*\]\((?:<[^>\n]+>|[^)\n]*)\)|!\[[^\]]*\]\[[^\]]*\]")
_MD_LINK_DEST_RE = re.compile(r"\]\(((?:<[^>\n]+>|[^)\n]*))\)")
_MD_REF_LINK_TARGET_RE = re.compile(r"\](\[[^\]]+\])")


def _mask_md_links_and_images_for_display(
    line: str,
    saved: list[str],
    family: str,
    mapping: dict[int, int] | None = None,
) -> str:
    """Mask images, external HTTP(S) links, and relative link destinations while keeping internal link labels rewritable."""
    def _save(txt: str) -> str:
        idx = len(saved)
        saved.append(txt)
        return f"\x00MSK{idx}\x00"

    out = _MD_INLINE_IMG_RE.sub(lambda m: _save(m.group(0)), line)
    def _ext_link_repl(m: re.Match[str]) -> str:
        dest = m.group(1).strip().strip("<>")
        if dest.lower().startswith(("http://", "https://")):
            return _save(m.group(0))
        m_msk = MASK_TOKEN_RE.fullmatch(dest)
        if m_msk and int(m_msk.group(1)) < len(saved) and saved[int(m_msk.group(1))].lower().startswith(("http://", "https://")):
            return _save(m.group(0))
        return m.group(0)

    out = re.sub(r"\[[^\]]*\]\(((?:<[^>\n]+>|[^)\n]*))\)", _ext_link_repl, out)
    frag_noun = "note" if family == "supp_note" else "table"
    frag_re = re.compile(
        rf"^(#(?:(?:supplementary|supplemental|supporting)-{frag_noun}-s?|{frag_noun}-s))(\d+)([A-Za-z0-9_-]*)$",
        re.IGNORECASE,
    )

    def _dest_repl(m: re.Match[str]) -> str:
        dest = m.group(1)
        if mapping:
            mf = frag_re.match(dest.strip())
            if mf:
                old_n = int(mf.group(2))
                if old_n in mapping:
                    dest = f"{mf.group(1)}{mapping[old_n]}{mf.group(3)}"
        return "]" + _save(f"({dest})")

    out = _MD_LINK_DEST_RE.sub(_dest_repl, out)
    out = _MD_REF_LINK_TARGET_RE.sub(lambda m: "]" + _save(m.group(1)), out)
    out = mask_bare_urls(out, saved)
    return out


def _collect_cited_anchors(
    scanned: list[MdLine], placeholder_lines: set[int], legend_lines: set[int],
    range_issues: list[str] | None = None,
) -> tuple[dict[str, set[str]], dict[tuple[str, str], set[str]], dict[str, list[int]]]:
    cited: dict[str, set[str]] = {k: set() for k in DISPLAY_LABELS}
    cited_panels: dict[tuple[str, str], set[str]] = collections.defaultdict(set)
    order: dict[str, list[int]] = {k: [] for k in DISPLAY_LABELS}
    link_refs = collect_link_ref_labels(scanned)
    leg_list_lines = _legend_list_section_lines(scanned)

    contents = _contents_lines(scanned)
    for block in _readable_blocks(scanned, placeholder_lines, legend_lines):
        if block[0].lineno in contents:
            continue
        parts = []
        for ln in block:
            work = _display_source(ln, leg_list_lines)
            if ln.heading_level:
                for pat, _ in DEF_ANCHOR_PATTERNS:
                    declaration = re.match(pat, work, re.IGNORECASE)
                    if declaration:
                        work = work[declaration.end():]
                        break
            elif _STANDALONE_BOLD_ANCHOR_RE.match(work):
                work = ""
            else:
                work = CAPTION_START_RE.sub("", work)
            piece, saved = mask_spans(work, mask_links=False, mask_urls=False, defined_link_refs=link_refs)
            parts.append(_mask_md_links_and_images_for_display(piece, saved, "supp_note"))
        masked = "\n".join(parts)

        # Find non-overlapping matches across all families sorted by left-to-right offset
        hits: list[tuple[int, int, str, list[tuple[str, str]]]] = []
        excluded_spans: list[tuple[int, int]] = []
        for m_sub in _SUPP_NOTE_SUBSEC_RE.finditer(masked):
            st, en = m_sub.start(), m_sub.end()
            if any(not (en <= hs or st >= he) for hs, he, _, _ in hits):
                continue
            if _EXT_XREF_PREFIX_RE.search(masked[:st]) or _EXT_XREF_SUFFIX_RE.search(masked[en:]):
                excluded_spans.append((st, en))
                continue
            sub_spec = m_sub.group(2) if m_sub.group(2) is not None else m_sub.group(4)
            if range_issues is not None:
                for pair in re.finditer(rf"({_DOTTED_SUB_ATOM})\s*[–-]\s*({_DOTTED_SUB_ATOM})", sub_spec):
                    left, right = (tuple(map(int, x.lstrip("sS").split("."))) for x in pair.groups())
                    if left > right:
                        lineno = block[0].lineno + masked.count("\n", 0, st)
                        range_issues.append(f"line {lineno}: Reversed Supplementary Note range {pair.group()}.")
            sub_roots = [(ma.group(0).lstrip("sS").split(".", 1)[0], "") for ma in re.finditer(_DOTTED_SUB_ATOM, sub_spec)]
            if sub_roots:
                hits.append((st, en, "supp_note", sub_roots))
        for pat, bucket in CITE_DISPLAY_PATTERNS:
            for m in re.finditer(pat, masked, re.IGNORECASE):
                st, en = m.start(), m.end()
                if any(not (en <= hs or st >= he) for hs, he, _, _ in hits):
                    continue
                if any(not (en <= es or st >= ee) for es, ee in excluded_spans):
                    continue
                if _EXT_XREF_PREFIX_RE.search(masked[:st]) or _EXT_XREF_SUFFIX_RE.search(masked[en:]):
                    excluded_spans.append((st, en))
                    continue
                issues: list[str] = []
                hits.append((st, en, bucket, _expand_num_list(m.group(1), issues)))
                if issues and range_issues is not None:
                    lineno = block[0].lineno + masked.count("\n", 0, st)
                    range_issues.extend(f"line {lineno}: {DISPLAY_LABELS[bucket]} {issue}" for issue in issues)
        for _, _, bucket, expanded in sorted(hits, key=lambda x: x[0]):
            for num, pl in expanded:
                if num not in cited[bucket] and num.isdigit():
                    order[bucket].append(int(num))
                cited[bucket].add(num)
                if pl:
                    cited_panels[(bucket, num)].add(pl)
    return cited, cited_panels, order


_EXT_XREF_PREFIX_RE = re.compile(
    r"(?:\bet\s+al\.['’]s|\b[A-Z][A-Za-z-]{1,24}['’]s|\b(?:[Ee]xternal|[Pp]ublished)\s+(?:paper['’]s\s+|study['’]s\s+)?)\s*$"
)
_EXT_XREF_SUFFIX_RE = re.compile(
    r"^\s*(?:of|in)\s+(?:[A-Z][A-Za-z-]+\s+(?:and\s+[A-Z][A-Za-z-]+\s+)?et\s+al\.|[Rr]efs?\.\s*\[\d+)"
)

# ---------------------------------------------------------------------------
# Citations & References parsing
# ---------------------------------------------------------------------------

# Case-sensitive: skip only genuine unbackticked code array indexing (x_i[1], df.iloc[1], arr[0], df[1]),
# NEVER Markdown underscore italics (_Escherichia coli_[1]), bio IDs (UniRef_50[5], E.coli[8], AlphaFold2[2]),
# post-period citations (shown.[2], et al.[1]), or prose nouns (row[1], mat[2], tensor[3]).
CITATION_CODE_PREFIX_RE = re.compile(
    r"(?:(?<![A-Za-z0-9_])[a-z]_[a-z0-9]|\b[a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*|\b(?:arr|vec|idx|df|iloc|loc))$"
)
CITATION_INTERVAL_PREFIX_RE = re.compile(
    r"(?:\b(?:95%\s*CI|90%\s*CI|99%\s*CI|CI|IQR)\s*:?\s*|\b(?:range|interval)\s*[:=]\s*|[=≈≤≥∈⊂]\s*)$",
    re.IGNORECASE,
)
_POINT_EST_CI_PREFIX_RE = re.compile(r"(?:^|[\s|(\[*_:=])(\d+(?:\.\d+)?)(%?)\s*[*_]*\s+$")
_NON_CI_ENTITY_LABEL_RE = re.compile(
    r"(?:(?i:\b(?:Tables?|Fig(?:ure)?s?|Panels?|Phase|Model|Tier|Stage|Wave|Cohort|Group|Cluster|Type|Class|Grade|"
    r"Version|Step|Section|Sec|Note|Set|Arm|Regime|Run|Experiment|Sample|Part|Line|Chromosomes?|Chrom|Chr|Dataset|Study|"
    r"Day|Week|Month|Year|Hour|Eq(?:uation)?|Ref|No|Box|Case|Method|Release|Build|Fold|Epoch|Layer|Task|"
    r"Patient|Subject|Donor|Protocol|Algorithm|Theorem|Appendix|Replicate|Batch|Site|Exon|Intron|Mouse|Gene|Protein|Domain))\.?|"
    r"\b[A-Z][a-z0-9_]+[A-Z][A-Za-z0-9_]*)\s*$"
)
_SINGLE_YEAR_RE = re.compile(r"^(19\d{2}|20\d{2})$")
_BRACKETED_YEAR_PREFIX_RE = re.compile(r"(?:\bet\s+al\.|\b[A-Z][A-Za-z'’-]{1,24}),?\s+$")


def _is_point_estimate_ci(prefix: str, inner: str) -> bool:
    """Return True when `[a, b]` (or `[a–b]`) is a numeric CI directly following a point estimate `x` with `a <= x <= b`."""
    m_pair = re.fullmatch(r"\s*(0|[1-9]\d*)\s*(?:,|[–-])\s*([1-9]\d*)\s*", inner)
    if not m_pair:
        return False
    lo, hi = int(m_pair.group(1)), int(m_pair.group(2))
    if not (lo < hi):
        return False
    m_est = _POINT_EST_CI_PREFIX_RE.search(prefix)
    if not m_est:
        return False
    x = float(m_est.group(1))
    if not (lo <= x <= hi):
        return False
    before_num = prefix[: m_est.start(1)].rstrip("*_ ")
    if before_num.endswith("-"):
        return False
    if _NON_CI_ENTITY_LABEL_RE.search(before_num):
        return False
    return True


def _is_bracketed_year_typo(prefix: str, inner: str) -> bool:
    return bool(_SINGLE_YEAR_RE.fullmatch(inner.strip()) and _BRACKETED_YEAR_PREFIX_RE.search(prefix))


_THOUSANDS_INT_RE = re.compile(r"^[1-9]\d{0,2}(?:,\d{3})+$")
_YEAR_RANGE_RE = re.compile(r"^(19\d{2}|20\d{2}|2100)\s*[–-]\s*(19\d{2}|20\d{2}|2100)$")
_SUPP_S_REF_ENTRY_RE = re.compile(r"^\s*(?:[-*]\s+)?(?:\*\*\[?[sS]\d+\]?\.?\*\*|\[[sS]\d+\]|[sS]\d+\.)\s+\S")


def _is_non_citation_group(inner: str) -> bool:
    s = inner.strip()
    if _THOUSANDS_INT_RE.fullmatch(s):
        return True
    m_yr = _YEAR_RANGE_RE.fullmatch(s)
    if m_yr and int(m_yr.group(1)) <= int(m_yr.group(2)):
        return True
    for part in s.split(","):
        p = part.strip()
        m_rng = re.fullmatch(r"(\d+)\s*[–-]\s*(\d+)", p)
        if m_rng:
            if (len(m_rng.group(1)) > 1 and m_rng.group(1).startswith("0")) or (
                len(m_rng.group(2)) > 1 and m_rng.group(2).startswith("0")
            ):
                return True
        elif re.fullmatch(r"0\d+", p):
            return True
    return False


def _expand_citation_group(inner: str) -> list[int]:
    if _is_non_citation_group(inner):
        return []
    nums: list[int] = []
    for part in inner.split(","):
        part = part.strip()
        m_rng = re.fullmatch(r"([1-9]\d*)\s*[–-]\s*([1-9]\d*)", part)
        if m_rng:
            a, b = int(m_rng.group(1)), int(m_rng.group(2))
            if 1 <= a <= b and (b - a) <= _MAX_RANGE_SPAN:
                nums.extend(range(a, b + 1))
            else:
                return []
        elif re.fullmatch(r"[1-9]\d*", part):
            nums.append(int(part))
        else:
            return []
    return nums


def _is_non_citation_prefix(prefix: str, inner: str) -> bool:
    if not prefix:
        return False
    if CITATION_CODE_PREFIX_RE.search(prefix):
        return True
    if _is_bracketed_year_typo(prefix, inner):
        return True
    if ("," in inner or "-" in inner or "–" in inner) and (
        CITATION_INTERVAL_PREFIX_RE.search(prefix) or _is_point_estimate_ci(prefix, inner)
    ):
        return True
    return False


def _find_bracketed_year_typos(
    scanned: list[MdLine], ph_lines: set[int], legend_lines: set[int]
) -> list[tuple[int, str]]:
    hits: list[tuple[int, str]] = []
    link_refs = collect_link_ref_labels(scanned)
    for block in _readable_blocks(scanned, ph_lines, legend_lines):
        masked = "\n".join(mask_spans(ln.prose_text, defined_link_refs=link_refs)[0] for ln in block)
        for m in re.finditer(r"\[(\d{4})\]", masked):
            if _is_bracketed_year_typo(masked[: m.start()], m.group(1)):
                hits.append((block[0].lineno + masked.count("\n", 0, m.start()), m.group(1)))
    return hits


def _is_malformed_citation_group(inner: str) -> bool:
    """Reject mixed zero IDs and reversed or overlong ranges outside intervals."""
    if _is_non_citation_group(inner):
        return False
    if "," in inner and any(part.strip() == "0" for part in inner.split(",")):
        return True
    for part in inner.split(","):
        part = part.strip()
        m_rng = re.fullmatch(r"(\d+)\s*[–-]\s*(\d+)", part)
        if m_rng:
            a, b = int(m_rng.group(1)), int(m_rng.group(2))
            if a < 1 or a > b or (b - a) > _MAX_RANGE_SPAN:
                return True
    return False


def _classify_supp_bib(sscan: list[MdLine]) -> str:
    """Classify a Supplement's bibliography: 'shared', 'independent_numeric', 's_prefixed_shared', or 'unparsed_refs'."""
    if not any(ln.in_refs for ln in sscan):
        return "shared"
    if _extract_reference_ids([(sscan, False)]):
        return "independent_numeric"
    for ln in sscan:
        if ln.in_refs and not ln.in_fence and not ln.in_frontmatter and not ln.in_comment:
            if _SUPP_S_REF_ENTRY_RE.match(ln.clean_text):
                return "s_prefixed_shared"
    return "unparsed_refs"


def _extract_numbered_citations(
    scanned: list[MdLine],
    ph_lines: set[int],
    legend_lines: set[int],
    defined_link_refs: set[str] | None = None,
) -> tuple[list[int], list[tuple[int, str]]]:
    found: list[int] = []
    malformed: list[tuple[int, str]] = []
    link_refs = defined_link_refs if defined_link_refs is not None else collect_link_ref_labels(scanned)
    for block in _readable_blocks(scanned, ph_lines, legend_lines):
        masked = "\n".join(mask_spans(ln.prose_text, defined_link_refs=link_refs)[0] for ln in block)
        for m in BRACKET_CITE_RE.finditer(masked):
            inner = m.group(1)
            if _is_non_citation_prefix(masked[: m.start()], inner):
                continue
            if _is_malformed_citation_group(inner):
                lineno = block[0].lineno + masked.count("\n", 0, m.start())
                malformed.append((lineno, " ".join(inner.split())))
                # Keep valid members visible even when a sibling is malformed.
                for part in inner.split(","):
                    found.extend(_expand_citation_group(part))
                continue
            found.extend(_expand_citation_group(inner))
    return found, malformed


def _reference_locations(sources: list[tuple[str, list[MdLine], bool]]) -> dict[int, list[str]]:
    locations: dict[int, list[str]] = collections.defaultdict(list)
    for filename, scanned, is_ext_refs in sources:
        has_refs_heading = any(ln.in_refs for ln in scanned)
        seen_entry = False
        in_trailing = False
        base_indent: int | None = None
        saw_blank = False
        for ln in scanned:
            if ln.is_opaque:
                continue
            if ln.in_refs or (is_ext_refs and not has_refs_heading):
                if seen_entry and HR_RE.match(ln.clean_text):
                    in_trailing = True
                    continue
                if in_trailing:
                    continue
                if not ln.clean_text.strip():
                    saw_blank = True
                    continue
                indent = len(ln.clean_text) - len(ln.clean_text.lstrip(" \t"))
                if seen_entry and not saw_blank and base_indent is not None and indent > base_indent:
                    continue
                m = re.match(r"^\s*(?:\[(\d+)\]|\*\*(\d+)\.\*\*|(\d+)\.)\s+\S", ln.clean_text)
                if m:
                    if base_indent is None:
                        base_indent = indent
                    seen_entry = True
                    saw_blank = False
                    locations[int(m.group(1) or m.group(2) or m.group(3))].append(f"{filename}:{ln.lineno}")
                else:
                    saw_blank = False
            else:
                seen_entry = False
                in_trailing = False
                base_indent = None
                saw_blank = False
    return locations


def _extract_reference_ids(scanned_sources: list[tuple[list[MdLine], bool]]) -> set[int]:
    return set(_reference_locations([("", scanned, ext) for scanned, ext in scanned_sources]))


def _check_bibliography(
    sources: list[tuple[str, list[MdLine], bool]], cited: list[int], blockers: list[str]
) -> tuple[set[int], bool]:
    """Check one numbering namespace, keeping independent SI numbering separate."""
    locations = _reference_locations(sources)
    for num, lines in sorted(locations.items()):
        if len(lines) > 1:
            blockers.append(f"Duplicate reference number {num} at {', '.join(lines)}.")
        if num == 0:
            blockers.append(f"Invalid reference number 0 at {lines[0]}.")
    supplied = []
    for name, scanned, external in sources:
        has_heading = any(ln.in_refs for ln in scanned)
        if external or has_heading:
            supplied.append(name)
            if any(
                (ln.in_refs or not has_heading) and not ln.is_opaque and not ln.heading_level
                and ln.prose_text.strip() and not HR_RE.match(ln.clean_text)
                and not re.fullmatch(r"=+", ln.clean_text.strip())
                for ln in scanned
            ):
                return set(locations), False
    if cited and supplied and not locations:
        blockers.append(
            f"{', '.join(supplied)}: Empty References supplied for numbered citations {sorted(set(cited))}."
        )
        return set(), True
    return set(locations), False


# ---------------------------------------------------------------------------
# Style diagnostics, numeric tokens & template tokens
# ---------------------------------------------------------------------------

def _count_prose_dashes(text: str) -> tuple[int, int]:
    """Count prose em dashes and spaced en dashes outside code/math/comments/tables/headings/refs/placeholders."""
    if not text:
        return 0, 0
    scanned, _, _ = scan_markdown(text)
    _, ph_lines, _ = extract_figure_placeholders(scanned, "")
    excluded = ph_lines | {ln.lineno for ln in scanned if ln.in_refs}
    prose = _extract_prose_only(scanned, excluded)
    masked = "\n".join(
        mask_spans(ln, mask_links=False, mask_urls=True, mask_code=True, mask_math=True)[0]
        for ln in prose.splitlines()
    )
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", masked)
    return len(re.findall(r"—", cleaned)), len(re.findall(r" – ", cleaned))


def _append_supp_dash_warning(path: Path, before_text: str, after_text: str, warnings: list[str]) -> None:
    if path.suffix.lower() != ".md":
        return
    b_em, b_en = _count_prose_dashes(before_text)
    a_em, a_en = _count_prose_dashes(after_text)
    if a_em > b_em or a_en > b_en:
        dash_parts: list[str] = []
        if a_em > b_em:
            dash_parts.append(f"+{a_em - b_em} prose em dash(es)")
        if a_en > b_en:
            dash_parts.append(f"+{a_en - b_en} prose spaced en dash(es)")
        warnings.append(
            f"Supplement '{path.name}' introduced {', '.join(dash_parts)} vs snapshot "
            "(writing_contract.md forbids prose em/spaced-en dashes)."
        )


def _compute_style_diagnostics(prose: str) -> dict[str, Any]:
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", prose)
    dash_masked = "\n".join(
        mask_spans(ln, mask_links=False, mask_urls=True, mask_code=True, mask_math=True)[0]
        for ln in cleaned.splitlines()
    )
    em_dashes = len(re.findall(r"—", dash_masked))
    spaced_en_dashes = len(re.findall(r" – ", dash_masked))

    sent_lengths: list[int] = []
    num_counts: list[int] = []
    high_paren_sents = 0
    for block in re.split(r"\n\s*\n+", cleaned):
        block = block.strip()
        if not block:
            continue
        protected = re.sub(
            r"\b(Fig|Figs|Eq|Eqs|Ref|al|vs|e\.g|i\.e|Dr|Mr|Ms|No|St|spp|sp|approx|Ext|Suppl|Supplementary Fig)\.",
            r"\1<DOT>",
            block,
        )
        for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\"'*])", protected):
            s = s.replace("<DOT>", ".").strip()
            w = _count_words(s)
            if w < 3:
                continue
            sent_lengths.append(w)
            s_masked = mask_spans(s, mask_links=False, mask_urls=True, mask_code=True, mask_math=False)[0]
            s_masked = TEMPLATE_TOKEN_RE.sub(" ", re.sub(r"\x00MSK\d+\x00", " ", s_masked))
            s_no_cite = BRACKET_CITE_RE.sub(" ", s_masked)
            s_no_refs = _SUPP_NOTE_SUBSEC_RE.sub(" ", s_no_cite)
            for pat, bucket in CITE_DISPLAY_PATTERNS:
                s_no_refs = re.sub(pat, " ", s_no_refs, flags=0 if bucket in {"fig", "table"} else re.IGNORECASE)
            s_no_refs = re.sub(
                r"\b(?:Eqs?\.|Equations?)\s*\(?\d+\)?(?:\s*(?:[–-]|and)\s*\(?\d+\)?)*",
                " ",
                s_no_refs,
            )
            nums = re.findall(r"(?<![A-Za-z0-9_])\d+(?:,\d{3})*(?:\.\d+)?(?:%|×\s*10\^?-?\d+|e[+-]?\d+)?", s_no_refs)
            num_counts.append(len(nums))
            if len(re.findall(r"\([^)]{3,}\)", s)) >= 3:
                high_paren_sents += 1

    n_sent = len(sent_lengths)
    choppy = 0
    run = 0
    for w in sent_lengths:
        run = run + 1 if w <= 18 else 0
        if run == 3:
            choppy += 1

    ai_hits = []
    for pat in AI_TELL_PATTERNS:
        matches = re.findall(pat, cleaned, re.IGNORECASE)
        if matches:
            ai_hits.append(f"{matches[0]} ({len(matches)}x)")

    return {
        "sentence_count": n_sent,
        "mean_sentence_words": round(sum(sent_lengths) / n_sent, 1) if n_sent else 0.0,
        "max_sentence_words": max(sent_lengths) if n_sent else 0,
        "sentences_over_60w": sum(1 for w in sent_lengths if w > 60),
        "pct_sentences_le_20w": round(100.0 * sum(1 for w in sent_lengths if w <= 20) / n_sent, 1) if n_sent else 0.0,
        "choppy_le_18w_triplets": choppy,
        "nums_per_sentence": round(sum(num_counts) / n_sent, 2) if n_sent else 0.0,
        "high_paren_sentences_ge3": high_paren_sents,
        "prose_em_dashes": em_dashes,
        "prose_spaced_en_dashes": spaced_en_dashes,
        "ai_tell_hits": ai_hits,
    }


def _strip_true_citations(line: str, defined_link_refs: set[str] | None = None) -> str:
    masked, saved = mask_spans(
        line, mask_links=True, mask_urls=True, mask_code=True, mask_math=True, defined_link_refs=defined_link_refs
    )

    def _blank(m: re.Match[str]) -> str:
        if _is_non_citation_prefix(masked[: m.start()], m.group(1)) or not _expand_citation_group(m.group(1)):
            return m.group(0)
        return " "

    cleaned = BRACKET_CITE_RE.sub(_blank, masked)
    return unmask_spans(cleaned, saved)


TEMPLATE_TOKEN_RE = re.compile(r"\{\{[A-Za-z0-9_][A-Za-z0-9_.-]*(?::[A-Za-z0-9_.-]+)*(?::[A-Za-z0-9_.,+%<>^=-]+)?\}\}")


_HEADING_ANCHOR_STRIP_RE = re.compile(
    rf"^\s*#{{1,6}}\s+(?:\*\*)?(?:(?:(?:{_ED_PFX}|{_SUPP_PFX})\s+)?(?:Fig(?:ure)?\.?|Table|Note)\s*S?\d+|S\d+\s+(?:Fig|Table|Text))(?:\*\*)?(?:\s*(?:\||\.|:|—|[–-]\s+)|(?:\s+#+)?\s*$)",
    re.IGNORECASE,
)
_BOLD_NOTE_CAPTION_STRIP_RE = re.compile(
    rf"^\*\*(?:{_SUPP_PFX}\s+)?Note\s*S?\d+{CAPTION_SEP}",
    re.IGNORECASE,
)


# High-specificity warnings supplement, and never replace, the independent claim audit.
_VALUE = r"[+-]?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)(?:e[+-]?\d+)?%?"
_CONTEXT = re.compile(
    rf"(?<![\w.])(?P<label>[\w.-]+)\s*(?P<op><=|>=|!=|[<>=]|"
    rf"\b(?:got|scored|reached|achieved|received|yielded|won|had|was|were|is|of)\b)"
    rf"\s*(?P<value>{_VALUE})(?!\w)", re.I)
_ESTIMATE = re.compile(rf"\b(mean|median)\b([\w -]{{0,42}}?)\s*(?:[:=]\s*)?({_VALUE})(?!\w)", re.I)
_UNIT = re.compile(rf"(?<![\w.])({_VALUE})\s*(mg|kg|g|µg|ng|s|ms|µs|h|ml|µl|mm|cm|km|nm)\b",re.I)


_POWER_OF_TEN = re.compile(
    r"(?<![\w.])(?:(\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)\s*(?:[×xX]|\\times)\s*)?"
    r"10(?:\s*\^\s*(?:\{\s*([+-]?\d+)\s*\}|([+-]?\d+))|([⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+))"
)


def numeric_view(text):
    """Expose simple emphasis and inline math without treating an ASCII list marker as a minus."""
    s = re.sub(r"(?<!\w)_{1,3}(?=\S)|(?<=\S)_{1,3}(?!\w)", "", text)
    s = re.sub(r"(?<![\\\w])(?:\*{1,3}|\${1,2})(?=\S)|(?<=[^\s\\])(?:\*{1,3}|\${1,2})(?!\w)", "", s)
    s = re.sub(r"\\(?:leq?|geq?|neq?)\b", lambda m: {"l":"<=", "g":">=", "n":"!="}[m[0][1]], s)
    s = s.replace("≤","<=").replace("≥",">=").replace("≠","!=").replace(r"\%", "%")
    s = re.sub(r"−\s*(?=\.?\d)", "-", s).replace("−","-")
    s = re.sub(r"([<>=:(,])\s*-\s+(?=\.?\d)", r"\1 -", s)
    # Share one representation across tokens, comparison cues and quotation boundaries.
    # A mantissa alone cannot attest to a scaled quantity, nor a bare count to a percent.
    s = _POWER_OF_TEN.sub(
        lambda m: (m[1] or "1") + "e" + (m[2] or m[3] or m[4].translate(SUPERSCRIPT_MAP)), s
    )
    return re.sub(r"(?<=\d)[^\S\n]*(?:\\[,;:!][^\S\n]*)?%", "%", s)


def number_contexts(text):
    """Scan each file separately. Merge cues only after resolving document boundaries."""
    out = collections.defaultdict(collections.Counter)
    for doc in ([text] if isinstance(text, str) else text):
        scanned, _, _ = scan_markdown(doc)
        _, ph_lines, legend_lines = extract_figure_placeholders(scanned, "")
        for block in _readable_blocks(scanned, ph_lines, legend_lines):
            line = " ".join(ln.prose_text for ln in block)
            if not re.search(r"\d",line):
                continue
            line = re.sub(r"!?\[([^\]]*)\]\([^)]+\)", r"\1", line)
            s = numeric_view(mask_bare_urls(line, []))
            for match in _CONTEXT.finditer(s):
                label, op, value = match.groups()
                if op[0] in "<>=!":
                    out[("relation",label.casefold(),value)][op] += 1
                if label.casefold() not in ("it","there","they","that","this","value","rate"):
                    out[("assignment",label.casefold())][value] += 1
            for statistic, context, value in _ESTIMATE.findall(s):
                out[("statistic",context.strip().casefold(),value)][statistic.lower()] += 1
            for value, unit in _UNIT.findall(s):
                out[("unit",value)][unit] += 1
    return out


def meaning_change_records(before, after):
    """Retain the operands of each alert for verification against revised quotations."""
    left, right = number_contexts(before), number_contexts(after)
    changes, swaps = {}, {}
    for key in sorted(left.keys() & right.keys()):
        old, new = left[key]-right[key], right[key]-left[key]
        if not old or not new:
            continue
        if key[0]=="assignment":
            for a in old:
                for b in new:
                    other = swaps.get((b,a))
                    if other is not None and other != key[1]:
                        message = f"possible value swap for {other} and {key[1]} ({a}, {b})"
                        changes[message] = dict(before=[["assignment",other,b],[*key,a]],
                                                after=[["assignment",other,a],[*key,b]])
                    swaps[a,b] = key[1]
        else:
            message = " ".join(key)+" changed from "+", ".join(sorted(old))+" to "+", ".join(sorted(new))
            changes[message] = dict(before=[[*key,v] for v in sorted(old)],
                                    after=[[*key,v] for v in sorted(new)])
    return dict(sorted(changes.items()))


def meaning_changes(before, after):
    """Detect relation, statistic and unit changes or crossed assignments at conserved digits."""
    return list(meaning_change_records(before, after))


def _extract_numeric_tokens(text: str, *, shelved_content_only: bool = False, order: list[str] | None = None) -> collections.Counter[str]:
    scanned, _, _ = scan_markdown(text)
    _, ph_lines, legend_lines = extract_figure_placeholders(scanned, "")
    link_refs = collect_link_ref_labels(scanned)
    tokens: collections.Counter[str] = collections.Counter()
    in_shelved_meta = (
        any(re.match(r"^##\s+\[[A-Z]+-\d+\]", ln.clean_text) for ln in scanned if not ln.in_fence and not ln.in_comment)
        if shelved_content_only
        else False
    )

    for ln in scanned:
        if ln.in_fence or ln.in_refs or ln.in_frontmatter or ln.in_comment:
            continue
        if ln.lineno in ph_lines and ln.lineno not in legend_lines:
            continue
        line = ln.clean_text
        if _PANDOC_DIV_RE.match(line.strip()):
            continue
        if shelved_content_only:
            if re.match(r"^##\s+\[[A-Z]+-\d+\]", line):
                in_shelved_meta = True
                continue
            if re.match(r"^###\s+Verbatim Shelved Content\b", line, re.IGNORECASE):
                in_shelved_meta = False
                continue
            if in_shelved_meta:
                continue

        cleaned = line
        cleaned = re.sub(r"(!?\[[^\]]*\])\([^)]+\)", r"\1", cleaned)
        cleaned = re.sub(r"https?://\S+", " ", cleaned)
        cleaned = _strip_true_citations(cleaned, defined_link_refs=link_refs)
        cleaned = TEMPLATE_TOKEN_RE.sub(" ", cleaned)
        cleaned_strip = cleaned.lstrip()
        if cleaned_strip.startswith("#"):
            cleaned = _HEADING_ANCHOR_STRIP_RE.sub(" ", cleaned_strip)
        else:
            no_bul = re.sub(r"^[-*]\s+", "", cleaned_strip)
            if _STANDALONE_BOLD_ANCHOR_RE.match(no_bul):
                cleaned = " "
            elif CAPTION_START_RE.match(no_bul):
                cleaned = CAPTION_START_RE.sub(" ", no_bul)
            elif _BOLD_NOTE_CAPTION_STRIP_RE.match(no_bul):
                cleaned = _BOLD_NOTE_CAPTION_STRIP_RE.sub(" ", no_bul)
        cleaned = _SUPP_NOTE_SUBSEC_RE.sub(" ", cleaned)
        for pat, _ in CITE_DISPLAY_PATTERNS:
            cleaned = re.sub(pat, " ", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"([%°×])-(\d)", r"\1–\2", numeric_view(cleaned))
        for m in re.finditer(r"(?<![A-Za-z0-9_.])(-?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?%?)", cleaned):
            tok = m.group(1).replace(",", "").replace("E", "e")
            if tok.startswith("."):
                tok = "0" + tok
            elif tok.startswith("-."):
                tok = "-0" + tok[1:]
            tokens[tok] += 1
            if order is not None:
                order.append(tok)
    return tokens


_BIB_ENTRY_LINE_RE = re.compile(r"^\s*(?:\[\d+\]|\*\*\d+\.\*\*|\d+\.)\s+\S")


def _extract_template_placeholders(text: str, *, order: list[str] | None = None) -> collections.Counter[str]:
    scanned, _, _ = scan_markdown(text)
    _, ph_lines, legend_lines = extract_figure_placeholders(scanned, "")
    counts: collections.Counter[str] = collections.Counter()
    in_bib_entry = False
    for ln in scanned:
        if ln.is_opaque:
            continue
        if ln.in_refs:
            if not ln.clean_text.strip():
                in_bib_entry = False
                continue
            if _BIB_ENTRY_LINE_RE.match(ln.clean_text):
                in_bib_entry = True
                continue
            if in_bib_entry:
                continue
        else:
            in_bib_entry = False
        if ln.lineno in ph_lines and ln.lineno not in legend_lines:
            continue
        masked, _ = mask_spans(ln.prose_text, mask_links=False, mask_urls=False, mask_code=True, mask_math=True)
        found = TEMPLATE_TOKEN_RE.findall(masked)
        counts.update(found)
        if order is not None:
            order.extend(found)
    return counts


def _has_malformed_template_tokens(scanned: list[MdLine]) -> bool:
    _, ph_lines, legend_lines = extract_figure_placeholders(scanned, "")
    for ln in scanned:
        if ln.is_opaque or ln.in_refs:
            continue
        if ln.lineno in ph_lines and ln.lineno not in legend_lines:
            continue
        masked, _ = mask_spans(ln.prose_text, mask_links=False, mask_urls=False, mask_code=True, mask_math=True)
        if re.search(r"\{{3,}|\}{3,}", masked):
            return True
        stripped = TEMPLATE_TOKEN_RE.sub("", masked)
        if "{{" in stripped or "}}" in stripped:
            return True
    return False


def _load_numbers_json(text: str) -> dict[str, Any]:
    """Accept an unambiguous JSON object with finite numbers throughout."""
    def finite(raw: str) -> float:
        value = float(raw)
        if not math.isfinite(value):
            raise ValueError(f"nonfinite number {raw}")
        return value

    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        obj: dict[str, Any] = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError(f"duplicate object key {key!r}")
            obj[key] = value
        return obj

    obj = json.loads(text, parse_float=finite, parse_constant=finite, object_pairs_hook=unique)
    if not isinstance(obj, dict):
        raise ValueError("top-level JSON must be an object")
    return obj


def _flatten_numbers_keys(obj: Any, prefix: str = "") -> tuple[set[str], set[str]]:
    scalar_keys: set[str] = set()
    null_keys: set[str] = set()
    items = obj.items() if isinstance(obj, dict) else (enumerate(obj) if isinstance(obj, list) else ())
    for k, v in items:
        full = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, (dict, list)):
            if v:
                sk, nk = _flatten_numbers_keys(v, full)
                scalar_keys.update(sk)
                null_keys.update(nk)
        elif v is None:
            null_keys.add(full)
        else:
            scalar_keys.add(full)
    return scalar_keys, null_keys


# ---------------------------------------------------------------------------
# Preflight & Audit-Diff (Read-Only)
# ---------------------------------------------------------------------------

_END_ABSTRACT_RE = re.compile(r"^<!--\s*END-ABSTRACT\s*-->$", re.IGNORECASE)
_ED_SHORTHAND_RE = re.compile(r"\bED\s+(?:Fig(?:ure)?s?\.?|Tables?)\s+\d+")
_ATX_CLOSING_HASH_RE = re.compile(r"^#{1,6}\s+.*\s+#+\s*$")
_HEADING_OTHER_DISPLAY_RE = re.compile(
    rf"^#{{2,4}}\s+(?:(?:(?:{_ED_PFX}|{_SUPP_PFX})\s+)?Table\s*S?\d+|(?:{_ED_PFX}|{_SUPP_PFX})\s+Fig(?:ure)?\.?\s*S?\d+|Fig(?:ure)?\.?\s*S\d+|S\d+\s+(?:Fig|Table))(?:\s*(?:\||\.|:|—|[–-]\s+)|(?:\s+#+)?\s*$)",
    re.IGNORECASE,
)


def _find_end_abstract_idx(lines: list[MdLine]) -> int | None:
    return next(
        (
            k
            for k, aln in enumerate(lines)
            if not aln.in_fence
            and not aln.in_math
            and not aln.in_frontmatter
            and not aln.starts_in_comment
            and _END_ABSTRACT_RE.match(aln.text.strip())
        ),
        None,
    )


def run_preflight_analysis(
    draft_path: Path,
    supp_paths: list[Path],
    refs_path: Path | None,
    max_main_words: int = 0,
    max_abstract_words: int = 0,
    max_legend_words: int = 0,
    max_ed_legend_words: int = 0,
    spelling: str = "auto",
    numbers_path: Path | None = None,
    strict_crossrefs: bool = False,
    allow_spelling: list[str] | None = None,
    check_local_images: bool = True,
) -> dict[str, Any]:
    draft_res = draft_path.resolve()
    refs_res = refs_path.resolve() if refs_path is not None else None
    if refs_res is not None and refs_res == draft_res:
        refs_path = None
        refs_res = None
    draft_text = read_text_utf8(draft_path)
    draft_scan, unclosed_draft, unclosed_draft_math = scan_markdown(draft_text)
    draft_link_refs = collect_link_ref_labels(draft_scan)
    supp_items: list[tuple[Path, str, str, list[MdLine], bool, bool]] = []
    seen_supp_paths: set[Path] = set()
    for sp in supp_paths:
        sp_res = sp.resolve()
        if sp_res == draft_res or (refs_res is not None and sp_res == refs_res) or sp_res in seen_supp_paths:
            continue
        seen_supp_paths.add(sp_res)
        if sp_res.is_file():
            stxt = read_text_utf8(sp_res)
            sc, unc, unc_m = scan_markdown(stxt)
            supp_items.append((sp_res, sp_res.name, stxt, sc, unc, unc_m))
    refs_scan: list[MdLine] | None = None
    refs_unc_f = False
    refs_unc_m = False
    if refs_path and refs_path.is_file():
        refs_scan, refs_unc_f, refs_unc_m = scan_markdown(read_text_utf8(refs_path))

    blockers: list[str] = []
    warnings: list[str] = []
    order_issues: list[dict[str, Any]] = []

    # 1. Code fences, unclosed display math, unclosed HTML comments & GFM tables
    blockers.extend(check_unclosed_blocks(draft_scan, unclosed_draft, unclosed_draft_math, draft_path.name))
    blockers.extend(f"{draft_path.name}: {iss}" for iss in _check_gfm_tables(draft_scan))
    for _, sname, _, sscan, sunc, sunc_m in supp_items:
        blockers.extend(check_unclosed_blocks(sscan, sunc, sunc_m, sname))
        blockers.extend(f"{sname}: {iss}" for iss in _check_gfm_tables(sscan))
    if refs_path and refs_scan is not None:
        blockers.extend(check_unclosed_blocks(refs_scan, refs_unc_f, refs_unc_m, refs_path.name))

    # 2. Figure placeholders
    draft_phs, draft_ph_lines, draft_leg_lines = extract_figure_placeholders(draft_scan, draft_path.name)
    supp_phs: list[dict[str, Any]] = []
    supp_ph_map: dict[Path, tuple[set[int], set[int]]] = {}
    for sp, sname, _, sscan, _, _ in supp_items:
        sphs, sph_lines, sleg_lines = extract_figure_placeholders(sscan, sname)
        supp_phs.extend(sphs)
        supp_ph_map[sp] = (sph_lines, sleg_lines)
    all_phs = list(draft_phs) + supp_phs
    for ph in all_phs:
        if ph.get("unclosed"):
            blockers.append(f"{ph['file']} line {ph['start_line']}: Unclosed FIGURE-PLACEHOLDER block for '{ph['label']}'.")

    # 3. Prose advisory / TODO leaks (applies to prose AND placeholder title / Draft legend lines)
    manuscript_sources = [(draft_path.name, draft_scan, draft_ph_lines, draft_leg_lines)] + [
        (sn, sc, supp_ph_map[sp][0], supp_ph_map[sp][1]) for sp, sn, _, sc, _, _ in supp_items
    ]
    leak_sources = list(manuscript_sources)
    if refs_path and refs_scan is not None:
        leak_sources.append((refs_path.name, refs_scan, set(), set()))
    for fname, fscan, fph, fleg in leak_sources:
        link_refs = collect_link_ref_labels(fscan)
        for block in _readable_blocks(fscan, fph, fleg, include_refs=True):
            masked = "\n".join(_visible_text(ln.prose_text, link_refs, prose_only=True) for ln in block)
            for pattern, sink, label in (
                (PROSE_LEAK_RE, blockers, "Literal advisory/placeholder leak"),
                (AUTHOR_PLACEHOLDER_RE, warnings, "Unfilled author placeholder"),
            ):
                for m in pattern.finditer(masked):
                    lineno = block[0].lineno + masked.count("\n", 0, m.start())
                    marker = " ".join(m.group(1).split())
                    sink.append(f"{fname} line {lineno}: {label} '{marker}'.")

    # 4. Template token syntax (draft + supplements), optional --numbers binding, & sibling template detection
    if _has_malformed_template_tokens(draft_scan):
        blockers.append(f"{draft_path.name}: Malformed or unmatched '{{{{...}}}}' template token.")
    for _, sname, _, sscan, _, _ in supp_items:
        if _has_malformed_template_tokens(sscan):
            blockers.append(f"{sname}: Malformed or unmatched '{{{{...}}}}' template token.")
    numbers_binding: dict[str, Any] | None = None
    if numbers_path is not None:
        all_tpl = _extract_template_placeholders(draft_text)
        for _, _, stxt, _, _, _ in supp_items:
            all_tpl += _extract_template_placeholders(stxt)
        referenced_keys = {tok[2:-2] for tok in all_tpl}
        try:
            raw_nums = _load_numbers_json(read_text_utf8(numbers_path))
        except Exception as exc:
            blockers.append(f"{numbers_path.name}: Invalid --numbers JSON: {exc}")
            numbers_binding = {
                "numbers_file": str(numbers_path),
                "template_mode": bool(referenced_keys),
                "total_scalar_keys": 0,
                "referenced_keys": sorted(referenced_keys),
                "missing_keys": sorted(referenced_keys),
                "null_keys": [],
                "unused_keys": [],
                "unused_count": 0,
                "unused_keys_truncated": False,
            }
        else:
            scalar_keys, null_keys = _flatten_numbers_keys(raw_nums)
            resolved_refs: set[str] = set()
            missing_keys: list[str] = []
            null_refs: list[str] = []
            for raw_k in sorted(referenced_keys):
                base_k = (
                    raw_k.rsplit(":", 1)[0]
                    if (raw_k not in scalar_keys and raw_k not in null_keys and ":" in raw_k)
                    else raw_k
                )
                if base_k in null_keys:
                    null_refs.append(raw_k)
                elif base_k in scalar_keys:
                    resolved_refs.add(base_k)
                else:
                    missing_keys.append(raw_k)
            template_mode = bool(referenced_keys)
            all_unused_keys = (
                sorted(
                    k for k in (scalar_keys - resolved_refs) if not any(seg.startswith("_") for seg in k.split("."))
                )
                if template_mode
                else []
            )
            unused_preview_cap = 50
            unused_keys = all_unused_keys[:unused_preview_cap]
            unused_truncated = len(all_unused_keys) > unused_preview_cap
            if missing_keys:
                blockers.append(f"Unresolved template placeholder(s) missing from {numbers_path.name}: {missing_keys}.")
            if null_refs:
                blockers.append(f"Template placeholder(s) bound to null in {numbers_path.name}: {null_refs}.")
            if template_mode and all_unused_keys:
                preview = all_unused_keys[:10]
                suffix = f" (+{len(all_unused_keys) - 10} more)" if len(all_unused_keys) > 10 else ""
                warnings.append(f"{numbers_path.name}: {len(all_unused_keys)} key(s) not referenced by '{{{{...}}}}' tokens: {preview}{suffix}.")
            numbers_binding = {
                "numbers_file": str(numbers_path),
                "template_mode": template_mode,
                "total_scalar_keys": len(scalar_keys),
                "referenced_keys": sorted(referenced_keys),
                "missing_keys": missing_keys,
                "null_keys": null_refs,
                "unused_keys": unused_keys,
                "unused_count": len(all_unused_keys),
                "unused_keys_truncated": unused_truncated,
            }
    sibling_templates: list[str] = []
    sib = draft_path.parent / f"{draft_path.stem}.template.md"
    if sib.is_file():
        sibling_templates.append(str(sib))
    if (draft_path.parent.parent / "src").is_dir():
        for p in (draft_path.parent.parent / "src").glob(f"**/{glob.escape(draft_path.stem)}.template.md"):
            if p.is_file() and str(p) not in sibling_templates:
                sibling_templates.append(str(p))

    # 5. Cross-reference anchors, placeholder panels & read-only sequential order verification
    # Advisory [WARN] by default (semantically verified by /ms-consistency); hard [BLOCKER] when --strict-crossrefs is passed
    xref_sink = blockers if strict_crossrefs else warnings
    anchor_locations: dict[tuple[str, str, str], list[str]] = {}
    defined, ph_panels = _collect_defined_anchors(
        [draft_scan] + [sc for _, _, _, sc, _, _ in supp_items], all_phs,
        locations=anchor_locations, filenames=[draft_path.name] + [item[1] for item in supp_items],
    )
    for (family, number, kind), locations in sorted(anchor_locations.items()):
        if len(locations) > 1:
            warnings.append(f"Duplicate {DISPLAY_LABELS[family]} {number} {kind} declarations at {', '.join(locations)}.")
    all_cited = {k: set() for k in DISPLAY_LABELS}
    has_supp_files = len(supp_items) > 0
    draft_order: dict[str, list[int]] = {}
    for idx, (fname, fscan, fph, fleg) in enumerate(manuscript_sources):
        range_issues: list[str] = []
        cited, cited_panels, order = _collect_cited_anchors(fscan, fph, fleg, range_issues)
        xref_sink.extend(f"{fname} {issue}" for issue in range_issues)
        if idx == 0:
            draft_order = order
        for bucket, nums in cited.items():
            all_cited[bucket].update(nums)
            for num in sorted(nums, key=lambda x: int(x) if x.isdigit() else 9999):
                if num not in defined[bucket]:
                    if bucket in {"supp_fig", "supp_table", "supp_note"} and not has_supp_files:
                        warnings.append(f"{fname}: '{DISPLAY_LABELS[bucket]} {num}' cited but no --supp file was provided to verify it.")
                    else:
                        xref_sink.append(f"{fname}: Cross-reference '{DISPLAY_LABELS[bucket]} {num}' has no matching anchor or FIGURE-PLACEHOLDER.")
        for (bucket, num), pl_set in sorted(cited_panels.items()):
            if (bucket, num) in ph_panels:
                bad_panels = sorted(pl_set - ph_panels[(bucket, num)])
                if bad_panels:
                    xref_sink.append(
                        f"{fname}: '{DISPLAY_LABELS[bucket]} {num}' cites undefined panel(s) {bad_panels} "
                        f"(placeholder defines {sorted(ph_panels[(bucket, num)])})."
                    )

    for bucket, nums in defined.items():
        uncited = sorted(nums - all_cited[bucket], key=int)
        if uncited:
            warnings.append(f"Uncited {DISPLAY_LABELS[bucket]} anchor(s) in supplied files: {', '.join(uncited)}.")

    for bucket, seq in draft_order.items():
        if not seq:
            continue
        expected = list(range(1, len(seq) + 1))
        if seq != expected:
            def_ints = sorted(int(x) for x in defined[bucket] if x.isdigit())
            full = list(seq) + [n for n in def_ints if n not in seq]
            remap = {str(old): new for new, old in enumerate(full, start=1)}
            order_issues.append({"family": bucket, "label": DISPLAY_LABELS[bucket], "observed_order": seq, "suggested_remap": remap})
            hint = " Run 'report_tools.py renumber' to align." if bucket in {"supp_note", "supp_table"} else ""
            warnings.append(f"{DISPLAY_LABELS[bucket]} first-appearance order is {seq} (expected {expected}; suggested remap: {remap}).{hint}")

    # 6. Numbered citation integrity & sequential order (main/shared-bib + independent-bib Supplements)
    for y_ln, y_val in _find_bracketed_year_typos(draft_scan, draft_ph_lines, draft_leg_lines):
        warnings.append(f"{draft_path.name} line {y_ln}: Possible bracketed publication year '[{y_val}]' instead of '({y_val})'.")
    for sp, sn, _, sscan, _, _ in supp_items:
        for y_ln, y_val in _find_bracketed_year_typos(sscan, *supp_ph_map[sp]):
            warnings.append(f"{sn} line {y_ln}: Possible bracketed publication year '[{y_val}]' instead of '({y_val})'.")
    draft_cited_refs, draft_malformed_cites = _extract_numbered_citations(
        draft_scan, draft_ph_lines, draft_leg_lines, defined_link_refs=draft_link_refs
    )
    for m_ln, m_inner in draft_malformed_cites:
        blockers.append(f"{draft_path.name} line {m_ln}: Malformed citation range '[{m_inner}]' (zero ID, reversed or invalid span).")
    cited_refs = list(draft_cited_refs)
    indep_supps: list[tuple[Path, str, list[MdLine]]] = []
    for sp, sn, _, sscan, _, _ in supp_items:
        bib_mode = _classify_supp_bib(sscan)
        if bib_mode in {"shared", "s_prefixed_shared"}:
            s_refs, s_mal = _extract_numbered_citations(sscan, *supp_ph_map[sp])
            for m_ln, m_inner in s_mal:
                blockers.append(f"{sn} line {m_ln}: Malformed citation range '[{m_inner}]' (zero ID, reversed or invalid span).")
            cited_refs.extend(s_refs)
        else:
            indep_supps.append((sp, sn, sscan))
    ref_sources = [(draft_path.name, draft_scan, False)]
    if refs_scan is not None and refs_path is not None:
        ref_sources.append((refs_path.name, refs_scan, True))
    defined_refs, empty_bib = _check_bibliography(ref_sources, cited_refs, blockers)
    if cited_refs and defined_refs:
        missing_refs = sorted(set(cited_refs) - defined_refs)
        orphaned_refs = sorted(defined_refs - set(cited_refs))
        if missing_refs:
            blockers.append(f"Cited reference number(s) missing from References: {missing_refs}.")
        if orphaned_refs:
            warnings.append(f"Orphaned reference number(s) not cited in draft/shared-bib Supplement: {orphaned_refs}.")
        cite_order = list(dict.fromkeys(draft_cited_refs))
        if cite_order and cite_order != list(range(1, len(cite_order) + 1)):
            order_issues.append({"family": "citations", "label": "Citations", "observed_order": cite_order})
            warnings.append(
                f"Citation first-appearance order is {cite_order} (expected {list(range(1, len(cite_order) + 1))}); "
                "run 'report_tools.py renumber --citations' to align."
            )
    elif cited_refs and not defined_refs and not empty_bib:
        warnings.append("Numbered citations found in prose but no References entries were parsed (pass --refs if external).")

    # Independent-bibliography Supplements (e.g. Nature / Nature Methods SI) verified against their own References
    for sp, sn, sscan in indep_supps:
        si_cited, si_mal = _extract_numbered_citations(sscan, *supp_ph_map[sp])
        for m_ln, m_inner in si_mal:
            blockers.append(f"{sn} line {m_ln}: Malformed citation range '[{m_inner}]' (zero ID, reversed or invalid span).")
        si_defined, empty_si = _check_bibliography([(sn, sscan, False)], si_cited, blockers)
        if si_cited and si_defined:
            si_missing = sorted(set(si_cited) - si_defined)
            si_orphaned = sorted(si_defined - set(si_cited))
            if si_missing:
                blockers.append(f"{sn}: Cited reference number(s) missing from {sn} References: {si_missing}.")
            if si_orphaned:
                warnings.append(f"{sn}: Orphaned reference number(s) not cited in {sn}: {si_orphaned}.")
            si_order = list(dict.fromkeys(si_cited))
            if si_order and si_order != list(range(1, len(si_order) + 1)):
                order_issues.append({"family": f"citations:{sn}", "label": f"Citations ({sn})", "observed_order": si_order})
                warnings.append(
                    f"{sn}: Citation first-appearance order is {si_order} (expected {list(range(1, len(si_order) + 1))}); "
                    f"run 'report_tools.py renumber --draft \"{sn}\" --citations' to align."
                )
        elif si_cited and not si_defined and not empty_si:
            warnings.append(
                f"{sn}: Numbered citations found in {sn} prose but no References entries were parsed under its References heading."
            )

    # 7. Section word counts, figure legends & active hard caps
    draft_leg_list_lines = _legend_list_section_lines(draft_scan)
    main_legends, ed_legends, legend_body_lines = _extract_legends(
        draft_scan, draft_phs, draft_ph_lines, draft_leg_list_lines
    )
    prose_excluded_lines = draft_ph_lines | legend_body_lines

    sections = _split_sections(draft_scan)
    abstract_words = 0
    main_body_words = 0
    main_prose_chunks: list[str] = []
    spelling_chunks: list[str] = []
    results_sub_lens: list[int] = []
    main_ref_lines: list[MdLine] = []

    has_intro = any(_classify_section(s["heading"]) == "intro" for s in sections)
    has_abstract = any(_classify_section(s["heading"]) == "abstract" for s in sections)
    seen_post_body = False
    seen_results_or_discussion = False
    unsplit_abstract_info: tuple[int, int, str, int] | None = None

    for sec in sections:
        role = _classify_section(sec["heading"])
        prose = _extract_prose_only(sec["lines"], prose_excluded_lines)
        if role in {"legends", "references", "backmatter"}:
            seen_post_body = True
            continue
        if role == "methods":
            if seen_results_or_discussion:
                seen_post_body = True
            continue
        if role in {"intro", "results", "discussion"}:
            seen_post_body = False
            if role in {"results", "discussion"}:
                seen_results_or_discussion = True

        if role == "preamble":
            main_ref_lines.extend(sec["lines"])
            if not has_abstract and prose.strip():
                def _is_preamble_meta(p: str) -> bool:
                    if re.match(r"^\*\*(?:Authors?|Affiliations?|Correspondence|Keywords)\b", p, re.IGNORECASE):
                        return True
                    w = _count_words(p)
                    if w <= 30:
                        if re.search(
                            r"(?:Department\s+of|University\s+of|Institute\s+of|\bUniversity\b|\bHospital\b|\bSchool\s+of\b|@)",
                            p,
                            re.IGNORECASE,
                        ) and not re.search(
                            r"\b(?:we|our|here|this study|results|show|demonstrate|find|propose|present)\b",
                            p,
                            re.IGNORECASE,
                        ):
                            return True
                        if not re.search(r"[.!?]\s*$", p):
                            _aname = r"[*_]*[A-Z][A-Za-z'’-]+(?:\s+[A-Z]\.?)*\s+[A-Z][A-Za-z'’-]+(?:[*_\d^†‡]|,\d)*"
                            if re.fullmatch(rf"{_aname}(?:\s*(?:,\s*and\s+|,\s*|\s+and\s+|\s*&\s*){_aname})*", p):
                                return True
                    return False

                pre_split_idx = _find_end_abstract_idx(sec["lines"])
                if pre_split_idx is not None:
                    pre_abs = _extract_prose_only(sec["lines"][:pre_split_idx], prose_excluded_lines)
                    pre_intro = _extract_prose_only(sec["lines"][pre_split_idx + 1 :], prose_excluded_lines)
                    abs_paras = [
                        p.strip() for p in re.split(r"\n\s*\n", pre_abs)
                        if p.strip() and not _is_preamble_meta(p.strip())
                    ]
                    if abs_paras:
                        abstract_words += _count_words("\n\n".join(abs_paras))
                    if pre_intro.strip():
                        main_body_words += _count_words(pre_intro)
                        main_prose_chunks.append(pre_intro)
                else:
                    paras = [
                        p.strip() for p in re.split(r"\n\s*\n", prose)
                        if p.strip() and not _is_preamble_meta(p.strip())
                    ]
                    if len(paras) >= 2 and not has_intro:
                        abstract_words += _count_words(paras[0])
                        rest = "\n\n".join(paras[1:])
                        main_body_words += _count_words(rest)
                        main_prose_chunks.append(rest)
                    elif len(paras) >= 1:
                        abstract_words += _count_words("\n\n".join(paras))
        elif role == "abstract":
            main_ref_lines.extend(sec["lines"])
            split_idx = _find_end_abstract_idx(sec["lines"])
            if split_idx is not None:
                abs_part = _extract_prose_only(sec["lines"][:split_idx], prose_excluded_lines)
                intro_part = _extract_prose_only(sec["lines"][split_idx + 1 :], prose_excluded_lines)
                abstract_words += _count_words(abs_part)
                if intro_part.strip():
                    main_body_words += _count_words(intro_part)
                    main_prose_chunks.append(intro_part)
            else:
                aw = _count_words(prose)
                abstract_words += aw
                if not has_intro and aw > 250:
                    abs_paras = [p for p in re.split(r"\n\s*\n", prose) if p.strip()]
                    if len(abs_paras) >= 3:
                        abs_hdr = f"{'#' * sec.get('level', 2)} {sec['heading']}".strip()
                        unsplit_abstract_info = (len(abs_paras), aw, abs_hdr, int(sec.get("heading_line", 1)))
        elif role in {"intro", "results", "discussion"}:
            main_ref_lines.extend(sec["lines"])
            main_body_words += _count_words(prose)
            main_prose_chunks.append(prose)
            if role == "results":
                sub_lvl = int(sec.get("level", 2)) + 1
                for sln in sec["lines"]:
                    if not sln.is_opaque and sln.heading_level == sub_lvl:
                        sh_txt = _displayed_heading(sln.heading_text, draft_link_refs)
                        if sh_txt:
                            results_sub_lens.append(len(sh_txt))
        elif role == "other" and not seen_post_body:
            main_ref_lines.extend(sec["lines"])
            if prose.strip():
                seen_results_or_discussion = True
                main_body_words += _count_words(prose)
                main_prose_chunks.append(prose)

    if max_abstract_words > 0 and abstract_words > max_abstract_words:
        blockers.append(f"Abstract word count ({abstract_words}) exceeds hard cap ({max_abstract_words}).")
    if max_main_words > 0 and main_body_words > max_main_words:
        blockers.append(f"Main body word count ({main_body_words}) exceeds hard cap ({max_main_words}).")

    if max_legend_words > 0:
        for leg in main_legends:
            if leg["words"] > max_legend_words:
                blockers.append(f"Legend '{leg['label']}' ({leg['words']}w, line {leg['line']}) exceeds hard cap ({max_legend_words}w).")
    if max_ed_legend_words > 0:
        for leg in ed_legends:
            if leg["words"] > max_ed_legend_words:
                blockers.append(f"Extended Data Legend '{leg['label']}' ({leg['words']}w, line {leg['line']}) exceeds hard cap ({max_ed_legend_words}w).")

    # 8. UK/US spelling consistency (blocking when explicitly locked uk/us; warning in auto mode)
    for _, fscan, fph, _ in manuscript_sources:
        link_refs = collect_link_ref_labels(fscan)
        for block in _readable_blocks(fscan, fph, set()):
            spelling_chunks.append(" ".join(
                _visible_text(ln.prose_text, link_refs, prose_only=True).strip() for ln in block
            ))
    for ph in all_phs:
        ph_txt = " ".join(x for x in (ph.get("title", ""), ph.get("draft_legend", "")) if x).strip()
        if ph_txt:
            spelling_chunks.append(_visible_text(ph_txt, prose_only=True))

    ref_lines = {ln.lineno for ln in draft_scan if ln.in_refs}
    body_prose = "\n\n".join(main_prose_chunks) if main_prose_chunks else _extract_prose_only(draft_scan, prose_excluded_lines | ref_lines)
    spelling_prose = "\n".join(PROPER_NOUN_SPELLING_EXEMPT_RE.sub(" ", chunk) for chunk in spelling_chunks)
    for raw_term in allow_spelling or []:
        term = raw_term.strip()
        if term:
            spelling_prose = re.sub(rf"(?<!\w){re.escape(term)}(?!\w)", " ", spelling_prose, flags=re.IGNORECASE)
    uk_hits = sorted({uk for uk, _ in UK_US_PAIRS if re.search(rf"\b{uk}\b", spelling_prose, re.IGNORECASE)})
    us_hits = sorted({us for _, us in UK_US_PAIRS if re.search(rf"\b{us}\b", spelling_prose, re.IGNORECASE)})
    if spelling == "uk" and us_hits:
        blockers.append(f"US spelling found under locked UK spelling: {us_hits}.")
    elif spelling == "us" and uk_hits:
        blockers.append(f"UK spelling found under locked US spelling: {uk_hits}.")
    elif spelling == "auto" and uk_hits and us_hits:
        warnings.append(f"Mixed UK/US spelling detected (UK: {uk_hits[:5]}; US: {us_hits[:5]}). Lock --spelling uk|us to enforce.")

    # 9. Canonical format-conformance notices (non-blocking advisories with file:line locations pointing to /ms-format)
    def _fmt_locs(locs: list[str]) -> str:
        shown = ", ".join(locs[:3])
        return f"{shown}, +{len(locs) - 3} more" if len(locs) > 3 else shown

    format_warnings: list[str] = []
    heading_disp_locs: list[str] = [
        f"{draft_path.name}:{leg['line']}" for leg in main_legends + ed_legends if leg.get("source") == "heading"
    ]
    seen_hdisp: set[str] = set(heading_disp_locs)
    bullet_cap_locs: list[str] = []
    bare_bold_locs: list[str] = []
    ed_short_locs: list[str] = []
    atx_close_locs: list[str] = []
    pandoc_fig_locs: list[str] = []
    missing_img_locs: list[str] = []

    std_roles = {"abstract", "intro", "results", "discussion", "methods", "references"}
    h1_std_locs = [
        f"{draft_path.name}:{s['heading_line']}"
        for s in sections
        if s["heading"] != "__PREAMBLE__" and s.get("level") == 1 and _classify_section(s["heading"]) in std_roles
    ]
    has_h2_sections = any(s["heading"] != "__PREAMBLE__" and s.get("level") == 2 for s in sections)

    scan_targets: list[tuple[str, Path, list[MdLine], set[int], set[int], bool]] = [
        (draft_path.name, draft_path.parent, draft_scan, draft_ph_lines, draft_leg_list_lines, False)
    ] + [
        (sn, sp.parent, sc, supp_ph_map[sp][0], _legend_list_section_lines(sc), False)
        for sp, sn, _, sc, _, _ in supp_items
    ]
    if refs_path is not None and refs_scan is not None:
        scan_targets.append((refs_path.name, refs_path.parent, refs_scan, set(), set(), True))

    def _check_local_img(base_dir: Path, raw_src: str, fname: str, lineno: int) -> None:
        if not check_local_images:
            return
        src = raw_src.strip().strip("<>").split("#", 1)[0].split("?", 1)[0]
        if not src or "{{" in src or src.startswith(("http://", "https://", "data:", "mailto:", "ftp://")):
            return
        cand = Path(src) if Path(src).is_absolute() else (base_dir / src)
        if not cand.is_file():
            missing_img_locs.append(f"{fname}:{lineno} ({src})")

    for fname, fdir, fscan, fph, fleg_list, is_ext_refs_only in scan_targets:
        f_lrefs = collect_link_ref_labels(fscan)
        for idx_ln, ln in enumerate(fscan):
            if ln.is_opaque:
                continue
            s_ln = ln.clean_text.strip()
            if ln.heading_level > 0 and _ATX_CLOSING_HASH_RE.match(s_ln):
                atx_close_locs.append(f"{fname}:{ln.lineno}")
            if is_ext_refs_only or ln.in_refs or ln.lineno in fph:
                continue
            if _PANDOC_FIG_DIV_RE.match(s_ln):
                pandoc_fig_locs.append(f"{fname}:{ln.lineno}")
                m_src = _PANDOC_SRC_ATTR_RE.search(s_ln)
                if m_src:
                    _check_local_img(fdir, m_src.group(1), fname, ln.lineno)
                continue
            if _PANDOC_DIV_RE.match(s_ln):
                continue
            img_scan_ln, _ = mask_spans(s_ln, mask_links=False, mask_urls=False, mask_code=True, mask_math=True)
            for m_img in _MD_IMG_RE.finditer(img_scan_ln):
                _check_local_img(fdir, m_img.group(1) or m_img.group(2), fname, ln.lineno)
            if ln.heading_level in {2, 3, 4} and _HEADING_OTHER_DISPLAY_RE.match(s_ln):
                loc_h = f"{fname}:{ln.lineno}"
                if loc_h not in seen_hdisp:
                    k = idx_ln + 1
                    while k < len(fscan) and (
                        fscan[k].in_comment
                        or not fscan[k].clean_text.strip()
                        or (not fscan[k].in_fence and not fscan[k].in_math and fscan[k].clean_text.strip().startswith("!["))
                    ):
                        k += 1
                    delegated = k < len(fscan) and (
                        fscan[k].lineno in fph
                        or (
                            not fscan[k].in_fence
                            and not fscan[k].in_math
                            and CAPTION_START_RE.match(fscan[k].clean_text.strip()) is not None
                        )
                    )
                    if not delegated:
                        seen_hdisp.add(loc_h)
                        heading_disp_locs.append(loc_h)
            if ln.lineno in fleg_list and re.match(r"^[-*]\s+", s_ln):
                s_strip = re.sub(r"^[-*]\s+", "", s_ln)
                if CAPTION_START_RE.match(s_strip) or _STANDALONE_BOLD_ANCHOR_RE.match(s_strip):
                    bullet_cap_locs.append(f"{fname}:{ln.lineno}")
            elif _STANDALONE_BOLD_ANCHOR_RE.match(s_ln):
                bare_bold_locs.append(f"{fname}:{ln.lineno}")
            masked_ln, _ = mask_spans(s_ln, defined_link_refs=f_lrefs)
            if _ED_SHORTHAND_RE.search(masked_ln):
                ed_short_locs.append(f"{fname}:{ln.lineno}")

    if len(h1_std_locs) >= 2 and not has_h2_sections:
        format_warnings.append(
            f"Format: Pandoc all-H1 section headings detected ({len(h1_std_locs)} hits, e.g., {_fmt_locs(h1_std_locs)}); "
            "canonical format uses '# Title' + '##' top-level sections (run /ms-format to normalize)."
        )
    if heading_disp_locs:
        format_warnings.append(
            f"Format: {len(heading_disp_locs)} heading-style display caption(s) detected (e.g., {_fmt_locs(heading_disp_locs)}); "
            "canonical format uses '**Fig. N | Title.**' / '**Table N | Title.**' (run /ms-format to normalize)."
        )
    if bullet_cap_locs:
        format_warnings.append(
            f"Format: {len(bullet_cap_locs)} bullet-list display caption(s) detected (e.g., {_fmt_locs(bullet_cap_locs)}); "
            "canonical format uses un-bulleted '**Fig. N | Title.**' (run /ms-format to normalize)."
        )
    if bare_bold_locs:
        format_warnings.append(
            f"Format: {len(bare_bold_locs)} standalone bare-bold anchor(s) (e.g., {_fmt_locs(bare_bold_locs)}) detected; "
            "canonical format uses '**Fig. N | Title.**' (run /ms-format to normalize)."
        )
    if ed_short_locs:
        format_warnings.append(
            f"Format: 'ED Fig./Table' shorthand detected ({len(ed_short_locs)} hit(s), e.g., {_fmt_locs(ed_short_locs)}); "
            "canonical format uses 'Extended Data Fig./Table' (run /ms-format to normalize)."
        )
    if unsplit_abstract_info is not None:
        n_ap, w_ap, abs_hdr, abs_line = unsplit_abstract_info
        format_warnings.append(
            f"Format: '{draft_path.name}:{abs_line}' ('{abs_hdr}') has {n_ap} paragraphs ({w_ap}w) with no '## Introduction'; "
            "if unheaded Introduction paragraphs follow the Abstract, insert '<!-- END-ABSTRACT -->' between them (or run /ms-format)."
        )
    if atx_close_locs:
        format_warnings.append(
            f"Format: Trailing ATX closing hashes detected ({len(atx_close_locs)} hit(s), e.g., {_fmt_locs(atx_close_locs)}); "
            "canonical format omits closing '#' (run /ms-format to normalize)."
        )
    if pandoc_fig_locs:
        format_warnings.append(
            f"Format: Pandoc ':::figure' fenced div(s) detected ({len(pandoc_fig_locs)} hit(s), e.g., {_fmt_locs(pandoc_fig_locs)}); "
            "canonical format uses '<!-- FIGURE-PLACEHOLDER -->' or Markdown images (run /ms-format to normalize)."
        )
    if missing_img_locs:
        warnings.append(
            f"Missing local figure asset(s) referenced in Markdown ({len(missing_img_locs)} hit(s), e.g., {_fmt_locs(missing_img_locs)})."
        )
    warnings.extend(format_warnings)
    style_diag = _compute_style_diagnostics(body_prose)
    if main_prose_chunks and style_diag["nums_per_sentence"] >= 2.5:
        warnings.append(
            f"High Main Body numeric density (nums/sent={style_diag['nums_per_sentence']:.2f} >= 2.5); "
            "offload secondary numbers to Supplement/Display per writing_contract.md Rule 2."
        )

    # Lightweight venue-cap telemetry (title chars, Results subheadings, unique Main vs Total refs)
    title_chars = 0
    for ln in draft_scan:
        if ln.in_fence or ln.in_frontmatter or ln.in_comment:
            continue
        if ln.heading_level == 1:
            t_txt = ln.heading_text
            if _looks_like_doc_title_h1(t_txt, _classify_section(t_txt)):
                title_chars = len(_displayed_heading(t_txt, draft_link_refs))
            break
        if ln.clean_text.strip():
            break

    main_cited_ids, _ = _extract_numbered_citations(
        main_ref_lines, draft_ph_lines, draft_leg_lines, defined_link_refs=draft_link_refs
    )
    main_ref_count = len(set(main_cited_ids))
    total_ref_count = len(defined_refs)

    return {
        "draft": str(draft_path),
        "word_counts": {
            "title_chars": title_chars,
            "abstract_words": abstract_words,
            "main_body_words": main_body_words,
            "results_subheading_count": len(results_sub_lens),
            "results_subheading_max_chars": max(results_sub_lens) if results_sub_lens else 0,
            "main_ref_count": main_ref_count,
            "total_ref_count": total_ref_count,
            "legends": [{k: v for k, v in leg.items() if k != "text"} for leg in main_legends],
            "ed_legends": [{k: v for k, v in leg.items() if k != "text"} for leg in ed_legends],
        },
        "HARD_INVARIANTS": {
            "passed": len(blockers) == 0,
            "strict_crossrefs": strict_crossrefs,
            "blocker_count": len(blockers),
            "blockers": blockers,
            "warnings": warnings,
            "format_warnings": format_warnings,
            "sequential_order_issues": order_issues,
        },
        "PLACEHOLDER_STATUS": {
            "pending_figure_placeholders": [
                {"file": p["file"], "label": p["label"], "status": p["status"], "line": p["start_line"], "panels": p["panels"]}
                for p in all_phs
            ],
            "detected_template_sources": sibling_templates,
            "numbers_binding": numbers_binding,
        },
        "STYLE_DIAGNOSTICS": style_diag,
    }


def _format_preflight_lines(res: dict[str, Any], header: str) -> list[str]:
    hi, ps, sd, wc = res["HARD_INVARIANTS"], res["PLACEHOLDER_STATUS"], res["STYLE_DIAGNOSTICS"], res["word_counts"]
    lines = [
        header,
        f"Words: Abstract={wc['abstract_words']}w | Main Body={wc['main_body_words']}w | Main Legends={len(wc['legends'])} | ED Legends={len(wc['ed_legends'])}",
    ]
    cap_parts: list[str] = []
    if wc.get("title_chars"):
        cap_parts.append(f"Title={wc['title_chars']}c")
    if wc.get("results_subheading_count"):
        cap_parts.append(f"Results Subheadings={wc['results_subheading_count']} (max {wc['results_subheading_max_chars']}c)")
    if wc.get("total_ref_count") or wc.get("main_ref_count"):
        cap_parts.append(f"Refs: Main={wc.get('main_ref_count', 0)}, Total={wc.get('total_ref_count', 0)}")
    if cap_parts:
        lines.append("Venue Telemetry: " + " | ".join(cap_parts))
    lines.append(
        f"HARD_INVARIANTS: {'PASS' if hi['passed'] else 'FAIL'} ({hi['blocker_count']} blocker(s), {len(hi['warnings'])} warning(s))"
    )
    lines.extend(f"  [BLOCKER] {b}" for b in hi["blockers"])
    lines.extend(f"  [WARN]    {w}" for w in hi["warnings"])
    lines.append(f"PLACEHOLDER_STATUS: {len(ps['pending_figure_placeholders'])} pending figure placeholder(s)")
    lines.extend(
        f"  - {ph['label']} ({ph['status']}) at {ph['file']}:{ph['line']} panels={ph['panels']}"
        for ph in ps["pending_figure_placeholders"]
    )
    if ps["detected_template_sources"]:
        lines.append(f"  - Detected sibling template source(s): {ps['detected_template_sources']}")
    if ps.get("numbers_binding"):
        nb = ps["numbers_binding"]
        if nb.get("template_mode", bool(nb.get("referenced_keys"))):
            lines.append(
                f"  - Numbers binding ({Path(nb['numbers_file']).name}): "
                f"{len(nb['referenced_keys'])} referenced, {len(nb['missing_keys'])} missing, "
                f"{len(nb.get('null_keys', []))} null, {nb.get('unused_count', len(nb['unused_keys']))} unused"
            )
        else:
            lines.append(
                f"  - Numbers ledger ({Path(nb['numbers_file']).name}): "
                f"{nb.get('total_scalar_keys', 0)} scalar key(s) (non-template manuscript; 0 '{{{{...}}}}' tokens)"
            )
    lines.append(
        "STYLE_DIAGNOSTICS (Human-Only, Non-Blocking): "
        f"mean={sd['mean_sentence_words']}w, max={sd['max_sentence_words']}w, >60w={sd['sentences_over_60w']}, "
        f"<=20w={sd['pct_sentences_le_20w']}%, choppy_triplets={sd['choppy_le_18w_triplets']}, "
        f"nums/sent={sd['nums_per_sentence']}, em_dashes={sd['prose_em_dashes']}, spaced_en={sd['prose_spaced_en_dashes']}, "
        f"paren>=3={sd['high_paren_sentences_ge3']}"
    )
    if sd["ai_tell_hits"]:
        lines.append(f"  - AI-tell hits (human triage): {', '.join(sd['ai_tell_hits'])}")
    return lines


def _dedup_refs_and_supps(
    draft: Path | None,
    refs: Path | None,
    supps: list[Path],
    *,
    require_files: bool = False,
) -> tuple[Path | None, list[Path]]:
    draft_res = draft.resolve() if draft is not None else None
    refs_res: Path | None = None
    if refs is not None:
        if require_files and not refs.is_file():
            raise ValueError(f"References file not found: {refs}")
        refs_res = refs.resolve()
        if draft_res is not None and refs_res == draft_res:
            refs = None
            refs_res = None
    dedup_supps: list[Path] = []
    seen_supps: set[Path] = set()
    for sp in supps:
        if require_files and not sp.is_file():
            raise ValueError(f"Supplement file not found: {sp}")
        sp_res = sp.resolve()
        if (
            (draft_res is not None and sp_res == draft_res)
            or (refs_res is not None and sp_res == refs_res)
            or sp_res in seen_supps
        ):
            continue
        seen_supps.add(sp_res)
        dedup_supps.append(sp_res)
    return refs, dedup_supps


def cmd_preflight(args: argparse.Namespace) -> int:
    try:
        draft = resolve_path(args.draft, "--draft")
        supps = [resolve_path(p, "--supp") for p in (args.supp or [])]
        refs = resolve_path(args.refs, "--refs") if args.refs is not None else None
        numbers = resolve_path(args.numbers, "--numbers") if getattr(args, "numbers", None) is not None else None
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if not draft.is_file():
        print(f"ERROR: Draft file not found: {draft}", file=sys.stderr)
        return 1
    try:
        refs, supps = _dedup_refs_and_supps(draft, refs, supps, require_files=True)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if numbers is not None and not numbers.is_file():
        print(f"ERROR: Numbers JSON file not found: {numbers}", file=sys.stderr)
        return 1
    res = run_preflight_analysis(
        draft, supps, refs,
        max_main_words=args.max_main_words,
        max_abstract_words=args.max_abstract_words,
        max_legend_words=args.max_legend_words,
        max_ed_legend_words=args.max_ed_legend_words,
        spelling=args.spelling,
        numbers_path=numbers,
        strict_crossrefs=bool(getattr(args, "strict_crossrefs", False)),
        allow_spelling=list(getattr(args, "allow_spelling", None) or []),
    )
    emit(res, args.json, _format_preflight_lines(res, f"Preflight: {draft.name}"))
    return 0 if res["HARD_INVARIANTS"]["passed"] else 1


def _classify_filename_role(path: Path) -> str:
    stem, name = path.stem.lower(), path.name.lower()
    if name in {"shelved_results.md", "cut_findings.md"}:
        return "shelved"
    if path.suffix.lower() != ".md":
        return "companion"
    if re.match(r"^(?:references|refs|bibliography)(?:[._-].*)?$", stem):
        return "refs"
    if re.match(r"^(?:supplementary|supplemental|supplement|supporting|supp|si|extended_data|appendix)(?:[._-].*)?$", stem):
        return "supp"
    if (
        name in {"cover_letter.md", "figure_spec.md", "response_to_reviewers.md", "reporting_summary.md", "readme.md", "changelog.md", "contributing.md", "license.md", "citation.md"}
        or re.match(r"^(?:cover_letter|reporting_summary|figure_spec|response_to_reviewers|tutorial|quickstart|install|usage)(?:[._-].*)?$", stem)
    ):
        return "companion"
    return "draft_candidate"


def _file_modified_since_snapshot(path: Path, snap_created_at: str) -> bool:
    try:
        snap_dt = datetime.datetime.strptime(snap_created_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
        file_mtime = datetime.datetime.fromtimestamp(path.stat().st_mtime, tz=datetime.timezone.utc)
        return file_mtime >= snap_dt - datetime.timedelta(seconds=2)
    except Exception:
        return False


def _format_references(text: str, *, standalone: bool = False) -> str:
    """Preserve bibliography content while allowing heading levels and delimiters to change."""
    from ms_core import REF_HEADING_RE
    parts = []
    for line in scan_markdown(text)[0]:
        if not (standalone or line.in_refs):
            continue
        if line.heading_level and REF_HEADING_RE.match("# " + line.heading_text):
            parts.append(line.heading_text)
            continue
        if re.fullmatch(r"\s*(?:=+|-+)\s*", line.text):
            continue
        parts.append(line.text)
    return " ".join(" ".join(parts).split())


def _format_sequence(text: str) -> list[str]:
    """Protect interleaved template, citation, math and prose digits, even outside the prose scan."""
    return re.findall(TEMPLATE_TOKEN_RE.pattern + r"|\d+", text)


def _format_bindings(path: Path, tokens: set[str]) -> dict[str, tuple]:
    """Resolve placeholders just as preflight does, including indexed lists and format suffixes."""
    from decimal import Decimal
    raw = read_text_utf8(path)
    _load_numbers_json(raw)  # Apply the same finite-number and duplicate-key validation.
    values = {}

    def visit(obj, prefix):
        if isinstance(obj, (dict, list)):
            for key, value in (obj.items() if isinstance(obj, dict) else enumerate(obj)):
                visit(value, f"{prefix}.{key}" if prefix else str(key))
        else:
            if prefix in values:
                raise ValueError(f"ambiguous flattened key {prefix!r}")
            values[prefix] = (type(obj), obj.as_tuple() if isinstance(obj, Decimal) else obj)

    # Preserve precision even for a decimal edit smaller than a binary float ulp.
    visit(json.loads(raw, parse_float=Decimal), "")
    out = {}
    for token in tokens:
        key = token[2:-2]
        if key not in values and ":" in key:
            key = key.rsplit(":", 1)[0]
        if key not in values or values[key][1] is None:
            raise ValueError(f"no scalar value for {token}")
        out[token] = (key, *values[key])
    return out


def cmd_audit_diff(args: argparse.Namespace) -> int:
    try:
        bk_dir = resolve_path(args.before, "--before")
        manifest = load_snapshot_manifest(bk_dir)
        after_dir = resolve_path(args.after, "--after") if args.after is not None else None
        numbers_path = resolve_path(args.numbers, "--numbers") if getattr(args, "numbers", None) is not None else None
        explicit_draft = resolve_path(args.draft, "--draft") if args.draft is not None else None
        supp_after = [resolve_path(p, "--supp") for p in (args.supp or [])]
        refs_after = resolve_path(args.refs, "--refs") if args.refs is not None else None
        shelved_path = resolve_path(args.shelved, "--shelved") if args.shelved is not None else None
        explicit_shelved = shelved_path
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if after_dir is not None and not after_dir.is_dir():
        print(f"ERROR: --after directory not found: {after_dir}", file=sys.stderr)
        return 1
    if numbers_path is not None and not numbers_path.is_file():
        print(f"ERROR: Numbers JSON file not found: {numbers_path}", file=sys.stderr)
        return 1
    if shelved_path is not None and shelved_path.is_dir():
        print(f"ERROR: --shelved path is a directory: {shelved_path}", file=sys.stderr)
        return 1
    strict_format = bool(getattr(args, "strict_format", False))
    strict_numeric = strict_format or args.strict_no_numeric_change
    format_errors: list[str] = []
    changed_bindings: list[str] = []
    before_nums: collections.Counter[str] = collections.Counter()
    after_nums: collections.Counter[str] = collections.Counter()
    before_tpl: collections.Counter[str] = collections.Counter()
    after_tpl: collections.Counter[str] = collections.Counter()

    draft_after: Path | None = explicit_draft
    try:
        refs_after, supp_after = _dedup_refs_and_supps(explicit_draft, refs_after, supp_after, require_files=True)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    seen_supp_after = set(supp_after)
    explicit_supp_set = set(supp_after)
    explicit_draft_matched = False
    snapshotted_other_draft = False
    supp_was_tracked = False
    shelved_was_snapshotted = False
    shelved_before_nums: collections.Counter[str] = collections.Counter()
    shelved_after_nums: collections.Counter[str] = collections.Counter()
    shelved_before_tpl: collections.Counter[str] = collections.Counter()
    shelved_after_tpl: collections.Counter[str] = collections.Counter()
    tracked_live_paths: set[Path] = set()
    extra_warnings: list[str] = []
    before_prose, after_prose = [], []
    before_draft_bk: Path | None = None
    before_supp_bks: list[Path] = []
    before_refs_bk: Path | None = None
    before_numbers_bk: Path | None = None
    numbers_was_tracked = False
    bk_name_map: dict[str, str] = {}

    for entry in manifest["files"]:
        orig = Path(entry["original_path"])
        live = (after_dir / orig.name) if (after_dir and after_dir.is_dir()) else orig
        try:
            live_res = live.resolve()
        except (OSError, RuntimeError) as exc:
            print(f"ERROR: Invalid path in snapshot manifest '{live}': {exc}", file=sys.stderr)
            return 1
        tracked_live_paths.add(live_res)
        role = _classify_filename_role(orig)

        if explicit_shelved is not None and live_res == explicit_shelved:
            role = "shelved"
        elif explicit_draft is not None and live_res == explicit_draft:
            role = "draft"
            explicit_draft_matched = True
        elif refs_after is not None and live_res == refs_after:
            role = "refs"
        elif live_res in explicit_supp_set:
            role = "supp"
        elif explicit_shelved is not None and role == "shelved":
            role = "companion"
        elif explicit_draft is not None and role == "supp" and live_res.parent != explicit_draft.parent:
            # Companion tool-repo docs (e.g. tool_repo/docs/appendix.md) must not be merged as manuscript Supplements
            role = "companion"
        elif explicit_draft is not None and role == "draft_candidate":
            snapshotted_other_draft = True
            role = "companion"

        if entry["existed"]:
            try:
                files_root = (bk_dir / "files").resolve()
                bk_file = (bk_dir / entry["backup_rel"]).resolve()
            except (OSError, RuntimeError) as exc:
                print(f"ERROR: Invalid snapshot backup entry '{entry['backup_rel']}': {exc}", file=sys.stderr)
                return 1
            if not bk_file.is_relative_to(files_root):
                print(f"ERROR: Backup manifest entry escapes snapshot files directory: {entry['backup_rel']}", file=sys.stderr)
                return 1
            if not bk_file.is_file():
                print(f"ERROR: Backup file missing: {bk_file}", file=sys.stderr)
                return 1
            bk_name_map[bk_file.name] = orig.name
        else:
            bk_file = None
        if numbers_path is not None and live_res == numbers_path:
            numbers_was_tracked = True
            before_numbers_bk = bk_file

        if role in {"refs", "companion"}:
            if role == "refs":
                if strict_format:
                    old = read_text_utf8(bk_file) if bk_file is not None else ""
                    new = read_text_utf8(live) if live.is_file() else ""
                    if _format_references(old, standalone=True) != _format_references(new, standalone=True):
                        format_errors.append(f"{orig.name}: reference content changed during formatting.")
                if refs_after is None and live.is_file():
                    refs_after = live
                if before_refs_bk is None and bk_file is not None:
                    before_refs_bk = bk_file
            continue

        before_text = read_text_utf8(bk_file) if bk_file is not None else ""
        after_text = read_text_utf8(live) if live.is_file() else ""

        if role == "shelved":
            shelved_was_snapshotted = True
            if shelved_path is None:
                shelved_path = live
            shelved_before_nums += _extract_numeric_tokens(before_text, shelved_content_only=True)
            shelved_after_nums += _extract_numeric_tokens(after_text, shelved_content_only=True)
            shelved_before_tpl += _extract_template_placeholders(before_text)
            shelved_after_tpl += _extract_template_placeholders(after_text)
            continue
        if role == "supp":
            supp_was_tracked = True
            if live.is_file() and live_res not in seen_supp_after:
                seen_supp_after.add(live_res)
                supp_after.append(live_res)
            if bk_file is not None and bk_file not in before_supp_bks:
                before_supp_bks.append(bk_file)
            _append_supp_dash_warning(live, before_text, after_text, extra_warnings)
        elif role in {"draft", "draft_candidate"}:
            if draft_after is None and live.is_file():
                draft_after = live
            if before_draft_bk is None and bk_file is not None:
                before_draft_bk = bk_file

        before_prose.append(before_text)
        after_prose.append(after_text)
        old_numbers, new_numbers, old_tokens, new_tokens = [], [], [], []
        before_nums += _extract_numeric_tokens(before_text, order=old_numbers)
        after_nums += _extract_numeric_tokens(after_text, order=new_numbers)
        before_tpl += _extract_template_placeholders(before_text, order=old_tokens)
        after_tpl += _extract_template_placeholders(after_text, order=new_tokens)
        if strict_format:
            if old_numbers != new_numbers:
                format_errors.append(f"{orig.name}: numeric tokens or their order changed during formatting.")
            if old_tokens != new_tokens:
                format_errors.append(f"{orig.name}: template placeholders or their order changed during formatting.")
            if _format_references(before_text) != _format_references(after_text):
                format_errors.append(f"{orig.name}: embedded reference content changed during formatting.")
            if old_numbers == new_numbers and old_tokens == new_tokens and (
                _format_sequence(before_text) != _format_sequence(after_text)
            ):
                format_errors.append(f"{orig.name}: source digits or template order changed during formatting.")

    if explicit_draft is not None and not explicit_draft_matched:
        if (
            explicit_draft.is_file()
            and supp_was_tracked
            and not snapshotted_other_draft
            and not _file_modified_since_snapshot(explicit_draft, manifest.get("created_at", ""))
        ):
            before_draft_bk = explicit_draft
            if strict_format:
                format_errors.append(f"{explicit_draft.name}: formatting requires a snapshotted draft.")
            dtext = read_text_utf8(explicit_draft)
            dnums = _extract_numeric_tokens(dtext)
            dtpl = _extract_template_placeholders(dtext)
            before_prose.append(dtext)
            after_prose.append(dtext)
            before_nums += dnums
            after_nums += dnums
            before_tpl += dtpl
            after_tpl += dtpl
            extra_warnings.append(
                f"'{explicit_draft.name}' pre-dates snapshot and was not snapshotted; using it as its own untouched baseline."
            )
        else:
            print(
                f"ERROR: Explicit --draft '{explicit_draft}' was not included in snapshot '{bk_dir}'. "
                "Pass the snapshotted draft path or create a new snapshot.",
                file=sys.stderr,
            )
            return 1

    refs_after, supp_after = _dedup_refs_and_supps(draft_after, refs_after, supp_after)

    for sp in supp_after:
        if sp.is_file() and sp not in tracked_live_paths:
            if strict_format:
                format_errors.append(f"{sp.name}: formatting requires a snapshotted supplement.")
            stext = read_text_utf8(sp)
            after_prose.append(stext)
            if _file_modified_since_snapshot(sp, manifest.get("created_at", "")):
                after_nums += _extract_numeric_tokens(stext)
                after_tpl += _extract_template_placeholders(stext)
                extra_warnings.append(
                    f"'{sp.name}' was modified or created after snapshot without being included in 'snapshot --files'; "
                    "include it in pre-edit snapshots for rollback and exact numeric/archival-Supplement deltas."
                )
            else:
                before_prose.append(stext)
                snums = _extract_numeric_tokens(stext)
                stpl = _extract_template_placeholders(stext)
                before_nums += snums
                after_nums += snums
                before_tpl += stpl
                after_tpl += stpl
                if sp not in before_supp_bks:
                    before_supp_bks.append(sp)
                extra_warnings.append(
                    f"'{sp.name}' pre-dates snapshot and was not snapshotted; using it as its own untouched baseline."
                )

    if not shelved_was_snapshotted:
        if shelved_path is None and draft_after is not None:
            for cname in ("SHELVED_RESULTS.md", "CUT_FINDINGS.md"):
                if (draft_after.parent / cname).is_file():
                    shelved_path = draft_after.parent / cname
                    break
        if shelved_path is not None and shelved_path.is_file():
            if _file_modified_since_snapshot(shelved_path, manifest.get("created_at", "")):
                stext = read_text_utf8(shelved_path)
                shelved_after_nums = _extract_numeric_tokens(stext, shelved_content_only=True)
                shelved_after_tpl = _extract_template_placeholders(stext)
                extra_warnings.append(
                    f"'{shelved_path.name}' was not included in the pre-edit snapshot; include it in 'snapshot --files' for exact per-round numeric deltas."
                )
            else:
                extra_warnings.append(f"'{shelved_path.name}' pre-dates snapshot and was not snapshotted; ignored for numeric conservation.")

    newly_shelved_nums = shelved_after_nums - shelved_before_nums
    dropped_from_ms = before_nums - after_nums
    moved_to_shelved = dropped_from_ms & newly_shelved_nums
    unaccounted_drops = dropped_from_ms - newly_shelved_nums
    vanished_drops = collections.Counter({k: v for k, v in unaccounted_drops.items() if after_nums.get(k, 0) == 0})
    count_reduced_drops = collections.Counter({k: v for k, v in unaccounted_drops.items() if after_nums.get(k, 0) > 0})
    added_in_after = after_nums - before_nums

    newly_shelved_tpl = shelved_after_tpl - shelved_before_tpl
    dropped_tpl_raw = before_tpl - after_tpl
    moved_tpl_to_shelved = dropped_tpl_raw & newly_shelved_tpl
    unaccounted_dropped_tpl = dropped_tpl_raw - newly_shelved_tpl
    added_tpl = after_tpl - before_tpl

    if draft_after is None or not draft_after.is_file():
        print("ERROR: Could not identify a live Markdown draft file for audit-diff. Pass --draft explicitly.", file=sys.stderr)
        return 1

    strict_xref = bool(getattr(args, "strict_crossrefs", False))
    allow_sp = list(getattr(args, "allow_spelling", None) or [])
    preflight_res = run_preflight_analysis(
        draft_after, supp_after, refs_after,
        max_main_words=args.max_main_words,
        max_abstract_words=args.max_abstract_words,
        max_legend_words=args.max_legend_words,
        max_ed_legend_words=args.max_ed_legend_words,
        spelling=args.spelling,
        numbers_path=numbers_path,
        strict_crossrefs=strict_xref,
        allow_spelling=allow_sp,
    )
    if strict_format:
        if refs_after is not None and refs_after.resolve() not in tracked_live_paths:
            format_errors.append(f"{refs_after.name}: formatting requires snapshotted references.")
        if newly_shelved_nums or newly_shelved_tpl:
            format_errors.append("Formatting cannot add numbers or template placeholders to the shelf.")
        if before_tpl or after_tpl:
            if numbers_path is None or before_numbers_bk is None:
                extra_warnings.append("Untracked template bindings. Snapshot the numbers JSON and pass --numbers "
                                      "to compare bound values.")
            else:
                tokens = set(before_tpl) & set(after_tpl)
                try:
                    prior = _format_bindings(before_numbers_bk, tokens)
                    current = _format_bindings(numbers_path, tokens)
                except (ValueError, OSError, ArithmeticError, RecursionError) as exc:
                    format_errors.append(f"Cannot verify formatting bindings for {numbers_path.name}: {exc}")
                else:
                    changed_bindings = sorted(k for k in tokens if prior[k] != current[k])
                    if changed_bindings:
                        format_errors.append(f"{numbers_path.name}: bound scalar changes for {changed_bindings}.")
    preflight_res["HARD_INVARIANTS"]["warnings"].extend(extra_warnings)

    preflight_blocker_count = len(preflight_res["HARD_INVARIANTS"]["blockers"])
    blockers = list(preflight_res["HARD_INVARIANTS"]["blockers"])
    if unaccounted_dropped_tpl:
        blockers.append(f"Template placeholder(s) dropped without moving to SHELVED_RESULTS.md: {dict(unaccounted_dropped_tpl)}.")
    blockers.extend(format_errors)
    if strict_numeric and (unaccounted_drops or added_in_after):
        blockers.append(
            f"Strict zero-number-mutation violation: dropped={dict(unaccounted_drops)}, added={dict(added_in_after)}."
        )
    semantic = meaning_changes(before_prose, after_prose)
    for warning in semantic:
        destination = blockers if strict_numeric else preflight_res["HARD_INVARIANTS"]["warnings"]
        destination.append("Check numeric meaning — "+warning+".")
    extra_blockers = blockers[preflight_blocker_count:]

    def _norm_blocker_sig(msg: str) -> str:
        s = msg
        for bk_n, orig_n in bk_name_map.items():
            s = s.replace(bk_n, orig_n)
        return re.sub(r"\b([Ll]ine)\s+\d+\b", r"\1 N", s)

    before_sig_counts: collections.Counter[str] = collections.Counter()
    if before_draft_bk is not None and before_draft_bk.is_file():
        eff_before_refs = before_refs_bk
        if eff_before_refs is None and refs_after is not None and refs_after.is_file() and refs_after.resolve() not in tracked_live_paths:
            eff_before_refs = refs_after
        eff_before_numbers = before_numbers_bk if numbers_was_tracked else numbers_path
        before_pf = run_preflight_analysis(
            before_draft_bk, before_supp_bks, eff_before_refs,
            max_main_words=args.max_main_words,
            max_abstract_words=args.max_abstract_words,
            max_legend_words=args.max_legend_words,
            max_ed_legend_words=args.max_ed_legend_words,
            spelling=args.spelling,
            numbers_path=eff_before_numbers,
            strict_crossrefs=strict_xref,
            allow_spelling=allow_sp,
            check_local_images=False,
        )
        for bb in before_pf["HARD_INVARIANTS"]["blockers"]:
            before_sig_counts[_norm_blocker_sig(bb)] += 1

    preexisting_blockers: list[str] = []
    new_blockers: list[str] = []
    preflight_blocker_tags: list[tuple[str, str]] = []
    for b in preflight_res["HARD_INVARIANTS"]["blockers"]:
        sig = _norm_blocker_sig(b)
        if before_sig_counts[sig] > 0:
            before_sig_counts[sig] -= 1
            preexisting_blockers.append(b)
            preflight_blocker_tags.append(("pre-existing", b))
        else:
            new_blockers.append(b)
            preflight_blocker_tags.append(("new", b))
    new_blockers.extend(extra_blockers)

    result = {
        "before_snapshot": str(bk_dir),
        "shelved_file": str(shelved_path) if shelved_path else None,
        "strict_no_numeric_change": bool(strict_numeric),
        "strict_format": strict_format,
        "changed_bindings": changed_bindings,
        "strict_crossrefs": strict_xref,
        "passed": len(blockers) == 0,
        "blockers": blockers,
        "new_blockers": new_blockers,
        "preexisting_blockers": preexisting_blockers,
        "preflight": preflight_res,
        "template_placeholder_diff": {
            "dropped": dict(unaccounted_dropped_tpl),
            "moved_to_shelved": dict(moved_tpl_to_shelved),
            "added": dict(added_tpl),
        },
        "numeric_diff": {
            "meaning_checks": semantic,
            "unaccounted_dropped_tokens": dict(unaccounted_drops),
            "vanished_dropped_tokens": dict(vanished_drops),
            "count_reduced_dropped_tokens": dict(count_reduced_drops),
            "moved_to_shelved_tokens": dict(moved_to_shelved),
            "added_tokens": dict(added_in_after),
        },
    }

    lines = _format_preflight_lines(preflight_res, f"Audit-Diff: {draft_after.name} vs {bk_dir.name}")
    if preexisting_blockers:
        tag_iter = iter(preflight_blocker_tags)
        lines = [
            f"  [BLOCKER ({next(tag_iter)[0]})] {ln[len('  [BLOCKER] '):]}"
            if ln.startswith("  [BLOCKER] ")
            else ln
            for ln in lines
        ]
    lines.append(f"Audit-Diff Verdict: {'PASS' if result['passed'] else 'FAIL'} ({len(blockers)} total blocker(s))")
    if preexisting_blockers:
        lines.append(f"  - Blocker breakdown: {len(new_blockers)} new, {len(preexisting_blockers)} pre-existing.")
        lines.extend(f"  [BLOCKER (new)] {b}" for b in extra_blockers)
    else:
        lines.extend(f"  [BLOCKER] {b}" for b in extra_blockers)
    if unaccounted_dropped_tpl:
        lines.append(f"  - Unaccounted dropped template placeholders: {dict(unaccounted_dropped_tpl)}")
    if moved_tpl_to_shelved:
        lines.append(f"  - Template placeholders moved to shelved: {dict(moved_tpl_to_shelved)}")
    lines.append(
        f"Numeric diff: unaccounted_drops={sum(unaccounted_drops.values())} "
        f"(vanished={sum(vanished_drops.values())}, still_present_dedup={sum(count_reduced_drops.values())}), "
        f"moved_to_shelved={sum(moved_to_shelved.values())}, added={sum(added_in_after.values())}"
    )
    if vanished_drops:
        lines.append(f"  - Vanished numbers (0 remaining in draft/supp): {dict(vanished_drops)}")
    if count_reduced_drops:
        lines.append(f"  - Count-reduced numbers (still present elsewhere): {dict(count_reduced_drops)}")
    if added_in_after:
        lines.append(f"  - Added numbers (verify against EXPERIMENT_LOG.md): {dict(added_in_after)}")
    emit(result, args.json, lines)
    return 0 if result["passed"] else 1
