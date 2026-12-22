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
from ms_transfers import (_literal, _rendered, evidence_text, protection_status, visible_paragraphs,
                          visible_quote)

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
    units = sections(prose, allow_empty=True)
    covered = defaultdict(set)
    for start, unit in units.items():
        covered[unit["source"]].update(range(unit["start"], unit["end"]+1))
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
    # Clarity omits navigation-only headings and bibliographies. Give each
    # remaining visible run a locator, preserving document and line order.
    from itertools import groupby
    from ms_clarity import readable
    from ms_core import iter_images
    for tag, lines in docs.items():
        images = {n for n, _, _ in iter_images(lines)}
        for assigned, run in groupby(lines, key=lambda row: row.lineno in covered[tag]):
            if assigned:
                continue
            gap = [row for row in run if not (row.in_frontmatter or row.in_definition or row.in_comment)
                   and (readable(row) or row.lineno in images)]
            if gap:
                items[f"{tag}.L{gap[0].lineno}-{gap[-1].lineno}"] = {
                    ("body", " ".join(row.numeric_text.casefold().strip() for row in gap))}
        require(any(loc.startswith(tag+".L") for loc in items),
                tag+": no readable comparison material. Verify the reader-facing file.")
    order = {tag:i for i,tag in enumerate(docs)}
    def location(pair):
        tag, span = pair[0].split(".L")
        return order[tag], int(span.split("-")[0])
    items = dict(sorted(items.items(), key=location))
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


def initial_holds(review, claims, approved, verified):
    """Keep live holds even if the only revised material belongs to another file."""
    causes = defaultdict(list)
    for group in ("unresolved", "dropped"):
        for key in approved[group]:
            if key.startswith(("challenge:", "claim:")):
                reason = approved.get("scientific_reasons", {}).get(key)
                causes[key.split(":")[1]].append(group+" "+key+(" — "+reason if reason else ""))
    holds = {}
    for key, issue in approved.get("unresolved_objections", {}).items():
        if not issue["claims"]:
            holds[key] = dict(blocks=[], examples=[], statement="", reasons=[issue["reason"]],
                              counterevidence="Unmapped review finding. Establish its scope.")
        for cid in issue["claims"]:
            causes[cid].append(key+" — "+issue["reason"])
    blocked = (set(claims) - set(verified)) | set(causes)
    source = {}
    for cid in sorted(blocked):
        row = claims[cid]
        blocks = [b for b in row["blocks"] if review["blocks"][b]["tier"] in ("main","supplement")]
        if blocks:
            reasons = list(causes[cid])
            reasons.extend("depends on "+v for v in row.get("depends", []) if v in blocked)
            examples = []
            for block in blocks:
                file, interval = block.split(".")
                if file not in source:
                    path = next(f["path"] for f in review.get("sources", []) if f["id"] == file)
                    source[file] = read_text_utf8(Path(path)).splitlines()
                start, end = map(int, interval.split("-"))
                examples.append(visible_quote("\n".join(source[file][start-1:end])))
            holds[cid] = dict(blocks=blocks, examples=examples, statement=row["statement"],
                              reasons=reasons or ["not verified for scientific use"],
                              counterevidence=row.get("counterevidence", ""))
    return holds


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
    result = dict(numeric=tasks, numeric_operands=operands, protected=missing, retired=retired,
                  figure=[f["id"] for f in plan["files"] if f["role"]=="figure" and Path(f["path"]).is_file()])
    if plan.get("approval_version") == 1:
        result.update(approval_version=1, holds=bundle.get("holds", {}))
        graph = plan.get("position", {}).get("graph", {})
        result["retired_statements"] = {cid:graph[cid]["statement"] for cid in retired
                                        if text(graph.get(cid, {}).get("statement"))}
    return result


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


def _link(between):
    """Keep the operands of an explicit comparison together, in reading order."""
    joiner = between.strip().casefold()
    if joiner in ("/", "⁄", "of", "out of", "in", "among") or re.fullmatch(
            r"[\w -]{1,48} (?:out of|of|among|in)", joiner):
        return "ratio"
    if joiner in ("–", "-", "to"):
        return "range"
    if joiner in (":", "+", "×", "÷", "±", "*", ",", "versus", "vs", "vs."):
        return joiner
    return ""


