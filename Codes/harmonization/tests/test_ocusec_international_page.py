"""The ocusec VAR pages map an international organization to code 2, and
the contract of ocusec reads the pinned page.

Added (2026-10-08, the later list, group ocusec-international). The owner:
"Also for ocusec, international organization should be private". An
international organization (for example a UN agency, the World Bank, or
another multilateral or intergovernmental body) is code 2 ('Private, NGO'),
the same as an NGO. Before this change, the four pages said to review
international organizations explicitly, to not collapse them silently into
code 2, and to leave them missing and flag them when the meaning does not
support a code. Foreign embassies, cooperatives and household employers keep
that review rule, because the owner named only international organizations.

As for the lstatus, underemployment, nlfreason and minimum-age pages, the VAR
pages change and schema-sources.json pins VAR-ocusec.md. Before this change,
the contract read VAR-ocusec.md at the source commit b01a198 (no override).
VAR-ocusec_2.md, VAR-ocusec_year.md and VAR-ocusec_2_year.md get the same
edits. ocusec_2 is deferred, and the two annual pages are not in the active
catalog, so only ocusec has a contract today.

Each check runs in both directions: the new pages and the contract hold the
new rule and the review rule for the other three categories, and the old
pages of b01a198, and a contract built from the old page and the old
statement, fail the same check.
"""
from __future__ import annotations

import copy
import csv
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

import schema_catalog as catalog  # noqa: E402

VARIABLE = "ocusec"
VARIANTS = ("ocusec", "ocusec_2", "ocusec_year", "ocusec_2_year")
LAB = "Environment Prepping/GLD Schema/LAB/"
# The page that the contract read before this change: the source commit.
OLD = "b01a19839ebaf2536302f80a61e8eca653316109"
# The commit that made the edits of this rule on the four pages.
RULE_COMMIT = "d1ffc480c0b1bea129cd3e5bf64f207cfcbbb451"

# The sentences of the new rule, with the page section of each.
RULE = {
    "- Code 2 for privately controlled enterprises, NGOs and international "
    "organizations.": "Construction notes",
    "Map an international organization to code 2, the same as an NGO.":
        "Construction notes",
    "An international organization is, for example, a UN agency, the World "
    "Bank, or another multilateral or intergovernmental body.":
        "Construction notes",
    "This is the owner's approved decision of 2026-10-08: \"Also for ocusec, "
    "international organization should be private\".": "Construction notes",
    "An approved decision ranks above the GLD manuals in the authority order "
    "of this knowledge base.": "Construction notes",
    "When one source category combines an international organization with one "
    "of these three categories, document the category and the reason for its "
    "code.": "Construction notes",
    "- Every international organization category maps to code 2.":
        "Consistency checks",
    "- Leaving an international organization missing, or mapping it to a code "
    "other than 2.": "Common mistakes",
}

# The review rule for foreign embassies, cooperatives and household
# employers. It stays, with the same words, for the three categories.
REVIEW = {
    "Explicitly review foreign embassies, cooperatives, and household "
    "employers.": "Construction notes",
    "If the source evidence supports grouping one of these categories into "
    "code 2, document the category and the reason for the grouping.":
        "Construction notes",
    "Do not collapse any of them silently into `Private, NGO`.":
        "Construction notes",
    "Leave the category missing and flag it for review when the available "
    "meaning does not support one of the four GLD codes.": "Construction notes",
    "- Any foreign embassy, cooperative, or household-employer category mapped "
    "to code 2 must have a documented source-based reason.":
        "Consistency checks",
    "- The meaning of a foreign embassy, cooperative, or household-employer "
    "category does not support a documented mapping.": "Escalation triggers",
    "- Silently grouping a foreign embassy, cooperative, or household employer "
    "into code 2.": "Common mistakes",
}

