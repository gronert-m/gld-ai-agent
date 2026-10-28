#!/usr/bin/env python3
"""Tests for the ReadMe writer of the doc check.

Added (2026-10-09, ReadMe writer). The owner, 2026-10-09: "when there is
a missing Readme, can you allow an agent to write it? Like it iwll just ask
me for the classification, data access and additioanl information... the
classification code and classifciation are intertwined anyway..> Then
classification last updated is just the current date... Additional
information will be supplied but its optional".

Each rule is tested in both directions:

  * three answers write exactly the template text with today's date (a
    fixed invented date here); CONFIDENTIAL gives CONF; a skipped text
    writes the label with nothing after it;
  * Enter, a no or a closed keyboard writes nothing; an invalid choice
    asks again; an existing ReadMe is never overwritten;
  * the written file passes readme_answer and the ReadMe check of
    gld_audit, and a missing file still fails both;
  * in run_full the filing goes on in the same run after the write, and
    --no-ask and --live ask nothing.

No model and no network. Every answer and every survey here is invented.
"""
from __future__ import annotations

import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "readiness"))
sys.path.insert(0, str(HERE.parents[1] / "tools"))

import _support  # noqa: E402

_support.ensure_clean_fixtures()

import contracts as contracts_mod  # noqa: E402
import doc_check  # noqa: E402
import intake  # noqa: E402
import run_full  # noqa: E402
import runlog  # noqa: E402
import survey_tools  # noqa: E402
import ui  # noqa: E402

FAKE_DAY = "2031-02-03"
NAME = "Where is this data from - ReadMe.txt"


class FakeLog:
    def __init__(self):
        self.entries = []

    def record(self, kind, **fields):
        self.entries.append({"kind": kind, **fields})

    def of_kind(self, kind):
        return [e for e in self.entries if e["kind"] == kind]


