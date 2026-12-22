"""Plan and audit deep reviews. The hosting agent runtime dispatches actual workers."""
from __future__ import annotations

import collections
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

import ms_adjudication as audit
import ms_literature as lit
import ms_objections as objections
import ms_clarity
import ms_position as position
import ms_transfers
import ms_contribution as contribution
import ms_comprehension as story
from ms_core import read_text_utf8, sha256_file, scan_markdown
from ms_reports import (_default_global_config_path, _effective_config, parse_report,
                        SKILL_PREFIX_MAP, SKIP_NAMES, REC_ID_RE)

# Each question travels with its specialist. Presets limit reports, never scientific safeguards.
WAVES = (
    ("First impressions", 8, (
        ("open", "Reconstruct the discovery and the strongest contribution from a cold reading."),
        ("peer-review", "Explain the decision and the comparator without consulting the authors."),
        ("open", "Which conclusion might a non-specialist overread?"),
        ("peer-review", "What evidence would change the editorial decision?"))),
    ("Scientific audit", 14, (
        ("scrutinize", "Define the estimand and identify selection or confounding."),
        ("consistency", "Trace denominators, missing outcomes, controls and experimental units."),
        ("scrutinize", "Challenge uncertainty, multiplicity and sampling assumptions."),
        ("peer-review", "Build the strongest independent case for rejection."),
        ("peer-review", "Build the strongest independent case for acceptance."))),
    ("Independent reconstruction", 16, (
        ("scrutinize", "Recompute from the earliest authorised inputs without the claimed answer."),
        ("consistency", "Trace preprocessing, joins, exclusions and orientation to source records."),
        ("scrutinize", "Implement an independent reference calculation or exact small case."),
        ("consistency", "Reconcile every conversion, rounding choice and displayed value."),
        ("tool", "Reproduce a key result using the documented software interface."))),
    ("Adversarial testing", 12, (
        ("scrutinize", "Try to falsify the central guarantee at its boundary."),
        ("scrutinize", "Seek a counterexample under ties, missing inputs or degenerate cases."),
        ("consistency", "Trace a consequential exception across evidence, displays and prose."),
        ("tool", "Probe reproducibility from the user-facing package alone."))),
    ("Prior work and attribution", 10, (
        ("novelty", "Seek the closest equivalent claim and compare assumptions."),
        ("novelty", "Check the primary source behind each priority or benchmark assertion."),
        ("peer-review", "Find a plausible competing explanation or earlier method."),
        ("novelty", "Separate what is derived, applied, reproduced or conjectured."),
        ("ingest", "Isolate external suggestions and test each against the current evidence."))),
    ("Discovery and recovery", 10, (
        ("expand", "Which feasible test would change a decision or refute the claim?"),
        ("rescue", "Judge unused evidence on merit before learning why it was excluded."),
        ("open", "Find a simpler baseline that could erase the headline gain."),
        ("expand", "Rank analyses by decision value, cost and a credible stopping rule."))),
    ("Placement and presentation", 18, (
        ("prune", "Construct the shortest scientifically complete argument in connected prose."),
        ("structure", "Build the impact version around the most consequential supported discovery."),
        ("structure", "Build the clarity version from the reader's prerequisites and questions."),
        ("figures", "Audit panels, reading order, source data and accessibility."),
        ("structure", "Reconstruct the original argument without defending its current sequence."),
        ("prune", "Find decisive evidence buried in the supplement or archive."),
        ("prune", "Protect controls and challenge every proposed transfer or keep."),
        ("figures", "Independently decode rendered displays and try a simpler encoding."))),
    ("Independent adjudication", None, (
        ("", "Challenge evidence and proposed changes against the frozen sources."),
        ("", "Look for suppressed caveats, false alarms, duplication and missing dependencies."),
        ("", "Check the strongest alternative placement for every disputed item."),
        ("", "Resolve disagreements by independent evidence and preserve residual uncertainty."))),
)
REPORTS = dict(zip(SKILL_PREFIX_MAP, (
    "01_lit_novelty.md", "02_structure_cohesion.md", "03_prune_cut.md",
    "04_analysis_audit.md", "05_analysis_expand.md", "06_archive_rescue.md",
    "07_figure_studio.md", "08_consistency_audit.md", "09_peer_review.md",
    "10_tool_audit.md", "11_open_review.md", "12_external_reviews.md")))
