"""Opt-in research between review and revision. The host runs and meters jobs.

This module never executes user content. It admits one stage, records actual use
and replays a sealed audit trail, including failed attempts and disagreements.
"""
from __future__ import annotations

from collections import Counter
import io
import json
import tokenize
from pathlib import Path
import re
import secrets
import sys
import time

from ms_adjudication import exact, require, safe, text
from ms_core import sha256_file, write_text_atomic
from ms_lifecycle import planning_lock, require_available, review_routes
from ms_reports import card_status, enforce_manuscript_write_lock, parse_report
from ms_research_loop import OBSERVATIONS, OUTCOMES, Session, charter
from ms_review import REPORTS, close, digest, load_plan, location, put, read


def clock():
    return int(time.time())


def exists(path):
    return path.exists() or path.is_symlink()


def private(path, directory=False):
    require(not path.is_symlink() and path.resolve() == path and
            (path.is_dir() if directory else path.is_file() and path.stat().st_nlink == 1),
            f"Missing, linked or unexpected research path: {path}")
    return path


def checkpoint(root, name):
    from ms_regression import load
    private(root / name)
    return load(root, name)


def baseline(run):
    deep = private(run/"deep", True)
    return {name:sha256_file(private(deep/name)) for name in ("plan.json","final.json")}


def authorise(run, raw_path, *, starting=False, session=None):
    """Apply locks to the original and resolved route. Only launch against a live review."""
    require(not any(exists(run/name) for name in ("regression","EXPERIMENT_LOG.md","history"))
            and not exists(run/"deep"/"receipts.json"), "Research must precede revision and archive.")
    plan = load_plan(run/"deep", live=starting)
    require(not plan.get("review_only") and plan.get("dispatch_version")==4,
            "Research requires a current review without --review-only.")
    targets, original = review_routes(plan, run, live=starting)
    contexts = [run, original]
    if session is not None:
        route = Path(session["reports_route"])
        require(route.is_absolute() and route.resolve(strict=True) == run, "Research permission route changed.")
        contexts.append(route)
    allowed, errors = enforce_manuscript_write_lock(target_paths=targets, reports_dir=raw_path,
                                                     extra_reports_dirs=contexts)
    require(allowed, " ".join(errors))
    if starting:
        summary = close(run/"deep", plan, True)
        require(not summary.get("archived"), "Use a live review.")
        require_available(run/"research", targets)
    return plan


def reviewed(run, review, roots):
    from ms_regression import approval_reports
    # Recheck mutable author decisions and transitive prerequisites on every launch.
    _, staff = approval_reports(run/"regression", {"position":{"experiments":roots}, "release_scope":True, "files":review["sources"]})
    cards = {}
    for skill in review["skills"]:
        for card in parse_report(run/REPORTS[skill])["cards"]:
            cards[card["id"]] = card_status(card["fields"])
    return cards, staff


def start(run, review, raw, route):
    from ms_regression import saved, unpublished
    root = run/"research"
    require(not exists(root) and not exists(run/"research-started.json"),
            "A research budget already exists. Use research-status.")
    cards, staff = reviewed(run, review, [])
    deep = run/"deep"
    claims = read(deep/"claims.json")["claims"]
    sources = {f["id"]:f for f in review["sources"] if f["role"]!="external"}
    scope = charter(raw, sources, claims, {k for k,v in cards.items() if v!="rejected"})
    excluded = {"coordinator", *staff}
    for task in review["jobs"]:
        excluded.update((task["id"], read(deep/"inbox"/(task["id"]+".json"))["agent"]))
    plan = dict(schema=1, run=run.name, nonce=secrets.token_hex(16), started=clock(),
                reports_route=str(Path(route).absolute()), review=baseline(run),
                excluded=sorted(excluded), charter=scope,
                inputs={k:sources[k] for k in scope["inputs"]})
    with unpublished(root) as stage:
        stage.chmod(0o700)
        (stage/"work").mkdir(mode=0o700)
        saved(stage,"plan.json",plan)
        (stage/"journal").mkdir()
    # A missing research directory must not silently turn into a no-research comparison.
    put(run/"research-started.json", head(plan, 0, digest(plan)))
    return Session(plan).status(plan["started"])


