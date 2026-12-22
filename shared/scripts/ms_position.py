"""Scientific positioning before structure and after material new evidence."""
from __future__ import annotations

import re
from ms_adjudication import exact, fields, refs, require, safe, text

LENSES = ("radical", "incumbent", "hidden", "principle", "application", "contrarian")
BRIEF = ("thesis", "title", "abstract", "prior", "novelty", "introduction", "conclusion",
         "results", "figures", "placement", "missing", "falsifier", "objection", "audience", "venue")
CRITERIA = ("strength", "originality", "impact", "coherence", "accessibility", "utility",
            "memorability", "vulnerability")
ADVICE = ("reason", "gains", "sacrifices", "requires", "dissent", "rebuild", "reconsider")
CHECKS = ("position", "position:challenge")


def assign(jobs):
    """Dedicate the least exposed Wave 6 seat to evidence-first reconstruction."""
    seen, seats = set(), []
    for job in jobs:
        if job["wave"] == 6:
            job["clean_start"] = bool(job["worker"] and job["worker"] not in seen
                                      and "opening_read" not in job)
            seats.append(job)
        seen.add(job["worker"])
    seats.sort(key=lambda j: not j["clean_start"])
    for i, seat in enumerate(seats):
        seat["theses"] = list(LENSES[i::len(seats)] or [LENSES[i % len(LENSES)]])


def hypothesis(job, receipt, blocks):
    rows = receipt.get("hypotheses")
    exact(rows, job["theses"], job["id"]+" thesis assignments")
    for lens, row in rows.items():
        fields(row, ("proposition", "distinction", "challenge", "reason"), lens)
        refs(row.get("blocks"), blocks, lens+" evidence")
        require(row.get("status") in ("pursue", "reject", "uncertain"), lens+": assess the case.")
        if lens == "radical":
            require(row.get("access") in ("evidence-only", "exposed"), "Record framing exposure.")
            if row["access"]=="evidence-only":
                require(job["clean_start"] and receipt.get("history")!="exposed" and
                        receipt.get("exposure")!="compromised", "Cannot claim an unprimed reconstruction.")


def briefs(finalists, claims):
    require(isinstance(finalists, dict) and finalists.keys() <= set(LENSES), "Invalid thesis keys.")
    for name, row in finalists.items():
        fields(row, BRIEF, name)
        refs(row.get("claims"), claims, name+" needs checked claims")
    for key in ("thesis", "abstract"):
        versions = {re.sub(r"[\W_]+", "", r[key].casefold()) for r in finalists.values()}
        require(len(versions)==len(finalists) and "" not in versions, f"Develop distinct {key} alternatives.")


def validate(package, claims):
    screen, finalists = package.get("screen"), package.get("finalists")
    exact(screen, LENSES, "Screen every scientific direction")
    briefs(finalists, claims)
    for name, item in screen.items():
        fields(item, ("reason",), name)
        state = item.get("status")
        require(state in ("finalist", "reject", "hold", "merge") and
                (state=="finalist") == (name in finalists), f"{name}: explain inclusion or exclusion.")
        if state=="merge":
            require(item.get("into") in finalists, f"{name}: name the surviving thesis.")


def check_comparisons(finalists, checks):
    """Order and comparative merits precede unmasking. Scientific objections veto eligibility."""
    permitted = set(finalists)
    orders = []
    for row in checks:
        fields(row, ("reason",), "Thesis comparison")
        if row.get("verdict") in ("hold", "drop"):
            permitted.clear()
            continue
        require(row.get("verdict")=="pass" and row.get("blind") is True,
                "Record a neutral reading or hold the comparison.")
        fields(row, ("screen", "bias"), "Check exclusions and preference bias")
        order = row.get("order")
        refs(order, finalists, "Thesis order", optional=not finalists)
        require(len(order)==len(finalists), "Compare every scientific finalist.")
        orders.append(order)
        ratings = row.get("ratings")
        exact(ratings, finalists, "Thesis readings")
        for lens, rating in ratings.items():
            fields(rating, ("readback", *CRITERIA), lens)
            require(type(rating.get("supported")) is bool, "Check scientific support.")
            if not rating["supported"]:
                permitted.discard(lens)
        pick = row.get("choice")
        require(pick=="hold" or (pick in ratings and ratings[pick]["supported"]),
                "Choose a supported thesis or hold.")
    if len(finalists)>1 and len(orders)>1:
        require(orders[0]==orders[1][::-1], "Reverse the order for the independent thesis challenge.")
    return sorted(permitted) if orders else []


