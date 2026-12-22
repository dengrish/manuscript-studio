"""Comparing the revised argument, its evidence and independent reader responses."""
from __future__ import annotations

from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
import re

import ms_comprehension as story
import ms_contribution as advance
import ms_manuscript as article
from ms_adjudication import exact, fields, refs, require, text
from ms_clarity import sections
from ms_core import collect_link_ref_labels, read_text_utf8, scan_markdown, visible_link_text
from ms_manuscript import _extract_numeric_tokens, meaning_change_records, numeric_view
from ms_transfers import _literal, _rendered, protection_status, visible_paragraphs, visible_quote

SIDES = ("previous","current")
FRESH = (*advance.OPENINGS, "whole1", "whole2")


def _interpolate(source, ledger):
    """Check a plain scalar-substitution build. Never execute a template or custom formatter."""
    tokens = article._extract_template_placeholders(source)
    if not tokens:
        return source
    require(ledger is not None, "A Markdown render needs the tracked numbers.json bindings.")
    # A key with indistinguishable literal and active uses needs an independent build check.
    raw = Counter(article.TEMPLATE_TOKEN_RE.findall(source))
    require(all(raw[t] == n for t, n in tokens.items()),
            "Ambiguous literal/template occurrences in the proposed Markdown render.")
    values = {}
    for token, (key, kind, value) in article._format_bindings(ledger, set(tokens)).items():
        spec = token[2:-2][len(key):].removeprefix(":")
        # A supplied width or precision must not be able to allocate an arbitrary buffer.
        require(len(spec) <= 32 and all(len(n) <= 3 for n in re.findall(r"\d+", spec)),
                "Unsupported field width in the proposed Markdown render.")
        if kind is Decimal:
            value = Decimal(value)
            require(abs(value.adjusted()) <= 8192, "Unsupported scale in the proposed Markdown render.")
        values[token] = format(value, spec)
    return article.TEMPLATE_TOKEN_RE.sub(lambda m: values.get(m[0], m[0]), source)


def render_map(files, key="path"):
    """Match tracked Markdown renders to their exact template and bindings on one side."""
    present = [f for f in files if f.get(key) and Path(f[key]).is_file()]
    companions = [f for f in present if f["role"] == "companion"]
    renders = [f for f in companions if Path(f["path"]).suffix.casefold() in (".md", ".markdown")]
    ledgers = [f for f in companions if Path(f["path"]).name.casefold() == "numbers.json"]
    matched = {}
    for row in present:
        path = Path(row["path"])
        if (row["role"] not in ("main", "supplement") or not renders
                or not path.name.casefold().endswith(".template.md")):
            continue
        target = path.with_suffix("").with_suffix(".md")
        named = [f for f in renders if Path(f["path"]) == target]
        nearby = [f for f in ledgers if Path(f["path"]).parent == path.parent] or ledgers
        ledger = Path(nearby[0][key]) if len(nearby) == 1 else None
        try:
            expected = _interpolate(read_text_utf8(Path(row[key])), ledger)
        except (ValueError, ArithmeticError) as error:
            if named:
                raise ValueError(f"{row['id']}: cannot verify the Markdown render. {error}") from error
            continue  # An unrelated companion does not qualify as a render.
        matches = [f["id"] for f in named or renders if read_text_utf8(Path(f[key])) == expected]
        require(not named or matches, f"{row['id']}: stale Markdown render. Rebuild from the tracked template and bindings.")
        require(len(matches) <= 1 and (not matches or matches[0] not in matched.values()),
                "Ambiguous Markdown render. Use one distinct named companion per template.")
        if matches:
            matched[row["id"]] = matches[0]
    return matched


def inventory(files, key):
    """Use both unique body anchors and headings. Leave ambiguous counterparts explicit."""
    prose = [dict(f,path=f[key]) for f in files if f["role"] in ("main","supplement") and f[key] and Path(f[key]).is_file()]
    raw = {f["id"]: read_text_utf8(Path(f["path"])) for f in prose}
    docs = {tag: scan_markdown(source)[0] for tag, source in raw.items()}
    definitions = {tag: collect_link_ref_labels(lines) for tag,lines in docs.items()}
    items = {}
    for start, unit in sections(prose).items():
        source = docs[unit["source"]]
        body = []
        for i in unit["content"]:
            line = source[i-1]
            value = (line.text if line.is_listing else
                     visible_link_text(line.numeric_text, definitions[unit["source"]]))
            body.append(" ".join(value.casefold().split()))
        # Match a moved paragraph even if it was reflowed. Keep the line anchors
        # as well for a split, a merged paragraph or a fenced listing.
        paragraphs = visible_paragraphs(raw[unit["source"]], lines=set(unit["content"]), scanned=source)
        heading = " ".join(unit["title"].casefold().split())
        anchors = {("body"," ".join(body))}
        anchors.update(("line",line) for line in body if len(line.split()) >= 5)
        anchors.update(("line",p.casefold()) for p in paragraphs if len(p.split()) >= 5)
        if heading!="opening text":
            anchors.add(("heading",heading))
        items[f"{start}-{unit['end']}"] = anchors
    for f in files:
        asset = f["role"] == "figure" or (f["role"] == "companion" and f.get("reader") is True)
        if asset and f[key] and Path(f[key]).is_file():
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


