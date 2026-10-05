"""Invented route proposals and rows of build D2a (2026-10-04).

Owner, 2026-10-04: "1 2 6 7. Potential_lf shoud just be seeking but not
available or those not seeking but available. Underemployment should
basically be a question among the employed, who still want to work more
work. Nlfreason i think we talked about that. I think pretty much they are
all important". For nlfreason, owner, 2026-09-30: "start with why not
available to work, if those people who are available to work are not
looking for work, then we go and see what their reason was".

Every survey, question, column, code, label and value in here is invented.
The questions: P1 "Did you look for work in the last four weeks?" (look),
P2 "Could you start work within two weeks?" (avail), U1 "Would you like to
work more hours?" (more_hours), U2 "Could you start more hours within two
weeks?" (avail_more), U3 "Would you like another job?" (other_job), R1 "Why
were you not available to start work?" (why_na) and R2 "Why did you not
look for work?" (why_ns). The approved GLD columns lstatus, age and
minlaborage come with each set of rows, as the run gives them.

CHANGED (2026-10-04, the rule check of potential_lf and nlfreason): the
route proposals name their question roles (construction.question_roles), as
the output schema now asks. potential_lf names P1 as the search question
and P2 as the availability question. nlfreason names R1 and R2 as the two
reasons; with ``status`` it also binds P1 and P2 and names them. ``roles``
False leaves the roles out. No route and no value changes.
"""
from __future__ import annotations

import copy
import random
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import route_chain  # noqa: E402
import route_fixtures as rf  # noqa: E402

NAN = rf.NAN
YES_NO = rf.YES_NO
# The reason codes of R1 and R2 (invented). R2 has two codes that both mean
# "other" for GLD.
AVAILABILITY_REASONS = ((1, "In school or training"), (2, "Housework or family care"),
                        (3, "Retired"), (4, "Own illness or disability"), (5, "Other"))
SEARCH_REASONS = ((1, "Studying"), (2, "Family duties"), (3, "Retired or too old"),
                  (4, "Ill or disabled"), (5, "Thinks no work is available"),
                  (6, "Other"))
TYPES = {"look": "numeric", "avail": "numeric", "more_hours": "numeric",
         "avail_more": "numeric", "other_job": "numeric", "why_na": "numeric",
         "why_ns": "numeric", "lstatus": "numeric", "age": "numeric",
         "minlaborage": "numeric", "hhid": "string", "pid": "numeric"}
OUTSIDE = {"input": {"gld_variable": "lstatus"}, "operator": "eq", "value": 3}
EMPLOYED = {"input": {"gld_variable": "lstatus"}, "operator": "eq", "value": 1}


def eq_null(qid):
    """The test "the answer to qid is blank"."""
    return {"input": {"question_id": qid}, "operator": "eq", "value": None}


def any_of(*tests):
    return {"any": [copy.deepcopy(item) for item in tests]}


def _with_scope(proposal, scope):
    """The scope on the approved lstatus, declared as a dependency."""
    if scope is not None:
        proposal["scope"]["applies_if"] = copy.deepcopy(scope)
        proposal["dependencies"] = ["lstatus"]
        proposal["dependency_revisions"] = {"lstatus": "d" * 64}
    return proposal


# The question roles of the yes-or-no questions P1 and P2 (invented codes:
# 1 Yes, 2 No).
SEARCH_ROLE = {"question_id": "P1", "yes": [1], "no": [2]}
AVAILABILITY_ROLE = {"question_id": "P2", "yes": [1], "no": [2]}


def _with_roles(proposal, roles):
    """The proposal with construction.question_roles, or as it is (None)."""
    if roles is not None:
        proposal["construction"]["question_roles"] = copy.deepcopy(roles)
    return proposal


