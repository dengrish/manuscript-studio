"""Public CLI fixtures. Only synthetic strings, no version-dependent expectations."""
import re

DOSE = "| Group | Dose (mg) |\n|---|---|\n| A | 5 |"
CI = "95% CI of the mean was [2, 4]."
AUTHOR = "## Ethics\n\n[AUTHOR TO INSERT: consent and waiver details]"
PRIOR = "Findings [1].\n\n## References\n\n1. Source."
LEFT = "A: P < 0.05."
RIGHT = "A: P > 0.05."
ASSIGN = "A scored 17%, B scored 32%, C scored 68%."

# Each tuple of texts gives main, then optionally supplement. True requires a block.
AUDITS = {
    "plain": ((LEFT,), (RIGHT,), True),
    "unchanged": (("*P* < 0.05.",), ("*P* < 0.05.",), False),
    "emphasis": (("P < 0.05.",), ("*P* < 0.05.",), False),
    "percentage-emphasis": (("The rate was 24%.",), ("The rate was **24%**.",), False),
    "italic": (("*P* < 0.05.",), ("*P* > 0.05.",), True),
    "supp-after-refs": ((PRIOR, LEFT), (PRIOR, RIGHT), True),
    "bold-swap": (("**A** got 31%, **B** got 24%.",), ("**A** got 24%, **B** got 31%.",), True),
    "single": ((LEFT, "B: P > 0.05."), (RIGHT, "B: P > 0.05."), True),
    "paired": ((LEFT, "B: P > 0.05."), (RIGHT, "B: P < 0.05."), True),
    "concentration": (("We added 10 mg/mL.",), ("We added 10 mg/L.",), True),
    "sign": (("0.7 (95% CI [- 0.5, 1.0]).",), ("0.7 (95% CI [0.5, 1.0]).",), True),
    "swap": ((ASSIGN,), ("B scored 17%, A scored 32%, C scored 68%.",), True),
    "rotation": ((ASSIGN,), ("B scored 17%, C scored 32%, A scored 68%.",), True),
    "tex": ((r"$P\leq0.05$.",), (r"$P\geq0.05$.",), True),
    "unit": (("A 5-mg tablet.",), ("A 5-g tablet.",), True),
    "unit-header": ((DOSE,), (DOSE.replace("mg", "µg"),), True),
    "ci-edit": ((CI,), (CI.replace("2, 4", "3, 5"),), True),
}

# The author owns this field. Only require protection during formatting.
LIST = "- Treated\n  - Increased symptoms\n- Control\n  - Decreased symptoms"
LOOSE = "- Group A\n\n  Failure observed.\n\n- Group B"
ESCAPED = "Result &lt;span hidden&gt;not &lt;/span&gt;significant."
NESTED = LOOSE.replace("  Failure","  ### Safety\n\n  Failure")
BULLET = NESTED.replace("Group A","**Table 1 | Treatment group.**")
FORMAT_ONLY = {
    "list-caption": ((BULLET,), (BULLET.replace("  Failure","Failure"),), True),
    "list-heading": ((NESTED,), (NESTED.replace("  Failure", "Failure"),), True),
    "list-continuation": ((LOOSE,), (LOOSE.replace("  Failure", "Failure"),), True),
    "literal-markup": ((ESCAPED,), ("Result <span hidden>not </span>significant.",), True),
    "list-control": ((LIST,), (LIST,), False),
    "list-nesting": ((LIST,), (LIST.replace("- Control", "  - Control"),), True),
    "author": ((AUTHOR,), ("## Ethics\n\nAll participants gave informed consent.",), True),
    "author-unchanged": ((AUTHOR,), (AUTHOR,), False),
}

LEAD = "Prior reports [2], [1], [4], [3].\n\n"
REFS = "\n\n## References\n\n1. A.\n2. B.\n3. C.\n4. D."
CITE = ("--citations",)
CITATIONS = {
    "explicit": ("See refs. [2, 4].", "See refs. [1, 3]."),
    "ci-for": (CI.replace("of", "for"), None),
    "ci-of": (CI, None),
    "ci-list": ("95% CIs were [−2, 0] and [2, 4].", None),
    "ci-column": ("| Group | Reference interval |\n|---|---|\n| A | [2, 4] |", None),
    "dollar-code": ("Costs $5. Use `df$column[1]`.", None),
    "indented-code": ("    print([1])", None),
}

ORDER = "Consult Supplementary Table 2, then Supplementary Table 1."
CAP = "**Supplementary Table 1 | North.**\n\n**Supplementary Table 2 | South.**"
TAB = ("--supp-tables",)
BIB = "\n\n## References\n\n1. North\n2. South\n3. East"
DATA = ("See Supplementary Table 1 and Supplementary Table 2. See Table 1.\n\n"
        "**Table 1 | Each follow-up refers to the previous row.**\n\n"
        "| Source | Count |\n|---|---|\n| Supplementary Table 2 | 9 |\n"
        "| Supplementary Table 1 | 6 |\n| Follow-up | 5 |")
