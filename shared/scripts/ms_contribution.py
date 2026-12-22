"""Independent first impressions, contribution hierarchy and competing abstracts (schema 4+)."""
from __future__ import annotations

from pathlib import Path
import re
import ms_clarity
import ms_comprehension as story
from ms_adjudication import check_corrections, exact, fields, refs, require, safe, text
from ms_position import scientific_key
from ms_core import read_text_utf8, scan_markdown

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
ROLES = ("central", "enabling", "empirical", "demonstration", "application", "supporting")
VERSIONS = ("contribution", "discovery", "problem")
ILLUSTRATION = ("current", "example", "mechanism", "alternative", "comparison", "limits")


def assign(jobs):
    """No new identities, second exposures, reconstruction or literature-search seats."""
    seats, seen = [], set()
    for job in jobs:
        worker = job["worker"]
        if "whole_read" in job:
            job["after_account"] = dict(
                instruction="Coordinator only. Save the reader's verbatim account before sending any "
                            "follow-up questions. Record early prompting as compromised.",
                parts=story.FOLLOW_UP, recall=RECALL, questions=QUESTIONS,
            )
        elif worker and worker not in seen and job["wave"] in (1, 2, 4, 6, 7):
            seats.append(job)
        seen.add(worker)
    # Use later seats only to fill a missing stage, never to inflate the panel.
    stages = ("abstract", "title", "figure")
    for i, job in enumerate(seats[:9]):
        if i >= 3 and job["wave"] > 2:
            break
        stage = stages[i % len(stages)]
        job["opening_read"] = dict(stage=stage, questions=list(OPENINGS[stage]))


def openings(plan):
    return {j["id"]: j["opening_read"]["stage"] for j in plan["jobs"] if "opening_read" in j}