# The old sentences that sent international organizations to the review.
OLD_SENTENCES = (
    "Explicitly review international organizations, foreign embassies, "
    "cooperatives, and household employers.",
    "- Any international organization, foreign embassy, cooperative, or "
    "household-employer category mapped to code 2",
    "- The meaning of an international organization, foreign embassy, "
    "cooperative, or household-employer category",
    "- Silently grouping an international organization, foreign embassy, "
    "cooperative, or household employer into code 2.",
)
ROW = "| 2026-10-08 | 0.3     | International organizations map to code 2"

# The policy statements before this change.
OLD_SPECIAL_OWNERS = (
    "Explicitly justify any mapping of international organizations, embassies, "
    "cooperatives or household employers; leave unsupported meanings missing "
    "and flag them.")
NEW_STATEMENT = "international_organizations"


def flat(text):
    return " ".join(text.split())


def sources():
    return json.loads((catalog.ROOT / "schema-sources.json").read_text())


def policies():
    return json.loads((catalog.ROOT / "schema-policies.json").read_text())


def page_path(variable):
    return LAB + f"VAR-{variable}.md"


def page_at(commit, variable=VARIABLE):
    return subprocess.check_output(["git", "show", commit + ":" + page_path(variable)],
                                   cwd=catalog.REPO).decode("utf-8")


def page_in_tree(variable):
    return (catalog.REPO / page_path(variable)).read_text(encoding="utf-8")


def sections_of(page):
    """The page sections, read with the rule of schema_catalog.load_guidance."""
    match = re.match(r"\A---\s*\n(.*?)\n---\s*\n", page, re.S)
    body = page[match.end():]
    return dict(re.findall(r"^## ([^\n]+)\n(.*?)(?=^## |\Z)", body, re.M | re.S))


def missing(sentences, guidance):
    """Each sentence that is not in its section of ``guidance``."""
    return [sentence for sentence, section in sentences.items()
            if flat(sentence) not in flat(guidance.get(section, ""))]


def held_old(guidance):
    text = flat(" ".join(guidance.values()))
    return [sentence for sentence in OLD_SENTENCES if flat(sentence) in text]


def page_problems(guidance):
    return ([f"lacks: {s}" for s in missing(RULE, guidance)]
            + [f"lacks: {s}" for s in missing(REVIEW, guidance)]
            + [f"holds: {s}" for s in held_old(guidance)])


def contract_problems(knowledge):
    """The page check on the guidance, plus the two policy statements."""
    found = page_problems(knowledge["guidance"])
    requirements = {item["id"]: item for item in knowledge["semantic_requirements"]}
    decision = requirements.get(NEW_STATEMENT)
    if decision is None or decision["source_heading"] != "User decision" \
            or "to 2, the same as an NGO" not in decision["statement"] \
            or "2026-10-08" not in decision["statement"]:
        found.append("lacks: the User decision international_organizations")
    special = requirements["special_owners"]["statement"]
    if "mapping of international organizations" in special \
            or "embassies, cooperatives or household employers" not in special \
            or "leave unsupported meanings missing and flag them" not in special:
        found.append("special_owners: not the review rule of the three categories")
    return found


def build_contract(variable, source_map, policy=None):
    with (catalog.ROOT / "construction-strategies.csv").open() as stream:
        row = next(item for item in csv.DictReader(stream)
                   if item["gld_variable"] == variable)
    metadata, sections, provenance = catalog.load_guidance(variable, source_map)
    contract, _output = catalog.build_pair(variable, policy or policies()[variable],
                                           metadata, sections, provenance, row)
    return contract


def on_disk(folder, prefix, variable=VARIABLE):
    return json.loads((catalog.ROOT / folder / f"{prefix}{variable}.json").read_text())


def old_sources():
    found = copy.deepcopy(sources())
    found["source_overrides"].pop(VARIABLE, None)
    return found


def old_policy():
    policy = copy.deepcopy(policies()[VARIABLE])
    policy["requirements"] = [item for item in policy["requirements"]
                              if item["id"] != NEW_STATEMENT]
    for item in policy["requirements"]:
        if item["id"] == "special_owners":
            item["statement"] = OLD_SPECIAL_OWNERS
    return policy


