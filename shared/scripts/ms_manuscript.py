#!/usr/bin/env python3
"""ms_manuscript.py — Read-only manuscript preflight/audit-diff and transactional sequential renumbering (citations, Supplementary Notes, Supplementary Tables)."""

from __future__ import annotations

import argparse
import collections
import datetime
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from ms_core import (
    CAPTION_SEP,
    CAPTION_START_RE,
    MdLine,
    PANEL_CONT_RE,
    REF_HEADING_RE,
    check_unclosed_blocks,
    collect_link_ref_labels,
    emit,
    expand_panel_letters,
    extract_figure_placeholders,
    load_snapshot_manifest,
    mask_spans,
    read_text_utf8,
    resolve_path,
    scan_markdown,
    unmask_spans,
    write_text_atomic,
)
from ms_reports import enforce_manuscript_write_lock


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

PROSE_LEAK_RE = re.compile(r"(\[AUTHOR ADVISORY[^\]]*\]|\[TODO[^\]]*\]|\[CITE\]|\[REF\]|\bTODO:|\bFIXME\b|\bTBD\b)")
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
_PTAIL_COMMA_END = r"(?=[,;)\]]|\.(?![A-Za-z]|\s+[a-z])|\s+(?:and\b|&)|$)"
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
    return (
        rf"({first_range}(?:(?:\s*,\s*{guarded_next})*(?:\s*,\s*and\s+|\s+and\s+|\s*&\s*){guarded_next})?"
        rf"|{first_nonrange}(?:(?:\s*,\s*{guarded_next})*(?:\s*,\s*and\s+|\s+and\s+|\s*&\s*){guarded_next}"
        rf"|(?:\s*,\s*{guarded_next})+{_LIST_COMMA_END})?)"
    )


_MAIN_FIG_ATOM = _fig_single("")
_SUPP_FIG_ATOM = _fig_single("[sS]?")
_REQ_S_FIG_ATOM = _fig_single("[sS]")
_MAIN_NUM_ATOM = _num_only_single("")
_SUPP_NUM_ATOM = _num_only_single("[sS]?")
_REQ_S_NUM_ATOM = _num_only_single("[sS]")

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
_ED_PFX = r"(?:Extended Data|(?-i:ED))"

# Order matters: more specific prefixes (Extended Data|ED / Supplementary|Supplemental|Supporting / S-prefix) precede generic Fig./Table
CITE_DISPLAY_PATTERNS: list[tuple[str, str]] = [
    (rf"\b{_ED_PFX} Fig(?:ure)?s\.?\s+{_plural_list(_fig_nonrange(''), _fig_range(''), _MAIN_FIG_ATOM)}", "ed_fig"),
    (rf"\b{_ED_PFX} Fig(?:ure)?\.?\s+({_MAIN_FIG_ATOM})", "ed_fig"),
    (rf"\b{_ED_PFX} Tables\s+{_plural_list(_num_nonrange(''), _num_range(''), _MAIN_NUM_ATOM)}", "ed_table"),
    (rf"\b{_ED_PFX} Table\s+({_MAIN_NUM_ATOM})", "ed_table"),
    (rf"\b{_SUPP_PFX} Fig(?:ure)?s\.?\s+{_plural_list(_fig_nonrange('[sS]?'), _fig_range('[sS]?'), _SUPP_FIG_ATOM)}", "supp_fig"),
    (rf"\b{_SUPP_PFX} Fig(?:ure)?\.?\s+({_SUPP_FIG_ATOM})", "supp_fig"),
    (rf"\bFig(?:ure)?s\.?\s+{_plural_list(_fig_nonrange('[sS]'), _fig_range('[sS]'), _SUPP_FIG_ATOM)}", "supp_fig"),
    (rf"\bFig(?:ure)?\.?\s+({_REQ_S_FIG_ATOM})", "supp_fig"),
    (r"\b(S\d+(?:\s*[–-]\s*S?\d+|(?:\s*,\s*S?\d+)*(?:\s*,\s*and\s+|\s+and\s+|\s*&\s*)S?\d+))\s+Figs\.?\b", "supp_fig"),
    (r"\bS(\d+)\s+Fig\b", "supp_fig"),
    (rf"\b{_SUPP_PFX} Tables\s+{_plural_list(_num_nonrange('[sS]?'), _num_range('[sS]?'), _SUPP_NUM_ATOM)}", "supp_table"),
    (rf"\b{_SUPP_PFX} Table\s+({_SUPP_NUM_ATOM})", "supp_table"),
    (rf"\bTables\s+{_plural_list(_num_nonrange('[sS]'), _num_range('[sS]'), _SUPP_NUM_ATOM)}", "supp_table"),
    (rf"\bTable\s+({_REQ_S_NUM_ATOM})", "supp_table"),
    (r"\b(S\d+(?:\s*[–-]\s*S?\d+|(?:\s*,\s*S?\d+)*(?:\s*,\s*and\s+|\s+and\s+|\s*&\s*)S?\d+))\s+Tables\b", "supp_table"),
    (r"\bS(\d+)\s+Table\b", "supp_table"),
    (rf"\b{_SUPP_PFX} Notes\s+{_plural_list(_num_nonrange('[sS]?'), _num_range('[sS]?'), _SUPP_NUM_ATOM)}", "supp_note"),
    (rf"\b{_SUPP_PFX} Note\s+({_SUPP_NUM_ATOM})", "supp_note"),
    (rf"\bNotes\s+{_plural_list(_num_nonrange('[sS]'), _num_range('[sS]'), _SUPP_NUM_ATOM)}", "supp_note"),
    (rf"\bNote\s+({_REQ_S_NUM_ATOM})", "supp_note"),
    (r"\b(S\d+(?:\s*[–-]\s*S?\d+|(?:\s*,\s*S?\d+)*(?:\s*,\s*and\s+|\s+and\s+|\s*&\s*)S?\d+))\s+Texts\b", "supp_note"),
    (r"\bS(\d+)\s+Text\b", "supp_note"),
    (rf"\bFig(?:ure)?s\.?\s+{_plural_list(_fig_nonrange(''), _fig_range(''), _MAIN_FIG_ATOM)}", "fig"),
    (rf"\bFig(?:ure)?\.?\s+({_MAIN_FIG_ATOM})", "fig"),
    (rf"\bTables\s+{_plural_list(_num_nonrange(''), _num_range(''), _MAIN_NUM_ATOM)}", "table"),
    (rf"\bTable\s+({_MAIN_NUM_ATOM})", "table"),
]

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

def _count_words(text: str) -> int:
    cleaned = re.sub(r"!\[[^\]]*\]\([^)]+\)", " ", text)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"\[\d+(?:\s*[–-]\s*\d+)?(?:\s*,\s*\d+(?:\s*[–-]\s*\d+)?)*\]", " ", cleaned)
    cleaned = re.sub(r"[*_`#>|]", " ", cleaned)
    return len(re.findall(r"[A-Za-z0-9]+(?:[.,'’–-][A-Za-z0-9]+)*", cleaned))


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
        fh = non_fm[first_nonempty_idx].clean_text[1:].strip()
        first_h1_role = _classify_section(fh)
        first_is_title_h1 = _looks_like_doc_title_h1(fh, first_h1_role)

    later_h1_roles: set[str] = set()
    later_h1_core = 0
    h1_rec_eff = 0
    h1_core_eff = 0
    h2_roles: list[str] = []
    for i, ln in enumerate(non_fm):
        if ln.heading_level == 1:
            r = _classify_section(ln.clean_text[1:].strip())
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
            h2_roles.append(_classify_section(ln.clean_text[2:].strip()))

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
            h1_role = _classify_section(ln.clean_text[1:].strip())
            if h1_role in hybrid_h1_roles:
                sections.append({"heading": cur_heading, "heading_line": cur_heading_line, "level": cur_level, "lines": cur_lines})
                cur_heading = ln.clean_text[1:].strip()
                cur_heading_line = ln.lineno
                cur_level = 1
                cur_lines = []
                in_hybrid_h1 = True
                hybrid_pre_body = (h1_role == "methods" and not seen_body_h2)
                hybrid_has_later_results = hybrid_pre_body and any(
                    non_fm[k].heading_level == 2 and _classify_section(non_fm[k].clean_text[2:].strip()) == "results"
                    for k in range(i + 1, len(non_fm))
                )
                continue
            in_hybrid_h1 = False
            hybrid_pre_body = False
        if split_level == 2 and in_hybrid_h1 and ln.heading_level == 2:
            h2_txt = ln.clean_text[2:].strip()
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
            cur_heading = ln.clean_text[split_level:].strip()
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
    if re.match(r"^(?:online\s+|star\s+|materials\s+and\s+|experimental\s+)?methods(?:\s*[:—–-].*)?$", h_clean):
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
        if ln.in_fence or ln.in_math or ln.in_frontmatter or ln.in_comment or ln.in_refs:
            continue
        if ln.heading_level > 0:
            htxt = re.sub(r"\s+#+$", "", ln.clean_text[ln.heading_level :].strip())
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
        if ln.in_fence or ln.in_math or ln.in_frontmatter or ln.in_comment or ln.lineno in excluded_lines:
            if not ln.in_comment:
                in_caption = False
            i += 1
            continue
        raw_txt = ln.clean_text
        s = raw_txt.strip()
        if not s:
            if in_caption and i + 1 < len(lines) and PANEL_CONT_RE.match(lines[i + 1].clean_text.strip()):
                i += 1
                continue
            in_caption = False
            out.append("")
            i += 1
            continue
        if s.startswith("#") or s.startswith("|") or s.startswith("![") or _PANDOC_DIV_RE.match(s) or re.fullmatch(r"[-*_]{3,}", s):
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
            if nxt.startswith(("#", "![", "<!--", "|")) or _PANDOC_DIV_RE.match(nxt) or re.fullmatch(r"[-*_]{3,}", nxt) or _is_cap_start(nxt, cln.lineno):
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
        if ln.in_fence or ln.in_frontmatter or ln.in_math or ln.in_comment or ln.in_refs or ln.lineno in ph_lines:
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
    lines = [ln for ln in scanned if not ln.in_fence and not ln.in_math and not ln.in_frontmatter and not ln.in_comment]
    i = 0
    while i < len(lines) - 1:
        ln, nxt = lines[i], lines[i + 1]
        if "|" in ln.clean_text and re.match(r"^\s*\|?[\s:-]+\|[\s|:-]*$", nxt.clean_text):
            header_cols = len(_split_gfm_cells(ln.clean_text))
            sep_cols = len(_split_gfm_cells(nxt.clean_text))
            if sep_cols != header_cols:
                issues.append(f"Line {nxt.lineno}: GFM table separator has {sep_cols} columns (expected {header_cols} from line {ln.lineno}).")
            j = i + 2
            while j < len(lines) and "|" in lines[j].clean_text and lines[j].clean_text.strip():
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

