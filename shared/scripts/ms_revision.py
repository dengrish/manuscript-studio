"""Comparing the revised argument, its evidence and independent reader responses."""
from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
import re

import ms_comprehension as story
import ms_contribution as advance
from ms_adjudication import exact, fields, refs, require, text
from ms_clarity import sections
from ms_core import read_text_utf8, scan_markdown
from ms_manuscript import _VALUE, _extract_numeric_tokens, meaning_change_records, number_contexts, numeric_view
from ms_transfers import protection_status, visible_paragraphs

SIDES = ("previous","current")
FRESH = (*advance.OPENINGS, "whole1", "whole2")


def inventory(files, key):
    """Use both unique body anchors and headings. Leave ambiguous counterparts explicit."""
    prose = [dict(f,path=f[key]) for f in files if f["role"] in ("main","supplement") and f[key] and Path(f[key]).is_file()]
    docs = {f["id"]: scan_markdown(read_text_utf8(Path(f["path"])))[0] for f in prose}
    items = {}
    for start, unit in sections(prose).items():
        source = docs[unit["source"]]
        body = [" ".join(source[i-1].prose_text.casefold().split()) for i in unit["content"]]
        heading = " ".join(unit["title"].casefold().split())
        anchors = {("body"," ".join(body))}
        anchors.update(("line",line) for line in body if len(line.split()) >= 5)
        if heading!="opening text":
            anchors.add(("heading",heading))
        items[f"{start}-{unit['end']}"] = anchors
    for f in files:
        if f["role"] in ("figure","companion") and f[key] and Path(f[key]).is_file():
            items[f["id"]] = {("asset",f["id"])}
    return items


def counterparts(sides, overrides):
    """Allocate connected counterparts together. Explicit mappings take precedence."""
    require(isinstance(overrides,list), "Supply a list of section mappings.")
    free = {k:set(sides[k]) for k in SIDES}
    groups = []
    for group in overrides:
        fields(group, ("reason",), "Section mapping")
        for key in SIDES:
            refs(group.get(key),free[key],"Unrecognised or repeated "+key+" section",optional=True)
            free[key].difference_update(group[key])
        require(any(group[k] for k in SIDES),"Empty section mapping.")
        groups.append({k:group[k] for k in (*SIDES,"reason")})
    by_anchor = defaultdict(lambda: defaultdict(list))
    for k in SIDES:
        for unit in free[k]:
            for anchor in sides[k][unit]:
                by_anchor[anchor][k].append((k,unit))
    edges = defaultdict(set)
    conflicts = set()
    for kind in ("body","line","heading","asset"):
        for (category,_), nodes in by_anchor.items():
            if kind!=category or not all(len(nodes[k])==1 for k in SIDES):
                continue
            left,right = [nodes[k][0] for k in SIDES]
            if kind=="heading" and (edges[left] - {right} or edges[right] - {left}):
                # A moved quotation can point to a different section than its heading.
                # Preserve both hypotheses for the same reader and require adjudication.
                conflicts.update((left, right))
            edges[left].add(right)
            edges[right].add(left)
    for side in SIDES:
        for item in sides[side]:
            if item not in free[side] or (side,item) not in edges:
                continue
            pending, members = [(side,item)], set()
            while pending:
                node = pending.pop()
                if node in members:
                    continue
                members.add(node)
                free[node[0]].remove(node[1])
                pending.extend(edges[node])
            component = {k:[u for u in sides[k] if (k,u) in members] for k in SIDES}
            if members & conflicts:
                component.update(unmatched=True, conflict=True)
            groups.append(component)
    if any(free.values()):
        # One reader sees all unidentified additions/omissions. Never zip by position.
        groups.append(dict(unmatched=True, **{k:[u for u in sides[k] if u in free[k]] for k in SIDES}))
    return groups


