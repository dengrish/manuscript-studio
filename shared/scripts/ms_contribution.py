"""Independent first impressions, contribution hierarchy and competing abstracts (schema 4+)."""
from __future__ import annotations

from pathlib import Path
import re
from urllib.parse import unquote
import ms_clarity
import ms_comprehension as story
from ms_adjudication import (check_claim_links, check_corrections, exact, fields,
                             ineligible_claims, refs, require, safe, text)
from ms_literature import (priority_scope, render_prior_work, validate_prior_work,
                           validate_search, validate_sources)
from ms_position import scientific_key
from ms_core import iter_images, read_text_utf8, scan_markdown
from ms_manuscript import _gfm_tables, _is_end_abstract, opening_abstract, section_label

QUESTIONS = {
    "advance": "What is the single most important intellectual contribution?",
    "enables": "What became possible or easier?",
    "prior": "What distinguishes the work from its closest predecessor?",
    "roles": "Which findings are the advance and which demonstrate or validate it?",
    "loss": "What would the field lose without this paper?",
}
RECALL = dict(introduces="This paper introduces…", surprise="The surprising thing is…",
              matters="This matters because…", use="In my own research, I would now…")
TESTS = (*QUESTIONS, "memory")
OPENINGS = {"title": ("subject", "promise"),
            "abstract": ("problem", "advance", "significance"),
            "figure": ("mechanism", "connection")}
RENDER_EXTENSIONS = frozenset((".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff",
                               ".svg", ".webp", ".gif", ".eps", ".html"))
ROLES = ("central", "enabling", "empirical", "demonstration", "application", "supporting")
VERSIONS = ("contribution", "discovery", "problem")
ILLUSTRATION = ("current", "example", "mechanism", "alternative", "comparison", "limits")


def assign(jobs):
    """No new identities, second exposures, reconstruction or literature-search seats."""
    seats, seen = [], set()
    # The last Wave 1 seat is a cold excerpt reader if the wave has
    # multiple seats. An opening test would prime this reading too.
    wave = [j for j in jobs if j["wave"] == 1]
    excerpt = wave[-1] if len(wave) > 1 else None
    for job in jobs:
        worker = job["worker"]
        if "whole_read" in job:
            job["after_account"] = dict(
                instruction="Coordinator only. Save the reader's verbatim account before sending any "
                            "follow-up questions. Record early prompting as compromised.",
                parts=story.FOLLOW_UP, recall=RECALL, questions=QUESTIONS,
            )
        elif job is not excerpt and worker and worker not in seen and job["wave"] in (1, 2, 4, 6, 7):
            seats.append(job)
        seen.add(worker)
    # Use later seats only to fill a missing stage, never to inflate the panel.
    stages = ("abstract", "title", "figure")
    if len(seats) > len(stages):
        # Leave one fresh Wave 6 reader for the evidence-only reconstruction.
        # A later reader can cover the displaced opening before their own brief.
        for i, job in enumerate(seats[:len(stages)]):
            if job["wave"] == 6:
                seats.append(seats.pop(i))
                break
    for i, job in enumerate(seats[:9]):
        if i >= 3 and job["wave"] > 2:
            break
        stage = stages[i % len(stages)]
        job["opening_read"] = dict(stage=stage, questions=list(OPENINGS[stage]))


def openings(plan):
    return {j["id"]: j["opening_read"]["stage"] for j in plan["jobs"] if "opening_read" in j}


def _caption_only(rows):
    """Catch named captions offered in place of a visual, allowing genuine inline tables."""
    label = (section_label(rows[0]) or rows[0].prose_text).strip("*_ ")
    if not ms_clarity._DISPLAY.match(label) or _gfm_tables(rows)[0]:
        return False
    return not any(ms_clarity.listing(x) or re.search(r"[←→↔]|(?:--?|=)>|<[-=]|<table\b", x.clean_text, re.I)
                   for x in rows)


def detected_openings(plan, main):
    """Return one-based inclusive ranges for identifiable manuscript openings."""
    lines = main.splitlines()
    scanned = scan_markdown(main)[0]
    return _detected(plan, lines, scanned, _visible(scanned))


def _visible(scanned):
    return {x.lineno for x in ms_clarity.relevant(scanned)
            if ms_clarity.readable(x) or x.is_fence_delimiter}


def _body_heading(row):
    label = section_label(row).strip("*_ :").casefold()
    return re.sub(r"^\d+(?:\.\d+)*\.?\s+", "", label) in (
        "introduction", "methods", "online methods", "materials and methods",
        "results", "discussion", "conclusions", "conclusion", "references")


