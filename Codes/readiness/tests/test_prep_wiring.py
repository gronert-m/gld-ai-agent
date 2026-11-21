"""The wiring of the one harmonization-prep: doc prep, then data prep.

The owner approved one command on 2026-11-15 (PHASE1-PLAN.md part 2). The
stages of prep_stages.py replace the readiness gate. One typed yes before
DATASETS starts the classification, the key search and the joins. An Enter,
a no or no answer keeps each saved result, and no model call starts. The
readiness record is written at the verdict, and the prep agent question
comes after each verdict.

Each survey, file name and number in these tests is INVENTED. The survey is
the THA fixture of the assembly tests (link_fixtures), with no model and no
network: a fake adapter answers the classification, the scripted greedy
runner of agent_fakes drives the key agent, and the fake Stata of
stata_fakes counts the merges. Each model call goes through a counter, so a
test can say how many model calls a run made.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import prep_run  # noqa: E402

prep = prep_run.prep
import gateway_sign_in  # noqa: E402
import gld_settings  # noqa: E402
import link_fixtures as lf  # noqa: E402
import prep_screen  # noqa: E402
import readiness_blocks  # noqa: E402
import readiness_rule  # noqa: E402
import run_readiness  # noqa: E402

BOX = "billable step: data prep"
NEEDS_YES = prep_screen.NEEDS_DATA_YES


class Counts:
    """The model calls of one run, by step. A step that builds its adapter
    or its runner is a step that starts model calls."""

    def __init__(self) -> None:
        self.classify = 0
        self.adapters = 0
        self.runners = 0
        self.labels = 0
        self.docs = 0

    @property
    def total(self) -> int:
        return (self.classify + self.adapters + self.runners + self.labels
                + self.docs)


class Script:
    """The typed answers of one run. ``shown`` keeps each prompt that was
    read. An answer of None is the end of input."""

    def __init__(self, answers=()) -> None:
        self.answers = list(answers)
        self.shown: list[str] = []

    def __call__(self, shown: str) -> str:
        self.shown.append(shown)
        if not self.answers:
            raise EOFError
        answer = self.answers.pop(0)
        if answer is None:
            raise EOFError
        print(shown + answer)
        return answer


def run_prep(survey: Path, exe: str, *flags: str, answers=(),
             keyboard: bool = True, docs_backend=None, chat=None) -> dict:
    """One run of harmonization-prep on the new order, with each model
    step behind a counter. Returns the screen, the exit code, the counts
    and the prompts that were read."""
    counts = Counts()
    script = Script(answers)

    class CountingAdapter(prep_run.ThaAdapter):
        def classify(self, packet):
            counts.classify += 1
            return super().classify(packet)

    def adapter(which):
        counts.adapters += 1
        return CountingAdapter()

    def runner(*args):
        counts.runners += 1
        return prep_run.greedy_runner(*args)

    def labels(*args, **kwargs):
        # The label fill asks its billable question, then it calls the
        # model. This stand-in asks the same question and counts a yes.
        view = kwargs.get("view")
        approved, _ = view.label_question(1)
        if approved:
            counts.labels += 1

    def doc_review(run, doc_dir, *, free=False):
        counts.docs += 0 if free else 1
        return 0

    launched: list[list[str]] = []
    real_run = subprocess.run

    def child(command, *args, **kwargs):
        # prep.subprocess is the one subprocess module, so data-check and
        # the other free steps run as they are. Only the agent is held.
        if any(str(part).endswith("readiness_chat.py") for part in command):
            launched.append([str(part) for part in command])
            return mock.Mock(returncode=0)
        return real_run(command, *args, **kwargs)

    screen = io.StringIO()
    patches = [
        mock.patch.object(prep, "ensure_dependencies"),
        mock.patch.object(prep, "detect_model_backend", return_value="fake"),
        mock.patch.object(run_readiness, "detect_model_backend",
                          return_value=docs_backend),
        mock.patch.object(prep_run.dc, "build_adapter", side_effect=adapter),
        mock.patch.object(prep_run.key_agent, "build_runner",
                          side_effect=runner),
        mock.patch.object(prep_run.stata_exec, "find_stata_exe",
                          return_value=exe),
        mock.patch.object(prep, "check_and_propose_labels",
                          side_effect=labels),
        mock.patch.object(readiness_blocks, "_doc_review",
                          side_effect=doc_review),
        mock.patch.object(readiness_blocks, "ask_map"),
        mock.patch.object(gateway_sign_in, "has_keyboard",
                          return_value=keyboard),
        mock.patch.object(prep_screen, "read_line", side_effect=script),
        mock.patch.object(prep.ui, "ask",
                          side_effect=lambda prompt: script(prompt)),
        mock.patch.object(prep.subprocess, "run",
                          side_effect=chat or child),
        # The vertical screen. The conftest of this folder gives the long
        # screen to the tests that do not ask for this one.
        mock.patch.dict(os.environ, {"GLD_SCREEN": ""}),
    ]
    command = [str(survey), "--no-install", "--no-short-paths",
               "--sign-in", "desktop", *flags]
    with contextlib.ExitStack() as stack:
        for patch in patches:
            stack.enter_context(patch)
        stack.enter_context(contextlib.redirect_stdout(screen))
        code = prep.main(command)
    return {"code": code, "screen": screen.getvalue(), "counts": counts,
            "prompts": script.shown, "left": script.answers,
            "launched": launched}


def saved_results(survey: Path) -> dict[str, str]:
    """The sha256 of each saved result of data prep: the two reports of
    the classification, the files of the assembly and assembled.dta."""
    folder = prep_run.prep_folder(survey)
    names = [*prep.CLASSIFICATION_OUTPUTS, *prep.ASSEMBLY_OUTPUTS,
             f"{prep.ASSEMBLY_SAVE_FOLDER}/assembled.dta"]
    out = {}
    for name in names:
        path = folder / name
        if path.is_file():
            out[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def block_text(screen: str, label: str) -> str:
    """The lines of one block, from its label to the next rule line."""
    lines = screen.splitlines()
    start = next(index for index, line in enumerate(lines)
                 if line.startswith(label))
    end = next((index for index in range(start + 1, len(lines))
                if set(lines[index].strip()) <= {"-", "="}
                and lines[index].strip()), len(lines))
    return "\n".join(lines[start:end])


class Case(unittest.TestCase):
    """A fresh THA survey in a temporary folder, with a fake Stata."""

    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name).resolve()
        self.survey = prep_run.build_survey(self.root)
        self.exe = prep_run.fake_stata(self.root / "stata")

    def run_prep(self, *flags: str, **kwargs) -> dict:
        return run_prep(self.survey, self.exe, *flags, **kwargs)


# ---------------------------------------------------------------------------
# the one typed yes before the model steps of data prep
# ---------------------------------------------------------------------------


class TestTheYes(Case):

    def test_a_yes_at_the_box_runs_the_three_model_steps(self):
        run = self.run_prep("--no-docs", "--no-profile", "--no-chat",
                            answers=("yes", "1 3"))
        screen = run["screen"]
        self.assertEqual(0, run["code"], screen)
        datasets = block_text(screen, "DATASETS")
        self.assertIn(BOX, datasets)
        self.assertIn("It makes 6 model calls and 92 sends at most.",
                      " ".join(datasets.split()))
        self.assertIn("Type yes to run it (Enter skips): yes", datasets)
        self.assertEqual(1, run["counts"].classify)
        self.assertEqual(1, run["counts"].runners)
        self.assertNotIn(NEEDS_YES, screen)
        self.assertIn("saved assembled.dta", screen)
        self.assertIn("READY for harmonization", screen)
        self.assertTrue(saved_results(self.survey))

    def test_an_enter_at_the_box_makes_no_model_call(self):
        run = self.run_prep("--no-docs", "--no-profile", "--no-chat",
                            answers=("",))
        screen = run["screen"]
        self.assertEqual(0, run["counts"].total, screen)
        self.assertIn("You skipped it. No model call was made.",
                      block_text(screen, "DATASETS"))
        for label in ("KEYS", "ASSEMBLY"):
            block = block_text(screen, label)
            self.assertIn("NOT RUN", block)
            self.assertIn(NEEDS_YES, block)
        self.assertIn("NOT READY for harmonization", screen)
        self.assertIn("The data prep step did not run: you skipped it.",
                      " ".join(screen.split()))
        self.assertEqual({}, saved_results(self.survey))

    def test_a_no_at_the_box_makes_no_model_call(self):
        run = self.run_prep("--no-docs", "--no-profile", "--no-chat",
                            answers=("no",))
        self.assertEqual(0, run["counts"].total, run["screen"])
        self.assertIn("You said no. No model call was made.", run["screen"])
        self.assertIn(NEEDS_YES, block_text(run["screen"], "KEYS"))

    def test_the_two_flags_give_the_yes_and_no_box_shows(self):
        run = self.run_prep("--no-docs", "--no-profile", "--no-chat",
                            "--classify-live", "--assemble-live",
                            answers=("1 3",))
        screen = run["screen"]
        self.assertNotIn(BOX, screen)
        self.assertEqual(1, run["counts"].classify)
        self.assertEqual(1, run["counts"].runners)
        self.assertIn("saved assembled.dta", screen)

    def test_classify_live_alone_gives_the_yes_to_the_classification_only(self):
        run = self.run_prep("--no-docs", "--no-profile", "--no-chat",
                            "--classify-live", answers=("",))
        screen = run["screen"]
        self.assertIn(BOX, screen)
        self.assertEqual(1, run["counts"].classify)
        self.assertEqual(0, run["counts"].runners)
        self.assertIn(NEEDS_YES, block_text(screen, "KEYS"))
        # The classification of this run stays, and no plan of an earlier
        # run stands beside it.
        saved = saved_results(self.survey)
        self.assertIn("dataset-classification.json", saved)
        self.assertNotIn("assembly-plan.json", saved)

    def test_assemble_live_alone_still_asks_for_the_classification(self):
        run = self.run_prep("--no-docs", "--no-profile", "--no-chat",
                            "--assemble-live", answers=("",))
        self.assertIn(BOX, run["screen"])
        self.assertEqual(0, run["counts"].total, run["screen"])

    def test_no_classify_takes_no_box_and_says_its_flag(self):
        run = self.run_prep("--no-docs", "--no-profile", "--no-chat",
                            "--no-classify")
        self.assertNotIn(BOX, run["screen"])
        self.assertEqual(0, run["counts"].total)
        self.assertIn("--no-classify was given",
                      block_text(run["screen"], "DATASETS"))

    def test_back_at_the_box_goes_to_the_step_before(self):
        # The profile question, then back at the box, then the profile
        # question again.
        run = self.run_prep("--no-docs", "--no-chat",
                            answers=("", "back", "", "", ""))
        screen = run["screen"]
        self.assertEqual(2, screen.count("Build the variable profile "
                                         "workbook?"), screen)
        self.assertEqual(0, run["counts"].classify)


class TestTheSavedResults(Case):
    """An Enter at the box on a survey that is ready keeps each saved
    result, byte for byte."""

    def ready(self) -> dict[str, str]:
        first = self.run_prep("--no-docs", "--no-profile", "--no-chat",
                              answers=("yes", "1 3"))
        self.assertIn("saved assembled.dta", first["screen"])
        saved = saved_results(self.survey)
        self.assertIn(f"{prep.ASSEMBLY_SAVE_FOLDER}/assembled.dta", saved)
        self.assertIn("dataset-classification.json", saved)
        self.assertIn("assembly-plan.json", saved)
        return saved

    def test_an_enter_keeps_the_sha256_of_each_saved_result(self):
        before = self.ready()
        run = self.run_prep("--no-docs", "--no-profile", "--no-chat",
                            answers=("",))
        self.assertEqual(before, saved_results(self.survey), run["screen"])
        self.assertEqual(0, run["counts"].total)
        self.assertIn(" ".join(prep_screen.SAVED_KEPT.split()),
                      " ".join(run["screen"].split()))
        # The prep of the earlier run is whole, so harmonization can use
        # it, and the item that asks for a yes does not show.
        self.assertIn("READY for harmonization", run["screen"])
        self.assertNotIn("The data prep step did not run",
                         " ".join(run["screen"].split()))

    def test_a_no_and_no_answer_keep_them_too(self):
        before = self.ready()
        for answers, keyboard in ((("no",), True), ((), False)):
            with self.subTest(answers=answers, keyboard=keyboard):
                self.run_prep("--no-docs", "--no-profile", "--no-chat",
                              answers=answers, keyboard=keyboard)
                self.assertEqual(before, saved_results(self.survey))

    def test_a_yes_writes_the_results_again(self):
        self.ready()
        report = (prep_run.prep_folder(self.survey)
                  / "dataset-classification.json")
        report.write_text("{}", encoding="utf-8")
        run = self.run_prep("--no-docs", "--no-profile", "--no-chat",
                            answers=("yes", "1 3"))
        self.assertNotEqual("{}", report.read_text(encoding="utf-8"),
                            run["screen"])
        self.assertIn("saved assembled.dta", run["screen"])

    def test_the_old_order_still_removes_them_before_the_steps(self):
        # The other direction: --no-stages keeps the order of release 25,
        # where the classification removes the old reports first.
        self.ready()
        report = (prep_run.prep_folder(self.survey)
                  / "dataset-classification.json")
        report.write_text("{}", encoding="utf-8")
        self.run_prep("--no-stages", "--no-profile", "--no-chat",
                      "--force", "--no-classify")
        self.assertFalse(report.exists())


# ---------------------------------------------------------------------------
# a run with no person at the keyboard
# ---------------------------------------------------------------------------


class TestNoKeyboard(Case):

    def test_a_run_with_no_keyboard_makes_no_model_call(self):
        run = self.run_prep(keyboard=False)
        screen = run["screen"]
        self.assertEqual(0, run["counts"].total, screen)
        self.assertIn("NOT READY for harmonization", screen)
        self.assertIn("The data prep step did not run: no person answered.",
                      " ".join(screen.split()))
        self.assertNotIn("AGENT", screen)
        self.assertEqual([], run["launched"])
        self.assertIn("The run got no answer. No model call was made.",
                      block_text(screen, "DATASETS"))

    def test_a_pipe_full_of_yes_is_no_answer_to_a_billable_step(self):
        # A pipe is not a keyboard. The free profile question reads its
        # line, and each billable question reads nothing.
        run = self.run_prep("--no-docs", keyboard=False,
                            answers=["yes"] * 6)
        screen = run["screen"]
        self.assertEqual(0, run["counts"].total, screen)
        self.assertNotIn("Type yes to run it (Enter skips): yes", screen)
        self.assertIn("NOT READY for harmonization", screen)

    def test_the_flags_are_the_consent_with_no_keyboard(self):
        # The other direction: the remote gives --classify-live and
        # --assemble-live with the consent data-prep.
        run = self.run_prep("--no-docs", "--no-profile", "--classify-live",
                            "--assemble-live", keyboard=False)
        self.assertEqual(1, run["counts"].classify, run["screen"])
        self.assertEqual(1, run["counts"].runners)

    def test_the_run_writes_the_readiness_record(self):
        record = (prep_run.readiness_folder(self.survey) / "metadata"
                  / readiness_rule.RECORD_FILENAME)
        self.assertFalse(record.exists())
        self.run_prep(keyboard=False)
        self.assertTrue(record.is_file())

    def test_the_verdict_writes_the_record_again(self):
        # Once after FORMATS, for the data steps, and once at the verdict,
        # after the data steps.
        real = readiness_rule.write_record
        with mock.patch.object(readiness_rule, "write_record",
                               side_effect=real) as written:
            run = self.run_prep("--no-docs", "--no-profile", "--no-chat",
                                answers=("",))
        self.assertEqual(2, written.call_count, run["screen"])


# ---------------------------------------------------------------------------
# the order, the verdict and the agent
# ---------------------------------------------------------------------------


class TestTheOrder(Case):

    def test_doc_prep_then_data_prep_then_the_verdict(self):
        run = self.run_prep("--no-chat", answers=("", "", "1 3"))
        screen = run["screen"]
        labels = ["SIGN-IN", "DOC PREP", "DOCUMENTS", "DATA PREP", "FILES",
                  "FORMATS", "PROFILE", "LABELS", "DATASETS", "KEYS",
                  "ASSEMBLY", "NOT READY for harmonization"]
        places = [screen.find("\n" + label) for label in labels]
        self.assertTrue(all(place >= 0 for place in places),
                        dict(zip(labels, places)))
        self.assertEqual(sorted(places), places, screen)
        self.assertNotIn("READINESS", screen)

    def test_the_title_has_the_two_lines_of_the_new_order(self):
        screen = self.run_prep("--no-docs", "--no-chat",
                               answers=("", ""))["screen"]
        head = screen.split("SIGN-IN")[0]
        for line in prep.NEW_ORDER_LINES:
            self.assertIn(line, head)
        old = run_prep(self.survey, self.exe, "--no-stages", "--force",
                       "--no-chat", "--no-classify", "--no-profile")
        for line in prep.NEW_ORDER_LINES:
            self.assertNotIn(line, old["screen"])

    def test_the_agent_question_comes_after_a_not_ready_verdict(self):
        run = self.run_prep("--no-docs", "--no-profile",
                            answers=("", "yes"))
        screen = run["screen"]
        self.assertIn("NOT READY for harmonization", screen)
        agent = screen.split("NOT READY for harmonization", 1)[1]
        self.assertIn("AGENT       prep agent", agent)
        self.assertEqual(1, len(run["launched"]))
        self.assertIn("--stage", run["launched"][0])
        self.assertEqual("prep", run["launched"][0][
            run["launched"][0].index("--stage") + 1])

    def test_the_agent_question_comes_after_a_ready_verdict(self):
        run = self.run_prep("--no-docs", "--no-profile",
                            answers=("yes", "1 3", ""))
        screen = run["screen"]
        self.assertIn("READY for harmonization", screen)
        self.assertIn("AGENT       prep agent",
                      screen.split("READY for harmonization", 1)[1])
        self.assertEqual([], run["launched"])

    def test_no_chat_asks_no_agent_question(self):
        run = self.run_prep("--no-docs", "--no-profile", "--no-chat",
                            answers=("",))
        self.assertNotIn("AGENT", run["screen"])

    def test_the_agent_text_names_the_way_to_end_the_chat(self):
        lines = prep.prep_agent_lines(self.root)
        self.assertIn("Press Enter in the empty chat box when you are "
                      "done.", lines)
        self.assertNotIn("Type exit in the agent when you are done.", lines)


# ---------------------------------------------------------------------------
# each flag
# ---------------------------------------------------------------------------


class TestTheFlags(Case):

    def add_document(self) -> Path:
        doc = self.survey / lf.THA_MASTER / "Doc"
        doc.mkdir(parents=True, exist_ok=True)
        # An INVENTED document with a name that does not follow the
        # convention, so the doc check has one document to classify.
        (doc / "notes.pdf").write_bytes(b"%PDF-1.4 invented")
        return doc

    def test_no_docs_skips_doc_prep(self):
        self.add_document()
        run = self.run_prep("--no-docs", "--no-chat", answers=("", ""),
                            docs_backend="wb_gateway")
        screen = run["screen"]
        self.assertIn("You gave --no-docs.", block_text(screen, "DOC PREP"))
        self.assertNotIn("\nDOCUMENTS", screen)
        self.assertEqual(0, run["counts"].docs)

    def test_docs_live_is_the_yes_to_the_doc_check(self):
        self.add_document()
        run = self.run_prep("--docs-live", "--no-chat", answers=("", ""),
                            docs_backend="wb_gateway")
        documents = block_text(run["screen"], "DOCUMENTS")
        self.assertIn("You gave --docs-live", documents)
        self.assertNotIn("Type yes to run it", documents)
        self.assertEqual(1, run["counts"].docs)
        # The other direction: with no flag the doc check asks first, and
        # an Enter sends nothing.
        run = self.run_prep("--no-chat", answers=("", "", ""),
                            docs_backend="wb_gateway")
        documents = block_text(run["screen"], "DOCUMENTS")
        self.assertIn("Type yes to run it", documents)
        self.assertEqual(0, run["counts"].docs)

    def test_convert_and_no_convert_reach_formats(self):
        seen = []
        real = readiness_blocks.plan_conversion

        def spy(run):
            seen.append(run.args.convert)
            return real(run)

        with mock.patch.object(readiness_blocks, "plan_conversion",
                               side_effect=spy):
            for flag in ("--convert", "--no-convert", None):
                flags = ("--no-docs", "--no-chat", "--no-profile",
                         "--no-classify", *([flag] if flag else []))
                self.run_prep(*flags)
        self.assertEqual([True, False, None], seen)

    def test_no_convert_converts_nothing(self):
        # An INVENTED .csv with no .dta of its name, so a conversion waits.
        stata = lf.tha_stata_dir(self.survey)
        original = stata.parent / "Original"
        original.mkdir(parents=True, exist_ok=True)
        (original / "extra.csv").write_text("a,b\n1,2\n", encoding="utf-8")
        run = self.run_prep("--no-docs", "--no-chat", "--no-profile",
                            "--no-classify", "--no-convert")
        self.assertNotIn("Type yes to convert", run["screen"])

    def test_force_keeps_an_identical_file(self):
        stata = lf.tha_stata_dir(self.survey)
        copy = stata / "lfs461 copy.dta"
        for flags, stays in ((("--force",), True), ((), False)):
            with self.subTest(flags=flags):
                shutil.copyfile(stata / lf.THA_MASTER_FILE, copy)
                run = self.run_prep("--no-docs", "--no-chat", "--no-profile",
                                    "--no-classify", *flags)
                self.assertEqual(stays, copy.exists(), run["screen"])
                self.assertIn("FORMATS", run["screen"])
                if not stays:
                    self.assertTrue((stata / "Archive" / copy.name).is_file())

    def test_configure_runs_the_setup_and_exits(self):
        with mock.patch.object(gld_settings, "configure") as configure, \
                mock.patch.object(prep, "ensure_dependencies") as setup:
            code = prep.main(["--configure"])
        self.assertEqual(0, code)
        configure.assert_called_once_with()
        setup.assert_not_called()

    def test_a_run_needs_the_survey_folder(self):
        with contextlib.redirect_stderr(io.StringIO()) as errors, \
                self.assertRaises(SystemExit) as stop:
            prep.main([])
        self.assertEqual(2, stop.exception.code)
        self.assertIn("give the survey folder, or run --configure",
                      errors.getvalue())

    def test_no_stages_runs_the_old_order(self):
        run = self.run_prep("--no-stages", "--force", "--no-chat",
                            "--no-profile", "--no-classify")
        screen = run["screen"]
        self.assertIn("READINESS", screen)
        self.assertNotIn("DOC PREP", screen)
        self.assertNotIn("FORMATS", screen)
        self.assertNotIn(BOX, screen)
        # The other direction: with no flag the new order runs.
        screen = self.run_prep("--no-chat", "--no-profile",
                               "--no-classify")["screen"]
        self.assertNotIn("READINESS", screen)
        self.assertIn("DOC PREP", screen)
        self.assertIn("FORMATS", screen)

    def test_no_stages_asks_no_box_before_the_model_steps(self):
        run = self.run_prep("--no-stages", "--force", "--no-chat",
                            "--no-profile", answers=("1 3",))
        self.assertNotIn(BOX, run["screen"])
        self.assertEqual(1, run["counts"].classify, run["screen"])

    def test_the_help_text(self):
        with contextlib.redirect_stdout(io.StringIO()) as out, \
                self.assertRaises(SystemExit) as stop:
            prep.main(["--help"])
        self.assertEqual(0, stop.exception.code)
        text = out.getvalue()
        flat = " ".join(text.split())
        self.assertTrue(text.startswith("usage: harmonization-prep"), text)
        for line in prep.HELP_TEXT.splitlines():
            self.assertIn(line, text)
        for flag in ("--configure", "--no-docs", "--docs-live", "--convert",
                     "--no-convert", "--force", "--no-stages"):
            self.assertIn(f"[{flag}]", flat)
        for words in (
                "keep identical files and possible alternates of one "
                "dataset with no question",
                "run the old order of release 25",
                "run the dataset classification (billable) with no "
                "question. Passing this flag IS the consent",
                "run the ID key search and the joins (model calls are "
                "billable) with no question. Passing this flag IS the "
                "consent"):
            self.assertIn(words, flat)
        for old in ("This is already the default",
                    "Already the default",
                    "run even when data-check or doc-review"):
            self.assertNotIn(old, flat)


class TestTheSignInRule(unittest.TestCase):
    """The doc check of the new order is a model step, so it asks the
    sign-in question too."""

    def args(self, **kw) -> argparse.Namespace:
        return argparse.Namespace(**{
            "profiles_only": False, "chat_only": False, "no_chat": True,
            "classify_live": False, "assemble_live": False,
            "profile_live": False, "labels_live": None, "docs_live": None,
            "no_stages": False, **kw})

    def test_the_doc_check_asks_the_sign_in(self):
        self.assertTrue(prep.asks_sign_in(self.args(), "wb_gateway"))

    def test_no_docs_with_every_step_off_asks_nothing(self):
        self.assertFalse(prep.asks_sign_in(self.args(docs_live=False),
                                           "wb_gateway"))

    def test_the_old_order_has_no_doc_check(self):
        self.assertFalse(prep.asks_sign_in(self.args(no_stages=True),
                                           "wb_gateway"))
        old = argparse.Namespace(profiles_only=False, chat_only=False,
                                 no_chat=True, classify_live=False,
                                 assemble_live=False, profile_live=False,
                                 labels_live=None)
        self.assertFalse(prep.asks_sign_in(old, "wb_gateway"))


class TestTheNoKeyboardReader(unittest.TestCase):
    """The reader of a run with no keyboard: a billable prompt reads
    nothing, and a free prompt reads its line."""

    def test_a_billable_prompt_gets_the_end_of_input(self):
        lines = iter(["yes", "1 3"])
        view = prep_screen.PilotView("XXX_2024_LFS", "/nowhere",
                                     stream=io.StringIO(),
                                     ask=lambda shown: next(lines))
        view.no_keyboard()
        approved, how = view.billable("data prep", ["one", "two", "three"])
        self.assertEqual((False, prep_screen.NO_KEYBOARD), (approved, how))
        self.assertEqual("yes", view.ask("Type what to keep (3 or 1 3):"))


if __name__ == "__main__":
    unittest.main()
