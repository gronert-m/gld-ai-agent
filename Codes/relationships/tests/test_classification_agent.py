"""The description-only stage cannot dispatch analysis or execute assembly."""
import copy
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import classification_agent as ca


def make_tools(tmp_path, workbook=None):
    survey = tmp_path.resolve() / "TST_2026_LFS"
    raw = survey / "Data" / "Stata"
    raw.mkdir(parents=True)
    for name in ("a.dta", "b.dta"):
        (raw / name).write_bytes(b"header fixture, never load rows")
    metadata = survey / "Work" / "metadata"
    metadata.mkdir(parents=True)
    return ca.ClassificationTools(survey, raw, metadata, workbook)


def report(classification="uncertain", evidence=None):
    return {"schema_version": 1, "summary": "Two survey files need a relationship description.",
            "datasets": [{"file": name, "description": "Survey file", "unit": "unknown", "population": "unknown", "period": "2026"}
                         for name in ("a.dta", "b.dta")],
            "relationships": [{"id": "survey", "name": "Survey releases", "files": ["a.dta", "b.dta"],
                               "classification": classification, "modular_kind": "questionnaire_modules" if classification == "modular" else "not_applicable",
                               "components": [], "basis": "The retrieved evidence describes the relationship.", "evidence": evidence or [],
                               "uncertainties": ["Interview design is not established."] if classification == "uncertain" else [],
                               "questions_for_human": ["Are respondents interviewed again?"] if classification == "uncertain" else []}]}


def submit(tools, value):
    return json.loads(tools.dispatch(ca.SUBMIT_TOOL, {"classification": value}))


def document(tools, content="The same people are reinterviewed in subsequent survey waves."):
    doc = tools.survey.root / "Doc" / "design.txt"
    doc.parent.mkdir(exist_ok=True)
    doc.write_text(content)
    evidence = json.loads(tools.dispatch("read_document", {"path": "Doc/design.txt"}))
    assert evidence["status"] == "read", evidence
    return {"source_id": evidence["source_id"], "quote": content, "explanation": "This describes the interview design."}


def test_mount_and_dispatch_are_both_narrow(tmp_path):
    tools = make_tools(tmp_path)
    assert {t["name"] for t in ca.tool_schemas()} == ca.READ_TOOLS | {ca.SUBMIT_TOOL}
    forbidden = {"key_profile", "test_merge", "append_check", "profile_dataset", "compare_datasets",
                 "test_record_identity", "test_activity_reshape", "check_combined_file", "preview_assembly_plan",
                 "submit_assembly_plan", "assemble_and_count", "run_python", "run_stata", "submit_pins"}
    for name in forbidden:
        assert json.loads(tools.dispatch(name, {"secret": "ROW-SENTINEL"}))["status"] == "refused"
    assert "ROW-SENTINEL" not in (tools.metadata_dir / ca.JOURNAL_JSON).read_text()
    assert not hasattr(tools, "_route")


def test_uncertainty_is_a_valid_human_review_result(tmp_path):
    tools = make_tools(tmp_path)
    assert submit(tools, report())["status"] == "needs_review"
    assert tools.submitted["relationships"][0]["classification"] == "uncertain"


@pytest.mark.parametrize("field", ["keys", "person_key", "plan", "operations", "code", "outputs"])
def test_execution_or_key_fields_are_rejected(tmp_path, field):
    tools = make_tools(tmp_path)
    value = report()
    value["relationships"][0][field] = "unauthorized"
    assert submit(tools, value)["status"] == "refused"
    assert tools.submitted is None


@pytest.mark.parametrize("change", ["missing_dataset", "duplicate_dataset", "missing_group_file", "extra_group_file", "duplicate_membership"])
def test_exact_inventory_and_group_membership(tmp_path, change):
    tools = make_tools(tmp_path)
    value = report()
    if change == "missing_dataset":
        value["datasets"].pop()
    elif change == "duplicate_dataset":
        value["datasets"][1] = value["datasets"][0]
    elif change == "missing_group_file":
        value["relationships"][0]["files"].pop()
    elif change == "extra_group_file":
        value["relationships"][0]["files"].append("invented.dta")
    else:
        value["relationships"].append(copy.deepcopy(value["relationships"][0]))
    assert submit(tools, value)["status"] == "refused"


