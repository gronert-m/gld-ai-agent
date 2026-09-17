"""Descriptive review permits bounded comparisons but cannot execute assembly."""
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
    import pandas as pd
    import pyreadstat
    survey = tmp_path.resolve() / "TST_2026_LFS"
    raw = survey / "Data" / "Stata"
    raw.mkdir(parents=True)
    for name, column in (("a.dta", "age"), ("b.dta", "income")):
        pyreadstat.write_dta(pd.DataFrame({column: [30, 40]}), str(raw / name))
    metadata = survey / "Work" / "metadata"
    metadata.mkdir(parents=True)
    return ca.ClassificationTools(survey, raw, metadata, workbook)


def report(classification="uncertain", evidence=None):
    uncertain = classification == "uncertain"
    defer = classification in {"uncertain", "combination", "rotation_panel"}
    return {"schema_version": 2, "summary": "Two survey files need a relationship description.",
            "datasets": [{"file": name, "description": "Labour questionnaire", "unit": "person", "population": "all people", "period": "2026",
                          "role": "unknown" if uncertain else "questionnaire_module", "topics": ["employment"],
                          "population_scope": "all_respondents", "period_start": None, "evidence": []}
                         for name in ("a.dta", "b.dta")],
            "overall_judgment": {"classification": classification, "basis": "The recorded groups describe the survey files.",
                                 "evidence": evidence or [], "uncertainties": ["Interview design is unknown."] if uncertain else [], "questions_for_human": []},
            "release_relationships": [],
            "relationships": [{"id": "survey", "name": "Survey releases", "files": ["a.dta", "b.dta"],
                               "classification": classification, "modular_kind": "questionnaire_modules" if classification == "modular" else "not_applicable",
                               "components": [], "basis": "The retrieved evidence describes the relationship.", "evidence": evidence or [],
                               "master_recommendation": {"file": None if defer else "a.dta", "criterion": "deferred" if defer else "filename_tiebreak",
                                                         "eligible_files": [] if uncertain else ["a.dta", "b.dta"], "basis": "Comparable questionnaire files; use measured count and filename tie break, or defer when uncertain.", "evidence": []},
                               "uncertainties": ["Interview design is not established."] if classification == "uncertain" else [],
                               "questions_for_human": ["Are respondents interviewed again?"] if classification == "uncertain" else []}]}


def submit(tools, value):
    return json.loads(tools.dispatch(ca.SUBMIT_TOOL, {"classification": value}))


def document(tools, content="The same people are reinterviewed in subsequent survey waves."):
    doc = tools.survey.root / "Doc" / "design.txt"
    doc.parent.mkdir(exist_ok=True)
    if doc.exists():
        doc = doc.with_name(f"design-{len(tools.sources)}.txt")
    doc.write_text(content)
    evidence = json.loads(tools.dispatch("read_document", {"path": str(doc.relative_to(tools.survey.root))}))
    assert evidence["status"] == "read", evidence
    return {"source_id": evidence["source_id"], "quote": content, "explanation": "This describes the interview design."}


def test_mount_and_dispatch_are_both_narrow(tmp_path):
    tools = make_tools(tmp_path)
    assert {t["name"] for t in ca.tool_schemas()} == ca.READ_TOOLS | {ca.COMPARE_TOOL, ca.SUBMIT_TOOL}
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
    assert submit(tools, report("rotation_panel", [document(tools)]))["status"] == "needs_review"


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
    assert submit(tools, value)["status"] == "needs_review"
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
    assert result["classification"]["relationships"][0]["classification"] == "uncertain"
    assert result["classification"]["inventory"]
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


def real_tools(tmp_path, left, right, left_options=None, **right_options):
    import pandas as pd
    import pyreadstat
    initial = make_tools(tmp_path)
    pyreadstat.write_dta(pd.DataFrame(left), str(initial.stata_dir / "a.dta"), **(left_options or {}))
    pyreadstat.write_dta(pd.DataFrame(right), str(initial.stata_dir / "b.dta"), **right_options)
    return ca.ClassificationTools(initial.survey.root, initial.stata_dir, initial.metadata_dir)


def compare(tools, citation=None):
    citation = citation or document(tools, "id is the unique person identifier with the same meaning in a.dta and b.dta.")
    return json.loads(tools.dispatch(ca.COMPARE_TOOL, {"master": "a.dta", "using": "b.dta",
                      "identifiers": [{"master": "id", "using": "id"}], "evidence": [citation]}))


