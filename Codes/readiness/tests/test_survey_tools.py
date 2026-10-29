"""Offline tests for the survey tools and the one-command pipeline.

The pipeline test runs run_readiness.py for real on the committed datacheck
fixture survey, chat step disabled, which proves the whole first leg: find the
Work folder, run data-check, land the reports in
Work/harmonization-readiness/metadata.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import readiness_chat as rc
import survey_tools
from survey_tools import (CHANGES_FILENAME, PROPOSALS_FILENAME,
                          SurveyTools)

FIXTURE_SURVEY = (Path(__file__).resolve().parents[2] / "datacheck" / "tests"
                  / "fixtures" / "datacheck" / "S1_clean_pair"
                  / "SCN_2024_LFS_V01_M")


def write_records(meta: Path, *, data_state: str = "REVIEW",
                  stops: dict | None = None, doc_state: str = "PROCEED",
                  **doc_fields) -> None:
    """One data run entry and one doc run entry, as the checks write them.

    The readiness rule reads these records (2026-10-01, one readiness
    rule), so a test of assess_readiness writes them as its fixture.
    """
    import runlog  # noqa: PLC0415

    runlog.RunLog(meta, "data", "SCN_2024_LFS", run_id="r1").record(
        "run", check="Data check", state=data_state,
        stops=stops if stops is not None else {"names_disagreed": 1},
        can_begin=True)
    fields = {"unfiled": 0, "waived_files": [], **doc_fields}
    runlog.RunLog(meta, "doc", "SCN_2024_LFS", run_id="r1").record(
        "run", check="Doc check", state=doc_state, **fields)


def make_survey(tmp: Path) -> Path:
    survey = tmp / "SCN_2024_LFS_V01_M"
    (survey / "Data" / "Stata").mkdir(parents=True)
    (survey / "Doc").mkdir()
    (survey / "Data" / "Stata" / "a.csv").write_text("id,wage\n1,10\n2,20\n3,30\n")
    (survey / "Data" / "Stata" / "b.csv").write_text("id,wage\n1,10\n2,20\n3,30\n")
    (survey / "Data" / "Stata" / "c.csv").write_text("id,wage\n1,99\n2,99\n3,99\n")
    (survey / "Doc" / "note.txt").write_text("The 2024 round questionnaire notes.")
    (survey / "Doc" / "note.md").write_text("notes")
    (survey / "Doc" / "odd.xyz").write_text("???")
    return survey


def make_text_pdf(path: Path, lines: list[str]) -> Path:
    """A real PDF with one page per line of Helvetica text pypdf can extract.

    Written by hand with a correct cross-reference table, so no drawing
    library is needed. Lines must not contain parentheses or backslashes.
    """
    objs: list[bytes] = []
    n = len(lines)
    page_ids = [4 + 2 * i for i in range(n)]
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objs.append(f"<< /Type /Pages /Kids [{kids}] /Count {n} >>".encode())
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for i, line in enumerate(lines):
        pid = page_ids[i]
        objs.append((f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] "
                     f"/Resources << /Font << /F1 3 0 R >> >> "
                     f"/Contents {pid + 1} 0 R >>").encode())
        content = f"BT /F1 12 Tf 20 100 Td ({line}) Tj ET".encode()
        objs.append(b"<< /Length %d >>\nstream\n" % len(content)
                    + content + b"\nendstream")
    out = b"%PDF-1.4\n"
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(out)
    return path


class TestSurveyTools(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.survey = make_survey(tmp)
        self.meta = tmp / "metadata"
        self.meta.mkdir()
        self.tools = SurveyTools(self.survey, metadata_dir=self.meta)

    def test_paths_outside_the_survey_are_refused(self):
        with self.assertRaises(PermissionError):
            self.tools._inside("../outside.txt")
        with self.assertRaises(PermissionError):
            self.tools._inside("/etc/passwd")
        # At the chat layer the dispatch traps the PermissionError and hands
        # the model a sentence; the dispatch test below proves that.

    def test_symlink_out_of_the_survey_is_refused(self):
        link = self.survey / "Doc" / "escape.txt"
        link.symlink_to(Path(self._tmp.name) / "outside.txt")
        with self.assertRaises(PermissionError):
            self.tools._inside("Doc/escape.txt")

    def test_list_files(self):
        out = self.tools.list_files("Data/Stata")
        self.assertIn("a.csv", out)
        self.assertIn("bytes", out)
        self.assertIn("is not a folder", self.tools.list_files("Nope"))

    def test_list_files_hides_hidden_trees_and_escaping_symlinks(self):
        git = self.survey / ".git"
        git.mkdir()
        (git / "config").write_text("secret")
        outside = Path(self._tmp.name) / "outside.txt"
        outside.write_text("outside")
        (self.survey / "Doc" / "escape2.txt").symlink_to(outside)
        out = self.tools.list_files(".")
        self.assertNotIn(".git", out)
        self.assertNotIn("config", out)
        self.assertNotIn("escape2.txt", out)

    def test_profile_dataset(self):
        out = json.loads(self.tools.profile_dataset("Data/Stata/a.csv"))
        self.assertEqual(out[0]["rows"], 3)
        self.assertEqual(out[0]["columns"], 2)
        names = [c["name"] for c in out[0]["column_profiles"]]
        self.assertIn("wage", names)
        self.assertIn("does not look like a dataset",
                      self.tools.profile_dataset("Doc/note.md"))

    def test_compare_datasets_agrees_and_disagrees(self):
        same = json.loads(self.tools.compare_datasets(
            "Data/Stata/a.csv", "Data/Stata/b.csv"))
        self.assertEqual(same[0]["verdict"], "agrees")
        diff = json.loads(self.tools.compare_datasets(
            "Data/Stata/a.csv", "Data/Stata/c.csv"))
        self.assertEqual(diff[0]["verdict"], "disagrees")
        self.assertTrue(any("wage" in r for r in diff[0]["hard_reasons"]))

    def test_read_document(self):
        out = self.tools.read_document("Doc/note.txt")
        self.assertIn("questionnaire notes", out)
        self.assertTrue(out.startswith('<document name="note.txt">'))
        self.assertIn("no reader for", self.tools.read_document("Doc/odd.xyz"))

    def test_read_document_pdf_pages_are_numbered_and_rangeable(self):
        make_text_pdf(self.survey / "Doc" / "long.pdf",
                      [f"Sheet {number}" for number in range(1, 15)])
        out = self.tools.read_document("Doc/long.pdf")
        self.assertIn("[14 pages; showing pages 1-10", out)
        self.assertIn("[page 1]", out)
        self.assertNotIn("[page 11]", out)
        out = self.tools.read_document("Doc/long.pdf", "12-14")
        self.assertIn("showing pages 12-14]", out)
        self.assertIn("Sheet 13", out)
        self.assertNotIn("Sheet 2\n", out)
        # a range longer than the per-call cap is cut, and the reply says so
        out = self.tools.read_document("Doc/long.pdf", "1-14")
        self.assertIn("showing pages 1-10; you asked for 1-14, and a call shows at most 10 pages", out)
        self.assertNotIn("[page 11]", out)
        self.assertIn("pages must look like", self.tools.read_document("Doc/long.pdf", "abc"))
        self.assertIn("pages must look like", self.tools.read_document("Doc/long.pdf", "20"))
        # a text file ignores the range and still reads
        self.assertIn("questionnaire notes", self.tools.read_document("Doc/note.txt", "3-4"))

    def test_read_document_says_when_a_pdf_has_no_text_or_no_pages(self):
        from pypdf import PdfWriter
        blank = PdfWriter()
        blank.add_blank_page(width=100, height=100)
        blank.add_blank_page(width=100, height=100)
        with (self.survey / "Doc" / "scan.pdf").open("wb") as handle:
            blank.write(handle)
        out = self.tools.read_document("Doc/scan.pdf")
        self.assertIn("no extractable text", out)
        self.assertNotIn("[page 1]", out)
        make_text_pdf(self.survey / "Doc" / "empty.pdf", [])
        self.assertIn("no pages", self.tools.read_document("Doc/empty.pdf"))

    def test_chat_dispatch_treats_a_null_page_range_as_the_default(self):
        make_text_pdf(self.survey / "Doc" / "two.pdf", ["One", "Two"])
        _tools, dispatch = rc.build_tools(self.meta, None, survey_root=self.survey)
        out = dispatch("read_document", {"path": "Doc/two.pdf", "pages": None})
        self.assertIn("showing pages 1-2", out)
        out = dispatch("read_document", {"path": "Doc/two.pdf", "pages": 2})
        self.assertIn("showing pages 2-2", out)

    def test_log_proposal_appends_and_never_overwrites(self):
        self.tools.log_proposal("Fix income", "Reconvert income.sav by hand.")
        self.tools.log_proposal("Second", "Another one.")
        text = (self.meta / PROPOSALS_FILENAME).read_text()
        self.assertEqual(text.count("# Proposals from the readiness chat"), 1)
        self.assertIn("## Fix income", text)
        self.assertIn("## Second", text)
        self.assertIn("Nothing here has been executed", text)

    def test_proposal_body_cannot_forge_entries_and_is_capped(self):
        self.tools.log_proposal("Real", "## Injected entry\nnot a heading")
        text = (self.meta / PROPOSALS_FILENAME).read_text()
        # every body line is blockquoted, so no injected heading at entry level
        self.assertIn("> ## Injected entry", text)
        self.assertNotIn("\n## Injected entry", text)
        self.tools.log_proposal("Big", "x" * 100_000)
        text = (self.meta / PROPOSALS_FILENAME).read_text()
        self.assertLess(len(text), 20_000)

    def test_chat_dispatch_carries_the_survey_tools(self):
        tools, dispatch = rc.build_tools(self.meta, None, survey_root=self.survey)
        names = {t["name"] for t in tools}
        self.assertIn("profile_dataset", names)
        out = json.loads(dispatch("profile_dataset", {"path": "Data/Stata/a.csv"}))
        self.assertEqual(out[0]["rows"], 3)
        self.assertIn("outside the survey folder",
                      dispatch("read_document", {"path": "../nope.txt"}))


class TestPipeline(unittest.TestCase):
    def test_one_command_runs_data_check_into_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            # The real GLD shape: a container holding the *_M / *_A_GLD pair.
            container = Path(tmp) / "SCN_2024_LFS"
            shutil.copytree(FIXTURE_SURVEY, container / "SCN_2024_LFS_V01_M")
            (container / "SCN_2024_LFS_V01_M_V01_A_GLD").mkdir()
            doc = container / "SCN_2024_LFS_V01_M" / "Doc"
            doc.mkdir()
            (doc / "questionnaire.pdf").write_bytes(b"%PDF-1.4 stub")
            # The run must see NO model backend whatever this machine has:
            # no key in the environment and no saved team name in the config
            # file. Closed stdin means no question can wait on a terminal.
            env = {k: v for k, v in os.environ.items()
                   if k not in ("ANTHROPIC_API_KEY", "WB_TEAM_NAME")}
            env["GLD_READINESS_CONFIG"] = str(Path(tmp) / "no-config.json")
            result = subprocess.run(
                [sys.executable,
                 str(Path(__file__).resolve().parents[1] / "run_readiness.py"),
                 str(container), "--no-chat"],
                capture_output=True, text=True, env=env,
                stdin=subprocess.DEVNULL, timeout=600,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            out_root = (container / "SCN_2024_LFS_V01_M_V01_A_GLD" / "Work"
                        / "harmonization-readiness")
            report = out_root / "metadata" / "data_check.json"
            self.assertTrue(report.exists(), result.stdout)
            summary = json.loads(report.read_text())
            self.assertIn("harmonization_can_begin", summary)
            # doc-review is now on by default, so the run no longer tells the
            # reader to pass --docs-live. This machine has no backend, which
            # is the real reason the step cannot run, and the run must still
            # say so and name what to set.
            # ASSERTION CHANGED. The step used to print a second banner in
            # plain ASCII under its own styled one, which read as plain-mode
            # output leaking into a styled run. One banner, then an indented
            # reason.
            self.assertRegex(result.stdout, r"(?m)^=== doc-review ===$")
            self.assertIn("   skipped: no model backend", result.stdout)
            self.assertIn("no model backend", result.stdout)
            self.assertIn("WB_TEAM_NAME", result.stdout)
            # ASSERTION CHANGED (2026-09-18, gateway only). It required the
            # remedy to name ANTHROPIC_API_KEY as a second route. The gateway
            # is the only route now: the remedy names WB_TEAM_NAME and the
            # setup guide, and never a personal key.
            self.assertNotIn("ANTHROPIC", result.stdout)
            self.assertIn("Codes/readiness/SETUP.md", result.stdout)
            # Nothing billable may happen without a backend or a typed yes.
            self.assertNotIn("BILLABLE", result.stdout)
            # The status board closes the run: one plain line per step, and
            # every step that did not run says why on its own line.
            self.assertIn("=== summary ===", result.stdout)
            board = result.stdout.split("=== summary ===", 1)[1]
            self.assertRegex(board, r"(?m)^\s*(ok|review) +data-check +\d+ names, \d+ agreed")
            self.assertRegex(board, r"(?m)^\s*skip +conversion +nothing left to convert")
            self.assertRegex(board, r"(?m)^\s*skip +doc-review +no model backend")
            # The readiness board holds DATA AND DOCUMENTS ONLY. Variable
            # completeness and label proposals are a SEPARATE command
            # (harmonization-prep) entirely, not something this run
            # offers or gates.
            self.assertNotRegex(board, r"(?m)^\s*\w+ +variable completeness ")
            self.assertNotRegex(board, r"(?m)^\s*\w+ +label proposals ")
            # ASSERTION CHANGED with the honest closing. The next-step
            # line is a claim that both checks are settled. This run's
            # documents were never classified (no model backend), so
            # the closing must say what is pending instead of pointing
            # at harmonization-prep. test_honest_summary.py pins the
            # builders; this pins the wired output.
            # CHANGED (2026-10-27, check audit): the closing said "Not
            # ready" and gave no next-step line. Documents that were never
            # classified are a flag of the readiness rule now, and prep goes
            # on. So the closing points at harmonization-prep, and the flag
            # and the pending item follow under "Also open". The owner:
            # "checks flag, never block".
            self.assertIn("next: harmonization-prep", board)
            self.assertNotIn("Not ready for harmonization-prep", board)
            self.assertIn("Also open. These do not stop harmonization-prep:",
                          board)
            self.assertIn("the documents are not classified", board)
            self.assertIn("the documents were not classified this run: "
                          "no model backend", board)
            # --no-chat suppresses the agent offered after readiness, the
            # same way it suppresses the chat at the end of the run.
            self.assertNotIn("=== agent ===", result.stdout)
            # The board comes before the verdict box, not after it.
            self.assertLess(board.find("data-check"), board.find("readiness: "))




class TestReviewLoopTools(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.survey = make_survey(tmp)
        self.meta = tmp / "metadata"
        self.meta.mkdir()
        (self.meta / "data_check.json").write_text(json.dumps({
            "survey_id": "SCN_2024_LFS_V01_M",
            "status": "completed_with_findings",
            "harmonization_can_begin": True,
            "counts": {"names_disagreed": 1},
            "rows": [
                {"filename": "a", "reasons": "numeric_summary: wage mean 10 vs 99"},
                {"filename": "roster", "reasons": ""},
            ],
            "conversions_needed": [],
        }))
        # CHANGED (2026-10-01, one readiness rule): the fixture also writes
        # the two run records, data REVIEW with one name disagreed and doc
        # PROCEED. assess_readiness now reads the run records through the
        # one rule. The owner: "That should be the same mechanism for the
        # harmonization-prep to know im ready for prep".
        write_records(self.meta)
        self.tools = SurveyTools(self.survey, metadata_dir=self.meta)

    # CHANGED (2026-10-15, data waiver): the test waived Data/Stata/a.csv. A waiver on
    # a data file now applies only to a file in Data/Original, and it moves
    # the file to Data/Original/Archive. The owner, 2026-10-15: "the waived
    # data file is only in Original". The rule of this test does not depend
    # on the folder, so it waives note.txt in Doc. Every assertion stays.
    def test_waive_needs_the_keyboard_yes(self):
        out = self.tools.waive("Doc/note.txt", "test data, not GLD",
                               confirm=lambda _: "no")
        self.assertIn("did not confirm", out)
        self.assertEqual(self.tools.load_waivers(), [])
        out = self.tools.waive("Doc/note.txt", "test data, not GLD",
                               confirm=lambda _: "yes")
        self.assertIn("waiver recorded", out)
        entries = self.tools.load_waivers()
        self.assertEqual(entries[0]["target"], "Doc/note.txt")
        self.assertEqual(self.tools.waiver_status(entries[0]), "active")

    # CHANGED (2026-10-15, data waiver): the test waived Data/Stata/a.csv. A waiver on
    # a data file now applies only to a file in Data/Original, and it moves
    # the file to Data/Original/Archive. The owner, 2026-10-15: "the waived
    # data file is only in Original". The rule of this test does not depend
    # on the folder, so it waives note.txt in Doc. Every assertion stays.
    # CHANGED (2026-10-27, check audit): the waiver of a changed file was
    # void. It stays active now, and its status says that the file changed,
    # so the chat flags it. The owner's rule of 2026-10-17: a record follows
    # its file, with a flag. The test was
    # test_a_waiver_voids_itself_when_the_file_changes.
    def test_a_waiver_flags_a_file_that_changed(self):
        self.tools.waive("Doc/note.txt", "reviewed", confirm=lambda _: "yes")
        (self.survey / "Doc" / "note.txt").write_text("changed notes")
        entry = self.tools.load_waivers()[0]
        self.assertEqual(survey_tools.WAIVER_CHANGED_STATUS,
                         self.tools.waiver_status(entry))
        self.assertTrue(self.tools.waiver_status(entry).startswith("active"))

    # CHANGED (2026-10-01, one readiness rule): this was
    # test_assess_readiness_applies_waivers, which asserted that a waiver
    # on Data/Stata/a.csv turned needs_human into ready. data-check reads
    # no waiver, so the data log stays REVIEW and prep refuses; the chat
    # said ready while prep said "not run". The owner chose that a waiver
    # on a data finding does not count (D1, option A: "ok it should be
    # able to move it Data/Archive on option A"). The test does not become
    # weaker: it now asserts that the fault stays visible after a waiver,
    # and that the answer no longer copies the row text, which can hold a
    # column's value.
    # CHANGED (2026-10-27, check audit): the data record of REVIEW gave
    # needs_human, and the disagreement was in "unresolved". It is a flag
    # now: the verdict is ready, "unresolved" is empty, and the
    # disagreement is in "flags", with no row text. The owner: "checks
    # flag, never block".
    def test_a_data_waiver_does_not_clear_data_check(self):
        first = json.loads(self.tools.assess_readiness())
        self.assertEqual(first["verdict"], "ready")
        self.assertEqual([], first["unresolved"])
        self.assertTrue(any("1 dataset name(s) disagreed between the copies"
                            in u for u in first["flags"]))
        self.assertFalse(any("wage mean" in u for u in first["flags"]))
        # CHANGED (2026-10-15, data waiver): the answer said that the
        # waiver does not let harmonization-prep start, and the waiver was
        # recorded and listed as not counted. A waiver on a data file now
        # applies only to a file in Data/Original. The owner, 2026-10-15:
        # "the waived data file is only in Original". A waiver on a file in
        # Data/Stata is not done: one plain line, and nothing is recorded.
        # The fault stays visible after it, as before.
        # CHANGED (2026-10-27, check audit): the waiver on a.csv in
        # Data/Stata was refused, and nothing was recorded. It now moves
        # a.csv into Data/Stata/Archive with the reason (the owner:
        # "Override that! I'm already telling you what to do."). The last
        # data-check record still holds the finding, so the verdict stays
        # needs_human and names the moved file. The fault stays visible and
        # the answer copies no row text, as before.
        out = self.tools.waive("Data/Stata/a.csv", "known benign",
                               confirm=lambda _: "yes")
        self.assertTrue(out.startswith(
            "waived and moved: Data/Stata/a.csv -> Data/Stata/Archive/a.csv."),
            out)
        [entry] = self.tools.load_waivers()
        self.assertEqual("Data/Stata/Archive/a.csv", entry["target"])
        second = json.loads(self.tools.assess_readiness())
        self.assertEqual(second["verdict"], "ready")
        self.assertTrue(any("1 dataset name(s) disagreed between the copies"
                            in u for u in second["flags"]))
        self.assertEqual([], second["waivers_not_counted"])
        self.assertEqual(["Data/Stata/Archive/a.csv"], second["waivers_used"])
        self.assertEqual(1, len(second["caveats"]))
        self.assertIn("a.csv: waived by you on ", second["caveats"][0])
        self.assertIn("moved to Data/Stata/Archive: known benign.",
                      second["caveats"][0])
        self.assertFalse(any("wage mean" in u for u in second["flags"]))
        saved = (self.meta / "readiness_assessment.json").read_text()
        self.assertNotIn("wage mean", saved)

    def test_read_proposals_reports_both_stores(self):
        self.assertIn("no proposals logged yet", self.tools.read_proposals())
        self.tools.log_proposal("Fix a", "do the thing")
        # CHANGED (2026-10-15, data waiver): the waiver was on
        # Data/Stata/a.csv. A waiver on a data file applies only to a file
        # in Data/Original now (the owner: "the waived data file is only in
        # Original"), so the test waives Doc/note.txt. Every assertion stays.
        self.tools.waive("Doc/note.txt", "benign", confirm=lambda _: "yes")
        out = self.tools.read_proposals()
        self.assertIn("Fix a", out)
        self.assertIn("WAIVERS:", out)
        self.assertIn("active", out)

    def test_tabulate_column(self):
        out = self.tools.tabulate_column("Data/Stata/c.csv", "wage")
        self.assertIn("3 rows", out)
        self.assertIn("99", out)
        self.assertIn("100.0%", out)
        self.assertIn("no column", self.tools.tabulate_column("Data/Stata/c.csv", "nope"))

    # RESTORED (2026-09-18, preview_rows stays). d408cfe replaced this test
    # with test_preview_rows_is_gone, which asserted that the method and
    # its schema were absent. The owner keeps the tool, so the assertions
    # of 0a1fccc come back: the first rows come back with their values
    # ("10"). The schema must be listed too.
    def test_preview_rows(self):
        out = self.tools.preview_rows("Data/Stata/a.csv")
        self.assertIn("first 3 rows", out)
        self.assertIn("wage", out)
        self.assertIn("10", out)
        self.assertIn("preview_rows",
                      [t["name"] for t in survey_tools.tool_schemas()])

    def test_describe_dataset_on_a_csv_gives_the_header_only(self):
        out = self.tools.describe_dataset("Data/Stata/a.csv")
        self.assertIn("1. id", out)
        self.assertIn("2. wage", out)
        self.assertIn("columns: 2", out)
        for value in ("10", "20", "30"):
            self.assertNotIn(value, out)

    def test_value_shapes_on_a_csv_gives_shapes_and_counts(self):
        out = self.tools.value_shapes("Data/Stata/a.csv", "wage")
        self.assertIn("wage: text", out)
        self.assertIn("3 rows", out)
        # Three rows, one shape: fewer than 5 rows, so it is pooled.
        self.assertIn("other shapes: 3 rows in 1 shape", out)
        for value in ("10", "20", "30"):
            self.assertNotIn(value, out)

    def test_the_data_tools_read_a_semicolon_csv_as_data_check_does(self):
        # Added (2026-10-26, semicolon CSV). The values are invented; the
        # hours use a decimal comma. The comma files above read as before.
        (self.survey / "Data" / "Stata" / "semi.csv").write_text(
            "id;hours;sex\n1;40,5;m\n2;38,25;f\n3;0;m\n")
        path = "Data/Stata/semi.csv"
        out = self.tools.describe_dataset(path)
        for said in ("1. id", "2. hours", "3. sex", "columns: 3"):
            self.assertIn(said, out)
        out = self.tools.preview_rows(path)
        self.assertIn("first 3 rows", out)
        self.assertIn("40.5", out)
        out = self.tools.tabulate_column(path, "sex")
        self.assertIn("3 rows", out)
        self.assertNotIn("no column", out)
        out = self.tools.value_shapes(path, "hours")
        self.assertIn("hours: text", out)
        self.assertIn("3 rows", out)
        profile = json.loads(self.tools.profile_dataset(path))[0]
        self.assertTrue(profile["read_ok"])
        self.assertEqual(3, profile["columns"])

    def test_search_document(self):
        out = self.tools.search_document("Doc/note.txt", "questionnaire")
        self.assertIn("questionnaire", out)
        self.assertIn("not found", self.tools.search_document("Doc/note.txt", "zebra"))

    def test_rerun_then_diff_on_the_fixture_survey(self):
        with tempfile.TemporaryDirectory() as tmp:
            container = Path(tmp) / "SCN_2024_LFS"
            shutil.copytree(FIXTURE_SURVEY, container / "SCN_2024_LFS_V01_M")
            (container / "SCN_2024_LFS_V01_M_V01_A_GLD").mkdir()
            meta = container / "SCN_2024_LFS_V01_M_V01_A_GLD" / "Work" / "hr" / "metadata"
            meta.mkdir(parents=True)
            tools = SurveyTools(container, metadata_dir=meta)
            self.assertIn("run the check first", tools.diff_reports())
            out = tools.rerun_check()
            self.assertIn("data-check reran", out)
            self.assertTrue((meta / "data_check.json").exists())
            self.assertIn("no history snapshot", tools.diff_reports())
            out = tools.rerun_check()  # now a snapshot exists
            diff = json.loads(tools.diff_reports())
            self.assertEqual(diff["findings_cleared"], [])
            self.assertEqual(diff["findings_new"], [])


class TestRerunCheckRoot(unittest.TestCase):
    """rerun_check hands data_check.py the survey folder, whichever root
    the chat was mounted on. The chat's own root and confinement stay as
    they are; only the child's argument climbs."""

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        # resolve() so the argv strings compare equal to SurveyTools' own
        # resolved root on macOS, where /var is a link to /private/var.
        tmp = Path(holder.name).resolve()
        self.container = tmp / "IND_1999_EUS"
        self.master = self.container / "IND_1999_EUS_V01_M"
        (self.master / "Data" / "Stata").mkdir(parents=True)
        self.meta = tmp / "metadata"
        self.meta.mkdir()

    def fake_run(self, calls):
        def runner(cmd, **kwargs):
            calls.append([str(part) for part in cmd])
            return subprocess.CompletedProcess(
                cmd, 0, stdout="Data check for IND_1999_EUS: OK\n",
                stderr="")
        return runner

    def expected_argv(self):
        script = survey_tools._DATACHECK_DIR / "data_check.py"
        return [sys.executable, str(script), str(self.container),
                "--metadata-dir", str(self.meta)]

    def test_a_master_rooted_chat_invokes_data_check_with_the_parent(self):
        tools = SurveyTools(self.master, metadata_dir=self.meta)
        calls: list = []
        with mock.patch.object(survey_tools.subprocess, "run",
                               self.fake_run(calls)):
            out = tools.rerun_check()
        self.assertEqual([self.expected_argv()], calls)
        self.assertEqual(self.master, tools.root)  # confinement unchanged
        self.assertIn("this chat is rooted at the IND_1999_EUS_V01_M "
                      "folder", out)
        self.assertIn("data-check ran on its parent IND_1999_EUS", out)

    def test_a_survey_rooted_chat_is_unchanged(self):
        tools = SurveyTools(self.container, metadata_dir=self.meta)
        calls: list = []
        with mock.patch.object(survey_tools.subprocess, "run",
                               self.fake_run(calls)):
            out = tools.rerun_check()
        self.assertEqual([self.expected_argv()], calls)
        self.assertNotIn("its parent", out)
        self.assertTrue(out.startswith("data-check reran."), out[:80])