def test_header_read_never_requests_values(tmp_path, monkeypatch):
    tools = make_tools(tmp_path)
    import pyreadstat
    calls = []
    def read(path, **kwargs):
        calls.append(kwargs)
        assert kwargs["metadataonly"] is True
        return None, SimpleNamespace(column_names=["age"], readstat_variable_types={"age": "double"},
                                     column_names_to_labels={"age": "Age in completed years"})
    monkeypatch.setattr(pyreadstat, "read_dta", read)
    result = json.loads(tools.dispatch("list_variable_profiles", {"dataset": "a.dta"}))
    assert result["status"] == "read"
    assert len(calls) == 1
    assert "completed years" in result["evidence_text"]
    assert "mean" not in result["evidence_text"]


def test_changed_dta_label_is_detected_even_with_same_size_and_timestamp(tmp_path, monkeypatch):
    import pandas as pd
    import pyreadstat
    initial = make_tools(tmp_path)
    path = initial.stata_dir / "a.dta"
    pyreadstat.write_dta(pd.DataFrame({"age": [30, 40]}), str(path),
                         column_labels={"age": "First label"})
    tools = ca.ClassificationTools(initial.survey.root, initial.stata_dir, initial.metadata_dir)
    original_reader = pyreadstat.read_dta
    calls = []
    def read(*args, **kwargs):
        assert kwargs["metadataonly"] is True
        calls.append(kwargs)
        return original_reader(*args, **kwargs)
    monkeypatch.setattr(pyreadstat, "read_dta", read)
    source = json.loads(tools.dispatch("list_variable_profiles", {"dataset": "a.dta"}))
    assert "First label" in source["evidence_text"]
    before, content = path.stat(), path.read_bytes()
    assert content.count(b"First label") == 1
    path.write_bytes(content.replace(b"First label", b"Other label"))
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert path.stat().st_size == before.st_size
    assert path.stat().st_mtime_ns == before.st_mtime_ns
    value = report("modular", [{"source_id": source["source_id"], "quote": "First label",
                                "explanation": "The header identifies this question."}])
    result = submit(tools, value)
    assert result["status"] == "refused"
    assert "header metadata changed" in result["reason"]
    assert tools.submitted is None
    assert len(calls) == 2
    # Rereading changed metadata cannot launder the earlier source into currentness.
    assert json.loads(tools.dispatch("list_variable_profiles", {"dataset": "a.dta"}))["status"] == "refused"


def test_panel_needs_retrieved_documentation_not_metadata_or_a_filename(tmp_path):
    tools = make_tools(tmp_path)
    source = tools._source("metadata", "a.dta", "Repeated identifier columns exist.")
    evidence = [{"source_id": source["source_id"], "quote": "Repeated identifier columns exist.", "explanation": "Identifiers repeat."}]
    assert submit(tools, report("rotation_panel", evidence))["status"] == "refused"
    assert submit(tools, report("rotation_panel", [{"source_id": "S999", "quote": "design.pdf", "explanation": "Panel guide"}]))["status"] == "refused"
    assert submit(tools, report("rotation_panel", [document(tools)]))["status"] == "classified"


def test_unread_or_invented_quote_cannot_be_evidence(tmp_path):
    tools = make_tools(tmp_path)
    evidence = document(tools)
    evidence["quote"] = "The source does not say this."
    assert submit(tools, report("rotation_panel", [evidence]))["status"] == "refused"


def test_combination_components_each_need_evidence_and_cover_exact_group(tmp_path):
    tools = make_tools(tmp_path)
    citation = document(tools, "Modules describe housing and work; the same people are reinterviewed each year.")
    value = report("combination")
    value["relationships"][0]["components"] = [
        {"classification": "modular", "files": ["a.dta", "b.dta"], "modular_kind": "questionnaire_modules", "basis": "Distinct questionnaires", "evidence": [citation]},
        {"classification": "rotation_panel", "files": ["a.dta", "b.dta"], "modular_kind": "not_applicable", "basis": "Repeated interviews", "evidence": []}]
    assert submit(tools, value)["status"] == "refused"
    value["relationships"][0]["components"][1]["evidence"] = [citation]
    assert submit(tools, value)["status"] == "classified"
    markdown = ca._markdown({"status": "classified", "classification": value, "sources": list(tools.sources.values())})
    assert "Merge/append relationship pattern" in markdown
    assert "Component: Rotation or panel" in markdown
    assert "not an execution plan" in markdown