def changed_lines(old, new):
    """The lines that only the old page holds, and only the new page holds."""
    old_lines = [line for line in old.splitlines() if line.strip()]
    new_lines = [line for line in new.splitlines() if line.strip()]
    return ([line for line in old_lines if line not in new_lines],
            [line for line in new_lines if line not in old_lines])


class ThePinTests(unittest.TestCase):

    def test_the_page_is_pinned_to_its_page_commit(self):
        override = sources()["source_overrides"][VARIABLE]
        self.assertNotEqual(OLD, override["commit"])
        self.assertEqual("harmonization-2", override["branch"])
        source = on_disk("contract schema", "contract_")["x-gld"]["source"]
        self.assertEqual(override["commit"], source["commit"])
        self.assertEqual(hashlib.sha256(page_at(override["commit"]).encode("utf-8"))
                         .hexdigest(), source["sha256"])

    def test_the_pinned_commit_is_in_the_history(self):
        # A rebase gives the page commit a new hash. The pin then names a
        # commit outside the history, and this test fails until the stamp
        # pins the page again.
        commit = sources()["source_overrides"][VARIABLE]["commit"]
        code = subprocess.call(["git", "merge-base", "--is-ancestor", commit, "HEAD"],
                               cwd=catalog.REPO)
        self.assertEqual(0, code, commit)

    def test_the_pinned_page_is_the_page_in_the_tree(self):
        commit = sources()["source_overrides"][VARIABLE]["commit"]
        self.assertEqual(page_in_tree(VARIABLE), page_at(commit))

    def test_the_output_schema_and_the_audit_name_the_pin(self):
        commit = sources()["source_overrides"][VARIABLE]["commit"]
        output = on_disk("output schema", "output_")
        self.assertEqual(hashlib.sha256(page_at(commit).encode("utf-8")).hexdigest(),
                         output["x-contract"]["source_sha256"])
        audit = json.loads((catalog.ROOT / "contract-output-audit.json").read_text())
        overrides = audit["catalog_guidance_baseline"]["variable_overrides"]
        self.assertEqual(sources()["source_overrides"][VARIABLE], overrides[VARIABLE])