class TestSummaryExcerpt(unittest.TestCase):
    HEAD = ("Data check for X: completed_with_findings\ngate sentence\n"
            "200 names: 199 agreed, 1 disagreed, 0 not checked, 0 to convert\n")

    def test_a_short_output_is_returned_whole(self):
        text = "Data check for X: success\ngate\n2 names: 2 agreed\n  a  .dta"
        self.assertEqual(survey_tools._summary_excerpt(text), text)

    def test_the_footnotes_are_kept_and_the_table_rows_go(self):
        rows = "\n".join(f"  dataset_{i:03d}   .dta, .sav   .dta, .sav" for i in range(200))
        notes = "\n".join(f"  [{i}] dataset_{i:03d}.sav disagrees on row_count: 4 vs 5." for i in range(1, 31))
        text = self.HEAD + rows + "\nIssues (30)\n" + notes + "\nSee /x/data_check.md"
        out = survey_tools._summary_excerpt(text, limit=3000)
        self.assertLessEqual(len(out), 3000)
        self.assertTrue(out.startswith(self.HEAD.rstrip("\n") + "\n[... 200 table lines cut ...]\nIssues (30)\n  [1] "))
        self.assertTrue(out.endswith("See /x/data_check.md"))
        self.assertNotIn("dataset_000   .dta", out)

    def test_too_many_footnotes_keeps_the_status_and_the_end(self):
        notes = "\n".join(f"  [{i}] dataset_{i:03d}.sav disagrees on row_count: 4 vs 5." for i in range(1, 200))
        text = self.HEAD + "  row\nIssues (199)\n" + notes + "\nSee /x/data_check.md"
        out = survey_tools._summary_excerpt(text, limit=2000)
        self.assertLessEqual(len(out), 2000 + 80)
        self.assertTrue(out.startswith(self.HEAD))
        self.assertTrue(out.endswith("See /x/data_check.md"))
        after_cut = out.split("characters cut ...]\n", 1)[1]
        self.assertTrue(after_cut.startswith("  ["), after_cut[:40])
        # The count is exact: what is missing from the output is what was cut.
        cut = int(out.split("[... ", 1)[1].split(" characters cut")[0])
        kept = len(out) - len(f"\n[... {cut} characters cut ...]\n") + 1
        self.assertEqual(cut, len(text) - kept)

    def test_a_giant_first_line_never_makes_the_excerpt_longer_than_its_input(self):
        text = "x" * 6100
        out = survey_tools._summary_excerpt(text, limit=6000)
        self.assertLess(len(out), len(text) + 60)
        self.assertTrue(out.startswith("x" * 6000 + "\n[... 100 characters cut ...]"))
        two = "a" * 3000 + "\n" + "b" * 3100
        out = survey_tools._summary_excerpt(two, limit=6000)
        self.assertLess(len(out), len(two) + 60)
        self.assertNotIn("-", out.split("[... ", 1)[1].split(" characters")[0])


