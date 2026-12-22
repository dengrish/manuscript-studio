"""Schema 5+ transfer proofs. Verify scoped changes against the approved snapshot."""
from pathlib import Path
import re

from ms_adjudication import require, text
from ms_clarity import relevant
from ms_core import load_snapshot_manifest, read_text_utf8, scan_markdown, sha256_file


def check_anchors(row):
    claim, caveat = row.get("claim_anchor"), row.get("qualifier")
    require(text(claim) and text(caveat) and len(claim.split())>=2 and len(caveat.split())>=2
            and claim not in caveat and caveat not in claim,
            "Specify separate main claim and qualifier quotes for protected evidence.")


def visible_paragraphs(main):
    lines = scan_markdown(main)[0]
    active = {l.lineno for l in relevant(lines) if not l.is_opaque}
    visible = "\n".join(l.clean_text if l.lineno in active else "" for l in lines)
    return [" ".join(p.split()) for p in re.split(r"\n\s*\n", visible)]


def protection_status(rows, main):
    """Check all kept and moved findings, including unapproved or declined transfers."""
    paragraphs = visible_paragraphs(main)
    missing = {}
    for row in rows:
        if row["protected"]:
            check_anchors(row)
            claim, caveat = (" ".join(row[k].split()) for k in ("claim_anchor","qualifier"))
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


def section(body, heading):
    lines = scan_markdown(body)[0]
    active = {line.lineno for line in relevant(lines)}
    starts = [i for i,line in enumerate(lines) if line.lineno in active and not line.is_opaque
              and line.clean_text.strip()==heading]
    if heading == "@opening":
        start = -1
    else:
        require(len(starts)==1, "Specify a unique destination heading.")
        start = starts[0]
    level = lines[start].heading_level if start >= 0 else 0
    kept = []
    for line in lines[start+1:]:
        if line.heading_level and (not level or line.heading_level <= level):
            break
        kept.append(line.clean_text if line.lineno in active else "")
    return "\n".join(kept)


def verify(plan, row, rec, old):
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
            fid, span = key.split(".")
            path = files[fid]
            require(path in old and path.is_file() and not path.is_symlink(), f"{card}: missing source snapshot")
            a,b = map(int,span.split("-"))
            block = "\n".join(old[path].splitlines()[a-1:b])
            live = read_text_utf8(path)
            normalized = " ".join(block.split())
            require(" ".join(live.split()).count(normalized) < " ".join(old[path].split()).count(normalized),
                    f"{card}: source still present at {key}")
            if action=="summarized":
                summary = rec.get("summary")
                require(text(summary) and len(summary.split()) >= 2 and summary in live and summary not in old[path],
                        f"{card}: verify the new source summary")
    if row["protected"]:
        claim, caveat = row["claim_anchor"], row["qualifier"]
        main = read_text_utf8(files["F1"])
        lines = scan_markdown(main)[0]
        active = {l.lineno for l in relevant(lines) if not l.is_opaque}
        visible = "\n".join(l.clean_text if l.lineno in active else "" for l in lines)
        require(rec.get("qualifier")==caveat and any(claim in p and caveat in p
                for p in re.split(r"\n\s*\n", visible)), f"{card}: retain the reviewed qualifier with its claim")
    if row["to"]=="archive":
        return [read_text_utf8(dst)[len(old[dst]):]]
    after = section(read_text_utf8(dst),row["heading"])
    terms = rec["anchors"]
    changed = {" ".join(line.split()) for line in after.splitlines()}
    previous = " ".join(old[dst].split())
    require(all(t in after for t in terms) and any(
            " ".join(t.split()) in changed and " ".join(t.split()) not in previous
            and len(t.split()) >= 2 for t in terms),
            f"{card}: include a new complete destination line in the approved section")
    return [after]
