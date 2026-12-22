"""Carry scientific holds and disputes from sealed receipts into the claim decisions."""
from __future__ import annotations

import collections
import re

import ms_adjudication as audit


def findings(received):
    # Number in the original array, including non-adverse entries.
    return {f"{tag}:{n}": row for tag, receipt in received.items()
            for n, row in enumerate(receipt["findings"], 1)
            if row["verdict"] in ("hold", "dispute")}


def references(row, claims):
    ids = set(row.get("claims", ()))
    ids.update(re.findall(r"(?<![A-Za-z0-9])C[1-9][0-9]*(?![A-Za-z0-9])", row["claim"]))
    # The matrix can postdate the original report. Never infer that a task
    # disputes *every* claim that cites it.
    if claims:
        ids.update(audit.copied_claims(row["claim"], claims))
    return ids


def validate_finding(row, tag):
    ids = row.get("claims", [])
    audit.require(isinstance(ids, list) and all(isinstance(cid, str) and
                  re.fullmatch(r"C[1-9][0-9]*", cid) for cid in ids)
                  and len(ids) == len(set(ids)), f"{tag}: expected distinct finding claim IDs.")


def proposals(matrix, received):
    """Wave 7 may propose a resolution. Silence is never a resolution."""
    issues, claims = findings(received), matrix["claims"]
    routes = matrix.get("objections", {})
    audit.require(isinstance(routes, dict) and routes.keys() <= issues.keys(),
                  "Map objections only by task and one-based finding number, e.g. W3-0001:1.")
    for ref, route in routes.items():
        name = "objection:" + ref
        audit.exact(route, ("claims", "disposition", "reason"), name)
        audit.fields(route, ("reason",), name)
        kind = route["disposition"]
        audit.require(kind in ("hold", "resolved", "excluded"),
                      f"{name}: propose hold, resolved or excluded.")
        audit.refs(route["claims"], claims, name, optional=kind != "resolved")
        missing = references(issues[ref], claims).intersection(claims) - set(route["claims"])
        audit.require(not missing, f"{name}: retain named claims {sorted(missing)}.")
    return routes


def assign(work, routes):
    # Every final reader is fresh. Release the findings after blind readings.
    for ref, route in sorted(routes.items()):
        if route["disposition"] != "hold":
            reader = min(work, key=lambda tag: (len(work[tag]), tag))
            work[reader].append("objection:" + ref)


def check(key, row, frozen):
    if key.startswith("objection:"):
        audit.require(row["verdict"] in ("pass", "hold"),
                      f"{key}: independently confirm the disposition or hold it.")
        if row["verdict"] == "pass":
            audit.fields(row, ("source", "test", "result"), key)
            audit._check_source(row["source"], frozen, key)


def reconcile(claims, routes, received, decisions, source_holds):
    """Late or unconfirmed objections withhold only the affected evidence."""
    holds = collections.defaultdict(list)
    for cid, reason in source_holds.items():
        holds[cid].append(reason)
    for ref, row in findings(received).items():
        key = "objection:" + ref
        route = routes.get(ref, {})
        ids = sorted((references(row, claims) & claims.keys()).union(route.get("claims", ())))
        if key in decisions:
            decision = dict(decisions[key])
        else:
            reason = ("Raised in Wave 8, no independent disposition." if ref.startswith("W8-")
                      else route.get("reason", "No Wave 7 disposition verified."))
            decision = dict(verdict="hold", reason=reason)
        if decision["verdict"] != "pass":
            for cid in ids:
                holds[cid].append(key)
            if not ids:
                decision["reason"] += " Unmapped objection. Establish its scope before relying on this review."
        decisions[key] = dict(decision, claims=ids, outcome=row["outcome"])
    for cid, reasons in sorted(holds.items()):
        key = "claim:" + cid
        direct = decisions[key]
        if direct["verdict"] == "pass":
            decisions[key] = dict(verdict="hold", reason="Unresolved evidence — " + ", ".join(reasons),
                                  direct_review=direct)


def open_items(decisions):
    return {key: dict(claims=row["claims"], reason=row["outcome"] + " — " + row["reason"])
            for key, row in decisions.items()
            if key.startswith("objection:") and row["verdict"] == "hold"}


def render(received, decisions, routes):
    """Put evidence, proposed disposition and independent response side by side."""
    issues = findings(received)
    if not issues:
        return []
    lines = ["## Scientific objections", ""]
    safe = audit.safe
    readers = {key: tag for tag, rec in received.items() if tag.startswith("W8-")
               for key in rec["checks"] if key.startswith("objection:")}
    for ref, row in issues.items():
        key = "objection:" + ref
        tag = ref.split(":")[0]
        decision = decisions[key]
        status = "held" if decision["verdict"] != "pass" else routes[ref]["disposition"]
        links = ", ".join(decision["claims"]) or "no mapped claim"
        lines.extend([f"- [{ref}](inbox/{tag}.json) · {row['verdict']} · **{status}** · {links}",
                      "  - " + " — ".join(safe(row[k]) for k in ("claim", "source", "test", "outcome"))])
        if ref in routes:
            lines.append("  - Proposed " + routes[ref]["disposition"] + " — " + safe(routes[ref]["reason"]))
        if key in readers:
            reader = readers[key]
            lines.append(f"  - [{reader}](inbox/{reader}.json) — " + safe(decision["reason"]))
        else:
            lines.append("  - " + safe(decision["reason"]))
    return [*lines, ""]
