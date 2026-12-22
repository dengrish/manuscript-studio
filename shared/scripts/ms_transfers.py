"""Schema 5+ transfer proofs. Verify scoped changes against the approved snapshot."""
from pathlib import Path
import re

from ms_adjudication import require, text
from ms_clarity import _DISPLAY, _LABEL, relevant
from ms_core import _destination_end, load_snapshot_manifest, read_text_utf8, scan_markdown, sha256_file


def _words(value):
    return " ".join(value.split())


def check_anchors(row):
    claim, caveat = row.get("claim_anchor"), row.get("qualifier")
    require(text(claim) and text(caveat) and len(claim.split()) >= 2 and len(caveat.split()) >= 2
            and _words(claim) not in _words(caveat) and _words(caveat) not in _words(claim),
            "Specify separate main claim and qualifier quotes for protected evidence.")


def _level(line):
    """Markdown headings and the conventional manuscript labels recognized by clarity."""
    if line.is_opaque or line.text.startswith(("    ", "\t")):
        return 0
    if line.heading_level:
        return line.heading_level
    raw = line.prose_text.strip()
    label = raw.strip("*_ ").rstrip(":").strip()
    if _LABEL.fullmatch(label):
        return 1
    display = _DISPLAY.match(label)
    if display and (raw.startswith(("**", "__")) or re.match(r"\s*[.|:—–-]", label[display.end():])):
        return 2
    return 0


def _without_link_targets(raw):
    """Keep the text of inline links, excluding destinations and their optional titles."""
    parts, start = [], 0
    for target in re.finditer(r"\]\(", raw):
        if target.start() < start:
            continue
        end = _destination_end(raw, target.start()+1)
        if end > 0:
            parts.append(raw[start:target.start()+1])
            start = end
    return "".join(parts) + raw[start:]


def visible_paragraphs(main):
    """Normalize soft wraps, keeping separate headings, list items and table rows apart."""
    lines = scan_markdown(main)[0]
    active = {l.lineno for l in relevant(lines) if not l.is_opaque}
    parts, current = [], []
    for line in lines:
        value = _without_link_targets(line.prose_text).strip() if line.lineno in active else ""
        alone = (_level(line) or value.startswith("|") or value.endswith("|")
                 or re.fullmatch(r"=+|-+|(?:[*_-]\s*){3,}", value))
        start = (re.match(r"(?:[-+*]|[0-9]{1,9}[.)])(?:\s|$)|>", value)
                 or re.match(r"\s*<(?:li|p|h[1-6])\b", line.clean_text, re.I))
        if current and (not value or alone or start):
            parts.append(_words(" ".join(current)))
            current.clear()
        if value:
            if alone:
                parts.append(_words(value))
            else:
                current.append(value)
    if current:
        parts.append(_words(" ".join(current)))
    return parts


def protection_status(rows, main):
    """Check all kept and moved findings, including unapproved or declined transfers."""
    paragraphs = visible_paragraphs(main)
    missing = {}
    for row in rows:
        if row["protected"]:
            check_anchors(row)
            claim, caveat = (_words(row[k]) for k in ("claim_anchor","qualifier"))
            hits = [p for p in paragraphs if claim in p]
            if not hits or not all(caveat in p for p in hits):
                missing[row["ids"][0]] = "unqualified" if hits else "absent"
    return missing


def destination(plan, row):
    files = {f["id"]:Path(f["path"]) for f in plan["sources"] if f["role"] == row["to"]}
    if not files and row["to"] in ("archive","supplement"):
        name = "SHELVED_RESULTS.md" if row["to"]=="archive" else "SUPPLEMENTARY.md"
        files["new-"+row["to"]] = Path(plan["sources"][0]["path"]).parent/name
    require(text(row.get("destination")) and row["destination"] in files,
            f"{row['card']}: freeze the destination file ID.")
    if row["to"] != "archive":
        require(text(row.get("heading")), "Specify the destination heading or @opening.")
    if row["protected"] and plan.get("schema",1)>=7:
        check_anchors(row)
    elif row["protected"]:
        claim = row.get("claim_anchor")
        require(text(claim) and len(claim.split()) >= 2 and len(row["qualifier"].split()) >= 2
                and claim not in row["qualifier"], "Specify separate claim and qualifier quotes.")
    return files[row["destination"]]