def material(plan, bundle, retired):
    """Keep only cues and exact audit obligations in the private checkpoint."""
    prose = {}
    for side, key in zip(SIDES,("old","path")):
        prose[side] = [read_text_utf8(Path(f[key])) for f in plan["files"]
                       if f["role"] in ("main","supplement") and f[key] and Path(f[key]).is_file()]
    main = read_text_utf8(Path(plan["files"][0]["path"]))
    missing = protection_status(bundle.get("protected",[]), main)
    records = meaning_change_records(*prose.values())
    tasks = {"change-"+str(i):v for i,v in enumerate(records,1)}
    operands = {tag:records[description] for tag,description in tasks.items()}
    for cid, values in bundle.get("quantities",{}).items():
        for i, item in enumerate(values,1):
            tasks[f"{cid}.{i}"] = item
    return dict(numeric=tasks, numeric_operands=operands, protected=missing, retired=retired,
                figure=[f["id"] for f in plan["files"] if f["role"]=="figure" and Path(f["path"]).is_file()])


def _numeric_quotation(source, quote):
    """Match a visible excerpt without allowing a cut through a signed number or percentage."""
    source = re.sub(r"(!?\[[^\]]*\])\([^)]+\)", r"\1", source)
    source = re.sub(r"https?://\S+", " ", source)
    if quote not in source:
        return False
    # Compare token boundaries after exposing markup (e.g. − **12** is a single value).
    visible, needle = numeric_view(source), numeric_view(quote)
    if not needle:
        return False
    interior = {i for m in re.finditer(_VALUE, visible, re.I) for i in range(m.start()+1, m.end())}
    # Do not let a fragment of an identifier (or group name) stand in for the value or entity.
    pattern = (r"(?<!\w)" if needle[0].isalnum() else "") + re.escape(needle)
    if needle[-1].isalnum():
        pattern += r"(?!\w)"
    return any(m.start() not in interior and m.end() not in interior
               for m in re.finditer(pattern, visible))


def _verify_numeric(tag, row, evidence, documents):
    quotations = row.get("quotes", [row])
    require(isinstance(quotations, list) and quotations and
            ("quotes" not in row or not {"quote","file"}.intersection(row)),
            tag+": supply file and quote or a nonempty quotes list.")
    excerpts, values = [], Counter()
    for item in quotations:
        fields(item, ("file","quote"), tag+" check the revised comparison")
        if documents is None:  # Prior sealed round, whose text may since have been revised.
            continue
        source, quote = documents.get(item["file"]), item["quote"]
        require(source is not None, tag+": unknown or missing revised source.")
        if isinstance(source,str):
            require(_numeric_quotation(source, quote),
                    tag+": locate the complete numeric quotation in visible revised text.")
        else:
            fields(item, ("visual_check",), tag+" rendered figure")
        found = _extract_numeric_tokens(quote)
        require(found, tag+": include a measured value in the quotation.")
        values.update(found)
        excerpts.append(quote)
    if documents is None:
        return
    original = evidence["numeric"][tag]
    if isinstance(original,dict):
        if row["status"]=="preserved":
            expected = _extract_numeric_tokens(original["value"])
            require(expected and not (expected-values),
                    tag+": cited text omits the original value. Justify and approve a correction.")
        return
    # The warning remains a human-readable string. Its revised operands are immutable
    # obligations, including which group now has which value for a possible swap.
    operands = evidence.get("numeric_operands",{}).get(tag)
    require(operands, tag+": legacy alert without operands. Reopen this comparison from its snapshot.")
    cues = number_contexts(excerpts)
    for cue in operands["after"]:
        require(cues[tuple(cue[:-1])][cue[-1]] > 0,
                tag+": quote the revised comparison including "+str(cue)+".")
    if row["status"]=="preserved":
        fields(row, ("false_positive",), tag+" explain why the automatic cue is a false alarm")