def head(plan, length, previous, closed=False):
    return dict(plan=digest(plan), events=length, latest=previous, closed=closed)


def anchor(run, plan, length, previous, closed=False):
    # Commit the new tail outside the journal before returning a ticket.
    path = private(run/"research-started.json")
    write_text_atomic(path, json.dumps(head(plan, length, previous, closed))+"\n")


def work(root, task):
    key, stage = task["id"],task["stage"]
    require(re.fullmatch(r"[A-Z][A-Z0-9_-]*",key) and stage in ("run","verify"), "Invalid job path.")
    parent = private(root/"work", True)/key
    if exists(parent):
        private(parent, True)
    folder = parent/stage
    return private(folder, True) if exists(folder) else folder


def implementation(code):
    """Catch cosmetic copies without executing, importing or compiling worker code."""
    source = code.read_text(encoding="utf-8-sig")
    lines = source.split("\n")
    if code.suffix.lower() == ".py":
        # Token IDs and f-string token boundaries vary by Python version.
        # Use the lexer only to locate comments. Hash normalised source text.
        try:
            for token in tokenize.generate_tokens(io.StringIO(source).readline):
                if token.type == tokenize.COMMENT:
                    row, col = token.start
                    lines[row-1] = lines[row-1][:col]
        except (tokenize.TokenError, SyntaxError) as exc:
            raise ValueError("Unreadable Python implementation.") from exc
    else:
        lines = [line for line in lines if not line.lstrip().startswith(("# ", "//", "-- "))]
    compact = "".join("".join(line.split()) for line in lines)
    require(compact, "Empty implementation. Supply the actual script or proof.")
    return digest(compact)


def artifacts(root, state, raw, *, sealed=None):
    task = state.active
    require(task and raw.get("ticket") == task["ticket"] and raw.get("operator") == task["operator"],
            "Missing or stale reservation or wrong operator.")
    script = raw["script"]
    require(text(script) and re.fullmatch(r"[A-Za-z0-9_-]+\.[A-Za-z0-9]+",script) and
            script.casefold()!="result.json", "Use a local script or proof filename.")
    folder = private(work(root,task), True)
    code = private(folder/script)
    original_code = sha256_file(code)
    # The cosmetic check is a judgement at admission. Compare both programs
    # under one lexer. Even valid Python can tokenize differently on another
    # interpreter. Replay always rehashes the original bytes and checks the
    # sealed judgement in the append-only journal, without reinterpreting code.
    distinct = None
    if sealed is not None:
        require(original_code == sealed["script_sha256"], "Changed research code or results.")
        distinct = sealed["distinct"]
        require(type(distinct) is bool if task["stage"]=="verify" else distinct is None,
                "Invalid implementation check.")
    else:
        fingerprint = implementation(code)
        if task["stage"]=="verify":
            first = state.primary
            primary = private(work(root, dict(id=first["id"], stage="run")) / first["script"])
            distinct = implementation(primary) != fingerprint
            require(sha256_file(primary)==first["script_sha256"], "Primary implementation changed.")
    output = private(folder/"result.json")
    original = sha256_file(output)
    result = read(output)
    exact(result, ("outcome","observations"), "Independent result")
    require(result["outcome"] in OUTCOMES[:-1] and original == sha256_file(output)
            and original_code == sha256_file(code), "Invalid outcome or changing evidence.")
    schema = state.queue[task["id"]]["observations"]
    values = result["observations"]
    exact(values, schema, "Predeclared observation keys")
    # Only numbers in declared numeric fields can substantiate a measured value.
    # Record the reporting scale too. Text and booleans never supply a number.
    from ms_manuscript import _extract_numeric_tokens
    numeric = Counter()
    for key, kind in schema.items():
        require(type(values[key]) in OBSERVATIONS[kind] and (kind != "text" or text(values[key])),
                f"Expected a {kind} observation for {key}.")
        if kind in ("integer", "number", "percent"):
            numeric.update(_extract_numeric_tokens(str(values[key]) + ("%" if kind=="percent" else "")))
    return dict(ticket=task["ticket"], operator=task["operator"], script=script,
                script_sha256=original_code, distinct=distinct,
                outcome=result["outcome"], result_sha256=original, observed=digest(values), numeric=dict(numeric))