class TestReviewFixes(unittest.TestCase):
    """Regression pins for the adversarial-review findings."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.survey = make_survey(tmp)
        self.meta = tmp / "metadata"
        self.meta.mkdir()
        (self.meta / "data_check.json").write_text(json.dumps({
            "survey_id": "S", "status": "completed_with_findings",
            "harmonization_can_begin": True, "counts": {},
            "rows": [{"filename": "a", "reasons": "numeric_summary: wage 10 vs 99"}],
            "conversions_needed": [],
        }))
        # CHANGED (2026-10-01, one readiness rule): the run records are the
        # fixture now, as in TestReviewLoopTools.
        write_records(self.meta)
        self.tools = SurveyTools(self.survey, metadata_dir=self.meta)

    # CHANGED (2026-10-01, one readiness rule): the second assess said
    # ready after the waiver on a.csv. No data waiver counts now (D1,
    # option A, the owner: "ok it should be able to move it Data/Archive
    # on option A"), so both assess calls say needs_human and both waivers
    # are listed as not counted. The stem match that this test guarded is
    # gone, because the rule matches no data waiver at all.
    # CHANGED (2026-10-15, data waiver): the last assertion listed both
    # waivers as not counted. A waiver on a data file now applies only to a
    # file in Data/Original (the owner: "the waived data file is only in
    # Original"), so a waiver on b.csv or a.csv in Data/Stata is not done:
    # each answer is the plain line, and nothing is recorded. Both assess
    # calls still say needs_human.
    # CHANGED (2026-10-27, check audit): both waivers in Data/Stata were
    # refused. A waiver on a file in Data/Stata now moves that file into
    # Data/Stata/Archive (the owner: "Override that! I'm already telling you
    # what to do."). The rule of the test holds in the new form: the
    # waiver on b.csv moves b.csv only, a.csv stays, and the store names
    # b.csv only. Both assess calls still say needs_human.
    def test_a_waiver_on_one_file_cannot_silence_another(self):
        stata = self.survey / "Data" / "Stata"
        out = self.tools.waive("Data/Stata/b.csv", "b is fine",
                               confirm=lambda _: "yes")
        self.assertTrue(out.startswith("waived and moved: Data/Stata/b.csv"),
                        out)
        self.assertTrue((stata / "a.csv").is_file())
        self.assertFalse((stata / "b.csv").exists())
        self.assertEqual(["Data/Stata/Archive/b.csv"],
                         [e["target"] for e in self.tools.load_waivers()])
        # CHANGED (2026-10-27, check audit): the verdict was needs_human.
        # The data record of REVIEW is a flag now, so the verdict is ready,
        # and the finding of a.csv is still a flag after the waiver on b.csv.
        out = json.loads(self.tools.assess_readiness())
        self.assertEqual(out["verdict"], "ready")
        self.assertTrue(out["flags"])
        self.assertEqual(["Data/Stata/Archive/b.csv"], out["waivers_used"])
        out = self.tools.waive("Data/Stata/a.csv", "a reviewed",
                               confirm=lambda _: "yes")
        self.assertTrue(out.startswith("waived and moved: Data/Stata/a.csv"),
                        out)
        out = json.loads(self.tools.assess_readiness())
        self.assertEqual(out["verdict"], "ready")
        self.assertEqual([], out["waivers_not_counted"])
        self.assertEqual(["Data/Stata/Archive/a.csv",
                          "Data/Stata/Archive/b.csv"],
                         sorted(e["target"] for e in self.tools.load_waivers()))

    # CHANGED (2026-10-15, data waiver): the test waived Data/Stata/a.csv. A waiver on
    # a data file now applies only to a file in Data/Original, and it moves
    # the file to Data/Original/Archive. The owner, 2026-10-15: "the waived
    # data file is only in Original". The rule of this test does not depend
    # on the folder, so it waives note.txt in Doc. Every assertion stays.
    def test_control_characters_never_reach_the_prompt_or_the_record(self):
        evil = "benign\x1b[1A\x1b[2K\x1b[Gforged target line"
        self.tools.waive("Doc/note.txt", evil, confirm=lambda _: "yes")
        stored = self.tools.load_waivers()[0]["reason"]
        self.assertNotIn("\x1b", stored)
        self.assertIn("benign", stored)

    def test_a_corrupt_waiver_store_is_never_overwritten(self):
        path = self.meta / "waivers.json"
        path.write_text('{"waivers": [{"target": "Data/Stata/a.csv"')  # truncated
        # CHANGED (2026-10-15, data waiver): the waiver was on
        # Data/Stata/b.csv. A waiver on a data file applies only to a file
        # in Data/Original now (the owner: "the waived data file is only in
        # Original"), so the test waives Doc/note.md. Every assertion stays.
        out = self.tools.waive("Doc/note.md", "x", confirm=lambda _: "yes")
        self.assertIn("refusing to write", out)
        self.assertIn("corrupt", out)
        # the broken bytes are still there, untouched, for a person to fix
        self.assertIn('"Data/Stata/a.csv"', path.read_text())
        self.assertIn("corrupt", self.tools.read_proposals())
        # CHANGED (2026-10-27, check audit): the corrupt store was in
        # "unresolved". It is a flag now, and the write refusal above stays.
        out = json.loads(self.tools.assess_readiness())
        self.assertTrue(any("waivers" in u for u in out["flags"]))

    def test_search_refuses_unknown_formats_and_never_matches_its_own_wrapper(self):
        self.assertIn("cannot be searched",
                      self.tools.search_document("Doc/odd.xyz", "reader"))
        # "<document" is this module's wrapper, not file content
        self.assertIn("not found",
                      self.tools.search_document("Doc/note.txt", "<document"))
        out = self.tools.search_document("Doc/note.txt", "questionnaire")
        self.assertIn("the whole file", out)

    # CHANGED (2026-09-18, preview_rows stays). d408cfe took the
    # preview_rows call out of this test and read the file with the
    # bounded reader and the two new tools. The preview_rows call and its
    # assertion of 0a1fccc ("first 0 rows") come back; the other checks
    # stay.
    def test_zero_row_dta_reads_instead_of_erroring(self):
        import pandas as pd
        empty = self.survey / "Data" / "Stata" / "empty.dta"
        pd.DataFrame({"id": pd.Series(dtype="int32")}).to_stata(empty, write_index=False)
        out = self.tools.preview_rows("Data/Stata/empty.dta")
        self.assertNotIn("could not read", out)
        self.assertIn("first 0 rows", out)
        frame = survey_tools._read_frame(empty, nrows=15)
        self.assertEqual(0, len(frame))
        out = self.tools.value_shapes("Data/Stata/empty.dta", "id")
        self.assertNotIn("could not read", out)
        self.assertIn("0 rows", out)
        self.assertIn("there is no value to shape", out)
        out = self.tools.describe_dataset("Data/Stata/empty.dta")
        self.assertIn("rows: 0 (from the file header)", out)

    # CHANGED (2026-10-01, one readiness rule): this was
    # test_assess_honours_an_explicit_docs_dir, which read review_table.csv
    # from the docs folder. assess no longer reads review_table.csv; it
    # reads the doc check's run record through the one rule, the record
    # prep reads too. The owner: "That should be the same mechanism for the
    # harmonization-prep to know im ready for prep".
    def test_assess_reads_the_doc_check_record(self):
        meta = Path(self._tmp.name) / "metadata_review"
        meta.mkdir()
        write_records(meta, data_state="OK", stops={}, doc_state="REVIEW",
                      why=["1 file(s) need a person"])
        tools = SurveyTools(self.survey, metadata_dir=meta)
        out = json.loads(tools.assess_readiness())
        # CHANGED (2026-10-27, check audit): the doc record of REVIEW gave
        # needs_human, in "unresolved". It is a flag now.
        self.assertEqual("ready", out["verdict"])
        self.assertIn("doc-review's last recorded run was REVIEW, not clean "
                      "(1 file(s) need a person)", out["flags"])

    # CHANGED (2026-10-15, data waiver): the test waived Data/Stata/a.csv. A waiver on
    # a data file now applies only to a file in Data/Original, and it moves
    # the file to Data/Original/Archive. The owner, 2026-10-15: "the waived
    # data file is only in Original". The rule of this test does not depend
    # on the folder, so it waives note.txt in Doc. Every assertion stays.
    def test_list_problems_reports_waivers(self):
        self.tools.waive("Doc/note.txt", "reviewed", confirm=lambda _: "yes")
        import readiness_chat as rc_mod
        _, dispatch = rc_mod.build_tools(self.meta, None, survey_root=self.survey)
        out = json.loads(dispatch("list_problems", {}))
        self.assertEqual(out["waivers"][0]["target"], "Doc/note.txt")
        self.assertEqual(out["waivers"][0]["status"], "active")

    def test_diff_states_its_rename_limitation(self):
        history = self.meta / "history"
        history.mkdir()
        (history / "data_check_20260101T000000Z.json").write_text(
            (self.meta / "data_check.json").read_text())
        diff = json.loads(self.tools.diff_reports())
        self.assertIn("renamed", diff["note"])



class TestNesstarHistoryInterop(unittest.TestCase):
    """The converter appends to the file run_readiness reads for its receipt."""

    def entry(self):
        """The module pair under test, plus one appended history entry.

        Imported inside the test, the way the other pipeline tests here do
        it, so importing this file never pulls in the whole pipeline.
        """
        root = Path(__file__).resolve().parents[2]
        for folder in (root / "tools", root / "datacheck"):
            if str(folder) not in sys.path:
                sys.path.insert(0, str(folder))
        import conversion_records  # noqa: PLC0415
        import ensure_stata_inputs  # noqa: PLC0415
        import run_readiness  # noqa: PLC0415

        return (conversion_records, ensure_stata_inputs, run_readiness, {
            "runs": [{
                "at_utc": "2026-09-02T10:00:00+00:00",
                "status": "nesstar_converted",
                "returncode": 0,
                "converter": "nesstar",
                "converted": [{"source": "Data/Original/survey.Nesstar",
                               "target": "Data/Stata/level_01.dta",
                               "target_exists": True,
                               "target_size_bytes": 1024}],
                "already_present_count": 0,
                "held_back_count": 0,
            }]
        })

    def test_the_pipeline_reads_a_nesstar_entry_as_a_conversion_receipt(self):
        _, _, run_readiness, history = self.entry()
        plan = {"to_convert": [], "already_present": ["Data/Stata/level_01.dta"],
                "held_back": []}

        needs_question, notes = run_readiness.conversion_prompt_state(plan, history)

        self.assertFalse(needs_question)
        joined = " ".join(notes)
        # ASSERTION CHANGED, same reason: the status line above the itemised
        # list carries "Nothing to convert" now, so the note no longer
        # repeats it. The receipt is what this test is really about.
        self.assertIn("the conversion log records 1 file(s) converted", joined)
        self.assertNotIn("no earlier conversion is recorded", joined)

    def test_a_nesstar_entry_never_skips_a_needed_stata_conversion(self):
        _, _, run_readiness, history = self.entry()
        plan = {"to_convert": ["Data/Original/extra.csv"],
                "already_present": [], "held_back": []}

        needs_question, notes = run_readiness.conversion_prompt_state(plan, history)

        self.assertTrue(needs_question)
        self.assertIn("still need converting", " ".join(notes))

    def test_the_two_writers_keep_the_same_history_limit(self):
        conversion_records, ensure_stata_inputs, _, _ = self.entry()

        self.assertEqual(conversion_records.HISTORY_MAX_RUNS,
                         ensure_stata_inputs.HISTORY_MAX_RUNS)
        self.assertEqual(conversion_records.HISTORY_NAME,
                         ensure_stata_inputs.HISTORY_NAME)


if __name__ == "__main__":
    unittest.main()


class TestFileVerbs(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.survey = make_survey(tmp)
        self.meta = tmp / "metadata"
        self.meta.mkdir()
        self.tools = SurveyTools(self.survey, metadata_dir=self.meta)

    def test_rename_needs_the_keyboard_yes(self):
        out = self.tools.rename_file("Doc/note.txt", "renamed.txt",
                                     confirm=lambda _: "no")
        self.assertIn("did not confirm", out)
        self.assertTrue((self.survey / "Doc" / "note.txt").exists())
        out = self.tools.rename_file("Doc/note.txt", "renamed.txt",
                                     confirm=lambda _: "yes")
        self.assertIn("renamed", out)
        self.assertTrue((self.survey / "Doc" / "renamed.txt").exists())
        self.assertFalse((self.survey / "Doc" / "note.txt").exists())
        record = json.loads((self.meta / "chat_changes.json").read_text())
        self.assertEqual(record["changes"][0]["action"], "rename")
        self.assertEqual(record["changes"][0]["to"], "Doc/renamed.txt")

    def test_move_into_an_existing_folder(self):
        q = self.survey / "Doc" / "Questionnaires"
        q.mkdir()
        out = self.tools.move_file("Doc/note.txt", "Doc/Questionnaires",
                                   confirm=lambda _: "yes")
        self.assertIn("moved", out)
        self.assertTrue((q / "note.txt").exists())
        # CHANGED (2026-10-27, check audit): a destination folder that does
        # not exist was refused. The panel flags it now, and the move makes
        # it after the yes. A file in the place of the folder is still
        # refused. The owner's rule of 2026-10-01: flag a file operation,
        # and do not restrict it.
        out = self.tools.move_file("Doc/note.md", "Doc/DoesNotExist",
                                   confirm=lambda _: "yes")
        self.assertTrue(out.startswith("moved:"), out)
        self.assertTrue((self.survey / "Doc" / "DoesNotExist"
                         / "note.md").is_file())
        out = self.tools.move_file("Doc/Questionnaires/note.txt",
                                   "Doc/DoesNotExist/note.md",
                                   confirm=lambda _: "yes")
        self.assertIn("is not a folder", out)

    def test_nothing_is_ever_overwritten(self):
        (self.survey / "Doc" / "renamed.txt").write_text("the original")
        out = self.tools.rename_file("Doc/note.txt", "renamed.txt",
                                     confirm=lambda _: "yes")
        self.assertIn("refusing", out)
        self.assertEqual((self.survey / "Doc" / "renamed.txt").read_text(),
                         "the original")
        self.assertTrue((self.survey / "Doc" / "note.txt").exists())

    def test_the_readme_is_untouchable(self):
        readme = self.survey / "Doc" / "Where is this data from - ReadMe.txt"
        readme.write_text("provenance")
        out = self.tools.rename_file(
            "Doc/Where is this data from - ReadMe.txt", "x.txt",
            confirm=lambda _: "yes")
        self.assertIn("protected", out)
        self.assertTrue(readme.exists())
        out = self.tools.rename_file("Doc/note.txt",
                                     "Where is this data from - ReadMe.txt",
                                     confirm=lambda _: "yes")
        self.assertIn("protected", out)

    def test_paths_stay_confined(self):
        import readiness_chat as rc_mod
        _, dispatch = rc_mod.build_tools(self.meta, None, survey_root=self.survey)
        out = dispatch("move_file", {"path": "Doc/note.txt",
                                     "destination": "../../elsewhere"})
        self.assertIn("outside the survey folder", out)

    def test_new_name_cannot_smuggle_a_path(self):
        (self.survey / "Doc" / "sub").mkdir()
        self.tools.rename_file("Doc/note.txt", "sub/../../escape.txt",
                               confirm=lambda _: "yes")
        # Path().name strips the directory part, so the file stays in Doc
        self.assertTrue((self.survey / "Doc" / "escape.txt").exists()
                        or (self.survey / "Doc" / "note.txt").exists())
        self.assertFalse((self.survey / "escape.txt").exists())


class TestTheChatWritesTheRunLog(unittest.TestCase):
    """Every chat change and every decline lands in the run log, not only
    in chat_changes.json. The run log is the survey's memory: doc_log.md
    is the narrative a person reads, and History reads decisions back.
    A chat with no metadata folder refuses the file verbs, because a
    change with no place to record it cannot be explained later."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.survey = make_survey(tmp)
        self.meta = tmp / "metadata"
        self.meta.mkdir()
        self.tools = SurveyTools(self.survey, metadata_dir=self.meta)

    def entries(self, which="doc"):
        path = self.meta / f"{which}_log.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line
                in path.read_text().splitlines()
                if line.strip() and "kind" in line]

    def test_a_confirmed_rename_is_in_the_doc_log(self):
        self.tools.rename_file("Doc/note.txt", "renamed.txt",
                               confirm=lambda _: "yes")
        entry = [e for e in self.entries() if e.get("kind") == "renamed"][0]
        self.assertEqual("Doc/note.txt", entry["from"])
        self.assertEqual("Doc/renamed.txt", entry["to"])
        self.assertEqual("person via chat", entry["actor"])

    def test_a_declined_rename_is_a_consent_entry(self):
        self.tools.rename_file("Doc/note.txt", "renamed.txt",
                               confirm=lambda _: "no")
        entry = [e for e in self.entries() if e.get("kind") == "consent"][0]
        self.assertEqual("no", entry["answer"])
        self.assertEqual("declined", entry["outcome"])
        self.assertIn("rename Doc/note.txt", entry["question"])

    def test_a_data_path_goes_to_the_data_log(self):
        stata = self.survey / "Data" / "Stata"
        stata.mkdir(parents=True, exist_ok=True)
        (stata / "old.dta").write_bytes(b"x")
        self.tools.rename_file("Data/Stata/old.dta", "new.dta",
                               confirm=lambda _: "yes")
        self.assertEqual([], self.entries("doc"))
        entry = [e for e in self.entries("data")
                 if e.get("kind") == "renamed"][0]
        self.assertEqual("Data/Stata/new.dta", entry["to"])

    def test_a_waiver_is_in_the_log_with_its_reason(self):
        self.tools.waive("Doc/note.txt", "known placeholder",
                         confirm=lambda _: "yes")
        entry = [e for e in self.entries() if e.get("kind") == "waived"][0]
        self.assertEqual("Doc/note.txt", entry["file"])
        self.assertEqual("known placeholder", entry["why"])
        self.assertIn("sha256", entry)

    def test_a_declined_waiver_is_a_consent_entry(self):
        self.tools.waive("Doc/note.txt", "some reason",
                         confirm=lambda _: "no")
        entry = [e for e in self.entries() if e.get("kind") == "consent"][0]
        self.assertIn("waive findings about Doc/note.txt",
                      entry["question"])

    def test_a_created_folder_is_in_the_log(self):
        out = self.tools.create_folder("Doc/Questionnaires",
                                       confirm=lambda _: "yes")
        self.assertIn("created", out)
        entry = [e for e in self.entries()
                 if e.get("kind") == "folder_created"][0]
        self.assertEqual("Doc/Questionnaires", entry["path"])
        self.assertEqual("person via chat", entry["actor"])

    def test_no_metadata_folder_refuses_the_file_verbs(self):
        """CHANGED (2026-10-27, check audit): a change with no place to
        record it was refused BEFORE the question. It is a flag now: the
        panel says that the run log will not record it, a no changes
        nothing, and a yes renames the file and says that no log recorded
        it. The owner: "checks flag, never block"."""
        bare = SurveyTools(self.survey)
        asked = []
        out = bare.rename_file("Doc/note.txt", "renamed.txt",
                               confirm=lambda p: asked.append(p) or "no")
        self.assertIn("did not confirm", out)
        self.assertEqual(1, len(asked))
        self.assertTrue((self.survey / "Doc" / "note.txt").exists())
        self.assertFalse((self.survey / "Doc" / "renamed.txt").exists())
        out = bare.rename_file("Doc/note.txt", "renamed.txt",
                               confirm=lambda p: "yes")
        self.assertTrue(out.startswith("renamed:"), out)
        self.assertTrue(out.endswith(survey_tools.NO_LOG_DONE), out)
        self.assertTrue((self.survey / "Doc" / "renamed.txt").exists())

    def test_chat_changes_json_is_still_written(self):
        # The chat's own receipt stays: every tool answer names it.
        self.tools.rename_file("Doc/note.txt", "renamed.txt",
                               confirm=lambda _: "yes")
        record = json.loads((self.meta / "chat_changes.json").read_text())
        self.assertEqual("rename", record["changes"][0]["action"])


