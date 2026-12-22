"""Scientific comparison, reader roles and mixed evidence on synthetic records."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared" / "scripts"))
import ms_position as pos
import test_deep_review as deep


class ScientificAlternatives(unittest.TestCase):
    def test_scientific_distinctions_survive(self):
        for left, right in (
            ("x > 0", "x < 0"), ("x > 0", "x ≥ 0"), ("x = 0", "x ≠ 0"),
            ("x = − 3", "x = 3"), ("x = -3", "x = +3"),
            ("p = 0.4", "p = 04"), ("p = 0.4", "p = 0.04"),
            ("x*y", "x/y"), ("x**2", "x*2"), ("x = X", "X = x"),
            ("P53", "p53"), ("pH", "ph"), ("TP53", "Tp53"),
            ("x_i", "xi"), ("CO", "Co"), ("S", "s"),
            ("x′ = y", "x = y"), ("x · y", "x y"), ("5 °C", "5 C"),
        ):
            with self.subTest(left=left, right=right):
                package = deep.position_package()
                for key in ("thesis", "abstract"):
                    package["finalists"]["incumbent"][key] = "Stabilisation follows when " + left
                    package["finalists"]["hidden"][key] = "Stabilisation follows when " + right
                pos.validate(package, ["C1"])

    def test_cosmetic_differences_do_not_suffice(self):
        for left, right in (
            ("Stabilisation follows when x > 0", "Stabilisation follows when x > zero"),
            ("Same result.", "Same result?"), ("Same result!", "SAME RESULT"),
            ("Observed **twice**!", "Observed twice."), ("*P* < 0.05", "$P$ < 0.05."),
            ("x <= -1", "x ≤ − 1"), ("x > 0", "x &gt; 0 <!-- note -->"),
        ):
            for key in ("thesis", "abstract"):
                with self.subTest(key=key, left=left, right=right):
                    package = deep.position_package()
                    package["finalists"]["incumbent"][key] = left
                    package["finalists"]["hidden"][key] = right
                    with self.assertRaisesRegex(ValueError, "distinct " + key):
                        pos.validate(package, ["C1"])


class PanelOrder(unittest.TestCase):
    def test_fourth_reader_held_does_not_hide_duplicates(self):
        names = ["hidden", "incumbent"]
        checks = [deep.compare_position(names) for _ in range(3)]
        checks.append(dict(verdict="hold", reason="Earlier exposure."))
        with self.assertRaisesRegex(ValueError, "position:challenge.*rotate"):
            pos.check_comparisons(names, checks, panel=True)

    def test_rotations_use_original_seats_with_any_abstentions(self):
        # Construct all six assignments independently, then test every subset of passes.
        for n in range(2, 7):
            names = list(reversed(pos.LENSES[:n]))
            expected = []
            start = list(names)
            for _ in range(3):
                expected.extend([deep.compare_position(start), deep.compare_position(start, True)])
                start = start[1:] + start[:1]
            for mask in range(64):
                passing = [i for i in range(6) if mask & (1 << i)]
                checks = [v if i in passing else dict(verdict="hold", reason="Recused.")
                          for i, v in enumerate(expected)]
                with self.subTest(n=n, passed=passing):
                    self.assertEqual(pos.check_comparisons(names, checks, panel=True),
                                     sorted(names) if mask == 63 else [])
                    if len(passing) > 1:
                        last = passing[-1]
                        checks[last] = dict(expected[last], order=expected[last]["order"][::-1])
                        with self.assertRaisesRegex(ValueError, "rotate"):
                            pos.check_comparisons(names, checks, panel=True)

    def test_sparse_keys_preserve_perspective_in_status_and_report(self):
        package = deep.position_package()
        options = package["finalists"]
        vote = deep.compare_position(options, True)
        with self.assertRaisesRegex(ValueError, "position:challenge review of novelty: missing focus"):
            pos.check_comparisons(options, [dict(vote, focus="")], panel=True,
                                  keys=["position:challenge"])
        decisions = {"position:challenge": vote, "claim:C1": {"verdict": "pass"}}
        eligible = pos.eligible(package, decisions, 7)
        report = pos.render(package, deep.strategy(), decisions, {}, eligible)
        self.assertIn("Independent comparison 2", report)
        self.assertIn("Novelty — " + vote["focus"], report)
        for keys in ([], ["unknown"], ["position", "position"]):
            with self.subTest(keys=keys), self.assertRaises(ValueError):
                pos.check_comparisons(options, [vote], panel=True, keys=keys)


class MixedAssessment(unittest.TestCase):
    def setUp(self):
        graph = {"C1": dict(depends=[]), "C2": dict(depends=[]),
                 "C3": dict(depends=["C2"]), "C4": dict(depends=["C3"])}
        self.base = dict(claims=list(graph), choice="incumbent", experiments=["EXP-01"],
                         graph=graph, targets={"EXP-01": ["C1", "C2"]})
        self.row = dict(effect="changes", reason="Subgroup remains uncertain.",
                        audit="Rechecked the source.", central=True, verified=True,
                        auditor="replicator", finding="Main effect reproduced, subgroup uncertain.",
                        outcome="PARTIAL_OR_NARROWED", links=dict(C1="confirms", C2="narrows"),
                        confirmation_reasons={"C1": "The original pooled contrast held."})
        options = deep.position_package()["finalists"]
        for row in options.values():
            row.update(addresses=["EXP-01"], delta="Remove the subgroup claim.",
                       evidence_check="Show the uninformative comparison.", claims=["C1", "EXP-01"],
                       support={"C1": "Replicated pooled contrast.", "EXP-01": "Uncertain subgroup."})
        self.record = dict(results={"EXP-01": self.row}, selected="hidden", authority="author",
                           approval="Approved the narrower claim.", implementation="Retain null results.",
                           change="Remove the claim in the subgroup.", strategy=deep.strategy("hidden"),
                           finalists=options, comparisons=[dict(deep.compare_position(options, bool(i)),
                                                              agent=f"reviewer-{i}") for i in range(2)])

    def evaluate(self, record=None):
        return pos.reconsider(self.base, {"EXP-01": self.row["outcome"]},
                              self.record if record is None else record, set())

    def test_reopen_and_retire_only_the_adverse_claim_and_dependents(self):
        with self.assertRaisesRegex(ValueError, "Reopen"):
            self.evaluate(dict(results=self.record["results"]))
        state = self.evaluate()
        self.assertEqual(state["choice"], "hidden")
        self.assertEqual(state["material"], ["EXP-01"])
        self.assertEqual(state["retired"], ["C2", "C3", "C4"])
        for old_claim in state["retired"]:
            record = deepcopy(self.record)
            record["finalists"]["hidden"].update(claims=[old_claim], support={old_claim: "Unsupported."})
            with self.assertRaises(ValueError):
                self.evaluate(record)

    def test_confirmation_does_not_restore_retired_dependencies(self):
        self.base["graph"]["C1"]["depends"] = ["C2"]
        with self.assertRaisesRegex(ValueError, "checked claims"):
            self.evaluate()

    def test_require_named_reasons_and_maintain_other_gates(self):
        for patch in (
            dict(confirmation_reasons=None), dict(confirmation_reasons={"C1": " "}),
            dict(confirmation_reasons={"C2": "Wrong target."}),
            dict(links={"C1": "confirms", "C2": "confirms"}, confirmation_reasons={}),
            dict(links={"C1": "confirms", "C2": "confirms", "C3": "narrows"},
                 confirmation_reasons={"C1": "Replicated.", "C2": "Also replicated."}),
            dict(links={"C2": "narrows"}), dict(verified=False), dict(outcome="FALSIFIED"),
            dict(outcome="NULL"), dict(outcome="NOT_RUN", effect="unchanged", verified=False),
        ):
            with self.subTest(patch=patch):
                original = deepcopy(self.row)
                self.row.update(patch)
                with self.assertRaises(ValueError):
                    self.evaluate()
                self.row.update(original)


if __name__ == "__main__":
    unittest.main()