def potential_lf_routes(*, scope=None, blank_reads=False, roles=True,
                        both_yes=False):
    """potential_lf from P1 (look) and P2 (avail), the owner's rule.

    ``blank_reads`` gives a wrong first route that reads a blank P2 as "not
    available" (P2 ne Yes), for the blank-part check. ``both_yes`` gives the
    wrong route "searched and available -> 1" in place of 0, for the rule
    check. ``roles`` False leaves question_roles out."""
    questions = [rf.question("P1", "Did you look for work in the last four weeks?",
                             YES_NO, page=21),
                 rf.question("P2", "Could you start work within two weeks?",
                             YES_NO, page=21)]
    bindings = [rf.binding("P1", "look", (1, 2)), rf.binding("P2", "avail", (1, 2))]
    first = (rf.route(1, "searched, not available", rf.test("P1", 1),
                      {"input": {"question_id": "P2"}, "operator": "ne", "value": 1})
             if blank_reads else
             rf.route(1, "searched, not available", rf.test("P1", 1), rf.test("P2", 2)))
    routes = [
        first,
        rf.route(1, "available, did not search", rf.test("P1", 2), rf.test("P2", 1)),
        rf.route(1 if both_yes else 0, "searched and available",
                 rf.test("P1", 1), rf.test("P2", 1)),
        rf.route(0, "neither", rf.test("P1", 2), rf.test("P2", 2)),
    ]
    proposal = rf.routes_proposal("potential_lf", questions, bindings, routes,
                                  sources=("look", "avail"))
    _with_roles(proposal, {"search": SEARCH_ROLE, "availability": AVAILABILITY_ROLE}
                if roles else None)
    return _with_scope(proposal, scope)


def underemployment_routes(*, scope=None, blank_reads=False, other_job=False):
    """underemployment from U1 (more_hours): the wish alone. U2 (avail_more)
    is in the data, and no route reads it (availability is not needed).

    ``other_job`` adds U3 (other_job): 1 when U1 or U3 is Yes, 0 when both
    are No. ``blank_reads`` gives a wrong route that reads a blank U1 as No
    (U1 ne Yes gives 0)."""
    questions = [rf.question("U1", "Would you like to work more hours?", YES_NO,
                             page=30),
                 rf.question("U2", "Could you start more hours within two weeks?",
                             YES_NO, page=30)]
    bindings = [rf.binding("U1", "more_hours", (1, 2)),
                rf.binding("U2", "avail_more", (1, 2))]
    sources = ["more_hours", "avail_more"]
    if other_job:
        questions.append(rf.question("U3", "Would you like another job?", YES_NO,
                                     page=30))
        bindings.append(rf.binding("U3", "other_job", (1, 2)))
        sources.append("other_job")
        routes = [
            rf.route(1, "wants more work", any_of(rf.test("U1", 1), rf.test("U3", 1))),
            rf.route(0, "wants no more work", rf.test("U1", 2), rf.test("U3", 2)),
        ]
    else:
        routes = [
            rf.route(1, "wants more hours", rf.test("U1", 1)),
            (rf.route(0, "does not want more hours",
                      {"input": {"question_id": "U1"}, "operator": "ne", "value": 1})
             if blank_reads else
             rf.route(0, "does not want more hours", rf.test("U1", 2))),
        ]
    proposal = rf.routes_proposal("underemployment", questions, bindings, routes,
                                  sources=sources)
    return _with_scope(proposal, scope)


# The GLD nlfreason code of each reason code (1 Student, 2 Housekeeper, 3
# Retired, 4 Disabled, 5 Other).
AVAILABILITY_TO_GLD = {1: 1, 2: 2, 3: 3, 4: 4, 5: 5}
SEARCH_TO_GLD = {1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 5}
_LABELS = {1: "student", 2: "housekeeper", 3: "retired", 4: "disabled", 5: "other"}


