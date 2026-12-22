"""Approval history for Gate 2. Attestations bind records, not the truth of an audit."""
from __future__ import annotations

import json

from ms_adjudication import exact, fields, require, text
from ms_review import digest, put, read


def noedit_auditors(root):
    """A no-edit auditor remains exposed if the author later decides to edit."""
    names = set()
    for path in root.glob("noedit-*.json"):
        item = read(path)
        require(path.name == "noedit-"+digest(item)+".json" and text(item.get("auditor")),
                "Changed no-edit audit history.")
        names.add(item["auditor"])
    return names


def remember_noedit(root, row):
    path = root/("noedit-"+digest(row)+".json")
    if path.exists():
        require(read(path) == row, "Changed no-edit audit history.")
    else:
        put(path, row)


def findings(assessment):
    """Authorship and audit metadata are separate from what was found."""
    return {tag: {k:v for k,v in row.items() if k not in ("audit", "auditor", "audit_inputs")}
            for tag,row in assessment["results"].items()}


def packet(data, scripts):
    assessment = data["assessment"]
    return digest([data["log_sha256"], scripts, findings(assessment),
                   {key: assessment.get(key) for key in ("finalists", "change", "withdrawal", "no_rival")}])


def roles(assessment):
    auditors = {row["auditor"] for row in assessment["results"].values() if row["outcome"] != "NOT_RUN"}
    readers = {row["agent"] for row in assessment.get("comparisons", [])}
    return auditors, readers


def corrections(history, data, retired):
    """Compare even a reintroduced ID with its most recent approved meaning."""
    prior = history[-1] if history else None
    latest = {}
    for entry in history:
        latest.update(findings(entry["assessment_data"]["assessment"]))
    active = findings(prior["assessment_data"]["assessment"]) if prior else {}
    current = findings(data["assessment"])
    changed = active.keys() - current.keys()
    for tag in current.keys() & latest.keys():
        # A first completion adds evidence. Dispositions still cover any
        # reinstatements, including those from an unrun prerequisite.
        if (tag not in active or (current[tag] != latest[tag] and not
                (latest[tag]["outcome"] == "NOT_RUN" and current[tag]["outcome"] != "NOT_RUN"))):
            changed.add(tag)
    restored = set(prior["retired"] if prior else ()) - set(retired)
    if changed or restored:
        notice = data.get("supersession")
        prompt = (f"Explicit supersession required for results {sorted(changed)} and "
                  f"reinstatements {sorted(restored)} against previous preedit {digest(prior)}")
        fields(notice, ("author", "approval"), prompt)
        require(notice.get("previous") == digest(prior), prompt)
        for key, ids in (("results", changed), ("reinstatements", restored)):
            exact(notice.get(key), sorted(ids), prompt+" "+key)
            fields(notice[key], ids, prompt+" "+key)
    else:
        require("supersession" not in data or (prior and
                data["supersession"] == prior["assessment_data"].get("supersession")),
                "Remove stale supersession. No previous results or retirements changed.")


def validate(history, data, scripts, state, exposed):
    """Check a proposed append against all previous immutable versions."""
    prior = history[-1] if history else None
    assessment = data["assessment"]
    old_data = prior["assessment_data"] if prior else {}
    audits, readers = roles(assessment)
    past_audits, past_readers = set(), set()
    for entry in history:
        a, r = roles(entry["assessment_data"]["assessment"])
        past_audits.update(a)
        past_readers.update(r)
    require(not (audits & past_readers or readers & past_audits or (audits | readers) & exposed),
            "Use independent reviewers. Earlier compute, blind and no-edit roles cannot be exchanged.")
    corrections(history, data, state.get("retired", []))
    expected = dict(log_sha256=data["log_sha256"], scripts=scripts)
    changed_log = prior and old_data["log_sha256"] != data["log_sha256"] and past_audits
    for tag,row in assessment["results"].items():
        if row["outcome"] == "NOT_RUN":
            continue
        previous = old_data.get("assessment", {}).get("results", {}).get(tag, {})
        if scripts or changed_log or "audit_inputs" in previous or "audit_inputs" in row:
            require(row.get("audit_inputs") == expected,
                    f"{tag}: obtain a fresh assessment and compute audit. Record audit_inputs "
                    + json.dumps(expected, sort_keys=True))
    key = packet(data, scripts)
    changed = prior and packet(old_data, prior["scripts"]) != key
    old_checks = old_data.get("assessment", {}).get("comparisons", [])
    for i,check in enumerate(assessment.get("comparisons", [])):
        if changed or "packet_sha256" in check:
            require(check.get("packet_sha256") == key,
                    "Use fresh independent Gate 2 readers on the revised material. "
                    "Each comparison must attest packet_sha256 "+key+".")
        if check["agent"] in past_readers:
            require(not changed and i < len(old_checks) and check == old_checks[i],
                    "Use fresh independent Gate 2 readers or replay the unchanged reading in its original seat.")
