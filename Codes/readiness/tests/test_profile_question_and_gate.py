"""The profile question, the label gate, the proposed labels and position X.

The owner's rules, 2026-09-19:

  * Prep asks ONE question before the profile: "Run the variable and
    categories profile and the labels?". One yes covers the profile, the
    label check and the label proposals. --profile answers yes and
    --no-profile answers no. A run with no person at the keyboard takes
    no. The labels never run without the profile.
  * When the profile did not run, the label question lists the variables
    with no real label before the classification: empty, only spaces, or
    only the variable name again. It shows at most 15 names, then "and N
    more", and asks "Do you want to add labels? (y/n)". A yes runs the
    profile and the labels. A no, or no person at the keyboard, goes on,
    and the classification runs on what the files have.
    CHANGED (2026-10-02, the ready-items build): this was the label gate.
    A dataset with more than 50 percent of its variables unlabelled stopped
    the run before the classification, and prep asked to run the profile.
    The owner: "don't make labels mandatory in the data label proposal
    stage, it should list down, these are the variables without a label,
    truncated only until 15... do you want to add labels? It should ask
    that".
  * When the profile and the labels ran, the classification's one model
    call and the key agent's view show each proposed label, marked
    "proposed from the questionnaire, not in the file", and the category
    texts. A label that repeats the name and a category text that repeats
    its code show as no label. No data value reaches either.
  * The classification's model says whether each dataset is relevant to
    GLD. A dataset it finds not relevant is X: it gets no key search, it
    is not merged, and it shows with the model's reason. restore puts it
    back as U behind a typed yes.
  * The workbook is written under Work/harmonization-prep, and the
    accepted labels reach the workbook and variable_labels.do.
  * The label proposals send the model up to 40 distinct observed values
    of each variable that needs a label. The owner keeps this path
    (2026-09-19), so every text that asks for the consent names the
    values.

Both directions are tested. No test makes a model call or a network call:
the classification adapter, the label proposals and the key agent are
fakes, and Stata is not run.
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE, CODES / "readiness", CODES / "assembly",
                CODES / "assembly" / "tests", CODES / "varprofile",
                CODES / "remote"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import pyreadstat  # noqa: E402
import pandas as pd  # noqa: E402

import agent_fakes  # noqa: E402
import assembly  # noqa: E402
import category_labels  # noqa: E402
import completeness  # noqa: E402
import dataset_classification as dc  # noqa: E402
import key_agent  # noqa: E402
import key_tools  # noqa: E402
import label_gate  # noqa: E402
import label_sources  # noqa: E402
import prep_tools  # noqa: E402
import propose_from_documents  # noqa: E402
import request_run  # noqa: E402
import run_harmonization_prep as prep  # noqa: E402
import stata_exec  # noqa: E402

SURVEY = "GEO_2024_LFS"
MASTER = "GEO_2024_LFS_V01_M"
SENTINEL_TEXT = "SENTINEL_NOTE_TEXT_7731"
SENTINEL_NUMBER = 987654321
WAGE_LABEL = "Monthly wage in local currency"
MARK = category_labels.PROPOSED_MARK
X_REASON = ("It lists the region codes with their names, and no GLD "
            "variable and no merge needs it")


# ---------------------------------------------------------------------------
# the survey
# ---------------------------------------------------------------------------


def persons_frame() -> pd.DataFrame:
    rows = []
    for index in range(20):
        rows.append({
            "hhid": index // 2 + 1, "pid": index % 2 + 1,
            "sex": 1 + index % 2, "q1_03": 20 + index,
            "wage": float(SENTINEL_NUMBER if index == 5 else 1000 + index),
            "note": SENTINEL_TEXT if index == 3 else f"n{index}",
            "agegrp": 1 + index % 2, "region": 1 + index % 3})
    return pd.DataFrame(rows)


PERSON_LABELS = {
    "hhid": "Household identifier",
    "pid": "Person number within the household",
    "sex": "Sex of the person",
    # Only the variable name again: no real label.
    "q1_03": "Q1.03",
    "note": "Interviewer note",
    "agegrp": "Age group",
    "region": "Region of residence"}
# wage carries no label at all. So 2 of 8 variables have no real label.
PERSON_VALUE_LABELS = {"sex": {1: "Male", 2: "Female"},
                       # "1 = 1" only repeats its code.
                       "agegrp": {1: "1", 2: "15 to 24"}}


# hh.dta of the name-only case: every label only repeats its variable name.
NAME_ONLY_LABELS = {"hhid": "HHID", "urban": "URBAN", "wt": "WT",
                    "hsize": "HSIZE"}
# The labels the fake proposals give for the name-only case.
NAME_ONLY_PROPOSALS = {"hhid": "Household identifier",
                       "urban": "Urban or rural area",
                       "wt": "Household sampling weight",
                       "hsize": "Number of household members",
                       "wage": WAGE_LABEL}


def build_survey(root: Path, *, with_codes: bool = False,
                 with_unlabelled: bool = False,
                 with_name_only: bool = False) -> Path:
    """The survey folder. persons.dta carries its labels.

    ``with_codes`` adds codes.dta, a region lookup a scripted model finds
    not relevant. ``with_unlabelled`` adds hh.dta, where 2 of 3
    variables have no real label. ``with_name_only`` adds hh.dta, where
    each of the 4 labels only repeats its variable name.
    """
    survey = Path(root).resolve() / SURVEY
    stata = survey / MASTER / "Data" / "Stata"
    stata.mkdir(parents=True)
    pyreadstat.write_dta(persons_frame(), str(stata / "persons.dta"),
                         column_labels=PERSON_LABELS,
                         variable_value_labels=PERSON_VALUE_LABELS)
    if with_codes:
        pyreadstat.write_dta(
            pd.DataFrame({"region": [1, 2, 3],
                          "region_name": ["North", "South", "East"]}),
            str(stata / "codes.dta"),
            column_labels={"region": "Region code",
                           "region_name": "Name of the region"})
    if with_unlabelled:
        pyreadstat.write_dta(
            pd.DataFrame({"hhid": list(range(1, 11)),
                          "v2": list(range(10)), "v3": list(range(10))}),
            str(stata / "hh.dta"),
            column_labels={"hhid": "Household identifier", "v3": "V3"})
    if with_name_only:
        pyreadstat.write_dta(
            pd.DataFrame({"hhid": list(range(1, 11)),
                          "urban": [1 + index % 2 for index in range(10)],
                          "wt": [100 + index for index in range(10)],
                          "hsize": [2] * 10}),
            str(stata / "hh.dta"), column_labels=NAME_ONLY_LABELS)
    return survey


def stata_dir(survey: Path) -> Path:
    return survey / MASTER / "Data" / "Stata"


def prep_folder(survey: Path) -> Path:
    return survey / "Work" / prep.PREP_DIRNAME


# ---------------------------------------------------------------------------
# the fakes
# ---------------------------------------------------------------------------


class _Outcome:
    def __init__(self, obj):
        self.obj, self.valid, self.errors = obj, True, ()


class ClassificationFake:
    """Answers the one classification call. It keeps every packet.

    ``not_relevant`` names the files the scripted model finds not
    relevant to GLD, each with its reason.
    """

    def __init__(self, not_relevant: dict[str, str] | None = None):
        self.not_relevant = dict(not_relevant or {})
        self.packets: list[dict] = []

    def classify(self, packet):
        self.packets.append(packet)
        files = [entry["file"] for entry in
                 json.loads(packet["content"]["text"])]
        items = []
        for name in files:
            outside = name in self.not_relevant
            items.append({
                "file": name,
                "classification": "lookup" if name == "codes.dta" else "labor",
                "concepts": ["labor status", "age", "sex", "wage payment",
                             "household and person keys"],
                "note": "One row per person.",
                "relevant": not outside,
                "relevance_reason": (self.not_relevant[name] if outside
                                     else "A GLD variable can come from it.")})
        return _Outcome({"datasets": items})

    def attribution(self):
        return {"provider": "fake", "model_id": "fake-1"}

    def payload(self) -> list[dict]:
        return json.loads(self.packets[0]["content"]["text"])


def columns_of(payload: list[dict], name: str) -> dict[str, dict]:
    entry = next(item for item in payload if item["file"] == name)
    return {column["name"]: column for column in entry["columns"]}


def fake_proposals(survey, summary_path, target, adapter):
    """The label proposals, with no model: one label for wage."""
    summary = json.loads(Path(summary_path).read_text(encoding="utf-8"))
    wanted = {entry["variable"] for entry in summary.get("variables") or []
              if entry.get("needs_variable_label")}
    report = {"dataset": summary["dataset"], "status": "proposals_ready",
              "proposals_sure": ([{"variable": "wage",
                                   "proposed_variable_label": WAGE_LABEL}]
                                 if "wage" in wanted else []),
              "proposals_unsure": []}
    (Path(target) / "document_label_proposals.json").write_text(
        json.dumps(report), encoding="utf-8")
    return report


class Recorder:
    """The scripted key agent, keeping the session it was built on."""

    def __init__(self):
        self.runners: list[agent_fakes.GreedySearch] = []

    def build(self, provider, tools, dispatch):
        runner = agent_fakes.GreedySearch(dispatch.__self__)
        self.runners.append(runner)
        return runner


class AskedProposals:
    """The label proposals, with no model. It keeps what each call asked.

    ``labels`` maps a variable name to the label it proposes. A variable
    the label check did not send gets no proposal.
    """

    def __init__(self, labels: dict[str, str]):
        self.labels = dict(labels)
        self.asked: dict[str, list[str]] = {}

    def __call__(self, survey, summary_path, target, adapter):
        summary = json.loads(Path(summary_path).read_text(encoding="utf-8"))
        wanted = sorted(entry["variable"]
                        for entry in summary.get("variables") or []
                        if entry.get("needs_variable_label"))
        dataset = Path(str(summary["dataset"]).replace("\\", "/")).name
        self.asked[dataset] = wanted
        report = {"dataset": summary["dataset"], "status": "proposals_ready",
                  "proposals_sure": [
                      {"variable": name,
                       "proposed_variable_label": self.labels[name]}
                      for name in wanted if name in self.labels],
                  "proposals_unsure": []}
        (Path(target) / "document_label_proposals.json").write_text(
            json.dumps(report), encoding="utf-8")
        return report


def run_prep(survey: Path, flags=(), answers=None, *, adapter=None,
             recorder=None, assemble=False, label_proposals=None) -> dict:
    """harmonization-prep on ``survey`` with fakes only.

    ``answers`` are what a person types, in order; when they run out the
    keyboard is gone (EOFError). None means no person at all.
    ``label_proposals`` replaces the fake label proposals. Returns the exit
    code, the screen, the prompts asked, the adapter, and the number of
    label proposal calls.
    """
    adapter = adapter or ClassificationFake()
    recorder = recorder or Recorder()
    prompts: list[str] = []
    replies = iter(answers or [])

    def ask(prompt):
        prompts.append(str(prompt))
        try:
            return next(replies)
        except StopIteration:
            raise EOFError from None

    screen = io.StringIO()
    with mock.patch.object(prep, "ensure_dependencies"), \
            mock.patch.object(prep, "detect_model_backend",
                              return_value="company"), \
            mock.patch.object(dc, "build_adapter",
                              side_effect=lambda which: adapter), \
            mock.patch.object(propose_from_documents, "build_adapter",
                              return_value=object()), \
            mock.patch.object(propose_from_documents, "run",
                              side_effect=label_proposals or fake_proposals) \
            as proposals, \
            mock.patch.object(key_agent, "build_runner",
                              side_effect=recorder.build), \
            mock.patch.object(stata_exec, "find_stata_exe",
                              return_value=None), \
            mock.patch.object(prep, "ask_to",
                              side_effect=AssertionError("no second question")), \
            mock.patch.object(prep.ui, "ask", side_effect=ask), \
            contextlib.redirect_stdout(screen):
        code = prep.main([str(survey), "--force", "--no-chat", "--no-install",
                          "--no-short-paths", "--classify-live",
                          "--assemble-live" if assemble else "--no-assemble",
                          *flags])
    return {"code": code, "screen": screen.getvalue(), "prompts": prompts,
            "adapter": adapter, "proposal_calls": proposals.call_count,
            "recorder": recorder,
            "board": {row[1]: row for row in prep._PREP_BOARD}}


def folded(text: str) -> str:
    return " ".join(text.split())


def workbook_of(survey: Path) -> Path:
    return (prep_folder(survey) / "varprofile" / "output"
            / "geo_2024_lfs_raw_harmonizer_workbook.xlsx")


class SurveyCase(unittest.TestCase):
    with_codes = False
    with_unlabelled = False
    with_name_only = False

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.survey = build_survey(Path(holder.name),
                                   with_codes=self.with_codes,
                                   with_unlabelled=self.with_unlabelled,
                                   with_name_only=self.with_name_only)


# ---------------------------------------------------------------------------
# the one question
# ---------------------------------------------------------------------------


class TestTheQuestion(SurveyCase):
    def test_yes_runs_the_profile_the_labels_and_the_classification(self):
        run = run_prep(self.survey, answers=["y", "all", "yes"])
        self.assertEqual(0, run["code"], run["screen"])
        # One question, the owner's words, asked once.
        self.assertIn(prep.PROFILE_QUESTION, folded(run["screen"]))
        self.assertEqual(1, sum("y or n" in p for p in run["prompts"]))
        self.assertIn("y or n", run["prompts"][0])
        # The profile, the label check and the proposals ran, with no
        # second question for the proposals (ask_to raises if called).
        self.assertTrue(workbook_of(self.survey).is_file())
        self.assertTrue((prep_folder(self.survey)
                         / "variable_completeness.json").is_file())
        self.assertEqual(1, run["proposal_calls"])
        self.assertEqual("ok", run["board"]["variable and categories profile"][0])
        # The classification reviewed the proposed label and the
        # category texts.
        persons = columns_of(run["adapter"].payload(), "persons.dta")
        self.assertEqual(WAGE_LABEL, persons["wage"]["label"])
        self.assertEqual(MARK, persons["wage"]["label_mark"])
        self.assertEqual(["Male", "Female"], persons["sex"]["category_labels"])

    def test_no_skips_the_profile_and_the_labels(self):
        run = run_prep(self.survey, answers=["n"])
        self.assertEqual(0, run["code"], run["screen"])
        self.assertFalse((prep_folder(self.survey) / "varprofile").exists())
        self.assertFalse((prep_folder(self.survey)
                          / "variable_completeness.json").exists())
        self.assertEqual(0, run["proposal_calls"])
        self.assertEqual(("skip", "not confirmed"),
                         run["board"]["variable and categories profile"][:3:2])
        self.assertEqual("skip", run["board"]["labels"][0])
        # The classification still ran, on the file's own labels only.
        self.assertEqual(1, len(run["adapter"].packets))
        persons = columns_of(run["adapter"].payload(), "persons.dta")
        self.assertEqual("", persons["wage"]["label"])
        self.assertNotIn("label_mark", persons["wage"])
        self.assertNotIn("category_labels", persons["sex"])

    def test_the_profile_flag_answers_yes_and_asks_nothing_first(self):
        run = run_prep(self.survey, ["--profile"])
        self.assertEqual(0, run["code"], run["screen"])
        self.assertIn("yes: --profile was given.", run["screen"])
        self.assertFalse(any("y or n" in p for p in run["prompts"]))
        self.assertTrue(workbook_of(self.survey).is_file())
        self.assertEqual(1, run["proposal_calls"])

    def test_the_no_profile_flag_answers_no_and_asks_nothing(self):
        run = run_prep(self.survey, ["--no-profile"])
        self.assertEqual(0, run["code"], run["screen"])
        self.assertIn("no: --no-profile was given.", run["screen"])
        self.assertEqual([], run["prompts"])
        self.assertFalse(workbook_of(self.survey).exists())
        self.assertEqual(0, run["proposal_calls"])

    def test_a_run_with_no_person_at_the_keyboard_takes_no(self):
        run = run_prep(self.survey)
        self.assertEqual(0, run["code"], run["screen"])
        self.assertIn("no: no person at the keyboard.", run["screen"])
        self.assertFalse(workbook_of(self.survey).exists())
        self.assertEqual(0, run["proposal_calls"])
        # No person, so no consent entry: EOF has no person behind it.
        log = prep_folder(self.survey) / "prep_log.jsonl"
        entries = ([json.loads(line) for line in log.read_text().splitlines()]
                   if log.is_file() else [])
        self.assertEqual([], [e for e in entries if e.get("kind") == "consent"])

    def test_a_typed_answer_is_in_the_prep_log(self):
        run_prep(self.survey, answers=["n"])
        log = prep_folder(self.survey) / "prep_log.jsonl"
        consent = [json.loads(line) for line in log.read_text().splitlines()
                   if json.loads(line).get("kind") == "consent"]
        self.assertEqual(["no"], [entry["answer"] for entry in consent])
        self.assertIn("Run the variable and categories profile",
                      consent[0]["question"])

    def test_the_labels_never_run_without_the_profile(self):
        for flags in (["--no-profile", "--labels-live"],
                      ["--no-profile", "--apply-proposed-labels"],
                      ["--no-profile", "--fresh-workbook"]):
            with self.subTest(flags=flags), \
                    mock.patch.object(prep, "ensure_dependencies") as setup, \
                    contextlib.redirect_stderr(io.StringIO()) as errors:
                with self.assertRaises(SystemExit) as caught:
                    prep.main([str(self.survey), *flags])
                self.assertEqual(2, caught.exception.code)
                self.assertIn("--no-profile cannot be combined",
                              errors.getvalue())
                setup.assert_not_called()


# ---------------------------------------------------------------------------
# the label gate
# ---------------------------------------------------------------------------


class TestTheGateCounts(unittest.TestCase):
    """label_gate itself, on small real files. Counts and names only.

    CHANGED (2026-10-02, the ready-items build): the share rule
    (UNLABELLED_SHARE, is_unlabelled) is gone with the gate. The owner:
    "don't make labels mandatory in the data label proposal stage, it
    should list down, these are the variables without a label, truncated
    only until 15". The tests of the share are replaced by tests of the
    list: any variable with no label is listed, and the list shows at most
    15 names.
    """

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.folder = Path(holder.name)

    def write(self, name: str, labels: dict[str, str], columns) -> Path:
        path = self.folder / name
        pyreadstat.write_dta(pd.DataFrame({c: [1, 2] for c in columns}),
                             str(path), column_labels=labels)
        return path

    def test_one_unlabelled_variable_of_two_is_listed(self):
        path = self.write("small.dta", {"b": "Bee count"}, ["a", "b"])
        counts = label_gate.count(path)
        self.assertEqual({"file": "small.dta", "variables": 2,
                          "without_label": 1, "names": ["a"]}, counts)
        self.assertTrue(label_gate.has_unlabelled(counts))

    def test_a_fully_labelled_file_is_not_listed(self):
        path = self.write("full.dta", {"a": "Age", "b": "Bee count"},
                          ["a", "b"])
        counts = label_gate.count(path)
        self.assertEqual([], counts["names"])
        self.assertFalse(label_gate.has_unlabelled(counts))
        result = label_gate.check([path])
        self.assertEqual([], result["unlabelled"])
        self.assertEqual([], label_gate.listing(result["unlabelled"]))

    def test_the_list_shows_at_most_fifteen_names_then_and_n_more(self):
        self.assertEqual(15, label_gate.LIST_LIMIT)
        first = {"file": "a.dta", "names": [f"a{n}" for n in range(10)]}
        second = {"file": "b.dta", "names": [f"b{n}" for n in range(8)]}
        third = {"file": "c.dta", "names": ["c0"]}
        lines = label_gate.listing([first, second, third])
        self.assertEqual(["a.dta: " + ", ".join(f"a{n}" for n in range(10)),
                          "b.dta: " + ", ".join(f"b{n}" for n in range(5)),
                          "and 4 more."], lines)
        shown = sum(len(line.split(": ", 1)[1].split(", "))
                    for line in lines[:-1])
        self.assertEqual(15, shown)
        # Fifteen names exactly: no "and N more".
        exact = {"file": "x.dta", "names": [f"x{n}" for n in range(15)]}
        self.assertEqual(1, len(label_gate.listing([exact])))

    def test_a_label_that_repeats_the_name_or_holds_spaces_is_no_label(self):
        path = self.write("names.dta", {"q1_03": "Q1.03", "sex": "Sex",
                                        "age": "   ", "hh": "Household"},
                          ["q1_03", "sex", "age", "hh"])
        self.assertEqual(3, label_gate.count(path)["without_label"])

    def test_the_share_rule_is_gone(self):
        self.assertFalse(hasattr(label_gate, "UNLABELLED_SHARE"))
        self.assertFalse(hasattr(label_gate, "is_unlabelled"))
        with mock.patch.object(label_gate, "LIST_LIMIT", 2):
            self.assertEqual(["a.dta: a, b", "and 1 more."], label_gate.listing(
                [{"file": "a.dta", "names": ["a", "b", "c"]}],
                label_gate.LIST_LIMIT))

    def test_the_line_says_the_counts(self):
        self.assertEqual("hh.dta: 180 of 200 variables have no label",
                         label_gate.line({"file": "hh.dta", "variables": 200,
                                          "without_label": 180}))

    def test_the_gate_answers_counts_and_names_only(self):
        # CHANGED (2026-10-02, the ready-items build): each entry gains
        # "names", the variables with no label, for the owner's "it should
        # list down, these are the variables without a label".
        path = self.write("x.dta", {}, ["a", "b"])
        result = label_gate.check([path, self.folder / "missing.dta"])
        self.assertEqual({"file", "variables", "without_label", "names"},
                         set(result["datasets"][0]))
        self.assertEqual(["a", "b"], result["datasets"][0]["names"])
        self.assertEqual(["missing.dta"],
                         [gone["file"] for gone in result["unreadable"]])


class TestTheGateInThePrepRun(SurveyCase):
    """The label question in the prep run. hh.dta has 2 of 3 variables
    with no real label, and persons.dta has 2 of 8.

    CHANGED (2026-10-02, the ready-items build): each test of this class
    asserted the label gate: an unlabelled dataset stopped the run, and a
    no ran no classification and opened no agent. The owner: "don't make
    labels mandatory in the data label proposal stage, it should list
    down, these are the variables without a label, truncated only until
    15... do you want to add labels? It should ask that". The tests now
    assert the list, the question, a yes that runs the labels, and a no,
    a flag or no person that goes on to the classification.
    """
    with_unlabelled = True

    def test_the_variables_are_listed_and_the_question_is_asked(self):
        run = run_prep(self.survey, answers=["n", "n"])
        text = folded(run["screen"])
        self.assertIn(prep.LABELS_HEAD, text)
        self.assertIn("hh.dta: v2, v3", text)
        self.assertIn("persons.dta: q1_03, wage", text)
        self.assertIn(prep.LABELS_OPTIONAL, text)
        self.assertIn(prep.LABELS_CONSENT, text)
        self.assertIn(prep.LABELS_QUESTION, text)
        self.assertEqual(2, sum("y or n" in p for p in run["prompts"]))
        self.assertNotIn("hhid", text.split(prep.LABELS_HEAD, 1)[1]
                         .split(prep.LABELS_OPTIONAL, 1)[0])

    def test_no_runs_the_classification_without_labels(self):
        stale = prep_folder(self.survey) / dc.JSON_NAME
        stale.parent.mkdir(parents=True)
        stale.write_text("{}", encoding="utf-8")
        run = run_prep(self.survey, answers=["n", "n"], assemble=True)
        self.assertEqual(0, run["code"], run["screen"])
        self.assertEqual(1, len(run["adapter"].packets))
        self.assertEqual(0, run["proposal_calls"])
        self.assertFalse(workbook_of(self.survey).exists())
        self.assertNotEqual("{}", stale.read_text(encoding="utf-8"))
        self.assertEqual("skip", run["board"]["missing labels"][0])
        self.assertIn("4 variable(s) in 2 of 2 dataset(s) have no label; "
                      "no labels added", run["board"]["missing labels"][2])
        self.assertNotIn("not run", run["board"]["dataset classification"][2])
        text = folded(run["screen"])
        self.assertIn(prep.LABELS_NO, text)
        self.assertIn("Preparation checks completed.", text)
        self.assertNotIn("Preparation stopped before", text)
        persons = columns_of(run["adapter"].payload(), "persons.dta")
        self.assertEqual("", persons["wage"]["label"])
        self.assertNotIn("label_mark", persons["wage"])

    def test_the_agent_opens_after_a_no(self):
        started: list = []

        def fake_run(command, *args, **kwargs):
            started.append(command)
            return mock.Mock(returncode=0)

        with mock.patch.object(prep.subprocess, "run", side_effect=fake_run), \
                mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "detect_model_backend",
                                  return_value="company"), \
                mock.patch.object(prep, "settle_sign_in", return_value=True), \
                mock.patch.object(dc, "build_adapter",
                                  side_effect=lambda which: ClassificationFake()), \
                mock.patch.object(propose_from_documents, "run",
                                  side_effect=AssertionError("no proposals")), \
                mock.patch.object(key_agent, "build_runner",
                                  side_effect=Recorder().build), \
                mock.patch.object(stata_exec, "find_stata_exe",
                                  return_value=None), \
                mock.patch.object(prep.ui, "ask", side_effect=EOFError), \
                contextlib.redirect_stdout(io.StringIO()) as screen:
            code = prep.main([str(self.survey), "--force", "--no-install",
                              "--no-short-paths", "--classify-live",
                              "--no-assemble"])
        self.assertEqual(0, code, screen.getvalue())
        self.assertNotIn("not opened", folded(screen.getvalue()))
        self.assertEqual(1, len(started))
        self.assertIn("readiness_chat.py", " ".join(map(str, started[0])))

    def test_yes_at_the_gate_runs_the_profile_the_labels_and_the_classification(self):
        run = run_prep(self.survey, answers=["n", "y", "all", "yes"])
        self.assertEqual(0, run["code"], run["screen"])
        self.assertTrue(workbook_of(self.survey).is_file())
        # One proposal call per dataset with a label gap: persons.dta and
        # hh.dta. The yes at the question covered both; nothing more was
        # asked.
        self.assertEqual(2, run["proposal_calls"])
        self.assertEqual("ok", run["board"]["missing labels"][0])
        self.assertIn("labels were requested", run["board"]["missing labels"][2])
        self.assertEqual(1, len(run["adapter"].packets))
        persons = columns_of(run["adapter"].payload(), "persons.dta")
        self.assertEqual(MARK, persons["wage"]["label_mark"])

    def test_the_profile_flag_answers_the_gate_before_it_is_needed(self):
        run = run_prep(self.survey, ["--profile"])
        self.assertNotIn(prep.LABELS_HEAD, folded(run["screen"]))
        self.assertNotIn(prep.LABELS_QUESTION, folded(run["screen"]))
        self.assertNotIn("missing labels", run["board"])
        self.assertEqual(1, len(run["adapter"].packets))

    def test_the_no_profile_flag_lists_and_answers_no_without_a_question(self):
        run = run_prep(self.survey, ["--no-profile"])
        text = folded(run["screen"])
        self.assertIn(prep.LABELS_HEAD, text)
        self.assertIn("hh.dta: v2, v3", text)
        self.assertIn("no: --no-profile was given.", text)
        self.assertEqual([], run["prompts"])
        self.assertEqual(1, len(run["adapter"].packets))
        self.assertEqual(0, run["proposal_calls"])
        self.assertIn("--no-profile", run["board"]["missing labels"][2])

    def test_the_no_labels_flag_answers_the_question_no(self):
        run = run_prep(self.survey, ["--no-labels"], answers=["n"])
        self.assertIn("no: --no-labels was given.", folded(run["screen"]))
        self.assertEqual(1, sum("y or n" in p for p in run["prompts"]))
        self.assertEqual(1, len(run["adapter"].packets))
        self.assertEqual(0, run["proposal_calls"])

    def test_a_run_with_no_person_goes_on_without_labels(self):
        run = run_prep(self.survey)
        self.assertEqual(0, run["code"], run["screen"])
        text = folded(run["screen"])
        for sentence in (prep.LABELS_HEAD, prep.LABELS_QUESTION,
                         "hh.dta: v2, v3", prep.LABELS_NO,
                         "no: no person at the keyboard."):
            self.assertIn(sentence, text)
        self.assertEqual(1, len(run["adapter"].packets))
        self.assertFalse(workbook_of(self.survey).exists())
        self.assertIn("(no person at the keyboard)",
                      run["board"]["missing labels"][2])

    def test_a_typed_no_is_in_the_prep_log(self):
        run_prep(self.survey, answers=["n", "n"])
        log = prep_folder(self.survey) / "prep_log.jsonl"
        consent = [json.loads(line) for line in log.read_text().splitlines()
                   if json.loads(line).get("kind") == "consent"]
        self.assertEqual(["no", "no"], [entry["answer"] for entry in consent])
        self.assertEqual(prep.LABELS_QUESTION, consent[1]["question"])

    def test_fifteen_names_at_most_then_and_n_more(self):
        stata = stata_dir(self.survey)
        pyreadstat.write_dta(
            pd.DataFrame({f"w{n:02d}": [1, 2] for n in range(20)}),
            str(stata / "wide.dta"))
        run = run_prep(self.survey, ["--no-profile"])
        text = folded(run["screen"])
        # hh.dta (2) and persons.dta (2) come before wide.dta (20).
        self.assertIn("wide.dta: " + ", ".join(f"w{n:02d}" for n in range(11)),
                      text)
        self.assertNotIn("w11", text)
        self.assertIn("and 9 more.", text)


class TestTheGateLetsALabelledSurveyThrough(SurveyCase):
    def test_one_unlabelled_variable_continues(self):
        """persons.dta has 2 of 8 variables with no real label."""
        # CHANGED (2026-10-02, the ready-items build): the board row was
        # ("ok", "1 dataset(s); none unlabelled"), because 2 of 8 is under
        # the old 50 percent share. The share is gone: the owner wants the
        # variables "without a label" listed, and asked "do you want to add
        # labels?". The two are listed, --no-profile answers no, and the
        # classification runs as before.
        run = run_prep(self.survey, ["--no-profile"])
        self.assertEqual(0, run["code"], run["screen"])
        self.assertEqual(("skip", "2 variable(s) in 1 of 1 dataset(s) have no "
                          "label; no labels added (--no-profile was given)"),
                         run["board"]["missing labels"][:3:2])
        self.assertEqual(1, len(run["adapter"].packets))
        self.assertIn("persons.dta: q1_03, wage", folded(run["screen"]))

    def test_a_fully_labelled_survey_is_not_asked(self):
        stata = stata_dir(self.survey)
        (stata / "persons.dta").unlink()
        pyreadstat.write_dta(
            pd.DataFrame({"hhid": [1, 2], "sex": [1, 2]}),
            str(stata / "persons.dta"),
            column_labels={"hhid": "Household identifier",
                           "sex": "Sex of the person"})
        run = run_prep(self.survey, answers=["n"])
        self.assertEqual(0, run["code"], run["screen"])
        self.assertEqual(("ok", "1 dataset(s); every variable has a label"),
                         run["board"]["missing labels"][:3:2])
        self.assertNotIn(prep.LABELS_QUESTION, folded(run["screen"]))
        self.assertEqual(1, sum("y or n" in p for p in run["prompts"]))
        self.assertEqual(1, len(run["adapter"].packets))


def workbook_rows(survey: Path) -> dict[tuple[str, str], dict]:
    """{(dataset, variable): row} of the workbook's raw_variable_profile."""
    import openpyxl

    loaded = openpyxl.load_workbook(workbook_of(survey), read_only=True)
    try:
        rows = loaded["raw_variable_profile"].iter_rows(values_only=True)
        head = list(next(rows))
        found = {}
        for row in rows:
            entry = dict(zip(head, row))
            dataset = str(entry["source_dataset"]).replace("\\", "/")
            found[(dataset.rsplit("/", 1)[-1], entry["variable"])] = entry
        return found
    finally:
        loaded.close()