def eligible(package, decisions):
    available = check_comparisons(package["finalists"], [decisions[t] for t in CHECKS if t in decisions])
    return [k for k in available if all(
        decisions["claim:"+cid]["verdict"]=="pass" and
        decisions.get("challenge:"+cid, {"verdict":"pass"})["verdict"]=="pass"
        for cid in package["finalists"][k]["claims"])]


def advise(data, permitted):
    fields(data, ADVICE, "Strategic decision")
    require(data.get("choice") in ["hold", *permitted], "Recommend an independently supported thesis or hold.")


def render(package, advice, decisions, receipts, permitted):
    """The author sees alternatives, dissent, burdens of proof and the price of changing direction."""
    pitches = package["finalists"]
    sources = [(tag,r) for tag,r in receipts.items() if tag.startswith("W6-")]
    blind = sum(r["hypotheses"].get("radical",{}).get("access")=="evidence-only" for _,r in sources)
    judges = [decisions[key] for key in CHECKS if key in decisions]
    lines = ["# Which scientific question should lead?", "",
             "**Recommendation** — "+advice["choice"], "",
             *["**"+key.capitalize()+"** — "+safe(advice[key])+"\n" for key in ADVICE],
             f"{len(set(r['agent'] for _,r in sources)-{'coordinator'})} discovery workers. "
             f"{blind} evidence-only reconstructions. "
             f"{sum(x['verdict']=='pass' for x in judges)} completed thesis comparisons. "
             "Bundled directions share a reader. A single reading lacks an independent challenge.", "",
             "A recommendation does not authorise a rewrite. See [structure comparison](COMPETITION.md).", "",
             "## Scientific directions", ""]
    for lens in LENSES:
        item = package["screen"][lens]
        lines.extend(["### "+lens.capitalize(), "", item["status"]+
                      (" into "+item["into"] if item["status"]=="merge" else "")+" — "+safe(item["reason"]), ""])
        for tag, r in sources:
            idea = r["hypotheses"].get(lens)
            if idea:
                lines += [f"- [{tag}](inbox/{tag}.json) · "+idea["status"]+" · "+safe(idea["proposition"])+
                          " — "+safe(idea["distinction"])+" Test — "+safe(idea["challenge"])+
                          " Evidence — "+", ".join(idea["blocks"])+". "+safe(idea["reason"])]
        lines.append("")
        if lens in pitches:
            row = pitches[lens]
            lines += [("Eligible" if lens in permitted else "**Withheld**")+" · "+", ".join(row["claims"]), ""]
            for k in BRIEF:
                lines += ["**"+k.capitalize()+"** — "+safe(row[k]), ""]
    for n, reading in enumerate(judges,1):
        lines += [f"## Independent comparison {n}", "", reading["verdict"]+" — "+safe(reading["reason"]), ""]
        if reading["verdict"]=="pass":
            lines += ["Preference — "+reading["choice"]+". "+safe(reading["screen"])+" "+safe(reading["bias"]), ""]
            for k in reading["order"]:
                rating = reading["ratings"][k]
                lines += ["### "+k+(" · supported" if rating["supported"] else " · challenged"), "",
                          safe(rating["readback"]), "",
                          *["- "+c.capitalize()+" — "+safe(rating[c]) for c in CRITERIA], ""]
    return "\n".join(lines)+"\n"


OUTCOMES = ("CONFIRMED", "PARTIAL_OR_NARROWED", "FALSIFIED", "NULL", "UNEXPECTED", "NOT_RUN")
RESULT = re.compile(r"<!--\s*result\s+([A-Z][A-Z0-9_-]*)\s+([A-Z_]+)\s*-->")


