"""One harmonization-prep run on the THA fixture, for the folder tests.

No model and no network. A fake adapter answers the dataset
classification with the fixture's answer, and the scripted greedy runner
of agent_fakes drives the key agent through the real tools. Stata is the
fake of stata_fakes started by the real guard, or real Stata when a test
passes its path.

``build_survey`` lays the THA fixture out the way the GLD template expects
(<root>/THA/THA_2004_LFS/...), with clean readiness logs in
Work/harmonization-readiness/metadata. ``run_prep`` runs the command, and
with ``alias`` it stands a symlink in for the Windows drive alias, the
way the earlier checkers simulated it. The symlink carries a name no real
folder has, so a test can search every screen line and every file for it.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import sys
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE, CODES / "readiness", CODES / "assembly",
                CODES / "assembly" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import agent_fakes  # noqa: E402
import dataset_classification as dc  # noqa: E402
import key_agent  # noqa: E402
import link_fixtures as lf  # noqa: E402
import run_harmonization_prep as prep  # noqa: E402
import runlog  # noqa: E402
import stata_exec  # noqa: E402
import stata_fakes  # noqa: E402

# The name of the simulated drive alias. No real folder carries it, so a
# hit in a screen line or a file can only be the alias.
ALIAS_NAME = "X_DRIVE_ALIAS_SIM"

PREP = "harmonization-prep"
READINESS = "harmonization-readiness"


def tha_counts() -> dict:
    """The counts Stata writes for the THA fixture, for the fake."""
    rows = len(lf.tha_survey_frame())
    return {"master_rows": rows,
            "counts": {"1": {"MERGE1": 0, "MERGE2": 1, "MERGE3": rows,
                             "ROWS": rows + 1, "KEPT": rows}},
            "final": [rows, 12]}


def build_survey(root: Path, *, country_folder: bool = True,
                 data_state: str = "OK", doc_state: str = "PROCEED") -> Path:
    """The THA survey with readiness logs in their own folder.

    With ``country_folder`` the survey sits in <root>/THA, which is the
    template's pattern: server/country/level_1. Returns the survey folder.
    """
    base = Path(root) / "THA" if country_folder else Path(root)
    survey = lf.build_tha(base)
    metadata = work_folder(survey) / READINESS / "metadata"
    metadata.mkdir(parents=True, exist_ok=True)
    runlog.RunLog(metadata, "data", lf.THA_SURVEY, run_id="r1").record(
        "run", check="Data check", state=data_state)
    runlog.RunLog(metadata, "doc", lf.THA_SURVEY, run_id="r1").record(
        "run", check="Doc check", state=doc_state)
    return survey.resolve()


def work_folder(survey: Path) -> Path:
    return Path(survey) / lf.THA_HARMONIZED / "Work"


def prep_folder(survey: Path) -> Path:
    return work_folder(survey) / PREP


def readiness_folder(survey: Path) -> Path:
    return work_folder(survey) / READINESS


def snapshot(folder: Path) -> dict[str, str]:
    """Every file under a folder by its checksum."""
    out: dict[str, str] = {}
    for path in sorted(Path(folder).rglob("*")):
        if path.is_file():
            out[str(path.relative_to(folder))] = hashlib.sha256(
                path.read_bytes()).hexdigest()
    return out


class _Outcome:
    def __init__(self, obj):
        self.obj, self.valid, self.errors = obj, True, ()


class ThaAdapter:
    """The classification answer of the THA fixture, with no model."""

    def classify(self, packet):
        return _Outcome(json.loads(json.dumps(lf.THA_ANSWER)))

    def attribution(self):
        return {"provider": "fake", "model_id": "fake-1"}


def greedy_runner(provider, tools, dispatch):
    """The fake key agent, driving the real session and its real caps."""
    return agent_fakes.GreedySearch(dispatch.__self__)


@contextmanager
def symlink_alias(where: Path):
    """A stand-in for short_output_path: a symlink named ALIAS_NAME.

    It creates the durable folder, as the real one does, and removes only
    the link when the run ends.
    """
    alias = Path(where) / ALIAS_NAME

    @contextmanager
    def mapping(root, *, enabled=True):
        Path(root).mkdir(parents=True, exist_ok=True)
        alias.symlink_to(root, target_is_directory=True)
        try:
            yield alias
        finally:
            alias.unlink()

    yield mapping, alias


def run_prep(survey: Path, *, exe: str, answers=("1 3",), yes: bool = True,
             flags=(), alias_mapping=None) -> dict:
    """Run harmonization-prep on ``survey``. Returns what a test reads.

    ``exe`` is the Stata to use. ``answers`` are the typed keep rules.
    Each question before a Stata run is recorded with its panel lines and
    answered ``yes``. With ``alias_mapping`` the run holds the simulated
    alias; without it the run passes --no-short-paths.
    """
    replies = iter(answers)
    panels: list[list[str]] = []

    def ask_to(action, lines, question):
        panels.append([str(action), *[str(line) for line in lines]])
        return yes

    patches = [
        mock.patch.object(prep, "ensure_dependencies"),
        mock.patch.object(prep, "detect_model_backend", return_value="fake"),
        mock.patch.object(dc, "build_adapter",
                          side_effect=lambda which: ThaAdapter()),
        mock.patch.object(key_agent, "build_runner",
                          side_effect=greedy_runner),
        mock.patch.object(stata_exec, "find_stata_exe", return_value=exe),
        mock.patch.object(prep, "ask_to", side_effect=ask_to),
        mock.patch.object(prep.ui, "ask",
                          side_effect=lambda prompt: next(replies, "")),
    ]
    # --profile (2026-09-19): the profile and the label check run only
    # after a yes. Without them the label question (the label gate until
    # 2026-10-02) lists the THA crosswalk file, which carries no variable
    # label. --no-labels keeps the label proposals, a model call, out of
    # the run.
    command = [str(survey), "--profile", "--no-labels", "--no-chat",
               "--no-install", "--classify-live", "--assemble-live", *flags]
    if alias_mapping is not None:
        patches.append(mock.patch.object(prep, "short_output_path",
                                         alias_mapping))
    else:
        command.append("--no-short-paths")
    screen = io.StringIO()
    errors = io.StringIO()
    with contextlib.ExitStack() as stack:
        for patch in patches:
            stack.enter_context(patch)
        stack.enter_context(contextlib.redirect_stdout(screen))
        stack.enter_context(contextlib.redirect_stderr(errors))
        code = prep.main(command)
    return {"code": code, "screen": screen.getvalue(),
            "errors": errors.getvalue(), "panels": panels}


def fake_stata(folder: Path) -> str:
    """The fake Stata for the THA counts, as an executable path."""
    return str(stata_fakes.fake_exe(Path(folder), tha_counts()))