TIERS = ("main", "supplement", "archive")
PRESETS = {
    "all": set(REPORTS) - {"ms-ingest", "ms-tool"},
    "science": {"ms-novelty", "ms-scrutinize", "ms-rescue", "ms-open", "ms-expand"},
    "writing": {"ms-consistency", "ms-peer-review", "ms-open", "ms-structure", "ms-figures"},
    "core": {"ms-novelty", "ms-scrutinize", "ms-consistency", "ms-peer-review", "ms-open", "ms-structure"},
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def nonempty(x):
    return isinstance(x, str) and bool(x.strip())


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def no_duplicates(pairs):
    out = {}
    for key, value in pairs:
        require(key not in out, f"Duplicate JSON key: {key}")
        out[key] = value
    return out


def read(path):
    require(path.is_file() and not path.is_symlink(), f"Missing or linked file: {path}")
    data = json.loads(read_text_utf8(path), object_pairs_hook=no_duplicates)
    # json.loads accepts nonfinite numbers and escaped unpaired surrogates.
    # Reject both before a coordinator record or worker response is sealed.
    try:
        json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except ValueError as exc:
        raise ValueError(f"{path.name}: expected finite JSON values and valid UTF-8 text.") from exc
    return data


def put(path, data):
    """Atomic one-time writes. Concurrent coordinators cannot replace checkpoints."""
    require(not path.is_symlink() and not path.exists(), f"Already exists: {path}")
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
        name = tmp.name
        try:
            tmp.write(text)
        except BaseException:
            tmp.close()
            os.unlink(name)
            raise
    try:
        os.link(name, path)
    finally:
        os.unlink(name)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def allocate(n, blocks=0, sections=0, evidence=0, skills=0, section_units=0, *, clarity_seats=None):
    """Estimate verification work before claims exist. Keep all eight waves inside N."""
    require(type(n) is int and n >= 1, "Choose a positive integer worker count.")
    if n < 8:
        return [1]*8
    # Reserve distinct thesis, abstract, architecture, shorter and section comparisons first.
    # Allow for ~one claim and one proposal per section, then balance actual checks in W8.
    checks = blocks + 3*sections + skills + evidence
    # Two abstracts, two architectures, a shorter paper and two thesis readings.
    # Reserve additional panel seats on top so their arrival never consumes the
    # last fresh section readers. These are planning units, not timing estimates.
    expansion = len(position.comparison_keys({"schema": 7, "workers": n}, n)) - 2
    clarity = max(1, (max(sections, section_units) + 7) // 8 if clarity_seats is None
                  else clarity_seats)
    reserve = max(7 + clarity, (checks+23)//24, (n+7)//8) + expansion
    cap = max(1, 2*n//5 + expansion)
    if clarity > 1:
        # A small team can otherwise concentrate every section on one fresh
        # reader. Retain all seven earlier waves and at least 40% of workers there.
        cap = max(cap, min(7 + clarity + expansion, 3*n//5))
    final = min(n-7, cap, reserve)
    extra = n - 7 - final
    weights = [row[1] for row in WAVES[:-1]]
    weights[2] += min(12, evidence)
    weights[6] += min(12, (blocks + sections)//50)
    total = sum(weights)
    counts = [1 + extra*w//total for w in weights]
    for i in sorted(range(7), key=lambda i: -(extra*weights[i] % total))[:n-final-sum(counts)]:
        counts[i] += 1
    return counts + [final]


def blocks(files):
    """Keep immutable manuscript ranges. References and production metadata have separate audits."""
    out = {}
    for src in files:
        kind = src["role"]
        if kind not in TIERS:
            continue
        lines = scan_markdown(read_text_utf8(Path(src["path"])))[0]
        active = {x.lineno for x in ms_clarity.relevant(lines)}
        start = None
        for n in range(1, len(lines)+2):
            if n in active and lines[n-1].clean_text.strip():
                if start is None:
                    start = n
            elif start is not None:
                text = "\n".join(x.text for x in lines[start-1:n-1])
                # Setext underlines belong to the preceding heading, just
                # like an ATX marker. A substantive display caption may be
                # the only text of a section, including in archived work.
                if any(not x.is_fence_delimiter
                       and (not x.heading_level or "|" in x.clean_text
                            or ms_clarity.caption(ms_clarity.section_label(x)))
                       and not (x.lineno > 1 and lines[x.lineno-2].heading_level and
                                re.fullmatch(r" {0,3}(=+|-+)[ \t]*", x.clean_text))
                       for x in lines[start-1:n-1]):
                    key = f"{src['id']}.{start}-{n-1}"
                    out[key] = {"tier":kind, "words":len(text.split()), "digest":digest(text)}
                start = None
    require(any(b["tier"] == "main" for b in out.values()), "Draft contains no reviewable blocks.")
    return out


def jobs(n, items, skills, counts=None):
    out = []
    for wave, count in enumerate(counts or allocate(n, len(items), skills=len(skills)), 1):
        name, _, questions = WAVES[wave-1]
        tasks = [dict(skill="ms-"+role if role else "", question=q)
                 for role, q in questions
                 if role not in ("ingest", "tool") or "ms-"+role in skills]
        keys = [key for key, item in items.items() if wave != 1 or item["tier"] == "main"]
        # Bundle all required questions on small teams. Put external material in a
        # separate assignment where possible and never send it to a priority search.
        bundles = [[] for _ in range(count)]
        internal = [task for task in tasks if task["skill"] != "ms-ingest"]
        external = [task for task in tasks if task["skill"] == "ms-ingest"]
        seats = max(1, count - int(bool(external)))
        for i in range(max(len(internal), seats)):
            bundles[i % seats].append(internal[i % len(internal)])
        if external:
            bundles[-1].extend(external)
        for i, bundle in enumerate(bundles):
            if n >= 8:
                seat = len(out) + 1
            elif wave == 8:
                seat = n
            elif n == 5 and wave in (4, 5):
                # Reuse an informed reader for adversarial tests. Reserve
                # the last unused non-final identity for the priority search.
                seat = 1 if wave == 4 else 4
            else:
                seat = ((wave-1) % (n-1)) + 1 if n > 1 else 0
            stride = seats if i < seats else count
            focus = keys[i::stride] or [keys[i % len(keys)]]
            if wave == 1:  # coherent excerpts, never an interleaved set of paragraphs
                start = i * len(keys) // count
                focus = keys[start:max(start+1,(i+1)*len(keys)//count)]
            out.append(dict(id=f"W{wave}-{i+1:04d}", wave=wave, name=name,
                            worker=seat, skills=list(dict.fromkeys(t["skill"] for t in bundle if t["skill"])),
                            tasks=bundle, lens=" ".join(t["question"] for t in bundle),
                            shard=[i+1,count], focus=focus, history_after_lock=wave >= 6))
    return out


def location(directory):
    require(nonempty(directory), "Empty reports path.")
    root = Path(directory).absolute()
    require(root.is_dir() and not root.is_symlink(), "Use a real init-run folder.")
    meta = read(root / "run_meta.json")
    require(isinstance(meta, dict) and meta.get("run_id") == root.name,
            "Expected an init-run folder matching run_meta.json.")
    _effective_config(_default_global_config_path(), root)
    deep = root / "deep"
    for folder in (deep, deep/"inbox", deep/"drafts"):
        require(not folder.is_symlink(), f"Refusing linked review directory: {folder}")
    return deep


def section_work(files, sections):
    """Charge the heading and eligible lines once. Keep the full context estimate separate."""
    main_words = 0
    counts = {}
    for src in files:
        if src["role"] not in ("main", "supplement"):
            continue
        text = read_text_utf8(Path(src["path"]))
        if src["role"] == "main":
            main_words += len(text.split())
        counts[src["id"]] = {x.lineno: len(x.clean_text.split()) for x in scan_markdown(text)[0]}
    load = {}
    for key, row in sections.items():
        lines = {row["start"], *row["content"]}
        words = sum(counts[row["source"]][n] for n in lines)
        display = bool(ms_clarity._DISPLAY.match(row["title"]))
        load[key] = dict(words=words, display=display,
                         units=max(1, (words + 499)//500) + int(display))
    return load, main_words


def brief_inputs(job, files, cards=None):
    """Build the coordinator's index after resolving the job's actual duties."""
    ingest = "ms-ingest" in job["skills"]
    verify = job.get("verify", ())
    external = {f["path"]: f["id"] for f in files if f["role"] == "external"}
    allowed = set(external.values()) if ingest else set()
    if job["wave"] == 8 and ingest:
        from ms_reports import _check_external_card
        # A report-wide check needs the manifest. A separate card verifier
        # gets only that card's sources, resolved exactly as at the draft gate.
        if "ms-ingest" not in verify:
            allowed.clear()
        job["external_by_card"] = {}
        for key in verify:
            if key.startswith("EXT-"):
                paths = _check_external_card(cards[key]["fields"]["Source"], list(external))
                ids = [external[p] for p in external if p in paths]
                job["external_by_card"][key] = ids
                allowed.update(ids)
    job["inputs"] = [f["id"] for f in files if
                     (f["role"] == "evidence" and (job["wave"] in (2,3,4,6,7,8) or ingest))
                     or f["id"] in allowed]
    if job["wave"] == 5:
        if set(job["skills"]) - {"ms-ingest"}:
            job["literature"] = ("Use relevant installed literature search integrations first per "
                                 "shared/references/literature.md with public concepts only. "
                                 "Start with claim IDs and approved public query families only. "
                                 "Save the first account before releasing private comparisons or any "
                                 "external review. Verify primary sources and compare the frozen claims "
                                 "locally. Return searches (claim, query, date, route, scope, limits, "
                                 "fallback, outcome, account, plus source details when inspected) and "
                                 "search_access per literature.md.")
            if job["worker"] == 0:
                job["literature"] += (" The coordinator already prepared the private reference. "
                                      "Record search_access as exposed and exposure as compromised. "
                                      "Report the prior-work gap and hold the hierarchy.")
        if ingest:
            job["ingest_after_lock"] = "literature" in job
            if job["ingest_after_lock"]:
                job["literature"] += (" Mark each entry phase first or directed. Lock the initial search "
                                      "account before receiving external material.")
            job["ingest"] = ("Release inputs only for ingestion. Check suggestions against "
                             "authorised evidence and report any grounding gap. Ingestion alone "
                             "does not establish priority.")
    if job["wave"] == 8:
        if ingest:
            job["ingest"] = ("Release the frozen external reviews for ingestion checks only, "
                             "after neutral readings and any independent prior-work assessment.")
        if "hierarchy" in verify:
            job["hierarchy_inputs"] = ("After independent readings, check hierarchy.json against "
                                       "presentation.json role_claims, claims.json, the source material "
                                       "and the sealed Wave 5 search evidence. Give search_resolutions "
                                       "(effect consistent, unrelated or hold, and reason) by task:index "
                                       "for searches outside the designated Wave 5 jobs.")
        if any(key.startswith("objection:") for key in verify):
            job["objections_after_lock"] = ("After blind readings, check each assigned objection against "
                                           "its original inbox finding and the disposition in claims.json. "
                                           "Pass with source, test, result and reason or hold with reason.")
    final_first = job["wave"] == 8 and (ingest or "hierarchy" in verify or "ms-novelty" in job["skills"]
                                            or "objections_after_lock" in job)
    if (job.get("ingest_after_lock") or "whole_read" in job or "opening_read" in job
            or job.get("read_first") or final_first):
        job["inputs_after_lock"] = list(job["inputs"])


def create(a, deep):
    require(a.workers >= 1 and a.parallel >= 1, "Worker and parallel counts must be positive.")
    require(nonempty(a.venue), "A target venue is required.")
    require(not deep.exists(), "Use review-status to resume an existing review.")
    meta = read(deep.parent / "run_meta.json")
    require(meta.get("label") not in REPORTS, "Use an unlabelled run for coordinated review.")
    comparison = deep.parent / "regression"
    require(not comparison.exists() and not comparison.is_symlink(),
            "Use a fresh run, separate from a revision comparison.")
    require(not list(deep.parent.glob("*.md")), "Start in an empty run. Keep earlier reports separate.")
    files, seen, identities = [], set(), set()
    routes = {}
    archives = a.archive
    if not archives and not a.no_archive:
        archives = []
        draft = Path(a.draft)
        require(not draft.is_symlink(), "Linked draft. Specify --archive or --no-archive explicitly.")
        for name in ("SHELVED_RESULTS.md", "CUT_FINDINGS.md"):
            candidate = draft.parent / name
            if candidate.is_symlink() or candidate.exists():
                require(not candidate.is_symlink()
                        and candidate.stat().st_nlink <= 1,
                        f"Linked draft or archive at {candidate}. Select archives explicitly "
                        "with --archive or exclude them with --no-archive.")
                archives.append(candidate)
    for role, paths in (("main", [a.draft]), ("supplement", a.supp), ("archive", archives),
                        ("evidence", a.evidence), ("external", a.external)):
        for path in paths:
            src = Path(path).resolve(strict=True)
            require(src.is_file() and deep.parent.resolve() not in src.parents, f"Invalid input: {src}")
            info = src.stat()
            identity = (info.st_dev, info.st_ino)
            require(src not in seen and (not info.st_ino or identity not in identities),
                    f"Repeated input: {src}")
            seen.add(src)
            identities.add(identity)
            routes[f"F{len(files)+1}"] = str(Path(path).absolute())
            files.append(dict(id=f"F{len(files)+1}", role=role, path=str(src), sha256=sha256_file(src), size=info.st_size))
    skills = PRESETS[a.preset] | {"ms-prune", "ms-structure"}
    if a.external:
        skills.add("ms-ingest")
    if a.tool:
        skills.add("ms-tool")
    items = blocks(files)
    sections = ms_clarity.sections(files)
    load, main_words = section_work(files, sections)
    units = {k: row["units"] for k, row in load.items()}
    counts = allocate(a.workers, len(items), len(sections), len(a.evidence), len(skills),
                      clarity_seats=len(audit.section_packs(units)))
    assignments = jobs(a.workers, items, skills, counts)
    writers = [job for job in assignments if job["wave"] == 7]
    schedule = audit.section_schedule(units, [job["id"] for job in writers])
    for job in writers:
        keys = schedule[job["id"]]
        job.update(clarity=keys, section_units=sum(units[k] for k in keys))
    story.assign(assignments, a.workers)
    contribution.assign(assignments)
    position.assign(assignments)
    seen = collections.defaultdict(list)
    for job in assignments:
        if job["wave"] == 8:
            # Claims, cards and specialist verification duties are still unknown.
            job.update(inputs=[], inputs_pending=True)
        else:
            brief_inputs(job, files)
        prior = seen[job["worker"]]
        if prior:
            job["prior_exposure"] = list(prior)
        prior.append(job["id"])
    plan = dict(schema=7, dispatch_version=4, allocation=counts, run=deep.parent.name,
                created=now(), venue=a.venue, workers=a.workers,
                parallel=min(a.parallel, a.workers), archive_excluded=a.no_archive, shorter_version=True,
                skills=sorted(skills), sources=files, blocks=items,
                sections=sections, section_load=load, main_words=main_words, jobs=assignments)
    # Research must recheck the original project locks even if the coordinator
    # later resumes from a different alias for the same files or reports.
    plan["source_routes"] = routes
    plan["reports_route"] = str(Path(a.reports_dir).absolute())
    if getattr(a, "review_only", False):
        plan["review_only"] = True
    # The blind assignment order is fixed before claims and cards are known.
    # Run the real scheduler now so overload and overlapping reads are visible.
    plan["reading_load"] = reading_load(plan, checks_for(plan, {}, {}))
    # The inbox becomes visible only after a complete checkpoint exists. Keep
    # staging on the same filesystem and never remove an existing run on retry.
    with tempfile.TemporaryDirectory(prefix=".review-init-", dir=deep.parent) as tmp:
        staged = Path(tmp)/"deep"
        staged.mkdir()
        (staged/"inbox").mkdir()
        (staged/"drafts").mkdir()
        put(staged/"plan.json", plan)
        put(staged/"plan.sha256", sha256_file(staged/"plan.json")+"\n")
        require(not deep.exists() and not deep.is_symlink(), "Another review already exists.")
        staged.rename(deep)
    return plan


def manuscript_hashes(plan):
    return {f["path"]: f["sha256"] for f in plan["sources"] if f["role"] in TIERS}


def load_plan(deep, live=True):
    path = deep/"plan.json"
    require(sha256_file(path) == read_text_utf8(deep/"plan.sha256").strip(), "Plan changed.")
    plan = read(path)
    require(plan["run"] == deep.parent.name and plan["schema"] in (1, 2, 3, 4, 5, 6, 7), "Wrong run or schema.")
    require("review_only" not in plan or plan["review_only"] is True, "Invalid review-only marker.")
    require(type(plan.get("dispatch_version", 0)) is int and plan.get("dispatch_version", 0) in (0, 2, 3, 4),
            "Unknown review dispatch version. Use the matching plugin.")
    if live:
        for f in plan["sources"]:
            src = Path(f["path"])
            require(src.is_file() and not src.is_symlink() and sha256_file(src) == f["sha256"],
                    f"Frozen input changed: {src}. Start a new run for this revision.")
    return plan


def reference(deep, plan, wave):
    if plan["schema"] < 4:
        return None
    key = read(deep/"advance.json")
    if wave == 8:
        hierarchy = read(deep/"hierarchy.json")
        key["central"] = hierarchy["roles"]["central"]
        if "prior_gap" in hierarchy:
            key["prior_gap"] = hierarchy["prior_gap"]
        if plan.get("dispatch_version", 0) >= 3:
            key["priority_scope"] = contribution.priority_scope(hierarchy, read(deep/"presentation.json"))
    return key


def gate_id(deep, wave, plan, private):
    if wave == 1 and plan["schema"] >= 3:
        key = read(deep/"story.json")
        story.validate_key(plan, key)
        inputs = [sha256_file(deep/"plan.json"), key]
        if plan["schema"] >= 4:
            contribution.validate_reference(plan, private, live=not (deep/"wave-1.json").exists())
            inputs.append(private)
        return digest(inputs)
    return sha256_file(deep/("plan.json" if wave == 1 else f"wave-{wave-1}.json"))


def prior_access(job, prior):
    """Access after a previous lock is still prior access on the next assignment."""
    receipts = [prior[tag] for tag in job.get("prior_exposure", ()) if tag in prior]
    seen = {field for receipt in receipts for field in ("history", "external_access")
            if receipt.get(field) in ("after-lock", "exposed")}
    # The coordinator prepared the private interpretation before Wave 1.
    # This access is known even if no earlier receipt mentions a search.
    if job.get("literature") and (job.get("worker") == 0 or any(
            r.get("search_access") in ("after-lock", "exposed", "source-only") for r in receipts)):
        seen.add("search_access")
    return seen


def check_result(job, data, agents, gate, private=None, *, historical=False,
                 prior=None, dispatch_version=0):
    tag = job["id"]
    require(isinstance(data, dict) and data.get("id") == tag, f"{tag}: wrong report ID")
    require(data.get("gate") == gate, f"{tag}: missing or stale input gate")
    require("recused" not in data and "direct_review" not in data,
            f"{tag}: recused and direct_review are reserved for derived holds.")
    agent, slot = data.get("agent"), job["worker"]
    require(nonempty(agent) and agent==agent.strip() and (agent == "coordinator") == (slot == 0),
            f"{tag}: supply the real worker identity")
    require((slot in agents and agents[slot] == agent) or
            (slot not in agents and agent not in agents.values()), f"{tag}: conflicting worker identity")
    require(nonempty(data.get("summary")) and nonempty(data.get("evidence")),
            f"{tag}: missing summary or source check")
    require(data.get("exposure") in ("blind", "informed", "compromised"),
            f"{tag}: exposure must be recorded")
    if "history_after_lock" in job:
        if not historical and (job.get("prior_exposure") or slot in agents):
            require(data["exposure"] != "blind",
                    f"{tag}: reused reviewer. Record compromised reconstruction or disclose prior access.")
        if dispatch_version >= 3:
            for field in sorted(prior_access(job, prior or {})):
                require(data.get(field) == "exposed",
                        f"{tag}: earlier access cannot be reset. Record {field} as exposed.")
            if "external_access" in data:
                access = data["external_access"]
                require(access in ("unseen", "after-lock", "exposed"),
                        f"{tag}: record external_access as unseen, after-lock or exposed.")
                require(access != "exposed" or data["exposure"] == "compromised",
                        f"{tag}: flag external_access before assessment as compromised.")
                require(access != "after-lock" or job.get("ingest_after_lock") or job["history_after_lock"],
                        f"{tag}: defer external_access until ingestion or reconciliation.")
        if job.get("ingest_after_lock"):
            require(data.get("external_access") == "after-lock" or
                    (data.get("external_access") == "exposed" and data["exposure"] == "compromised"),
                    f"{tag}: record external_access after-lock or disclose exposure as compromised.")
        history = data.get("history")
        require(history in ("unseen", "after-lock", "exposed"), f"{tag}: record history access")
        require(history != "after-lock" or job["history_after_lock"],
                f"{tag}: defer prior decisions to reconciliation")
        require(history != "exposed" or data["exposure"] == "compromised",
                f"{tag}: flag prior exposure as compromised")
        if job["wave"] in (1,3):
            require(data["exposure"] in ("blind", "compromised"),
                    f"{tag}: report loss of blinding")
    if "whole_read" in job:
        story.validate_reader(job, data)
    contribution.validate_reader(job, data, private)
    if dispatch_version >= 3 and (job.get("literature") or "searches" in data or "search_access" in data):
        contribution.validate_search(job, data, dispatch_version=dispatch_version)
    checks = data.get("findings")
    require(isinstance(checks, list), f"{tag}: findings must be an array, possibly empty")
    for f in checks:
        require(isinstance(f, dict) and all(nonempty(f.get(k)) for k in ("claim","source","test","outcome")),
                f"{tag}: findings require a claim, source, test and outcome")
        require(f.get("verdict") in ("keep","fix","test","hold","dispute"),
                f"{tag}: invalid finding verdict")
        if dispatch_version >= 4 and f["verdict"] in ("hold", "dispute"):
            objections.validate_finding(f, tag)
    if job["wave"] == 8:
        require(data["exposure"] in ("informed", "compromised"),
                f"{tag}: the final check must review draft findings or disclose compromised access")
        require(isinstance(data.get("checks"), dict), f"{tag}: missing checks")
    agents[slot] = agent


def validate_placements(plan, rows, received):
    """Cover every source unit once, including deliberate keeps and archive recoveries."""
    require(isinstance(rows, list) and rows, "A complete placement ledger is required.")
    used, moves = set(), {}
    for i, row in enumerate(rows,1):
        err = f"Placement {i}"
        require(isinstance(row, dict) and nonempty(row.get("claim")), err+": missing claim")
        keys = row.get("ids")
        require(isinstance(keys,list) and keys and all(nonempty(k) and k in plan["blocks"] for k in keys),
                err+": unknown or missing source block")
        require(len(set(keys)) == len(keys) and used.isdisjoint(keys), err+": repeated source block")
        used.update(keys)
        tiers = {plan["blocks"][k]["tier"] for k in keys}
        require(len(tiers)==1, err+": split mixed sources into separate rows")
        src, dest = tiers.pop(), row.get("to")
        opts = row.get("options")
        require(dest in TIERS and isinstance(opts,dict) and set(opts)==set(TIERS) and
                all(nonempty(v) for v in opts.values()) and len(set(opts.values()))==3,
                err+": compare main, supplement and archive separately")
        refs = row.get("evidence")
        require(isinstance(refs,list) and refs and all(nonempty(k) and k in received for k in refs)
                and len(set(refs)) == len(refs),
                err+": missing or repeated source review ID")
        require(row.get("status") in ("verified","limited","stale","untested","not-applicable")
                and type(row.get("protected")) is bool, err+": classify evidence and protected findings")
        if src == dest:
            require(row.get("card") in (None, ""), err+": a keep cannot have a transfer card")
            if plan.get("schema",1)>=7 and row["protected"]:
                ms_transfers.check_anchors(row)
            if src == "archive" and row["protected"]:
                raise ValueError(err+": reconcile archived counterevidence before keeping a dependent claim")
            continue
        card = row.get("card")
        require(nonempty(card) and re.fullmatch(r"CUT-[0-9]{2,4}",card) and card not in moves,
                err+": each transfer needs its own CUT ID")
        require(all(nonempty(row.get(k)) for k in ("target","ripple","cost","provenance")),
                err+": record destination, ripple checks, cost and provenance")
        require(not (dest=="archive" and plan["archive_excluded"]), err+": archive outside approved scope")
        if row["protected"]:
            require(dest != "archive" and nonempty(row.get("qualifier")),
                    err+": material counterevidence must stay visible with the claim")
        if src == "archive" or dest == "main":
            require(row["status"]=="verified", err+": reverify before promotion")
        if plan.get("schema",1) >= 5:
            ms_transfers.destination(plan,row)
        moves[card] = src + "_to_" + dest
    if moves and plan.get("schema", 1) >= 5:
        ms_transfers.transfer_paths(plan)
    missing = plan["blocks"].keys() - used
    require(not missing, f"Unassessed source blocks: {sorted(missing)[:10]}")
    return moves


def report_folder(folder, plan, *, final=True):
    def names(directory):
        return {f.name for f in directory.glob("*.md") if f.name not in SKIP_NAMES}

    if final:
        from ms_reports import review_report_dir
        root = folder
        folder = review_report_dir(root)
        if plan.get("dispatch_version", 0) < 3 and folder == root and not names(root):
            # Before manifests, permit just one intact round for historical
            # digest checks. Never merge partial rounds or follow links.
            rounds = [d for d in (root/"history").glob("round_*")
                      if not d.is_symlink() and d.is_dir() and names(d)
                      and not any((d/n).exists() or (d/n).is_symlink()
                                  for n in ("manifest.json", "manifest.sha256"))]
            require(len(rounds) == 1, "Missing or ambiguous historical report archive.")
            folder = rounds[0]
    require(not folder.is_symlink() and folder.is_dir(), f"Missing or linked report folder: {folder}")
    expected = {REPORTS[s] for s in plan["skills"]}
    actual = names(folder)
    require(expected == actual, f"Check report set (missing or unexpected): {sorted(expected ^ actual)}")
    return folder


def reviewed_content(parsed):
    """Compare the reviewed account outside cards, even on a clean specialist report."""
    # The report parser owns the boundaries, including literal Markdown examples.
    # Empty lines can be left behind when held cards are withdrawn. Preserve the
    # order, indent, punctuation and scientific content of every nonempty line.
    mutable = {"generated_at", "recommendation_count", "self_review_status"}
    # The validated manifests may be reordered. All other metadata is retained.
    metadata = {k:v for k,v in parsed["frontmatter"].items() if k not in mutable}
    metadata["manuscript_files"] = sorted(metadata["manuscript_files"])
    if "external_sources" in metadata:
        metadata["external_sources"] = sorted(metadata["external_sources"])
    return digest(metadata), [line.rstrip() for line in parsed["review_lines"] if line.strip()]


def reports(folder, plan, moves, final=False, *, verifiers=None):
    """Validate the entire immutable contract before Wave 7, then check publication."""
    from ms_reports import card_category, card_status, resolve_targets
    root = folder
    folder = report_folder(root, plan, final=final)
    modern = plan.get("dispatch_version", 0) >= 3
    signed_off = final and (root/"deep"/"final.json").is_file()
    cards = {}
    manifest = manuscript_hashes(plan)
    for skill in plan["skills"]:
        path = folder / REPORTS[skill]
        require(path.is_file() and not path.is_symlink(), f"Missing or linked report: {path}")
        parsed = parse_report(path, draft=not final)
        require(parsed["valid"], f"{path.name}: {parsed['errors']}")
        fm = parsed["frontmatter"]
        require(fm.get("skill") == skill, f"{path.name}: wrong specialist")
        require(fm["manuscript_sha256"] == manifest and sorted(fm["manuscript_files"]) == sorted(manifest),
                f"{path.name}: use frozen absolute source paths and hashes exactly once")
        require(fm["target_venue"] == plan["venue"], f"{path.name}: venue mismatch")
        if modern:
            resolve_targets(parsed, manifest, {})
            require(parsed["valid"], f"{path.name}: {parsed['errors']}")
            if not final:
                require(fm["self_review_status"] == "PENDING" and not parsed["audit_verifier"],
                        f"{path.name}: use self_review_status: PENDING and await Wave 8 before attribution.")
            else:
                # The report check covers prose even if individual cards went to
                # other readers. Bind the attribution to that check's receipt.
                require(parsed["audit_verifier"] in (verifiers or {}).get(skill, ()),
                        f"{path.name}: Verifier must identify the Wave 8 report reviewer "
                        "by agent or assignment ID.")
        if skill == "ms-ingest" or "external_sources" in fm:
            ext = {f["path"]: f["sha256"] for f in plan["sources"] if f["role"]=="external"}
            require(fm["external_sha256"] == ext and sorted(fm["external_sources"]) == sorted(ext),
                    "Use the frozen external source paths and hashes exactly once.")
        if final:
            draft = parse_report(root/"deep"/"drafts"/path.name, draft=True)
            require(draft["valid"] and reviewed_content(parsed) == reviewed_content(draft),
                    f"{path.name}: reviewed findings or scope changed. Restore the verified report "
                    "or obtain fresh review of the revised findings in a new run.")
        for card in parsed["cards"]:
            key, f = card["id"], card["fields"]
            if modern and not signed_off:
                require(card_status(f) == "proposed",
                        f"{key}: use proposed Status until sign-off. Author decisions follow approval.")
                if not final and "Self-Review Check" in f:
                    require(re.fullmatch(r"(?:pending|`pending`)\.?", f["Self-Review Check"], re.I),
                            f"{key}: omit Self-Review Check or mark it Pending until Wave 8.")
            require(key not in cards and key.split("-")[0]==SKILL_PREFIX_MAP[skill],
                    f"Duplicate or misplaced card {key}")
            require(all(nonempty(f.get(k)) for k in ("Category","Target","Action","Evidence & Rationale")),
                    f"{key}: incomplete draft")
            category = card_category(f)
            if key in moves or category in {a+"_to_"+b for a in TIERS for b in TIERS if a!=b}:
                require(moves.get(key)==category, f"Direction mismatch: {key}")
            cards[key] = card
    if not final:
        require(moves.keys() <= cards.keys(), "Transfer missing from the pruning draft.")
    return cards


def shorter_version_digest(deep):
    """Check the exercise is present. The independent reader judges its substance."""
    path = deep/"SHORTER.md"
    require(path.is_file() and not path.is_symlink(), "Write deep/SHORTER.md before closing Wave 7.")
    parts = re.split(r"(?m)^##[ \t]+([^\n]+)$", read_text_utf8(path))
    headings = [title.strip() for title in parts[1::2]]
    for title in ("Candidate", "Changes and costs", "Scientific trade-offs"):
        require(headings.count(title)==1 and nonempty(parts[2+2*headings.index(title)]),
                f"SHORTER.md needs one nonempty '## {title}' section.")
    return sha256_file(path)


def checks_for(plan, cards, claims=None, *, routes=None):
    if plan["schema"] >= 2:
        if plan["schema"] >= 5:
            work = audit.balanced_checks(plan, cards, claims, story.readers(plan), contribution.openings(plan))
            objections.assign(work, routes or {})
            return work
        work = audit.assignments(plan, cards, claims)
        seats = sorted(work, key=lambda tag: len(work[tag]))
        for i, reader in enumerate(story.readers(plan)):
            work[seats[i % len(seats)]].append("comprehension:" + reader)
        if plan["schema"] >= 4:
            contribution.assign_checks(work, plan)
        return work
    # Assign every specialist (including zero-card reports), recommendation and placement.
    targets = ["claims"] + sorted(cards) + list(plan["skills"]) + ["placement:"+k for k in plan["blocks"]]
    targets.extend("clarity:" + k for k in plan.get("sections", {}))
    if plan.get("shorter_version"):
        targets.insert(1, "shorter")
    final = [j["id"] for j in plan["jobs"] if j["wave"] == 8]
    return {tag:targets[i::len(final)] for i,tag in enumerate(final)}


def reading_load(plan, work):
    """Report estimates separately from actual coverage or available context."""
    load = plan["section_load"]
    overlaps, units = [], {}
    for tag, targets in work.items():
        modes = {t.split(":")[0] for t in targets} & {
            "clarity", "abstracts", "competition", "position", "shorter"}
        if len(modes) > 1:
            overlaps.append(tag)
        if "clarity" in modes:
            units[tag] = sum(load[t.split(":", 1)[1]]["units"]
                             for t in targets if t.startswith("clarity:"))
    writers = {job["id"]: job["section_units"] for job in plan["jobs"] if job["wave"] == 7}
    groups = collections.defaultdict(list)
    for job in plan["jobs"]:
        if job["wave"] in (2, 3, 4, 5):
            groups[job["wave"],tuple(job["focus"]),job["lens"]].append(job["id"])
    repeated = [v for v in groups.values() if len(v)>1]
    return dict(writing_units=writers, main_words=plan["main_words"], main_bytes=plan["sources"][0]["size"],
                repeated_focus_and_lens=repeated,
                repeated_assignments=sum(len(v)-1 for v in repeated),
                reused_seats=[j["id"] for j in plan["jobs"] if j.get("prior_exposure")],
                verification_tasks={tag:len(keys) for tag,keys in work.items()},
                display_sections=sum(r["display"] for r in load.values()),
                clarity_units=units, overlapping_reads=overlaps,
                heavy_sections=[tag for tag, size in {**writers, **units}.items() if size > 8],
                check_context="Allow for full text, figures, prompts and response space before dispatch.")


def adjudications(receipt, targets, received, private, *, dispatch_version=0, frozen=None):
    tag = receipt["id"]
    checks = receipt.get("checks")
    require(isinstance(checks, dict), f"{tag}: missing checks")
    require("recused" not in receipt and "direct_review" not in receipt,
            f"{tag}: recused and direct_review are reserved for derived holds.")
    if receipt.get("exposure") == "compromised":
        require(not checks, f"{tag}: record recusal with empty checks and explain exposure in the summary")
        return {k:dict(verdict="hold", reason=receipt["summary"], recused=True) for k in targets}
    require(set(checks)==set(targets), f"{tag}: verify every assigned target")
    for key, check in checks.items():
        require(isinstance(check,dict) and check.get("verdict") in ("pass","drop","hold")
                and nonempty(check.get("reason")), f"{tag}: invalid check for {key}")
        audit.check(key, check, dispatch_version=dispatch_version, frozen=frozen)
        objections.check(key, check, frozen)
        contribution.check(key, check, received, private)
        if key.startswith("comprehension:"):
            story.validate_check(key, check, received[key.split(":")[1]])
        if key.startswith("clarity:"):
            ms_clarity.check_comparison(key, check)
    return checks


def check_dependencies(cards, complete=True):
    """Catch cycles before locking drafts. Missing prerequisites still block publication."""
    from ms_reports import card_status, parse_dependencies
    active = {k for k, card in cards.items() if card_status(card["fields"]) != "rejected"}
    graph = {}
    for key in sorted(active):
        refs = set(parse_dependencies(cards[key]["fields"]["Depends On"]))
        require(not complete or refs <= active, f"{key}: unresolved dependency {sorted(refs-active)}")
        graph[key] = sorted(refs)
    cycle = audit.dependency_cycle(graph)
    require(not cycle, "Circular dependency: " + " -> ".join(cycle))


def gates(deep, plan, advance=False, *, preview=False):
    """Replay sealed gates. Preview validates the next complete batch without writing a seal."""
    require(not (preview and advance), "Cannot publish a preview.")
    received, agents, prior, cards, decisions = {}, {}, {}, {}, {}
    dispatch_version = plan.get("dispatch_version", 0)
    wave = 1
    routes = {}
    claims = None
    allowed = {j["id"]+".json" for j in plan["jobs"]}
    if dispatch_version >= 3:
        # Validate the lineage independently of the scheduler. In particular,
        # an omitted earlier assignment must not make a reviewer fresh again.
        require(len(allowed) == len(plan["jobs"]), "Duplicate review assignment ID.")
        seats = collections.defaultdict(list)
        for job in plan["jobs"]:
            previous = seats[job["worker"]]
            require(job.get("prior_exposure", []) == previous,
                    job["id"] + ": prior_exposure must list all earlier assignments of this worker.")
            require(job["wave"] != 8 or not previous,
                    job["id"] + ": reserve a fresh worker for independent adjudication.")
            previous.append(job["id"])
    unknown = {f.name for f in (deep/"inbox").glob("*.json")} - allowed
    require(not unknown, f"Unexpected responses: {sorted(unknown)}")
    while wave <= 8:
        group = [j for j in plan["jobs"] if j["wave"]==wave]
        seal = deep/f"wave-{wave}.json"
        completed = seal.exists()
        if not completed:
            expected={j["id"]+".json" for j in plan["jobs"] if j["wave"]<=wave}
            unexpected={f.name for f in (deep/"inbox").glob("*.json")} - expected
            require(not unexpected, f"Unexpected or premature responses: {sorted(unexpected)}")
        if not completed and not (advance or preview):
            break
        historical = completed and not plan.get("dispatch_version")
        private = reference(deep, plan, wave)
        gate = gate_id(deep, wave, plan, private)
        if wave == 1 and plan["schema"] >= 3:
            prior["story"] = gate
        for job in group:
            tag = job["id"]
            receipt = read(deep/"inbox"/(tag+".json"))
            check_result(job, receipt, agents, gate, private, historical=historical,
                         prior=received, dispatch_version=dispatch_version)
            if wave==6 and plan["schema"] >= 6:
                position.hypothesis(job,receipt,plan["blocks"])
            received[tag] = receipt
        if wave == 6 and plan["schema"] >= 4:
            hierarchy = read(deep/"hierarchy.json")
            contribution.validate_hierarchy(plan, hierarchy, received, historical=historical)
            prior["hierarchy"] = digest(hierarchy)
        if wave == 7:
            ledger = read(deep/"placements.json")
            moves = validate_placements(plan, ledger, received)
            cards = reports(deep/"drafts", plan, moves)
            if plan["schema"] >= 2:
                check_dependencies(cards, complete=plan["schema"] >= 5)
                require((deep/"claims.json").is_file(), "Write the scientific claim matrix in claims.json.")
                matrix = read(deep/"claims.json")
                claims = audit.validate_claims(plan, matrix, received, cards, ledger)
                if dispatch_version >= 4:
                    routes = objections.proposals(matrix, received)
                candidates = read(deep/"architectures.json")
                audit.validate_candidates(candidates, claims, dispatch_version=dispatch_version)
                if plan["schema"] >= 6:
                    pitches = read(deep/"theses.json")
                    position.validate(pitches,claims,plan["schema"],
                                      historical=completed and dispatch_version<3,
                                      copied_claims=dispatch_version >= 4)
                    prior["theses"] = digest(pitches)
                prior.update(claims=digest(matrix), architectures=digest(candidates))
                if plan["schema"] >= 4:
                    proposals = read(deep/"presentation.json")
                    contribution.validate_proposals(proposals, claims, private, plan["schema"],
                                                    historical=historical, dispatch_version=dispatch_version)
                    if dispatch_version >= 3:
                        contribution.validate_role_claims(hierarchy, proposals, claims,
                                                          dispatch_version=dispatch_version)
                        contribution.validate_sources(hierarchy, claims, cards, received,
                                                      dispatch_version=dispatch_version)
                    prior["presentation"] = digest(proposals)
            else:
                path = deep/"claims.md"
                require(path.is_file() and not path.is_symlink() and nonempty(read_text_utf8(path)),
                        "Write the scientific claim matrix before closing Wave 7.")
                prior["claims"] = sha256_file(path)
            if plan.get("shorter_version"):
                prior["shorter"] = shorter_version_digest(deep)
            if "sections" in plan:
                comparisons = read(deep/"clarity.json")
                # After sign-off the manuscript may have changed through approved synthesis.
                # Revalidate the sealed inputs, never match pre-edit quotes to revised text.
                if not completed:
                    ms_clarity.validate(plan, comparisons)
                prior["clarity"] = digest(comparisons)
            prior["placements"] = digest(ledger)
            prior["drafts"] = {s:sha256_file(deep/"drafts"/REPORTS[s]) for s in plan["skills"]}
        if wave == 8:
            for tag, targets in checks_for(plan, cards, claims, routes=routes).items():
                require(decisions.keys().isdisjoint(targets) and len(targets) == len(set(targets)),
                        f"{tag}: duplicate adjudication target. A second reading needs its own ID.")
                decisions.update(adjudications(received[tag], targets, received, private,
                                               dispatch_version=dispatch_version, frozen=plan["blocks"]))
            if plan["schema"] >= 5:
                for key, row in comparisons.items():
                    check = decisions["clarity:"+key]
                    if "keep" in row and check["verdict"] == "pass":
                        require(check["choice"] == "original" and check["preserved"],
                                f"{key}: a keep requires independent confirmation or a hold.")
                blockers = blocking_checks(plan, decisions)
                require(not blockers, "Final wave remains unsealed. Mandatory coverage missing: "
                        + ", ".join(blockers) + ". Preserve dissent and resolve coverage before approval.")
            if plan["schema"] >= 6:
                if dispatch_version >= 4 and plan["schema"] >= 7:
                    source_holds = lit.validate_reconciliation(plan, hierarchy, claims, received, decisions,
                                                               central=proposals["role_claims"].get("central", ()))
                    objections.reconcile(claims, routes, received, decisions, source_holds)
                if plan["schema"]>=7:
                    audit.propagate_claims(claims, decisions)
                eligible_theses(deep, plan, decisions)
            if "abstracts:challenge" in decisions and not any(
                    decisions[k].get("recused") for k in ("abstracts","abstracts:challenge")):
                require(decisions["abstracts"]["order"] != decisions["abstracts:challenge"]["order"],
                        "Vary the blinded abstract order between readers.")
            if dispatch_version >= 3 and "competition:challenge" in decisions:
                first, second = decisions["competition"], decisions["competition:challenge"]
                if first["verdict"] == second["verdict"] == "pass":
                    require(first["order"] != second["order"],
                            "Vary the blinded four-version order between readers.")
            if claims is not None:
                audit.reconcile(claims, decisions, cards, REC_ID_RE, ledger if plan["schema"] >= 5 else ())
        prior[str(wave)] = digest([received[j["id"]] for j in group])
        if completed:
            require(read(seal)["digests"] == prior, f"Wave {wave} changed after sign-off.")
        else:
            if advance:
                put(seal, {"digests":prior,"time":now()})
            return
        wave += 1
    if advance:
        raise ValueError("All waves already complete.")
    return wave, received, cards, decisions


def storytelling(deep, plan, received, decisions):
    body = story.result(plan, received, decisions)
    if plan["schema"] >= 4:
        outcome = contribution.integrate(body, plan, received, decisions, read(deep/"advance.json"))
        recused = [k for k, row in decisions.items() if row.get("recused")]
        if not plan.get("dispatch_version"):
            affects_reading = bool(recused)
        else:
            affects_reading = any(k.startswith(("comprehension:", "opening:", "advance:", "abstracts"))
                                  or k in ("hierarchy", "illustration") for k in recused)
        if affects_reading and outcome["verdict"] == "pass":
            outcome["verdict"] = "inconclusive"
        if plan.get("dispatch_version", 0) >= 3:
            # Keep the communication verdict independent of a claim's final eligibility.
            blocked = audit.ineligible_claims(read(deep/"claims.json")["claims"], decisions)
            outcome["scientific_roles"] = contribution.scientific_roles(
                read(deep/"hierarchy.json"), read(deep/"presentation.json"), blocked, decisions)
        return outcome
    return body


def blocking_checks(plan, decisions, *, partial=False):
    """Status may inspect one receipt. A full wave must cover every mandatory target."""
    blocked = []
    for key in ["claims", *plan["skills"]]:
        if partial and key not in decisions:
            continue
        row = decisions.get(key, {})
        if row.get("verdict") != "pass" or "recused" in row:
            blocked.append(key)
    return blocked


def eligible_theses(deep, plan, decisions):
    roles = {}
    if plan.get("dispatch_version", 0) >= 4:
        roles = dict(hierarchy=read(deep/"hierarchy.json"), presentation=read(deep/"presentation.json"))
    return position.eligible(read(deep/"theses.json"), decisions, plan["schema"], **roles)


def status(deep, plan):
    dispatch_version = plan.get("dispatch_version", 0)
    if dispatch_version < 4:
        if (deep/"final.json").exists():
            return close(deep, plan, check_only=True, historical=True)
        return dict(run=plan["run"], state="historical-incomplete", historical_only=True, next_batch=[],
                    errors=["No historical final seal. Preserve the old assignments and start a fresh review."])
    wave, received, cards, decisions = gates(deep, plan)
    group = [j for j in plan["jobs"] if j["wave"] == wave]
    matrix = read(deep/"claims.json") if wave >= 8 and plan["schema"] >= 2 else {}
    claims = matrix.get("claims")
    assigned = checks_for(plan, cards, claims, routes=matrix.get("objections")) if wave == 8 else {}
    inspected = dict(received)
    invalid = []
    private = reference(deep, plan, wave) if group else None
    gate = gate_id(deep, wave, plan, private) if group else None
    pending = []
    errors = []
    recheck = []
    agents = {}
    for job in plan["jobs"]:
        if job["id"] in received:
            agents[job["worker"]] = received[job["id"]]["agent"]
    for job in group:
        tag = job["id"]
        path = deep/"inbox"/(tag+".json")
        if path.exists() or path.is_symlink():
            receipt = None
            try:
                receipt = read(path)
                check_result(job, receipt, agents, gate, private,
                             prior=received, dispatch_version=dispatch_version)
                if wave==6 and plan["schema"] >= 6:
                    position.hypothesis(job,receipt,plan["blocks"])
                if wave == 8:
                    checks = adjudications(receipt, assigned[tag], received, private,
                                           dispatch_version=dispatch_version, frozen=plan["blocks"])
                    if plan["schema"] >= 6:
                        for target in position.CHECKS:
                            if target in checks:
                                position.check_comparisons(read(deep/"theses.json")["finalists"],[checks[target]],
                                                           panel=plan["schema"]>=7, keys=[target])
                    if plan["schema"] >= 5:
                        for target in blocking_checks(plan, checks, partial=True):
                            errors.append(f"{tag}: unresolved coverage for {target}")
                            action = ("independent coverage needed" if checks[target].get("recused")
                                      else "resolve scientific objection")
                            recheck.append(dict(job=tag, target=target, action=action))
                inspected[tag] = receipt
                continue
            except (ValueError, KeyError, TypeError, IndexError, AttributeError, OSError) as exc:
                errors.append(f"{tag}: {exc}")
                recheck.append(dict(job=tag, action="inspect invalid unsealed receipt"))
                # A malformed or stale return already used a slot. Do not redispatch it.
                agent = receipt.get("agent") if isinstance(receipt, dict) else None
                invalid.append(dict(job=tag, recorded_agent=agent if nonempty(agent) else None))
                continue
        item = dict(job, gate=gate, verify=assigned.get(tag, []))
        if dispatch_version >= 3:
            if job.get("literature") and job.get("prior_exposure"):
                item["known_priority_exposure"] = "Directed checks only. Record the independent search gap."
            access = prior_access(job, received)
            if access:
                item["known_access"] = sorted(access)
        if wave == 8 and plan["schema"] >= 2:
            # Give the coordinator an explicit dispatch order, without revealing expected answers.
            item["read_first"] = [k for k in item["verify"]
                                  if k.startswith(("clarity:", "competition", "abstracts", "position")) or k == "shorter"]
            item["read_first"].sort(key=lambda k: not k.startswith("abstracts"))
            if plan["schema"]>=7:
                for key in position.CHECKS:
                    if key in item["verify"]:
                        item["perspective"] = position.PERSPECTIVES[key]
                        item["order_index"] = position.CHECKS.index(key)
            if plan["schema"] >= 5:
                item["overlap_risk"] = len({key.split(":")[0] for key in item["read_first"]}) > 1
            lenses = {prefix:skill for skill,prefix in SKILL_PREFIX_MAP.items()}
            item["skills"] = sorted({k if k in REPORTS else lenses.get(k.split("-")[0], "")
                                     for k in item["verify"]} - {""})
            item.pop("inputs_pending", None)
            if dispatch_version >= 3:
                brief_inputs(item, plan["sources"], cards)
        pending.append(item)
    archived = False
    state = "reviewing" if wave <= 8 else "ready for final reports"
    if (deep/"final.json").exists() or (deep/"final.json").is_symlink():
        # A saved approval is not proof that its reports and outputs still match.
        archived = close(deep, plan, check_only=True)["archived"]
        state = "closed"
    elif 6 <= wave <= 8 and not pending and not errors:
        # Individual receipts cannot detect e.g. identical orders on two blinded reads.
        # Reuse the seal path, including any outstanding coordinator-side requirements.
        try:
            gates(deep, plan, preview=True)
        except (ValueError, KeyError, TypeError, IndexError, AttributeError, OSError) as exc:
            errors.append(f"Wave {wave} not ready to seal: {exc}")
            recheck.append(dict(wave=wave, action="resolve shared draft or coverage error before sealing"))
    due = {6: "hierarchy.json", 7: "presentation.json"} if plan["schema"] >= 4 else {}
    strategy = {}
    if plan["schema"] >= 6:
        strategy["position_due"] = {7:"theses.json",9:"strategy.json"}.get(wave) if state!="closed" else None
        if wave==9:
            strategy["eligible_theses"] = eligible_theses(deep, plan, decisions)
    return dict(run=plan["run"], state=state, archived=archived,
                contribution_file_due=due.get(wave), **strategy,
                comprehension=storytelling(deep, plan, received, decisions) if wave == 9 else None,
                wave=wave if group else None, workers=plan["workers"],
                distinct_recorded=len((set(agents.values()) | {item["recorded_agent"] for item in invalid})
                                      - {None, "coordinator"}), parallel=plan["parallel"],
                invalid_returns=invalid,
                objections={ref: dict(claim=row["claim"], outcome=row["outcome"], verdict=row["verdict"],
                                      named_claims=sorted(objections.references(row, claims)))
                            for ref, row in objections.findings(inspected).items()},
                unresolved_objections=objections.open_items(decisions) if wave == 9 else None,
                jobs=len(plan["jobs"]), sealed=len(received), pending_this_wave=len(pending),
                priorities_due=wave == 9 and plan["schema"] >= 5 and not (deep/"final.json").exists(),
                reading_load=reading_load(plan,assigned) if wave==8 else plan.get("reading_load"), coordinator_only=True,
                verification_load={tag:len(keys) for tag,keys in assigned.items()},
                no_named_targets=[tag for tag, keys in assigned.items() if not keys],
                errors=errors, recheck=recheck, withhold=[k for k in cards if k in decisions and decisions[k]["verdict"] != "pass"],
                next_batch=pending[:plan["parallel"]])


def checked_reports(deep, plan):
    require(plan.get("dispatch_version", 0) >= 4, "Historical plan. Use review-finish --check "
            "for a sealed record or start a fresh review for current approval.")
    wave, results, original, decisions = gates(deep, plan)
    require(wave==9, "Complete all eight waves before synthesis.")
    ledger = read(deep/"placements.json")
    moves = validate_placements(plan, ledger, results)
    verifiers = {}
    for job in plan["jobs"]:
        if job["wave"] == 8:
            receipt = results[job["id"]]
            for skill in receipt["checks"].keys() & REPORTS.keys():
                verifiers[skill] = (job["id"], receipt["agent"])
    final = reports(deep.parent, plan, moves, True, verifiers=verifiers)
    for k, card in final.items():
        require(k in original and decisions[k]["verdict"]=="pass" and not decisions[k].get("recused"),
                f"{k}: no independent pass. " + decisions.get(k,{}).get("reason",""))
        fields = card["fields"]
        require(card["title"] == original[k]["title"] and
                {a:b for a,b in fields.items() if a not in ("Status","Self-Review Check")} ==
                {a:b for a,b in original[k]["fields"].items() if a not in ("Status","Self-Review Check")},
                f"{k}: material change after verification. Re-audit before approval.")
    require(all(k in final or decisions[k]["verdict"]!="pass" for k in original),
            "A passed card went missing. Mark rejected cards explicitly.")
    for row in ledger:
        if row.get("card") in final:
            require(all(decisions["placement:"+key]["verdict"]=="pass" for key in row["ids"]),
                    f"Disputed placement: {row['card']}")
    check_dependencies(final)
    for key in ["claims", *plan["skills"]]:
        require(decisions[key]["verdict"]=="pass" and not decisions[key].get("recused"),
                f"Unresolved mandatory check: {key}.")
    return results, ledger, decisions, final


def publish_summary(deep, plan, results, ledger, decisions, cards, priorities=(), emit=None):
    """Render a compact, stable evidence index. Individual checks remain in the inbox."""
    emit = emit or publish_once
    lines = ["# Review coverage", "", audit.safe(plan["venue"]), "",
             f"{plan['workers']} worker identities, {len(results)} assignments and {len(cards)} verified cards.",
             "This records the review. Check author decisions separately before implementation. "
             "Repeated readings can share data and assumptions.", "",
             "## Placement decisions", "", "[Transfer matrix and protected findings](PLACEMENT.md)", "", "| Item | Source | Proposed | Submitted evidence | Final review |",
             "|---|---|---|---|---|"]
    safe = audit.safe
    ineligible = set()
    withheld_sources = collections.defaultdict(list)
    headline = []
    if plan["schema"] >= 2:
        matrix, candidates = read(deep/"claims.json"), read(deep/"architectures.json")
        uses = None
        if plan["schema"]>=7:
            ineligible = audit.ineligible_claims(matrix["claims"], decisions)
            presentation = read(deep/"presentation.json")
            uses = audit.claim_uses(matrix, read(deep/"theses.json"), candidates, presentation, ledger)
            if plan.get("dispatch_version", 0) >= 3:
                for role, ids in presentation["role_claims"].items():
                    for cid in ids:
                        uses[cid].append("contribution role " + role)
            for cid in sorted(ineligible):
                for block in matrix["claims"][cid]["blocks"]:
                    withheld_sources[block].append(cid)
        emit(deep/"claims.md", audit.render_claims(matrix, decisions, results, uses,
                                                    dispatch_version=plan.get("dispatch_version", 0)))
        emit(deep/"COMPETITION.md", audit.render_competition(candidates, decisions, ineligible))
        choices = [audit.competition_choice(d, candidates, ineligible)
                   for k,d in decisions.items() if k.startswith("competition")]
        lines[7:7] = ["## Manuscript alternatives", "", "[Four-way comparison](COMPETITION.md) · Advisory preferences · "
                      + " / ".join(choices), ""]
    if "shorter" in decisions:
        check = decisions["shorter"]
        choice = (audit.shorter_choice(check, candidates, ineligible) if plan.get("dispatch_version", 0) >= 4 and plan["schema"] >= 2
                  else check["choice"] if check["verdict"] == "pass" else check["verdict"])
        lines[7:7] = ["## A shorter, stronger paper", "",
                      f"[Read the proposed version](SHORTER.md) · Independent assessment — **{choice}**",
                      "", safe(check["reason"]), ""]
    if "sections" in plan:
        emit(deep/"CLARITY.md", ms_clarity.render(plan, read(deep/"clarity.json"), decisions))
        tally = ms_clarity.counts(plan, decisions)
        lines[7:7] = ["## Section clarity", "", "[Compare the wording and independent readings](CLARITY.md)",
                      "", " · ".join(f"{key.title()} {n}" for key,n in sorted(tally.items())), ""]
    if plan["schema"] >= 3:
        outcome = storytelling(deep, plan, results, decisions)
        emit(deep/"COMPREHENSION.md", story.render(plan, read(deep/"story.json"), results, decisions, outcome))
        if plan["schema"] >= 4:
            hierarchy = read(deep/"hierarchy.json")
            presentation = read(deep/"presentation.json")
            emit(deep/"CONTRIBUTION.md", contribution.render(
                plan, read(deep/"advance.json"), hierarchy,
                presentation, results, decisions, outcome, ineligible=ineligible))
            if ineligible:
                warnings = []
                for name, ids in presentation["abstract_claims"].items():
                    corrections = presentation.get("abstract_corrections", {}).get(name, {})
                    missing = sorted(ineligible.intersection(ids) - corrections.keys())
                    if missing:
                        warnings.append(name + " abstract (" + ", ".join(missing) + ")")
                visual = presentation["illustration"]
                missing = sorted(ineligible.intersection(visual["claims"]) - visual.get("corrections", {}).keys())
                if missing:
                    warnings.append("illustration (" + ", ".join(missing) + ")")
                if warnings:
                    lines[7:7] = ["**Withheld evidence in proposed presentations** — " + ", ".join(warnings), ""]
            headline = contribution.brief(hierarchy, decisions, outcome, matrix["claims"],
                                          dispatch_version=plan.get("dispatch_version", 0))
            lines[7:7] = ["[Contribution, recall, proposed abstracts and illustration](CONTRIBUTION.md). "
                          "A clear reading can repeat a disputed claim.", ""]
        lines[7:7] = ["## Whole-manuscript comprehension", "",
                      "[Storytelling verdict](COMPREHENSION.md) — **" + outcome["verdict"].upper() + "**",
                      "", f"{outcome['independent_complete']} complete blind readings. "
                      + ("This applies only to the frozen manuscript." if outcome["verdict"] == "pass"
                         else "Withhold storytelling sign-off regardless of section scores."), ""]
    if plan["schema"] >= 6:
        brief = read(deep/"strategy.json")
        if plan["schema"] < 7:
            lines[7:7] = ["## Scientific direction", "",
                          "[Which paper should we write?](POSITIONING.md) · "+brief["choice"]+" — "+
                          audit.safe(brief["reason"]), ""]
    if plan["schema"]>=7:
        pitches = read(deep/"theses.json")
        eligible = eligible_theses(deep, plan, decisions)
        last = priorities.index("",2)
        lines[7:7] = ["## Editorial safeguards", "", *priorities[last+1:]]
        priorities_for_author = list(priorities[2:last+1])
        if plan.get("dispatch_version",0)>=4:
            report_names = {prefix:REPORTS[skill] for skill,prefix in SKILL_PREFIX_MAP.items()}
            for i, item in enumerate(read(deep/"priorities.json")["top"]):
                key = item["id"]
                source = next(tag for tag,row in results.items() if key in row.get("checks",{}))
                target = cards[key]["fields"]["Target"]
                claims = [cid for cid,claim in matrix["claims"].items() if key in claim["cards"]]
                note = " · [Claims](claims.md) " + ", ".join(claims) if claims else ""
                priorities_for_author[i] += (f" · {report_names[key.split('-')[0]]} · {safe(target)}"
                                              f" · [Check](inbox/{source}.json)" + note)
            priorities_for_author += ["Review only. Check current author dispositions in the specialist reports "
                                      "and run the revision checks before release.", ""]
        author = position.decision_brief(brief,pitches,eligible,priorities_for_author,outcome,decisions)
        issues = objections.render(results, decisions, matrix.get("objections", {}))
        notice = []
        if issues:
            n = len(objections.open_items(decisions))
            notice = [f"**{n} unresolved scientific objections** · [Findings and dispositions](#scientific-objections)", ""]
            lines[7:7] = issues
        lines[2:2] = [*author[:2], *notice, *headline, *author[2:]]
    else:
        lines[7:7] = [*headline, *priorities]
    for row in ledger:
        src=plan["blocks"][row["ids"][0]]["tier"]
        card=row.get("card")
        verdict="keep in place" if not card else card+" "+decisions[card]["verdict"]
        verdict += _source_warning(row, withheld_sources)
        blocked=[key for key in row["ids"] if decisions["placement:"+key]["verdict"]!="pass"]
        if blocked:
            verdict+=" (disputed)"
        lines.append("| "+" | ".join([safe(row["claim"]),src,row["to"],row["status"],verdict])+" |")
    lines.extend(["","## Unresolved and rejected checks",""])
    for key,v in decisions.items():
        if v["verdict"]!="pass":
            lines.append(f"- {key} ({v['verdict']}) — {safe(v['reason'])}")
    lines.extend(["","## Review evidence","","| Assignment | Exposure | Result |","|---|---|---|"])
    for key,r in results.items():
        lines.append(f"| [{key}](inbox/{key}.json) | {r['exposure']} | {safe(r['summary'])} |")
    lines.extend(["","[Claim matrix](claims.md) · [Placement ledger](placements.json) · [Frozen source list and assignments](plan.json)",""])
    emit(deep/"SUMMARY.md", "\n".join(lines))
    placement_brief(deep, plan, ledger, decisions, cards, emit, withheld_sources=withheld_sources)


def _source_warning(item, withheld_sources):
    """Placement can pass even if the source also contains an unsupported finding."""
    ids = sorted({cid for block in item["ids"] for cid in withheld_sources.get(block, [])})
    return " · **Withheld in source** — " + ", ".join(ids) if ids else ""


def disputed_placement(item, decisions):
    return any(decisions["placement:" + key]["verdict"] != "pass" for key in item["ids"])


def placement_brief(deep, plan, rows, decisions, cards, emit=None, *, withheld_sources=None):
    """Report reviewed placements, separately from later approvals or completed edits."""
    emit = emit or publish_once
    totals = collections.Counter()
    moves, blocked, protections = [], [], []

    cell = audit.safe
    for item in rows:
        src = plan["blocks"][item["ids"][0]]["tier"]
        dst = item["to"]
        card = item.get("card")
        warning = _source_warning(item, withheld_sources or {})
        description = cell(item["claim"]) + warning
        if warning:
            protections.append(f"- {', '.join(item['ids'])}{warning}. Check [claim eligibility](claims.md) before reuse.")
        disputed = disputed_placement(item, decisions)
        for key in ("context_blocks", "excluded_claims"):
            for ident, reason in item.get(key, {}).items():
                protections.append(f"- {card} · {key.replace('_', ' ')} · {ident} — {audit.safe(reason)}")
        if item["protected"]:
            protections.append(f"- {description} — {cell(item.get('qualifier') or 'Keep the limitation visible.')}")
        if disputed or (card and card not in cards):
            label = decisions[card]["verdict"] if card and card not in cards else "disputed"
            blocked.append(f"- {card or 'Keep'} ({label}) — {description}")
            continue
        totals[src,dst] += 1
        if card:
            moves.append(f"| {card} | {src} → {dst} | {description} | {cell(item['target'])} | {cell(item['cost'])} |")
    lines = ["# Where the evidence belongs", "",
             "Independent review of proposed placements. Each entry counts a decision about one or more source blocks. "
             "The diagonal counts keeps. Keeping a passage in place does not endorse all its claims. "
             "Author approval and completed edits are recorded separately.", "",
             "| From / to | Main | Supplement | Archive |", "|---|---:|---:|---:|"]
    for source in TIERS:
        lines.append("| " + source.title() + " | " + " | ".join(str(totals[source,t]) for t in TIERS) + " |")
    for tier in TIERS:
        if not any(f["role"]==tier for f in plan["sources"]):
            lines.extend(["", f"No {tier} source was reviewed."])
    lines += ["","## Verified proposals","",
              "| Card | Move | Finding | Destination | Space |","|---|---|---|---|---|", *moves]
    if not moves:
        lines.extend(["","No verified transfers."])
    lines += ["","## Qualifications to preserve","",*(protections or ["None flagged."]),
              "","## Proposals withheld or disputed","",*(blocked or ["None."]),
              "","[Full alternatives and sources](placements.json) · [Review evidence](SUMMARY.md)",""]
    emit(deep/"PLACEMENT.md", "\n".join(lines))


def publish_once(output, body):
    if output.exists():
        require(not output.is_symlink() and read_text_utf8(output)==body, f"Edited review output: {output.name}")
    else:
        put(output, body)


def publish_review_files(deep, generated, sealed, report_hashes):
    """Write a recoverable, single-writer report set and commit the final seal last."""
    # The plan is stable across publication retries. File locks die with a crashed process.
    with (deep/"plan.json").open("rb") as lock:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBRLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(not (deep/"final.json").exists(), "Already closed. Run review-finish --check.")
        journal = deep/".pending-publication.json"
        previous = {}
        if journal.exists():
            record = read(journal)
            require(record.get("plan") == sealed["plan"] and isinstance(record.get("outputs"), dict)
                    and set(record["outputs"]) == {p.name for p in generated},
                    "Unknown publication record. Preserve it and reconcile before retrying.")
            previous = record["outputs"]
        expected = {p.name: hashlib.sha256(body.replace("\n", os.linesep).encode()).hexdigest()
                    for p, body in generated.items()}
        stale = []
        for output in generated:
            require(not output.is_symlink(), f"Linked review output: {output.name}")
            if output.exists():
                existing = sha256_file(output)
                if existing != expected[output.name]:
                    require(existing == previous.get(output.name),
                            f"Edited review output: {output.name}. Preserve and reconcile it before retrying.")
                    stale.append(output)
        if stale:
            # Preserve prior generated pages. Never overwrite an unrecognised edit.
            backup = Path(tempfile.mkdtemp(prefix=".interrupted-review-", dir=deep))
            for output in stale:
                target = backup/output.name
                output.rename(target)
                require(not target.is_symlink() and sha256_file(target) == previous[output.name],
                        f"Concurrent edit during recovery. Reconcile {target}.")
        if journal.exists():
            journal.unlink()
        put(journal, dict(plan=sealed["plan"], outputs=expected))
        for output, body in generated.items():
            publish_once(output, body)
        for output in generated:
            require(not output.is_symlink() and sha256_file(output) == expected[output.name],
                    f"Review output changed during publication: {output.name}")
        for key in ("strategy", "priorities"):
            if key in sealed:
                require(digest(read(deep/(key+".json"))) == sealed[key],
                        f"{key}.json changed during publication. Retry review-finish.")
        # Do not publish a stale pass if an input changed during rendering.
        # On Windows another descriptor cannot reread the locked plan byte.
        # Read through the lock and check that its path still names that file.
        lock.seek(0)
        raw = lock.read()
        require(not (deep/"plan.json").is_symlink() and
                os.path.samestat((deep/"plan.json").stat(), os.fstat(lock.fileno())) and
                hashlib.sha256(raw).hexdigest() == sealed["plan"] == read_text_utf8(deep/"plan.sha256").strip(),
                "Plan changed during publication.")
        current = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=no_duplicates)
        for src in current["sources"]:
            path = Path(src["path"])
            require(path.is_file() and not path.is_symlink() and sha256_file(path) == src["sha256"],
                    f"Frozen input changed during publication: {path}")
        require(verify_wave_chain(deep, current, sealed["plan"]) == sealed["wave8"] and
                report_snapshot(deep.parent, current) == report_hashes,
                "Review or specialist reports changed during publication. Retry review-finish.")
        sealed.update(expected)
        put(deep/"final.json", sealed)
        journal.unlink()


def review_outputs(plan):
    outputs = ["SUMMARY.md", "PLACEMENT.md"]
    if plan["schema"] >= 6:
        outputs.append("POSITIONING.md")
    if "sections" in plan:
        outputs.append("CLARITY.md")
    if plan["schema"] >= 2:
        outputs.extend(["claims.md", "COMPETITION.md"])
    if plan["schema"] >= 3:
        outputs.append("COMPREHENSION.md")
    if plan["schema"] >= 4:
        outputs.append("CONTRIBUTION.md")
    return outputs


def report_snapshot(folder, plan):
    hashes = {}
    folder = report_folder(folder, plan)
    for skill in plan["skills"]:
        path = folder / REPORTS[skill]
        require(path.is_file() and not path.is_symlink(), f"Missing or linked report: {path}")
        hashes[skill] = sha256_file(path)
    return hashes


def verify_wave_chain(deep, plan, plan_hash):
    """Check recorded seals without rerunning scientific decisions under newer rules."""
    expected = {j["id"]+".json" for j in plan["jobs"]}
    require({p.name for p in (deep/"inbox").glob("*.json")} == expected,
            "Review receipts missing or unexpected.")
    gate, prior = plan_hash, {}
    schema = plan["schema"]
    if schema >= 3:
        inputs = [plan_hash, read(deep/"story.json")]
        if schema >= 4:
            inputs.append(read(deep/"advance.json"))
        gate = prior["story"] = digest(inputs)
    for wave in range(1,9):
        records = []
        for job in plan["jobs"]:
            if job["wave"] == wave:
                row = read(deep/"inbox"/(job["id"]+".json"))
                require(row["id"] == job["id"] and row["gate"] == gate,
                        f"Receipt gate changed: {job['id']}")
                records.append(row)
        if wave == 6 and schema >= 4:
            prior["hierarchy"] = digest(read(deep/"hierarchy.json"))
        if wave == 7:
            keys = ["placements"]
            if schema >= 2:
                keys.extend(["claims", "architectures"])
            else:
                require(not (deep/"claims.md").is_symlink(), "Linked claim matrix.")
                prior["claims"] = sha256_file(deep/"claims.md")
            if schema >= 4:
                keys.append("presentation")
            if schema >= 6:
                keys.append("theses")
            if "sections" in plan:
                keys.append("clarity")
            prior.update({key:digest(read(deep/(key+".json"))) for key in keys})
            if plan.get("shorter_version"):
                require(not (deep/"SHORTER.md").is_symlink(), "Linked shorter summary.")
                prior["shorter"] = sha256_file(deep/"SHORTER.md")
            drafts = report_folder(deep/"drafts", plan, final=False)
            prior["drafts"] = {}
            for skill in plan["skills"]:
                path = drafts/REPORTS[skill]
                require(not path.is_symlink(), "Linked draft report.")
                prior["drafts"][skill] = sha256_file(path)
        prior[str(wave)] = digest(records)
        path = deep/f"wave-{wave}.json"
        require(read(path)["digests"] == prior, f"Wave {wave} changed after sign-off.")
        gate = sha256_file(path)
    return gate


def historical_record(deep, plan):
    """Read-only digest verification. No current eligibility, authorisation or advice."""
    record = read(deep/"final.json")
    version = plan.get("dispatch_version", 0)
    require(version in (0, 2, 3), "Unknown historical dispatch version.")
    folder = report_folder(deep.parent, plan)
    sha = sha256_file(deep/"plan.json")
    require(record["plan"] == sha and verify_wave_chain(deep, plan, sha) == record["wave8"],
            "Historical review seals changed.")
    for key, since in (("priorities", 5), ("strategy", 6)):
        if plan["schema"] >= since:
            require(digest(read(deep/(key+".json"))) == record[key], f"Historical {key} changed.")
    for name in review_outputs(plan):
        path = deep/name
        require(path.is_file() and not path.is_symlink() and sha256_file(path) == record[name],
                f"Historical output missing or changed: {name}")
    reports = {}
    for skill in plan["skills"]:
        path = folder/REPORTS[skill]
        require(path.is_file() and not path.is_symlink(), f"Missing or linked report: {path}")
        text = read_text_utf8(path)
        if version in (2, 3):
            # 0.22 and 0.23 excluded only live Status fields. Do not retry mismatched
            # digests using the older, broader exclusion.
            lines = text.splitlines(keepends=True)
            parsed = parse_report(path, _text=text)
            require("status_lines" in parsed, f"Historical report cannot be parsed safely: {path.name}")
            for n in parsed["status_lines"]:
                lines[n-1] = re.sub(r"^- [*][*]Status:[*][*][^\n]*$", "", lines[n-1])
            text = "".join(lines)
        else:
            text = re.sub(r"(?m)^- [*][*]Status:[*][*][^\n]*$", "", text)
        reports[skill] = digest(text)
    require(record["reports"] == reports, "Historical reports changed since sign-off.")
    limits = ["Digest check only. No current approval or eligibility for edits.",
              "Draft-to-final scientific coverage and later safeguards were not established.",
              "Review dispositions and unsealed decision metadata separately."]
    if folder != deep.parent and not (folder/"manifest.json").is_file():
        limits.append("Archive predates manifests. Only the sealed report set was checked in that round.")
    if version == 3:
        limits.append("Dispatch 3 predates mandatory scientific objection handoff. Recheck unresolved findings.")
    if not version:
        limits.append("Old seals excluded all Status-like lines, including fenced examples.")
    return dict(run=plan["run"], state="historical", historical_only=True, archived=folder!=deep.parent,
                schema=plan["schema"], dispatch_version=version, checked_reports=len(reports),
                limitations=limits)


def close(deep, plan, check_only, *, historical=False):
    if historical and check_only and plan.get("dispatch_version", 0) < 4:
        return historical_record(deep, plan)
    check_only = check_only or (deep/"final.json").exists()
    folder = report_folder(deep.parent, plan)
    require(check_only or folder == deep.parent, "Archived reports cannot receive a new approval.")
    snapshot = report_snapshot(deep.parent, plan)
    results, ledger, decisions, cards = checked_reports(deep, plan)
    # User triage may change the Status field after sign-off.
    from ms_reports import report_seal_text
    approved_content = {skill: digest(report_seal_text(folder/REPORTS[skill]))
                        for skill in plan["skills"]}
    require(snapshot == report_snapshot(deep.parent, plan), "Reports changed during verification.")
    sealed = dict(reports=approved_content, plan=sha256_file(deep/"plan.json"),
                  unresolved_objections=objections.open_items(decisions),
                  wave8=sha256_file(deep/"wave-8.json"))
    generated = {}
    priorities = []
    if plan["schema"] >= 5:
        data = read(deep/"priorities.json")
        priorities = audit.editorial(data, cards, decisions, REC_ID_RE)
        sealed["priorities"] = digest(data)
        sealed["coherent"] = data["coherent"]
    if plan["schema"] >= 6:
        pitches = read(deep/"theses.json")
        strategy = read(deep/"strategy.json")
        options = eligible_theses(deep, plan, decisions)
        position.advise(strategy, options)
        if plan["schema"]>=7:
            position.decision_brief(strategy,pitches,options,[],storytelling(deep,plan,results,decisions),decisions)
        matrix = read(deep/"claims.json")["claims"]
        if plan["schema"] >= 7:
            ineligible = audit.ineligible_claims(matrix, decisions)
            validated = [cid for cid in matrix if cid not in ineligible]
        else:
            validated = [cid for cid in matrix if decisions["claim:"+cid]["verdict"]=="pass" and
                         decisions.get("challenge:"+cid, {"verdict":"pass"})["verdict"]=="pass"]
        sealed.update(strategy=digest(strategy), direction=strategy["choice"], eligible=options,
                      verified_claims=validated)
        if not check_only:
            generated[deep/"POSITIONING.md"] = position.render(
                pitches, strategy, decisions, results, options,
                ineligible=ineligible if plan["schema"] >= 7 else ())
    if not check_only:
        publish_summary(deep, plan, results, ledger, decisions, cards, priorities, generated.__setitem__)
    outputs = review_outputs(plan)
    if plan["schema"] >= 3:
        sealed["comprehension"] = storytelling(deep, plan, results, decisions)
    if check_only:
        for name in outputs:
            target = deep/name
            require(target.is_file() and not target.is_symlink(), f"Missing review output: {name}")
            sealed[name] = sha256_file(target)
        require(read(deep/"final.json")==sealed, "Review changed since final approval.")
    else:
        require(set(generated) == {deep/name for name in outputs}, "Incomplete generated report set.")
        publish_review_files(deep, generated, sealed, snapshot)
    stats = collections.Counter({f"{a} to {b}":0 for a in TIERS for b in TIERS if a!=b})
    for r in ledger:
        src = plan["blocks"][r["ids"][0]]["tier"]
        if r.get("card") in cards:
            stats[f"{src} to {r['to']}"] += 1
        elif r.get("card"):
            stats["excluded proposals"] += 1
        elif disputed_placement(r, decisions):
            stats["disputed keeps"] += 1
        else:
            stats["kept"] += 1
    return dict(workers=plan["workers"],jobs=len(results),cards=len(cards),placement_groups=len(ledger),
                archived=folder!=deep.parent,
                comprehension=sealed.get("comprehension"),coherent=sealed.get("coherent"),
                direction=sealed.get("direction"),eligible_theses=sealed.get("eligible"),
                clarity=ms_clarity.counts(plan,decisions) if "sections" in plan else None,
                placement_summary=stats,exposure=collections.Counter(r["exposure"] for r in results.values()),
                unresolved_objections=sealed["unresolved_objections"],
                scientific_reasons={k:v["reason"] for k,v in decisions.items()
                                    if k.startswith(("claim:", "challenge:")) and v["verdict"] != "pass"},
                unresolved=[k for k,v in decisions.items() if v["verdict"]=="hold"],
                dropped=[k for k,v in decisions.items() if v["verdict"]=="drop"])


def receipts(deep, plan, path, before=None):
    """Check proposed edits against cited destinations. This command never edits a manuscript."""
    from ms_reports import card_status

    close(deep,plan,True)
    # Re-read live triage for every dependency, not just the pruning report.
    # checked_reports also resolves an archived review through report_folder.
    _, rows, decisions, cards = checked_reports(deep, plan)
    rejected = {key for key, c in cards.items() if card_status(c["fields"])=="rejected"}
    final=read(deep/"final.json")
    require(final["plan"] == sha256_file(deep/"plan.json"), "Review plan changed.")
    require(final["wave8"]==sha256_file(deep/"wave-8.json"), "Incomplete review.")
    receipt = read(path) if path is not None else {}
    require(isinstance(receipt,dict), "Expected a receipt object.")
    moved={row["card"]:row for row in rows if row.get("card") and decisions[row["card"]]["verdict"]=="pass"}
    require(set(receipt)==set(moved), "Each verified move needs an applied, rejected or deferred receipt. "
            f"Missing {sorted(moved.keys()-receipt.keys())}, unexpected {sorted(receipt.keys()-moved.keys())}.")
    paths = ms_transfers.transfer_paths(plan)
    # Archive evidence is append-only. A prior CUT ID can recur in a later run.
    records = []
    sizes = {Path(f["path"]):f for f in plan["sources"] if f["role"]=="archive"}
    for p in paths["archive"]:
        require(not p.is_symlink(), "Refusing a linked archive.")
        if p in sizes:
            src = sizes[p]
            content = p.read_bytes()
            require(hashlib.sha256(content[:src["size"]]).hexdigest()==src["sha256"],
                    f"Archive history changed: {p}")
            records.append(ms_transfers.archive_records(content[src["size"]:].decode("utf-8-sig"),
                                                        content[:src["size"]].decode("utf-8-sig")))
        elif p.is_file():
            records.append(ms_transfers.archive_records(read_text_utf8(p)))
    for card, rec in receipt.items():
        require(isinstance(rec,dict) and nonempty(rec.get("reason")), f"{card}: missing receipt reason")
        require(rec.get("state") in ("applied","rejected","deferred"), f"{card}: invalid receipt state")
        require(rec["state"]!="applied" or card not in rejected, f"{card}: rejected move marked applied")
    log_checks = ms_transfers.implementation_checks(cards,receipt)
    retired = set()
    root = deep.parent/"regression"
    require(not root.is_symlink(), "Refusing linked regression directory.")
    if root.exists():
        # Reassess using the sealed evidence even after editing. position-check itself
        # deliberately expects the manuscript to be unchanged before comparison.
        import ms_regression

        comparison = ms_regression.load(root,"plan.json")
        require(comparison["run"]==deep.parent.name, "Wrong comparison run.")
        if "position" in comparison:
            direction = ms_regression.scientific_direction(root,comparison)
            if direction.get("retired"):
                retired.update(direction["retired"])
                applied = {key for key, rec in receipt.items() if rec["state"]=="applied"}
                for prerequisites in log_checks.values():
                    applied.update(prerequisites)
                ms_transfers.check_retired(read(deep/"claims.json")["claims"],direction["retired"],
                                           applied,plan["schema"])
    old = ms_transfers.snapshot(before,plan) if before else {}
    proposed = {r["card"]:r for r in rows if r.get("card")}
    claims = read(deep/"claims.json")["claims"] if plan["schema"] >= 7 else None
    inspect = ms_transfers.check_withheld(plan, proposed, receipt, paths, records, old,
                                          claims=claims, verified=set(final.get("verified_claims", []))-retired,
                                          log_checks=log_checks)
    used = {}
    for card, r in moved.items():
        rec=receipt[card]
        if rec["state"]!="applied":
            continue
        if plan["schema"]>=7:
            audit.fields(rec, ("meaning",), card+" verify source, endpoint, denominator and direction")
        terms=rec.get("anchors")
        require(isinstance(terms,list) and terms and all(nonempty(t) for t in terms),
                f"{card}: missing destination anchors")
        require(len(set(terms)) == len(terms), f"{card}: repeated destination anchor")
        if plan["schema"] >= 5:
            require(before, "Supply the Gate 1 snapshot via --before for applied transfers.")
            files = ms_transfers.verify(plan,r,rec,old,inspect,used)
        else:
            files = [] if r["to"]=="archive" else [
                read_text_utf8(p) for p in paths[r["to"]] if p.is_file() and not p.is_symlink()]
        homes = [i for i, (blocks, _) in enumerate(records) if card in blocks]
        restorations = [(i, tier) for i, (_, restored) in enumerate(records)
                        for key, tier in restored if key == card]
        require(len(homes) <= int(r["to"]=="archive"), f"{card}: conflicting archive disposition")
        if plan["blocks"][r["ids"][0]]["tier"] != "archive":
            require(not restorations, f"{card}: unexpected restoration entry")
        if r["to"]=="archive":
            entries = records
            if plan["schema"]>=5:
                dst = ms_transfers.destination(plan,r)
                entries = [records[paths["archive"].index(dst)]]
            files = [body for blocks, _ in entries for body in blocks.get(card,[])]
        require(any(all(t in body for t in terms) for body in files), f"{card}: destination missing text")
        if r["to"]=="archive":
            for key in r["ids"]:
                fid, span=key.split(".")
                first,last=map(int,span.split("-"))
                def match(body):
                    lines=body.splitlines()
                    return any(digest("\n".join(lines[i:i+last-first+1]))==plan["blocks"][key]["digest"]
                               for i in range(len(lines)-last+first))
                require(any(match(body) for body in files), f"{card}: missing verbatim archive block {key}")
        if r["protected"] and plan["schema"]<5:
            require(nonempty(rec.get("qualifier")) and rec["qualifier"] in read_text_utf8(paths["main"][0]),
                    f"{card}: missing main-text qualification")
        if plan["blocks"][r["ids"][0]]["tier"]=="archive":
            logs = records
            if plan["schema"] >= 5:
                ids = {key.split(".")[0] for key in r["ids"]}
                origins = [i for i,src in enumerate(f for f in plan["sources"] if f["role"]=="archive")
                           if src["id"] in ids]
                require(all(i in origins and tier == r["to"] for i, tier in restorations),
                        f"{card}: conflicting archive restoration entry")
                logs = [records[i] for i in origins]
            recorded = [(card, r["to"]) in restored for _, restored in logs]
            require(recorded and (all(recorded) if plan["schema"] >= 5 else any(recorded)),
                    f"{card}: missing archive restoration entry")
    result = dict(checked=len(receipt),states=collections.Counter(x["state"] for x in receipt.values()))
    warnings = []
    if inspect:
        result["diff_audit"] = inspect
        warnings.append("Check the flagged source and destination changes in the diff audit.")
    if log_checks:
        result["implementation_log_checks"] = log_checks
        warnings.append("Verify prerequisites without transfer receipts in the implementation log.")
    if plan["schema"]>=7:
        main = paths["main"][0]
        require(main.is_file() and not main.is_symlink(), "Missing or linked article.")
        missing = ms_transfers.protection_status(rows,read_text_utf8(main))
        require("unqualified" not in missing.values(), "Restore a protected main-text qualifier.")
        if missing:
            result["unresolved"] = missing
            warnings.append("Withhold until claim withdrawals are audited in regression.")
    if warnings:
        result["warning"] = " ".join(warnings)
    return result


def run(args):
    try:
        deep=location(args.reports_dir)
        cmd=args.command
        if cmd=="review-plan":
            plan=create(args,deep)
            from ms_regression import suggested, FRESH
            result=dict(plan=str(deep/"plan.json"),workers=plan["workers"],parallel=plan["parallel"],
                        separate_revision_estimate=dict(comparison_readers=suggested(plan["workers"]),
                            fresh_retests_per_round=len(FRESH), independent_auditors_per_round=1,
                            authorised=False),
                        assignments=plan["allocation"],skills=plan["skills"],blocks=len(plan["blocks"]),
                        reading_load=plan["reading_load"],
                        sections=plan["sections"], whole_readers=story.readers(plan),
                        opening_readers=contribution.openings(plan),
                        next_step="Prepare deep/story.json and deep/advance.json before dispatch. See contribution.md.")
        else:
            # After normal archival, manuscripts may have evolved. Verify the
            # historical record and report source drift without reopening it.
            replay = cmd=="review-status" or (cmd=="review-finish" and args.check)
            archived = False
            if replay and (deep/"final.json").is_file():
                plan = load_plan(deep, live=False)
                archived = report_folder(deep.parent, plan) != deep.parent
            if not archived:
                plan = load_plan(deep,live=cmd!="review-receipts")
            if cmd=="review-advance":
                require(plan.get("dispatch_version", 0) >= 4, "Preserve the historical plan and start a fresh review.")
                gates(deep,plan,advance=True)
                result=status(deep,plan)
            elif cmd=="review-status":
                result=status(deep,plan)
            elif cmd=="review-receipts":
                result=receipts(deep,plan,Path(args.receipts),args.before)
            else:
                result=close(deep,plan,args.check,historical=args.check)
            if archived:
                changed = []
                for item in plan["sources"]:
                    src = Path(item["path"])
                    try:
                        if not src.is_file() or src.is_symlink() or sha256_file(src)!=item["sha256"]:
                            changed.append(item["id"])
                    except OSError:
                        changed.append(item["id"])
                result.update(archived=True, changed_or_missing_sources=changed)
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    except (ValueError, KeyError, TypeError, IndexError, RuntimeError, AttributeError, OSError) as exc:
        print(f"ERROR: {exc}",file=sys.stderr)
        return 1


def register(parser):
    for cmd,info in (
        ("review-plan","Freeze sources and allocate a fixed review worker budget."),
        ("review-status","Return the next batch of missing worker responses for this wave."),
        ("review-advance","Validate responses and seal one wave before releasing the next."),
        ("review-finish","Check coverage, adjudication, transfers and final specialist reports."),
        ("review-receipts","Check transfer receipts against the edited files.")):
        p=parser.add_parser(cmd,help=info)
        p.add_argument("--reports-dir",required=True)
        if cmd=="review-plan":
            p.add_argument("--draft",required=True)
            p.add_argument("--review-only",action="store_true",help="Limit this run to review reports.")
            p.add_argument("--venue",required=True)
            p.add_argument("--workers",type=int,required=True)
            p.add_argument("--parallel",type=int,default=8)
            p.add_argument("--preset",choices=list(PRESETS),default="all")
            arch=p.add_mutually_exclusive_group()
            arch.add_argument("--archive", action="append",default=[])
            arch.add_argument("--no-archive",action="store_true",help="Exclude archive files from this scope.")
            for name in ("supp","evidence","external"):
                p.add_argument("--"+name,action="append",default=[])
            p.add_argument("--tool",action="store_true")
        if cmd=="review-finish":
            p.add_argument("--check",action="store_true",help="Require existing approval before synthesis.")
        if cmd=="review-receipts":
            p.add_argument("--receipts",required=True)
            p.add_argument("--before",help="Gate 1 snapshot of all affected sources and destinations")
        p.set_defaults(func=run)