def _detected(plan, lines, scanned, visible):
    expected = {}
    opening = opening_abstract(scanned)
    if visible:
        first = min(visible)
        if (scanned[first-1].heading_level == 1 and (not opening or first != opening[0])
                and (plan.get("dispatch_version", 0) < 4 or not _body_heading(scanned[first-1]))):
            expected["title"] = (first, first)
    if opening:
        start, end = opening
        # The scanner marks the title line of a Setext heading, not its underline.
        if (start < end and not lines[start-1].lstrip().startswith("#")
                and re.fullmatch(r"=+|-+", lines[start].strip())):
            start += 1
        body = sorted(n for n in visible if start < n <= end)
        if body:
            expected["abstract"] = (body[0], body[-1])
    for unit in sorted(plan["sections"].values(), key=lambda unit: unit["start"]):
        if unit["tier"] == "main" and re.match(r"^(?:Fig(?:ure)?\.?)\s*1[a-z]?\b",
                                                unit["title"].strip("*_ :"), re.I):
            expected.setdefault("figure", (unit["start"], max(unit["content"])))
    return expected


def _inline_figure(rows):
    if _gfm_tables(rows)[0]:
        return True
    for line in rows:
        if ms_clarity.listing(line):
            return True
        if not (line.is_opaque or ms_clarity._DISPLAY.match(line.prose_text.strip("*_ "))):
            if re.search(r"[←→↔⇐⇒⇔]|(?:--?|=)>|<[-=]|<table\b|<svg\b", line.clean_text, re.I):
                return True
    return False


def _linked_first(plan, scanned, first):
    """Resolve unambiguous local links against the frozen roster without opening destinations."""
    sources = plan.get("sources", ())
    if not sources:
        return set()
    root = Path(sources[0]["path"]).parent
    linked = {root / unquote(target) for lineno, alt, target in iter_images(scanned)
              if re.match(r"^Fig(?:ure)?\.?\s*1[a-z]?\b", alt.strip(), re.I)
              or (first and lineno == first - 1 and not re.match(r"^Fig(?:ure)?\.?\s*\d", alt, re.I))}
    return {entry["id"] for entry in sources
            if entry["role"] == "evidence" and Path(entry["path"]) in linked}


def opening_sources(plan, key, main):
    """Use complete detected units. Nonstandard layouts need a verified line range."""
    lines = main.splitlines()
    scanned = scan_markdown(main)[0]
    visible = _visible(scanned)
    opening = opening_abstract(scanned)
    expected = _detected(plan, lines, scanned, visible)
    current = plan.get("dispatch_version", 0) >= 4
    if current:
        figure = key["figure"]
        if "absent" in figure:
            require("figure" not in expected and not any(iter_images(scanned)) and
                    not any(re.search(r"<(?:img|svg)\b", r.clean_text, re.I)
                            for r in ms_clarity.relevant(scanned) if not r.is_opaque),
                    "figure: a caption or image contradicts absence. Supply the actual display "
                    "and caption or record why they are unavailable.")
        if "source" in figure:
            if "figure" in expected:
                require(text(figure.get("caption")), "figure: include the detected first caption.")
            linked = _linked_first(plan, scanned, expected.get("figure", (None,))[0])
            if len(linked) == 1:
                require(figure["source"] in linked, "figure: use the frozen file linked to the first display.")
    occupied = set()
    for stage in OPENINGS:
        item = key[stage]
        excerpt = item.get("text", item.get("caption"))
        if excerpt is None:
            continue
        span = expected.get(stage)
        if stage == "figure" and "text" in item:
            require("lines" in item, "Explicitly verify an inline diagram or table.")
        if "lines" in item:
            require(text(item.get("confirmed")), f"{stage}: explain and confirm the source range.")
            span = item["lines"]
        require(isinstance(span, (list, tuple)) and len(span) == 2 and
                all(type(n) == int and n in visible for n in span) and span[0] <= span[1],
                f"{stage}: supply the verified complete opening range and reason.")
        require(not scanned[span[0]-1].starts_in_math and not scanned[span[1]-1].ends_in_math,
                f"{stage}: include each complete display equation.")
        if stage == "abstract":
            if opening:
                require(tuple(span) == expected.get(stage),
                        "abstract: give the complete detected body, including all subheadings, "
                        "prose and display equations. A confirmed range cannot change its boundaries.")
            else:
                require(not any(_is_end_abstract(row) for row in scanned[:span[1]]),
                        "abstract: the opening ends before END-ABSTRACT.")
                require(not any(section_label(row).strip("*_ :").casefold() in
                                ("introduction", "methods", "results", "discussion", "conclusions")
                                for row in scanned[:span[0]-1]) and
                        not (current and any(_body_heading(row) for row in scanned[:span[1]])),
                        "abstract: a later section cannot stand in for the opening.")
        if current and stage == "title":
            require(not any(_body_heading(row) for row in scanned[:span[1]]),
                    "title: a body heading cannot stand in for the opening.")
        if stage == "title" and stage in expected:
            require(span[0] == expected[stage][0], "title: include the detected title.")
            if current:
                require(span[1] == expected[stage][1], "title: supply the complete title line only.")
        if current and stage == "figure" and stage in expected:
            first = expected[stage][0]
            require(span[0] <= first <= span[1], "figure: include the detected first figure caption.")
            require(not any(re.match(r"^(?:Fig(?:ure)?\.?)\s*(?!1[a-z]?\b)\d", row["title"].strip("*_ :"), re.I)
                            for row in plan["sections"].values() if row["tier"] == "main"
                            and span[0] <= row["start"] <= span[1]),
                    "figure: separate the first display from later figures.")
        if stage == "figure" and "text" in item:
            require(not _caption_only(scanned[span[0]-1:span[1]]),
                    "figure: a caption alone is not an inline diagram or table. "
                    "Supply a frozen visual or record it as unavailable.")
            if current:
                require(_inline_figure(scanned[span[0]-1:span[1]]),
                        "figure: provide an inline diagram or table, a frozen visual, or record unavailability.")
        ids = set(range(span[0], span[1]+1))
        require(not ids & occupied, "Opening sources overlap.")
        occupied.update(ids)
        require(excerpt.strip() == "\n".join(lines[span[0]-1:span[1]]).strip(),
                f"{stage}: give the complete opening source, not a fragment.")


