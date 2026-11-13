"""The four empstat pages state the owner's apprentice rule, and the
contract of empstat reads the pinned page.

Added (2026-10-08, the later list, apprentice-rule group). The owner,
2026-10-08: "Can we add in the VAR notes and in the guide documents that
paid apprentices and trainees should be paid employees", then "unpaid is
code 2 obviously. If just saying apprentice, then we should leave that
missing", and for the documents "VAR pages + policy file". A paid
apprentice, trainee or intern is code 1. An unpaid one is code 2. A source
that says only apprentice, trainee or intern and gives no payment evidence
gives a missing value. The rule replaces the rule of the GLD Labor manual
(every apprentice to code 2), because approved decisions rank above the
official manuals.

Only empstat has a policy and a contract. empstat_2 is deferred, but its
pin moves with its page. empstat_year and empstat_2_year are outside the
catalog, so only their pages are checked.

Each check runs in both directions: the pages, the pinned page and the
contract hold the rule, and the old pages (3e7c3da for empstat and
empstat_2, 8e37f09 for the two annual pages), with the old policy
statements, fail the same check.
"""
from __future__ import annotations

import copy
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

import schema_catalog as catalog  # noqa: E402

LAB = "Environment Prepping/GLD Schema/LAB/"
PAGES = {variable: LAB + f"VAR-{variable}.md"
         for variable in ("empstat", "empstat_2", "empstat_year", "empstat_2_year")}
# The two pages with an override pin in schema-sources.json.
PINNED = ("empstat", "empstat_2")
OLD_PIN = "3e7c3da6d2e8f9a58bc14f48bad82fd532afbfc2"
OLD_PAGES = {"empstat": OLD_PIN, "empstat_2": OLD_PIN,
             "empstat_year": "8e37f09a2ac0bafd0379503b100c52f0c3890931",
             "empstat_2_year": "8e37f09a2ac0bafd0379503b100c52f0c3890931"}
# The code names of the value labels of each page.
LABELS = {"empstat": ("Paid employee", "Non-paid employee"),
          "empstat_2": ("Paid Employee", "Non-Paid Employee"),
          "empstat_year": ("Paid employee", "Non-paid employee"),
          "empstat_2_year": ("Paid employee", "Non-paid employee")}

# The sentences of the old pages that contradict the rule.
OLD_SEVEN_DAY = (
    "Map every apprentice to code 2",
    "Every documented apprentice must map to code 2",
    "Mapping an apprentice to paid employee or other instead of code 2.",
    "separates the required apprentice mapping",
)
CONTRADICTIONS = {
    "empstat": OLD_SEVEN_DAY + (
        "Use code 2 only for contributing family workers and other non-paid "
        "workers within a household enterprise.",),
    "empstat_2": OLD_SEVEN_DAY,
    "empstat_year": (
        "Map interns and trainees only when the questionnaire or source labels "
        "establish that relationship.",),
    "empstat_2_year": (
        "Map interns and trainees only when the questionnaire or source labels "
        "establish that relationship.",),
}


def page_rules(variable):
    """The sentences of the new page that state the rule."""
    paid, nonpaid = LABELS[variable]
    found = [
        f'A paid apprentice, trainee, or intern is code 1, "{paid}."',
        f'An unpaid apprentice, trainee, or intern is code 2, "{nonpaid}."',
        "When the source says only apprentice, trainee, or intern and gives no "
        f"payment evidence, leave `{variable}` missing.",
        "Payment evidence is the questionnaire's payment or wage question, a pay "
        "category, or an answer option that says paid or unpaid.",
        "This rule is the owner's approved decision of 2026-10-08. It overrides "
        "the apprentice rule of the GLD Labor manual",
        "- An apprentice, trainee, or intern is code 1 with evidence of pay, code 2 "
        "with evidence of no pay, and missing with no payment evidence.",
    ]
    if variable == "empstat":
        found.append("and unpaid apprentices, trainees, and interns.")
    if variable.endswith("_year"):
        found.append("The payment rule above is the exception for an apprentice, a "
                     "trainee, or an intern.")
    return found