def _reader_prose(files, key):
    """Align the same manuscript components on both sides, including additions/removals."""
    renders = render_map(files, key)
    paths = {f["id"]: f.get(key) for f in files}
    prose = {}
    for f in files:
        if f["role"] in ("main", "supplement"):
            tag = renders.get(f["id"], f["id"])
            path = paths[tag]
            prose[tag] = read_text_utf8(Path(path)) if path and Path(path).is_file() else ""
    return prose


def _locations(blocks, needle, *, quote=None):
    """Match full operands and check the literal spelling at the same occurrence."""
    if not needle or "\x00" in needle:
        return
    left = r"(?<!\w)" if quote and needle[0].isalnum() else ""
    right = r"(?!\w)" if quote and needle[-1].isalnum() else ""
    pattern = re.compile(left + "(?=" + re.escape(needle) + right + ")")
    for number, (block, literals, placeholders, raw) in enumerate(blocks):
        if needle not in block:
            continue
        check_spelling = quote and (needle != quote or raw != block)
        if check_spelling:
            # One projected form keeps the source emphasis and the other folds
            # it. A hidden 1e-3 cannot borrow the spelling of a visible 1 × 10⁻³.
            ends = set()
            for line in {raw, _rendered(raw)}:
                start = line.find(quote)
                while start >= 0:
                    ends.add(len(numeric_view(line[:start+len(quote)])))
                    start = line.find(quote, start+1)
        for m in pattern.finditer(block):
            start, end = m.start(), m.start()+len(needle)
            if check_spelling and end not in ends:
                continue
            if any(a < start < b or a < end < b for _,a,b in (*literals, *placeholders)):
                continue
            yield number, start, end


def _blocks(source):
    raw = article.numeric_blocks(source, normalize=False)
    return [(line, list(article.numeric_occurrences(line)),
             [(m[0],m.start(),m.end()) for m in article.TEMPLATE_TOKEN_RE.finditer(line)],
             " ".join(original.split()))
            for line, original in zip(article.numeric_blocks(source), raw)]


def material(plan, bundle, retired):
    """Freeze each cue with its file and exact occurrence, even across repeated operands."""
    old, new = [_reader_prose(plan["files"], key) for key in ("old", "path")]
    missing = protection_status(bundle.get("protected",[]), next(iter(new.values())))
    records = meaning_change_records(list(old.values()), list(new.values()))
    tasks = {"change-"+str(i):v for i,v in enumerate(records,1)}
    operands = {tag:records[description] for tag,description in tasks.items()}
    for side, prose in (("before",old), ("after",new)):
        ids = list(prose)
        indexed = {}
        for record in operands.values():
            for source in record[side+"_sources"]:
                tag = ids[source["doc"]]
                if tag not in indexed:
                    indexed[tag] = _blocks(prose[tag])
                blocks = indexed[tag]
                block, start, end = source["block"], source["start"], source["end"]
                excerpt = blocks[block][0][start:end]
                matches = list(_locations(blocks, excerpt))
                require((block,start,end) in matches, f"{tag}: ambiguous automatic number boundary.")
                source.update(file=tag, excerpt=excerpt, occurrence=matches.index((block,start,end))+1)
    for cid, values in bundle.get("quantities",{}).items():
        for i, item in enumerate(values,1):
            tasks[f"{cid}.{i}"] = item
    return dict(numeric=tasks, numeric_operands=operands, protected=missing, retired=retired,
                figure=[f["id"] for f in plan["files"] if f["role"]=="figure" and Path(f["path"]).is_file()])


def _numeric_quotation(source, quote):
    """Check a logged measurement in the same context as an audit quotation."""
    try:
        _quoted_span(source, {"file":"log", "quote":quote}, "Source", False, {})
    except ValueError:
        return False
    return True


def _quoted_span(source, item, tag, automatic, index):
    """Select a complete measured span in the full document. Never retokenize a bare digit."""
    quote = item["quote"]
    file = getattr(source, "file", item["file"])
    markdown = getattr(source, "markdown", source)
    if file not in index:
        index[file] = _blocks(markdown)
    blocks = index[file]
    quote = " ".join(quote.split())
    places = list(_locations(blocks, numeric_view(quote), quote=quote))
    require(places, tag+": include a measured value in the visible revised comparison.")
    selected = item.get("occurrence", 1 if len(places) == 1 else None)
    require(type(selected) is int and 1 <= selected <= len(places),
            tag+": give a unique revised comparison or a one-based occurrence of the quote.")
    block, start, end = places[selected-1]
    _, literals, placeholders, _ = blocks[block]
    found = {(file,block,a,b): value for value,a,b in literals if start <= a and b <= end}
    placeholder = automatic and any(start <= a and b <= end for _,a,b in placeholders)
    require(found or placeholder, tag+": include a measured value in the quotation.")
    return found, (file,block,start,end)