def test_initial_runner_context_exposes_count_evidence(tmp_path):
    tools = make_tools(tmp_path)
    class InspectRunner(Runner):
        def run_turn(self, text):
            encoded = text.split("Locally measured inventory evidence source:\n")[1].split("\nRead current workbook")[0]
            source = json.loads(encoded)
            assert source["source_id"] == "S001"
            datasets = json.loads(source["evidence_text"])["datasets"]
            assert [d["rows"] for d in datasets] == [2, 2]
            assert [d["variable_count"] for d in datasets] == [1, 1]
            assert "variables" not in datasets[0]
            super().run_turn(text)
    factory = lambda p, s, schemas, dispatch: InspectRunner(dispatch, lambda d: d(ca.SUBMIT_TOOL, {"classification": report()}))
    assert ca.run_session(tools.survey.root, tools.metadata_dir, stata_dir=tools.stata_dir,
                          runner_factory=factory)["status"] == "needs_review"


def test_master_uses_measured_size_and_deterministic_tie(tmp_path):
    tools = real_tools(tmp_path, {"age": [1], "wgt": [2]}, {"income": [3], "hours": [4], "status": [1]})
    value = report("modular", [document(tools, "These are complementary modules for all people interviewed in 2026.")])
    assert submit(tools, value)["status"] == "refused"
    value["relationships"][0]["master_recommendation"].update(file="b.dta", criterion="most_variables")
    assert submit(tools, value)["status"] == "classified"


def test_pool_master_uses_observations_for_population_splits(tmp_path):
    tools = real_tools(tmp_path, {"income": [1]}, {"age": [3, 4]})
    value = report("pooled_cross_section", [document(tools, "Separate male and female samples were interviewed during 2026.")])
    value["datasets"][0].update(population="men", population_scope="subsample")
    value["datasets"][1].update(population="women", population_scope="subsample")
    value["relationships"][0]["master_recommendation"].update(file="b.dta", criterion="most_observations")
    assert submit(tools, value)["status"] == "classified"
    assert tools.submitted["population_retention"]["files"] == ["a.dta", "b.dta"]


def test_documented_temporal_pool_uses_earliest_period_not_largest_sample(tmp_path):
    tools = real_tools(tmp_path, {"income": [1]}, {"age": [3, 4, 5]})
    citation = document(tools, "a.dta describes January 2026 and b.dta describes February 2026; their samples are distinct people.")
    value = report("pooled_cross_section", [citation])
    for dataset, month in zip(value["datasets"], ("01", "02")):
        dataset.update(role="sample_period", period=f"2026-{month}", period_start=f"2026-{month}-01", evidence=[citation])
    value["relationships"][0]["master_recommendation"].update(file="b.dta", criterion="most_observations")
    assert submit(tools, value)["status"] == "refused"
    value["relationships"][0]["master_recommendation"].update(file="a.dta", criterion="earliest_period")
    assert submit(tools, value)["status"] == "classified"


def test_unknown_period_or_incomparable_units_require_deferral(tmp_path):
    tools = make_tools(tmp_path)
    value = report("pooled_cross_section", [document(tools, "Different months contain independent samples but calendar dates are not recorded here.")])
    value["datasets"][0]["period"] = "First month"
    value["datasets"][1]["period"] = "Second month"
    assert submit(tools, value)["status"] == "refused"
    value["relationships"][0]["master_recommendation"].update(file=None, criterion="deferred")
    assert submit(tools, value)["status"] == "needs_review"


def test_lookup_and_documented_superseded_release_cannot_be_master(tmp_path):
    tools = make_tools(tmp_path)
    citation = document(tools, "b.dta replaces the old a.dta release; a.dta is superseded and retained for reference.")
    value = report("modular", [citation])
    value["release_relationships"] = [{"kind": "revised_version", "files": ["a.dta", "b.dta"], "certainty": "documented",
        "preferred_file": "b.dta", "basis": "Documented revised release", "evidence": [citation], "questions_for_human": []}]
    assert submit(tools, value)["status"] == "refused"
    value["relationships"][0]["master_recommendation"].update(file="b.dta", criterion="most_variables", eligible_files=["b.dta"])
    assert submit(tools, value)["status"] == "classified"
    assert tools.submitted["population_retention"]["files"] == ["a.dta", "b.dta"]