# The empstat policy statements before and after this change.
OLD_STATEMENTS = {
    "correction_evidence": (
        "Incorporation, paid/unpaid status, family relationship, or an "
        "intern/trainee title alone is insufficient; preserve the best supported "
        "status mapping and flag absent correction evidence. A documented "
        "apprentice is the explicit exception and must map to code 2."),
    "apprentice_nonpaid": (
        "Map every documented apprentice to non-paid employee, code 2. Do not "
        "apply that rule to interns or trainees unless the source identifies them "
        "as apprentices."),
}
OLD_STATEMENT_SENTENCES = (
    "A documented apprentice is the explicit exception and must map to code 2.",
    "Map every documented apprentice to non-paid employee, code 2.",
)
STATEMENT_RULES = (
    "A paid apprentice, trainee or intern is code 1 (Paid employee).",
    "An unpaid apprentice, trainee or intern is code 2 (Non-paid employee).",
    "gives no payment evidence, empstat is missing, not code 2 or code 5.",
    "This approved decision overrides the rule of the GLD Labor manual that "
    "maps every apprentice to code 2.",
    "The exception is apprentice_by_payment",
)


def flat(text):
    return " ".join(text.split())


def sources():
    return json.loads((catalog.ROOT / "schema-sources.json").read_text())


def policies():
    return json.loads((catalog.ROOT / "schema-policies.json").read_text())


def show(commit, path):
    return subprocess.check_output(["git", "show", commit + ":" + path],
                                   cwd=catalog.REPO)


def tree_page(variable):
    return (catalog.REPO / PAGES[variable]).read_bytes()


def page_problems(variable, text):
    text = flat(text)
    found = [f"holds: {sentence}" for sentence in CONTRADICTIONS[variable]
             if flat(sentence) in text]
    found += [f"lacks: {sentence}" for sentence in page_rules(variable)
              if flat(sentence) not in text]
    return found


def contract_text(knowledge):
    """The guidance and the requirement statements of one contract."""
    parts = list(knowledge["guidance"].values())
    parts += [item["statement"] for item in knowledge["semantic_requirements"]]
    return flat(" ".join(parts))


def contract_problems(text):
    found = [f"holds: {sentence}" for sentence in
             CONTRADICTIONS["empstat"] + OLD_STATEMENT_SENTENCES
             if flat(sentence) in text]
    found += [f"lacks: {sentence}" for sentence in
              tuple(page_rules("empstat")) + STATEMENT_RULES
              if flat(sentence) not in text]
    return found


def build_contract(source_map, policy=None):
    with (catalog.ROOT / "construction-strategies.csv").open() as stream:
        row = next(item for item in csv.DictReader(stream)
                   if item["gld_variable"] == "empstat")
    metadata, sections, provenance = catalog.load_guidance("empstat", source_map)
    contract, _output = catalog.build_pair("empstat", policy or policies()["empstat"],
                                           metadata, sections, provenance, row)
    return contract


def contract_on_disk():
    return json.loads((catalog.ROOT / "contract schema"
                       / "contract_empstat.json").read_text())


def old_sources():
    found = copy.deepcopy(sources())
    for variable in PINNED:
        found["source_overrides"][variable] = {
            "commit": OLD_PIN, "branch": "codex/variable-contract-output-schemas"}
    return found


def old_policy():
    policy = copy.deepcopy(policies()["empstat"])
    for item in policy["requirements"]:
        if item["id"] == "correction_evidence":
            item["statement"] = OLD_STATEMENTS["correction_evidence"]
        if item["id"] == "apprentice_by_payment":
            item.update(id="apprentice_nonpaid",
                        statement=OLD_STATEMENTS["apprentice_nonpaid"],
                        source_heading="Official GLD Labor manual")
    return policy


class ThePageTests(unittest.TestCase):

    def test_the_four_pages_hold_the_rule(self):
        for variable in PAGES:
            with self.subTest(variable=variable):
                text = tree_page(variable).decode("utf-8")
                self.assertEqual([], page_problems(variable, text))

    def test_the_old_pages_fail_the_same_check(self):
        for variable, commit in OLD_PAGES.items():
            with self.subTest(variable=variable):
                text = show(commit, PAGES[variable]).decode("utf-8")
                found = page_problems(variable, text)
                self.assertEqual(len(CONTRADICTIONS[variable])
                                 + len(page_rules(variable)), len(found), found)

    def test_the_history_keeps_the_manual_row(self):
        # The 2026-09-28 rows with the manual rule stay, and each page has a
        # 2026-10-08 row of the owner's decision.
        for variable in PAGES:
            with self.subTest(variable=variable):
                text = tree_page(variable).decode("utf-8")
                log = text.split("## Change log", 1)[1]
                rows = [line for line in log.splitlines()
                        if line.startswith("| 2026-10-08 ")]
                self.assertEqual(1, len(rows))
                self.assertIn("| Owner decision |", rows[0])
                self.assertIn("GLD Labor manual", rows[0])
                self.assertIn("every apprentice to code 2", rows[0])
                if variable in PINNED:
                    self.assertIn("| 2026-09-28 | 0.1     | Added the official "
                                  "apprentice-to-non-paid-employee rule", log)


