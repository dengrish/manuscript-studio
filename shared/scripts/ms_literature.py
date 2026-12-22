"""Claim-specific evidence for dispatch v3 and v4. Validate provenance, never infer what a paper says."""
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
_PLACEHOLDER = re.compile(r"(?:[?—-]+|tbd|tba|todo|unknown|n/?a|pending|placeholder|none)[.]?", re.I)


def _substantive(value, name):
    require(not _PLACEHOLDER.fullmatch(value.strip()), f"{name}: replace the placeholder or record a gap.")


def validate_search(job, receipt, *, dispatch_version=3):
    """The public query and the reader's initial account precede private comparison."""
    tag = job["id"]
    require(job["wave"] not in (1, 3) and "whole_read" not in job and "opening_read" not in job,
            f"{tag}: keep literature searches separate from blind reading and reconstruction.")
    require("search_status" not in receipt, f"{tag}: use a single outcome per entry in searches.")
    current = dispatch_version >= 4
    access = receipt.get("search_access")
    if job["wave"] == 5 and (job.get("worker") == 0 or receipt.get("agent") == "coordinator"):
        require(access == "exposed" and receipt.get("exposure") == "compromised",
                f"{tag}: the coordinator already knows the private answers. "
                "Record exposed search_access and compromised exposure.")
    require(access == "after-lock" or
            (access == "exposed" and receipt.get("exposure") == "compromised") or
            (access == "source-only" and (current or job["wave"] != 5)),
            f"{tag}: record search_access after-lock or disclose exposure as compromised.")
    searches = receipt.get("searches")
    require(isinstance(searches, list) and searches, f"{tag}: record searches, including blocked attempts.")
    phased = current and (job.get("ingest_after_lock") or
                          any(isinstance(r, dict) and "phase" in r for r in searches))
    # "first" describes timing only. A compromised coordinator or a reused
    # reader does not regain independent credit by logging a pre-intake search.
    directed = False
    for i, row in enumerate(searches, 1):
        name = f"{tag}:{i} search"
        fields(row, _COMMON, name)
        require(_CLAIM.fullmatch(row["claim"]), f"{name}: require a claim ID such as C1.")
        require(row["outcome"] in _DETAIL, f"{name}: unknown search outcome.")
        names = _COMMON + _DETAIL[row["outcome"]]
        if phased:
            # In a mixed assignment, a single receipt can straddle the intake lock.
            phase = row.get("phase")
            require(phase == "directed" or (phase == "first" and not directed),
                    f"{name}: mark phase first before intake and directed thereafter.")
            directed = phase == "directed"
            names += ("phase",)
        exact(row, names, name)
        fields(row, names, name)
        try:
            searched = datetime.date.fromisoformat(row["date"])
        except ValueError:
            raise ValueError(f"{name}: use a real YYYY-MM-DD search date.") from None
        require(searched.isoformat() == row["date"], f"{name}: use a YYYY-MM-DD search date.")
        if current:
            require(searched <= datetime.date.today(), f"{name}: search date is in the future.")
            for key in ("account", "source", "version", "locator", "control"):
                if key in row:
                    _substantive(row[key], name + " " + key)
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


def _other_evidence(seen, decision, name):
    """Deduplicate identical findings. Reconcile *all* versions even if all were credited."""
    if len(seen) <= 1:
        return set()
    credited = decision.get("records")
    require(isinstance(credited, list), name + ": provide a list of records.")
    first = next(iter(seen.values()))
    if all(row == first for row in seen.values()):
        return set()
    kept = [row for ref, row in seen.items() if ref in credited]
    pending = {ref for ref, row in seen.items() if row not in kept}
    # Identifiers can differ across releases. Do not silently drop a second
    # inspected source or a different account of the same version.
    inspected = {ref: row for ref, row in seen.items() if row["outcome"] == "passage"}
    first_passage = next(iter(inspected.values()), None)
    if any(row != first_passage for row in inspected.values()):
        pending.update(inspected)
    return pending


