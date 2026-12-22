"""Release checks for quoted, retained and withheld transfer evidence."""
import os
from pathlib import Path
import tempfile
import unittest

import test_deep_review as fixture
import ms_review as review
import ms_transfers as transfers


CLAIM = "The estimate increased."
LIMIT = "The effect was uncertain."
DESIGN = "The validation used a separate cohort."


class TransferEvidence(unittest.TestCase):
    def test_every_visible_copy_uses_its_own_qualifier(self):
        key = "F1.3-3"
        row = dict(ids=[key], protected=True, claim_anchor=CLAIM, qualifier=LIMIT)
        good = CLAIM + " " + LIMIT
        check = lambda body: transfers.protection_status([row], good + "\n\n" + body)
        for text in ("The **estimate** increased.", "The [estimate](path) increased.",
                     "The estimate [increased](url).", "The __estimate__\nincreased.",
                     "The estimate [increased][id].\n\n[id]: url",
                     CLAIM + " [details][" + LIMIT + "]\n\n[" + LIMIT + "]: details.md",
                     'The estimate increased. [details](url "' + LIMIT + '")',
                     "The estimate [increased](url\n \"Title\").",
                     "The estimate <em>increased</em>.",
                     CLAIM + " [details][The effect was\nuncertain.]\n\n[" + LIMIT + "]: details.md",
                     "Item | Value\n--- | ---\nA | " + CLAIM + "\nB | " + LIMIT,
                     "Item | Value\n--- | ---\n" + CLAIM + "\n" + LIMIT):
            with self.subTest(text=text):
                self.assertEqual(check(text), {key: "unqualified"})
        self.assertEqual(check("The **estimate** increased. The [effect](data) was uncertain."), {})
        self.assertEqual(check("A | " + good), {})
        row["qualifier"] = "effect was uncertain"
        self.assertEqual(check(CLAIM + " The sideeffect was uncertain."), {key: "unqualified"})
        with self.assertRaisesRegex(ValueError, "separate"):
            transfers.check_anchors(dict(row, qualifier="The **estimate** increased."))

    def test_hidden_and_preexisting_destination_lines(self):
        prior = transfers._live_lines("The **estimate** increased.")
        for raw in (CLAIM, "The [estimate](new) increased.", "[details][" + LIMIT + "]\n\n[" + LIMIT + "]: link"):
            with self.assertRaisesRegex(ValueError, "approved section"):
                transfers._change_lines([raw.splitlines()[0]], transfers._live_lines(raw), prior, "CUT-01")
        raw = "The [effect](data) was uncertain."
        self.assertEqual(transfers._change_lines([raw], transfers._live_lines(raw), prior, "CUT-01")[1], {LIMIT})

    def test_path_alias_duplicate_and_rejected_prerequisite(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp)/"main.md", Path(tmp)/"other.md"
            a.write_text("Body.", encoding="utf-8")
            try:
                os.link(a, b)
            except OSError as exc:
                self.skipTest(str(exc))
            with self.assertRaisesRegex(ValueError, "alias"):
                transfers.transfer_paths(dict(archive_excluded=False, sources=[
                    dict(role="main", path=str(a)), dict(role="archive", path=str(b))]))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            transfers.archive_records("## [CUT-01] One\n## [CUT-01] Two\n")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            transfers.archive_records("Restored [CUT-03] to main\nRestored [CUT-03] to main")
        with self.assertRaisesRegex(ValueError, "rejected prerequisite STR-01"):
            transfers.implementation_checks({"CUT-01":dict(fields={"Depends On":"STR-01"}),
                "STR-01":dict(fields={"Status":"rejected","Depends On":"none"})}, {"CUT-01":dict(state="applied")})

    def workflow(self, cls=fixture.Workflow):
        w = cls()
        self.addCleanup(w.doCleanups)
        w.setUp()
        return w

    def test_archive_uses_its_original_markdown_context(self):
        record = "## [CUT-02] Old\n### Verbatim Shelved Content\nExact evidence.\n"
        for prefix in ("<!--\n", "~~~\n", "Line without newline"):
            self.assertEqual(transfers.archive_records(record, prefix), ({}, set()))
        self.assertIn("CUT-02", transfers.archive_records(record, record)[0])
        self.assertFalse(transfers.archive_records("Never Restored [CUT-05] to main")[1])

    def test_duplicate_destination_and_missing_ids_on_real_receipts(self):
        w = self.workflow()
        w.edited()
        with self.assertRaisesRegex(ValueError, "Missing .*CUT-01"):
            review.receipts(w.d, w.p, None, w.backup)
        receipts = dict(w.edits)
        receipts["CUT-05"] = dict(receipts["CUT-05"], anchors=receipts["CUT-03"]["anchors"])
        fixture.save(w.proof, receipts)
        self.assertIn("already used", w.audit(fail=True))
        fixture.save(w.proof, w.edits)
        main = w.inputs[0]
        quote = w.edits["CUT-01"]["anchors"][0].replace("evidence", "**evidence**")
        main.write_text(main.read_text(encoding="utf-8")+"\n"+quote+"\n", encoding="utf-8")
        self.assertIn("still present", w.audit(fail=True))

    def test_dropped_quote_cannot_change_tiers(self):
        class MixedArchive(fixture.Workflow):
            def matrix(self):
                super().matrix()
                path = self.d/"claims.json"
                matrix = review.read(path)
                matrix["claims"]["C5"]["statement"] = "evidence for main, 5 observations."
                fixture.save(path, matrix)

        w = self.workflow(MixedArchive)
        w.verdicts({"CUT-05":"drop"})
        w.publish(True, skip=("CUT-05",))
        w.call("review-finish")
        w.backup = w.home/"backup"
        w.call("snapshot", "--out", w.backup, "--files", *w.inputs, "--json")
        w.proof = w.d/"receipts.json"
        fixture.save(w.proof, {r["card"]:dict(state="deferred", reason="Later.")
                               for r in w.rows if r["card"]!="CUT-05"})
        main, supp, archive = w.inputs
        proof = archive.read_text(encoding="utf-8").splitlines()[2]
        main.write_text(main.read_text(encoding="utf-8")+"\n"+CLAIM+" "+LIMIT+"\n", encoding="utf-8")
        self.assertEqual(w.audit()["checked"], 5)
        body = supp.read_text(encoding="utf-8")
        for quote in (proof, proof.replace("evidence", "**evidence**"), proof.split(" ", 1)[1]):
            supp.write_text(body+"\n"+quote+"\n", encoding="utf-8")
            self.assertIn("CUT-05: withheld", w.audit(fail=True))

    def test_account_for_the_retained_prerequisite_and_each_exception(self):
        class Mixed(fixture.Workflow):
            def matrix(self):
                super().matrix()
                path = self.d/"claims.json"
                matrix = review.read(path)
                claims = matrix["claims"]
                claims["C7"] = dict(claims["C3"], statement=DESIGN, cards=[])
                claims["C8"] = dict(claims["C3"], statement="Response improved after treatment.",
                                    use="withhold", context={"CUT-03":"Quote only as refuted."})
                claims["C9"] = dict(claims["C3"], statement="Scores increased after adjustment.",
                                    use="withhold", corrections={"CUT-03":"Explain the correction."})
                claims["C3"]["depends"] = ["C7"]
                self.rows[2]["excluded_claims"] = {"C7":"The design remains in the supplement."}
                fixture.save(path, matrix)
                fixture.save(self.d/"placements.json",self.rows)

        w = self.workflow(Mixed)
        main, supp, _ = w.inputs
        phrase = "supplement evidence for main, 3 observations."
        original = supp.read_text(encoding="utf-8")
        supp.write_text(original.replace(phrase, phrase+" "+DESIGN+" Response improved after treatment. "
                                          "Scores increased after adjustment."), encoding="utf-8")
        w.edited()
        self.assertIn("C7 must remain", w.audit(fail=True))
        base = supp.read_text(encoding="utf-8")
        supp.write_text(base+"\n"+DESIGN+"\n", encoding="utf-8")
        self.assertIn("CUT-03", w.audit()["diff_audit"])
        replacement = "The validation cohort was separate."
        supp.write_text(base+"\n"+replacement+"\n", encoding="utf-8")
        w.edits["CUT-03"]["retained_claims"] = {"C7":{"F2":replacement}}
        body = main.read_text(encoding="utf-8")
        fixture.save(w.proof, w.edits)
        main.write_text(body+"\n"+DESIGN+"\n", encoding="utf-8")
        self.assertIn("excluded claim C7", w.audit(fail=True))
        for cid, statement in (("C8","Response improved after treatment."), ("C9","Scores increased after adjustment.")):
            with self.subTest(cid=cid):
                qualifier = "This assertion was withdrawn."
                w.edits["CUT-03"]["claim_qualifiers"] = {cid: qualifier}
                fixture.save(w.proof, w.edits)
                main.write_text(body+"\n"+statement+"\n\n"+qualifier+"\n", encoding="utf-8")
                self.assertIn("claim_qualifiers["+cid+"]", w.audit(fail=True))
                main.write_text(body+"\n"+statement+" "+qualifier+"\n", encoding="utf-8")
                self.assertIn("CUT-03", w.audit()["diff_audit"])