def snapshot(folder, plan):
    require(folder, "Supply the Gate 1 snapshot via --before for applied transfers.")
    root = Path(folder).resolve(strict=True)
    frozen = {Path(s["path"]):s["sha256"] for s in plan["sources"] if s["role"] in ("main","supplement","archive")}
    old = {}
    for entry in load_snapshot_manifest(root)["files"]:
        path = Path(entry["original_path"])
        require(path not in old, "Repeated snapshot entry.")
        if path not in frozen:
            if not entry["existed"]:
                old[path] = ""
            continue
        require(entry["existed"], f"Missing pre-edit source: {path}")
        saved = root / entry["backup_rel"]
        require(saved.is_file() and not saved.is_symlink() and saved.resolve().parent == root/"files"
                and sha256_file(saved)==entry["sha256"]==frozen[path],
                f"Snapshot disagrees with frozen source: {path}")
        old[path] = read_text_utf8(saved)
    return old


def _visible_lines(lines):
    active = {line.lineno for line in relevant(lines)}
    # A transfer may be code or an equation. A required qualification must be prose.
    return [line.prose_text if line.lineno in active else "" for line in lines]


def section(body, heading):
    lines = scan_markdown(body)[0]
    visible = _visible_lines(lines)
    if heading == "@opening":
        start = -1
    else:
        starts = [i for i,line in enumerate(lines) if _level(line) and visible[i].strip()==heading]
        require(len(starts)==1, "Specify a unique destination heading.")
        start = starts[0]
    level = _level(lines[start]) if start >= 0 else 0
    kept = []
    for i in range(start+1, len(lines)):
        depth = _level(lines[i])
        if depth and (not level or depth <= level):
            break
        kept.append(visible[i])
    return "\n".join(kept)


def _block(original, key):
    a,b = map(int,key.split(".")[1].split("-"))
    return _words(" ".join(original.splitlines()[a-1:b]))


def verify(plan, row, rec, old, inspect=None):
    card = row["card"]
    dst = destination(plan,row)
    require(dst in old and dst.is_file() and not dst.is_symlink(), f"{card}: unsnapshotted or linked destination")
    files = {s["id"]:Path(s["path"]) for s in plan["sources"]}
    role = plan["blocks"][row["ids"][0]]["tier"]
    action = rec.get("source_action")
    if role=="archive":
        require(action=="restored", f"{card}: leave the original archive intact")
    else:
        require(action in ("removed","summarized"), f"{card}: specify the source disposition")
        for key in row["ids"]:
            path = files[key.split(".")[0]]
            require(path in old and path.is_file() and not path.is_symlink(), f"{card}: missing source snapshot")
            block = _block(old[path], key)
            live = read_text_utf8(path)
            remaining = _words(live).count(block)
            require(remaining < _words(old[path]).count(block), f"{card}: source still present at {key}")
            if remaining:
                review = rec.get("source_review")
                require(isinstance(review, dict) and text(review.get(key)),
                        f"{card}: ambiguous repeated source block {key}. Trace the removed and retained copies "
                        f"in source_review['{key}'] for independent diff audit.")
                if inspect is not None:
                    inspect.setdefault(card, []).append(
                        f"{key} has {remaining} matching copies left. Verify the source review: {review[key]}")
            if action=="summarized":
                summary = rec.get("summary")
                require(text(summary) and len(summary.split()) >= 2
                        and any(_words(summary) in p for p in visible_paragraphs(live))
                        and not any(_words(summary) in p for p in visible_paragraphs(old[path])),
                        f"{card}: verify the new visible source summary")
    if row["protected"]:
        main = read_text_utf8(files["F1"])
        require(rec.get("qualifier")==row["qualifier"] and not protection_status([row],main),
                f"{card}: retain the reviewed qualifier with its claim")
    if row["to"]=="archive":
        return [read_text_utf8(dst)[len(old[dst]):]]
    after = section(read_text_utf8(dst),row["heading"])
    terms = rec["anchors"]
    changed = {_words(line) for line in after.splitlines()}
    previous = {_words(line) for line in _visible_lines(scan_markdown(old[dst])[0])}
    require(all(t in after for t in terms) and any(
            _words(t) in changed and _words(t) not in previous and len(t.split()) >= 2 for t in terms),
            f"{card}: include a new complete destination line in the approved section")
    return [after]


