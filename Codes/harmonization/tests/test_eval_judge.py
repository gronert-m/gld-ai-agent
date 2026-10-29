"""The compare and the judge of the evaluation (eval_judge.py): the check of
the team's do-file, the marks of the compare, the blind judge, the request
limit, review.md and the summary of a batch.

Added (2026-10-29, evaluation). Owner, 2026-10-28: "propose the do file then
compare the do file then evaluate... that should be simple".

Every survey, do-file line, label, question, value and answer here is
invented. A scripted model answers every request, so no test makes a model
call or a network call. (C) marks an assertion that a check catches a fault,
(W) an assertion that correct work gets through.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import socket
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import pandas as pd  # noqa: E402
import pyreadstat  # noqa: E402

import eval_judge as ej  # noqa: E402

_HELD_SOCKET = None


class _NoNetwork:
    def __init__(self, *_args, **_kwargs) -> None:
        raise AssertionError("an evaluation judge test opened a network socket")


def setUpModule() -> None:
    global _HELD_SOCKET
    _HELD_SOCKET = socket.socket
    socket.socket = _NoNetwork


def tearDownModule() -> None:
    socket.socket = _HELD_SOCKET


# ---------------------------------------------------------------------------
# the invented survey
# ---------------------------------------------------------------------------

SURVEY = "XYZ_2030_LFS"
MASTER = SURVEY + "_V01_M"
GLD = SURVEY + "_V01_M_V01_A_GLD"
# The tokens that must never reach the model.
TEAM_TOKEN = "Zorbanek7Team"
PATH_TOKEN = "Quintavius9Path"
ID_TOKEN = "QZ77101"
VALUE_TOKEN = "Wexmarlo5Value"
# The facts that both sides share. They must reach the model.
DEFINITION_TOKEN = "Invented definition of"
LABEL_TEXT = "Status in the main job"
CODE_LABEL = "Own account worker"
QUESTION_TEXT = "What was your status in your main job last week?"

TEAM_DO = f"""* The team do-file of an invented survey. {TEAM_TOKEN} in a header.
*<_countrycode_>
gen str3 countrycode = "XYZ"
*</_countrycode_>

*<_empstat_>
* {TEAM_TOKEN}: a note of the team
	gen byte empstat = .
	replace empstat = 1 if q_status == 1   // {TEAM_TOKEN} inline
	replace empstat = 4 if q_status == 3
	merge 1:1 pid using "C:/Teams/{PATH_TOKEN}/extra.dta", nogen
	replace empstat = 2 if hhid == "{ID_TOKEN}"
*</_empstat_>

*<_urban_>
	gen byte urban = q_area
*</_urban_>

*<_industrycat10_>
	gen byte industrycat10 = q_ind
*</_industrycat10_>

*<_ocusec_>
	gen byte ocusec = q_sector
*</_ocusec_>

*<_team_helper_>
	gen byte team_helper = 1
*</_team_helper_>
"""

PROPOSED_DO = """*<_countrycode_>
gen str3 countrycode = "XYZ"
*</_countrycode_>
*<_empstat_>
	gen byte empstat = .
	replace empstat = 1 if q_status == 1
	replace empstat = 3 if q_status == 2
*</_empstat_>
*<_urban_>
	* the proposal writes its own comment
	gen   byte urban =   q_area
*</_urban_>
*<_industrycat10_>
	* Not harmonized: no approved code yet
	capture drop industrycat10
	gen double industrycat10 = .
	label values industrycat10 lblindustrycat10
*</_industrycat10_>
*<_ocusec_>
	* Not harmonized: skipped
	capture drop ocusec
	gen double ocusec = .
*</_ocusec_>
*<_wage_no_compen_>
	gen double wage_no_compen = q_wage
*</_wage_no_compen_>
"""

DRAFT_DO = """*<_industrycat10_>
	gen byte industrycat10 = q_ind2
