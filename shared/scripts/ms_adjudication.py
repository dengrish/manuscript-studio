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
        require(re.fullmatch(r"C[1-9]\d*", cid), f"Invalid claim ID {cid}.")
        fields(row, ("statement", "scope", "basis", "counterevidence", "disposition"), cid)
        require(row.get("risk") in RISKS, f"{cid}: classify risk.")
        refs(row.get("blocks"), plan["blocks"], cid + " blocks")
        refs(row.get("tasks"), received, cid + " tasks")
        refs(row.get("cards"), cards, cid + " cards", optional=True)
        for card in row["cards"]:
            blocks[card].update(row["blocks"])
        linked.update(row["cards"])
        if plan.get("schema",1) >= 7:
            refs(row.get("depends"), rows.keys()-{cid}, cid+" prerequisites", optional=True)
            require(row.get("use") in ("supported","withhold"), cid+": record eligibility for reuse.")
            values = row.get("quantities")
            require(isinstance(values,list), cid+": list consequential quantitative comparisons.")
            for value in values:
                fields(value, ("entity","comparator","endpoint","value","unit","denominator",
                               "direction","source"), cid+" quantitative basis")
    if plan.get("schema",1) >= 7:
        require(not dependency_cycle({k:v["depends"] for k,v in rows.items()}),
                "Cyclic scientific claim prerequisites.")
    require(set(editorial) == set(cards) - linked,
            "Map every draft card to claims or explain its editorial scope, exclusively.")
    for row in placements:
        card = row.get("card")
        if card and row["status"] != "not-applicable":
            require(blocks[card].intersection(row["ids"]),
                    f"{card}: connect the transfer to a claim at its source.")
    return rows


def validate_candidates(candidates, claims):
    exact(candidates, CANDIDATES, "Paper comparison")
    alternatives = set()
    for name in CANDIDATES:
        row = candidates[name]
        fields(row, ("argument", "sequence", "tradeoff", "opening"), name)
        refs(row.get("claims"), claims, name + " claims", optional=not claims)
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


def balanced_checks(plan, cards, claims, readers, openings):
    """Schedule blind tasks first. Rebalance using the actual claim and recommendation counts."""
    ids = [job["id"] for job in plan["jobs"] if job["wave"] == 8]
    work = {tag: [] for tag in ids}
    cost = collections.Counter()

    def assign(key, effort=1, exclude=(), prefer=()):
        pool = [tag for tag in ids if tag not in exclude]
        tag = min(pool, key=lambda x: (x not in prefer, cost[x]))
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
    for section in plan["sections"]:
        assign("clarity:" + section, 2, prefer=free)
    for cid in sorted(claims):
        tag = assign("claim:" + cid, 3)
        if claims[cid]["risk"] != "standard" and len(ids)>1:
            assign("challenge:" + cid, 3, [tag])
    for key in ["claims", "hierarchy", "illustration", *plan["skills"]]:
        assign(key, 3)
    for key in [*sorted(cards), *("comprehension:"+t for t in readers),
                *("advance:"+t for t in readers), *("opening:"+t for t in openings)]:
        assign(key, 2)
    for key in plan["blocks"]:
        assign("placement:" + key)
    return work


def check(key, row):
    if key.startswith(("claim:", "challenge:")):
        fields(row, ("source", "test", "result"), key)
    if not key.startswith("competition") or row["verdict"] != "pass":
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


def propagate_claims(claims, decisions):
    # A pass on an accurate diagnosis of an unsupported assertion is not positive support.
    # Preserve the verified correction card. Only dependent assertions lose their clearance.
    failed = {k for k in claims if any(decisions[v]["verdict"] != "pass"
              for v in ("claim:"+k,"challenge:"+k) if v in decisions)}
    retired = {k for k,row in claims.items() if row["use"]=="withhold"}
    blocked = adverse_closure(claims, failed | retired)
    for key in blocked - failed - retired:
        missing = sorted(blocked.intersection(claims[key]["depends"]))
        decisions["claim:"+key] = dict(verdict="hold", reason="Unsupported prerequisites "+", ".join(missing))


