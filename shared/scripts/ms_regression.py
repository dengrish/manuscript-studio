"""Post-synthesis comparison. The host supplies independent readers and makes approved edits."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
import secrets
import sys

from ms_adjudication import exact, fields, refs, require, safe, text
from ms_clarity import sections
from ms_core import load_snapshot_manifest, sha256_file
from ms_reports import enforce_manuscript_write_lock
from ms_review import close, digest, load_plan, location, publish_once, put, read

AXES = ("correctness", "novelty", "impact", "story", "comprehension", "accessibility",
        "writing", "density", "placement", "figures", "utility", "memorability")
ROLES = ("whole", "sections", "strengths")
CHECKS = ("science", "integrity", "readability", "figures", "scope")
FRESH = ("title", "abstract", "figure", "whole1", "whole2")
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
    if (deep/"plan.json").exists():
        review = load_plan(deep)
        close(deep,review,True)
        blocked.update(read(deep/"inbox"/(job["id"]+".json"))["agent"] for job in review["jobs"])
        frozen = {Path(f["path"]):f["role"] for f in review["sources"] if f["role"] in ("main","supplement")}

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
    plan = dict(run=root.parent.name, workers=args.workers, excluded=sorted(blocked), files=files,
                prior=str(prior) if prior else None, prior_hash=file_hash(prior) if prior else None,
                backup=str(backup), manifest=file_hash(backup/"manifest.json"), nonce=secrets.token_hex(16))
    baseline(plan)
    root.mkdir()
    saved(root,"plan.json",plan)
    return dict(workers=args.workers, state="baseline frozen", next="regression-open after synthesis",
                suggested_workers=suggested(review["workers"]) if frozen else None)


def index(files, key):
    """Hide earlier file names. Return line locators only, including additions and omissions."""
    prose = [dict(f,path=f[key]) for f in files if f["role"]!="figure" and f[key] and Path(f[key]).is_file()]
    units = sections(prose)
    scopes = [f"{k}-{v['end']}" for k,v in units.items()]
    scopes.extend(f["id"] for f in files if f["role"]=="figure" and f[key] and Path(f[key]).is_file())
    return scopes


def schedule(plan, scopes):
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
            units = scopes["current" if label==current else "previous"]
            if role=="sections":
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


def judge(decision, excluded, issues, cycle, compromised, retest):
    fields(decision, ("auditor","reason","prior","strengths","tradeoffs"), "Independent decision")
    require(decision["auditor"]==decision["auditor"].strip() and
            decision["auditor"] not in excluded,
            "Use an independent adjudicator, separate from editors and comparison readers.")
    require(decision.get("choice") in ("previous","revised","tie","uncertain"),
            "Which version would you submit?")
    exact(decision.get("checks"),CHECKS,"Check all release conditions")
    exact(decision.get("axes"),AXES,"Judge all dimensions")
    problems = []
    for key, check in decision["checks"].items():
        fields(check, ("evidence",),key)
        require(check.get("status") in ("pass","hold"), f"{key}: pass or hold.")
        if check["status"]!="pass":
            problems.append(key)
    readers = decision.get("fresh", {})
    require(isinstance(readers, dict) and readers.keys() <= set(FRESH),
            "Name only opening or whole-paper retest readers.")
    if retest and decision["checks"]["readability"]["status"]=="pass":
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
        if outcome=="uncertain" or (axis=="correctness" and outcome in ("worse","mixed")):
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


def report(rows, plan):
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


def open_round(root, plan, cycle, chain):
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
    scopes = dict(previous=index(files,"old"), current=index(files,"path"))
    jobs = schedule(plan,scopes)
    gate = digest([chain,cycle,current,jobs])
    folder = root/f"round-{cycle}"
    folder.mkdir()
    (folder/"inbox").mkdir()
    saved(folder,"draft.json",dict(files=current,jobs=jobs,gate=gate))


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


def execute(root, command):
    """Replay the immutable chain. Earlier rounds attest to the draft each panel saw."""
    require(root.is_dir() and not root.is_symlink(),"Start with regression-plan.")
    plan = load(root,"plan.json")
    require(plan["run"]==root.parent.name,"Wrong review.")
    baseline(plan)
    chain = digest(plan)
    rows, issues, previous = [], {}, {}
    excluded = set(plan["excluded"])
    last_files = {f["id"]: f["hash"] for f in plan["files"]}
    retest = False
    for cycle in range(MAX_REPAIRS+1):
        folder = root/f"round-{cycle}"
        if not folder.exists():
            if command=="open":
                open_round(root,plan,cycle,chain)
                command="status"
            else:
                require(command=="status","No open draft for this operation.")
                return dict(state="ready for comparison" if not cycle else "repair", cycle=cycle,
                            next="regression-open")
        require(folder.is_dir() and not folder.is_symlink(),"Linked round.")
        draft = load(folder,"draft.json")
        retest = retest or any(draft["files"][f["id"]]!=last_files[f["id"]]
                               for f in plan["files"] if f["role"]!="figure")
        last_files = draft["files"]
        expected = digest([chain,cycle,draft["files"],draft["jobs"]])
        require(draft["gate"]==expected,"Draft or earlier evidence changed.")
        finished = (folder/"verdict.json").exists()
        responses,pending = read_batch(folder,draft,plan["excluded"],previous)
        seal = folder/"readings.json"
        if not finished:
            require(files_at(plan["files"])==draft["files"],"Draft changed during review. Restore the reviewed files.")
            require(command!="open","This round is already open.")
        if not seal.exists():
            if command=="status":
                return dict(state="reading",cycle=cycle,gate=expected,pending=pending,
                            notice="Coordinator only. Use draft.json privately to map labels. Withhold histories and paths.")
            require(command=="lock" and not pending, f"Lock all readings first. Missing: {sorted(pending)}")
            require(not (folder/"decision.json").exists(),"Adjudication must follow the blind lock.")
            saved(folder,"readings.json",dict(gate=expected,receipts=digest(responses)))
        verdict = load(folder,"readings.json")
        require(not pending and verdict==dict(gate=expected,receipts=digest(responses)), "Locked readings changed.")
        previous = {tag:t["agent"] for tag,t in responses.items()}
        compromised = any(t["exposure"]=="compromised" for t in responses.values())
        issues.update({f"{cycle}:{k}":v for k,v in issue_ids(draft["jobs"],responses).items()})
        if not finished and command in ("lock","status"):
            return dict(state="locked",cycle=cycle,issues=issues,previous_strengths=plan["prior"],
                        fresh_required=list(FRESH) if retest else [],
                        next=f"Write round-{cycle}/decision.json and run regression-finish.")
        require(finished or command=="finish","Decision outstanding.")
        dec = read(folder/"decision.json")
        excluded.update(previous.values())
        state, problems = judge(dec, excluded, issues, cycle, compromised, retest)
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
        outputs = {"REGRESSION.md":report(rows,plan),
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
            return False
    result = execute(root,"check")
    require(result["state"]=="pass" or (result["state"]=="withheld" and label=="reviewed"),
            "Comparative sign-off withheld. Archive a closed adverse review only with --label reviewed.")
    return True


def run(args):
    try:
        root = location(args.reports_dir).parent/"regression"
        action = args.command.split("-")[1]
        result = create(root,args) if action=="plan" else execute(root,action)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0 if action!="check" or result["state"]=="pass" else 1
    except (ValueError, KeyError, TypeError, IndexError, RuntimeError, AttributeError, OSError) as exc:
        print(f"ERROR: {exc}",file=sys.stderr)
        return 1


def register(parser):
    for action in ("plan","open","status","lock","finish","check"):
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
        cmd.set_defaults(func=run)
