"""Post-synthesis comparison. The host supplies independent readers and makes approved edits."""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
import secrets
import sys
import tempfile

import ms_position as position
import ms_revision as revision
from ms_adjudication import dependency_cycle, exact, fields, refs, require, safe, text
from ms_core import load_snapshot_manifest, sha256_file
from ms_reports import card_status
import ms_lifecycle as lifecycle
from ms_review import close, digest, load_plan, location, publish_once, put, read

AXES = ("correctness", "novelty", "impact", "story", "comprehension", "accessibility",
        "writing", "density", "placement", "figures", "utility", "memorability")
ROLES = ("whole", "sections", "strengths")
CHECKS = ("science", "integrity", "readability", "figures", "scope")
FRESH = revision.FRESH
MAX_REPAIRS = 2


def suggested(n):
    """Planning advice only. A review workforce never authorizes extra workers."""
    return next((k for limit, k in ((20,8), (100,20), (200,30), (300,40)) if n <= limit), 60)


def file_hash(p):
    require(p.is_file() and not p.is_symlink() and p.resolve()==p, f"Missing or linked file: {p}")
    return sha256_file(p)


def saved(root, name, data):
    """Immutable checkpoint with an explicit input seal."""
    put(root/name, dict(data=data, sha256=digest(data)))


def load(root, name):
    entry = read(root/name)
    require(entry["sha256"] == digest(entry["data"]), f"Changed checkpoint: {name}")
    return entry["data"]


def files_at(paths):
    return {f["id"]:file_hash(Path(f["path"])) if Path(f["path"]).exists() else None
            for f in paths}


def baseline(plan):
    folder = Path(plan["backup"])
    require(file_hash(folder/"manifest.json")==plan["manifest"], "Snapshot manifest changed.")
    for row in plan["files"]:
        path = Path(row["path"])
        require(not path.is_symlink() and path.resolve()==path, "Refusing linked candidate.")
        if row["old"]:
            src = Path(row["old"])
            require(src.parent == folder/"files" and file_hash(src)==row["hash"],
                    f"Corrupt original: {row['id']}")
    if plan["prior"]:
        require(file_hash(Path(plan["prior"]))==plan["prior_hash"], "Earlier strengths changed.")


def active_structure(rdir):
    from ms_review import REPORTS
    from ms_reports import parse_report
    return parse_report(rdir/REPORTS["ms-structure"])["cards"]


def legacy_dependencies(claims, source):
    """Schema 6 did not collect prerequisites. Do not silently invent independent claims."""
    require(source, "For a new schema 6 comparison supply --claim-dependencies with the "
                    "rechecked depends list and basis for each verified claim.")
    graph = read(Path(source))
    exact(graph, claims, "Reassess all verified claims")
    for cid, item in graph.items():
        fields(item, ("basis",), cid+" review of legacy dependencies")
        refs(item.get("depends"), graph, cid+" legacy prerequisites", optional=True)
    require(not dependency_cycle({k:v["depends"] for k,v in graph.items()}),
            "Cyclic scientific claim prerequisites.")
    return graph


def opening_asset(deep, review):
    """Only an explicitly identified rendering has to be a tracked comparison asset."""
    if review["schema"] >= 4:
        source = read(deep/"advance.json")["figure"].get("source")
        if source:
            entry = next((f for f in review["sources"] if f["id"] == source), None)
            require(entry and entry["role"]=="evidence", "Unknown rendered first figure.")
            return Path(entry["path"])


def review_scope(deep, approval):
    """Freeze obligations from the checked placement ledger, even before a receipt exists."""
    proposed = {r["card"] for r in read(deep/"placements.json") if r.get("card")}
    withheld = set(approval["unresolved"]) | set(approval["dropped"])
    return dict(final=file_hash(deep/"final.json"), proposed=sorted(proposed),
                required=sorted(proposed - withheld))


@contextmanager
def unpublished(destination):
    """Keep the plan or round private until its checkpoint and inbox are usable."""
    with tempfile.TemporaryDirectory(prefix=".comparison-", dir=destination.parent) as tmp:
        stage = Path(tmp)/destination.name
        stage.mkdir()
        yield stage
        require(not destination.exists() and not destination.is_symlink(),
                f"Comparison already exists: {destination}. Run regression-status to resume.")
        stage.rename(destination)


def _research_handoff(root, plan=None):
    """Bind the whole research record, including abandoned attempts and prior actors."""
    from ms_research import handoff
    research = handoff(root.parent)
    if plan is not None:
        require(plan.get("research_seal") == (research["seal"] if research is not None else None),
                "Research evidence changed after comparison planning.")
        if research is not None:
            require(set(research["excluded"]) <= set(plan["excluded"]),
                    "Missing prior research actors in the exclusion roster.")
            base = plan["position"]
            for tag, row in research["experiments"].items():
                require(tag in base["experiments"] and tag not in base["optional"]
                        and base["targets"].get(tag) == row["targets"],
                        f"{tag}: missing or changed research obligation.")
    return research


def separate_research(plan, identities):
    if plan.get("research_seal"):
        prior = {name.casefold() for name in plan["excluded"]}
        require(all(text(name) and name.strip().casefold() not in prior for name in identities),
                "Use fresh host identities independent of research, review and editing.")


def create(root, args):
    require(not root.exists(), "Use regression-status to resume this comparison.")
    require(args.workers >= 3, "Reserve a separate reader for each of the three roles.")
    require(all(text(x) for x in args.editor), "Supply the editor's host identity.")
    backup = Path(args.before).resolve(strict=True)
    manifest = load_snapshot_manifest(backup)
    entries = {Path(e["original_path"]): e for e in manifest["files"]}
    require(len(entries)==len(manifest["files"]), "Repeated snapshot path.")
    blocked = {"coordinator", *[x.strip() for x in args.editor]}
    deep = root.parent/"deep"
    frozen = {}
    bundle = {}
    strategy = None
    opening = None
    dependency_path = getattr(args, "claim_dependencies", None)
    scope = None
    if (deep/"plan.json").exists():
        from ms_reports import review_report_dir
        require(review_report_dir(deep.parent)==deep.parent,
                "This review is archived. Start a new run for another comparison.")
        review = load_plan(deep)
        require(not review.get("review_only"), "This review-only plan cannot authorise revision. Use a new run.")
        approved = close(deep,review,True)
        scope = review_scope(deep, approved)
        opening = opening_asset(deep, review)
        if review["schema"]>=6:
            position.authorisation(args.thesis,args.authority,args.approval,
                                   approved["eligible_theses"],approved["direction"])
            strategy = dict(choice=args.thesis, authority=args.authority, approval=args.approval,
                            advice=approved["direction"], final=file_hash(deep/"final.json"),
                            claims=read(deep/"final.json")["verified_claims"])
            strategy["graph"] = {}
            if review["schema"]==6 and strategy["claims"]:
                strategy["graph"] = legacy_dependencies(strategy["claims"], dependency_path)
                dependency_path = None
            if review["schema"]>=7:
                claims = read(deep/"claims.json")["claims"]
                bundle = dict(quantities={cid:r["quantities"] for cid,r in claims.items() if r["quantities"]},
                              protected=[r for r in read(deep/"placements.json") if r["protected"]])
                bundle["holds"] = revision.initial_holds(review, claims, approved, strategy["claims"])
                strategy["graph"] = {cid:dict(depends=r["depends"], statement=r["statement"])
                                     for cid,r in claims.items()}
            if args.authority=="autonomous":
                require(not any(c["fields"]["Category"].strip("` ")=="full_rearchitecture"
                                and card_status(c["fields"])=="approved"
                                for c in active_structure(deep.parent)),
                        "Do not auto-approve a full rearchitecture.")
        blocked.update(read(deep/"inbox"/(job["id"]+".json"))["agent"] for job in review["jobs"])
        frozen = {Path(f["path"]):f["role"] for f in review["sources"] if f["role"] in ("main","supplement")}

    require(not dependency_path, "Use --claim-dependencies only with verified schema 6 claims.")
    if not strategy:
        require(not (args.thesis or args.authority or args.approval),
                "A new scientific direction requires a completed positioning review.")
        strategy = dict(choice="incumbent",claims=[])
    research = _research_handoff(root)
    imported = research["experiments"] if research is not None else {}
    experiments = list(args.experiment)
    experiments.extend(tag for tag in imported if tag not in args.experiment)
    require(len(set(experiments))==len(experiments) and
            all(re.fullmatch(r"[A-Z][A-Z0-9_-]*",tag) and tag not in strategy.get("graph",strategy["claims"]) and tag not in strategy["claims"]
                for tag in experiments), "Choose distinct experiment IDs.")
    require(strategy["choice"]!="pending" or experiments,
            "Defer the direction only when an approved experiment is still pending.")
    strategy["experiments"] = experiments
    optional = getattr(args, "optional_experiment", [])
    require(set(optional).isdisjoint(imported), "Cannot downgrade a research result to an optional experiment.")
    refs(optional, experiments, "Declare optional checks with --experiment first", optional=True)
    strategy["optional"] = optional
    graph = strategy.setdefault("graph",{})
    targets = {}
    for arg in args.tests_claim:
        tag, sep, values = arg.partition("=")
        require(sep and tag in experiments and tag not in targets, "Use --tests-claim EXP-ID=C1,C2 or EXP-ID=new.")
        targets[tag] = [] if values=="new" else values.split(",")
        refs(targets[tag],graph,tag+" planned claim IDs",optional=True)
    for tag, row in imported.items():
        refs(row["targets"], graph, tag+" research claim IDs", optional=True)
        require(tag not in targets or set(targets[tag]) == set(row["targets"]),
                f"{tag}: preserve the exact research targets.")
        targets[tag] = row["targets"]
    require(not graph or set(targets)==set(experiments),
            "Freeze the target of every planned analysis using --tests-claim EXP-ID=C1,C2 or EXP-ID=new.")
    strategy["targets"] = targets
    files, selected = [], {}
    for kind, paths in (("main",[args.draft]), ("supplement",args.supp), ("figure",args.figure),
                        ("companion",getattr(args,"companion",[])),
                        ("reader",getattr(args,"reader_companion",[]))):
        role = "companion" if kind=="reader" else kind
        for path in paths:
            raw = Path(path)
            require(not raw.is_symlink(), "Use real paths for comparison inputs.")
            path = raw.resolve()
            require(path in entries and path not in selected and root.parent not in path.parents,
                    f"Duplicate, internal or unsnapshotted input: {path}")
            if kind=="reader":
                require(path.suffix.casefold() in (".pdf",".docx"),
                        "Use --reader-companion for a reader-facing PDF or DOCX. "
                        "Track template bindings and compiled Markdown via --companion.")
            elif role=="figure":
                require(path.suffix.casefold() in revision.advance.RENDER_EXTENSIONS,
                        "Supply a rendered --figure. Track source and data files privately via --companion.")
            elif role!="companion":
                require(path.suffix.casefold() not in (".json",".jsonl",".yaml",".yml",".toml"),
                        "Keep binding and data files private via --companion.")
            entry = entries[path]
            selected[path] = role
            require(entry["existed"] or role!="main", "The baseline must contain a draft.")
            old = backup/entry["backup_rel"] if entry["existed"] else None
            require((file_hash(path)==entry["sha256"]) if old else not path.exists(),
                    f"Freeze the comparison before editing: {path}")
            files.append(dict(id=f"F{len(files)+1}", role=role, path=str(path),
                              old=str(old) if old else None, hash=entry.get("sha256")))
            if kind=="reader":
                files[-1]["reader"] = True
    if any(_template(f) for f in files):
        for path in entries:
            if path.name.casefold()=="numbers.json":
                require(selected.get(path)=="companion",
                        "Include snapshotted template bindings via --companion "+str(path))
        reader_files(files,"old")  # Fail before editing if there is no baseline to show.
    require(frozen.items() <= selected.items(), "Include the frozen main manuscript and all supplements.")
    scripts = []
    for source in getattr(args, "stage1_script", []):
        path = Path(source)
        require(not path.is_symlink() and path.suffix.casefold() in
                (".py",".r",".jl",".sh",".bash",".ps1",".js",".ts",".m",".sql",".pl",".rb",".lua"),
                "Use --stage1-script for an analysis script only.")
        item = next((f for f in files if f["path"]==str(path.resolve())), None)
        require(set(args.experiment).difference(imported) and item and item["role"]=="companion" and item["id"] not in scripts,
                "A Stage 1 patch needs --experiment and a distinct snapshotted --companion script.")
        scripts.append(item["id"])
    require(opening is None or selected.get(opening)=="figure",
            f"Include the reviewed opening visual via --figure {opening}, even for removal or replacement.")
    opening_id = next((f["id"] for f in files if Path(f["path"]) == opening), None)
    lifecycle.check_permission(args.reports_dir, selected, args.before)
    lifecycle.require_available(root, selected)
    prior = Path(args.prior).resolve(strict=True) if args.prior else None
    if prior:
        require(prior.name=="STRENGTHS.md" and prior.parent!=root, "Select a previous strengths record.")
    plan = dict(schema=2, evidence=bundle, release_scope=scope, opening_figure=opening_id, run=root.parent.name,
                workers=args.workers, position=strategy, excluded=sorted(blocked), files=files,
                prior=str(prior) if prior else None, prior_hash=file_hash(prior) if prior else None,
                backup=str(backup), manifest=file_hash(backup/"manifest.json"), nonce=secrets.token_hex(16))
    plan.update(preedit=1, stage1_scripts=scripts, approval_version=1,
                inline_opening=bool(frozen and (deep/"advance.json").exists()
                                    and "text" in (read(deep/"advance.json").get("figure") or {})))
    if research is not None:
        plan["research_seal"] = research["seal"]
        blocked.update(research["excluded"])
    initial_reports, reviewers = approval_reports(root, plan, outcomes={k:v["outcome"] for k,v in imported.items()})
    plan["initial_reports"] = sorted(initial_reports)
    plan["excluded"] = sorted(blocked | reviewers)
    baseline(plan)
    with unpublished(root) as stage:
        saved(stage,"plan.json",plan)
    return dict(workers=args.workers, state="baseline frozen", next="position-check after analyses, before editing",
                suggested_workers=suggested(review["workers"]) if frozen else None)


