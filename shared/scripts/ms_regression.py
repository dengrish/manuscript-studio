"""Post-synthesis comparison. The host supplies independent readers and makes approved edits."""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
import secrets
import sys

import ms_position as position
import ms_revision as revision
from ms_adjudication import exact, fields, refs, require, safe, text
from ms_clarity import sections
from ms_core import load_snapshot_manifest, sha256_file
from ms_reports import enforce_manuscript_write_lock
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
    if (deep/"plan.json").exists():
        review = load_plan(deep)
        approved = close(deep,review,True)
        if review["schema"]>=6:
            position.authorisation(args.thesis,args.authority,args.approval,
                                   approved["eligible_theses"],approved["direction"])
            strategy = dict(choice=args.thesis, authority=args.authority, approval=args.approval,
                            advice=approved["direction"], final=file_hash(deep/"final.json"),
                            claims=read(deep/"final.json")["verified_claims"])
            strategy["graph"] = {cid:dict(depends=[]) for cid in strategy["claims"]}
            if review["schema"]>=7:
                claims = read(deep/"claims.json")["claims"]
                bundle = dict(quantities={cid:r["quantities"] for cid,r in claims.items() if r["quantities"]},
                              protected=[r for r in read(deep/"placements.json") if r["protected"]])
                strategy["graph"] = {cid:dict(depends=r["depends"]) for cid,r in claims.items()}
            if args.authority=="autonomous":
                require(not any(c["fields"]["Category"].strip("` ")=="full_rearchitecture"
                                and c["fields"]["Status"].strip("` ").lower()=="approved"
                                for c in active_structure(deep.parent)),
                        "Do not auto-approve a full rearchitecture.")
        blocked.update(read(deep/"inbox"/(job["id"]+".json"))["agent"] for job in review["jobs"])
        frozen = {Path(f["path"]):f["role"] for f in review["sources"] if f["role"] in ("main","supplement")}

    if not strategy:
        require(not (args.thesis or args.authority or args.approval),
                "A new scientific direction requires a completed positioning review.")
        strategy = dict(choice="incumbent",claims=[])
    require(len(set(args.experiment))==len(args.experiment) and
            all(re.fullmatch(r"[A-Z][A-Z0-9_-]*",tag) and tag not in strategy.get("graph",strategy["claims"]) and tag not in strategy["claims"]
                for tag in args.experiment), "Choose distinct experiment IDs.")
    require(strategy["choice"]!="pending" or args.experiment,
            "Defer the direction only when an approved experiment is still pending.")
    strategy["experiments"] = args.experiment
    graph = strategy.setdefault("graph",{})
    targets = {}
    for arg in args.tests_claim:
        tag, sep, values = arg.partition("=")
        require(sep and tag in args.experiment and tag not in targets, "Use --tests-claim EXP-ID=C1,C2 or EXP-ID=new.")
        targets[tag] = [] if values=="new" else values.split(",")
        refs(targets[tag],graph,tag+" planned claim IDs",optional=True)
    require(not graph or set(targets)==set(args.experiment),
            "Freeze the target of every planned analysis using --tests-claim EXP-ID=C1,C2 or EXP-ID=new.")
    strategy["targets"] = targets
    files, selected = [], {}
    for role, paths in (("main",[args.draft]), ("supplement",args.supp), ("figure",args.figure)):
        for path in paths:
            raw = Path(path)
            require(not raw.is_symlink(), "Use real paths for comparison inputs.")
            path = raw.resolve()
            require(path in entries and path not in selected and root.parent not in path.parents,
                    f"Duplicate, internal or unsnapshotted input: {path}")
            entry = entries[path]
            selected[path] = role
            require(entry["existed"] or role!="main", "The baseline must contain a draft.")
            old = backup/entry["backup_rel"] if entry["existed"] else None
            require((file_hash(path)==entry["sha256"]) if old else not path.exists(),
                    f"Freeze the comparison before editing: {path}")
            files.append(dict(id=f"F{len(files)+1}", role=role, path=str(path),
                              old=str(old) if old else None, hash=entry.get("sha256")))
    require(frozen.items() <= selected.items(), "Include the frozen main manuscript and all supplements.")
    allowed, errors = enforce_manuscript_write_lock(target_paths=list(selected), reports_dir=root.parent)
    require(allowed, " ".join(errors))
    prior = Path(args.prior).resolve(strict=True) if args.prior else None
    if prior:
        require(prior.name=="STRENGTHS.md" and prior.parent!=root, "Select a previous strengths record.")
    plan = dict(schema=2, evidence=bundle, run=root.parent.name, workers=args.workers, position=strategy, excluded=sorted(blocked), files=files,
                prior=str(prior) if prior else None, prior_hash=file_hash(prior) if prior else None,
                backup=str(backup), manifest=file_hash(backup/"manifest.json"), nonce=secrets.token_hex(16))
    baseline(plan)
    root.mkdir()
    saved(root,"plan.json",plan)
    return dict(workers=args.workers, state="baseline frozen", next="position-check after analyses, before editing",
                suggested_workers=suggested(review["workers"]) if frozen else None)


