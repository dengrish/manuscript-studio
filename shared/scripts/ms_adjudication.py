"""Scientific and editorial checks for schema 2 and later. Validation checks records, not truth."""
from __future__ import annotations

import collections
import html
import re
from graphlib import TopologicalSorter, CycleError


CANDIDATES = ("original", "minimal", "impact", "clarity")
CRITERIA = ("accuracy", "novelty", "logic", "accessibility", "density",
            "memorability", "venue", "evidence")
RISKS = ("standard", "headline", "theorem", "consequential")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def text(value):
    return isinstance(value, str) and bool(value.strip())


def fields(obj, names, name):
    require(isinstance(obj, dict), f"{name}: expected an object.")
    for key in names:
        require(text(obj.get(key)), f"{name}: missing {key}.")


def exact(obj, expected, name):
    require(isinstance(obj, dict) and set(obj) == set(expected),
            f"{name}: need exactly {', '.join(expected)}.")


def refs(values, allowed, name, optional=False):
    require(isinstance(values, list) and (values or optional)
            and all(text(x) and x in allowed for x in values)
            and len(set(values)) == len(values), f"{name}: invalid or missing references.")


def adverse_closure(rows, bad):
    """Propagate loss of support through a frozen prerequisite graph."""
    users = collections.defaultdict(set)
    for cid, row in rows.items():
        for dep in row.get("depends", []):
            users[dep].add(cid)
    blocked = set(bad)
    stack = list(blocked)
    while stack:
        extra = users[stack.pop()] - blocked
        blocked.update(extra)
        stack.extend(extra)
    return blocked


def check_corrections(obj, valid, name):
    """Check optional explanations keyed by IDs already present in the record."""
    require(isinstance(obj, dict) and obj.keys() <= set(valid)
            and all(text(v) for v in obj.values()), f"{name}: explain each exception using a referenced ID.")


def copied_claims(value, claims):
    """Find complete normalized statements, including those embedded in longer prose.

    An occurrence flags a required link. Reviewers assess paraphrases,
    duplicate statements, quotation, correction and changes of context.
    """
    from ms_core import visible_link_text
    from ms_position import scientific_key

    def tokens(s):
        return scientific_key(visible_link_text(s))

    words = tokens(value)
    starts = collections.defaultdict(list)
    for i, word in enumerate(words):
        starts[word].append(i)
    found = set()
    for cid, row in claims.items():
        if not text(row.get("statement")):
            continue
        pattern = tokens(row["statement"])
        if not pattern:
            continue
        # scientific_key folds a sentence-initial capital. Treat a new
        # sentence embedded in a paragraph the same way, keeping pH and X.
        first = pattern[0]
        heads = {first}
        if len(first) > 1 and first.isalpha() and first.islower():
            heads.add(first.title())
        if any(words[i+1:i+len(pattern)] == pattern[1:] for h in heads for i in starts.get(h, ())):
            found.add(cid)
    return found


def check_claim_links(value, claims, ids, label):
    missing = copied_claims(value, claims).difference(ids)
    require(not missing, f"{label}: cite the repeated assertion {sorted(missing)}. "
            "Identify corrective quotations separately where allowed.")


def _check_source(value, frozen, label):
    """External passages and derivations need not use the internal block syntax."""
    placeholder = re.fullmatch(r"[\s?.-]*(?:tbd|todo|unknown|n/?a|pending|unavailable|missing|none)?[\s?.-]*",
                               value, re.I)
    require(not placeholder, f"{label}: give an inspected source or a derivation, or withhold the claim.")
    if frozen is not None:
        cited = set(re.findall(r"(?<!\w)F\d+\.\d+-\d+(?!\w)", value))
        require(cited.issubset(frozen), f"{label}: unknown frozen blocks {sorted(cited.difference(frozen))}.")


