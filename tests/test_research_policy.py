"""Small exhaustive checks of experiment priorities and budget boundaries."""
from copy import deepcopy
from fractions import Fraction
from itertools import permutations, product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared" / "scripts"))
from ms_research_policy import UNITS, add, cost, rank


def idea(key="trial", **updates):
    item = dict(id=key, impact=4, information=4, feasibility=3, purpose="replication",
                run=dict(wall_seconds=1, cpu_seconds=1), verify=dict(wall_seconds=1, cpu_seconds=1))
    item.update(updates)
    return item


class ResearchPolicy(unittest.TestCase):
    def test_resources(self):
        self.assertEqual(UNITS, ("wall_seconds", "cpu_seconds", "gpu_seconds", "api_calls", "cost_cents"))
        self.assertEqual(add(), dict.fromkeys(UNITS, 0))
        for work in ("cpu_seconds", "gpu_seconds", "api_calls"):
            raw = {"wall_seconds": 1, work: 2}
            self.assertEqual(cost(raw, estimate=True), dict(dict.fromkeys(UNITS, 0), **raw))
            self.assertEqual(add(raw, raw, {}), cost({"wall_seconds": 2, work: 4}))
        for raw in ({}, {"cpu_seconds": 1}, {"wall_seconds": 1, "cost_cents": 10}):
            with self.assertRaises(ValueError):
                cost(raw, estimate=True)

    def test_invalid_budget_cannot_be_cancelled_or_ignored(self):
        for bad in (None, [], {"seconds": 1}, {"budget": 0}):
            with self.assertRaises(ValueError):
                rank([], bad)
        for key, value in product(UNITS, (-1, True, False, "2", 0.0, float("inf"), float("nan"), None)):
            with self.assertRaises(ValueError):
                add({key: 10}, {key: value})

    def test_validation_even_on_empty_budget(self):
        self.assertEqual(rank([], {}), [])
        for bad in (None, {}, [None], [idea(), idea()], [idea(" ")], [idea(7)]):
            with self.assertRaises(ValueError):
                rank(bad, {})
        for key in idea():
            incomplete = idea()
            del incomplete[key]
            with self.assertRaises(ValueError):
                rank([incomplete], {})
        for key, bad in product(("impact", "information", "feasibility"),
                                (0, 6, 1.0, True, "2", float("nan"), None)):
            with self.assertRaises(ValueError):
                rank([idea(**{key: bad})], {})
        for changes in (dict(purpose="publish"), dict(purpose=[]), dict(run={}),
                        dict(verify={"wall_seconds": 1}), dict(run={"api_calls": 1})):
            with self.assertRaises(ValueError):
                rank([idea(**changes)], {})

    def test_every_resource_can_bind_in_verification(self):
        item = idea(verify=dict(wall_seconds=1, cpu_seconds=1, gpu_seconds=2, api_calls=2, cost_cents=2))
        for limits in product(range(4), repeat=5):
            budget = dict(zip(UNITS, limits))
            blocked = [key for key, n in budget.items() if n < 2]
            # Independent rational calculation of the largest combined share.
            if min(limits):
                pressure = max(Fraction(2, n) for n in limits)
                expected = int(37000 / (1 + pressure))
            else:
                expected = 0
            self.assertEqual(rank([item], budget), [
                dict(id="trial", reserve=dict.fromkeys(UNITS, 2), blocked=blocked, score=expected)])
        # A one-unit overrun is visible even beyond floating point precision.
        n = 10 ** 30
        row = rank([idea(run=dict(wall_seconds=n, cpu_seconds=1))],
                   dict(wall_seconds=n, cpu_seconds=10))[0]
        self.assertEqual((row["score"], row["blocked"]), (18499, ["wall_seconds"]))

    def test_all_ratings_and_purposes(self):
        queue = []
        expected = []
        for bonus, purpose in enumerate(("exploration", "sensitivity", "replication", "falsification")):
            for i, j, k in product(range(1, 6), repeat=3):
                key = f"{purpose}-{i}{j}{k}"
                queue.append(idea(key, impact=i, information=j, feasibility=k, purpose=purpose))
                expected.append((i == 1 or j == 1, -500 * (4*i + 4*j + k + bonus), key))
        rows = rank(queue, dict(cpu_seconds=2, wall_seconds=2))
        self.assertEqual([(r["blocked"], r["score"], r["id"]) for r in rows],
                         [(["low_value"] if low else [], -score, key)
                          for low, score, key in sorted(expected)])

    def test_equal_bottleneck_prefers_lower_total_reservation(self):
        slow = dict(cpu_seconds=20, wall_seconds=20)
        light = dict(cpu_seconds=1, wall_seconds=20)
        rows = rank([idea("a", run=slow, verify=slow), idea("z", run=light, verify=light)],
                    dict(cpu_seconds=100, wall_seconds=100))
        self.assertEqual(rows[0]["score"], rows[1]["score"])
        self.assertEqual([r["id"] for r in rows], ["z", "a"])

    def test_order_and_direction_neutrality(self):
        items = [idea("b", outcome="positive"), idea("a", outcome="negative"),
                 idea("z", outcome="null"), idea("c", impact=1, information=1),
                 idea("d", impact=5, verify=dict(wall_seconds=3, api_calls=1))]
        budget = dict(cpu_seconds=2, wall_seconds=2)
        original = deepcopy((items, budget))
        for perm in permutations(items):
            rows = rank(list(perm), budget)
            self.assertEqual([r["id"] for r in rows], ["a", "b", "z", "c", "d"])
            self.assertEqual({r["score"] for r in rows[:3]}, {18500})
        self.assertEqual(rows[-1]["blocked"], ["wall_seconds", "api_calls"])
        self.assertEqual((items, budget), original)
        self.assertEqual(rank([idea(impact=1)], {})[0]["blocked"],
                         ["wall_seconds", "cpu_seconds", "low_value"])