class TestNameOnlyLabelsAreFixedAfterTheGate(SurveyCase):
    """hh.dta has 4 variables, and each label only repeats the name.

    The gate stops the run for it. After a yes at the gate, the label
    check sends the 4 variables to the label proposals, and the proposed
    labels reach the classification, the key agent, the workbook and
    variable_labels.do. A real label gets no proposal and stays.
    """
    with_name_only = True

    def run_through_the_gate(self, adapter=None) -> tuple[dict, AskedProposals]:
        asked = AskedProposals(NAME_ONLY_PROPOSALS)
        # n to the question, y at the gate, all for each of the two
        # dataset groups, then the typed yes.
        run = run_prep(self.survey, answers=["n", "y", "all", "all", "yes"],
                       assemble=True, label_proposals=asked, adapter=adapter)
        self.assertEqual(0, run["code"], run["screen"])
        return run, asked

    def test_the_gate_stops_for_labels_that_only_repeat_the_names(self):
        # CHANGED (2026-10-02, the ready-items build): the gate stopped the
        # run here, with the line "hh.dta: 4 of 4 variables have no label"
        # and no classification. The owner: "don't make labels mandatory
        # ... it should list down, these are the variables without a
        # label". The list names the four variables and the two of
        # persons.dta, and a no goes on to the classification.
        run = run_prep(self.survey, answers=["n", "n"])
        text = folded(run["screen"])
        self.assertIn("hh.dta: hhid, urban, wt, hsize", text)
        self.assertIn("persons.dta: q1_03, wage", text)
        self.assertEqual(1, len(run["adapter"].packets))
        hh = columns_of(run["adapter"].payload(), "hh.dta")
        self.assertNotIn("label_mark", hh["urban"])

    def test_the_label_check_sends_them_and_only_them_to_the_proposals(self):
        _, asked = self.run_through_the_gate()
        self.assertEqual(["hhid", "hsize", "urban", "wt"], asked.asked["hh.dta"])
        # persons.dta: wage has no label and q1_03 only repeats its name.
        # The real labels, sex and hhid among them, are not sent.
        self.assertEqual(["q1_03", "wage"], asked.asked["persons.dta"])

    def test_the_classification_and_the_key_agent_see_the_proposed_labels(self):
        run, _ = self.run_through_the_gate()
        self.assertEqual(1, len(run["adapter"].packets))
        hh = columns_of(run["adapter"].payload(), "hh.dta")
        for name in NAME_ONLY_LABELS:
            with self.subTest(variable=name):
                self.assertEqual(NAME_ONLY_PROPOSALS[name], hh[name]["label"])
                self.assertEqual(MARK, hh[name]["label_mark"])
        persons = columns_of(run["adapter"].payload(), "persons.dta")
        self.assertEqual("Sex of the person", persons["sex"]["label"])
        self.assertNotIn("label_mark", persons["sex"])
        opening = run["recorder"].runners[0].turns[0]
        self.assertIn(f"hsize | {NAME_ONLY_PROPOSALS['hsize']} ({MARK}) |",
                      opening)
        self.assertNotIn("| HSIZE |", opening)
        payload = run["adapter"].packets[0]["content"]["text"]
        for text in (payload, opening):
            self.assertNotIn(SENTINEL_TEXT, text)
            self.assertNotIn(str(SENTINEL_NUMBER), text)

    def test_the_workbook_and_the_do_file_hold_the_accepted_labels(self):
        self.run_through_the_gate()
        rows = workbook_rows(self.survey)
        for name in NAME_ONLY_LABELS:
            with self.subTest(variable=name):
                row = rows[("hh.dta", name)]
                self.assertEqual(NAME_ONLY_PROPOSALS[name],
                                 row["variable_label"])
                self.assertEqual("proposed (sure)", row["label_source"])
        # A real label is never replaced.
        self.assertEqual("Sex of the person",
                         rows[("persons.dta", "sex")]["variable_label"])
        self.assertEqual("raw", rows[("persons.dta", "sex")]["label_source"])
        do_text = (prep_folder(self.survey) / "labels"
                   / "variable_labels.do").read_text()
        self.assertIn('label variable hsize "Number of household members"'
                      "  // proposed (sure)", do_text)
        self.assertIn('label variable hhid "Household identifier"'
                      "  // proposed (sure)", do_text)
        self.assertNotIn("label variable sex ", do_text)

    def test_a_second_run_keeps_the_accepted_labels(self):
        """The profile runs again. The workbook keeps the accepted labels,
        the do-file that prep wrote is not read back as an exact source,
        and the classification still sees the labels with the mark."""
        adapter = ClassificationFake()
        self.run_through_the_gate(adapter)
        asked = AskedProposals(NAME_ONLY_PROPOSALS)
        run = run_prep(self.survey, ["--profile"], label_proposals=asked,
                       adapter=adapter)
        self.assertEqual(0, run["code"], run["screen"])
        self.assertEqual(["hhid", "hsize", "urban", "wt"],
                         asked.asked["hh.dta"])
        rows = workbook_rows(self.survey)
        for name in NAME_ONLY_LABELS:
            with self.subTest(variable=name):
                row = rows[("hh.dta", name)]
                self.assertEqual(NAME_ONLY_PROPOSALS[name],
                                 row["variable_label"])
                self.assertEqual("proposed (sure)", row["label_source"])
        do_text = (prep_folder(self.survey) / "labels"
                   / "variable_labels.do").read_text()
        self.assertIn('label variable hhid "Household identifier"', do_text)
        # The second classification sent nothing. The answer cache keys on
        # the exact text, so the text is the first run's text, and that
        # text holds the proposed labels with the mark.
        self.assertEqual(1, len(adapter.packets))
        hh = columns_of(adapter.payload(), "hh.dta")
        self.assertEqual(NAME_ONLY_PROPOSALS["hhid"], hh["hhid"]["label"])
        self.assertEqual(MARK, hh["hhid"]["label_mark"])
        self.assertEqual(NAME_ONLY_PROPOSALS["hhid"], prep.proposed_label_map(
            prep_folder(self.survey))["hh.dta"]["hhid"])
        report = json.loads(next(
            path for path in prep_folder(self.survey).rglob(
                "variable_completeness.json")
            if json.loads(path.read_text())["dataset"].endswith("hh.dta")
        ).read_text())
        for entry in report["variables"]:
            self.assertIsNone(entry["resolution_kind"], entry["variable"])