def transfer_coverage(plan, rows, placements):
    """A transfer must account for each scientific source and every assertion in it."""
    sources = collections.defaultdict(set)
    for cid, claim in rows.items():
        for block in claim["blocks"]:
            sources[block].add(cid)
    for move in placements:
        card = move.get("card")
        if not card:
            require("excluded_claims" not in move and "context_blocks" not in move,
                    "Use transfer exceptions only on a transfer card.")
            continue
        relevant = set().union(*(sources[b] for b in move["ids"]))
        linked = {cid for cid in relevant if card in rows[cid]["cards"]}
        excluded = move.get("excluded_claims", {})
        check_corrections(excluded, relevant - linked, card + " excluded claims")
        missing = sorted(relevant - linked - excluded.keys())
        require(not missing, f"{card}: link or explicitly exclude transfer claims {missing}.")
        context = move.get("context_blocks", {})
        uncovered = {b for b in move["ids"] if not sources[b].intersection(linked)}
        check_corrections(context, uncovered, card + " context blocks")
        if move["status"] != "not-applicable":
            require(linked and context.keys() == uncovered,
                    f"{card}: connect each transfer block to a claim or explain its context "
                    f"{sorted(uncovered - context.keys())}.")
        if move.get("to") == "main" or plan["blocks"][move["ids"][0]].get("tier") == "archive":
            require(any(card not in rows[cid].get("corrections", {})
                        and card not in rows[cid].get("context", {}) for cid in linked),
                    f"{card}: a promotion requires affirmative evidence at its source.")


def validate_claims(plan, matrix, received, cards, placements):
    """Separate assertions may share a paragraph. Every edit has a review basis."""
    require(isinstance(matrix, dict), "Expected a claim matrix.")
    rows, editorial = matrix.get("claims"), matrix.get("editorial", {})
    require(isinstance(rows, dict) and (rows or text(matrix.get("no_claims"))),
            "Empty claim matrix requires a scientific explanation.")
    require(isinstance(editorial, dict) and all(text(v) for v in editorial.values()),
            "Explain each purely editorial exception.")
    linked = set()
    blocks = collections.defaultdict(set)
    for cid, row in rows.items():
        require(text(cid) and re.fullmatch(r"C[1-9][0-9]*", cid), f"Invalid claim ID {cid}.")
        fields(row, ("statement", "scope", "basis", "counterevidence", "disposition"), cid)
        require(row.get("risk") in RISKS, f"{cid}: classify risk.")
        refs(row.get("blocks"), plan["blocks"], cid + " blocks")
        refs(row.get("tasks"), received, cid + " tasks")
        refs(row.get("cards"), cards, cid + " cards", optional=True)
        for card in row["cards"]:
            blocks[card].update(row["blocks"])
        linked.update(row["cards"])
        if plan.get("schema",1) >= 7:
            refs(row.get("depends"), rows, cid+" prerequisites", optional=True)
            for role in ("corrections", "context"):
                check_corrections(row.get(role, {}), row["cards"], cid + " " + role)
            require(not set(row.get("corrections", {})).intersection(row.get("context", {})),
                    cid + ": choose one use per card.")
            for key in ("verification", "uncertainty"):
                if key in row:
                    require(text(row[key]), cid + ": explain " + key + " or its inapplicability.")
            require(row.get("use") in ("supported","withhold"), cid+": record eligibility for reuse.")
            values = row.get("quantities")
            require(isinstance(values,list), cid+": list consequential quantitative comparisons.")
            for value in values:
                fields(value, ("entity","comparator","endpoint","value","unit","denominator",
                               "direction","source"), cid+" quantitative basis")
                if plan.get("dispatch_version", 0) >= 4 and row["use"] == "supported":
                    _check_source(value["source"], plan["blocks"], cid + " quantitative source")
    if plan.get("schema",1) >= 7:
        require(not dependency_cycle({k:v["depends"] for k,v in rows.items()}),
                "Cyclic scientific claim prerequisites.")
    require(set(editorial) == set(cards) - linked,
            "Map every draft card to claims or explain its editorial scope, exclusively.")
    if plan.get("schema", 1) >= 7:
        transfer_coverage(plan, rows, placements)
        return rows
    for row in placements:
        card = row.get("card")
        if card and row["status"] != "not-applicable":
            require(blocks[card].intersection(row["ids"]),
                    f"{card}: connect the transfer to a claim at its source.")
    return rows


def validate_candidates(candidates, claims, *, dispatch_version=0):
    exact(candidates, CANDIDATES, "Paper comparison")
    alternatives = set()
    for name in CANDIDATES:
        row = candidates[name]
        fields(row, ("argument", "sequence", "tradeoff", "opening"), name)
        refs(row.get("claims"), claims, name + " claims", optional=not claims)
        check_corrections(row.get("corrections", {}), row["claims"], name + " corrections")
        if dispatch_version >= 4:
            for field in ("argument", "sequence", "tradeoff", "opening"):
                check_claim_links(row[field], claims, row["claims"], name + " " + field)
        alternatives.add(tuple(" ".join(row[k].split()).casefold()
                               for k in ("argument", "sequence", "opening")))
    require(len(alternatives) == 4, "Develop four distinct arguments or presentations.")


