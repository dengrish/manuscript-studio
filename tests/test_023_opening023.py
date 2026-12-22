"""Reader-facing scope, immutable opening evidence and visible anchors."""

from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared" / "scripts"))
import ms_clarity as clarity
import ms_comprehension as story
import ms_contribution as contribution
import ms_review as review
import ms_revision as revision
import test_deep_review as fixture


class ReaderEvidence(unittest.TestCase):
    def plan(self, body):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        source = Path(tmp.name) / "main.md"
        source.write_text(body, encoding="utf-8")
        files = [dict(id="F1", role="main", path=str(source))]
        return dict(schema=7, sections=clarity.sections(files), sources=files)

    def workflow(self):
        w = fixture.Workflow()
        w.setUp()
        self.addCleanup(w.doCleanups)
        return w

    def test_live_opening_requires_nested_validation_even_with_confirmation(self):
        w = self.workflow()
        first = "The tuned score improved."
        body = first + "\n\n### Validation\n\nNo advantage survived independent evaluation."
        w.inputs[0].write_text("# Prediction\n\n## Abstract\n\n" + body +
                               "\n\n## Introduction\nPrior comparisons.\n", encoding="utf-8")
        w.call("review-plan", "--workers", 25, "--draft", w.inputs[0], "--venue", "Test", "--no-archive")
        w.reference()
        path = w.d / "advance.json"
        key = review.read(path)
        key["figure"] = {"absent": "No display."}
        for excerpt, end, fail in ((first, 5, True), (body, 9, False)):
            for extra in ({}, dict(lines=[5, end], confirmed="Checked source.")):
                fixture.save(path, dict(key, abstract=dict(text=excerpt, **extra)))
                result = w.call("review-status", fail=fail)
                if fail:
                    self.assertIn("abstract:", result)

    def test_native_openings_and_explicit_end(self):
        content = "Training improved.\n\n**Results**\n\nNo gain in validation."
        for heading in ("## Summary", "## Structured Abstract", "Abstract\n--------"):
            with self.subTest(heading=heading):
                source = ("# Trial\n\n" + heading + "\n\n" + content +
                          "\n\n<!-- END-ABSTRACT -->\n\nA different question.\n\n## Results\nFull report.")
                plan = self.plan(source)
                key = dict(title={"text": "# Trial"}, abstract={"text": content}, figure={})
                contribution.opening_sources(plan, key, source)
                with self.assertRaisesRegex(ValueError, "abstract"):
                    contribution.opening_sources(plan, dict(key, abstract={"text": "Training improved."}), source)
                intro = [u for u in plan["sections"].values() if u["title"] == "Introduction"]
                self.assertEqual(len(intro), 1)
                n = source.splitlines().index("A different question.") + 1
                self.assertEqual(intro[0]["content"], [n])
                self.assertEqual(sum(n in u["content"] for u in plan["sections"].values()), 1)

    def test_closing_summary_is_not_an_opening(self):
        source = "# Trial\n## Introduction\nQuestion.\n## Summary\nClosing result."
        plan = self.plan(source)
        for extra in ({}, dict(lines=[5, 5], confirmed="Closing summary.")):
            key = dict(title={"text": "# Trial"}, abstract=dict(text="Closing result.", **extra), figure={})
            with self.assertRaisesRegex(ValueError, "abstract"):
                contribution.opening_sources(plan, key, source)

    def test_caption_alone_fails_but_inline_table_and_verified_caption_work(self):
        caption = "**Fig. 1 | Fault counts.** Five faults were induced."
        table = "Group | Faults\n--- | ---\nControl | 5"
        source = "# Paper\n## Abstract\nA finding.\n## Results\nA test.\n" + caption + "\n" + table
        plan = self.plan(source)
        key = dict(title={"text": "# Paper"}, abstract={"text": "A finding."})
        single = dict(lines=[6, 6], confirmed="Checked.")
        with self.assertRaisesRegex(ValueError, "caption"):
            contribution.opening_sources(plan, dict(key, figure=dict(text=caption, **single)), source)
        contribution.opening_sources(plan, dict(key, figure=dict(source="F2", caption=caption, **single)), source)
        visual = dict(text=caption+"\n"+table, lines=[6, 9], confirmed="Full table.")
        contribution.opening_sources(plan, dict(key, figure=visual), source)

    def test_short_linked_units_have_verbatim_anchors_but_metadata_cannot_qualify(self):
        for sentence, hidden in (
                ("See [Zenodo](archive.md).", "archive.md"),
                ("[Code](code.md) and [data](data.md).", "code.md"),
                ('See [results](doc "hidden tooltip").', "hidden tooltip"),
                ("[Paper][hidden key]", "hidden key"),
                ("[Nested [trial] data](other(a).md)", "other(a).md"),
                ("See ![hidden image](plot.png) the chart.", "hidden image")):
            with self.subTest(sentence=sentence):
                plan = self.plan("# Paper\n## Data availability\n" + sentence + "\n\n[hidden key]: elsewhere")
                key, = plan["sections"]
                for fields in (dict(keep="Concise."), dict(obstacle="Ambiguous.", rewrite="Consult the record.")):
                    row = dict(takeaway="Availability.", original=sentence, preserve="Scope.", **fields)
                    clarity.validate(plan, {key: row})
                    with self.assertRaisesRegex(ValueError, "visible"):
                        clarity.validate(plan, {key: dict(row, original=hidden)})

    def test_code_is_readable_without_parsing_inner_headings_or_ledgers(self):
        for code in ("```python\n## References\nreturn max(xs)\n```", "~~~\nreturn max(xs)\n~~~",
                     "    return max(xs)"):
            source = "# Trial\n## Algorithm 1\n\n" + code + "\n\n## Proof\nThe minimum."
            plan = self.plan(source)
            self.assertEqual([u["title"] for u in plan["sections"].values()], ["Algorithm 1", "Proof"])
            self.assertEqual(len(revision.inventory(plan["sources"], "path")), 3)  # Includes the title.
            alg, proof = plan["sections"]
            row = dict(keep="Verbatim.", takeaway="Maximum.", original="return max(xs)", preserve="Direction.")
            for quote in ("return max(xs)", code):
                clarity.validate(plan, {alg: dict(row, original=quote), proof: dict(row, original="The minimum.")})
            if code.startswith("~~~"):
                with self.assertRaisesRegex(ValueError, "visible"):
                    clarity.validate(plan, {alg: dict(row, original="~~~"), proof: dict(row, original="The minimum.")})
        plan = self.plan("# Trial\n## Algorithm 1\n<script>hidden</script>\n## Proof\nThe minimum.")
        self.assertEqual([u["title"] for u in plan["sections"].values()], ["Proof"])

    def test_unmatched_production_directives_do_not_become_reader_evidence(self):
        for marker in ("<!-- FIGURE-PLACEHOLDER: hidden -->", "<!-- /FIGURE-PLACEHOLDER -->"):
            with self.subTest(marker=marker):
                plan = self.plan("# Trial\n\n" + marker + "\n\nReal evidence.")
                self.assertEqual(list(review.blocks(plan["sources"])), ["F1.5-5"])
                self.assertEqual(plan["sections"]["F1.L1"]["content"], [5])
                mixed = self.plan("# Trial\n\n" + marker + " Still visible.")
                self.assertEqual(mixed["sections"]["F1.L1"]["content"], [3])

    def test_reserve_excerpt_before_replication(self):
        for n in (8, 9, 10, 11, 25, 50, 100, 200):
            jobs = review.jobs(n, {"F1.1-1": {"tier": "main"}}, review.PRESETS["all"])
            story.assign(jobs, n)
            contribution.assign(jobs)
            first = [j for j in jobs if j["wave"] == 1]
            if len(first) > 1:
                self.assertTrue(any("whole_read" not in j and "opening_read" not in j for j in first))
            self.assertEqual(set(contribution.openings({"jobs": jobs}).values()), set(contribution.OPENINGS))

    def test_recall_uses_the_answers_even_if_an_extra_memory_field_is_null(self):
        w = self.workflow()
        w.plan(8)
        job = w.batch()[0]
        record = w.worker(job)
        record["contribution"]["memory"] = None
        fixture.save(w.d / "inbox" / (job["id"] + ".json"), record)
        w.before_wave(9)
        w.publish(True)
        w.call("review-finish")
        self.assertIn("See prompted recall above.", (w.d / "CONTRIBUTION.md").read_text(encoding="utf-8"))
        w.call("review-finish", "--check")
