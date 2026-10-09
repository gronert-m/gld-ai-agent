"""The VAR page of lstatus states the own-use rule, and the contract of
lstatus reads the pinned page.

Added (2026-10-08, the own-use group). The owner: "if farm production or
subsistence farming or whatever is mostly for own use but some for sale,
that should not be included in the employed". It is the ICLS-19 rule. A
person who produces goods mainly for own final use does own-use production
work and is not employed, also when part of the production is sold. Only
production mainly for sale or exchange counts as employment.

As for underemployment, nlfreason and the minimum-age pages, the VAR page
changes and schema-sources.json pins it. Before this change, the contract
read VAR-lstatus.md at the source commit b01a198 (no override). The page
keeps its other rules, also "Earlier standards may classify qualifying
own-use production differently", so the new text applies under ICLS-19.

Each check runs in both directions: the pinned page and the contract hold
the rule, and the old page of b01a198, and a contract built from it, lack
every sentence of it.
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

VARIABLE = "lstatus"
# The page that the contract read before this change: the source commit.
OLD = "b01a19839ebaf2536302f80a61e8eca653316109"
# The commit that stated the rule on the page.
RULE_COMMIT = "f6252636c9b8e8d0ad01e60dd9f3c30190fe865c"

# The sentences that state the rule, with the page section of each.
RULE = {
    "For agriculture, fishing, livestock and other goods production, apply "
    "the own-use rule of the ICLS paragraph below.": "Construction notes",
    "Under ICLS-19, an employment route from agricultural, fishing, livestock "
    "or other goods production must require that the production is mainly "
    "for sale or exchange.": "Construction notes",
    "Production mainly for own final use is own-use production work, also "
    "when some or part of it is sold, and it does not support "
    "employment.": "Construction notes",
    "If the questionnaire offers \"mainly for own use\" and \"some for sale\" "
    "or \"partly for sale\" as separate answers, map each answer by its main "
    "intention.": "Construction notes",
    "Only an answer whose main intention is sale or exchange supports "
    "employment.": "Construction notes",
    "An answer that does not show the main intention does not support "
    "employment by itself.": "Construction notes",
    "Name such an answer in the own-use treatment of the proposal, so the "
    "card shows it.": "Construction notes",
    "Under ICLS-19, every employment route from agricultural, fishing, "
    "livestock or other goods production requires production mainly for "
    "sale or exchange.": "Consistency checks",
    "An answer of mainly for own use, with some or part for sale, is in no "
    "employment route.": "Consistency checks",
    "- Under ICLS-19, counting a person as employed because some or part of "
    "the production is sold, when the production is mainly for own final "
    "use.": "Common mistakes",
}
ROW = "| 2026-10-08 | 0.3     |"

# The rules of the page that set the ICLS boundary. They stay.
BOUNDARY = (
    "Use the ICLS resolution declared in `icls_v`.",
    "Under ICLS-19, employment is work for pay or profit; subsistence "
    "production and own-house construction are excluded.",
    "Earlier standards may classify qualifying own-use production "
    "differently.",
    "- Applying the ICLS-19 employment boundary to a survey using an earlier "
    "standard, or vice versa.",
)

# The sentence of the LS prompts that sends the agent to the contract.
DEFERRAL = "Count own-use production only as the GLD contract directs."
PROMPTS = ("section-fill.md", "card-conversation-lstatus.md")


def flat(text):
    return " ".join(text.split())


def sources():
    return json.loads((catalog.ROOT / "schema-sources.json").read_text())


def old_sources():
    found = copy.deepcopy(sources())
    found["source_overrides"].pop(VARIABLE, None)
    return found


def page_at(commit):
    path = sources()["files"][VARIABLE]
    return subprocess.check_output(["git", "show", commit + ":" + path],
                                   cwd=catalog.REPO)


def missing_rule(guidance):
    """Each rule sentence that is not in its section of ``guidance``."""
    return [sentence for sentence, section in RULE.items()
            if flat(sentence) not in flat(guidance.get(section, ""))]


def missing_lines(old_page, new_page):
    """Each line of the old page that the new page does not hold."""
    text = flat(new_page)
    return [line for line in old_page.splitlines()
            if line.strip() and flat(line) not in text]


def build_contract(source_map):
    with (catalog.ROOT / "construction-strategies.csv").open() as stream:
        row = next(item for item in csv.DictReader(stream)
                   if item["gld_variable"] == VARIABLE)
    policy = json.loads((catalog.ROOT / "schema-policies.json").read_text())[VARIABLE]
    metadata, sections, provenance = catalog.load_guidance(VARIABLE, source_map)
    contract, _output = catalog.build_pair(VARIABLE, policy, metadata, sections,
                                           provenance, row)
    return contract


def on_disk(folder, prefix):
    return json.loads((catalog.ROOT / folder / f"{prefix}{VARIABLE}.json").read_text())


class ThePinTests(unittest.TestCase):

    def test_the_page_is_pinned_to_its_page_commit(self):
        override = sources()["source_overrides"][VARIABLE]
        self.assertNotEqual(OLD, override["commit"])
        self.assertEqual("harmonization-2", override["branch"])
        source = on_disk("contract schema", "contract_")["x-gld"]["source"]
        self.assertEqual(override["commit"], source["commit"])
        self.assertEqual(hashlib.sha256(page_at(override["commit"])).hexdigest(),
                         source["sha256"])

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
        tree = (catalog.REPO / sources()["files"][VARIABLE]).read_bytes()
        self.assertEqual(tree, page_at(commit))

    def test_the_output_schema_and_the_audit_name_the_pin(self):
        commit = sources()["source_overrides"][VARIABLE]["commit"]
        output = on_disk("output schema", "output_")
        self.assertEqual(hashlib.sha256(page_at(commit)).hexdigest(),
                         output["x-contract"]["source_sha256"])
        audit = json.loads((catalog.ROOT / "contract-output-audit.json").read_text())
        overrides = audit["catalog_guidance_baseline"]["variable_overrides"]
        self.assertEqual(sources()["source_overrides"][VARIABLE], overrides[VARIABLE])


class ThePageTests(unittest.TestCase):

    def test_the_pinned_page_states_the_rule(self):
        _metadata, sections, _provenance = catalog.load_guidance(VARIABLE, sources())
        self.assertEqual([], missing_rule(sections))
        commit = sources()["source_overrides"][VARIABLE]["commit"]
        self.assertIn(ROW, page_at(commit).decode("utf-8"))

    def test_the_old_page_lacks_every_sentence_of_the_rule(self):
        # The other direction: the page of b01a198, which the contract read
        # before this change, fails the same check for every sentence.
        _metadata, sections, provenance = catalog.load_guidance(VARIABLE, old_sources())
        self.assertEqual(OLD, provenance["commit"])
        self.assertEqual(list(RULE), missing_rule(sections))
        self.assertNotIn(ROW, page_at(OLD).decode("utf-8"))

    def test_every_line_of_the_old_page_stays(self):
        # CHANGED (2026-10-09, kb-k0): the test compares the old page with
        # the page of the rule commit f625263, not with the page of the
        # current pin. Before, it assumed that no later change comes to the
        # page, so a correct later change of one old line failed it. It still
        # checks that the rule commit kept every line of the old page, and
        # it keeps its other direction. The tests above still check that the
        # pinned page holds every sentence of the rule. Owner, 2026-10-09,
        # to the declared test changes: "Yes, as recommended".
        old = page_at(OLD).decode("utf-8")
        new = page_at(RULE_COMMIT).decode("utf-8")
        self.assertEqual([], missing_lines(old, new))
        # The other direction: a page without one old rule fails the check.
        cut = new.replace(BOUNDARY[2], "")
        self.assertEqual(1, len(missing_lines(old, cut)))

    def test_the_rule_applies_under_icls_19(self):
        commit = sources()["source_overrides"][VARIABLE]["commit"]
        page = flat(page_at(commit).decode("utf-8"))
        for sentence in BOUNDARY:
            with self.subTest(sentence=sentence):
                self.assertIn(flat(sentence), page)
        # Each of the three sections states the rule under ICLS-19.
        heads = [sentence for sentence in RULE if "Under ICLS-19," in sentence]
        self.assertEqual({"Construction notes", "Consistency checks", "Common mistakes"},
                         {RULE[sentence] for sentence in heads})
        self.assertEqual(3, len(heads))
        policy = json.loads((catalog.ROOT / "schema-policies.json").read_text())
        statements = {item["id"]: item["statement"]
                      for item in policy[VARIABLE]["requirements"]}
        self.assertIn("do not impose this boundary on earlier standards",
                      statements["icls_boundary"])


class TheContractTests(unittest.TestCase):

    def test_the_contract_holds_the_rule(self):
        guidance = on_disk("contract schema", "contract_")["x-gld"]["guidance"]
        self.assertEqual([], missing_rule(guidance))

    def test_a_contract_from_the_old_page_lacks_the_rule(self):
        guidance = build_contract(old_sources())["x-gld"]["guidance"]
        self.assertEqual(list(RULE), missing_rule(guidance))

    def test_the_contract_on_disk_is_the_build(self):
        built = json.loads(json.dumps(build_contract(sources())))
        self.assertEqual(built, on_disk("contract schema", "contract_"))


class ThePromptTests(unittest.TestCase):

    def test_the_ls_prompts_send_the_agent_to_the_contract(self):
        # The prompts name no own-use rule of their own, so the rule of the
        # contract is the only one that the LS fill and the card read.
        for name in PROMPTS:
            with self.subTest(prompt=name):
                text = flat((HERE.parent / "prompts" / name).read_text())
                self.assertIn(flat(DEFERRAL), text)
                self.assertNotIn("some for sale", text)
                self.assertNotIn("partly for sale", text)


if __name__ == "__main__":
    unittest.main()
