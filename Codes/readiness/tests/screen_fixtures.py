"""Surveys and helpers for the tests of the vertical screens.

The surveys are built from the fixtures of the repository, so no new data
file is added:

* the messy survey MSY_2024_LFS: income.csv with no .dta (datacheck
  fixture S2), hh_roster.sav and hh_roster.dta (S1), the byte copy
  "hh_roster (1).dta", and three PDFs at the top of Doc (the doc-review
  fixtures). With ``readme`` the provenance ReadMe sits in Doc/Technical.
* the clean survey CLN_2024_LFS: hh_roster.sav and hh_roster.dta (S1), a
  questionnaire filed in Doc/Questionnaires and the ReadMe in
  Doc/Technical.
* the renamed survey GEO_2024_LFS (G2 of BRAINSTORM section 3.3): the S1
  pair, the ReadMe, and four documents in the Doc subfolders whose names
  do not follow the convention. The adaptation folder holds a copy of the
  same Doc, as an earlier copy left it.

The classifier answers of the messy survey are invented test answers, and
the fixture classifier replays them, so no model is called. Every count and
name on a golden screen comes from these fixtures.

``normalize`` replaces what changes from run to run (the time, the clock of
a step, the temporary folder) so a golden screen compares line for line.
GLD_WRITE_GOLDEN=1 writes the goldens again.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Iterable
from unittest import mock

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE, CODES / "readiness", CODES / "docreview"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

DATACHECK = CODES / "datacheck" / "tests" / "fixtures" / "datacheck"
DOCS = CODES / "docreview" / "fixtures" / "GEO_2024_LFS_V01_M" / "Doc"
GOLDEN = HERE / "golden" / "screens"
README = "Where is this data from - ReadMe.txt"

# The invented classifier answers of the messy survey (the screen audit of
# 2026-10-01). The fixture classifier replays them; no model is called.
MSY_RESPONSES: dict[str, Any] = {
    "questionnaire final v2.pdf": {
        "current_file_name": "questionnaire final v2.pdf",
        "readability_status": "machine_readable",
        "survey_identifier_determined": True,
        "survey_identifier": "MSY_2024_LFS", "type_code": "questionnaire",
        "destination": "Questionnaires", "descriptor": "Household",
        "certainty": "sure",
        "evidence": [{"decision": "type_code", "location": "page 1",
                      "finding": "Numbered survey questions put to "
                                 "respondents."}]},
    "annual report.pdf": {
        "current_file_name": "annual report.pdf",
        "readability_status": "machine_readable",
        "survey_identifier_determined": True,
        "survey_identifier": "MSY_2024_LFS", "type_code": "annual_report",
        "destination": "Technical", "descriptor": "Main",
        "certainty": "sure",
        "evidence": [{"decision": "type_code", "location": "page 1",
                      "finding": "Titled Annual Report 2024 with yearly "
                                 "findings."}]},
    "memo.pdf": {
        "current_file_name": "memo.pdf",
        "readability_status": "machine_readable",
        "survey_identifier_determined": True,
        "survey_identifier": "MSY_2024_LFS", "type_code": "unknown",
        "destination": None, "descriptor": None, "certainty": "review",
        "evidence": [{"finding": "Content does not match any known "
                                 "document type."}],
        "blocking_flags": [{"code": "classified_unknown",
                            "note": "Purpose cannot be determined."}]},
}

# The invented classifier answers of the renamed survey (G2). The names
# are the names of the GEO documents of the screen audit of 2026-10-01.
GEO_RENAMES = {
    "GEO_2024_report.pdf": ("Technical", "annual_report", "Main",
                            "GEO_2024_LFS_annual_report_2024.pdf"),
    "LFS--Main-Questionnaire.pdf": (
        "Questionnaires", "questionnaire", "Main",
        "GEO_2024_LFS_household_questionnaire.pdf"),
    "LFS-Demographic-Questionnarie.pdf": (
        "Questionnaires", "questionnaire", "Demographic",
        "report_with_questionnaire_inside.pdf"),
    "LFS-Refusal-Sheet.pdf": ("Questionnaires", "questionnaire",
                              "Refusal-Sheet", "GEO_2024_LFS_isic_codes.pdf"),
}
GEO_RESPONSES: dict[str, Any] = {
    name: {"current_file_name": name,
           "readability_status": "machine_readable",
           "survey_identifier_determined": True,
           "survey_identifier": "GEO_2024_LFS", "type_code": type_code,
           "destination": folder, "descriptor": descriptor,
           "certainty": "sure",
           "evidence": [{"decision": "type_code", "location": "page 1",
                         "finding": "An invented test answer."}]}
    for name, (folder, type_code, descriptor, _) in GEO_RENAMES.items()}

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


class Tty(io.StringIO):
    """A stream that says it is a terminal, for the styled form."""

    def isatty(self) -> bool:
        return True


def messy_survey(root: Path, *, readme: bool = False) -> Path:
    survey = Path(root) / "MSY_2024_LFS"
    master = survey / "MSY_2024_LFS_V01_M"
    original = master / "Data" / "Original"
    stata = master / "Data" / "Stata"
    doc = master / "Doc"
    for folder in (original, stata, doc / "Questionnaires", doc / "Technical",
                   survey / "MSY_2024_LFS_V01_M_V01_A_GLD" / "Work"):
        folder.mkdir(parents=True, exist_ok=True)
    s1 = DATACHECK / "S1_clean_pair" / "SCN_2024_LFS_V01_M" / "Data"
    s2 = DATACHECK / "S2_convert_needed" / "SCN_2024_LFS_V01_M" / "Data"
    shutil.copy2(s1 / "Original" / "hh_roster.sav", original / "hh_roster.sav")
    shutil.copy2(s2 / "Original" / "income.csv", original / "income.csv")
    shutil.copy2(s1 / "Stata" / "hh_roster.dta", stata / "hh_roster.dta")
    shutil.copy2(s1 / "Stata" / "hh_roster.dta", stata / "hh_roster (1).dta")
    shutil.copy2(DOCS / "GEO_2024_LFS_annual_report_2024.pdf",
                 doc / "annual report.pdf")
    shutil.copy2(DOCS / "GEO_2024_LFS_household_questionnaire.pdf",
                 doc / "questionnaire final v2.pdf")
    shutil.copy2(DOCS / "mystery_document.pdf", doc / "memo.pdf")
    if readme:
        shutil.copy2(DOCS / "Technical" / README, doc / "Technical" / README)
    return survey


def clean_survey(root: Path) -> Path:
    survey = Path(root) / "CLN_2024_LFS"
    master = survey / "CLN_2024_LFS_V01_M"
    original = master / "Data" / "Original"
    stata = master / "Data" / "Stata"
    doc = master / "Doc"
    for folder in (original, stata, doc / "Questionnaires", doc / "Technical",
                   survey / "CLN_2024_LFS_V01_M_V01_A_GLD" / "Work"):
        folder.mkdir(parents=True, exist_ok=True)
    s1 = DATACHECK / "S1_clean_pair" / "SCN_2024_LFS_V01_M" / "Data"
    shutil.copy2(s1 / "Original" / "hh_roster.sav", original / "hh_roster.sav")
    shutil.copy2(s1 / "Stata" / "hh_roster.dta", stata / "hh_roster.dta")
    shutil.copy2(DOCS / "GEO_2024_LFS_household_questionnaire.pdf",
                 doc / "Questionnaires" / "CLN_2024_LFS_Q-Household.pdf")
    shutil.copy2(DOCS / "Technical" / README, doc / "Technical" / README)
    return survey


def renamed_survey(root: Path) -> Path:
    """G2: four misnamed documents in the Doc subfolders, and the same
    Doc in the adaptation folder."""
    survey = Path(root) / "GEO_2024_LFS"
    master = survey / "GEO_2024_LFS_V01_M"
    adaptation = survey / "GEO_2024_LFS_V01_M_V01_A_GLD"
    original = master / "Data" / "Original"
    stata = master / "Data" / "Stata"
    doc = master / "Doc"
    for folder in (original, stata, doc / "Questionnaires", doc / "Technical",
                   adaptation / "Work"):
        folder.mkdir(parents=True, exist_ok=True)
    s1 = DATACHECK / "S1_clean_pair" / "SCN_2024_LFS_V01_M" / "Data"
    shutil.copy2(s1 / "Original" / "hh_roster.sav", original / "hh_roster.sav")
    shutil.copy2(s1 / "Stata" / "hh_roster.dta", stata / "hh_roster.dta")
    shutil.copy2(DOCS / "Technical" / README, doc / "Technical" / README)
    for name, (folder, _, _, source) in GEO_RENAMES.items():
        shutil.copy2(DOCS / source, doc / folder / name)
    shutil.copytree(doc, adaptation / "Doc")
    return survey


def fixture_config(root: Path, responses: dict) -> Path:
    """A fixture-mode classifier config that replays ``responses``."""
    answers = Path(root) / "responses.json"
    answers.write_text(json.dumps(responses), encoding="utf-8")
    config = Path(root) / "fixture.yaml"
    config.write_text("version: 1\nmode: fixture\nfixture:\n"
                      f"  responses_path: {json.dumps(str(answers))}\n",
                      encoding="utf-8")
    return config


def visible(text: str) -> str:
    return ANSI.sub("", str(text))


def normalize(text: str, root: Path | str | None = None) -> str:
    """The screen with what changes from run to run replaced."""
    said = visible(text)
    if root is not None:
        said = said.replace(str(Path(root).resolve()), "<root>")
        said = said.replace(str(root), "<root>")
    said = re.sub(r"\b\d{4}-\d{2}-\d{2} \d{2}:\d{2}\b", "<date> <time>", said)
    said = re.sub(r"\b\d+\.\d s\b", "<t> s", said)
    said = re.sub(r"\b\d+:\d{2} of 20:00\b", "<clock> of 20:00", said)
    said = "\n".join(line.rstrip() for line in said.splitlines())
    return said.strip("\n") + "\n"


def golden(case: Any, name: str, text: str) -> None:
    """Compare ``text`` with the golden screen ``name``. With
    GLD_WRITE_GOLDEN=1 the golden is written instead."""
    path = GOLDEN / f"{name}.txt"
    if os.environ.get("GLD_WRITE_GOLDEN", "").strip() == "1":
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return
    case.assertTrue(path.is_file(), f"the golden {path.name} is missing")
    case.assertEqual(path.read_text(encoding="utf-8"), text,
                     f"the screen differs from the golden {path.name}")


class Script:
    """The answers a person types, in order. When they run out, the
    input ends (EOFError). ``prompts`` keeps each prompt as shown."""

    def __init__(self, answers: Iterable[str], out: io.StringIO | None = None):
        self.answers = list(answers)
        self.prompts: list[str] = []
        self.out = out

    def __call__(self, shown: str = "") -> str:
        self.prompts.append(visible(shown).strip())
        if self.out is not None:
            self.out.write(str(shown))
        if not self.answers:
            raise EOFError
        answer = self.answers.pop(0)
        if self.out is not None:
            self.out.write(answer + "\n")
        return answer


def stata_exe() -> str | None:
    exe = os.environ.get("GLD_STATA_EXE") or os.environ.get("STATA_EXE")
    return exe if exe and Path(exe).exists() else None


@contextlib.contextmanager
def readiness_run(answers: Iterable[str], *, responses: dict | None,
                  root: Path, backend: str | None = "wb_gateway",
                  stream: io.StringIO | None = None,
                  map_step: bool = False) -> Any:
    """harmonization-readiness on the vertical screen, in this process.

    The backend check says ``backend``, doc-review replays ``responses``
    with the fixture classifier, in this process, and the chat and the
    agents are refused, so no model is called. data-check and the
    converter run as the real commands. Yields (the stream, the script).

    CHANGED (2026-10-06, document map): the DOC MAP block
    (readiness_blocks.ask_map) runs only with ``map_step`` True. By default
    it is left out, as the chat is, so the screens of the doc-review and
    conversion tests keep their goldens and prompt lists. ``script.maps``
    counts the runs that reached the block. The tests of the block
    (TestTheDocumentMap) set ``map_step`` and give a scripted adapter.
    """
    import doc_check  # noqa: PLC0415
    import readiness_blocks  # noqa: PLC0415
    import run_full  # noqa: PLC0415
    import run_readiness  # noqa: PLC0415

    out = stream if stream is not None else io.StringIO()
    script = Script(answers, out)
    config = fixture_config(root, responses or {})
    real_run = readiness_blocks._run
    refused: list[list[str]] = []

    def run_here(cmd: list[str], *, quiet: bool, env: dict | None = None):
        if str(cmd[0]).endswith("run_full.py"):
            argv = list(cmd[1:])
            index = argv.index("--model-config")
            argv[index + 1] = str(config)
            with mock.patch.dict(os.environ, env or {}):
                doc_check._BLOCKS.clear()
                doc_check._ASKED[0] = 0
                code = run_full.main(argv)
            return code, 0.0, ""
        return real_run(cmd, quiet=quiet, env=env)

    def no_chat(command):
        refused.append([str(part) for part in command])
        return 0

    env = {"GLD_SCREEN": "", "GLD_PILOT": "", "GLD_PLAIN": "",
           "GLD_THEME": "", "GLD_GLYPHS": "unicode", "COLUMNS": "100"}
    exe = stata_exe()
    if exe:
        env["STATA_EXE"] = exe
    with contextlib.ExitStack() as stack:
        # Stata in batch mode writes its log into the working folder. The
        # run works in the temporary root, so the log stays out of the tree.
        stack.enter_context(contextlib.chdir(root))
        stack.enter_context(mock.patch.dict(os.environ, env))
        stack.enter_context(mock.patch.object(
            run_readiness, "detect_model_backend", return_value=backend))
        stack.enter_context(mock.patch.object(
            run_readiness, "ensure_dependencies"))
        stack.enter_context(mock.patch.object(readiness_blocks, "_run",
                                              side_effect=run_here))
        stack.enter_context(mock.patch.object(
            readiness_blocks, "_open_chat", side_effect=no_chat))
        script.maps = 0
        if not map_step:
            def no_map(*_args, **_kwargs):
                script.maps += 1

            stack.enter_context(mock.patch.object(
                readiness_blocks, "ask_map", side_effect=no_map))
        stack.enter_context(mock.patch("builtins.input", side_effect=script))
        stack.enter_context(contextlib.redirect_stdout(out))
        script.refused = refused
        yield out, script
