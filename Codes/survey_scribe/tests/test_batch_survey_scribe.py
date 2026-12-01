#!/usr/bin/env python3
"""The Survey Scribe batch, with a fake Survey Scribe and a fake sign-in.

No test makes a network call or a model call. The fake package stands in
for survey_scribe, and the fake wb_auth stands in for GLD's sign-in. The
children of the batch find both through PYTHONPATH and --gld-code.
"""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

FAKE_PACKAGE = {
    "__init__.py": '''
        import enum, json, os, time
        from pathlib import Path

        class ResultStatus(enum.Enum):
            success = "success"
            partial = "partial"
            failed = "failed"

        class _Diagnostic:
            def __init__(self, code, message):
                self.code, self.message = code, message

        class _Output:
            def __init__(self, count):
                self.variables = [object()] * count

        class _Result:
            def __init__(self, status, output, diagnostics, survey_id):
                self.status, self.output = status, output
                self.diagnostics, self.survey_id = diagnostics, survey_id

        class SurveyScribe:
            def __init__(self, provider):
                self.provider = provider
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                return False
            def convert(self, path):
                log = os.environ.get("FAKE_SCRIBE_LOG")
                start = time.time()
                name = Path(path).stem
                if "slow" in name:
                    time.sleep(float(os.environ.get("FAKE_SLOW", "1.5")))
                if log:
                    with open(log, "a", encoding="utf-8") as handle:
                        handle.write(json.dumps({"pdf": name, "start": start, "end": time.time()}) + "\\n")
                if "crash" in name:
                    raise RuntimeError("the fake conversion crashed")
                if "fail" in name:
                    return _Result(ResultStatus.failed, None,
                                   (_Diagnostic("SOURCE_CONVERSION_FAILED", "no text"),), None)
                return _Result(ResultStatus.success, _Output(7),
                               (_Diagnostic("METADATA_INCOMPLETE", "x"),), name.lower())
    ''',
    "providers.py": '''
        class CapabilityEvidence:
            configuration_only = "configuration_only"

        class ModelCapabilities:
            def __init__(self, **kwargs):
                self.__dict__.update(kwargs)

        class InstructorOpenAIProvider:
            def __init__(self, **kwargs):
                self.kwargs = kwargs
                self._client = None
    ''',
    "serialization/__init__.py": "",
    "serialization/artifacts.py": '''
        import json
        from pathlib import Path

        class _Ref:
            def __init__(self, path):
                self.path = path

        class _Written:
            def __init__(self, survey_id, artifacts):
                self.survey_id, self.artifacts = survey_id, artifacts

        def write_result(result, out, overwrite=False):
            out = Path(out)
            svis = out / f"{result.survey_id}_svis.json"
            svis.write_text(json.dumps({"variables": len(result.output.variables)}))
            gen = out / ".survey-scribe" / result.survey_id
            gen.mkdir(parents=True, exist_ok=True)
            (gen / "manifest.json").write_text("{}")
            (gen / f"{result.survey_id}_sidecar.json").write_text("{}")
            return _Written(result.survey_id,
                            [_Ref(svis), _Ref(gen / "manifest.json"),
                             _Ref(gen / f"{result.survey_id}_sidecar.json")])
    ''',
    "sources/__init__.py": "",
    "../easyocr/__init__.py": "",
    "sources/ocr.py": '''
        APPROVED_OCR_ARTIFACTS = ()

        class OcrArtifact:
            pass

        class OcrCacheError(Exception):
            pass

        def resolve_ocr_cache(folder, manifest=()):
            return None

        def validate_ocr_cache(folder):
            return []
    ''',
}

FAKE_WB_AUTH = '''
class _Client:
    api_key = "fake-token"

def require_team():
    return "fake-team"

def gateway_base_url():
    return "https://fake.worldbank.org/v1"

def company_model():
    return "fake-model"

def company_client():
    return _Client()
'''


class BatchCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        fakes = self.tmp / "fakes"
        for name, text in FAKE_PACKAGE.items():
            path = fakes / "survey_scribe" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(textwrap.dedent(text), encoding="utf-8")
        self.gld = self.tmp / "gld"
        (self.gld / "Codes" / "readiness").mkdir(parents=True)
        (self.gld / "Codes" / "readiness" / "wb_auth.py").write_text(FAKE_WB_AUTH)
        self.models = self.tmp / "models"
        for name in ("docling-project--docling-layout-heron", "docling-project--docling-models"):
            (self.models / name).mkdir(parents=True)
            (self.models / name / "model.bin").write_text("x")
        self.log = self.tmp / "convert.log"
        env = {"PYTHONPATH": str(fakes), "FAKE_SCRIBE_LOG": str(self.log),
               "PYTHONDONTWRITEBYTECODE": "1"}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        sys.path.insert(0, str(fakes))
        self.addCleanup(sys.path.remove, str(fakes))
        for name in [m for m in sys.modules if m.startswith(("survey_scribe", "run_survey_scribe"))]:
            del sys.modules[name]
        import batch_survey_scribe
        self.batch = batch_survey_scribe
        self.root = self.tmp / "Questionnaire_compilation"
        self.out = self.tmp / "result" / "artifacts"

    def pdf(self, rel: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"%PDF-1.4 fake")
        return path

    def run_main(self, *extra, folder=None):
        argv = [str(folder or self.root), "--out", str(self.out), "--gld-code", str(self.gld),
                "--ocr-models", str(self.models), "--deadline", "23:59", *extra]
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = self.batch.main(argv)
        return code, buffer.getvalue()

    def converted(self) -> list[str]:
        if not self.log.exists():
            return []
        return [json.loads(line)["pdf"] for line in self.log.read_text().splitlines()]


class ConsentTest(BatchCase):
    def test_without_consent_nothing_runs(self):
        self.pdf("AFG/2013/q.pdf")
        code, text = self.run_main()
        self.assertEqual(2, code)
        self.assertIn("Nothing was run", text)
        self.assertEqual([], self.converted())
        self.assertFalse((self.root / "AFG" / "2013" / "survey-scribe").exists())


class EasyOcrTest(BatchCase):
    def test_without_easyocr_nothing_is_sent(self):
        self.pdf("AFG/2013/q.pdf")
        with mock.patch("importlib.util.find_spec", return_value=None):
            code, text = self.run_main("--consent-recorded")
        self.assertEqual(1, code)
        self.assertIn("easyocr is not installed", text)
        self.assertEqual([], self.converted())


class OrderTest(BatchCase):
    def test_round_robin_newest_year_first(self):
        for rel in ("AFG/2013/a.pdf", "AFG/2019/b.pdf", "ARM/2020/c.pdf",
                    "ARM/2024/d.pdf", "BGD/2017/e.pdf", "BGD/2017/survey-scribe/old.pdf"):
            self.pdf(rel)
        items = self.batch.coverage_order(self.batch.find_pdfs(self.root))
        self.assertEqual(["AFG/2019/b", "ARM/2024/d", "BGD/2017/e", "AFG/2013/a", "ARM/2020/c"],
                         [i.key for i in items])

    def test_country_and_year_folders(self):
        self.pdf("AFG/2013/a.pdf")
        self.pdf("AFG/2019/b.pdf")
        self.assertEqual(["AFG/2013/a", "AFG/2019/b"],
                         [i.key for i in self.batch.find_pdfs(self.root / "AFG")])
        self.assertEqual(["AFG/2019/b"],
                         [i.key for i in self.batch.find_pdfs(self.root / "AFG" / "2019")])