def evidence(root, state, raw, *, sealed=None):
    task = state.active
    require(task is not None and isinstance(raw,dict), "There is no active job or invalid receipt.")
    keys = ("ticket","operator","used","outcome","method","finding","limitations","checks")
    if task["stage"]=="verify":
        keys += ("audit","independent")
        require(raw.get("independent") is True and raw.get("audit") in ("pass","hold"),
                "Require a fresh verifier, independent implementation and pass or hold.")
    if raw.get("outcome")=="FAILED":
        exact(raw, keys, "Failed attempt")
        return raw
    exact(raw, (*keys,"script"), "Research receipt")
    proof = artifacts(root,state,raw,sealed=state.blind or sealed)
    require(proof["outcome"]==raw["outcome"], "Inconsistent result and receipt.")
    return dict(raw, **proof)


def replay(run):
    root = private(run/"research", True)
    plan = checkpoint(root,"plan.json")
    require(plan["schema"]==1 and plan["run"]==run.name and plan["review"]==baseline(run),
            "Research does not match the authorised review and budget.")
    journal = private(root/"journal", True)
    entries = sorted(journal.iterdir())
    pin = run/"research-started.json"
    # If interrupted between plan publication and pinning, only a pristine plan
    # can recover. No launch or closure is permitted before binding the pin.
    closed = exists(root/"final.json")
    if exists(pin) or entries or closed or any(private(root/"work", True).iterdir()):
        cursor = read(private(pin))
        require(cursor.get("plan") == digest(plan) and type(cursor.get("events")) is int
                and 0 <= cursor["events"] <= len(entries) <= cursor["events"] + 1
                and (cursor.get("closed") is False or
                     cursor.get("closed") is True and closed and cursor["events"] == len(entries)),
                "Research head changed or journal truncated. Restore the intact checkpoint.")
    else:
        cursor = head(plan, 0, digest(plan))
    state = Session(plan)
    previous = digest(plan)
    # A crash can leave a single complete but unacknowledged append. Replay
    # that entry too. Never discard work or issue a replacement reservation.
    if not cursor["events"]:
        require(cursor["latest"] == previous, "Wrong research head.")
    for index, path in enumerate(entries, 1):
        require(path.name == f"{index:08}.json", "Incomplete or unexpected research journal.")
        event = checkpoint(journal,path.name)
        require(event["previous"]==previous, "Out-of-order research event.")
        if event["op"]=="compare":
            proof = event["body"]
            require(artifacts(root,state,proof,sealed=proof)==proof, "Changed blind verification after comparison.")
        if event["op"]=="record":
            row = event["body"]
            raw = {k:v for k,v in row.items() if k not in ("script_sha256","result_sha256","observed","distinct","numeric")}
            require(evidence(root,state,raw,sealed=row)==row, "Changed research code or results.")
        state.apply(event)
        previous = digest(event)
        if index == cursor["events"]:
            require(cursor["latest"] == previous, "Research journal differs from committed head.")
    return plan, len(entries), state, previous


