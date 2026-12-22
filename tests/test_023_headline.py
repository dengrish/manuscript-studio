"""Wave 7 mappings and final reuse of the same assertions in author-facing reports."""
import unittest

import test_deep_review as fixture
import ms_adjudication as audit
import ms_contribution as contribution
import ms_review as review


class Headline(unittest.TestCase):
    def test_role_claim_links(self):
        roles = {k: {"absent": "No such role."} for k in contribution.ROLES}
        roles["central"] = dict(account="The decrease is uncertain.", blocks=["A"])
        claims = {
            "C1": dict(statement="The decrease is uncertain.", blocks=["A"]),
            "C2": dict(statement="The increase is uncertain.", blocks=["A"]),
            "C3": dict(statement="An earlier method exists.", blocks=["B"]),
        }
        def check(links):
            contribution.validate_role_claims(dict(roles=roles), dict(role_claims=links), claims)
        for links in (None, {}, {"typo": ["C1"]}, {"central": []}, {"central": ["C4"]},
                      {"central": ["C1", "C1"]}, {"central": ["C1"], "empirical": ["C1"]},
                      {"central": ["C2"]}, {"central": ["C1", "C3"]}):
            with self.subTest(links=links), self.assertRaisesRegex(ValueError, "role_claims"):
                check(links)
        check({"central": ["C1"]})
        check({"central": ["C1"], "empirical": []})
        roles["central"]["blocks"] = ["B"]
        with self.assertRaisesRegex(ValueError, "repeated assertion"):
            check({"central": ["C3"]})
        roles["central"]["blocks"].append("A")
        with self.assertRaisesRegex(ValueError, "map the claims"):
            check({"central": ["C1"]})
        check({"central": ["C1", "C3"]})

    def test_challenge_and_inherited_objections(self):
        hierarchy = dict(roles={"central": dict(account="Claim in the headline.")})
        links = dict(role_claims={"central": ["C1"]})
        claims = {k: dict(use="supported", depends=deps, disposition="Withhold until verified.",
                          scope="One cohort", basis="A census", counterevidence="Sparse events.")
                  for k, deps in [("C1", ["C2"]), ("C2", ["C3"]), ("C3", [])]}
        for key in ("claim:C1", "challenge:C1", "claim:C3", "challenge:C3", "retirement"):
            with self.subTest(key=key):
                decisions = {"claim:" + cid: dict(verdict="pass") for cid in claims}
                decisions["hierarchy"] = dict(verdict="pass")
                if key == "retirement":
                    claims["C3"]["use"] = "withhold"
                else:
                    decisions[key] = dict(verdict="hold", reason="Missing event labels.", test="Audit events.")
                audit.propagate_claims(claims, decisions)
                blocked = audit.ineligible_claims(claims, decisions)
                roles = contribution.scientific_roles(hierarchy, links, blocked, decisions)
                self.assertEqual(roles["central"]["withheld"], ["C1"])
                text = "\n".join(contribution.brief(hierarchy, decisions, dict(scientific_roles=roles), claims))
                self.assertNotIn("**Central contribution**", text)
                self.assertIn("disputed interpretation", text)
                if key.endswith("C3") or key == "retirement":
                    self.assertIn("C1 → C2 → C3", text)
                self.assertIn("Withhold until verified." if key == "retirement" else "Missing event labels.", text)

    def test_no_priority_from_no_match_and_no_endorsement_without_links(self):
        hierarchy = dict(roles={"central": dict(account="The comparison is informative.")})
        decisions = {"hierarchy": dict(verdict="pass", priority_scope="no-match")}
        claims = {"C1": dict(scope="One sample", basis="Counted", counterevidence="Sparse events")}
        roles = contribution.scientific_roles(hierarchy, dict(role_claims={"central": ["C1"]}), set(), decisions)
        current = contribution.brief(hierarchy, decisions, dict(scientific_roles=roles), claims)
        self.assertIn("Priority remains unestablished.", " ".join(current))
        previous = contribution.brief(hierarchy, decisions, {}, claims)
        self.assertNotIn("**Central contribution**", " ".join(previous))

    def test_published_headline_and_mixed_passage(self):
        for challenged in ("C1", "C2"):
            with self.subTest(challenged=challenged):
                w = fixture.Workflow()
                w.setUp()
                try:
                    self._review(w, challenged)
                finally:
                    w.doCleanups()

    def _review(self, w, challenged):
        w.plan(35)
        for item in w.rows:
            item["to"] = w.p["blocks"][item["ids"][0]]["tier"]
            for field in ("card", "destination", "heading", "target", "ripple", "cost", "provenance"):
                item.pop(field, None)
        statement = "The paired comparison detects missed events."
        w.rows[0]["claim"] = statement
        w.before_wave(6)
        w.fill()
        w.hierarchy()
        hierarchy = review.read(w.d/"hierarchy.json")
        hierarchy["roles"]["central"]["account"] = statement
        fixture.save(w.d/"hierarchy.json", hierarchy)
        w.call("review-advance")
        w.fill()
        w.publish()
        w.matrix()
        fixture.save(w.d/"placements.json", w.rows)
        matrix = review.read(w.d/"claims.json")
        matrix["claims"]["C2"].update(risk="headline", blocks=w.rows[0]["ids"])
        fixture.save(w.d/"claims.json", matrix)
        path = w.d/"presentation.json"
        presentation = review.read(path)
        fixture.save(path, dict(presentation, role_claims={}))
        self.assertIn("role_claims", w.call("review-advance", fail=True))
        self.assertFalse((w.d/"wave-7.json").exists())
        presentation["role_claims"]["application"] = ["C2"]
        fixture.save(path, presentation)
        w.call("review-advance")
        w.fill()
        for path in (w.d/"inbox").glob("W8-*.json"):
            agent = review.read(path)
            check = agent["checks"].get("challenge:" + challenged)
            if check:
                check.update(verdict="hold", reason="No event labels available.", result="Detection unverified.")
                fixture.save(path, agent)
        status = w.call("review-advance")
        w.publish(True)
        final = w.call("review-finish")
        self.assertEqual(final, w.call("review-finish", "--check"))
        self.assertEqual(status["comprehension"], final["comprehension"])
        self.assertEqual(final["comprehension"]["verdict"], "pass")
        roles = final["comprehension"]["scientific_roles"]
        summary = (w.d/"SUMMARY.md").read_text(encoding="utf-8")
        evidence = (w.d/"claims.md").read_text(encoding="utf-8")
        detail = (w.d/"CONTRIBUTION.md").read_text(encoding="utf-8")
        placements = (w.d/"PLACEMENT.md").read_text(encoding="utf-8")
        self.assertIn("contribution role central", evidence)
        self.assertIn("**Withheld in source** — " + challenged, placements)
        self.assertIn("**Withheld in source** — " + challenged, summary)
        self.assertIn(statement, summary[:600])
        if challenged == "C1":
            self.assertEqual(roles["central"]["status"], "withheld")
            self.assertIn("No event labels available.", summary[:600])
            self.assertNotIn("**Central contribution**", summary)
            self.assertIn("**Central** — **Disputed interpretation · withheld C1**", detail)
            self.assertIn("**Application** — **Supported · C2**", detail)
        else:
            self.assertEqual(roles["central"]["status"], "supported")
            self.assertIn("**Central contribution** — " + statement, summary)
            self.assertIn("**Evidence for C1**", summary[:600])
            self.assertIn("**Withheld roles** — application", summary[:600])
            self.assertIn("**Application** — **Disputed interpretation · withheld C2**", detail)
