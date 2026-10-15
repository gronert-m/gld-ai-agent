"""Invented PDFs and scripted calls only. No paid call or network."""
import copy
import hashlib
import json
import os
import sys
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import docmap_fakes as fakes
import docmap_blocks as blocks
import docmap_mapper as mapper
import docmap_store as store
import docmap_use as use
import docmap_view as view
import document_access
import section_session as session


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setenv("GLD_ATTACH_MAX_PAGES", "25")
    monkeypatch.setenv("GLD_HEAVY_PAGE_TOKENS", "1500")
    document_access.clear_cache()
    yield
    document_access.clear_cache()


def dense_page():
    return "\n".join(f"Question line {i}: " + "word " * 38 for i in range(1, 41))


def answer():
    return {"documents": [{"file": "main.pdf", "summary": "The main form.",
            "blocks": [{"block_id": "B12", "kind": "question", "agent": "LS",
                        "page": 2, "first_line": 14, "end_page": 2, "last_line": 22}],
            "sections": {"LS": {"blocks": ["B12"],
                        "anchor": {"page": 2, "quote": "Question line 14:"},
                        "filter": [], "skip_rules": None, "min_age": None,
                        "reference_period": None, "universe": None, "not_printed": []}}}]}


def mapped(tmp_path, response=None, *, scan=False):
    survey = fakes.make_survey(tmp_path, questionnaires={"main.pdf": [dense_page(), dense_page(), "" if scan else dense_page()]})
    plan = mapper.prepare(survey, copy_from_siblings=False)
    adapter = fakes.scripted_adapter([answer() if response is None else response])
    result = mapper.run_map(plan, adapter)
    doc = plan.documents[0]
    return survey, plan, adapter, result, store.load(plan.folder, doc.sha256)


def provider(plan, held):
    doc = plan.documents[0]
    manifest = {"id": "main", "sha256": doc.sha256, "size": doc.path.stat().st_size,
                "ref": doc.path.name, "pages": 3}
    return session.QuestionnaireToolProvider({"questionnaires": {"documents": [manifest]}},
        {"main": doc.path}, page_form="once", attached=(),
        block_maps={"main": held}, map_folder=plan.folder)


def test_dense_blocks_light_attach_and_no_paid_map(tmp_path):
    survey = fakes.make_survey(tmp_path, questionnaires={"main.pdf": [dense_page()] * 3,
                                                       "roster.pdf": [fakes.page("Name and age")]})
    plan = mapper.prepare(survey, copy_from_siblings=False)
    modes = {doc.file: doc.reading["mode"] for doc in plan.documents}
    assert modes == {"main.pdf": "blocks", "roster.pdf": "attach"}
    assert [doc.file for doc in plan.to_map] == ["main.pdf"]
    assert len(plan.groups) == plan.max_calls == 1
    light = fakes.make_survey(tmp_path, "LIT_2024_LFS", questionnaires={"light.pdf": [fakes.page("Age")]})
    assert not mapper.prepare(light).groups


@pytest.mark.parametrize("limit,problem,texts,mode,reason", [
    (0, "", [dense_page()], "pages", "above_attach_limit"),
    (25, "bad", [], "pages", "text_unknown"),
    (25, "", [""], "pages", "text_unknown"),
    (25, "", [fakes.page("Age")], "attach", "light"),
])
def test_free_decision(limit, problem, texts, mode, reason):
    got = blocks.decide(mapper.outline_module.Pages(texts=texts, problem=problem), limit=limit)
    assert (got["mode"], got["reason"]) == (mode, reason)


def test_threshold_can_be_set_and_bad_setting_does_not_stop(monkeypatch):
    import gld_settings
    monkeypatch.setenv("GLD_HEAVY_PAGE_TOKENS", "20000")
    assert blocks.decide(mapper.outline_module.Pages(texts=[dense_page()] * 3))["mode"] == "attach"
    monkeypatch.setenv("GLD_HEAVY_PAGE_TOKENS", "bad")
    assert gld_settings.heavy_page_tokens() == 1500


def test_numbered_lines_one_call_and_slice(tmp_path):
    survey, plan, adapter, result, held = mapped(tmp_path)
    assert result.mapped == ["main.pdf"]
    assert len(adapter.scripted.requests) == 1
    packet, _ = mapper.build_packet(survey.name, plan.groups[0])
    assert "14: Question line 14:" in packet["text"]
    assert held["blocks"][0]["lines_on_page"] == 40
    docs = {"documents": [{"id": "main", "ref": "main.pdf", "sha256": plan.documents[0].sha256}]}
    got = use.slice_for(survey, docs, "LS")["documents"][0]
    assert got["blocks"] == ["B12"] and got["pages"] == "2"