def nlfreason_routes(*, scope=None, search_first=False, roles=True, status=False,
                     available_only=False):
    """nlfreason from R1 (why_na) first, then R2 (why_ns) when R1 is blank.

    ``search_first`` puts the routes of the search reason first and drops
    the blank test, the order that the owner's rule forbids. It gives
    another code to a person with both reasons.

    ``roles`` names R1 and R2 as the two reasons; with ``status`` the
    proposal also binds P1 (look) and P2 (avail), which no route reads, and
    names them as the search and the availability questions. Without
    ``status`` the two are null. ``available_only`` (with ``status``) makes
    each route of the search reason also test P1 = No and P2 = Yes: the
    owner's rule, "if those people who are available to work are not
    looking for work, then we go and see what their reason was"."""
    questions = [rf.question("R1", "Why were you not available to start work?",
                             AVAILABILITY_REASONS, page=22),
                 rf.question("R2", "Why did you not look for work?", SEARCH_REASONS,
                             page=22)]
    bindings = [rf.binding("R1", "why_na", tuple(AVAILABILITY_TO_GLD)),
                rf.binding("R2", "why_ns", tuple(SEARCH_TO_GLD))]
    sources = ["why_na", "why_ns"]
    if status:
        questions += [rf.question("P1", "Did you look for work in the last four weeks?",
                                  YES_NO, page=21),
                      rf.question("P2", "Could you start work within two weeks?",
                                  YES_NO, page=21)]
        bindings += [rf.binding("P1", "look", (1, 2)), rf.binding("P2", "avail", (1, 2))]
        sources += ["look", "avail"]
    available = [rf.route(gld, f"{_LABELS[gld]} (not available)", rf.test("R1", code))
                 for code, gld in AVAILABILITY_TO_GLD.items()]
    searched = []
    for gld in sorted(set(SEARCH_TO_GLD.values())):
        codes = [code for code, value in SEARCH_TO_GLD.items() if value == gld]
        answer = rf.test("R2", codes if len(codes) > 1 else codes[0])
        tests = ([] if search_first else [eq_null("R1")]) + (
            [rf.test("P1", 2), rf.test("P2", 1)] if available_only else []) + [answer]
        searched.append(rf.route(gld, f"{_LABELS[gld]} (did not search)", *tests))
    routes = searched + available if search_first else available + searched
    proposal = rf.routes_proposal("nlfreason", questions, bindings, routes,
                                  sources=sources)
    _with_roles(proposal, {"availability_reason": "R1", "search_reason": "R2",
                           "availability": AVAILABILITY_ROLE if status else None,
                           "search": SEARCH_ROLE if status else None}
                if roles else None)
    return _with_scope(proposal, scope)


# ---------------------------------------------------------------------------
# A chain from the data (routes build, addition D), for a survey with no
# questionnaire. Added when D2a moved onto the routes commit acc6d2e.
# ---------------------------------------------------------------------------

def with_data_chain(proposal, steps):
    """The routes of ``proposal`` with the chain source "data": each route
    with a step (route_chain.chain_steps) gets the data step of each of its
    step questions from ``steps`` (question id -> given, asked_if or no_skip,
    and reason). A route of one question has no step and stays as it is."""
    for route in proposal["construction"]["routes"]:
        keys = route_chain.chain_steps(route)
        if keys:
            route["chain_source"] = "data"
            route["data_steps"] = [{"question": key, **copy.deepcopy(steps[key])}
                                   for key in keys]
    return proposal


def potential_lf_data_chain(*, no_skip=False):
    """potential_lf_routes with a chain from the data: no document prints
    the filter of P2, and the data show that P2 (avail) is asked when P1
    (look) has an answer, 1 or 2. ``no_skip`` marks the step no_skip."""
    step = ({"given": "P1", "no_skip": True,
             "reason": "P2 is asked whatever the answer to P1."} if no_skip else
            {"given": "P1", "asked_if": [1, 2],
             "reason": "P2 is blank when P1 is blank."})
    return with_data_chain(potential_lf_routes(), {"P2": step})


def nlfreason_data_chain():
    """nlfreason_routes with a chain from the data: R2 (why_ns) is asked
    whatever R1 (why_na) is, so its step is no_skip. The routes still test
    that R1 is blank before they read R2."""
    return with_data_chain(nlfreason_routes(), {"R2": {
        "given": "R1", "no_skip": True,
        "reason": "R2 is asked whatever R1 is; the routes test that R1 is blank."}})