def _expand_num_list(spec: str) -> list[tuple[str, str]]:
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
                expanded_p = expand_panel_letters(f"{pa}-{pb}")
                if expanded_p:
                    results.extend((str(a), pl) for pl in expanded_p)
                else:
                    results.append((str(a), pa.lower()))
                    results.append((str(a), pb.lower()))
                last_num = str(a)
            elif a <= b and (b - a) <= 50:
                for n in range(a, b + 1):
                    pl = pa.lower() if (n == a and pa) else (pb.lower() if (n == b and pb) else "")
                    results.append((str(n), pl))
                last_num = str(b)
            else:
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
                results.extend((num, pl) for pl in expand_panel_letters(p_raw))
            else:
                results.append((num, ""))
            continue
        if last_num is not None and re.fullmatch(r"[a-zA-Z](?:\s*[–-]\s*[a-zA-Z])?", part):
            results.extend((last_num, pl) for pl in expand_panel_letters(part))
    return results


def _collect_defined_anchors(
    scanned_files: list[list[MdLine]], placeholders: list[dict[str, Any]]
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
                anchors[bucket].add(m.group(1))
                if ph.get("panels"):
                    ph_panels[(bucket, m.group(1))] = set(ph["panels"])
                break

    for scanned in scanned_files:
        leg_list_lines = _legend_list_section_lines(scanned)
        for ln in scanned:
            if ln.in_fence or ln.in_math or ln.in_refs or ln.in_frontmatter or ln.in_comment:
                continue
            s = ln.clean_text.strip()
            if ln.lineno in leg_list_lines and re.match(r"^[-*]\s+", s):
                s = re.sub(r"^[-*]\s+", "", s)
            for pat, bucket in DEF_ANCHOR_PATTERNS:
                for m in re.finditer(pat, s, re.IGNORECASE):
                    anchors[bucket].add(m.group(1))
    return anchors, ph_panels


def _collect_cited_anchors(
    scanned: list[MdLine], placeholder_lines: set[int], legend_lines: set[int]
) -> tuple[dict[str, set[str]], dict[tuple[str, str], set[str]], dict[str, list[int]]]:
    cited: dict[str, set[str]] = {k: set() for k in DISPLAY_LABELS}
    cited_panels: dict[tuple[str, str], set[str]] = collections.defaultdict(set)
    order: dict[str, list[int]] = {k: [] for k in DISPLAY_LABELS}
    link_refs = collect_link_ref_labels(scanned)
    leg_list_lines = _legend_list_section_lines(scanned)

    for ln in scanned:
        if ln.in_fence or ln.in_math or ln.in_refs or ln.in_frontmatter or ln.in_comment:
            continue
        if ln.lineno in placeholder_lines and ln.lineno not in legend_lines:
            continue
        s = ln.clean_text.strip()
        if s.startswith(("#", "![")) or _PANDOC_DIV_RE.match(s):
            continue
        if ln.lineno in leg_list_lines and re.match(r"^[-*]\s+", s):
            s = re.sub(r"^[-*]\s+", "", s)
        if _STANDALONE_BOLD_ANCHOR_RE.match(s):
            continue
        work = CAPTION_START_RE.sub("", s)
        masked, _msaved = mask_spans(work, mask_links=False, defined_link_refs=link_refs)
        masked = _mask_md_links_and_images_for_display(masked, _msaved, "supp_note")

        # Find non-overlapping matches across all families sorted by left-to-right offset
        hits: list[tuple[int, int, str, list[tuple[str, str]]]] = []
        excluded_spans: list[tuple[int, int]] = []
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
                hits.append((st, en, bucket, _expand_num_list(m.group(1))))
        for _, _, bucket, expanded in sorted(hits, key=lambda x: x[0]):
            for num, pl in expanded:
                cited[bucket].add(num)
                if num.isdigit() and int(num) not in order[bucket]:
                    order[bucket].append(int(num))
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
    r"Version|Step|Section|Sec|Note|Set|Arm|Regime|Run|Experiment|Sample|Part|Line|Chrom|Chr|Dataset|Study|"
    r"Day|Week|Month|Year|Hour|Eq(?:uation)?|Ref|No|Box|Case|Method|Release|Build|Fold|Epoch|Layer|Task))\.?|"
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
            if 1 <= a <= b and (b - a) <= 50:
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
    for ln in scanned:
        if ln.in_fence or ln.in_math or ln.in_refs or ln.in_frontmatter or ln.in_comment:
            continue
        if ln.lineno in ph_lines and ln.lineno not in legend_lines:
            continue
        if _PANDOC_DIV_RE.match(ln.clean_text.strip()) or re.match(r"^\s*\[\d+\]:", ln.clean_text):
            continue
        masked, _ = mask_spans(ln.clean_text, defined_link_refs=link_refs)
        for m in re.finditer(r"\[(\d{4})\]", masked):
            if _is_bracketed_year_typo(masked[: m.start()], m.group(1)):
                hits.append((ln.lineno, m.group(1)))
    return hits


def _is_malformed_citation_group(inner: str) -> bool:
    """Return True if a citation group contains a reversed or invalid numeric range (e.g. [3–1] or [1–999])."""
    if _is_non_citation_group(inner):
        return False
    for part in inner.split(","):
        part = part.strip()
        m_rng = re.fullmatch(r"(\d+)\s*[–-]\s*(\d+)", part)
        if m_rng:
            a, b = int(m_rng.group(1)), int(m_rng.group(2))
            if a < 1 or a > b or (b - a) > 50:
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
    scanned: list[MdLine], ph_lines: set[int], legend_lines: set[int]
) -> tuple[list[int], list[tuple[int, str]]]:
    found: list[int] = []
    malformed: list[tuple[int, str]] = []
    link_refs = collect_link_ref_labels(scanned)
    for ln in scanned:
        if ln.in_fence or ln.in_math or ln.in_refs or ln.in_frontmatter or ln.in_comment:
            continue
        if ln.lineno in ph_lines and ln.lineno not in legend_lines:
            continue
        if _PANDOC_DIV_RE.match(ln.clean_text.strip()) or re.match(r"^\s*\[\d+\]:", ln.clean_text):
            continue
        masked, _ = mask_spans(ln.clean_text, defined_link_refs=link_refs)
        for m in re.finditer(r"\[(\d+(?:\s*[–-]\s*\d+)?(?:\s*,\s*\d+(?:\s*[–-]\s*\d+)?)*)\]", masked):
            inner = m.group(1)
            if _is_non_citation_prefix(masked[: m.start()], inner):
                continue
            if _is_malformed_citation_group(inner):
                malformed.append((ln.lineno, inner))
                continue
            found.extend(_expand_citation_group(inner))
    return found, malformed


def _extract_reference_ids(scanned_sources: list[tuple[list[MdLine], bool]]) -> set[int]:
    ids: set[int] = set()
    hr_re = re.compile(r"^\s*[-*_]{3,}\s*$")
    for scanned, is_ext_refs in scanned_sources:
        has_refs_heading = any(ln.in_refs for ln in scanned)
        seen_entry = False
        in_trailing = False
        for ln in scanned:
            if ln.in_fence or ln.in_frontmatter or ln.in_comment:
                continue
            if ln.in_refs or (is_ext_refs and not has_refs_heading):
                if seen_entry and hr_re.match(ln.clean_text):
                    in_trailing = True
                    continue
                if in_trailing:
                    continue
                m = re.match(r"^\s*(?:\[(\d+)\]|\*\*(\d+)\.\*\*|(\d+)\.)\s+\S", ln.clean_text)
                if m:
                    seen_entry = True
                    ids.add(int(m.group(1) or m.group(2) or m.group(3)))
            else:
                seen_entry = False
                in_trailing = False
    return ids


# ---------------------------------------------------------------------------
# Style diagnostics, numeric tokens & template tokens
# ---------------------------------------------------------------------------

def _compute_style_diagnostics(prose: str) -> dict[str, Any]:
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", prose)
    em_dashes = len(re.findall(r"—", cleaned))
    spaced_en_dashes = len(re.findall(r" – ", cleaned))

    sent_lengths: list[int] = []
    num_counts: list[int] = []
    high_paren_sents = 0
    for block in re.split(r"\n\s*\n+", cleaned):
        block = block.strip()
        if not block:
            continue
        protected = re.sub(
            r"\b(Fig|Figs|Eq|Ref|al|vs|e\.g|i\.e|Dr|Mr|Ms|No|St|spp|sp|approx|Ext|Suppl|Supplementary Fig)\.",
            r"\1<DOT>",
            block,
        )
        for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\"'*])", protected):
            s = s.replace("<DOT>", ".").strip()
            w = _count_words(s)
            if w < 3:
                continue
            sent_lengths.append(w)
            s_no_cite = re.sub(r"\[\d+(?:\s*[–-]\s*\d+)?(?:\s*,\s*\d+(?:\s*[–-]\s*\d+)?)*\]", " ", s)
            nums = re.findall(r"(?<![A-Za-z0-9_])\d+(?:,\d{3})*(?:\.\d+)?(?:%|×\s*10\^?-?\d+|e[+-]?\d+)?", s_no_cite)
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

    cleaned = re.sub(r"\[(\d+(?:\s*[–-]\s*\d+)?(?:\s*,\s*\d+(?:\s*[–-]\s*\d+)?)*)\]", _blank, masked)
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


