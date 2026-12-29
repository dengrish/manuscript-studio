#!/usr/bin/env python3
"""ms_manuscript.py — Strictly read-only manuscript preflight and audit-diff analysis."""

from __future__ import annotations

import argparse
import collections
import datetime
import glob
import html
import json
import math
import unicodedata
import re
import sys
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import unquote

from ms_core import (
    BRACKET_CITE_RE,
    CAPTION_SEP,
    CAPTION_START_RE,
    HR_RE,
    MASK_TOKEN_RE,
    MdLine,
    PANEL_CONT_RE,
    _links,
    check_unclosed_blocks,
    collect_link_ref_labels,
    emit,
    expand_panel_letters,
    extract_figure_placeholders,
    iter_images,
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
SUBSCRIPT_MAP = str.maketrans("₀₁₂₃₄₅₆₇₈₉₋₊", "0123456789-+")
SUPERSCRIPT_MAP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")

# Unified read-only display-item patterns (Nature, Science/Cell, PLOS)
# Singular labels match ONE item/range/panel-list (preventing "Fig. 1, 120 genomes" or "Table 1, 5 cohorts").
# Plural labels disallow comma-only continuation after ranges ("Figs. 1–2, 120 genomes") and require comma-only lists
# without "and"/"&" to end at punctuation, EOS, or a display predicate (preventing "Figs. 1, 2, 120 genomes").
# Panel continuations require an anchored panel letter, same case, and reject stats/bio tokens ("p-value", "e.g.", "E. coli", "R^2", "N/A").
_PTAIL_GUARD = (
    r"(?!\w|[-–]\w|\.[A-Za-z]|\.\s+(?-i:[a-z])|[\^/(]|\s*[=<>≈≤≥~]"
    r"|\s+(?:cells?|values?|tests?|scores?|ax(?:is|es)|chromosomes?|strains?|types?|groups?|samples?|isolates?|genes?|clades?)\b)"
)
_DISPLAY_VERB = r"\s+(?:show|summari[sz]e|illustrate|compare|give|depict|present|demonstrate|display|highlight|report|are|provide|indicate|confirm|reveal|contain|list|describe)s?\b"
# A comma-separated panel can be the subject of any verb ("Fig. 1a, c failed").
# Apply the same scientific-notation exclusions as after a conjunction.
_PANEL_SEP = r"(?:\s*,\s*(?:and\s+)?|\s+and\s+|\s*&\s*)"
_LO_PTAIL = rf"(?:{_PANEL_SEP}(?-i:[b-z])(?:\s*[–-]\s*(?-i:[b-z]))?{_PTAIL_GUARD})*"
_HI_PTAIL = rf"(?:{_PANEL_SEP}(?!I\s+[a-z])(?-i:[B-Z])(?:\s*[–-]\s*(?-i:[B-Z]))?{_PTAIL_GUARD})*"


_RANGE_END_GUARD = r"(?!\d|\.\d|,\d{3}(?!\d)|:\d|%|-[A-Za-z]|\s+[A-Za-zµμ]{1,5}/[A-Za-z])"
_LIST_ITEM_GUARD = (_RANGE_END_GUARD +
                    r"(?!\s+(?:(?:biological|technical|independent)\s+)?(?:replicates?|samples?|patients?|subjects?|observations?)\b)")
_LIST_COMMA_END = (
    rf"(?=[;)\]]|,(?!\d)|\.(?!\d)|:(?!\d)|$|{_DISPLAY_VERB}"
    r"|\s+(?:for\s+(?:details|examples|more|further|additional)|in\s+(?:the|our)\s+(?:supplement|appendix))\b)"
)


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
        rf"|(?:\s*,\s*{another_range})+{_LIST_COMMA_END})?"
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

_FIGURE_IDS = (
    (rf"{_ED_PFX}\s+Fig(?:ure)?\.?\s*(\d+)", "ed_fig"),
    (rf"(?:{_SUPP_PFX}\s+Fig(?:ure)?\.?\s*[sS]?|Fig(?:ure)?\.?\s*[sS])(\d+)", "supp_fig"),
    (r"[sS](\d+)\s+Fig", "supp_fig"),
    (r"Fig(?:ure)?\.?\s*(\d+)", "fig"),
)

DEF_ANCHOR_PATTERNS: list[tuple[str, str]] = [
    (pattern, bucket)
    for label, bucket in _FIGURE_IDS
    for pattern in (rf"^#+\s*{label}\b", rf"^\*\*{label}{_BOLD_DEF_TAIL}")
] + [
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
    table_lines = _gfm_tables(scanned)[0]
    for ln in scanned:
        s = ln.clean_text.strip()
        isolated = (
            ln.is_opaque or ln.heading_level or not s or s.startswith("<!--")
            or HR_RE.match(s) or _PANDOC_DIV_RE.match(s)
            or ln.in_definition or ln.lineno in table_lines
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
        and not ln.in_definition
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


def _count_words(text: str, link_refs: set[str] | None = None) -> int:
    cleaned = BRACKET_CITE_RE.sub(" ", _visible_text(text, link_refs))
    # Keep one word for decomposed accents and for scripts with combining marks.
    cleaned = "".join(c for c in unicodedata.normalize("NFC", cleaned) if not unicodedata.category(c).startswith("M"))
    return len(re.findall(r"[^\W_]+(?:[.,'’–-][^\W_]+)*", cleaned))


def _looks_like_doc_title_h1(heading: str, role: str) -> bool:
    if re.match(r"^\d+[.)]\s+", heading):
        return False
    return (role == "other"
            or (role == "abstract" and bool(re.match(r"^summary\s*[:—–-]\s*\S", heading, re.I)))
            or (bool(re.search(r"[:—-]", heading)) and len(heading.split()) >= 4))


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


_PLAIN_SECTION_RE = re.compile(
    r"^(?:abstract|structured abstract|summary|introduction|results|discussion|conclusions?|"
    r"methods|online methods|materials and methods|references|supplementary information)$", re.I
)


def section_label(ln: MdLine, link_refs: set[str] | None = None) -> str:
    """Visible ATX/Setext heading, or a supported standalone section label."""
    if ln.is_opaque or ln.in_definition:
        return ""
    if ln.heading_level:
        return _displayed_heading(ln.heading_text, link_refs or set()).strip()
    plain = ln.prose_text.strip().rstrip(":")
    if plain.startswith(("*", "_")):
        plain = _displayed_heading(plain, link_refs or set()).rstrip(":")
    return plain if _PLAIN_SECTION_RE.fullmatch(plain) else ""


def _is_preamble_meta(p: str) -> bool:
    p = html.unescape(p).replace("\u00a0", " ").strip()
    if re.match(r"^(?:(?:\\?[*]|[†‡§])*\s*)?(?:(?:\*\*|__)(?:Authors?|Affiliations?|Correspondence|Corresponding authors?|Keywords)\b|"
                r"(?:Authors?|Affiliations?|Correspondence|Corresponding authors?|Keywords)\s*:)", p, re.I):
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
            _aname = r"[*_]*[A-Z][A-Za-z'’-]+(?:\s+[A-Z]\.?)*\s+[A-Z][A-Za-z'’-]+(?:\\?[*]|[_^\d†‡§]|,\s*(?:\\?[*]|[\d†‡§]))*"
            if re.fullmatch(rf"{_aname}(?:(?:\s*,\s*(?:and\s+)?|\s+and\s+|\s*&\s*){_aname})*", p):
                return True
    return False


def _mixed_h1_abstract_end(lines: list[MdLine], refs: set[str]) -> int | None:
    """Recognise a legacy single H1 abstract followed by an H2 manuscript.

    An isolated H2 Results or Validation belongs to a structured H1 abstract.
    Only infer a change of hierarchy from a complete body and back section.
    """
    if any(ln.heading_level == 1 or _is_end_abstract(ln) for ln in lines):
        return None
    start = None
    discussion = False
    for ln in lines:
        if ln.heading_level != 2:
            continue
        label = section_label(ln, refs)
        role = _classify_section(label)
        if start is None:
            if role != "results" and label.casefold() != "introduction":
                return None
            start = ln.lineno
        elif label.casefold() == "discussion":
            discussion = True
        elif discussion and role in {"methods", "legends", "backmatter"}:
            return start - 1
    return None


def opening_abstract(scanned: list[MdLine]) -> tuple[int, int] | None:
    """Return one-based inclusive bounds of a labelled opening, heading included.

    A summary after the body has begun is not the opening. A heading owns all
    subordinate headings except in the legacy mixed-H1 layout above. An
    exposed delimiter or peer/ancestor ends the opening. For a standalone
    label use the usual H2 hierarchy and recognise peer labels.
    Unlabelled openings require confirmation in review. Only word telemetry
    estimates them from the preamble.
    """
    refs = collect_link_ref_labels(scanned)
    first = True
    start = None
    companion = False
    for index, ln in enumerate(scanned):
        if start is not None and _is_end_abstract(ln):
            return start, ln.lineno - 1
        if ln.is_opaque or ln.in_definition or not ln.prose_text.strip():
            continue
        label = section_label(ln, refs)
        if start is not None:
            if (0 < ln.heading_level <= (level or 2)
                    or (not level and label and not ln.heading_level)):
                return start, ln.lineno - 1
            continue
        role = _classify_section(label)
        title = first and ln.heading_level == 1 and _looks_like_doc_title_h1(label, role)
        first = False
        if title or (companion and not label):
            continue
        if role == "companion_summary":
            companion = True
            continue
        if role == "abstract":
            start, level = ln.lineno, ln.heading_level
            if not level:
                # A standalone structured abstract can contain bold labels
                # such as Results. An explicit delimiter resolves that ambiguity.
                for row in scanned[index + 1:]:
                    if 0 < row.heading_level <= 2:
                        break
                    if _is_end_abstract(row):
                        return start, row.lineno - 1
            if level == 1:
                end = _mixed_h1_abstract_end(scanned[index + 1:], refs)
                if end is not None:
                    return start, end
            continue
        if ln.in_refs or label or (not _is_preamble_meta(ln.prose_text.strip())
                                   and not re.fullmatch(r"=+|-+", ln.prose_text.strip())):
            return None
    return (start, scanned[-1].lineno) if start is not None else None


def _split_sections(scanned: list[MdLine]) -> list[dict[str, Any]]:
    opening = opening_abstract(scanned)
    refs = collect_link_ref_labels(scanned)
    has_fm = any(ln.in_frontmatter for ln in scanned)
    non_fm = [ln for ln in scanned if not ln.in_fence and not ln.in_frontmatter]
    first_nonempty_idx = _first_non_comment_idx(non_fm)

    core_roles = {"abstract", "intro", "results", "discussion"}
    hybrid_h1_roles = {"methods", "legends", "references", "backmatter"}

    first_is_title_h1 = False
    first_h1_role = "other"
    if first_nonempty_idx is not None and non_fm[first_nonempty_idx].heading_level == 1:
        fh = section_label(non_fm[first_nonempty_idx], refs)
        first_h1_role = _classify_section(fh)
        first_is_title_h1 = _looks_like_doc_title_h1(fh, first_h1_role)

    later_h1_roles: set[str] = set()
    later_h1_core = 0
    h1_rec_eff = 0
    h1_core_eff = 0
    h2_roles: list[str] = []
    for i, ln in enumerate(non_fm):
        if opening and opening[0] < ln.lineno <= opening[1]:
            continue
        if ln.heading_level == 1:
            r = _classify_section(section_label(ln, refs))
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
            h2_roles.append(_classify_section(section_label(ln, refs)))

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
        if opening and opening[0] < ln.lineno <= opening[1]:
            cur_lines.append(ln)
            continue
        # A plain abstract label and END-ABSTRACT are real boundaries even
        # without an ATX heading. Keep nested labels inside the opening.
        boundary = bool(opening and ln.lineno in (opening[0], opening[1] + 1))
        if split_level == 2 and ln.heading_level == 1 and i != first_nonempty_idx:
            h1_role = _classify_section(section_label(ln, refs))
            if h1_role in hybrid_h1_roles:
                sections.append({"heading": cur_heading, "heading_line": cur_heading_line, "level": cur_level, "lines": cur_lines})
                cur_heading = section_label(ln, refs)
                cur_heading_line = ln.lineno
                cur_level = 1
                cur_lines = []
                in_hybrid_h1 = True
                hybrid_pre_body = (h1_role == "methods" and not seen_body_h2)
                hybrid_has_later_results = hybrid_pre_body and any(
                    non_fm[k].heading_level == 2 and _classify_section(section_label(non_fm[k], refs)) == "results"
                    for k in range(i + 1, len(non_fm))
                )
                continue
            in_hybrid_h1 = False
            hybrid_pre_body = False
        if split_level == 2 and in_hybrid_h1 and ln.heading_level == 2:
            h2_txt = section_label(ln, refs)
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
        if boundary or (ln.heading_level == split_level and not in_hybrid_h1):
            if not boundary and i == first_nonempty_idx and keep_first_h1_in_preamble:
                cur_lines.append(ln)
                continue
            sections.append({"heading": cur_heading, "heading_line": cur_heading_line, "level": cur_level, "lines": cur_lines})
            cur_heading = "Introduction" if _is_end_abstract(ln) else section_label(ln, refs)
            cur_heading_line = ln.lineno
            cur_level = ln.heading_level
            if split_level == 2 and _classify_section(cur_heading) in {"results", "discussion"}:
                seen_body_h2 = True
            cur_lines = []
        else:
            cur_lines.append(ln)
    sections.append({"heading": cur_heading, "heading_line": cur_heading_line, "level": cur_level, "lines": cur_lines})
    for sec in sections:
        role = _classify_section(sec["heading"])
        if role == "abstract" and (not opening or sec["heading_line"] != opening[0]):
            role = "discussion"
        sec["role"] = role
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
            if _LEGEND_LIST_HEADING_RE.match(htxt) or htxt.casefold() == "extended data":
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


def _extract_prose_only(
    lines: list[MdLine], excluded_lines: set[int], table_lines: set[int] | None = None,
) -> str:
    if table_lines is None:
        table_lines = _gfm_tables(lines)[0]
    out: list[str] = []
    in_caption = False
    i = 0
    while i < len(lines):
        ln = lines[i]
        if ln.is_opaque or ln.in_definition or ln.lineno in excluded_lines:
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
        if ln.heading_level or ln.lineno in table_lines or _PANDOC_DIV_RE.match(s) or HR_RE.match(s):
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
    table_lines: set[int] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], set[int]]:
    if table_lines is None:
        table_lines = _gfm_tables(scanned)[0]
    link_refs = collect_link_ref_labels(scanned)
    contents = _contents_lines(scanned)
    ph_ids = {ph["start_line"]: _figure_id(ph["label"]) for ph in placeholders}
    main_legends: list[dict[str, Any]] = []
    ed_legends: list[dict[str, Any]] = []
    used_lines: set[int] = set()
    leg_list_set = legend_list_lines if legend_list_lines is not None else _legend_list_section_lines(scanned)

    def _is_cap_start(text: str, lineno: int) -> bool:
        if CAPTION_START_RE.match(text) or _STANDALONE_BOLD_ANCHOR_RE.match(text):
            return True
        if lineno in leg_list_set and re.match(r"^[-*+]\s+", text):
            stripped = re.sub(r"^[-*+]\s+", "", text)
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
            if (cln.heading_level or cln.in_definition or cln.lineno in table_lines
                    or nxt.startswith(("![", "<!--")) or _PANDOC_DIV_RE.match(nxt)
                    or HR_RE.match(nxt) or _is_cap_start(nxt, cln.lineno)):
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
        if (ln.is_opaque or ln.in_refs or ln.in_definition or ln.lineno in ph_lines
                or ln.lineno in table_lines or ln.lineno in contents):
            i += 1
            continue
        s = ln.clean_text.strip()
        s_cap = re.sub(r"^[-*+]\s+", "", s) if (ln.lineno in leg_list_set and re.match(r"^[-*+]\s+", s)) else s

        m_main = re.match(rf"^\*\*(Fig\.?\s*\d+|Figure\s*\d+){CAPTION_SEP}", s_cap, re.IGNORECASE)
        m_ed = re.match(rf"^\*\*({_ED_PFX}\s+Fig(?:ure)?\.?\s*\d+){CAPTION_SEP}", s_cap, re.IGNORECASE)
        m_bare_main = None if (m_main or m_ed) else re.match(r"^\*\*(Fig\.?\s*\d+|Figure\s*\d+)\*\*\s*$", s_cap, re.IGNORECASE)
        m_bare_ed = None if (m_main or m_ed or m_bare_main) else re.match(
            rf"^\*\*({_ED_PFX}\s+Fig(?:ure)?\.?\s*\d+)\*\*\s*$", s_cap, re.IGNORECASE
        )
        heading = section_label(ln, link_refs) if ln.heading_level else ""
        heading_tail = r"(?:\s*(?:\||\.|:|—|[–-]\s+)|\s*$)"
        m_h_main = re.match(rf"^(Fig\.?\s*\d+|Figure\s*\d+){heading_tail}", heading, re.IGNORECASE)
        m_h_ed = re.match(rf"^({_ED_PFX}\s+Fig(?:ure)?\.?\s*\d+){heading_tail}", heading, re.IGNORECASE)

        if m_main or m_ed:
            is_ed = bool(m_ed)
            label = (m_ed or m_main).group(1)  # type: ignore[union-attr]
            para = [s_cap]
            used_lines.add(ln.lineno)
            j = _collect_legend_body(i + 1, para)
            entry = {"label": label, "words": _count_words(" ".join(para), link_refs), "line": ln.lineno, "source": "caption", "text": " ".join(para)}
            (ed_legends if is_ed else main_legends).append(entry)
            i = j
            continue

        if m_bare_main or m_bare_ed or m_h_main or m_h_ed:
            is_heading = bool(m_h_main or m_h_ed)
            is_ed = bool(m_bare_ed or m_h_ed)
            label = (m_bare_ed or m_bare_main or m_h_ed or m_h_main).group(1)  # type: ignore[union-attr]
            body = i + 1
            if (is_heading and body < len(scanned) and not s.startswith("#")
                    and re.fullmatch(r"=+|-+", scanned[body].text.strip())):
                body += 1  # Setext underline
            j = _skip_blank_and_comments(body)
            # Skip intervening images. Only a caption for this same item can
            # replace its heading. A neighbouring figure must not hide a legend.
            while (j < len(scanned) and not scanned[j].is_opaque and not scanned[j].in_refs
                   and scanned[j].clean_text.strip().startswith("![")):
                j = _skip_blank_and_comments(j + 1)
            if j < len(scanned):
                nxt_ln = scanned[j]
                following = ph_ids.get(nxt_ln.lineno)
                first_nxt = nxt_ln.clean_text.strip()
                if not nxt_ln.is_opaque and _is_cap_start(first_nxt, nxt_ln.lineno):
                    following = _figure_id(re.sub(r"^[-*+]\s+", "", first_nxt).lstrip("*"))
                if following and following == _figure_id(label):
                    i += 1
                    continue
            head_txt = ln.heading_text if is_heading else s_cap
            para = [head_txt]
            used_lines.add(ln.lineno)
            j = _collect_legend_body(j, para)
            entry = {
                "label": label,
                "words": _count_words(" ".join(para), link_refs),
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
        entry = {"label": ph["label"], "words": _count_words(combined, link_refs), "line": ph["start_line"], "source": "placeholder", "text": combined}
        if re.match(r"^(?:Fig\.?|Figure)\s*\d+\b", ph["label"], re.IGNORECASE):
            main_legends.append(entry)
        elif re.match(rf"^{_ED_PFX}\s+Fig(?:ure)?\.?\s*\d+\b", ph["label"], re.IGNORECASE):
            ed_legends.append(entry)
    return main_legends, ed_legends, used_lines


def _split_gfm_cells(row: str) -> list[str]:
    """GFM splits the row before parsing inline markup, including code spans."""
    s = row.strip()
    cells: list[str] = []
    cur: list[str] = []
    i = 0
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s) and s[i + 1] in "\\|":
            # Consume an escaped backslash as a pair so the next pipe is live.
            cur.append("|" if s[i + 1] == "|" else "\\\\")
            i += 2
            continue
        if s[i] == "|":
            cells.append("".join(cur))
            cur = []
        else:
            cur.append(s[i])
        i += 1
    cells.append("".join(cur))
    if len(cells) > 1 and not cells[0]:
        cells.pop(0)
    if len(cells) > 1 and not cells[-1]:
        cells.pop()
    return cells


_TABLE_BREAK_RE = re.compile(
    r"^(?:#{1,6}(?:[ \t]|$)|(?:[-+*]|\d{1,9}[.)])(?:[ \t]|$)|<!--|"
    r"<(?:div|pre|table|p|ul|ol|blockquote|section|h[1-6])(?:[ \t>]|$))", re.I
)


def _gfm_tables(
    scanned: list[MdLine], *, headers: dict[int, tuple[str, ...]] | None = None,
) -> tuple[set[int], list[str]]:
    """Locate pipe tables for both cap accounting and uniform-width checks.

    A row needs no pipes at all. GFM pads short rows and can silently discard
    excess cells. Studio flags both, and checks until the block really ends.
    """
    def row(ln: MdLine) -> tuple[int, str]:
        if ln.is_opaque or ln.in_definition:
            return 0, ""
        text = ln.text.strip()
        depth = 0
        if text.startswith(">"):
            prefix = re.match(r"(?:>[ \t]*)+", text)
            depth = prefix[0].count(">")
            text = text[prefix.end():]
        if _TABLE_BREAK_RE.match(text) or _PANDOC_DIV_RE.match(text) or HR_RE.match(text):
            return depth, ""
        return depth, text

    table_lines: set[int] = set()
    issues: list[str] = []
    i = 0
    while i + 1 < len(scanned):
        ln, nxt = scanned[i], scanned[i + 1]
        i += 1
        if nxt.lineno != ln.lineno + 1 or "|" not in nxt.text:
            continue
        depth, separator = row(nxt)
        if not re.fullmatch(r"[ \t|:-]+", separator):
            continue
        cells = _split_gfm_cells(separator)
        if not all(re.fullmatch(r":?-+:?", cell.strip()) for cell in cells):
            continue
        header_depth, header = row(ln)
        if not header or header_depth != depth or ("|" not in header and len(cells) > 1):
            continue
        columns = tuple(_split_gfm_cells(header))
        width = len(columns)
        if len(cells) != width:
            unit = "column" if len(cells) == 1 else "columns"
            issues.append(f"Line {nxt.lineno}: GFM table separator has {len(cells)} {unit} (expected {width} from line {ln.lineno}).")
            continue  # Invalid separator. Do not exempt apparent prose from caps.
        table_lines.update((ln.lineno, nxt.lineno))
        i += 1
        while i < len(scanned) and scanned[i].lineno == scanned[i - 1].lineno + 1:
            data_depth, data = row(scanned[i])
            if not data or data_depth != depth:
                break
            cols = len(_split_gfm_cells(data))
            n = scanned[i].lineno
            if cols != width:
                unit = "column" if cols == 1 else "columns"
                issues.append(f"Line {n}: GFM table row has {cols} {unit} (expected {width} from line {ln.lineno}).")
            table_lines.add(n)
            if headers is not None:
                headers[n] = columns
            i += 1
    return table_lines, issues


def _check_gfm_tables(scanned: list[MdLine]) -> list[str]:
    return _gfm_tables(scanned)[1]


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


def _figure_id(label: str) -> tuple[str, str] | None:
    for pattern, bucket in _FIGURE_IDS:
        match = re.match(rf"{pattern}\b(?!\.\d)", label.strip(), re.IGNORECASE)
        if match:
            return bucket, match[1]
    return None


def _placeholder_title_issues(scanned: list[MdLine], placeholders: list[dict[str, Any]]) -> Iterator[str]:
    """The marker owns the figure. A conflicting title cannot declare a second one."""
    for ph in placeholders:
        expected = _figure_id(ph["label"])
        if not expected:
            yield f"{ph['file']} line {ph['start_line']}: Unrecognized FIGURE-PLACEHOLDER label '{ph['label']}'."
            continue
        # A soft wrap can split the label itself, e.g. "**Fig." / "2 | ...".
        for block in _prose_blocks(scanned[ph["start_line"]:ph["end_line"]]):
            line = block[0]
            if line.is_opaque or line.in_definition:
                continue
            if not line.heading_level and not line.prose_text.lstrip().startswith("**"):
                continue
            title = " ".join(_display_source(ln, set()) for ln in block)
            for pattern, family in DEF_ANCHOR_PATTERNS:
                match = re.match(pattern, title, re.IGNORECASE)
                if match:
                    if (family, match[1]) != expected:
                        yield (f"{ph['file']} line {line.lineno}: FIGURE-PLACEHOLDER '{ph['label']}' "
                               f"does not match enclosed title '{DISPLAY_LABELS[family]} {match[1]}'.")
                    break


def _manuscript_images(
    scanned: list[MdLine], placeholder_lines: set[int],
) -> Iterator[tuple[int, str, str]]:
    """Only real image uses in this document can declare figures or require assets."""
    excluded = placeholder_lines | {ln.lineno for ln in scanned
                                    if ln.in_refs or _PANDOC_DIV_RE.match(ln.prose_text.strip())}
    for lineno, alt, target in iter_images(scanned):
        if lineno not in excluded and target.strip():
            yield lineno, alt, target


def _collect_defined_anchors(
    scanned_files: list[list[MdLine]], placeholders: list[dict[str, Any]],
    *, locations: dict[tuple[str, str, str], list[str]] | None = None,
    filenames: list[str] | None = None,
    placeholder_lines: list[set[int]] | None = None,
) -> tuple[dict[str, set[str]], dict[tuple[str, str], set[str]]]:
    anchors: dict[str, set[str]] = {k: set() for k in DISPLAY_LABELS}
    ph_panels: dict[tuple[str, str], set[str]] = {}

    def record(bucket: str, number: str, kind: str, name: str, lineno: int) -> None:
        anchors[bucket].add(number)
        if locations is not None:
            locations.setdefault((bucket, number, kind), []).append(f"{name}:{lineno}")

    for ph in placeholders:
        figure = _figure_id(ph["label"])
        if figure:
            record(*figure, "placeholder", ph["file"], ph["start_line"])
            if ph.get("panels"):
                ph_panels[figure] = set(ph["panels"])

    for i, scanned in enumerate(scanned_files):
        name = filenames[i] if filenames else f"file {i + 1}"
        # Different supplements can have the same basename and line numbers.
        omitted = (placeholder_lines[i] if placeholder_lines is not None else
                   extract_figure_placeholders(scanned, name)[1] if placeholders else set())
        leg_list_lines = _legend_list_section_lines(scanned)
        contents = _contents_lines(scanned)
        for lineno, alt, _ in _manuscript_images(scanned, omitted):
            figure = _figure_id(alt)
            if figure and lineno not in contents:
                record(*figure, "image", name, lineno)
        for ln in scanned:
            if ln.is_opaque or ln.in_definition or ln.in_refs or ln.lineno in contents or ln.lineno in omitted:
                continue
            s = _display_source(ln, leg_list_lines)
            s, _ = mask_spans(s, mask_links=False, mask_urls=False)
            for pat, bucket in DEF_ANCHOR_PATTERNS:
                m = re.match(pat, s, re.IGNORECASE)
                if m and not re.match(r"\.\d", s[m.end(1):]):
                    record(bucket, m[1], "heading" if ln.heading_level else "caption", name, ln.lineno)
    return anchors, ph_panels


_EXTERNAL_DEST = re.compile(r"^\s*<?(?:[a-z][a-z0-9+.-]*:|//)", re.I)


def _display_link_refs(scanned: list[MdLine], *, strict: bool = False) -> dict[str, bool]:
    """Resolve reference links in this file. Values flag external destinations."""
    refs: dict[str, bool] = {}
    for ln in scanned:
        if ln.link_ref:
            if ln.link_ref in refs and strict:
                raise ValueError(f"line {ln.lineno}: ambiguous duplicate Markdown link key [{ln.link_ref}].")
            refs.setdefault(ln.link_ref, bool(_EXTERNAL_DEST.match(ln.link_destination)))
    return refs


def _display_links(
    text: str, refs: dict[str, bool],
) -> list[tuple[int, int, int, str]]:
    """Start, end of label, end of link, and key (empty for inline links)."""
    if "[" not in text:
        return []
    spans = [(a, a + len(label) + (3 if text[a] == "!" else 2), b, key or "")
             for a, b, label, key in _links(text, set(refs))]
    # Older drafts use unquoted filename spaces. Keep these paths literal
    # during display edits, without treating them as links in citation logic.
    if "](" in text:
        for m in re.finditer(r"!?\[[^\[\]\n]*\](\([^()\n]+\))", text):
            if not re.search(r"\.[\w-]+(?:#[\w-]+)?\)$", m[1]) or not re.search(r"[ \t]", m[1]):
                continue
            if not any(a < m.end() and b > m.start() for a, _, b, _ in spans):
                spans.append((m.start(), m.start(1), m.end(), ""))
        spans.sort()
    return spans


def _mask_md_links_and_images_for_display(
    line: str,
    saved: list[str],
    family: str,
    mapping: dict[int, int] | None = None,
    *,
    refs: dict[str, bool] | None = None,
) -> str:
    """Expose local display labels only. Fragment updates use actual heading pairs."""
    def save(txt: str) -> str:
        idx = len(saved)
        saved.append(txt)
        return f"\x00MSK{idx}\x00"

    refs = refs or {}
    parts = []
    cursor = 0
    for start, split, end, key in _display_links(line, refs):
        parts.append(line[cursor:start])
        label = line[start:split]
        target = line[split:end]
        external = refs[key] if key else _EXTERNAL_DEST.match(unmask_spans(target[1:-1], saved))
        if label.startswith("!") or external:
            parts.append(save(line[start:end]))
        else:
            # Leave definitions untouched. A changed collapsed/shortcut
            # label needs the ORIGINAL key explicitly, even in a 1/2 swap.
            if (mapping and key and target in ("", "[]") and
                    re.search(r"\btables?\b" if family == "supp_table" else r"\b(?:notes?|sections?|texts?)\b|§", key) and
                    any(mapping.get(int(n), int(n)) != int(n) for n in re.findall(r"\d+", key))):
                target = label
            parts.append(label)
            if target:
                parts.append(save(target))
        cursor = end
    parts.append(line[cursor:])
    return mask_bare_urls("".join(parts), saved)


def _collect_cited_anchors(
    scanned: list[MdLine], placeholder_lines: set[int], legend_lines: set[int],
    range_issues: list[str] | None = None,
) -> tuple[dict[str, set[str]], dict[tuple[str, str], set[str]], dict[str, list[int]]]:
    cited: dict[str, set[str]] = {k: set() for k in DISPLAY_LABELS}
    cited_panels: dict[tuple[str, str], set[str]] = collections.defaultdict(set)
    order: dict[str, list[int]] = {k: [] for k in DISPLAY_LABELS}
    link_refs = _display_link_refs(scanned)
    leg_list_lines = _legend_list_section_lines(scanned)

    contents = _contents_lines(scanned)
    for block in _readable_blocks(scanned, placeholder_lines, legend_lines):
        if block[0].lineno in contents:
            continue
        parts = []
        tokens: list[str] = []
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
            piece, saved = mask_spans(work, mask_links=False, mask_urls=False)
            offset = len(tokens)
            tokens.extend(unmask_spans(span, saved) for span in saved)
            parts.append(MASK_TOKEN_RE.sub(lambda m: f"\x00MSK{offset + int(m[1])}\x00", piece))
        masked = _mask_md_links_and_images_for_display("\n".join(parts), tokens, "supp_note", refs=link_refs)

        # Find non-overlapping matches across all families sorted by left-to-right offset
        hits: list[tuple[int, int, str, list[tuple[str, str]]]] = []
        excluded_spans: list[tuple[int, int]] = []
        for m_sub in _SUPP_NOTE_SUBSEC_RE.finditer(masked):
            st, en = m_sub.start(), m_sub.end()
            if any(not (en <= hs or st >= he) for hs, he, _, _ in hits):
                continue
            if _external_display(masked[:st], masked[en:], tokens):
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
                if _external_display(masked[:st], masked[en:], tokens):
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


# Match the same external-source syntax for discovery and rewriting. In
# "Table S1 of [2]" it is the paper's citation, not its table number,
# that belongs to the local numbering scheme.
_EXT_XREF_PREFIX_RE = re.compile(
    r"(?:\bet\s+al\.['’]s|\b[A-Z][A-Za-z-]{1,24}['’]s|\[\s*\d+\s*\]['’]s"
    r"|\b(?:[Ee]xternal|[Pp]ublished)\s+(?:paper['’]s\s+|study['’]s\s+)?"
    r"|\b(?:[Aa]ccording to|[Ss]tudy by [A-Z][A-Za-z-]+)\s+\[\d+\],\s*(?:their\s+)?)\s*[*_]*$"
)
_SOURCE_INTRO = r"^[*_]*\s*(?i:of|in|from)\s+"
_SOURCE_REF = r"(?:(?i:ref(?:erence)?s?)\.?\s*)?"
_EXT_XREF_SUFFIX_RE = re.compile(
    _SOURCE_INTRO + r"(?:[A-Z][A-Za-z-]+\s+(?:and\s+[A-Z][A-Za-z-]+\s+)?"
    r"(?:et\s+al\.|\[\d+\]|\(\d{4}[a-z]?\))"
    r"|" + _SOURCE_REF + r"\[\s*[sS]?\d+(?:\s*[,–-]\s*[sS]?\d+)*\s*\])"
)
_SOURCE_LINK_SUFFIX = re.compile(_SOURCE_INTRO + _SOURCE_REF + r"[*_]*\x00MSK(\d+)\x00")
_SOURCE_LINK_PREFIX = re.compile(r"\x00MSK(\d+)\x00['’]s\s*[*_]*$")


def _external_display(prefix: str, suffix: str, saved: list[str]) -> bool:
    """A fully masked link can identify the source of a display in another paper."""
    if _EXT_XREF_PREFIX_RE.search(prefix) or _EXT_XREF_SUFFIX_RE.search(suffix):
        return True
    anchor = _SOURCE_LINK_SUFFIX.match(suffix) or _SOURCE_LINK_PREFIX.search(prefix)
    if not anchor:
        return False
    idx = int(anchor[1])
    # Entire external links were masked. Local labels stay visible. A
    # code span, equation or image in the same slot is not attribution.
    return idx < len(saved) and saved[idx].startswith("[")


# ---------------------------------------------------------------------------
# Citations & References parsing
# ---------------------------------------------------------------------------

# Case-sensitive: skip only genuine unbackticked code array indexing (x_i[1], df.iloc[1], arr[0], df[1]),
# NEVER Markdown underscore italics (_Escherichia coli_[1]), bio IDs (UniRef_50[5], E.coli[8], AlphaFold2[2]),
# post-period citations (shown.[2], et al.[1]), or prose nouns (row[1], mat[2], tensor[3]).
CITATION_CODE_PREFIX_RE = re.compile(
    r"(?:(?<![A-Za-z0-9_])[a-z]_[a-z0-9]|\b[a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*|\b(?:arr|vec|idx|df|iloc|loc))$"
)
# Match the measurement label, not a trailing noun such as "host range".
# Preflight and numeric accounting share this heuristic. Format checks also compare the source.
_INTERVAL_LABEL = (
    r"(?:C\.?I\.?|(?-i:CIs)|CrIs?|IQRs?|HDIs?|HPDIs?|inter[-\s]?quartile\s+ranges?|"
    r"intervals?|(?:confidence|prediction|uncertainty)\s+(?:limits?|bounds?|bands?))"
)
_INTERVAL_PAIR = r"\s*(\d+)\s*[,–-]\s*(\d+)\s*"
_INTERVAL_UNIT = (
    r"(?:%|‰|°[CF]|(?:[kMmunpμµ]?g|[munpμµ]?mol|[munpμµ]?M|[munpμµ]?L|[kcmnuμµ]?m|"
    r"[kMG]?Hz|[munpμµ]?s|h|yr|years?|months?|weeks?|days?|hours?|minutes?|min|seconds?)\b)"
)
# Allow signed/decimal earlier intervals in a list without relaxing the
# integer-only condition for interpreting a potential numbered citation.
_BOUND = r"[+−-]?\s*(?:\d+(?:\.\d+)?|\.\d+)%?"
_PRIOR_INTERVAL = rf"\s*{_BOUND}\s*[,–-]\s*{_BOUND}\s*"
_INTERVAL_TARGET = r"(?:\s+(?:for|among|in|at|of)(?:\s+[\w%()–<>≤≥=+/-]+)+)?"
_INTERVAL_VALUE = (
    r"(?:\s+(?:of|is|was|are|were|spans?|spanned|equals?|equalled))?"
    r"(?:\s+(?:about|approximately|roughly|estimated\s+(?:as|at)|narrow|wide))?"
    r"(?:\s*[:,=])?\s*"
)
CITATION_INTERVAL_PREFIX_RE = re.compile(
    rf"\b{_INTERVAL_LABEL}(?!\w)(?:\s*\([^()\[\]|]*\)|,\s*{_INTERVAL_UNIT}(?:/\w+)?)?"
    rf"\)?{_INTERVAL_TARGET}{_INTERVAL_VALUE}"
    # A plural label can qualify a list of intervals across several lines.
    rf"(?:\[{_PRIOR_INTERVAL}\]\s*(?:,\s*(?:and\s+)?|(?:and|or|versus|vs\.?|to)\s+)"
    rf"(?:that{_INTERVAL_TARGET}{_INTERVAL_VALUE})?)*$",
    re.I,
)
_INTERVAL_ARM = r"(?:(?:arm|group)\s+)?(?:[A-Z]|control|treated|cases?)"
_LABELED_INTERVAL_RE = re.compile(
    rf"\b{_INTERVAL_LABEL}\s*:\s*"
    rf"(?:{_INTERVAL_ARM}\s+\[{_INTERVAL_PAIR}\]\s*(?:,\s*(?:and\s+)?|and\s+))*{_INTERVAL_ARM}\s+$",
    re.I,
)
_INTERVAL_SUFFIX_RE = re.compile(
    rf"^\s*\(\s*(?:\d+(?:\.\d+)?\s*%\s*)?"
    rf"(?:(?:confidence|credible|credibility|prediction|uncertainty|tolerance|reference)[-\s]+)?"
    rf"{_INTERVAL_LABEL}\s*\)", re.I
)
_POINT_EST_CI_PREFIX_RE = re.compile(
    rf"(?:^|[\s|(\[:=])(\d+(?:\.\d+)?|\.\d+)(?:\s*{_INTERVAL_UNIT}(?:/\w+)?)?\s+$"
)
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
    m_pair = re.fullmatch(_INTERVAL_PAIR, inner)
    if not m_pair:
        return False
    lo, hi = map(int, m_pair.groups())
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
    # A standalone zero-padded batch ID or ID range is not a citation.
    # A padded member must never exempt a whole comma-separated group.
    return "," not in s and bool(re.search(r"(?:^|[–-]\s*)0\d+", s))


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


def _interval_table_headers(scanned: list[MdLine]) -> dict[int, tuple[str, ...]]:
    """Associate each physical GFM data row with its column labels."""
    result: dict[int, tuple[str, ...]] = {}
    _gfm_tables(scanned, headers=result)
    return result


_TABLE_INTERVAL_RE = re.compile(rf"\b{_INTERVAL_LABEL}(?!\w)", re.I)
_SOURCE_COLUMN_RE = re.compile(r"\b(?:sources?|references?|refs?|citations?|papers?|studies|study)\b", re.I)


def _table_interval(prefix: str, headers: tuple[str, ...]) -> bool:
    """A bare pair at the start of a labelled interval cell belongs to the data."""
    if not headers:
        return False
    # Append a non-empty sentinel so a final separator still opens a new cell.
    cells = _split_gfm_cells(re.sub(r"^\s*(?:>\s*)+", "", prefix) + "[")
    col = len(cells) - 1
    if col >= len(headers) or cells[col].strip() != "[":
        return False
    if _TABLE_INTERVAL_RE.search(headers[col]):
        return True
    if _SOURCE_COLUMN_RE.search(headers[col]):
        return False
    # A stub or a neighbouring cell can supply the label, e.g. Median (IQR).
    return col > 0 and any(_TABLE_INTERVAL_RE.search(label) and not BRACKET_CITE_RE.search(label)
                           for label in (cells[0], cells[col-1]))


def _is_non_citation_prefix(
    prefix: str, inner: str, suffix: str = "", headers: tuple[str, ...] = (),
) -> bool:
    """Distinguish measurements and indexing from numeric references in exposed prose."""
    if CITATION_CODE_PREFIX_RE.search(prefix) or _is_bracketed_year_typo(prefix, inner):
        return True
    if not re.search(r"[,–-]", inner):
        return False
    # Ignore emphasis, protected tag boundaries and soft breaks in the label.
    # Do this after recognizing code, where underscores may be significant.
    before = MASK_TOKEN_RE.sub(" ", prefix).replace("*", "").replace("_", "")
    if re.search(r"\b(?:refs?|references?|sources?|citations?|cite|see|cf)\.?\s*$", before, re.I):
        return False
    if re.search(r"(?:[=≈≤≥∈⊂]|\\(?:in|subset(?:eq)?)|\b(?:range|interval)\s*:)\s*$", before, re.I):
        return True
    vector = re.search(r"\b(\d+)[- ]dimensional\s+vector\s*$", before, re.I)
    if vector and vector[1] == str(1 + inner.count(",")) and all(term.strip().isdigit() for term in inner.split(",")):
        return True
    if re.search(r"\b(?:in|of|by)\s+[A-Z][\w'-]+\s+(?:and|&)\s+[A-Z][\w'-]+\s*$", before):
        return False
    if not re.fullmatch(_INTERVAL_PAIR, inner):
        return False
    after = MASK_TOKEN_RE.sub(" ", suffix).replace("*", "").replace("_", "")
    return bool(_table_interval(before, headers) or CITATION_INTERVAL_PREFIX_RE.search(before)
                or _LABELED_INTERVAL_RE.search(before)
                or _INTERVAL_SUFFIX_RE.match(after) or re.match(rf"^\s*{_INTERVAL_UNIT}", after)
                or _is_point_estimate_ci(before, inner))


def _find_bracketed_year_typos(
    scanned: list[MdLine], ph_lines: set[int], legend_lines: set[int]
) -> list[tuple[int, str]]:
    hits: list[tuple[int, str]] = []
    link_refs = collect_link_ref_labels(scanned)
    for block in _readable_blocks(scanned, ph_lines, legend_lines):
        masked = "\n".join(mask_spans(ln.prose_text, defined_link_refs=link_refs)[0] for ln in block)
        for m in BRACKET_CITE_RE.finditer(masked):
            if _is_bracketed_year_typo(masked[: m.start()], m.group(1)):
                hits.append((block[0].lineno + masked.count("\n", 0, m.start()), m.group(1)))
    return hits


def _is_malformed_citation_group(inner: str) -> bool:
    """Reject mixed zero IDs and reversed or overlong ranges outside intervals."""
    if _is_non_citation_group(inner):
        return False
    return inner.strip() != "0" and not _expand_citation_group(inner)


def _classify_supp_bib(sscan: list[MdLine]) -> str:
    """Classify a Supplement's bibliography: 'shared', 'independent_numeric', 's_prefixed_shared', or 'unparsed_refs'."""
    if not any(ln.in_refs for ln in sscan):
        return "shared"
    if _extract_reference_ids([(sscan, False)]):
        return "independent_numeric"
    for ln in sscan:
        if ln.in_refs and not ln.is_opaque and not ln.heading_level:
            if _SUPP_S_REF_ENTRY_RE.match(ln.prose_text):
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
    headers = _interval_table_headers(scanned)
    for block in _readable_blocks(scanned, ph_lines, legend_lines):
        masked = "\n".join(mask_spans(ln.prose_text, defined_link_refs=link_refs)[0] for ln in block)
        for m in BRACKET_CITE_RE.finditer(masked):
            inner = m.group(1)
            if _is_non_citation_prefix(masked[:m.start()], inner, masked[m.end():], headers.get(block[0].lineno, ())):
                continue
            nums = _expand_citation_group(inner)
            if nums:
                found.extend(nums)
            elif _is_malformed_citation_group(inner):
                lineno = block[0].lineno + masked.count("\n", 0, m.start())
                malformed.append((lineno, " ".join(inner.split())))
                # Keep valid members visible even when a sibling is malformed.
                for part in inner.split(","):
                    found.extend(_expand_citation_group(part))
    return found, malformed


_REF_ENTRY_RE = re.compile(r"^(\s*(?:\[(\d+)\]|\*\*(\d+)\.\*\*|(\d+)\.)[ \t]+)(\S.*)$")
_REF_FOOTNOTE_RE = re.compile(r"^ {0,3}\[\^[^\]]+\]:")


def _reference_entry_starts(
    scanned: list[MdLine], external: bool, errors: list[str] | None = None,
) -> dict[int, re.Match[str]]:
    """One grammar for preflight, SI ownership and renumbering. Keys are line offsets.

    A heading takes precedence over a numbered preamble, even in --refs.
    Headerless external files end at the first footnote or post-entry rule.
    Literals and more deeply indented list items belong to their parent.
    """
    headerless = external and not any(ln.in_refs for ln in scanned)
    starts: dict[int, re.Match[str]] = {}
    base_indent = None
    tail = False
    for i, ln in enumerate(scanned):
        if not headerless and (not ln.in_refs or ln.heading_level):
            base_indent = None
            tail = False
            continue
        if ln.is_opaque or ln.heading_level:
            continue
        if (base_indent is not None and HR_RE.match(ln.prose_text)) or _REF_FOOTNOTE_RE.match(ln.prose_text):
            tail = True
        if tail:
            continue
        m = _REF_ENTRY_RE.match(ln.clean_text)
        if not m or not ln.prose_text.startswith(m[1].rstrip()):
            continue
        indent = len(ln.clean_text) - len(ln.clean_text.lstrip(" \t"))
        if base_indent is not None and indent > base_indent:
            continue
        base_indent = indent
        starts[i] = m

    # A wrapped publication year can look exactly like a list marker.
    # A bibliography with enough entries for that number may legitimately
    # contain it. Do not silently compress dates in shorter bibliographies,
    # including two consecutive years in different entries.
    total = len(starts)
    for i, m in list(starts.items()):
        number = int(m[2] or m[3] or m[4])
        if 1500 <= number <= 2199 and number > total:
            if errors is not None:
                errors.append(
                    f"Ambiguous publication year or reference number {number} at line {scanned[i].lineno}. "
                    "Indent a continuation or clarify the reference numbering."
                )
            del starts[i]
    return starts


def _reference_locations(sources: list[tuple[str, list[MdLine], bool]]) -> dict[int, list[str]]:
    locations: dict[int, list[str]] = collections.defaultdict(list)
    for filename, scanned, is_ext_refs in sources:
        for i, m in _reference_entry_starts(scanned, is_ext_refs).items():
            locations[int(m[2] or m[3] or m[4])].append(f"{filename}:{scanned[i].lineno}")
    return locations


def _reference_mentions(
    scanned: list[MdLine], *, external: bool, explicit_only: bool = False,
) -> Iterator[tuple[int, str]]:
    """Find nested numeric references without treating entry tags as citations.

    Use the original Markdown context so display maths, literal examples,
    link keys and continuations retain their existing interpretation.
    """
    rows = [ln for ln in scanned if external or ln.in_refs]
    if not rows:
        return
    tags = {scanned[i].lineno for i, m in _reference_entry_starts(scanned, external).items() if m[2]}
    labels = collect_link_ref_labels(scanned)
    for block in _readable_blocks(rows, set(), set(), include_refs=True):
        parts = []
        for ln in block:
            body = ln.prose_text
            if ln.lineno in tags:
                body = re.sub(r"^\s*\[\d+\]", "", body)
            parts.append(mask_spans(body, defined_link_refs=labels)[0])
        masked = "\n".join(parts)
        for match in BRACKET_CITE_RE.finditer(masked):
            prefix = masked[:match.start()]
            if explicit_only and not re.search(r"\b(?:refs?|references?)\.?\s*$", prefix, re.I):
                continue
            if not _is_non_citation_prefix(prefix, match[1], masked[match.end():]):
                yield block[0].lineno + prefix.count("\n"), match[1]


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
    numbered = []
    for name, rows, ext in sources:
        ambiguities: list[str] = []
        if _reference_entry_starts(rows, ext, ambiguities):
            numbered.append(name)
            blockers.extend(f"{name}: {issue}" for issue in ambiguities)
    if len(numbered) > 1:
        blockers.append(f"Multiple numbered bibliography sources ({', '.join(numbered)}). Use one numbered source.")
    for name, rows, ext in sources:
        for line, inner in _reference_mentions(rows, external=ext, explicit_only=True):
            nums = _expand_citation_group(inner)
            if _is_malformed_citation_group(inner) or any(n not in locations for n in nums):
                blockers.append(f"{name}:{line}: Invalid or missing nested reference [{inner}] in bibliography.")
    supplied = []
    # An inline "See external REFERENCES.md" is not evidence that the file
    # actually supplied via --refs contains any references.
    requested = [source for source in sources if source[2]]
    for name, scanned, external in requested or sources:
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


def _strip_true_citations(
    line: str, defined_link_refs: set[str] | None = None, headers: tuple[str, ...] = ()
) -> str:
    """Project a soft-joined block, preserving numeric labels, formulas and code indices."""
    from ms_core import visible_link_text

    visible = visible_link_text(line, defined_link_refs)
    masked, saved = mask_spans(visible, mask_links=True, mask_urls=True, mask_code=True, mask_math=True)

    def _blank(m: re.Match[str]) -> str:
        measurement = _is_non_citation_prefix(masked[:m.start()], m[1], masked[m.end():], headers)
        if measurement or not _expand_citation_group(m[1]):
            # Disambiguate compact intervals before thousands grouping.
            if measurement and _THOUSANDS_INT_RE.fullmatch(m[1]):
                return m[0].replace(",", ", ")
            return m[0]
        return "\x00"

    # A citation, URL or tag must never become evidence when a quotation is
    # matched in isolation. Keep literal digits in code and math, but don't
    # interpret LaTeX's double braces as a binding to the numbers ledger.
    for i, span in enumerate(saved):
        if span.startswith(("$", "`", "\\")):
            saved[i] = TEMPLATE_TOKEN_RE.sub(
                lambda m: " " + m[0][2:-2] + " " if re.fullmatch(_VALUE, m[0][2:-2]) else "\x00", span
            )
        else:
            saved[i] = "\x00"
    return unmask_spans(BRACKET_CITE_RE.sub(_blank, masked), saved)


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
_DECIMAL = r"(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)"
_VALUE = rf"[+-]?{_DECIMAL}(?:[eE^][+-]?\d+)?%?"
_OPERAND = re.compile(rf"[+-]?(?P<token>{TEMPLATE_TOKEN_RE.pattern})(?:[eE^][+-]?\d+)?%?|(?<![\w.]){_VALUE}")
_POWER_OF_TEN = re.compile(
    rf"(?<![\w.])(?:({_DECIMAL}|{TEMPLATE_TOKEN_RE.pattern})\s*(?:[×xX]|\\times)\s*)?10\^([+-]?\d+)"
)
_SIGN_TARGET = r"(?=\.?\d|\{\{)"


def _rendered_operators(text: str) -> str:
    """Decode only explicit scientific symbols outside code and URL literals."""
    if "&" not in text:
        return text
    from html import unescape

    def symbol(match: re.Match[str]) -> str:
        value = unescape(match[0])
        return value if value in ("<", ">", "≤", "≥", "≠", "−", "±") else match[0]

    plain, saved = mask_spans(text, mask_links=False, mask_math=False)
    plain = re.sub(r"(?<!\\)&(?:lt|gt|LT|GT|le|ge|leq|geq|ne|minus|plusmn|#\d{1,7}|#[xX][\da-fA-F]{1,6});",
                   symbol, plain)
    return unmask_spans(plain, saved)


def numeric_view(text: str) -> str:
    """Canonical typography for an already delimited block or a quoted fragment."""
    text = _rendered_operators(text)
    # Keep keys, format suffixes and internal underscores intact during markup removal.
    s = re.sub(TEMPLATE_TOKEN_RE.pattern + r"|(?<!\w)_{1,3}(?=\S)|(?<=\S)_{1,3}(?![\w{])",
               lambda m: m[0] if m[0].startswith("{") else "", text)
    s = re.sub(r"(?<![\\\w])\*{1,3}(?=\S)|(?<=[^\s\\])\*{1,3}(?!\w)", "", s)
    s = re.sub(r"\\(?:leq?|geq?|neq?)(?![a-zA-Z])", lambda m: {"l": "<=", "g": ">=", "n": "!="}[m[0][1]], s)
    s = s.replace("≤", "<=").replace("≥", ">=").replace("≠", "!=").replace(r"\%", "%")
    s = re.sub(r"\\mu\b\s*(?=\\(?:mathrm|text)\{|[gLlMm])", "µ", s)
    s = re.sub(r"\\(?:mathrm|text)\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\[,;:!]", " ", s)
    # Protect a leading formula sign before removing delimiters. A bare
    # Markdown '- 3' is a bullet. Bind the rest *across* inline delimiters.
    s = re.sub(r"(?<=\$)([+-])\s+" + _SIGN_TARGET, r"\1", s)
    s = re.sub(r"(?<!\\)[$]{1,2}", "", s)
    s = re.sub(r"\bpH(?=[+-]?\d)", "pH ", s)
    s = re.sub(r"(?<=[\d%}])\s*([−+-])\s*" + _SIGN_TARGET, r"\1", s)
    s = re.sub(r"−\s*" + _SIGN_TARGET, "-", s).replace("−", "-")
    s = re.sub(r"([<>=:(,\[{$|])\s*([+-])\s+" + _SIGN_TARGET, r"\1 \2", s)
    s = re.sub(r"(?<=[^\d%\s])\s+-\s+" + _SIGN_TARGET, " -", s)
    s = re.sub(r"[₋₊]?[₀₁₂₃₄₅₆₇₈₉]+",
               lambda m: "_{" + m[0].translate(SUBSCRIPT_MAP) + "}", s)
    s = re.sub(r"([⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)",
               lambda m: "^" + m[1].translate(SUPERSCRIPT_MAP), s)
    s = re.sub(r"\^\s*(?:\{\s*([+-]?)\s*(\d+)\s*\}|([+-]?)\s*(\d+))",
               lambda m: "^" + "".join(m.groups("")), s)
    s = re.sub(r"(?<=[\d}])\s+(?=\^[+-]?\d)", "", s)
    s = _POWER_OF_TEN.sub(lambda m: (m[1] or "1") + "e" + m[2], s)
    s = re.sub(r"(?<=\d)[Ee]([+-])\s+(?=\d)", r"e\1", s)
    s = re.sub(r"(?<=[\d}])\s*%", "%", s)
    return " ".join(s.split())


def _canonical_value(raw: str) -> str:
    if "{{" in raw:
        return raw
    raw = raw.replace(",", "").replace("E", "e").replace("e+", "e").lstrip("+")
    return re.sub(r"^(-?)\.", r"\g<1>0.", raw)


def numeric_occurrences(block: str) -> Iterator[tuple[str, int, int]]:
    """Canonical literals and half-open offsets in the exact projected block."""
    for match in _OPERAND.finditer(block):
        if not match["token"]:
            yield _canonical_value(match[0]), match.start(), match.end()


def _number_source_blocks(lines: list[MdLine]) -> Iterator[tuple[str, str, tuple[str, ...]]]:
    """Respect hard breaks, list items and table rows. Reassemble display math."""
    heading, parts, headers = "", [], ()
    ancestry = []
    by_row = _interval_table_headers(lines)
    for block in _prose_blocks(lines):
        if parts and not block[0].starts_in_math:
            yield heading, " ".join(parts), headers
            parts.clear()
        if not parts:
            headers = by_row.get(block[0].lineno, ())
        if block[0].heading_level:
            level = block[0].heading_level
            while ancestry and ancestry[-1][0] >= level:
                ancestry.pop()
            ancestry.append((level, numeric_view(block[0].heading_text).casefold()))
            heading = " / ".join(name for _, name in ancestry)
        parts.extend(ln.numeric_text.strip() for ln in block)
    if parts:
        yield heading, " ".join(parts), headers


def _numeric_context_blocks(
    text: str, shelved_content_only: bool = False, normalize: bool = True
) -> Iterator[tuple[str, str, tuple[str, ...]]]:
    scanned, _, _ = scan_markdown(text)
    _, ph_lines, legend_lines = extract_figure_placeholders(scanned, "")
    link_refs = collect_link_ref_labels(scanned)
    lines = []
    in_meta = shelved_content_only and any(
        re.match(r"^##\s+\[[A-Z]+-\d+\]", ln.clean_text) for ln in scanned if not ln.is_opaque
    )
    for ln in scanned:
        if (ln.in_fence or ln.in_refs or ln.in_frontmatter or ln.in_comment or ln.in_definition
                or (ln.lineno in ph_lines and ln.lineno not in legend_lines)
                or _PANDOC_DIV_RE.match(ln.clean_text.strip())):
            continue
        if shelved_content_only:
            if re.match(r"^##\s+\[[A-Z]+-\d+\]", ln.clean_text):
                in_meta = True
            if re.match(r"^###\s+Verbatim Shelved Content\b", ln.clean_text, re.I):
                in_meta = False
                continue
            if in_meta:
                continue
        lines.append(ln)

    for heading, line, headers in _number_source_blocks(lines):
        if not re.search(r"[\d⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉]|\{\{", line):
            continue
        cleaned = _strip_true_citations(line, link_refs, headers).lstrip()
        if cleaned.startswith("#"):
            cleaned = _HEADING_ANCHOR_STRIP_RE.sub("\x00", cleaned)
        else:
            cleaned = re.sub(r"^[-+*]\s+", "", cleaned)
            if _STANDALONE_BOLD_ANCHOR_RE.match(cleaned):
                continue
            cleaned = CAPTION_START_RE.sub("\x00", cleaned)
            cleaned = _BOLD_NOTE_CAPTION_STRIP_RE.sub("\x00", cleaned)
        cleaned = _SUPP_NOTE_SUBSEC_RE.sub("\x00", cleaned)
        for pat, _ in CITE_DISPLAY_PATTERNS:
            cleaned = re.sub(pat, "\x00", cleaned, flags=re.IGNORECASE)
        if normalize:
            cleaned = re.sub(r"([%°×])-(\d)", r"\1–\2", numeric_view(cleaned))
        yield heading, cleaned, headers


def _scoped_numeric_blocks(
    text: str, shelved_content_only: bool = False, normalize: bool = True
) -> Iterator[tuple[str, str]]:
    for heading, block, _ in _numeric_context_blocks(text, shelved_content_only, normalize):
        yield heading, block


def numeric_blocks(
    text: str, *, shelved_content_only: bool = False, normalize: bool = True
) -> Iterator[str]:
    """One projection for inventories, scoped comparison warnings and evidence quotes."""
    for _, block in _scoped_numeric_blocks(text, shelved_content_only, normalize):
        yield block


def _extract_numeric_tokens(text: str, *, shelved_content_only: bool = False, order: list[str] | None = None) -> collections.Counter[str]:
    tokens: collections.Counter[str] = collections.Counter()
    for block in numeric_blocks(text, shelved_content_only=shelved_content_only):
        for tok, _, _ in numeric_occurrences(block):
            tokens[tok] += 1
            if order is not None:
                order.append(tok)
    return tokens


_RELATION = r"(?:<=|>=|!=|[<>=≈~±→←↑↓])"
_CONTEXT = re.compile(
    rf"(?<![\w.])(?P<label>[\w.-]+)\s*(?P<op>{_RELATION}|[:|]|"
    r"\b(?:got|scored|reached|achieved|received|yielded|won|had|was|were|is|of)\b)\s*$", re.I)
_ESTIMATE = re.compile(r"\b(mean|median)\b((?:[^\W\d]|[ ()±-]){0,42}?)(?:[:=]\s*)?$", re.I)
_PERCENT_LABEL = re.compile(
    r"(?:^|[,;:.|]|\b(?:and|or|but)\b)\s*([^\W\d][\w-]{0,35})(?:\s+|\s*\(\s*)$", re.I
)
# Case matters for SI prefixes. A slash or inverse power belongs to the unit.
_UNIT_BASE = r"(?:[fpnuµμmcdkMGT]?(?:mol|Hz|Pa|IU|Da|[gLsJMWVm])|[dcmnµμu]?l|mcg|kcal|cal|°[CF]|min|hr|h|day|wk|d|y)"
_UNIT_PART = rf"{_UNIT_BASE}(?:\^[+-]?\d+)?(?!\w)"
_UNIT = re.compile(rf"\s*(?:[-‐‑]\s*)?((?:per\s+|/\s*)?{_UNIT_PART}(?:(?:\s*[/·]\s*|\s+per\s+){_UNIT_PART}|\s+{_UNIT_BASE}\^-\d+(?!\w))*)")


def _block_cues(block: str):
    """Emit canonical operand tuples and their source spans, including atomic placeholders."""
    previous = None
    for match in _OPERAND.finditer(block):
        a, b = match.span()
        value = _canonical_value(match[0])
        if previous is not None:
            left, start, end = previous
            separator = block[end:a].strip()
            # Preserve endpoint order and distinguish a ratio from a range.
            # Only compare the same two operands in an explicit pair.
            if (separator == "," and block[max(0, start-2):start].rstrip().endswith("[")
                    and block[b:b+2].lstrip().startswith("]")):
                yield ("interval", *sorted((left, value)), f"{left}, {value}"), start, b
            elif separator in (":", "/", "⁄", "-", "–", "+", "*", "×", "÷", "of", "out of"):
                mark = {"-": "–", "⁄": "/", "*": "×", "out of": "of"}.get(separator, separator)
                yield ("pair", *sorted((left, value)), left + mark + value), start, b
        previous = value, a, b
        if match["token"]:
            modifier = value.replace(match["token"], "") or "plain"
            yield ("template", match["token"], modifier), a, b
        # Left-hand operands (3 < x), script type and trailing assignments
        # are independent of prefix comparisons and occurrence frequencies.
        suffix = block[b:b+96]
        bound = re.match(r"\s*(<=|>=|!=|[<>≈=])", suffix)
        yield ("right relation", value, bound[1] if bound else "none"), a, b + (bound.end() if bound else 0)
        script = re.search(r"(\^|_)\{?$", block[max(0, a-2):a])
        yield ("script", value, script[1] if script else "plain"), a, b
        tail = re.match(r"\s+(?:for|in|among|under|with)\s+([^\W\d][\w -]*)", suffix, re.I)
        if tail:
            cohort = re.split(r"\b(?:and|or|but|versus|vs)\b", tail[1], maxsplit=1, flags=re.I)[0].rstrip()
            if cohort:
                yield ("assignment", cohort.casefold(), value), a, b+tail.start(1)+len(cohort)
        # A missing unit must also be compared when the same value survives.
        unit = _UNIT.match(block, b)
        symbol = "none"
        if unit:
            symbol = re.sub(r"(?:^|\s+)per\s+", "/", unit[1]).replace("μ", "µ")
            symbol = re.sub(r"\s*([/·])\s*", r"\1", symbol)
            symbol = re.sub(r"(?<![A-Za-z])([dcmnuµ]?)l\b", r"\1L", symbol)
        yield ("unit", value, symbol), a, unit.end() if unit else b

        prefix = block[max(0, a-96):a]
        cue = _CONTEXT.search(prefix)
        if cue:
            start = a - len(cue[0])
            label, op = cue["label"].casefold(), cue["op"]
            if label not in ("it", "there", "they", "that", "this", "value", "rate"):
                yield ("assignment", label, value), start, b
        elif value.endswith("%"):
            # A bare percent is an assignment only in a compact labelled
            # clause. A change still requires a second, crossed assignment.
            compact = _PERCENT_LABEL.search(prefix)
            if compact:
                yield ("assignment", compact[1].casefold(), value), a-len(prefix)+compact.start(1), b
        # Match the word immediately before a bound even when the revised
        # sentence has no operator ("aged ≥65" vs "aged 65", "were <5" vs
        # "were 5"). This is independent of the subject of an assignment.
        if cue and re.fullmatch(_RELATION, op):
            yield ("relation", label, value, op), start, b
        else:
            bare = re.search(rf"({_RELATION})\s*$", prefix)
            word = re.search(r"(?<![\w.])([\w.-]+)\s+$", prefix)
            if bare:
                yield ("relation", "bound", value, bare[1]), a - len(bare[0]), b
            elif word:
                yield ("relation", word[1].casefold(), value, "unqualified"), a - len(word[0]), b
            elif not prefix or prefix.rstrip().endswith(("|", "(", "[")):
                yield ("relation", "bound", value, "unqualified"), a, b
        statistic = _ESTIMATE.search(prefix)
        if statistic:
            yield ("statistic", statistic[2].strip().casefold(), value,
                   statistic[1].casefold()), a - len(statistic[0]), b


def _context_rows(text):
    """Keep offsets in the normalized source, never in the isolated quotation."""
    rows = collections.defaultdict(list)
    for doc, body in enumerate([text] if isinstance(text, str) else text):
        for i, (heading, block, headers) in enumerate(_numeric_context_blocks(body)):
            # An intact row can move. A unit, inequality or label exchanged
            # across fixed cells cannot cancel against its opposite edit.
            table = ()
            if headers:
                stub = _split_gfm_cells(block)
                table = (stub[0].strip() if stub else "", tuple(numeric_view(h) for h in headers))
            for cue, start, end in _block_cues(block):
                # "A (P ...), B (P ...)" must survive reordering but not reversal.
                left = re.split(r"[,.;|]|\b(?:and|but|or)\b", block[max(0, start-80):start], flags=re.I)[-1]
                right = re.split(r"[,.;|]|\b(?:and|but|or)\b", block[end:end+80], flags=re.I)[0]
                tail = re.match(r"\s*(?:for|in|among|under|with)\s+([\w -]+)", right, re.I)
                cell = ()
                if table:
                    column = len(_split_gfm_cells(block[:start] + "X")) - 1
                    cell = (table[0], column)
                    if cue[0] == "unit" and 0 <= column < len(headers):
                        rows[("table header", str(column+1), cue[1])].append(
                            (table[1][column], (heading, cell), dict(doc=doc, block=i, start=start, end=end)))
                scope = (heading, cell, tuple(re.findall(r"\w+", left.casefold())[-4:]),
                         tail[1].strip().casefold() if tail else "")
                source = dict(doc=doc, block=i, start=start, end=end)
                rows[cue[:-1]].append((cue[-1], scope, source))
    return rows


def number_contexts(text):
    """Aggregate cue counts only after extracting them in their own documents."""
    out = collections.defaultdict(collections.Counter)
    for key, rows in _context_rows(text).items():
        out[key].update(value for value, _, _ in rows)
    return out


def _changed_cues(left, right):
    """Cancel unchanged operands locally first. Pair residuals before pooling wider.

    This catches opposite edits with the same digits across arms or files.
    An intact observation moved elsewhere has no conflicting local counterpart.
    """
    for scope in (lambda s, loc: (loc["doc"], s), lambda s, loc: loc["doc"], lambda s, loc: None):
        bins = collections.defaultdict(lambda: ([], []))
        for side, rows in enumerate((left, right)):
            for row in rows:
                bins[scope(row[1], row[2])][side].append(row)
        left, right = [], []
        for old, new in bins.values():
            if not old or not new:
                left.extend(old)
                right.extend(new)
                continue
            keep = collections.Counter(r[0] for r in old) & collections.Counter(r[0] for r in new)
            extra = []
            for side in (old, new):
                skip = keep.copy()
                unmatched = []
                for item in side:
                    if skip[item[0]]:
                        skip[item[0]] -= 1
                    else:
                        unmatched.append(item)
                extra.append(unmatched)
            old, new = extra
            yield from zip(old, new)
            left.extend(old[len(new):])
            right.extend(new[len(old):])


def meaning_change_records(before, after):
    """Aligned documents in, warnings and exact revised operand locations out."""
    left, right = _context_rows(before), _context_rows(after)
    changes, moved = {}, []

    def record(message, pairs):
        out = {}
        for i, side in enumerate(("before", "after")):
            out[side] = [[*key, pair[i][0]] for key, pair in pairs]
            out[side+"_sources"] = [pair[i][2] for key, pair in pairs]
        changes[message] = out

    for key in sorted(left.keys() & right.keys()):
        pairs = list(_changed_cues(left[key], right[key]))
        if not pairs:
            continue
        if key[0] == "assignment":
            moved.extend((key, pair) for pair in pairs)
            continue
        transitions = ", ".join(f"{old[0]} to {new[0]}" for old, new in pairs)
        record(" ".join(key) + " changed from " + transitions, [(key, p) for p in pairs])
    # Compare complete label mappings. Looking only for reciprocal swaps misses
    # cycles of three or more arms. Ignore simple additions or deleted prose.
    if moved:
        old = {a[0] for _, (a, b) in moved}
        new = {b[0] for _, (a, b) in moved}
        involved = [(key, pair) for key, pair in moved if pair[0][0] in new or pair[1][0] in old]
        if len(involved) > 1:
            labels = ", ".join(dict.fromkeys(key[1] for key, _ in involved))
            record("possible value swap for " + labels, involved)
    return dict(sorted(changes.items()))


def meaning_changes(before, after):
    """Detect relation, statistic, template or unit changes and value reassignments."""
    return list(meaning_change_records(before, after))


_BIB_ENTRY_LINE_RE = re.compile(r"^\s*(?:\[\d+\]|\*\*\d+\.\*\*|\d+\.)\s+\S")


def _template_prose(ln: MdLine, link_refs: set[str]) -> str:
    """Drop hidden targets and formula fragments, retaining mixed-line prose."""
    from ms_core import visible_link_text

    visible = visible_link_text(ln.prose_text, link_refs)
    return mask_spans(visible, mask_links=False, mask_urls=True, mask_code=True, mask_math=True)[0]


def _extract_template_placeholders(text: str, *, order: list[str] | None = None) -> collections.Counter[str]:
    scanned, _, _ = scan_markdown(text)
    _, ph_lines, legend_lines = extract_figure_placeholders(scanned, "")
    link_refs = collect_link_ref_labels(scanned)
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
        masked = _template_prose(ln, link_refs)
        found = TEMPLATE_TOKEN_RE.findall(masked)
        counts.update(found)
        if order is not None:
            order.extend(found)
    return counts


def _has_malformed_template_tokens(scanned: list[MdLine]) -> bool:
    _, ph_lines, legend_lines = extract_figure_placeholders(scanned, "")
    link_refs = collect_link_ref_labels(scanned)
    for ln in scanned:
        if ln.is_opaque or ln.in_refs:
            continue
        if ln.lineno in ph_lines and ln.lineno not in legend_lines:
            continue
        masked = _template_prose(ln, link_refs)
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


def _binding_leaves(obj: Any, prefix: str = "") -> dict[str, Any]:
    """The preflight and audit readers must agree on each dotted path."""
    values = {}

    def visit(value, name):
        if isinstance(value, (dict, list)):
            for key, sub in (value.items() if isinstance(value, dict) else enumerate(value)):
                visit(sub, f"{name}.{key}" if name else str(key))
        elif name in values:
            raise ValueError(f"ambiguous flattened key {name!r}")
        else:
            values[name] = value

    visit(obj, prefix)
    return values


def _flatten_numbers_keys(obj: Any, prefix: str = "") -> tuple[set[str], set[str]]:
    values = _binding_leaves(obj, prefix)
    null_keys = {k for k, v in values.items() if v is None}
    return set(values) - null_keys, null_keys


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


def _is_end_abstract(ln: MdLine) -> bool:
    return bool(ln.in_comment and not ln.starts_in_comment
                and _END_ABSTRACT_RE.fullmatch(ln.text.strip()))


def _find_end_abstract_idx(lines: list[MdLine]) -> int | None:
    return next((k for k, ln in enumerate(lines) if _is_end_abstract(ln)), None)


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
    blockers: list[str] = []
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
        else:
            blockers.append(f"Supplement file not found: {sp}")
    refs_scan: list[MdLine] | None = None
    refs_unc_f = False
    refs_unc_m = False
    if refs_path:
        if refs_path.is_file():
            refs_scan, refs_unc_f, refs_unc_m = scan_markdown(read_text_utf8(refs_path))
        else:
            blockers.append(f"References file not found: {refs_path}")

    warnings: list[str] = []
    order_issues: list[dict[str, Any]] = []

    # 1. Code fences, unclosed display math, unclosed HTML comments & GFM tables
    blockers.extend(check_unclosed_blocks(draft_scan, unclosed_draft, unclosed_draft_math, draft_path.name))
    draft_tables, draft_table_issues = _gfm_tables(draft_scan)
    blockers.extend(f"{draft_path.name}: {iss}" for iss in draft_table_issues)
    supp_tables: dict[Path, set[int]] = {}
    for sp, sname, _, sscan, sunc, sunc_m in supp_items:
        blockers.extend(check_unclosed_blocks(sscan, sunc, sunc_m, sname))
        supp_tables[sp], issues = _gfm_tables(sscan)
        blockers.extend(f"{sname}: {iss}" for iss in issues)
    if refs_path and refs_scan is not None:
        blockers.extend(check_unclosed_blocks(refs_scan, refs_unc_f, refs_unc_m, refs_path.name))

    # 2. Figure placeholders
    draft_phs, draft_ph_lines, draft_leg_lines = extract_figure_placeholders(draft_scan, draft_path.name)
    supp_phs: list[dict[str, Any]] = []
    supp_placeholders: dict[Path, list[dict[str, Any]]] = {}
    supp_ph_map: dict[Path, tuple[set[int], set[int]]] = {}
    for sp, sname, _, sscan, _, _ in supp_items:
        sphs, sph_lines, sleg_lines = extract_figure_placeholders(sscan, sname)
        supp_phs.extend(sphs)
        supp_placeholders[sp] = sphs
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
            scalar_keys, null_keys = _flatten_numbers_keys(raw_nums)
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
    anchor_placeholders = []
    placeholder_sources = [(draft_scan, draft_phs)] + [
        (sc, supp_placeholders[sp]) for sp, _, _, sc, _, _ in supp_items
    ]
    for scan, placeholders in placeholder_sources:
        if not placeholders:
            continue
        xref_sink.extend(_placeholder_title_issues(scan, placeholders))
        contents = _contents_lines(scan)
        anchor_placeholders.extend(
            ph for ph in placeholders
            if ph["start_line"] not in contents and not scan[ph["start_line"] - 1].in_refs
        )
    anchor_locations: dict[tuple[str, str, str], list[str]] = {}
    defined, ph_panels = _collect_defined_anchors(
        [draft_scan] + [sc for _, _, _, sc, _, _ in supp_items], anchor_placeholders,
        locations=anchor_locations, filenames=[draft_path.name] + [item[1] for item in supp_items],
        placeholder_lines=[ph for _, _, ph, _ in manuscript_sources],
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
            hint = " Check numbering and source identity manually." if bucket in {"supp_note", "supp_table"} else ""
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
                "Check numbering and source identity manually."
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
                    f"Check numbering and source identity manually."
                )
        elif si_cited and not si_defined and not empty_si:
            warnings.append(
                f"{sn}: Numbered citations found in {sn} prose but no References entries were parsed under its References heading."
            )

    # 7. Section word counts, figure legends & active hard caps
    draft_leg_list_lines = _legend_list_section_lines(draft_scan)
    main_legends, ed_legends, legend_body_lines = _extract_legends(
        draft_scan, draft_phs, draft_ph_lines, draft_leg_list_lines, draft_tables
    )
    source_names = collections.Counter([draft_path.name] + [item[1] for item in supp_items])
    for sp, sn, _, sscan, _, _ in supp_items:
        # Extended Data often travels as a separate file. Keep its file and
        # line provenance and do not fold arbitrary SI figures into main caps.
        _, extended, _ = _extract_legends(
            sscan, supp_placeholders[sp], supp_ph_map[sp][0], table_lines=supp_tables[sp]
        )
        name = str(sp) if source_names[sn] > 1 else sn
        ed_legends.extend(dict(leg, file=name) for leg in extended)
    prose_excluded_lines = draft_ph_lines | legend_body_lines

    sections = _split_sections(draft_scan)
    abstract_words = 0
    main_body_words = 0
    main_prose_chunks: list[str] = []
    spelling_chunks: list[str] = []
    results_sub_lens: list[int] = []
    main_ref_lines: list[MdLine] = []

    has_intro = any(s["role"] == "intro" for s in sections)
    has_abstract = any(s["role"] == "abstract" for s in sections)
    seen_post_body = False
    seen_results_or_discussion = False
    unsplit_abstract_info: tuple[int, int, str, int] | None = None

    for sec in sections:
        role = sec["role"]
        prose = _extract_prose_only(sec["lines"], prose_excluded_lines, draft_tables)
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
                pre_split_idx = _find_end_abstract_idx(sec["lines"])
                if pre_split_idx is not None:
                    pre_abs = _extract_prose_only(sec["lines"][:pre_split_idx], prose_excluded_lines, draft_tables)
                    pre_intro = _extract_prose_only(sec["lines"][pre_split_idx + 1 :], prose_excluded_lines, draft_tables)
                    abs_paras = [
                        p.strip() for p in re.split(r"\n\s*\n", pre_abs)
                        if p.strip() and not _is_preamble_meta(p.strip())
                    ]
                    if abs_paras:
                        abstract_words += _count_words("\n\n".join(abs_paras), draft_link_refs)
                    if pre_intro.strip():
                        main_body_words += _count_words(pre_intro, draft_link_refs)
                        main_prose_chunks.append(pre_intro)
                else:
                    paras = [
                        p.strip() for p in re.split(r"\n\s*\n", prose)
                        if p.strip() and not _is_preamble_meta(p.strip())
                    ]
                    if len(paras) >= 2 and not has_intro:
                        abstract_words += _count_words(paras[0], draft_link_refs)
                        rest = "\n\n".join(paras[1:])
                        main_body_words += _count_words(rest, draft_link_refs)
                        main_prose_chunks.append(rest)
                    elif len(paras) >= 1:
                        abstract_words += _count_words("\n\n".join(paras), draft_link_refs)
        elif role == "abstract":
            main_ref_lines.extend(sec["lines"])
            aw = _count_words(prose, draft_link_refs)
            abstract_words += aw
            if not has_intro and aw > 250:
                abs_paras = [p for p in re.split(r"\n\s*\n", prose) if p.strip()]
                if len(abs_paras) >= 3:
                    abs_hdr = f"{'#' * sec.get('level', 2)} {sec['heading']}".strip()
                    unsplit_abstract_info = (len(abs_paras), aw, abs_hdr, int(sec.get("heading_line", 1)))
        elif role in {"intro", "results", "discussion"}:
            main_ref_lines.extend(sec["lines"])
            main_body_words += _count_words(prose, draft_link_refs)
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
                main_body_words += _count_words(prose, draft_link_refs)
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
                source = f"{leg['file']}: " if "file" in leg else ""
                blockers.append(f"{source}Extended Data Legend '{leg['label']}' ({leg['words']}w, line {leg['line']}) exceeds hard cap ({max_ed_legend_words}w).")

    # 8. UK/US spelling consistency (blocking when explicitly locked uk/us; warning in auto mode)
    for _, fscan, fph, fleg in manuscript_sources:
        link_refs = collect_link_ref_labels(fscan)
        for block in _readable_blocks(fscan, fph, fleg):
            spelling_chunks.append(" ".join(
                _visible_text(ln.prose_text, link_refs, prose_only=True).strip() for ln in block
            ))

    ref_lines = {ln.lineno for ln in draft_scan if ln.in_refs}
    body_prose = "\n\n".join(main_prose_chunks) if main_prose_chunks else _extract_prose_only(draft_scan, prose_excluded_lines | ref_lines, draft_tables)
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
        f"{leg.get('file', draft_path.name)}:{leg['line']}" for leg in main_legends + ed_legends if leg.get("source") == "heading"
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
        if s["heading"] != "__PREAMBLE__" and s.get("level") == 1 and s["role"] in std_roles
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
        # Markdown escapes and entities precede URL interpretation. Keep
        # percent-encoded '#' and '?' in the filename and ignore remote URLs.
        target = re.sub(r"\\([!-/:-@\[-\x60{-~])", r"\1", raw_src.strip().strip("<>"))
        src = unquote(html.unescape(target).split("#", 1)[0].split("?", 1)[0])
        if (not src or "{{" in src or src.startswith(("//", "\\\\"))
                or re.match(r"^[A-Za-z][A-Za-z0-9+.-]+:", src)):
            return
        try:
            exists = (base_dir / src).is_file()
        except (OSError, ValueError):
            exists = False
        if not exists:
            missing_img_locs.append(f"{fname}:{lineno} ({src})")

    for fname, fdir, fscan, fph, fleg_list, is_ext_refs_only in scan_targets:
        f_lrefs = collect_link_ref_labels(fscan)
        if check_local_images and not is_ext_refs_only:
            for lineno, _, target in _manuscript_images(fscan, fph):
                _check_local_img(fdir, target, fname, lineno)
        for idx_ln, ln in enumerate(fscan):
            if ln.is_opaque or ln.in_definition:
                continue
            s_ln = ln.clean_text.strip()
            if ln.heading_level > 0 and _ATX_CLOSING_HASH_RE.match(s_ln):
                atx_close_locs.append(f"{fname}:{ln.lineno}")
            if is_ext_refs_only or ln.in_refs or ln.lineno in fph:
                continue
            if _PANDOC_FIG_DIV_RE.match(ln.prose_text.strip()):
                pandoc_fig_locs.append(f"{fname}:{ln.lineno}")
                m_src = _PANDOC_SRC_ATTR_RE.search(s_ln)
                if m_src:
                    _check_local_img(fdir, m_src.group(1), fname, ln.lineno)
                continue
            if _PANDOC_DIV_RE.match(s_ln):
                continue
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
            masked_ln, _ = mask_spans(ln.prose_text, defined_link_refs=f_lrefs)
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


def _format_content_errors(path: Path, before: str, after: str) -> Iterator[str]:
    """Two independent checks. The source comparison never drops citation spans."""
    from ms_fidelity import content_change
    if before == after:
        return
    old, new = (scan_markdown(text)[0] for text in (before, after))
    reason = content_change(old, new, _gfm_tables(old)[0], _gfm_tables(new)[0])
    if reason:
        yield f"{path}: {reason}"

    def targets(lines):
        _, hidden, legends = extract_figure_placeholders(lines, "")
        return _extract_numbered_citations(lines, hidden, legends)[0]

    if targets(old) != targets(new):
        yield f"{path}: ordered citation targets or multiplicity changed during formatting."

    def author_markers(text):
        return [" ".join(marker.split()) for marker in AUTHOR_PLACEHOLDER_RE.findall(text)]

    if author_markers(before) != author_markers(after):
        yield f"{path}: author-only fields changed during formatting. Require author confirmation separately."


def _format_sequence(text: str) -> list[str]:
    """Protect interleaved template, citation, math and prose digits, even outside the prose scan."""
    parts = re.findall(TEMPLATE_TOKEN_RE.pattern + r"|\d+|[⁰¹²³⁴⁵⁶⁷⁸⁹]+", text)
    return [part.translate(SUPERSCRIPT_MAP) for part in parts]


def _format_bindings(path: Path, tokens: set[str]) -> dict[str, tuple]:
    """Resolve placeholders just as preflight does, including indexed lists and format suffixes."""
    from decimal import Decimal
    raw = read_text_utf8(path)
    _load_numbers_json(raw)  # Apply the same finite-number and duplicate-key validation.
    # Keep differences smaller than a binary float ulp visible.
    values = {k: (type(v), v.as_tuple() if isinstance(v, Decimal) else v)
              for k, v in _binding_leaves(json.loads(raw, parse_float=Decimal)).items()}
    out = {}
    for token in tokens:
        key = token[2:-2]
        if key not in values and ":" in key:
            key = key.rsplit(":", 1)[0]
        if key not in values or values[key][1] is None:
            raise ValueError(f"no scalar value for {token}")
        out[token] = (key, *values[key])
    return out


def _audit_live_paths(
    root: Path, entries: list[dict], after: Path | None, requested: list[Path | None],
) -> tuple[list[Path], dict[Path | None, Path | None]]:
    """Project a verified snapshot to live files without collapsing distinct entries."""
    from ms_core import _snapshot_key

    payloads = {_snapshot_key(root / e["backup_rel"]) for e in entries if e["existed"]}
    payloads.add(_snapshot_key(root / "manifest.json"))

    def checked(path):
        key = _snapshot_key(path)
        if path.is_relative_to(root) or key in payloads:
            raise ValueError(f"Live audit input overlaps the snapshot: {path}")
        return key

    live, aliases = {}, {None: None}
    for entry in entries:
        original = Path(entry["original_path"])
        projected = after / original.name if after is not None else original
        path = resolve_path(projected, "live audit input")
        key = checked(path)
        if key in live:
            raise ValueError(f"Multiple snapshot entries map to one live audit input: {path}")
        live[key] = path

    # In particular, --supp with another case spelling on a case-insensitive
    # volume must match its snapshot rather than create a second contribution.
    known = live.copy()
    for path in requested:
        if path is not None:
            aliases[path] = known.setdefault(checked(path), path)
    return list(live.values()), aliases


def _audit_shelf_content(text: str) -> str:
    """Apply the shelf's verbatim boundary to literals, templates and semantic cues alike."""
    lines = scan_markdown(text)[0]
    headers = {ln.lineno for ln in lines if not ln.is_opaque
               and re.match(r"^##\s+\[[A-Z]+-\d+\]", ln.clean_text)}
    if not headers:
        return text  # Legacy unstructured shelf.
    body, pending, active = [], False, False
    for ln in lines:
        if ln.lineno in headers:
            pending, active = True, False
        elif pending and not ln.is_opaque and re.fullmatch(r"###\s+Verbatim Shelved Content\s*", ln.clean_text, re.I):
            pending, active = False, True
            body.append("\n")
        elif active:
            body.append(ln.raw)
    return "".join(body)


def _audit_passages(text: str, tokens: set[str]) -> collections.Counter:
    """Identify verbatim evidence that can move without losing its numerical context."""
    out = collections.Counter()
    for block in numeric_blocks(text):
        for part in re.split(r"(?<=[.!?])\s+", block):
            passage = " ".join(part.replace("\x00", " ").split())
            # An isolated numeral or placeholder cannot authenticate a transfer.
            if not re.search(r"[^\W\d_]", TEMPLATE_TOKEN_RE.sub("", passage)):
                continue
            values = [token for token, _, _ in numeric_occurrences(part)]
            values.extend(TEMPLATE_TOKEN_RE.findall(part))
            out.update((token, passage) for token in values if token in tokens)
    return out


def _audit_cross_file_changes(files: list[tuple]) -> list[str]:
    """Report opposing inventory deltas that pooling the manuscript would hide.

    A retained copy cannot excuse a new change. Credit a moved sentence only
    when it disappeared at a donor and appeared at a recipient, respecting
    per-file and per-passage multiplicities. Ambiguity goes to the reviewer.
    """
    drops, gains = collections.Counter(), collections.Counter()
    for _, _, _, lost, added in files:
        drops.update(lost)
        gains.update(added)
    at_risk = set(drops) & set(gains)
    if not at_risk:
        return []

    removed, received = collections.defaultdict(list), collections.defaultdict(list)
    for path, before, after, lost, added in files:
        relevant = at_risk.intersection(lost.keys() | added.keys())
        if not relevant:
            continue
        old, new = _audit_passages(before, relevant), _audit_passages(after, relevant)
        for changes, residual, index in ((old-new, lost, removed), (new-old, added, received)):
            for key, n in changes.items():
                if residual[key[0]]:
                    index[key].append((residual, n))
    for key in sorted(removed.keys() & received.keys()):
        token = key[0]
        for lost, count in removed[key]:
            for i, (added, available) in enumerate(received[key]):
                transfer = min(count, available, lost[token], added[token])
                lost[token] -= transfer
                added[token] -= transfer
                count -= transfer
                received[key][i] = (added, available-transfer)
                if not count or not lost[token]:
                    break
    warnings = []
    for token in sorted(at_risk):
        donors = [str(path) for path, _, _, lost, _ in files if lost[token]]
        targets = [str(path) for path, _, _, _, added in files if added[token]]
        if donors and targets:
            warnings.append(f"unmatched cross-file change for {token!r}, decreased in {', '.join(donors)}, "
                            f"increased in {', '.join(targets)}")
    return warnings


def cmd_audit_diff(args: argparse.Namespace) -> int:
    try:
        bk_dir = resolve_path(args.before, "--before")
        try:
            # Shared with restore. Validate *all* payloads, including binary
            # companions, before using even one file as the baseline.
            manifest = load_snapshot_manifest(bk_dir)
        except (ValueError, OSError, RuntimeError) as exc:
            print(f"ERROR: Unreliable audit baseline. Do not restore from it. {exc}", file=sys.stderr)
            return 1
        after_dir = resolve_path(args.after, "--after") if args.after is not None else None
        numbers_path = resolve_path(args.numbers, "--numbers") if getattr(args, "numbers", None) is not None else None
        explicit_draft = resolve_path(args.draft, "--draft") if args.draft is not None else None
        supp_after = [resolve_path(p, "--supp") for p in (args.supp or [])]
        refs_after = resolve_path(args.refs, "--refs") if args.refs is not None else None
        shelved_path = resolve_path(args.shelved, "--shelved") if args.shelved is not None else None
        live_paths, aliases = _audit_live_paths(
            bk_dir, manifest["files"], after_dir,
            [explicit_draft, refs_after, *supp_after, numbers_path, shelved_path],
        )
        explicit_draft, refs_after = aliases[explicit_draft], aliases[refs_after]
        supp_after = [aliases[p] for p in supp_after]
        explicit_shelved = shelved_path = aliases[shelved_path]
        numbers_path = aliases[numbers_path]
        if (shelved_path is not None and shelved_path in (explicit_draft, refs_after, *supp_after, numbers_path)
                or numbers_path is not None and numbers_path in (explicit_draft, refs_after, *supp_after)):
            raise ValueError("The shelf and numbers JSON must be separate from manuscript sources and each other.")
    except (ValueError, OSError, RuntimeError) as exc:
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
    before_prose, after_prose, file_changes = [], [], []
    source_scope, prose_paths = [], []

    def add_source(path, before, after, old_numbers=None, new_numbers=None, old_tokens=None, new_tokens=None):
        # Keep documents aligned even for new or missing files. The semantic
        # comparison uses source position to distinguish repeated operands.
        prose_paths.append(str(path))
        before_prose.append(before)
        after_prose.append(after)
        left = _extract_numeric_tokens(before, order=old_numbers)
        right = _extract_numeric_tokens(after, order=new_numbers)
        old_tpl = _extract_template_placeholders(before, order=old_tokens)
        new_tpl = _extract_template_placeholders(after, order=new_tokens)
        before_nums.update(left)
        after_nums.update(right)
        before_tpl.update(old_tpl)
        after_tpl.update(new_tpl)
        lost = (left - right) + (old_tpl - new_tpl)
        added = (right - left) + (new_tpl - old_tpl)
        if lost or added:
            file_changes.append((path, before, after, lost, added))

    def add_shelf(path, before, after):
        # A shelf may account for removals but cannot contribute unrelated
        # tokens to the live manuscript. Include it in the cue comparison
        # so a change of inequality or unit during shelving still surfaces.
        prior = _audit_shelf_content(before)
        current = _audit_shelf_content(after)
        shelved_before_nums.update(_extract_numeric_tokens(prior))
        shelved_after_nums.update(_extract_numeric_tokens(current))
        shelved_before_tpl.update(_extract_template_placeholders(prior))
        shelved_after_tpl.update(_extract_template_placeholders(current))
        if prior != current:
            prose_paths.append(str(path))
            before_prose.append(prior)
            after_prose.append(current)
            if strict_format and _format_sequence(prior) != _format_sequence(current):
                format_errors.append(f"{path}: shelf digits or template order changed during formatting.")

    before_draft_bk: Path | None = None
    before_supp_bks: list[Path] = []
    before_refs_bk: Path | None = None
    before_numbers_bk: Path | None = None
    numbers_was_tracked = False
    bk_name_map: dict[str, str] = {}

    for entry, live in zip(manifest["files"], live_paths):
        orig = Path(entry["original_path"])
        tracked_live_paths.add(live)
        inferred = role = _classify_filename_role(orig)

        if live == numbers_path:
            role = "numbers"
        elif explicit_shelved is not None and live == explicit_shelved:
            role = "shelved"
        elif explicit_draft is not None and live == explicit_draft:
            role = "draft"
            explicit_draft_matched = True
        elif refs_after is not None and live == refs_after:
            role = "refs"
        elif live in explicit_supp_set:
            role = "supp"
        elif explicit_shelved is not None and role == "shelved":
            role = "companion"
        elif explicit_draft is not None and role == "supp" and live.parent != explicit_draft.parent:
            # Companion tool-repo docs (e.g. tool_repo/docs/appendix.md) must not be merged as manuscript Supplements
            role = "companion"
        elif explicit_draft is not None and role == "draft_candidate":
            snapshotted_other_draft = True
            role = "companion"

        if role == "companion" and inferred in {"draft_candidate", "supp"}:
            extra_warnings.append(
                f"Outside manuscript audit scope: {live}. If this file is a supplement, pass it with --supp."
            )
        bk_file = bk_dir / entry["backup_rel"] if entry["existed"] else None
        if bk_file is not None:
            bk_name_map[bk_file.name] = orig.name
        source_scope.append(dict(path=str(live), role=role, live=live.is_file(),
                                 baseline="present" if bk_file is not None else "absent"))
        if role != "companion" and live.exists() and not live.is_file():
            print(f"ERROR: Expected a regular audit input file: {live}", file=sys.stderr)
            return 1
        if (strict_format and bk_file is not None and not live.is_file()
                and role in {"draft", "draft_candidate", "refs", "supp"}):
            format_errors.append(f"{live}: formatting removed a snapshotted source.")
        if role == "numbers":
            numbers_was_tracked = True
            before_numbers_bk = bk_file
            continue

        if role in {"refs", "companion"}:
            if role == "refs":
                if strict_format:
                    old = read_text_utf8(bk_file) if bk_file is not None else ""
                    new = read_text_utf8(live) if live.is_file() else ""
                    format_errors.extend(_format_content_errors(live, old, new))
                    if _format_references(old, standalone=True) != _format_references(new, standalone=True):
                        format_errors.append(f"{orig.name}: reference content changed during formatting.")
                if refs_after is None and live.is_file():
                    refs_after = live
                if live == refs_after:
                    before_refs_bk = bk_file
            continue

        before_text = read_text_utf8(bk_file) if bk_file is not None else ""
        after_text = read_text_utf8(live) if live.is_file() else ""

        if strict_format:
            format_errors.extend(_format_content_errors(live, before_text, after_text))
        if role == "shelved":
            shelved_was_snapshotted = True
            if shelved_path is None:
                shelved_path = live
            add_shelf(live, before_text, after_text)
            continue
        if role == "supp":
            supp_was_tracked = True
            if live.is_file() and live not in seen_supp_after:
                seen_supp_after.add(live)
                supp_after.append(live)
            if bk_file is not None and bk_file not in before_supp_bks:
                before_supp_bks.append(bk_file)
            _append_supp_dash_warning(live, before_text, after_text, extra_warnings)
        elif role in {"draft", "draft_candidate"}:
            if draft_after is None and live.is_file():
                draft_after = live
            if live == draft_after:
                before_draft_bk = bk_file
                source_scope[-1]["role"] = "draft"

        old_numbers, new_numbers, old_tokens, new_tokens = [], [], [], []
        add_source(live, before_text, after_text, old_numbers, new_numbers, old_tokens, new_tokens)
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
            add_source(explicit_draft, dtext, dtext)
            extra_warnings.append(
                f"'{explicit_draft.name}' pre-dates snapshot and was not snapshotted; using it as its own untouched baseline. "
                "Historical content cannot be verified."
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
            if _file_modified_since_snapshot(sp, manifest.get("created_at", "")):
                add_source(sp, "", stext)
                extra_warnings.append(
                    f"'{sp.name}' was modified or created after snapshot without being included in 'snapshot --files'; "
                    "include it in pre-edit snapshots for rollback and exact numeric/archival-Supplement deltas."
                )
            else:
                add_source(sp, stext, stext)
                if sp not in before_supp_bks:
                    before_supp_bks.append(sp)
                extra_warnings.append(
                    f"'{sp.name}' pre-dates snapshot and was not snapshotted; using it as its own untouched baseline. "
                    "Historical content cannot be verified."
                )

    if not shelved_was_snapshotted:
        if shelved_path is None and draft_after is not None:
            for cname in ("SHELVED_RESULTS.md", "CUT_FINDINGS.md"):
                if (draft_after.parent / cname).is_file():
                    try:
                        candidate = resolve_path(draft_after.parent / cname, "detected shelf")
                        if candidate in (draft_after, *supp_after, refs_after, numbers_path):
                            continue
                        _, checked = _audit_live_paths(
                            bk_dir, manifest["files"], after_dir,
                            [draft_after, *supp_after, refs_after, numbers_path, candidate],
                        )
                        if checked[candidate] != candidate:
                            raise ValueError(f"Detected shelf aliases a different audit input: {candidate}")
                    except (ValueError, OSError, RuntimeError) as exc:
                        print(f"ERROR: {exc}", file=sys.stderr)
                        return 1
                    shelved_path = candidate
                    break
        if shelved_path is not None and shelved_path.is_file():
            if _file_modified_since_snapshot(shelved_path, manifest.get("created_at", "")):
                stext = read_text_utf8(shelved_path)
                add_shelf(shelved_path, "", stext)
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

    for role, files in (("draft", [draft_after]), ("supp", supp_after), ("refs", [refs_after]),
                        ("shelved", [shelved_path]), ("numbers", [numbers_path])):
        for path in files:
            if path is not None and path not in tracked_live_paths:
                source_scope.append(dict(path=str(path), role=role, live=path.is_file(), baseline="untracked"))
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
    binding_status = "not applicable"
    if before_tpl or after_tpl:
        binding_status = "not checked"
        if strict_numeric:
            if added_tpl and not strict_format:
                format_errors.append(f"Strict numeric audit found new template placeholders: {dict(added_tpl)}.")
            if numbers_path is None or before_numbers_bk is None:
                extra_warnings.append("Untracked template bindings. Snapshot the numbers JSON and pass --numbers "
                                      "to compare bound values.")
            else:
                tokens = set(before_tpl) & (set(after_tpl) | set(moved_tpl_to_shelved))
                try:
                    prior = _format_bindings(before_numbers_bk, tokens)
                    current = _format_bindings(numbers_path, tokens)
                except (ValueError, OSError, ArithmeticError, RecursionError) as exc:
                    binding_status = "unverifiable"
                    format_errors.append(f"Cannot verify template bindings for {numbers_path.name}: {exc}")
                else:
                    changed_bindings = sorted(k for k in tokens if prior[k] != current[k])
                    binding_status = "unchanged" if tokens else "no shared keys"
                    if changed_bindings:
                        binding_status = "changed"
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
    records = meaning_change_records(before_prose, after_prose)
    semantic = list(records) + _audit_cross_file_changes(file_changes)
    for warning in semantic:
        destination = blockers if strict_numeric else preflight_res["HARD_INVARIANTS"]["warnings"]
        locations = records.get(warning, {}).get("after_sources", [])
        paths = sorted({prose_paths[loc["doc"]] for loc in locations})
        where = f" in {', '.join(paths)}" if paths else ""
        destination.append(f"Check numeric meaning{where} — {warning}.")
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
        "audit_scope": source_scope,
        "template_binding_comparison": binding_status,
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
            "meaning_records": records,
            "meaning_documents": prose_paths,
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