*</_industrycat10_>
"""

INDEX = {
    "countrycode": {"agent": None, "decision": "approved", "kind": "code", "draft": None},
    "empstat": {"agent": "LAB", "decision": "approved", "kind": "agent", "draft": None},
    "urban": {"agent": "GEO", "decision": "approved", "kind": "agent", "draft": None},
    "industrycat10": {"agent": "IND", "decision": "skipped", "kind": "agent",
                      "draft": "industrycat10.do"},
    "ocusec": {"agent": "LAB", "decision": "skipped", "kind": "agent", "draft": None},
    "wage_no_compen": {"agent": "LAB", "decision": "approved", "kind": "agent",
                       "draft": None},
}

FIND = {
    "schema_version": "1.0", "section": "LAB",
    "find": {
        "questions": [{"id": "Q23", "printed_id": "Q23", "document_id": "labor-form",
                       "page": 4, "text_en": QUESTION_TEXT, "text_original": None,
                       "options": [{"code": 1, "text_en": "Employee"},
                                   {"code": 3, "text_en": CODE_LABEL}],
                       "universe": "People aged 15 and older who worked"}],
        "shortlist": {"empstat": {"columns": ["q_status"], "question_ids": ["Q23"]}},
    },
}


def _dataset(path: Path) -> None:
    """The assembled dataset of the copy: labels on some columns, and the
    value token in one row of a text column."""
    frame = pd.DataFrame({
        "pid": [1.0, 2.0, 3.0], "hhid": ["1", "2", "3"],
        "q_status": [1.0, 2.0, 3.0], "q_area": [1.0, 2.0, 1.0],
        "q_ind": [1.0, 2.0, 3.0], "q_ind2": [1.0, 1.0, 2.0],
        "q_wage": [100.0, 200.0, 300.0], "q_name": ["Ann", VALUE_TOKEN, "Bo"]})
    path.parent.mkdir(parents=True, exist_ok=True)
    pyreadstat.write_dta(
        frame, str(path),
        column_labels=["Person", "Household", LABEL_TEXT, "Area", "Industry",
                       "Industry, second list", "Wage", "Name"],
        variable_value_labels={"q_status": {1: "Employee", 2: "Employer", 3: CODE_LABEL}})


def build(root: Path, *, team: bool = True, team_do: str = TEAM_DO,
          proposed_do: str = PROPOSED_DO, index: dict | None = None,
          draft: bool = True) -> SimpleNamespace:
    """The real survey, its copy and its results folder, below ``root``."""
    survey = root / "real" / SURVEY
    (survey / MASTER / "Data" / "Stata").mkdir(parents=True)
    (survey / MASTER / "Data" / "Stata" / "raw.txt").write_text("raw", encoding="utf-8")
    gld = survey / GLD
    (gld / "Doc" / "Technical").mkdir(parents=True)
    (gld / "Doc" / "Technical" / "team notes.txt").write_text(TEAM_TOKEN, encoding="utf-8")
    (gld / "Programs").mkdir()
    if team:
        (gld / "Programs" / f"{GLD}_{PATH_TOKEN}_ALL.do").write_text(team_do, encoding="utf-8")
    batch = root / "list folder" / "surveys-eval"
    copy = batch / "copies" / SURVEY
    work = copy / GLD / "Work"
    _dataset(work / "harmonization-prep" / "assembly" / "assembled.dta")
    find = work / "harmonization" / "sections" / "LAB" / "find" / ("a" * 64 + ".json")
    find.parent.mkdir(parents=True)
    find.write_text(json.dumps(FIND), encoding="utf-8")
    (copy / MASTER / "Data" / "Stata").mkdir(parents=True)
    results = batch / "results" / SURVEY
    (results / "drafts").mkdir(parents=True)
    (results / "proposed.do").write_text(proposed_do, encoding="utf-8")
    (results / "run-index.json").write_text(json.dumps(index or INDEX), encoding="utf-8")
    if draft:
        (results / "drafts" / "industrycat10.do").write_text(DRAFT_DO, encoding="utf-8")
    return SimpleNamespace(root=root, survey=survey, gld=gld, copy=copy, batch=batch,
                           results=results)


def hashes(folder: Path) -> dict[str, str]:
    return {path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(folder.rglob("*")) if path.is_file()}


def definition(variable: str) -> dict:
    return {"canonical_label": f"{DEFINITION_TOKEN} {variable}",
            "value_labels": [{"value": 1, "label": "Paid employee"}]}


# ---------------------------------------------------------------------------
# the scripted model
# ---------------------------------------------------------------------------


def verdict_call(verdict: str = "a_right", lesson: str = "Map each answer by its label.",
                 cause: str = "categories", reason: str = "The question decides it."):
    return (ej.TOOL, {"verdict": verdict, "reason": reason, "cause": cause,
                      "lesson": lesson})


BAD_CALL = (ej.TOOL, {"verdict": "maybe", "reason": "x", "cause": "other", "lesson": ""})


class Model:
    """The scripted judge. ``answers(opening)`` gives the requests of one
    session. A request is a list of calls, or a text with no call. ``sent``
    holds every text that goes to the model: the system text, the tools, the
    turns and the tool replies."""

    def __init__(self, answers=None):
        self.answers = answers or (lambda _opening: [[verdict_call()]])
        self.sent: list[str] = []
        self.sessions: list[dict] = []

    def factory(self, _provider, system, tools, dispatch, *, observer=None):
        self.sent += [system, json.dumps(tools)]
        return Runner(self, dispatch, observer)

    def openings(self) -> dict[str, dict]:
        return {item["openings"][0]["variable"]: item["openings"][0]
                for item in self.sessions}


class Runner:
    """Like the gateway runner: a turn goes on after a request with calls,
    and a request with no call ends the turn. It stops at the request limit
    and at should_stop."""

    def __init__(self, model, dispatch, observer):
        self.model, self.dispatch, self.observer = model, dispatch, observer
        self.requests = 0
        self.max = None
        self.should_stop = None
        self.queue = None
        self.record = {"openings": [], "replies": [], "requests": 0}
        model.sessions.append(self.record)

    def configure_limits(self, *, max_requests, should_stop):
        self.max, self.should_stop = max_requests, should_stop

    def run_turn(self, text, *, retry_text=None):
        self.model.sent.append(text)
        message = json.loads(text)
        self.record["openings"].append(message)
        if self.queue is None:
            self.queue = list(self.model.answers(message))
        while self.queue:
            if self.should_stop is not None and self.should_stop():
                break
            if self.max is not None and self.requests >= self.max:
                break
            request = self.queue.pop(0)
            self.requests += 1
            self.record["requests"] = self.requests
            calls = [] if isinstance(request, str) else list(request)
            for name, arguments in calls:
                reply = str(self.dispatch(name, arguments))
                self.model.sent.append(reply)
                self.record["replies"].append(json.loads(reply))
            self.observer({"request_no": self.requests, "status": "completed",
                           "input_tokens": 10, "output_tokens": 5,
                           "tool_calls": [name for name, _ in calls],
                           "outcomes": ["dispatched"] * len(calls),
                           "empty_reply": not calls, "elapsed_seconds": 0.1})
            if not calls:
                break
        return "done"

    def usage(self):
        return {"requests": self.requests}


def stage(tree, model, requests_left=50):
    """The judge stage with the scripted model and the invented definition."""
    out = io.StringIO()
    with mock.patch.object(ej, "gld_definition", definition), \
            contextlib.redirect_stdout(out):
        code = ej.judge_stage(tree.copy, tree.survey, tree.results, requests_left,
                              runner_factory=model.factory)
    return code, out.getvalue()


def entries(tree, name="compare.json") -> dict[str, dict]:
    record = json.loads((tree.results / name).read_text(encoding="utf-8"))
    return {item["variable"]: item for item in record["entries"]}


class Case(unittest.TestCase):
    def setUp(self):
        self._held = tempfile.TemporaryDirectory()
        self.root = Path(self._held.name) / "with space"
        self.root.mkdir()

    def tearDown(self):
        self._held.cleanup()


# ---------------------------------------------------------------------------
# the check
# ---------------------------------------------------------------------------


class TheCheckTests(Case):
    def test_a_survey_with_a_team_do_file_gives_key_found_and_exit_0(self):
        tree = build(self.root)
        before = hashes(tree.survey)
        with contextlib.redirect_stdout(io.StringIO()):
            code = ej.main(["--check", str(tree.survey), "--results", str(tree.results)])
        record = json.loads((tree.results / "check.json").read_text(encoding="utf-8"))
        self.assertEqual(0, code)  # (W)
        self.assertEqual("key found", record["status"])
        self.assertEqual(f"{GLD}_{PATH_TOKEN}_ALL.do", Path(record["team_do"]).name)
        self.assertEqual(["Technical/team notes.txt"], record["doc_files"])
        self.assertEqual(before, hashes(tree.survey))

    def test_a_survey_with_no_team_do_file_gives_no_key_and_exit_4(self):
        tree = build(self.root, team=False)
        before = hashes(tree.survey)
        with contextlib.redirect_stdout(io.StringIO()):
            code = ej.main(["--check", str(tree.survey), "--results", str(tree.results)])
        record = json.loads((tree.results / "check.json").read_text(encoding="utf-8"))
        self.assertEqual(4, code)  # (C)
        self.assertEqual({"status": "no key", "team_do": None,
                          "doc_files": ["Technical/team notes.txt"]}, record)
        self.assertEqual(before, hashes(tree.survey))

    def test_the_command_of_the_batch_runs_the_compare_and_the_judge(self):
        tree = build(self.root)
        model = Model()
        argv = [str(tree.copy), "--survey", str(tree.survey), "--results", str(tree.results),
                "--requests-left", "20"]
        with mock.patch.object(ej, "RUNNER_FACTORY", model.factory), \
                mock.patch.object(ej, "gld_definition", definition), \
                contextlib.redirect_stdout(io.StringIO()):
            code = ej.main(argv)
            wrong = ej.main([str(tree.copy), "--results", str(tree.results)])
            unknown = ej.main(["--no-such-option"])
        self.assertEqual(0, code)  # (W)
        self.assertEqual((1, 1), (wrong, unknown))  # (C)
        record = json.loads((tree.results / "judge.json").read_text(encoding="utf-8"))
        self.assertEqual(("done", 3), (record["status"], record["requests_used"]))
        for name in ("compare.json", "judge.json", "review.md", "judge-requests.jsonl"):
            self.assertTrue((tree.results / name).is_file(), name)

    def test_the_judge_stage_with_no_team_do_file_gives_exit_4_and_no_request(self):
        tree = build(self.root, team=False)
        model = Model()
        code, _ = stage(tree, model)
        self.assertEqual(4, code)  # (C)
        self.assertEqual("no key", json.loads(
            (tree.results / "compare.json").read_text(encoding="utf-8"))["status"])
        self.assertEqual([], model.sessions)

    def test_the_judge_stage_with_no_run_gives_exit_4_and_no_request(self):
        tree = build(self.root)
        (tree.results / "run-index.json").unlink()
        model = Model()
        code, _ = stage(tree, model)
        self.assertEqual(4, code)  # (C)
        self.assertEqual("no run", json.loads(
            (tree.results / "compare.json").read_text(encoding="utf-8"))["status"])
        self.assertEqual([], model.sessions)


# ---------------------------------------------------------------------------
# the compare
# ---------------------------------------------------------------------------


class TheCompareTests(Case):
    def test_each_variable_gets_one_mark(self):
        tree = build(self.root)
        model = Model()
        code, screen = stage(tree, model)
        self.assertEqual(0, code)
        found = entries(tree)
        self.assertEqual({
            "countrycode": ("code", "same", "approved"),
            "empstat": ("agent", "different", "approved"),
            "urban": ("agent", "same", "approved"),
            "industrycat10": ("agent", "different", "draft"),
            "ocusec": ("agent", "no proposal", "none"),
            "wage_no_compen": ("agent", "proposal only", "approved"),
        }, {name: (item["kind"], item["mark"], item["proposal_source"])
            for name, item in found.items()})
        # A team block of a name that the template does not hold is left out.
        self.assertNotIn("team_helper", found)
        self.assertEqual([6, 13], found["empstat"]["team_lines"])
        self.assertIsNone(found["wage_no_compen"]["team_lines"])
        self.assertIn("6 variables compared", screen)

    def test_only_comments_and_white_space_differ_gives_same_with_no_request(self):
        tree = build(self.root)
        model = Model()
        stage(tree, model)
        verdicts = entries(tree, "judge.json")
        self.assertEqual("same", verdicts["urban"]["verdict"])  # (W)
        self.assertEqual(0, verdicts["urban"]["requests"])
        self.assertEqual({"empstat", "industrycat10", "wage_no_compen"},
                         set(model.openings()))
        # A code variable gets its mark and no verdict.
        self.assertNotIn("countrycode", verdicts)

    def test_a_change_of_code_is_different(self):
        team = blocks = ej.blocks_of(TEAM_DO)
        proposed = ej.blocks_of(PROPOSED_DO)
        self.assertEqual(team["urban"].code, proposed["urban"].code)  # (W)
        changed = PROPOSED_DO.replace("gen   byte urban =   q_area", "gen byte urban = q_area2")
        self.assertNotEqual(blocks["urban"].code, ej.blocks_of(changed)["urban"].code)  # (C)

    def test_a_placeholder_counts_as_no_block_and_a_coded_block_does_not(self):
        proposed = ej.blocks_of(PROPOSED_DO)
        self.assertTrue(ej.is_placeholder(proposed["ocusec"], "ocusec"))  # (C)
        self.assertTrue(ej.is_placeholder(proposed["industrycat10"], "industrycat10"))
        unresolved = ej.blocks_of("*<_ocusec_>\n\t* Unresolved: no source\n"
                                  "\tgen ocusec = .\n*</_ocusec_>\n")["ocusec"]
        self.assertTrue(ej.is_placeholder(unresolved, "ocusec"))
        coded = ej.blocks_of("*<_ocusec_>\n\t* Not harmonized: skipped\n"
                             "\tgen double ocusec = .\n\treplace ocusec = 1 if q_sector == 1\n"
                             "*</_ocusec_>\n")["ocusec"]
        self.assertFalse(ej.is_placeholder(coded, "ocusec"))  # (W)
        missing = ej.blocks_of("*<_ocusec_>\n\tgen double ocusec = .\n*</_ocusec_>\n")["ocusec"]
        self.assertFalse(ej.is_placeholder(missing, "ocusec"))

    def test_a_draft_is_used_and_marked_draft_and_no_draft_gives_no_proposal(self):
        tree = build(self.root, draft=False)
        stage(tree, Model())
        found = entries(tree)
        self.assertEqual(("no proposal", "none"),
                         (found["industrycat10"]["mark"],
                          found["industrycat10"]["proposal_source"]))  # (C)
        tree = build(Path(tempfile.mkdtemp(dir=self.root)))
        model = Model()
        stage(tree, model)
        self.assertEqual("draft", entries(tree)["industrycat10"]["proposal_source"])  # (W)
        self.assertIn("q_ind2", model.openings()["industrycat10"]["coding_a"]
                      + model.openings()["industrycat10"]["coding_b"])

    def test_the_index_as_a_list_reads_the_same(self):
        listed = [{"variable": name, **entry} for name, entry in INDEX.items()]
        path = self.root / "run-index.json"
        path.write_text(json.dumps({"variables": listed}), encoding="utf-8")
        self.assertEqual(set(INDEX), set(ej.read_index(path)))
        path.write_text(json.dumps(INDEX), encoding="utf-8")
        self.assertEqual(set(INDEX), set(ej.read_index(path)))
        self.assertIsNone(ej.read_index(self.root / "none.json"))


# ---------------------------------------------------------------------------
# the judge
# ---------------------------------------------------------------------------


class TheBlindTests(Case):
    def test_no_team_token_reaches_the_model_and_the_shared_facts_do(self):
        tree = build(self.root)
        before = hashes(tree.survey)
        copy_before = hashes(tree.copy)
        model = Model()
        code, _ = stage(tree, model)
        self.assertEqual(0, code)
        sent = "\n".join(model.sent)
        for token in (TEAM_TOKEN, PATH_TOKEN, ID_TOKEN, VALUE_TOKEN, "team", "Team",
                      "proposal", "agent"):
            with self.subTest(token=token):
                self.assertNotIn(token, "\n".join(
                    json.dumps(opening) for opening in model.openings().values()))
        for token in (TEAM_TOKEN, PATH_TOKEN, ID_TOKEN, VALUE_TOKEN):
            with self.subTest(token=token):
                self.assertNotIn(token, sent)  # (C)
        empstat = model.openings()["empstat"]
        both = empstat["coding_a"] + "\n" + empstat["coding_b"]
        self.assertIn(ej.FIX_LINE, both)
        self.assertIn('"<path>"', both)
        # The shared facts reach the model. (W)
        self.assertEqual(f"{DEFINITION_TOKEN} empstat",
                         empstat["gld_definition"]["canonical_label"])
        raw = {item["name"]: item for item in empstat["raw_variables"]}
        self.assertEqual(LABEL_TEXT, raw["q_status"]["label"])
        self.assertIn({"code": "3", "label": CODE_LABEL}, raw["q_status"]["value_labels"])
        self.assertEqual(QUESTION_TEXT, raw["q_status"]["questions"][0]["text"])
        self.assertEqual("Person", raw["pid"]["label"])
        # No data value and no count in the facts.
        self.assertEqual({"name", "label", "value_labels"}, set(raw["pid"]))
        # The model reads two harmonizers, and no word of a side.
        self.assertIn("Two harmonizers", sent)
        # Nothing changed in the real survey or in the copy.
        self.assertEqual(before, hashes(tree.survey))
        self.assertEqual(copy_before, hashes(tree.copy))

    def test_no_data_value_and_no_team_token_in_the_saved_records(self):
        tree = build(self.root)
        stage(tree, Model())
        for name in ("compare.json", "judge.json", "judge-requests.jsonl"):
            text = (tree.results / name).read_text(encoding="utf-8")
            for token in (VALUE_TOKEN, TEAM_TOKEN, PATH_TOKEN, ID_TOKEN):
                with self.subTest(file=name, token=token):
                    self.assertNotIn(token, text)
        # review.md shows the blocks as they are, and no data value.
        review = (tree.results / "review.md").read_text(encoding="utf-8")
        self.assertNotIn(VALUE_TOKEN, review)
        self.assertIn(TEAM_TOKEN, review)

    def test_a_right_maps_to_each_side_by_the_order(self):
        names = [f"var{number}" for number in range(40)]
        first = next(name for name in names if ej.proposal_is_a(SURVEY, name))
        second = next(name for name in names if not ej.proposal_is_a(SURVEY, name))
        team = "".join(f"*<_{name}_>\n\tgen {name} = team_column\n*</_{name}_>\n"
                       for name in (first, second))
        proposed = "".join(f"*<_{name}_>\n\tgen {name} = proposal_column\n*</_{name}_>\n"
                           for name in (first, second))
        index = {name: {"kind": "agent", "decision": "approved"} for name in (first, second)}
        tree = build(self.root, team_do=team, proposed_do=proposed, index=index)
        model = Model()
        stage(tree, model)
        verdicts = entries(tree, "judge.json")
        self.assertEqual("proposal right", verdicts[first]["verdict"])
        self.assertEqual("team right", verdicts[second]["verdict"])
        self.assertEqual("team", verdicts[first]["lesson_for"])
        self.assertEqual("agents", verdicts[second]["lesson_for"])
        # The judge saw the proposal as coding A in the first order only.
        self.assertIn("proposal_column", model.openings()[first]["coding_a"])
        self.assertIn("team_column", model.openings()[second]["coding_a"])
        for verdict, first_side, expected in (
                ("a_right", True, "proposal right"), ("a_right", False, "team right"),
                ("b_right", True, "team right"), ("b_right", False, "proposal right"),
                ("both_wrong", True, "both wrong"), ("cannot_tell", False, "cannot tell")):
            self.assertEqual(expected, ej.mapped(verdict, first_side))

    def test_a_side_with_no_block_shows_as_missing(self):
        tree = build(self.root)
        model = Model()
        stage(tree, model)
        wage = model.openings()["wage_no_compen"]
        self.assertIn(ej.NO_CODE, (wage["coding_a"], wage["coding_b"]))


class TheRepairTests(Case):
    def run_one(self, requests):
        tree = build(self.root, index={
            "empstat": {"kind": "agent", "decision": "approved"}})
        model = Model(lambda _opening: list(requests))
        code, _ = stage(tree, model)
        return code, entries(tree, "judge.json")["empstat"], model

    def test_a_good_answer_gets_no_repair(self):
        code, verdict, model = self.run_one([[verdict_call()]])
        self.assertEqual(0, code)
        self.assertEqual(1, verdict["requests"])  # (W)
        self.assertEqual(1, len(model.sessions[0]["openings"]))

    def test_a_bad_answer_gets_one_repair(self):
        code, verdict, _ = self.run_one([[BAD_CALL], [verdict_call("both_wrong")]])
        self.assertEqual(2, verdict["requests"])  # (C)
        self.assertEqual("both wrong", verdict["verdict"])

    def test_a_text_answer_gets_one_repair_turn(self):
        code, verdict, model = self.run_one(["I think coding A.", [verdict_call("b_right")]])
        self.assertEqual(2, verdict["requests"])
        self.assertEqual(ej.REPAIR_TASK, model.sessions[0]["openings"][1]["message_type"])
        self.assertIn(verdict["verdict"], ("proposal right", "team right"))

    def test_two_bad_answers_give_cannot_tell(self):
        code, verdict, _ = self.run_one([[BAD_CALL], [BAD_CALL], [verdict_call()]])
        self.assertEqual(0, code)
        self.assertEqual(("cannot tell", ej.NO_ANSWER, 2),
                         (verdict["verdict"], verdict["reason"], verdict["requests"]))  # (C)

    def test_the_answer_check(self):
        good = ej.check_answer(verdict_call("both_acceptable", lesson="drop me")[1])
        self.assertEqual("", good["lesson"])  # (W)
        for arguments in ({"verdict": "a_right", "reason": "r", "cause": "nope", "lesson": "l"},
                          {"verdict": "a_right", "reason": " ", "cause": "other", "lesson": "l"},
                          {"verdict": "team", "reason": "r", "cause": "other", "lesson": "l"},
                          {"verdict": "a_right", "reason": "r", "cause": "other", "lesson": ""},
                          {"verdict": "a_right", "reason": "r" * 601, "cause": "other",
                           "lesson": "l"},
                          "not json"):
            with self.subTest(arguments=str(arguments)[:40]):
                with self.assertRaises(ej.JudgeError):  # (C)
                    ej.check_answer(arguments)


class TheLimitTests(Case):
    def test_the_limit_stops_before_a_request_and_a_new_start_judges_the_rest(self):
        tree = build(self.root)
        model = Model()
        code, screen = stage(tree, model, requests_left=2)
        self.assertEqual(3, code)  # (C)
        record = json.loads((tree.results / "judge.json").read_text(encoding="utf-8"))
        self.assertEqual(("limit", 1, 1), (record["status"], record["requests_used"],
                                           len(model.sessions)))
        judged = [name for name in model.openings()]
        self.assertEqual(["empstat"], judged)
        self.assertIn("request limit", screen)
        # review.md is there with the variables that wait.
        self.assertIn(ej.NOT_JUDGED, (tree.results / "review.md").read_text(encoding="utf-8"))
        again = Model()
        code, _ = stage(tree, again, requests_left=50)
        self.assertEqual(0, code)  # (W)
        self.assertEqual({"industrycat10", "wage_no_compen"}, set(again.openings()))
        record = json.loads((tree.results / "judge.json").read_text(encoding="utf-8"))
        self.assertEqual(("done", 2, 3), (record["status"], record["requests_used"],
                                          record["requests_total"]))
        self.assertEqual({"empstat", "urban", "industrycat10", "ocusec", "wage_no_compen"},
                         {item["variable"] for item in record["entries"]})

    def test_no_room_for_one_variable_makes_no_request(self):
        tree = build(self.root)
        model = Model()
        code, _ = stage(tree, model, requests_left=1)
        self.assertEqual(3, code)  # (C)
        self.assertEqual([], model.sessions)
        self.assertEqual("compared", json.loads(
            (tree.results / "compare.json").read_text(encoding="utf-8"))["status"])

    def test_a_changed_block_is_judged_again(self):
        tree = build(self.root)
        stage(tree, Model())
        text = PROPOSED_DO.replace("replace empstat = 3 if q_status == 2",
                                   "replace empstat = 5 if q_status == 2")
        (tree.results / "proposed.do").write_text(text, encoding="utf-8")
        again = Model()
        stage(tree, again)
        self.assertEqual({"empstat"}, set(again.openings()))

    def test_a_model_error_stops_the_stage_with_exit_1(self):
        tree = build(self.root)

        def broken(_opening):
            raise ConnectionError("invented")

        code, _ = stage(tree, Model(broken))
        record = json.loads((tree.results / "judge.json").read_text(encoding="utf-8"))
        self.assertEqual(1, code)
        self.assertEqual("failed", record["status"])
        self.assertIn("connection error", record["stop"])


# ---------------------------------------------------------------------------
# review.md, the summary and the definition
# ---------------------------------------------------------------------------


class TheReviewTests(Case):
    def test_team_right_and_both_wrong_come_first_with_both_blocks(self):
        tree = build(self.root)
        verdicts = {}

        def answers(opening):
            verdict = {"empstat": "both_wrong", "wage_no_compen": "both_acceptable"}.get(
                opening["variable"], "a_right")
            return [[verdict_call(verdict)]]

        model = Model(answers)
        stage(tree, model)
        verdicts = entries(tree, "judge.json")
        review = (tree.results / "review.md").read_text(encoding="utf-8")
        heads = [line[3:] for line in review.splitlines() if line.startswith("## ")]
        early = [name for name in heads
                 if verdicts.get(name, {}).get("verdict") in ("team right", "both wrong")]
        self.assertEqual(early, heads[:len(early)])
        self.assertEqual("empstat", heads[0])
        section = review.split("## empstat", 1)[1].split("\n## ", 1)[0]
        self.assertIn("Mark: different", section)
        self.assertIn(ej.VERDICT_WORDS["both wrong"], section)
        self.assertIn("Lesson for the agents: Map each answer by its label.", section)
        self.assertIn("The team (lines 6 to 13 of the team's do-file):", section)
        self.assertIn("replace empstat = 3 if q_status == 2", section)
        self.assertIn("replace empstat = 4 if q_status == 3", section)


class TheSummaryTests(Case):
    def write(self, batch: Path, survey: str, verdicts: list[tuple], status="done",
              requests=4, agents=None) -> None:
        folder = batch / "results" / survey
        folder.mkdir(parents=True)
        items = [{"variable": name, "verdict": verdict, "lesson": lesson,
                  "lesson_for": where} for name, verdict, lesson, where in verdicts]
        (folder / "judge.json").write_text(json.dumps(
            {"status": status, "requests_used": requests, "requests_total": requests,
             "entries": items}), encoding="utf-8")
        compared = [{"variable": name, "kind": "agent"}
                    for name in (agents or [item[0] for item in verdicts])]
        (folder / "compare.json").write_text(json.dumps(
            {"status": "compared", "entries": compared}), encoding="utf-8")

    def test_the_summary_and_the_lessons(self):
        batch = self.root / "surveys-eval"
        self.write(batch, "AAA_2020_LFS", [
            ("empstat", "team right", "Map each answer by its label.", "agents"),
            ("urban", "same", "", None),
            ("lstatus", "proposal right", "Keep the people who wait for a job.", "team"),
        ], requests=6)
        self.write(batch, "BBB_2021_LFS", [
            ("empstat", "both wrong", "map each answer  by its label.", "agents"),
            ("ocusec", "no proposal", "", None),
        ], status="limit", requests=2, agents=["empstat", "ocusec", "occup"])
        (batch / "results" / "CCC_2022_LFS").mkdir(parents=True)
        (batch / "results" / "CCC_2022_LFS" / "compare.json").write_text(
            json.dumps({"status": "no key", "entries": []}), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            code = ej.main(["--summary", str(batch)])
        self.assertEqual(0, code)
        summary = (batch / "summary.md").read_text(encoding="utf-8")
        self.assertIn("| AAA_2020_LFS | 3 | 1 | 1 | 0 | 1 | 0 | 0 | 0 | 6 | done |", summary)
        self.assertIn("| BBB_2021_LFS | 3 | 0 | 0 | 0 | 0 | 1 | 0 | 1 | 2 | limit |", summary)
        self.assertIn("| CCC_2022_LFS | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | no key |", summary)
        self.assertIn("| Total | 6 | 1 | 1 | 0 | 1 | 1 | 0 | 1 | 8 | |", summary)
        lessons = (batch / "lessons.md").read_text(encoding="utf-8")
        self.assertIn("- Map each answer by its label. (AAA_2020_LFS, BBB_2021_LFS)", lessons)
        self.assertIn("Keep the people who wait for a job. (AAA_2020_LFS)", lessons)
        agents_at = lessons.index("Lessons for the agents")
        self.assertLess(lessons.index("## empstat"), agents_at)
        self.assertLess(lessons.index("## empstat"), lessons.index("## lstatus"))
        self.assertIn("Notes for the team", lessons.split("## lstatus", 1)[1])
        self.assertNotIn("urban", lessons)


class TheDefinitionTests(Case):
    def test_the_definition_leaves_out_the_parts_about_the_proposal(self):
        folder = self.root / ej.CONTRACT_FOLDER
        folder.mkdir()
        knowledge = {"canonical_label": "An invented label", "guidance": {"Definition": "d"},
                     "allowed_strategies": {"recode": "r"}, "policy_precedence": ["p"],
                     "historical_observations": {"x": 1}}
        (folder / "contract_empstat.json").write_text(
            json.dumps({ej.KNOWLEDGE_KEY: knowledge}), encoding="utf-8")
        import schema_catalog  # noqa: PLC0415

        with mock.patch.object(schema_catalog, "ROOT", self.root):
            found = ej.gld_definition("empstat")
            self.assertEqual({"canonical_label", "guidance"}, set(found))  # (C)
            self.assertEqual({}, ej.gld_definition("../empstat"))
            self.assertEqual({}, ej.gld_definition("occup"))


if __name__ == "__main__":
    unittest.main()
