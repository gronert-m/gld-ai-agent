"""Fake chat runners for the key agent tests. No model, no network.

Each fake stands where ``readiness_chat.build_runner`` stands: it has
``run_turn(text)`` and ``request_count()``, and it drives the real tools
through the real session. So every test exercises the real vetoes, the
real measurements and the real caps; only the thing that would cost money
is replaced.

The model's first job is the identification universe of each dataset.
``careful_universe`` is what the scripted agent submits for it: the
universe a careful reader would give after reading the names, the labels
and the categories the session shows. It is TEST DATA that stands where
the model stands. The decision code holds no such list, and a test proves
that a column the reader leaves out is never measured.

``GreedySearch`` is the honest one. It submits the universe with a test
plan, then grows a key one universe column at a time until the key is
unique, with a reason for every measurement, exactly as the prompt asks a
model to, and it submits. It tries the unflagged columns first and a
flagged column last, as a careful model would, and it gives a reason for
each flagged column it keeps. It is how the tests prove the tools can
FIND a key rather than only refuse a bad one.

CHANGED, for the 2026-09-18 flags. At 6fa9853 a flagged column was a
vetoed column, and the scripted agent never saw it among the usable
columns. Now the usable columns hold it, so the default order puts it
last. On the fixtures the plans are the plans of 6fa9853.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import key_columns as kc  # noqa: E402
import key_tools  # noqa: E402


def _as_json(text: str):
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


# ---------------------------------------------------------------------------
# the careful reader: the universe a person would submit for the fixtures
# ---------------------------------------------------------------------------

# What a careful reader makes of each variable name the fixtures use, with
# the reason it would give. The reader also reads the label and the
# categories: a "region" whose categories are Urban and Rural is the area
# type of the design. The survey words (the Thai "changwad" for a
# province) are the kind of knowledge a model brings and a word list does
# not. Every name not here stays out of the universe.
CAREFUL_READS = {
    "hhid": (kc.HOUSEHOLD, "the name and the label say household "
                           "identifier"),
    "hhno": (kc.HOUSEHOLD, "the name and the label say household number"),
    "dwellno": (kc.HOUSEHOLD, "the label says dwelling number, which "
                              "numbers the dwellings of a household"),
    "pid": (kc.PERSON_LINE, "the label says person line number"),
    "line": (kc.PERSON_LINE, "the label says line number of the person"),
    "mem_no": (kc.PERSON_LINE, "the label says member number, the roster "
                               "line inside the household"),
    "psu": (kc.SAMPLING_UNIT, "the name and the label say primary sampling "
                              "unit"),
    "ea": (kc.SAMPLING_UNIT, "the label says enumeration area"),
    "strata": (kc.STRATUM, "the label says sampling stratum"),
    "region": (kc.GEOGRAPHY, "the label says region of residence"),
    "reg": (kc.GEOGRAPHY, "the label says region"),
    "cwd": (kc.GEOGRAPHY, "changwad is the Thai word for province, and its "
                          "76 whole-number codes fit the provinces"),
    "prov_code": (kc.GEOGRAPHY, "the label says province code"),
    "subnatid1": (kc.GEOGRAPHY, "the GLD name of the first subnational "
                                "level"),
    "subnatid2": (kc.GEOGRAPHY, "the GLD name of the second subnational "
                                "level"),
    "subnatid2_prev": (kc.GEOGRAPHY, "the previous coding of the GLD "
                                     "second subnational level"),
    "month": (kc.PERIOD, "the label says month of the interview"),
    "recordno": (kc.INTERVIEW, "the label says record number inside the "
                               "person"),
    "isic_code": (kc.INDUSTRY_CODE, "the label says industry code, and the "
                                    "survey holds an industry lookup"),
    "industrycat_isic": (kc.INDUSTRY_CODE, "the label says ISIC code of the "
                                           "primary job"),
    "isic4": (kc.INDUSTRY_CODE, "the label says ISIC code"),
    "class4": (kc.INDUSTRY_CODE, "the label says ISIC Rev.4 class"),
    "occup_isco": (kc.OCCUPATION_CODE, "the label says ISCO code of the "
                                       "primary job"),
    "isco08": (kc.OCCUPATION_CODE, "the label says ISCO-08 unit group"),
    "occ": (kc.OCCUPATION_CODE, "the label says occupation (ISCO)"),
}

_AREA_WORDS = ("urban", "rural", "municipal")


def careful_universe(session, dataset: str) -> list[dict]:
    """The universe a careful reader submits for one dataset.

    It reads what the model reads, ``key_tools.variable_view``, and
    nothing else. A domain code enters when the dataset is a lookup of
    its kind, where the code keys the rows, or when the survey holds a
    lookup of its kind, where the code joins it.
    """
    domains = {kc.ROLE_DOMAIN.get(role, "")
               for role in session.roles.values()} - {""}
    own = kc.ROLE_DOMAIN.get(session.role(dataset), "")
    out = []
    for entry in key_tools.variable_view(session.reader, dataset):
        name = entry["variable"]
        if name not in CAREFUL_READS:
            continue
        role, reason = CAREFUL_READS[name]
        domain = kc.DOMAIN_OF_ROLE.get(role, "")
        if domain and domain != own and domain not in domains:
            continue
        categories = " ".join(entry.get("categories") or []).lower()
        if role == kc.GEOGRAPHY and any(word in categories
                                        for word in _AREA_WORDS):
            role = kc.AREA_TYPE
            reason = ("its categories are " + "; ".join(entry["categories"])
                      + ", which is the area type of the design")
        out.append({"variable": name, "role": role, "reason": reason})
    return out


def universe_rows(pairs) -> list[dict]:
    """A universe written as (variable, role, reason) triples."""
    return [{"variable": name, "role": role, "reason": reason}
            for name, role, reason in pairs]


# ---------------------------------------------------------------------------
# the fakes
# ---------------------------------------------------------------------------


class GreedySearch:
    """Submits each universe, then grows a key one column at a time.

    ``universe`` may give the universe per dataset, as a list of
    ``{"variable", "role", "reason"}`` dicts, when a test wants a
    particular answer. The default is ``careful_universe``. ``order`` may
    name the columns to try, per dataset. The default is the session's
    own usable universe columns in the frame's column order, the
    unflagged ones first. ``explain_flags`` False submits a key with no
    flag reasons, as a careless model might. ``explain`` True calls
    explain_duplicates after every key that repeats, as the prompt asks.
    """

    def __init__(self, session, *, order=None, per_turn=None,
                 submit_when_not_unique=True, universe=None,
                 explain_flags=True, explain=False):
        self.session = session
        self.order = dict(order or {})
        self.per_turn = per_turn
        self.submit_when_not_unique = submit_when_not_unique
        self.universe = dict(universe or {})
        self.explain_flags = explain_flags
        self.explain = explain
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

    def _level(self, dataset: str, key: list[str]) -> str:
        roles = [self.session.universe_role(dataset, c) for c in key]
        return kc.level_of(roles)

    def submit_universe(self, dataset: str) -> None:
        if dataset in self.universe:
            variables = list(self.universe[dataset])
        else:
            variables = careful_universe(self.session, dataset)
        plan = []
        if variables:
            plan.append({"columns": [variables[0]["variable"]],
                         "why": "the first universe variable, the smallest "
                                "set to start from"})
            plan.append({"columns": [row["variable"] for row in variables],
                         "why": "the whole universe, if nothing shorter "
                                "identifies a row"})
        self._call("submit_universe", {"dataset": dataset,
                                       "variables": variables,
                                       "test_plan": plan})

    def _default_order(self, dataset: str) -> list[str]:
        """The usable universe columns, the unflagged ones first."""
        names = self.session.allowed_names(dataset)
        flagged = {row["column"] for row in
                   self.session.flagged(dataset, names)}
        return ([n for n in names if n not in flagged]
                + [n for n in names if n in flagged])

    def _solve(self, dataset: str) -> None:
        columns = self.order.get(dataset) or self._default_order(dataset)
        key: list[str] = []
        unique = False
        reason = "the smallest set the design says could identify a row"
        flags: dict[str, list[str]] = {}
        for column in columns:
            key.append(column)
            answer = _as_json(self._call("measure_key",
                                         {"dataset": dataset,
                                          "columns": list(key),
                                          "reason": reason}))
            if answer is None:
                # A refusal or a cap note. Nothing more can be measured.
                key.pop()
                break
            for row in answer.get("flagged_columns") or []:
                flags[row["column"]] = row["flags"]
            if answer.get("unique"):
                unique = True
                break
            if self.explain:
                self._call("explain_duplicates",
                           {"dataset": dataset, "key": list(key),
                            "reason": f"{' '.join(key)} repeats; see why "
                                      "before the next column"})
            reason = (f"{' '.join(key)} leaves {answer['duplicates']} "
                      "duplicate rows, so the next universe column may "
                      "separate them")
        if not key:
            return
        if not unique and not self.submit_when_not_unique:
            return
        args = {"dataset": dataset, "columns": list(key),
                "level": self._level(dataset, key)}
        if self.explain_flags:
            kept = {column: "the scripted agent keeps it: the measured key "
                            "needs it to identify a row"
                    for column in key if column in flags}
            if kept:
                args["flag_reasons"] = kept
        self._call("submit_key", args)

    def run_turn(self, text: str) -> str:
        self.turns.append(text)
        self.requests += 1
        open_now = list(self.session.open_datasets())
        if self.per_turn is not None:
            open_now = open_now[:self.per_turn]
        for dataset in open_now:
            if not self.session.has_universe(dataset):
                self.submit_universe(dataset)
        for dataset in open_now:
            self._solve(dataset)
        return "done"


class SubmitsUniverseOnly:
    """Submits the careful universe of every dataset and nothing more."""

    def __init__(self, session, universe=None):
        self.session = session
        self.universe = dict(universe or {})
        self.requests = 0
        self.turns: list[str] = []

    def request_count(self) -> int:
        return self.requests

    def run_turn(self, text: str) -> str:
        self.turns.append(text)
        self.requests += 1
        for dataset in self.session.datasets:
            if self.session.has_universe(dataset):
                continue
            variables = (self.universe[dataset] if dataset in self.universe
                         else careful_universe(self.session, dataset))
            self.requests += 1
            self.session.dispatch("submit_universe",
                                  {"dataset": dataset,
                                   "variables": variables})
        return "the universes are in"


class NeverStops:
    """Measures the same key over and over and never submits a key.

    It submits the careful universe of its dataset first, so the
    measurement is allowed. The session's caps are the only thing that
    can end it, which is what the cap tests need.
    """

    def __init__(self, session, dataset: str, columns: list[str]):
        self.session = session
        self.dataset = dataset
        self.columns = list(columns)
        self.requests = 0
        self.answers: list[str] = []

    def request_count(self) -> int:
        return self.requests

    def run_turn(self, text: str) -> str:
        self.requests += 1
        if not self.session.has_universe(self.dataset):
            self.requests += 1
            self.session.dispatch("submit_universe", {
                "dataset": self.dataset,
                "variables": careful_universe(self.session, self.dataset)})
        for _ in range(10):
            self.requests += 1
            self.answers.append(self.session.dispatch(
                "measure_key", {"dataset": self.dataset,
                                "columns": self.columns}))
        return "still looking"


class SaysNothing:
    """Answers every turn without touching a tool."""

    def __init__(self):
        self.requests = 0
        self.turns: list[str] = []

    def request_count(self) -> int:
        return self.requests

    def run_turn(self, text: str) -> str:
        self.turns.append(text)
        self.requests += 1
        return "I have nothing to add."


class Boom:
    """The transport fails on the first turn."""

    def __init__(self, message: str = "the gateway said no"):
        self.message = message
        self.requests = 0

    def request_count(self) -> int:
        return self.requests

    def run_turn(self, text: str) -> str:
        raise RuntimeError(self.message)