def implementation_checks(cards, receipts):
    """Trace through ordinary cards too. Only transfer cards have implementation receipts."""
    from ms_reports import parse_dependencies

    check_log = {}
    for card, rec in receipts.items():
        if rec["state"] != "applied":
            continue
        pending, seen = [card], set()
        while pending:
            key = pending.pop()
            if key in seen:
                continue
            seen.add(key)
            require(key in cards, f"{card}: missing prerequisite {key}")
            if key in receipts:
                require(receipts[key]["state"]=="applied",
                        f"{card}: prerequisite {key} has a {receipts[key]['state']} receipt")
            pending.extend(parse_dependencies(cards[key]["fields"]["Depends On"]))
        external = seen - receipts.keys()
        if external:
            check_log[card] = sorted(external)
    return check_log


def check_retired(claims, retired, applied, schema=7):
    """No implemented card or prerequisite may affirm a claim retired at Gate 2."""
    from ms_adjudication import adverse_closure

    # The reassessment already propagates through the plan's graph (including
    # schema 6 manual dependencies). Recheck the sealed claim matrix for schema 7.
    affected = adverse_closure(claims, retired) if schema >= 7 else set(retired)
    for cid in sorted(affected):
        claim = claims[cid]
        blocked = set(claim["cards"]).intersection(applied)
        if schema >= 7:
            blocked.difference_update(claim.get("corrections", {}), claim.get("context", {}))
        require(not blocked, f"{', '.join(sorted(blocked))}: cannot apply a transfer or prerequisite "
                f"asserting retired claim {cid}. Defer the move or re-review its scientific basis.")


def archive_records(appendix):
    """Recognize visible record headers but retain the raw, possibly literal, archived body."""
    blocks, restored = {}, set()
    lines = scan_markdown(appendix)[0]
    card, start = None, None
    for i, line in enumerate(lines):
        if line.is_opaque:
            continue
        value = _without_link_targets(line.prose_text).strip()
        match = re.match(r"##[ \t]+\[(CUT-[0-9]{2,4})\]", value)
        if match:
            if start is not None:
                blocks[card].append("".join(item.raw for item in lines[start:i]))
            card, start = match[1], None
            blocks.setdefault(card, [])
        elif card and start is None and value=="### Verbatim Shelved Content":
            start = i+1
        restored.update(re.findall(r"\bRestored \[(CUT-[0-9]{2,4})\] to (main|supplement)\b", value))
    if start is not None:
        blocks[card].append("".join(item.raw for item in lines[start:]))
    return blocks, restored


def check_withheld(plan, rows, receipts, paths, records, old):
    """Check negative receipts for direct contradictions. Refer ambiguous edits for diff audit."""
    files = {f["id"]:Path(f["path"]) for f in plan["sources"]}
    frozen = {Path(f["path"]):f for f in plan["sources"]}
    pairs = {}

    def versions(path):
        if path not in pairs:
            require(not path.is_symlink(), f"Linked transfer path: {path}")
            src = frozen.get(path)
            if path in old:
                original = old[path]
            elif src is None and not path.exists():
                original = ""
            elif src and src["role"]=="archive":
                # Caller checked the frozen prefix before looking for newly appended records.
                original = path.read_bytes()[:src["size"]].decode("utf-8-sig")
            else:
                require(src and path.is_file() and sha256_file(path)==src["sha256"],
                        f"Supply a Gate 1 snapshot via --before to check declined transfers affecting {path}.")
                original = read_text_utf8(path)
            require(path.is_file() or (src is None and not path.exists()), f"Missing transfer file: {path}")
            live = read_text_utf8(path) if path.is_file() else ""
            pairs[path] = original, _words(original), _words(live)
        return pairs[path]

    inspect = {}
    for card, row in rows.items():
        # A proposed move that failed independent review has no positive receipt.
        state = receipts[card]["state"] if card in receipts else "withheld"
        if state == "applied":
            continue
        require(not any(card in blocks or any(key==card for key, _ in restored)
                        for blocks, restored in records),
                f"{card}: {state} receipt contradicts a new archive entry")
        for key in row["ids"]:
            path = files[key.split(".")[0]]
            original, before, now = versions(path)
            block = _block(original, key)
            changed = now.count(block) < before.count(block)
            for dst in paths[row["to"]]:
                _, prior, current = versions(dst)
                if current.count(block) > prior.count(block):
                    require(not changed and plan["blocks"][key]["tier"]!="archive",
                            f"{card}: {state} receipt contradicts transfer of {key} to {dst}")
                    inspect.setdefault(card, []).append(f"New copy of retained {key} in {dst}")
            if changed:
                inspect.setdefault(card, []).append(f"Source {key} edited or removed. Check for partial transfer.")
    return inspect
