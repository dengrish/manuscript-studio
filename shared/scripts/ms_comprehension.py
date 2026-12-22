"""Whole-paper comprehension. People assess meaning, the scheduler enforces the evidence contract."""
from __future__ import annotations

from ms_adjudication import exact, fields, refs, require, safe

PARTS = ("problem", "approach", "discoveries", "implications")
TESTS = PARTS + ("connection",)
GRADES = ("clear", "partial", "missed", "misread", "overclaim")
PROMPT = (
    "Read the entire main paper in order. Without looking back, what would you tell a colleague "
    "about it? Use your own words. Say what you are unsure of."
)
FOLLOW_UP = {
    "problem": "What question motivated the work? What could earlier approaches already do?",
    "approach": "What did the authors do to address the unresolved part?",
    "discoveries": "What did they find? Which evidence or comparison supports it?",
    "implications": "What is the strongest conclusion the evidence supports? What remains uncertain?",
}


def assign(jobs, workers):
    """Use up to three cold readers, keeping the final adjudicators separate."""
    wave = [j for j in jobs if j["wave"] == 1]
    # Retain an independent excerpt reader whenever Wave 1 has more than one seat.
    first = wave[:max(1, min(len(wave)-1, 3))]
    if len(first) == 1 and workers >= 3:
        # This worker has never seen the manuscript. Read before the audit brief.
        first.append(next(j for j in jobs if j["wave"] == 2))
    for job in first:
        job["whole_read"] = dict(source="F1", prompt=PROMPT)


def readers(plan):
    return [j["id"] for j in plan["jobs"] if "whole_read" in j] if plan["schema"] >= 3 else []


def validate_key(plan, key):
    """The coordinator records the most defensible account before any returns."""
    exact(key, PARTS, "story.json")
    main = {k for k, item in plan["blocks"].items() if item["tier"] == "main"}
    for part in PARTS:
        fields(key[part], ("answer",), part)
        refs(key[part].get("blocks"), main, part + " main text")


def validate_reader(job, response):
    tag = job["id"]
    row = response.get("readback")
    fields(row, ("account", "breakdown"), tag + " readback")
    exact(row.get("parts"), PARTS, tag)
    fields(row["parts"], PARTS, tag)
    refs(row.get("unclear"), TESTS, tag + " unclear", optional=True)
    require(row.get("complete") is True or row.get("complete") is False,
            f"{tag}: record whether the whole main manuscript was read.")
    require(job["worker"] or response["exposure"] == "compromised",
            f"{tag}: a coordinator who prepared the key cannot claim a blind reading.")
    require(response["exposure"] in ("blind", "compromised"),
            f"{tag}: declare the exposure of the first reading.")


def validate_check(target, check, response, tests=TESTS):
    """A verified gap requires a concrete diagnosis even if every section passes."""
    exact(check.get("assessment"), tests, target)
    for part in tests:
        assessment = check["assessment"][part]
        fields(assessment, ("reason",), target + " " + part)
        require(assessment.get("grade") in GRADES, f"{target}: invalid grade for {part}.")
        require(part not in response["readback"]["unclear"] or assessment["grade"] != "clear",
                f"{target}: cannot erase the reader's difficulty with {part}.")
    require(check["verdict"] in ("pass", "hold"), f"{target}: cannot drop a reading.")
    if issues(check) or check["verdict"] == "hold":
        fields(check, ("breakdown", "repair", "retest"), target)
        require(check["verdict"] == "hold", f"{target}: comprehension gaps must be held.")


def issues(check):
    return [p for p, item in check.get("assessment", {}).items() if item["grade"] != "clear"]


def independent(response):
    return (response["exposure"] == "blind" and response["history"] == "unseen"
            and response["readback"]["complete"])


def result(plan, received, decisions):
    if plan["schema"] < 3:
        return None
    tags = readers(plan)
    eligible = [t for t in tags if independent(received[t])]
    failed = {t: issues(decisions["comprehension:" + t]) for t in eligible}
    failed = {t: gaps for t, gaps in failed.items() if gaps}
    held = [t for t in tags if decisions["comprehension:" + t]["verdict"] != "pass"]
    if failed:
        verdict = "fail"
    elif len(eligible) < 2 or len(eligible) < len(tags) or held:
        verdict = "inconclusive"
    else:
        verdict = "pass"
    return dict(verdict=verdict, scheduled=len(tags), independent_complete=len(eligible),
                excluded=[t for t in tags if t not in eligible], failed=failed, held=held)


def render(plan, key, received, decisions, outcome=None):
    gate = outcome or result(plan, received, decisions)
    lines = ["# Can a reader explain the whole paper?", "",
             "**Storytelling verdict — " + gate["verdict"].upper() + "**", "",
             f"{gate['independent_complete']} of {gate['scheduled']} assigned readings were complete and blind.",
             "A pass needs at least two fresh readers, complete independent readings from everyone "
             "assigned and no unresolved gap. Section scores cannot compensate.", "",
             "A model readback tests interpretation under this protocol. It cannot establish human recall.", ""]
    if "whole_paper" in gate:
        lines += ["Whole paper **" + gate["whole_paper"] + "** · [Contribution, opening and recall](CONTRIBUTION.md)",
                  "", "The overall verdict also requires the intellectual advance and the applicable "
                  "opening tests to pass. A strong full reading cannot clear a misleading abstract.", "",
                  "These readings assess understanding. See [final claim eligibility](CONTRIBUTION.md) "
                  "for what the evidence supports.", ""]
    if gate["verdict"] != "pass":
        lines += ["Withhold storytelling sign-off. Resolve the issues and repeat the test with "
                  "fresh readers before claiming success.", ""]
    lines += ["## Coordinator's reference frozen before dispatch", ""]
    for part in PARTS:
        lines += [f"**{part.title()}** — {safe(key[part]['answer'])} ({', '.join(key[part]['blocks'])})", ""]
    for tag in readers(plan):
        response = received[tag]
        row = response["readback"]
        check = decisions["comprehension:" + tag]
        source = "eligible" if independent(response) else "excluded from scoring"
        job = next(j for j in plan["jobs"] if j["id"] == tag)
        staged = isinstance(job.get("after_account"), dict) and "parts" in job["after_account"]
        label = ("Open-ended account before focused questions" if staged and independent(response)
                 else "Prompted or unverified account")
        lines += [f"## [{tag}](inbox/{tag}.json) · {source} · {check['verdict']}", "",
                  f"Exposure {response['exposure']} · complete {row['complete']}", "",
                  f"**{label}**", "", safe(row["account"]), "",
                  "**First difficulty** — " + safe(row["breakdown"]), ""]
        if check.get("recused"):
            lines += ["", "Adjudicator recused. " + safe(check["reason"]), ""]
            continue
        lines += ["| Follow-up | Reader's words | Assessment | Reason |", "|---|---|---|---|"]
        for part in TESTS:
            item = check["assessment"][part]
            answer = row["parts"].get(part, "See the full account above.")
            lines.append(f"| {part} | {safe(answer)} | {item['grade']} | {safe(item['reason'])} |")
        lines += ["", safe(check["reason"]), ""]
        if check["verdict"] == "hold":
            for k in ("breakdown", "repair", "retest"):
                lines += [f"**{k.title()}** — {safe(check[k])}", ""]
    return "\n".join(lines)
