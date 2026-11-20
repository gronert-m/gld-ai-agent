"""The codebook map: variable blocks for a survey with no questionnaire file.

Added (2026-10-17, codebook map). Owner, 2026-10-17: "Can you also add a doc
map? So if there's no questionnaire, you can use create a doc map out of the
codebook." Every survey, file, variable and count here is invented. No model
call and no network call happens: the paid map uses the scripted adapter of
docmap_fakes. Both directions are tested:

* with no questionnaire file, a PDF codebook (typed, or with no doc-check
  type) is offered for the paid map with the estimate, and a scripted
  answer gives one block for each variable entry; a Word codebook gets its
  blocks from code with no call;
* an Excel, CSV or text file gets no map (CHANGED 2026-11-16, owner rule:
  the doc map runs only for PDF and Word files);
* a survey with a questionnaire gets the documents and the rules of before;
* a long codebook is cut by the page limits, a failed chunk keeps the
  others, and two failed chunks in a row stop the step;
* a DDI-made PDF stays out.
"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import docmap_fakes as fakes  # noqa: E402
import docmap_blocks as blocks  # noqa: E402
import docmap_mapper as mapper  # noqa: E402
import docmap_store as store  # noqa: E402
import docmap_use as use  # noqa: E402
import docmap_view as view  # noqa: E402
import document_access  # noqa: E402
import section_session as session  # noqa: E402

TECHNICAL = ("TST_2024_LFS_V01_M", "Doc", "Technical")
CODEBOOK = [
    fakes.page("Q101 Sex of the person", "1 Male", "2 Female",
               "Q102 Age in completed years"),
    fakes.page("Q201 Worked for pay in the last 7 days", "1 Yes", "2 No",
               "Q202 Looked for work", "1 Yes", "2 No"),
    fakes.page("Q301 Main occupation code", "Q302 Monthly earnings"),
]


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setenv("GLD_ATTACH_MAX_PAGES", "25")
    monkeypatch.setenv("GLD_HEAVY_PAGE_TOKENS", "1500")
    document_access.clear_cache()
    yield
    document_access.clear_cache()


def block(block_id, agent, page, first, last, end_page=None):
    return {"block_id": block_id, "kind": "question", "agent": agent,
            "page": page, "first_line": first,
            "end_page": page if end_page is None else end_page, "last_line": last}


def answer(file="codebook.pdf", items=None):
    items = items if items is not None else [
        block("Q101", "DEM", 1, 1, 3), block("Q102", "DEM", 1, 4, 4),
        block("Q201", "LS", 2, 1, 3), block("Q202", "LS", 2, 4, 6),
        block("Q301", "OCC", 3, 1, 1), block("Q302", "WAGE", 3, 2, 2)]
    sections = {}
    for item in items:
        if item["agent"]:
            sections.setdefault(item["agent"], {"blocks": []})["blocks"].append(item["block_id"])
    return {"documents": [{"file": file, "summary": "The codebook.",
                           "blocks": items, "sections": sections}]}


def survey_with(tmp_path, *, questionnaires=None, technical=None, name="TST_2024_LFS"):
    return fakes.make_survey(tmp_path, name, questionnaires=questionnaires or {},
                             technical=technical if technical is not None
                             else {"codebook.pdf": CODEBOOK})


def technical(survey):
    return survey.joinpath(*TECHNICAL)


def mapped(tmp_path, response=None):
    survey = survey_with(tmp_path)
    plan = mapper.prepare(survey, copy_from_siblings=False)
    adapter = fakes.scripted_adapter([answer() if response is None else response])
    result = mapper.run_map(plan, adapter)
    held = store.load(plan.folder, plan.documents[0].sha256)
    return survey, plan, adapter, result, held


def write_xlsx(path, rows):
    import openpyxl  # noqa: PLC0415

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Codes"
    for row in rows:
        sheet.append(row)
    path.parent.mkdir(parents=True, exist_ok=True)
    book.save(path)
    return path


def write_docx(path, lines):
    """An invented Word file with one paragraph for each line."""
    import docx  # noqa: PLC0415

    document = docx.Document()
    for line in lines:
        document.add_paragraph(line)
    path.parent.mkdir(parents=True, exist_ok=True)
    document.save(path)
    return path


# An invented Word codebook: a heading line, then one line for each variable
# and its value codes. The name stands alone before two spaces.
WORD_CODEBOOK = ["The codebook of the invented survey",
                 "sex  Sex of the person", "1 Male", "2 Female",
                 "age  Age in years", "emp  Worked last week", "1 Yes", "2 No"]


LONG_FORM = [["Variable", "Label", "Value", "Value label"],
             ["sex", "Sex of the person", None, None], [None, None, 1, "Male"],
             [None, None, 2, "Female"], ["age", "Age in years", None, None],
             ["emp", "Worked last week", 1, "Yes"], [None, None, 2, "No"]]


# ---------------------------------------------------------------------------
# the documents
# ---------------------------------------------------------------------------


def test_no_questionnaire_makes_a_typed_or_untyped_pdf_a_codebook(tmp_path):
    survey = survey_with(tmp_path, technical={
        "codebook.pdf": CODEBOOK, "untyped.pdf": CODEBOOK[:1] + [fakes.page("Note")],
        "report.pdf": [fakes.page("Annual report", "Table 1")],
        "layout.pdf": [fakes.page("Data layout", "AGE 1-2")]})
    fakes.write_reviews(survey, {technical(survey) / "codebook.pdf": "codebook",
                                 technical(survey) / "report.pdf": "annual_report",
                                 technical(survey) / "layout.pdf": "data_layout"})
    found = {item.file: (item.model, item.codebook) for item in mapper.documents_to_map(survey)}
    assert found == {"codebook.pdf": (True, True), "untyped.pdf": (True, True),
                     "layout.pdf": (True, False)}
    assert not mapper.has_questionnaire(survey)


def test_with_a_questionnaire_the_list_is_the_list_of_before(tmp_path):
    # The same Doc/Technical files beside a questionnaire. The list equals
    # the list of origin/harmonization-2 (9146cf39): the untyped PDF is left
    # out and the codebook gets the free outline only.
    survey = survey_with(tmp_path, questionnaires={"main.pdf": [fakes.page("A1 Age")]},
                         technical={"codebook.pdf": CODEBOOK,
                                    "untyped.pdf": [fakes.page("Note")]})
    write_xlsx(technical(survey) / "codes.xlsx", LONG_FORM)
    write_docx(technical(survey) / "codes.docx", WORD_CODEBOOK)
    fakes.write_reviews(survey, {technical(survey) / "codebook.pdf": "codebook",
                                 technical(survey) / "codes.xlsx": "codebook",
                                 technical(survey) / "codes.docx": "codebook"})
    listed = [(item.folder, item.file, item.doc_type, item.model, item.kind, item.codebook)
              for item in mapper.documents_to_map(survey)]
    # CHANGED (2026-11-16, PDF and Word only): the Excel codebook leaves the
    # list. The Word codebook keeps the free outline.
    assert listed == [("Questionnaires", "main.pdf", None, True, "pdf", False),
                      ("Technical", "codebook.pdf", "codebook", False, "pdf", False),
                      ("Technical", "codes.docx", "codebook", False, "text", False)]
    plan = mapper.prepare(survey, copy_from_siblings=False)
    assert plan.coded == []
    # The light questionnaire is read whole, as on the base: no paid map.
    assert [item.file for item in plan.to_map] == [] and not plan.groups
    held = store.load(plan.folder, plan.documents[1].sha256)
    assert held["status"] == store.OUTLINE_ONLY and "blocks" not in held


def test_a_ddi_made_pdf_stays_out(tmp_path):
    survey = survey_with(tmp_path, technical={
        "codebook.pdf": CODEBOOK,
        "ddi-documentation-english.pdf": [fakes.page("Variable lfs_age", "Age")]})
    (technical(survey) / "survey.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<codeBook xmlns="ddi:codebook:2_5"><fileDscr ID="F1"><fileTxt>'
        "<fileName>invented.dta</fileName></fileTxt></fileDscr><dataDscr>"
        '<var ID="V1" name="lfs_age" files="F1"><labl>Age</labl></var>'
        "</dataDscr></codeBook>\n", encoding="utf-8")
    names = [item.file for item in mapper.documents_to_map(survey)]
    assert names == ["codebook.pdf"]


# ---------------------------------------------------------------------------
# the paid map of a PDF codebook
# ---------------------------------------------------------------------------


def test_the_box_states_the_estimate_and_names_variables(tmp_path):
    survey = survey_with(tmp_path)
    plan = mapper.prepare(survey, copy_from_siblings=False)
    document = plan.documents[0]
    assert document.codebook and document.reading["mode"] == "blocks"
    assert document.reading["reason"] == blocks.CODEBOOK
    assert [item.file for item in plan.to_map] == ["codebook.pdf"]
    assert len(plan.groups) == plan.max_calls == 1
    tokens_in, tokens_out = mapper.estimate(plan)
    lines = mapper.consent_lines(plan)
    assert lines[0] == "The model reads 3 pages once and marks each variable."
    assert lines[1] == f"About {tokens_in:,} input and {tokens_out:,} output tokens (estimated)."
    assert tokens_in > 0 and tokens_out == mapper.OUTPUT_TOKENS_PER_CALL
    assert view.consent_title(plan) == "map codebook.pdf"
    assert view.decision_lines(plan) == ["codebook.pdf   3 pages   codebook   read by variable"]
    # Nothing is sent before the yes: the saved map is the free outline.
    held = store.load(plan.folder, document.sha256)
    assert held["status"] == store.OUTLINE_ONLY


def test_a_scripted_answer_gives_one_block_for_each_variable(tmp_path):
    survey, plan, adapter, result, held = mapped(tmp_path)
    assert result.mapped == ["codebook.pdf"] and result.calls == 1
    assert len(adapter.scripted.requests) == 1
    sent = json.dumps(adapter.scripted.requests[0])
    assert "variable entries of a survey codebook" in sent
    assert "1: Q101 Sex of the person" in sent
    assert held["status"] == store.MAPPED
    assert held["reading"]["reason"] == blocks.CODEBOOK
    assert [item["block_id"] for item in held["blocks"]] == ["Q101", "Q102", "Q201", "Q202", "Q301", "Q302"]
    assert held["sections"]["LS"]["blocks"] == ["Q201", "Q202"]
    assert held["sections"]["LS"]["pages"] == [[2, 2], [2, 2]]
    assert held["receipt"]["prompt_sha256"] == mapper.codebook_prompt_sha256()
    assert store.is_valid(held, mapper.prompt_sha256())
    assert blocks.has_blocks(held) and blocks.is_codebook(held)
    assert view.map_lines(held)[:3] == ["✓ codebook.pdf   6 variables mapped",
                                        "  DEM   2 variables   page 1",
                                        "  LS    2 variables   page 2"]
    # The next readiness run asks nothing: the map is ready.
    again = mapper.prepare(survey, copy_from_siblings=False)
    assert again.ready == ["codebook.pdf"] and not again.groups


def test_the_codebook_hash_is_its_own(tmp_path):
    _, plan, _, _, held = mapped(tmp_path)
    current = mapper.prompt_sha256()
    assert len({mapper.codebook_prompt_sha256(), mapper.block_prompt_sha256(), current}) == 3
    stale = json.loads(json.dumps(held))
    stale["receipt"]["prompt_sha256"] = mapper.block_prompt_sha256()
    assert not store.is_valid(stale, current)
    # The other direction: a question map keeps its hash.
    question = json.loads(json.dumps(held))
    question["reading"]["reason"] = "dense_text"
    question["receipt"]["prompt_sha256"] = mapper.block_prompt_sha256()
    assert store.is_valid(question, current)


def test_a_broken_answer_keeps_pages(tmp_path):
    _, plan, adapter, result, held = mapped(tmp_path, "not JSON")
    assert len(adapter.scripted.requests) == 1
    assert held["reading"]["mode"] == "pages"
    assert [flag["code"] for flag in held["flags"]] == ["fallback_pages"]
    assert result.stopped == [("codebook.pdf", "map failed: read by pages")]


def test_a_long_codebook_is_cut_and_a_failed_chunk_keeps_the_others(tmp_path, monkeypatch):
    monkeypatch.setattr(mapper, "MAX_CALL_PAGES", 1)
    survey = survey_with(tmp_path)
    plan = mapper.prepare(survey, copy_from_siblings=False)
    assert [[chunk.pages for chunk in group] for group in plan.groups] == [[[1]], [[2]], [[3]]]
    assert mapper.consent_lines(plan)[0] == ("The model reads 3 pages once, in 3 calls, "
                                             "and marks each variable.")
    first = answer(items=[block("Q101", "DEM", 1, 1, 3), block("Q102", "DEM", 1, 4, 4)])
    third = answer(items=[block("Q301", "OCC", 3, 1, 1),
                          # A block outside its chunk is left out.
                          block("Q999", "OCC", 1, 1, 1)])
    adapter = fakes.scripted_adapter([first, "not JSON", third])
    result = mapper.run_map(plan, adapter)
    assert len(adapter.scripted.requests) == 3
    assert result.partial == ["codebook.pdf"]
    assert ("codebook.pdf", "map failed: read by pages") in result.stopped
    held = store.load(plan.folder, plan.documents[0].sha256)
    assert held["status"] == store.PARTIAL
    assert [item["block_id"] for item in held["blocks"]] == ["Q101", "Q102", "Q301"]
    assert view.map_lines(held)[0] == ("✓ codebook.pdf   3 variables mapped; "
                                       "some pages are not mapped")
    # The next run maps only the page that is left.
    again = mapper.prepare(survey, copy_from_siblings=False)
    assert [[chunk.pages for chunk in group] for group in again.groups] == [[[2]]]
    adapter = fakes.scripted_adapter([answer(items=[block("Q201", "LS", 2, 1, 3)])])
    mapper.run_map(again, adapter)
    held = store.load(plan.folder, plan.documents[0].sha256)
    assert held["status"] == store.MAPPED
    assert [item["block_id"] for item in held["blocks"]] == ["Q101", "Q102", "Q201", "Q301"]


def test_a_variable_cut_by_two_chunks_is_one_block(tmp_path, monkeypatch):
    monkeypatch.setattr(mapper, "MAX_CALL_PAGES", 1)
    survey = survey_with(tmp_path)
    plan = mapper.prepare(survey, copy_from_siblings=False)
    adapter = fakes.scripted_adapter([
        answer(items=[block("Q102", "DEM", 1, 4, 4)]),
        answer(items=[block("Q102", "DEM", 2, 1, 1), block("Q201", "LS", 2, 2, 3)]),
        answer(items=[block("Q301", "OCC", 3, 1, 1)])])
    mapper.run_map(plan, adapter)
    held = store.load(plan.folder, plan.documents[0].sha256)
    first = held["blocks"][0]
    assert (first["block_id"], first["page"], first["end_page"], first["last_line"]) == ("Q102", 1, 2, 1)
    assert [item["block_id"] for item in held["blocks"]] == ["Q102", "Q201", "Q301"]


def test_two_failed_chunks_in_a_row_stop_the_step(tmp_path, monkeypatch):
    monkeypatch.setattr(mapper, "MAX_CALL_PAGES", 1)
    survey = survey_with(tmp_path)
    plan = mapper.prepare(survey, copy_from_siblings=False)
    adapter = fakes.scripted_adapter(["not JSON", {"documents": []}])
    result = mapper.run_map(plan, adapter)
    # The third chunk is never sent: the script holds two answers only.
    assert len(adapter.scripted.requests) == 2
    assert result.stop_reason == "2 call groups in a row gave no usable map"
    # The other direction: a good chunk between two failures resets the count.
    survey = survey_with(tmp_path, name="TST_2023_LFS")
    plan = mapper.prepare(survey, copy_from_siblings=False)
    adapter = fakes.scripted_adapter(["not JSON", answer(items=[block("Q201", "LS", 2, 1, 3)]),
                                      "not JSON"])
    result = mapper.run_map(plan, adapter)
    assert len(adapter.scripted.requests) == 3 and result.stop_reason == ""


def test_the_step_limit_still_stops_the_calls(tmp_path, monkeypatch):
    monkeypatch.setattr(mapper, "MAX_CALL_PAGES", 1)
    monkeypatch.setattr(mapper, "MAX_STEP_CALLS", 1)
    survey = survey_with(tmp_path)
    plan = mapper.prepare(survey, copy_from_siblings=False)
    adapter = fakes.scripted_adapter([answer(items=[block("Q101", "DEM", 1, 1, 3)])])
    result = mapper.run_map(plan, adapter)
    assert len(adapter.scripted.requests) == 1
    assert result.stop_reason == "the step reached its limit of 1 model calls"


# ---------------------------------------------------------------------------
# the free blocks of a row codebook
# ---------------------------------------------------------------------------


def test_a_word_codebook_gets_free_blocks_with_no_call(tmp_path):
    # CHANGED (2026-11-16, PDF and Word only): this test used an Excel and a
    # CSV codebook. Only a Word file gets the free blocks now.
    survey = survey_with(tmp_path, technical={})
    write_docx(technical(survey) / "codes.docx", WORD_CODEBOOK)
    plan = mapper.prepare(survey, copy_from_siblings=False)
    assert not plan.groups and plan.coded == ["codes.docx"]
    assert mapper.summary_line(plan, None) == "1 codebook read by variable for free; no paid map is needed"
    held = store.load(plan.folder, plan.documents[0].sha256)
    assert held["status"] == store.MAPPED and held["receipt"]["calls"] == 0
    assert held["document"]["kind"] == "text"
    assert held["reading"]["reason"] == blocks.CODEBOOK_ROWS
    assert store.is_valid(held, mapper.prompt_sha256())
    assert [item["block_id"] for item in held["blocks"] if item["kind"] == "question"] \
        == ["sex", "age", "emp"]
    sex = held["blocks"][0]
    assert (sex["block_id"], sex["first_line"], sex["last_line"]) == ("sex", 2, 4)
    assert view.map_lines(held) == ["✓ codes.docx   3 variables mapped for free"]
    assert view.decision_lines(plan) == ["codes.docx   3 variables   read by variable, free"]
    # A second run writes nothing new.
    before = {path.name: path.stat().st_mtime_ns for path in plan.folder.glob("*.json")}
    mapper.prepare(survey, copy_from_siblings=False)
    assert before == {path.name: path.stat().st_mtime_ns for path in plan.folder.glob("*.json")}


def test_an_excel_csv_or_text_codebook_gets_no_map(tmp_path):
    # Added (2026-11-16, PDF and Word only). Owner rule: the doc map runs
    # only for PDF and Word files. Each file holds a variable list that gave
    # free blocks before the rule, and a workbook has two tabs.
    survey = survey_with(tmp_path, technical={})
    write_xlsx(technical(survey) / "codes.xlsx", LONG_FORM)
    write_workbook(technical(survey) / "tabs.xlsx",
                   [("Household", LONG_LAYOUT[:3]), ("Person", LONG_LAYOUT[3:])])
    (technical(survey) / "codes.csv").write_text(
        "name,label,codes\nsex,Sex,1=Male; 2=Female\nage,Age,\nemp,Worked,1 Yes; 2 No\n",
        encoding="utf-8")
    (technical(survey) / "codes.txt").write_text(
        "SEX\tSex\n\t1 Male\nAGE  Age\nEMP: Work\n", encoding="utf-8")
    assert mapper.documents_to_map(survey) == []
    plan = mapper.prepare(survey, copy_from_siblings=False)
    assert plan.documents == [] and plan.coded == [] and plan.outlined == []
    assert not plan.groups and view.decision_lines(plan) == []
    assert mapper.summary_line(plan, None) == "light documents are read whole; no paid map is needed"
    # No outline and no block map is saved.
    assert not plan.folder.is_dir() or not list(plan.folder.glob("*.json"))
    # The harmonization run builds no blocks in memory either.
    for name in ("codes.xlsx", "tabs.xlsx", "codes.csv", "codes.txt"):
        path = technical(survey) / name
        sha = mapper._digest(path)
        assert document_access.codebook_file_info(survey, path, sha) == {}


def test_a_pdf_and_a_word_codebook_keep_their_map(tmp_path):
    # Added (2026-11-16, PDF and Word only): the other direction. An Excel
    # file beside them changes nothing.
    survey = survey_with(tmp_path)
    write_docx(technical(survey) / "codes.docx", WORD_CODEBOOK)
    write_xlsx(technical(survey) / "codes.xlsx", LONG_FORM)
    found = [(item.file, item.kind, item.model, item.codebook)
             for item in mapper.documents_to_map(survey)]
    assert found == [("codebook.pdf", "pdf", True, True), ("codes.docx", "text", False, True)]
    plan = mapper.prepare(survey, copy_from_siblings=False)
    assert [item.file for item in plan.to_map] == ["codebook.pdf"]
    assert plan.coded == ["codes.docx"]
    assert view.decision_lines(plan) == [
        "codebook.pdf   3 pages   codebook   read by variable",
        "codes.docx   3 variables   read by variable, free"]
    path = technical(survey) / "codes.docx"
    info = document_access.codebook_file_info(survey, path, mapper._digest(path))
    assert info["by_blocks"] and info["mapped"] == 3


def test_an_excel_questionnaire_still_counts_as_a_questionnaire(tmp_path):
    # Added (2026-11-16, PDF and Word only): the map rule does not change
    # which file counts as a questionnaire. With an Excel questionnaire, the
    # untyped PDF in Doc/Technical is no codebook, as before the rule.
    survey = survey_with(tmp_path, technical={"untyped.pdf": CODEBOOK})
    folder = survey / "TST_2024_LFS_V01_M" / "Doc" / "Questionnaires"
    write_xlsx(folder / "main.xlsx", LONG_FORM)
    assert mapper.has_questionnaire(survey)
    assert mapper.documents_to_map(survey) == []
    # The other direction: with no questionnaire file, the PDF is a codebook.
    (folder / "main.xlsx").unlink()
    assert not mapper.has_questionnaire(survey)
    assert [(item.file, item.codebook) for item in mapper.documents_to_map(survey)] \
        == [("untyped.pdf", True)]


def test_a_word_file_with_no_variable_list_gets_no_blocks(tmp_path):
    # CHANGED (2026-11-16, PDF and Word only): this test used a text file,
    # which gets no map now. A Word file keeps the rule.
    survey = survey_with(tmp_path, technical={})
    write_docx(technical(survey) / "notes.docx",
               ["The survey covers every household.", "The survey covers every region."])
    plan = mapper.prepare(survey, copy_from_siblings=False)
    assert plan.coded == [] and not plan.groups
    held = store.load(plan.folder, plan.documents[0].sha256)
    assert held["status"] == store.OUTLINE_ONLY and "blocks" not in held
    assert view.decision_lines(plan) == ["notes.docx   no variable list found: read whole"]


# Added (2026-10-20, codebook tabs): a codebook in the long layout. The name
# repeats on each value row and the value labels repeat, so no column holds
# names that do not repeat. Every name and label is invented.
LONG_LAYOUT = [["variable", "label", "value", "value_label"],
               ["sex", "Sex", 1, "Male"], ["sex", "Sex", 2, "Female"],
               ["emp", "Worked", 1, "Yes"], ["emp", "Worked", 2, "No"],
               ["look", "Looked for work", 1, "Yes"],
               ["look", "Looked for work", 2, "No"]]


def write_workbook(path, sheets):
    """An invented workbook with one sheet for each (title, rows) pair."""
    import openpyxl  # noqa: PLC0415

    book = openpyxl.Workbook()
    book.remove(book.active)
    for title, found in sheets:
        sheet = book.create_sheet(title)
        for row in found:
            sheet.append(row)
    path.parent.mkdir(parents=True, exist_ok=True)
    book.save(path)
    return path


def csv_text(found):
    return "".join(",".join("" if cell is None else str(cell) for cell in row) + "\n"
                   for row in found)


def test_a_long_layout_word_file_gives_no_blocks_and_one_flag(tmp_path):
    # Added (2026-10-20, codebook tabs), ISSUES.md issue 5. CHANGED
    # (2026-11-16, PDF and Word only): this test used a CSV file, which gets
    # no map now. A Word file keeps the rule. The tab map of a workbook went
    # with the rule, so its tests are gone.
    survey = survey_with(tmp_path, technical={})
    write_docx(technical(survey) / "long.docx",
               ["  ".join(str(cell) for cell in row) for row in LONG_LAYOUT[1:]])
    plan = mapper.prepare(survey, copy_from_siblings=False)
    assert plan.coded == [] and not plan.groups
    held = store.load(plan.folder, plan.documents[0].sha256)
    assert held["status"] == store.OUTLINE_ONLY and "blocks" not in held
    assert [(item["code"], item["said"]) for item in held["flags"]] == [
        (blocks.NO_VARIABLE_COLUMN, blocks.NO_COLUMN_WHOLE)]
    assert blocks.no_column_flag(held) == (
        "This codebook has no variable column that code can read. The agents "
        "read the whole file.")
    assert blocks.tab_count(held) == 0
    assert view.map_lines(held) == ["long.docx   no map: read whole",
                                    "⚑ " + blocks.NO_COLUMN_WHOLE]
    # The other direction: one line for each variable gives blocks and no flag.
    write_docx(technical(survey) / "long.docx", WORD_CODEBOOK)
    plan = mapper.prepare(survey, copy_from_siblings=False)
    held = store.load(plan.folder, plan.documents[0].sha256)
    assert plan.coded == ["long.docx"]
    assert held["flags"] == [] and blocks.no_column_flag(held) is None
    assert [item["block_id"] for item in held["blocks"]] == ["sex", "age", "emp"]


def test_a_tab_map_saved_before_the_rule_still_counts_its_tabs():
    # Added (2026-11-16, PDF and Word only). Code makes no tab map now, but
    # a map saved before the rule keeps its count in the map views.
    old = {"status": store.MAPPED,
           "reading": {"mode": "blocks", "reason": blocks.CODEBOOK_ROWS},
           "blocks": [{"block_id": "Household", "kind": blocks.TAB_KIND, "sheet": "Household"},
                      {"block_id": "Person part 1", "kind": blocks.TAB_KIND, "sheet": "Person"},
                      {"block_id": "Person part 2", "kind": blocks.TAB_KIND, "sheet": "Person"}]}
    assert blocks.tab_count(old) == 2
    assert not hasattr(blocks, "tab_blocks")
    # The other direction: a map of variable blocks has no tab.
    old["blocks"][0]["kind"] = "question"
    assert blocks.tab_count(old) == 0


def test_the_readme_of_the_survey_is_no_codebook(tmp_path):
    survey = survey_with(tmp_path, technical={})
    technical(survey).mkdir(parents=True, exist_ok=True)
    text = "Source:  the office\nYear:  2024\nAccess:  website\nContact:  none\n"
    readme = technical(survey) / "Where is this data from - ReadMe.txt"
    readme.write_text(text, encoding="utf-8")
    assert mapper.documents_to_map(survey) == []
    assert not mapper.is_codebook_file(readme, None)
    # The other direction: the same lines in another file give blocks.
    # CHANGED (2026-11-16, PDF and Word only): the other file was a text
    # file, which gets no map now. It is a Word file.
    write_docx(technical(survey) / "keys.docx", text.splitlines())
    assert mapper.is_codebook_file(technical(survey) / "keys.docx", None)
    plan = mapper.prepare(survey, copy_from_siblings=False)
    assert [item.file for item in plan.documents] == ["keys.docx"]
    assert plan.coded == ["keys.docx"]


def rows(*texts, sheet=None, csv=False):
    return [SimpleNamespace(sheet=sheet, place=(f"row {n}" if csv else
                                                f"{sheet} row {n}" if sheet else f"line {n}"),
                            text=text, line=lambda text=text: text)
            for n, text in enumerate(texts, 1)]


def test_the_name_column_is_decided_by_structure():
    # A unique label column on the right does not win over the names.
    found = blocks.row_blocks(rows("A: Variable | B: Label | D: Value label",
                                   "A: sex | B: Sex", "C: 1 | D: Male", "C: 2 | D: Female",
                                   "A: age | B: Age", "A: emp | B: Work", "C: 1 | D: Yes",
                                   sheet="Codes"))
    assert [(item["block_id"], item["first_line"], item["last_line"]) for item in found] == [
        ("Variable", 1, 1), ("sex", 2, 4), ("age", 5, 5), ("emp", 6, 7)]
    # A first column of numbers is no name column.
    found = blocks.row_blocks(rows("1 | q1 | Sex", "2 | q2 | Age", "3 | q3 | Work", csv=True))
    assert [item["block_id"] for item in found] == ["q1", "q2", "q3"]
    # A text line starts a variable when its first word stands alone.
    found = blocks.row_blocks(rows("SEX\tSex", "\t1 Male", "AGE  Age", "EMP: Work"))
    assert [(item["block_id"], item["last_line"]) for item in found] == [
        ("SEX", 2), ("AGE", 3), ("EMP", 4)]


def test_names_that_repeat_or_too_few_names_give_no_blocks():
    assert blocks.row_blocks(rows("yes | 1", "no | 2", "yes | 1", "no | 2", csv=True)) is None
    assert blocks.row_blocks(rows("q1 | Sex", "q2 | Age", csv=True)) is None
    assert blocks.row_blocks(rows("The survey covers every household.",
                                  "The survey covers every region.")) is None
    assert blocks.row_blocks([]) is None


def test_a_name_finds_its_blocks_in_any_case_with_its_repeats():
    found = blocks.row_blocks(rows("A: hhid | B: Household", "A: sex | B: Sex", "A: age | B: Age",
                                   sheet="Household")
                              + rows("A: HHID | B: Household", sheet="Person"))
    assert [item["block_id"] for item in found] == ["hhid", "sex", "age", "HHID"]
    assert len(blocks.select_variables(found, ["HHID"])) == 2
    assert [item["block_id"] for item in blocks.select_variables(found, ["Sex"])] == ["sex"]
    assert blocks.select_variables(found, ["unknown"]) == []


# ---------------------------------------------------------------------------
# the slice
# ---------------------------------------------------------------------------


def test_the_slice_names_the_variable_blocks_only_from_the_document_set(tmp_path):
    survey, plan, _, _, held = mapped(tmp_path)
    item = {"id": "technical-codebook", "ref": "Doc/Technical/codebook.pdf",
            "sha256": plan.documents[0].sha256}
    given = SimpleNamespace(manifest={"documents": [item]},
                            block_maps={"technical-codebook": held})
    entry = use.slice_for(survey, given, "LS")["documents"][0]
    assert entry["codebook"] == use.CODEBOOK_HINT
    assert (entry["blocks"], entry["pages"], entry["variables"]) == (["Q201", "Q202"], "2", 6)
    assert "questions" not in entry
    other = use.slice_for(survey, given, "GEO")["documents"][0]
    assert "blocks" not in other and "questions" not in other
    # The other direction: a set that does not hold the codebook map (a
    # survey with a questionnaire) gets no slice from it.
    assert use.slice_for(survey, {"documents": [item]}, "LS") is None
    assert view.live_lines(use.slice_for(survey, given, "LS")) == [
        "▶ LS find   reading 2 variables of codebook.pdf (pages 2)"]