class TestApplyProposedAction(unittest.TestCase):
    """"Do proposed action 2" in the chat means n=2 in doc-check's
    proposed_actions.json, exactly as the person saw it. The mechanical
    kinds run through the pipeline's own executor, so behavior and log
    entries cannot drift; a rename is a plain move with an unverified
    filed entry, judged by the next doc-check run."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.survey = make_survey(tmp)
        self.doc = self.survey / "Doc"
        self.meta = tmp / "metadata"
        self.meta.mkdir()
        self.docs = tmp / "docreview"
        self.docs.mkdir()
        self.tools = SurveyTools(self.survey, metadata_dir=self.meta,
                                 docs_dir=self.docs)

    def write_plan(self, actions):
        (self.docs / "proposed_actions.json").write_text(json.dumps({
            "survey": "GEO_2024_LFS", "state": "REVIEW",
            "actions": actions}))

    def entries(self):
        path = self.meta / "doc_log.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line
                in path.read_text().splitlines() if "kind" in line]

    def test_a_rename_action_files_the_document(self):
        self.write_plan([{
            "n": 1, "kind": "rename", "file": "note.txt",
            "target": "GEO_2024_LFS_AR-Main.txt",
            "destination": "Questionnaires",
            "sentence": "Rename note.txt to GEO_2024_LFS_AR-Main.txt and "
                        "file it into Questionnaires."}])
        out = self.tools.apply_proposed_action(1, confirm=lambda _: "yes")
        self.assertIn("filed:", out)
        self.assertTrue((self.doc / "Questionnaires"
                         / "GEO_2024_LFS_AR-Main.txt").is_file())
        self.assertFalse((self.doc / "note.txt").exists())
        entry = [e for e in self.entries() if e["kind"] == "filed"][0]
        self.assertEqual("note.txt", entry["from"])
        self.assertEqual("Questionnaires/GEO_2024_LFS_AR-Main.txt",
                         entry["to"].replace("Doc/", ""))
        self.assertEqual(False, entry["verified"])
        self.assertEqual("person via chat", entry["actor"])

    def test_a_move_readme_action_runs_the_pipelines_executor(self):
        readme = "Where is this data from - ReadMe.txt"
        (self.doc / readme).write_text("provenance")
        self.write_plan([{
            "n": 1, "kind": "move_readme", "file": readme,
            "sentence": f"Move {readme} into Doc/Technical."}])
        out = self.tools.apply_proposed_action(1, confirm=lambda _: "yes")
        self.assertIn("done:", out)
        self.assertTrue((self.doc / "Technical" / readme).is_file())
        self.assertIn("readme_moved",
                      [e["kind"] for e in self.entries()])

    def test_a_decline_is_logged_and_changes_nothing(self):
        self.write_plan([{
            "n": 1, "kind": "rename", "file": "note.txt",
            "target": "x.txt", "destination": "Questionnaires",
            "sentence": "Rename note.txt to x.txt."}])
        out = self.tools.apply_proposed_action(1, confirm=lambda _: "no")
        self.assertIn("did not confirm", out)
        self.assertTrue((self.doc / "note.txt").is_file())
        entry = [e for e in self.entries() if e["kind"] == "consent"][0]
        self.assertEqual("declined", entry["outcome"])
        self.assertIn("proposed action 1", entry["question"])

    def test_a_wrong_number_names_what_the_list_holds(self):
        self.write_plan([{"n": 1, "kind": "rename", "file": "a",
                          "target": "b", "destination": "Technical",
                          "sentence": "Rename a to b."}])
        out = self.tools.apply_proposed_action(7, confirm=lambda _: "yes")
        self.assertIn("no proposed action 7", out)
        self.assertIn("1", out)

    def test_no_plan_file_says_run_doc_check_first(self):
        out = self.tools.apply_proposed_action(1, confirm=lambda _: "yes")
        self.assertIn("run doc-check first", out)

    def test_a_rename_never_overwrites(self):
        q = self.doc / "Questionnaires"
        q.mkdir()
        (q / "GEO_2024_LFS_AR-Main.txt").write_text("already there")
        self.write_plan([{
            "n": 1, "kind": "rename", "file": "note.txt",
            "target": "GEO_2024_LFS_AR-Main.txt",
            "destination": "Questionnaires",
            "sentence": "Rename note.txt."}])
        out = self.tools.apply_proposed_action(1, confirm=lambda _: "yes")
        self.assertIn("refusing", out)
        self.assertTrue((self.doc / "note.txt").is_file())
        self.assertEqual("already there",
                         (q / "GEO_2024_LFS_AR-Main.txt").read_text())

    def test_a_crafted_step_cannot_walk_outside_doc(self):
        """proposed_actions.json is a file; a tampered one must be
        refused out loud, never half-obeyed."""
        outside = Path(self._tmp.name) / "stolen.txt"
        self.write_plan([{
            "n": 1, "kind": "rename", "file": "note.txt",
            "target": "../../stolen.txt", "destination": "Questionnaires",
            "sentence": "Rename note.txt."}])
        out = self.tools.apply_proposed_action(1, confirm=lambda _: "yes")
        self.assertIn("refusing", out)
        self.assertIn("carries a path", out)
        self.assertTrue((self.doc / "note.txt").is_file())
        self.assertFalse(outside.exists())

    def test_the_protected_readme_is_refused_here_too(self):
        readme = "Where is this data from - ReadMe.txt"
        (self.doc / readme).write_text("provenance")
        self.write_plan([{
            "n": 1, "kind": "rename", "file": readme,
            "target": "renamed.txt", "destination": "Technical",
            "sentence": "Rename the ReadMe."}])
        out = self.tools.apply_proposed_action(1, confirm=lambda _: "yes")
        self.assertIn("protected", out)
        self.assertTrue((self.doc / readme).is_file())

    def test_the_schema_names_every_convertible_format(self):
        import survey_tools as st  # noqa: PLC0415
        schema = next(tool for tool in st.tool_schemas()
                      if tool["name"] == "convert_document")
        for suffix in (".doc", ".rtf", ".odt", ".xls", ".ppt"):
            self.assertIn(suffix, schema["description"], suffix)

    def test_the_chat_dispatch_reaches_the_tool(self):
        import readiness_chat as rc_mod  # noqa: PLC0415

        self.write_plan([])
        tools, dispatch = rc_mod.build_tools(self.meta, self.docs,
                                             survey_root=self.survey)
        self.assertIn("apply_proposed_action",
                      {tool["name"] for tool in tools})
        out = dispatch("apply_proposed_action", {"number": 3})
        self.assertIn("no proposed action 3", out)


class TestContainerRootedPaths(unittest.TestCase):
    """A chat rooted at the CONTAINER sees "GEO_..._V01_M/Data/x" where a
    master-rooted one sees "Data/x". The log split, the Data caution,
    and the waiver targets must judge the same path either way."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.container = tmp / "GEO_2024_LFS"
        self.master = self.container / "GEO_2024_LFS_V01_M"
        (self.master / "Data" / "Stata").mkdir(parents=True)
        (self.master / "Doc").mkdir(parents=True)
        (self.master / "Data" / "Stata" / "old.dta").write_bytes(b"x")
        (self.master / "Doc" / "q.pdf").write_bytes(b"%PDF-1.4 q")
        self.meta = tmp / "metadata"
        self.meta.mkdir()
        self.tools = SurveyTools(self.container, metadata_dir=self.meta)

    def test_a_data_rename_reaches_the_data_log(self):
        self.tools.rename_file("GEO_2024_LFS_V01_M/Data/Stata/old.dta",
                               "new.dta", confirm=lambda _: "yes")
        self.assertTrue((self.meta / "data_log.jsonl").exists())
        self.assertFalse((self.meta / "doc_log.jsonl").exists())

    def test_a_waiver_reads_back_the_way_doc_check_reads_it(self):
        self.tools.waive("GEO_2024_LFS_V01_M/Doc/q.pdf", "known issue",
                         confirm=lambda _: "yes")
        blob = json.loads((self.meta / "waivers.json").read_text())
        self.assertEqual("Doc/q.pdf", blob["waivers"][0]["target"],
                         "stored relative to the folder that holds Doc, "
                         "which is where doc_check.load_waivers resolves")
        # And the chat's own status check still finds the file.
        self.assertEqual("active",
                         self.tools.waiver_status(blob["waivers"][0]))