def _template(f):
    return f["role"] in ("main","supplement") and str(f["path"]).casefold().endswith(".template.md")


def reader_files(files, key, figures=None):
    """Project the tracked files onto the material authorised for this side only."""
    active = {f["id"]:f for f in files if f[key] and Path(f[key]).is_file()}
    renders = revision.render_map(files,key) if any(_template(f) for f in active.values()) else {}
    binaries = [f for f in active.values() if f["role"]=="companion" and f.get("reader") is True]
    for f in binaries:
        require(Path(f["path"]).suffix.casefold() in (".pdf",".docx"),
                "Only approved reader deliverables may accompany the text.")
    prose = []
    for f in active.values():
        if f["role"] not in ("main","supplement"):
            continue
        if not _template(f):
            prose.append(f)
        elif f["id"] in renders:
            # Scope locators address the render. Keep templates and bindings private.
            prose.append(dict(active[renders[f["id"]]], role=f["role"]))
        else:
            require(binaries, f["id"]+": a template needs a verified Markdown --companion "
                    "or a --reader-companion PDF or DOCX covering the template on both sides.")
    visuals = [f for f in active.values() if f["role"]=="figure"]
    if figures is not None:
        visuals = [active[tag] for tag in figures]
    require(all(Path(f["path"]).suffix.casefold() in revision.advance.RENDER_EXTENSIONS for f in visuals),
            "The figure roster contains a source file. Start a new comparison with rendered visuals.")
    for f in binaries+visuals:
        require(Path(f[key]).stat().st_size, f["id"]+": empty reader asset.")
    if not any(f["role"]=="main" for f in prose):
        return binaries+prose+visuals
    return prose+visuals+binaries


def _reader_inventory(roster, key):
    """A PDF or DOCX can be the entire main reading, with optional text supplements."""
    if any(f["role"]=="main" for f in roster):
        return revision.inventory(roster,key)
    assets = {f["id"]:{("asset",f["id"])} for f in roster if f["role"]=="companion"}
    require(assets, "Missing main manuscript for the comparison.")
    # sections() requires one primary text even when the main article is a PDF.
    prose = [dict(f,role="main") for f in roster if f["role"]=="supplement"]
    if prose:
        assets.update(revision.inventory(prose,key))
    assets.update((f["id"],{("asset",f["id"])}) for f in roster if f["role"]=="figure")
    return assets


def index(files, key):
    """Keep auditor-only material out of older comparison jobs too."""
    return list(_reader_inventory(reader_files(files,key),key))


