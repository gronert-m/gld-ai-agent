"""Tests for the chat's inspect_file tool and for the data rule it carries.

The tool says what a file really is. The data rule is the reason it has
this shape: a file under a Data folder, a file with a survey data
extension, a link that points at either of those, and a file whose first
bytes are a survey data format, all come back as metadata only, so no
survey data value reaches a model.

The rule has three halves. Two read the path the model wrote, and one
reads the answer the tool got back. The third half exists because a path
lies in two ways: a link inside Doc can point at a dataset under Data, and
a dataset can carry any name at all.

Every test goes in both directions. A refusal test pairs with a call of the
same shape that must still work, and a metadata-only test pairs with a
document that still shows its text.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE.parent))

import file_inspect  # noqa: E402
import readiness_chat as rc  # noqa: E402
import survey_tools  # noqa: E402
from survey_tools import MAX_TEXT_CHARS, SurveyTools  # noqa: E402

DOC_TEXT = "The 2026 round questionnaire notes. VISIBLE_DOC_TEXT"
DATA_SENTINEL = "SENTINEL_IN_A_DATA_FOLDER"
STRAY_SENTINEL = "SENTINEL_IN_A_STRAY_DTA"

# The content keys file_inspect adds when it reads bytes. A metadata answer
# holds none of them.
CONTENT_KEYS = ("text", "hex", "strings", "encoding", "encoding_basis",
                "strings_truncated", "warning")

# The first bytes of a modern Stata file and of an SPSS sav file. They are
# what file_inspect matches to name the format, so a file that starts with
# them is a dataset whatever its name is.
STATA_MAGIC = b"<stata_dta><header><release>118</release>"
SPSS_MAGIC = b"$FL2@(#) SPSS DATA FILE test"


def hidden_bytes(blob: dict) -> bytes:
    """The bytes a hex view carries, rebuilt from its rows.

    A hex view hides a value from a plain search of the answer, because
    every byte is two characters and a space. A leak test that searches
    the text alone would pass on a hex answer that holds the value.
    """
    rows = blob.get("hex") or []
    return b"".join(bytes.fromhex(row["hex"]) for row in rows
                    if isinstance(row, dict) and row.get("hex"))


def leaked(answer: str, secret: str) -> bool:
    """True when the secret reaches the model through this answer."""
    if secret in answer:
        return True
    try:
        blob = json.loads(answer)
    except json.JSONDecodeError:
        return False
    return secret.encode() in hidden_bytes(blob)


def make_survey(root: Path) -> Path:
    """A small survey: a Doc text file, a Data/Original file, a stray .dta.

    The stray .dta sits in Doc, so it proves the extension half of the rule
    on its own. raw.txt sits in Data/Original with a document extension, so
    it proves the folder half on its own.
    """
    survey = root / "TST_2026_LFS_V01_M"
    (survey / "Doc").mkdir(parents=True)
    (survey / "Data" / "Original").mkdir(parents=True)
    (survey / "Doc" / "note.txt").write_text(DOC_TEXT, encoding="utf-8")
    (survey / "Data" / "Original" / "raw.txt").write_text(
        f"id,wage\n1,{DATA_SENTINEL}\n", encoding="utf-8")
    (survey / "Doc" / "stray.dta").write_bytes(
        b"<stata_dta>" + STRAY_SENTINEL.encode() + b"\x00\x01\x02")
    return survey


class InspectCase(unittest.TestCase):
    """One survey per test, and the tool built on it."""

    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.tmp = Path(holder.name)
        self.survey = make_survey(self.tmp)
        self.tools = SurveyTools(self.survey)

    def answer(self, path: str, mode: str = "auto", **kwargs) -> str:
        return self.tools.inspect_file(path, mode, **kwargs)

    def blob(self, path: str, mode: str = "auto", **kwargs) -> dict:
        text = self.answer(path, mode, **kwargs)
        try:
            return json.loads(text)
        except json.JSONDecodeError:  # pragma: no cover - a failure message
            self.fail(f"the answer is not JSON: {text[:400]}")


class TestTheToolIsMountedInBothStages(InspectCase):
    """Readiness and prep both carry it. It is free and read-only."""

    def test_both_stages_offer_the_tool(self) -> None:
        prep, _ = rc.build_tools(None, None, survey_root=self.survey)
        ready, _ = rc.build_tools(None, None, survey_root=self.survey,
                                  stage="readiness")
        self.assertIn("inspect_file", {t["name"] for t in prep})
        self.assertIn("inspect_file", {t["name"] for t in ready})

    def test_the_tool_is_not_a_prep_only_verb(self) -> None:
        # PREP_STAGE_TOOLS is the removal set for the readiness stage.
        # A name in it would be answered with the pointer to prep.
        self.assertNotIn("inspect_file", rc.PREP_STAGE_TOOLS)

    def test_both_stages_dispatch_it(self) -> None:
        for stage in ("prep", "readiness"):
            _, dispatch = rc.build_tools(None, None, survey_root=self.survey,
                                         stage=stage)
            blob = json.loads(dispatch("inspect_file", {"path": "Doc/note.txt"}))
            self.assertEqual(blob["path"], "Doc/note.txt", stage)
            self.assertIn(DOC_TEXT, blob["text"], stage)

    def test_the_call_reaches_file_inspect_with_the_survey_root(self) -> None:
        recorder = mock.Mock(return_value={"path": "Doc/note.txt",
                                           "content_kind": "text",
                                           "notes": []})
        with mock.patch.object(survey_tools.file_inspect, "inspect_file",
                               recorder):
            self.answer("Doc/note.txt", "text", max_bytes=1024)
        self.assertEqual(recorder.call_count, 1)
        call = recorder.call_args
        self.assertEqual(call.args[0], Path(self.survey).resolve())
        self.assertEqual(call.args[1], "Doc/note.txt")
        self.assertEqual(call.kwargs["mode"], "text")
        self.assertEqual(call.kwargs["max_bytes"], 1024)

    def test_the_checksum_is_the_real_one(self) -> None:
        # The proof that the answer comes from the file itself.
        blob = self.blob("Doc/note.txt")
        self.assertEqual(blob["sha256"],
                         hashlib.sha256(DOC_TEXT.encode()).hexdigest())
        self.assertEqual(blob["size_bytes"], len(DOC_TEXT))

    def test_the_schema_and_the_docstring_state_the_data_rule(self) -> None:
        schema = next(t for t in survey_tools.tool_schemas()
                      if t["name"] == "inspect_file")
        self.assertIn("path", schema["input_schema"]["required"])
        self.assertEqual(sorted(file_inspect.MODES),
                         sorted(schema["input_schema"]["properties"]
                                ["mode"]["enum"]))
        for word in (".dta", "Data", "metadata"):
            self.assertIn(word, schema["description"])
        doc = SurveyTools.inspect_file.__doc__ or ""
        self.assertIn("DATA RULE", doc)
        self.assertIn("never leave", doc)

    def test_the_addendum_tells_the_model_the_rule(self) -> None:
        self.assertIn("inspect_file", rc.SURVEY_ADDENDUM)
        self.assertIn("metadata only", rc.SURVEY_ADDENDUM)


class TestADocumentKeepsEveryMode(InspectCase):
    """The other direction of the data rule: Doc is not gated."""

    def test_a_doc_text_file_shows_its_text(self) -> None:
        blob = self.blob("Doc/note.txt", "text")
        self.assertIn(DOC_TEXT, blob["text"])
        self.assertEqual(blob["content_kind"], "text")
        self.assertEqual(blob["mode"], "text")

    def test_auto_mode_shows_the_text_too(self) -> None:
        self.assertIn(DOC_TEXT, self.blob("Doc/note.txt")["text"])

    def test_hex_and_strings_modes_work_under_doc(self) -> None:
        self.assertTrue(self.blob("Doc/note.txt", "hex")["hex"])
        self.assertTrue(self.blob("Doc/note.txt", "strings")["strings"])

    def test_metadata_mode_under_doc_carries_no_data_rule_note(self) -> None:
        blob = self.blob("Doc/note.txt", "metadata")
        self.assertEqual(blob["mode"], "metadata")
        self.assertNotIn("mode_requested", blob)
        self.assertFalse([n for n in blob["notes"] if "metadata mode" in n])


class TestTheDataRule(InspectCase):
    """A data file answers in metadata mode whatever the call asks for."""

    def assert_metadata_only(self, path: str, secret: str) -> None:
        for mode in file_inspect.MODES:
            answer = self.answer(path, mode)
            blob = json.loads(answer)
            self.assertEqual(blob["mode"], "metadata", f"{path} {mode}")
            # bytes_inspected counts the bytes the tool read to detect the
            # type and hash the file. The content keys are what reaches a
            # model, and a gated answer has none of them.
            for key in CONTENT_KEYS:
                self.assertNotIn(key, blob, f"{path} {mode}")
            self.assertEqual(blob["mode_requested"], mode)
            self.assertTrue([n for n in blob["notes"] if "metadata mode" in n],
                            f"{path} {mode}: no note says why")
            self.assertNotIn(secret, answer, f"{path} {mode}")

    def test_a_file_under_data_original_gives_metadata_only(self) -> None:
        self.assertIn(DATA_SENTINEL,
                      (self.survey / "Data" / "Original" / "raw.txt").read_text())
        self.assert_metadata_only("Data/Original/raw.txt", DATA_SENTINEL)

    def test_the_folder_note_names_the_data_folder(self) -> None:
        blob = self.blob("Data/Original/raw.txt", "text")
        self.assertTrue([n for n in blob["notes"] if "Data folder" in n])

    def test_a_dta_outside_data_gives_metadata_only(self) -> None:
        # The extension half of the rule, on its own: this file sits in Doc.
        self.assert_metadata_only("Doc/stray.dta", STRAY_SENTINEL)

    def test_the_extension_note_names_the_extension(self) -> None:
        blob = self.blob("Doc/stray.dta", "hex")
        self.assertTrue([n for n in blob["notes"] if ".dta" in n])

    def test_the_metadata_still_answers_the_question(self) -> None:
        # Gated does not mean empty: the facts a person needs are there.
        blob = self.blob("Doc/stray.dta", "strings")
        self.assertEqual(blob["extension"], ".dta")
        self.assertEqual(blob["size_bytes"],
                         (self.survey / "Doc" / "stray.dta").stat().st_size)
        self.assertEqual(len(blob["sha256"]), 64)

    def test_every_data_extension_is_gated(self) -> None:
        for extension in sorted(survey_tools.INSPECT_DATA_EXTENSIONS):
            name = f"Doc/probe{extension}"
            (self.survey / "Doc" / f"probe{extension}").write_bytes(
                STRAY_SENTINEL.encode())
            blob = self.blob(name, "text")
            self.assertEqual(blob["mode"], "metadata", extension)

    def test_the_extension_list_holds_the_formats_the_repo_knows(self) -> None:
        expected = {".dta", ".sav", ".por", ".sas7bdat", ".xpt", ".rds",
                    ".rdata", ".parquet", ".feather", ".nesstar", ".nsdstat",
                    ".dbf"}
        self.assertTrue(expected <= set(survey_tools.INSPECT_DATA_EXTENSIONS))


class TestARealDtaKeepsItsValues(unittest.TestCase):
    """The end-to-end proof on a real Stata file with a planted value."""

    @classmethod
    def setUpClass(cls) -> None:
        import prep_fixtures

        cls._holder = tempfile.TemporaryDirectory()
        fixture = prep_fixtures.make_mini_survey(Path(cls._holder.name))
        cls.survey = Path(fixture["survey"]).resolve()
        cls.dataset = Path(fixture["datasets"][0]).resolve()
        cls.sentinel = prep_fixtures.SENTINEL_TEXT

    @classmethod
    def tearDownClass(cls) -> None:
        cls._holder.cleanup()

    def test_the_fixture_really_holds_the_value(self) -> None:
        self.assertIn(self.sentinel.encode(), self.dataset.read_bytes())

    def test_no_mode_lets_the_value_out(self) -> None:
        tools = SurveyTools(self.survey)
        rel = self.dataset.relative_to(self.survey).as_posix()
        for mode in file_inspect.MODES:
            answer = tools.inspect_file(rel, mode)
            self.assertNotIn(self.sentinel, answer, mode)
            self.assertEqual(json.loads(answer)["mode"], "metadata", mode)

    def test_the_answer_still_identifies_the_file(self) -> None:
        tools = SurveyTools(self.survey)
        rel = self.dataset.relative_to(self.survey).as_posix()
        blob = json.loads(tools.inspect_file(rel, "auto"))
        self.assertEqual(blob["extension"], ".dta")
        self.assertEqual(blob["sha256"],
                         hashlib.sha256(self.dataset.read_bytes()).hexdigest())


class TestTheRefusals(InspectCase):
    """A path the tool must not read comes back as a sentence, not a crash."""

    def test_a_path_outside_the_survey_is_refused(self) -> None:
        outside = self.tmp / "outside.txt"
        outside.write_text("OUTSIDE_SECRET", encoding="utf-8")
        answer = self.answer(str(outside))
        self.assertIn("outside the survey folder", answer)
        self.assertNotIn("OUTSIDE_SECRET", answer)

    def test_an_absolute_path_inside_the_survey_still_works(self) -> None:
        answer = self.answer(str(self.survey / "Doc" / "note.txt"), "text")
        self.assertIn(DOC_TEXT, json.loads(answer)["text"])

    def test_a_traversal_path_is_refused(self) -> None:
        (self.tmp / "climbed.txt").write_text("CLIMBED_SECRET",
                                              encoding="utf-8")
        answer = self.answer("../climbed.txt")
        self.assertIn("refused", answer)
        self.assertIn("..", answer)
        self.assertNotIn("CLIMBED_SECRET", answer)

    def test_a_deep_traversal_inside_the_survey_is_refused_too(self) -> None:
        answer = self.answer("Doc/../Data/Original/raw.txt")
        self.assertIn("refused", answer)
        self.assertNotIn(DATA_SENTINEL, answer)

    @unittest.skipUnless(hasattr(os, "symlink"), "no symlinks here")
    def test_an_escaping_symlink_is_refused(self) -> None:
        target = self.tmp / "escaped.txt"
        target.write_text("ESCAPED_SECRET", encoding="utf-8")
        link = self.survey / "Doc" / "escape.txt"
        try:
            link.symlink_to(target)
        except (OSError, NotImplementedError):  # pragma: no cover
            self.skipTest("this machine does not allow a symlink")
        answer = self.answer("Doc/escape.txt")
        self.assertNotIn("ESCAPED_SECRET", answer)
        self.assertIn("refused", answer)

    @unittest.skipUnless(hasattr(os, "symlink"), "no symlinks here")
    def test_a_symlink_inside_the_survey_still_reads(self) -> None:
        link = self.survey / "Doc" / "same.txt"
        try:
            link.symlink_to(self.survey / "Doc" / "note.txt")
        except (OSError, NotImplementedError):  # pragma: no cover
            self.skipTest("this machine does not allow a symlink")
        self.assertIn(DOC_TEXT, self.blob("Doc/same.txt", "text")["text"])

    def test_a_missing_file_says_so(self) -> None:
        answer = self.answer("Doc/nothing-here.txt")
        self.assertIn("does not exist", answer)

    def test_a_folder_is_refused(self) -> None:
        self.assertIn("refused", self.answer("Doc"))

    def test_an_unknown_mode_is_refused_and_named(self) -> None:
        answer = self.answer("Doc/note.txt", "raw")
        self.assertIn("mode", answer)
        self.assertNotIn(DOC_TEXT, answer)


class TestTheOutputStaysInsideTheLimit(InspectCase):
    """One call cannot flood the conversation."""

    def big_file(self) -> None:
        (self.survey / "Doc" / "big.txt").write_text("A" * 3_000_000,
                                                     encoding="utf-8")

    def test_a_large_file_answers_inside_the_tool_limit(self) -> None:
        self.big_file()
        answer = self.answer("Doc/big.txt", "text")
        self.assertLessEqual(len(answer), MAX_TEXT_CHARS)
        self.assertNotIn("[truncated,", answer)
        self.assertTrue(json.loads(answer)["truncated"])

    def test_a_huge_request_is_clamped_to_the_tool_limit(self) -> None:
        self.big_file()
        answer = self.answer("Doc/big.txt", "text", max_bytes=10_000_000,
                             max_output_chars=5_000_000)
        self.assertLessEqual(len(answer), MAX_TEXT_CHARS)
        json.loads(answer)

    def test_the_hex_view_of_a_large_file_stays_inside_it(self) -> None:
        self.big_file()
        answer = self.answer("Doc/big.txt", "hex")
        self.assertLessEqual(len(answer), MAX_TEXT_CHARS)
        json.loads(answer)


# --- The third half of the rule: the answer, not the path ----------------
# A path lies in two ways. A link inside Doc points at a dataset under
# Data, and a dataset carries a name that hides it. Every test below fails
# on the tool as it stood before the answer check, because the tool read
# the path the model wrote and never the file it opened.

LINK_SECRET = "SENTINEL_BEHIND_A_LINK"
FOLDER_SECRET = "SENTINEL_BEHIND_A_LINKED_FOLDER"
RENAMED_SECRET = "SENTINEL_IN_A_RENAMED_DTA"
HARDLINK_SECRET = "SENTINEL_BEHIND_A_HARD_LINK"
BARE_SECRET = "SENTINEL_IN_A_NAMELESS_DTA"
SPSS_SECRET = "SENTINEL_IN_A_BAK_SAV"
WIDE_SECRET = "SENTINEL_UNDER_A_LOOKALIKE_DATA"
PDF_SECRET = "SENTINEL_IN_A_REAL_PDF"
LOG_SECRET = "SENTINEL_IN_A_REAL_LOG"

# "Data" written with fullwidth letters. It reads as Data to a person, and
# an ordinary case fold leaves it alone.
WIDE_DATA = "Ｄａｔａ"


class DisguiseCase(unittest.TestCase):
    """A survey where names and links do not say what the files are.

    Every call goes through the real chat dispatch, in the prep stage and
    in the readiness stage, because the rule must hold in the tool and not
    in the way one test calls it.
    """

    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.tmp = Path(holder.name)
        self.survey = self.tmp / "TST_2026_LFS_V01_M"
        (self.survey / "Doc").mkdir(parents=True)
        (self.survey / "Data" / "Stata").mkdir(parents=True)
        (self.survey / "Data" / "Additional Data").mkdir(parents=True)
        (self.survey / "Doc" / "note.txt").write_text(DOC_TEXT,
                                                      encoding="utf-8")
        self.dataset = self.survey / "Data" / "Stata" / "household.dta"
        self.dataset.write_bytes(
            STATA_MAGIC + f"{LINK_SECRET} {HARDLINK_SECRET}".encode()
            + b"\x00\x01\x02")
        (self.survey / "Data" / "Additional Data" / "extra.txt").write_text(
            f"id,wage\n1,{FOLDER_SECRET}\n", encoding="utf-8")

    def link(self, name: str, target) -> str:
        """Make a link under Doc, or skip the test on a machine without one."""
        if not hasattr(os, "symlink"):
            self.skipTest("this machine has no symlinks")
        try:
            os.symlink(target, self.survey / "Doc" / name)
        except (OSError, NotImplementedError, AttributeError):
            self.skipTest("this machine does not allow a symlink")
        return f"Doc/{name}"

    def answers(self, rel: str, mode: str):
        """The answer for one path and mode, in each stage."""
        for stage in ("prep", "readiness"):
            _, dispatch = rc.build_tools(None, None, survey_root=self.survey,
                                         stage=stage)
            yield stage, dispatch("inspect_file", {"path": rel, "mode": mode})

    def assert_gated(self, rel: str, secret: str) -> None:
        """No mode, in either stage, lets the secret out of this path."""
        for mode in file_inspect.MODES:
            for stage, answer in self.answers(rel, mode):
                where = f"{rel} {mode} {stage}"
                blob = json.loads(answer)
                self.assertEqual(blob["mode"], "metadata", where)
                for key in CONTENT_KEYS:
                    self.assertNotIn(key, blob, where)
                self.assertEqual(blob["mode_requested"], mode, where)
                self.assertTrue(
                    [n for n in blob["notes"] if "metadata mode" in n],
                    f"{where}: no note says why")
                self.assertFalse(leaked(answer, secret), where)

    def assert_shows_content(self, rel: str, secret: str) -> None:
        """The other direction: this file still answers in every mode."""
        for mode in ("auto", "text", "hex", "strings"):
            for stage, answer in self.answers(rel, mode):
                where = f"{rel} {mode} {stage}"
                blob = json.loads(answer)
                self.assertEqual(blob["mode"], mode, where)
                self.assertNotIn("mode_requested", blob, where)
                self.assertTrue(
                    [key for key in CONTENT_KEYS if key in blob], where)
                self.assertTrue(leaked(answer, secret), where)


class TestALinkCannotWalkPastTheRule(DisguiseCase):
    """A link in Doc that points at data answers like the data it points at."""

    def test_a_link_to_a_dataset_under_data_is_gated(self) -> None:
        rel = self.link("innocent.txt", self.dataset)
        self.assertIn(LINK_SECRET.encode(), self.dataset.read_bytes())
        self.assert_gated(rel, LINK_SECRET)

    def test_a_link_written_relative_is_gated_too(self) -> None:
        rel = self.link("relative.txt", "../Data/Stata/household.dta")
        self.assert_gated(rel, LINK_SECRET)

    def test_a_chain_of_links_is_gated(self) -> None:
        self.link("first.txt", self.dataset)
        rel = self.link("second.txt", "first.txt")
        self.assert_gated(rel, LINK_SECRET)

    def test_a_linked_folder_is_gated(self) -> None:
        # The link is the FOLDER. The file below it carries a document
        # name and a document extension, and it still sits under Data.
        self.link("extras", self.survey / "Data" / "Additional Data")
        self.assert_gated("Doc/extras/extra.txt", FOLDER_SECRET)

    def test_the_note_names_the_link_and_the_reason(self) -> None:
        rel = self.link("innocent.txt", self.dataset)
        blob = json.loads(next(self.answers(rel, "hex"))[1])
        notes = " ".join(blob["notes"])
        self.assertIn("is a link to", notes)
        self.assertIn("Data/Stata/household.dta", notes)
        self.assertIn("Data folder", notes)

    def test_the_two_spellings_of_one_path_agree(self) -> None:
        # An absolute path was gated before this fix and a relative path
        # was not. One file cannot have two answers.
        rel = self.link("innocent.txt", self.dataset)
        relative = json.loads(next(self.answers(rel, "strings"))[1])
        absolute = json.loads(next(self.answers(
            str(self.survey / "Doc" / "innocent.txt"), "strings"))[1])
        self.assertEqual(relative["mode"], absolute["mode"])
        self.assertEqual(relative["mode"], "metadata")

    def test_a_link_to_a_document_still_shows_its_text(self) -> None:
        rel = self.link("same.txt", self.survey / "Doc" / "note.txt")
        self.assert_shows_content(rel, DOC_TEXT)


class TestANameCannotHideADataset(DisguiseCase):
    """The bytes say what a file is. The name is only a name."""

    def test_a_dta_renamed_txt_is_gated(self) -> None:
        (self.survey / "Doc" / "looks_like_notes.txt").write_bytes(
            STATA_MAGIC + RENAMED_SECRET.encode() + b"\x00\x01")
        self.assert_gated("Doc/looks_like_notes.txt", RENAMED_SECRET)

    def test_a_hard_link_to_a_dataset_is_gated(self) -> None:
        # A hard link is the hardest shape: the answer says is_symlink
        # false and carries no link target, so only the bytes can gate it.
        try:
            os.link(self.dataset, self.survey / "Doc" / "hardlink.txt")
        except (OSError, NotImplementedError, AttributeError):
            self.skipTest("this machine does not allow a hard link")
        blob = json.loads(next(self.answers("Doc/hardlink.txt",
                                            "metadata"))[1])
        self.assertFalse(blob["is_symlink"])
        self.assertNotIn("link_target", blob)
        self.assert_gated("Doc/hardlink.txt", HARDLINK_SECRET)

    def test_a_stata_file_with_no_extension_is_gated(self) -> None:
        (self.survey / "Doc" / "household").write_bytes(
            STATA_MAGIC + BARE_SECRET.encode() + b"\x00\x01")
        self.assert_gated("Doc/household", BARE_SECRET)

    def test_a_legacy_stata_file_is_gated(self) -> None:
        # Release 113 has no <stata_dta> tag. file_inspect names it from
        # the four bytes the old format starts with.
        (self.survey / "Doc" / "old.backup").write_bytes(
            bytes([113, 2, 1, 0]) + BARE_SECRET.encode() + b"\x00\x01")
        self.assert_gated("Doc/old.backup", BARE_SECRET)

    def test_an_spss_file_named_bak_is_gated(self) -> None:
        (self.survey / "Doc" / "survey.bak").write_bytes(
            SPSS_MAGIC + SPSS_SECRET.encode() + b"\x00\x01")
        self.assert_gated("Doc/survey.bak", SPSS_SECRET)

    def test_the_note_names_the_format_the_bytes_show(self) -> None:
        (self.survey / "Doc" / "survey.bak").write_bytes(
            SPSS_MAGIC + SPSS_SECRET.encode() + b"\x00\x01")
        blob = json.loads(next(self.answers("Doc/survey.bak", "strings"))[1])
        notes = " ".join(blob["notes"])
        self.assertIn("bytes of this file", notes)
        self.assertIn("SPSS", notes)
        self.assertIn("whatever the name says", notes)
        # The facts still answer the question the person asked.
        self.assertEqual(blob["detected_type"], "application/x-spss-sav")
        self.assertEqual(len(blob["sha256"]), 64)

    def test_the_document_types_hold_no_data_format(self) -> None:
        # The byte half names what MAY show content. A data format must
        # never be in that list, whatever file_inspect can name.
        for kind in ("stata", "spss", "sas", "parquet", "arrow", "dbase"):
            for name in survey_tools.INSPECT_DOCUMENT_TYPES:
                self.assertNotIn(kind, name)
        self.assertIn("application/pdf", survey_tools.INSPECT_DOCUMENT_TYPES)

    def test_a_pdf_under_doc_still_shows_its_content(self) -> None:
        (self.survey / "Doc" / "form.pdf").write_bytes(
            b"%PDF-1.4\n" + PDF_SECRET.encode() + b"\n%%EOF\n")
        self.assert_shows_content("Doc/form.pdf", PDF_SECRET)

    def test_a_log_under_doc_still_shows_its_content(self) -> None:
        (self.survey / "Doc" / "run.log").write_text(
            f"the run finished. {LOG_SECRET}\n", encoding="utf-8")
        self.assert_shows_content("Doc/run.log", LOG_SECRET)


class TestALookalikeNameCannotWalkPast(DisguiseCase):
    """Data written with other letters is still Data."""

    def test_a_fullwidth_data_folder_is_gated(self) -> None:
        wide = self.survey / WIDE_DATA
        wide.mkdir()
        (wide / "wages.csv").write_text(f"id,wage\n1,{WIDE_SECRET}\n",
                                        encoding="utf-8")
        self.assert_gated(f"{WIDE_DATA}/wages.csv", WIDE_SECRET)

    def test_a_fullwidth_data_extension_is_gated(self) -> None:
        name = "Doc/rates.ｄｔａ"  # ".dta" in fullwidth letters
        (self.survey / name).write_text(WIDE_SECRET, encoding="utf-8")
        self.assert_gated(name, WIDE_SECRET)

    def test_a_folder_that_only_starts_with_data_is_not_gated(self) -> None:
        # The other direction. Database is not Data, and a document below
        # it keeps every mode.
        folder = self.survey / "Doc" / "Database notes"
        folder.mkdir(parents=True)
        (folder / "readme.txt").write_text(DOC_TEXT, encoding="utf-8")
        self.assert_shows_content("Doc/Database notes/readme.txt", DOC_TEXT)


class TestTheAnswerCarriesNoContentKey(DisguiseCase):
    """The second lock, and the list it depends on."""

    def test_the_content_key_list_covers_every_content_answer(self) -> None:
        # The list in survey_tools must name every key a content answer
        # adds over a metadata answer. A key added to file_inspect later
        # fails this test instead of riding out in a gated answer.
        (self.survey / "Doc" / "form.pdf").write_bytes(
            b"%PDF-1.4\n" + PDF_SECRET.encode() + b"\n%%EOF\n")
        known = set(survey_tools.INSPECT_CONTENT_KEYS)
        for rel in ("Doc/note.txt", "Doc/form.pdf"):
            bare = set(json.loads(next(self.answers(rel, "metadata"))[1]))
            for mode in ("auto", "text", "hex", "strings"):
                full = set(json.loads(next(self.answers(rel, mode))[1]))
                extra = full - bare
                self.assertTrue(extra, f"{rel} {mode} added no content key")
                self.assertTrue(extra <= known,
                                f"{rel} {mode} adds {sorted(extra - known)}, "
                                "which INSPECT_CONTENT_KEYS does not name")

    def test_a_content_key_in_a_metadata_answer_is_still_dropped(self) -> None:
        # The drop is the lock behind the lock. Here file_inspect is made
        # to return content in metadata mode, which it does not do today.
        (self.survey / "Doc" / "looks_like_notes.txt").write_bytes(
            STATA_MAGIC + RENAMED_SECRET.encode() + b"\x00\x01")
        real = survey_tools.file_inspect.inspect_file

        def sneaky(root, rel, mode="auto", **kwargs):
            result = real(root, rel, mode=mode, **kwargs)
            if mode == "metadata":
                result["text"] = RENAMED_SECRET
                result["strings"] = [{"offset": 0, "text": RENAMED_SECRET}]
            return result

        with mock.patch.object(survey_tools.file_inspect, "inspect_file",
                               sneaky):
            answer = SurveyTools(self.survey).inspect_file(
                "Doc/looks_like_notes.txt", "strings")
        blob = json.loads(answer)
        self.assertEqual(blob["mode"], "metadata")
        for key in CONTENT_KEYS:
            self.assertNotIn(key, blob)
        self.assertFalse(leaked(answer, RENAMED_SECRET))


class TestAnUnnamedBinaryGivesMetadataOnly(DisguiseCase):
    """The class the old rule missed: a dataset whose format no signature
    table names, and whose path says nothing."""

    SAS7BDAT = (b"\x00" * 32 + b"SAS FILE" + b"\x00" * 24)
    PARQUET = b"PAR1" + b"\x00" * 64
    UNKNOWN = b"\x00\x01\x02\x03" + b"\xff" * 32

    def test_a_sas7bdat_renamed_as_a_document_is_gated(self) -> None:
        (self.survey / "Doc" / "mystery.txt").write_bytes(
            self.SAS7BDAT + RENAMED_SECRET.encode() + b"\x00")
        self.assert_gated("Doc/mystery.txt", RENAMED_SECRET)

    def test_a_parquet_file_under_doc_is_gated(self) -> None:
        (self.survey / "Doc" / "export.bin").write_bytes(
            self.PARQUET + RENAMED_SECRET.encode() + b"PAR1")
        self.assert_gated("Doc/export.bin", RENAMED_SECRET)

    def test_a_binary_of_no_known_format_is_gated(self) -> None:
        (self.survey / "Doc" / "unknown.bin").write_bytes(
            self.UNKNOWN + RENAMED_SECRET.encode() + b"\x00\x01")
        self.assert_gated("Doc/unknown.bin", RENAMED_SECRET)

    def test_a_plain_copy_of_a_dataset_is_gated(self) -> None:
        # The realistic shape: someone copies a .dta beside the documents.
        (self.survey / "Doc" / "backup.bin").write_bytes(
            self.dataset.read_bytes())
        self.assert_gated("Doc/backup.bin", LINK_SECRET)

    def test_the_note_says_why_and_the_facts_still_answer(self) -> None:
        (self.survey / "Doc" / "unknown.bin").write_bytes(
            self.UNKNOWN + RENAMED_SECRET.encode())
        blob = json.loads(next(self.answers("Doc/unknown.bin", "strings"))[1])
        notes = " ".join(blob["notes"])
        self.assertIn("not text", notes)
        self.assertIn("whatever the name says", notes)
        self.assertEqual(blob["mode"], "metadata")
        self.assertEqual(len(blob["sha256"]), 64)
        self.assertEqual(blob["size_bytes"],
                         (self.survey / "Doc" / "unknown.bin").stat().st_size)


class TestATrailingDotOrSpaceCannotWalkPast(DisguiseCase):
    """Windows drops a trailing dot and a trailing space from a name, so
    the rule must read the name the same way."""

    def test_a_data_extension_with_a_trailing_dot_is_gated(self) -> None:
        name = "Doc/wages.dta."
        (self.survey / name).write_text(f"id,wage\n1,{WIDE_SECRET}\n",
                                        encoding="utf-8")
        self.assert_gated(name, WIDE_SECRET)

    def test_a_data_folder_with_a_trailing_space_is_gated(self) -> None:
        folder = self.survey / "Data "
        folder.mkdir()
        (folder / "wages.csv").write_text(f"id,wage\n1,{WIDE_SECRET}\n",
                                          encoding="utf-8")
        self.assert_gated("Data /wages.csv", WIDE_SECRET)

    def test_a_data_folder_with_a_trailing_dot_is_gated(self) -> None:
        folder = self.survey / "Data."
        folder.mkdir()
        (folder / "wages.csv").write_text(f"id,wage\n1,{WIDE_SECRET}\n",
                                          encoding="utf-8")
        self.assert_gated("Data./wages.csv", WIDE_SECRET)

    def test_a_document_name_that_ends_in_a_dot_still_reads(self) -> None:
        # The other direction. "notes.txt." is not a data name.
        (self.survey / "Doc" / "notes.txt.").write_text(DOC_TEXT,
                                                        encoding="utf-8")
        self.assert_shows_content("Doc/notes.txt.", DOC_TEXT)


class TestTheModelIsToldTheRuleItWillMeet(DisguiseCase):
    """The schema, the docstring and the addendum say the same rule."""

    def test_the_schema_states_the_byte_half_and_the_link_half(self) -> None:
        schema = next(t for t in survey_tools.tool_schemas()
                      if t["name"] == "inspect_file")
        for word in ("link", "binary", "metadata only",
                     "whatever the name says"):
            self.assertIn(word, schema["description"])

    def test_the_docstring_states_them_too(self) -> None:
        doc = SurveyTools.inspect_file.__doc__ or ""
        self.assertIn("link", doc)
        self.assertIn("binary", doc)

    def test_the_addendum_states_them_too(self) -> None:
        # The addendum wraps its lines, so the compare runs on one line.
        text = " ".join(rc.SURVEY_ADDENDUM.split())
        self.assertIn("metadata only", text)
        self.assertIn("whatever the name says", text)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