def validate_prior_work(plan, data, received, eligible):
    """Require a disposition for every searched claim, even when a reader was excluded."""
    version = plan.get("dispatch_version", 3)
    records, gaps, by_claim = {}, {}, {}
    for job in plan["jobs"]:
        if job["wave"] != 5 or "literature" not in job:
            continue
        tag = job["id"]
        receipt = received[tag]
        validate_search(job, receipt, dispatch_version=version)
        independent = tag in eligible and _eligible(receipt)
        if version >= 4:
            independent = (independent and not job.get("prior_exposure")
                           and receipt.get("exposure") == "blind"
                           and receipt["search_access"] == "after-lock")
        for i, row in enumerate(receipt["searches"], 1):
            ref = f"{tag}:{i}"
            cid = row["claim"]
            by_claim.setdefault(cid, {})[ref] = row
            if (independent and row.get("phase") != "directed"
                    and row["outcome"] in ("passage", "no-match")):
                records[ref] = row
            else:
                gaps.setdefault(cid, set()).add(ref)
    work = data.get("prior_work")
    require(isinstance(work, dict) and all(_CLAIM.fullmatch(cid) for cid in work),
            "Map prior_work by claim ID, including gaps.")
    missing = by_claim.keys() - work.keys()
    require(not missing, f"Record prior_work for {sorted(missing)}, including blocked searches.")
    cited = set()
    for cid, decision in work.items():
        name = "prior work for " + cid
        fields(decision, ("status", "reason"), name)
        status = decision["status"]
        require(status in ("verified", "no-match", "gap"), name + ": use verified, no-match or gap.")
        if status == "no-match":
            require(cid not in gaps and not any(r["outcome"] == "passage" for r in by_claim.get(cid, {}).values()),
                    name + ": an unresolved lead or inspected passage cannot become a negative search.")
        pending = set(gaps.get(cid, ())) if status == "verified" else set()
        if version >= 4:
            _substantive(decision["reason"], name + " reason")
            pending.update(_other_evidence(by_claim.get(cid, {}), decision, name))
        keys = ("status", "reason", "records") + (("resolutions",) if pending else ())
        exact(decision, keys, name)
        required = "passage" if status == "verified" else status
        allowed = {ref for ref, r in records.items() if r["claim"] == cid and r["outcome"] == required}
        refs(decision["records"], allowed, name + " records", optional=status == "gap")
        cited.update(ref.split(":")[0] for ref in decision["records"])
        if pending:
            exact(decision["resolutions"], sorted(pending), name + " resolutions")
            fields(decision["resolutions"], pending, name + " resolutions")
            if version >= 4:
                for ref, reason in decision["resolutions"].items():
                    _substantive(reason, name + " resolution " + ref)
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


def validate_sources(hierarchy, claims, cards, received, *, dispatch_version=3):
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
    if dispatch_version >= 4:
        # Apply the same evidence rule across all specialist reports. Pure callout
        # repairs have their own category, crossref_only.
        codes = {"addcitation", "insertcitation", "replacecitation", "replacesecondarycitation",
                 "citationinsertion", "citationreplacement", "crossreforcitation"}
        citations = {key for key, card in cards.items()
                     if re.sub("[-_]", "", card_category(card["fields"])).casefold() in codes}
    else:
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
            if dispatch_version < 4 or claim.get("use") == "supported":
                covered.add(card)
    require(citations <= covered,
            f"Link citation cards to directly supported claims: {sorted(citations-covered)}.")


