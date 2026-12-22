"""Blind comparison packets must reflect the approved delivery."""
from collections import Counter
import unittest

import test_regression as reg

rg = reg.rg


class ReaderPackets(unittest.TestCase):
    def setUp(self):
        self.c = reg.Comparison()
        self.c.setUp()
        self.addCleanup(self.c.doCleanups)

    def inputs(self, main, *paths):
        c = self.c
        c.main = main
        backup = c.home/"visual-snapshot"
        c.call("snapshot","--files",main,*paths,"--out",backup,"--json")
        c.args = ["--before",backup,"--draft",main,"--workers",15,"--editor","editor"]

    def freeze(self, *args):
        self.c.plan(*args)
        self.c.call("position-check")

    def open(self):
        c = self.c
        preview = c.call("regression-map")
        status = c.call("regression-open")
        c.folder = c.root/"round-0"
        c.draft = rg.load(c.folder,"draft.json")
        self.assertEqual(preview["components"],c.draft["components"])
        for tag, task in c.draft["jobs"].items():
            self.assertEqual(task["scope"],status["pending"][tag]["scope"])
            for label, locators in task["scope"].items():
                side = "current" if task["current"]==label else "previous"
                self.assertTrue(locators)
                self.assertLessEqual(set(locators),set(preview["scopes"][side]))
                if task["role"]!="sections":
                    self.assertEqual(locators,preview["scopes"][side])
        return c.draft["evidence"]

    def test_only_verified_markdown_replaces_the_source(self):
        c = self.c
        main = c.home/"draft.template.md"
        main.write_text("# Example\n\nIn total {{n}} rows remained.\n",encoding="utf-8")
        numbers = c.home/"numbers.json"
        reg.write(numbers,dict(n=137))
        reader = c.home/"draft.md"
        reader.write_text("# Example\n\nIn total 137 rows remained.\n",encoding="utf-8")
        private = c.home/"notes.md"
        private.write_text("Notes for the auditor.",encoding="utf-8")
        script = c.home/"build.py"
        script.write_text("raise SystemExit()",encoding="utf-8")
        self.inputs(main,numbers,reader,private,script)
        self.freeze("--companion",numbers,"--companion",reader,"--companion",private,"--companion",script)
        reg.write(numbers,dict(n=165))
        c.key()
        for command in ("regression-map","regression-open"):
            self.assertIn("stale Markdown", c.call(command,fail=True))
        self.assertFalse((c.root/"round-0").exists())
        reader.write_text("# Example\n\nIn total 165 rows remained.\n",encoding="utf-8")
        key = rg.read(c.root/"key-0.json")
        reg.write(c.root/"key-0.json",dict(key,quote="In total 165 rows remained."))
        evidence = self.open()
        self.assertEqual(evidence["companions"],["F2","F3","F4","F5"])
        self.assertEqual(evidence["reader_files"],dict(previous=["F3"],current=["F3"]))
        for job in c.draft["jobs"].values():
            for locators in job["scope"].values():
                self.assertEqual(locators,["F3.L1-3"])
        plan = rg.load(c.root,"plan.json")
        self.assertEqual(rg.index(plan["files"],"old"),["F3.L1-3"])

    def test_binary_reading_requires_explicit_reader_approval(self):
        c = self.c
        main = c.home/"draft.template.md"
        main.write_text("# Example\n\nThe rate was {{rate}}.\n",encoding="utf-8")
        numbers = c.home/"numbers.json"
        reg.write(numbers,dict(rate=12))
        pdf = c.home/"proof.pdf"
        pdf.write_bytes(b"%PDF-12")
        self.inputs(main,numbers,pdf,c.supp)
        args = ["--supp",c.supp,"--companion",numbers]
        self.assertIn("--reader-companion",c.call("regression-plan",*c.args,*args,"--companion",pdf,fail=True))
        self.assertIn("--reader-companion",c.call("regression-plan",*c.args,"--reader-companion",numbers,fail=True))
        self.assertIn("rendered --figure",c.call("regression-plan",*c.args,"--figure",numbers,fail=True))
        self.freeze(*args,"--reader-companion",pdf)
        reg.write(numbers,dict(rate=13))
        pdf.write_bytes(b"%PDF-13")
        c.key()
        evidence = self.open()
        self.assertEqual(evidence["companions"],["F3","F4"])
        self.assertEqual(evidence["reader_files"],dict(previous=["F4","F2"],current=["F4","F2"]))

    def test_replacement_retained_on_disk_paired_even_with_an_override(self):
        c = self.c
        new = c.home/"replacement.svg"
        self.inputs(c.main,c.supp,c.fig,new)
        self.freeze("--supp",c.supp,"--figure",c.fig,"--figure",new)
        new.write_text("<svg><text>Updated control</text></svg>",encoding="utf-8")
        c.key()
        path = c.root/"key-0.json"
        change = dict(approval="Agreed",reason="Replaced plot.",replacement="F4")
        reg.write(path,dict(rg.read(path),first_figure="F4",figure_changes={"F3":change}))
        automatic = c.call("regression-map")
        visual = next(g for g in automatic["components"] if "F3" in g["previous"])
        self.assertEqual(visual["current"],["F4"])
        mapping = c.root/"map-0.json"
        reg.write(mapping,[dict(previous=["F3"],current=[],reason="Inconsistent map.")])
        self.assertIn("replacement", c.call("regression-open",fail=True))
        reg.write(mapping,[dict(previous=["F3"],current=["F4"],reason="Revised visual.")])
        evidence = self.open()
        self.assertEqual(evidence["figure"],["F4"])
        self.assertEqual(c.draft["files"]["F3"],rg.file_hash(c.fig))
        saw_figure = False
        for job in c.draft["jobs"].values():
            new_label = job["current"]
            previous = job["scope"]["A" if new_label=="B" else "B"]
            current = job["scope"][new_label]
            self.assertNotIn("F3",current)
            self.assertEqual("F3" in previous,"F4" in current)
            saw_figure |= job["role"]=="sections" and "F4" in current
        self.assertTrue(saw_figure)
        bad = c.fresh()
        bad["figure"]["opening"]["rendered"] = "F3"
        reg.write(c.folder/"readers.json",bad)
        self.assertIn("revised figure",c.call("regression-status",fail=True))

    def test_reordered_original_is_active_for_reading_and_numeric_evidence(self):
        c = self.c
        new = c.home/"controls.svg"
        new.write_text("<svg><text>Controls</text></svg>",encoding="utf-8")
        c.fig.write_bytes(b"Group A got 24%, B got 31%.")
        c.main.write_text(c.old+"\nGroup A got 31%, B got 24%.\n",encoding="utf-8")
        self.inputs(c.main,c.supp,c.fig,new)
        self.freeze("--supp",c.supp,"--figure",c.fig,"--figure",new)
        quote = "Group A got 24%, B got 31%."
        c.main.write_text(c.old+"\n"+quote+"\n",encoding="utf-8")
        c.key()
        path = c.root/"key-0.json"
        change = dict(approval="Agreed",reason="Original is now second.",replacement="F4",retained=True)
        reg.write(path,dict(rg.read(path),first_figure="F4",figure_changes={"F3":change}))
        evidence = self.open()
        self.assertEqual(evidence["first_figure"],"F4")
        self.assertEqual(evidence["figure"],["F4","F3"])
        self.assertEqual(evidence["reader_files"]["current"],["F1","F2","F4","F3"])
        self.assertIn(dict(previous=["F3"],current=["F3"]),c.draft["components"])
        c.lock()
        decision = c.decide()
        decision["numeric"] = {"change-1":dict(meaning="Updated arms",location="Table",evidence="Rechecked.",
            status="corrected",approval="Agreed",
            quotes=[dict(file="F3",visual_check="Checked",quote=quote),dict(file="F1",quote=quote)])}
        reg.write(c.decision,decision)
        self.assertEqual(c.call("regression-finish")["state"],"pass")
        self.assertEqual(c.call("regression-check")["state"],"pass")

    def test_removed_illustration_has_context_but_never_a_revised_locator(self):
        c = self.c
        self.freeze()
        c.main.write_text(c.old+"\nAn extra explanation.\n",encoding="utf-8")
        c.key()
        path = c.root/"key-0.json"
        change = dict(approval="Agreed",reason="Only a historical copy.",replacement=None)
        reg.write(path,dict(rg.read(path),figure_changes={"F3":change}))
        evidence = self.open()
        self.assertEqual(evidence["reader_files"]["previous"],["F1","F2","F3"])
        self.assertEqual(evidence["reader_files"]["current"],["F1","F2"])
        self.assertFalse(evidence["figure"])

    def test_repeated_passages_are_balanced_as_well_as_roles(self):
        for n in range(1,8):
            scopes = {k:list(range(n)) for k in rg.revision.SIDES}
            components = [{k:[j] for k in scopes} for j in scopes["current"]]
            for seats in range(1,18):
                for seed in ("00","10","20","30"):
                    rows = rg.schedule(dict(workers=seats*3,nonce=seed),scopes,components)
                    balance = Counter()
                    for row in rows.values():
                        lead = 1 if row["current"]==row["order"][0] else -1
                        balance[row["role"]] += lead
                        if row["role"]=="sections":
                            for item in row["scope"]["A"]:
                                balance[item] += lead
                    self.assertEqual(len(balance),n+3)
                    self.assertLessEqual(max(map(abs,balance.values())),1)
        with self.assertRaisesRegex(ValueError,"both sides"):
            rg.schedule(dict(workers=3,nonce="0"),dict(previous=[],current=["a"]))

    def test_legacy_dispatch_cannot_revive_private_or_replaced_inputs(self):
        plan = dict(files=[dict(id="F1",role="main",path="article.md"),
                           dict(id="F2",role="figure",hash="original",path="plot.svg"),
                           dict(id="F3",role="companion",path="numbers.json")])
        task = dict(current="A",scope={"A":["F1.L1-2"],"B":["F2"]})
        draft = dict(evidence=dict(figure=[]),jobs=dict(R1=task))
        rg.check_legacy_packet(plan,draft)
        for locators in (["F2"],["F3"],["F1.L1-2","F3"],[]):
            task["scope"]["A"] = locators
            with self.assertRaisesRegex(ValueError,"Legacy reader"):
                rg.check_legacy_packet(plan,draft)

    def test_cannot_retain_an_absent_or_withdrawn_visual(self):
        plan = dict(files=[dict(id=tag,role="figure",hash="original") for tag in ("F3","F4")])
        for flags,active in [(dict(replacement=None,retained=True),["F3","F4"]),
                             (dict(replacement="F4",retained=True),["F4"]),
                             (dict(replacement="F4",retained="false"),["F3","F4"])]:
            change = dict(approval="Agreed",reason="Updated order.",**flags)
            with self.assertRaises(ValueError):
                rg.freeze_figures(plan,dict(figure=active),dict(figure_changes={"F3":change}))