def brief(plan, finished):
    scope = plan["charter"]
    lines = ["# Research decisions", "", safe(scope["objective"]), "",
             "Exploratory evidence for the author. Gate 2 still requires a separate audit.",
             "", "## Stop decision", "", safe(finished["reason"]), "",
             f"Elapsed wall time {finished['finished'] - plan['started']} seconds, including interruptions.",
             "The wall balance also accounts for time outside reserved jobs.",
             "", "| Resource | Charged | Limit | Remaining |", "|---|---:|---:|---:|"]
    for unit,limit in scope["limit"].items():
        lines.append(f"| {unit} | {finished['used'][unit]} | {limit} | {finished['remaining'][unit]} |")
    if finished["overrun"]:
        lines += ["", "**Overrun** in " + ", ".join(finished["overrun"]) + ". Withhold the affected result."]
    lines += ["", "## Research decisions in order", ""]
    for decision in finished["decisions"]:
        key = decision.get("selected")
        entry = key + " · priority " + str(decision["priority"][0]["score"]) if key else "No launch"
        lines += ["- " + entry + " · " + safe(decision["reason"])]
    lines += ["", "## Attempted experiments", ""]
    for key, row in finished["experiments"].items():
        state = "Independent match" if row["verified"] else "Withheld"
        lines += [f"### {key} · {state} · {row['outcome']}", "", safe(row["question"]), "",
                  safe(row["finding"]), "", row["reason"]+".",
                  "Targets " + (", ".join(map(safe,row["targets"])) or "independent") + ".",
                  "Follow-up to " + row["parent"] + "." if row["parent"] else "Initial question.", ""]
        for item in row["evidence"]:
            stage = item["stage"]
            lines += [f"- {stage} · {item['outcome']} · " + safe(item["finding"]) +
                      " Limitations — " + safe(item["limitations"])]
            if item["script"]:
                where = f"work/{key}/{stage}"
                lines[-1] += f" [Source]({where}/{item['script']}) · [Observations]({where}/result.json)"
        lines.append("")
    lines += ["## Deferred proposals", ""]
    reasons = {k:v["reason"] for decision in finished["decisions"] for k,v in decision["rerank"].items()}
    for row in finished["deferred"]:
        lines.append("- "+row["id"]+" · "+safe(row["question"])+" · "+(", ".join(row["blocked"]) or "stopped before launch"))
        if row["id"] in reasons:
            lines[-1] += " · " + safe(reasons[row["id"]])
    lines += ["", "See [the full decision trail](journal/) for protocols, rejected alternatives, "
              "resource receipts, independent checks and limitations.", ""]
    return "\n".join(lines)


def handoff(run):
    """Local offline replay, safe inside archive verification after manuscript changes."""
    root = run/"research"
    if not exists(root) and not exists(run/"research-started.json"):
        return None
    require(not root.is_symlink() and (root/"final.json").is_file(),
            "Missing or pending research. Check research-status before synthesis or archival.")
    plan, _, state, previous = replay(run)
    record = checkpoint(root,"final.json")
    final = record["summary"]
    expected = state.finish(final["finished"], final["reason"], record["cancel"])
    require(final==expected and record["previous"]==previous, "Research decisions changed.")
    path = private(root/"SUMMARY.md")
    require(sha256_file(path)==record["summary_sha256"] and
            path.read_text(encoding="utf-8")==brief(plan,final), "Research summary changed.")
    return dict(seal=digest(record), **final)


def finish(root, plan, state, length, previous, args):
    from ms_regression import saved
    final = state.finish(clock(),args.reason,args.cancel_ticket)
    path = root/"SUMMARY.md"
    if exists(path):
        private(path)
    write_text_atomic(path,brief(plan,final))
    saved(root,"final.json",dict(summary=final,summary_sha256=sha256_file(path),
                                 cancel=args.cancel_ticket,previous=previous))
    anchor(root.parent, plan, length, previous, True)
    return dict(next="closed", **handoff(root.parent))


def job_packet(root, plan, state):
    task = state.active
    idea = state.queue[task["id"]]
    # Verifiers receive the original question and inputs, never the first answer.
    limits = {k:plan["charter"][k] for k in ("scope","exclusions","services","stopping_rule")}
    return dict(task, protocol=idea, restrictions=limits, workdir=str(work(root,task)),
                sources=[plan["inputs"][k] for k in idea["inputs"]])


def comparison(root, state):
    row = state.primary
    folder = work(root, dict(id=row["id"], stage="run"))
    return dict(finding=row["finding"], outcome=row["outcome"], method=row["method"],
                limitations=row["limitations"], checks=row["checks"],
                script=str(folder/row["script"]), result=str(folder/"result.json"))


