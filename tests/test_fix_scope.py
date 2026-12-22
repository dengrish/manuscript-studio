"""Cross-cutting workflow contracts. Temporary inputs, no network."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared" / "scripts"))
import report_tools as cli
import ms_reports as records
import test_deep_review as deep
import test_regression as regression


class ScopeTests(unittest.TestCase):
    def test_installed_integration_route_and_blind_assignment(self):
        for name in ("review", "studio", "novelty", "ingest", "expand", "scrutinize",
                     "synthesize", "peer-review", "consistency", "structure"):
            guide = (ROOT / "skills" / ("ms-"+name) / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("../../shared/references/literature.md", guide, name)
        protocol = (ROOT / "shared/references/literature.md").read_text(encoding="utf-8")
        for item in ("ncbi-entrez-skill", "ncbi-pmc-skill", "biorxiv-skill", "actually used",
                     "unpublished", "fallback", "Blind readers", "primary work", "earliest", "pending"):
            self.assertIn(item, protocol)
        w=deep.Workflow()
        w.setUp()
        self.addCleanup(w.doCleanups)
        w.plan(30)
        searches=[j for j in w.p["jobs"] if "literature" in j]
        self.assertTrue(searches)
        for job in searches:
            self.assertEqual(job["wave"], 5)
            self.assertNotIn("whole_read", job)
            self.assertNotIn("opening_read", job)
            self.assertIn("literature.md", job["literature"])
        self.assertTrue(any("ms-novelty" in j["skills"] for j in searches))

    def test_negative_word_caps(self):
        for command in ("preflight", "audit-diff"):
            for name in ("main","abstract","legend","ed-legend"):
                args=[command,"--draft","paper.md","--max-"+name+"-words"]
                if command=="audit-diff":
                    args[1:1]=["--before","backup"]
                with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                    cli.build_parser().parse_args(args+["-1"])
                cli.build_parser().parse_args(args+["0"])

    def test_inventory_does_not_infer_permission_from_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp).resolve()
            d=home/"manuscript_reports"
            d.mkdir()
            main,excluded=home/"main.md",home/"unused.md"
            main.write_text("paper", encoding="utf-8")
            excluded.write_text("other version", encoding="utf-8")
            capture=StringIO()
            with redirect_stdout(capture):
                self.assertEqual(cli.main(["hash","--absolute",str(main),str(excluded)]),0)
            self.assertIn(json.dumps(str(main)),capture.getvalue())
            (d/"01_lit_novelty.md").write_text("---\nskill: ms-novelty\ngenerated_at: 2026-01-01\n"
                +capture.getvalue()+"target_venue: Example\nself_review_status: PASSED\nrecommendation_count: 0\n"
                "---\n## Recommendations\nNo changes recommended.\n## Self-Review Audit Log\n- Checked.\n", encoding="utf-8")
            for paths in ([],[main],[main,excluded]):
                out=StringIO()
                with patch.object(records,"sha256_file",wraps=records.sha256_file) as hashed, redirect_stdout(out):
                    args=["inventory","--reports-dir",str(d),"--json"]
                    for path in paths:
                        args.extend(["--manuscript",str(path)])
                    self.assertEqual(cli.main(args),0)
                    result=json.loads(out.getvalue())
                    self.assertEqual(result["invalid_reports"],[])
                    self.assertEqual({c.args[0] for c in hashed.call_args_list},set(paths))
                    self.assertEqual(result["reports"][0]["inputs_verified"],len(paths)==2)
                    self.assertEqual(bool(result["stale_reports"]),len(paths)==1)

    def test_changed_bindings_and_binary_output_are_checked(self):
        c=regression.Comparison()
        c.setUp()
        self.addCleanup(c.doCleanups)
        main=c.home/"paper.template.md"
        c.main=main
        main.write_text("# Example\n\n## Abstract\n\nThe rate was {{rate}}.\n", encoding="utf-8")
        compiled=c.home/"paper.md"
        compiled.write_text(main.read_text().replace("{{rate}}","12"), encoding="utf-8")
        values=c.home/"numbers.json"
        values.write_text('{"rate": 12}', encoding="utf-8")
        output=c.home/"output.pdf"
        output.write_bytes(b"%PDF\xff\xfe")
        snap=c.home/"template-snap"
        c.call("snapshot","--files",main,values,output,compiled,"--out",snap,"--json")
        args=["--before",snap,"--draft",main,"--workers",8,"--editor","editor"]
        self.assertIn("--companion",c.call("regression-plan",*args,fail=True))
        c.call("regression-plan",*args,"--companion",values,"--companion",compiled,"--reader-companion",output)
        compiled.write_text(main.read_text().replace("{{rate}}","13"), encoding="utf-8")
        values.write_text('{"rate": 13}', encoding="utf-8")
        c.key()
        c.call("regression-open")
        c.folder=c.root/"round-0"
        c.draft=regression.rg.load(c.folder,"draft.json")
        self.assertEqual(c.draft["evidence"]["companions"],["F2","F3","F4"])
        self.assertEqual(c.draft["evidence"]["figure"],[])
        c.lock()
        data=c.decide()
        self.assertIn("companion",c.call("regression-finish",fail=True))
        data["companions"]={k:dict(comparison="Read both versions",evidence="Checked the source")
                            for k in ("F2","F3","F4")}
        regression.write(c.decision,data)
        self.assertEqual(c.call("regression-finish")["state"],"pass")
        c.call("regression-check")
        values.write_text('{"rate": 14}', encoding="utf-8")
        self.assertTrue(c.call("regression-check",fail=True))
        values.write_text('{"rate": 13}', encoding="utf-8")
        output.write_bytes(b"%PDF\xff")
        self.assertTrue(c.call("regression-check",fail=True))
