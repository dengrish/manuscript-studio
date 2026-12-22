"""Replayable, single-flight decisions for optional autonomous research.

The host executes actual work. The queue contains no executable instructions.
Each admission uses the time, evidence and balance available at that decision.
"""
from __future__ import annotations

from collections import Counter
import re

from ms_adjudication import exact, fields, refs, require, text
from ms_position import OUTCOMES
from ms_research_policy import UNITS, add, cost, rank
from ms_review import digest

RATINGS = ("impact", "information", "feasibility")
DESIGN = ("question", "protocol", "comparator", "endpoint", "falsifier", "stop", "verification")
SCOPE = ("approval", "coordinator", "objective", "scope", "exclusions", "stopping_rule")
OBSERVATIONS = {"integer": (int,), "number": (int, float), "percent": (int, float), "boolean": (bool,), "text": (str,)}
FOLLOWUP = re.compile(r"RX-[0-9]{2,6}")


def identity(value):
    require(text(value) and value == value.strip() and "\n" not in value and "\r" not in value,
            "Supply one actual host identity.")
    return value.casefold()


def charter(raw, allowed, claims, cards):
    exact(raw, (*SCOPE, "inputs", "claims", "roots", "limit", "max_experiments", "services"), "Research charter")
    fields(raw, SCOPE, "Research charter")
    identity(raw["coordinator"])
    refs(raw["inputs"], allowed, "Approved source IDs")
    refs(raw["claims"], claims, "Claim scope", optional=True)
    roots = raw["roots"]
    require(isinstance(roots, list) and roots and
            all(text(k) and (k in cards or FOLLOWUP.fullmatch(k)) and k not in claims for k in roots)
            and len(set(roots)) == len(roots), "Use distinct authorised review cards or new RX-01 style IDs.")
    require(type(raw["max_experiments"]) is int and raw["max_experiments"] > 0,
            "Set a positive experiment count limit.")
    limit = cost(raw["limit"], estimate=True)
    require(isinstance(raw["services"], str), "Use an empty string to exclude external services.")
    if limit["api_calls"] or limit["cost_cents"]:
        require(text(raw["services"]), "Name the authorised services, data and spending scope.")
    return dict(raw, limit=limit)


def proposal(item, scope, done, seen):
    exact(item, ("id", "parent", "purpose", "targets", "inputs", "observations", "run", "verify", *DESIGN, *RATINGS),
          "Research idea")
    fields(item, ("id", *DESIGN), "Research idea")
    schema = item["observations"]
    require(isinstance(schema, dict) and schema and all(
        text(k) and k.strip() == k and text(v) and v in OBSERVATIONS for k, v in schema.items()),
        "Predeclare the required observations and their types (integer, number, percent, boolean or text).")
    key, parent = item["id"], item["parent"]
    require(key not in seen, "Never reuse an experiment ID.")
    refs(item["inputs"], scope["inputs"], key + " approved inputs")
    refs(item["targets"], scope["claims"], key + " approved targets", optional=not scope["claims"])
    if parent is None:
        require(not done and key in scope["roots"], "Declare every approved starting question before running.")
    else:
        require(text(parent) and parent in done and FOLLOWUP.fullmatch(key) and key not in scope["roots"],
                "Follow-ups need a completed parent and a fresh RX-01 style ID.")
        require(set(item["targets"]) <= set(done[parent]["targets"]),
                "A follow-up cannot expand its parent's claim scope.")
        require(done[parent]["verified"] or item["purpose"] in ("replication","falsification"),
                "Only a diagnostic replication or falsification may follow unresolved evidence.")
    for stage in ("run","verify"):
        estimate = cost(item[stage], estimate=True)
        require(estimate["wall_seconds"] <= 86400, "Defer major work exceeding one day per stage.")
    rank([item], scope["limit"])