def test_documented_precombined_is_still_coverage_unverified(tmp_path):
    tools = make_tools(tmp_path)
    citation = document(tools, "The release guide describes b.dta as a precombined file containing questions from a.dta.")
    value = report("modular", [citation])
    value["release_relationships"] = [{"kind": "precombined", "files": ["a.dta", "b.dta"], "certainty": "documented",
        "preferred_file": None, "basis": "Release guide description", "evidence": [citation], "questions_for_human": []}]
    assert submit(tools, value)["status"] == "needs_review"
    assert tools.submitted["release_relationships"][0]["coverage_status"] == "not_checked"
    markdown = ca._markdown({"status": "needs_review", "classification": tools.submitted, "sources": list(tools.sources.values())})
    assert "coverage remains unverified" in markdown


def test_comparison_demands_documents_naming_each_identifier(tmp_path, monkeypatch):
    tools = make_tools(tmp_path)
    def forbid(*args):
        pytest.fail("No data comparison without documented identifiers")
    monkeypatch.setattr(ca.review, "compare_shared_variables", forbid)
    assert compare(tools, {"source_id": "S001", "quote": "a.dta", "explanation": "Metadata is not key documentation"})["status"] == "refused"
    citation = document(tools, "The files describe respondents but this passage provides no identifier names.")
    assert compare(tools, citation)["status"] == "refused"


def test_shared_values_are_server_computed_and_raw_values_stay_local(tmp_path):
    sentinel = 918273.125
    labels = {"id": "Person identifier", "income": "Monthly income", "wgt": "Person weight"}
    tools = real_tools(tmp_path, {"id": [1, 2], "income": [sentinel, 40], "wgt": [2, 3]},
                        {"id": [1, 2], "income": [sentinel, 40], "wgt": [2, 4]},
                        left_options={"column_labels": labels}, column_labels=labels)
    response = compare(tools)
    assert response["status"] == "read", response
    receipt = json.loads(response["evidence_text"])
    assert "_snapshot" not in receipt
    assert str(sentinel) not in json.dumps(response)
    value = report("modular", [document(tools, "The two files are complementary person questionnaires from the same survey population.")])
    value["shared_variable_findings"] = [{"status": "equal"}]
    assert submit(tools, value)["status"] == "refused"
    value.pop("shared_variable_findings")
    assert submit(tools, value)["status"] == "needs_review"
    findings = {f["variable"]: f for f in tools.submitted["shared_variable_findings"]}
    assert findings["income"]["recommendation"] == "retain_master"
    assert findings["wgt"]["status"] == "different"
    assert findings["wgt"]["weight_related"]
    assert findings["wgt"]["counts"]["different_values"] == 1
    assert str(sentinel) not in json.dumps(tools.submitted)


def test_metadata_only_shared_weight_is_flagged_without_value_claim(tmp_path):
    tools = real_tools(tmp_path, {"id": [1], "wgt": [2]}, {"id": [1], "wgt": [2]},
                       column_labels={"wgt": "Employment module weight"})
    value = report("modular", [document(tools, "These complementary modules contain different weighting definitions.")])
    assert submit(tools, value)["status"] == "needs_review"
    weight = next(f for f in tools.submitted["shared_variable_findings"] if f["variable"] == "wgt")
    assert weight["status"] == "unverified" and weight["recommendation"] == "review"
    assert "label" in weight["metadata_conflicts"]
    assert not tools.submitted["comparisons"]


def test_pooled_equal_ids_and_weights_never_recommend_retain_master(tmp_path):
    labels = {"id": "Person identifier", "wgt": "Person weight"}
    tools = real_tools(tmp_path, {"id": [1, 2], "wgt": [2, 3]}, {"id": [1, 2], "wgt": [2, 3]},
                       left_options={"column_labels": labels}, column_labels=labels)
    response = compare(tools)
    assert tools.comparison_receipts[0]["variables"][0]["recommendation"] == "retain_master"
    assert "recommendation" not in response["evidence_text"]
    value = report("pooled_cross_section", [document(tools, "The files contain separate male and female survey samples in the same year.")])
    value["datasets"][0].update(population="men", population_scope="subsample")
    value["datasets"][1].update(population="women", population_scope="subsample")
    assert submit(tools, value)["status"] == "needs_review"
    weight = next(f for f in tools.submitted["shared_variable_findings"] if f["variable"] == "wgt")
    assert weight["status"] == "equal"
    assert weight["recommendation"] == "review"
    assert "Preserve each sample" in weight["scope_note"]
    assert "retain_master" not in json.dumps(tools.submitted)
    assert "retain_master" not in json.dumps(list(tools.sources.values()))
    assert "retain_master" not in (tools.metadata_dir / ca.JOURNAL_JSON).read_text()