def validate_reference(plan, key, live):
    exact(key, (*OPENINGS, "reference", "blocks"), "advance.json")
    fields(key["reference"], QUESTIONS, "private contribution reference")
    refs(key.get("blocks"), {k for k,b in plan["blocks"].items() if b["tier"] == "main"},
         "contribution reference")
    main = read_text_utf8(Path(plan["sources"][0]["path"])) if live else None
    for stage in OPENINGS:
        item = key.get(stage)
        if plan.get("schema", 1) >= 5 and isinstance(item, dict) and ("confirmed" in item or "lines" in item):
            require("lines" in item and text(item.get("confirmed")) and ("text" in item or "caption" in item),
                    f"{stage}: confirm the source and give both line numbers.")
            item = {k:v for k,v in item.items() if k not in ("lines","confirmed")}
        require(isinstance(item, dict) and (len(item) == 1 or (
            stage == "figure" and set(item) == {"source","caption"})), f"Identify the {stage} source.")
        if "unavailable" in item or (stage == "figure" and "absent" in item):
            fields(item, tuple(item), stage)
        elif stage == "figure" and "source" in item:
            if plan.get("schema",1) >= 5:
                source = next((f for f in plan["sources"] if f["id"] == item["source"]), None)
                require(source and Path(source["path"]).suffix.lower() in RENDER_EXTENSIONS,
                        "Use the frozen rendered figure or explicitly confirm an inline visual.")
            refs([item["source"]], {s["id"] for s in plan["sources"] if s["role"] == "evidence"},
                 "rendered first figure")
            if "caption" in item:
                fields(item, ("caption",), "main figure")
                require(main is None or item["caption"] in main, "Supply the original figure caption.")
        else:
            fields(item, ("text",), stage)
            require(main is None or item["text"] in main, f"{stage}: supply a verbatim main excerpt.")
    if live and plan.get("schema", 1) >= 5:
        opening_sources(plan, key, main)


def available(key, stage):
    needs = {"title": ("title",), "abstract": ("title","abstract"), "figure": tuple(OPENINGS)}
    return all("text" in key[k] or "source" in key[k] for k in needs[stage])


def validate_reader(job, response, key):
    tag = job["id"]
    if "after_account" in job:
        answers = response.get("contribution")
        fields(answers, QUESTIONS, tag + " contribution")
        fields(answers.get("recall"), RECALL, tag + " recall")
        refs(answers.get("unclear"), TESTS, tag + " unclear", optional=True)
    if "opening_read" in job:
        stage = job["opening_read"]["stage"]
        row = response.get("opening")
        fields(row, ("breakdown",), tag + " opening")
        require(row.get("stage") == stage and type(row.get("complete")) is bool,
                f"{tag}: record the assigned opening and completion.")
        require(key is None or not row["complete"] or available(key, stage), f"{tag}: opening material unavailable.")
        require(response["exposure"] in ("blind", "compromised"), f"{tag}: declare early exposure.")
        exact(row.get("answers"), OPENINGS[stage], tag)
        fields(row["answers"], OPENINGS[stage], tag)
        refs(row.get("unclear"), OPENINGS[stage], tag + " unclear", optional=True)


