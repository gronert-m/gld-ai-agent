"""prepare(save=False): the plan of the map with no file written.

Added (2026-10-17, doc map before the find). The plan page of the
harmonization run names the map that the run makes before its first find.
The page writes no file before its yes, so it reads the plan with
prepare(save=False). Every survey, file and count here is invented. No
model call happens. Both directions are tested: the dry plan equals the plan
of prepare(), and only prepare() writes the maps and the saved document
hashes.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import docmap_fakes as fakes  # noqa: E402
import docmap_mapper as mapper  # noqa: E402
import docmap_store as store  # noqa: E402
import document_access  # noqa: E402
import prep_paths  # noqa: E402

CODEBOOK = [fakes.page("Q101 Sex of the person", "1 Male", "2 Female"),
            fakes.page("Q201 Worked for pay", "1 Yes", "2 No")]
ROWS = [["Variable", "Label"], ["sex", "Sex"], ["age", "Age"], ["emp", "Worked"]]


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setenv("GLD_ATTACH_MAX_PAGES", "25")
    monkeypatch.setenv("GLD_HEAVY_PAGE_TOKENS", "1500")
    document_access.clear_cache()
    yield
    document_access.clear_cache()


def write_xlsx(path, rows):
    import openpyxl  # noqa: PLC0415

    book = openpyxl.Workbook()
    for row in rows:
        book.active.append(row)
    book.save(path)


def write_docx(path, lines):
    import docx  # noqa: PLC0415

    document = docx.Document()
    for line in lines:
        document.add_paragraph(line)
    document.save(path)


# An invented Word codebook: one line for each variable.
WORD_ROWS = ["sex  Sex", "age  Age", "emp  Worked"]


def snapshot(root):
    return {str(path): path.stat().st_mtime_ns for path in root.rglob("*")}


def shape(plan):
    return (sorted(document.file for document in plan.documents),
            sorted(document.file for document in plan.to_map),
            sorted(plan.outlined), sorted(plan.coded), sorted(plan.ready),
            sorted(plan.copied), len(plan.groups), plan.max_calls)


def test_the_dry_plan_writes_no_file_and_equals_the_plan(tmp_path):
    survey = fakes.make_survey(tmp_path, technical={"codebook.pdf": CODEBOOK})
    technical = survey / "TST_2024_LFS_V01_M" / "Doc" / "Technical"
    # CHANGED (2026-11-16, PDF and Word only): the free map comes from a Word
    # codebook. The Excel codebook gets no map now, so it is in no list.
    write_xlsx(technical / "codes.xlsx", ROWS)
    write_docx(technical / "codes.docx", WORD_ROWS)
    # The folder of the saved document hashes exists, so a walk that saves
    # would write doc-hashes.json.
    hashes = prep_paths.work_folder(survey) / "harmonization"
    hashes.mkdir(parents=True)
    before = snapshot(tmp_path)
    dry = mapper.prepare(survey, save=False)
    assert snapshot(tmp_path) == before
    assert not store.folder_for(survey).exists()
    assert shape(dry) == (["codebook.pdf", "codes.docx"], ["codebook.pdf"],
                          ["codebook.pdf", "codes.docx"], ["codes.docx"], [], [],
                          1, 1)
    # The other direction: prepare() writes the maps and the hashes, and
    # gives the same plan.
    saved = mapper.prepare(survey)
    assert shape(saved) == shape(dry)
    assert store.folder_for(survey).is_dir()
    assert (hashes / "doc-hashes.json").is_file()
    # After the save, the dry plan has no free map left to write.
    again = mapper.prepare(survey, save=False)
    assert "codes.docx" not in again.outlined
    assert [document.file for document in again.to_map] == ["codebook.pdf"]


def test_a_dry_plan_takes_a_sibling_copy_without_writing(tmp_path):
    first = fakes.make_survey(tmp_path, "TST_2023_LFS", technical={"codebook.pdf": CODEBOOK})
    second = fakes.make_survey(tmp_path, "TST_2024_LFS", technical={"codebook.pdf": CODEBOOK})
    plan = mapper.prepare(first, copy_from_siblings=False)
    answer = {"documents": [{"file": "codebook.pdf", "summary": "The codebook.",
                             "blocks": [
                                 {"block_id": "Q101", "kind": "question", "agent": "DEM",
                                  "page": 1, "first_line": 1, "end_page": 1, "last_line": 3},
                                 {"block_id": "Q201", "kind": "question", "agent": "LS",
                                  "page": 2, "first_line": 1, "end_page": 2, "last_line": 3}],
                             "sections": {"DEM": {"blocks": ["Q101"]},
                                          "LS": {"blocks": ["Q201"]}}}]}
    result = mapper.run_map(plan, fakes.scripted_adapter([answer]))
    assert result.mapped == ["codebook.pdf"]
    before = snapshot(second)
    dry = mapper.prepare(second, save=False)
    assert dry.copied == ["codebook.pdf"] and not dry.groups
    assert snapshot(second) == before
    saved = mapper.prepare(second)
    assert saved.copied == ["codebook.pdf"] and not saved.groups
    assert store.load(store.folder_for(second), dry.documents[0].sha256)["status"] == store.MAPPED
