"""Fake chat runners for the variable agent tests. No model, no network.

Each fake stands where ``variable_agent.build_runner`` stands: it has
``run_turn(text)`` and ``request_count()``, and it drives the real tools
through the real session. Every test exercises the real verifications,
the real engine runs, the real duty tables and the real repeat guard;
only the thing that would cost money is replaced. This is the pattern of
Codes/assembly/tests/agent_fakes.py.

The facts objects and the coding answers below are TEST DATA that
stands where the model stands. The decision code holds no such answer,
and the session verifies each one the same way it would verify a
model's.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import varagent_fixtures as fx  # noqa: E402


def _as_json(text: str):
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


# ---------------------------------------------------------------------------
# the scripted answers: what a careful model would submit
# ---------------------------------------------------------------------------


def wage_facts(quote: str = "Weekly wage bracket") -> dict:
    """The case A facts for wage. A wrong ``quote`` makes the grounding
    fault the fault tests need."""
    return {
        "variable": "wage",
        "facts": {
            "provided_in_data": {"answer": False, "searched": ["D1"]},
            "components_in_data": {"answer": True,
                                   "variables": ["b5_q5"],
                                   "quote": quote},
            "asked_in_questionnaire": {
                "answer": True, "question": "B5_q5",
                "quote": "Which bracket holds the weekly wage?"},
            "captured_exactly": {"answer": True},
            "twins": {"answer": False},
            "constant_from_identity": {"answer": False},
        },
        "expected_transforms": [{"type": "imputation", "why": "The source gives wage brackets, not exact amounts."}],
        "sure": True,
        "note": "invented test facts",
    }


WAGE_BLOCK = """\
gen wage = .
replace wage = 60 if b5_q5 == 1
replace wage = 300 if b5_q5 == 2
replace wage = 750 if b5_q5 == 3
label var wage "Wage, main job"
"""

BAD_BLOCK = "egen wage = rowtotal(b5_q5)"


def wage_answer(block: str = WAGE_BLOCK) -> dict:
    return {
        "variable": "wage",
        "transforms": [{"type": "imputation", "detail": {
            "source": "b5_q5", "brackets": {"1": [20, 100], "2": [100, 500], "3": [500, None]},
            "point": "midpoint", "top_factor": 1.5,
            "assumption": "Use bracket midpoints; the open bracket is 1.5 times its lower bound."}}],
        "mapping": {
            "sources": [
                {"variable": "b5_q5", "dataset": "D1",
                 "question": {"id": "B5_q5",
                              "text": "Which bracket holds the weekly "
                                      "wage?",
                              "page": 32},
                 "note": ""}],
            "evidence": "Weekly wage bracket",
            "alternatives_rejected": []},
        "case_evidence": {},
        "logic": {
            "universe": "employed wage workers",
            "stata_block": block,
            "response_map": [
                {"raw": 1, "raw_label": "Bracket 20-100",
                 "gld": 60, "gld_label": ""},
                {"raw": 2, "raw_label": "Bracket 100-500",
                 "gld": 300, "gld_label": ""},
                {"raw": 3, "raw_label": "Bracket 500 and over",
                 "gld": 750, "gld_label": ""}],
            "missing_tokens": [],
            "depends_on": [],
            "feeds": []},
        "flag_reasons": [],
    }


def wage_answer_free_text_source(block: str = WAGE_BLOCK) -> dict:
    """A coding answer whose mapping names the free-text pay_note
    column as its first source. The card's category counts would then
    enumerate raw text values, so the session must refuse it."""
    answer = wage_answer(block)
    answer["mapping"]["sources"].insert(
        0, {"variable": "pay_note", "dataset": "D1", "question": None,
            "note": "a free-text column, planted by the test"})
    answer["mapping"]["evidence"] = "How the wage was paid"
    return answer


def empstat_facts() -> dict:
    return {
        "variable": "empstat",
        "facts": {
            "provided_in_data": {"answer": True, "variable": "emp_nso",
                                 "quote": "Employment status (NSO)"},
            "components_in_data": {"answer": True,
                                   "variables": ["work1"],
                                   "quote": "Did any work last week?"},
            "asked_in_questionnaire": {
                "answer": True, "question": "B51_q1",
                "quote": "Did you do any work last week?"},
            "captured_exactly": {"answer": True},
            "twins": {"answer": False},
            "constant_from_identity": {"answer": False},
        },
        "expected_transforms": [],
        "sure": True,
        "note": "invented test facts",
    }


EMPSTAT_BLOCK = """\
gen empstat = .
replace empstat = 1 if work1 == 1
replace empstat = 2 if work1 == 2
"""


def empstat_answer(agreement_share: float | None) -> dict:
    """The B1 coding answer. ``agreement_share`` None leaves the whole
    comparison out, which is the duty refusal the B1 test needs."""
    evidence: dict = {}
    if agreement_share is not None:
        evidence["comparison"] = {
            "provided": "emp_nso",
            "rebuilt_from": ["B51_q1"],
            "agreement_share": agreement_share,
            "who_differs": "unpaid family workers",
            "choice": "rebuilt",
            "why": "GLD follows ICLS; the NSO status differs on unpaid "
                   "family work"}
    return {
        "variable": "empstat",
        "mapping": {
            "sources": [
                {"variable": "emp_nso", "dataset": "D1", "question": None,
                 "note": "the NSO's own status, kept as the benchmark"},
                {"variable": "work1", "dataset": "D1",
                 "question": {"id": "B51_q1",
                              "text": "Did you do any work last week?",
                              "page": 10},
                 "note": ""}],
            "evidence": "Employment status (NSO)",
            "alternatives_rejected": []},
        "case_evidence": evidence,
        "logic": {
            "universe": "all household members",
            "stata_block": EMPSTAT_BLOCK,
            "response_map": [
                {"raw": 1, "raw_label": "Yes", "gld": 1,
                 "gld_label": "Employed"},
                {"raw": 2, "raw_label": "No", "gld": 2,
                 "gld_label": "Not employed"}],
            "missing_tokens": [],
            "depends_on": [],
            "feeds": []},
        "flag_reasons": [],
    }


def contract_facts() -> dict:
    return {
        "variable": "contract",
        "facts": {
            "provided_in_data": {"answer": False, "searched": ["D1"]},
            "components_in_data": {"answer": False, "searched": ["D1"]},
            "asked_in_questionnaire": {
                "answer": True, "question": "B5_q6",
                "quote": "Does the job have a written contract?"},
            "captured_exactly": {
                "answer": False,
                "why": "the question was asked and no variable holds "
                       "the answer"},
            "twins": {"answer": False},
            "constant_from_identity": {"answer": False},
        },
        "expected_transforms": [],
        "sure": True,
        "note": "invented test facts",
    }


def contract_answer() -> dict:
    return {
        "variable": "contract",
        "mapping": {
            "sources": [
                {"variable": None, "dataset": None,
                 "question": {"id": "B5_q6",
                              "text": "Does the job have a written "
                                      "contract?",
                              "page": 32},
                 "note": "asked, not captured"}],
            "evidence": "Does the job have a written contract?",
            "alternatives_rejected": []},
        "case_evidence": {
            "not_captured": {
                "searched": ["D1"],
                "note": "no variable in any dataset matches"}},
        "logic": {
            "universe": "employed wage workers",
            "stata_block": "gen contract = .\n",
            "response_map": [],
            "missing_tokens": [],
            "depends_on": [],
            "feeds": []},
        "flag_reasons": [],
    }


# ---------------------------------------------------------------------------
# the fakes
# ---------------------------------------------------------------------------


class FakeRunner:
    """The common shape: run_turn, request_count, and one counted call
    per tool dispatch, as the real runner counts its sends."""

    def __init__(self, session):
        self.session = session
        self.requests = 0
        self.turns: list[str] = []
        self.answers: list[str] = []

    def request_count(self) -> int:
        return self.requests

    def _call(self, name: str, args: dict) -> str:
        self.requests += 1
        answer = self.session.dispatch(name, args)
        self.answers.append(answer)
        return answer

    def classify(self, obj: dict) -> str:
        return self._call("submit_classification", {"classification": obj})

    def submit(self, answer: dict) -> str:
        return self._call("submit_coding", {"answer": answer})


class HappyA(FakeRunner):
    """The happy path: classify case A, one try_block, submit."""

    def run_turn(self, text: str) -> str:
        self.turns.append(text)
        self.requests += 1
        self.classify(wage_facts())
        self._call("try_block", {"stata_block": WAGE_BLOCK})
        self.submit(wage_answer())
        return "done"


class RebuildsB1(FakeRunner):
    """Case B1: rebuild, measure the cross table, submit with the
    comparison. ``with_comparison`` False leaves the comparison out and
    resubmits the same answer when it is refused, so the second fault
    ends the session."""

    def __init__(self, session, with_comparison: bool = True):
        super().__init__(session)
        self.with_comparison = with_comparison
        self.share: float | None = None

    def run_turn(self, text: str) -> str:
        self.turns.append(text)
        self.requests += 1
        if self.session.classification is None:
            self.classify(empstat_facts())
            self._call("try_block", {"stata_block": EMPSTAT_BLOCK})
            found = _as_json(self._call("crosstab", {"a": "emp_nso",
                                                     "b": "empstat"}))
            if found:
                self.share = found.get("agreement_share")
        self.submit(empstat_answer(self.share if self.with_comparison
                                   else None))
        return "done"


class WrongQuote(FakeRunner):
    """A grounding fault: the first classification quotes a label that
    does not exist. ``fix`` True corrects it after the bounce and
    finishes; False repeats the fault, so the session ends."""

    def __init__(self, session, fix: bool = True):
        super().__init__(session)
        self.fix = fix

    def run_turn(self, text: str) -> str:
        self.turns.append(text)
        self.requests += 1
        self.classify(wage_facts(quote="Monthly wage bracket"))
        if self.fix:
            self.classify(wage_facts())
            self._call("try_block", {"stata_block": WAGE_BLOCK})
            self.submit(wage_answer())
        else:
            self.classify(wage_facts(quote="Monthly wage bracket"))
        return "done"


class SubsetTrip(FakeRunner):
    """A try_block outside the engine's subset, then the fixed block.
    The refusal names the line, and the session survives it."""

    def run_turn(self, text: str) -> str:
        self.turns.append(text)
        self.requests += 1
        self.classify(wage_facts())
        self._call("try_block", {"stata_block": BAD_BLOCK})
        self._call("try_block", {"stata_block": WAGE_BLOCK})
        self.submit(wage_answer())
        return "done"


class LoopsForever(FakeRunner):
    """Classifies, then iterates the same block and never submits. The
    repeat guard is the only thing that can end it: the second identical
    block answers from the kept answer, and the third ends the session."""

    def __init__(self, session, per_turn: int = 12):
        super().__init__(session)
        self.per_turn = per_turn

    def run_turn(self, text: str) -> str:
        self.turns.append(text)
        self.requests += 1
        if self.session.classification is None:
            self.classify(wage_facts())
        for _ in range(self.per_turn):
            self._call("try_block", {"stata_block": WAGE_BLOCK})
        return "still looking"


def wage_block_variant(number: int) -> str:
    """One valid wage block that differs from the others only in its
    label text, so every try is a different call."""
    return WAGE_BLOCK.replace('label var wage "Wage, main job"',
                              f'label var wage "Wage, main job, try {number}"')


class TriesTenBlocks(FakeRunner):
    """Normal slow work past the old caps (6 turns, 6 try_block calls,
    12 requests): ten different blocks over eight turns, then the
    submission on the eighth turn."""

    PLAN = {1: (1, 2, 3), 2: (4,), 3: (5,), 4: (6,), 5: (7,), 6: (8,),
            7: (9,), 8: (10,)}

    def run_turn(self, text: str) -> str:
        self.turns.append(text)
        self.requests += 1
        turn = len(self.turns)
        if self.session.classification is None:
            self.classify(wage_facts())
        for number in self.PLAN.get(turn, ()):
            self._call("try_block",
                       {"stata_block": wage_block_variant(number)})
        if turn == 8:
            self.submit(wage_answer())
        return "done" if turn == 8 else "still trying"


class Silent(FakeRunner):
    """A model that answers every turn with text and never calls a
    tool. The idle-turn guard ends it."""

    def run_turn(self, text: str) -> str:
        self.turns.append(text)
        self.requests += 1
        return "I am thinking."


class RecordsLimits(HappyA):
    """The happy path, and a record of what the session configures on
    the runner."""

    def __init__(self, session):
        super().__init__(session)
        self.configured = None

    def configure_limits(self, **kwargs):
        self.configured = kwargs


class GivesUpD(FakeRunner):
    """The give-up path: not_asked and absent facts make case D, and
    the block is gen contract = . with the searched evidence."""

    def run_turn(self, text: str) -> str:
        self.turns.append(text)
        self.requests += 1
        self.classify(contract_facts())
        self._call("try_block", {"stata_block": "gen contract = .\n"})
        self.submit(contract_answer())
        return "done"


class ProbesRaw(FakeRunner):
    """A fake that hunts the planted sentinels through every leak path
    the checker found: a gen copy of the free-text column, a crosstab
    of the free-text column, a crosstab of the continuous column, and
    a coding answer that names the free-text column as a mapping
    source. It then submits the correct answer, so the session still
    ends with an accepted card."""

    def run_turn(self, text: str) -> str:
        self.turns.append(text)
        self.requests += 1
        if self.session.classification is None:
            self.classify(wage_facts())
            self._call("try_block",
                       {"stata_block": "gen cop_note = pay_note"})
            self._call("crosstab", {"a": "pay_note", "b": "pay_note"})
            self._call("crosstab", {"a": "wage_amt", "b": "wage_amt"})
            self._call("try_block", {"stata_block": WAGE_BLOCK})
            self.submit(wage_answer_free_text_source())
        self.submit(wage_answer())
        return "done"


class Boom(FakeRunner):
    """The transport fails on the first turn."""

    def run_turn(self, text: str) -> str:
        raise RuntimeError("the gateway said no")


AGREEMENT_SHARE = fx.AGREEMENT_SHARE