def _verify_numeric(tag, row, evidence, documents, index):
    quotations = row.get("quotes", [row])
    require(isinstance(quotations, list) and quotations and
            ("quotes" not in row or not {"quote","file"}.intersection(row)),
            tag+": supply file and quote or a nonempty quotes list.")
    original = evidence["numeric"][tag]
    automatic = not isinstance(original, dict)
    positions, values, visual = [], {}, Counter()
    for item in quotations:
        fields(item, ("file","quote"), tag+" check the revised comparison")
        if documents is None:  # Prior sealed round, whose text may since have been revised.
            continue
        source = documents.get(item["file"])
        require(source is not None, tag+": unknown or missing revised source.")
        if isinstance(source,str):
            found, position = _quoted_span(source, item, tag, automatic, index)
            values.update(found)
            positions.append(position)
        else:
            fields(item, ("visual_check",), tag+" rendered figure")
            found = _extract_numeric_tokens(item["quote"])
            require(found, tag+": include a measured value in the quotation.")
            visual.update(found)
    if documents is None:
        return
    if not automatic:
        if row["status"]=="preserved":
            expected = _extract_numeric_tokens(original["value"])
            require(expected and not (expected-Counter(values.values())-visual),
                    tag+": cited text omits the original value. Justify and approve a correction.")
        return
    operands = evidence.get("numeric_operands",{}).get(tag)
    require(operands and operands.get("after_sources") and len(operands["after_sources"]) == len(operands["after"]),
            tag+": legacy alert without revised source locations. Reopen this comparison from its snapshot.")
    for cue, target in zip(operands["after"], operands["after_sources"]):
        file = target["file"]
        locations = list(_locations(index.get(file, []), target["excerpt"]))
        n = target["occurrence"]
        message = tag+": quote the revised comparison in "+file+" including "+str(cue)+"."
        require(0 < n <= len(locations), message)
        block, start, end = locations[n-1]
        require(any(f == file and b == block and a <= start and end <= z for f,b,a,z in positions), message)
    if row["status"]=="preserved":
        fields(row, ("false_positive",), tag+" explain why the automatic cue is a false alarm")


def audit(decision, evidence, unmatched, documents=None):
    """Verify what can be checked mechanically. Scientific meaning needs a source reviewer."""
    problems = []
    if unmatched:
        fields(decision, ("counterparts",), "Explain the unresolved counterparts, additions and removals")
    checks = decision.get("numeric",{})
    exact(checks, evidence["numeric"], "Reconcile every consequential value and automatic alert")
    index = {}
    for tag, row in checks.items():
        fields(row, ("evidence","meaning","location"), tag)
        state = row.get("status")
        require(state in ("preserved","corrected","withdrawn","hold"), tag+": check numerical meaning.")
        if state=="hold":
            problems.append(tag)
        if state in ("corrected","withdrawn"):
            fields(row, ("approval",), tag+" change authority")
        # A declaration that the old result was withdrawn cannot erase the
        # surviving revised operands. Genuine removals have no such obligation.
        original = evidence["numeric"][tag]
        live_alert = documents is not None and not isinstance(original,dict)
        if state=="withdrawn" and documents and isinstance(original,dict) and original.get("source_quote"):
            statement = visible_quote(original["source_quote"])
            if len(statement.split()) >= 2:
                pattern = _literal(statement)
                require(not any(isinstance(source,str) and pattern.search(source) for source in documents.values()),
                        tag+": the logged result is still visible. Check it as preserved or corrected.")
        if state in ("preserved","corrected") or (state=="withdrawn" and live_alert):
            _verify_numeric(tag, row, evidence, documents, index)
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


class _VisibleSource(str):
    """Keep verbatim Markdown for contextual number scans, separate from visible prose anchors."""
    def __new__(cls, tag, markdown):
        obj = super().__new__(cls, "\n\n".join(visible_paragraphs(markdown)))
        obj.file = tag
        obj.markdown = markdown
        return obj


def visible_sources(files):
    """Keep ledger data private. Only content-verified Markdown renders can stand in for templates."""
    renders = render_map(files)
    sources = {}
    for f in files:
        tag = f["id"]
        if not Path(f["path"]).is_file():
            continue
        if f["role"] == "figure":
            sources[tag] = True
        elif ((f["role"] in ("main","supplement") and tag not in renders)
              or tag in renders.values()):
            sources[tag] = _VisibleSource(tag, read_text_utf8(Path(f["path"])))
    for template, render in renders.items():
        sources[template] = sources[render]
    return sources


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