COMMENT = "\n\n<!-- context -->\n\n| Signal |\n| --- |\n| South-data |"


def ordered(main, supp):
    return ("Table 1, then Supplementary Table 2." in main
            and "Table 1 | South." in supp and "Table 2 | North." in supp)


def complete_range(main, supp):
    targets = set()
    for a, b in re.findall(r"(\d+)(?:\s*[-–]\s*(\d+))?", main.split("Evaluate ")[-1]):
        if int(b or a) > 52:
            return False
        targets.update(range(int(a), int(b or a) + 1))
    return targets == set(range(1, 53))


def writes():
    """Name, input texts, flags, successful-edit predicate, require edit if supported."""
    for name, (sentence, replacement) in CITATIONS.items():
        expected = ("Prior reports [1], [2], [3], [4].\n\n" + (replacement or sentence)
                    + "\n\n## References\n\n1. B.\n2. A.\n3. D.\n4. C.")
        check = lambda m, want=expected: m.endswith(want)
        yield name, (LEAD + sentence + REFS,), CITE, check, name in {"explicit", "ci-for"}
        if name == "ci-of":
            yield "ci-default", (LEAD + sentence + REFS,), (), check, False

    yield ("ordered-citations", ("See [2], [1], [3]. North and South used [1, 2], respectively." + BIB,),
           (), lambda m: ("See [1], [2], [3]. North and South used [2, 1], respectively." in m
                          and "1. South\n2. North\n3. East" in m), True)
    eq = r"The 95% confidence interval [1, 2] excludes zero. The variable meets $x \in [1,2]$."
    yield ("interval-equation", ("Study [3], then [1], then [2]. " + eq + BIB,), (),
           lambda m: "Study [1], then [2], then [3]. " + eq in m and "1. East\n2. North\n3. South" in m, False)
    yield ("attached-image", (ORDER, "![North](north.svg)\n" + CAP + "\n\n| Item |\n|---|\n| South |"), (),
           lambda m, s: ordered(m, s) and "north.svg)\n**Supplementary Table 2 | North." in s, False)
    yield "ordered-data", (DATA, CAP), (), lambda m, s: DATA in m, False
    yield ("heading", ("See Supplementary Note 2 before Supplementary Note 1.",
           "## Supplementary Note 1 | Control\n\n### 1.5% saline\n\nLow.\n\n"
           "## Supplementary Note 2 | Intervention\n\n### 2.5% saline\n\nHigh."), (),
           lambda m, s: "1.5% saline\n\nLow." in s and "2.5% saline\n\nHigh." in s, False)
    yield ("respectively", (ORDER + "\n\nNorth and South are in Supplementary Tables 1 and 2, respectively.", CAP),
           TAB, lambda m, s: ordered(m, s) and "Tables 2 and 1, respectively." in m, False)
    yield ("wrapped", (ORDER + "\n\nCompare Supplementary Tables 1\nand 2.", CAP), TAB,
           lambda m, s: ordered(m, s) and re.search(r"Compare Supplementary Tables 2\s+and 1", m), False)
    north = "\n\n| Signal |\n| --- |\n| North-data |"
    yield ("caption", (ORDER, CAP.replace("North.**", "North.**" + north) + COMMENT), TAB,
           lambda m, s: ordered(m, s) and "South.**" + COMMENT in s and "North.**" + north in s, False)
    caps = "\n\n".join(f"**Supplementary Table {i} | Result {i}.**" for i in range(1, 53))
    yield "range", (ORDER + "\n\nEvaluate Supplementary Tables 1–52.", caps), TAB, complete_range, False
    yield ("replicates", ("See Supplementary Table 3 before Supplementary Table 1 and Supplementary Table 2."
           "\n\nWe used Supplementary Tables 1–2 and 3 biological replicates per condition.",
           "\n\n".join(f"**Supplementary Table {i} | Result.**" for i in (1, 2, 3))), TAB,
           lambda m, s: "and 3 biological replicates per condition." in m, False)

# Valid across the historical report dialects. Both arms use the same card.
EXPERIMENT = """---
skill: ms-expand
generated_at: 2026-04-04
manuscript_files:
  - {file}
manuscript_sha256:
  {file}: "{digest}"
self_review_status: PASSED
target_venue: Example
recommendation_count: 1
---

## Recommendations
### [EXP-01] Recalculate the denominator
- **Priority:** HIGH
- **Category:** new_analysis
- **Target:** main.md :: Results
- **Status:** {status}
- **Depends On:** none
- **Potential Conflicts:** none
- **Evidence & Rationale:** A condition is missing.
- **Action:** Verify the eligible sample size.
- **Self-Review Check:** VERIFIED — Compared both tables.

## Self-Review Audit Log
- Reviewed both tables.
- **Verifier:** independent
"""