def _extract_numeric_tokens(text: str, *, shelved_content_only: bool = False) -> collections.Counter[str]:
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

        cleaned = line.replace("\u2212", "-").replace("\u2013", "–")
        cleaned = re.sub(
            r"(\d+(?:\.\d+)?)\s*(?:[×xX]|\\times)\s*10(?:\^\{?([-+]?\d+)\}?|([⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+))",
            lambda m: f"{m.group(1)}e{(m.group(2) or m.group(3).translate(SUPERSCRIPT_MAP))}",
            cleaned,
        )
        cleaned = re.sub(
            r"(?<![A-Za-z0-9_.])10(?:\^\{?([-+]?\d+)\}?|([⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+))",
            lambda m: f"1e{(m.group(1) or m.group(2).translate(SUPERSCRIPT_MAP))}",
            cleaned,
        )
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
        for pat, _ in CITE_DISPLAY_PATTERNS:
            cleaned = re.sub(pat, " ", cleaned, flags=re.IGNORECASE)
        for m in re.finditer(r"(?<![A-Za-z0-9_.])(-?\d+(?:,\d{3})*(?:\.\d+)?(?:[eE][+-]?\d+)?%?)", cleaned):
            tokens[m.group(1).replace(",", "").replace("E", "e")] += 1
    return tokens


def _extract_template_placeholders(text: str) -> collections.Counter[str]:
    scanned, _, _ = scan_markdown(text)
    _, ph_lines, legend_lines = extract_figure_placeholders(scanned, "")
    counts: collections.Counter[str] = collections.Counter()
    for ln in scanned:
        if ln.in_fence or ln.in_math or ln.in_frontmatter or ln.in_comment:
            continue
        if ln.lineno in ph_lines and ln.lineno not in legend_lines:
            continue
        masked, _ = mask_spans(ln.clean_text, mask_links=False, mask_urls=False, mask_code=True, mask_math=True)
        counts.update(TEMPLATE_TOKEN_RE.findall(masked))
    return counts


def _has_malformed_template_tokens(scanned: list[MdLine]) -> bool:
    for ln in scanned:
        if ln.in_fence or ln.in_math or ln.in_frontmatter or ln.in_comment:
            continue
        masked, _ = mask_spans(ln.clean_text, mask_links=False, mask_urls=False, mask_code=True, mask_math=True)
        stripped = TEMPLATE_TOKEN_RE.sub("", masked)
        if "{{" in stripped or "}}" in stripped:
            return True
    return False