class ScriptedIO:
    """The ReadMe questions with typed answers. EOFError in the script is
    a closed keyboard. A script that runs out fails the test."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.prompts: list[str] = []
        self.lines: list[str] = []

    def line(self, text):
        self.lines.append(text)

    def dim(self, text):
        self.lines.append(text)

    def done(self, text):
        self.lines.append("ok " + text)

    def flag(self, text):
        self.lines.append("flag " + text)

    def ask(self, prompt):
        self.prompts.append(prompt)
        if not self.answers:
            raise AssertionError(f"one question too many: {prompt!r}")
        answer = self.answers.pop(0)
        return None if answer is EOFError else answer


class WriterCase(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.doc = Path(holder.name) / "ZZZ_2030_LFS_V01_M" / "Doc"
        (self.doc / "Questionnaires").mkdir(parents=True)
        self.contracts = contracts_mod.load_contracts()
        self.log = FakeLog()

    @property
    def target(self) -> Path:
        return self.doc / "Technical" / NAME

    def offer(self, *answers):
        io_ = ScriptedIO(*answers)
        wrote = doc_check.offer_readme(self.doc, NAME, io_, self.log,
                                       today=FAKE_DAY)
        self.assertEqual([], io_.answers, "not every answer was asked for")
        return wrote, io_


class TestTheFileText(WriterCase):
    def test_the_name_is_the_protected_name(self):
        self.assertEqual(survey_tools.PROTECTED_FILENAME, NAME)
        self.assertEqual(self.contracts.readme_filename(), NAME)

    def test_three_answers_write_the_template_text(self):
        wrote, _ = self.offer("y", "1", "2",
                              "The files came from an invented page.", "y")
        self.assertTrue(wrote)
        self.assertEqual(
            "Classification: OFFICIAL_USE\n"
            "Classification_code: OUO\n"
            "\n"
            "\n"
            f"Classification_last_updated: {FAKE_DAY}\n"
            "Data access: official website\n"
            "\n"
            "Additional Information:\n"
            "\n"
            "The files came from an invented page.\n",
            self.target.read_bytes().decode("utf-8"))

    def test_confidential_gives_conf(self):
        self.assertTrue(self.offer("y", "2", "1", "", "y")[0])
        text = self.target.read_text(encoding="utf-8")
        self.assertIn("Classification: CONFIDENTIAL\n", text)
        self.assertIn("Classification_code: CONF\n", text)
        self.assertNotIn("OUO", text)
        self.assertIn("Data access: datalibweb\n", text)

    def test_a_skipped_text_writes_the_label_alone(self):
        self.assertTrue(self.offer("y", "1", "3", "", "y")[0])
        text = self.target.read_text(encoding="utf-8")
        self.assertTrue(text.endswith("Data access: other\n\n"
                                      "Additional Information:\n"), text)
        self.assertNotIn("[", text)

    def test_the_placeholders_of_the_template_are_never_written(self):
        template = doc_check.readme_template(NAME)
        self.assertIn("[YYYY-MM-DD]", template)
        text = doc_check.readme_text("OFFICIAL_USE", "other", "x", FAKE_DAY,
                                     template)
        self.assertNotIn("[", text)
        self.assertNotIn("|", text)

    def test_a_template_with_a_missing_field_writes_nothing(self):
        broken = "Classification: CONFIDENTIAL| OFFICIAL_USE\n"
        with self.assertRaises(ValueError):
            doc_check.readme_text("OFFICIAL_USE", "other", "", FAKE_DAY,
                                  broken)
        with mock.patch.object(doc_check, "readme_template",
                               return_value=broken):
            wrote, io_ = self.offer("y", "1", "1", "")
        self.assertFalse(wrote)
        self.assertFalse(self.target.exists())
        self.assertTrue(any("not written" in line for line in io_.lines))

    def test_technical_is_made_when_it_is_missing(self):
        self.assertFalse((self.doc / "Technical").exists())
        self.assertTrue(self.offer("y", "1", "1", "", "y")[0])
        self.assertTrue(self.target.is_file())
        self.assertEqual(1, len(self.log.of_kind("folder_created")))


class TestNothingIsWritten(WriterCase):
    def test_enter_at_the_first_question(self):
        wrote, io_ = self.offer("")
        self.assertFalse(wrote)
        self.assertFalse(self.target.exists())
        self.assertEqual(1, len(io_.prompts))
        [consent] = self.log.of_kind("consent")
        self.assertEqual(("declined", "no"),
                         (consent["outcome"], consent["answer"]))

    def test_any_other_answer_at_the_first_question(self):
        self.assertFalse(self.offer("n")[0])
        self.assertFalse(self.offer("later")[0])
        self.assertFalse(self.target.exists())

    def test_enter_at_write_this_file(self):
        wrote, io_ = self.offer("y", "1", "2", "invented", "")
        self.assertFalse(wrote)
        self.assertFalse(self.target.exists())
        self.assertIn("Write this file? (y / Enter):", io_.prompts[-1])
        self.assertEqual(doc_check.README_WRITE_QUESTION,
                         self.log.of_kind("consent")[-1]["question"])
        self.assertEqual([], self.log.of_kind("provenance_readme_written"))

    def test_a_no_at_write_this_file(self):
        self.assertFalse(self.offer("y", "2", "3", "", "n")[0])
        self.assertFalse(self.target.exists())

    def test_a_closed_keyboard_at_each_question(self):
        for answers in ((EOFError,), ("y", EOFError), ("y", "1", EOFError),
                        ("y", "1", "1", EOFError),
                        ("y", "1", "1", "", EOFError)):
            with self.subTest(answers=answers):
                self.assertFalse(self.offer(*answers)[0])
                self.assertFalse(self.target.exists())

    def test_an_invalid_choice_asks_again(self):
        wrote, io_ = self.offer("y", "3", "", "OFFICIAL_USE", "2", "0",
                                "4", "1", "", "y")
        self.assertTrue(wrote)
        self.assertEqual(4, sum(1 for p in io_.prompts if "1 or 2" in p))
        self.assertEqual(3, sum(1 for p in io_.prompts if "1, 2 or 3" in p))
        self.assertIn("Classification: CONFIDENTIAL\n",
                      self.target.read_text(encoding="utf-8"))

    def test_an_existing_readme_is_never_overwritten(self):
        self.target.parent.mkdir(parents=True)
        self.target.write_text("invented old text\n", encoding="utf-8")
        wrote, io_ = self.offer()
        self.assertFalse(wrote)
        self.assertEqual([], io_.prompts)
        self.assertEqual("invented old text\n", self.target.read_text())
        self.assertIn("already exists", io_.lines[-1])

    def test_a_readme_that_appears_during_the_questions_stays(self):
        def appear():
            self.target.parent.mkdir(parents=True, exist_ok=True)
            self.target.write_text("written by a person\n")
            return "y"

        io_ = ScriptedIO("y", "1", "1", "")
        real_ask = io_.ask

        def ask(prompt):
            if prompt.startswith("Write this file?"):
                io_.prompts.append(prompt)
                return appear()
            return real_ask(prompt)

        io_.ask = ask
        self.assertFalse(doc_check.offer_readme(self.doc, NAME, io_,
                                                self.log, today=FAKE_DAY))
        self.assertEqual("written by a person\n", self.target.read_text())
        [failed] = self.log.of_kind("provenance_readme_written")
        self.assertEqual("failed", failed["outcome"])


class TestTheChecksAcceptTheFile(WriterCase):
    def answer(self):
        manifest = intake.scan(self.doc, NAME, self.contracts)
        return doc_check.readme_answer(manifest, self.contracts)

    def test_readme_answer(self):
        self.assertEqual("MISSING", self.answer().text)
        self.assertTrue(self.offer("y", "1", "2", "", "y")[0])
        self.assertEqual("in Doc/Technical", self.answer().text)

    def test_the_readme_check_of_gld_audit(self):
        import gld_audit  # noqa: PLC0415

        root = self.doc.parents[1]
        base = "ZZZ_2030_LFS"
        survey = root / "GFFS" / "ZZZ" / base
        master = survey / f"{base}_V01_M"
        harmonized = survey / f"{base}_V01_M_V01_A_GLD"
        for folder in (master, harmonized):
            (folder / "Doc" / "Technical").mkdir(parents=True)

        def readme_issues():
            result = gld_audit.run_gld_audit(workspace=root, root="GFFS",
                                             checks=["documentation"])
            return [issue for issue in result["issues"]
                    if issue["code"] == "provenance_readme_count"]

        self.assertEqual(2, len(readme_issues()))
        for folder in (master, harmonized):
            self.assertTrue(doc_check.offer_readme(
                folder / "Doc", NAME, ScriptedIO("y", "2", "1", "", "y"),
                None, today=FAKE_DAY))
        self.assertEqual([], readme_issues())


class TestTheLogSentence(unittest.TestCase):
    def test_the_written_and_the_failed_entries(self):
        said = runlog.sentence({"kind": "provenance_readme_written",
                                "path": "Doc/Technical/x.txt",
                                "classification": "OFFICIAL_USE",
                                "data_access": "other"})
        self.assertEqual("Wrote the provenance ReadMe Doc/Technical/x.txt: "
                         "OFFICIAL_USE, data access other.", said)
        said = runlog.sentence({"kind": "provenance_readme_written",
                                "outcome": "failed",
                                "path": "Doc/Technical/x.txt",
                                "why": "it exists"})
        self.assertIn("Did not write", said)


class TestRunFull(unittest.TestCase):
    """The real CLI on a copy of the clean fixture survey, ReadMe removed."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        ui.force_plain()
        self.doc = _support.copy_clean_survey(self.tmp) / "Doc"
        self.target = self.doc / "Technical" / NAME
        self.target.unlink()

    def run_cli(self, answers, extra=(), screen=""):
        """run_full.main with typed answers. ``screen`` "blocks" is the
        vertical screen of harmonization-readiness."""
        doc_check._BLOCKS.clear()
        self.addCleanup(doc_check._BLOCKS.clear)
        seq = list(answers)
        asked: list[str] = []

        def fake_input(prompt=""):
            asked.append(prompt)
            if not seq:
                raise AssertionError(f"one question too many: {prompt!r}")
            answer = seq.pop(0)
            if answer is EOFError:
                raise EOFError
            return answer

        buf = io.StringIO()
        with mock.patch("builtins.input", fake_input), \
                mock.patch.object(doc_check, "_today",
                                  return_value=FAKE_DAY), \
                mock.patch.dict("os.environ",
                                {doc_check.ENV_SCREEN: screen}), \
                redirect_stdout(buf):
            code = run_full.main([
                "--doc-dir", str(self.doc),
                "--responses", str(_support.CLEAN_RESPONSES),
                "--out", str(self.tmp / "out"), "--run-id", "RMW",
                "--timestamp", "1970-01-01T00:00:00Z", *extra])
        self.assertEqual([], seq, "not every answer was asked for")
        return code, buf.getvalue(), asked

    def log_entries(self):
        path = self.tmp / "out" / "doc_log.jsonl"
        entries = [json.loads(line) for line in path.read_text().splitlines()
                   if line.strip()]
        return [entry for entry in entries if "kind" in entry]

    def test_after_the_write_the_filing_goes_on_in_the_same_run(self):
        # The answers: the ReadMe (yes, OFFICIAL_USE, official website,
        # no text, yes), then the agent (no) and the two renames (yes).
        code, out, asked = self.run_cli(["y", "1", "2", "", "y",
                                         "n", "y", "y"])
        self.assertEqual(0, code, out)
        self.assertTrue(self.target.is_file())
        self.assertIn("Classification_code: OUO\n",
                      self.target.read_text(encoding="utf-8"))
        # CHANGED (2026-10-27, check audit): the note ended "A person writes
        # it. Nothing is filed until it is in Doc/Technical." It says where
        # now, and that the doc check can file the other documents.
        self.assertIn(f"{NAME} does not exist. A person writes it in "
                      "Doc/Technical. The doc check can file the other "
                      "documents without it.", out)
        self.assertIn("ReadMe in Doc/Technical. The filing goes on.", out)
        self.assertIn("Filing (live): 2 file(s) renamed and moved.", out)
        self.assertTrue((self.doc / "Technical"
                         / "GEO_2024_LFS_AR-Main.pdf").is_file())
        kinds = [entry["kind"] for entry in self.log_entries()]
        self.assertIn("provenance_readme_written", kinds)
        self.assertEqual(2, kinds.count("filed"))
        consents = [entry for entry in self.log_entries()
                    if entry["kind"] == "consent"
                    and entry.get("question")
                    == doc_check.README_WRITE_QUESTION]
        self.assertEqual("yes", consents[0]["answer"])
        run = [entry for entry in self.log_entries()
               if entry["kind"] == "run"][-1]
        self.assertNotEqual("BLOCKED", run["state"])

    # CHANGED (2026-10-27, check audit): the test was
    # test_enter_keeps_the_message_and_files_nothing. A missing ReadMe
    # stopped the batch, so Enter at the offer ended the run with nothing
    # filed. The missing ReadMe is a flag now: Enter writes no ReadMe, and
    # the agent offer and the two renames follow. The owner: "checks flag,
    # never block".
    def test_enter_keeps_the_message_and_files_the_rest(self):
        code, out, asked = self.run_cli(["", "n", "y", "y"])
        self.assertFalse(self.target.exists())
        self.assertIn(f"{NAME} does not exist. A person writes it in "
                      "Doc/Technical.", out)
        self.assertIn("not written. The missing ReadMe stays a flag.", out)
        self.assertNotIn("batch halted", out)
        self.assertEqual(4, len(asked))
        self.assertTrue((self.doc / "Technical"
                         / "GEO_2024_LFS_AR-Main.pdf").is_file())

    def test_the_vertical_screen_shows_the_mockup(self):
        # The answers: the ReadMe (yes, CONFIDENTIAL, other, a text, yes),
        # then the agent (Enter) and the two renames (yes).
        code, out, asked = self.run_cli(
            ["y", "2", "3", "Invented text.", "y", "", "y", "y"],
            screen="blocks")
        self.assertEqual(0, code, out)
        # CHANGED (2026-10-27, check audit): the first line was the red
        # line "No ReadMe. Write ... and put it in Doc/Technical." of a
        # block that stopped the filing. The missing ReadMe is a flag line
        # now.
        for said in ("The provenance ReadMe is missing.",
                     "1. Classification", "[2] CONFIDENTIAL   (code CONF)",
                     "2. Data access", "[2] official website",
                     "3. Additional information (optional; Enter skips):",
                     f"Doc/Technical/{NAME} will hold:",
                     "| Classification_code: CONF",
                     f"ok Wrote Doc/Technical/{NAME}",
                     "ok ReadMe in Doc/Technical. The filing goes on."):
            self.assertIn(said, out)
        self.assertTrue(any("Write the ReadMe now? I ask three short "
                            "questions. (y / Enter):" in p for p in asked))
        self.assertTrue(any("Write this file? (y / Enter):" in p
                            for p in asked))
        self.assertTrue((self.doc / "Questionnaires"
                         / "GEO_2024_LFS_Q-Household.pdf").is_file())

    # CHANGED (2026-10-27, check audit): the batch halted on the missing
    # ReadMe, so the closed keyboard met one question. The other questions
    # come now, and a closed keyboard answers each of them with nothing.
    def test_a_closed_keyboard_writes_nothing(self):
        code, out, asked = self.run_cli([EOFError] * 4)
        self.assertFalse(self.target.exists())
        self.assertNotIn("batch halted", out)
        self.assertTrue((self.doc / "GEO_2024_LFS_annual_report.pdf")
                        .is_file())

    def test_no_ask_asks_nothing_and_writes_nothing(self):
        code, out, asked = self.run_cli([], extra=["--no-ask"])
        self.assertEqual([], asked)
        self.assertFalse(self.target.exists())
        self.assertNotIn("Write the ReadMe now?", out)

    def test_live_asks_nothing_and_writes_nothing(self):
        code, out, asked = self.run_cli([], extra=["--live"])
        self.assertEqual([], asked)
        self.assertFalse(self.target.exists())

    def test_a_present_readme_is_not_offered(self):
        self.target.write_text("invented provenance\n", encoding="utf-8")
        code, out, asked = self.run_cli(["n", "y", "y"])
        self.assertFalse(any("Write the ReadMe" in p for p in asked))
        self.assertEqual("invented provenance\n", self.target.read_text())


if __name__ == "__main__":
    unittest.main()
