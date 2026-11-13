"""The strategy list of the fill and of the [s] conversation (2026-10-05).

Owner, 2026-10-05: "The executable strategies for educat7 does not include
multi_question_construction...", then "we should dadd that fo rall
variables taht allow multi_question_construction", and the choice "Two
steps": this hotfix for the category variables whose routes the runtime
runs, and the routes that give a number (firmsize_l, firmsize_u and
wage_no_compen) in a later build.

Before, runtime.executable_strategies never held multi_question_construction,
and section-fill.md said "Use only the strategies in
runtime.executable_strategies" before it named the routes. The list now holds
the routes when the batch or the card holds a route variable
(section_session.executable_strategies), and runtime.route_variables names
the variables that may use them. The lstatus conversation keeps its own list
(card_conversation.LSTATUS_STRATEGIES).

CHANGED (2026-10-05, option B on this hotfix): lstatus is a route variable
of the fill now. section_session.route_variables reads
schema_catalog.CHAIN_VARIABLES, the 16 route variables and lstatus, so an LS
batch lists the routes and runtime.route_variables names lstatus. The lstatus
conversation still gets LSTATUS_STRATEGIES, and its runtime.route_variables
names lstatus too. The guard reads CHAIN_VARIABLES in place of
ROUTE_VARIABLES and "lstatus", which is the same set of names. The owner
asked to "move lstatus onto the normal LS fill with the coming routes".

CHANGED (2026-10-05, the number routes): the second step of "Two steps".
firmsize_l, firmsize_u and wage_no_compen are route variables now
(schema_catalog.NUMBER_ROUTE_VARIABLES, in ROUTE_VARIABLES and
CHAIN_VARIABLES). A batch with one of them lists the routes, and their
routes run. Before, the guard held them as a later build: outside
CHAIN_VARIABLES, with no routes in the list and the cannot_run card. The
owner: "we should dadd that fo rall variables taht allow
multi_question_construction", and the choice "Two steps".

The runs go through the real run loop, the real fill session and the real
card conversation, with scripted runners: no model call and no network call.
Every survey, column, code, question and reply is invented. Each rule is
tested in both directions.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import payload_builder  # noqa: E402
import run_fixtures as rf  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import test_automatic_run as automatic_tests  # noqa: E402
import test_card_conversation as talk_tests  # noqa: E402
import test_category_routes as routes_tests  # noqa: E402
import test_lstatus_fix as lstatus_tests  # noqa: E402
import test_route_classify_chain as classify_tests  # noqa: E402
import test_section_session as session_tests  # noqa: E402

ROUTES = section_session.ROUTE_STRATEGY
# The variables whose contract allows the routes, and whose routes give a
# number (owner, 2026-10-05: "Two steps").
# CHANGED (2026-10-05, the number routes): the runtime runs their routes
# now. The comment said that the runtime cannot run them yet and that they
# keep the cannot_run card.
NUMBER_ROUTES = ("firmsize_l", "firmsize_u", "wage_no_compen")
# CHANGED (2026-10-07, small [s] context): QUESTION ("Which invented column
# gives the level of education?") is gone; the tests send CHANGE.
REPLY = "The invented column educ gives the level."
# CHANGED (2026-10-07, small [s] context): a change request, which opens
# change mode with the full context.
CHANGE = "Use the invented column educ for the level of education."

_HELD_CONNECT = None


def _no_network(*_args, **_kwargs):
    raise AssertionError("a test of the strategy list opened a network socket")


def setUpModule() -> None:
    global _HELD_CONNECT
    _HELD_CONNECT = socket.socket.connect
    socket.socket.connect = _no_network


def tearDownModule() -> None:
    socket.socket.connect = _HELD_CONNECT


def contract_route_names() -> list[str]:
    """The variables whose contract allows multi_question_construction
    (x-gld allowed_strategies), in file name order."""
    names = []
    for path in sorted((catalog.ROOT / "contract schema").glob("contract_*.json")):
        contract = json.loads(path.read_text(encoding="utf-8"))
        allowed = (contract.get("x-gld") or {}).get("allowed_strategies") or {}
        if ROUTES in allowed:
            names.append(path.stem[len("contract_"):])
    return names


def policy_route_names() -> list[str]:
    """The variables whose policy allows multi_question_construction."""
    policies = json.loads((catalog.ROOT / "schema-policies.json").read_text(
        encoding="utf-8"))
    return [name for name, policy in policies.items()
            if ROUTES in policy.get("allowed_strategies", [])]


def undecided(names) -> list[str]:
    """The names that allow the routes but have no decision: not a route
    variable of the fill and not a number route.

    CHANGED (2026-10-05, option B): the route variables of the fill are
    schema_catalog.CHAIN_VARIABLES, lstatus included. It was ROUTE_VARIABLES
    and "lstatus" (its own list), which is the same set of names.

    CHANGED (2026-10-05, the number routes): CHAIN_VARIABLES holds the
    number routes now, so it is the one list of decisions. It was
    CHAIN_VARIABLES and NUMBER_ROUTES, which is the same set of names."""
    decided = set(catalog.CHAIN_VARIABLES)
    return sorted(set(names) - decided)


def runtime_of(opening) -> dict:
    return opening["runtime"]


# ---------------------------------------------------------------------------
# the guard: each variable that allows the routes has a decision
# ---------------------------------------------------------------------------


class TheGuardTests(unittest.TestCase):
    def test_every_variable_that_allows_routes_has_a_decision(self):
        # A new contract that allows multi_question_construction fails here
        # until someone decides: a route variable, or a later build.
        # CHANGED (2026-11-12, section 10): 26 contracts. It was 20. The
        # owner added the second job: 5 category variables and
        # wage_no_compen_2, each with the decision of its primary
        # counterpart (a route variable).
        contracts = contract_route_names()
        self.assertEqual(26, len(contracts))
        self.assertEqual(sorted(contracts), sorted(policy_route_names()))
        self.assertEqual([], undecided(contracts))

    def test_the_guard_finds_a_new_contract_with_routes(self):
        # The other direction: an invented contract name that allows the
        # routes and has no decision fails the guard.
        self.assertEqual(["invented_count"],
                         undecided(contract_route_names() + ["invented_count"]))

    def test_each_decided_name_still_allows_routes(self):
        # A name of the decision lists that lost the routes in its contract
        # is a stale decision.
        contracts = set(contract_route_names())
        # CHANGED (2026-10-05, option B): CHAIN_VARIABLES holds the 16
        # route variables and lstatus, so the loop reads the same names.
        self.assertEqual(set(catalog.CHAIN_VARIABLES),
                         set(catalog.ROUTE_VARIABLES) | {"lstatus"})
        for name in (*catalog.CHAIN_VARIABLES, *NUMBER_ROUTES):
            with self.subTest(variable=name):
                self.assertIn(name, contracts)
        # CHANGED (2026-10-05, the number routes): the three are route
        # variables now. The loop asserted that they were outside
        # ROUTE_VARIABLES and CHAIN_VARIABLES. They are still not category
        # variables. Owner, 2026-10-05: "we should dadd that fo rall
        # variables taht allow multi_question_construction", and the choice
        # "Two steps".
        # CHANGED (2026-11-12, section 10): wage_no_compen_2 is the fourth
        # number route variable, as its primary counterpart. The list held
        # the three names of NUMBER_ROUTES only.
        self.assertEqual((*NUMBER_ROUTES, "wage_no_compen_2"),
                         catalog.NUMBER_ROUTE_VARIABLES)
        for name in (*NUMBER_ROUTES, "wage_no_compen_2"):
            with self.subTest(number_route=name):
                self.assertIn(name, catalog.ROUTE_VARIABLES)
                self.assertNotIn(name, catalog.CATEGORY_VARIABLES)
                self.assertIn(name, catalog.CHAIN_VARIABLES)


# ---------------------------------------------------------------------------
# the list of a batch
# ---------------------------------------------------------------------------


class TheListTests(unittest.TestCase):
    def test_a_batch_with_a_route_variable_lists_the_routes(self):
        # CHANGED (2026-10-05, option B): the loop reads CHAIN_VARIABLES, so
        # lstatus is in it, and the LS batch lists the routes. Before,
        # lstatus had its own session and was never in a fill batch.
        for name in catalog.CHAIN_VARIABLES:
            with self.subTest(variable=name):
                self.assertEqual(
                    [*section_session.EXECUTABLE_STRATEGIES, ROUTES],
                    section_session.executable_strategies([name]))
        self.assertEqual([*section_session.EXECUTABLE_STRATEGIES, ROUTES],
                         section_session.executable_strategies(
                             ["ed_mod_age", "educat7", "educat_orig"]))
        self.assertEqual([*section_session.EXECUTABLE_STRATEGIES, ROUTES],
                         section_session.executable_strategies(
                             ["minlaborage", "lstatus", "icls_v"]))
        self.assertEqual(["lstatus"], section_session.route_variables(
            ["minlaborage", "lstatus", "icls_v"]))
        # CHANGED (2026-10-05, the number routes): the batches of JOB and
        # WAGE list the routes for the number route variables too.
        self.assertEqual(["firmsize_l", "firmsize_u"], section_session.route_variables(
            ["firmsize_l", "firmsize_u", "whours"]))
        self.assertEqual([*section_session.EXECUTABLE_STRATEGIES, ROUTES],
                         section_session.executable_strategies(["wage_no_compen"]))

    def test_a_batch_with_no_route_variable_does_not_list_them(self):
        # CHANGED (2026-10-05, option B): ["lstatus"] left this list, because
        # lstatus is a route variable of the fill now (the test above). The
        # other two LS variables take its place: they are not route
        # variables. The owner asked to "move lstatus onto the normal LS
        # fill with the coming routes".
        # CHANGED (2026-10-05, the number routes): list(NUMBER_ROUTES) left
        # this list, because the three are route variables now (the test
        # above). Two numbers whose policy allows no routes take their place.
        # Owner, 2026-10-05: "we should dadd that fo rall variables taht
        # allow multi_question_construction".
        for names in (["subnatid1", "survey"], ["age"], ["educat_orig"],
                      ["minlaborage", "icls_v"], ["whours", "unempldur_l"]):
            with self.subTest(variables=names):
                self.assertEqual(list(section_session.EXECUTABLE_STRATEGIES),
                                 section_session.executable_strategies(names))
        # The four strategies that run for every variable do not change.
        self.assertNotIn(ROUTES, section_session.EXECUTABLE_STRATEGIES)


# ---------------------------------------------------------------------------
# the EDU run: the fill opening and the [s] opening of educat7
# ---------------------------------------------------------------------------


class TheEduRunTests(automatic_tests.AutomaticRunCase):
    """The EDU agent of the invented whole run, with the invented column
    educ. The find gives the columns of find_columns; every other EDU
    variable is no_source."""

    def edu_run(self, find_columns, answers):
        self.script.find_columns.update(find_columns)
        # CHANGED (2026-10-08, no word triggers): every talk starts in
        # question mode, so the scripted agent of question mode calls
        # request_change (rf.change_then), and the change session answers
        # in text. The tests read the change session. Before, the words of
        # CHANGE opened change mode at once.
        self.script.talk_with = rf.change_then(lambda opening, first: [])
        self.script.talk_reply = REPLY
        ask, lines, _asked = talk_tests.named_answers(answers)
        code = section_run.run(self.survey, section="EDU", say=lines.append,
                               ask=ask, runner_factory=self.script.factory)
        self.assertEqual(0, code, "\n".join(lines))
        return lines

    def openings(self, kind):
        return [item["opening"] for item in self.script.sessions
                if item.get("kind") == kind]

    def test_the_fill_and_the_s_opening_of_educat7_list_the_routes(self):
        # CHANGED (2026-10-07, small [s] context): the message is CHANGE, a
        # change request. It was QUESTION, a question, which now opens
        # question mode with no runtime strategy list. The list of the [s]
        # opening that this test checks is in change mode. Owner,
        # 2026-10-06: "yes, we need to fix that [s] code".
        # CHANGED (2026-11-12, chat box first): [s] opens the chat box
        # first, so the talk has one more answer, a "" before CHANGE: the
        # Enter in the empty first box, which starts the resolve turn.
        # CHANGE is the second message, as before. Owner, 2026-11-12: "it
        # doesnt let me ask a question... it just auto-prompts for me".
        self.edu_run({"educat7": ["educ"], "educat_orig": ["educ"]},
                     {"educat7": ["s", "k"], "Ask": ["", CHANGE, ""]})
        (fill,) = self.openings("section_fill_task")
        self.assertEqual(["educat7", "educat_orig"],
                         [task["variable"] for task in fill["tasks"]["variables"]])
        runtime = runtime_of(fill)
        self.assertEqual([*section_session.EXECUTABLE_STRATEGIES, ROUTES],
                         runtime["executable_strategies"])
        # Only educat7 may use the routes: educat_orig is not a route
        # variable.
        self.assertEqual(["educat7"], runtime["route_variables"])
        # CHANGED (2026-10-27, the card agent): one session, so one
        # conversation with no mode. It read a question session first.
        # Owner, 2026-10-26: "Yes please" (one session).
        (talk,) = self.openings("card_conversation_task")
        self.assertNotIn("mode", talk)
        # The educat7 card of this fixture is a fill_failed card, so the
        # resolve turn opens the talk, and CHANGE is its second message.
        self.assertIn("resolve", talk)
        (record,) = [item for item in self.script.sessions
                     if item.get("kind") == "card_conversation_task"]
        self.assertEqual(CHANGE, record["openings"][1]["text"])
        self.assertEqual("educat7", talk["card"]["variable"])
        self.assertEqual([*section_session.EXECUTABLE_STRATEGIES, ROUTES],
                         runtime_of(talk)["executable_strategies"])
        self.assertEqual(["educat7"], runtime_of(talk)["route_variables"])

    def test_a_fill_with_no_route_variable_does_not_list_the_routes(self):
        # CHANGED (2026-10-07, small [s] context): the message is CHANGE, a
        # change request. It was QUESTION, a question, which now opens
        # question mode with no runtime strategy list. The list of the [s]
        # opening that this test checks is in change mode. Owner,
        # 2026-10-06: "yes, we need to fix that [s] code".
        self.edu_run({"educat_orig": ["educ"]}, {"educat_orig": ["s", "k"],
                                                 "Ask": [CHANGE, ""]})
        (fill,) = self.openings("section_fill_task")
        self.assertEqual(["educat_orig"],
                         [task["variable"] for task in fill["tasks"]["variables"]])
        self.assertEqual(list(section_session.EXECUTABLE_STRATEGIES),
                         runtime_of(fill)["executable_strategies"])
        self.assertNotIn("route_variables", runtime_of(fill))
        # CHANGED (2026-10-27, the card agent): one session, so one
        # conversation with no mode. It read a question session first.
        # Owner, 2026-10-26: "Yes please" (one session).
        (talk,) = self.openings("card_conversation_task")
        self.assertNotIn("mode", talk)
        self.assertEqual("educat_orig", talk["card"]["variable"])
        self.assertEqual(list(section_session.EXECUTABLE_STRATEGIES),
                         runtime_of(talk)["executable_strategies"])
        self.assertNotIn("route_variables", runtime_of(talk))


# ---------------------------------------------------------------------------
# the lstatus [s] conversation keeps its own list
# ---------------------------------------------------------------------------


class TheLstatusTalkTests(lstatus_tests.LsCase):
    def test_the_lstatus_talk_keeps_its_list_and_the_small_talk_has_no_routes(self):
        # CHANGED (2026-10-05, option B): lstatus is a route variable of the
        # fill now, so runtime.route_variables of the lstatus talk is
        # ["lstatus"]. Before, the test asserted that the talk had no
        # route_variables. The test also checks the LS fill opening now: it
        # lists the routes for lstatus. The owner asked to "move lstatus onto
        # the normal LS fill with the coming routes".
        script = rf.RunScript()
        # CHANGED (2026-10-08, no word triggers): the scripted agent of
        # question mode calls request_change (rf.change_then), and the test
        # reads the two change sessions; the two question sessions make four
        # conversations. The test asserted two.
        script.talk_with = rf.change_then(lambda opening, first: [])
        # CHANGED (2026-10-07, small [s] context): the messages are change
        # requests: lstatus_tests.MINIMUM for minlaborage and
        # lstatus_tests.CHANGE for lstatus. They were lstatus_tests.QUESTION,
        # a question, which now opens question mode with no runtime strategy
        # list. The list of the [s] opening that this test checks is in
        # change mode. Owner, 2026-10-06: "yes, we need to fix that [s]
        # code".
        code, lines, _prompts = self.run_ls(
            script, "s", lstatus_tests.MINIMUM, "", "a",
            "s", lstatus_tests.CHANGE, "", "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        talks = [item["opening"] for item in script.sessions
                 if item.get("kind") == "card_conversation_task"]
        # CHANGED (2026-10-27, the card agent): two conversations, one for
        # each card. It asserted four (two question sessions). Owner,
        # 2026-10-26: "Yes please" (one session).
        self.assertEqual(2, len(talks))
        talks = [opening for opening in talks if "mode" not in opening]
        self.assertEqual(2, len(talks))
        small, route = talks
        self.assertEqual("lstatus", route["card"]["variable"])
        self.assertEqual(list(card_conversation.LSTATUS_STRATEGIES),
                         runtime_of(route)["executable_strategies"])
        self.assertEqual(["lstatus"], runtime_of(route)["route_variables"])
        (fill,) = [item["opening"] for item in script.sessions
                   if item.get("kind") == "section_fill_task"]
        self.assertEqual(["minlaborage", "lstatus", "icls_v"],
                         [task["variable"] for task in fill["tasks"]["variables"]])
        self.assertEqual([*section_session.EXECUTABLE_STRATEGIES, ROUTES],
                         runtime_of(fill)["executable_strategies"])
        self.assertEqual(["lstatus"], runtime_of(fill)["route_variables"])
        # The other direction: the minlaborage talk has no route.
        self.assertEqual(list(section_session.EXECUTABLE_STRATEGIES),
                         runtime_of(small)["executable_strategies"])
        self.assertNotIn("route_variables", runtime_of(small))


# ---------------------------------------------------------------------------
# a variable that is not a route variable and submits routes
# ---------------------------------------------------------------------------


def subnatid1_routes() -> dict:
    """The invented urban routes of the classify tests, given to subnatid1."""
    proposal = classify_tests.urban_routes()
    proposal["variable"] = "subnatid1"
    for item in proposal["construction"]["routes"]:
        item["assign"]["variable"] = "subnatid1"
    return proposal


class TheOtherVariableTests(unittest.TestCase):
    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)
        self.build = geo.write_geo_payload(self)

    def test_the_routes_of_subnatid1_are_refused_next_to_urban(self):
        # The batch holds urban, so the list holds the routes. subnatid1 is
        # not a route variable: its contract does not allow the routes, so
        # its submission is refused.
        runners: list = []
        result = section_session.run_section_fill(
            self.root, self.build, section="GEO", variables=["subnatid1", "urban"],
            find=geo.good_find(), batch_id="b1",
            runner_factory=geo.factory(runners, [[
                geo.call("subnatid1", subnatid1_routes()),
                geo.call("urban", geo.urban_recode())]]))
        runtime = runtime_of(json.loads(runners[0].texts[0]))
        self.assertIn(ROUTES, runtime["executable_strategies"])
        self.assertEqual(["urban"], runtime["route_variables"])
        subnatid1, urban = runners[0].replies[0]
        self.assertNotEqual("accepted", subnatid1["status"])
        self.assertIn("/construction/strategy", json.dumps(subnatid1))
        self.assertNotIn("subnatid1", result.accepted)
        # The other direction: the urban recode of the same request passes.
        self.assertEqual("accepted", urban["status"])
        self.assertIn("urban", result.accepted)

    def test_the_routes_of_a_number_route_run_now(self):
        # CHANGED (2026-10-05, the number routes): this test was
        # test_the_routes_of_a_number_route_still_get_the_cannot_run_card. It
        # asserted that a WAGE batch lists the routes for unitwage only, and
        # that the routes of wage_no_compen get the cannot_run card. The
        # routes of wage_no_compen run now, so the batch names both, and the
        # cannot_run card stays for a number whose policy allows no routes
        # (whours). Owner, 2026-10-05: "we should dadd that fo rall variables
        # taht allow multi_question_construction", and the choice "Two
        # steps".
        self.assertIn(ROUTES, section_session.executable_strategies(
            ["wage_no_compen", "unitwage"]))
        self.assertEqual(["wage_no_compen", "unitwage"],
                         section_session.route_variables(
                             ["wage_no_compen", "unitwage"]))
        folder = Path(tempfile.mkdtemp(dir=self.root))
        proposal = copy.deepcopy(routes_tests.mockup_proposal())
        proposal["variable"] = "wage_no_compen"
        (folder / "proposal.json").write_text(json.dumps(proposal))
        self.assertIsNone(section_run._cannot_run(folder))
        hours = Path(tempfile.mkdtemp(dir=self.root))
        proposal["variable"] = "whours"
        (hours / "proposal.json").write_text(json.dumps(proposal))
        strategy, _sources, logic = section_run._cannot_run(hours)
        self.assertEqual(ROUTES, strategy)
        self.assertIsNone(logic)
        # The other direction: the same routes of educat7 run.
        other = Path(tempfile.mkdtemp(dir=self.root))
        (other / "proposal.json").write_text(
            json.dumps(routes_tests.mockup_proposal()))
        self.assertIsNone(section_run._cannot_run(other))


# ---------------------------------------------------------------------------
# the prompt rule
# ---------------------------------------------------------------------------


class ThePromptTests(unittest.TestCase):
    def flat(self, name):
        return " ".join((HERE.parent / "prompts" / name).read_text(
            encoding="utf-8").split())

    def test_the_fill_rule_names_the_routes_with_the_list(self):
        text = self.flat("section-fill.md")
        self.assertNotIn("Use only the strategies", text)
        self.assertNotIn("may also use", text)
        rule = ("Use a strategy from `runtime.executable_strategies`, or an "
                "operation from `runtime.executable_operations`. The strategy "
                "list holds `multi_question_construction` (routes) only when a "
                "variable of the task may use routes. When "
                "`runtime.route_variables` is present, only the variables in it "
                "may use routes. The runtime runs no other strategy for a "
                "section variable, and it cannot run the routes of another "
                "variable.")
        self.assertIn(rule, text)
        # The classify-first rule stays, after the list rule.
        first = ("Classify first. A variable in `runtime.route_variables` uses "
                 "routes only when the find marked it \"several questions\"")
        self.assertIn(first, text)
        self.assertLess(text.index(rule), text.index(first))
        # CHANGED (2026-10-27, check audit): routes for such a variable get a
        # flag on the card. The prompt said "The runtime refuses routes for
        # it." (item PC-10, owner: "checks flag, never block").
        self.assertIn("A variable marked \"one question\", or with no "
                      "classification, keeps the copy, the recode or the fixed "
                      "value. Routes for it get a flag on the card.", text)
        self.assertNotIn("—", text)

    def test_the_talk_rule_names_the_list(self):
        text = self.flat("card-conversation.md")
        self.assertIn("Routes need `multi_question_construction` in "
                      "`runtime.executable_strategies`.", text)
        self.assertNotIn("—", text)


# ---------------------------------------------------------------------------
# no saved payload becomes stale
# ---------------------------------------------------------------------------


class TheRevisionTests(unittest.TestCase):
    def test_the_payload_revision_does_not_read_the_list_or_the_prompts(self):
        # The revision is the hash of the payload files (shared payload,
        # profiles, labels and the task of each variable). The prompts and
        # the runtime part are not in them, so a saved payload stays
        # current after this change, and the run asks no rebuild question.
        case = unittest.TestCase()
        session_tests.SectionSessionCase.setUp(case)
        try:
            build = geo.write_geo_payload(case, variables=geo.GEO)
            manifest = json.loads((build.root / payload_builder.MANIFEST_NAME)
                                  .read_text(encoding="utf-8"))
            files = b"".join((build.root / ref).read_bytes()
                             for ref in sorted(manifest["artifacts"]))
            for word in (b"executable_strategies", b"route_variables",
                         b"Use a strategy from", b"Classify first"):
                with self.subTest(word=word):
                    self.assertNotIn(word, files)
        finally:
            case.doCleanups()
        source = (HERE.parent / "payload_builder.py").read_text(encoding="utf-8")
        for name in ("import section_session", "import card_conversation",
                     "section-fill.md", "card-conversation.md",
                     "executable_strategies", "route_variables"):
            with self.subTest(name=name):
                self.assertNotIn(name, source)


if __name__ == "__main__":
    unittest.main()