# ---------------------------------------------------------------------------
# the two label rules
# ---------------------------------------------------------------------------


class TestTheLabelRules(unittest.TestCase):
    def test_a_label_that_only_repeats_the_name_is_no_label(self):
        for name, label, repeats in (("q1_03", "Q1.03", True),
                                     ("sex", "Sex", True),
                                     ("hh_size", "HH SIZE", True),
                                     ("sex", "Sex of the person", False),
                                     ("age", "", False)):
            with self.subTest(label=label):
                self.assertEqual(repeats, category_labels.is_name_as_label(
                    name, label))

    def test_a_real_label_is_not_empty_not_spaces_and_not_the_name(self):
        self.assertFalse(category_labels.is_real_variable_label("x", None))
        self.assertFalse(category_labels.is_real_variable_label("x", "   "))
        self.assertFalse(category_labels.is_real_variable_label("x", "X"))
        self.assertTrue(category_labels.is_real_variable_label(
            "hhid", "Household identifier"))

    def test_the_label_check_skips_the_folder_prep_writes(self):
        """label_sources keeps its own copy of the prep folder's name,
        because the varprofile modules import nothing from readiness."""
        self.assertEqual(prep.PREP_DIRNAME, label_sources.PREP_OUTPUT_DIRNAME)
        survey = Path("/s")
        self.assertTrue(label_sources.is_prep_output(
            survey, survey / "S_A_GLD" / "Work" / prep.PREP_DIRNAME / "labels"
            / "variable_labels.do"))
        self.assertFalse(label_sources.is_prep_output(
            survey, survey / "Programs" / prep.PREP_DIRNAME / "own.do"))

    def test_a_category_text_that_repeats_its_code_is_no_text(self):
        self.assertEqual(["15 to 24"], dc.category_texts(
            {1: "1", 2: "15 to 24", 3: "03"}))


