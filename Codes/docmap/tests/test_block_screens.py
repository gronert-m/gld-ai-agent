"""The requested mockups, with invented counts and no model calls."""
import copy
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
import docmap_fakes
import docmap_blocks as blocks
import docmap_mapper as mapper
import docmap_store as store
import docmap_use as use
import docmap_view as view
import document_access
import plan_page
import questionnaire_set

GOLDEN = Path(__file__).parent / "golden"


def mock_map():
    held = {"document": {"file": "main.pdf", "sha256": "a" * 64},
            "status": "mapped", "reading": {"mode": "blocks"}, "blocks": [{"kind": "question"}] * 58,
            "sections": {}, "flags": []}
    for agent, ids, page, last in [("SUR", "A1-A6", 1, 1), ("DEM", "A7-A15", 1, 1),
                                  ("EDU", "C1-C8", 2, 2), ("LS", "B1-B24", 2, 3),
                                  ("JOB", "B25-B40", 3, 3), ("WAGE", "B41-B44", 3, 3)]:
        held["sections"][agent] = {"blocks": [ids], "pages": [[page, last]]}
    held["sections"]["EDU"]["min_age"] = {"value": 5}
    held["sections"]["LS"].update(min_age={"value": 15}, reference_period={"value": "last 7 days"}, skip_rules={"page": 2})
    return held


def screen_text():
    dense = {"mode": "blocks", "measures": {"pages": 3, "attach_estimate": 145000, "blocks_estimate": 32000}}
    light = {"mode": "attach", "measures": {"pages": 1}}
    docs = [mapper.Document(Path("main.pdf"), "a" * 64, "Questionnaires", None, True, reading=dense),
            mapper.Document(Path("roster.pdf"), "b" * 64, "Questionnaires", None, True, reading=light)]
    plan = mapper.Plan(Path("survey"), Path("maps"), documents=docs, to_map=docs[:1],
                       groups=[[mapper.Chunk(docs[0], [1, 2, 3], 0, 0)]])
    lines = ["DOC MAP", *view.decision_lines(plan), "billable step: " + view.consent_title(plan)]
    with mock.patch.object(mapper, "estimate", return_value=(18000, 3000)):
        lines.extend(mapper.consent_lines(plan))
    lines.append("Type yes to run it (Enter skips):")
    lines.extend(["", *view.map_lines(mock_map())])
    failed = {"document": {"file": "main.pdf"}, "reading": {"mode": "pages"}}
    blocks.flag(failed, "fallback_pages")
    scan = {"document": {"file": "annex.pdf"}, "reading": {"mode": "pages"}}
    blocks.flag(scan, "scan_page", page=3)
    lines.extend(["", *view.map_lines(failed), *view.map_lines(scan)])
    lines.extend(["", *view.live_lines({"section": "LS", "documents": [{"blocks": ["B1-B24"], "pages": "2-3"}]})])
    blocks.flag(failed, "read_past", agent="LS", page=1)
    lines.append("⚑ " + failed["flags"][-1]["said"])
    return "\n".join(lines) + "\n"


def plan_text(no_map=False):
    stream = io.StringIO()
    screen = plan_page.Screen(stream=stream, plain=True, clock=lambda: "11:23:45")
    page = plan_page.PlanPage(screen, SimpleNamespace(survey=Path("<survey folder>")), "TST", confirmation_only=True)
    files = [SimpleNamespace(name="main.pdf", ref="main.pdf", pdf=True, pages=3),
             SimpleNamespace(name="roster.pdf", ref="roster.pdf", pdf=True, pages=1)]
    held = SimpleNamespace(files=files, duplicates=[], count=2, pages=4)
    readings = {"main.pdf": {"reading": {"mode": "blocks"}, "by_blocks": not no_map, "mapped": 58},
                "roster.pdf": {"reading": {"mode": "attach"}}}
    plan = document_access.PlanView(attached=frozenset({"main.pdf", "roster.pdf"} if no_map else {"roster.pdf"}),
                                    listed=not no_map, readings=readings)
    with mock.patch.object(questionnaire_set, "read_set", return_value=held), mock.patch.object(page, "_document_view", return_value=plan):
        page.questionnaires()
    return stream.getvalue()


def recall_text(tmp_path):
    held = mock_map()
    blocks.flag(held, "read_past", agent="LS", page=1)
    scan = {"document": {"file": "annex.pdf", "sha256": "b" * 64}, "reading": {"mode": "pages"}}
    blocks.flag(scan, "scan_page", page=3)
    light = {"document": {"file": "roster.pdf", "sha256": "c" * 64}, "reading": {"mode": "attach"}}
    for record in (held, scan, light):
        store.save(tmp_path, record)
    return "\n".join(use.recall_lines(tmp_path)) + "\n"


def test_map_and_live_golden():
    assert screen_text() == (GOLDEN / "blocks-map.txt").read_text()


def test_plan_golden():
    assert plan_text() == (GOLDEN / "blocks-plan.txt").read_text()


def test_missing_map_plan_golden():
    assert plan_text(True) == (GOLDEN / "blocks-no-map.txt").read_text()


def test_recall_golden(tmp_path):
    assert recall_text(tmp_path) == (GOLDEN / "blocks-recall.txt").read_text()


def test_marks_get_the_requested_colors():
    colors = []
    view.show_lines(["✓ main.pdf", "⚑ read whole", "  ⚑ scan", "  LS"], lambda text: None,
                    lambda color, text: colors.append(color) or text)
    assert colors == ["g", "y", "y"]