def validate_hierarchy(plan, data, received, *, historical=False):
    current = plan.get("dispatch_version", 0) >= 3
    if current:
        require("role_claims" not in data, "Supply role_claims only in Wave 7 presentation.json.")
    exact(data.get("roles"), ROLES, "contribution hierarchy")
    for name, row in data["roles"].items():
        if isinstance(row, dict) and "absent" in row:
            exact(row, ("absent",), name)
            fields(row, ("absent",), name)
        else:
            if current:
                exact(row, ("account", "placement", "blocks"), name)
            fields(row, ("account", "placement"), name)
            refs(row.get("blocks"), plan["blocks"], name + " supporting blocks")
    fields(data, ("closest", "difference", "revision"), "evidence assessment")
    checks = data.get("checks")
    if historical or ("jobs" not in plan and plan.get("schema", 1) < 7):
        refs(checks, {t for t in received if t.startswith("W5-")}, "prior work audit")
        return
    # Ingesting a review is separate from looking for prior art. A mixed seat
    # must lock its search before it sees external commentary.
    eligible = {}
    for job in plan.get("jobs", ()):
        tag = job["id"]
        if job["wave"] != 5 or tag not in received:
            continue
        receipt = received[tag]
        skills = {task["skill"] for task in job.get("tasks", ())} or set(job.get("skills", ()))
        if (receipt.get("exposure") == "compromised" or receipt.get("external_access") == "exposed" or
                (job.get("ingest_after_lock") and receipt.get("external_access") != "after-lock")):
            continue
        if skills.intersection(("ms-novelty", "ms-peer-review")):
            eligible[tag] = skills
    gap = "prior_gap" in data
    if gap:
        fields(data, ("prior_gap",), "prior work coverage")
    refs(checks, eligible, "prior work audit", optional=gap)
    require(gap or any("ms-novelty" in eligible[tag] for tag in checks),
            "Cite a Wave 5 literature task or record a prior_gap and hold the hierarchy.")
    if current:
        validate_prior_work(plan, data, received, eligible)


def originals(key):
    return ("original",) if "text" in key["abstract"] else ()


def validate_proposals(data, claims, key, schema=4, *, historical=False, dispatch_version=0):
    exact(data.get("abstracts"), VERSIONS, "three complete abstracts")
    fields(data, ("budget",), "venue and abstract budget")
    current = dispatch_version >= 4
    mapped = VERSIONS
    if schema>=7:
        if (current and originals(key) and isinstance(data.get("abstract_claims"), dict)
                and "original" in data["abstract_claims"]):
            mapped = (*VERSIONS, "original")
        exact(data.get("abstract_claims"), mapped, "Map each abstract to the claim register")
        for version in mapped:
            refs(data["abstract_claims"][version], claims, version+" abstract claims", optional=not claims)
        corrections = data.get("abstract_corrections", {})
        require(isinstance(corrections, dict) and corrections.keys() <= set(mapped),
                "Map abstract corrections to a proposed version.")
        for version, reasons in corrections.items():
            check_corrections(reasons, data["abstract_claims"][version], version + " abstract corrections")
    seen = set()
    for name in (*originals(key), *VERSIONS):
        body = key["abstract"]["text"] if name == "original" else data["abstracts"][name]
        require(text(body), f"{name}: write the full abstract.")
        if schema >= 5 and name != "original":
            require(len(re.findall(r"\w+",body)) > 1, f"{name}: placeholder abstract.")
            if current:
                placeholder = " ".join(re.findall(r"\w+", body.casefold()))
                require(placeholder not in {"draft abstract", "abstract draft", "abstract here", "abstract tbd",
                                            "insert abstract", "insert abstract here", "abstract to come",
                                            "todo abstract", "placeholder abstract", "abstract placeholder"},
                        f"{name}: replace the placeholder abstract.")
        if current and name in mapped:
            check_claim_links(body, claims, data["abstract_claims"][name], name + " abstract")
        normalized = " ".join(body.casefold().split()) if historical else scientific_key(body)
        require(normalized and normalized not in seen, "Give distinct complete abstract alternatives.")
        seen.add(normalized)
    visual = data.get("illustration")
    fields(visual, ILLUSTRATION, "conceptual illustration")
    require(visual.get("decision") in ("keep", "add", "replace", "omit"),
            "Decide whether to keep, add, replace or omit the explanatory illustration.")
    require("absent" not in key["figure"] or visual["decision"] in ("add","omit"),
            "A paper with no figure can only add or omit an illustration.")
    refs(visual.get("claims"), claims, "illustration claims", optional=not claims)
    if schema >= 7:
        check_corrections(visual.get("corrections", {}), visual["claims"], "illustration corrections")
        if current:
            for name in ILLUSTRATION:
                check_claim_links(visual[name], claims, visual["claims"], "illustration " + name)