def execute(run, args, action):
    root = run/"research"
    if action=="start":
        require(args.autonomous_research, "Research needs explicit opt-in and an approved charter.")
        return start(run, authorise(run,args.reports_dir,starting=True),
                     read(Path(args.charter)), args.reports_dir)
    if exists(root/"final.json"):
        require(action=="status", "Closed research cannot be reopened.")
        return dict(next="closed", **handoff(run))
    plan, length, state, previous = replay(run)
    if action=="status":
        try:
            review = authorise(run,args.reports_dir,session=plan,starting=True)
            reviewed(run, review, plan["charter"]["roots"])
        except (ValueError,TypeError,KeyError,AttributeError,RuntimeError,IndexError,OSError) as exc:
            return dict(state.status(clock()), next="stop", choice=None, blocked=str(exc))
        now = clock()
        report = state.status(now)
        if state.active:
            if now < state.active["expires"]:
                report["resume"] = job_packet(root,plan,state)
                if state.blind:
                    report["comparison"] = comparison(root,state)
            else:
                # At the exact cap accept a completed receipt. No new work or unblinding.
                report["receipt_only"] = True
                report["expired"] = now > state.active["expires"]
                if state.active["stage"] == "verify" and not state.blind:
                    report["failure_required"] = True
        return report
    review = authorise(run,args.reports_dir,session=plan,starting=action!="finish")
    pin = run/"research-started.json"
    if not exists(pin):
        put(pin, head(plan, length, previous))
    elif read(private(pin)) != head(plan, length, previous):
        anchor(run, plan, length, previous)
    if action=="finish":
        return finish(root,plan,state,length,previous,args)
    reviewed(run, review, plan["charter"]["roots"])
    if action=="record":
        body = evidence(root,state,read(Path(args.receipt)))
    elif action=="compare":
        require(state.active and state.active["stage"]=="verify" and not state.blind,
                "No pending blind verification. Check research-status.")
        body = artifacts(root,state,vars(args))
    elif action=="update":
        body = read(Path(args.batch))
    else:
        body = args.operator
    event = dict(at=clock(),op=action,body=body,previous=previous)
    state.apply(event)
    if action=="next":
        packet = job_packet(root,plan,state)
        require(not exists(Path(packet["workdir"])), "Reserved output path is not fresh.")
    from ms_regression import saved
    saved(root/"journal", f"{length+1:08}.json", event)
    anchor(run, plan, length+1, digest(event))
    if action=="next":
        return packet
    if action=="compare":
        return dict(next="record", comparison=comparison(root,state))
    return state.status(event["at"])


def run(args):
    from contextlib import nullcontext
    try:
        folder = location(args.reports_dir).parent.resolve()
        action = args.command.split("-")[1]
        with nullcontext() if action=="status" else planning_lock(folder.parent):
            result = execute(folder,args,action)
        print(json.dumps(result,ensure_ascii=True,indent=2))
        return 0
    except (ValueError,TypeError,KeyError,AttributeError,RuntimeError,IndexError,OSError) as exc:
        print(f"ERROR: {exc}",file=sys.stderr)
        return 1


def register(parser):
    for action,help_text in (
            ("start","Freeze explicit authority and time and compute caps after review."),
            ("status","Replay research and show remaining resources and the next step."),
            ("update","Register questions and re-evaluate outstanding ideas."),
            ("next","Reserve the highest-ranked feasible run or its independent verification."),
            ("compare","Seal the verifier's independent calculation before releasing the primary finding."),
            ("record","Account for one reserved job and check its evidence."),
            ("finish","Close the budget and publish the research brief.")):
        p = parser.add_parser("research-"+action,help=help_text,allow_abbrev=False)
        p.add_argument("--reports-dir",required=True)
        if action=="start":
            p.add_argument("--autonomous-research",action="store_true",required=True)
            p.add_argument("--charter",required=True)
        if action=="update":
            p.add_argument("--batch",required=True)
        if action=="next":
            p.add_argument("--operator",required=True)
        if action=="compare":
            p.add_argument("--operator",required=True)
            p.add_argument("--ticket",required=True)
            p.add_argument("--script",required=True)
        if action=="record":
            p.add_argument("--receipt",required=True)
        if action=="finish":
            p.add_argument("--reason",required=True)
            p.add_argument("--cancel-ticket",help="Only after confirming a reserved job has stopped.")
        p.set_defaults(func=run)