class Session:
    def __init__(self, plan):
        self.scope = plan["charter"]
        self.limit = self.scope["limit"]
        self.last = plan["started"]
        self.deadline = self.last + self.limit["wall_seconds"]
        self.used = cost({})
        self.queue = {}
        self.done = {}
        self.active = None
        self.primary = None
        self.blind = None
        self.actors = {self.scope["coordinator"]}
        self.excluded = {identity(k) for k in plan["excluded"]} | {identity(self.scope["coordinator"])}
        self.history = []
        self.after = "start"
        self.overrun = []

    def remaining(self, now):
        left = {k: max(0, self.limit[k] - self.used[k]) for k in UNITS}
        left["wall_seconds"] = max(0, min(left["wall_seconds"], self.deadline - now))
        return left

    def status(self, now):
        require(type(now) is int and now >= self.last, "Clock went backwards. Restore the clock before resuming.")
        left = self.remaining(now)
        pending = self.active or self.primary
        held = (self.active["reserved"] if self.active else
                cost(self.queue[self.primary["id"]]["verify"]) if self.primary else cost({}))
        if self.active:
            held = dict(held, wall_seconds=max(0, held["wall_seconds"] - (now-self.active["started"])))
        free = {k:max(0, left[k]-held[k]) for k in UNITS}
        ranked = rank([item for key,item in self.queue.items() if not pending or key != pending["id"]], free)
        choice = None
        if self.active:
            can_compare = (self.active["stage"] == "verify" and self.blind is None
                           and now < self.active["expires"])
            action = "compare" if can_compare else "record"
        elif self.overrun or not left["wall_seconds"] or not any(
                left[k] for k in ("cpu_seconds","gpu_seconds","api_calls")):
            action = "finish"
        elif self.primary:
            proposal = self.queue[self.primary["id"]]
            needed = cost(proposal["verify"])
            if all(needed[k] <= left[k] for k in UNITS):
                action, choice = "verify", proposal["id"]
            else:
                action = "finish"
        elif len(self.done) >= self.scope["max_experiments"]:
            action = "finish"
        elif self.after:
            action = "update"
        elif ranked and not ranked[0]["blocked"]:
            action, choice = "run", ranked[0]["id"]
        else:
            action = "finish"
        return dict(next=action, choice=choice, after=self.after, active=self.active, used=self.used,
                    remaining=left, reserved=held, available=free, deadline=self.deadline, ranked=ranked, overrun=self.overrun,
                    awaiting_verification=self.primary["id"] if self.primary else None,
                    experiments=self.done)

    def update(self, batch, now):
        require(self.status(now)["next"]=="update", "Update only at the start or after a completed attempt.")
        exact(batch, ("after","reason","ideas","rerank"), "Research update")
        fields(batch, ("reason",), "Explain the new information and the next decision")
        require(batch["after"] == self.after, "Stale update. Reassess after the latest outcome.")
        require(isinstance(batch["ideas"],list), "Supply a list of new ideas.")
        exact(batch["rerank"],self.queue,"Reconsider each remaining proposal")
        for key, update in batch["rerank"].items():
            exact(update, (*RATINGS,"reason"), key + " new ratings")
            fields(update, ("reason",), key)
            self.queue[key].update({k:update[k] for k in RATINGS})
        for item in batch["ideas"]:
            proposal(item, self.scope, self.done, self.queue.keys() | self.done.keys())
            self.queue[item["id"]] = dict(item)
        if not self.done:
            require(set(self.queue) == set(self.scope["roots"]),
                    "Freeze every starting question in the initial update.")
        rank(list(self.queue.values()), self.limit)
        self.history.append(dict(after=self.after, reason=batch["reason"], rerank=batch["rerank"]))
        self.after = None

    def dispatch(self, actor, now, previous):
        status = self.status(now)
        stage, key = status["next"], status["choice"]
        require(stage in ("run", "verify"), "No launch permitted. Follow research-status.")
        who = identity(actor)
        require(who not in self.excluded and who not in {identity(k) for k in self.actors},
                "Use a fresh operator independent of earlier workers, specialists and the coordinator.")
        idea = self.queue[key]
        limit = cost(idea[stage])
        reserved = limit if stage=="verify" else add(limit,idea["verify"])
        ticket = digest([previous,actor,key,stage,now,idea])
        self.actors.add(actor)
        if stage == "run":
            self.history[-1].update(selected=key, priority=status["ranked"])
        self.active = dict(ticket=ticket,id=key,stage=stage,operator=actor,started=now,
                           expires=now+limit["wall_seconds"],limit=limit,reserved=reserved)

    def compare(self, proof, now):
        """Freeze a blind reconstruction before releasing the primary evidence."""
        task = self.active
        require(task and task["stage"] == "verify" and self.primary and not self.blind,
                "Only a pending independent check can enter comparison.")
        require(task["ticket"] == proof["ticket"] and task["operator"] == proof["operator"],
                "Wrong verification ticket or operator.")
        require(now < task["expires"] and now < self.deadline,
                "Verification expired. Record a failed check or cancel the ticket.")
        self.blind = proof

    def complete(self, key, outcome, finding, verified, reason):
        task = self.queue.pop(key)
        self.done[key] = dict(targets=task["targets"], parent=task["parent"], question=task["question"],
                              outcome=outcome, finding=finding, verified=verified, reason=reason,
                              evidence=list(self.history[-1].get("receipts", [])))
        self.after = key
        self.active = self.primary = self.blind = None

    def record(self, receipt, now):
        task = self.active
        require(task and isinstance(receipt,dict) and task["ticket"] == receipt.get("ticket")
                and task["operator"] == receipt.get("operator"), "Missing or stale reservation or wrong operator.")
        fields(receipt, ("method","finding","limitations","checks","outcome"), task["id"])
        require(receipt["finding"].strip() == receipt["finding"] and len(receipt["finding"].splitlines()) == 1
                and "<!--" not in receipt["finding"], "Record one plain finding without log markers.")
        outcome = receipt["outcome"]
        require(outcome in (*OUTCOMES[:-1],"FAILED"), "Expected a measured outcome or FAILED.")
        require(not self.blind or outcome != "FAILED",
                "The calculation was sealed. Report its actual outcome and hold a failed audit, or cancel.")
        if task["stage"] == "verify" and outcome != "FAILED":
            require(self.blind and all(receipt.get(k) == v for k,v in self.blind.items()),
                    "Freeze the independent result using research-compare before the verification receipt.")
        exact(receipt["used"], UNITS, "Report all metered resources including zeros")
        actual = cost(receipt["used"])
        actual["wall_seconds"] = max(actual["wall_seconds"], now-task["started"])
        require(outcome == "FAILED" or any(actual[k] for k in ("cpu_seconds","gpu_seconds","api_calls")),
                "Report measured compute usage, rounded up.")
        self.history[-1].setdefault("receipts", []).append(dict(
            stage=task["stage"], outcome=outcome, finding=receipt["finding"],
            limitations=receipt["limitations"], charges=actual, script=receipt.get("script")))
        self.used = add(self.used, actual)
        self.overrun = [k for k in UNITS if actual[k] > task["limit"][k] or self.used[k] > self.limit[k]]
        if now > self.deadline and "wall_seconds" not in self.overrun:
            self.overrun.append("wall_seconds")
        key = task["id"]
        if self.overrun or outcome == "FAILED":
            self.incomplete(key, "Resource overrun" if self.overrun else "Failed attempt")
        elif task["stage"]=="run":
            self.primary = dict(receipt, id=key)
            self.active = None
        else:
            first = self.primary
            distinct = receipt["script_sha256"] != first["script_sha256"] and receipt["distinct"] is True
            agree = (first["outcome"] == outcome and receipt["observed"] == first["observed"]
                     and receipt["finding"] == first["finding"])
            from ms_manuscript import _extract_numeric_tokens
            unbound = _extract_numeric_tokens(first["finding"]) - Counter(first["numeric"])
            verified = distinct and agree and not unbound and receipt["audit"]=="pass"
            reason = ("Same implementation" if not distinct else "Disagreement" if not agree
                      else "Finding contains unmeasured numbers" if unbound
                      else "Verifier withheld" if not verified else "Independent match")
            self.complete(key, first["outcome"], first["finding"], verified, reason)

    def incomplete(self, key, reason):
        # An interrupted analysis is not an unrun optional test. Reopen Gate 2.
        finding = "Incomplete analysis. No usable evidence."
        if self.blind:
            conflict = any(self.primary[k] != self.blind[k] for k in ("outcome","observed"))
            finding += (" Independent observations or outcome disagree." if conflict else
                        " Independent calculation recorded without completed verification.")
        self.complete(key, "UNEXPECTED", finding, False, reason)

    def finish(self, now, reason, cancel):
        require(text(reason), "Give a scientific, user or budget stopping reason.")
        self.status(now)
        if self.active:
            require(cancel == self.active["ticket"], "Stop the job and give --cancel-ticket before closing.")
            task = self.active
            held = dict(task["limit"])
            if now > task["expires"]:
                held["wall_seconds"] = now - task["started"]
                self.overrun = ["wall_seconds"]
            self.used = add(self.used, held)
            if self.blind:
                self.history[-1].setdefault("receipts", []).append(dict(
                    stage="verify", outcome=self.blind["outcome"], script=self.blind["script"],
                    finding="Blind calculation sealed before interruption.", charges=held,
                    limitations="No final audit. Full stage reservation charged."))
            self.incomplete(task["id"], "Interrupted. Actual use unknown, full reservation charged.")
        else:
            require(cancel is None, "There is no active reservation.")
            if self.primary:
                self.incomplete(self.primary["id"], "Independent check unavailable")
        return dict(finished=now,reason=reason,used=self.used,remaining=self.remaining(now),
                    unmetered=cancel is not None,
                    overrun=self.overrun,excluded=sorted(self.actors),experiments=self.done,
                    decisions=[{k:v for k,v in row.items() if k != "receipts"} for row in self.history],
                    deferred=[dict(item, question=self.queue[item["id"]]["question"])
                              for item in rank(list(self.queue.values()),self.remaining(now))])

    def apply(self, event):
        now, body, op = event["at"],event["body"],event["op"]
        require(type(now) is int and now>=self.last, "Invalid clock sequence.")
        if op=="update":
            self.update(body,now)
        elif op=="next":
            self.dispatch(body,now,event["previous"])
        elif op=="compare":
            self.compare(body,now)
        elif op=="record":
            self.record(body,now)
        else:
            raise ValueError("Invalid research event.")
        self.last=now