class RunTest(BatchCase):
    def test_results_artifacts_and_skip_done(self):
        self.pdf("AFG/2013/a.pdf")
        self.pdf("ARM/2024/d.pdf")
        code, text = self.run_main("--consent-recorded")
        self.assertEqual(0, code, text)
        self.assertEqual({"a", "d"}, set(self.converted()))
        self.assertTrue((self.root / "AFG" / "2013" / "survey-scribe" / "a_svis.json").is_file())
        folder = self.out / "AFG" / "2013" / "a"
        for name in ("a_svis.json", "manifest.json", "a_sidecar.json", "a.pdf", "status.json", "run.log"):
            self.assertTrue((folder / name).is_file(), name)
        status = json.loads((folder / "status.json").read_text())
        self.assertEqual("success", status["status"])
        self.assertEqual(7, status["variables"])
        self.assertEqual(["METADATA_INCOMPLETE"], status["diagnostic_codes"])
        self.assertIn("Batch table", text)

        self.log.unlink()
        code, text = self.run_main("--consent-recorded")
        self.assertEqual([], self.converted())
        self.assertIn("Skipped as done: 2", text)

        code, text = self.run_main("--consent-recorded", "--redo")
        self.assertEqual({"a", "d"}, set(self.converted()))

    def test_a_hand_run_svis_counts_as_done(self):
        self.pdf("AFG/2013/a.pdf")
        (self.root / "AFG" / "2013" / "survey-scribe").mkdir()
        (self.root / "AFG" / "2013" / "survey-scribe" / "x_svis.json").write_text("{}")
        code, text = self.run_main("--consent-recorded")
        self.assertEqual([], self.converted())
        self.assertIn("(done, skipped)", text)

    def test_one_failure_does_not_stop_the_batch(self):
        self.pdf("AFG/2013/fail.pdf")
        self.pdf("ARM/2024/crash.pdf")
        self.pdf("BGD/2017/good.pdf")
        code, text = self.run_main("--consent-recorded", "--workers", "1")
        self.assertEqual(0, code, text)
        self.assertEqual(["fail", "crash", "good"], self.converted())
        fail = json.loads((self.out / "AFG" / "2013" / "fail" / "status.json").read_text())
        self.assertEqual("failed", fail["status"])
        self.assertEqual(["SOURCE_CONVERSION_FAILED"], fail["diagnostic_codes"])
        crash = json.loads((self.out / "ARM" / "2024" / "crash" / "status.json").read_text())
        self.assertIn("RuntimeError", crash["error"])
        self.assertTrue((self.out / "BGD" / "2017" / "good" / "good_svis.json").is_file())
        self.assertFalse((self.out / "AFG" / "2013" / "fail" / "fail.pdf").exists())

    def test_limit(self):
        for rel in ("AFG/2013/a.pdf", "ARM/2024/d.pdf", "BGD/2017/e.pdf"):
            self.pdf(rel)
        code, text = self.run_main("--consent-recorded", "--limit", "2")
        self.assertEqual(["a", "d"], sorted(self.converted()))
        self.assertIn("Not started: 1", text)

    def test_workers_run_at_the_same_time(self):
        for rel in ("AFG/2013/slow1.pdf", "ARM/2024/slow2.pdf", "BGD/2017/slow3.pdf"):
            self.pdf(rel)
        code, text = self.run_main("--consent-recorded", "--workers", "3")
        self.assertEqual(0, code, text)
        spans = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertEqual(3, len(spans))
        latest_start = max(s["start"] for s in spans)
        earliest_end = min(s["end"] for s in spans)
        self.assertLess(latest_start, earliest_end, "the three PDFs did not overlap")


class DeadlineTest(BatchCase):
    def test_a_past_deadline_starts_nothing(self):
        now = datetime.now()
        if now.hour == 0 and now.minute < 2:
            self.skipTest("the deadline of today cannot lie in the past just after midnight")
        self.pdf("AFG/2013/a.pdf")
        past = (now - timedelta(minutes=1)).strftime("%H:%M")
        argv = [str(self.root), "--out", str(self.out), "--gld-code", str(self.gld),
                "--ocr-models", str(self.models), "--consent-recorded", "--deadline", past]
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            self.batch.main(argv)
        self.assertEqual([], self.converted())
        self.assertIn("Not started: 1", buffer.getvalue())

    def test_the_deadline_stops_new_starts_and_the_end_time_stops_a_child(self):
        os.environ["FAKE_SLOW"] = "60"
        self.pdf("AFG/2013/slow_a.pdf")
        self.pdf("ARM/2024/slow_b.pdf")
        # New starts stop 2 seconds from now; the batch ends 5 seconds from now.
        with mock.patch.object(self.batch, "GRACE_SECONDS", 3), \
                mock.patch.object(self.batch, "WATCHER_MARGIN_SECONDS", 0), \
                mock.patch.dict(os.environ, {"GLD_RUN_TIMEOUT_SECONDS": "5"}):
            code, text = self.run_main("--consent-recorded", "--workers", "1")
        self.assertIn("start 1:", text)
        self.assertNotIn("start 2:", text)
        self.assertIn("Not started: 1", text)
        status = json.loads((self.out / "AFG" / "2013" / "slow_a" / "status.json").read_text())
        self.assertEqual("stopped", status["status"])


if __name__ == "__main__":
    unittest.main()