# ---------------------------------------------------------------------------
# the proposed labels reach the model, with the mark and no data value
# ---------------------------------------------------------------------------


class TestProposedLabelsReachTheModel(SurveyCase):
    proposed = {"persons.dta": {"wage": WAGE_LABEL}}

    def test_the_payload_carries_the_mark_the_texts_and_no_data_value(self):
        records = dc.collect_facts(stata_dir(self.survey),
                                   proposed=self.proposed, categories=True)
        text = dc.build_payload(records)
        self.assertNotIn(SENTINEL_TEXT, text)
        self.assertNotIn(str(SENTINEL_NUMBER), text)
        columns = columns_of(json.loads(text), "persons.dta")
        self.assertEqual({"name": "wage", "label": WAGE_LABEL,
                          "label_mark": MARK}, columns["wage"])
        self.assertEqual("", columns["q1_03"]["label"])
        self.assertEqual(["15 to 24"], columns["agegrp"]["category_labels"])
        self.assertEqual("Sex of the person", columns["sex"]["label"])

    def test_without_the_profile_the_payload_has_no_proposal_and_no_text(self):
        text = dc.build_payload(dc.collect_facts(stata_dir(self.survey)))
        self.assertNotIn(MARK, text)
        self.assertNotIn("Female", text)
        self.assertNotIn(SENTINEL_TEXT, text)
        # The name rule holds without the profile too.
        self.assertEqual("", columns_of(json.loads(text),
                                        "persons.dta")["q1_03"]["label"])

    def test_the_key_agent_view_carries_the_mark_and_no_data_value(self):
        reader = key_tools.DatasetReader(stata_dir(self.survey))
        session = key_agent.KeySession(reader, ["persons.dta"])
        session.set_context(proposed=self.proposed)
        text = key_agent.opening_prompt(session, SURVEY)
        self.assertIn(f"wage | {WAGE_LABEL} ({MARK}) |", text)
        self.assertIn("q1_03 | (no label) |", text)
        self.assertIn("2 = 15 to 24", text)
        self.assertNotIn("1 = 1", text)
        self.assertNotIn(SENTINEL_TEXT, text)
        self.assertNotIn(str(SENTINEL_NUMBER), text)

    def test_the_prep_run_hands_both_the_proposed_labels(self):
        run = run_prep(self.survey, answers=["y", "all", "yes"],
                       assemble=True)
        self.assertEqual(0, run["code"], run["screen"])
        payload = run["adapter"].packets[0]["content"]["text"]
        opening = run["recorder"].runners[0].turns[0]
        for text in (payload, opening):
            self.assertIn(WAGE_LABEL, text)
            self.assertIn(MARK, text)
            self.assertNotIn(SENTINEL_TEXT, text)
            self.assertNotIn(str(SENTINEL_NUMBER), text)