def potential_lf_chain_rows(*, outside_answered=1):
    """(inputs, approved columns, expected potential_lf), by hand, for a
    survey with no questionnaire. 11 people answered P1 (look), and 60
    people have no answer to P1; ``outside_answered`` of the 60 answered P2
    (avail) anyway. The counts of the step P2 given P1 (asked if 1 or 2):
    P1 = 1: 5 rows, 5 answered; P1 = 2: 6 rows, 5 answered; blank: 60 rows,
    ``outside_answered`` answered."""
    rows = (
        # lstatus, age, minlaborage, look, avail -> potential_lf
        [(3, 30, 15, 1, 2, 1)] * 3        # searched, not available
        + [(3, 30, 15, 2, 1, 1)] * 2      # available, did not search
        + [(3, 30, 15, 1, 1, 0)] * 2      # searched and available
        + [(3, 30, 15, 2, 2, 0)] * 3      # neither
        + [(3, 30, 15, 2, NAN, None)]     # availability blank: a part is missing
        + [(3, 30, 15, NAN, 1, None)] * outside_answered  # answered anyway
        + [(1, 30, 15, NAN, NAN, None)] * (60 - outside_answered)  # not asked
    )
    columns = _columns(rows, ("lstatus", "age", "minlaborage", "look", "avail"))
    expected = [row[5] for row in rows]
    approved = {name: columns.pop(name) for name in APPROVED}
    return columns, approved, expected


# ---------------------------------------------------------------------------
# The rows, each code by hand
# ---------------------------------------------------------------------------

def _columns(rows, names):
    return {name: [row[index] for row in rows] for index, name in enumerate(names)}


APPROVED = ("lstatus", "age", "minlaborage")


def potential_lf_rows():
    """(inputs, approved columns, expected potential_lf), by hand."""
    rows = [
        # lstatus, age, minlaborage, look, avail -> potential_lf
        (3, 30, 15, 1, 2, 1),       # searched, not available
        (3, 40, 15, 2, 1, 1),       # available, did not search
        (3, 50, 15, 2, 2, 0),       # neither
        (3, 22, 15, 1, 1, 0),       # searched and available (both known)
        (3, 35, 15, 1, NAN, None),  # availability blank: a part is missing
        (3, 35, 15, NAN, 1, None),  # search blank: a part is missing
        (3, 35, 15, 9, 1, None),    # code 9 is not in the code map: blank
        (1, 30, 15, 2, 1, None),    # employed: outside the universe
        (2, 30, 15, 1, 1, None),    # unemployed: outside the universe
        (NAN, 12, 15, 2, 1, None),  # below the labor age: no lstatus
        (3, 14, 15, 2, 1, None),    # lstatus 3 below the labor age: cleared
    ]
    columns = _columns(rows, ("lstatus", "age", "minlaborage", "look", "avail"))
    expected = [row[5] for row in rows]
    approved = {name: columns.pop(name) for name in APPROVED}
    return columns, approved, expected


def underemployment_rows():
    """(inputs, approved columns, expected underemployment), by hand."""
    rows = [
        # lstatus, age, minlaborage, more_hours, avail_more, other_job -> value
        (1, 30, 15, 1, 2, NAN, 1),       # wants more, not available: still 1
        (1, 30, 15, 1, 1, NAN, 1),       # wants more and available
        (1, 45, 15, 2, NAN, 2, 0),       # asked, does not want more
        (1, 45, 15, NAN, NAN, NAN, None),  # employed, no answer
        (1, 45, 15, 9, 1, NAN, None),    # code 9 reads as blank
        (2, 30, 15, 1, 1, NAN, None),    # unemployed
        (3, 30, 15, 1, NAN, NAN, None),  # outside the labor force
        (1, 14, 15, 1, 1, NAN, None),    # below the labor age
    ]
    columns = _columns(rows, ("lstatus", "age", "minlaborage", "more_hours",
                              "avail_more", "other_job"))
    expected = [row[6] for row in rows]
    approved = {name: columns.pop(name) for name in APPROVED}
    return columns, approved, expected


