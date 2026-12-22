"""Claim-specific evidence for dispatch v3. Validate provenance, never infer what a paper says."""
from __future__ import annotations

import datetime
import re

from ms_adjudication import exact, fields, refs, require, safe


_COMMON = ("claim", "query", "date", "route", "scope", "limits", "fallback", "outcome", "account")
_DETAIL = {
    "blocked": (),
    "no-match": ("control",),
    "metadata": ("source",),
    "abstract": ("source", "version", "published", "locator"),
    "passage": ("source", "version", "published", "locator"),
}
_CLAIM = re.compile(r"C[1-9][0-9]*")


def validate_search(job, receipt):
    """The public query and the reader's initial account precede private comparison."""
    tag = job["id"]
    require(job["wave"] not in (1, 3) and "whole_read" not in job and "opening_read" not in job,
            f"{tag}: keep literature searches separate from blind reading and reconstruction.")
    require("search_status" not in receipt, f"{tag}: use a single outcome per entry in searches.")
    access = receipt.get("search_access")
    if job["wave"] == 5 and (job.get("worker") == 0 or receipt.get("agent") == "coordinator"):
        require(access == "exposed" and receipt.get("exposure") == "compromised",
                f"{tag}: the coordinator already knows the private answers. "
                "Record exposed search_access and compromised exposure.")
    require(access == "after-lock" or
            (access == "exposed" and receipt.get("exposure") == "compromised") or
            (access == "source-only" and job["wave"] != 5),
            f"{tag}: record search_access after-lock or disclose exposure as compromised.")
    searches = receipt.get("searches")
    require(isinstance(searches, list) and searches, f"{tag}: record searches, including blocked attempts.")
    for i, row in enumerate(searches, 1):
        name = f"{tag}:{i} search"
        fields(row, _COMMON, name)
        require(_CLAIM.fullmatch(row["claim"]), f"{name}: require a claim ID such as C1.")
        require(row["outcome"] in _DETAIL, f"{name}: unknown search outcome.")
        names = _COMMON + _DETAIL[row["outcome"]]
        exact(row, names, name)
        fields(row, names, name)
        try:
            searched = datetime.date.fromisoformat(row["date"])
        except ValueError:
            raise ValueError(f"{name}: use a real YYYY-MM-DD search date.") from None
        require(searched.isoformat() == row["date"], f"{name}: use a YYYY-MM-DD search date.")
        if "published" in row:
            published = row["published"]
            suffix = {4: "-01-01", 7: "-01", 10: ""}
            try:
                first = datetime.date.fromisoformat(published + suffix[len(published)])
            except (KeyError, ValueError):
                raise ValueError(f"{name}: use YYYY, YYYY-MM or YYYY-MM-DD for the public version.") from None
            require(first.isoformat().startswith(published) and first <= searched,
                    f"{name}: give a real publication date no later than the search.")


def _eligible(receipt):
    return (receipt.get("exposure") != "compromised" and receipt.get("history") != "exposed"
            and receipt.get("external_access") != "exposed"
            and receipt.get("search_access") in ("after-lock", "source-only"))


def validate_prior_work(plan, data, received, eligible):
    """Require a disposition for every searched claim, even when a reader was excluded."""
    records, gaps = {}, {}
    for job in plan["jobs"]:
        if job["wave"] != 5 or "literature" not in job:
            continue
        tag = job["id"]
        receipt = received[tag]
        validate_search(job, receipt)
        for i, row in enumerate(receipt["searches"], 1):
            ref = f"{tag}:{i}"
            cid = row["claim"]
            if tag in eligible and _eligible(receipt) and row["outcome"] in ("passage", "no-match"):
                records[ref] = row
            else:
                gaps.setdefault(cid, set()).add(ref)
    work = data.get("prior_work")
    require(isinstance(work, dict) and all(_CLAIM.fullmatch(cid) for cid in work),
            "Map prior_work by claim ID, including gaps.")
    missing = (set(gaps) | {r["claim"] for r in records.values()}) - work.keys()
    require(not missing, f"Record prior_work for {sorted(missing)}, including blocked searches.")
    cited = set()
    for cid, decision in work.items():
        name = "prior work for " + cid
        fields(decision, ("status", "reason"), name)
        status = decision["status"]
        require(status in ("verified", "no-match", "gap"), name + ": use verified, no-match or gap.")
        pending = gaps.get(cid, set()) if status == "verified" else set()
        keys = ("status", "reason", "records") + (("resolutions",) if pending else ())
        exact(decision, keys, name)
        required = "passage" if status == "verified" else status
        allowed = {ref for ref, r in records.items() if r["claim"] == cid and r["outcome"] == required}
        refs(decision["records"], allowed, name + " records", optional=status == "gap")
        cited.update(ref.split(":")[0] for ref in decision["records"])
        if pending:
            exact(decision["resolutions"], sorted(pending), name + " resolutions")
            fields(decision["resolutions"], pending, name + " resolutions")
        if status == "no-match":
            require(cid not in gaps and not any(r["claim"] == cid and r["outcome"] == "passage"
                                                for r in records.values()),
                    name + ": an unresolved lead or inspected passage cannot become a negative search.")
    require(set(data["checks"]) == cited,
            "The prior work checks must match the eligible Wave 5 records credited under prior_work.")