class TestAProposalThatRepeatsTheNameIsNoLabel(SurveyCase):
    """A4 applies the name rule to a proposed label too. A proposal that
    only repeats the variable name says nothing, so the classification
    and the key agent show no label and no mark for it."""

    proposed = {"persons.dta": {"wage": "WAGE", "q1_03": "Q1.03."}}

    def test_the_payload_shows_no_label_and_no_mark(self):
        records = dc.collect_facts(stata_dir(self.survey),
                                   proposed=self.proposed, categories=True)
        text = dc.build_payload(records)
        columns = columns_of(json.loads(text), "persons.dta")
        self.assertEqual({"name": "wage", "label": ""}, columns["wage"])
        self.assertEqual("", columns["q1_03"]["label"])
        self.assertNotIn("label_mark", columns["q1_03"])
        self.assertNotIn(MARK, text)

    def test_the_key_agent_view_shows_no_label_and_no_mark(self):
        view = {entry["variable"]: entry for entry in key_tools.variable_view(
            key_tools.DatasetReader(stata_dir(self.survey)), "persons.dta",
            proposed=self.proposed["persons.dta"])}
        for name in ("wage", "q1_03"):
            with self.subTest(variable=name):
                self.assertEqual("", view[name]["label"])
                self.assertNotIn("label_mark", view[name])

    def test_a_real_proposal_beside_them_keeps_its_mark(self):
        """The other direction: the rule drops only the name."""
        proposed = {"wage": WAGE_LABEL, "q1_03": "Q1.03."}
        view = {entry["variable"]: entry for entry in key_tools.variable_view(
            key_tools.DatasetReader(stata_dir(self.survey)), "persons.dta",
            proposed=proposed)}
        self.assertEqual(WAGE_LABEL, view["wage"]["label"])
        self.assertEqual(MARK, view["wage"]["label_mark"])
        self.assertNotIn("label_mark", view["q1_03"])


