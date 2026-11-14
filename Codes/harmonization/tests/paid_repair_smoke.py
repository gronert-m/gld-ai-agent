"""The smoke run of the export repair with a real model. It is billable.

Added (2026-11-14, repair question). It is not a unit test, and pytest does
not collect it. It builds the INVENTED survey of test_export_do in a new
temporary folder, breaks the source name of age (Stata error r(111)) and
runs the export through export_run.run with real Stata. A failed check
asks the repair question. Only a typed yes starts the repair. The repair
has at most 4 requests: the run sets export_repair.MAX_REQUESTS to 4, so
the question shows 4. The system text of the repair still says 10.

Usage:
    python -B tests/paid_repair_smoke.py [--sign-in app|desktop] [--scripted]

--sign-in answers the sign-in question, as harmonize.py does. Without it,
the run asks the question. --scripted uses the real runner with a scripted
fake gateway. It makes no network call, costs nothing and answers yes.

The run reads STATA_EXE from the product settings, then GLD_STATA_EXE. At
the end it prints the folder of the survey. The folder stays for review.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import export_do  # noqa: E402
import export_repair  # noqa: E402
import export_run  # noqa: E402
import plan_page  # noqa: E402
import readiness_chat  # noqa: E402
import stata_exec  # noqa: E402

SMOKE_REQUESTS = 4


class ScriptedGateway:
    """A fake client of the gateway with the replies of a good repair."""

    def __init__(self, steps):
        self.steps, self.count = list(steps), 0
        self.responses = SimpleNamespace(create=self._create)

    def with_options(self, **_options):
        return self

    def _create(self, **_kwargs):
        self.count += 1
        step = self.steps.pop(0) if self.steps else {"text": "Done."}
        out = []
        if step.get("text"):
            out.append(SimpleNamespace(type="message", content=[
                SimpleNamespace(type="output_text", text=step["text"])]))
        for index, (name, arguments) in enumerate(step.get("calls", [])):
            out.append(SimpleNamespace(type="function_call", call_id=f"c{self.count}_{index}",
                                       name=name, arguments=json.dumps(arguments)))
        return SimpleNamespace(id=f"r{self.count}", status="completed", output=out,
                               output_text=step.get("text"),
                               usage=SimpleNamespace(input_tokens=0, output_tokens=0))


def damaged_survey():
    """The INVENTED survey with a wrong source name for age, and the lines
    of the fault: (result, correct line, broken line)."""
    from test_export_do import ExportTests
    ExportTests.setUpClass()
    result = ExportTests.result
    original = result.path.read_text(encoding="utf-8")
    age = re.search(r"(?ms)^\s*\*<_age_>\n(.*?)^\s*\*</_age_>", original)
    correct = [line for line in age[1].splitlines()
               if line.lstrip().startswith(("replace ", "gen ")) and " = age if " in line][0]
    broken = correct.replace(" = age if ", " = gld_missing_age_source if ", 1)
    result.path.write_text(original.replace(correct, broken, 1), encoding="utf-8")
    manifest = json.loads(result.manifest_path.read_text())
    manifest["candidate_sha256"] = hashlib.sha256(result.path.read_bytes()).hexdigest()
    result.manifest_path.write_text(json.dumps(manifest))
    return result, correct, broken


def stata_path() -> str:
    try:
        import gld_settings  # noqa: PLC0415 - Codes/readiness
        configured = gld_settings.get("STATA_EXE")
    except ImportError:
        configured = ""
    return configured if configured and Path(configured).is_file() \
        else (stata_exec.find_stata_exe() or "")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sign-in", dest="sign_in", choices=("app", "desktop"), default=None)
    parser.add_argument("--scripted", action="store_true")
    args = parser.parse_args(argv)
    stata = stata_path()
    if not stata or not Path(stata).is_file():
        print("No Stata executable was found. Set STATA_EXE in the settings.")
        return 1
    # The survey goes to a new temporary folder that stays after the run.
    tempfile.tempdir = tempfile.mkdtemp(prefix="gld-repair-smoke-")
    result, correct, broken = damaged_survey()
    patches = [mock.patch.object(export_do, "export_survey", return_value=result),
               mock.patch.object(export_repair, "MAX_REQUESTS", SMOKE_REQUESTS)]
    if args.scripted:
        edit = {"explanation": "Restore the approved age source.",
                "edits": [{"block": "age", "before": broken, "after": correct}]}
        gateway = ScriptedGateway([{"calls": [("read_export_block", {"block": "age"})]},
                                   {"calls": [("submit_export_repair", edit)]},
                                   {"text": "Done."}])
        patches += [
            mock.patch.object(readiness_chat.wb_auth, "shared_client", lambda **_: gateway),
            mock.patch.object(readiness_chat.wb_auth, "company_model", lambda: "scripted-model"),
            mock.patch.object(readiness_chat.gld_settings, "get",
                              lambda key, default=None: default)]
        screen = plan_page.Screen(plain=True, ask=lambda prompt: print(prompt + "yes") or "yes")
    else:
        import harmonize  # noqa: PLC0415 - the sign-in question of a launch
        stop = harmonize.settle_sign_in(result.survey, args.sign_in)
        if stop is not None:
            return stop
        screen = plan_page.Screen(plain=True)
    for patch in patches:
        patch.start()
    try:
        code = export_run.run(result.survey, screen, stata_exe=stata)
    finally:
        for patch in reversed(patches):
            patch.stop()
    print(f"Exit code: {code}")
    print(f"Survey folder: {result.survey}")
    return code


if __name__ == "__main__":
    sys.exit(main())