def nlfreason_rows():
    """(inputs, approved columns, expected nlfreason), by hand."""
    rows = [
        # lstatus, age, minlaborage, why_na, why_ns -> nlfreason
        (3, 19, 15, 1, NAN, 1),     # not available: in school
        (3, 70, 15, 4, 1, 4),       # both reasons: the availability reason wins
        (3, 33, 15, NAN, 2, 2),     # available, did not search: family duties
        (3, 33, 15, NAN, 6, 5),     # did not search: other
        (3, 33, 15, NAN, 5, 5),     # did not search: thinks no work, other
        (3, 33, 15, NAN, NAN, None),  # no reason
        (3, 66, 15, 9, 3, 3),       # code 9 reads as blank: the search reason
        (1, 33, 15, 1, NAN, None),  # employed
        (2, 33, 15, NAN, 1, None),  # unemployed
    ]
    columns = _columns(rows, ("lstatus", "age", "minlaborage", "why_na", "why_ns"))
    expected = [row[5] for row in rows]
    approved = {name: columns.pop(name) for name in APPROVED}
    return columns, approved, expected


def nlfreason_status_rows():
    """(inputs, approved columns, expected nlfreason), by hand, for
    nlfreason_routes(status=True, available_only=True): the reason for no
    job search goes only to people who could start work (P2 = Yes) and did
    not look (P1 = No). Added (2026-10-04, the rule check)."""
    rows = [
        # lstatus, age, minlaborage, look, avail, why_na, why_ns -> nlfreason
        (3, 19, 15, 2, 2, 1, NAN, 1),       # could not start: in school (R1)
        (3, 70, 15, 2, 2, 4, 1, 4),         # both reasons: the availability reason
        (3, 33, 15, 2, 1, NAN, 2, 2),       # could start, did not look: family
        (3, 34, 15, 2, 1, NAN, 6, 5),       # could start, did not look: other
        (3, 40, 15, 2, 2, NAN, 1, None),    # could not start, no R1: no search reason
        (3, 41, 15, 2, NAN, NAN, 3, None),  # availability blank: no search reason
        (3, 42, 15, 1, 1, NAN, 4, None),    # looked for work: no search reason
        (3, 43, 15, NAN, 1, NAN, 4, None),  # search blank: no search reason
        (3, 44, 15, 2, 1, NAN, NAN, None),  # no reason
        (1, 45, 15, 2, 1, NAN, 2, None),    # employed
        (2, 46, 15, 1, 1, 4, 1, None),      # unemployed, with both reasons
    ]
    columns = _columns(rows, ("lstatus", "age", "minlaborage", "look", "avail",
                              "why_na", "why_ns"))
    expected = [row[7] for row in rows]
    approved = {name: columns.pop(name) for name in APPROVED}
    return columns, approved, expected


def random_rows(variable, count, seed):
    """Random invented rows for the Python-Stata parity of one variable:
    inputs with blanks and unlisted codes, and the approved columns."""
    pick = random.Random(seed)
    columns = {"lstatus": [], "age": [], "minlaborage": []}
    names = {"potential_lf": ("look", "avail"),
             "underemployment": ("more_hours", "avail_more", "other_job"),
             "nlfreason": ("why_na", "why_ns")}[variable]
    for name in names:
        columns[name] = []
    for _ in range(count):
        columns["lstatus"].append(float(pick.choice([1, 2, 3, 3, 3, NAN])))
        columns["age"].append(float(pick.choice([10, 14, 15, 16, 30, 70, NAN])))
        columns["minlaborage"].append(15.0)
        for name in names:
            codes = ([1, 2, 3, 4, 5, 6, 9, NAN, NAN] if name.startswith("why")
                     else [1, 2, 2, 9, NAN])
            columns[name].append(float(pick.choice(codes)))
    approved = {name: columns.pop(name) for name in APPROVED}
    return columns, approved
