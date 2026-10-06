"""Invented route proposals of the number route variables (2026-10-05).

Every survey, question, column, code, label and value in here is invented.
The firm-size routes read F1 "Do you know how many people work at your
workplace?", F2 "How many people work there?" (asked if F1 is Yes) and F3
"About how many people work there?" (asked if F1 is No, four bands). The
wage routes read W1 "How are you paid?", W2 the monthly amount, W3 the
weekly amount and W4 the band of a person who cannot say. A route gives a
fixed number or the value of a named number column.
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

import route_fixtures as rf  # noqa: E402

NAN = rf.NAN
YES_NO = ((1, "Yes"), (2, "No"))
FIRM_BANDS = ((1, "1 to 4"), (2, "5 to 9"), (3, "10 to 49"), (4, "50 or more"))
# The bounds of each band. The top band is open, so firmsize_u has no route
# for it (the contract: "Open top intervals have a missing upper bound").
LOWER = {1: 1, 2: 5, 3: 10, 4: 50}
UPPER = {1: 4, 2: 9, 3: 49}
# The declared missing code of the exact count and of the monthly amount.
MISSING_COUNT = 9999
MISSING_AMOUNT = 99999
PAY = ((1, "By the month"), (2, "By the week"), (3, "Cannot say"))
WAGE_BANDS = ((1, "Below 1,000"), (2, "1,000 to 1,999"), (3, "2,000 or more"))
WAGE_VALUES = {1: 500, 2: 1500, 3: 2000}
TYPES = {"f1": "numeric", "f2": "numeric", "f3": "numeric", "w1": "numeric",
         "w_month": "numeric", "w_week": "numeric", "w4": "numeric",
         "emp": "numeric", "w_text": "string"}


def numeric_question(qid, text, *, page, applies_if=None, routing=None):
    """A question whose answer is a number, with no options."""
    item = rf.question(qid, text, (), page=page, applies_if=applies_if,
                       routing=routing)
    item["response_type"] = "numeric"
    return item


def plain_binding(qid, column):
    """A matched binding with no code map: the column stores the number."""
    return {"question_id": qid, "status": "matched", "source_ids": [column],
            "code_map": [], "explanation": "The invented column stores the answer."}


def column_route(column, label, *tests):
    """A route that gives the value of the column."""
    item = rf.route(0, label, *tests)
    item["assign"] = {"variable": None, "source_id": column}
    return item


def printed_filter(qid, code):
    return {"input": {"question_id": qid}, "operator": "eq", "value": code}


def firm_routes(variable="firmsize_l", *, scope=None):
    """The firm-size routes: the exact count of F2 when F1 is Yes, else the
    bound of the F3 band. f2 holds the declared missing code 9999."""
    questions = [
        rf.question("F1", "Do you know how many people work at your workplace?",
                    YES_NO, page=21),
        numeric_question("F2", "How many people work there?", page=21,
                         applies_if=printed_filter("F1", 1), routing="Asked if F1 = Yes"),
        rf.question("F3", "About how many people work there?", FIRM_BANDS,
                    page=22, applies_if=printed_filter("F1", 2),
                    routing="Asked if F1 = No"),
    ]
    bindings = [rf.binding("F1", "f1", (1, 2)), plain_binding("F2", "f2"),
                rf.binding("F3", "f3", (1, 2, 3, 4))]
    bounds = LOWER if variable == "firmsize_l" else UPPER
    routes = [column_route("f2", "exact count", rf.test("F1", 1))]
    routes += [rf.route(bounds[code], f"{label} workers", rf.test("F1", 2),
                        rf.test("F3", code))
               for code, label in FIRM_BANDS if code in bounds]
    sources = ("f1", "f2", "f3") + (("emp",) if scope is not None else ())
    proposal = rf.routes_proposal(variable, questions, bindings, routes,
                                  sources=sources, scope=copy.deepcopy(scope))
    proposal["sources"][1]["missing_codes"] = [MISSING_COUNT]
    return proposal


def firm_rows(rows: int, seed: int = 31) -> dict:
    """Random invented rows of f1, f2 and f3: blanks, the declared missing
    code, an exact count below 0 and an unlisted band code 7."""
    pick = random.Random(seed)
    columns = {"f1": [], "f2": [], "f3": [], "emp": []}
    for _ in range(rows):
        f1 = pick.choice([1, 1, 2, 2, NAN])
        columns["f1"].append(float(f1))
        if f1 == 1:
            columns["f2"].append(float(pick.choice([1, 3, 12, 250, MISSING_COUNT,
                                                    NAN, -2])))
            columns["f3"].append(NAN)
        elif f1 == 2:
            columns["f2"].append(NAN)
            columns["f3"].append(float(pick.choice([1, 2, 3, 4, NAN, 7])))
        else:
            columns["f2"].append(float(pick.choice([NAN, 5])))
            columns["f3"].append(NAN)
        columns["emp"].append(float(pick.choice([1, 1, 1, 2, NAN])))
    return columns


def wage_domain(components=("w_month", "w_week")):
    return {"currency": "invented units", "monetary_scale": "units",
            "amount_reference_unit": "the pay period of W1",
            "paired_unit_variable": "unitwage", "job": "primary",
            "reference_family": "seven_day", "keep_valid_exact_amounts": True,
            "included_component_source_ids": list(components),
            "excluded_components_reason": "The invented survey asks no bonus."}


def wage_routes(*, scope=None):
    """The wage routes: the monthly amount, the weekly amount, then the
    midpoint of the band of a person who cannot say. w_month holds the
    declared missing code 99999."""
    questions = [
        rf.question("W1", "How are you paid?", PAY, page=30),
        numeric_question("W2", "How much did you get last month?", page=30,
                         applies_if=printed_filter("W1", 1),
                         routing="Asked if W1 = By the month"),
        numeric_question("W3", "How much did you get last week?", page=30,
                         applies_if=printed_filter("W1", 2),
                         routing="Asked if W1 = By the week"),
        rf.question("W4", "Which band was your pay in?", WAGE_BANDS, page=31,
                    applies_if=printed_filter("W1", 3), routing="Asked if W1 = Cannot say"),
    ]
    bindings = [rf.binding("W1", "w1", (1, 2, 3)), plain_binding("W2", "w_month"),
                plain_binding("W3", "w_week"), rf.binding("W4", "w4", (1, 2, 3))]
    routes = [column_route("w_month", "monthly amount", rf.test("W1", 1)),
              column_route("w_week", "weekly amount", rf.test("W1", 2))]
    routes += [rf.route(WAGE_VALUES[code], f"band {label}", rf.test("W1", 3),
                        rf.test("W4", code))
               for code, label in WAGE_BANDS]
    sources = ("w1", "w_month", "w_week", "w4") + (("emp",) if scope is not None else ())
    proposal = rf.routes_proposal("wage_no_compen", questions, bindings, routes,
                                  sources=sources, scope=copy.deepcopy(scope))
    proposal["sources"][1]["missing_codes"] = [MISSING_AMOUNT]
    proposal["domain"] = wage_domain()
    return proposal


def wage_rows(rows: int, seed: int = 37) -> dict:
    """Random invented rows of w1, w_month, w_week, w4 and emp: blanks, the
    declared missing code, a monthly amount below 0, a fraction and an
    unlisted pay code 5."""
    pick = random.Random(seed)
    columns = {"w1": [], "w_month": [], "w_week": [], "w4": [], "emp": []}
    for _ in range(rows):
        w1 = pick.choice([1, 1, 2, 3, 3, NAN, 5])
        columns["w1"].append(float(w1))
        columns["w_month"].append(float(pick.choice(
            [1200, 2500.5, MISSING_AMOUNT, NAN, -50])) if w1 == 1 else NAN)
        columns["w_week"].append(float(pick.choice([300, 410, NAN])) if w1 == 2
                                 else NAN)
        columns["w4"].append(float(pick.choice([1, 2, 3, NAN])) if w1 == 3 else NAN)
        columns["emp"].append(float(pick.choice([1, 1, 1, 2])))
    return columns


EMPLOYED = {"input": {"source_id": "emp"}, "operator": "eq", "value": 1}