# ---------------------------------------------------------------------------
# the label proposals send observed values, and every consent text says so
# ---------------------------------------------------------------------------

VALUES_SENTINEL_NUMBER = 8812345
VALUES_SENTINEL_TEXT = "ZXSENTINELVALUE"
REPO_ROOT = CODES.parent


def values_phrase() -> str:
    """The words every consent text must hold. The count comes from the
    module that cuts the values, so a text cannot drift from the code."""
    return (f"up to {propose_from_documents.VALUE_SAMPLE} distinct "
            "observed values")


def option_help(main, flag: str, argv: list[str]) -> str:
    """The help text of one option, read from the parser that ``main``
    builds. Nothing after the parse runs."""
    seen = {}

    def stop(parser, *args, **kwargs):
        seen["parser"] = parser
        raise SystemExit(0)

    with mock.patch("argparse.ArgumentParser.parse_args", autospec=True,
                    side_effect=stop), \
            contextlib.redirect_stdout(io.StringIO()):
        with contextlib.suppress(SystemExit):
            main(argv)
    for action in seen["parser"]._actions:
        if flag in action.option_strings:
            return folded(action.help or "")
    raise AssertionError(f"{flag} is not an option")


def changelog_entry() -> str:
    """The CHANGELOG entry of stage A.

    CHANGED (2026-09-19, stage B). The helper read the newest entry and
    required it to be stage A's. Stage B's entry is on top now, so the
    helper finds stage A's entry by its title. The assertions that read
    it are the same."""
    text = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    entries = [part.split("\n---", 1)[0]
               for part in text.split("\n## ")[1:]]
    found = [entry for entry in entries
             if "label gate" in entry.splitlines()[0]]
    if not found:
        raise AssertionError("the CHANGELOG holds no entry of stage A")
    return folded(found[0])


def consent_entry() -> str:
    """The newest CHANGELOG entry that quotes the profile question.

    Added (2026-10-02, label fill build). The label fill build changed the
    consent text (spec section 13), and the entry of stage A is history
    that must not change. The quote test now reads the newest entry that
    quotes the question, so a question that drifts from its newest quote
    still fails the test."""
    text = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    entries = [part.split("\n---", 1)[0]
               for part in text.split("\n## ")[1:]]
    for entry in entries:
        if "Run the variable and categories profile and the labels?" \
                in folded(entry):
            return folded(entry)
    raise AssertionError("no CHANGELOG entry quotes the profile question")


def labels_entry() -> str:
    """The newest CHANGELOG entry that quotes the label question.

    Added (2026-10-02, the ready-items build), for the owner's "do you
    want to add labels? It should ask that"."""
    text = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    entries = [part.split("\n---", 1)[0]
               for part in text.split("\n## ")[1:]]
    for entry in entries:
        if "Do you want to add labels? (y/n)" in folded(entry):
            return folded(entry)
    raise AssertionError("no CHANGELOG entry quotes the label question")


def security_rows() -> list[str]:
    text = (REPO_ROOT / "SECURITY.md").read_text(encoding="utf-8")
    return [line for line in text.splitlines() if line.startswith("| ")]