def validate_role_claims(hierarchy, proposals, claims, *, dispatch_version=0):
    """Connect the Wave 6 accounts to the Wave 7 matrix before either is adjudicated."""
    links = proposals.get("role_claims")
    require(isinstance(links, dict) and links.keys() <= set(ROLES),
            "presentation.json needs role_claims keyed by contribution role.")
    statements = {}
    for cid, claim in claims.items():
        key = scientific_key(claim["statement"])
        if key:
            statements.setdefault(key, set()).add(cid)
    for name in ROLES:
        role = hierarchy["roles"][name]
        label = "role_claims." + name
        if "absent" in role:
            require(links.get(name, []) == [], label + ": omit an absent role or supply [].")
            continue
        ids = links.get(name)
        refs(ids, claims, label)
        blocks = set(role["blocks"])
        covered = set()
        for cid in ids:
            common = blocks.intersection(claims[cid]["blocks"])
            require(common, f"{label}: {cid} has no cited supporting block.")
            covered.update(common)
        require(covered == blocks, f"{label}: map the claims for blocks {sorted(blocks - covered)}.")
        if dispatch_version >= 4:
            for field in ("account", "placement"):
                check_claim_links(role[field], claims, ids, label + "." + field)
            continue
        # Distinct claims can share a paragraph. Catch verbatim misattribution
        # without treating every claim in the paragraph as a prerequisite.
        # The independent hierarchy reader still needs to check paraphrases.
        copies = statements.get(scientific_key(role["account"]), set())
        if copies:
            local = {cid for cid in copies if blocks.intersection(claims[cid]["blocks"])}
            require(local and local.issubset(ids),
                    f"{label}: cite the source and include the repeated assertion {sorted(local or copies)}.")


def scientific_roles(hierarchy, proposals, ineligible, decisions):
    """Report affirmative eligibility separately from what readers understood."""
    links = proposals.get("role_claims", {})
    result = {}
    for name, row in hierarchy["roles"].items():
        ids = links.get(name, [])
        blocked = sorted(set(ids).intersection(ineligible))
        if "absent" in row:
            status = "absent"
        elif not ids:
            status = "unmapped"
        elif blocked or decisions["hierarchy"]["verdict"] != "pass":
            status = "withheld"
        else:
            status = "supported"
        result[name] = dict(status=status, claims=ids, withheld=blocked)
    return result


def assign_checks(work, plan):
    ids = sorted(work, key=lambda k: (any(t.startswith("competition") for t in work[k]), len(work[k])))
    for i, tag in enumerate(ids[:2]):
        # Give neutral abstract readings priority over other evidence and candidate comparisons.
        work[tag].insert(0, "abstracts" if not i else "abstracts:challenge")
    other = ["hierarchy", "illustration"] + ["advance:"+t for t in story.readers(plan)]
    other.extend("opening:"+t for t in openings(plan))
    for target in other:
        work[min(work, key=lambda k: len(work[k]))].append(target)


def check(target, row, received, key):
    if target.startswith(("advance:", "opening:")):
        name, tag = target.split(":")
        data = received[tag]["contribution" if name == "advance" else "opening"]
        tests = TESTS if name == "advance" else OPENINGS[data["stage"]]
        story.validate_check(target, row, {"readback":data}, tests)
    elif target.startswith("abstracts"):
        versions = (*originals(key), *VERSIONS)
        refs(row.get("order"), versions, target + " reading order")
        require(len(row["order"]) == len(versions), f"{target}: read all candidates.")
        exact(row.get("readings"), versions, target)
        for version in versions:
            sample = row["readings"][version]
            fields(sample, ("takeaway", "clarity", "fidelity"), target + " " + version)
            require(type(sample.get("faithful")) is bool, f"{target}: assess fidelity.")
        fields(row, ("tradeoff",), target)
        require(row["verdict"] in ("pass", "hold"), f"{target}: cannot drop abstract comparisons.")
        if row["verdict"] == "pass":
            chosen = row.get("choice")
            require(chosen in versions and row["readings"][chosen]["faithful"],
                    f"{target}: choose a faithful abstract.")
        else:
            require(not row.get("choice"), f"{target}: cannot endorse a held abstract.")
    elif target in ("hierarchy", "illustration"):
        names = ("evidence","priority","comparison","placement") if target == "hierarchy" else (
            "mechanism","fidelity","comparison")
        fields(row, names, target)
        require(row["verdict"] in ("pass", "hold"), f"Cannot drop {target}.")
        if target == "hierarchy" and row["verdict"] == "pass":
            require("absent" not in key["central"], "Hold an unidentified contribution.")
            require("prior_gap" not in key and key.get("priority_scope") != "gap",
                    "Hold the hierarchy until the prior work gap is resolved.")
            if "priority_scope" in key:
                require(row.get("priority_scope") == key["priority_scope"],
                        "Match priority_scope to the central evidence. A scoped no-match cannot establish priority.")