def authorisation(choice, authority, approval, eligible, recommended):
    require(text(approval), "Record the author's decision and scope, separately from the review advice.")
    require(choice in eligible or choice=="pending", "Choose an eligible direction or defer until Gate 2.")
    require(authority=="author" or
            (authority=="autonomous" and choice==recommended=="incumbent"),
            "A change of scientific direction requires explicit author approval.")


def outcomes(log):
    markers = RESULT.findall(log)
    require(markers and len(markers)==len(re.findall(r"<!--\s*result\b",log,re.I)),
            "Mark each result in EXPERIMENT_LOG.md, e.g. <!-- result EXP-01 NULL -->.")
    require(len(dict(markers))==len(markers) and all(v in OUTCOMES for _,v in markers),
            "Use unique experiment IDs and recognised outcomes.")
    return dict(markers)


def reconsider(base, markers, record, excluded):
    """Check what changed at Gate 2. A new interpretation must earn fresh scrutiny."""
    require(set(base["experiments"]) <= markers.keys(), "Account for every approved experiment, including NOT_RUN.")
    impact = record.get("results")
    exact(impact, markers, "Assess every logged outcome")
    material, auditors = set(), set()
    for tag, outcome in markers.items():
        row = impact[tag]
        fields(row, ("reason","audit"), tag)
        require(row.get("outcome")==outcome and row.get("effect") in
                ("unchanged","strengthens","weakens","changes"), f"{tag}: assess the logged outcome.")
        require(tag not in base["claims"], "Experiment IDs must differ from review claim IDs.")
        if tag not in base["experiments"]:
            fields(row, ("permission",), "Additional result "+tag)
        require(type(row.get("central")) is bool and type(row.get("verified")) is bool,
                f"{tag}: record relevance and verification.")
        if outcome!="NOT_RUN":
            fields(row, ("auditor",), "Identify the independent compute auditor")
            name = row["auditor"]
            require(name==name.strip() and name not in excluded, "Use a fresh compute auditor.")
            auditors.add(name)
        if outcome=="NOT_RUN":
            require(not row["verified"] and row["effect"]=="unchanged", "Unrun tests cannot supply evidence.")
        if (row["effect"]!="unchanged" or outcome in ("PARTIAL_OR_NARROWED","FALSIFIED","UNEXPECTED")
                or (row["central"] and (outcome=="NULL" or not row["verified"]))):
            material.add(tag)
    if not material and base["choice"]!="pending":
        exact(record, ("results",), "Unchanged direction. Classify material changes before reconsidering.")
        return dict(choice=base["choice"],reviewers=sorted(auditors),material=[])
    fields(record, ("change","approval","implementation"), "Reopen scientific positioning at Gate 2")
    options = record["finalists"]
    supported = {k for k,r in impact.items() if r["verified"]}
    briefs(options, supported | set(base["claims"]))
    require(options and ("incumbent" in options or text(record.get("withdrawal"))),
            "Compare with the approved thesis or explain why it must be withdrawn.")
    require(len(options)>1 or text(record.get("no_rival")),
            "Explain why no defensible competing thesis remains.")
    for key, option in options.items():
        fields(option, ("delta", "evidence_check"), key)
        refs(option.get("addresses"), markers, key+" changes", optional=not material)
        require(material<=set(option["addresses"]), key+": address every material finding, including nulls.")
    checks = record.get("comparisons")
    require(isinstance(checks,list) and len(checks)==2, "Two fresh blinded comparisons required after a material change.")
    agents = []
    for row in checks:
        fields(row, ("agent",), "Gate 2 reviewer")
        name = row["agent"]
        require(name==name.strip() and name not in excluded | auditors and name not in agents,
                "Use independent new reviewers at Gate 2.")
        agents.append(name)
    available = check_comparisons(options, checks)
    advice = record["strategy"]
    advise(advice,available)
    require(record.get("selected") in available and record.get("authority")=="author",
            "Obtain explicit author approval for a supported Gate 2 direction or stop before editing.")
    return dict(choice=record["selected"], reviewers=sorted(auditors)+agents, material=sorted(material))