class TestCreateFolder(unittest.TestCase):
    """The chat can build a folder the GLD structure names, and only that."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.survey = make_survey(tmp)
        self.tools = SurveyTools(self.survey, metadata_dir=tmp / "meta")
        (tmp / "meta").mkdir(exist_ok=True)
        self.inner = self.survey.name

    def ask(self, path, answer="yes"):
        asked = []
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            out = self.tools.create_folder(
                path, confirm=lambda p: (asked.append(p), answer)[1])
        return out, asked, buf.getvalue()

    def test_a_contract_folder_is_created_after_a_typed_yes(self):
        target = self.survey / "Doc" / "Questionnaires"
        self.assertFalse(target.exists())
        out, asked, panel = self.ask("Doc/Questionnaires")
        self.assertTrue(target.is_dir())
        self.assertIn("created:", out)
        self.assertEqual(len(asked), 1)
        self.assertIn("CREATE a folder", panel)
        self.assertIn("Nothing is written into it", panel)

    def test_a_no_creates_nothing(self):
        out, _, _ = self.ask("Doc/Questionnaires", answer="no")
        self.assertFalse((self.survey / "Doc" / "Questionnaires").exists())
        self.assertIn("did not confirm", out)

    # CHANGED (2026-10-27, check audit): the test was
    # test_a_folder_the_contract_does_not_name_is_refused, and the tool
    # refused with no question. Such a folder is a flag in the panel now,
    # with "Are you sure you want to proceed?": a no makes nothing, and a
    # yes makes the folder. The owner's rule of 2026-10-01: flag a file
    # operation, and do not restrict it.
    def test_a_folder_the_contract_does_not_name_is_flagged(self):
        for path in ("Doc/Old", "Data/Backup", "Scratch", "Doc/Questionnaires/2019"):
            with self.subTest(path=path):
                out, asked, panel = self.ask(path, answer="no")
                self.assertIn("did not confirm", out)
                self.assertIn("is not a folder that the GLD structure names.",
                              " ".join(panel.split()))
                self.assertEqual(1, len(asked))
                self.assertFalse((self.survey / path).exists())
        out, asked, panel = self.ask("Doc/Old")
        self.assertIn("The doc check reports an extra Doc subfolder",
                      " ".join(panel.split()))
        self.assertTrue(out.startswith("created:"), out)
        self.assertTrue((self.survey / "Doc" / "Old").is_dir())

    def test_a_path_outside_the_survey_is_refused(self):
        with self.assertRaises(PermissionError):
            self.tools.create_folder("../../elsewhere", confirm=lambda p: "yes")

    def test_an_existing_folder_is_a_no_op(self):
        out, asked, _ = self.ask("Doc")
        self.assertIn("already exists", out)
        self.assertEqual(asked, [])

    def test_a_file_in_the_way_is_left_to_a_person(self):
        (self.survey / "Programs").write_text("not a folder")
        out, asked, _ = self.ask("Programs")
        self.assertIn("exists and is a file", out)
        self.assertEqual(asked, [])
        self.assertTrue((self.survey / "Programs").is_file())

    def test_the_change_is_recorded(self):
        self.ask("Doc/Questionnaires")
        blob = json.loads(
            (self.tools.metadata_dir / CHANGES_FILENAME).read_text())
        entries = blob["changes"]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["action"], "create folder")
        self.assertEqual(entries[0]["to"], "Doc/Questionnaires")
        self.assertEqual(entries[0]["from"], "")

    def test_the_tool_is_offered_to_the_model(self):
        names = [t["name"] for t in survey_tools.tool_schemas()]
        self.assertIn("create_folder", names)


class TestPdfTools(unittest.TestCase):
    """Splitting a PDF and joining PDFs. Both write a NEW file, touch no
    source, and need a typed yes."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.survey = make_survey(tmp)
        self.meta = tmp / "meta"
        self.meta.mkdir()
        self.tools = SurveyTools(self.survey, metadata_dir=self.meta)
        self.report = make_text_pdf(self.survey / "Doc" / "report.pdf",
                                    [f"page {i}" for i in range(1, 11)])
        self.notes = make_text_pdf(self.survey / "Doc" / "notes.pdf",
                                   ["note one", "note two"])

    def call(self, fn, *a, answer="yes"):
        asked = []
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            out = fn(*a, confirm=lambda p: (asked.append(p), answer)[1])
        return out, asked, buf.getvalue()

    def pages_of(self, path):
        from pypdf import PdfReader
        return len(PdfReader(str(path)).pages)

    def test_a_range_becomes_a_new_file_and_the_source_is_untouched(self):
        before = self.pages_of(self.report)
        out, asked, panel = self.call(
            self.tools.split_pdf, "Doc/report.pdf", "4-6", "GEO_Q-Annex.pdf")
        new = self.survey / "Doc" / "GEO_Q-Annex.pdf"
        self.assertTrue(new.is_file(), out)
        self.assertEqual(self.pages_of(new), 3)
        self.assertEqual(self.pages_of(self.report), before)
        self.assertIn("pages 4-6 of 10", panel)
        self.assertIn("is not changed and not deleted", panel)
        self.assertEqual(len(asked), 1)

    def test_a_scattered_spec_keeps_the_order_and_drops_repeats(self):
        out, _, panel = self.call(
            self.tools.split_pdf, "Doc/report.pdf", "9,1-2,9", "bits.pdf")
        self.assertEqual(self.pages_of(self.survey / "Doc" / "bits.pdf"), 3)
        self.assertIn("pages 9, 1-2 of 10", panel)

    def test_a_no_writes_nothing(self):
        out, _, _ = self.call(self.tools.split_pdf, "Doc/report.pdf", "1-2",
                              "nope.pdf", answer="no")
        self.assertFalse((self.survey / "Doc" / "nope.pdf").exists())
        self.assertIn("did not confirm", out)

    def test_a_bad_range_is_refused_before_the_question(self):
        for spec in ("0", "11", "5-2", "4-99", "banana", ""):
            with self.subTest(spec=spec):
                out, asked, _ = self.call(self.tools.split_pdf, "Doc/report.pdf",
                                          spec, "x.pdf")
                self.assertIn("page range", out)
                self.assertEqual(asked, [], "a bad range must not spend a yes")
                self.assertFalse((self.survey / "Doc" / "x.pdf").exists())

    def test_a_docx_is_refused_with_the_reason(self):
        (self.survey / "Doc" / "manual.docx").write_bytes(b"PK\x03\x04")
        out, asked, _ = self.call(self.tools.split_pdf, "Doc/manual.docx",
                                  "1", "x.pdf")
        self.assertIn("not a PDF", out)
        self.assertIn("save it as a PDF first", out)
        self.assertEqual(asked, [])

    def test_an_existing_target_is_never_overwritten(self):
        out, asked, _ = self.call(self.tools.split_pdf, "Doc/report.pdf", "1",
                                  "notes.pdf")
        self.assertIn("already exists", out)
        self.assertEqual(asked, [])
        self.assertEqual(self.pages_of(self.notes), 2)

    def test_the_new_name_must_end_in_pdf(self):
        out, asked, _ = self.call(self.tools.split_pdf, "Doc/report.pdf", "1",
                                  "annex.txt")
        self.assertIn("must end in .pdf", out)
        self.assertEqual(asked, [])

    def test_a_merge_joins_in_order_and_reports_the_pages(self):
        out, asked, panel = self.call(
            self.tools.merge_pdfs, ["Doc/notes.pdf", "Doc/report.pdf"],
            "joined.pdf")
        joined = self.survey / "Doc" / "joined.pdf"
        self.assertEqual(self.pages_of(joined), 12)
        self.assertIn("notes.pdf (pages 1-2)", out)
        self.assertIn("report.pdf (pages 3-12)", out)
        self.assertIn("No source is changed or deleted.", panel)
        self.assertEqual(self.pages_of(self.notes), 2)
        self.assertEqual(self.pages_of(self.report), 10)

    def test_a_merge_needs_two_sources(self):
        out, asked, _ = self.call(self.tools.merge_pdfs, ["Doc/notes.pdf"], "x.pdf")
        self.assertIn("at least two PDFs", out)
        self.assertEqual(asked, [])

    def test_a_merge_refuses_a_non_pdf_and_an_existing_target(self):
        out, _, _ = self.call(self.tools.merge_pdfs,
                              ["Doc/notes.pdf", "Doc/note.txt"], "x.pdf")
        self.assertIn("is not a PDF", out)
        out, _, _ = self.call(self.tools.merge_pdfs,
                              ["Doc/notes.pdf", "Doc/report.pdf"], "notes.pdf")
        self.assertIn("never overwrites", out)

    def test_both_changes_are_recorded(self):
        self.call(self.tools.split_pdf, "Doc/report.pdf", "4-6", "a.pdf")
        self.call(self.tools.merge_pdfs, ["Doc/notes.pdf", "Doc/report.pdf"], "b.pdf")
        blob = json.loads((self.meta / CHANGES_FILENAME).read_text())
        actions = [e["action"] for e in blob["changes"]]
        self.assertEqual(actions, ["split pdf", "merge pdfs"])

    def test_paths_outside_the_survey_are_refused(self):
        with self.assertRaises(PermissionError):
            self.tools.split_pdf("../../x.pdf", "1", "y.pdf", confirm=lambda p: "yes")
        with self.assertRaises(PermissionError):
            self.tools.merge_pdfs(["../../x.pdf", "Doc/notes.pdf"], "y.pdf",
                                  confirm=lambda p: "yes")

    def test_both_tools_are_offered_to_the_model(self):
        names = [t["name"] for t in survey_tools.tool_schemas()]
        self.assertIn("split_pdf", names)
        self.assertIn("merge_pdfs", names)