def test_questionnaires_and_lookup_are_modular_not_combination(tmp_path):
    tools = make_tools(tmp_path)
    citation = document(tools, "These files are questionnaire modules and the supplied occupation lookup.")
    value = report("combination")
    value["relationships"][0]["components"] = [
        {"classification": "modular", "files": ["a.dta"], "modular_kind": "questionnaire_modules", "basis": "Questionnaire", "evidence": [citation]},
        {"classification": "modular", "files": ["b.dta"], "modular_kind": "supplemental_lookup", "basis": "Lookup", "evidence": [citation]}]
    assert submit(tools, value)["status"] == "refused"
    value = report("modular", [citation])
    value["relationships"][0]["modular_kind"] = "questionnaire_and_lookup"
    assert submit(tools, value)["status"] == "classified"


def test_document_wrapper_or_filename_cannot_prove_panel(tmp_path):
    tools = make_tools(tmp_path)
    citation = document(tools)
    citation["quote"] = '<document name="design.txt">'
    assert submit(tools, report("rotation_panel", [citation]))["status"] == "refused"


def test_document_sources_record_pdf_pages_and_search_context(tmp_path, monkeypatch):
    tools = make_tools(tmp_path)
    docs = tools.survey.root / "Doc"
    docs.mkdir()
    (docs / "guide.pdf").write_bytes(b"PDF reader mocked")
    text = "The same people are interviewed again."
    monkeypatch.setattr(tools.survey, "read_document", lambda *a: '<document name="guide.pdf">\n[20 pages; showing pages 7-9]\n[page 7]\n' + text + '\n</document>')
    result = json.loads(tools.dispatch("read_document", {"path": "Doc/guide.pdf", "pages": "7-9"}))
    assert result["locator"] == "Doc/guide.pdf (pages 7-9)"
    assert "showing pages" not in result["evidence_text"]
    monkeypatch.setattr(tools.survey, "search_document", lambda *a: "'interviewed' in guide.pdf (20 pages scanned):\npage 7: ..." + text + "...")
    result = json.loads(tools.dispatch("search_document", {"path": "Doc/guide.pdf", "phrase": "interviewed"}))
    assert result["locator"] == "Doc/guide.pdf (search: interviewed)"
    assert "page 7" in result["evidence_text"]


def workbook_snapshot(tools):
    import openpyxl
    path = tools.metadata_dir / "raw_harmonizer_workbook.xlsx"
    book = openpyxl.Workbook()
    profile = book.active
    profile.title = "raw_variable_profile"
    profile.append(["source_dataset", "variable", "variable_label", "storage_type", "label_source", "harmonizer_note"])
    profile.append(["a.dta", "sex", "Sex of respondent", "str2", "proposed (unsure)", "PRIVATE NOTE"])
    categories = book.create_sheet("categorical_values")
    categories.append(["source_dataset", "variable", "raw_value", "value_kind", "value_label", "label_source"])
    categories.append(["a.dta", "sex", "01", "string", "Male", "proposed (unsure)"])
    book.save(path)
    book.close()
    tools.workbook_metadata = ca.labels.load_metadata(tools.survey.root, workbook_path=path)
    assert tools.workbook_metadata["status"] == "ready", tools.workbook_metadata
    return path


def test_workbook_preserves_typed_labels_provenance_without_private_notes(tmp_path):
    tools = make_tools(tmp_path)
    path = workbook_snapshot(tools)
    response = json.loads(tools.dispatch("read_workbook_metadata", {"dataset": "a.dta", "variable": "sex"}))
    entry = json.loads(response["evidence_text"])
    assert entry["categories"][0]["code"] == "01"
    assert entry["categories"][0]["value_kind"] == "string"
    assert entry["uncertain"]
    assert entry["label_source"] == "proposed (unsure)"
    assert "PRIVATE NOTE" not in response["evidence_text"]
    assert str(path) not in response["evidence_text"]


def test_workbook_change_rejects_submission_and_stale_session(tmp_path):
    tools = make_tools(tmp_path)
    path = workbook_snapshot(tools)
    tools.dispatch("read_workbook_metadata", {"dataset": "a.dta"})
    path.write_bytes(b"changed workbook")
    assert submit(tools, report())["status"] == "refused"
    def never_start(*args):
        pytest.fail("stale workbook must be refused before a model request")
    result = ca.run_session(tools.survey.root, tools.metadata_dir, stata_dir=tools.stata_dir,
                            runner_factory=never_start, workbook_metadata=tools.workbook_metadata)
    assert result["status"] == "failed"
    assert result["classification"] is None