def combine(verdicts):
    return next((v for v in ("fail", "inconclusive") if v in verdicts), "pass")


def assess(tags, prefix, received, decisions, minimum):
    failed, excluded, held = {}, [], []
    for tag in tags:
        rec, check = received[tag], decisions[prefix + ":" + tag]
        if check["verdict"] != "pass":
            held.append(tag)
        read = rec["readback" if prefix == "advance" else "opening"]
        # Later exposure after the account was locked does not prime the earlier reading.
        if rec["exposure"] != "blind" or rec["history"] not in ("unseen","after-lock") or not read["complete"]:
            excluded.append(tag)
            continue
        gaps = [p for p, item in check.get("assessment", {}).items() if item["grade"] != "clear"]
        if gaps:
            failed[tag] = gaps
    verdict = "inconclusive" if held or excluded or len(tags) < minimum else "pass"
    if failed:
        verdict = "fail"
    return dict(verdict=verdict, scheduled=len(tags), excluded=excluded, held=held, failed=failed)


def integrate(body, plan, received, decisions, key):
    stages = openings(plan)
    tests = {stage:assess([t for t in stages if stages[t] == stage], "opening", received, decisions, 1)
             for stage in OPENINGS}
    if "absent" in key["figure"]:
        tests["figure"]["verdict"] = "not applicable"
    contribution = assess(story.readers(plan), "advance", received, decisions, 2)
    if decisions["hierarchy"]["verdict"] != "pass" and contribution["verdict"] == "pass":
        contribution["verdict"] = "inconclusive"
    verdict = combine([body["verdict"], contribution["verdict"], *(x["verdict"] for x in tests.values())])
    return dict(body, whole_paper=body["verdict"], contribution=contribution, openings=tests, verdict=verdict)


def _obstacle(cid, claims, decisions):
    """Trace one disputed assertion to its first unresolved test, including inherited holds."""
    blocked = ineligible_claims(claims, decisions)
    trail = []
    while cid in blocked:
        trail.append(cid)
        blocked.remove(cid)
        row = claims[cid]
        if row.get("use") == "withhold":
            return " → ".join(trail) + " withheld — " + safe(row["disposition"])
        for prefix in ("claim:", "challenge:"):
            check = decisions.get(prefix + cid)
            if check and check["verdict"] != "pass" and (
                    "direct_review" not in check or not any(k in blocked for k in row.get("depends", ()))):
                detail = safe(check["reason"])
                if check.get("test"):
                    detail += " · Check — " + safe(check["test"])
                return " → ".join(trail) + f" ({prefix}{cid}) — " + detail
        cid = next((k for k in row.get("depends", []) if k in blocked), None)
    return " → ".join(trail) + " needs a current scientific review."


def brief(hierarchy, decisions, outcome, claims, *, dispatch_version=0):
    """Put the decision, its evidence and its limit before the reading scores."""
    central = hierarchy["roles"]["central"]
    info = outcome.get("scientific_roles", {}).get("central")
    if info is None or info["status"] == "unmapped":
        return ["**Central contribution unresolved** — This review predates verified links "
                "between contribution roles and claims. Check the [evidence](claims.md) before reuse.", ""]
    if info["status"] == "absent":
        return ["**Central contribution unresolved** — " + safe(central["absent"]), "",
                "**Next step** — Identify a claim that the evidence supports and have it checked.", ""]
    endorsed = info["status"] == "supported"
    title = "Central contribution" if endorsed else "Central contribution unresolved · disputed interpretation"
    lines = [f"**{title}** — " + safe(central["account"]) +
             " · [Claims " + ", ".join(info["claims"]) + "](claims.md)", ""]
    if not endorsed:
        if decisions["hierarchy"]["verdict"] != "pass":
            lines += ["**Hierarchy on hold** — " + safe(decisions["hierarchy"]["reason"]), ""]
        if info["withheld"]:
            lines += ["**Withheld claims** — " + ", ".join(info["withheld"]), "",
                      "**Resolve first** — " + _obstacle(info["withheld"][0], claims, decisions), ""]
        lines += ["Do not lead with this interpretation. Resolve the objection or narrow the claim "
                  "and request a fresh check.", ""]
    elif info["claims"]:
        for cid in (info["claims"] if dispatch_version >= 4 else info["claims"][:1]):
            row = claims[cid]
            lines += [f"**Evidence for {cid}** — " + safe(row["basis"]) + " · Scope — " + safe(row["scope"]), "",
                      "**Counterevidence** — " + safe(row["counterevidence"]), ""]
    other = [name for name, result in outcome["scientific_roles"].items()
             if name != "central" and set(result["withheld"]).difference(info["withheld"])]
    if other:
        lines += ["**Withheld roles** — " + ", ".join(other) +
                  ". See the [claim decisions by role](CONTRIBUTION.md).", ""]
    if dispatch_version >= 4:
        for cid in info["claims"]:
            item = hierarchy["prior_work"].get(cid, {})
            links = []
            for record in item.get("records", ()):
                tag = record.split(":")[0]
                links.append(f"[{record}](inbox/{tag}.json)")
            if not endorsed or item.get("status", "gap") == "gap":
                note = "Unresolved. Withhold the priority inference."
            elif item["status"] == "verified":
                note = "Comparison with an inspected passage. " + safe(item["reason"])
            else:
                note = "No match within the recorded scope. Priority remains unestablished. " + safe(item["reason"])
            lines += [f"**Prior work for {cid}** — {note} " + " · ".join(links), ""]
        lines += ["[Search scope, qualifications and later evidence](CONTRIBUTION.md)", ""]
    elif decisions["hierarchy"].get("priority_scope") == "no-match":
        lines += ["The search found no equivalent within its recorded scope. Priority remains unestablished.", ""]
    return lines