class TestTheLabelProposalsSendObservedValues(unittest.TestCase):
    """The owner keeps the observed values in the label proposal packet
    (2026-09-19, "Dont limit capabilities"). The packet holds them, and
    each text that asks for the consent names them."""

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.survey = Path(holder.name).resolve() / "GEO_2024_LFS_V01_M"
        stata = self.survey / "Data" / "Stata"
        stata.mkdir(parents=True)
        (self.survey / "Doc").mkdir()
        (self.survey / "Doc" / "codebook.txt").write_text(
            "code_x: Type of dwelling.\nnote_txt: Kind of note.\n"
            "seq: Line number.\n", encoding="utf-8")
        rows = 100
        frame = pd.DataFrame({
            "code_x": [VALUES_SENTINEL_NUMBER if index == 5 else 1 + index % 4
                       for index in range(rows)],
            "note_txt": [VALUES_SENTINEL_TEXT if index == 3
                         else f"n{index % 3}" for index in range(rows)],
            "seq": list(range(1, rows + 1))})
        self.dataset = stata / "values.dta"
        pyreadstat.write_dta(frame, str(self.dataset))

    def packets(self) -> list[dict]:
        """The packets the model adapter gets, from the real label check
        and the real proposal step. The adapter is a fake."""
        summary = completeness.check(self.survey, self.dataset)
        caught: list[dict] = []

        class Catch:
            def classify(self, packet):
                caught.append(packet)
                return _Outcome({"proposals": []})

            def attribution(self):
                return {"provider": "fake"}

        out = self.survey.parent / "proposals"
        out.mkdir()
        propose_from_documents.propose(self.survey, summary, out, Catch())
        return caught

    def test_the_packet_holds_the_observed_values(self):
        packets = self.packets()
        self.assertEqual(1, len(packets))
        text = packets[0]["content"]["text"]
        self.assertIn(str(VALUES_SENTINEL_NUMBER), text)
        self.assertIn(VALUES_SENTINEL_TEXT, text)
        blocks = json.loads(text.split("## Variables that need labels", 1)[1]
                            .split("## Document excerpts", 1)[0])
        values = {block["variable"]: block["observed_values"]
                  for block in blocks}
        self.assertEqual({"code_x", "note_txt", "seq"}, set(values))
        # Up to 40, the smallest first: seq holds 100 distinct values.
        self.assertEqual(propose_from_documents.VALUE_SAMPLE, 40)
        self.assertEqual(list(range(1, 41)), values["seq"])

    def test_the_question_and_the_gate_name_the_values(self):
        # CHANGED (2026-10-02, the ready-items build): GATE_QUESTION became
        # LABELS_CONSENT, the consent text before "Do you want to add
        # labels? (y/n)". The owner: "do you want to add labels? It should
        # ask that". The same words are asserted.
        for name in ("PROFILE_QUESTION", "LABELS_CONSENT"):
            with self.subTest(text=name):
                text = getattr(prep, name)
                self.assertIn(values_phrase(), text)
                self.assertIn("billable", text)

    def test_the_flags_that_give_the_consent_name_the_values(self):
        for flag in ("--profile", "--labels-live"):
            with self.subTest(flag=flag):
                self.assertIn(values_phrase(),
                              option_help(prep.main, flag, ["x"]))
        self.assertIn(values_phrase(), option_help(
            request_run.main, "--allow-billable", ["x"]))
        self.assertIn(values_phrase(), folded(request_run.__doc__))
        # The proposal step's own command line shows its docstring.
        self.assertIn(values_phrase(),
                      folded(propose_from_documents.__doc__))

    def test_security_has_a_row_for_the_label_proposals(self):
        # The row of the "What is sent" table: its first cell names the
        # content, and its second cell names the tool.
        rows = [row for row in security_rows()
                if "label proposals" in row.split("|")[1]
                and "harmonization-prep" in row.split("|")[2]]
        self.assertEqual(1, len(rows), rows)
        row = folded(rows[0])
        self.assertIn(values_phrase(), row)
        for part in ("variable names", "current label", "counts",
                     "document excerpts"):
            self.assertIn(part, row)

    def test_the_documents_name_the_values(self):
        for relative in ("Codes/varprofile/README.md",
                         "Codes/readiness/README.md", "runs/README.md",
                         "GLOSSARY.md"):
            with self.subTest(document=relative):
                text = (REPO_ROOT / relative).read_text(encoding="utf-8")
                self.assertIn(values_phrase(), folded(text))
        self.assertIn(values_phrase(), changelog_entry())

    def test_the_documents_quote_the_question_and_the_gate_as_asked(self):
        """The README and the CHANGELOG quote the two questions. A quote
        that drifted from the screen would promise a different consent."""
        readme = folded((REPO_ROOT / "Codes/readiness/README.md")
                        .read_text(encoding="utf-8"))
        # CHANGED (2026-10-02, label fill build): the CHANGELOG side reads
        # consent_entry(), the newest entry that quotes the question, and
        # not the stage-A entry. The label fill build changed the consent
        # text (spec 13: the full PDFs are no longer attached; owner,
        # 2026-10-01: "it shouldnt be part of the payload"), and a history
        # entry must not be rewritten. The two assertions are the same.
        # CHANGED (2026-10-02, the ready-items build): the gate question is
        # gone. The owner: "don't make labels mandatory ... do you want to
        # add labels? It should ask that". The README quotes the profile
        # question, the consent text and "Do you want to add labels?". The
        # profile question keeps its newest CHANGELOG quote, and the newest
        # entry that quotes the label question quotes its consent too.
        self.assertIn(prep.PROFILE_QUESTION, consent_entry())
        self.assertIn(prep.PROFILE_QUESTION, readme)
        for text in (readme, labels_entry()):
            self.assertIn(prep.LABELS_CONSENT, text)
            self.assertIn(prep.LABELS_QUESTION, text)


# ---------------------------------------------------------------------------
# position X
# ---------------------------------------------------------------------------


def classify(survey: Path, not_relevant: dict[str, str]) -> dict:
    holder = tempfile.mkdtemp()
    return dc.classify(SURVEY, dc.collect_facts(stata_dir(survey)),
                       Path(holder), ClassificationFake(not_relevant))


class TestTheModelSetsX(SurveyCase):
    with_codes = True

    def test_a_not_relevant_answer_is_x_with_its_reason(self):
        result = classify(self.survey, {"codes.dta": X_REASON})
        rows = {row["dataset"]: row for row in result["rows"]}
        self.assertEqual("X", rows["codes.dta"]["position"])
        self.assertEqual("M", rows["persons.dta"]["position"])
        self.assertEqual("persons.dta", result["master"])
        note = result["notes"][rows["codes.dta"]["note"] - 1]
        self.assertIn(f"It is not relevant to GLD (X): {X_REASON}.", note)
        self.assertEqual([{"dataset": "codes.dta", "reason": X_REASON}],
                         result["not_relevant"])

    def test_the_answer_alone_decides_and_no_word_does(self):
        """codes.dta is classified lookup, a structure word. Relevant, it
        is U; the word never makes it X."""
        result = classify(self.survey, {})
        rows = {row["dataset"]: row["position"] for row in result["rows"]}
        self.assertEqual({"codes.dta": "U", "persons.dta": "M"}, rows)
        result = classify(self.survey, {"persons.dta": X_REASON})
        rows = {row["dataset"]: row["position"] for row in result["rows"]}
        self.assertEqual({"codes.dta": "M", "persons.dta": "X"}, rows)

    def test_an_answer_without_relevance_is_invalid(self):
        good = {"file": "a.dta", "classification": "labor",
                "concepts": ["age"], "note": "People.", "relevant": True,
                "relevance_reason": "A GLD variable can come from it."}
        dc.validate_classification({"datasets": [good]})
        for broken in ({k: v for k, v in good.items() if k != "relevant"},
                       {k: v for k, v in good.items()
                        if k != "relevance_reason"},
                       dict(good, relevant="yes"),
                       dict(good, relevance_reason="  ")):
            with self.subTest(broken=broken), \
                    self.assertRaises(ValueError):
                dc.validate_classification({"datasets": [broken]})
        schema = dc.load_schema()["properties"]["datasets"]["items"]
        self.assertIn("relevant", schema["required"])
        self.assertIn("relevance_reason", schema["required"])

    def test_no_relevant_dataset_means_no_master(self):
        result = classify(self.survey, {"codes.dta": X_REASON,
                                        "persons.dta": X_REASON})
        self.assertIsNone(result["master"])
        self.assertIn(dc.NO_RELEVANT_SENTENCE, result["review_reason"])