def priority_scope(hierarchy, proposals):
    """An uncovered central comparison needs a hold. Other gaps stay local."""
    central = proposals["role_claims"].get("central", [])
    work = hierarchy["prior_work"]
    levels = {work.get(cid, {}).get("status", "gap") for cid in central}
    if not levels or "gap" in levels or "prior_gap" in hierarchy:
        return "gap"
    return "no-match" if "no-match" in levels else "verified"


def validate_sources(hierarchy, claims, cards, received):
    """Bind new citations and declared source dependencies to inspected evidence before sealing."""
    work = hierarchy["prior_work"]
    unknown = work.keys() - claims.keys()
    require(not unknown or (not claims and "prior_gap" in hierarchy),
            f"Register prior_work claim IDs in claims.json: {sorted(unknown)}.")
    direct = {}
    for tag, receipt in received.items():
        for i, row in enumerate(receipt.get("searches", ()), 1):
            cid = row["claim"]
            require(cid in claims or (not claims and "prior_gap" in hierarchy),
                    f"{tag}:{i}: register the search claim {cid}.")
            if _eligible(receipt) and row["outcome"] in ("abstract", "passage"):
                direct.setdefault(cid, set()).add(f"{tag}:{i}")
    from ms_reports import card_category
    citations = {key for key, card in cards.items()
                 if card_category(card["fields"]).lower().replace("-", "_") in
                 ("add_citation", "replace_secondary_citation")}
    covered = set()
    for cid, claim in claims.items():
        links = claim.get("source_checks", {})
        require(isinstance(links, dict) and links.keys() <= set(claim["cards"]) | {"claim"},
                f"{cid}: source_checks must reference this claim or its own cards.")
        for item, ids in links.items():
            refs(ids, direct.get(cid, set()), f"{cid} {item} source_checks")
        if "literature" in claim:
            need = claim["literature"]
            require(need in ("source", "priority"), f"{cid}: literature must be source or priority.")
            if claim["use"] == "supported":
                if need == "priority":
                    require(work.get(cid, {}).get("status") == "verified",
                            f"{cid}: withhold priority without a verified prior-work comparison.")
                else:
                    require("claim" in links, f"{cid}: withhold or provide direct source_checks for claim.")
        for card in citations.intersection(claim["cards"]):
            if card in claim.get("corrections", {}) or card in claim.get("context", {}):
                continue
            require(card in links, f"{cid}: provide source_checks for {card} or omit this citation.")
            covered.add(card)
    require(citations <= covered,
            f"Link citation cards to directly supported claims: {sorted(citations-covered)}.")


def render_prior_work(work, received):
    lines = []
    for cid, item in work.items():
        lines.extend([f"**{cid} · {item['status']}** — {safe(item['reason'])}", ""])
        for ref in item["records"]:
            tag, index = ref.split(":")
            row = received[tag]["searches"][int(index)-1]
            keys = ("source", "version", "published", "locator") if row["outcome"] == "passage" else (
                "route", "date", "scope", "limits")
            details = " · ".join(safe(row[k]) for k in keys)
            lines.extend([f"[{ref}](inbox/{tag}.json) · {details}", ""])
        for ref, reason in item.get("resolutions", {}).items():
            lines.extend([f"Gap {ref} — {safe(reason)}", ""])
    if any(item["status"] == "no-match" for item in work.values()):
        lines.extend(["No match means only within the recorded scope. Priority remains unestablished.", ""])
    return lines