def test_margin_note_and_whole_page_remains_available(tmp_path):
    _, plan, _, _, held = mapped(tmp_path)
    p = provider(plan, held)
    response = p.dispatch("read_blocks", {"document_id": "main", "block_ids": ["B12"]})
    row = json.loads(response)[0]
    assert row["lines"] == "11-25"
    assert row["note"] == "excerpt of page 2, lines 11-25 of 40: read the whole page if the question looks cut"
    assert len(row["text"].splitlines()) == 15
    assert p.whole_read_chars == len(row["text"])
    assert ("main", 2) in p.pages_seen
    assert p.read_pages({"document_id": "main", "pages": [2]}).fresh
    assert {tool["name"] for tool in p.tool_schemas()} >= {"read_blocks", "read_questionnaire_pages"}


@pytest.mark.parametrize("field", ["first_line", "last_line"])
def test_past_end_returns_whole_page(tmp_path, field):
    data = answer()
    data["documents"][0]["blocks"][0][field] = 99
    if field == "first_line":
        data["documents"][0]["blocks"][0]["last_line"] = 100
    _, plan, _, _, held = mapped(tmp_path, data)
    row = json.loads(provider(plan, held).read_blocks({"document_id": "main", "block_ids": ["B12"]}).reply)[0]
    assert row["lines"] == "1-40" and row["note"].startswith("whole page")


@pytest.mark.parametrize("response", ["not JSON", {}, {"documents": []},
                                      {"documents": [{"file": "main.pdf", "blocks": []}]},
                                      {"documents": [{"file": "main.pdf", "blocks": [{"block_id": "bad"}]}]}])
def test_broken_answer_flags_pages_with_no_retry(tmp_path, response):
    _, plan, adapter, result, held = mapped(tmp_path, response)
    assert len(adapter.scripted.requests) == 1
    assert held["reading"]["mode"] == "pages"
    assert [flag["code"] for flag in held["flags"]] == ["fallback_pages"]
    assert result.stopped
    # The current page tools still run after the map failure.
    assert provider(plan, held).read_pages({"document_id": "main", "pages": [1]}).fresh


def test_scan_has_whole_page_image_and_one_flag(tmp_path):
    data = answer()
    data["documents"][0]["blocks"].append({"block_id": "annex", "kind": "table", "agent": "LS",
        "page": 3, "end_page": 3, "first_line": 1, "last_line": 1})
    _, plan, _, _, held = mapped(tmp_path, data, scan=True)
    p = provider(plan, held)
    read = p.read_blocks({"document_id": "main", "block_ids": ["annex"]})
    assert isinstance(read.reply, session.ToolResult)
    assert p.pages_read_as_image == 1
    assert len([f for f in store.load(plan.folder, plan.documents[0].sha256)["flags"] if f["code"] == "scan_page"]) == 1


def test_unknown_id_never_raises(tmp_path):
    _, plan, _, _, held = mapped(tmp_path)
    p = provider(plan, held)
    assert "not in the map" in p.read_blocks({"document_id": "main", "block_ids": ["unknown"]}).reply
    assert p.read_blocks({"document_id": "unknown", "block_ids": ["B12"]}).reply == "not in the map"
    assert p.read_blocks({"document_id": [], "block_ids": ["B12"]}).reply == "not in the map"


def test_blocks_count_in_page_budget(tmp_path):
    _, plan, _, _, held = mapped(tmp_path)
    p = provider(plan, held)
    p.whole_read_chars = session.FILE_READ_BUDGET_CHARS
    read = p.read_blocks({"document_id": "main", "block_ids": ["B12"]})
    assert not read.fresh and p.pages_read == 0


def test_old_map_keeps_pages_and_loads(tmp_path):
    survey, plan, _, _, held = mapped(tmp_path)
    for field in ("blocks", "flags", "reading"):
        held.pop(field, None)
    held["sections"]["LS"].pop("blocks")
    held["receipt"]["prompt_sha256"] = store.PAGE_PROMPT_V1
    store.save(plan.folder, held)
    assert store.is_valid(held, mapper.prompt_sha256())
    docs = {"documents": [{"id": "main", "ref": "main.pdf", "sha256": plan.documents[0].sha256}]}
    assert use.slice_for(survey, docs, "LS")["documents"][0]["pages"] == "2"
    assert not mapper.prepare(survey).groups


def test_read_past_is_persistent_and_added_to_next_slice(tmp_path):
    survey, plan, _, _, held = mapped(tmp_path)
    docs = {"documents": [{"id": "main", "ref": "main.pdf", "sha256": plan.documents[0].sha256}]}
    result = {"questions": [{"document_id": "main", "page": 1}]}
    records = use.recall_check(survey, docs, "LS", result, source="find")
    assert records[0]["flags"][0]["code"] == "read_past"
    use.recall_check(survey, docs, "LS", {"questions": [{"document_id": "main", "page": 2}]}, source="find")
    assert use.slice_for(survey, docs, "LS")["documents"][0]["extra_pages"] == [1]
    again = use.recall_check(survey, docs, "LS", result, source="find")
    assert not again[0]["flags"]