def reconcile(claims, decisions, cards, dependency_pattern, ledger=()):
    """A challenge cannot be outvoted. Hold affected edits, preserving the raw receipts."""
    blocked = collections.defaultdict(list)
    for move in ledger:
        if move.get("card"):
            for block in move["ids"]:
                key = "placement:" + block
                if decisions[key]["verdict"] != "pass":
                    blocked[move["card"]].append(key)
    for cid, row in claims.items():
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
        for dep in dependency_pattern.findall(card["fields"].get("Depends On", "")):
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
        deps = dependencies.findall(cards[key]["fields"]["Depends On"])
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
    for name, group in (("thesis",pitches["finalists"]),("structure",candidates),
                        ("abstract",{k:dict(claims=v) for k,v in presentation["abstract_claims"].items()}),
                        ("figure",{"proposal":presentation["illustration"]})):
        for label, item in group.items():
            for cid in item["claims"]:
                uses[cid].append(name+" "+label)
    destinations = {block:r["to"] for r in ledger for block in r["ids"]}
    for cid, row in matrix["claims"].items():
        for dep in row["depends"]:
            uses[dep].append("prerequisite of "+cid)
        for tier in sorted({destinations[b] for b in row["blocks"]}):
            uses[cid].append("placement "+tier)
    return uses


def render_claims(matrix, decisions, received, uses=None):
    lines = ["# Scientific claim checks", "",
             "A pass affirms the recorded assessment, which can include a correction or a null result.",
             "Consult the source and read the qualifications before acting.", ""]
    if not matrix["claims"]:
        lines += [safe(matrix["no_claims"]), ""]
    for cid, row in matrix["claims"].items():
        lines.extend([f"## {cid} · {row['risk']}", "", safe(row["statement"]), ""])
        if uses is not None:
            lines += ["**Trace** — "+", ".join(uses[cid]), ""]
            lines += ["Use — "+row["use"]+" · Requires "+(", ".join(row["depends"]) or "no other claim"), ""]
            for value in row["quantities"]:
                lines += [" · ".join(f"{k} {safe(value[k])}" for k in (
                    "entity","comparator","endpoint","value","unit","denominator","direction","source")), ""]
        for field in ("scope", "basis", "counterevidence", "disposition"):
            lines.extend([f"**{field.title()}** {safe(row[field])}", ""])
        lines += ["Blocks " + ", ".join(row["blocks"]) + " · Tasks " + ", ".join(
            f"{key} ({received[key]['exposure']})" for key in row["tasks"])
            + " · Cards " + (", ".join(row["cards"]) or "none"), ""]
        for k in ("claim:" + cid, "challenge:" + cid):
            if k in decisions:
                d = decisions[k]
                lines += [f"**{k} · {d['verdict']}** " + " · ".join(
                    safe(d[x]) for x in ("source", "test", "result", "reason") if x in d), ""]
            elif row["risk"] != "standard":
                lines += ["Only one final reader was available. No second independent challenge.", ""]
    for key, why in matrix.get("editorial", {}).items():
        lines += [f"Editorial exception {key} · {safe(why)}", ""]
    return "\n".join(lines)


def render_competition(candidates, decisions):
    lines = ["# Four versions of the paper", "", "[Full minimal version exercise](SHORTER.md)", "",
             "These are proposals. Reviewers judge scientific fidelity before editorial preference.", ""]
    for k in CANDIDATES:
        lines += ["## " + k.title(), "", "Claims " + (", ".join(candidates[k]["claims"]) or "none"), ""]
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
        choices.append(row["choice"])
        lines += ["**Preferred version** " + row["choice"], "", safe(row["tradeoff"]), "",
                  "Faithful versions · " + ", ".join(row["faithful"]), ""]
        for part in ("readbacks", "comparison", "parts"):
            if part == "parts" and row["choice"] != "hybrid":
                continue
            for field in (CANDIDATES if part == "readbacks" else
                          CRITERIA if part == "comparison" else row[part]):
                lines += [f"**{field.title()}** {safe(row[part][field])}", ""]
    if len(set(choices)) > 1:
        lines += ["Readers disagree. Reconcile the reasons before proposing a change.", ""]
    return "\n".join(lines)
