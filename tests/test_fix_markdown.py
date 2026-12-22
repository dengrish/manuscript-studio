"""Regression cases for Markdown boundaries and link planning. No installer writes."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared" / "scripts"))
import install
from ms_core import (
    BRACKET_CITE_RE, collect_link_ref_labels, heading_level, mask_spans, parse_frontmatter,
    scan_markdown, unmask_spans, write_text_atomic,
)


class MarkdownBoundaries(unittest.TestCase):
    def assert_rewrite(self, text, expected):
        """Read and edit independently, checking raw round trips as well as extracted IDs."""
        lines, fence, math = scan_markdown(text)
        self.assertFalse(fence or math or lines[-1].ends_in_comment)
        labels = collect_link_ref_labels(lines)
        output = []
        for ln in lines:
            if ln.is_opaque or ln.in_refs:
                output.append(ln.raw)
                continue
            observed, _ = mask_spans(ln.prose_text, defined_link_refs=labels)
            masked, saved = mask_spans(
                ln.text, protected_spans=ln.protected_spans, mask_comments=True,
                starts_in_comment=ln.starts_in_comment, defined_link_refs=labels,
            )
            self.assertEqual(BRACKET_CITE_RE.findall(observed), BRACKET_CITE_RE.findall(masked))
            self.assertEqual(unmask_spans(masked, saved), ln.text)
            replaced = BRACKET_CITE_RE.sub(lambda m: "[9]", masked)
            output.append(unmask_spans(replaced, saved) + ln.raw[len(ln.text):])
        self.assertEqual("".join(output), expected)

    def test_atx_boundaries_and_setext_exit(self):
        for spaces in range(4):
            indent = spaces * " "
            for head, lvl in ((indent+"## Methods ##", 2), ("Methods\n=========", 1),
                              ("Methods\n---", 2)):
                text = (indent + "## References\n[1] A\n[2] B\n\n### Collections\n[3] C\n\n"
                        + head + "\nSee [1].")
                with self.subTest(head=head, indent=indent):
                    self.assert_rewrite(text, text.replace("See [1]", "See [9]"))
                    title = next(x for x in scan_markdown(text)[0] if "Methods" in x.text)
                    self.assertEqual((title.heading_level, title.heading_text), (lvl, "Methods"))
        self.assertEqual(heading_level("    ## Methods"), 0)
        self.assert_rewrite("References\n==========\n[1] Author\n---\n# Results\n[1]",
                            "References\n==========\n[1] Author\n---\n# Results\n[9]")

    def test_quote_indent_and_closed_fence(self):
        literal = ("    ## References\n    print([1])\n\n\tprint([1])\n"
                   "> > ~~~python\n> > print([1])\n> > ~~~\n"
                   "   ```\n    ```\nprint([1])\n  ```\n")
        self.assert_rewrite(literal + "See [1]", literal + "See [9]")
        self.assertTrue(scan_markdown("```\n    ```")[1])

    def test_soft_wrap_literals_and_surrounding_prose(self):
        before = ("Read [1] and ``code \r\n<!-- [2] ` $$\r\n[3]`` here [4].\r\n"
                  "A [link](\n  <stats[1].pdf>\n  \"Index [2]\") then [5].\n"
                  "Before [6] <img src=\"plots[3].png\"\n title=\"[4] >\"/> after [7].\n")
        self.assert_rewrite(before, before.replace("Read [1]", "Read [9]").replace("here [4]", "here [9]")
                            .replace("then [5]", "then [9]").replace("Before [6]", "Before [9]")
                            .replace("after [7]", "after [9]"))

    def test_multiline_numeric_label_and_inequality(self):
        before = ("Read [1](\n  stats[2].pdf) and [3].\n"
                  "If x<y and P>0.1, see [4].")
        self.assert_rewrite(before, before.replace("[3]", "[9]").replace("[4]", "[9]"))
        line = scan_markdown(before)[0][-1]
        self.assertEqual(line.prose_text, line.text)

    def test_raw_html_verbatim_and_visible_neighbors(self):
        from ms_core import check_unclosed_blocks

        before = ("Before [1] <CODE class='x'>print([2])</code> see [3].\n"
                  "<pre><code>\n\n## References\n```\nprint([4])\n</code></pre> after [5].")
        self.assert_rewrite(before, before.replace("[1]", "[9]").replace("[3]", "[9]").replace("[5]", "[9]"))
        self.assertEqual(check_unclosed_blocks(*scan_markdown(before), "ok.md"), [])
        errors = check_unclosed_blocks(*scan_markdown("text\n<pre>\nx"), "d.md")
        self.assertIn("d.md:2: Unclosed HTML literal <pre>", errors[0])

    def test_renumber_and_preflight_share_boundaries(self):
        from test_manuscript_studio import preview_fixture, run_cli

        with tempfile.TemporaryDirectory() as td:
            draft = Path(td) / "draft.md"
            code = ("    print([1])\n\n> ```\n> print([1])\n> ```\n\n"
                    "Use `print(\n[1])` here.\n\n[doc]: <stats[1].pdf>\n\n"
                    "<pre>\nprint([1])\n</pre>\n\n<code>print([1])</code>\n\n")
            for title in ("   ## Methods", "Methods\n======="):
                with self.subTest(title=title):
                    initial = "# Study\n\nSee [2] then [1].\n\n" + code + "## References\n\n[1] A\n[2] B\n\n"
                    initial += title + "\nSee [1].\n"
                    draft.write_text(initial, encoding="utf-8")
                    cp = preview_fixture("renumber", "--draft", str(draft), "--citations")
                    self.assertEqual(cp.returncode, 0, cp.stderr)
                    final = draft.read_text(encoding="utf-8")
                    self.assertIn(code, final)
                    self.assertIn("[1] B\n[2] A", final)
                    self.assertTrue(final.endswith(title+"\nSee [2].\n"))
                    draft.write_text(final + "Missing [42].\n", encoding="utf-8")
                    pre = run_cli("preflight", "--draft", str(draft), "--json")
                    self.assertEqual(pre.returncode, 1, pre.stdout)
                    self.assertIn("42", str(json.loads(pre.stdout)["HARD_INVARIANTS"]["blockers"]))

    def test_links_escapes_and_numeric_citations(self):
        literal = ("[1]: example.md\n[fig]: <stats[2].pdf>\n[other]:\n  example[4].md\n"
                   "[1][] [test][1] [1] [2][fig] ![sample [2]](fig(a)[3].png) "
                   "Link [alt [3]](foo(1)[1].pdf) <img src='[4]'/> \\[2] ")
        self.assert_rewrite(literal + "[ATP][3] and [2][4]", literal + "[ATP][9] and [9][9]")

    def test_frontmatter_and_horizontal_rule(self):
        front = "---\nabstract: |\n  ## Methods\n  Citation [2].\n---\n"
        self.assert_rewrite(front + "See [1].", front + "See [9].")
        not_front = "---\nNote: draft\n# Title\n\n## Results\nSee [1].\n---\n"
        self.assert_rewrite(not_front, not_front.replace("[1]", "[9]"))

    def test_double_quoted_filename_and_yaml_comment(self):
        name = 'draft " #2".md'
        q = json.dumps(name)
        data, _, _ = parse_frontmatter(
            f'---\nfiles:\n  - {q} # note\nother: [{q}, "b"]\nhashes:\n  {q}: abc\n---\n')
        self.assertEqual(data, dict(files=[name], other=[name, "b"], hashes={name: "abc"}))

    def test_math_start_and_end(self):
        lines = scan_markdown("$$\n## References\n$$\nText.")[0]
        self.assertEqual([(x.starts_in_math, x.ends_in_math) for x in lines],
                         [(False, True), (True, True), (True, False), (False, False)])
        self.assertFalse(any(x.in_refs for x in lines))
        tail = scan_markdown("$$\nX > 0\n$$ <!-- author reminder --> visible")[0][-1]
        self.assertEqual(tail.clean_text, "$$  visible")
        self.assertEqual(tail.prose_text, tail.clean_text)

    @unittest.skipIf(os.name == "nt", "Windows path-length settings vary")
    def test_long_basename_stages_and_preserves_mode(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / ("x"*247 + ".md")
            p.write_text("before", encoding="utf-8")
            p.chmod(0o640)
            write_text_atomic(p, "after")
            self.assertEqual((p.read_text(encoding="utf-8"), p.stat().st_mode & 0o777), ("after", 0o640))
            self.assertEqual(list(p.parent.iterdir()), [p])


@unittest.skipIf(os.name == "nt", "Requires directory symlinks")
class InstallerPlanning(unittest.TestCase):
    def test_aliases_retired_links_and_conflicts(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            src = home / "repo" / "skills"
            directory = home / "skills"
            alias = home / "alias"
            directory.mkdir()
            alias.symlink_to(directory)
            skill = src / "ms-current"
            skill.mkdir(parents=True)
            plan = [("agents", skill, directory / skill.name), ("codex", skill, alias / skill.name)]
            with mock.patch.object(install, "SKILLS_DIR", src):
                self.assertEqual([x[1] for x in install._plan_install(plan, force=False)], ["create"])
                conflict = [*plan, ("other", src / "ms-other", directory / skill.name)]
                with self.assertRaisesRegex(RuntimeError, "Conflicting sources"):
                    install._plan_install(conflict, force=True)
                with self.assertRaisesRegex(RuntimeError, "Conflicting sources"):
                    install._plan_uninstall(conflict)
                (directory / skill.name).symlink_to(skill)
                (directory / "ms-retired").symlink_to(src / "ms-retired")
                (directory / "ms-foreign").symlink_to(home / "other" / "ms-foreign")
                (directory / "ms-alias").symlink_to(src / "ms-retired")
                stale = install._retired_links(install._unique_plan(plan))
                self.assertEqual([x[2].name for x in stale], ["ms-retired"])
                names = [x[3].name for x in install._plan_uninstall(plan)]
                self.assertEqual(names, ["ms-current", "ms-retired"])
                self.assertEqual(len(list(directory.iterdir())), 4)