def validate_reconciliation(plan, hierarchy, claims, received, decisions, *, central=()):
    """Review all further evidence, even on a hold. Return claim-specific scientific holds."""
    if plan.get("dispatch_version", 0) < 4:
        return {}
    designated = {job["id"] for job in plan["jobs"] if job["wave"] == 5 and "literature" in job}
    later = {}
    for tag, receipt in received.items():
        for i, row in enumerate(receipt.get("searches", ()), 1):
            ref = f"{tag}:{i}"
            require(row["claim"] in claims or (not claims and "prior_gap" in hierarchy and tag in designated),
                    f"{ref}: register the search claim {row['claim']} before closing the review.")
            if tag not in designated:
                later[ref] = row
    check = decisions["hierarchy"]
    work = hierarchy["prior_work"]
    if check["verdict"] == "hold" and "priority_scope" in check:
        require(check["priority_scope"] == "gap", "On a hold, omit priority_scope or use gap.")
    if check.get("priority_scope") == "no-match":
        require(check["verdict"] == "pass" and any(v["status"] == "no-match" for v in work.values()),
                "Remove unsupported priority_scope no-match from a held or unsearched comparison.")
    priorities = {cid for cid, claim in claims.items()
                  if claim.get("literature") == "priority" and claim.get("use") == "supported"}
    if check.get("recused"):
        return {cid: "Unreviewed source evidence after recusal. " + check["reason"]
                for cid in priorities.union(row["claim"] for row in later.values())}
    affected = check.get("affected_claims", [])
    refs(affected, claims, "hierarchy affected_claims", optional=True)
    require(not affected or check["verdict"] == "hold", "Hold the hierarchy for a scientific objection.")
    if check["verdict"] == "hold" and "affected_claims" not in check:
        # A presentation-only hold leaves scientific support unchanged. Never
        # infer which named claims a reviewer meant to dispute from free text.
        named = any(re.search(r"(?<!\w)C[1-9][0-9]*(?!\w)", check.get(k, ""))
                    for k in ("reason", "priority", "evidence", "comparison", "placement"))
        require(not priorities and not named,
                "Record hierarchy affected_claims or [] for a presentation-only hold.")
    resolutions = check.get("search_resolutions", {})
    exact(resolutions, sorted(later), "hierarchy search_resolutions")
    holds = {cid: [check["reason"]] for cid in affected}
    for ref, row in later.items():
        cid = row["claim"]
        entry = resolutions[ref]
        name = f"hierarchy search_resolutions {ref} for {cid}"
        exact(entry, ("effect", "reason"), name)
        fields(entry, ("effect", "reason"), name)
        _substantive(entry["reason"], name)
        effect = entry["effect"]
        require(effect in ("consistent", "unrelated", "hold"),
                name + ": explain agreement, a scope difference or a scientific hold.")
        if work.get(cid, {}).get("status") == "no-match" and row["outcome"] != "no-match":
            require(effect != "consistent",
                    name + ": explain why this evidence is unrelated to the negative search or hold the claim.")
        if effect == "hold":
            holds.setdefault(cid, []).append(ref + " — " + entry["reason"])
    require(not set(holds).intersection(central) or check["verdict"] == "hold",
            "Hold the hierarchy for unresolved evidence on a central claim.")
    return {cid: "Unresolved source evidence " + " / ".join(reasons) for cid, reasons in holds.items()}


def source_line(ref, received):
    """A local evidence link with the version and access level, without sharing search terms."""
    tag, index = ref.split(":")
    receipt = received[tag]
    row = receipt["searches"][int(index)-1]
    keys = ("source", "version", "published", "locator") if "source" in row else (
        "route", "date", "scope", "limits")
    parts = [safe(row[k]) for k in keys if k in row]
    parts.append(row["outcome"])
    if (receipt.get("search_access") == "source-only" or row.get("phase") == "directed"
            or receipt.get("exposure") == "informed"):
        parts.append("directed check")
    if not _eligible(receipt):
        parts.append("excluded")
    return f"[{ref}](inbox/{tag}.json) · " + " · ".join(parts)


def render_prior_work(work, received, *, decisions=None):
    if decisions is not None:
        return _render_reconciled(work, received, decisions)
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


def _render_reconciled(work, received, decisions):
    """Keep the original search and subsequent review together, even on a hold."""
    check = decisions["hierarchy"]
    updates = check.get("search_resolutions", {})
    by_claim = {}
    for tag, receipt in received.items():
        for i, row in enumerate(receipt.get("searches", ()), 1):
            by_claim.setdefault(row["claim"], {})[f"{tag}:{i}"] = row
    lines = []
    for cid in dict.fromkeys([*work, *by_claim]):
        item = work.get(cid, {})
        status = item.get("status", "source check only")
        held = (check["verdict"] != "pass" or
                any(decisions.get(key + cid, {}).get("verdict", "pass") != "pass"
                    for key in ("claim:", "challenge:")) or
                any(updates.get(ref, {}).get("effect") == "hold" for ref in by_claim.get(cid, {})))
        label = "comparison on hold" if held and status in ("no-match", "verified") else status
        lines.extend([f"**{cid} · {label}**", ""])
        if item:
            prefix = "Initial assessment — " if held else ""
            lines.extend([prefix + safe(item["reason"]), ""])
        if status == "no-match" and not held:
            lines.extend(["Search limited to the recorded scope. Priority remains unestablished.", ""])
        for ref, row in by_claim.get(cid, {}).items():
            lines.extend([source_line(ref, received), ""])
            if ref in updates:
                entry = updates[ref]
                lines.extend([f"Review · {entry['effect']} — {safe(entry['reason'])}", ""])
            elif ref in item.get("resolutions", {}):
                lines.extend(["Resolution — " + safe(item["resolutions"][ref]), ""])
            elif check.get("recused") and ref not in item.get("records", ()):
                lines.extend(["Unreviewed after recusal — " + safe(check["reason"]), ""])
            elif ref not in item.get("records", ()):
                lines.extend(["Recorded account — " + safe(row["account"]), ""])
    return lines