def test_metadata_errors_never_disclose_exception_values(tmp_path, monkeypatch):
    tools = make_tools(tmp_path)
    def error(*args):
        raise ValueError("RESPONDENT-SECRET")
    monkeypatch.setattr(tools, "_header", error)
    output = tools.dispatch("list_variable_profiles", {"dataset": "a.dta"})
    assert "RESPONDENT-SECRET" not in output
    assert "RESPONDENT-SECRET" not in (tools.metadata_dir / ca.JOURNAL_JSON).read_text()


def test_documents_cannot_read_data_work_or_escape_by_symlink(tmp_path):
    tools = make_tools(tmp_path)
    (tools.stata_dir / "rows.txt").write_text("RESPONDENT-SECRET")
    docs = tools.survey.root / "Doc"
    docs.mkdir()
    (docs / "linked.txt").symlink_to(tools.stata_dir / "rows.txt")
    for path in ("Data/Stata/rows.txt", "Doc/linked.txt", "../outside.txt"):
        output = tools.dispatch("read_document", {"path": path})
        assert json.loads(output)["status"] == "refused"
        assert "RESPONDENT-SECRET" not in output


def test_changed_evidence_cannot_support_submission(tmp_path):
    tools = make_tools(tmp_path)
    citation = document(tools)
    (tools.survey.root / "Doc" / "design.txt").write_text("Different design.")
    assert submit(tools, report("rotation_panel", [citation]))["status"] == "refused"


class Runner:
    def __init__(self, dispatch, action):
        self.dispatch, self.action, self.requests = dispatch, action, 0
    def run_turn(self, text):
        self.requests += 1
        self.action(self.dispatch)
    def request_count(self):
        return self.requests
    def usage(self):
        return {"requests": self.requests}


def test_scripted_session_publishes_only_classification_and_journal(tmp_path):
    tools = make_tools(tmp_path)
    def factory(provider, system, schemas, dispatch):
        assert "STOP after submit_relationship_classification" in system
        return Runner(dispatch, lambda d: d(ca.SUBMIT_TOOL, {"classification": report()}))
    result = ca.run_session(tools.survey.root, tools.metadata_dir, stata_dir=tools.stata_dir, runner_factory=factory)
    assert result["status"] == "needs_review"
    assert result["classification"] == report()
    assert result["requests"] == 1
    assert {p.name for p in tools.metadata_dir.iterdir()} == {ca.RESULT_JSON, ca.REPORT_MD, ca.JOURNAL_JSON}
    assert "Are respondents interviewed again?" in (tools.metadata_dir / ca.REPORT_MD).read_text()


def test_failure_and_skip_retire_previous_success(tmp_path):
    tools = make_tools(tmp_path)
    (tools.metadata_dir / ca.RESULT_JSON).write_text(json.dumps({"status": "classified", "classification": report()}))
    def broken(*args):
        raise RuntimeError("PRIVATE-PROVIDER-TEXT")
    result = ca.run_session(tools.survey.root, tools.metadata_dir, stata_dir=tools.stata_dir, runner_factory=broken)
    assert result["status"] == "failed" and result["classification"] is None
    assert "PRIVATE-PROVIDER-TEXT" not in json.dumps(result)
    ca.invalidate(tools.metadata_dir)
    retired = json.loads((tools.metadata_dir / ca.RESULT_JSON).read_text())
    assert retired["classification"] is None
    assert retired["status"] == "failed"
    assert retired["submitted"] is False
    assert "Status: failed" in (tools.metadata_dir / ca.REPORT_MD).read_text()


def test_budget_stop_publishes_honest_uncertainty(tmp_path):
    tools = make_tools(tmp_path)
    factory = lambda p, s, schemas, dispatch: Runner(dispatch, lambda d: None)
    result = ca.run_session(tools.survey.root, tools.metadata_dir, stata_dir=tools.stata_dir,
                            runner_factory=factory, request_cap=0)
    assert result["status"] == "failed"
    assert result["submitted"] is False
    assert result["requests"] == 0
    assert result["classification"]["relationships"][0]["classification"] == "uncertain"
