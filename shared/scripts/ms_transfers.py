"""Schema 5+ transfer proofs. Verify scoped changes against the approved snapshot."""
from collections import Counter
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
import re

from ms_adjudication import require, text
from ms_clarity import _DISPLAY, _LABEL, relevant
from ms_core import (collect_link_ref_labels, snapshot_targets, load_snapshot_manifest, visible_link_text,
                     read_text_utf8, scan_markdown, sha256_file)


def _words(value):
    return " ".join(value.split())


class _Hidden(HTMLParser):
    """Ranges unsuitable as positive evidence. This does not evaluate arbitrary CSS."""
    def __init__(self, value):
        super().__init__(convert_charrefs=False)
        self.starts = [0] + [m.end() for m in re.finditer("\n", value)]
        self.tag = None
        self.spans = []

    def absolute_offset(self):
        line, column = self.getpos()
        return self.starts[line-1] + column

    def handle_starttag(self, tag, attrs):
        if self.tag:
            self.depth += int(self.tag == tag)
            return
        if tag in ("area", "base", "br", "col", "embed", "hr", "img", "input",
                   "link", "meta", "param", "source", "track", "wbr"):
            return
        props = {k:(v or "").casefold() for k,v in attrs}
        style = re.sub(r"/\*.*?\*/", "", props.get("style", ""), flags=re.S)
        if (tag in ("del", "s", "strike", "script", "style", "template", "noscript", "title")
                or "hidden" in props or props.get("aria-hidden") == "true"
                or re.search(r"display\s*:\s*none|visibility\s*:\s*(?:hidden|collapse)|line-through", style)
                or re.search(r"(?:^|;)\s*opacity\s*:\s*[+-]?(?:0+(?:\.0*)?|\.0+)(?:e[+-]?\d+)?%?"
                             r"\s*(?:!\s*important\s*)?(?:;|$)", style)):
            self.tag, self.depth, self.start = tag, 1, self.absolute_offset()

    def handle_endtag(self, tag):
        if tag == self.tag:
            self.depth -= 1
            if not self.depth:
                self.spans.append((self.start, self.absolute_offset()))
                self.tag = None


_STRIKE = re.compile(r"(?<![\\~])(~{1,2})(?![~\s])(?:(?!\n\s*\n).)+?(?<![\s~\\])\1(?!~)", re.S)


def evidence_text(value):
    """Mask deletion and hidden spans without moving subsequent physical anchors."""
    def blank(s):
        return re.sub(r"[^\r\n]", " ", s)

    if "<" in value and re.search(r"hidden|style|<(?:del|s|strike|script|template|noscript|title)\b", value, re.I):
        parser = _Hidden(value)
        # A fenced code example must not hide a later section.
        parser.feed("".join(blank(line.raw) if line.in_fence or line.in_frontmatter else line.raw
                            for line in scan_markdown(value)[0]))
        parser.close()
        if parser.tag:
            parser.spans.append((parser.start, len(value)))
        parts, cursor = [], 0
        for start, end in parser.spans:
            parts.extend((value[cursor:start], blank(value[start:end])))
            cursor = end
        value = "".join(parts) + value[cursor:]
    return _STRIKE.sub(lambda match: blank(match[0]), value) if "~" in value else value


def _rendered(value):
    """Fold soft wraps and paired emphasis without erasing identifier underscores."""
    value = _words(value)
    for _ in range(3):
        value = re.sub(r"(?<![\w\\])([*]{1,3}|_{1,3}|\x60+)(?=\S)(.+?)(?<=\S)\1(?!\w)", r"\2", value)
    # The scanner replaces each protected tag with a space, including
    # closing </em> immediately before sentence punctuation.
    return re.sub(r" +([.,:!?;])(?= |$)", r"\1", _words(unescape(value)))


def visible_quote(quote):
    """Project quoted Markdown onto the same visible surface as its surrounding prose."""
    return " ".join(visible_paragraphs(quote))


def _literal(quote):
    """A quotation starting with 'stable' cannot be supplied by 'unstable'."""
    return re.compile((r"(?<!\w)" if re.match(r"\w", quote) else "") + re.escape(quote)
                      + (r"(?!\w)" if re.search(r"\w$", quote) else ""))


def _multiword(value):
    return sum(bool(re.search(r"\w", word)) for word in value.split()) >= 2


