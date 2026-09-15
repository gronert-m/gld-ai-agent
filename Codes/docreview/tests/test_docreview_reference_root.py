"""The optional reference folder reaches each document-review chat entry point."""
from __future__ import annotations

import io
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _support  # noqa: E402
import run_full  # noqa: E402


def test_default_agent_command_keeps_its_existing_scope(tmp_path):
    doc = tmp_path / "GEO_2024_LFS_V01_M" / "Doc"
    doc.mkdir(parents=True)
    out = tmp_path / "docreview"
    with mock.patch.dict("os.environ", {"WB_TEAM_NAME": "test"}):
        command = run_full._agent_command(out, doc)
    assert command == [
        sys.executable,
        str(Path(run_full.__file__).resolve().parents[1]
            / "readiness" / "readiness_chat.py"),
        "--docs", str(out), "--doc-dir", str(doc.resolve()),
        "--survey", str(doc.parent.resolve()), "--provider", "company",
    ]


def test_agent_command_adds_reference_root_without_changing_survey(tmp_path):
    doc = tmp_path / "GEO_2024_LFS_V01_M" / "Doc"
    doc.mkdir(parents=True)
    reference = tmp_path / "Other survey years"
    reference.mkdir()
    out = tmp_path / "docreview"
    with mock.patch.dict("os.environ", {"WB_TEAM_NAME": "test"}):
        default = run_full._agent_command(out, doc)
        command = run_full._agent_command(out, doc, reference_root=reference)
    assert command == default + ["--reference-root", str(reference)]


@pytest.mark.parametrize("kind", ["missing", "file"])
def test_cli_rejects_invalid_reference_root_before_work(tmp_path, kind):
    reference = tmp_path / kind
    if kind == "file":
        reference.write_text("not a directory", encoding="utf-8")
    err = io.StringIO()
    with mock.patch.object(run_full, "load_contracts") as load, \
            mock.patch.object(run_full, "run_full") as run, \
            redirect_stderr(err), pytest.raises(SystemExit) as stopped:
        run_full.main(["--doc-dir", str(tmp_path),
                       "--reference-root", str(reference)])
    assert stopped.value.code == 2
    assert "--reference-root: not a folder:" in err.getvalue()
    load.assert_not_called()
    run.assert_not_called()


def test_cli_passes_valid_reference_root_into_session(tmp_path):
    reference = tmp_path / "reference"
    reference.mkdir()
    bundle = {"result": object(), "audit_entries": [],
              "filing": SimpleNamespace(mode="dry_run", failed=None)}
    with mock.patch.object(run_full, "load_contracts"), \
            mock.patch.object(run_full.classifier_config_mod,
                              "load_classifier_config"), \
            mock.patch.object(run_full.run_read_path,
                              "warn_if_responses_ignored"), \
            mock.patch.object(run_full, "run_full", return_value=bundle) as run, \
            mock.patch.object(run_full, "_write_outputs", return_value={}), \
            mock.patch.object(run_full, "record_run"), \
            mock.patch.object(run_full, "_print_summary"):
        code = run_full.main(["--doc-dir", str(tmp_path),
                              "--reference-root", str(reference), "--no-ask"])
    assert code == 0
    assert run.call_args.kwargs["reference_root"] == reference.resolve()


@pytest.mark.parametrize("entrypoint", ["initial_offer", "year_question"])
def test_each_session_agent_launch_receives_reference_root(tmp_path, entrypoint):
    doc = _support.copy_clean_survey(tmp_path) / "Doc"
    reference = tmp_path / "Other survey years"
    reference.mkdir()
    out = tmp_path / "docreview"
    metadata = tmp_path / "metadata"
    metadata.mkdir()
    contracts = run_full.load_contracts()

    def ask_years(rows_of, doc_dir, waivers, confirm, log, spawn_agent):
        if entrypoint == "year_question":
            spawn_agent()
        return False

    with mock.patch.object(run_full.doc_check, "ask_agent_first",
                           return_value=entrypoint == "initial_offer"), \
            mock.patch.object(run_full.doc_check, "convertible_documents",
                              return_value=[]), \
            mock.patch.object(run_full, "ask_year_questions", ask_years), \
            mock.patch.object(run_full.subprocess, "run") as launched, \
            redirect_stdout(io.StringIO()):
        run_full.run_full(
            doc, _support.CLEAN_RESPONSES, contracts,
            "REFERENCE", "1970-01-01T00:00:00Z", live=False,
            decide_live=lambda result: (
                False, "", True, run_full.build_plan(result, contracts, doc, {})),
            out_dir=out, metadata_dir=metadata, confirm_fn=lambda prompt: "no",
            reference_root=reference,
        )
    launched.assert_called_once()
    command = launched.call_args.args[0]
    assert command[command.index("--reference-root") + 1] == str(reference)
    assert command[command.index("--survey") + 1] == str(doc.parent.resolve())