def _signatures(blocks, values, position=None):
    """Scientific cues in the *whole block* even if only bare digits were quoted."""
    for i, (block, literals, _, _) in enumerate(blocks):
        if position and position[1] != i:
            continue
        windows = []
        width = len(values)
        for j in range(len(literals)-width+1):
            part = literals[j:j+width]
            if [x[0] for x in part] != values:
                continue
            if not position or position[2] <= part[0][1] and part[-1][2] <= position[3]:
                windows.append((j, part))
        if not windows:
            continue
        units = {a:cue[-1] for cue,a,_ in article._block_cues(block) if cue[0]=="unit"}
        for j, part in windows:
            signature = []
            for k, (_, a, b) in enumerate(part, j):
                prefix, suffix = block[max(0,a-80):a], block[b:b+80]
                op = re.search(r"("+article._RELATION+r")\s*$", prefix)
                right = re.match(r"\s*("+article._RELATION+r")", suffix)
                unit = units.get(a, "none")
                extra = re.match(r"\s*(‰|‱|fold\b|percentage points?\b)", suffix)
                statistic = article._ESTIMATE.search(prefix)
                label = article._CONTEXT.search(prefix)
                # Bind compact assignments, not arbitrary subjects of a prose sentence.
                name = (label["label"].casefold() if label and op else "")
                before = _link(block[literals[k-1][2]:a]) if k else ""
                after = _link(block[b:literals[k+1][1]]) if k+1 < len(literals) else ""
                if k == j:
                    before = "of "+literals[k-1][0] if before=="ratio" else ""
                if k == j+width-1:
                    after = "of "+literals[k+1][0] if after=="ratio" else ""
                signature.append((op[1] if op else "", right[1] if right else "",
                                  unit if unit != "none" else extra[1] if extra else "",
                                  statistic[1].casefold() if statistic else "", name,
                                  before, after))
            yield tuple(signature)


def _registered(tag, item):
    values = []
    _extract_numeric_tokens(item["value"], order=values)
    message = tag+": register one ordered measurement, with its sign, comparison, units and denominator."
    require(values, message)
    patterns = set(_signatures(_blocks(item["value"]), values))
    require(len(patterns)==1, message)
    pattern = patterns.pop()
    # Units can live in their own register field. Interpret a recognized physical
    # unit only for scalar values, never a free-form description of the outcome.
    if len(values)==1 and not values[0].endswith("%") and text(item.get("unit")):
        normalized = numeric_view("1 "+item["unit"])
        if article._UNIT.fullmatch(normalized[1:]):
            unit = next(c[-1] for c,_,_ in article._block_cues(normalized) if c[0]=="unit")
            require(pattern[0][2] in ("", unit), tag+": registered value and unit conflict.")
            pattern = (pattern[0][:2]+(unit,)+pattern[0][3:],)
    if item.get("source_quote"):
        # A scalar register may put the unit or inequality only in the source
        # passage. Keep those cues for the later manuscript or figure comparison.
        options = set(_signatures(_blocks(evidence_text(item["source_quote"])), values))
        options = {s for s in options if all(not a or a==b for x,y in zip(pattern,s) for a,b in zip(x,y))}
        require(len(options)==1, tag+": value and logged source_quote disagree or are ambiguous. "
                "Quote the complete comparison, including the unit and ordered operands.")
        pattern = options.pop()
    return values, pattern


def check_measurement(tag, item, finding, blocks, position):
    """Check the register against the cited log occurrence and the finding, if numerical."""
    values, pattern = _registered(tag, item)
    require(pattern in _signatures(blocks, values, position),
            tag+": source_quote must include the complete logged comparison, unit and ordered operands.")
    if not (Counter(values) - _extract_numeric_tokens(finding)):
        require(pattern in _signatures(_blocks(evidence_text(finding)), values),
                tag+": finding changes the logged comparison, unit, statistic or ordered operands.")