def test_changed_compared_data_retires_equality_receipts(tmp_path):
    tools = real_tools(tmp_path, {"id": [1, 2], "wgt": [2, 3]}, {"id": [1, 2], "wgt": [2, 3]})
    compare(tools)
    import struct
    path = tools.stata_dir / "b.dta"
    stamp, raw = path.stat(), path.read_bytes()
    old = struct.pack("<d", 3.0)
    assert old in raw
    path.write_bytes(raw.replace(old, struct.pack("<d", 4.0)))
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    value = report("modular", [document(tools, "The files contain complementary questionnaires for the same people.")])
    assert submit(tools, value)["status"] == "refused"
    assert not tools.comparison_receipts
    assert not any(s["kind"] == "comparison" for s in tools.sources.values())


def test_v1_historical_report_renders_but_cannot_be_submitted(tmp_path):
    tools = make_tools(tmp_path)
    historical = report()
    historical["schema_version"] = 1
    historical.pop("overall_judgment")
    historical.pop("release_relationships")
    for dataset in historical["datasets"]:
        for key in ("role", "topics", "population_scope", "period_start", "evidence"):
            dataset.pop(key)
    historical["relationships"][0].pop("master_recommendation")
    text = ca._markdown({"status": "needs_review", "classification": historical})
    assert "Not assessed in this historical report" in text
    assert submit(tools, historical)["status"] == "refused"


@pytest.mark.parametrize("unknown", ["unknown", " Not established ", "not assessed"])
def test_equal_values_with_unknown_period_cannot_recommend_retention(tmp_path, unknown):
    labels = {"id": "Person identifier", "wgt": "Person weight"}
    tools = real_tools(tmp_path, {"id": [1, 2], "wgt": [2, 3]}, {"id": [1, 2], "wgt": [2, 3]},
                       left_options={"column_labels": labels}, column_labels=labels)
    compare(tools)
    value = report("modular", [document(tools, "The modules concern the same target population but interview dates are not specified.")])
    for dataset in value["datasets"]:
        dataset["period"] = unknown
    assert submit(tools, value)["status"] == "needs_review"
    weight = next(f for f in tools.submitted["shared_variable_findings"] if f["variable"] == "wgt")
    assert weight["status"] == "equal" and weight["recommendation"] == "review"


def test_modular_start_without_employment_topics_flags_review(tmp_path):
    tools = make_tools(tmp_path)
    value = report("modular", [document(tools, "The modules concern different questionnaire subjects for the same population.")])
    value["datasets"][0]["topics"] = ["demographics"]
    assert submit(tools, value)["status"] == "needs_review"
    assert "not established" in tools.submitted["relationships"][0]["master_recommendation"]["employment_topic_check"]


def test_failed_comparison_markdown_explains_key_diagnostics(tmp_path):
    tools = real_tools(tmp_path, {"id": [1, 1], "wgt": [2, 3]}, {"id": [1, 2], "wgt": [2, 3]})
    compare(tools)
    value = report("modular", [document(tools, "The files contain complementary questionnaires for the same people.")])
    assert submit(tools, value)["status"] == "needs_review"
    markdown = ca._markdown({"status": "needs_review", "classification": tools.submitted, "sources": list(tools.sources.values())})
    assert "Duplicate identifier rows | 2 | 0" in markdown
    assert "Comparison issue:" in markdown
    assert "Not assessed" in markdown
    assert "None" not in markdown


def test_no_submission_still_retires_changed_comparison_sources(tmp_path):
    import struct
    tools = real_tools(tmp_path, {"id": [1, 2], "wgt": [2, 3]}, {"id": [1, 2], "wgt": [2, 3]})
    def act(dispatch):
        session = dispatch.__self__
        assert compare(session)["status"] == "read"
        path = session.stata_dir / "b.dta"
        stamp, raw = path.stat(), path.read_bytes()
        old = struct.pack("<d", 3.0)
        assert old in raw
        path.write_bytes(raw.replace(old, struct.pack("<d", 4.0)))
        os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    factory = lambda p, s, schemas, dispatch: Runner(dispatch, act)
    result = ca.run_session(tools.survey.root, tools.metadata_dir, stata_dir=tools.stata_dir,
                            runner_factory=factory, request_cap=1)
    assert result["status"] == "failed" and result["classification"] is None
    assert not any(s["kind"] == "comparison" for s in result["sources"])