def test_no_full_pdf_attached_after_map_and_attach_before_map(tmp_path):
    survey = fakes.make_survey(tmp_path, questionnaires={"main.pdf": [dense_page()] * 3})
    doc = mapper.documents_to_map(survey)[0]
    shared = {"questionnaires": {"source": "test", "documents": [{"id": "main", "sha256": doc.sha256,
        "size": doc.path.stat().st_size, "ref": str(doc.path.relative_to(survey)), "pages": 3}]}}
    assert document_access.document_set(survey, shared).attached == {"main"}
    plan = mapper.prepare(survey)
    mapper.run_map(plan, fakes.scripted_adapter([answer()]))
    docs = document_access.document_set(survey, shared)
    assert not docs.attached and "main" in docs.block_maps


def test_multi_page_block_and_id_range():
    entry = answer()["documents"][0]
    entry["blocks"][0].update(page=1, end_page=2, first_line=38, last_line=3)
    entry["blocks"].append({**entry["blocks"][0], "block_id": "B13"})
    entry["sections"]["LS"]["blocks"] = ["B12-B13"]
    kept = blocks.keep(entry, [dense_page()] * 3)
    assert len(blocks.select(kept["blocks"], ["B12-B13"])) == 2
    assert blocks.excerpt(kept["blocks"][0], 1, dense_page())["lines"] == "35-40"
    assert blocks.excerpt(kept["blocks"][0], 2, dense_page())["lines"] == "1-6"


def test_stored_and_answer_schemas_accept_new_fields(tmp_path):
    from jsonschema import Draft202012Validator
    data = answer()
    data["documents"][0]["sections"]["LS"]["skip_rules"] = {
        "page": 2, "quote": "Question line 14:", "value": None, "block_id": "B12"}
    assert not mapper.schema_errors(data)
    _, _, _, _, held = mapped(tmp_path, data)
    assert held["sections"]["LS"]["skip_rules"]["block_id"] == "B12"
    Draft202012Validator(json.loads(mapper.MAP_SCHEMA_PATH.read_text())).validate(held)


def test_outline_decision_refreshes_when_attach_limit_changes(tmp_path, monkeypatch):
    survey = fakes.make_survey(tmp_path, questionnaires={"light.pdf": [fakes.page("Age and sex")]})
    monkeypatch.setenv("GLD_ATTACH_MAX_PAGES", "0")
    plan = mapper.prepare(survey)
    assert plan.groups
    monkeypatch.setenv("GLD_ATTACH_MAX_PAGES", "25")
    plan = mapper.prepare(survey)
    assert not plan.groups
    held = store.load(plan.folder, plan.documents[0].sha256)
    assert held["reading"]["mode"] == "attach"


def test_a_read_failure_keeps_page_tools_and_records_one_flag(tmp_path):
    _, plan, _, _, held = mapped(tmp_path)
    p = provider(plan, held)
    with mock.patch.object(p.library, "page_text", side_effect=OSError("invented")):
        read = p.read_blocks({"document_id": "main", "block_ids": ["B12"]})
    assert "read whole pages" in read.reply
    saved = store.load(plan.folder, plan.documents[0].sha256)
    assert saved["reading"]["mode"] == "pages"
    assert [flag["code"] for flag in saved["flags"]] == ["fallback_pages"]
    assert p.read_pages({"document_id": "main", "pages": [2]}).fresh


def test_transport_failure_falls_back(tmp_path):
    survey = fakes.make_survey(tmp_path, questionnaires={"main.pdf": [dense_page()] * 3})
    plan = mapper.prepare(survey)
    result = mapper.run_map(plan, fakes.scripted_adapter([RuntimeError("invented")]))
    assert result.stopped
    held = store.load(plan.folder, plan.documents[0].sha256)
    assert held["reading"]["mode"] == "pages"
    assert len(held["flags"]) == 1


def test_bundled_find_recall_uses_the_union_and_keeps_extra_pages(tmp_path):
    survey, plan, _, _, held = mapped(tmp_path)
    held["sections"]["DEM"] = {"pages": [[1, 1]], "filter": [], "blocks": [], "not_printed": []}
    store.save(plan.folder, held)
    docs = {"documents": [{"id": "main", "ref": "main.pdf", "sha256": plan.documents[0].sha256}]}
    result = {"questions": [{"document_id": "main", "page": p} for p in [1, 2, 3]]}
    records = use.recall_check(survey, docs, "TIER1", result, source="find",
                              sections=["DEM", "LS"])
    assert records[0]["outside"] == [3]
    assert use.slice_for(survey, docs, "LS", extra_agent="TIER1")["documents"][0]["extra_pages"] == [3]
    assert "extra_pages" not in use.slice_for(survey, docs, "LS")["documents"][0]


def test_recall_shows_legacy_maps_alongside_question_maps(tmp_path):
    _, plan, _, _, held = mapped(tmp_path)
    old = copy.deepcopy(held)
    for field in ("blocks", "reading", "flags"):
        old.pop(field)
    old["document"].update(file="old.pdf", sha256="f" * 64)
    old["receipt"]["prompt_sha256"] = store.PAGE_PROMPT_V1
    store.save(plan.folder, old)
    lines = use.recall_lines(plan.folder)
    assert "main.pdf   by question   1 mapped   no flag" in lines
    assert "old.pdf   by page   no flag" in lines
