"""The VAR pages of ed_mod_age and minlaborage state the data-minimum rule,
and their contracts read the pinned pages.

Added (2026-10-07, the later list, results group, item a). The check of the
minimum-age build found that the contracts held VAR-page sentences that
contradict the owner's rule, for example "Do not infer the rule from the
youngest observed person with education data". The owner chose "Use the
data minimum" on 2026-10-05: when no document states the minimum age, code
sets the value to the youngest approved age with an answer, the card says
"from the data", and the person approves it. As for underemployment and
nlfreason, the VAR pages change and schema-sources.json pins them. The two
minlaborage policy statements that said "do not infer it from the youngest
observed respondent" and "only to check the rule" get the words of the
ed_mod_age statement.

Each check runs in both directions: the pinned pages and the contracts hold
the rule, and the old pages (acc6d2e for ed_mod_age, b01a198 for
minlaborage), with the old policy statements, fail the same check.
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

PINNED = ("ed_mod_age", "minlaborage")
# The pins before this change: VAR-ed_mod_age.md at acc6d2e, and
# VAR-minlaborage.md at the source commit b01a198 (no override).
OLD_PINS = {"ed_mod_age": "acc6d2e9f99f4f7f0304d65c154e93f5284a477b",
            "minlaborage": None}

# The sentences of the old pages and policies that contradict the rule.
CONTRADICTIONS = {
    "ed_mod_age": (
        "Do not infer the rule from the youngest observed person with "
        "education data.",
        "Using the minimum observed age as the rule without checking "
        "questionnaire routing.",
    ),
    "minlaborage": (
        "Do not use that observed minimum to construct `minlaborage`",
        "only as a validation check",
        "as a validation check only",
        "Inferring `minlaborage` from the youngest observed respondent",
        "do not infer it from the youngest observed respondent",
        "Use minimum observed respondent age only to check the rule",
    ),
}

# The sentences of the new pages that state the rule.
RULES = {
    "ed_mod_age": (
        "Code then sets ed_mod_age on every row to the youngest approved age "
        "with an answer in that column (the data minimum).",
        "The proposal never holds that value.",
        "When a document states the minimum age, that age wins",
    ),
    "minlaborage": (
        "Code then sets `minlaborage` on every row to the youngest approved "
        "age with an answer in that column (the data minimum).",
        "The proposal never holds that value.",
        "When a document states the threshold, that threshold wins",
    ),
}

# The minlaborage policy statements before this change.
OLD_STATEMENTS = {
    "documented_threshold": (
        "Obtain the threshold from explicit labour-module eligibility, routing "
        "or the first labour-screen universe; do not infer it from the "
        "youngest observed respondent."),
    "routing_diagnostics": (
        "Use minimum observed respondent age only to check the rule; report "
        "answers below the threshold and eligible people missing the first "
        "screen."),
}


def flat(text):
    return " ".join(text.split())


def sources():
    return json.loads((catalog.ROOT / "schema-sources.json").read_text())


def policies():
    return json.loads((catalog.ROOT / "schema-policies.json").read_text())


def page_at(commit, variable):
    path = sources()["files"][variable]
    return subprocess.check_output(["git", "show", commit + ":" + path],
                                   cwd=catalog.REPO)


def contract_text(knowledge):
    """The guidance and the requirement statements of one contract."""
    parts = list(knowledge["guidance"].values())
    parts += [item["statement"] for item in knowledge["semantic_requirements"]]
    return flat(" ".join(parts))


def problems(variable, text):
    found = [f"holds: {sentence}" for sentence in CONTRADICTIONS[variable]
             if flat(sentence) in text]
    found += [f"lacks: {sentence}" for sentence in RULES[variable]
              if flat(sentence) not in text]
    return found


def build_contract(variable, source_map, policy=None):
    with (catalog.ROOT / "construction-strategies.csv").open() as stream:
        row = next(item for item in csv.DictReader(stream)
                   if item["gld_variable"] == variable)
    metadata, sections, provenance = catalog.load_guidance(variable, source_map)
    contract, _output = catalog.build_pair(variable, policy or policies()[variable],
                                           metadata, sections, provenance, row)
    return contract


def contract_on_disk(variable):
    return json.loads((catalog.ROOT / "contract schema"
                       / f"contract_{variable}.json").read_text())


def old_sources():
    found = copy.deepcopy(sources())
    for variable, commit in OLD_PINS.items():
        if commit is None:
            found["source_overrides"].pop(variable)
        else:
            found["source_overrides"][variable] = {"commit": commit,
                                                   "branch": "harmonization-2"}
    return found


def old_policy(variable):
    policy = copy.deepcopy(policies()[variable])
    if variable == "minlaborage":
        for item in policy["requirements"]:
            if item["id"] in OLD_STATEMENTS:
                item["statement"] = OLD_STATEMENTS[item["id"]]
    return policy


class ThePinTests(unittest.TestCase):

    def test_each_page_is_pinned_to_a_page_commit(self):
        # CHANGED (2026-10-09, kb-k0): the test was
        # test_the_two_pages_are_pinned_to_one_page_commit. It no longer
        # requires that the two pages share one pin, because a later change
        # of one page pins only that page. Each page keeps its own checks: a
        # pin that is not an old pin, and a contract that names the pin and
        # the hash of the page at the pin. The two tests below check each
        # pin. Owner, 2026-10-09, to the declared test changes: "Yes, as
        # recommended".
        overrides = sources()["source_overrides"]
        for variable in PINNED:
            with self.subTest(variable=variable):
                commit = overrides[variable]["commit"]
                self.assertNotIn(commit, OLD_PINS.values())
                source = contract_on_disk(variable)["x-gld"]["source"]
                self.assertEqual(commit, source["commit"])
                self.assertEqual(hashlib.sha256(page_at(commit, variable)).hexdigest(),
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
                tree = (catalog.REPO / sources()["files"][variable]).read_bytes()
                self.assertEqual(tree, page_at(commit, variable))


class TheContractTests(unittest.TestCase):

    def test_the_contracts_hold_the_rule(self):
        for variable in PINNED:
            with self.subTest(variable=variable):
                text = contract_text(contract_on_disk(variable)["x-gld"])
                self.assertEqual([], problems(variable, text))

    def test_the_old_pages_and_statements_fail_the_same_check(self):
        # The other direction: a contract from the old pins and the old
        # policy statements holds the old sentences and lacks the rule.
        for variable in PINNED:
            with self.subTest(variable=variable):
                knowledge = build_contract(variable, old_sources(),
                                           old_policy(variable))["x-gld"]
                found = problems(variable, contract_text(knowledge))
                self.assertEqual(len(CONTRADICTIONS[variable]) + len(RULES[variable]),
                                 len(found), found)

    def test_the_contracts_on_disk_are_the_build(self):
        for variable in PINNED:
            with self.subTest(variable=variable):
                self.assertEqual(contract_on_disk(variable),
                                 build_contract(variable, sources()))

    def test_the_rest_of_the_rules_stays(self):
        # The look-once rule, the attendance rule and the operation of code
        # stay as they were.
        for variable in PINNED:
            with self.subTest(variable=variable):
                knowledge = contract_on_disk(variable)["x-gld"]
                held = {item["id"] for item in knowledge["semantic_requirements"]}
                self.assertLessEqual({"look_once", "data_minimum"}, held)
                self.assertEqual(["data_minimum"], knowledge["operations"])
        text = contract_text(contract_on_disk("ed_mod_age")["x-gld"])
        self.assertIn("Do not use the educational attainment question", text)


if __name__ == "__main__":
    unittest.main()