def check_anchors(row):
    claim, caveat = (visible_quote(row[k]) if text(row.get(k)) else ""
                     for k in ("claim_anchor", "qualifier"))
    require(_multiword(claim) and _multiword(caveat)
            and claim not in caveat and caveat not in claim,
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


def visible_paragraphs(main, *, lines=None, scanned=None):
    """Resolve references in the document before filtering by one-based line number."""
    from ms_clarity import visible_text
    from ms_manuscript import _gfm_tables

    shown = evidence_text(main)
    doc = scanned if scanned is not None and shown == main else scan_markdown(shown)[0]
    definitions = collect_link_ref_labels(doc)
    tables, _ = _gfm_tables(doc)
    active = {l.lineno for l in relevant(doc) if not l.is_opaque}
    if lines is not None:
        active.intersection_update(lines)
    parts, current = [], []

    def finish():
        joined = " ".join(current)
        # A reference key or label itself may straddle a soft wrap.
        parts.append(_rendered(visible_link_text(joined, definitions) if len(current) > 1 else joined))
        current.clear()

    for line in doc:
        value = visible_text(line, definitions).strip() if line.lineno in active else ""
        # The scanner masks the destination of a wrapping inline link.
        # Recover just its visible label, leaving the URL and title hidden.
        if value.endswith("]") and any(line.text.startswith("](", a-1) and b == len(line.text)
                                       for a, b in line.protected_spans if a):
            value = re.sub(r"\[([^\[\]]+)\]$", r"\1", value)
        # GFM permits tables without either outer pipe, even short rows.
        alone = (_level(line) or line.lineno in tables or value.startswith("|") or value.endswith("|")
                 or re.fullmatch(r"=+|-+|(?:[*_-]\s*){3,}", value))
        start = (re.match(r"(?:[-+*]|[0-9]{1,9}[.)])(?:\s|$)|>", value)
                 or re.match(r"\s*<(?:li|p|tr|h[1-6])\b", line.clean_text, re.I))
        if current and (not value or alone or start):
            finish()
        if value:
            if alone:
                parts.append(_rendered(value))
            else:
                current.append(value)
    if current:
        finish()
    return parts


def protection_status(rows, main):
    """Check all kept and moved findings, including unapproved or declined transfers."""
    paragraphs = visible_paragraphs(main)
    missing = {}
    for row in rows:
        if row["protected"]:
            check_anchors(row)
            claim, caveat = (_literal(visible_quote(row[k])) for k in ("claim_anchor","qualifier"))
            hits = [p for p in paragraphs if claim.search(p)]
            if not hits or not all(caveat.search(p) for p in hits):
                missing[row["ids"][0]] = "unqualified" if hits else "absent"
    return missing


def check_unchanged_protection(rows, main):
    """An unchanged release has no independent withdrawal adjudication."""
    missing = protection_status(rows, main)
    require(not missing, f"Protected evidence unresolved {missing}. Use --label reviewed.")


def transfer_paths(plan):
    """The same destination set is audited at implementation and sealed on release."""
    paths = {t: [Path(f["path"]) for f in plan["sources"] if f["role"] == t]
             for t in ("main", "supplement", "archive")}
    home = paths["main"][0].parent
    if not paths["archive"] and not plan["archive_excluded"]:
        paths["archive"] = [home / "SHELVED_RESULTS.md"]
    if not paths["supplement"]:
        paths["supplement"] = [home / "SUPPLEMENTARY.md"]
    try:
        snapshot_targets([path for tier in paths.values() for path in tier])
    except ValueError as exc:
        raise ValueError(f"Invalid transfer path or alias: {exc}") from exc
    return paths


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


def _live_lines(body, heading=None, *, positions=None):
    """Return pairs of exact Markdown and projected visible text in an approved scope."""
    from ms_clarity import readable, visible_text

    lines = scan_markdown(evidence_text(body))[0]
    active = {line.lineno for line in relevant(lines)}
    definitions = collect_link_ref_labels(lines)
    start = -1
    if heading not in (None, "@opening"):
        starts = [i for i,line in enumerate(lines) if line.lineno in active and _level(line)
                  and line.clean_text.strip()==heading]
        require(len(starts)==1, "Specify a unique destination heading.")
        start = starts[0]
    level = _level(lines[start]) if start >= 0 else 0
    kept = []
    for line in lines[start+1:]:
        depth = _level(line)
        if heading and depth and (not level or depth <= level):
            break
        if positions is not None:
            positions.append(line.lineno)
        if line.lineno not in active or not readable(line):
            kept.append(("", ""))
        else:
            # A transfer may be a literal listing or equation. A required
            # qualification must still be visible in ordinary prose.
            value = line.prose_text if line.is_opaque else visible_text(line, definitions)
            kept.append((line.clean_text, _rendered(value)))
    return kept


def section(body, heading):
    return "\n".join(raw for raw, _ in _live_lines(body, heading))


def _change_lines(terms, lines, prior, card):
    """Require one genuinely new displayed line. A new URL alone adds no evidence."""
    after = "\n".join(raw for raw, _ in lines)
    displayed = "\n".join(value for _, value in lines)
    old = {value for _, value in prior}
    novel = {value for raw, value in lines if raw in terms and value not in old
             and _multiword(value)}
    for term in terms:
        # Keep complete lines with markup, including reference-style links.
        # Fragments must be present in raw and reader-visible text.
        if any(term == raw and value for raw, value in lines):
            continue
        shown = visible_quote(term)
        require(shown and term in after and _literal(shown).search(_words(displayed)),
                f"{card}: anchor missing from visible text in approved section")
    require(novel, f"{card}: include a new complete destination line in the approved section")
    return after, novel


def _block(original, key):
    a,b = map(int,key.split(".")[1].split("-"))
    return _words(" ".join(original.splitlines()[a-1:b]))


def verify(plan, row, rec, old, inspect=None, used=None):
    card = row["card"]
    dst = destination(plan,row)
    require(dst in old and dst.is_file() and not dst.is_symlink(), f"{card}: unsnapshotted or linked destination")
    files = {s["id"]:Path(s["path"]) for s in plan["sources"]}
    role = plan["blocks"][row["ids"][0]]["tier"]
    action = rec.get("source_action")
    if "source_review" in rec:
        review = rec["source_review"]
        require(isinstance(review, dict) and review.keys() <= set(row["ids"])
                and all(text(v) for v in review.values()), f"{card}: check source_review block IDs")
    if role=="archive":
        require(action=="restored", f"{card}: leave the original archive intact")
    else:
        require(action in ("removed","summarized"), f"{card}: specify the source disposition")
        for key in row["ids"]:
            path = files[key.split(".")[0]]
            require(path in old and path.is_file() and not path.is_symlink(), f"{card}: missing source snapshot")
            block = _block(old[path], key)
            live = read_text_utf8(path)
            # A formatting-only change to the original cannot prove removal.
            remaining = _words(live).count(block)
            # Multiple identical blocks cannot all cite one physical deletion.
            token = ("source", path, block)
            required = 1 if used is None else used.get(token, 0) + 1
            if used is not None:
                used[token] = required
            require(remaining + required <= _words(old[path]).count(block),
                    f"{card}: source still present at {key}")
            visible = visible_quote(block)
            if visible:
                previous = " ".join(visible_paragraphs(old[path])).count(visible)
                if previous:
                    current = " ".join(visible_paragraphs(live)).count(visible)
                    require(current + required <= previous, f"{card}: source still present at {key}")
                    remaining = max(current, remaining)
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
                quote = visible_quote(summary) if text(summary) else ""
                require(_multiword(quote)
                        and any(_literal(quote).search(p) for p in visible_paragraphs(live))
                        and not any(_literal(quote).search(p) for p in visible_paragraphs(old[path])),
                        f"{card}: verify the new visible source summary")
    if row["protected"]:
        main = read_text_utf8(files["F1"])
        require(rec.get("qualifier")==row["qualifier"] and not protection_status([row],main),
                f"{card}: retain the reviewed qualifier with its claim")
    if row["to"]=="archive":
        return [read_text_utf8(dst)[len(old[dst]):]]
    positions = []
    lines = _live_lines(read_text_utf8(dst), row["heading"], positions=positions)
    after, novel = _change_lines(rec["anchors"], lines, _live_lines(old[dst]), card)
    if used is not None:
        # A parent and its subsection can expose the same physical line.
        # Reserve each cited new line, even in receipts citing additional lines.
        for number, (raw, value) in zip(positions, lines):
            if value in novel and raw in rec["anchors"]:
                token = ("destination", dst, number)
                require(token not in used, f"{card}: destination evidence already used by {used.get(token)} "
                        f"at {dst.name}:{number}. Cite independent new lines.")
                used[token] = card
    return [after]


def implementation_checks(cards, receipts):
    """Trace through ordinary cards too. Only transfer cards have implementation receipts."""
    from ms_reports import parse_dependencies, card_status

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
            if "Status" in cards[key]["fields"]:
                require(card_status(cards[key]["fields"])!="rejected", f"{card}: rejected prerequisite {key}")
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


def archive_records(appendix, prefix=""):
    """Recognize visible record headers but retain the raw, possibly literal, archived body."""
    from ms_clarity import visible_text

    blocks, restored = {}, set()
    # The first appended record could still be inside a fenced example
    # or comment opened in the old archive. Never rescan it in isolation.
    lines = scan_markdown(prefix + appendix)[0]
    definitions = collect_link_ref_labels(lines)
    card, start = None, None
    offset = 0
    for i, line in enumerate(lines):
        appended = offset >= len(prefix)
        offset += len(line.raw)
        if not appended or line.is_opaque:
            continue
        value = visible_text(line, definitions).strip()
        match = re.match(r"##[ \t]+\[(CUT-[0-9]{2,4})\]", value)
        if match:
            require(match[1] not in blocks, f'{match[1]}: duplicate archive disposition')
            if start is not None:
                blocks[card].append("".join(item.raw for item in lines[start:i]))
            card, start = match[1], None
            blocks.setdefault(card, [])
        elif card and start is None and value=="### Verbatim Shelved Content":
            start = i+1
        for entry in re.findall(r"^(?:[-*+] +)?Restored \[(CUT-[0-9]{2,4})\] to (main|supplement)\b", value):
            require(entry not in restored, f"{entry[0]}: duplicate archive restoration")
            restored.add(entry)
    if start is not None:
        blocks[card].append("".join(item.raw for item in lines[start:]))
    return blocks, restored


def _check_roles(card, row, rec, claims, verified, files, live, paragraphs, inspect, prerequisites):
    """Trace exceptions to visible prose. Semantic fidelity still needs the diff auditor."""
    sources = set(row["ids"])
    excluded = set(row.get("excluded_claims", {}))
    applied = {card, *prerequisites}
    roles = {cid: sorted({key for key in applied for role in ("context", "corrections")
                          if key in claim.get(role, {})})
             for cid, claim in claims.items()}
    roles = {cid: keys for cid, keys in roles.items() if keys}
    retained = rec.get("retained_claims", {})
    qualifiers = rec.get("claim_qualifiers", {})
    require(isinstance(retained, dict) and retained.keys() <= excluded,
            f"{card}: key retained_claims by excluded claim ID")
    require(isinstance(qualifiers, dict) and qualifiers.keys() <= roles.keys()
            and all(text(v) for v in qualifiers.values()),
            f"{card}: key claim_qualifiers by contextual or corrective claim ID")
    for block, reason in row.get("context_blocks", {}).items():
        inspect.setdefault(card, []).append(f"Check context-only block {block}: {reason}")
    for cid in sorted(excluded | set(roles)):
        claim = claims[cid]
        statement = visible_quote(claim["statement"])
        scope = "excluded" if cid in excluded else ", ".join(
            f"{role} on {key}" for role in ("context", "corrections") for key in roles[cid]
            if key in claim.get(role, {}))
        inspect.setdefault(card, []).append(f"Trace {cid} ({scope}) in both live tiers and check paraphrases.")
        if cid in excluded:
            # The matrix can summarize a claim. A changed formulation then needs
            # an explicit locator at the source, particularly for prerequisites.
            origins = {b.split(".")[0] for b in sources.intersection(claim["blocks"])}
            inspect[card].append(f"Check {cid} at {', '.join(sorted(origins))}: {row['excluded_claims'][cid]}")
            locators = retained.get(cid, {})
            require(isinstance(locators, dict) and locators.keys() <= origins
                    and all(text(v) for v in locators.values()), f"{card}: check retained_claims[{cid}] source IDs")
            for origin in sorted(origins):
                if files[origin] not in live or (cid not in verified and origin not in locators):
                    continue
                quote = visible_quote(locators[origin]) if origin in locators else statement
                current = paragraphs(files[origin])[1]
                require(_multiword(quote) and any(_literal(quote).search(p) for p in current),
                        f"{card}: {cid} must remain at {origin}. Cite visible text in retained_claims[{cid}][{origin}].")
        if not statement:
            continue
        match = _literal(statement)
        for path in live:
            previous, current = paragraphs(path)
            copies = Counter(p for p in current if match.search(p)) - Counter(previous)
            if not copies:
                continue
            if cid in excluded:
                # A changed surrounding paragraph at the original location is
                # normal when the rest of the block moved.
                if (path in {files[k] for k in origins} and
                        sum(len(match.findall(p)) for p in current) <= sum(len(match.findall(p)) for p in previous)):
                    continue
                raise ValueError(f"{card}: new copy of excluded claim {cid} in {path}")
            qualifier = visible_quote(qualifiers.get(cid, ""))
            require(_multiword(qualifier) and qualifier not in statement and statement not in qualifier
                    and all(_literal(qualifier).search(p) for p in copies),
                    f"{card}: {cid} in {path} needs a separate visible qualifier in every new paragraph. "
                    f"Supply claim_qualifiers[{cid}] and check its meaning.")


def check_withheld(plan, rows, receipts, paths, records, old, *, claims=None, verified=(), log_checks=None):
    """Check negative receipts for direct contradictions. Refer ambiguous edits for diff audit."""
    files = {f["id"]:Path(f["path"]) for f in plan["sources"]}
    frozen = {Path(f["path"]):f for f in plan["sources"]}
    pairs, shown = {}, {}
    live_paths = paths["main"] + paths["supplement"]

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
            pairs[path] = original, _words(original), _words(live), live
        return pairs[path]

    def paragraphs(path):
        if path not in shown:
            original, _, _, live = versions(path)
            shown[path] = visible_paragraphs(original), visible_paragraphs(live)
        return shown[path]

    inspect = {}
    applied = {card for card, rec in receipts.items() if rec["state"] == "applied"}
    for prerequisites in (log_checks or {}).values():
        applied.update(prerequisites)
    for card, row in rows.items():
        # A proposed move that failed independent review has no positive receipt.
        state = receipts[card]["state"] if card in receipts else "withheld"
        if state == "applied":
            if claims is not None:
                _check_roles(card, row, receipts[card], claims, verified, files, live_paths,
                             paragraphs, inspect, (log_checks or {}).get(card, ()))
            continue
        require(not any(card in blocks or any(key==card for key, _ in restored)
                        for blocks, restored in records),
                f"{card}: {state} receipt contradicts a new archive entry")
        for key in row["ids"]:
            path = files[key.split(".")[0]]
            original, before, now, _ = versions(path)
            block = _block(original, key)
            changed = now.count(block) < before.count(block)
            visible = visible_quote(block)
            # A disputed mixed block need not move in its entirety. Follow
            # literal registered claims as well, except where another applied
            # card independently addresses the same claim.
            held = {}
            for cid, claim in (claims or {}).items():
                if key not in claim["blocks"] or applied.intersection(claim["cards"]):
                    continue
                statement = visible_quote(claim["statement"])
                if _multiword(statement) and _literal(statement).search(visible):
                    held[cid] = _literal(statement)
            for dst in live_paths + paths["archive"]:
                if dst == path:
                    continue
                _, prior, current, _ = versions(dst)
                copied = current.count(block) > prior.count(block)
                if visible and not copied and dst in live_paths:
                    before_parts, after_parts = paragraphs(dst)
                    copied = " ".join(after_parts).count(visible) > " ".join(before_parts).count(visible)
                    for cid, pattern in held.items():
                        if (sum(len(pattern.findall(p)) for p in after_parts) >
                                sum(len(pattern.findall(p)) for p in before_parts)):
                            require(state != "withheld" and cid in verified and plan["blocks"][key]["tier"]!="archive",
                                    f"{card}: {state} receipt contradicts transfer of {cid} to {dst}")
                            inspect.setdefault(card, []).append(f"Check new copy of {cid} in {dst}")
                if copied:
                    require(state != "withheld" and not changed and plan["blocks"][key]["tier"]!="archive",
                            f"{card}: {state} receipt contradicts transfer of {key} to {dst}")
                    inspect.setdefault(card, []).append(f"New copy of retained {key} in {dst}")
            if changed:
                inspect.setdefault(card, []).append(f"Source {key} edited or removed. Check for partial transfer.")
    return inspect