def index(files, key):
    """Hide earlier file names. Return line locators only, including additions and omissions."""
    prose = [dict(f,path=f[key]) for f in files if f["role"]!="figure" and f[key] and Path(f[key]).is_file()]
    units = sections(prose)
    scopes = [f"{k}-{v['end']}" for k,v in units.items()]
    scopes.extend(f["id"] for f in files if f["role"]=="figure" and f[key] and Path(f[key]).is_file())
    return scopes


def schedule(plan, scopes, components=None):
    """Private mapping for the coordinator. Alternate both label and first exposure within roles."""
    tasks = {}
    k = plan["workers"]
    seed = int(plan["nonce"],16)
    for i in range(k):
        role, seat = ROLES[i%3], i//3
        count = len(range(i%3,k,3))
        # One independent random offset per role. Vary which version appears first.
        offset = (seed >> (4*(i%3))) & 3
        first = (seat + offset) % 2
        order = "AB" if (seat//2 + offset//2)%2 == 0 else "BA"
        current = order[first]
        scope = {}
        for label in "AB":
            side = "current" if label==current else "previous"
            units = scopes[side]
            if role=="sections" and components:
                assigned = components[seat::count] or [components[seat%len(components)]]
                units = [k for group in assigned for k in group[side]]
            elif role=="sections":
                lo, hi = seat*len(units)//count, (seat+1)*len(units)//count
                units = units[lo:max(lo+1,hi)]
            scope[label] = units
        axes = list(AXES) if role=="whole" else list(AXES[seat::count] or [AXES[seat%len(AXES)]])
        tasks[f"R{i+1:04}"] = dict(role=role, order=order, current=current, scope=scope, axes=axes)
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


def issue_ids(jobs, responses):
    """Every preference against the candidate and every potential loss must be reconciled."""
    issues = {}
    for tag, task in jobs.items():
        row = responses[tag]
        if row["exposure"]=="compromised":
            issues[tag+"/exposure"] = row["reason"]
            continue
        if row["choice"] not in (task["current"],"tie"):
            issues[tag+"/overall"] = row["reason"]
        for axis, item in row["axes"].items():
            if item["winner"] not in (task["current"],"tie"):
                issues[tag+"/"+axis] = item["reason"]
        for i, loss in enumerate(row["losses"],1):
            if loss["stronger"]!=task["current"]:
                issues[f"{tag}/loss{i}/{loss['axis']}"] = loss["impact"]
    return issues


def judge(decision, excluded, issues, cycle, compromised, retest, verified=None):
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
        if outcome in ("worse","mixed"):
            fields(item, ("tradeoff",),axis)
        protected = ("correctness","comprehension") if verified is not None else ("correctness",)
        if outcome=="uncertain" or (axis in protected and outcome in ("worse","mixed")):
            problems.append(axis)
    require(isinstance(decision.get("resolutions"),list), "Reconcile every comparative objection.")
    covered = set()
    for row in decision["resolutions"]:
        fields(row, ("evidence","reason"),"Resolution")
        refs(row.get("ids"),issues.keys()-covered,"Issue coverage")
        covered.update(row["ids"])
        choice, state = row.get("action"), row.get("status")
        require(choice in ("keep","restore","combine","rewrite"), "Choose a remedy.")
        require(row.get("risk") in ("scientific","editorial"), "Classify each risk.")
        require(state in ("repair","fixed","dismissed","tradeoff","open"), "Unknown disposition.")
        if state=="fixed":
            require(cycle and choice!="keep" and all(not k.startswith(f"{cycle}:") for k in row["ids"]),
                    "Only an earlier concern can be closed by a verified repair.")
        if any(k.endswith("/correctness") for k in row["ids"]):
            require(row["risk"]=="scientific", "A correctness concern needs scientific review.")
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
        for row in item["decision"]["resolutions"]:
            lines += [f"- {', '.join(row['ids'])} · **{row['status']}** · {row['risk']} · {row['action']} · "
                      +safe(row["reason"])+" — "+safe(row["evidence"])]
            for key in row["ids"]:
                lines.append("  - " + key + " — " + safe(item["issues"][key]))
        lines.append("")
    lines += ["## Final independent checks", ""]
    for name in CHECKS:
        check = decision["checks"][name]
        lines.append(f"- {name} · {check['status']} — "+safe(check["evidence"]))
    return "\n".join(lines)+"\n"


def alignment(root, plan, cycle):
    sides = {side:revision.inventory(plan["files"],key)
             for side,key in zip(revision.SIDES,("old","path"))}
    path = root/f"map-{cycle}.json"
    require(not path.is_symlink(),"Refusing linked section mapping.")
    groups = revision.counterparts(sides,read(path) if path.exists() else [])
    return {k:list(v) for k,v in sides.items()}, groups


def open_round(root, plan, cycle, chain, strategy):
    require(cycle <= MAX_REPAIRS, "Repair limit reached.")
    files = plan["files"]
    current = files_at(files)
    require(current["F1"], "Missing revised main manuscript.")
    for f in files:
        if f["role"]=="supplement" and f["hash"]:
            require(current[f["id"]], "Missing revised supplement.")
    old = {f["id"]: f["hash"] for f in files}
    require(current!=old, "No new draft. Do not claim a comparative improvement.")
    if cycle:
        last = load(root/f"round-{cycle-1}","draft.json")
        require(last["files"]!=current, "A repair recheck needs an actual revision.")
    extra = {}
    if plan.get("schema")==2:
        scopes, components = alignment(root,plan,cycle)
        reference = read(root/f"key-{cycle}.json")
        fields(reference, (*revision.story.PARTS,*revision.advance.QUESTIONS,"quote"), "Revised reference")
        require(reference["quote"] in revision.visible_sources(files)["F1"],
                "Anchor the revised reference in the current article.")
        extra = dict(components=components,reference=reference,
                     evidence=revision.material(plan,plan["evidence"],strategy.get("retired",[])))
        jobs = schedule(plan,scopes,components)
    else:
        scopes = dict(previous=index(files,"old"), current=index(files,"path"))
        jobs = schedule(plan,scopes)
    gate = digest([chain,cycle,current,jobs,*([extra] if extra else [])])
    folder = root/f"round-{cycle}"
    folder.mkdir()
    (folder/"inbox").mkdir()
    saved(folder,"draft.json",dict(files=current,jobs=jobs,gate=gate,**extra))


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


def scientific_direction(root, plan):
    """Bind the final author choice and any later evidence to every candidate."""
    base = plan["position"]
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
        require(not base["experiments"] and base["choice"]!="pending",
                "Resolve the deferred thesis and account for planned analyses before editing.")
        return dict(choice=base["choice"],material=[],reviewers=[],**original)
    data = read(path)
    if not log.exists() and (root/"REGRESSION.md").is_file():
        # archive-round moves active logs into history. Match only this exact digest.
        history = root.parent/"history"
        require(not history.is_symlink(), "Refusing linked history.")
        matches = [p for p in history.glob("round_*/EXPERIMENT_LOG.md")
                   if not p.parent.is_symlink() and file_hash(p)==data["log_sha256"]]
        require(len(matches)==1, "Cannot identify the archived experiment log.")
        log = matches[0]
    require(file_hash(log)==data["log_sha256"], "Experiment log changed. Reassess the scientific direction.")
    markers = position.outcomes(read_text(log))
    state = position.reconsider(base,markers,data["assessment"],set(plan["excluded"]))
    if "finalists" in data["assessment"]:
        original.update(thesis=data["assessment"]["finalists"][state["choice"]]["thesis"],
                        change=data["assessment"]["change"])
    return dict(state, record=digest(data), **original)


def execute(root, command):
    """Replay the immutable chain. Earlier rounds attest to the draft each panel saw."""
    require(root.is_dir() and not root.is_symlink(),"Start with regression-plan.")
    plan = load(root,"plan.json")
    require(plan["run"]==root.parent.name,"Wrong review.")
    baseline(plan)
    modern = plan.get("schema")==2
    strategy = scientific_direction(root,plan) if "position" in plan else None
    if command=="position":
        require(strategy, "This historical synthesis predates the positioning challenge.")
        if (root/"round-0").exists():
            execute(root, "status")
        return dict(state="ready", **strategy)
    chain = digest([plan,strategy]) if strategy else digest(plan)
    rows, issues, previous = [], {}, {}
    excluded = set(plan["excluded"])
    if strategy:
        excluded.update(strategy["reviewers"])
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
        finished = (folder/"verdict.json").exists()
        responses,pending = read_batch(folder,draft,set(plan["excluded"]) | set(strategy["reviewers"] if strategy else []),previous)
        seal = folder/"readings.json"
        if not finished:
            if modern:
                require(read(root/f"key-{cycle}.json")==draft["reference"],
                        "Revised reference changed after reader assignment.")
            require(files_at(plan["files"])==draft["files"],"Draft changed during review. Restore the reviewed files.")
            require(command!="open","This round is already open.")
        fresh = folder/"readers.json"
        answers = read(fresh) if modern and (fresh.exists() or fresh.is_symlink()) else {}
        jobs = revision.reader_jobs(answers,expected,draft["evidence"]["figure"]) if modern else []
        stamp = dict(gate=expected,receipts=digest(responses))
        if modern:
            stamp["retests"] = digest(answers)
            identities = [a["agent"] for a in answers.values() if "agent" in a]
            require(len(identities)==len(set(identities)) and not set(identities).intersection(
                excluded | {row["agent"] for row in responses.values()}),
                "Fresh retests require unused, distinct identities.")
        if modern and seal.exists():
            require(fresh.is_file(),"Locked retest record missing.")
        if not seal.exists():
            if command=="status":
                return dict(state="reading",cycle=cycle,gate=expected,pending=pending,
                            retests_pending=[k for k in FRESH if k not in answers] if modern else [],
                            notice="Coordinator only. Use draft.json privately to map labels. Withhold histories and paths.")
            require(command=="lock" and not pending, f"Lock all readings first. Missing: {sorted(pending)}")
            require(not modern or fresh.exists(),
                    "Supply readers.json before lock. Record unavailable retests with an explicit empty object.")
            require(not (folder/"decision.json").exists(),"Adjudication must follow the blind lock.")
            saved(folder,"readings.json",stamp)
        verdict = load(folder,"readings.json")
        require(not pending and verdict==stamp, "Locked readings changed.")
        previous = {tag:t["agent"] for tag,t in responses.items()}
        compromised = any(t["exposure"]=="compromised" for t in responses.values())
        issues.update({f"{cycle}:{k}":v for k,v in issue_ids(draft["jobs"],responses).items()})
        if not finished and command in ("lock","status"):
            return dict(state="locked",cycle=cycle,issues=issues,previous_strengths=plan["prior"],
                        fresh_required=list(FRESH) if retest else [],
                        evidence=draft.get("evidence"), unmatched=any(c.get("unmatched") for c in draft.get("components",[])),
                        next=f"Write round-{cycle}/decision.json and run regression-finish.")
        require(finished or command=="finish","Decision outstanding.")
        dec = read(folder/"decision.json")
        if strategy and ("final" in plan["position"] or strategy.get("record")):
            require(dec.get("direction")==strategy["choice"], "Check the actual draft against the authorised thesis.")
            fields(dec, ("alignment",), "Trace thesis, evidence, figures, conclusions and companions")
        excluded.update(previous.values())
        verified = None
        if modern:
            names = {j["id"]:j["worker"] for j in jobs}
            require(dec.get("fresh",names)==names,"Use identities from the locked independent retest receipts.")
            dec["fresh"] = names
            sources = None if finished else revision.visible_sources(plan["files"])
            verified = revision.assess(jobs,answers,dec,sources and sources["F1"])
            if dec["checks"]["readability"]["status"]=="pass":
                fields(dec["checks"]["readability"], ("hierarchy",), "Verify the contribution hierarchy")
            verified += revision.audit(dec,draft["evidence"],any(c.get("unmatched") for c in draft["components"]),sources)
        state, problems = judge(dec, excluded, issues, cycle, compromised, retest, verified)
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
        chain = digest([verdict,result])
        if not finished:
            saved(folder,"verdict.json",dict(chain=chain,state=state))
        require(load(folder,"verdict.json")==dict(chain=chain,state=state),"Sealed decision changed.")
        rows.append(result)
        if state=="repair":
            if not finished:
                return dict(state=state,cycle=cycle,problems=problems,next="Repair within scope, then regression-open.")
            continue
        require(command in ("status","finish","check"),"This comparison has ended.")
        require(files_at(plan["files"])==draft["files"],"The assessed draft changed after sign-off.")
        outputs = {"REGRESSION.md":report(rows,plan,strategy),
                   "STRENGTHS.md":"# Strengths worth preserving\n\n"+safe(dec["strengths"])+
                   "\n\n**Earlier strengths revisited** — "+safe(dec["prior"])+"\n"}
        for name,body in outputs.items():
            if command=="finish":
                publish_once(root/name,body)
            require(read_text(root/name)==body, f"Missing or altered {name}.")
        return dict(state=state,cycles=cycle,problems=problems,choice=dec["choice"],
                    report=str(root/"REGRESSION.md"), strengths=str(root/"STRENGTHS.md"))


def read_text(path):
    require(path.is_file() and not path.is_symlink(), f"Missing or linked report: {path}")
    return path.read_text(encoding="utf-8")


def verify_archive(rdir, label):
    root = rdir/"regression"
    if root.is_symlink():
        raise ValueError("Refusing linked regression directory.")
    if not root.exists():
        if (rdir/"deep"/"plan.json").exists() and any(
                (rdir/name).exists() for name in ("IMPLEMENTATION_LOG.md","SYNTHESIS_PLAN.md")):
            plan = load_plan(rdir/"deep", live=False)
            for item in plan["sources"]:
                if item["role"] in ("main","supplement"):
                    require(file_hash(Path(item["path"]))==item["sha256"],
                            "Revised manuscript needs a regression review before archiving.")
        return False
    if not (root/"round-0").exists():
        plan = load(root,"plan.json")
        baseline(plan)
        if files_at(plan["files"])=={f["id"]:f["hash"] for f in plan["files"]}:
            if "position" in plan and label!="reviewed":
                scientific_direction(root,plan)
            return False
    result = execute(root,"check")
    require(result["state"]=="pass" or (result["state"]=="withheld" and label=="reviewed"),
            "Comparative sign-off withheld. Archive a closed adverse review only with --label reviewed.")
    return True


def run(args):
    try:
        root = location(args.reports_dir).parent/"regression"
        action = "position" if args.command=="position-check" else args.command.split("-")[1]
        result = create(root,args) if action=="plan" else execute(root,action)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0 if action!="check" or result["state"]=="pass" else 1
    except (ValueError, KeyError, TypeError, IndexError, RuntimeError, AttributeError, OSError) as exc:
        print(f"ERROR: {exc}",file=sys.stderr)
        return 1


def register(parser):
    gate = parser.add_parser("position-check",help="Check the author decision against new scientific evidence")
    gate.add_argument("--reports-dir",required=True)
    gate.set_defaults(func=run)
    for action in ("plan","map","open","status","lock","finish","check"):
        cmd = parser.add_parser("regression-"+action,help="Post-synthesis comparison — "+action)
        cmd.add_argument("--reports-dir",required=True)
        if action=="plan":
            cmd.add_argument("--before",required=True)
            cmd.add_argument("--draft",required=True)
            cmd.add_argument("--supp",action="append",default=[])
            cmd.add_argument("--figure",action="append",default=[])
            cmd.add_argument("--editor",action="append",required=True)
            cmd.add_argument("--workers",type=int,required=True)
            cmd.add_argument("--prior")
            cmd.add_argument("--thesis",choices=(*position.LENSES,"pending"))
            cmd.add_argument("--authority",choices=("author","autonomous"))
            cmd.add_argument("--approval")
            cmd.add_argument("--experiment",action="append",default=[])
            cmd.add_argument("--tests-claim",action="append",default=[])
        cmd.set_defaults(func=run)
