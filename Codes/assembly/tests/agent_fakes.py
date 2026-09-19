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

CHANGED, for the 2026-09-19 duplicate step. ``careful_joins`` reads the
key a join reads: a dataset whose duplicate rules were accepted joins on
its resolved key (``KeySession.effective``). ``ReadsTheDuplicates`` is
the scripted agent of the duplicate step.

CHANGED, for the 2026-09-19 joins. The model now decides each merge:
every U dataset needs a join to the master, submitted with submit_join.
``careful_joins`` is what the scripted agent tries, in order: the code's
suggestion, then pairs by the ROLES the scripted agent itself gave the
columns in its universes (a household serial meets a household serial,
a person line meets a person line, a geography code meets a geography
code), the dataset that brings the most pairs first. The measurement
decides: a refused join is on the path with its measured reason, and
the agent tries the next one. Like the careful reader, this is TEST DATA
that stands where the model stands. The decision code holds no such
list. ``GreedySearch`` submits the keys of every open dataset first and
then the joins, so a job file sees the person roster's key. With
``focused=True`` it works only on the dataset the session has in focus,
as a model that follows the session's order does.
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


def careful_joins(session, dataset: str, limit: int = 8) -> list[dict]:
    """The joins a careful reader tries for one U dataset, in order.

    The code's suggestion first. Then, for each dataset that can bring
    master-side columns (the master, then the other datasets with a
    universe), each column of this dataset's key, or of its universe when
    it has no unique key, pairs with the columns of the same role in that
    dataset's universe. The dataset with the most pairs comes first, and
    the master breaks a tie. Every combination of partners is one try.
    Names and roles only: the scripted agent reads what the model reads.
    """
    tries: list[dict] = []

    def add(source, left, right, reason):
        entry = {"from_dataset": source, "master_columns": list(left),
                 "columns": list(right), "reason": reason}
        same = [(t["from_dataset"], t["master_columns"], t["columns"])
                for t in tries]
        if left and (source, list(left), list(right)) not in same:
            tries.append(entry)

    found = session.suggested_join(dataset)
    if found and not found.get("hint"):
        add(found["from_dataset"], found["master_columns"], found["columns"],
            "the code suggests it: " + found["evidence"])
    # The key the joins read: after the duplicate step, a resolved key.
    effective = getattr(session, "effective", None)
    records = effective() if effective else session.submissions
    record = records.get(dataset) or {}
    own = (list(record.get("key") or []) if record.get("unique") else [])
    own = own or [entry["variable"] for entry in session._entries(dataset)]
    sources = [session.master] + [
        name for name in session.work_order()
        if name not in (dataset, session.master)
        and name not in session.group and session.has_universe(name)
        and session.position(name) != "X"]
    options = []
    for source in sources:
        if not source or not session.has_universe(source):
            continue
        partners = []
        for column in own:
            role = session.universe_role(dataset, column)
            same = [entry["variable"] for entry in session._entries(source)
                    if role and entry["role"] == role]
            if same:
                partners.append((column, same))
        if partners:
            options.append((len(partners), source, partners))
    options.sort(key=lambda option: (-option[0],
                                     sources.index(option[1])))
    for _, source, partners in options:
        # A master column meets one column of the dataset, never two.
        combos = [[]]
        for column, same in partners:
            combos = [combo + [(partner, column)] for combo in combos
                      for partner in same
                      if partner not in {left for left, _ in combo}][:limit]
        for combo in combos:
            left = [partner for partner, _ in combo]
            right = [column for _, column in combo]
            add(source, left, right,
                "the roles match: " + ", ".join(
                    f"{partner} and {column} are both "
                    f"{session.universe_role(dataset, column)} columns"
                    for partner, column in combo))
    return tries[:limit]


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
                 explain_flags=True, explain=False, joins=None,
                 join=True, focused=False, clock=None, seconds_per_turn=0):
        self.session = session
        self.order = dict(order or {})
        self.per_turn = per_turn
        self.submit_when_not_unique = submit_when_not_unique
        self.universe = dict(universe or {})
        self.explain_flags = explain_flags
        self.explain = explain
        # ``joins`` gives the joins to try per dataset, as a list of
        # {"master_columns", "columns", "reason", "from_dataset"} dicts,
        # when a test wants a particular answer. The default is
        # careful_joins. ``join`` False never submits a join.
        self.joins = dict(joins or {})
        self.join = join
        self.focused = focused
        # A slow agent: each turn moves a test clock this many seconds.
        self.clock = clock
        self.seconds_per_turn = seconds_per_turn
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

    def submit_join(self, dataset: str) -> None:
        """Try the joins of one U dataset until one fits the plan."""
        needs_join = getattr(self.session, "needs_join", None)
        if not self.join or needs_join is None or not needs_join(dataset):
            return
        tries = (list(self.joins[dataset]) if dataset in self.joins
                 else careful_joins(self.session, dataset))
        for attempt in tries:
            if self.session.joined(dataset):
                return
            args = {"dataset": dataset,
                    "master_columns": list(attempt["master_columns"]),
                    "columns": list(attempt["columns"]),
                    "reason": attempt.get("reason") or "the columns hold "
                                                       "the same codes"}
            if attempt.get("from_dataset"):
                args["from_dataset"] = attempt["from_dataset"]
            flagged = {}
            for side, columns in (
                    (args.get("from_dataset") or self.session.master,
                     args["master_columns"]),
                    (dataset, args["columns"])):
                try:
                    rows = self.session.flagged(side, columns,
                                                kc.JOIN_KEY)
                except Exception:  # noqa: BLE001 - the tool will say it
                    rows = []
                for row in rows:
                    flagged[row["column"]] = ("the scripted agent joins on it: "
                                              "the columns hold the same "
                                              "codes")
            if flagged and self.explain_flags:
                args["flag_reasons"] = flagged
            self._call("submit_join", args)

    def run_turn(self, text: str) -> str:
        self.turns.append(text)
        self.requests += 1
        if self.clock is not None:
            self.clock.now += self.seconds_per_turn
        focus = getattr(self.session, "focus", "")
        if self.focused:
            # The dataset the session has in focus. A session without a
            # focus gets the first open dataset, one per turn.
            open_now = ([focus] if focus
                        else list(self.session.open_datasets())[:1])
        else:
            open_now = list(self.session.open_datasets())
        if self.per_turn is not None:
            open_now = open_now[:self.per_turn]
        for dataset in open_now:
            if not self.session.has_universe(dataset):
                self.submit_universe(dataset)
        for dataset in open_now:
            if dataset not in self.session.submissions:
                self._solve(dataset)
        for dataset in open_now:
            self.submit_join(dataset)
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