class TestXInTheAssembly(SurveyCase):
    with_codes = True

    def assemble(self, not_relevant: dict[str, str], runner=None):
        classification = classify(self.survey, not_relevant)
        out = prep_folder(self.survey)
        reader = key_tools.DatasetReader(stata_dir(self.survey))
        built: list = []

        def make(session):
            made = runner(session) if runner else agent_fakes.GreedySearch(session)
            built.append(made)
            return made

        session = None
        relevant = dc.relevant_datasets(classification, reader.names())
        if relevant:
            session = key_agent.KeySession(reader, relevant)
        with contextlib.redirect_stdout(io.StringIO()):
            result = assembly.run(
                SURVEY, stata_dir(self.survey), out, classification,
                make(session) if session else agent_fakes.Boom(),
                reader=reader, session=session, survey_root=self.survey,
                ui=Quiet())
        return result, built, out

    def test_an_x_dataset_gets_no_key_search_and_is_not_merged(self):
        result, built, out = self.assemble({"codes.dta": X_REASON})
        self.assertEqual(["persons.dta"], built[0].session.datasets)
        self.assertNotIn("codes.dta", built[0].turns[0])
        self.assertEqual(["persons.dta"],
                         [record["dataset"] for record in result["keys"]])
        self.assertEqual([], result["left_out"])
        self.assertEqual([{"dataset": "codes.dta", "reason": X_REASON}],
                         result["not_relevant"])
        self.assertNotIn("codes.dta", [step["input"]
                                       for step in result["steps"]])

    def test_the_plan_and_assembly_do_show_it_with_its_reason(self):
        result, _, out = self.assemble({"codes.dta": X_REASON})
        said = f"codes.dta: not relevant to GLD (X): {X_REASON}."
        row = next(row for row in result["rows"]
                   if row["input"] == "codes.dta")
        self.assertEqual("not relevant (X)", row["operation"])
        self.assertIn(said, result["notes"])
        do_text = (out / assembly.DO_NAME).read_text()
        self.assertIn(f"* {said}", do_text)
        markdown = (out / assembly.MD_NAME).read_text()
        self.assertIn(said, folded(markdown))
        for text in (do_text, markdown, " ".join(result["notes"])):
            self.assertNotIn("codes.dta is left out", text)

    def test_no_relevant_dataset_makes_no_plan_and_calls_no_model(self):
        result, built, out = self.assemble({"codes.dta": X_REASON,
                                            "persons.dta": X_REASON})
        self.assertEqual([], built)
        self.assertEqual("no_plan", result["status"])
        self.assertEqual(dc.NO_RELEVANT_SENTENCE, result["reason"])
        self.assertEqual([], result["keys"])
        self.assertIn("* There is no plan: " + dc.NO_RELEVANT_SENTENCE,
                      (out / assembly.DO_NAME).read_text())

    def test_restore_after_a_typed_yes_makes_it_u(self):
        result, _, out = self.assemble({"codes.dta": X_REASON})
        dc.write_reports(classify(self.survey, {"codes.dta": X_REASON}), out)
        tools = prep_tools.PrepTools(self.survey, prep_dir=out,
                                     stata_dir=stata_dir(self.survey))
        with contextlib.redirect_stdout(io.StringIO()) as panel:
            answer = tools.set_assembly_step("restore", "codes.dta",
                                             key=["region"],
                                             confirm=lambda prompt: "yes")
        self.assertIn("changed:", answer)
        self.assertIn("It becomes U", folded(panel.getvalue()))
        plan = json.loads((out / assembly.JSON_NAME).read_text())
        self.assertEqual([], plan["not_relevant"])
        self.assertIn("codes.dta", [step["input"] for step in plan["steps"]])
        table = json.loads((out / dc.JSON_NAME).read_text())
        rows = {row["dataset"]: row["position"] for row in table["rows"]}
        self.assertEqual("U", rows["codes.dta"])
        self.assertEqual([], table["not_relevant"])

    def test_a_declined_restore_changes_nothing(self):
        _, _, out = self.assemble({"codes.dta": X_REASON})
        dc.write_reports(classify(self.survey, {"codes.dta": X_REASON}), out)
        before = {name: (out / name).read_bytes()
                  for name in (assembly.JSON_NAME, dc.JSON_NAME)}
        tools = prep_tools.PrepTools(self.survey, prep_dir=out,
                                     stata_dir=stata_dir(self.survey))
        with contextlib.redirect_stdout(io.StringIO()):
            answer = tools.set_assembly_step("restore", "codes.dta",
                                             key=["region"],
                                             confirm=lambda prompt: "no")
        self.assertIn("did not confirm", answer)
        for name, content in before.items():
            self.assertEqual(content, (out / name).read_bytes(), name)

    def test_read_assembly_plan_names_the_x_dataset_and_its_reason(self):
        _, _, out = self.assemble({"codes.dta": X_REASON})
        tools = prep_tools.PrepTools(self.survey, prep_dir=out,
                                     stata_dir=stata_dir(self.survey))
        text = tools.read_assembly_plan()
        self.assertIn('"not_relevant"', text)
        self.assertIn(X_REASON, text)


class Quiet:
    """A screen that prints nothing."""

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


class TestXInThePrepRun(SurveyCase):
    with_codes = True

    def test_the_x_dataset_is_left_out_of_the_key_search_and_shown(self):
        adapter = ClassificationFake({"codes.dta": X_REASON})
        run = run_prep(self.survey, ["--no-profile"], adapter=adapter,
                       assemble=True)
        self.assertEqual(0, run["code"], run["screen"])
        runner = run["recorder"].runners[0]
        self.assertEqual(["persons.dta"], runner.session.datasets)
        text = folded(run["screen"])
        self.assertIn(f"It is not relevant to GLD (X): {X_REASON}.", text)
        self.assertIn(f"codes.dta: not relevant to GLD (X): {X_REASON}.",
                      text)
        self.assertIn("1 not relevant to GLD (X)",
                      run["board"]["dataset classification"][2])

    def test_no_relevant_dataset_says_there_is_no_plan(self):
        adapter = ClassificationFake({"codes.dta": X_REASON,
                                      "persons.dta": X_REASON})
        run = run_prep(self.survey, ["--no-profile"], adapter=adapter,
                       assemble=True)
        self.assertEqual([], run["recorder"].runners)
        text = folded(run["screen"])
        self.assertIn("There is no assembly plan: no dataset is relevant to "
                      "GLD", text)
        self.assertIn("none relevant to GLD, so no master",
                      run["board"]["dataset classification"][2])


# ---------------------------------------------------------------------------
# the workbook and the do-file
# ---------------------------------------------------------------------------


class TestTheWorkbookAndTheDoFile(SurveyCase):
    def test_the_workbook_is_in_the_prep_folder_and_takes_the_label(self):
        import openpyxl

        run = run_prep(self.survey, answers=["y", "all", "yes"])
        self.assertEqual(0, run["code"], run["screen"])
        book = workbook_of(self.survey)
        self.assertTrue(book.is_file())
        receipts = list((prep_folder(self.survey) / "varprofile"
                         / "output").glob("*_build.json"))
        self.assertEqual(1, len(receipts))
        self.assertFalse((self.survey / "Work"
                          / "harmonization-readiness").exists())
        loaded = openpyxl.load_workbook(book, read_only=True)
        try:
            rows = loaded["raw_variable_profile"].iter_rows(values_only=True)
            head = list(next(rows))
            found = {row[head.index("variable")]: row for row in rows}
        finally:
            loaded.close()
        wage = found["wage"]
        self.assertEqual(WAGE_LABEL, wage[head.index("variable_label")])
        self.assertEqual("proposed (sure)", wage[head.index("label_source")])
        do_file = prep_folder(self.survey) / "labels" / "variable_labels.do"
        self.assertIn(f'label variable wage "{WAGE_LABEL}"  // proposed (sure)',
                      do_file.read_text())

    def test_a_final_no_writes_neither(self):
        import openpyxl

        run_prep(self.survey, answers=["y", "all", "no"])
        loaded = openpyxl.load_workbook(workbook_of(self.survey),
                                        read_only=True)
        try:
            rows = loaded["raw_variable_profile"].iter_rows(values_only=True)
            head = list(next(rows))
            wage = next(row for row in rows
                        if row[head.index("variable")] == "wage")
        finally:
            loaded.close()
        self.assertIsNone(wage[head.index("variable_label")])
        self.assertFalse((prep_folder(self.survey) / "labels"
                          / "variable_labels.do").exists())


class TestTheAliasNeverShows(unittest.TestCase):
    """The profile through the simulated drive alias: no screen line and
    no file, the insides of the workbooks included, names the alias."""

    def test_the_workbook_and_every_file_name_the_durable_folder(self):
        import zipfile

        import prep_run

        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        root = Path(holder.name).resolve()
        survey = prep_run.build_survey(root / "GLD")
        fake = prep_run.fake_stata(root / "fakes")
        with prep_run.symlink_alias(root) as (mapping, _alias):
            run = prep_run.run_prep(survey, exe=fake, alias_mapping=mapping)
        self.assertEqual(0, run["code"], run["screen"])
        books = list(prep_run.prep_folder(survey).rglob(
            "*_harmonizer_workbook.xlsx"))
        self.assertEqual(1, len(books))
        needle = prep_run.ALIAS_NAME.encode()
        for path in survey.rglob("*"):
            if not path.is_file():
                continue
            self.assertNotIn(needle, path.read_bytes(), str(path))
            if path.suffix == ".xlsx":
                with zipfile.ZipFile(path) as book:
                    for name in book.namelist():
                        self.assertNotIn(needle, book.read(name),
                                         f"{path}!{name}")
        self.assertNotIn(prep_run.ALIAS_NAME, run["screen"])
        self.assertNotIn(prep_run.ALIAS_NAME, run["errors"])


if __name__ == "__main__":
    unittest.main()