class ThePinTests(unittest.TestCase):

    def test_each_page_is_pinned_to_a_page_commit(self):
        # CHANGED (2026-10-09, kb-k0): the test was
        # test_the_two_pages_are_pinned_to_one_page_commit. It no longer
        # requires that the two pages share one pin, because a later change
        # of one page pins only that page. Each page keeps a pin that is not
        # 3e7c3da on harmonization-2, the contract of empstat names its pin
        # and the hash of the page, and the two tests below check each pin.
        # The rule sentences of the other tests do not change. Owner,
        # 2026-10-09, to the declared test changes: "Yes, as recommended".
        overrides = sources()["source_overrides"]
        for variable in PINNED:
            with self.subTest(variable=variable):
                self.assertNotEqual(OLD_PIN, overrides[variable]["commit"])
                self.assertEqual("harmonization-2", overrides[variable]["branch"])
        commit = overrides["empstat"]["commit"]
        source = contract_on_disk()["x-gld"]["source"]
        self.assertEqual(commit, source["commit"])
        self.assertEqual(hashlib.sha256(show(commit, PAGES["empstat"])).hexdigest(),
                         source["sha256"])

    def test_the_pinned_commit_is_in_the_history(self):
        # A rebase gives the page commit a new hash. The pin then names a
        # commit outside the history, and this test fails until the stamp
        # pins the pages again.
        for variable in PINNED:
            with self.subTest(variable=variable):
                commit = sources()["source_overrides"][variable]["commit"]
                code = subprocess.call(["git", "merge-base", "--is-ancestor", commit,
                                        "HEAD"], cwd=catalog.REPO)
                self.assertEqual(0, code, commit)

    def test_the_pinned_pages_are_the_pages_in_the_tree(self):
        for variable in PINNED:
            with self.subTest(variable=variable):
                commit = sources()["source_overrides"][variable]["commit"]
                self.assertEqual(tree_page(variable), show(commit, PAGES[variable]))


class TheContractTests(unittest.TestCase):

    def test_the_contract_holds_the_rule(self):
        text = contract_text(contract_on_disk()["x-gld"])
        self.assertEqual([], contract_problems(text))

    def test_the_old_page_and_statements_fail_the_same_check(self):
        # The other direction: a contract from the old pin and the old policy
        # statements holds the old sentences and lacks the rule.
        knowledge = build_contract(old_sources(), old_policy())["x-gld"]
        found = contract_problems(contract_text(knowledge))
        expected = (len(CONTRADICTIONS["empstat"]) + len(OLD_STATEMENT_SENTENCES)
                    + len(page_rules("empstat")) + len(STATEMENT_RULES))
        self.assertEqual(expected, len(found), found)

    def test_the_contract_on_disk_is_the_build(self):
        self.assertEqual(contract_on_disk(), build_contract(sources()))

    def test_the_statement_is_an_approved_decision(self):
        requirements = {item["id"]: item
                        for item in contract_on_disk()["x-gld"]["semantic_requirements"]}
        self.assertNotIn("apprentice_nonpaid", requirements)
        self.assertEqual("User decision",
                         requirements["apprentice_by_payment"]["source_heading"])
        # The contract value labels name the codes of the statement.
        labels = {item["value"]: item["label"]
                  for item in contract_on_disk()["x-gld"]["value_labels"]}
        statement = requirements["apprentice_by_payment"]["statement"]
        self.assertIn(f"code 1 ({labels[1]})", statement)
        self.assertIn(f"code 2 ({labels[2]})", statement)

    def test_no_policy_holds_the_old_rule(self):
        # Only empstat and empstat_2 of the four variants have a policy. No
        # statement of any policy holds an old sentence.
        # CHANGED (2026-11-12, section 10): empstat_2 has a policy now, made
        # from the policy of empstat. The test said that only empstat has
        # one. The owner restored the second job: "whatever I said about
        # second job variables, forget about that." The loop below reads the
        # policy of empstat_2 too.
        found = policies()
        self.assertEqual(set(), {"empstat_year", "empstat_2_year"} & set(found))
        self.assertIn("empstat_2", found)
        self.assertIn("apprentice_by_payment",
                      {item["id"] for item in found["empstat_2"]["requirements"]})
        for variable, policy in found.items():
            for item in policy["requirements"]:
                for sentence in OLD_STATEMENT_SENTENCES + OLD_SEVEN_DAY:
                    with self.subTest(variable=variable, id=item["id"]):
                        self.assertNotIn(flat(sentence), flat(item["statement"]))


if __name__ == "__main__":
    unittest.main()