def opening_sources(plan, key, main):
    """Use entire detected units. Nonstandard layouts need explicit line ranges and a reason."""
    lines = main.splitlines()
    scanned = scan_markdown(main)[0]
    visible = {x.lineno for x in ms_clarity.relevant(scanned) if ms_clarity.readable(x)}
    expected = {}
    if visible:
        first = min(visible)
        title = lines[first-1].strip()
        if re.match(r"^#\s+", title) or (first < len(lines) and re.fullmatch("=+", lines[first].strip())):
            expected["title"] = (first, first)
    for unit in plan["sections"].values():
        if unit["tier"] != "main":
            continue
        title = unit["title"].strip("*_ :")
        if title.casefold() in ("abstract", "summary"):
            start, end = min(unit["content"]), max(unit["content"])
            boundary = next((i for i in range(start, end)
                             if scanned[i-1].in_comment and not scanned[i-1].starts_in_comment
                             and re.fullmatch(r"\s*<!--\s*END-ABSTRACT\s*-->\s*", lines[i-1], re.I)), end+1)
            expected.setdefault("abstract", (start, max(n for n in unit["content"] if n < boundary)))
        elif re.match(r"^(?:Fig(?:ure)?\.?)\s*1\b", title, re.I):
            expected.setdefault("figure", (unit["start"], max(unit["content"])))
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
        if stage == "abstract" and stage in expected:
            # Confirmation can locate an unheaded unit. It cannot certify only
            # the prose of a recognized abstract while omitting its equations.
            left, right = expected[stage]
            require(all(span[0] <= n <= span[1] for n in range(left, right+1)
                        if n in visible and (scanned[n-1].in_math or
                                             re.fullmatch(r"\s*\$\$.*\$\$\s*", scanned[n-1].prose_text))),
                    "abstract: include all display equations in the detected abstract.")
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
                require(source and Path(source["path"]).suffix.lower() in
                        {".pdf",".png",".jpg",".jpeg",".tif",".tiff",".svg",".webp",".gif",".eps",".html"},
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
    exact(data.get("roles"), ROLES, "contribution hierarchy")
    for name, row in data["roles"].items():
        if isinstance(row, dict) and "absent" in row:
            exact(row, ("absent",), name)
            fields(row, ("absent",), name)
        else:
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


def originals(key):
    return ("original",) if "text" in key["abstract"] else ()


def validate_proposals(data, claims, key, schema=4, *, historical=False):
    exact(data.get("abstracts"), VERSIONS, "three complete abstracts")
    fields(data, ("budget",), "venue and abstract budget")
    if schema>=7:
        exact(data.get("abstract_claims"), VERSIONS, "Map each abstract to the claim register")
        for version in VERSIONS:
            refs(data["abstract_claims"][version], claims, version+" abstract claims", optional=not claims)
        corrections = data.get("abstract_corrections", {})
        require(isinstance(corrections, dict) and corrections.keys() <= set(VERSIONS),
                "Map abstract corrections to a proposed version.")
        for version, reasons in corrections.items():
            check_corrections(reasons, data["abstract_claims"][version], version + " abstract corrections")
    seen = set()
    for name in (*originals(key), *VERSIONS):
        body = key["abstract"]["text"] if name == "original" else data["abstracts"][name]
        require(text(body), f"{name}: write the full abstract.")
        if schema >= 5 and name != "original":
            require(len(re.findall(r"\w+",body)) > 1, f"{name}: placeholder abstract.")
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
            require("prior_gap" not in key, "Hold the hierarchy until the prior work gap is resolved.")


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


def brief(hierarchy, decisions, outcome):
    stages = {k:v["verdict"] for k,v in outcome["openings"].items()}
    stages.update(whole=outcome["whole_paper"], contribution=outcome["contribution"]["verdict"])
    if decisions["hierarchy"]["verdict"] == "pass":
        lead = "**Central contribution** — " + safe(hierarchy["roles"]["central"]["account"])
    else:
        lead = "**Central contribution unresolved** — " + safe(decisions["hierarchy"]["reason"])
    return [lead, "", " · ".join(f"{k.title()} **{v}**" for k,v in stages.items()), "",
            safe(decisions["hierarchy"].get("comparison",decisions["hierarchy"]["reason"])), "",
            "[First impressions, contribution hierarchy, abstract alternatives and figure](CONTRIBUTION.md)", ""]


def render(plan, key, hierarchy, proposals, received, decisions, outcome, ineligible=None):
    lines = ["# What does this paper contribute?", "",
             f"Overall storytelling verdict **{outcome['verdict']}** · [Full reading](COMPREHENSION.md)", "",
             "| Reading | Verdict | Excluded or compromised |", "|---|---|---|"]
    for name, result in [*outcome["openings"].items(), ("Contribution and recall", outcome["contribution"])]:
        lines.append(f"| {name.title()} | {result['verdict']} | {', '.join(result['excluded']) or '—'} |")
    lines += ["", "A missing reading cannot certify comprehension. These tests assess communication "
              "and immediate recall. Scientific priority needs independent verification.", "",
              "**What changes with more context** — " + safe(decisions["hierarchy"].get("comparison",decisions["hierarchy"]["reason"])), "",
              "## Evidence and hierarchy", ""]
    lines += ["### Initial hypothesis", ""]
    for part in QUESTIONS:
        lines += [f"**{QUESTIONS[part]}** {safe(key['reference'][part])}", ""]
    lines += ["Main blocks " + ", ".join(key["blocks"]), "", "### After the evidence review", ""]
    for role in ROLES:
        row = hierarchy["roles"][role]
        detail = ("Absent — " + row["absent"] if "absent" in row else
                  row["account"] + " · " + row["placement"] + " (" + ", ".join(row["blocks"]) + ")")
        lines += [f"**{role.title()}** — {safe(detail)}", ""]
    for item in ("closest","difference","revision"):
        lines += [f"**{item.title()}** — {safe(hierarchy[item])}", ""]
    lines += ["Prior work checks " + (", ".join(hierarchy["checks"]) or "none"), ""]
    if "prior_gap" in hierarchy:
        lines += ["**Unresolved prior work** — " + safe(hierarchy["prior_gap"]), ""]

    def assessment(name, values):
        check = decisions[name]
        lines.extend([f"**{name} · {check['verdict']}** — {safe(check['reason'])}", ""])
        for k in (() if check.get("recused") else values):
            lines.extend([f"**{k.title()}** — {safe(check[k])}", ""])

    assessment("hierarchy", ("evidence","priority","placement"))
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
            answer = answers.get(part, "See prompted recall above.")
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
    lines += ["## Could a worked example explain the mechanism?", "",
              f"Proposed action **{visual['decision']}** · Advisory only.", ""]
    claim_status(visual["claims"], visual.get("corrections", {}))
    for part in ILLUSTRATION:
        lines += [f"**{part.title()}** — {safe(visual[part])}", ""]
    assessment("illustration", ("mechanism","fidelity","comparison"))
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
