"""Scientific positioning before structure and after material new evidence."""
from __future__ import annotations

import html
import re
import unicodedata
from ms_adjudication import adverse_closure, exact, fields, refs, require, safe, text

LENSES = ("radical", "incumbent", "hidden", "principle", "application", "contrarian")
BRIEF = ("thesis", "title", "abstract", "prior", "novelty", "introduction", "conclusion",
         "results", "figures", "placement", "missing", "falsifier", "objection", "audience", "venue")
CRITERIA = ("strength", "originality", "impact", "coherence", "accessibility", "utility",
            "memorability", "vulnerability")
ADVICE = ("reason", "gains", "sacrifices", "requires", "dissent", "rebuild", "reconsider")
CHECKS = ("position", "position:challenge", "position:impact", "position:reader",
          "position:utility", "position:referee")
PERSPECTIVES = dict(zip(CHECKS, ("scientific validity", "novelty", "significance",
                                 "accessibility", "practical utility", "sceptical peer review")))


def comparison_keys(plan, size):
    n = plan.get("workers", 0)
    target = 2 if plan["schema"]<7 or n<80 else 4 if n<180 else 6
    return CHECKS[:min(target, size)]


def rotated(keys, index):
    """The host randomises the first order once. Counterbalance within each pair."""
    if not keys:
        return []
    offset = (index//2) % len(keys)
    order = keys[offset:] + keys[:offset]
    return order[::-1] if index%2 else order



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


def scientific_key(value):
    """Catch cosmetic rewrites without erasing mathematical or identifier differences.

    A lexical screen only. Reviewers still compare the actual conclusions and leads.
    """
    value = unicodedata.normalize("NFC", html.unescape(re.sub(r"<!--.*?-->", "", value, flags=re.S)))
    # Ignore emphasis delimiters but keep products (x*y) and powers (x**2).
    value = re.sub(r"(?<!\w)(\*\*?|__?)(?=\S)(.+?)(?<=\S)\1(?!\w)", r"\2", value, flags=re.S)
    value = value.replace("−", "-").replace("<=", "≤").replace(">=", "≥").replace("!=", "≠")
    # Fold all-caps prose, not names like P53, pH or single-letter variables.
    capitals = value.isupper() and len(re.findall(r"[^\W\d_]{2,}", value)) > 1
    key = []
    for match in re.finditer(r"[^\W_]+(?:_[^\W_]+)*|[^\s\w]", value):
        token = match.group()
        if token[0].isalnum():
            if token.casefold() == "zero":
                token = "0"
            elif token.isalpha() and len(token) > 1 and (capitals or (not key and token.istitle())):
                token = token.lower()
        elif token in ("'", "’") and key and (len(key[-1])==1 or re.match(r"['’]*\s*\(", value[match.end():])):
            token = "′"
        elif token=="!" and key and (len(key[-1])==1 or key[-1].isdigit()):
            pass  # n!, 12! and (n+1)! differ from n, 12 and (n+1). Ignore ordinary exclamations.
        elif (token not in "+-*/%^~|()[]{}·′″‰‱" and unicodedata.category(token) not in ("Sm", "So", "Mn")
              and not (token == "." and value[match.end():match.end()+1].isdigit())):
            continue
        key.append(token)
    return tuple(key) if any(t[0].isalnum() for t in key) else ()


def briefs(finalists, claims):
    require(isinstance(finalists, dict) and finalists.keys() <= set(LENSES), "Invalid thesis keys.")
    for name, row in finalists.items():
        fields(row, BRIEF, name)
        refs(row.get("claims"), claims, name+" needs checked claims")
    for key in ("thesis", "abstract"):
        versions = {scientific_key(r[key]) for r in finalists.values()}
        require(len(versions)==len(finalists) and () not in versions, f"Develop distinct {key} alternatives.")


def validate(package, claims, schema=6, *, historical=False, copied_claims=False):
    screen, finalists = package.get("screen"), package.get("finalists")
    exact(screen, LENSES, "Screen every scientific direction")
    briefs(finalists, claims)
    if schema>=7 and not historical:
        blocked = adverse_closure(claims, {cid for cid,claim in claims.items() if claim.get("use")=="withhold"})
        statements = {}
        for cid,claim in claims.items():
            if text(claim.get("statement")):
                statements.setdefault(scientific_key(claim["statement"]),set()).add(cid)
        for name,option in finalists.items():
            support = set(option["claims"])
            require(not blocked.intersection(support),
                    name+": withheld claims or prerequisites cannot support a scientific thesis.")
            # A verbatim assertion must cite its own record. Interpreting a new
            # formulation, or choosing among duplicate records, still needs review.
            matches = statements.get(scientific_key(option["thesis"]), set())
            require(not matches or support.intersection(matches),
                    name+": cite the repeated thesis claim "+", ".join(sorted(matches))+".")
            if copied_claims:
                from ms_adjudication import check_claim_links
                for field in ("thesis", "abstract"):
                    check_claim_links(option[field], claims, support, name+" "+field)
                require(isinstance(option.get("roles"), list),
                        name+": list the hierarchy roles used by this interpretation, or [].")
    for name, item in screen.items():
        fields(item, ("reason",), name)
        if schema>=7:
            refs(item.get("claims"), claims, name+" screening basis", optional=not claims)
            if name in finalists:
                require(all(claims[k]["use"]=="supported" for k in finalists[name]["claims"]),
                        name+": withheld claims cannot support a scientific thesis.")
                require(set(finalists[name]["claims"]) <= set(item["claims"]),
                        name+": return new evidence to the screen before promotion.")
            require(type(item.get("close_call")) is bool, "Flag difficult screening decisions.")
            if item["close_call"]:
                fields(item, ("countercase",), name+" close call")
        state = item.get("status")
        require(state in ("finalist", "reject", "hold", "merge") and
                (state=="finalist") == (name in finalists), f"{name}: explain inclusion or exclusion.")
        if state=="merge":
            require(item.get("into") in finalists, f"{name}: name the surviving thesis.")


def check_comparisons(finalists, checks, panel=False, keys=None):
    """Order and comparative merits precede unmasking. Scientific objections veto eligibility."""
    permitted = set(finalists)
    checks = list(checks)
    keys = CHECKS[:len(checks)] if keys is None else tuple(keys)
    require(len(keys)==len(checks)==len(set(keys)) and set(keys)<=set(CHECKS),
            "Identify each scientific comparison by its assigned target.")
    first_order = None
    for target, row in zip(keys, checks):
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
        if panel:
            fields(row, ("focus",), target+" review of "+PERSPECTIVES[target])
        if len(order)>1:
            i = CHECKS.index(target)
            if first_order is None:
                # The first available pass need not be seat zero. Invert its assigned
                # reversal and rotation to recover the original randomised order.
                forward = order[::-1] if i%2 else order
                offset = (i//2) % len(order)
                first_order = forward[-offset:] + forward[:-offset]
            require(order==rotated(first_order,i),
                    target+": reverse the order in each pair and rotate across pairs.")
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
    return sorted(permitted) if checks else []


def eligible(package, decisions, schema=6, *, hierarchy=None, presentation=None):
    keys = [t for t in CHECKS if t in decisions]
    available = check_comparisons(package["finalists"], [decisions[t] for t in keys],
                                  panel=schema>=7, keys=keys)
    if hierarchy is not None:
        from ms_adjudication import copied_claims
        accounts = {role: dict(statement=item["account"]) for role,item in hierarchy["roles"].items()
                    if "account" in item}
        for name, pitch in package["finalists"].items():
            roles = pitch.get("roles")
            refs(roles, accounts, name+" interpretation roles", optional=True)
            used = set(roles)
            for field in ("thesis", "abstract"):
                used.update(copied_claims(pitch[field], accounts))
            if used and (decisions["hierarchy"]["verdict"] != "pass" or any(
                    not set(presentation["role_claims"][role]) <= set(pitch["claims"]) for role in used)):
                available = [k for k in available if k != name]
    return [k for k in available if all(
        decisions["claim:"+cid]["verdict"]=="pass" and
        decisions.get("challenge:"+cid, {"verdict":"pass"})["verdict"]=="pass"
        for cid in package["finalists"][k]["claims"])]


def advise(data, permitted):
    fields(data, ADVICE, "Strategic decision")
    require(data.get("choice") in ["hold", *permitted], "Recommend an independently supported thesis or hold.")


def alternatives(strategy, finalists):
    """Apply the same challenge to the original and the reopened recommendation."""
    fields(strategy, ("test","risk","rival_reason"), "Author decision brief")
    pick, rival = strategy["choice"], strategy.get("rival")
    options = set(finalists) - {pick}
    require((rival in options) if options else rival=="none", "Identify the strongest alternative or none.")
    return pick, rival


def decision_brief(strategy, package, permitted, priorities, outcome, decisions):
    """Reuse the reviewed decisions and ranked cards without starting a second report."""
    pick, rival = alternatives(strategy, package["finalists"])
    def thesis(key):
        if key not in package["finalists"]:
            return "Withhold the decision" if key=="hold" else "None"
        label = " (withheld)" if key not in permitted else ""
        return safe(package["finalists"][key]["thesis"]) + label
    pending = sum(row["verdict"]=="hold" for row in decisions.values())
    return ["## Author decision brief", "",
            "**Recommended paper** — "+thesis(pick)+". "+safe(strategy["reason"]), "",
            "**Closest alternative** — "+thesis(rival)+". "+safe(strategy["rival_reason"]), "",
            *priorities,
            "**Decisive test** — "+safe(strategy["test"]), "",
            "**Open risk** — "+safe(strategy["risk"])+
            f" · {pending} held check{'s' if pending!=1 else ''} · comprehension {outcome['verdict']}.", "",
            "[Scientific alternatives](POSITIONING.md) · [Evidence](claims.md) · "
            "[Placement](PLACEMENT.md) · [Reader tests](COMPREHENSION.md)", ""]


def render(package, advice, decisions, receipts, permitted, *, ineligible=()):
    """The author sees alternatives, dissent, burdens of proof and the price of changing direction."""
    pitches = package["finalists"]
    sources = [(tag,r) for tag,r in receipts.items() if tag.startswith("W6-")]
    blind = sum(r["hypotheses"].get("radical",{}).get("access")=="evidence-only" for _,r in sources)
    judges = [(key, decisions[key]) for key in CHECKS if key in decisions]
    lines = ["# Which scientific question should lead?", "",
             "**Recommendation** — "+advice["choice"], "",
             *["**"+key.capitalize()+"** — "+safe(advice[key])+"\n" for key in ADVICE],
             f"{len(set(r['agent'] for _,r in sources)-{'coordinator'})} discovery workers. "
             f"{blind} evidence-only reconstructions. "
             f"{sum(x['verdict']=='pass' for _,x in judges)} completed thesis comparisons. "
             "Bundled directions share a reader. A single reading lacks an independent challenge.", "",
             "A recommendation does not authorise a rewrite. See [structure comparison](COMPETITION.md).", "",
             "## Scientific directions", ""]
    for lens in LENSES:
        item = package["screen"][lens]
        lines.extend(["### "+lens.capitalize(), ""])
        stale = sorted(cid for cid in item.get("claims", ()) if cid in ineligible or any(
            decisions.get(role+cid, {}).get("verdict", "pass")!="pass" for role in ("claim:", "challenge:")))
        if stale:
            lines.extend(["**Recheck this screening rationale.** The final review withheld "+
                          ", ".join(stale)+". The original reason below predates that finding.", ""])
        lines.extend([item["status"]+
                      (" into "+item["into"] if item["status"]=="merge" else "")+" — "+safe(item["reason"]), ""])
        for tag, r in sources:
            idea = r["hypotheses"].get(lens)
            if idea:
                lines += [f"- [{tag}](inbox/{tag}.json) · "+idea["status"]+" · "+safe(idea["proposition"])+
                          " — "+safe(idea["distinction"])+" Test — "+safe(idea["challenge"])+
                          " Evidence — "+", ".join(idea["blocks"])+". "+safe(idea["reason"])]
        lines.append("")
        if item.get("close_call"):
            lines += ["Counterargument — "+safe(item["countercase"]), ""]
        if lens in pitches:
            row = pitches[lens]
            lines += [("Eligible" if lens in permitted else "**Withheld**")+" · "+", ".join(row["claims"]), ""]
            for k in BRIEF:
                lines += ["**"+k.capitalize()+"** — "+safe(row[k]), ""]
    for key, reading in judges:
        n = CHECKS.index(key) + 1
        lines += [f"## Independent comparison {n}", "", reading["verdict"]+" — "+safe(reading["reason"]), ""]
        if reading["verdict"]=="pass":
            if reading.get("focus"):
                lines += [PERSPECTIVES[key].capitalize()+" — "+safe(reading["focus"]), ""]
            preference = "Abstained from choosing (the support check passed)" if reading["choice"]=="hold" else reading["choice"]
            lines += ["Preference — "+preference+". "+safe(reading["screen"])+" "+safe(reading["bias"]), ""]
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


def reconsider(base, markers, record, excluded, *, historical=False, claims=None):
    """Check what changed at Gate 2. A new interpretation must earn fresh scrutiny."""
    require(set(base["experiments"]) <= markers.keys(), "Account for every approved experiment, including NOT_RUN.")
    impact = record.get("results")
    exact(impact, markers, "Assess every logged outcome")
    material, auditors = set(), set()
    graph = base.get("graph")
    invalid = set()
    for tag, outcome in markers.items():
        row = impact[tag]
        fields(row, ("reason","audit"), tag)
        require(row.get("outcome")==outcome and row.get("effect") in
                ("unchanged","strengthens","weakens","changes"), f"{tag}: assess the logged outcome.")
        require(tag not in base["claims"] and tag not in (graph or {}), "Experiment IDs must differ from review claim IDs.")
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
        if graph is not None:
            links = row.get("links")
            require(isinstance(links,dict) and links.keys()<=graph.keys(),
                    tag+": map the outcome to known claims.")
            planned = set(base.get("targets",{}).get(tag,()))
            require(planned<=links.keys(),tag+": do not omit a predeclared claim.")
            require(all(v in ("confirms","narrows","contradicts","supersedes","unresolved")
                        for v in links.values()), tag+": classify each link.")
            if not links:
                fields(row, ("independent",), tag+" no affected claim")
            adverse = {k for k,v in links.items() if v!="confirms"}
            confirmed = links.keys() - adverse
            if confirmed:
                require(row["verified"] and outcome not in ("FALSIFIED","NOT_RUN"),
                        tag+": unsupported confirmation.")
            if outcome in ("FALSIFIED","PARTIAL_OR_NARROWED") or row["effect"]=="weakens":
                # A mixed test must address a planned adverse target. A newly added
                # unrelated link cannot stand in for every prespecified target.
                require((adverse or not links) and (not planned or planned & adverse),
                        tag+": identify the affected claims.")
            if (confirmed and adverse) or "confirmation_reasons" in row:
                reasons = row.get("confirmation_reasons")
                exact(reasons, sorted(confirmed), tag+" confirmation_reasons")
                fields(reasons, sorted(confirmed), tag+" explain each confirmation")
            if row["central"] and graph and (outcome=="NULL" or not row["verified"]):
                require((adverse or not links) and planned<=adverse,
                        tag+": a central null or missing check requires reassessment.")
            if "retention_basis" in row:
                # Not running an optional extension supplies no evidence. The claim
                # can stand only on the already reviewed, independent narrower basis.
                keep = row["retention_basis"]
                require(outcome=="NOT_RUN" and tag in base.get("optional", ()) and not row["central"]
                        and isinstance(keep,dict) and keep and keep.keys() <= planned.intersection(base["claims"])
                        and all(links[cid]=="unresolved" for cid in keep),
                        tag+": retain only independently verified targets of an optional, noncentral unrun check.")
                fields(keep, keep, tag+" independent prior support")
                adverse.difference_update(keep)
            if adverse:
                material.add(tag)
                invalid.update(adverse)
            if row["verified"]:
                fields(row, ("finding",), tag+" state exactly what the outcome supports")
        if (row["effect"]!="unchanged" or outcome in ("PARTIAL_OR_NARROWED","FALSIFIED","UNEXPECTED")
                or (row["central"] and (outcome=="NULL" or not row["verified"]))):
            material.add(tag)
    if not material and base["choice"]!="pending":
        exact(record, ("results",), "Unchanged direction. Classify material changes before reconsidering.")
        return dict(choice=base["choice"],reviewers=sorted(auditors),material=[])
    fields(record, ("change","approval","implementation"), "Reopen scientific positioning at Gate 2")
    options = record["finalists"]
    supported = {k for k,r in impact.items() if r["verified"]}
    retired = adverse_closure(graph or {},invalid)
    briefs(options, supported | (set(base["claims"])-retired))
    if graph is not None:
        for name, option in options.items():
            if claims is not None:
                from ms_adjudication import check_claim_links
                for field in ("thesis", "abstract"):
                    check_claim_links(option[field], claims, set(option["claims"]), name+" "+field)
            bindings = option.get("support")
            exact(bindings, option["claims"], name+" evidence mapping")
            fields(bindings, option["claims"], name+" state the supported proposition for each source")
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
    available = check_comparisons(options, checks, panel=not historical)
    advice = record["strategy"]
    advise(advice,available)
    if not historical:
        alternatives(advice, options)
    require(record.get("selected") in available and record.get("authority")=="author",
            "Obtain explicit author approval for a supported Gate 2 direction or stop before editing.")
    result = dict(choice=record["selected"], reviewers=sorted(auditors)+agents, material=sorted(material))
    if graph is not None:
        result["retired"] = sorted(retired)
    return result