class ThePageTests(unittest.TestCase):

    def test_the_pinned_page_states_the_rule(self):
        _metadata, sections, _provenance = catalog.load_guidance(VARIABLE, sources())
        self.assertEqual([], page_problems(sections))
        commit = sources()["source_overrides"][VARIABLE]["commit"]
        self.assertIn(ROW, page_at(commit))

    def test_the_four_pages_state_the_rule_and_the_review_rule(self):
        for variable in VARIANTS:
            with self.subTest(variable=variable):
                page = page_in_tree(variable)
                self.assertEqual([], page_problems(sections_of(page)))
                self.assertIn(ROW, page)

    def test_the_old_pages_fail_the_same_check(self):
        # The other direction: each page of b01a198 lacks every sentence of
        # the new rule and holds every old sentence. Four review sentences
        # name only the three categories, so the old pages lack them too.
        for variable in VARIANTS:
            with self.subTest(variable=variable):
                guidance = sections_of(page_at(OLD, variable))
                self.assertEqual(list(RULE), missing(RULE, guidance))
                self.assertEqual(list(OLD_SENTENCES), held_old(guidance))
                self.assertEqual(4, len(missing(REVIEW, guidance)))
                self.assertNotIn(ROW, page_at(OLD, variable))

    def test_a_page_that_drops_the_review_rule_fails(self):
        # The other direction for the three categories: a page that maps
        # them to code 2 with no review fails the check.
        page = page_in_tree(VARIABLE).replace(
            "Explicitly review foreign embassies, cooperatives, and household employers.",
            "Map foreign embassies, cooperatives, and household employers to code 2.")
        self.assertEqual(["lacks: Explicitly review foreign embassies, cooperatives, "
                          "and household employers."],
                         page_problems(sections_of(page)))

    # CHANGED (2026-10-09, kb-k0): the two tests below compare the old page
    # with the page of the rule commit d1ffc48, not with the page in the
    # tree. Before, they assumed that no later change comes to the four
    # pages, so a correct later addition failed them. They still check the
    # edits of the rule commit, line by line, and each keeps its other
    # direction. The tests above still check that the pages in the tree hold
    # every sentence of the rule and of the review rule. Owner, 2026-10-09,
    # to the declared test changes: "Yes, as recommended".
    def test_every_other_line_of_the_old_page_stays(self):
        for variable in VARIANTS:
            with self.subTest(variable=variable):
                removed, _added = changed_lines(page_at(OLD, variable),
                                                page_at(RULE_COMMIT, variable))
                # Only the five lines of the special categories change.
                self.assertEqual(5, len(removed), removed)
                self.assertTrue(all("international organization" in line
                                    or "NGOs. A public company" in line
                                    for line in removed), removed)

    def test_the_four_pages_get_the_same_edits(self):
        edits = {variable: changed_lines(page_at(OLD, variable),
                                         page_at(RULE_COMMIT, variable))
                 for variable in VARIANTS}
        first = edits[VARIABLE]
        for variable in VARIANTS[1:]:
            with self.subTest(variable=variable):
                self.assertEqual(first, edits[variable])
        # The other direction: one page without the history row differs.
        cut = page_at(RULE_COMMIT, "ocusec_2").replace(ROW, "| changed")
        self.assertNotEqual(first, changed_lines(page_at(OLD, "ocusec_2"), cut))


class TheContractTests(unittest.TestCase):

    def test_the_contract_holds_the_rule_and_the_review_rule(self):
        knowledge = on_disk("contract schema", "contract_")["x-gld"]
        self.assertEqual([], contract_problems(knowledge))
        self.assertIn("User decision", knowledge["policy_precedence"])

    def test_an_old_contract_fails_the_same_check(self):
        # The other direction: a contract from the page of b01a198 and the
        # old policy statement fails for each part of the check.
        knowledge = build_contract(VARIABLE, old_sources(), old_policy())["x-gld"]
        self.assertEqual(OLD, knowledge["source"]["commit"])
        found = contract_problems(knowledge)
        for sentence in RULE:
            self.assertIn(f"lacks: {sentence}", found)
        for sentence in OLD_SENTENCES:
            self.assertIn(f"holds: {sentence}", found)
        self.assertIn("lacks: the User decision international_organizations", found)
        self.assertIn("special_owners: not the review rule of the three categories", found)

    def test_the_contract_on_disk_is_the_build(self):
        self.assertEqual(on_disk("contract schema", "contract_"),
                         build_contract(VARIABLE, sources()))

    def test_every_ocusec_contract_holds_the_rule(self):
        # ocusec_2 is deferred, and ocusec_year and ocusec_2_year are not in
        # the catalog. When one of them gets a policy, its contract must hold
        # the rule too.
        checked = []
        for variable in VARIANTS:
            if variable not in policies():
                continue
            with self.subTest(variable=variable):
                knowledge = on_disk("contract schema", "contract_", variable)["x-gld"]
                self.assertEqual([], contract_problems(knowledge))
                checked.append(variable)
        self.assertIn(VARIABLE, checked)

    def test_the_other_statements_stay(self):
        requirements = {item["id"]: item["statement"]
                        for item in policies()[VARIABLE]["requirements"]}
        self.assertIn("private and NGO to 2", requirements["sector_codes"])
        self.assertIn("classify those excluded workers as private",
                      requirements["non_wage_routing"])
        ids = list(requirements)
        self.assertEqual(ids.index("special_owners") - 1, ids.index(NEW_STATEMENT))


if __name__ == "__main__":
    unittest.main()
