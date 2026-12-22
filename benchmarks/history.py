"""Run identical synthetic checks on trusted local plugin trees, oldest first."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import cases

NUMERIC = "--strict-no-numeric-change"
FORMAT = "--strict-format"
SCRIPT = "shared/scripts/report_tools.py"


class Probe:
    def __init__(self, cli, tmp):
        self.cli = cli
        self.home = Path(tmp).resolve()
        self.files = [self.home / name for name in ("main.md", "supplement.md")]

    def call(self, *args, codes=(0,), json_option=True):
        env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR") if k in os.environ}
        env.update(HOME=str(self.home), USERPROFILE=str(self.home), TMPDIR=str(self.home),
                   TEMP=str(self.home), TMP=str(self.home), PYTHONUTF8="1",
                   MS_STUDIO_GLOBAL_CONFIG=str(self.home / "config.json"))
        cmd = [sys.executable, "-B", str(self.cli), *map(str, args)]
        if json_option:
            cmd.append("--json")
        p = subprocess.run(cmd, cwd=self.home, env=env, stdin=subprocess.DEVNULL,
                           encoding="utf-8", capture_output=True, timeout=30)
        if p.returncode not in codes or "Traceback" in p.stderr or not (p.stdout + p.stderr).strip():
            raise ValueError(f"{args[0]} returned {p.returncode} {p.stderr[:250]}")
        return p

    def put(self, texts):
        self.files = self.files[:len(texts)]
        for f, h, text in zip(self.files, ("## Results", "### Methods"), texts):
            f.write_bytes(f"{h}\n\n{text}\n".encode())
        return ["--draft", self.files[0]] + (["--supp", self.files[1]] if len(self.files) > 1 else [])

    def contents(self):
        return [f.read_bytes() for f in self.files]


def audit(probe, before, after, block, flag):
    files = probe.put(before)
    probe.call("snapshot", "--files", *probe.files, "--out", "bak")
    probe.put(after)
    original = probe.contents()
    p = probe.call("audit-diff", "--before", "bak", *files, flag, codes=(0, 1))
    data = json.loads(p.stdout)
    if data["passed"] != (p.returncode == 0) or not data[flag[2:].replace("-", "_")]:
        raise ValueError("Invalid audit status or strict mode inactive")
    if probe.contents() != original:
        return "FAIL", "audit changed input"
    if p.returncode and not data["new_blockers"]:
        return "FAIL", "no new blocker"
    if bool(p.returncode) != block:
        return "FAIL", "accepted change" if block else "blocked control"
    return "PASS", ""


def rewrite(probe, texts, flags, matches, required):
    files = probe.put(texts)
    args = ["renumber", *files, *flags]
    (probe.home / "north.svg").write_bytes(b'<svg xmlns="http://www.w3.org/2000/svg"/>')
    original = probe.contents()
    preview = probe.call(*args, "--dry-run", codes=(0, 1))
    if probe.contents() != original:
        return "FAIL", "dry run changed input"
    p = probe.call(*args, codes=(0, 1))
    if p.returncode:
        if probe.contents() != original:
            return "FAIL", "refused after changing input"
        why = p.stderr + p.stdout
        if "automatic renumbering has been removed" in why.lower():
            return "RETIRED", "automatic writing removed, inputs intact"
        if not required and re.search(r"ambig|refus|citation|interval|table|reference|unsafe|unresolved|range", why, re.I):
            return "REFUSED", "declined with diagnostic, inputs intact"
        return "FAIL", "expected successful edit or missing diagnostic"
    if preview.returncode:
        return "FAIL", "wrote despite refused preview"
    if not matches(*(f.read_text(encoding="utf-8").rstrip("\n") for f in probe.files)):
        return "FAIL", "wrong text or ownership"
    check = probe.call("preflight", *files, "--strict-crossrefs", codes=(0, 1))
    return ("FAIL", "cross-reference check failed") if check.returncode else ("PASS", "")


def preview(probe):
    args = probe.put((cases.LEAD + "See refs. [2, 4]." + cases.REFS,))
    original = probe.contents()
    p = probe.call("renumber", *args, "--citations", "--dry-run", codes=(0, 1))
    if p.returncode or probe.contents() != original:
        return "FAIL", "preview rejected or modified explicit citations"
    data = json.loads(p.stdout)
    if not data["dry_run"] or data["citations"]["mapping"] != {"2": 1, "1": 2, "4": 3, "3": 4}:
        return "FAIL", "incorrect citation preview"
    return "PASS", ""


def backup(probe, repeated):
    probe.put(("Main.", "Supplement."))
    original = probe.contents()
    a, b = probe.files
    p = probe.call("snapshot", "--files", a, *(["--files"] if repeated else []), b,
                   "--out", "bak", codes=(0, 1, 2))
    manifest = probe.home / "bak" / "manifest.json"
    if p.returncode:
        if (repeated and not manifest.exists() and probe.contents() == original
                and "files" in (p.stderr + p.stdout).lower()):
            return "REFUSED", "repeated option rejected"
        return "FAIL", "snapshot failed"
    entries = json.loads(manifest.read_text(encoding="utf-8"))["files"]
    if {Path(row["original_path"]) for row in entries} != {a, b}:
        return "FAIL", "incomplete manifest"
    probe.put(("Changed main.", "Changed supplement."))
    changed = probe.contents()
    probe.call("restore", "--backup", "bak", "--dry-run")
    if probe.contents() != changed:
        return "FAIL", "restore preview changed input"
    probe.call("restore", "--backup", "bak")
    return ("PASS", "") if probe.contents() == original else ("FAIL", "wrong restored bytes")


def experiment(probe, status, dependent=False):
    """Check that the same proposed experiment respects opposite author decisions."""
    probe.put(("The eligible sample size is uncertain.",))
    original = probe.contents()
    draft = probe.files[0]
    run = Path(json.loads(probe.call("init-run", "--reports-root", probe.home / "manuscript_reports").stdout)["run_dir"])
    report = run / "05_analysis_expand.md"
    text = cases.EXPERIMENT.format(file=json.dumps(str(draft)),
                    digest=hashlib.sha256(original[0]).hexdigest(), status=status)
    target = "EXP-01"
    if dependent:
        target = "EXP-02"
        head, footer = text.split("## Self-Review Audit Log")
        card = head[head.index("### ["):].replace("EXP-01",target).replace("Status:** "+status, "Status:** approved")
        text = (head.replace("recommendation_count: 1","recommendation_count: 2") +
                card.replace("Depends On:** none","Depends On:** EXP-01") + "## Self-Review Audit Log" + footer)
    report.write_text(text, encoding="utf-8")
    initial = report.read_bytes()
    probe.call("snapshot", "--files", draft, "--out", "bak")
    p = probe.call("regression-plan", "--reports-dir", run, "--before", "bak", "--draft", draft,
                   "--workers", "8", "--editor", "editor", "--experiment", target,
                   codes=(0, 1), json_option=False)
    if original != probe.contents() or initial != report.read_bytes():
        return "FAIL", "planning changed an input"
    planned = (run / "regression" / "plan.json").is_file()
    if status == "approved":
        return ("PASS", "") if planned and p.returncode == 0 else ("FAIL", "approved experiment blocked")
    if p.returncode == 1 and not planned and "reject" in p.stderr.lower() and target in p.stderr:
        return "PASS", ""
    return "FAIL", "vetoed experiment planned" if planned else "missing veto diagnostic"


def suite():
    for name, args in cases.AUDITS.items():
        yield "numeric/" + name, partial(audit, before=args[0], after=args[1], block=args[2], flag=NUMERIC)
    for name, args in {**cases.AUDITS, **cases.FORMAT_ONLY}.items():
        yield "format/" + name, partial(audit, before=args[0], after=args[1], block=args[2], flag=FORMAT)
    for name, texts, flags, matches, required in cases.writes():
        yield "write/" + name, partial(rewrite, texts=texts, flags=flags, matches=matches, required=required)
    for status in ("approved", "rejected"):
        yield "approval/" + status, partial(experiment, status=status)
        yield "approval/prerequisite-" + status, partial(experiment, status=status, dependent=True)
    yield "preview/explicit", preview
    yield "backup/restore", partial(backup, repeated=False)
    yield "backup/repeated-files", partial(backup, repeated=True)


def run(job):
    (cli, supported), (name, check) = job
    if name.startswith("format/") and not supported:
        return "ABSENT", "strict-format not advertised"
    with tempfile.TemporaryDirectory() as tmp:
        try:
            return check(Probe(cli, tmp))
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            return "ERROR", str(exc).replace(str(Path(tmp).resolve()), "<scratch>")


def classify(states):
    previous = states[-2] if len(states) > 1 else None
    latest = states[-1]
    if latest in {"ERROR", "ABSENT", "RETIRED"}:
        return latest.lower()
    if latest == "FAIL":
        if previous in {"PASS", "REFUSED"}:
            return "regression"
        return "remains" if previous == "FAIL" else "first observed"
    if latest == "REFUSED":
        return "contained" if previous == "FAIL" else "refused"
    if previous == "FAIL":
        return "fixed"
    return "passes"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roots", type=Path, nargs="+")
    parser.add_argument("--only", action="append", help="Case prefix, repeatable")
    parser.add_argument("--jobs", type=int, default=3, choices=range(1, 9))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    checks = [(n, f) for n, f in suite() if not args.only or n.startswith(tuple(args.only))]
    if not checks:
        parser.error("no matching cases")
    versions, roots = [], []
    for i, root in enumerate(args.roots, 1):
        cli = root.resolve() / SCRIPT
        try:
            version = json.loads((root / "plugin.json").read_text(encoding="utf-8"))["version"]
            with tempfile.TemporaryDirectory() as tmp:
                options = Probe(cli, tmp).call("audit-diff", "--help").stdout
        except (OSError, KeyError, ValueError, subprocess.SubprocessError) as exc:
            parser.error(f"{root} is not a usable plugin root ({exc})")
        versions.append(f"{i}@{version}")
        roots.append((cli, FORMAT in options))
    jobs = [(root, check) for check in checks for root in roots]
    rows = []
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        results = pool.map(run, jobs)
        for name, _ in checks:
            states, notes = zip(*(next(results) for _ in roots))
            first = next((v for v, s in zip(versions, states) if s == "FAIL"), None)
            rows.append(dict(case=name, states=states, first_failure=first,
                             latest=classify(states), notes=notes))
    totals = Counter(row["latest"] for row in rows)
    if args.json:
        print(json.dumps(dict(versions=versions, rows=rows, totals=totals), indent=2))
    else:
        print("\t".join(["case", *versions, "first failure", "latest vs previous"]))
        for row in rows:
            print("\t".join([row["case"], *row["states"], row["first_failure"] or "-", row["latest"]]))
            for version, state, note in zip(versions, row["states"], row["notes"]):
                if state in {"ERROR", "FAIL"}:
                    print(f"  {version} {note}", file=sys.stderr)
        print("Latest", dict(totals), file=sys.stderr)
    if any("ERROR" in row["states"] for row in rows):
        return 2
    return int(any(row["states"][-1] in {"FAIL", "ABSENT", "RETIRED"} for row in rows))


if __name__ == "__main__":
    sys.exit(main())
