"""A survey delivered as one Stata file reaches the harmonization run.

NEW (2026-10-01, build P1). The owner's go-ahead: "Yes! please
prioritize that one... thats super important". Before this build, prep
built no plan for a survey of one dataset, Stata never saved
assembled.dta, and the payload builder refused the survey. Now prep
saves the one dataset as the assembled dataset, the plan page reads it as
assembled, and the payload builder builds the lstatus payload from it.

The test runs real Stata, so it needs GLD_STATA_EXE. The survey is the
invented one-file fixture of Codes/assembly/tests/classification_fixtures.
The classification is a fake adapter and the key agent is a scripted
fake. No model is called. The module runs under a refusing socket, so a
network call fails the test. The asserts read counts and names only.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import socket
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE, HERE.parent, CODES / "readiness", CODES / "assembly",
                CODES / "assembly" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import payload_builder as builder  # noqa: E402  (it sets the paths too)
import agent_fakes  # noqa: E402
import assembly  # noqa: E402
import classification_fixtures as cf  # noqa: E402
import dataset_classification as dc  # noqa: E402
import harmonize  # noqa: E402
import key_agent  # noqa: E402
import key_tools  # noqa: E402
import plan_fixtures as fx  # noqa: E402
import plan_page  # noqa: E402
import prep_paths  # noqa: E402
import pyreadstat  # noqa: E402
import stata_run  # noqa: E402

ANSWER = {"datasets": [{
    "file": "everything.dta", "relevant": True,
    "relevance_reason": "A GLD variable can come from it.",
    "classification": "all-in-one",
    "concepts": ["age", "wage payment", "household and person keys"],
    "note": "The whole survey."}]}

_HELD_SOCKET = None


class _NoNetwork:
    def __init__(self, *_args, **_kwargs) -> None:
        raise AssertionError("a one-file survey test opened a network socket")


def setUpModule() -> None:
    global _HELD_SOCKET
    _HELD_SOCKET = socket.socket
    socket.socket = _NoNetwork


def tearDownModule() -> None:
    socket.socket = _HELD_SOCKET


class _Outcome:
    def __init__(self, obj):
        self.obj, self.valid, self.errors = obj, True, ()


class _Adapter:
    """The classification answer, with no model."""

    def classify(self, packet):
        return _Outcome(json.loads(json.dumps(ANSWER)))

    def attribution(self):
        return {"provider": "fake", "model_id": "fake-1"}


def _shape(path: Path) -> tuple[int, int, list[str]]:
    """(rows, columns, column names) from the .dta metadata only."""
    _, meta = pyreadstat.read_dta(str(path), metadataonly=True)
    return meta.number_rows, meta.number_columns, list(meta.column_names)


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"),
                     "GLD_STATA_EXE is not configured")
class TestAOneFileSurveyReachesThePayload(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        cls.survey = cf.build_one_file(root)
        cls.stata_dir = cls.survey / "ONE_2026_LFS_V01_M" / "Data" / "Stata"
        prep = prep_paths.prep_folder(cls.survey)
        prep.mkdir(parents=True)
        # 1. Prep: the classification, the key and the assembly in Stata.
        records = dc.collect_facts(cls.stata_dir)
        classification = dc.classify(cls.survey.name, records, prep,
                                     _Adapter())
        dc.write_reports(classification, prep)
        reader = key_tools.DatasetReader(cls.stata_dir)
        session = key_agent.KeySession(
            reader, dc.relevant_datasets(classification, reader.names()))
        cls.panels: list[list[str]] = []

        def confirm(lines) -> bool:
            cls.panels.append(list(lines))
            return True

        stata = stata_run.GuardedStata(cls.survey,
                                       os.environ["GLD_STATA_EXE"],
                                       stata_dir=cls.stata_dir)
        with contextlib.redirect_stdout(io.StringIO()):
            cls.result = assembly.run(
                cls.survey.name, cls.stata_dir, prep, classification,
                agent_fakes.GreedySearch(session), records=records,
                confirm=confirm, ask=lambda prompt: "", stata=stata,
                reader=reader, session=session, survey_root=cls.survey)
        # 2. Harmonization: the plan page, the yes, then the payload.
        cls.lines: list[str] = []
        cls.built: dict = {}

        def after(survey, screen, confirmation) -> int:
            cls.built["payload"] = builder.build_and_persist_lstatus_payload(
                survey, confirmation=confirmation)
            return 0

        cls.code = harmonize.run(cls.survey,
                                 gld_schema=fx.build_schema(root),
                                 ask=lambda prompt: "yes",
                                 say=cls.lines.append,
                                 after_confirmation=after)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_prep_saves_the_one_dataset_with_its_rows_and_columns(self):
        self.assertEqual("assembled", self.result["status"],
                         self.result.get("errors"))
        self.assertEqual([], self.result["steps"])
        self.assertEqual(2, len(self.panels))
        saved = Path(self.result["saved"])
        self.assertEqual(
            (stata_run.durable_save_dir(self.survey)
             / assembly.DATA_NAME).resolve(), saved.resolve())
        raw = _shape(self.stata_dir / "everything.dta")
        self.assertEqual(raw, _shape(saved))
        self.assertEqual({"rows": raw[0], "columns": raw[1]},
                         self.result["stata"]["final_run"]["final"])

    def test_the_plan_page_reads_the_survey_as_assembled(self):
        facts = plan_page.assembly_facts(self.survey)
        self.assertEqual("assembled", facts["state"])
        self.assertEqual((150, 16, "person"),
                         (facts["rows"], facts["columns"], facts["level"]))
        self.assertEqual([("master", "everything.dta", "")], facts["steps"])
        joined = "\n".join(self.lines)
        self.assertNotIn(plan_page.NO_ASSEMBLY, joined)
        self.assertNotIn(plan_page.NOT_ASSEMBLED, joined)
        self.assertIn(plan_page.ASSEMBLED_LEAD, joined)

    def test_the_payload_builds_from_the_assembled_dataset(self):
        self.assertEqual(0, self.code, "\n".join(self.lines))
        payload = self.built.get("payload")
        self.assertIsNotNone(payload)
        self.assertEqual(payload, builder.load_current_payload(self.survey))
        shared = json.loads(Path(payload.shared_path).read_text(
            encoding="utf-8"))
        self.assertEqual({"master": "everything.dta", "steps": []},
                         shared["assembly"])
        self.assertEqual(150, shared["scope"]["row_count"])
        self.assertEqual("person", shared["scope"]["row_unit"])
        self.assertEqual(self.result["master_key"],
                         shared["scope"]["row_key"])


if __name__ == "__main__":
    unittest.main()