# ---------------------------------------------------------------------------
# the duplicate step
# ---------------------------------------------------------------------------


class ReadsTheDuplicates:
    """The scripted agent of the duplicate step. No model.

    It follows the owner's procedure with the tools' counts alone, on the
    dataset the session has in focus: the groups first; drop_exact when
    rows repeat whole; then the date, visit, round or period columns, and
    add_to_key when one varies inside the groups (a rotation panel); then
    the person traits, and add_sequence when one differs (different
    people); else keep_most_complete, with the tokens, the labels and the
    date it reads by meaning (the same person answered twice).
    ``meanings`` holds what it reads by meaning, per dataset: TEST DATA
    that stands where the model stands. ``script`` may give, per dataset,
    a list of (tool, args) calls to make instead, in order, in its first
    turn there, and nothing more on that dataset after them.
    """

    def __init__(self, session, meanings, *, script=None):
        self.session = session
        self.meanings = dict(meanings or {})
        self.script = {name: list(calls)
                       for name, calls in (script or {}).items()}
        self.scripted: set[str] = set()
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

    def _json(self, name: str, args: dict) -> dict:
        return _as_json(self._call(name, args)) or {}

    def run_turn(self, text: str) -> str:
        self.turns.append(text)
        self.requests += 1
        name = self.session.focus
        if not name or self.session.done(name):
            return "nothing to do"
        if name in self.script:
            for tool, args in self.script.pop(name):
                self._call(tool, dict(args, dataset=name))
            self.scripted.add(name)
            return "scripted"
        if name in self.scripted:
            # A scripted dataset gets its script and nothing more.
            return "nothing more to say"
        self.procedure(name)
        return "done"

    def procedure(self, name: str) -> None:
        said = self.meanings.get(name) or {}
        self._call("describe_dataset", {"dataset": name})
        groups = self._json("duplicate_groups", {
            "dataset": name, "reason": "how many groups, and how many rows "
                                       "repeat whole"})
        rules: list[dict] = []
        first = False
        if groups.get("exact_copies"):
            rules.append({"rule": "drop_exact"})
            first = True
        if not groups.get("groups_with_other_differences"):
            self.submit(name, rules, "exact copies",
                        "every duplicate row repeats another row whole")
            return
        self._call("varying_columns", {
            "dataset": name, "drop_exact_first": first,
            "reason": "which answers differ inside the groups"})
        periods = list(said.get("periods") or [])
        if periods:
            found = self._json("period_columns", {
                "dataset": name, "columns": periods,
                "drop_exact_first": first,
                "reason": "rule out a rotation panel first"})
            varying = [row["column"] for row in found.get("columns") or []
                       if row.get("groups_where_it_varies")]
            if varying:
                self.submit(name, rules + [{"rule": "add_to_key",
                                            "columns": varying,
                                            "role": "visit"}],
                            "a rotation panel",
                            "the round varies inside every group, so the "
                            "same person was interviewed in each round")
                return
        traits = list(said.get("traits") or [])
        if traits:
            found = self._json("person_traits", {
                "dataset": name, "columns": traits,
                "drop_exact_first": first,
                "reason": "the same person or different people"})
            if found.get("groups_where_a_named_column_differs"):
                self.submit(name, rules + [{"rule": "add_sequence"}],
                            "different people share the key",
                            "age and sex differ inside the groups, so two "
                            "people carry one key")
                return
        text_columns = [row for row in said.get("shapes") or []]
        if text_columns:
            self._call("value_shapes", {"dataset": name,
                                        "columns": text_columns})
        rule = {"rule": "keep_most_complete",
                "missing_tokens": list(said.get("tokens") or []),
                "missing_labels": list(said.get("labels") or []),
                "panel_columns": periods}
        if said.get("date"):
            rule["date_column"] = said["date"]
        self._call("completeness", {
            "dataset": name, "drop_exact_first": first,
            "missing_tokens": rule["missing_tokens"],
            "missing_labels": rule["missing_labels"],
            "date_column": said.get("date") or "",
            "reason": "which row of each group is the most complete"})
        self.submit(name, rules + [rule], "the same person answered twice",
                    "the person traits agree and the round does not vary, "
                    "so one person answered twice; the most complete row "
                    "stays, and the later interview breaks a tie")

    def submit(self, name: str, rules: list[dict], nature: str,
               reason: str) -> str:
        return self._call("submit_rules", {"dataset": name, "rules": rules,
                                           "nature": nature,
                                           "reason": reason})