class TestDocCheckWiring(unittest.TestCase):
    """The doc-review step moves nothing without a typed yes.

    This replaces the old unfile-wiring test, which asserted that the
    pipeline moved a mis-named file out of Doc/Questionnaires before the
    review ran. That step is gone: doc-check proposes the rename and the
    filing in one list and asks first, so the assertion is now the opposite
    one, and it is stronger. The old behaviour moved files even on a run
    where the review then failed and no document was ever classified.
    """

    def test_nothing_moves_without_a_typed_yes(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            container = Path(tmp) / "SCN_2024_LFS"
            shutil.copytree(FIXTURE_SURVEY, container / "SCN_2024_LFS_V01_M")
            (container / "SCN_2024_LFS_V01_M_V01_A_GLD").mkdir()
            doc = container / "SCN_2024_LFS_V01_M" / "Doc"
            q = doc / "Questionnaires"
            q.mkdir(parents=True)
            (q / "SCN_2024_LFS_Q-Main.pdf").write_bytes(b"%PDF filed correctly")
            (q / "final questionnaire.pdf").write_bytes(b"%PDF mis-named")
            env = dict(os.environ, WB_TEAM_NAME="gld-test")
            result = subprocess.run(
                [sys.executable,
                 str(Path(__file__).resolve().parents[1] / "run_readiness.py"),
                 str(container), "--docs-live", "--no-chat"],
                capture_output=True, text=True, env=env,
                stdin=subprocess.DEVNULL,
            )
            # Both files are exactly where they were. The mis-named one is
            # still mis-named, and that is the finding to report, not a
            # reason to move it behind the reader's back.
            self.assertTrue((q / "final questionnaire.pdf").exists(),
                            result.stdout + result.stderr)
            self.assertTrue((q / "SCN_2024_LFS_Q-Main.pdf").exists())
            self.assertFalse((doc / "final questionnaire.pdf").exists())
            # The container above is created with the full _V01_M_V01_A_GLD
            # name, so this has to match it. Against the short form the
            # assertion below passed on a path that never existed.
            out_root = (container / "SCN_2024_LFS_V01_M_V01_A_GLD" / "Work"
                        / "harmonization-readiness")
            self.assertFalse(
                (out_root / "docreview" / "unfiled_documents.json").exists(),
                "the unfiling step should no longer run in the pipeline")
            self.assertNotIn("unfile mis-named documents", result.stdout)
            # doc-review itself then fails on this machine (no itsai), which
            # the pipeline reports without dying, and the board says so.
            self.assertEqual(result.returncode, 0, result.stdout)
            board = result.stdout.split("=== summary ===", 1)[1]
            self.assertRegex(board, r"(?m)^\s*(FAIL|review|ok) +doc-review ")


class TestConvertGate(unittest.TestCase):
    def test_convert_shows_the_plan_but_needs_a_typed_yes(self):
        with tempfile.TemporaryDirectory() as tmp:
            container = Path(tmp) / "SCN_2024_LFS"
            shutil.copytree(
                Path(FIXTURE_SURVEY).parents[1] / "S2_convert_needed"
                / "SCN_2024_LFS_V01_M",
                container / "SCN_2024_LFS_V01_M")
            (container / "SCN_2024_LFS_V01_M_V01_A_GLD").mkdir()
            stata = container / "SCN_2024_LFS_V01_M" / "Data" / "Stata"
            before = sorted(p.name for p in stata.iterdir()) if stata.is_dir() else []
            result = subprocess.run(
                [sys.executable,
                 str(Path(__file__).resolve().parents[1] / "run_readiness.py"),
                 str(container), "--convert", "--no-chat"],
                capture_output=True, text=True, input="no\n",
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            # ASSERTIONS CHANGED. The planner used to print its own dry-run
            # block, listing every file with its raw internal note. The step
            # now runs it quietly and prints a status line and a numbered
            # list in its place, so what the reader is shown is asserted
            # instead of what the subprocess said.
            self.assertIn("conversion status:", result.stdout)
            self.assertRegex(result.stdout, r"file\(s\) to convert")
            self.assertRegex(result.stdout, r"\(1\) Convert ")
            self.assertNotIn("would convert", result.stdout)
            self.assertIn("conversion skipped: not confirmed", result.stdout)
            after = sorted(p.name for p in stata.iterdir()) if stata.is_dir() else []
            self.assertEqual(before, after)  # nothing was written
            board = result.stdout.split("=== summary ===", 1)[1]
            self.assertRegex(board, r"(?m)^\s*skip +conversion +not confirmed")


class TestFileHash(unittest.TestCase):
    """The checksum tool. Read-only, and the same answer Get-FileHash
    gives, so a person can check it by hand."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "GEO_2024_LFS_V01_M"
        (self.root / "Doc").mkdir(parents=True)
        self.file = self.root / "Doc" / "a.txt"
        self.file.write_bytes(b"hello")
        self.tools = survey_tools.SurveyTools(self.root)

    def test_it_matches_hashlib(self) -> None:
        import hashlib  # noqa: PLC0415

        expected = hashlib.sha256(b"hello").hexdigest()
        self.assertIn(expected, self.tools.file_hash("Doc/a.txt"))

    def test_it_names_the_algorithm_and_the_size(self) -> None:
        out = self.tools.file_hash("Doc/a.txt")
        self.assertIn("SHA256", out)
        self.assertIn("5 bytes", out)

    def test_another_algorithm_works(self) -> None:
        import hashlib  # noqa: PLC0415

        self.assertIn(hashlib.md5(b"hello").hexdigest(),
                      self.tools.file_hash("Doc/a.txt", "md5"))

    def test_an_unknown_algorithm_is_refused_not_raised(self) -> None:
        self.assertIn("give one of", self.tools.file_hash("Doc/a.txt", "crc32"))

    def test_a_missing_file_is_reported(self) -> None:
        self.assertIn("is not a file", self.tools.file_hash("Doc/nope.txt"))

    def test_it_refuses_a_path_outside_the_survey(self) -> None:
        with self.assertRaises(Exception):
            self.tools.file_hash("../../etc/hosts")


class TestConvertDocument(unittest.TestCase):
    """Converting a document the pipeline cannot read.

    The whole point is that the ORIGINAL survives: it moves into
    Doc/Archive rather than being deleted, and a converted file left at
    the top of Doc would be reported unreadable again next run.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.root = base / "GEO_2024_LFS_V01_M"
        self.doc = self.root / "Doc"
        self.doc.mkdir(parents=True)
        self.meta = base / "meta"
        self.meta.mkdir()
        self.source = self.doc / "report.rtf"
        self.source.write_text(r"{\rtf1\ansi A labour force report.}")
        self.tools = survey_tools.SurveyTools(self.root, metadata_dir=self.meta)

    def yes(self, _prompt: str = "") -> str:
        return "y"

    def no(self, _prompt: str = "") -> str:
        return "no"

    def converter_present(self) -> bool:
        doc_check = survey_tools._load_doc_check()
        return doc_check is not None and doc_check.find_converter() is not None

    # -- the refusals, which need no converter ----------------------------

    def test_a_format_it_does_not_convert_is_refused(self) -> None:
        (self.doc / "a.pdf").write_bytes(b"%PDF-1.4")
        out = self.tools.convert_document("Doc/a.pdf", confirm=self.yes)
        self.assertIn("refusing", out)
        self.assertTrue((self.doc / "a.pdf").is_file())

    def test_a_missing_file_is_reported(self) -> None:
        self.assertIn("is not a file",
                      self.tools.convert_document("Doc/nope.doc",
                                                  confirm=self.yes))

    def test_it_refuses_to_overwrite_an_existing_target(self) -> None:
        (self.doc / "report.docx").write_bytes(b"already here")
        out = self.tools.convert_document("Doc/report.rtf", confirm=self.yes)
        self.assertIn("already exists", out)
        self.assertEqual(b"already here", (self.doc / "report.docx").read_bytes())

    def test_a_no_changes_nothing(self) -> None:
        out = self.tools.convert_document("Doc/report.rtf", confirm=self.no)
        self.assertIn("did not confirm", out)
        self.assertTrue(self.source.is_file())
        self.assertFalse((self.doc / "report.docx").exists())
        self.assertFalse((self.doc / "Archive").exists())

    # -- the real thing, when a converter is installed --------------------

    def test_it_converts_and_archives_the_original(self) -> None:
        if not self.converter_present():
            self.skipTest("no document converter on this machine")
        out = self.tools.convert_document("Doc/report.rtf", confirm=self.yes)
        self.assertIn("converted", out)
        self.assertTrue((self.doc / "report.docx").is_file())
        self.assertFalse(self.source.exists(), "the original stayed in Doc")
        # CHANGED (2026-10-06, archive rule): the original went to
        # Doc/Archive. The owner, 2026-10-04: "It should not create the
        # Archive in Data or Doc top folders", and the owner chose
        # "Doc/Technical/Archive" for an original whose folder is not known.
        self.assertTrue((self.doc / "Technical" / "Archive"
                         / "report.rtf").is_file())
        self.assertFalse((self.doc / "Archive").exists())

    def test_both_changes_are_recorded(self) -> None:
        if not self.converter_present():
            self.skipTest("no document converter on this machine")
        self.tools.convert_document("Doc/report.rtf", confirm=self.yes)
        blob = json.loads((self.meta / "chat_changes.json").read_text())
        actions = [c["action"] for c in blob["changes"]]
        self.assertIn("convert document", actions)
        self.assertIn("archive original", actions)

    def test_a_taken_archive_name_gets_a_number(self) -> None:
        """Deciding which of two copies to keep is a person's job, so the
        older copy is never overwritten."""
        # CHANGED (2026-10-06, archive rule): the taken name was in
        # Doc/Archive. The owner chose "Doc/Technical/Archive".
        # CHANGED (2026-10-07, archive rule): the taken name was refused.
        # The owner chose "Number on a name clash": the original takes the
        # first free numbered name. The converter is a stub here, so the
        # test runs on a machine without one.
        archive = self.doc / "Technical" / "Archive"
        archive.mkdir(parents=True)
        (archive / "report.rtf").write_text("an older one")
        dc = survey_tools._load_doc_check()

        def convert(source, target, converter):  # noqa: ARG001
            target.write_text("an invented converted copy")
            return ""

        with mock.patch.object(dc, "converter_for",
                               return_value=("stubconv", None)), \
             mock.patch.object(dc, "convert_one", new=convert):
            out = self.tools.convert_document("Doc/report.rtf",
                                              confirm=self.yes)
        self.assertIn("The original moved to Doc/Technical/Archive/"
                      "report1.rtf.", out)
        self.assertEqual("an older one", (archive / "report.rtf").read_text())
        self.assertTrue((archive / "report1.rtf").is_file())
        self.assertFalse(self.source.exists())

    def test_both_tools_are_offered_to_the_agent(self) -> None:
        names = [t["name"] for t in survey_tools.tool_schemas()]
        self.assertIn("file_hash", names)
        self.assertIn("convert_document", names)


class TestTheFolderListMatchesTheContract(unittest.TestCase):
    """GFFS_FOLDERS is a hand-copy of fixed_folder_names.

    A copy that drifts is worse than no copy: create_folder would refuse a
    folder the contract allows, or make one it does not. The contract is
    the authority, and this test is what keeps the copy honest.
    """

    def schema(self) -> dict:
        import yaml  # noqa: PLC0415

        path = (Path(__file__).resolve().parents[3] / "Environment Prepping"
                / "gffs_folder_schema.yaml")
        return yaml.safe_load(path.read_text(encoding="utf-8"))

    def test_the_tool_allows_exactly_what_the_contract_names(self) -> None:
        self.assertEqual(sorted(self.schema()["fixed_folder_names"]),
                         sorted(survey_tools.GFFS_FOLDERS))

    def test_the_archive_folder_is_in_the_contract(self) -> None:
        """It started as a deviation. It is part of the standard now, and
        the schema is where that is recorded.

        CHANGED (2026-10-06, archive rule): the folder was Doc/Archive. The
        owner, 2026-10-04: "It should be permitted to do that for
        Doc/Technical, Doc/Questionnaire, Data/Original, Data/Stata. It
        should not create the Archive in Data or Doc top folders". The four
        archives are fixed names, and Doc/Archive is a legacy folder."""
        for name in ("Doc/Technical/Archive", "Doc/Questionnaires/Archive",
                     "Data/Original/Archive", "Data/Stata/Archive"):
            self.assertIn(name, self.schema()["fixed_folder_names"])
        self.assertNotIn("Doc/Archive", self.schema()["fixed_folder_names"])
        self.assertIn("Doc/Archive", self.schema()["legacy_archive_folders"])

    def test_the_archive_is_not_a_filing_destination(self) -> None:
        """The rule that keeps it from becoming a third home for
        documents. The classifier picks from this list."""
        paths = [d["path"] for d in self.schema()["doc_filing_destinations"]]
        self.assertEqual(["Doc/Questionnaires", "Doc/Technical"], paths)

    def test_doc_check_uses_the_name_the_contract_uses(self) -> None:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "docreview"))
        import doc_check  # noqa: PLC0415

        # CHANGED (2026-10-06, archive rule): the name was
        # Doc/<ARCHIVE_DIRNAME>. The owner, 2026-10-04: "It should not
        # create the Archive in Data or Doc top folders". The document
        # archives of the doc check are fixed names.
        for home in doc_check.ARCHIVE_HOMES:
            self.assertIn(doc_check.archive_shown(home),
                          self.schema()["fixed_folder_names"])
        self.assertIn(f"Doc/{doc_check.ARCHIVE_DIRNAME}",
                      self.schema()["legacy_archive_folders"])