def _section_packets(scopes, components, count):
    """Keep additions and omissions visible without assigning an empty comparison."""
    require(all(scopes[k] for k in revision.SIDES), "A comparison needs reader material on both sides.")
    if not components:
        # Legacy comparisons have no crosswalk. Keep repeats paired and counterbalanced.
        n = min(count, *(len(scopes[k]) for k in revision.SIDES))
        components = [{k:v[i*len(v)//n:(i+1)*len(v)//n] for k,v in scopes.items()} for i in range(n)]
    paired, single = [], []
    for group in components:
        if all(group[k] for k in revision.SIDES):
            paired.append([group])
        else:
            single.append(group)
    if single:
        # Keep each one-sided map intact. Supply context without claiming a match.
        if all(any(g[k] for g in single) for k in revision.SIDES):
            paired.append(single)
        else:
            require(paired, "Cannot assign an empty comparison.")
            paired[0].extend(single)
    return [[g for block in paired[i::count] for g in block] for i in range(min(count,len(paired)))]


def schedule(plan, scopes, components=None):
    """Private mapping for the coordinator. Alternate both label and first exposure within roles."""
    tasks = {}
    k = plan["workers"]
    packets = _section_packets(scopes, components, len(range(1,k,3)))
    seed = int(plan["nonce"],16)
    for i in range(k):
        role, seat = ROLES[i%3], i//3
        count = len(range(i%3,k,3))
        # One independent random offset per role. Vary which version appears first.
        offset = (seed >> (4*(i%3))) & 3
        # Rotate the first version on each lap of an even-sized packet list.
        # With an odd number of packets the seat parity already alternates.
        flip = seat//len(packets) if role=="sections" and len(packets)%2==0 else 0
        first = (seat + offset + flip) % 2
        order = "AB" if (seat//2 + offset//2)%2 == 0 else "BA"
        current = order[first]
        scope, coverage = {}, {}
        for label in "AB":
            side = "current" if label==current else "previous"
            units = scopes[side]
            if role=="sections":
                assigned = packets[seat%len(packets)]
                # Component order follows the baseline. Do not reveal it in the revised scope.
                wanted = {k for group in assigned for k in group[side]}
                units = [k for k in units if k in wanted]
                conflicts = {k for group in assigned if group.get("conflict") for k in group[side]}
                if conflicts:
                    coverage[label] = [k for k in units if k in conflicts]
            require(units, "Cannot assign an empty reading.")
            scope[label] = units
        axes = list(AXES) if role=="whole" else list(AXES[seat::count] or [AXES[seat%len(AXES)]])
        task = dict(role=role, order=order, current=current, scope=scope, axes=axes)
        if coverage:
            task["coverage"] = coverage
        tasks[f"R{i+1:04}"] = task
    return tasks


def check_response(tag, task, row, gate, agents, previous):
    require(row.get("id")==tag and row.get("gate")==gate, f"{tag}: stale or mismatched response.")
    fields(row, ("agent","reason"), tag)
    agent = row["agent"]
    require(agent.strip()==agent and agent not in agents, f"{tag}: expected an independent identity.")
    if previous:
        require(previous[tag]==agent, f"{tag}: a repair recheck must identify the original reviewer.")
    agents.add(agent)
    require(row.get("order")==task["order"], f"{tag}: wrong reading order.")
    require(row.get("exposure") in ("informed" if previous else "blind", "compromised"),
            f"{tag}: distinguish initial blind reading from informed recheck.")
    if row["exposure"]=="compromised":
        require("axes" not in row and "choice" not in row, f"{tag}: recusal cannot vote.")
        return
    fields(row, ("A","B"), tag)
    if task.get("coverage"):
        exact(row.get("coverage"),task["coverage"],tag+" conflicting section anchors")
        for label, locators in task["coverage"].items():
            notes = row["coverage"][label]
            exact(notes,locators,tag+" "+label+" section coverage")
            fields(notes,locators,tag+" "+label+" section findings")
    require(row["choice"] in ("A","B","tie","uncertain"), f"{tag}: state the preference.")
    exact(row["axes"],task["axes"],tag)
    for key, item in row["axes"].items():
        fields(item, ("A","B","reason"), key)
        require(item.get("winner") in ("A","B","tie","mixed","uncertain"), f"{key}: invalid comparison.")
    if task["role"]=="strengths":
        fields(row, ("search",),tag)
    require(isinstance(row.get("losses"),list), f"{tag}: list missing strengths, even if empty.")
    for loss in row["losses"]:
        fields(loss, ("A","B","impact","repair"),tag)
        require(loss.get("axis") in AXES and loss.get("stronger") in ("A","B"),
                f"{tag}: locate the stronger passage.")


def issue_ids(jobs, responses, scientific=None):
    """Record reader-flagged scientific issues, including in otherwise favourable votes."""
    issues = {}
    def record(key, item, field, adverse):
        risk = item.get("risk", "editorial")
        require(risk in ("scientific","editorial"), key+": unknown reader risk.")
        if adverse or risk=="scientific":
            issues[key] = item[field]
            if scientific is not None and (risk=="scientific" or key.endswith("/correctness")):
                scientific.add(key)
    for tag, task in jobs.items():
        row = responses[tag]
        if row["exposure"]=="compromised":
            issues[tag+"/exposure"] = row["reason"]
            continue
        record(tag+"/overall",row,"reason",row["choice"] not in (task["current"],"tie"))
        for axis, item in row["axes"].items():
            record(tag+"/"+axis,item,"reason",item["winner"] not in (task["current"],"tie"))
        for i, loss in enumerate(row["losses"],1):
            record(f"{tag}/loss{i}/{loss['axis']}",loss,"impact",loss["stronger"]!=task["current"])
    return issues


def reopened_issues(issues, repeated_rounds):
    origins = tuple(f"{i}:" for i in repeated_rounds)
    return sorted(k for k in issues if k.startswith(origins))


def judge(decision, excluded, issues, cycle, compromised, retest, verified=None, scientific=(),
          *, repeated_rounds=(), historical_gaps=None):
    fields(decision, ("auditor","reason","prior","strengths","tradeoffs"), "Independent decision")
    require(decision["auditor"]==decision["auditor"].strip() and
            decision["auditor"] not in excluded,
            "Use an independent adjudicator, separate from editors and comparison readers.")
    require(decision.get("choice") in ("previous","revised","tie","uncertain"),
            "Which version would you submit?")
    exact(decision.get("checks"),CHECKS,"Check all release conditions")
    exact(decision.get("axes"),AXES,"Judge all dimensions")
    problems = list(verified or [])
    for key, check in decision["checks"].items():
        fields(check, ("evidence",),key)
        require(check.get("status") in ("pass","hold"), f"{key}: pass or hold.")
        if check["status"]!="pass":
            problems.append(key)
    readers = decision.get("fresh", {})
    require(isinstance(readers, dict) and readers.keys() <= set(FRESH),
            "Name only opening or whole-paper retest readers.")
    if verified is None and retest and decision["checks"]["readability"]["status"]=="pass":
        exact(readers, FRESH, "Fresh opening and whole-paper retest required")
    for identity in [decision["auditor"], *readers.values()]:
        require(text(identity) and identity.strip()==identity and identity not in excluded,
                "Adjudication and retests need distinct, fresh host identities.")
        excluded.add(identity)
    for axis, item in decision["axes"].items():
        fields(item, ("reason",),axis)
        outcome = item.get("outcome")
        require(outcome in ("better","same","worse","mixed","uncertain"), f"{axis}: missing comparison.")
        if "tradeoff" in item or outcome in ("worse","mixed"):
            fields(item, ("tradeoff",),axis)
        protected = ("correctness","comprehension") if verified is not None else ("correctness",)
        if outcome=="uncertain" or (axis in protected and outcome in ("worse","mixed")):
            problems.append(axis)
    require(isinstance(decision.get("resolutions"),list), "Reconcile every comparative objection.")
    earlier = {k for k in issues if not k.startswith(f"{cycle}:")}
    reopened = set(reopened_issues(issues, repeated_rounds))
    gaps = []
    if repeated_rounds and not text(decision.get("recheck")):
        gaps.append("Supply a fresh recheck of the restored draft, including any reopened objections.")
    covered = set()
    for row in decision["resolutions"]:
        fields(row, ("evidence","reason"),"Resolution")
        refs(row.get("ids"),issues.keys()-covered,"Issue coverage")
        covered.update(row["ids"])
        choice, state = row.get("action"), row.get("status")
        require(choice in ("keep","restore","combine","rewrite"), "Choose a remedy.")
        require(row.get("risk") in ("scientific","editorial"), "Classify each risk.")
        require(state in ("repair","fixed","dismissed","tradeoff","open"), "Unknown disposition.")
        # The auditor links a continuing objection by grouping its IDs. Reused
        # seats and similar wording alone do not identify the underlying concern.
        if earlier and earlier.isdisjoint(row["ids"]):
            if not text(row.get("distinct")):
                gaps.append(f"{', '.join(row['ids'])}: group continuations with earlier IDs or explain why distinct.")
        elif "distinct" in row and not earlier.issuperset(row["ids"]):
            gaps.append("Use distinct only for new objections separate from earlier ones.")
        if state=="fixed":
            require(cycle and choice!="keep" and earlier.issuperset(row["ids"]),
                    "Only an earlier concern can be closed by a verified repair.")
            if reopened.intersection(row["ids"]):
                gaps.append(f"{', '.join(row['ids'])}: identical candidate bytes cannot establish a fix. "
                            "Reassess the objection.")
        if any(k.endswith("/correctness") for k in row["ids"]):
            require(row["risk"]=="scientific", "A correctness concern needs scientific review.")
        if any(k in scientific for k in row["ids"]):
            require(row["risk"]=="scientific", "A scientific objection stays scientific across repairs and regroupings.")
        if state=="tradeoff":
            require(row["risk"]=="editorial",
                    "Scientific errors cannot be accepted as trade-offs.")
        if state in ("tradeoff","dismissed"):
            require(choice=="keep", "Explain why retaining the candidate is defensible.")
        if state=="repair":
            require(choice!="keep", "Choose a concrete repair.")
        if state in ("open","repair"):
            problems.extend(row["ids"])
    require(covered==set(issues), "Unaddressed objections: "+", ".join(sorted(set(issues)-covered)))
    if historical_gaps is None:
        require(not gaps, " ".join(gaps))
    else:
        historical_gaps.extend(gaps)
    if compromised:
        problems.append("compromised reading")
    if decision["choice"]!="revised" or not any(v["outcome"]=="better" for v in decision["axes"].values()):
        problems.append("net improvement not established")
    wants_fix = any(r["status"]=="repair" for r in decision["resolutions"])
    require(type(decision.get("repair")) is bool and (not wants_fix or decision["repair"]),
            "Record whether repairs are requested.")
    if decision["repair"]:
        problems.append("repair requested")
    if not problems:
        return "pass", []
    return ("repair" if decision["repair"] and cycle<MAX_REPAIRS and not compromised else "withheld"), problems


def report(rows, plan, strategy=None):
    first, last = rows[0], rows[-1]
    decision = last["decision"]
    lines = ["# Comparative regression review", "", f"**{last['state'].upper()}** · "
             f"{plan['workers']} comparison seats · {len(rows)-1} repair cycles", "",
             "**Which draft would we submit tomorrow and why?** " + decision["choice"] + " — " + safe(decision["reason"]), "",
             "All comparisons use the same pre-edit snapshot. Repair rechecks are informed. "
             "Initial whole-paper preferences — " + first["preferences"] + ". "
             "The adjudicator must resolve objections on their merits.", "",
             "| Dimension | First revision | Final vs original | Evidence and trade-off |",
             "|---|---|---|---|"]
    if strategy and "alignment" in decision and "direction" in decision:
        lines[4:4] = ["**Scientific direction** — "+safe(strategy.get("thesis",decision["direction"]))+
                      " · "+safe(decision["alignment"]), ""]
        if strategy["material"]:
            lines[6:6] = ["[Evidence reassessment](reassessment.json) · "+
                          ", ".join(strategy["material"])+" — "+safe(strategy["change"]), ""]
    for axis in AXES:
        comparison = decision["axes"][axis]
        lines.append(f"| {axis} | {first['decision']['axes'][axis]['outcome']} | {comparison['outcome']} | "
                     +safe(comparison["reason"]+" "+comparison.get("tradeoff",""))+" |")
    lines += ["", "**Remaining limitations** — "+safe(decision["tradeoffs"]), "",
              "[Strengths to reconsider next time](STRENGTHS.md)", ""]
    for i, item in enumerate(rows):
        lines += [f"## Round {i} · {item['state']}", "", f"[Source index](round-{i}/draft.json) · "
                  f"[Locked receipts](round-{i}/inbox/) · [Adjudication](round-{i}/decision.json)", "",
                  "Whole-paper preferences — "+item["preferences"], "",
                  "Concerns — "+(", ".join(item["problems"]) or "none unresolved"), ""]
        if plan.get("schema")==2:
            lines += [f"[Fresh readings](round-{i}/readers.json) · "
                      f"{len(item['decision']['fresh'])} readers · "
                      f"{len(item['decision'].get('numeric',{}))} quantitative checks", ""]
        if "release_scope" in plan and text(item["decision"].get("recheck")):
            lines += ["**Draft recheck** — "+safe(item["decision"]["recheck"]), ""]
        for row in item["decision"]["resolutions"]:
            lines += [f"- {', '.join(row['ids'])} · **{row['status']}** · {row['risk']} · {row['action']} · "
                      +safe(row["reason"])+" — "+safe(row["evidence"])]
            if "release_scope" in plan and text(row.get("distinct")):
                lines.append("  - Distinct from earlier concerns — "+safe(row["distinct"]))
            for key in row["ids"]:
                lines.append("  - " + key + " — " + safe(item["issues"][key]))
        lines.append("")
    lines += ["## Final independent checks", ""]
    for name in CHECKS:
        check = decision["checks"][name]
        status = check["status"]
        if status=="pass" and last.get("effective_holds",{}).get(name):
            status = "hold (auditor recorded pass, blocked by "+", ".join(last["effective_holds"][name])+")"
        lines.append(f"- {name} · {status} — "+safe(check["evidence"]))
    return "\n".join(lines)+"\n"


def _old_first(plan, originals):
    if plan.get("inline_opening"):
        return None
    return plan.get("opening_figure") or next(iter(originals), None)


def _figures(root, plan, cycle):
    path = root/f"key-{cycle}.json"
    require(not path.is_symlink(), "Refusing linked figure dispositions.")
    evidence = dict(figure=[f["id"] for f in plan["files"]
                            if f["role"]=="figure" and Path(f["path"]).is_file()])
    freeze_figures(plan, evidence, read(path) if path.exists() else {})
    return evidence


def reader_identity(plan, draft):
    """Use only the ordered active roster and its opener for recurrence, never the private key."""
    if not plan.get("approval_version") or plan.get("schema")!=2:
        return draft["files"]
    evidence = draft["evidence"]
    return digest([evidence["first_figure"],
                   [(tag, draft["files"][tag]) for tag in evidence["reader_files"]["current"]]])


def unchanged_packet(root, plan):
    """A retained copy can be withdrawn from the paper without a byte change."""
    if files_at(plan["files"])!={f["id"]: f["hash"] for f in plan["files"]}:
        return False
    if not plan.get("approval_version") or plan.get("schema")!=2:
        return True
    figures = [f["id"] for f in plan["files"] if f["role"]=="figure" and f["hash"]]
    first = _old_first(plan, figures)
    figures.sort(key=lambda tag: tag!=first)
    revised = _figures(root, plan, 0)
    return revised["figure"]==figures and revised["first_figure"]==first


def alignment(root, plan, cycle, evidence=None):
    files = plan["files"]
    if evidence is None:  # The map preview must use the same dispositions as dispatch.
        evidence = _figures(root, plan, cycle)
    old = [f["id"] for f in files if f["role"]=="figure" and f["hash"]]
    if plan.get("opening_figure"):
        old.sort(key=lambda tag: tag!=plan["opening_figure"])
    rosters = dict(previous=reader_files(files,"old",old),
                   current=reader_files(files,"path",evidence["figure"]))
    evidence["reader_files"] = {side:[f["id"] for f in group] for side,group in rosters.items()}
    sides = {side:_reader_inventory(rosters[side],key)
             for side,key in zip(revision.SIDES,("old","path"))}
    path = root/f"map-{cycle}.json"
    require(not path.is_symlink(),"Refusing linked section mapping.")
    mappings = read(path) if path.exists() else []
    require(isinstance(mappings,list), "Supply a list of section mappings.")
    # A replacement may combine previous figures, or promote an existing
    # visual. Keep all those originals with its single current counterpart.
    replacements = {}
    for tag, change in evidence["figure_changes"].items():
        target = change["replacement"]
        if target and not change.get("retained"):
            replacements.setdefault(target,{target}).add(tag)
    for target, sources in replacements.items():
        previous = [tag for tag in old if tag in sources]
        touched = [m for m in mappings if target in m["current"] or sources.intersection(m["previous"])]
        if touched:
            require(len(touched)==1 and target in touched[0]["current"]
                    and set(previous)<=set(touched[0]["previous"]),
                    target+": keep each replacement with all its original visuals in the section map.")
        else:
            mappings.append(dict(previous=previous,current=[target],reason="Tracked figure replacement."))
    groups = revision.counterparts(sides,mappings)
    return {k:list(v) for k,v in sides.items()}, groups


def freeze_figures(plan, evidence, reference):
    """Match revised Figure 1 by file ID. All tracked files remain subject to drift checks."""
    original = [f["id"] for f in plan["files"] if f["role"]=="figure" and f["hash"]]
    previous = _old_first(plan, original)
    declared = reference.get("openings", {})
    require(isinstance(declared,dict), "Use openings for verified reading material.")
    visual = declared.get("figure", {})
    inline = (plan.get("approval_version") and isinstance(visual,dict) and text(visual.get("text"))
              and "lines" in visual and text(visual.get("confirmed")))
    changes = reference.get("figure_changes", {})
    require(isinstance(changes,dict) and changes.keys() <= set(original),
            "Use original comparison IDs for figure_changes.")
    retired = set()
    for tag, change in changes.items():
        fields(change, ("reason","approval"), tag+" figure disposition")
        require(change.keys() <= {"reason","approval","replacement","retained"},
                tag+": use reason, approval, replacement and optionally retained for figure_changes.")
        require("replacement" in change, tag+": give a replacement file ID or null.")
        require(isinstance(change.get("retained",False),bool), tag+": retained must be a Boolean.")
        if change.get("retained"):
            require(tag==previous and tag in evidence["figure"] and (change["replacement"] is not None or inline),
                    tag+": retain only a present original opening moved behind a new first figure.")
        else:
            retired.add(tag)
    # Withdrawn and replaced files still have hashes, even if kept off the reader roster.
    figures = [tag for tag in evidence["figure"] if tag not in retired]
    default = changes.get(previous,{}).get("replacement") or previous
    fallback = default if default in figures else next(iter(figures), None)
    if plan.get("inline_opening") and not previous:
        fallback = None
    first = reference.get("first_figure", fallback)
    require((first in figures and not inline) or
            (first is None and (not figures or inline or
                                (plan.get("inline_opening") and "first_figure" not in reference))),
            "Set first_figure to the revised rendered opening, or null with a verified inline opening.")
    affected = set(original) - set(figures)
    if previous and first != previous:
        affected.add(previous)
    exact(changes, sorted(affected), "Record figure_changes for every removal or replacement")
    for tag, change in changes.items():
        target = change["replacement"]
        require(target is None or (target in figures and target!=tag),
                tag+": identify the tracked replacement or null for removal.")
        if tag==previous and target is not None:
            require(target==first, tag+": identify the revised first figure.")
    figures.sort(key=lambda tag: tag!=first)
    evidence.update(figure=figures, first_figure=first, figure_changes=changes)


def open_round(root, plan, cycle, chain, strategy):
    require(cycle <= MAX_REPAIRS, "Repair limit reached.")
    files = plan["files"]
    current = files_at(files)
    require(current["F1"], "Missing revised main manuscript.")
    for f in files:
        if f["role"]=="companion":
            unused = f["id"] in (strategy or {}).get("unused_scripts", []) and f["hash"] is None
            require(current[f["id"]] or unused, "Missing companion "+f["id"]+". Check the frozen roster.")
        if f["role"]=="supplement" and f["hash"]:
            require(current[f["id"]], "Missing revised supplement.")
    old = {f["id"]: f["hash"] for f in files}
    modern = plan.get("approval_version") and plan.get("schema")==2
    last = load(root/f"round-{cycle-1}", "draft.json") if cycle else None
    key = root/f"key-{cycle}.json"
    require(not key.is_symlink(), "Refusing linked revised reference.")
    if not modern or not key.exists():
        require(current!=old, "No new draft. Do not claim a comparative improvement.")
        require(not last or last["files"]!=current, "A repair recheck needs an actual revision.")
    extra = {}
    if plan.get("schema")==2:
        reference = read(key)
        fields(reference, (*revision.story.PARTS,*revision.advance.QUESTIONS,"quote"), "Revised reference")
        require(reference["quote"] in revision.visible_sources(files)["F1"],
                "Anchor the revised reference in the current article.")
        evidence = revision.material(plan,evidence_bundle(plan,strategy),strategy.get("retired",[]))
        freeze_figures(plan,evidence,reference)
        scopes, components = alignment(root,plan,cycle,evidence)
        extra = dict(components=components,reference=reference,evidence=evidence)
        if modern:
            # Auditor-only changes still require audit. A retired visual alone cannot open a repair.
            first = _old_first(plan, [f["id"] for f in files if f["role"]=="figure" and f["hash"]])
            baseline_packet = dict(files=old, evidence=dict(first_figure=first,
                                   reader_files=dict(current=evidence["reader_files"]["previous"])))
            packet = reader_identity(plan, dict(files=current,evidence=evidence))
            def changed(prior):
                return packet!=reader_identity(plan,prior) or any(
                    f["role"]!="figure" and current[f["id"]]!=prior["files"][f["id"]] for f in files)
            require(changed(baseline_packet), "No new draft. Do not claim a comparative improvement.")
            require(not last or changed(last), "A repair recheck needs an actual revision.")
            roster = reader_files(files,"path",evidence["figure"])
            evidence["openings"] = revision.opening_material(roster, reference, evidence["first_figure"])
        tracked = [f["id"] for f in files if f["role"]=="companion" and current[f["id"]]]
        if tracked:
            extra["evidence"]["companions"] = tracked
        scope = plan.get("release_scope") or {}
        if scope.get("proposed") or (root.parent/"deep"/"receipts.json").exists():
            extra["evidence"]["transfers"] = True
            if scope:
                extra["evidence"]["required_receipts"] = scope["required"]
        jobs = schedule(plan,scopes,components)
    else:
        scopes = dict(previous=index(files,"old"), current=index(files,"path"))
        jobs = schedule(plan,scopes)
    gate = digest([chain,cycle,current,jobs,*([extra] if extra else [])])
    with unpublished(root/f"round-{cycle}") as folder:
        (folder/"inbox").mkdir()
        saved(folder,"draft.json",dict(files=current,jobs=jobs,gate=gate,**extra))


def pending_retests(answers):
    """Surface unusable coverage before locking. An authorised absence needs no reader."""
    pending = []
    for role in FRESH:
        answer = answers.get(role)
        if role=="figure" and answer and "absent" in answer:
            continue
        account = "opening" if role in revision.advance.OPENINGS else "readback"
        if (not answer or answer["history"]!="unseen" or answer["exposure"]!="blind"
                or not answer[account]["complete"]):
            pending.append(role)
    return pending


def check_legacy_packet(plan, draft):
    """Do not resume unsafe blind dispatch from a pre-manifest draft."""
    if "reader_files" in draft["evidence"]:
        return
    prose = {f["id"] for f in plan["files"] if f["role"] in ("main","supplement") and not _template(f)}
    figures = {f["id"] for f in plan["files"] if f["role"]=="figure"
               and Path(f["path"]).suffix.casefold() in revision.advance.RENDER_EXTENSIONS}
    active = figures.intersection(draft["evidence"].get("figure",[]))
    figures.intersection_update(f["id"] for f in plan["files"] if f.get("hash"))
    for task in draft["jobs"].values():
        for label, locators in task["scope"].items():
            allowed = prose | (active if label==task["current"] else figures)
            require(locators and all(item.split(".",1)[0] in allowed for item in locators),
                    "Legacy reader assignment is empty or includes private or withdrawn files. "
                    "Preserve the record and start a fresh comparison from the verified original.")


def read_batch(folder, draft, excluded, previous):
    jobs = draft["jobs"]
    inbox = folder/"inbox"
    require(inbox.is_dir() and not inbox.is_symlink(),"Missing or linked inbox.")
    unknown = {p.stem for p in inbox.glob("*.json")} - jobs.keys()
    require(not unknown, f"Unexpected receipts: {sorted(unknown)}")
    seen = set(excluded)
    responses, pending = {}, {}
    for tag, task in jobs.items():
        path = inbox/(tag+".json")
        if not path.exists():
            pending[tag] = {k:v for k,v in task.items() if k != "current"}
            continue
        row = read(path)
        check_response(tag,task,row,draft["gate"],seen,previous)
        responses[tag] = row
    return responses,pending


def experiment_quantities(log, results, *, historical=False, imported=()):
    """Tie new comparisons to the audited result and the exact passage in its frozen log."""
    from ms_manuscript import _extract_numeric_tokens
    marks = list(position.RESULT.finditer(log))
    quantities, index, sealed = {}, {}, {}
    for i, marker in enumerate(marks):
        tag = marker.group(1)
        row = results[tag]
        items = row.get("quantities", [])
        require(isinstance(items, list) and (not items or row["verified"]),
                tag+": register quantitative evidence only for verified results.")
        if not row["verified"]:
            continue
        # With one marker allow either historical placement. With multiple results
        # each marker introduces its own passage, ending at the next marker.
        source = (log if len(marks)==1 else
                  log[marker.end():marks[i+1].start() if i+1<len(marks) else len(log)])
        covered = Counter()
        for value in items:
            fields(value, ("entity","comparator","endpoint","value","unit","denominator",
                           "direction","source","source_quote"), tag+" quantitative basis")
            tokens = _extract_numeric_tokens(value["value"])
            passage = dict(file=tag,quote=value["source_quote"])
            if "source_occurrence" in value:
                passage["occurrence"] = value["source_occurrence"]
            visible = source if historical else revision.evidence_text(source)
            found, location = revision._quoted_span(visible, passage, tag+" experiment log", False, index)
            if tag in imported:
                # The log can add audit details, but no new measured comparisons
                # under a research ID. Keep the two quote indexes independent.
                _, bound = revision._quoted_span(revision.evidence_text(row["finding"]), passage,
                                                 tag+" sealed research finding", False, sealed)
                revision.check_measurement(tag, value, row["finding"], sealed[tag], bound)
            if not historical:
                revision.check_measurement(tag, value, row["finding"], index[tag], location)
            require(tokens and not (tokens - Counter(found.values())),
                    tag+": quote the complete measured value from its EXPERIMENT_LOG.md passage.")
            covered.update(tokens)
            quantities.setdefault(tag, []).append(dict(value,experiment=tag))
        recorded = _extract_numeric_tokens(row["finding"])
        if tag in imported:
            require(not (covered - recorded), tag+": register only values in the sealed research finding.")
        missing = recorded - covered
        require(not missing, tag+": register all measured values in finding under quantities, including "
                + ", ".join(sorted(missing))+".")
        # A qualitative summary must not silently bypass a quantitative log.
        # Dates, versions and protocol details still need a human distinction.
        unmatched = set(_extract_numeric_tokens(source)) - covered.keys()
        require(not unmatched or text(row.get("non_result_numbers")),
                tag+": register logged measurements under quantities. Explain incidental numbers "
                "in non_result_numbers: "+", ".join(sorted(unmatched))+".")
    return quantities


def evidence_bundle(plan, strategy):
    """Keep initial obligations, even if a subsequent experiment supersedes a claim."""
    bundle = plan["evidence"]
    quantities = dict(bundle.get("quantities", {}))
    for tag, values in strategy.get("quantities", {}).items():
        require(tag not in quantities, "Experiment ID shadows a prior claim: "+tag)
        quantities[tag] = values
    return dict(bundle, quantities=quantities)


def _assessed_direction(root, plan):
    """Validate the original approval and any subsequent evidence."""
    base = plan["position"]
    research = _research_handoff(root, plan)
    if "final" in base:
        deep = root.parent/"deep"
        require(file_hash(deep/"final.json")==base["final"], "Original positioning decision changed.")
        final = read(deep/"final.json")
        require(file_hash(deep/"wave-8.json")==final["wave8"], "Verification record changed.")
        seals = read(deep/"wave-8.json")["digests"]
        for name in ("theses", "claims"):
            require(digest(read(deep/(name+".json")))==seals[name], f"Changed {name} after review.")
        require(file_hash(deep/"POSITIONING.md")==final["POSITIONING.md"] and
                digest(read(deep/"strategy.json"))==final["strategy"], "Original strategic advice changed.")
    original = {}
    if "final" in base and base["choice"]!="pending":
        original["thesis"] = read(deep/"theses.json")["finalists"][base["choice"]]["thesis"]
    log = root.parent/"EXPERIMENT_LOG.md"
    path = root/"reassessment.json"
    require(not path.is_symlink() and not log.is_symlink(), "Refusing linked evidence.")
    if not path.exists() and not log.exists():
        history = root.parent/"history"
        require(not history.is_symlink() and not any(history.glob("round_*/EXPERIMENT_LOG.md")),
                "Missing reassessment for archived experiment evidence.")
        require(not base["experiments"] and base["choice"]!="pending",
                "Resolve the deferred thesis and account for planned analyses before editing.")
        return dict(choice=base["choice"],material=[],reviewers=[],**original)
    data = read(path)
    if not log.exists():
        # archive-round moves active logs into history. Match only this exact digest.
        history = root.parent/"history"
        require(not history.is_symlink(), "Refusing linked history.")
        matches = [p for p in history.glob("round_*/EXPERIMENT_LOG.md")
                   if not p.parent.is_symlink() and file_hash(p)==data["log_sha256"]]
        require(len(matches)==1, "Cannot identify the archived experiment log.")
        log = matches[0]
    require(file_hash(log)==data["log_sha256"], "Experiment log changed. Reassess the scientific direction.")
    source = read_text(log)
    markers = position.outcomes(source)
    imported = research["experiments"] if research is not None else {}
    withheld = {tag for tag, item in imported.items() if not item["verified"]}
    if research is not None:
        exact(markers, base["experiments"], "Use only the experiments frozen at Gate 1")
        for marker in position.RESULT.finditer(source):
            tag = marker.group(1)
            if tag not in imported:
                continue
            item = imported[tag]
            inline, _, following = source[marker.end():].partition("\n")
            require(not inline.strip() and following.partition("\n")[0].strip() == item["finding"],
                    f"{tag}: put the sealed finding first after its marker.")
            row = data["assessment"]["results"][tag]
            require(markers[tag] == row["outcome"] == item["outcome"]
                    and row["verified"] is item["verified"]
                    and row.get("finding", item["finding"]) == item["finding"],
                    f"{tag}: assessment differs from the sealed research result.")
    modern = plan.get("approval_version") == 1
    claims = read(deep/"claims.json")["claims"] if modern and "final" in base else None
    excluded = set(plan["excluded"])
    if modern:
        excluded.update(approval_reports(root, plan, outcomes=markers)[1])
    # A disputed independent test may have no claim links and a superficially
    # favourable primary outcome. Reopen Gate 2 without rewriting that outcome.
    state = position.reconsider(dict(base, choice="pending") if withheld else base,
                                markers,data["assessment"],excluded,
                                historical=not plan.get("preedit"), claims=claims)
    if withheld:
        for option in data["assessment"]["finalists"].values():
            require(withheld <= set(option["addresses"]), "Address every withheld research result at Gate 2.")
        state["material"] = sorted(withheld.union(state["material"]))
    separate_research(plan, state["reviewers"])
    if modern and data.get("supersession"):
        state["superseded"] = data["supersession"]
    if plan.get("preedit"):
        quantities = experiment_quantities(source,data["assessment"]["results"], historical=not modern,
                                           imported=imported)
        if quantities:
            state["quantities"] = quantities
    if "finalists" in data["assessment"]:
        original.update(thesis=data["assessment"]["finalists"][state["choice"]]["thesis"],
                        change=data["assessment"]["change"])
    return dict(state, record=digest(data), **original)


def scientific_direction(root, plan, *, approve=False, renew=None):
    """Only position-check can bind a reassessment, on the pre-edit manuscript.

    With no later assessment the immutable plan is the original approval. New
    decisions form an append-only chain. Every consumer requires the latest one.
    """
    import ms_renewal
    modern = plan.get("approval_version") == 1
    state = _assessed_direction(root,plan)
    tracked = [f for f in plan["files"] if f["id"] in plan.get("stage1_scripts", ())]
    scripts = files_at(tracked)
    missing = [f["id"] for f in tracked if scripts[f["id"]] is None]
    if missing:
        rows = read(root/"reassessment.json")["assessment"]["results"]
        require(modern and all(not f["hash"] for f in tracked if f["id"] in missing)
                and all(tag in plan["position"]["optional"] and row["outcome"]=="NOT_RUN"
                        and not row["central"] for tag,row in rows.items()),
                "Missing Stage 1 script. Only absent future scripts for optional unrun checks may be omitted.")
        state["unused_scripts"] = missing
    if approve:
        expected = {f["id"]:f["hash"] for f in plan["files"]}
        expected.update(scripts)
        require(files_at(plan["files"])==expected,
                "Run position-check before editing. The comparison baseline has changed. "
                "Preserve your edits and check the original snapshot before restoring: "+plan["backup"])
    prior = None
    history = []
    exposed = set()
    paths = sorted(root.glob("position-*.json"))
    for i,path in enumerate(paths):
        entry = load(root, path.name)
        require(path.name==f"position-{i:06}.json" and entry["previous"]==(digest(prior) if prior else None),
                "Broken pre-edit approval history. Restore the original position checkpoints.")
        reviewers = entry.get("reviewers")
        require(isinstance(reviewers,list) and all(text(name) and name==name.strip() for name in reviewers)
                and reviewers==sorted(set(reviewers)) and exposed.issubset(reviewers),
                "Incomplete pre-edit reviewer history. Restore the original position checkpoints.")
        if modern:
            require(digest(entry.get("assessment_data")) == entry["record"],
                    "Changed pre-edit assessment history.")
            roles = ms_renewal.roles(entry["assessment_data"]["assessment"])
            require(set(reviewers) == exposed.union(*roles), "Missing role in pre-edit approval history.")
            history.append(entry)
        exposed.update(reviewers)
        prior = entry
    if modern:
        specialists = approval_reports(root, plan)[1]
        require(specialists.isdisjoint(exposed | set(state["reviewers"]) | ms_renewal.noedit_auditors(root)),
                "Specialist verifier overlaps a current or previous independent reader or auditor.")
    if "record" not in state:
        require(not prior and renew is None, "Missing assessed experiment record or unexpected renewal.")
        return state
    if not plan.get("preedit"):
        require(not approve and (root/"round-0"/"verdict.json").is_file(),
                "This experiment comparison predates pre-edit approval. Preserve it and start a fresh review.")
        return state
    # Renewing author approval cannot make earlier compute auditors or scientific
    # readers independent again. All downstream roles use this cumulative roster.
    for entry in reversed(history):
        if entry["assessment_data"].get("supersession"):
            state.setdefault("superseded", entry["assessment_data"]["supersession"])
            break
    state["reviewers"] = sorted(exposed.union(state["reviewers"]))
    stamp = digest([plan, state, scripts])
    if not prior or prior["stamp"]!=stamp:
        require(approve, "Missing or changed pre-edit decision, experiment evidence or script. "
                "Run position-check on the original manuscript before editing.")
        require((root.parent/"EXPERIMENT_LOG.md").is_file(),
                "Do not grant new approval from an archived experiment log.")
        require(not prior or text(renew),
                "The approved direction, evidence or script changed. Obtain fresh confirmation and "
                "record it with position-check --renew-approval before editing.")
        require(prior or renew is None, "No earlier approval to renew.")
        require(modern, "This historical plan lacks a versioned register. Preserve it and start a fresh review.")
        require(not prior or prior["scripts"]==scripts or prior["record"]!=state["record"],
                "A changed analysis script needs a fresh assessment and audit.")
        assessed = read(root/"reassessment.json")
        require(digest(assessed)==state["record"] and files_at(plan["files"])==expected and
                file_hash(root.parent/"EXPERIMENT_LOG.md")==assessed["log_sha256"],
                "Evidence changed during position-check. Review it again before editing.")
        ms_renewal.validate(history, assessed, scripts, state, ms_renewal.noedit_auditors(root))
        prior = dict(stamp=stamp, choice=state["choice"], record=state["record"], scripts=scripts,
                     assessment_data=assessed, retired=state.get("retired", []),
                     reviewers=state["reviewers"],
                     approval=assessed["assessment"].get("approval",plan["position"].get("approval")),
                     log_sha256=assessed["log_sha256"],
                     previous=digest(prior) if prior else None, renewal=renew)
        saved(root, f"position-{len(paths):06}.json", prior)
    return dict(state, preedit=digest(prior))


def unchanged_gate(plan, strategy):
    """A changed thesis or material result needs reconciliation even without an edit."""
    if (strategy["material"] or strategy.get("retired") or strategy.get("quantities") or strategy["choice"]!="incumbent"
            or strategy.get("superseded") or plan["position"]["choice"]=="pending"):
        return digest([plan, strategy])


def check_unchanged(root, plan, strategy):
    gate = unchanged_gate(plan, strategy)
    if gate is None:
        return
    path = root/"unchanged.json"
    require(path.is_file(), "Scientific direction or evidence changed. Run position-check and document "
            "why the unchanged draft already satisfies it in regression/unchanged.json, or use --label reviewed.")
    record = read(path)
    require(record.get("gate")==gate and record.get("direction")==strategy["choice"],
            "Reconcile the current position-check unchanged_gate and direction.")
    fields(record, ("approval","auditor","alignment","search","quote"), "No-edit reconciliation")
    auditor = record["auditor"]
    specialists = approval_reports(root, plan)[1] if plan.get("approval_version") else set()
    separate_research(plan, [auditor])
    require(auditor==auditor.strip() and auditor not in set(plan["excluded"]) | set(strategy["reviewers"]) | specialists,
            "Use an independent auditor for the unchanged manuscript.")
    sources = revision.visible_sources(plan["files"])
    require(record["quote"] in sources["F1"],
            "Anchor the approved direction in the unchanged main text.")
    retirements = record.get("retirements", {})
    exact(retirements, strategy.get("retired", []), "Verify every retired assertion is already absent")
    for cid, item in retirements.items():
        fields(item, ("reason","search","approval"), cid+" check prose, figures and companions")
        require(item.get("status")=="absent", cid+": unresolved retirement. Use --label reviewed.")
        if plan.get("approval_version") == 1:
            from ms_adjudication import copied_claims
            claim = {cid: plan["position"]["graph"][cid]}
            require(not any(copied_claims(p, claim) for doc in sources.values() if isinstance(doc,str)
                            for p in doc.split("\n\n")),
                    cid+": retired statement still visible. Remove it or use --label reviewed.")
    if strategy.get("quantities"):
        numeric = {f"{tag}.{i}":item for tag,values in strategy["quantities"].items()
                   for i,item in enumerate(values,1)}
        holds = revision.audit(dict(numeric=record.get("numeric",{})),
                               dict(numeric=numeric,protected={},retired=[],approval_version=plan.get("approval_version")), False,
                               sources)
        require(not holds, "Unresolved experiment measurements. Use --label reviewed.")
    if plan.get("approval_version") == 1:
        import ms_renewal
        ms_renewal.remember_noedit(root, record)


def checked_plan(root):
    """Check baseline identity before comparisons and also on the no-edit archive path."""
    require(root.is_dir() and not root.is_symlink(),"Start with regression-plan.")
    plan = load(root,"plan.json")
    require(plan["run"]==root.parent.name,"Wrong review.")
    baseline(plan)
    _research_handoff(root, plan)
    require(type(plan.get("approval_version",0)) is int and plan.get("approval_version",0) in (0,1),
            "Unsupported comparison approval protocol.")
    if plan.get("approval_version"):
        approval_reports(root, plan)
    deep = root.parent/"deep"
    if "opening_figure" not in plan and (deep/"plan.json").is_file():
        # A legacy comparison could omit a known visual even when it was snapshotted.
        opening = opening_asset(deep, load_plan(deep,live=False))
        require(opening is None or any(f["role"]=="figure" and Path(f["path"])==opening
                                       for f in plan["files"]),
                "Legacy comparison omitted the reviewed first figure. Preserve its record and "
                "start a new comparison from the verified original with --figure.")
    return plan


def archive_prefix(path, size):
    """Hash only this release's accepted bytes, even after subsequent appends."""
    require(path.is_file() and not path.is_symlink() and path.resolve()==path,
            f"Missing or linked transfer archive: {path}")
    require(type(size) is int and 0 <= size <= path.stat().st_size,
            f"Truncated transfer archive: {path}")
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        while size:
            block = stream.read(min(size, 1024*1024))
            require(block, f"Transfer archive changed while reading: {path}")
            checksum.update(block)
            size -= len(block)
    return checksum.hexdigest()


def release_artifacts(deep, review, reports, transfer, previous):
    """Bind the full specialist reports and each transfer file as accepted at sign-off."""
    from ms_review import REPORTS
    from ms_transfers import transfer_paths

    proof = deep/"receipts.json"
    files = {REPORTS[s]:file_hash(reports/REPORTS[s]) for s in review["skills"]}
    stamp = dict(final=file_hash(deep/"final.json"), reports=files, archives={}, manuscripts={},
                 receipts=file_hash(proof) if proof.exists() or proof.is_symlink() else None)
    if transfer:
        # Include implicit new destinations as well as the pre-existing review sources.
        paths = transfer_paths(review)
        for path in paths["main"] + paths["supplement"]:
            require(not path.is_symlink() and path.resolve()==path, f"Linked transfer file: {path}")
            stamp["manuscripts"][str(path)] = file_hash(path) if path.exists() else None
        for path in paths["archive"]:
            require(not path.is_symlink() and path.resolve()==path, f"Linked archive: {path}")
            if not path.exists():
                continue
            size = path.stat().st_size
            if previous is not None:
                if str(path) not in previous["archives"] and reports!=deep.parent:
                    continue  # The first archive was created by a later run.
                size = previous["archives"].get(str(path), {}).get("size", size)
            stamp["archives"][str(path)] = dict(size=size, sha256=archive_prefix(path,size))
    return stamp


def release_evidence(root, plan, previous=None):
    """Check all dispositions while live. Replay only the dependencies this release used."""
    from ms_reports import review_report_dir
    from ms_review import receipts
    from ms_transfers import snapshot

    deep = root.parent/"deep"
    review = load_plan(deep, live=False)
    scope = plan.get("release_scope")
    if scope is None:
        # Upgrade an unfinished old comparison only after revalidating its review.
        require("release_scope" not in plan, "Review absent at comparison planning. Start a new run.")
        scope = review_scope(deep, close(deep,review,True))
    require(file_hash(deep/"final.json")==scope["final"], "Original review changed.")
    reports = review_report_dir(deep.parent)
    require(previous is not None or reports==deep.parent, "Cannot approve a new comparison of archived reports.")
    proof = deep/"receipts.json"
    present = proof.exists() or proof.is_symlink()
    require(present or not scope["required"],
            "Supply deep/receipts.json for every verified move, including deferred and rejected moves: "
            + ", ".join(scope["required"]))
    transfer = present or bool(scope["proposed"])
    stamp = release_artifacts(deep, review, reports, transfer, previous)
    if previous is not None:
        require(stamp["reports"]==previous["reports"], "Specialist report or author status changed after sign-off.")
        require(stamp==previous, "Transfer receipt, archive prefix or destination changed after sign-off.")
    if transfer and reports==deep.parent:
        receipts(deep,review,proof if present else None,plan["backup"])
    else:
        # After relocation the sealed prefix is authoritative. Do not audit later
        # append-only history as if it were the implementation of this review.
        close(deep,review,True)
        if transfer:
            snapshot(plan["backup"],review)
    require(stamp==release_artifacts(deep, review, reports, transfer, previous),
            "Review or transfer evidence changed during sign-off.")
    return stamp


def approval_reports(root, plan, *, outcomes=None):
    """Use one official roster for approval, adjudicator exclusions and replay."""
    from ms_reports import _active_graph, _blocked_ids, parse_report, review_report_dir
    from ms_review import REPORTS
    directory = review_report_dir(root.parent)
    paths = [directory/name for name in REPORTS.values()
             if (directory/name).exists() or (directory/name).is_symlink()]
    roster = {path.name: file_hash(path) for path in paths}
    reviewers = set()
    require(set(plan.get("initial_reports", [])) <= set(roster),
            "An original official report is missing. Restore the complete roster.")
    experiments = set(plan.get("position",{}).get("experiments", []))
    if outcomes is not None:
        experiments.update(tag for tag,outcome in outcomes.items() if outcome!="NOT_RUN")
    records = []
    for path in paths:
        parsed = parse_report(path)
        records.append(parsed)
        require(parsed["valid"], f"Invalid specialist report {path.name}: " + " ".join(parsed["errors"]))
        if parsed.get("audit_verifier"):
            reviewers.add(parsed["audit_verifier"].strip())
        for card in parsed["cards"]:
            if card["id"] in experiments:
                require(card_status(card["fields"]) != "rejected",
                        f"{card['id']}: author rejected this experiment. Resolve the veto before planning or approval.")
        require(file_hash(path)==roster[path.name], "Specialist report changed during validation.")
    blocked = _blocked_ids(_active_graph(records))
    require(not blocked, "Blocked by missing, rejected or cyclic prerequisites: " + ", ".join(blocked))
    if plan.get("release_scope"):
        review = load_plan(root.parent/"deep", live=False)
        require(set(roster)=={REPORTS[s] for s in review["skills"]},
                "Official reports differ from the frozen review.")
        if directory==root.parent:
            tracked = {f["path"] for f in plan["files"]}
            for item in review["sources"]:
                if item["role"] != "archive" and item["path"] not in tracked:
                    require(file_hash(Path(item["path"]))==item["sha256"],
                            "Untracked review input changed. Restore it or review this revision: "+item["path"])
    return roster, reviewers


def standalone_reports(directory, previous):
    """Bind the official specialist files present at sign-off, excluding logs and personal notes."""
    from ms_reports import review_report_dir
    from ms_review import REPORTS

    if previous is None:
        names = [name for name in REPORTS.values()
                 if (directory/name).exists() or (directory/name).is_symlink()]
    else:
        names = previous.get("reports",{})
        require(set(names)<=set(REPORTS.values()), "Unexpected specialist report name.")
        # Report-free comparisons still bind their archived logs and verdicts.
        directory = review_report_dir(directory)
        require(set(names)=={name for name in REPORTS.values()
                            if (directory/name).exists() or (directory/name).is_symlink()},
                "Standalone specialist roster changed after sign-off.")
    checked = {name:file_hash(directory/name) for name in names}
    require(previous is None or checked==names, "Standalone specialist report changed after sign-off.")
    return checked


def checked_package(plan, draft, release):
    """An explicitly tracked archive can grow after release only beyond its verified prefix."""
    current = {}
    for item in plan["files"]:
        prefix = release.get("archives",{}).get(item["path"])
        if prefix and item["role"]=="companion":
            current[item["id"]] = archive_prefix(Path(item["path"]), prefix["size"])
        else:
            current.update(files_at([item]))
    require(current==draft["files"], "The assessed draft changed after sign-off.")


def execute(root, command, *, renew=None):
    """Replay the immutable chain. Earlier rounds attest to the draft each panel saw."""
    plan = checked_plan(root)
    modern = plan.get("schema")==2
    from ms_reports import has_unchanged_archive
    archived = not (root/"round-0").exists() and has_unchanged_archive(root.parent)
    if archived:
        require(command in ("position", "status") and renew is None,
                "This unchanged comparison is archived. Start a new run.")
        if command=="status":
            return dict(state="archived", archived=True, comparison="unchanged")
    approve = command=="position" and not archived and not (root/"round-0").exists()
    require(renew is None or approve, "Renew an author decision only before editing or opening a comparison.")
    strategy = scientific_direction(root,plan,approve=approve,renew=renew) if "position" in plan else None
    if command=="position":
        require(strategy, "This historical synthesis predates the positioning challenge.")
        if not approve and not archived:
            replay = execute(root, "status")
            require(replay["state"] not in ("historical", "withheld"),
                    "Historical verification or a withheld comparison does not grant current approval.")
        result = dict(state="archived" if archived else "ready", **strategy)
        gate = unchanged_gate(plan, strategy)
        if gate:
            result["unchanged_gate"] = gate
        return result
    chain = digest([plan,strategy]) if strategy else digest(plan)
    rows, issues, previous = [], {}, {}
    candidates, historical_gaps = [], []
    if strategy and strategy.get("record") and not plan.get("preedit"):
        require(command in ("check","status"), "Archived evidence without pre-edit approval is for replay only.")
        historical_gaps.append("No pre-edit experiment seal.")
    scientific = set()
    excluded = set(plan["excluded"])
    if strategy:
        excluded.update(strategy["reviewers"])
    if plan.get("approval_version"):
        from ms_renewal import noedit_auditors
        excluded.update(noedit_auditors(root))
        reports_at_start, specialist_reviewers = approval_reports(root, plan)
        excluded.update(specialist_reviewers)
    prior_reviewers = set(excluded)
    last_files = {f["id"]: f["hash"] for f in plan["files"]}
    retest = False
    for cycle in range(MAX_REPAIRS+1):
        folder = root/f"round-{cycle}"
        if not folder.exists():
            if command=="open":
                open_round(root,plan,cycle,chain,strategy)
                command="status"
            elif command=="map":
                require(modern, "Section maps require a new comparison plan.")
                scopes, groups = alignment(root,plan,cycle)
                return dict(cycle=cycle,scopes=scopes,components=groups,override=str(root/f"map-{cycle}.json"))
            else:
                require(command=="status","No open draft for this operation.")
                return dict(state="ready for comparison" if not cycle else "repair", cycle=cycle,
                            next="regression-open")
        require(folder.is_dir() and not folder.is_symlink(),"Linked round.")
        draft = load(folder,"draft.json")
        extra = [{k:draft[k] for k in ("components","evidence","reference")}] if modern else []
        retest = modern or retest or any(draft["files"][f["id"]]!=last_files[f["id"]]
                               for f in plan["files"] if f["role"]!="figure")
        last_files = draft["files"]
        expected = digest([chain,cycle,draft["files"],draft["jobs"],*extra])
        require(draft["gate"]==expected,"Draft or earlier evidence changed.")
        identity = reader_identity(plan, draft)
        repeated = [i for i, previous_id in enumerate(candidates) if previous_id == identity]
        candidates.append(identity)
        finished = (folder/"verdict.json").exists()
        if modern and not finished:
            check_legacy_packet(plan,draft)
        responses,pending = read_batch(folder,draft,prior_reviewers,previous)
        seal = folder/"readings.json"
        if not finished:
            if modern:
                require(read(root/f"key-{cycle}.json")==draft["reference"],
                        "Revised reference changed after reader assignment.")
            require(files_at(plan["files"])==draft["files"],"Draft changed during review. Restore the reviewed files.")
            require(command!="open","This round is already open.")
        fresh = folder/"readers.json"
        answers = read(fresh) if modern and (fresh.exists() or fresh.is_symlink()) else {}
        jobs = []
        if modern:
            evidence = draft["evidence"]
            first = evidence.get("first_figure")
            jobs = revision.reader_jobs(answers, expected, [first] if first else evidence["figure"],
                                        openings=evidence.get("openings"))
            if "first_figure" in evidence and not first:
                require(answers.get("figure",{}).get("opening",{}).get("rendered") is None,
                        "Do not identify a rendered figure outside the comparison.")
        separate_research(plan, [row["agent"] for row in responses.values()])
        stamp = dict(gate=expected,receipts=digest(responses))
        if modern:
            stamp["retests"] = digest(answers)
            identities = [a["agent"] for a in answers.values() if "agent" in a]
            separate_research(plan, identities)
            require(len(identities)==len(set(identities)) and not set(identities).intersection(
                excluded | {row["agent"] for row in responses.values()}),
                "Fresh retests require unused, distinct identities.")
        if plan.get("approval_version"):
            stamp["reports"] = reports_at_start
        if modern and seal.exists():
            require(fresh.is_file(),"Locked retest record missing.")
        flagged = set()
        current_issues = issue_ids(draft["jobs"], responses, flagged) if not pending else {}
        deficient = pending_retests(answers) if modern else []
        if not seal.exists():
            if command=="status":
                return dict(state="reading",cycle=cycle,gate=expected,pending=pending,
                            retests_pending=deficient, repeated_rounds=repeated,
                            notice="Coordinator only. Use draft.json privately to map labels. Withhold histories and paths."
                                   + (" This candidate repeats an earlier draft. Recheck it after lock." if repeated else ""))
            require(command=="lock" and not pending, f"Lock all readings first. Missing: {sorted(pending)}")
            require(not modern or fresh.exists(),
                    "Supply readers.json before lock. Record unavailable retests with an explicit empty object.")
            require(not (folder/"decision.json").exists(),"Adjudication must follow the blind lock.")
            saved(folder,"readings.json",stamp)
        verdict = load(folder,"readings.json")
        require(verdict.get("reports")==stamp.get("reports"),
                "Official specialist set or content changed after lock. Recheck approval and rejection decisions.")
        require(not pending and verdict==stamp, "Locked readings changed.")
        previous = {tag:t["agent"] for tag,t in responses.items()}
        compromised = any(t["exposure"]=="compromised" for t in responses.values())
        issues.update({f"{cycle}:{k}":v for k,v in current_issues.items()})
        scientific.update(f"{cycle}:{k}" for k in flagged)
        if not finished and command in ("lock","status"):
            required = [k for k in FRESH if k!="figure" or "absent" not in answers.get(k,{})]
            return dict(state="locked",cycle=cycle,issues=issues,previous_strengths=plan["prior"],
                        lock_id=digest(stamp) if plan.get("approval_version") else None,
                        repeated_rounds=repeated, reopened_issues=reopened_issues(issues, repeated),
                        scientific_required=sorted(scientific), retests_pending=deficient,
                        fresh_required=required if retest else [],
                        evidence=draft.get("evidence"), unmatched=any(c.get("unmatched") for c in draft.get("components",[])),
                        next=f"Write round-{cycle}/decision.json and run regression-finish.")
        require(finished or command=="finish","Decision outstanding.")
        dec = read(folder/"decision.json")
        if plan.get("approval_version"):
            require(dec.get("lock_id")==digest(stamp),
                    "Return the current lock_id from regression-lock or regression-status in decision.json.")
        if strategy and ("final" in plan["position"] or strategy.get("record")):
            require(dec.get("direction")==strategy["choice"], "Check the actual draft against the authorised thesis.")
            fields(dec, ("alignment",), "Trace thesis, evidence, figures, conclusions and companions")
        excluded.update(previous.values())
        verified = None
        effective_holds = {}
        if modern:
            names = {j["id"]:j["worker"] for j in jobs}
            require(dec.get("fresh",names)==names,"Use identities from the locked independent retest receipts.")
            dec["fresh"] = names
            # Files kept for provenance remain hashed but cannot substantiate the revision.
            sources = None if finished else revision.visible_sources([
                f for f in plan["files"] if f["role"]!="figure" or f["id"] in evidence["figure"]])
            verified = revision.assess(jobs,answers,dec,sources and sources["F1"])
            if dec["checks"]["readability"]["status"]=="pass":
                fields(dec["checks"]["readability"], ("hierarchy",), "Verify the contribution hierarchy")
            if evidence.get("companions"):
                audits = dec.get("companions", {})
                require(isinstance(audits,dict) and set(audits)==set(evidence["companions"]),
                        "Audit every companion in the frozen roster.")
                for tag, audit in audits.items():
                    fields(audit, ("comparison","evidence"), tag+" check companion content against both versions")
            evidence_holds = revision.audit(dec,draft["evidence"],any(c.get("unmatched") for c in draft["components"]),sources)
            effective_holds = {"readability":list(verified), "integrity":evidence_holds}
            verified = verified + evidence_holds
        separate_research(plan, [dec.get("auditor"), *dec.get("fresh", {}).values()])
        state, problems = judge(dec, excluded, issues, cycle, compromised, retest, verified, scientific,
                                repeated_rounds=repeated,
                                historical_gaps=historical_gaps if finished and "release_scope" not in plan else None)
        for resolution in dec["resolutions"]:
            if resolution["risk"]=="scientific":
                scientific.update(resolution["ids"])
        retest = dec["checks"]["readability"]["status"]!="pass"
        tally = Counter()
        for tag, task in draft["jobs"].items():
            if task["role"]=="whole":
                pick = responses[tag].get("choice","recused")
                if pick in ("A","B"):
                    pick = "revised" if pick==task["current"] else "previous"
                tally[pick] += 1
        counts = ", ".join(f"{key} {n}" for key,n in sorted(tally.items()))
        result = dict(state=state,problems=problems,decision=dec,issues=dict(issues),preferences=counts)
        sealed = load(folder,"verdict.json") if finished else {}
        deep = root.parent/"deep"
        historical = False
        if state=="pass" and (plan.get("release_scope") or (deep/"plan.json").exists()
                              or "final" in plan.get("position",{}) or "final" in sealed.get("release",{})):
            if finished and "release" not in sealed and "release_scope" not in plan:
                # Replay the historical chain without treating old receipt hashes as a new approval.
                historical = True
                path = deep/"receipts.json"
                if modern and "first_figure" in draft["evidence"] and (
                        draft["evidence"].get("transfers") or path.exists() or path.is_symlink()):
                    result["transfers"] = file_hash(path)
            else:
                result["release"] = release_evidence(root,plan,sealed.get("release"))
        elif state=="pass" and "release_scope" in plan:
            reports = standalone_reports(root.parent, sealed.get("release",{}) if finished else None)
            if reports:
                result["release"] = dict(reports=reports)
        checkpoint = dict(chain=digest([verdict,result]),state=state)
        if "release" in result:
            checkpoint["release"] = result["release"]
        chain = checkpoint["chain"]
        if finished:
            require(sealed==checkpoint,"Sealed decision changed.")
        if modern and "first_figure" in draft["evidence"]:
            if "comprehension" in problems:
                effective_holds["readability"].append("comprehension")
            if "correctness" in problems:
                effective_holds["science"] = ["correctness"]
            blocked_issues = scientific.intersection(problems)
            if blocked_issues:
                effective_holds.setdefault("science", []).extend(sorted(blocked_issues))
            result["effective_holds"] = effective_holds
        rows.append(result)
        if state=="repair":
            if plan.get("approval_version"):
                for index, issue in enumerate(effective_holds.get("readability", []), 1):
                    issues[f"{cycle}:retest/{index}"] = str(issue)
            if not finished:
                saved(folder,"verdict.json",checkpoint)
                return dict(state=state,cycle=cycle,problems=problems,next="Repair within scope, then regression-open.")
            continue
        require(command in ("status","finish","check"),"This comparison has ended.")
        checked_package(plan, draft, result.get("release",{}))
        outputs = {"REGRESSION.md":report(rows,plan,strategy),
                   "STRENGTHS.md":"# Strengths worth preserving\n\n"+safe(dec["strengths"])+
                   "\n\n**Earlier strengths revisited** — "+safe(dec["prior"])+"\n"}
        if not finished:
            # Input and rendering errors must remain correctable before sealing.
            if plan.get("approval_version"):
                require(approval_reports(root, plan)[0]==reports_at_start,
                        "Specialist reports changed during sign-off.")
            saved(folder,"verdict.json",checkpoint)
        for name,body in outputs.items():
            if command=="finish":
                publish_once(root/name,body)
            require(read_text(root/name)==body, f"Missing or altered {name}.")
        if historical:
            return dict(state="historical", prior_state=state, report=str(root/"REGRESSION.md"),
                        notice="Historical chain verified. Transfer destinations and author decisions were "
                               "not sealed. A new review is required for current approval.")
        if historical_gaps:
            return dict(state="historical", prior_state=state, report=str(root/"REGRESSION.md"),
                        notice="Historical chain verified without current repair checks. "
                               "A new review is required for approval.", problems=historical_gaps)
        return dict(state=state,cycles=cycle,problems=problems,choice=dec["choice"],
                    report=str(root/"REGRESSION.md"), strengths=str(root/"STRENGTHS.md"))


def read_text(path):
    require(path.is_file() and not path.is_symlink(), f"Missing or linked report: {path}")
    return path.read_text(encoding="utf-8")


def verify_archive(rdir, label):
    root = rdir/"regression"
    if root.is_symlink():
        raise ValueError("Refusing linked regression directory.")
    if root.exists() and lifecycle.abandoned(root):
        require(label=="reviewed", "An abandoned comparison may be archived only with --label reviewed.")
        require(load(root,"plan.json")["run"]==rdir.name, "Wrong comparison run.")
        return False
    if label=="converged":
        history = rdir/"history"
        require(not history.is_symlink(), "Refusing linked history.")
        log = rdir/"EXPERIMENT_LOG.md"
        if log.exists() or log.is_symlink() or any(history.glob("round_*/EXPERIMENT_LOG.md")):
            require(root.is_dir() and "position" in load(root,"plan.json"),
                    "Reassess the experiment log with a positioning comparison plan or use --label reviewed.")
    if not root.exists():
        if (rdir/"deep"/"plan.json").exists() and any(
                (rdir/name).exists() for name in ("IMPLEMENTATION_LOG.md","SYNTHESIS_PLAN.md")):
            plan = load_plan(rdir/"deep", live=False)
            opening = opening_asset(rdir/"deep",plan)
            for item in plan["sources"]:
                if item["role"] in ("main","supplement") or Path(item["path"])==opening:
                    require(file_hash(Path(item["path"]))==item["sha256"],
                            "Revised manuscript needs a regression review before archiving.")
        return False
    if not (root/"round-0").exists():
        plan = checked_plan(root)
        if unchanged_packet(root, plan):
            if "position" in plan and label!="reviewed":
                check_unchanged(root,plan,scientific_direction(root,plan))
            if label!="reviewed" and (plan.get("release_scope") or (rdir/"deep"/"plan.json").exists()):
                release_evidence(root,plan)
            return False
    result = execute(root,"check")
    require(result["state"]=="pass" or (result["state"] in ("withheld","historical") and label=="reviewed"),
            "Comparative sign-off withheld. Archive a closed adverse review only with --label reviewed.")
    return True


def run(args):
    try:
        root = location(args.reports_dir).parent/"regression"
        action = "position" if args.command=="position-check" else args.command.split("-")[1]
        from contextlib import nullcontext
        require(not root.is_symlink(), "Refusing linked regression directory.")
        root = root.resolve()
        guard = nullcontext() if action in ("status", "check") else lifecycle.planning_lock(root.parent.parent)
        with guard:
            if action=="plan":
                result = create(root,args)
            elif lifecycle.abandoned(root):
                require(action=="status", "Comparison abandoned. Start a new run.")
                result = dict(state="abandoned", **read(root/"abandoned.json"))
            elif action=="abandon":
                result = lifecycle.retire(root,args.reason)
            else:
                from ms_reports import has_unchanged_archive
                if action=="position" and not (root/"round-0").exists() and not has_unchanged_archive(root.parent):
                    plan = checked_plan(root)
                    lifecycle.check_permission(args.reports_dir, [Path(f["path"]) for f in plan["files"]],
                                               plan["backup"])
                result = execute(root,action,renew=getattr(args,"renew_approval",None))
        print(json.dumps(result,ensure_ascii=True,indent=2))
        return 0 if action!="check" or result["state"]=="pass" else 1
    except (ValueError, KeyError, TypeError, IndexError, RuntimeError, AttributeError, OSError) as exc:
        print(f"ERROR: {exc}",file=sys.stderr)
        return 1


def register(parser):
    gate = parser.add_parser("position-check",help="Check the author decision against new scientific evidence")
    gate.add_argument("--reports-dir",required=True)
    gate.add_argument("--renew-approval", help="Reason and fresh author confirmation for changed evidence before edits")
    gate.set_defaults(func=run)
    for action in ("plan","map","open","status","lock","finish","check","abandon"):
        cmd = parser.add_parser("regression-"+action,help="Post-synthesis comparison — "+action)
        cmd.add_argument("--reports-dir",required=True)
        if action=="abandon":
            cmd.add_argument("--reason", required=True)
        if action=="plan":
            cmd.add_argument("--before",required=True)
            cmd.add_argument("--draft",required=True)
            cmd.add_argument("--supp",action="append",default=[])
            cmd.add_argument("--figure",action="append",default=[])
            cmd.add_argument("--companion", action="append", default=[],
                             help="Track a private audit input or a verified template Markdown render. Repeat as needed.")
            cmd.add_argument("--reader-companion", action="append", default=[],
                             help="Track a PDF or DOCX approved for blind comparison. Verify its contents before dispatch.")
            cmd.add_argument("--editor",action="append",required=True)
            cmd.add_argument("--workers",type=int,required=True)
            cmd.add_argument("--prior")
            cmd.add_argument("--thesis",choices=(*position.LENSES,"pending"))
            cmd.add_argument("--authority",choices=("author","autonomous"))
            cmd.add_argument("--approval")
            cmd.add_argument("--experiment",action="append",default=[])
            cmd.add_argument("--optional-experiment",action="append",default=[],
                             help="Mark a planned analysis optional before seeing its outcome")
            cmd.add_argument("--stage1-script",action="append",default=[],
                             help="Tracked companion script approved for patching before position-check")
            cmd.add_argument("--tests-claim",action="append",default=[])
            cmd.add_argument("--claim-dependencies",help="Reassessed dependencies for verified schema 6 claims (JSON)")
        cmd.set_defaults(func=run)
