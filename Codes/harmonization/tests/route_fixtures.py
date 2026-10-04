"""Invented route proposals of category variables (2026-10-04).

Every survey, question, column, code and label in here is invented. The
educat7 routes are the routes of the mockup that the owner approved
(routes/MOCKUP.md, "ok that looks good"): E1 "Have you ever attended
school?", E2 "Did you complete that level?" and E3 "What is the highest
level you attended?". The marital routes read two text-coded columns. The
school routes have a universe (age 5 and over) and a printed filter on S2.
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

from test_schema_catalog import base, source  # noqa: E402

NAN = float("nan")


def question(qid, text, options, *, page=12, applies_if=None, routing=None):
    return {"id": qid, "document_id": "invented-form", "printed_id": qid,
            "page": page, "text_en": text, "wording": "original_english",
            "response_type": "single_choice",
            "options": [{"code": code, "text_en": label} for code, label in options],
            "universe": None, "routing": routing,
            "applies_if": applies_if or {"always": True},
            "reference_period": None, "evidence_refs": ["e1"]}


def binding(qid, column, codes):
    return {"question_id": qid, "status": "matched", "source_ids": [column],
            "code_map": [{"question_code": code, "source_id": column,
                          "stored_codes": [code]} for code in codes],
            "explanation": "The invented column stores the printed codes."}


def test(qid, value):
    operator = "in" if isinstance(value, list) else "eq"
    return {"input": {"question_id": qid}, "operator": operator, "value": value}


def route(value, label, *tests):
    condition = tests[0] if len(tests) == 1 else {"all": list(tests)}
    return {"when": copy.deepcopy(condition),
            "questionnaire_when": copy.deepcopy(condition),
            "label": label, "assign": {"variable": None, "value": value},
            "evidence_refs": ["e1"], "explanation": "The printed chain."}


def routes_proposal(variable, questions, bindings, routes, *, sources,
                    scope=None, dependencies=()):
    proposal = base(variable)
    proposal["sources"] = [source(name) for name in sources]
    proposal["questions"] = questions
    proposal["bindings"] = bindings
    for item in routes:
        item["assign"]["variable"] = variable
    proposal["construction"] = {
        "strategy": "multi_question_construction", "routes": routes,
        "assignment_policy": "first_conclusive_route",
        "otherwise": "unresolved_missing", "unknown_conditions": "preserve_unknown",
        "evidence_refs": ["e1"],
        "explanation": "The first route that is true gives the value."}
    if scope is not None:
        proposal["scope"]["applies_if"] = scope
    proposal["dependencies"] = list(dependencies)
    proposal["dependency_revisions"] = {name: "d" * 64 for name in dependencies}
    return proposal


YES_NO = ((1, "Yes"), (2, "No"))
LEVELS = ((1, "Primary"), (2, "Lower secondary"), (3, "Upper secondary"),
          (4, "Post-secondary"), (5, "University"))


def educat7_routes(scope=None, *, sources=("e1", "e2", "e3")):
    """The eight routes of the mockup over the invented columns e1, e2 and
    e3, which store the printed codes."""
    asked = {"input": {"question_id": "E1"}, "operator": "eq", "value": 1}
    questions = [
        question("E1", "Have you ever attended school?", YES_NO),
        question("E2", "Did you complete that level?", YES_NO, applies_if=asked,
                 routing="Asked if E1 = Yes"),
        question("E3", "What is the highest level you attended?", LEVELS,
                 page=13, applies_if=copy.deepcopy(asked),
                 routing="Asked if E1 = Yes"),
    ]
    bindings = [binding("E1", "e1", (1, 2)), binding("E2", "e2", (1, 2)),
                binding("E3", "e3", (1, 2, 3, 4, 5))]
    routes = [
        route(1, "no education", test("E1", 2)),
        route(2, "primary incomplete", test("E1", 1), test("E2", 2), test("E3", 1)),
        route(3, "primary complete", test("E1", 1), test("E2", 1), test("E3", 1)),
        route(4, "secondary incomplete", test("E1", 1), test("E3", 2)),
        route(4, "secondary incomplete", test("E1", 1), test("E2", 2), test("E3", 3)),
        route(5, "secondary complete", test("E1", 1), test("E2", 1), test("E3", 3)),
        route(6, "higher, not university", test("E1", 1), test("E3", 4)),
        route(7, "university", test("E1", 1), test("E3", 5)),
    ]
    return routes_proposal("educat7", questions, bindings, routes,
                           sources=sources, scope=scope)


def educat7_data_chain():
    """The educat7 routes of the mockup with a chain from the data
    (2026-10-04, addition D): no question prints a filter, and each step of
    a chain (E2, E3) is a data step, asked if e1 = 1."""
    proposal = educat7_routes()
    for item in proposal["questions"]:
        item["applies_if"] = {"always": True}
        item["routing"] = None
    for item in proposal["construction"]["routes"]:
        names = []
        for test_item in item["questionnaire_when"].get("all", [item["questionnaire_when"]]):
            names.append(test_item["input"]["question_id"])
        steps = [name for name in dict.fromkeys(names) if name != "E1"]
        if steps:
            item["chain_source"] = "data"
            item["data_steps"] = [{"question": name, "given": "E1", "asked_if": [1],
                                   "reason": f"{name} is blank when E1 is not Yes."}
                                  for name in steps]
    return proposal


MARITAL_STATUS = (("M", "Married"), ("S", "Single"), ("W", "Widowed"),
                  ("D", "Divorced"))


def marital_text_routes():
    """marital from two text-coded columns: mar ("M", "S", "W", "D") and
    cohab ("Y", "N"), asked if mar is "S"."""
    single = {"input": {"question_id": "M1"}, "operator": "eq", "value": "S"}
    questions = [
        question("M1", "What is your marital status?", MARITAL_STATUS, page=4),
        question("M2", "Do you live together with a partner?",
                 (("Y", "Yes"), ("N", "No")), page=4, applies_if=single,
                 routing="Asked if M1 = Single"),
    ]
    bindings = [binding("M1", "mar", ("M", "S", "W", "D")),
                binding("M2", "cohab", ("Y", "N"))]
    routes = [
        route(1, "married", test("M1", "M")),
        route(3, "living together", test("M1", "S"), test("M2", "Y")),
        route(2, "never married", test("M1", "S"), test("M2", "N")),
        route(5, "widowed", test("M1", "W")),
        route(4, "divorced or separated", test("M1", "D")),
    ]
    return routes_proposal("marital", questions, bindings, routes,
                           sources=("mar", "cohab"))


def school_universe_routes():
    """school for the people aged 5 and over: S1 "Are you attending school
    now?", and S2 "Are you enrolled but on a school holiday?", asked if S1
    is No. The column age_years stores the invented ages."""
    universe = {"input": {"source_id": "age_years"}, "operator": "ge", "value": 5}
    not_now = {"input": {"question_id": "S1"}, "operator": "eq", "value": 2}
    questions = [
        question("S1", "Are you attending school now?", YES_NO, page=7,
                 applies_if=copy.deepcopy(universe)),
        question("S2", "Are you enrolled but on a school holiday?", YES_NO,
                 page=7, applies_if=not_now, routing="Asked if S1 = No"),
    ]
    bindings = [binding("S1", "s1", (1, 2)), binding("S2", "s2", (1, 2))]
    routes = [
        route(1, "attending", test("S1", 1)),
        route(1, "enrolled, on holiday", test("S1", 2), test("S2", 1)),
        route(0, "not attending", test("S1", 2), test("S2", 2)),
    ]
    proposal = routes_proposal("school", questions, bindings, routes,
                               sources=("s1", "s2", "age_years"), scope=universe)
    return proposal


def educat7_rows(rows: int, seed: int = 7) -> dict:
    """Random invented rows for the educat7 routes: e1, e2 and e3 with
    blanks, an unlisted code 9, and age with a blank."""
    pick = random.Random(seed)
    columns = {"e1": [], "e2": [], "e3": [], "age": []}
    for _ in range(rows):
        e1 = pick.choice([1, 1, 1, 2, NAN, 9])
        columns["e1"].append(float(e1))
        asked = e1 == 1
        columns["e2"].append(float(pick.choice([1, 2, 2, NAN])) if asked
                             else float(pick.choice([NAN, NAN, 1])))
        columns["e3"].append(float(pick.choice([1, 2, 3, 4, 5, NAN, 9])) if asked
                             else NAN)
        columns["age"].append(float(pick.choice([3, 5, 6, 7, 30, 61, NAN])))
    return columns


def marital_rows(rows: int, seed: int = 11) -> dict:
    """Random invented rows of the text columns mar and cohab."""
    pick = random.Random(seed)
    columns = {"mar": [], "cohab": []}
    for _ in range(rows):
        status = pick.choice(["M", "S", "S", "W", "D", "", "X"])
        columns["mar"].append(status)
        columns["cohab"].append(pick.choice(["Y", "N", ""]) if status == "S"
                                else pick.choice(["", "", "Y"]))
    return columns


def school_rows(rows: int, seed: int = 13) -> dict:
    """Random invented rows of s1, s2 and age_years."""
    pick = random.Random(seed)
    columns = {"s1": [], "s2": [], "age_years": []}
    for _ in range(rows):
        now = pick.choice([1, 2, 2, NAN])
        columns["s1"].append(float(now))
        columns["s2"].append(float(pick.choice([1, 2, NAN])) if now == 2
                             else float(pick.choice([NAN, NAN, 2])))
        columns["age_years"].append(float(pick.choice([2, 4, 5, 9, 15, 40, NAN])))
    return columns


TYPES = {"e1": "numeric", "e2": "numeric", "e3": "numeric", "age": "numeric",
         "mar": "string", "cohab": "string", "s1": "numeric", "s2": "numeric",
         "age_years": "numeric"}