def _verify_numeric(tag, row, evidence, documents, index):
    quotations = row.get("quotes", [row])
    require(isinstance(quotations, list) and quotations and
            ("quotes" not in row or not {"quote","file"}.intersection(row)),
            tag+": supply file and quote or a nonempty quotes list.")
    original = evidence["numeric"][tag]
    automatic = not isinstance(original, dict)
    positions, values, visual = [], {}, Counter()
    measured = not automatic and evidence.get("approval_version") == 1
    contexts = []
    for item in quotations:
        fields(item, ("file","quote"), tag+" check the revised comparison")
        if documents is None:  # Prior sealed round, whose text may since have been revised.
            continue
        source = documents.get(item["file"])
        require(source is not None, tag+": unknown or missing revised source.")
        if isinstance(source,str):
            if measured:
                # Keep the automatic-alert index in the original document coordinate system.
                cache = index.setdefault(("registered", item["file"]), {})
                if not cache:
                    cache["text"] = evidence_text(getattr(source, "markdown", source))
                    cache["index"] = {}
                masked, local = cache["text"], cache["index"]
                found, position = _quoted_span(masked, item, tag, automatic, local)
                contexts.append((local[position[0]], position))
            else:
                found, position = _quoted_span(source, item, tag, automatic, index)
            values.update(found)
            positions.append(position)
        else:
            fields(item, ("visual_check",), tag+" rendered figure")
            found = _extract_numeric_tokens(item["quote"])
            require(found, tag+": include a measured value in the quotation.")
            visual.update(found)
            if measured:
                contexts.append((_blocks(evidence_text(item["quote"])), None))
    if documents is None:
        return
    if not automatic:
        if row["status"]=="preserved":
            expected = _extract_numeric_tokens(original["value"])
            require(expected and not (expected-Counter(values.values())-visual),
                    tag+": cited text omits the original value. Justify and approve a correction.")
            if measured:
                numbers, pattern = _registered(tag, original)
                require(any(pattern in _signatures(blocks, numbers, position) for blocks,position in contexts),
                        tag+": preserve the comparison, units, statistic and ordered operands together "
                        "in one passage, or justify and approve a correction.")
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


def _hold_audit(decision, evidence, documents):
    """Track unresolved original claims separately from new experimental retirements."""
    from ms_adjudication import copied_claims

    held = dict(evidence.get("holds", {}))
    rows = decision.get("holds", {})
    exact(rows, held, "Resolve each scientific hold from the original review")
    rows = dict(rows)
    # A retired assertion may be quoted solely to explain its correction.
    # Apply the same visible-context rule to this explicitly identified use.
    retired = decision.get("retirements", {})
    for tag, statement in evidence.get("retired_statements", {}).items():
        if isinstance(retired,dict) and isinstance(retired.get(tag),dict) and retired[tag].get("status")=="context":
            key = "retired:"+tag
            held[key] = dict(statement=statement)
            rows[key] = dict(retired[tag], status="qualified")
    problems = []
    for tag, row in rows.items():
        fields(row, ("reason","search","approval"), tag+" check every original and revised occurrence")
        status = row.get("status")
        require(status in ("removed","corrected","qualified","supported","hold"),
                tag+": account for the original scientific hold.")
        if status=="hold":
            problems.append(tag)
            continue
        if status!="removed":
            fields(row, ("file","quote","evidence"), tag+" justify the new disposition")
        if status=="qualified":
            fields(row, ("qualifier",), tag+" give the visible qualification")
        if documents is None:
            continue
        paragraphs = [p for doc in documents.values() if isinstance(doc,str) for p in doc.split("\n\n")]
        repeats = [p for p in paragraphs if copied_claims(p, {tag:held[tag]})]
        if status in ("removed","corrected"):
            require(not repeats, tag+": the held statement remains visible. Qualify or substantiate it.")
            # A claim matrix may only paraphrase the source. Flag an entirely
            # unchanged set of passages even if there is no literal statement.
            examples = [x for x in held[tag].get("examples", []) if len(x.split()) >= 2]
            require(not examples or not all(any(_literal(x).search(p) for p in paragraphs) for x in examples),
                    tag+": original passages remain visible. Audit the retained claim.")
        if status=="removed":
            continue
        source = documents.get(row["file"])
        quote = visible_quote(row["quote"])
        require(isinstance(source,str) and len(quote.split())>=2 and _literal(quote).search(source),
                tag+": quote the visible revised claim.")
        cited = [p for p in source.split("\n\n") if _literal(quote).search(p)]
        require(not repeats or any(p in repeats for p in cited),
                tag+": locate the retained statement at its actual occurrence.")
        if status=="qualified":
            limit = visible_quote(row["qualifier"])
            require(len(limit.split())>=2 and limit not in quote and quote not in limit and
                    all(_literal(limit).search(p) for p in cited + repeats),
                    tag+": qualify each retained occurrence in its own paragraph.")
    return problems


