"""The VAR pages of underemployment and nlfreason state the owner's rules,
and their contracts read the pinned pages.

Added (2026-10-04, the contract text of build D2a). The check of build D2a
found: "The contract guidance still contradicts the owner's underemployment
rule." The guidance came from VAR-underemployment.md at b01a198. It said
"code 1 only when the questionnaire evidence supports both parts", and an
escalation trigger made availability "a separate required condition". The
owner said "ok whatever you think is best" for the contract text. As for
relationharm, age and ed_mod_age, the VAR page changes and
schema-sources.json pins it.

The owner's rules: "Underemployment should basically be a question among
the employed, who still want to work more work" (2026-10-04), and for
nlfreason "start with why not available to work, if those people who are
available to work are not looking for work, then we go and see what their
reason was" (2026-09-30).

Each check runs in both directions: the pinned page and the contract hold
the rule, and the old page of b01a198, and a contract built from it, fail
the same check.

Added (2026-10-04, round 2 of the check). The note of the strategy
recode_or_standardize of nlfreason said "or search reason when availability
reason is unavailable". It gave the reason for no job search to every
person with no availability reason, also to a person who could not start
work or who looked for work.
The JOB find and the JOB fill read this note with availability_first. The
note now keeps the owner's rule, and the old note fails the same check.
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

OLD = "b01a19839ebaf2536302f80a61e8eca653316109"
PINNED = ("underemployment", "nlfreason")

# The owner's words that each pinned page quotes.
OWNER = {
    "underemployment": ("Underemployment should basically be a question among the "
                        "employed, who still want to work more work."),
    "nlfreason": ("start with why not available to work, if those people who are "
                  "available to work are not looking for work, then we go and see "
                  "what their reason was"),
}

# The sentences of the old pages that contradict the owner's rules.
CONTRADICTIONS = {
    "underemployment": (
        "code 1 only when the questionnaire evidence supports both parts",
        "would take that work if it were available",
        "availability where availability is a separate required condition",
        "if possible/available",
    ),
    "nlfreason": (
        "give conflicting categories for the same person",
        "and more informative",
        "If the questionnaire asks only why the person did not look for work, "
        "use that question",
        "If more than one source reason applies",
    ),
}

# The sentences of the new pages that state the owner's rules.
RULES = {
    "underemployment": (
        "The wish alone is enough. Availability is not required, also when the "
        "survey asks it in a separate question.",
        "Leave the value missing for an employed person with a blank answer.",
    ),
    "nlfreason": (
        "Code the reason why the person did not look for work only for a person "
        "who gave no reason for no availability, could start work, and did not "
        "look for work.",
        "Each route of the search reason tests that the availability reason is "
        "blank, that the person could start work, and that the person did not "
        "look for work.",
    ),
}


# The recode note of nlfreason before round 2 of the check. A recode cannot
# test who could start work and did not look for work, so this note gave the
# reason for no job search against the owner's rule.
OLD_RECODE_NOTE = ("Map a documented availability reason, or search reason when "
                   "availability reason is unavailable, into the five canonical "
                   "categories.")
OLD_RECODE_WORDS = "search reason when availability reason is unavailable"

# The sentences of the recode note that keep the owner's rule.
RECODE_RULE = (
    "A recode cannot test the conditions of availability_first.",
    "Recode the reason for no job search only when the survey asks no question "
    "that availability_first tests.",
    "These questions are the reason for no availability, whether the person "
    "could start work and whether the person looked for work.",
    "Then state the limitation.",
    "Otherwise, give the reason for no job search through the routes of "
    "multi_question_construction (User decision).",
)


def flat(text):
    return " ".join(text.split())


def recode_problems(notes):
    """The owner's-rule problems of the strategy notes of nlfreason: each
    rule sentence that the recode note lacks, and the old words in any
    note."""
    found = [f"lacks: {sentence}" for sentence in RECODE_RULE
             if flat(sentence) not in flat(notes["recode_or_standardize"])]
    found += [f"holds: {OLD_RECODE_WORDS} ({name})"
              for name, note in sorted(notes.items()) if OLD_RECODE_WORDS in flat(note)]
    return found


def sources():
    return json.loads((catalog.ROOT / "schema-sources.json").read_text())


def page_at(commit, variable):
    path = sources()["files"][variable]
    return subprocess.check_output(["git", "show", commit + ":" + path],
                                   cwd=catalog.REPO)


def guidance_text(guidance):
    return flat(" ".join(guidance.values()))


def problems(variable, guidance):
    """The owner's-rule problems of one guidance: each old sentence that it
    holds, and each rule sentence or owner quote that it lacks."""
    text = guidance_text(guidance)
    found = [f"holds: {sentence}" for sentence in CONTRADICTIONS[variable]
             if flat(sentence) in text]
    found += [f"lacks: {sentence}" for sentence in RULES[variable] + (OWNER[variable],)
              if flat(sentence) not in text]
    return found


def policies():
    return json.loads((catalog.ROOT / "schema-policies.json").read_text())


def build_contract(variable, source_map, policy=None):
    """The contract that the catalog build gives with ``source_map``, and
    with ``policy`` in place of the policy of the variable when given."""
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


class ThePinTests(unittest.TestCase):

    def test_each_page_is_pinned_to_a_page_commit(self):
        # CHANGED (2026-10-09, kb-k0): the test was
        # test_the_two_pages_are_pinned_to_one_page_commit. It no longer
        # requires that the two pages share one pin, because a later change
        # of one page pins only that page. Each page keeps its own checks:
        # a pin that is not b01a198, a branch, and a contract that names the
        # pin and the hash of the page at the pin. potential_lf now has an
        # override too (every active page has a pin), so the test asserts
        # that its pin is the old commit b01a198. Owner, 2026-10-09, to "Pin
        # every active page once" and the declared test changes: "Yes, as
        # recommended".
        overrides = sources()["source_overrides"]
        for variable in PINNED:
            with self.subTest(variable=variable):
                commit = overrides[variable]["commit"]
                self.assertNotEqual(OLD, commit)
                self.assertTrue(overrides[variable]["branch"])
                source = contract_on_disk(variable)["x-gld"]["source"]
                self.assertEqual(commit, source["commit"])
                self.assertEqual(hashlib.sha256(page_at(commit, variable)).hexdigest(),
                                 source["sha256"])
        # potential_lf has no contradiction, so its page keeps the old pin.
        self.assertEqual(OLD, overrides["potential_lf"]["commit"])
        source = contract_on_disk("potential_lf")["x-gld"]["source"]
        self.assertEqual(OLD, source["commit"])

    def test_the_pinned_commit_is_in_the_history(self):
        # A rebase of the branch gives the commit of the pages a new hash.
        # The old pin then names a commit outside the history, and this test
        # fails until the stamp commit pins the pages again.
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


class ThePageTests(unittest.TestCase):

    def test_the_pinned_pages_state_the_rules(self):
        for variable in PINNED:
            with self.subTest(variable=variable):
                commit = sources()["source_overrides"][variable]["commit"]
                _metadata, sections, _provenance = catalog.load_guidance(
                    variable, sources())
                self.assertEqual([], problems(variable, sections))
                self.assertIn("| 2026-10-04 | 0.3     |",
                              page_at(commit, variable).decode("utf-8"))

    def test_the_old_pages_fail_the_same_check(self):
        # The other direction: the pages of b01a198, which the contracts
        # read before this change, hold every old sentence and no rule.
        old_sources = copy.deepcopy(sources())
        for variable in PINNED:
            old_sources["source_overrides"].pop(variable)
        for variable in PINNED:
            with self.subTest(variable=variable):
                _metadata, sections, _provenance = catalog.load_guidance(
                    variable, old_sources)
                found = problems(variable, sections)
                expected = len(CONTRADICTIONS[variable]) + len(RULES[variable]) + 1
                self.assertEqual(expected, len(found), found)

    def test_the_rest_of_each_page_stays(self):
        kept = {
            "underemployment": ("Do not use `underemployment` to assign or revise "
                                "`lstatus`.",
                                "- Inferring underemployment from low actual hours "
                                "without a qualifying source question.",
                                "gen byte underemployment = ."),
            "nlfreason": ("Do not use `nlfreason` to assign `lstatus = 3`.",
                          "- Creating a synthetic reason from separate questionnaire "
                          "branches.",
                          "gen byte nlfreason = ."),
        }
        for variable, sentences in kept.items():
            commit = sources()["source_overrides"][variable]["commit"]
            page = page_at(commit, variable).decode("utf-8")
            for sentence in sentences:
                with self.subTest(variable=variable, sentence=sentence):
                    self.assertIn(sentence, page)


class TheContractTests(unittest.TestCase):

    def test_the_contracts_hold_the_rules(self):
        for variable in PINNED:
            with self.subTest(variable=variable):
                knowledge = contract_on_disk(variable)["x-gld"]
                self.assertEqual([], problems(variable, knowledge["guidance"]))

    def test_a_contract_from_the_old_page_fails_the_same_check(self):
        old_sources = copy.deepcopy(sources())
        for variable in PINNED:
            old_sources["source_overrides"].pop(variable)
        for variable in PINNED:
            with self.subTest(variable=variable):
                knowledge = build_contract(variable, old_sources)["x-gld"]
                self.assertNotEqual([], problems(variable, knowledge["guidance"]))

    def test_the_contracts_on_disk_are_the_build(self):
        for variable in PINNED:
            with self.subTest(variable=variable):
                built = json.loads(json.dumps(build_contract(variable, sources())))
                self.assertEqual(built, contract_on_disk(variable))

    def test_underemployment_keeps_the_user_decision(self):
        knowledge = contract_on_disk("underemployment")["x-gld"]
        requirements = {item["id"]: item for item in knowledge["semantic_requirements"]}
        self.assertEqual("User decision", requirements["wish_alone"]["source_heading"])
        self.assertIn(OWNER["underemployment"], requirements["wish_alone"]["statement"])
        self.assertIn("Availability is not required",
                      requirements["wish_alone"]["statement"])
        self.assertIn("Availability is not required (User decision).",
                      knowledge["allowed_strategies"]["multi_question_construction"])
        # No escalation trigger asks for availability now.
        triggers = knowledge["guidance"]["Escalation triggers"]
        self.assertNotIn("availability", triggers.lower())

    def test_nlfreason_statements_match_the_page(self):
        knowledge = contract_on_disk("nlfreason")["x-gld"]
        requirements = {item["id"]: item["statement"]
                        for item in knowledge["semantic_requirements"]}
        first = requirements["availability_first"]
        self.assertIn(OWNER["nlfreason"], first)
        self.assertIn("eq null", first)
        self.assertIn("only for a person who gives no reason for no availability, "
                      "could start work and did not look for work", first)
        self.assertIn("that the person could start work and that the person did not "
                      "look for work", first)
        # The old statement gave the search reason to every person with a
        # blank availability reason.
        self.assertNotIn("When the person gives no reason for no availability, code "
                         "the reason why the person did not look for work.", first)
        self.assertIn("When one reason question gives several reasons",
                      requirements["reason_priority"])
        self.assertIn("availability_first decides", requirements["reason_priority"])


class TheRecodeNoteTests(unittest.TestCase):
    """Round 2 of the check: the note of recode_or_standardize of nlfreason
    gave the reason for no job search to every person with no availability
    reason."""

    def test_the_policy_and_the_contract_keep_the_rule(self):
        notes = {"schema-policies.json": policies()["nlfreason"]["strategy_notes"],
                 "contract_nlfreason.json":
                     contract_on_disk("nlfreason")["x-gld"]["allowed_strategies"]}
        for name, strategy_notes in notes.items():
            with self.subTest(file=name):
                self.assertEqual([], recode_problems(strategy_notes))
                self.assertNotIn(OLD_RECODE_NOTE,
                                 strategy_notes["recode_or_standardize"])

    def test_the_note_names_a_statement_of_the_contract(self):
        knowledge = contract_on_disk("nlfreason")["x-gld"]
        ids = {item["id"] for item in knowledge["semantic_requirements"]}
        self.assertIn("availability_first", ids)
        self.assertIn("multi_question_construction", knowledge["allowed_strategies"])

    def test_a_contract_with_the_old_note_fails_the_same_check(self):
        # The other direction: the build with the old note gives a contract
        # that lacks every rule sentence and holds the old words.
        policy = copy.deepcopy(policies()["nlfreason"])
        policy["strategy_notes"]["recode_or_standardize"] = OLD_RECODE_NOTE
        knowledge = build_contract("nlfreason", sources(), policy)["x-gld"]
        found = recode_problems(knowledge["allowed_strategies"])
        self.assertEqual(len(RECODE_RULE) + 1, len(found), found)
        self.assertIn(f"holds: {OLD_RECODE_WORDS} (recode_or_standardize)", found)

    def test_the_old_words_in_another_note_fail_the_check(self):
        notes = dict(contract_on_disk("nlfreason")["x-gld"]["allowed_strategies"])
        notes["direct_copy"] = OLD_RECODE_NOTE
        self.assertEqual([f"holds: {OLD_RECODE_WORDS} (direct_copy)"],
                         recode_problems(notes))


if __name__ == "__main__":
    unittest.main()