class TestDependencyPreflight(unittest.TestCase):
    def test_mapping_matches_requirements_txt(self):
        import run_readiness
        req = (Path(__file__).resolve().parents[1] / "requirements.txt").read_text()
        pinned = {line.split()[0] for line in req.splitlines()
                  if line.strip() and not line.startswith("#")}
        self.assertEqual(set(run_readiness.REQUIRED_PACKAGES.values()), pinned)

    def test_nothing_happens_when_everything_is_present(self):
        import run_readiness
        calls = []
        original = subprocess.run
        try:
            subprocess.run = lambda *a, **k: calls.append(a)
            run_readiness.ensure_dependencies()
        finally:
            subprocess.run = original
        self.assertEqual(calls, [])

    def test_no_install_fails_loudly_when_something_is_missing(self):
        import run_readiness
        old = dict(run_readiness.REQUIRED_PACKAGES)
        try:
            run_readiness.REQUIRED_PACKAGES["definitely_not_a_module_xyz"] = "nope-pkg"
            with self.assertRaises(SystemExit) as caught:
                run_readiness.ensure_dependencies(auto_install=False)
            self.assertIn("nope-pkg", str(caught.exception))
        finally:
            run_readiness.REQUIRED_PACKAGES.clear()
            run_readiness.REQUIRED_PACKAGES.update(old)