def render(plan, key, hierarchy, proposals, received, decisions, outcome, ineligible=None):
    roles = outcome.get("scientific_roles", {})
    lines = ["# What does this paper contribute?", "",
             f"Overall storytelling verdict **{outcome['verdict']}** · [Full reading](COMPREHENSION.md)", "",
             "| Reading | Verdict | Excluded or compromised |", "|---|---|---|"]
    for name, result in [*outcome["openings"].items(), ("Contribution and recall", outcome["contribution"])]:
        lines.append(f"| {name.title()} | {result['verdict']} | {', '.join(result['excluded']) or '—'} |")
    lines += ["", "A missing reading cannot certify comprehension. These tests assess communication "
              "and immediate recall. Scientific priority needs independent verification.", "",
              "## Evidence and hierarchy", ""]
    if roles.get("central", {}).get("status") != "supported":
        lines += ["**Central contribution unresolved.** Treat the accounts and reader comparisons below "
                  "as hypotheses. Check the [final claim decisions](claims.md) before reuse.", ""]
    lines += ["### Initial hypothesis before the scientific checks", ""]
    for part in QUESTIONS:
        lines += [f"**{QUESTIONS[part]}** {safe(key['reference'][part])}", ""]
    lines += ["Main blocks " + ", ".join(key["blocks"]), "", "### Final eligibility by role", ""]
    for role in ROLES:
        row = hierarchy["roles"][role]
        info = roles.get(role)
        if "absent" in row:
            detail = "Absent — " + safe(row["absent"])
        else:
            if info is None or info["status"] == "unmapped":
                label = "Unmapped · verify before reuse"
            elif info["status"] == "supported":
                label = "Supported · " + ", ".join(info["claims"])
            else:
                label = "Disputed interpretation"
                if info["withheld"]:
                    label += " · withheld " + ", ".join(info["withheld"])
                remaining = [cid for cid in info["claims"] if cid not in info["withheld"]]
                if remaining:
                    label += " · also cites " + ", ".join(remaining)
                if decisions["hierarchy"]["verdict"] != "pass":
                    label += " · hierarchy on hold"
            detail = f"**{label}** — " + safe(row["account"]) + " (" + ", ".join(row["blocks"]) + ")"
            if info and info["status"] == "supported":
                detail += " · " + safe(row["placement"])
        lines += [f"**{role.title()}** — {detail}", ""]
    lines += ["[Final evidence and unresolved objections](claims.md)", "",
              "### Earlier assessments before claim exclusions", "",
              "**What changes with more context** — " +
              safe(decisions["hierarchy"].get("comparison", decisions["hierarchy"]["reason"])), ""]
    for item in ("closest","difference","revision"):
        lines += [f"**{item.title()}** — {safe(hierarchy[item])}", ""]
    lines += ["Prior work checks " + (", ".join(hierarchy["checks"]) or "none"), ""]
    if "prior_gap" in hierarchy:
        lines += ["**Unresolved prior work** — " + safe(hierarchy["prior_gap"]), ""]
    if plan.get("dispatch_version", 0) >= 4:
        lines += render_prior_work(hierarchy["prior_work"], received, decisions=decisions)
    elif plan.get("dispatch_version", 0) >= 3:
        lines += render_prior_work(hierarchy["prior_work"], received)

    def assessment(name, values, qualifier=""):
        check = decisions[name]
        lines.extend([f"**{name} · {check['verdict']}{qualifier}** — {safe(check['reason'])}", ""])
        for k in (() if check.get("recused") else values):
            lines.extend([f"**{k.title()}** — {safe(check[k])}", ""])

    disputed_roles = [name for name, info in roles.items() if info["withheld"]]
    qualifier = " · cannot clear withheld claims" if disputed_roles else ""
    assessment("hierarchy", ("evidence","priority","placement"), qualifier)
    lines += ["## What readers understood", ""]
    for stage, record in key.items():
        if stage in OPENINGS and not available(key, stage):
            lines += [f"**{stage.title()}** — " + safe(record.get("absent", record.get(
                "unavailable", "Missing prerequisite material."))), ""]
    stages = openings(plan)
    ordered = [t for s in OPENINGS for t,v in stages.items() if v == s]
    for tag in ordered + story.readers(plan):
        row = received[tag]
        name = ("opening:" if tag in stages else "advance:") + tag
        check = decisions[name]
        lines += [f"### {stages.get(tag, 'Whole paper').title()} · [{tag}](inbox/{tag}.json)", ""]
        stage_result = outcome["openings"][stages[tag]] if tag in stages else outcome["contribution"]
        if tag in stage_result["excluded"]:
            lines += ["Excluded from scoring because the reading was incomplete or exposed.", ""]
        if tag in stages:
            answers = row["opening"]["answers"]
            lines += ["Reader difficulty — " + safe(row["opening"]["breakdown"]), ""]
        else:
            answers = row["contribution"]
            for part in RECALL:
                lines += [f"*{RECALL[part]}* {safe(answers['recall'][part])}", ""]
        for part, item in check.get("assessment", {}).items():
            answer = "See prompted recall above." if part == "memory" else answers[part]
            lines += [f"**{part.title()} · {item['grade']}** — {safe(answer)} · {safe(item['reason'])}", ""]
        assessment(name, ("breakdown","repair","retest") if check["verdict"]=="hold" else ())

    def claim_status(ids, corrections):
        missing = sorted(set(ids).intersection(ineligible or ()) - corrections.keys())
        lines.extend(["Claims " + (", ".join(ids) or "none"), ""])
        if missing:
            lines.extend(["**Relies on withheld claims** — " + ", ".join(missing), ""])
        for cid, reason in corrections.items():
            lines.extend([f"Correction only · {cid} — " + safe(reason), ""])
        return missing

    visual = proposals["illustration"]
    lines += ["## Could a worked example explain the mechanism?", ""]
    missing = claim_status(visual["claims"], visual.get("corrections", {}))
    if missing or decisions["illustration"]["verdict"] != "pass":
        lines += [f"**Withhold the proposed illustration decision** ({visual['decision']}).", ""]
    else:
        lines += [f"Proposed action **{visual['decision']}** · Advisory only.", ""]
    for part in ILLUSTRATION:
        lines += [f"**{part.title()}** — {safe(visual[part])}", ""]
    assessment("illustration", ("mechanism","fidelity","comparison"),
               " · cannot clear withheld claims" if missing else "")
    lines += ["## Abstract alternatives", "", safe(proposals["budget"]), "",
              "Reader preferences are advisory. Preserve limitations and obtain approval before edits.", ""]
    withheld = {}
    for version in (*originals(key), *VERSIONS):
        body = key["abstract"]["text"] if version == "original" else proposals["abstracts"][version]
        lines += [f"### {version.title()}", ""]
        if version in proposals.get("abstract_claims", {}):
            withheld[version] = claim_status(proposals["abstract_claims"][version],
                                             proposals.get("abstract_corrections", {}).get(version, {}))
        else:
            lines += ["No claim mapping supplied. Verify before reuse.", ""]
        if plan.get("dispatch_version", 0) >= 4:
            # Keep paragraphs and headings visible without promoting manuscript
            # headings to sections of the report or activating embedded links.
            lines += ["> " + safe(line).replace("#", "&#35;") for line in body.splitlines()]
            lines.append("")
        else:
            lines += [safe(body), ""]
    preferences = set()
    for name, check in decisions.items():
        if not name.startswith("abstracts"):
            continue
        if check["verdict"] == "pass" and not check.get("recused"):
            choice = check["choice"]
            preferences.add(choice)
            if withheld.get(choice):
                choice += " (withheld claims " + ", ".join(withheld[choice]) + ")"
            elif choice not in withheld:
                choice += " (unmapped, verify before reuse)"
        else:
            choice = "recused" if check.get("recused") else "held"
        lines += [f"### {name} · {choice}", ""]
        for version in check.get("order", []):
            answer = check["readings"][version]
            lines += [f"**{version.title()} · faithful {answer['faithful']}** — "
                      + " · ".join(safe(answer[k]) for k in ("takeaway","clarity","fidelity")), ""]
        assessment(name, ("tradeoff",))
    if len(preferences) > 1:
        lines += ["Readers disagree. Preserve the differences and the stated reasons.", ""]
    return "\n".join(lines)
