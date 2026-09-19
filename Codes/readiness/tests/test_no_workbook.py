"""harmonization-prep builds no workbook, and its old options say so.

The owner removed the variable-profile workbook on 2026-09-18: "No we dont
need it. Just give the agent a tool to do this". No agent read the
workbook. The label check and the classification read the datasets
themselves, and the key agent opens the .dta files. The only use of the
workbook was the target of the accepted labels, and those now go into a
do-file through the agent's apply_label_proposals tool.

These tests prove both directions. A prep run writes no workbook file and
shows no workbook row, and each removed option stops with one plain
sentence before any setup. The label check and the label proposals still
run, and a correct command line still runs to the end.

No test here makes a model call or a network call: the backend is absent
or a fake, and ensure_dependencies is replaced.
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

HERE = Path(__file__).resolve()
READINESS = HERE.parents[1]
CODES = HERE.parents[2]
if str(READINESS) not in sys.path:
    sys.path.insert(0, str(READINESS))

import run_harmonization_prep as prep  # noqa: E402

REMOVED = ("--profiles-only", "--fresh-workbook", "--workbook",
           "--apply-proposed-labels")
WORKBOOK_ROWS = ("variable and categories profile",
                 "labels into the variable profile")


def every_file(folder: Path) -> list[Path]:
    return sorted(p for p in folder.rglob("*") if p.is_file())


class PrepRunCase(unittest.TestCase):
    """A real survey with one real .dta. The label check reads it."""

    def setUp(self):
        import pandas as pd

        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.survey = Path(self._tmp.name).resolve() / "GEO_2024_LFS"
        self.stata = self.survey / "GEO_2024_LFS_V01_M" / "Data" / "Stata"
        self.stata.mkdir(parents=True)
        pd.DataFrame({"hhid": [1, 2, 3], "sex": [1, 2, 1]}).to_stata(
            self.stata / "persons.dta", write_index=False, version=118,
            variable_labels={"sex": "Sex"})
        # CHANGED (2026-09-19, one folder for prep). Prep writes into its
        # own folder, Work/harmonization-prep, where it wrote into
        # Work/harmonization-readiness/metadata. out and metadata are that
        # one folder now; each assertion on them reads the new folder.
        self.out = self.survey / "Work" / prep.PREP_DIRNAME
        self.metadata = self.out

    def run_prep(self, *flags: str, backend=None) -> tuple[int, str]:
        screen = io.StringIO()
        with mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "detect_model_backend",
                                  return_value=backend), \
                mock.patch.object(prep.subprocess, "run",
                                  side_effect=AssertionError("no child")), \
                contextlib.redirect_stdout(screen):
            code = prep.main([str(self.survey), "--force", "--no-classify",
                              "--no-assemble", "--no-chat", "--no-install",
                              "--no-short-paths", *flags])
        return code, screen.getvalue()


class TestTheWorkbookStepIsGone(PrepRunCase):
    def test_a_prep_run_builds_no_workbook_and_writes_no_workbook_file(self):
        code, screen = self.run_prep("--no-labels")
        self.assertEqual(0, code, screen)
        files = every_file(self.survey)
        self.assertEqual([], [p for p in files if p.suffix == ".xlsx"])
        self.assertFalse((self.out / "varprofile").exists())
        self.assertEqual([], [p for p in files if p.name.endswith(
            ("_variable_profile_combined.csv",
             "_categorical_breakdown_combined.csv", "_build.json"))])
        for row in WORKBOOK_ROWS:
            self.assertNotIn(row, screen)
        self.assertEqual([], [r for r in prep._PREP_BOARD
                              if r[1] in WORKBOOK_ROWS])

    def test_the_label_check_still_reads_the_dataset(self):
        code, screen = self.run_prep("--no-labels")
        self.assertEqual(0, code, screen)
        self.assertTrue((self.metadata / "variable_completeness.json").is_file())
        report = json.loads((self.metadata / "variable_completeness.json")
                            .read_text())
        needs = {v["variable"] for v in report["variables"]
                 if v.get("needs_variable_label")}
        self.assertEqual({"hhid"}, needs)
        self.assertTrue((self.metadata / "label-summary.md").is_file())
        self.assertIn("variable completeness",
                      [row[1] for row in prep._PREP_BOARD])

    def test_the_raw_dataset_is_not_changed(self):
        before = (self.stata / "persons.dta").read_bytes()
        self.run_prep("--no-labels")
        self.assertEqual(before, (self.stata / "persons.dta").read_bytes())

    def test_no_code_imports_the_removed_modules(self):
        for name in ("build_profiles.py", "workbook_labels.py",
                     "workbook_metadata.py"):
            self.assertFalse((CODES / "varprofile" / name).exists(), name)
        for path in list(CODES.rglob("*.py")) + list(
                (CODES.parent / "wba").rglob("*.py")):
            if "Summarized Data" in path.parts:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for module in ("build_profiles", "workbook_labels",
                           "workbook_metadata"):
                self.assertNotIn(f"import {module}", text,
                                 (str(path.relative_to(CODES.parent)), module))


class TestTheRemovedOptions(PrepRunCase):
    def test_each_removed_option_gives_the_plain_error_before_any_setup(self):
        for argv in (["--profiles-only"], ["--fresh-workbook"],
                     ["--workbook", "old.xlsx"], ["--workbook=old.xlsx"],
                     ["--apply-proposed-labels"],
                     ["--labels-live", "--apply-proposed-labels"]):
            flag = argv[-1].split("=")[0] if argv[0] == "--labels-live" \
                else argv[0].split("=")[0]
            with self.subTest(argv=argv), \
                    mock.patch.object(prep, "ensure_dependencies") as setup, \
                    contextlib.redirect_stderr(io.StringIO()) as errors:
                with self.assertRaises(SystemExit) as caught:
                    prep.main([str(self.survey), *argv])
                self.assertEqual(2, caught.exception.code)
                folded = " ".join(errors.getvalue().split())
                self.assertIn(f"{flag} was removed: the workbook step is "
                              "gone; ask the agent", folded)
                self.assertIn("variable_profile", folded)
                self.assertIn("apply_label_proposals", folded)
                setup.assert_not_called()
        self.assertFalse(self.out.exists(), "nothing was written")

    def test_help_does_not_offer_the_removed_options(self):
        with contextlib.redirect_stdout(io.StringIO()) as shown:
            with self.assertRaises(SystemExit):
                prep.main(["--help"])
        for flag in REMOVED:
            self.assertNotIn(flag, shown.getvalue())

    def test_the_options_that_stay_still_run(self):
        code, screen = self.run_prep("--no-labels")
        self.assertEqual(0, code, screen)
        self.assertIn("=== summary ===", screen)
        self.assertNotIn("was removed", screen)


class TestTheProposalsStillRun(PrepRunCase):
    """The billable step runs against a fake adapter; no model is called."""

    def test_the_proposals_run_and_point_to_the_agent_tool(self):
        sys.path.insert(0, str(CODES / "varprofile"))
        import propose_from_documents

        def propose(survey, summary_path, target, adapter):
            report = {"dataset": "GEO_2024_LFS_V01_M/Data/Stata/persons.dta",
                      "status": "proposals_ready",
                      "proposals_sure": [{"variable": "hhid",
                                          "proposed_variable_label":
                                              "Household identifier"}],
                      "proposals_unsure": []}
            (target / "document_label_proposals.json").write_text(
                json.dumps(report), encoding="utf-8")
            return report

        with mock.patch.object(propose_from_documents, "build_adapter",
                               return_value=object()), \
                mock.patch.object(propose_from_documents, "run",
                                  side_effect=propose) as model:
            code, screen = self.run_prep("--labels-live", backend="company")
        self.assertEqual(0, code, screen)
        self.assertEqual(1, model.call_count)
        rows = {row[1]: row for row in prep._PREP_BOARD}
        self.assertEqual("ok", rows["label proposals"][0])
        self.assertIn("1 sure", rows["label proposals"][2])
        folded = " ".join(screen.split())
        # CHANGED (2026-09-19): the do-file is in the prep folder.
        self.assertIn("apply_label_proposals lists them and writes the "
                      "chosen ones into Work/harmonization-prep/labels/"
                      "variable_labels.do after a typed yes", folded)
        self.assertFalse((self.out / "labels").exists(),
                         "prep itself writes no label")
        self.assertEqual([], [p for p in every_file(self.survey)
                              if p.suffix == ".xlsx"])


class TestTheConsentBox(unittest.TestCase):
    def test_the_box_names_variable_profile_and_the_label_do_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            text = " ".join(" ".join(prep.prep_agent_lines(Path(tmp))).split())
        self.assertIn("variable_profile sends what the old profile workbook "
                      "held", text)
        # CHANGED (2026-09-19): the box names the do-file with its prep
        # folder, Work/harmonization-prep/labels/variable_labels.do.
        self.assertIn("apply_label_proposals writes the variable labels you "
                      "accept into Work/harmonization-prep/labels/"
                      "variable_labels.do", text)


if __name__ == "__main__":
    unittest.main()