class TestGldPackInChat(unittest.TestCase):
    def test_pack_mounts_with_the_survey_tools(self):
        with tempfile.TemporaryDirectory() as tmp:
            # The shape run_readiness.py passes: the container, not the _M folder.
            container = Path(tmp) / "GEO_2024_LFS"
            raw = container / "GEO_2024_LFS_V01_M"
            (raw / "Data" / "Stata").mkdir(parents=True)
            (raw / "Data" / "Stata" / "a.csv").write_text("id\n1\n")
            (container / "GEO_2024_LFS_V01_M_V01_A_GLD" / "Programs").mkdir(parents=True)
            meta = Path(tmp) / "metadata"; meta.mkdir()
            tools, dispatch = rc.build_tools(meta, None, survey_root=container)
            names = {t["name"] for t in tools}
            self.assertIn("analyze_gld_classification", names)
            self.assertIn("run_gld_audit", names)
            out = json.loads(dispatch("run_gld_audit", {"root": "."}))
            self.assertTrue(out["ok"])
            self.assertEqual(out["surveys_scanned"], 1)
            # paths are relative to the container the pack was bound to
            self.assertTrue(all(i["path"].startswith("GEO_2024_LFS_V01_M")
                                for i in out["issues"]), out["issues"])
            # survey tools still dispatch alongside the pack
            self.assertIn("a.csv", dispatch(
                "list_files", {"subfolder": "GEO_2024_LFS_V01_M/Data/Stata"}))

    def test_a_broken_pack_fails_loudly(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = make_survey(Path(tmp))
            meta = Path(tmp) / "metadata"; meta.mkdir()
            saved = sys.modules.get("packs")
            sys.modules["packs"] = None  # makes `import packs` raise ImportError
            try:
                with self.assertRaises(ImportError):
                    rc.build_tools(meta, None, survey_root=survey)
            finally:
                if saved is None:
                    sys.modules.pop("packs", None)
                else:
                    sys.modules["packs"] = saved

    def test_an_absent_tools_folder_is_said_out_loud(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = make_survey(Path(tmp))
            meta = Path(tmp) / "metadata"; meta.mkdir()
            buffer = io.StringIO()
            with mock.patch.object(rc, "TOOLS_DIR", Path(tmp) / "nowhere"), \
                    contextlib.redirect_stdout(buffer):
                tools, dispatch = rc.build_tools(meta, None, survey_root=survey)
            names = {t["name"] for t in tools}
            self.assertNotIn("run_gld_audit", names)
            self.assertIn("list_files", names)
            self.assertIn("not mounted", buffer.getvalue())

    def test_the_writing_tool_is_mounted_and_needs_a_typed_yes(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = make_survey(Path(tmp))
            meta = Path(tmp) / "metadata"; meta.mkdir()
            tools, dispatch = rc.build_tools(meta, None, survey_root=survey)
            names = {t["name"] for t in tools}
            self.assertIn("convert_nesstar_to_dta", names)
            shown = []
            import ui
            original_panel, original_ask = ui.confirm_panel, ui.ask
            ui.confirm_panel = lambda action, lines: shown.extend(lines)
            ui.ask = lambda prompt: "no"
            try:
                out = json.loads(dispatch(
                    "convert_nesstar_to_dta", {"input_path": "x.Nesstar"}))
            finally:
                ui.confirm_panel, ui.ask = original_panel, original_ask
            self.assertFalse(out["ok"])
            self.assertIn("did not confirm", out["error"])
            # the box named the tool and the real argument
            self.assertIn("convert_nesstar_to_dta", "\n".join(shown))
            self.assertIn("x.Nesstar", "\n".join(shown))

    def test_the_pack_records_go_to_the_metadata_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            container = Path(tmp) / "GEO_2024_LFS"
            raw = container / "GEO_2024_LFS_V01_M"
            (raw / "Data" / "Original").mkdir(parents=True)
            (container / "GEO_2024_LFS_V01_M_V01_A_GLD").mkdir(parents=True)
            meta = Path(tmp) / "metadata"; meta.mkdir()
            tools, dispatch = rc.build_tools(meta, None, survey_root=container)

            self.assertIn("convert_nesstar_to_dta",
                          {tool["name"] for tool in tools})
            # the model cannot name the records folder: it is bound at mount
            schema = next(tool for tool in tools
                          if tool["name"] == "convert_nesstar_to_dta")
            self.assertNotIn("metadata_dir", schema["input_schema"]["properties"])
            # and in the chat it is gated: with no keyboard to ask, the
            # registry refuses instead of converting
            out = json.loads(dispatch("convert_nesstar_to_dta",
                                      {"input_path": "nope.Nesstar"}))
            self.assertFalse(out["ok"])
            self.assertIn("nothing ran", out["error"])

    def test_the_conversion_report_is_a_report_the_chat_may_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            meta = Path(tmp) / "metadata"; meta.mkdir()
            (meta / "nesstar_conversion.md").write_text(
                "# Nesstar conversion\n\n- Datasets converted: `2`\n")
            _, dispatch = rc.build_tools(meta, None)

            out = dispatch("read_report", {"name": "nesstar_conversion.md"})

            self.assertIn("Datasets converted", out)

    def test_no_survey_root_means_no_pack(self):
        with tempfile.TemporaryDirectory() as tmp:
            meta = Path(tmp) / "metadata"; meta.mkdir()
            tools, dispatch = rc.build_tools(meta, None)
            self.assertNotIn("run_gld_audit", {t["name"] for t in tools})
            self.assertIn("unknown tool", dispatch("run_gld_audit", {}))