def _flatten_numbers_keys(obj: Any, prefix: str = "") -> tuple[set[str], set[str]]:
    scalar_keys: set[str] = set()
    null_keys: set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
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
    elif isinstance(obj, list):
        for idx, v in enumerate(obj):
            full = f"{prefix}.{idx}" if prefix else str(idx)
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
    draft_text = read_text_utf8(draft_path)
    draft_scan, unclosed_draft, unclosed_draft_math = scan_markdown(draft_text)
    supp_items: list[tuple[str, str, list[MdLine], bool, bool]] = []
    supp_dir_map: dict[str, Path] = {}
    for sp in supp_paths:
        if sp.is_file():
            stxt = read_text_utf8(sp)
            sc, unc, unc_m = scan_markdown(stxt)
            supp_items.append((sp.name, stxt, sc, unc, unc_m))
            supp_dir_map[sp.name] = sp.parent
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
    for sname, _, sscan, sunc, sunc_m in supp_items:
        blockers.extend(check_unclosed_blocks(sscan, sunc, sunc_m, sname))
        blockers.extend(f"{sname}: {iss}" for iss in _check_gfm_tables(sscan))
    if refs_path and refs_scan is not None:
        blockers.extend(check_unclosed_blocks(refs_scan, refs_unc_f, refs_unc_m, refs_path.name))

    # 2. Figure placeholders
    draft_phs, draft_ph_lines, draft_leg_lines = extract_figure_placeholders(draft_scan, draft_path.name)
    all_phs = list(draft_phs)
    supp_ph_map: dict[str, tuple[set[int], set[int]]] = {}
    for sname, _, sscan, _, _ in supp_items:
        sphs, sph_lines, sleg_lines = extract_figure_placeholders(sscan, sname)
        all_phs.extend(sphs)
        supp_ph_map[sname] = (sph_lines, sleg_lines)
    for ph in all_phs:
        if ph.get("unclosed"):
            blockers.append(f"{ph['file']} line {ph['start_line']}: Unclosed FIGURE-PLACEHOLDER block for '{ph['label']}'.")

    # 3. Prose advisory / TODO leaks
    leak_sources = [(draft_path.name, draft_scan, draft_ph_lines)] + [
        (sn, sc, supp_ph_map[sn][0]) for sn, _, sc, _, _ in supp_items
    ]
    if refs_path and refs_scan is not None:
        leak_sources.append((refs_path.name, refs_scan, set()))
    for fname, fscan, fph in leak_sources:
        for ln in fscan:
            if ln.in_fence or ln.in_math or ln.in_frontmatter or ln.in_comment or ln.lineno in fph:
                continue
            masked, _ = mask_spans(ln.clean_text, mask_links=False, mask_urls=True, mask_code=True, mask_math=True)
            m = PROSE_LEAK_RE.search(masked)
            if m:
                blockers.append(f"{fname} line {ln.lineno}: Literal advisory/placeholder leak '{m.group(1)}'.")
            for m_auth in AUTHOR_PLACEHOLDER_RE.finditer(masked):
                warnings.append(f"{fname} line {ln.lineno}: Unfilled author placeholder '{m_auth.group(1)}'.")

    # 4. Template token syntax (draft + supplements), optional --numbers binding, & sibling template detection
    if _has_malformed_template_tokens(draft_scan):
        blockers.append(f"{draft_path.name}: Malformed or unmatched '{{{{...}}}}' template token.")
    for sname, _, sscan, _, _ in supp_items:
        if _has_malformed_template_tokens(sscan):
            blockers.append(f"{sname}: Malformed or unmatched '{{{{...}}}}' template token.")
    numbers_binding: dict[str, Any] | None = None
    if numbers_path is not None:
        all_tpl = _extract_template_placeholders(draft_text)
        for _, stxt, _, _, _ in supp_items:
            all_tpl += _extract_template_placeholders(stxt)
        referenced_keys = {tok[2:-2] for tok in all_tpl}
        try:
            raw_nums = json.loads(read_text_utf8(numbers_path))
            if not isinstance(raw_nums, dict):
                raise ValueError("top-level JSON must be an object")
        except Exception as exc:
            blockers.append(f"{numbers_path.name}: Invalid --numbers JSON: {exc}")
            numbers_binding = {
                "numbers_file": str(numbers_path),
                "referenced_keys": sorted(referenced_keys),
                "missing_keys": sorted(referenced_keys),
                "null_keys": [],
                "unused_keys": [],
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
            unused_keys = sorted(
                k for k in (scalar_keys - resolved_refs) if not any(seg.startswith("_") for seg in k.split("."))
            )
            if missing_keys:
                blockers.append(f"Unresolved template placeholder(s) missing from {numbers_path.name}: {missing_keys}.")
            if null_refs:
                blockers.append(f"Template placeholder(s) bound to null in {numbers_path.name}: {null_refs}.")
            if referenced_keys and unused_keys:
                preview = unused_keys[:10]
                suffix = f" (+{len(unused_keys) - 10} more)" if len(unused_keys) > 10 else ""
                warnings.append(f"{numbers_path.name}: {len(unused_keys)} key(s) not referenced by '{{{{...}}}}' tokens: {preview}{suffix}.")
            numbers_binding = {
                "numbers_file": str(numbers_path),
                "referenced_keys": sorted(referenced_keys),
                "missing_keys": missing_keys,
                "null_keys": null_refs,
                "unused_keys": unused_keys,
            }
    sibling_templates = [str(p) for p in draft_path.parent.glob(f"{draft_path.stem}.template.md")]
    if (draft_path.parent.parent / "src").is_dir():
        sibling_templates.extend(str(p) for p in (draft_path.parent.parent / "src").glob(f"**/{draft_path.stem}.template.md"))

    # 5. Cross-reference anchors, placeholder panels & read-only sequential order verification
    # Advisory [WARN] by default (semantically verified by /ms-consistency); hard [BLOCKER] when --strict-crossrefs is passed
    xref_sink = blockers if strict_crossrefs else warnings
    defined, ph_panels = _collect_defined_anchors([draft_scan] + [sc for _, _, sc, _, _ in supp_items], all_phs)
    has_supp_files = len(supp_items) > 0
    draft_order: dict[str, list[int]] = {}
    for idx, (fname, fscan, fph, fleg) in enumerate(
        [(draft_path.name, draft_scan, draft_ph_lines, draft_leg_lines)]
        + [(sn, sc, supp_ph_map[sn][0], supp_ph_map[sn][1]) for sn, _, sc, _, _ in supp_items]
    ):
        cited, cited_panels, order = _collect_cited_anchors(fscan, fph, fleg)
        if idx == 0:
            draft_order = order
        for bucket, nums in cited.items():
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

    for bucket, seq in draft_order.items():
        if not seq:
            continue
        expected = list(range(1, len(seq) + 1))
        if seq != expected:
            def_ints = sorted(int(x) for x in defined[bucket] if x.isdigit())
            full = list(seq) + [n for n in def_ints if n not in seq]
            remap = {str(old): new for new, old in enumerate(full, start=1)}
            order_issues.append({"family": bucket, "label": DISPLAY_LABELS[bucket], "observed_order": seq, "suggested_remap": remap})
            warnings.append(f"{DISPLAY_LABELS[bucket]} first-appearance order is {seq} (expected {expected}; suggested remap: {remap}).")

    # 6. Numbered citation integrity & sequential order (main/shared-bib + independent-bib Supplements)
    for y_ln, y_val in _find_bracketed_year_typos(draft_scan, draft_ph_lines, draft_leg_lines):
        warnings.append(f"{draft_path.name} line {y_ln}: Possible bracketed publication year '[{y_val}]' instead of '({y_val})'.")
    for sn, _, sscan, _, _ in supp_items:
        for y_ln, y_val in _find_bracketed_year_typos(sscan, *supp_ph_map[sn]):
            warnings.append(f"{sn} line {y_ln}: Possible bracketed publication year '[{y_val}]' instead of '({y_val})'.")
    draft_cited_refs, draft_malformed_cites = _extract_numbered_citations(draft_scan, draft_ph_lines, draft_leg_lines)
    for m_ln, m_inner in draft_malformed_cites:
        blockers.append(f"{draft_path.name} line {m_ln}: Malformed citation range '[{m_inner}]' (reversed or invalid span).")
    cited_refs = list(draft_cited_refs)
    indep_supps: list[tuple[str, list[MdLine]]] = []
    for sn, _, sscan, _, _ in supp_items:
        bib_mode = _classify_supp_bib(sscan)
        if bib_mode in {"shared", "s_prefixed_shared"}:
            s_refs, s_mal = _extract_numbered_citations(sscan, *supp_ph_map[sn])
            for m_ln, m_inner in s_mal:
                blockers.append(f"{sn} line {m_ln}: Malformed citation range '[{m_inner}]' (reversed or invalid span).")
            cited_refs.extend(s_refs)
        else:
            indep_supps.append((sn, sscan))
    ref_sources: list[tuple[list[MdLine], bool]] = [(draft_scan, False)]
    if refs_scan is not None:
        ref_sources.append((refs_scan, True))
    defined_refs = _extract_reference_ids(ref_sources)
    if cited_refs and defined_refs:
        missing_refs = sorted(set(cited_refs) - defined_refs)
        orphaned_refs = sorted(defined_refs - set(cited_refs))
        if missing_refs:
            blockers.append(f"Cited reference number(s) missing from References: {missing_refs}.")
        if orphaned_refs:
            warnings.append(f"Orphaned reference number(s) not cited in draft/shared-bib Supplement: {orphaned_refs}.")
        cite_order: list[int] = []
        for n in draft_cited_refs:
            if n not in cite_order:
                cite_order.append(n)
        if cite_order and cite_order != list(range(1, len(cite_order) + 1)):
            order_issues.append({"family": "citations", "label": "Citations", "observed_order": cite_order})
            warnings.append(
                f"Citation first-appearance order is {cite_order} (expected {list(range(1, len(cite_order) + 1))}); "
                "run 'report_tools.py renumber --citations' to align."
            )
    elif cited_refs and not defined_refs:
        warnings.append("Numbered citations found in prose but no References entries were parsed (pass --refs if external).")

    # Independent-bibliography Supplements (e.g. Nature / Nature Methods SI) verified against their own References
    for sn, sscan in indep_supps:
        si_cited, si_mal = _extract_numbered_citations(sscan, *supp_ph_map[sn])
        for m_ln, m_inner in si_mal:
            blockers.append(f"{sn} line {m_ln}: Malformed citation range '[{m_inner}]' (reversed or invalid span).")
        si_defined = _extract_reference_ids([(sscan, False)])
        if si_cited and si_defined:
            si_missing = sorted(set(si_cited) - si_defined)
            si_orphaned = sorted(si_defined - set(si_cited))
            if si_missing:
                blockers.append(f"{sn}: Cited reference number(s) missing from {sn} References: {si_missing}.")
            if si_orphaned:
                warnings.append(f"{sn}: Orphaned reference number(s) not cited in {sn}: {si_orphaned}.")
            si_order: list[int] = []
            for n in si_cited:
                if n not in si_order:
                    si_order.append(n)
            if si_order and si_order != list(range(1, len(si_order) + 1)):
                order_issues.append({"family": f"citations:{sn}", "label": f"Citations ({sn})", "observed_order": si_order})
                warnings.append(
                    f"{sn}: Citation first-appearance order is {si_order} (expected {list(range(1, len(si_order) + 1))}); "
                    f"run 'report_tools.py renumber --draft \"{sn}\" --citations' to align."
                )
        elif si_cited and not si_defined:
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

    has_intro = any(_classify_section(s["heading"]) == "intro" for s in sections)
    has_abstract = any(_classify_section(s["heading"]) == "abstract" for s in sections)
    seen_post_body = False
    seen_results_or_discussion = False
    unsplit_abstract_info: tuple[int, int, str, int] | None = None

    for sec in sections:
        role = _classify_section(sec["heading"])
        prose = _extract_prose_only(sec["lines"], prose_excluded_lines)
        if role != "references":
            if sec["heading"] != "__PREAMBLE__":
                spelling_chunks.append(sec["heading"])
            raw_non_ref = "\n".join(
                ln.clean_text
                for ln in sec["lines"]
                if not ln.in_math and not ln.in_refs and not ln.in_comment and ln.lineno not in draft_ph_lines
                and not ln.clean_text.strip().startswith("![") and not _PANDOC_DIV_RE.match(ln.clean_text.strip())
            )
            if raw_non_ref.strip():
                spelling_chunks.append(raw_non_ref)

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
            main_body_words += _count_words(prose)
            main_prose_chunks.append(prose)
        elif role == "other" and not seen_post_body and prose.strip():
            seen_results_or_discussion = True
            main_body_words += _count_words(prose)
            main_prose_chunks.append(prose)

    if max_abstract_words > 0 and abstract_words > max_abstract_words:
        blockers.append(f"Abstract word count ({abstract_words}) exceeds hard cap ({max_abstract_words}).")
    if max_main_words > 0 and main_body_words > max_main_words:
        blockers.append(f"Main body word count ({main_body_words}) exceeds hard cap ({max_main_words}).")

    for leg in main_legends + ed_legends:
        if leg.get("source") == "placeholder" and leg.get("text"):
            spelling_chunks.append(leg["text"])
    if max_legend_words > 0:
        for leg in main_legends:
            if leg["words"] > max_legend_words:
                blockers.append(f"Legend '{leg['label']}' ({leg['words']}w, line {leg['line']}) exceeds hard cap ({max_legend_words}w).")
    if max_ed_legend_words > 0:
        for leg in ed_legends:
            if leg["words"] > max_ed_legend_words:
                blockers.append(f"Extended Data Legend '{leg['label']}' ({leg['words']}w, line {leg['line']}) exceeds hard cap ({max_ed_legend_words}w).")

    # 8. UK/US spelling consistency (blocking when explicitly locked uk/us; warning in auto mode)
    all_link_refs = collect_link_ref_labels(draft_scan)
    for sn, _, sscan, _, _ in supp_items:
        all_link_refs.update(collect_link_ref_labels(sscan))
        for sec in _split_sections(sscan):
            if _classify_section(sec["heading"]) != "references":
                if sec["heading"] != "__PREAMBLE__":
                    spelling_chunks.append(sec["heading"])
                sp_raw = "\n".join(
                    ln.clean_text
                    for ln in sec["lines"]
                    if not ln.in_math and not ln.in_refs and not ln.in_comment and ln.lineno not in supp_ph_map[sn][0]
                    and not ln.clean_text.strip().startswith("![") and not _PANDOC_DIV_RE.match(ln.clean_text.strip())
                )
                if sp_raw.strip():
                    spelling_chunks.append(sp_raw)
    for ph in all_phs:
        if ph["file"] != draft_path.name:
            ph_txt = " ".join(x for x in (ph.get("title", ""), ph.get("draft_legend", "")) if x).strip()
            if ph_txt:
                spelling_chunks.append(ph_txt)

    body_prose = "\n\n".join(main_prose_chunks) if main_prose_chunks else _extract_prose_only(draft_scan, prose_excluded_lines)
    raw_spelling = "\n\n".join(spelling_chunks) if spelling_chunks else body_prose
    spelling_prose = "\n".join(
        PROPER_NOUN_SPELLING_EXEMPT_RE.sub(" ", mask_spans(ln, defined_link_refs=all_link_refs)[0])
        for ln in raw_spelling.splitlines()
    )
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
        (sn, supp_dir_map[sn], sc, supp_ph_map[sn][0], _legend_list_section_lines(sc), False)
        for sn, _, sc, _, _ in supp_items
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
            if ln.in_fence or ln.in_math or ln.in_frontmatter or ln.in_comment:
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

    return {
        "draft": str(draft_path),
        "word_counts": {
            "abstract_words": abstract_words,
            "main_body_words": main_body_words,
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
        "STYLE_DIAGNOSTICS": _compute_style_diagnostics(body_prose),
    }


def _format_preflight_lines(res: dict[str, Any], header: str) -> list[str]:
    hi, ps, sd, wc = res["HARD_INVARIANTS"], res["PLACEHOLDER_STATUS"], res["STYLE_DIAGNOSTICS"], res["word_counts"]
    lines = [
        header,
        f"Words: Abstract={wc['abstract_words']}w | Main Body={wc['main_body_words']}w | Main Legends={len(wc['legends'])} | ED Legends={len(wc['ed_legends'])}",
        f"HARD_INVARIANTS: {'PASS' if hi['passed'] else 'FAIL'} ({hi['blocker_count']} blocker(s), {len(hi['warnings'])} warning(s))",
    ]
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
        lines.append(
            f"  - Numbers binding ({Path(nb['numbers_file']).name}): "
            f"{len(nb['referenced_keys'])} referenced, {len(nb['missing_keys'])} missing, "
            f"{len(nb.get('null_keys', []))} null, {len(nb['unused_keys'])} unused"
        )
    lines.append(
        "STYLE_DIAGNOSTICS (Human-Only, Non-Blocking): "
        f"mean={sd['mean_sentence_words']}w, max={sd['max_sentence_words']}w, >60w={sd['sentences_over_60w']}, "
        f"<=20w={sd['pct_sentences_le_20w']}%, choppy_triplets={sd['choppy_le_18w_triplets']}, "
        f"nums/sent={sd['nums_per_sentence']}, em_dashes={sd['prose_em_dashes']}, spaced_en={sd['prose_spaced_en_dashes']}"
    )
    if sd["ai_tell_hits"]:
        lines.append(f"  - AI-tell hits (human triage): {', '.join(sd['ai_tell_hits'])}")
    return lines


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
    for sp in supps:
        if not sp.is_file():
            print(f"ERROR: Supplement file not found: {sp}", file=sys.stderr)
            return 1
    if refs is not None and not refs.is_file():
        print(f"ERROR: References file not found: {refs}", file=sys.stderr)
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
    if re.match(r"^(?:references|refs|bibliography)(?:[._-].*)?$", stem):
        return "refs"
    if re.match(r"^(?:supplementary|supplemental|supplement|supporting|supp|si|extended_data|appendix)(?:[._-].*)?$", stem):
        return "supp"
    if (
        name in {"cover_letter.md", "figure_spec.md", "numbers.json", "response_to_reviewers.md", "readme.md", "changelog.md", "contributing.md", "license.md", "citation.md"}
        or re.match(r"^(?:tutorial|quickstart|install|usage)(?:[._-].*)?$", stem)
        or path.suffix.lower() != ".md"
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
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if after_dir is not None and not after_dir.is_dir():
        print(f"ERROR: --after directory not found: {after_dir}", file=sys.stderr)
        return 1
    if numbers_path is not None and not numbers_path.is_file():
        print(f"ERROR: Numbers JSON file not found: {numbers_path}", file=sys.stderr)
        return 1
    before_nums: collections.Counter[str] = collections.Counter()
    after_nums: collections.Counter[str] = collections.Counter()
    before_tpl: collections.Counter[str] = collections.Counter()
    after_tpl: collections.Counter[str] = collections.Counter()

    draft_after: Path | None = explicit_draft
    for sp in supp_after:
        if not sp.is_file():
            print(f"ERROR: Supplement file not found: {sp}", file=sys.stderr)
            return 1
    if refs_after is not None and not refs_after.is_file():
        print(f"ERROR: References file not found: {refs_after}", file=sys.stderr)
        return 1
    explicit_supp_set = set(supp_after)
    explicit_draft_matched = False
    shelved_was_snapshotted = False
    shelved_before_nums: collections.Counter[str] = collections.Counter()
    shelved_after_nums: collections.Counter[str] = collections.Counter()
    shelved_before_tpl: collections.Counter[str] = collections.Counter()
    shelved_after_tpl: collections.Counter[str] = collections.Counter()
    tracked_live_paths: set[Path] = set()
    extra_warnings: list[str] = []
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

        if shelved_path is not None and live_res == shelved_path:
            role = "shelved"
        elif explicit_draft is not None and live_res == explicit_draft:
            role = "draft"
            explicit_draft_matched = True
        elif refs_after is not None and live_res == refs_after:
            role = "refs"
        elif live_res in explicit_supp_set:
            role = "supp"
        elif explicit_draft is not None and role == "supp" and live_res.parent != explicit_draft.parent:
            # Companion tool-repo docs (e.g. tool_repo/docs/appendix.md) must not be merged as manuscript Supplements
            role = "companion"
        elif explicit_draft is not None and role == "draft_candidate":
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
            before_text = read_text_utf8(bk_file)
            bk_name_map[bk_file.name] = orig.name
        else:
            bk_file = None
            before_text = ""
        after_text = read_text_utf8(live) if live.is_file() else ""
        if numbers_path is not None and live_res == numbers_path:
            numbers_was_tracked = True
            before_numbers_bk = bk_file

        if role == "shelved":
            shelved_was_snapshotted = True
            if shelved_path is None:
                shelved_path = live
            shelved_before_nums += _extract_numeric_tokens(before_text, shelved_content_only=True)
            shelved_after_nums += _extract_numeric_tokens(after_text, shelved_content_only=True)
            shelved_before_tpl += _extract_template_placeholders(before_text)
            shelved_after_tpl += _extract_template_placeholders(after_text)
            continue
        if role in {"refs", "companion"}:
            if role == "refs":
                if refs_after is None and live.is_file():
                    refs_after = live
                if before_refs_bk is None and bk_file is not None:
                    before_refs_bk = bk_file
            continue
        if role == "supp":
            if live.is_file() and live_res not in {p.resolve() for p in supp_after}:
                supp_after.append(live)
            if bk_file is not None and bk_file not in before_supp_bks:
                before_supp_bks.append(bk_file)
        elif role in {"draft", "draft_candidate"}:
            if draft_after is None and live.is_file():
                draft_after = live
            if before_draft_bk is None and bk_file is not None:
                before_draft_bk = bk_file

        before_nums += _extract_numeric_tokens(before_text)
        after_nums += _extract_numeric_tokens(after_text)
        before_tpl += _extract_template_placeholders(before_text)
        after_tpl += _extract_template_placeholders(after_text)

    if explicit_draft is not None and not explicit_draft_matched:
        if (
            explicit_draft.is_file()
            and before_supp_bks
            and not _file_modified_since_snapshot(explicit_draft, manifest.get("created_at", ""))
        ):
            before_draft_bk = explicit_draft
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

    for sp in supp_after:
        if sp.is_file() and sp.resolve() not in tracked_live_paths:
            if _file_modified_since_snapshot(sp, manifest.get("created_at", "")):
                stext = read_text_utf8(sp)
                after_nums += _extract_numeric_tokens(stext)
                after_tpl += _extract_template_placeholders(stext)
            else:
                if sp not in before_supp_bks:
                    before_supp_bks.append(sp)
                extra_warnings.append(f"'{sp.name}' pre-dates snapshot and was not snapshotted; excluded from numeric delta.")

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
    preflight_res["HARD_INVARIANTS"]["warnings"].extend(extra_warnings)

    preflight_blocker_count = len(preflight_res["HARD_INVARIANTS"]["blockers"])
    blockers = list(preflight_res["HARD_INVARIANTS"]["blockers"])
    if unaccounted_dropped_tpl:
        blockers.append(f"Template placeholder(s) dropped without moving to SHELVED_RESULTS.md: {dict(unaccounted_dropped_tpl)}.")
    if args.strict_no_numeric_change and (unaccounted_drops or added_in_after):
        blockers.append(
            f"Strict zero-number-mutation violation: dropped={dict(unaccounted_drops)}, added={dict(added_in_after)}."
        )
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
        "strict_no_numeric_change": bool(args.strict_no_numeric_change),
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
            "unaccounted_dropped_tokens": dict(unaccounted_drops),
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
        f"Numeric diff: unaccounted_drops={sum(unaccounted_drops.values())}, "
        f"moved_to_shelved={sum(moved_to_shelved.values())}, added={sum(added_in_after.values())}"
    )
    if unaccounted_drops:
        lines.append(f"  - Unaccounted dropped numbers: {dict(unaccounted_drops)}")
    if added_in_after:
        lines.append(f"  - Added numbers (verify against EXPERIMENT_LOG.md): {dict(added_in_after)}")
    emit(result, args.json, lines)
    return 0 if result["passed"] else 1


# ---------------------------------------------------------------------------
# Transactional Bijection-Verified Citations-Only Renumbering
# ---------------------------------------------------------------------------

def _compress_citation_nums(nums: list[int]) -> str:
    uniq = sorted(set(nums))
    if not uniq:
        return ""
    ranges: list[str] = []
    start = prev = uniq[0]
    for n in uniq[1:]:
        if n == prev + 1:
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


def _parse_ref_entries(refs_text: str) -> tuple[str, dict[int, tuple[str, str]], list[str], list[str], list[str]]:
    header_lines: list[str] = []
    entries: dict[int, tuple[str, list[str]]] = {}
    link_defs: list[str] = []
    trailing_lines: list[str] = []
    errors: list[str] = []
    cur_id: int | None = None
    saw_blank_after_entry = False
    in_trailing = False

    ref_entry_re = re.compile(r"^(\s*(?:\[(\d+)\]|\*\*(\d+)\.\*\*|(\d+)\.)\s+)(.*)$")
    hr_re = re.compile(r"^\s*[-*_]{3,}\s*$")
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
    for i, l in enumerate(all_lines):
        if i < len(scanned_refs) and (scanned_refs[i].in_comment or scanned_refs[i].in_frontmatter or scanned_refs[i].in_fence):
            continue
        clean_i = scanned_refs[i].clean_text if i < len(scanned_refs) else l
        if seen_first_entry and hr_re.match(clean_i):
            break
        if ref_entry_re.match(clean_i):
            seen_first_entry = True
            last_entry_idx = i

    for idx, ln in enumerate(all_lines):
        if idx < len(scanned_refs) and scanned_refs[idx].in_frontmatter:
            header_lines.append(ln)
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
            if not has_cmt_here and re.match(r"^\s*\[[^\]]+\]:\s+\S", ln):
                link_defs.append(ln)
                continue
            in_trailing = True
            trailing_lines.append(ln)
            continue
        if not has_cmt_here and re.match(r"^\s*\[[^\]]+\]:\s+\S", ln):
            link_defs.append(ln)
            continue
        if cur_id is not None and not is_full_cmt and hr_re.match(clean_ln):
            in_trailing = True
            trailing_lines.append(ln)
            continue
        m_raw = ref_entry_re.match(ln)
        m_clean = ref_entry_re.match(clean_ln) if not is_full_cmt else None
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
            style = "bracket" if m_raw.group(2) else ("bold_dot" if m_raw.group(3) else "dot")
            entries[num] = (style, [m_raw.group(5)])
            cur_id = num
            saw_blank_after_entry = False
        elif cur_id is None:
            header_lines.append(ln)
        elif not ln.strip():
            saw_blank_after_entry = True
        else:
            entries[cur_id][1].append(ln)
            saw_blank_after_entry = False
    while header_lines and not header_lines[-1].strip():
        header_lines.pop()
    while trailing_lines and not trailing_lines[-1].strip():
        trailing_lines.pop()
    return "\n".join(header_lines), {k: (st, "\n".join(v)) for k, (st, v) in entries.items()}, link_defs, trailing_lines, errors


_PH_REF_CITE_RE = re.compile(
    r"(\brefs?(?:\.\s*|\s+))\[(\d+(?:\s*[–-]\s*\d+)?(?:\s*,\s*\d+(?:\s*[–-]\s*\d+)?)*)\]",
    re.IGNORECASE,
)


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
    for ln in scanned:
        if ln.in_fence or ln.in_math or ln.in_refs or ln.in_frontmatter or ln.in_comment or re.match(r"^\s*\[\d+\]:", ln.clean_text):
            out.append(ln.raw)
            continue
        ending = ln.raw[len(ln.text) :]
        if ln.lineno in ph_lines and ln.lineno not in leg_lines:
            # Remap explicit `ref. [N]` / `refs. [N, M]` in placeholder prose while keeping inline code intact;
            # warn if any other bare `[N]` outside code/math maps to a changed citation ID.
            ph_masked, ph_saved = mask_spans(
                ln.text,
                mask_code=True,
                mask_comments=True,
                starts_in_comment=ln.starts_in_comment,
                defined_link_refs=link_refs,
            )
            remapped_spans: list[tuple[int, int]] = []

            def _ph_ref_repl(m: re.Match[str]) -> str:
                old_nums = _expand_citation_group(m.group(2))
                if not old_nums or any(n not in mapping for n in old_nums):
                    return m.group(0)
                remapped_spans.append((m.start(), m.end()))
                return m.group(1) + _compress_citation_nums([mapping[n] for n in old_nums])

            ph_rewritten = _PH_REF_CITE_RE.sub(_ph_ref_repl, ph_masked)
            if placeholder_warnings is not None:
                for m_bare in re.finditer(r"\[(\d+(?:\s*[–-]\s*\d+)?(?:\s*,\s*\d+(?:\s*[–-]\s*\d+)?)*)\]", ph_masked):
                    if any(s <= m_bare.start() and m_bare.end() <= e for s, e in remapped_spans):
                        continue
                    if _is_non_citation_prefix(ph_masked[: m_bare.start()], m_bare.group(1)):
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
        masked, saved = mask_spans(
            ln.text,
            mask_comments=True,
            starts_in_comment=ln.starts_in_comment,
            defined_link_refs=link_refs,
        )

        def _repl(m: re.Match[str]) -> str:
            if _is_non_citation_prefix(masked[: m.start()], m.group(1)):
                return m.group(0)
            old_nums = _expand_citation_group(m.group(1))
            if not old_nums or any(n not in mapping for n in old_nums):
                return m.group(0)
            return _compress_citation_nums([mapping[n] for n in old_nums])

        rewritten = re.sub(r"\[(\d+(?:\s*[–-]\s*\d+)?(?:\s*,\s*\d+(?:\s*[–-]\s*\d+)?)*)\]", _repl, masked)
        out.append(unmask_spans(rewritten, saved) + ending)
    return "".join(out)


_SUPP_NOTE_HEADING_RE = re.compile(
    rf"^(?P<hashes>#{{1,6}})\s+(?:{_SUPP_PFX}\s+Note\s*[sS]?|Note\s*[sS]|(?P<stext>[sS]))(?P<num>\d+)(?(stext)\s+Text\b|(?!\.\d)\b)",
    re.IGNORECASE,
)
_SUPP_NOTE_DEF_BOLD_RE = re.compile(
    rf"^\*\*(?:{_SUPP_PFX}\s+Note\s*[sS]?|Note\s*[sS]|(?P<stext>[sS]))(?P<num>\d+)(?(stext)\s+Text|){_BOLD_DEF_TAIL}",
    re.IGNORECASE,
)
_DOTTED_SUB_ATOM = r"\d+\.\d+(?:\.\d+)*"
_DOTTED_SUB_ITEM = rf"{_DOTTED_SUB_ATOM}(?:\s*[–-]\s*{_DOTTED_SUB_ATOM})?"
_DOTTED_SUB_LIST = (
    rf"({_DOTTED_SUB_ITEM}(?:(?:\s*,\s*{_DOTTED_SUB_ITEM})*(?:\s*,\s*and\s+|\s+and\s+|\s*&\s*){_DOTTED_SUB_ITEM}"
    rf"|(?:\s*,\s*{_DOTTED_SUB_ITEM})+)?)"
)
_SUPP_NOTE_SUBSEC_RE = re.compile(
    rf"\b((?:{_SUPP_PFX}\s+Notes?\s+[sS]?|Notes?\s+[sS])){_DOTTED_SUB_LIST}\b",
    re.IGNORECASE,
)
_BARE_SECTION_SUBSEC_RE = re.compile(rf"\b(Sections?\s+){_DOTTED_SUB_LIST}\b")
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
        m_msk = re.fullmatch(r"\x00MSK(\d+)\x00", dest)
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
    return out


def _format_display_num_list(spec: str, mapping: dict[int, int]) -> tuple[str, int] | None:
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

    uniq = sorted(set(mapped))
    runs: list[tuple[int, int]] = []
    for n in uniq:
        if runs and n == runs[-1][1] + 1:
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


def _find_heading_blocks(
    scanned: list[MdLine], heading_re: re.Pattern[str], *, collect_subsecs: bool = False
) -> tuple[list[dict[str, Any]], list[tuple[int, int]], dict[int, set[str]], list[tuple[int, str]], bool]:
    """Locate heading-delimited blocks, duplicate IDs, child subsections, contiguity breaks, and mixed-level flag."""
    blocks: list[dict[str, Any]] = []
    seen_ids: dict[int, int] = {}
    dups: list[tuple[int, int]] = []
    subsecs: dict[int, set[str]] = collections.defaultdict(set)

    for idx, ln in enumerate(scanned):
        if ln.in_fence or ln.in_math or ln.in_refs or ln.in_frontmatter or ln.in_comment or ln.heading_level <= 0:
            continue
        s = ln.clean_text.strip()
        if _PANDOC_DIV_RE.match(s):
            continue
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
            if ln.in_fence or ln.in_math or ln.in_frontmatter or ln.in_comment:
                continue
            if j in block_start_set or (0 < ln.heading_level <= lvl):
                end_idx = j
                break
        blk["end_idx"] = end_idx
        if collect_subsecs:
            sub_re = re.compile(rf"^#{{{lvl + 1},6}}\s+({blk['num']}\.\d+(?:\.\d+)*)\b")
            for j in range(blk["start_idx"] + 1, end_idx):
                ln = scanned[j]
                if ln.in_fence or ln.in_math or ln.in_refs or ln.in_frontmatter or ln.in_comment:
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
            if ln.in_fence or ln.in_math or ln.in_frontmatter or ln.in_comment:
                continue
            if 0 < ln.heading_level <= dom_lvl and j not in block_start_set:
                non_contig.append((ln.lineno, ln.clean_text.strip()))
    return blocks, dups, subsecs, non_contig, mixed_levels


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
        scans[p] = sc
        ph_maps[p] = (phs, ph_l, leg_l)
        all_phs.extend(phs)

    d_cited, _, d_order = _collect_cited_anchors(scans[draft_path], ph_maps[draft_path][1], ph_maps[draft_path][2])
    obs_order = d_order[family]
    defined, _ = _collect_defined_anchors([scans[p] for p in all_paths], all_phs)
    def_ints = sorted(int(x) for x in defined[family] if x.isdigit())

    if not obs_order:
        return {"status": "noop", "mapping": {}, "errors": [], "safe_section_map": {}}

    full = list(obs_order) + [n for n in def_ints if n not in obs_order]
    mapping = {old: new for new, old in enumerate(full, start=1)}
    if all(k == v for k, v in mapping.items()):
        return {"status": "already_sequential", "mapping": mapping, "errors": [], "safe_section_map": {}}

    errors: list[str] = []
    all_cited_ints: set[int] = {int(x) for x in d_cited[family] if x.isdigit()}
    for sp in supp_paths:
        sc_cited, _, _ = _collect_cited_anchors(scans[sp], ph_maps[sp][1], ph_maps[sp][2])
        all_cited_ints.update(int(x) for x in sc_cited[family] if x.isdigit())

    if not def_ints:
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
        global_note_defs: dict[int, str] = {}
        all_subsecs: dict[int, set[str]] = collections.defaultdict(set)
        note_line_sets: dict[Path, set[int]] = {}
        for p in all_paths:
            blocks, dups, subsecs, non_contig, mixed_lvl = _find_heading_blocks(
                scans[p], _SUPP_NOTE_HEADING_RE, collect_subsecs=True
            )
            owned_lines: set[int] = set()
            for blk in blocks:
                for j in range(blk["start_idx"], blk["end_idx"]):
                    owned_lines.add(j)
            note_line_sets[p] = owned_lines
            for dup_num, dup_ln in dups:
                errors.append(f"{p.name} line {dup_ln}: Duplicate {label} {dup_num} heading definition.")
            for blk in blocks:
                if blk["num"] in global_note_defs:
                    errors.append(
                        f"{p.name} line {blk['start_line']}: Duplicate {label} {blk['num']} heading (already defined in {global_note_defs[blk['num']]})."
                    )
                else:
                    global_note_defs[blk["num"]] = f"{p.name}:{blk['start_line']}"
            # Also check standalone bold Note definitions for duplicates
            for ln in scans[p]:
                if ln.in_fence or ln.in_math or ln.in_refs or ln.in_frontmatter or ln.in_comment:
                    continue
                s = ln.clean_text.strip()
                if s.startswith("|") or re.match(r"^[-*]\s+", s) or _PANDOC_DIV_RE.match(s):
                    continue
                mb = _SUPP_NOTE_DEF_BOLD_RE.match(s)
                if mb:
                    bnum = int(mb.group("num"))
                    if bnum in global_note_defs:
                        errors.append(
                            f"{p.name} line {ln.lineno}: Duplicate {label} {bnum} definition (already defined in {global_note_defs[bnum]})."
                        )
                    else:
                        global_note_defs[bnum] = f"{p.name}:{ln.lineno}"
            for k, vals in subsecs.items():
                all_subsecs[k].update(vals)
            if not no_reorder and mixed_lvl:
                errors.append(
                    f"{p.name}: Mixed heading levels across {label} definitions; "
                    "normalize heading levels or pass --no-reorder-sections."
                )
            if not no_reorder and non_contig:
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
                if idx in owned or ln.in_fence or ln.in_math or ln.in_refs or ln.in_frontmatter or ln.in_comment:
                    continue
                if ln.heading_level > 0:
                    m_dh = re.match(r"^#+\s+(?:Section\s+)?(\d+)(?:\.\d+)*\b", ln.clean_text.strip(), re.IGNORECASE)
                    if m_dh:
                        non_note_numbered_roots.add(int(m_dh.group(1)))

        # Check bare `Section N.M` (including plural/range lists) for subsection ambiguity, respecting external-paper exclusions
        for p in all_paths:
            lrefs = collect_link_ref_labels(scans[p])
            for ln in scans[p]:
                if ln.in_fence or ln.in_math or ln.in_refs or ln.in_frontmatter or ln.in_comment or ln.heading_level > 0:
                    continue
                if _PANDOC_DIV_RE.match(ln.clean_text.strip()):
                    continue
                masked, saved = mask_spans(ln.clean_text, mask_links=False, defined_link_refs=lrefs)
                masked = _mask_md_links_and_images_for_display(masked, saved, family)
                for m_sec in _BARE_SECTION_SUBSEC_RE.finditer(masked):
                    st, en = m_sec.start(), m_sec.end()
                    if _EXT_XREF_PREFIX_RE.search(masked[:st]) or _EXT_XREF_SUFFIX_RE.search(masked[en:]):
                        continue
                    for m_id in re.finditer(_DOTTED_SUB_ATOM, m_sec.group(2)):
                        sec_id = m_id.group(0)
                        root_n = int(sec_id.split(".", 1)[0])
                        if mapping.get(root_n, root_n) != root_n:
                            if sec_id in all_subsecs.get(root_n, set()) and root_n not in non_note_numbered_roots:
                                safe_section_map[sec_id] = f"{mapping[root_n]}.{sec_id.split('.', 1)[1]}"
                            else:
                                errors.append(
                                    f"{p.name} line {ln.lineno}: Ambiguous bare 'Section {sec_id}' while remapping "
                                    f"{label} {root_n} -> {mapping[root_n]}; qualify as '{label} {sec_id}' or pass --no-supp-notes."
                                )
    elif family == "supp_table":
        global_tbl_defs: dict[int, str] = {}
        for p in all_paths:
            t_blocks, t_dups, _, t_non_contig, t_mixed_lvl = _find_heading_blocks(
                scans[p], _SUPP_TABLE_DEF_HEADING_RE, collect_subsecs=False
            )
            for dup_num, dup_ln in t_dups:
                errors.append(f"{p.name} line {dup_ln}: Duplicate {label} {dup_num} heading definition.")
            if not no_reorder and t_mixed_lvl:
                errors.append(
                    f"{p.name}: Mixed heading levels across {label} headings; "
                    "normalize heading levels or pass --no-reorder-sections."
                )
            if not no_reorder and t_non_contig:
                nc_ln, nc_hdr = t_non_contig[0]
                errors.append(
                    f"{p.name} line {nc_ln}: Non-contiguous {label} heading blocks interrupted by '{nc_hdr}'; "
                    "pass --no-reorder-sections or move sections manually."
                )
            for ln in scans[p]:
                if ln.in_fence or ln.in_math or ln.in_refs or ln.in_frontmatter or ln.in_comment:
                    continue
                s = ln.clean_text.strip()
                if s.startswith("|") or re.match(r"^[-*]\s+", s) or _PANDOC_DIV_RE.match(s):
                    continue
                m_td = (_SUPP_TABLE_DEF_HEADING_RE.match(s) if ln.heading_level > 0 else None) or _SUPP_TABLE_DEF_BOLD_RE.match(s)
                if m_td:
                    tnum = int(m_td.group("num"))
                    if tnum in global_tbl_defs:
                        errors.append(
                            f"{p.name} line {ln.lineno}: Duplicate {label} {tnum} caption/heading definition "
                            f"(already defined in {global_tbl_defs[tnum]})."
                        )
                    else:
                        global_tbl_defs[tnum] = f"{p.name}:{ln.lineno}"

    return {
        "status": "error" if errors else "remap",
        "mapping": mapping,
        "obs_count": len(obs_order),
        "errors": errors,
        "safe_section_map": safe_section_map,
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
        if ln.in_fence or ln.in_math or ln.in_refs or ln.in_frontmatter or ln.in_comment:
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
            if lj.in_fence or lj.in_math or lj.in_refs or lj.in_frontmatter or lj.in_comment:
                break
            if (len(lj.raw) - len(lj.raw.lstrip(" \t"))) != base_indent:
                break
            mj = key_re.match(lj.clean_text)
            if not mj:
                break
            items.append((int(mj.group("num")), j, raw_lines[j]))
            j += 1
        if len(items) >= 2:
            keys = [k for k, _, _ in items]
            if len(set(keys)) == len(keys) and keys != sorted(keys):
                changed = True
                missing_eof_nl = (j == n) and (not raw_lines[j - 1].endswith(("\n", "\r\n")))
                sorted_lines = [line if line.endswith(("\n", "\r\n")) else (line + "\n") for _, _, line in sorted(items, key=lambda t: t[0])]
                if missing_eof_nl:
                    sorted_lines[-1] = sorted_lines[-1].rstrip("\r\n")
                out[i:j] = sorted_lines
        i = j
    return "".join(out) if changed else text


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
    body = "\n\n".join(ordered_chunks) + ("\n\n" if suffix.strip() else "\n")
    return (prefix + body + suffix.lstrip("\r\n")) if suffix.strip() else (prefix + body + suffix)


def _reorder_bold_caption_blocks_in_text(text: str, bold_def_re: re.Pattern[str]) -> str:
    """Physically reorder contiguous bold caption blocks (with attached GFM tables) by 1..K without dropping comments."""
    scanned, _, _ = scan_markdown(text)
    raw_lines = [ln.raw for ln in scanned]
    n = len(scanned)
    blocks: list[dict[str, Any]] = []
    i = 0
    while i < n:
        ln = scanned[i]
        if ln.in_fence or ln.in_math or ln.in_refs or ln.in_frontmatter or ln.in_comment:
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
            if cl.in_fence or cl.in_frontmatter or cl.in_math or cl.in_refs or cl.in_comment:
                break
            cs = cl.clean_text.strip()
            if not cs:
                break
            if cs.startswith("#") or _PANDOC_DIV_RE.match(cs) or bold_def_re.match(cs):
                break
            j += 1
        # Keep an immediately attached GFM table (after <=1 blank non-comment line) with this caption block
        k = j
        while k < n and not scanned[k].in_fence and not scanned[k].in_comment and not scanned[k].raw.strip():
            k += 1
        if (
            k < n
            and (k - j) <= 1
            and not (scanned[k].in_fence or scanned[k].in_math or scanned[k].in_refs or scanned[k].in_frontmatter or scanned[k].in_comment)
            and scanned[k].clean_text.strip().startswith("|")
        ):
            while (
                k < n
                and not (scanned[k].in_fence or scanned[k].in_math or scanned[k].in_refs or scanned[k].in_frontmatter or scanned[k].in_comment)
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
        # Safety check: if a non-heading/non-comment/non-table prose paragraph immediately follows the last block
        # in this run, skip reordering so we never detach a multi-paragraph body onto the wrong item.
        probe = run[-1]["end"]
        while probe < n and (not scanned[probe].in_comment) and (not scanned[probe].raw.strip()):
            probe += 1
        if probe < n:
            pl = scanned[probe]
            ps = pl.clean_text.strip()
            if (
                not pl.in_comment
                and not pl.in_fence
                and pl.heading_level == 0
                and not ps.startswith(("|", "!["))
                and not _PANDOC_DIV_RE.match(ps)
                and not CAPTION_START_RE.match(ps)
                and not _STANDALONE_BOLD_ANCHOR_RE.match(ps)
                and not re.fullmatch(r"[-*_]{3,}", ps)
            ):
                continue
        changed = True
        pieces.append("".join(raw_lines[cursor : run[0]["start"]]))
        sorted_chunks = ["".join(raw_lines[b["start"] : b["end"]]).rstrip("\r\n") for b in sorted(run, key=lambda b: b["num"])]
        next_cursor = run[-1]["end"]
        while next_cursor < n and (not scanned[next_cursor].in_comment) and (not scanned[next_cursor].raw.strip()):
            next_cursor += 1
        tail_sep = "\n\n" if next_cursor < n else "\n"
        pieces.append("\n\n".join(sorted_chunks) + tail_sep)
        cursor = next_cursor
    if not changed:
        return text
    pieces.append("".join(raw_lines[cursor:]))
    return "".join(pieces)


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
    for idx, ln in enumerate(scanned):
        if ln.in_fence or ln.in_math or ln.in_refs or ln.in_frontmatter or ln.in_comment:
            out_lines.append(ln.raw)
            continue
        if _PANDOC_DIV_RE.match(ln.clean_text.strip()) or re.match(r"^\s*\[[^\]]+\]:\s+\S", ln.clean_text):
            out_lines.append(ln.raw)
            continue
        ending = ln.raw[len(ln.text) :]
        masked, saved = mask_spans(
            ln.text,
            mask_links=False,
            mask_urls=True,
            mask_code=True,
            mask_math=True,
            mask_comments=True,
            starts_in_comment=ln.starts_in_comment,
            defined_link_refs=link_refs,
        )
        masked = _mask_md_links_and_images_for_display(masked, saved, family, mapping)

        repls: list[tuple[int, int, str]] = []
        excluded: list[tuple[int, int]] = []

        def _overlaps(st: int, en: int) -> bool:
            return any(not (en <= hs or st >= he) for hs, he, _ in repls) or any(
                not (en <= es or st >= ee) for es, ee in excluded
            )

        # 0. Explicit definition headers/captions (handles whitespace variations like `Note2` or `Supplementary  Note 2`)
        if family == "supp_note":
            m_def = (_SUPP_NOTE_HEADING_RE.match(masked) if ln.heading_level > 0 else None) or _SUPP_NOTE_DEF_BOLD_RE.match(masked)
        else:
            m_def = (_SUPP_TABLE_DEF_HEADING_RE.match(masked) if ln.heading_level > 0 else None) or _SUPP_TABLE_DEF_BOLD_RE.match(masked)
        if m_def:
            old_d = int(m_def.group("num"))
            if old_d in mapping:
                nst, nen = m_def.start("num"), m_def.end("num")
                repls.append((nst, nen, str(mapping[old_d])))

        # 1. Child subsection heading inside a Note block (e.g. `### 7.2 Sub-analysis`)
        if family == "supp_note" and idx in note_owner_by_idx and ln.heading_level > note_owner_by_idx[idx][1]:
            owner_n, _ = note_owner_by_idx[idx]
            m_ch = re.match(rf"^(#+\s+)({owner_n})(\.\d+(?:\.\d+)*\b)", masked)
            if m_ch and owner_n in mapping and not _overlaps(m_ch.start(), m_ch.end()):
                repls.append((m_ch.start(), m_ch.end(), f"{m_ch.group(1)}{mapping[owner_n]}{m_ch.group(3)}"))

        # 2. Explicit `Supplementary Note(s) 7.2` / `2.1 and 2.2` / `2.1–2.3` subsection references
        if family == "supp_note":
            for m_sub in _SUPP_NOTE_SUBSEC_RE.finditer(masked):
                st, en = m_sub.start(), m_sub.end()
                if _overlaps(st, en):
                    continue
                if _EXT_XREF_PREFIX_RE.search(masked[:st]) or _EXT_XREF_SUFFIX_RE.search(masked[en:]):
                    excluded.append((st, en))
                    continue

                def _sub_atom_repl(ma: re.Match[str]) -> str:
                    root_s, tail_s = ma.group(0).split(".", 1)
                    rn = int(root_s)
                    return f"{mapping[rn]}.{tail_s}" if rn in mapping else ma.group(0)

                new_list = re.sub(_DOTTED_SUB_ATOM, _sub_atom_repl, m_sub.group(2))
                repls.append((st, en, f"{m_sub.group(1)}{new_list}"))

        # 3. Standard plural & singular Supplementary Note / Table patterns (single-pass non-overlapping)
        for pat in fam_patterns:
            for m in re.finditer(pat, masked, re.IGNORECASE):
                st, en = m.start(), m.end()
                if _overlaps(st, en):
                    continue
                if _EXT_XREF_PREFIX_RE.search(masked[:st]) or _EXT_XREF_SUFFIX_RE.search(masked[en:]):
                    excluded.append((st, en))
                    continue
                g_st, g_en = m.start(1), m.end(1)
                fmt = _format_display_num_list(m.group(1), mapping)
                if fmt is not None:
                    new_spec, n_toks = fmt
                    pfx = masked[st:g_st]
                    sfx = masked[g_en:en]
                    if n_toks > 1:
                        pfx = re.sub(r"\b(Table|Note)(\s+[sS]?)$", r"\1s\2", pfx, flags=re.IGNORECASE)
                        sfx = re.sub(r"^(\s+)(Table|Text)\b", r"\1\2s", sfx, flags=re.IGNORECASE)
                    repls.append((st, en, pfx + new_spec + sfx))

        # 4. Safe unambiguous bare `Section(s) 7.2` / `2.1 and 2.2` references (supp_note prose only, never headings)
        if family == "supp_note" and safe_section_map and ln.heading_level == 0:
            for m_sec in _BARE_SECTION_SUBSEC_RE.finditer(masked):
                st, en = m_sec.start(), m_sec.end()
                if _overlaps(st, en):
                    continue
                if _EXT_XREF_PREFIX_RE.search(masked[:st]) or _EXT_XREF_SUFFIX_RE.search(masked[en:]):
                    excluded.append((st, en))
                    continue
                new_list = re.sub(_DOTTED_SUB_ATOM, lambda ma: safe_section_map.get(ma.group(0), ma.group(0)), m_sec.group(2))
                if new_list != m_sec.group(2):
                    repls.append((st, en, f"{m_sec.group(1)}{new_list}"))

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

    result_text = before_reorder
    if family == "supp_note":
        result_text = _reorder_heading_blocks_in_text(result_text, _SUPP_NOTE_HEADING_RE)
        result_text = _reorder_bold_caption_blocks_in_text(result_text, _SUPP_NOTE_DEF_BOLD_RE)
        result_text = _reorder_contiguous_lines_by_key(result_text, _SUPP_NOTE_TOC_BULLET_RE)
    elif family == "supp_table":
        result_text = _reorder_contiguous_lines_by_key(result_text, _SUPP_TABLE_GFM_ROW_RE)
        result_text = _reorder_contiguous_lines_by_key(result_text, _SUPP_TABLE_TOC_BULLET_RE)
        result_text = _reorder_heading_blocks_in_text(result_text, _SUPP_TABLE_DEF_HEADING_RE)
        result_text = _reorder_bold_caption_blocks_in_text(result_text, _SUPP_TABLE_DEF_BOLD_RE)
    return result_text, (result_text != before_reorder)


def _scan_external_artifact_refs(
    draft_path: Path,
    supp_paths: list[Path],
    buffers: dict[Path, str],
    changed_tables: dict[int, int],
    changed_notes: dict[int, int],
) -> list[str]:
    """Identify external workbooks, CSVs, and scripts that may need manual sync after display-item renumbering."""
    if not changed_tables and not changed_notes:
        return []
    found_files: set[str] = set()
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


def cmd_renumber(args: argparse.Namespace) -> int:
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

    buffers: dict[Path, str] = {draft_path: read_text_utf8(draft_path)}
    file_crlf: dict[Path, bool] = {draft_path: b"\r\n" in draft_path.read_bytes()}
    for sp in supp_paths:
        if not sp.is_file():
            print(f"ERROR: Supplement file not found: {sp}", file=sys.stderr)
            return 1
        buffers[sp] = read_text_utf8(sp)
        file_crlf[sp] = b"\r\n" in sp.read_bytes()
    if refs_path is not None:
        if not refs_path.is_file():
            print(f"ERROR: References file not found: {refs_path}", file=sys.stderr)
            return 1
        buffers[refs_path] = read_text_utf8(refs_path)
        file_crlf[refs_path] = b"\r\n" in refs_path.read_bytes()
    original_buffers = dict(buffers)

    draft_scan, d_unc_f, d_unc_m = scan_markdown(buffers[draft_path])
    unclosed_errs = check_unclosed_blocks(draft_scan, d_unc_f, d_unc_m, draft_path.name)
    if unclosed_errs:
        for ue in unclosed_errs:
            print(f"ERROR: {ue} Aborting.", file=sys.stderr)
        return 1

    # --- 1. Numbered citations ---
    cites_result: dict[str, Any] | None = None
    mapping: dict[int, int] = {}
    updated_supps: list[str] = []
    skipped_indep_supps: list[str] = []
    skipped_optout_supps: list[str] = []
    placeholder_warnings: list[str] = []

    if do_cites:
        draft_link_refs = collect_link_ref_labels(draft_scan)
        before_refs, inline_refs, after_refs = _split_inline_refs(draft_scan)
        _, d_ph_lines, d_leg_lines = extract_figure_placeholders(draft_scan, draft_path.name)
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
                refs_header, ref_entries, link_defs, trailing_lines, parse_errs = _parse_ref_entries(buffers[refs_path])
                refs_in_draft = False
            elif inline_refs:
                if any(ln.in_refs for ln in scan_markdown(after_refs)[0]):
                    print(
                        f"ERROR: Multiple References sections found in {draft_path.name}; "
                        "split independent Appendix or Methods References bibliography into a separate file before renumbering.",
                        file=sys.stderr,
                    )
                    return 1
                refs_header, ref_entries, link_defs, trailing_lines, parse_errs = _parse_ref_entries(inline_refs)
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

                rebuilt_lines: list[str] = []
                if refs_header.strip():
                    rebuilt_lines.append(refs_header)
                    rebuilt_lines.append("")
                for new_idx, old_id in enumerate(new_order, start=1):
                    style, body_txt = ref_entries[old_id]
                    prefix = f"[{new_idx}] " if style == "bracket" else (f"**{new_idx}.** " if style == "bold_dot" else f"{new_idx}. ")
                    rebuilt_lines.append(f"{prefix}{body_txt}")
                if link_defs:
                    rebuilt_lines.append("")
                    rebuilt_lines.extend(link_defs)
                if trailing_lines:
                    rebuilt_lines.append("")
                    rebuilt_lines.extend(trailing_lines)
                new_refs_block = "\n".join(rebuilt_lines).rstrip() + "\n"

                if refs_in_draft:
                    buffers[draft_path] = new_before + new_refs_block + ("\n" + new_after if new_after.strip() else "")
                else:
                    buffers[draft_path] = new_before + inline_refs + new_after
                    buffers[refs_path] = new_refs_block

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
                    _, sph, sleg = extract_figure_placeholders(sscan, sp.name)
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
                    buffers[sp] = _rewrite_citations_in_prose(
                        buffers[sp], mapping, defined_link_refs=collect_link_ref_labels(sscan), filename=sp.name, placeholder_warnings=placeholder_warnings
                    )
                    updated_supps.append(sp.name)

                cites_result = {
                    "mapping": {str(k): v for k, v in mapping.items()},
                    "updated_supplements": updated_supps,
                    "skipped_independent_bib_supplements": skipped_indep_supps,
                    "skipped_optout_supplements": skipped_optout_supps,
                    "placeholder_citation_warnings": placeholder_warnings,
                }

    # --- 2. Guarded Supplementary Notes & Supplementary Tables ---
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
        if plan["status"] == "remap" and fam_changed:
            for p in [draft_path] + supp_paths:
                before_txt = buffers[p]
                after_txt, did_reorder = _rewrite_display_family_in_text(
                    before_txt,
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

    external_sync_warnings = _scan_external_artifact_refs(
        draft_path, supp_paths, buffers, changed_tables, changed_notes
    )

    if not args.dry_run:
        for path, content in buffers.items():
            if content != original_buffers.get(path):
                out_content = content.replace("\r\n", "\n").replace("\n", "\r\n") if file_crlf.get(path) else content
                write_text_atomic(path, out_content)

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
        lines.append(f"  Citations remapped: {len(mapping)} entries.")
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
        else:
            lines.append(f"  Supplementary Notes: {notes_result['status']} (0 changes).")
    if tables_result is not None:
        if changed_tables:
            pairs = ", ".join(f"{k}->{v}" for k, v in sorted(changed_tables.items()))
            lines.append(f"  Supplementary Tables remapped ({pairs}); files={tables_result['updated_files']}.")
        else:
            lines.append(f"  Supplementary Tables: {tables_result['status']} (0 changes).")
    for ew in external_sync_warnings:
        lines.append(f"  [WARN] {ew}")
    emit(result, args.json, lines)
    return 0