def audit(decision, evidence, unmatched, documents=None):
    """Verify what can be checked mechanically. Scientific meaning needs a source reviewer."""
    problems = []
    if unmatched:
        fields(decision, ("counterparts",), "Explain the unresolved counterparts, additions and removals")
    checks = decision.get("numeric",{})
    exact(checks, evidence["numeric"], "Reconcile every consequential value and automatic alert")
    for tag, row in checks.items():
        fields(row, ("evidence","meaning","location"), tag)
        state = row.get("status")
        require(state in ("preserved","corrected","withdrawn","hold"), tag+": check numerical meaning.")
        if state=="hold":
            problems.append(tag)
        if state in ("corrected","withdrawn"):
            fields(row, ("approval",), tag+" change authority")
        if state in ("preserved","corrected"):
            _verify_numeric(tag, row, evidence, documents)
    absent = [k for k,v in evidence["protected"].items() if v=="absent"]
    for k,state in evidence["protected"].items():
        if state=="unqualified":
            problems.append("missing qualifier "+k)
    for key, targets in (("withdrawals",absent),("retirements",evidence["retired"])):
        rows = decision.get(key,{})
        exact(rows,targets,"Account for "+key)
        for tag,item in rows.items():
            fields(item, ("reason","search","approval"), tag+" check prose, figures and companions")
            require(item.get("status") in ("removed","hold"), tag+": verify withdrawal or hold.")
            if item["status"]=="hold":
                problems.append(tag)
    return problems


def visible_sources(files):
    return {f["id"]:("\n\n".join(visible_paragraphs(read_text_utf8(Path(f["path"]))))
                        if f["role"]!="figure" else True) for f in files if f["role"]!="companion" and Path(f["path"]).is_file()}


def reader_jobs(answers, gate, figure):
    """Reapply the opening, connected account, contribution and recall contracts."""
    require(isinstance(answers,dict) and answers.keys()<=set(FRESH),"Unexpected retest role.")
    jobs = []
    for tag, response in answers.items():
        require(response.get("gate")==gate,tag+": stale retest.")
        if tag=="figure" and "absent" in response:
            exact(response, ("gate","absent"), "Absent figure")
            require(not figure and text(response["absent"]), "Verify the absent figure.")
            continue
        fields(response, ("agent",), tag+" reader")
        require(response["agent"]==response["agent"].strip(),tag+": supply a clean identity.")
        require(response.get("history") in ("unseen","exposed"),tag+": declare prior access.")
        job = dict(id=tag, worker=response["agent"])
        if tag in advance.OPENINGS:
            job["opening_read"] = dict(stage=tag)
        else:
            job.update(whole_read=True,after_account=True)
            story.validate_reader(job,response)
        advance.validate_reader(job,response,None)
        if tag=="figure" and figure and response["opening"]["complete"]:
            require(response["opening"].get("rendered") in figure, "Identify the revised figure shown to the reader.")
        jobs.append(job)
    return jobs


def assess(jobs, answers, decision, main):
    """Return all adverse or inconclusive findings even if the auditor wrote pass."""
    grades = decision.get("assessments",{})
    expected = []
    problems = []
    for job in jobs:
        tag = job["id"]
        response = answers[tag]
        if response["history"]!="unseen" or response["exposure"]!="blind":
            problems.append(tag+" exposed")
        if not response["opening" if "opening_read" in job else "readback"]["complete"]:
            problems.append(tag+" incomplete")
        for prefix in (("opening",) if "opening_read" in job else ("comprehension","advance")):
            key = prefix+":"+tag
            expected.append(key)
            row = grades.get(key)
            fields(row, ("basis",), key+" revised evidence")
            if main is not None and row["verdict"]=="pass":
                require(row["basis"] in main, key+": cite a verbatim anchor in the revised main text.")
            if prefix=="comprehension":
                story.validate_check(key,row,response)
            else:
                advance.check(key,row,answers,{})
            if row["verdict"]!="pass":
                problems.append(key)
    exact(grades,expected,"Adjudicate every locked retest")
    if set(answers)!=set(FRESH):
        problems.append("incomplete retest")
    return problems