def audit(decision, evidence, unmatched, documents=None):
    """Verify what can be checked mechanically. Scientific meaning needs a source reviewer."""
    problems = _hold_audit(decision, evidence, documents) if evidence.get("approval_version")==1 else []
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
            context = (key=="retirements" and evidence.get("approval_version")==1 and
                       tag in evidence.get("retired_statements", {}) and item.get("status")=="context")
            require(context or item.get("status") in ("removed","hold"), tag+": verify withdrawal or hold.")
            if item["status"]=="hold":
                problems.append(tag)
            elif not context and key=="retirements" and documents and tag in evidence.get("retired_statements", {}):
                from ms_adjudication import copied_claims
                claim = {tag:dict(statement=evidence["retired_statements"][tag])}
                require(not any(copied_claims(p, claim) for doc in documents.values() if isinstance(doc,str)
                                for p in doc.split("\n\n")),
                        tag+": retired statement still visible. Remove the assertion or hold the release.")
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


def opening_material(roster, reference, first):
    """Derive and freeze the opening actually available in the revised reader packet."""
    manual = reference.get("openings", {})
    require(isinstance(manual, dict) and manual.keys() <= set(advance.OPENINGS),
            "Use openings only for title, abstract and figure source ranges.")
    source = next((f for f in roster if f["role"]=="main"), None)
    if not source:
        require(not manual, "Verify opening ranges in a reader-facing main Markdown file.")
        return {stage:dict(unavailable="No verified main Markdown render.") for stage in advance.OPENINGS}
    main = read_text_utf8(Path(source["path"]))
    scope = dict(dispatch_version=4, sections=sections([source], allow_empty=True))
    detected = advance.detected_openings(scope, main)
    lines = main.splitlines()
    result = {}
    for stage in advance.OPENINGS:
        kind = "caption" if stage=="figure" and first else "text"
        if stage in manual:
            row = manual[stage]
            if isinstance(row, dict) and "unavailable" in row:
                exact(row, ("unavailable",), stage+" unavailable opening")
                fields(row, ("unavailable",), stage+" unavailable opening")
                result[stage] = dict(row)
                continue
            exact(row, (kind, "lines", "confirmed"), stage+" revised opening")
            fields(row, (kind, "confirmed"), stage+" revised opening")
            item = dict(row)
        elif stage in detected and (stage!="figure" or first):
            start, end = detected[stage]
            item = {kind:"\n".join(lines[start-1:end]).strip()}
        elif (stage=="figure" and not first and stage not in detected
              and not any(f["role"]=="figure" for f in roster)):
            item = dict(absent="No detected or declared first display.")
        else:
            item = dict(unavailable="Supply and verify this opening before a complete retest.")
        if kind=="caption" and kind in item:
            item["source"] = first
        result[stage] = item
    advance.opening_sources(scope, result, main)
    return result


def reader_jobs(answers, gate, figure, *, openings=None):
    """Reapply the opening, connected account, contribution and recall contracts."""
    require(isinstance(answers,dict) and answers.keys()<=set(FRESH),"Unexpected retest role.")
    jobs = []
    for tag, response in answers.items():
        require(response.get("gate")==gate,tag+": stale retest.")
        if tag=="figure" and "absent" in response:
            exact(response, ("gate","absent"), "Absent figure")
            require(not figure and text(response["absent"]) and
                    (openings is None or "absent" in openings["figure"]), "Verify the absent figure.")
            continue
        fields(response, ("agent",), tag+" reader")
        require(response["agent"]==response["agent"].strip(),tag+": supply a clean identity.")
        require(response.get("history") in ("unseen","exposed"),tag+": declare prior access.")
        job = dict(id=tag, worker=response["agent"])
        if tag in advance.OPENINGS:
            job["opening_read"] = dict(stage=tag)
            if openings is not None:
                item = openings[tag]
                job["opening_material"] = visible_quote(item.get("text", item.get("caption", "")))
        else:
            job.update(whole_read=True,after_account=True)
            story.validate_reader(job,response)
        advance.validate_reader(job,response,openings)
        if tag=="figure" and response["opening"]["complete"]:
            shown = response["opening"].get("rendered")
            if openings is not None:
                require(shown==openings[tag].get("source"), "Identify the revised figure shown to the reader.")
            elif figure:
                require(shown in figure, "Identify the revised figure shown to the reader.")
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
            if row["verdict"]=="pass":
                if main is not None:
                    require(row["basis"] in main, key+": cite a verbatim anchor in the revised main text.")
                if "opening_material" in job:
                    require(re.search(r"\w", row["basis"]) and _literal(row["basis"]).search(job["opening_material"]),
                            key+": cite a visible phrase from this revised opening.")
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
