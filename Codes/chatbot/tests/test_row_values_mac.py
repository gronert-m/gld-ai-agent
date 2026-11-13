"""The Mac app's file tools return no content of a file of approved values.

Added (2026-11-12, saved approved values). The harmonization run saves the
approved values of each variable in Work/harmonization/approved-values. A
person can pick a survey folder as a workspace of the Mac app, so its file
tools can reach that folder. The app uses the vendored copy of
row_values_guard, the same rule as the readiness chat.

Every file and value in here is invented. No model call and no network call
happen.
"""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mac"))
REPO = Path(__file__).resolve().parents[3]

from workspace_tools import WorkspaceTools  # noqa: E402
from gld_bridge import row_values_guard as guard  # noqa: E402

VALUES = ("VALUE_PLANTED_4471_A", "VALUE_PLANTED_4471_B")
FOLDER = "Work/harmonization/approved-values"
PLANTED = FOLDER + "/empstat.jsonl"
# A copy of the values file with another name, outside the folder.
COPY = "Doc/q9.txt"
OTHER = "Work/harmonization/notes.txt"
# A text file in the folder with no record line. The folder rule refuses it.
IN_FOLDER = FOLDER + "/age.txt"


def values_text():
    record = {"attempt": "variables/empstat/attempts/one", "body_sha256": "a" * 64,
              "code": "b" * 64, "rows": len(VALUES), "variable": "empstat"}
    return "\n".join([json.dumps(record, sort_keys=True, separators=(",", ":")),
                      '{"kinds":["str"],"rows":null}',
                      json.dumps(list(VALUES), separators=(",", ":"))]) + "\n"


def workspace(tmp_path, mode="read_only"):
    root = tmp_path.resolve()
    survey, state = root / "survey", root / "state"
    for name in (PLANTED, COPY):
        (survey / name).parent.mkdir(parents=True, exist_ok=True)
        (survey / name).write_text(values_text(), encoding="utf-8")
    (survey / OTHER).write_text("INVENTED_NOTE_ROW of the run\n", encoding="utf-8")
    (survey / IN_FOLDER).write_text(VALUES[0] + "\n", encoding="utf-8")
    return survey, WorkspaceTools(survey, root / "app", state, mode=mode)


def call(tools, name, **args):
    text = tools.execute(name, json.dumps(args))
    for value in VALUES:
        assert value not in text, (name, args)
    return text


def test_the_vendored_rule_is_the_rule_of_the_readiness_chat():
    vendored = Path(guard.__file__).read_bytes()
    assert vendored == (REPO / "Codes" / "readiness" / "row_values_guard.py").read_bytes()


def test_no_read_or_search_returns_a_value(tmp_path):
    _survey, tools = workspace(tmp_path)
    # read_file takes no .jsonl file, so it refuses the values file before
    # the guard. call() still checks that it gives no value.
    call(tools, "read_file", path=PLANTED)
    for path in (COPY, IN_FOLDER):
        assert guard.REASON in call(tools, "read_file", path=path)
    for path in (PLANTED, COPY, IN_FOLDER):
        assert guard.REASON in call(tools, "read_local_file", path=path)
        assert guard.REASON in call(tools, "get_local_file_info", path=path)
    found = call(tools, "search_local_files", query="VALUE_PLANTED", directory=".")
    assert "empstat.jsonl" not in found and "q9.txt" not in found and "age.txt" not in found
    # The other direction: a normal text file of Work still reads and is found.
    assert "INVENTED_NOTE_ROW" in call(tools, "read_file", path=OTHER)
    assert "notes.txt" in call(tools, "search_local_files", query="INVENTED_NOTE_ROW", directory=".")
    # The file list leaves out a values file, as it leaves out the household
    # list, and still shows a normal file.
    listed = call(tools, "find_local_files", pattern="*", directory="Work")
    assert "notes.txt" in listed and "empstat.jsonl" not in listed
    # The folder itself passes the rule.
    assert '"kind": "folder"' in call(tools, "get_local_file_info", path=FOLDER)


def test_no_copy_or_move_of_a_values_file(tmp_path):
    survey, tools = workspace(tmp_path, mode="auto")
    for name in ("copy_file", "move_file"):
        for path in (PLANTED, COPY):
            answer = call(tools, name, path=path, destination="Doc/out-" + name + ".txt")
            assert guard.REASON in answer, answer
            assert not (survey / "Doc" / ("out-" + name + ".txt")).exists()
    assert (survey / PLANTED).read_text(encoding="utf-8") == values_text()
    # The other direction: a normal file still copies.
    answer = json.loads(call(tools, "copy_file", path=OTHER, destination="Doc/notes-copy.txt"))
    assert "error" not in answer, answer
    assert (survey / "Doc" / "notes-copy.txt").read_text(encoding="utf-8").startswith("INVENTED")


def test_the_library_indexes_no_values_file(tmp_path):
    from library import Library

    survey, _tools = workspace(tmp_path)
    state = tmp_path.resolve() / "library-state"
    state.mkdir()
    library = Library(str(survey), str(state), str(tmp_path.resolve() / "app"))
    library.index()
    assert library.progress["message"] == "Local index up to date", library.progress
    text = json.dumps(library.search("VALUE_PLANTED_4471_A"))
    for value in VALUES:
        assert value not in text
    # The other direction: a normal text file of Work is indexed and found.
    assert "notes.txt" in json.dumps(library.search("INVENTED_NOTE_ROW"))