def assignments(plan, cards, claims):
    """Split primary claims evenly. Place each independent challenge on a different seat."""
    ids = [job["id"] for job in plan["jobs"] if job["wave"] == 8]
    work = {tag: [] for tag in ids}
    for i, cid in enumerate(sorted(claims)):
        work[ids[i % len(ids)]].append("claim:" + cid)
        if claims[cid]["risk"] != "standard" and len(ids) > 1:
            work[ids[(i + 1) % len(ids)]].append("challenge:" + cid)
    targets = (["claims", "shorter"] + sorted(cards) + list(plan["skills"])
               + ["placement:" + k for k in plan["blocks"]]
               + ["clarity:" + k for k in plan["sections"]])
    for i, key in enumerate(targets):
        work[ids[i % len(ids)]].append(key)
    # Have two readers compare all four versions when possible. Assign least loaded first.
    for i, tag in enumerate(sorted(ids, key=lambda x: len(work[x]))[:2]):
        work[tag].append("competition" if i == 0 else "competition:challenge")
    return work


def section_packs(units):
    """Pack indivisible passages for an eight-unit reading target.

    A long section gets its own seat and keeps its real load in the warning.
    Pair fours, use the gaps beside fives for threes and pair remaining threes.
    Try both ways to fill an odd four (with a three or with smaller items).
    """
    sizes = {k: min(8, n) for k, n in units.items()}

    def pack(save_four):
        boxes = []
        for size in range(8, 0, -1):
            keys = collections.deque(k for k in sizes if sizes[k] == size)
            for box in boxes:
                if not keys:
                    break
                if save_four and size == 3 and sizes[box[0]] == 4:
                    continue
                room = 8 - sum(sizes[k] for k in box)
                for _ in range(min(room // size, len(keys))):
                    box.append(keys.popleft())
            while keys:
                boxes.append([keys.popleft() for _ in range(min(8 // size, len(keys)))])
        return boxes

    return min(pack(False), pack(True), key=len)


def section_schedule(units, ids):
    """Prefer balanced loads. Repair an avoidable overload without adding seats."""
    jobs = {tag: [] for tag in ids}
    sizes = collections.Counter()
    for k in sorted(units, key=lambda k: -units[k]):
        tag = min(ids, key=lambda t: sizes[t])
        jobs[tag].append(k)
        sizes[tag] += units[k]
    if any(n > 8 and len(jobs[tag]) > 1 for tag, n in sizes.items()):
        boxes = section_packs(units)
        if len(boxes) <= len(ids):
            # Keep spare readers occupied when a smaller packing was sufficient.
            while len(boxes) < min(len(ids), len(units)):
                boxes.append([max(boxes, key=len).pop()])
            for tag, box in zip(ids, boxes):
                jobs[tag] = box
    return jobs


def balanced_checks(plan, cards, claims, readers, openings):
    """Schedule blind tasks first. Rebalance using the actual claim and recommendation counts."""
    ids = [job["id"] for job in plan["jobs"] if job["wave"] == 8]
    work = {tag: [] for tag in ids}
    cost = collections.Counter()
    modern = plan.get("dispatch_version", 0) >= 3
    priority, intake = set(), set()

    def assign(key, effort=1, exclude=(), prefer=()):
        pool = [tag for tag in ids if tag not in exclude]
        # Keep priority and referee intake independent where possible.
        # With one verifier the host locks the first judgement before intake.
        external = key == "ms-ingest" or key.startswith("EXT-")
        prior = key in ("hierarchy", "ms-novelty") or key.startswith("LIT-")
        if modern and (external or prior):
            separate = [tag for tag in pool if tag not in (priority if external else intake)]
            pool = separate or pool
        tag = min(pool, key=lambda x: (x not in prefer, cost[x]))
        if external:
            intake.add(tag)
        if prior:
            priority.add(tag)
        work[tag].append(key)
        cost[tag] += effort
        return tag

    # Keep whole-paper comparisons separate from each other before assigning repeats.
    abstract = assign("abstracts", 5)
    competition = assign("competition", 6)
    assign("shorter", 4)
    if len(ids) > 1:
        assign("abstracts:challenge", 5, [abstract])
        assign("competition:challenge", 6, [competition])
    if plan["schema"] >= 6:
        from ms_position import comparison_keys
        used = []
        for key in comparison_keys(plan, len(ids)):
            used.append(assign(key, 8, used))
    free = [tag for tag in ids if not work[tag]]
    # Only new plans carry volume estimates. With equal efforts, retain the
    # frozen task order used in earlier sealed plans.
    load = plan.get("section_load", {})
    units = {k: load.get(k, {}).get("units", 1) for k in plan["sections"]}
    if modern and free:
        for tag, sections in section_schedule(units, free).items():
            for section in sections:
                work[tag].append("clarity:" + section)
                cost[tag] += 2 * units[section]
    else:
        # Preserve the task-to-reader mapping of earlier frozen runs.
        for section in sorted(units, key=lambda k: -units[k]):
            assign("clarity:" + section, 2 * units[section], prefer=free)
    for cid in sorted(claims):
        tag = assign("claim:" + cid, 3)
        if claims[cid]["risk"] != "standard" and len(ids)>1:
            assign("challenge:" + cid, 3, [tag])
    for key in ["claims", "hierarchy", "illustration", *plan["skills"]]:
        assign(key, 3)
    order = sorted(cards)
    if plan.get("dispatch_version", 0) >= 4:
        # Assign in proportion to each stream's size. An alphabetical block of
        # EXT cards used to reserve nearly every seat before the first LIT card.
        from fractions import Fraction
        streams = [[k for k in order if k.startswith(prefix)] for prefix in ("EXT-", "LIT-")]
        paired = sorted((Fraction(i, len(stream)), k)
                        for stream in streams for i,k in enumerate(stream))
        slots = iter(k for _,k in paired)
        order = [next(slots) if k.startswith(("EXT-", "LIT-")) else k for k in order]
    for key in [*order, *("comprehension:"+t for t in readers),
                *("advance:"+t for t in readers), *("opening:"+t for t in openings)]:
        assign(key, 2)
    for key in plan["blocks"]:
        assign("placement:" + key)
    return work


def check(key, row, *, dispatch_version=0, frozen=None):
    require("recused" not in row and "direct_review" not in row,
            f"{key}: reserve recused and direct_review for derived holds.")
    if key.startswith(("claim:", "challenge:")):
        fields(row, ("source", "test", "result"), key)
        if dispatch_version >= 4 and row["verdict"] == "pass":
            _check_source(row["source"], frozen, key)
    if row["verdict"] != "pass":
        return
    if key.startswith(("competition", "abstracts", "clarity:", "position")) or key == "shorter":
        require(row.get("blind", True) is True,
                f"{key}: hold a comparison made after premature exposure.")
    if key != "shorter" and not key.startswith("competition"):
        return
    alternatives = ("original", "shorter") if key == "shorter" else CANDIDATES
    if dispatch_version >= 3:
        require(row.get("blind") is True, f"{key}: confirm a blind reading or hold the comparison.")
        refs(row.get("order"), alternatives, key + " reading order")
        require(len(row["order"]) == len(alternatives), f"{key}: compare every alternative.")
    if key == "shorter":
        require(row.get("choice") in (*alternatives, "hybrid"),
                "Compare the shorter paper with the original and give a choice.")
        if dispatch_version >= 3 and row["choice"] == "hybrid":
            exact(row.get("parts"), alternatives, "shorter hybrid parts")
            fields(row["parts"], alternatives, "shorter hybrid parts")
        if dispatch_version >= 4 and row["choice"] != "original":
            require(row.get("preserved") is True,
                    "shorter: do not prefer a version that changes the inference or caveat.")
            fields(row, ("fidelity",), "shorter comparison")
        return
    exact(row.get("readbacks"), CANDIDATES, key)
    fields(row["readbacks"], CANDIDATES, key)
    fields(row.get("comparison"), CRITERIA, key)
    fields(row, ("tradeoff",), key)
    require(row.get("choice") in CANDIDATES + ("hybrid",), f"{key}: choose a candidate or hybrid.")
    refs(row.get("faithful"), CANDIDATES, key + " faithful candidates")
    if row["choice"] == "hybrid":
        parts = row.get("parts")
        require(isinstance(parts, dict) and len(parts) >= 2
                and set(parts) <= set(row["faithful"]) and all(text(p) for p in parts.values()),
                f"{key}: name retained parts of at least two faithful candidates.")
    else:
        require(row["choice"] in row["faithful"], f"{key}: unsupported or misleading winner.")


def ineligible_claims(claims, decisions):
    """Final affirmative support, including all prerequisites. A diagnosis may still pass."""
    failed = {cid for cid, row in claims.items() if row.get("use") == "withhold"
              or decisions.get("claim:" + cid, {}).get("verdict") != "pass"
              or decisions.get("challenge:" + cid, {"verdict": "pass"})["verdict"] != "pass"}
    return adverse_closure(claims, failed)


def propagate_claims(claims, decisions):
    blocked = ineligible_claims(claims, decisions)
    for cid in blocked:
        key = "claim:" + cid
        direct = decisions[key]
        if (direct["verdict"] != "pass" or claims[cid]["use"] == "withhold"
                or decisions.get("challenge:" + cid, {}).get("verdict", "pass") != "pass"):
            continue
        missing = sorted(blocked.intersection(claims[cid]["depends"]))
        decisions[key] = dict(verdict="hold", reason="Unsupported prerequisites " + ", ".join(missing),
                              direct_review=direct)


def reconcile(claims, decisions, cards, dependency_pattern, ledger=()):
    """A challenge cannot be outvoted. Hold affected edits, preserving the raw receipts."""
    from ms_reports import parse_dependencies
    blocked = collections.defaultdict(list)
    for move in ledger:
        if move.get("card"):
            for block in move["ids"]:
                key = "placement:" + block
                if decisions[key]["verdict"] != "pass":
                    blocked[move["card"]].append(key)
    for cid, row in claims.items():
        if row.get("use") == "withhold":
            for card in row["cards"]:
                if card not in row.get("corrections", {}) and card not in row.get("context", {}):
                    blocked[card].append(cid + " withheld for reuse")
        for key in ("claim:" + cid, "challenge:" + cid):
            if key in decisions and decisions[key]["verdict"] != "pass":
                for card in row["cards"]:
                    blocked[card].append(key)
    for card, keys in blocked.items():
        if decisions[card]["verdict"] == "pass":
            label = "Disputed placement" if any(k.startswith("placement:") for k in keys) else "Unresolved evidence"
            decisions[card] = dict(verdict="hold", reason=label+": "+", ".join(keys))

    # A withheld prerequisite also withholds downstream edits, regardless of iteration order.
    users = collections.defaultdict(set)
    for key, card in cards.items():
        for dep in parse_dependencies(card["fields"]["Depends On"]):
            users[dep].add(key)
    stack = [k for k in cards if decisions[k]["verdict"] != "pass"]
    while stack:
        dep = stack.pop()
        for key in sorted(users[dep]):
            if decisions[key]["verdict"] == "pass":
                decisions[key] = dict(verdict="hold", reason="Withheld prerequisite " + dep)
                stack.append(key)


def dependency_cycle(graph):
    try:
        TopologicalSorter(graph).prepare()
    except CycleError as exc:
        return exc.args[1]
    return []


def safe(s):
    # Raw manuscripts and reports can contain active Markdown.
    return html.escape(" ".join(s.split()), quote=False).replace("[", "&#91;").replace("|", "&#124;")


def editorial(data, cards, decisions, dependencies):
    """Check the joint editorial judgment against the independently supported subset."""
    from ms_reports import parse_dependencies
    labels = {"preserve":"Keep intact", "avoid":"Otherwise valid changes to decline",
              "experiments":"Analyses to skip", "shorter":"Does shortening strengthen the paper?",
              "combined":"Can the proposed edits work together?"}
    exact(data, (*labels, "top", "coherent"), "priorities.json")
    fields(data, labels, "Editorial assessment")
    require(type(data["coherent"]) is bool, "Assess whether the complete set works together.")
    top = data["top"]
    require(isinstance(top, list) and len(top) <= 5, "Rank at most five high-value changes.")
    seen = set()
    lines = ["## Editorial priorities", ""]
    for i, item in enumerate(top, 1):
        fields(item, ("id","why"), "Ranked change")
        key = item["id"]
        require(key in cards and key not in seen and decisions[key]["verdict"]=="pass",
                f"{key}: rank each verified recommendation at most once.")
        seen.add(key)
        deps = parse_dependencies(cards[key]["fields"]["Depends On"])
        lines.append(f"{i}. **{key}** — {safe(item['why'])}" +
                     (" (requires "+", ".join(deps)+")" if deps else ""))
    if not top:
        lines.append("No priority changes recommended.")
    lines.append("")
    if not data["coherent"]:
        lines += ["**Reconcile the conflicts before applying changes together.**", ""]
    for field, title in labels.items():
        lines.extend([f"**{title}** — " + safe(data[field]), ""])
    return lines


def claim_uses(matrix, pitches, candidates, presentation, ledger):
    """Derive the cross-reference once from the same IDs and source blocks."""
    uses = collections.defaultdict(list)
    for name, group in (("screen", pitches["screen"]), ("thesis",pitches["finalists"]),("structure",candidates),
                        ("abstract",{k:dict(claims=v) for k,v in presentation["abstract_claims"].items()}),
                        ("figure",{"proposal":presentation["illustration"]})):
        for label, item in group.items():
            for cid in item["claims"]:
                uses[cid].append(name+" "+label)
    for move in ledger:
        for cid in move.get("excluded_claims", {}):
            uses[cid].append("excluded from " + move["card"])
    destinations = {block: r for r in ledger for block in r["ids"]}
    for cid, row in matrix["claims"].items():
        for dep in row["depends"]:
            uses[dep].append("prerequisite of "+cid)
        for tier in sorted({destinations[b]["to"] for b in row["blocks"]
                            if cid not in destinations[b].get("excluded_claims", {})}):
            uses[cid].append("proposed placement "+tier)
    return uses


def render_claims(matrix, decisions, received, uses=None, *, dispatch_version=0):
    lines = ["# Scientific claim checks", "",
             "A pass affirms the recorded assessment, which can include a correction or a null result.",
             "Consult the source and read the qualifications before acting.", ""]
    if not matrix["claims"]:
        lines += [safe(matrix["no_claims"]), ""]
    blocked = ineligible_claims(matrix["claims"], decisions)
    for cid, row in matrix["claims"].items():
        lines.extend([f"## {cid} · {row['risk']}", "", safe(row["statement"]), ""])
        if uses is not None:
            lines += ["**Trace** — "+", ".join(uses[cid]), ""]
            status = "withheld" if cid in blocked else "supported"
            lines += ["**Final use — " + status + "** · Proposed use — " + row["use"]
                      + " · Requires " + (", ".join(row["depends"]) or "no other claim"), ""]
            for key in ("verification", "uncertainty"):
                if key in row:
                    lines += ["**" + key.title() + "** " + safe(row[key]), ""]
            for key in ("corrections", "context"):
                for card, reason in row.get(key, {}).items():
                    lines += [f"{card} · {key} only — " + safe(reason), ""]
            for value in row["quantities"]:
                lines += [" · ".join(f"{k} {safe(value[k])}" for k in (
                    "entity","comparator","endpoint","value","unit","denominator","direction","source")), ""]
            if dispatch_version >= 4:
                from ms_literature import source_line
                for use, records in row.get("source_checks", {}).items():
                    for ref in records:
                        lines += [f"**Source for {safe(use)}** · " + source_line(ref, received), ""]
        for field in ("scope", "basis", "counterevidence", "disposition"):
            lines.extend([f"**{field.title()}** {safe(row[field])}", ""])
        lines += ["Blocks " + ", ".join(row["blocks"]) + " · Tasks " + ", ".join(
            f"{key} ({received[key]['exposure']})" for key in row["tasks"])
            + " · Cards " + (", ".join(row["cards"]) or "none"), ""]
        for k in ("claim:" + cid, "challenge:" + cid):
            if k in decisions:
                d = decisions[k]
                if "direct_review" in d:
                    lines += [f"**Inherited hold** — {safe(d['reason'])}", ""]
                    d = d["direct_review"]
                lines += [f"**{k} · {d['verdict']}** " + " · ".join(
                    safe(d[x]) for x in ("source", "test", "result", "reason") if x in d), ""]
            elif row["risk"] != "standard":
                lines += ["Only one final reader was available. No second independent challenge.", ""]
    for key, why in matrix.get("editorial", {}).items():
        lines += [f"Editorial exception {key} · {safe(why)}", ""]
    return "\n".join(lines)


def competition_choice(row, candidates, blocked):
    if row["verdict"] != "pass":
        return row["verdict"]
    pick = row["choice"]
    parts = row["parts"] if pick == "hybrid" else [pick]
    missing = set()
    for part in parts:
        item = candidates[part]
        missing.update(blocked.intersection(item["claims"]) - item.get("corrections", {}).keys())
    if pick == "hybrid":
        pick += " (" + ", ".join(sorted(parts)) + ")"
    return pick + (" (withheld claims " + ", ".join(sorted(missing)) + ")" if missing else "")


def shorter_choice(row, candidates, blocked):
    """The shorter reading compares the minimal architecture with the original."""
    if row["verdict"] != "pass":
        return row["verdict"]
    pick = row["choice"]
    parts = ("original", "minimal") if pick == "hybrid" else (
        "minimal" if pick == "shorter" else "original",)
    missing = set()
    for part in parts:
        item = candidates[part]
        missing.update(blocked.intersection(item["claims"]) - item.get("corrections", {}).keys())
    return pick + (" (withheld claims " + ", ".join(sorted(missing)) + ")" if missing else "")


def render_competition(candidates, decisions, blocked=frozenset()):
    lines = ["# Four versions of the paper", "", "[Full minimal version exercise](SHORTER.md)", "",
             "Reader preferences and fidelity judgments are advisory. Only supported claims may be asserted.", ""]
    for k in CANDIDATES:
        lines += ["## " + k.title(), "", "Claims " + (", ".join(candidates[k]["claims"]) or "none"), ""]
        corrections = candidates[k].get("corrections", {})
        missing = sorted(blocked.intersection(candidates[k]["claims"]) - corrections.keys())
        if missing:
            lines += ["**Relies on withheld claims** — " + ", ".join(missing), ""]
        for cid, reason in corrections.items():
            lines += [f"Correction only · {cid} — " + safe(reason), ""]
        for item in ("argument", "sequence", "opening", "tradeoff"):
            lines += [f"**{item.title()}** {safe(candidates[k][item])}", ""]
    choices = []
    for key in ("competition", "competition:challenge"):
        if key not in decisions:
            lines += ["Only one final reader was available.", ""]
            continue
        row = decisions[key]
        lines += [f"## {key} · {row['verdict']}", "", safe(row["reason"]), ""]
        if row["verdict"] != "pass":
            continue
        choices.append(row)
        if row.get("blind") is True and isinstance(row.get("order"), list) and all(
                k in CANDIDATES for k in row["order"]):
            lines += ["Neutral reading order · " + ", ".join(row["order"]), ""]
        lines += ["**Preferred version** " + competition_choice(row, candidates, blocked), "", safe(row["tradeoff"]), "",
                  "Reader judged faithful · " + ", ".join(row["faithful"]), ""]
        for part in ("readbacks", "comparison", "parts"):
            if part == "parts" and row["choice"] != "hybrid":
                continue
            for field in (CANDIDATES if part == "readbacks" else
                          CRITERIA if part == "comparison" else row[part]):
                lines += [f"**{field.title()}** {safe(row[part][field])}", ""]
    if len(choices) == 2:
        first, second = choices
        if (first["choice"] != second["choice"] or
                (first["choice"] == "hybrid" and first["parts"].keys() != second["parts"].keys())):
            lines += ["Readers disagree. Reconcile the reasons before proposing a change.", ""]
        elif first["choice"] == "hybrid" and first["parts"] != second["parts"]:
            lines += ["Readers describe different retained parts. Compare the accounts before inferring agreement.", ""]
        if set(first["faithful"]) != set(second["faithful"]):
            lines += ["Readers disagree on which versions are faithful. Check the underlying claims.", ""]
    shorter = decisions.get("shorter", {})
    parts = shorter.get("parts")
    if (shorter.get("verdict") == "pass" and shorter.get("choice") == "hybrid"
            and isinstance(parts, dict) and all(text(parts.get(k)) for k in ("original", "shorter"))):
        lines += ["## Separate shorter-paper comparison", "",
                  "**From the original** " + safe(parts["original"]), "",
                  "**From the shorter version** " + safe(parts["shorter"]), ""]
    return "\n".join(lines)
