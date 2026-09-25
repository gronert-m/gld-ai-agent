"""Cut-off turns, partial submissions, the request log and the diagnosis.

The owner's laptop run of THA_2003_LFS-Q1 (SUR candidates: 23 targets)
ended with "the section agent stopped calling tools". The leading
hypothesis: the model's reply hit the gateway's output limit, the
runner answered the cut-off call without running it, and the idle
guard counted that turn as silence. These tests drive the REAL runner
(readiness_chat.build_runner) against a scripted gateway that can cut
a reply off. No model call and no network call happen.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "readiness"))

import request_log  # noqa: E402
import request_log_fakes as gw  # noqa: E402
import revisions  # noqa: E402
import section_agent  # noqa: E402
import section_fixtures as fx  # noqa: E402
import section_state  # noqa: E402

import readiness_chat as rc  # noqa: E402

SUBMIT = "submit_candidate_batch"
PROMPT = "fixture candidate prompt"


# ---------------------------------------------------------------------------
# fixtures
# ---------------------------------------------------------------------------


def many_targets(count: int) -> list[dict]:
    """weight, lstatus and invented targets up to ``count``. The THA
    SUR section had 23 targets."""
    names = ["weight", "lstatus"] + [f"sur_target{number:02d}"
                                     for number in range(1, count - 1)]
    return [{"variable": name, "file": f"VAR-{name}.md",
             "text": f"# {name}\nFixture definition of {name}"}
            for name in names]


def not_found_entry(name: str) -> dict:
    return {"provided": None, "components": [], "not_found": True,
            "reason": f"No fixture source measures {name}.",
            "rejected": [], "sure": False, "flags": []}


def full_answer(targets: list[dict]) -> dict:
    answer = fx.candidate_answer()
    answer["entries"] = {
        target["variable"]: deepcopy(answer["entries"].get(
            target["variable"], not_found_entry(target["variable"])))
        for target in targets}
    return answer


def part(answer: dict, names: list[str]) -> dict:
    return {"section": answer["section"],
            "entries": {name: deepcopy(answer["entries"][name])
                        for name in names}}


def session(targets: list[dict] | None = None):
    inventory = section_agent.build_inventory(fx.InventoryContext(),
                                              fx.LEGEND)
    return section_agent.CandidateSession(
        section=fx.SECTION, targets=targets or many_targets(2),
        inventory=inventory, question_index=deepcopy(fx.QUESTION_INDEX),
        survey_context={"survey": fx.SURVEY, "datasets": fx.LEGEND},
        context=fx.InventoryContext())


def run_session(steps, targets=None):
    held = session(targets)
    gateway = gw.CutOffGateway(steps)
    runner = gw.runner_for(gateway, PROMPT, section_agent.CANDIDATE_TOOLS,
                           held.dispatch)
    result = section_agent.run_candidate_agent(held, runner)
    return result, held, gateway


def cut(text: str = "") -> tuple:
    """One reply cut off inside a submit call's arguments. The partial
    arguments carry the sentinel."""
    return ("cut", [(SUBMIT, '{"answer": {"section": "labor", "entries": '
                             '{"weight": {"reason": "' + gw.SENTINEL
                             + text)])


def submit_all(targets) -> tuple:
    return ("calls", [(SUBMIT, {"answer": full_answer(targets)})])


# ---------------------------------------------------------------------------
# the cut-off guard and the idle guard
# ---------------------------------------------------------------------------


def test_three_cut_off_turns_end_the_session_with_the_measured_reason():
    result, held, gateway = run_session([cut(), cut(), cut()])
    assert result["status"] == "failed"
    assert result["reason"] == ("the model's replies were cut off at the "
                                "output limit three times in a row")
    # The turn breaks at a cut-off reply, so each cut-off turn costs one
    # request, and no cut-off call ever ran.
    assert len(gateway.requests) == 3
    assert held.tool_calls == 0
    assert held.turns == 3
    # The model is told what to do, in the call answer and in the note.
    sent = gw.outputs_sent(gateway)
    assert sent and all(text == rc.CUT_OFF_OUTPUT for text in sent)
    assert "submit fewer entries per call" in rc.CUT_OFF_OUTPUT
    later = gw.user_texts(gateway)[1]
    assert later.startswith("Your last reply was cut off at the output "
                            "limit before it finished, so no call in it "
                            "ran. Submit fewer entries per call, for "
                            "example 5 entries per call.")
    assert [row["outcomes"] for row in result["last_requests"]] == \
        [["cut_off"]] * 3
    assert all(row["status"] == "incomplete"
               and row["incomplete_reason"] == "max_output_tokens"
               and row["reasoning_tokens"] == gw.REASONING_TOKENS
               for row in result["last_requests"])


def test_a_cut_off_turn_is_not_idle():
    """The old rule counted a cut-off turn as idle, so a cut-off turn
    and a text turn ended the session. Now the model gets its third
    turn and finishes."""
    targets = many_targets(2)
    result, held, gateway = run_session(
        [cut(), ("text", "I will try again " + gw.SENTINEL),
         submit_all(targets)], targets)
    assert result["status"] == "succeeded", result
    assert len(gateway.requests) == 3
    assert set(result["candidates"]["entries"]) == {"weight", "lstatus"}


def test_a_bare_cut_off_reply_is_a_cut_off_not_an_empty_reply():
    """The reasoning can use the whole output limit before any call
    or text starts. That reply is cut off, not empty."""
    result, _held, gateway = run_session([("cut_bare",)] * 3)
    assert result["reason"] == ("the model's replies were cut off at the "
                                "output limit three times in a row")
    assert len(gateway.requests) == 3
    assert all(row["empty_reply"] and row["status"] == "incomplete"
               for row in result["last_requests"])


def test_a_text_reply_twice_ends_with_the_text_reason():
    result, held, gateway = run_session(
        [("text", "thinking " + gw.SENTINEL), ("text", "still thinking")])
    assert result["status"] == "failed"
    assert result["reason"] == ("the model replied with text and no tool "
                                "call twice")
    assert len(gateway.requests) == 2
    note = gw.user_texts(gateway)[1]
    assert note.startswith("You replied with text and no tool call. Call a "
                           "tool now. Submit the entries that are ready "
                           "with submit_candidate_batch; you may submit "
                           "in parts.")


def test_an_empty_reply_twice_ends_with_the_empty_reason():
    result, _held, gateway = run_session([("empty",), ("empty",)])
    assert result["reason"] == "the gateway returned an empty reply twice"
    assert len(gateway.requests) == 2
    assert gw.user_texts(gateway)[1].startswith(
        "The gateway returned an empty reply. Call a tool now.")


def test_one_text_and_one_empty_reply_name_both():
    result, _held, _gateway = run_session([("text", "hm"), ("empty",)])
    assert result["reason"] == ("the model sent no tool call twice: once "
                                "with a text reply and once with an empty "
                                "reply")


def test_malformed_arguments_three_times_end_with_their_own_reason():
    bad = ("malformed", [(SUBMIT, "{not json " + gw.SENTINEL)])
    result, held, gateway = run_session([bad, bad, bad])
    assert result["reason"] == ("the model's tool calls had malformed "
                                "arguments three times in a row")
    assert held.tool_calls == 0
    assert len(gateway.requests) == 3
    assert gw.user_texts(gateway)[1].startswith(
        "Your last tool call had malformed arguments, so it did not run.")


def test_a_call_that_runs_resets_both_guards():
    targets = many_targets(2)
    read = ("calls", [("read_gld_variable", {"variable": "weight"})])
    result, _held, _gateway = run_session(
        [cut(), cut(), read, ("text", "ok"), cut(), cut(),
         submit_all(targets)], targets)
    assert result["status"] == "succeeded", result


# ---------------------------------------------------------------------------
# the next-turn note follows the kind of the last turn
# ---------------------------------------------------------------------------

READ = ("calls", [("read_gld_variable", {"variable": "weight"})])
NOTE_STARTS = ("You replied with text", "The gateway returned an empty",
               "Your last reply was cut off", "The gateway stopped",
               "Your last tool call had malformed")


def has_note(text: str) -> bool:
    return any(start in text for start in NOTE_STARTS)


def record(**fields) -> dict:
    """One runner record for the unit tests of TurnWatch."""
    return {"request_no": 1, "status": "completed", "incomplete_reason": None,
            "tool_calls": [], "outcomes": [], "empty_reply": False, **fields}


RAN = record(tool_calls=["read_page"], outcomes=["dispatched"])
TEXT = record()
EMPTY = record(empty_reply=True)
CUT = record(status="incomplete", incomplete_reason="max_output_tokens",
             tool_calls=["read_page"], outcomes=["cut_off"])


def test_the_note_follows_the_kind_of_the_last_turn_not_the_last_reply():
    watch = request_log.TurnWatch(silent_reason="silent")
    # A turn that ran a call and ended with text made progress, so the
    # next turn gets no note.
    watch.begin_turn()
    watch.observe(RAN)
    watch.observe(TEXT)
    assert watch.end_turn(True) == ""
    assert watch.note() == ""
    # The same holds when the progress turn ended with an empty reply.
    watch.begin_turn()
    watch.observe(RAN)
    watch.observe(EMPTY)
    assert watch.end_turn(True) == ""
    assert watch.note() == ""
    # A progress turn whose final reply was cut off gets the cut note.
    watch.begin_turn()
    watch.observe(RAN)
    watch.observe(CUT)
    assert watch.end_turn(True) == ""
    assert watch.note().startswith("Your last reply was cut off")
    # An idle turn gets the note of its kind.
    watch.begin_turn()
    watch.observe(TEXT)
    assert watch.end_turn(False) == ""
    assert watch.note().startswith("You replied with text and no tool call.")
    watch.begin_turn()
    watch.observe(RAN)
    assert watch.end_turn(True) == ""
    assert watch.note() == ""
    watch.begin_turn()
    watch.observe(EMPTY)
    assert watch.end_turn(False) == ""
    assert watch.note().startswith("The gateway returned an empty reply.")
    # A silent turn (a runner that gives no records) gets no note.
    silent = request_log.TurnWatch(silent_reason="silent")
    silent.begin_turn()
    assert silent.end_turn(False) == ""
    assert silent.note() == ""


def run_turns(*turns) -> str:
    """Feed one TurnWatch whole turns of records. A turn is a list of
    records; it made progress when one of them ran a call. Returns the
    reason of the last turn."""
    watch = request_log.TurnWatch(silent_reason="silent")
    reason = ""
    for turn in turns:
        watch.begin_turn()
        for held in turn:
            watch.observe(held)
        reason = watch.end_turn(any("dispatched" in held["outcomes"]
                                    for held in turn))
    return reason


def test_the_guard_reasons_name_what_happened():
    malformed = record(tool_calls=["read_page"], outcomes=["malformed"])
    stopped = record(status="incomplete", incomplete_reason="content_filter")
    in_a_row = " three times in a row"
    assert run_turns([CUT], [CUT], [CUT]) == (
        "the model's replies were cut off at the output limit" + in_a_row)
    assert run_turns([malformed], [malformed], [malformed]) == (
        "the model's tool calls had malformed arguments" + in_a_row)
    assert run_turns([stopped], [stopped], [stopped]) == (
        "the gateway stopped the model's replies early" + in_a_row)
    assert run_turns([CUT], [malformed], [CUT]) == (
        "the model's replies were cut off or had malformed tool calls"
        + in_a_row)
    # An idle turn between the cut-off turns does not reset the guard,
    # because no tool call ran. The reason then says so.
    assert run_turns([CUT], [TEXT], [CUT], [CUT]) == (
        "the model's replies were cut off at the output limit three times "
        "with no tool call run between them")
    # A turn that ran a call resets both guards.
    assert run_turns([CUT], [TEXT], [RAN], [CUT], [CUT]) == ""
    assert run_turns([TEXT], [RAN, TEXT], [TEXT]) == ""


def test_a_turn_with_a_run_call_then_text_gets_no_idle_note():
    """The checker's probe 1: the old note read the last reply, so a
    productive turn that ended with text made the next turn open with
    "You replied with text and no tool call"."""
    targets = many_targets(2)
    result, _held, gateway = run_session(
        [READ, ("text", "read it " + gw.SENTINEL), submit_all(targets)],
        targets)
    assert result["status"] == "succeeded", result
    assert len(gateway.requests) == 3
    second = gw.user_texts(gateway)[1]
    assert second.startswith("[GLD TARGETS STILL TO SUBMIT: 2 of 2]")
    assert not has_note(second)


def test_a_progress_turn_then_idle_turns_get_the_note_only_after_idle():
    result, _held, gateway = run_session(
        [READ, ("text", "read it"), ("text", "hm"), ("text", "hm again")])
    assert result["reason"] == ("the model replied with text and no tool "
                                "call twice")
    texts = gw.user_texts(gateway)
    assert len(texts) == 3
    assert not has_note(texts[1])
    assert texts[2].startswith("You replied with text and no tool call. "
                               "Call a tool now.")


def test_a_progress_turn_that_ends_cut_off_opens_with_the_cut_note():
    targets = many_targets(2)
    result, held, gateway = run_session([READ, cut(), submit_all(targets)],
                                        targets)
    assert result["status"] == "succeeded", result
    # The cut-off reply ends the turn, and a turn that ran a call is
    # not a cut-off turn.
    assert held.watch.cut_off_turns == 0
    assert gw.user_texts(gateway)[1].startswith(
        "Your last reply was cut off at the output limit")


# ---------------------------------------------------------------------------
# partial submissions
# ---------------------------------------------------------------------------


def test_23_targets_in_5_partial_calls_equal_one_shot():
    targets = many_targets(23)
    whole = full_answer(targets)
    names = [target["variable"] for target in targets]
    parts = [names[at:at + 5] for at in range(0, 23, 5)]
    assert [len(chunk) for chunk in parts] == [5, 5, 5, 5, 3]
    steps = [("calls", [(SUBMIT, {"answer": part(whole, chunk)})])
             for chunk in parts]
    split, split_session, split_gateway = run_session(steps, targets)
    once, once_session, _ = run_session(
        [("calls", [(SUBMIT, {"answer": whole})])], targets)
    assert split["status"] == once["status"] == "succeeded"
    # After the fifth part the session is finished, so the runner sends
    # no further request.
    assert len(split_gateway.requests) == 5
    assert split_session.submissions == 5
    assert split["candidates"] == once["candidates"]
    # The final artifact is validated as a whole, exactly as before.
    kwargs = dict(section=fx.SECTION, variables=targets,
                  inventory=split_session.inventory,
                  question_index=split_session.question_index,
                  context=fx.InventoryContext(), legend=fx.LEGEND,
                  survey=fx.SURVEY)
    assert section_agent.validate_candidate_answer(
        {"section": fx.SECTION, "entries": split["candidates"]["entries"]},
        **kwargs) == section_agent.validate_candidate_answer(
        {"section": fx.SECTION, "entries": once["candidates"]["entries"]},
        **kwargs)
    first = json.loads(gw.outputs_sent(split_gateway)[0])
    assert first["accepted"] == parts[0]
    assert first["remaining"] == [name for name in names
                                  if name not in parts[0]]


def test_a_part_refuses_unknown_repeated_and_empty_keys():
    targets = many_targets(6)
    held = session(targets)
    whole = full_answer(targets)
    accepted = held.dispatch(SUBMIT, {"answer": part(whole, ["weight"])})
    assert json.loads(accepted)["accepted"] == ["weight"]
    again = held.dispatch(SUBMIT, {"answer": part(whole, ["weight",
                                                          "lstatus"])})
    assert again.startswith("candidate batch refused: these targets are "
                            "already accepted: ['weight']")
    unknown = part(whole, ["lstatus"])
    unknown["entries"]["not_a_target"] = not_found_entry("not_a_target")
    refused = held.dispatch(SUBMIT, {"answer": unknown})
    assert refused.startswith("candidate batch refused: these keys are not "
                              "targets of this section: ['not_a_target']")
    empty = held.dispatch(SUBMIT, {"answer": {"section": fx.SECTION,
                                              "entries": {}}})
    assert "has no entries" in empty
    # Every entry of a part is fully validated, and a refused part
    # accepts nothing.
    faulty = part(whole, ["lstatus", "sur_target01"])
    faulty["entries"]["sur_target01"]["sure"] = "yes"
    refused = held.dispatch(SUBMIT, {"answer": faulty})
    assert refused == ("candidate batch refused: candidate sur_target01."
                       "sure must be true or false")
    assert set(held.entries) == {"weight"}
    assert not held.finished()


def test_several_parts_in_one_turn_are_allowed():
    targets = many_targets(4)
    held = session(targets)
    whole = full_answer(targets)
    held.begin_turn()
    for names in (["weight", "lstatus"], ["sur_target01"], ["sur_target02"]):
        answer = json.loads(held.dispatch(SUBMIT,
                                          {"answer": part(whole, names)}))
        assert answer["accepted"] == names
    assert held.submissions == 3
    assert answer["remaining"] == []
    assert answer["instruction"] == "stop this turn"
    assert held.finished()
    assert held.dispatch(SUBMIT, {"answer": part(whole, ["weight"])}) == \
        "every target is already accepted; stop this turn"


def test_the_tool_text_and_the_prompt_say_the_model_may_submit_in_parts():
    tool = next(t for t in section_agent.CANDIDATE_TOOLS if t["name"] == SUBMIT)
    assert "You may submit in parts, for example 5 entries per call" \
        in tool["description"]
    entries = tool["input_schema"]["properties"]["answer"]["properties"][
        "entries"]
    assert "or a part of them" in entries["description"]
    prompt = section_agent.CANDIDATE_PROMPT_PATH.read_text(encoding="utf-8")
    assert "You may submit the entries in\nparts, for example 5 entries " \
           "per call." in prompt
    for text in (prompt, tool["description"],
                 session().opening(True), session().opening(False)):
        assert "in one call" not in text
        assert "in one submission" not in text
        assert "once for the complete" not in text
    # The frozen public schema file keeps its own wording.
    frozen = json.loads(section_agent.CANDIDATE_SCHEMA_PATH.read_text(
        encoding="utf-8"))
    assert frozen["properties"]["entries"]["description"].startswith(
        "One member for every GLD variable")


# ---------------------------------------------------------------------------
# the step: the request log and failure.json
# ---------------------------------------------------------------------------


def _prepared(survey: Path, targets: list[dict]) -> dict:
    receipt = section_state.build_receipt(
        survey, fx.SECTION, "candidates",
        {"assembly": {"sha256": "assembly-v1"},
         "question_index": {"sha256": "questions-v1"},
         "workbook_path": None})
    return {"paths": {}, "context": fx.InventoryContext(),
            "survey_context": {"survey": survey.name,
                               "datasets": fx.LEGEND},
            "index": deepcopy(fx.QUESTION_INDEX),
            "snapshot": {"path": None}, "targets": targets,
            "inventory": section_agent.build_inventory(
                fx.InventoryContext(), fx.LEGEND),
            "approved_crosswalks": [], "receipt": receipt,
            "gld_schema": survey / "schema"}


def run_step(tmp_path, monkeypatch, steps, targets, name="a"):
    survey = tmp_path / name / fx.SURVEY
    survey.mkdir(parents=True)
    prepared = _prepared(survey, targets)
    monkeypatch.setattr(section_agent, "_candidate_inputs",
                        lambda *_args, **_kwargs: prepared)
    monkeypatch.setattr(section_agent, "_assert_candidate_inputs_current",
                        lambda *_args, **_kwargs: None)
    monkeypatch.setattr(section_agent, "refresh_critical_gate",
                        lambda *_args, **_kwargs: {"status": "clear"})
    gateway = gw.CutOffGateway(steps)
    monkeypatch.setattr(
        section_agent, "build_runner",
        lambda system, tools, dispatch: gw.runner_for(
            gateway, system, tools, dispatch))
    result = section_agent.run_candidates_step(
        survey, fx.SECTION, gld_schema=prepared["gld_schema"],
        run_flag=True)
    return survey, result, gateway


def log_lines(survey: Path) -> list[dict]:
    folder = request_log.log_folder(survey)
    return [json.loads(line) for path in sorted(folder.glob("*.jsonl"))
            for line in path.read_text(encoding="utf-8").splitlines()]


FAILING_STEPS = [
    ("text", "let me look " + gw.SENTINEL),
    ("calls", [("read_gld_variable", {"variable": gw.SENTINEL})]),
    ("calls", [("read_page", {"page": 1})]),
    cut(), cut(), cut(), cut()]


def test_the_request_log_and_failure_json_hold_no_model_words(
        tmp_path, monkeypatch):
    survey, result, gateway = run_step(tmp_path, monkeypatch, FAILING_STEPS,
                                       many_targets(23))
    assert result["status"] == "failed"
    reason = ("the model's replies were cut off at the output limit three "
              "times in a row")
    assert result["reason"] == reason
    assert len(gateway.requests) == 7
    # The sentinel reached the model's own words and arguments ...
    assert any(gw.SENTINEL in json.dumps(step) for step in FAILING_STEPS)
    folder = request_log.log_folder(survey)
    files = sorted(folder.glob("*.jsonl"))
    assert len(files) == 1
    text = files[0].read_text(encoding="utf-8")
    # ... and never reaches the log.
    assert gw.SENTINEL not in text
    lines = log_lines(survey)
    requests = [line for line in lines if "request_no" in line]
    assert [line["request_no"] for line in requests] == list(range(1, 8))
    current = section_state.current_status(survey, fx.SECTION, "candidates")
    section = section_agent._section_name(fx.SECTION)
    for line in lines:
        assert line["step"] == "candidates"
        assert line["section"] == section
        assert line["attempt_id"] == current["attempt_id"]
        assert "variable" not in line
    assert [line["tool_calls"] for line in requests] == [
        [], ["read_gld_variable"], ["read_page"], [SUBMIT], [SUBMIT],
        [SUBMIT], [SUBMIT]]
    assert [line["outcomes"] for line in requests] == [
        [], ["dispatched"], ["dispatched"], ["cut_off"], ["cut_off"],
        ["cut_off"], ["cut_off"]]
    assert set(requests[0]) == {
        "at", "request_no", "status", "incomplete_reason", "input_tokens",
        "output_tokens", "reasoning_tokens", "tool_calls", "outcomes",
        "empty_reply", "elapsed_seconds", "step", "section", "attempt_id"}
    assert lines[-1] == {"at": lines[-1]["at"], "event": "session_end",
                         "status": "failed", "reason": reason,
                         "step": "candidates", "section": section,
                         "attempt_id": current["attempt_id"]}
    # failure.json keeps the final five records, value-free.
    failure_path = (section_state.default_paths(survey, fx.SECTION)
                    ["candidate_revisions"] / current["attempt_id"]
                    / "failure.json")
    failure = json.loads(failure_path.read_text(encoding="utf-8"))
    assert failure["reason"] == reason
    last = failure["details"]["last_requests"]
    assert [row["request_no"] for row in last] == [3, 4, 5, 6, 7]
    assert gw.SENTINEL not in failure_path.read_text(encoding="utf-8")


def test_partial_submissions_publish_the_same_artifact_as_one_shot(
        tmp_path, monkeypatch):
    targets = many_targets(23)
    whole = full_answer(targets)
    names = [target["variable"] for target in targets]
    steps = [("calls", [(SUBMIT, {"answer": part(whole, names[at:at + 5])})])
             for at in range(0, 23, 5)]
    _survey, split, _ = run_step(tmp_path, monkeypatch, steps, targets, "split")
    _survey, once, _ = run_step(
        tmp_path, monkeypatch, [("calls", [(SUBMIT, {"answer": whole})])],
        targets, "once")
    assert split["status"] == once["status"] == "succeeded"
    left = {k: v for k, v in split["candidates"].items() if k != "created_at"}
    right = {k: v for k, v in once["candidates"].items() if k != "created_at"}
    assert left == right
    assert len(left["entries"]) == 23


def test_a_log_write_failure_never_breaks_a_session(tmp_path, monkeypatch):
    targets = many_targets(2)
    survey = tmp_path / "blocked" / fx.SURVEY
    work = survey / "Work" / "harmonization"
    work.mkdir(parents=True)
    # A plain file where the log folder belongs: every append fails.
    (work / request_log.LOG_DIRNAME).write_text("not a folder",
                                                encoding="utf-8")
    prepared = _prepared(survey, targets)
    monkeypatch.setattr(section_agent, "_candidate_inputs",
                        lambda *_args, **_kwargs: prepared)
    monkeypatch.setattr(section_agent, "_assert_candidate_inputs_current",
                        lambda *_args, **_kwargs: None)
    monkeypatch.setattr(section_agent, "refresh_critical_gate",
                        lambda *_args, **_kwargs: {"status": "clear"})
    gateway = gw.CutOffGateway([("text", "hm"), submit_all(targets)])
    monkeypatch.setattr(
        section_agent, "build_runner",
        lambda system, tools, dispatch: gw.runner_for(
            gateway, system, tools, dispatch))
    result = section_agent.run_candidates_step(
        survey, fx.SECTION, gld_schema=prepared["gld_schema"],
        run_flag=True)
    assert result["status"] == "succeeded", result
    assert (work / request_log.LOG_DIRNAME).read_text(
        encoding="utf-8") == "not a folder"


# ---------------------------------------------------------------------------
# the variable agent
# ---------------------------------------------------------------------------


def _variable_run(tmp_path, steps):
    sys.path.insert(0, str(HERE.parents[1] / "assembly"))
    import brief as brief_mod  # noqa: PLC0415
    import key_tools  # noqa: PLC0415
    import varagent_fixtures as vfx  # noqa: PLC0415
    import variable_agent as va  # noqa: PLC0415

    paths = vfx.write_survey(tmp_path)
    survey = tmp_path / vfx.SURVEY
    reader = key_tools.DatasetReader(paths["data_dir"])
    brief = brief_mod.build_brief("wage", paths)
    held = va.VariableSession(brief, reader,
                              question_index=vfx.QUESTION_INDEX)
    attempt = revisions.begin(paths["cards_dir"], "wage")
    held.watch.log = request_log.RequestLog(
        survey, step="variable", section=held.section or None,
        variable="wage", attempt_id=attempt["attempt_id"])
    gateway = gw.CutOffGateway(steps)
    runner = gw.runner_for(gateway, va.SYSTEM, va.TOOL_SCHEMAS,
                           held.dispatch)
    result = va.run_variable_agent(brief, reader, runner, session=held,
                                   cards_dir=paths["cards_dir"],
                                   attempt=attempt)
    return survey, paths, result, gateway, attempt


def test_the_variable_card_and_log_carry_the_value_free_records(tmp_path):
    survey, paths, result, gateway, attempt = _variable_run(
        tmp_path, [("text", "first " + gw.SENTINEL), ("text", "second")])
    assert result["status"] == "agent_failed"
    assert result["reason"] == ("the model replied with text and no tool "
                                "call twice")
    assert len(gateway.requests) == 2
    card = result["card"]
    assert [row["request_no"] for row in card["last_requests"]] == [1, 2]
    failed = paths["cards_dir"].parent / "failed" / "wage.json"
    assert gw.SENTINEL not in failed.read_text(encoding="utf-8")
    saved = json.loads(failed.read_text(encoding="utf-8"))
    assert saved["last_requests"] == card["last_requests"]
    lines = log_lines(survey)
    assert [line.get("event") for line in lines] == [None, None,
                                                     "session_end"]
    for line in lines:
        assert line["step"] == "variable"
        assert line["variable"] == "wage"
        assert line["attempt_id"] == attempt["attempt_id"]
    folder = request_log.log_folder(survey)
    assert gw.SENTINEL not in "".join(
        path.read_text(encoding="utf-8") for path in folder.glob("*.jsonl"))


def test_the_variable_agent_sends_no_idle_note_after_a_progress_turn(
        tmp_path):
    """The checker's probe 2: after one run call and a text reply, the
    next turn sends the stage note alone, as the code before the
    request log did. The idle note comes only after an idle turn."""
    import variable_agent as va  # noqa: PLC0415

    search = ("calls", [("search_variables", {"words": ["wage"]})])
    _survey, _paths, result, gateway, _attempt = _variable_run(
        tmp_path, [search, ("text", "found " + gw.SENTINEL),
                   ("text", "hm"), ("text", "hm again")])
    assert result["reason"] == ("the model replied with text and no tool "
                                "call twice")
    texts = gw.user_texts(gateway)
    assert len(texts) == 3
    stage = ("Continue. Submit the classification facts object with "
             "submit_classification.")
    assert texts[1] == stage
    assert texts[2] == ("You replied with text and no tool call. Call a "
                        "tool now. Submit what is ready.\n\n" + stage)
    assert va.MAX_IDLE_TURNS == 2


def test_the_variable_agent_ends_on_three_cut_off_turns(tmp_path):
    bad = ("cut", [("submit_classification",
                    '{"classification": {"note": "' + gw.SENTINEL)])
    _survey, _paths, result, gateway, _attempt = _variable_run(
        tmp_path, [bad, bad, bad])
    assert result["reason"] == ("the model's replies were cut off at the "
                                "output limit three times in a row")
    assert len(gateway.requests) == 3
    assert gw.user_texts(gateway)[1].startswith(
        "Your last reply was cut off at the output limit")


# ---------------------------------------------------------------------------
# the audit session
# ---------------------------------------------------------------------------

AUDIT_CONTINUE = ("Continue the adversarial audit. Use counts tools when a "
                  "count can decide the issue, then submit_audit.")


def audit_session():
    import pandas as pd  # noqa: PLC0415

    frame = pd.DataFrame({"age": [20, 30, 40], "marital": [1, 2, 2]})
    targets = [{"variable": name, "text": f"# {name}\nFixture GLD rule"}
               for name in ("age", "marital")]
    gate = {"status": "ready", "variables": {
        "weight": {"source_status": "found", "resolution": "not_needed"},
        "lstatus": {"source_status": "found", "resolution": "not_needed"}}}
    return section_agent.AuditSession(
        section="demography", cards=fx.audit_cards(),
        candidates={"section": "demography", "entries": {}},
        question_index=deepcopy(fx.QUESTION_INDEX), targets=targets,
        gate=gate, frame=frame)


def audit_cut() -> tuple:
    return ("cut", [("submit_audit", '{"audit": {"card_reviews": [{"note": "'
                     + gw.SENTINEL)])


AUDIT_STATS = ("calls", [("variable_stats", {"variable": "age"})])
AUDIT_SUBMIT = ("calls", [("submit_audit", {"audit": fx.audit_answer()})])


def run_audit(steps):
    held = audit_session()
    gateway = gw.CutOffGateway(steps)
    runner = gw.runner_for(gateway, PROMPT, section_agent.AUDIT_TOOLS,
                           held.dispatch)
    return section_agent.run_audit_agent(held, runner), held, gateway


def test_the_audit_ends_on_three_cut_off_turns_with_the_measured_reason():
    result, held, gateway = run_audit([audit_cut()] * 3)
    assert result["status"] == "failed"
    assert result["reason"] == ("the model's replies were cut off at the "
                                "output limit three times in a row")
    assert len(gateway.requests) == 3
    assert held.tool_calls == 0
    assert [row["outcomes"] for row in result["last_requests"]] == \
        [["cut_off"]] * 3
    assert gw.user_texts(gateway)[1] == (
        "Your last reply was cut off at the output limit before it "
        "finished, so no call in it ran. Keep each call shorter: write "
        "shorter reasons and flags in submit_audit.\n\n" + AUDIT_CONTINUE)


def test_the_audit_survives_a_cut_off_turn_and_a_text_turn():
    result, _held, gateway = run_audit(
        [AUDIT_STATS, audit_cut(), ("text", "one moment " + gw.SENTINEL),
         AUDIT_SUBMIT])
    assert result["status"] == "succeeded", result
    assert len(gateway.requests) == 4


def test_the_audit_ends_on_two_text_replies_with_the_text_reason():
    result, _held, gateway = run_audit([("text", "hm"), ("text", "hm")])
    assert result["reason"] == ("the model replied with text and no tool "
                                "call twice")
    assert gw.user_texts(gateway)[1].startswith(
        "You replied with text and no tool call. Call a tool now. Use a "
        "counts tool if a count decides a concern, then submit_audit.")


def test_the_audit_sends_no_idle_note_after_a_progress_turn():
    result, _held, gateway = run_audit(
        [AUDIT_STATS, ("text", "counted " + gw.SENTINEL), AUDIT_SUBMIT])
    assert result["status"] == "succeeded", result
    assert gw.user_texts(gateway)[1] == AUDIT_CONTINUE


def test_the_audit_step_writes_the_log_and_last_requests(tmp_path,
                                                         monkeypatch):
    survey = tmp_path / fx.SURVEY
    survey.mkdir()
    cards = fx.audit_cards()
    receipt = section_state.build_receipt(
        survey, "demography", "audit", {"cards": {
            card["variable"]: revisions.fingerprint(card) for card in cards}})
    held = audit_session()
    prepared = {"paths": {}, "candidates": held.candidates,
                "gate": held.gate, "index": held.question_index,
                "targets": list(held.targets.values()), "cards": cards,
                "frame": held.frame, "receipt": receipt,
                "gld_schema": survey / "schema"}
    monkeypatch.setattr(section_agent, "_audit_inputs",
                        lambda *_args, **_kwargs: prepared)
    gateway = gw.CutOffGateway([("text", "look " + gw.SENTINEL),
                                AUDIT_STATS, ("text", "counted")]
                               + [audit_cut()] * 3)
    monkeypatch.setattr(
        section_agent, "build_runner",
        lambda system, tools, dispatch: gw.runner_for(
            gateway, system, tools, dispatch))
    result = section_agent.run_audit_step(
        survey, "demography", gld_schema=survey / "schema", run_flag=True)
    reason = ("the model's replies were cut off at the output limit three "
              "times in a row")
    assert result["status"] == "failed"
    assert result["reason"] == reason
    assert len(gateway.requests) == 6
    current = section_state.current_status(survey, "demography", "audit")
    assert current["status"] == "failed"
    failure_path = (section_state.default_paths(survey, "demography")
                    ["audit_revisions"] / current["attempt_id"]
                    / "failure.json")
    failure = json.loads(failure_path.read_text(encoding="utf-8"))
    assert failure["reason"] == reason
    assert [row["outcomes"] for row in failure["details"]["last_requests"]] \
        == [["dispatched"], [], ["cut_off"], ["cut_off"], ["cut_off"]]
    assert gw.SENTINEL not in failure_path.read_text(encoding="utf-8")
    lines = log_lines(survey)
    assert [line.get("request_no") for line in lines] == [1, 2, 3, 4, 5, 6,
                                                          None]
    assert all(line["step"] == "audit" and line["section"] == "DEMOGRAPHY"
               and line["attempt_id"] == current["attempt_id"]
               for line in lines)
    assert lines[-1]["event"] == "session_end"
    assert lines[-1]["status"] == "failed"
    assert lines[-1]["reason"] == reason
    folder = request_log.log_folder(survey)
    assert gw.SENTINEL not in "".join(
        path.read_text(encoding="utf-8") for path in folder.glob("*.jsonl"))


# ---------------------------------------------------------------------------
# the free diagnosis
# ---------------------------------------------------------------------------


def snapshot(root: Path) -> dict[str, tuple]:
    held = {}
    for path in sorted(root.rglob("*")):
        stat = path.lstat()
        digest = (hashlib.sha256(path.read_bytes()).hexdigest()
                  if path.is_file() else "folder")
        held[str(path.relative_to(root))] = (digest, stat.st_mtime_ns,
                                             stat.st_size)
    return held


def test_the_diagnosis_prints_the_failure_and_the_log_and_writes_nothing(
        tmp_path, monkeypatch, capsys):
    survey, result, _gateway = run_step(tmp_path, monkeypatch,
                                        FAILING_STEPS, many_targets(23))
    assert result["status"] == "failed"
    # A failed variable card beside the failed section attempt.
    cards_dir = survey / "Work" / "harmonization" / "cards"
    attempt = revisions.begin(cards_dir, "wage")
    revisions.fail(cards_dir, attempt, {
        "variable": "wage", "reason": "the gateway returned an empty "
        "reply twice", "last_requests": [{"request_no": 1}]})
    capsys.readouterr()
    before = snapshot(survey)
    code = request_log.main([str(survey), "--diagnose"])
    printed = capsys.readouterr().out
    assert code == 0
    assert snapshot(survey) == before
    assert gw.SENTINEL not in printed
    lines = printed.splitlines()
    assert lines[0].startswith(f"harmonization diagnosis: {fx.SURVEY}")
    assert lines[1].startswith("chain status: ")
    assert "section candidates" in lines[1]
    assert "failed section attempts: 1" in lines
    assert (f"  {fx.SECTION} candidates: the model's replies were cut off "
            "at the output limit three times in a row") in lines
    assert "    last requests: 5" in lines
    records = [json.loads(line) for line in lines
               if line.startswith("      {")]
    assert [row["request_no"] for row in records] == [3, 4, 5, 6, 7]
    assert "failed variable cards: 1" in lines
    assert "  wage: the gateway returned an empty reply twice" in lines
    tail = [line for line in lines if line.startswith("  {")]
    assert len(tail) == 8
    assert json.loads(tail[-1][2:])["event"] == "session_end"
    assert any(line.startswith("request log: the last 8 of 8 lines")
               for line in lines)


def test_the_diagnosis_of_a_quiet_survey_says_so(tmp_path, capsys):
    survey = tmp_path / fx.SURVEY
    survey.mkdir()
    before = snapshot(tmp_path)
    assert request_log.main([str(survey)]) == 0
    printed = capsys.readouterr().out
    assert snapshot(tmp_path) == before
    assert "failed section attempts: 0" in printed
    assert "failed variable cards: 0" in printed
    assert "request log: none yet" in printed
    assert request_log.main([str(tmp_path / "missing")]) == 2


def test_value_free_reason_keeps_code_words_only():
    free = request_log.value_free_reason
    assert free("the model call failed: BadRequestError: Error code: 400 "
                "- {'message': 'secret words'}") == \
        "the model call failed: BadRequestError (status 400)"
    assert free("the second fault ended the session: the label Bangkok "
                "does not match") == "the second fault ended the session"
    assert free("the agent repeated the same call three times: "
                "some free text") == \
        "the agent repeated the same call three times: unknown_tool"
    assert free("Something With Capitals") == \
        "the session failed; the attempt record holds the reason"


def test_the_diagnose_prints_the_spend_numbers_of_an_old_failure(tmp_path):
    """A failure written before the request log existed still shows
    its token totals, and only numbers leave the record."""
    work = tmp_path / "Work" / "harmonization"
    attempt = "a" * 32
    folder = work / "section-revisions" / "sur" / "candidates"
    (folder / attempt).mkdir(parents=True)
    (folder / "current.json").write_text(json.dumps(
        {"status": "failed", "attempt_id": attempt, "section": "sur",
         "reason": "the section agent stopped calling tools"}),
        encoding="utf-8")
    (folder / attempt / "failure.json").write_text(json.dumps(
        {"reason": "the section agent stopped calling tools",
         "details": {"spend": {
             "tool_calls": 0, "note": "SENTINEL-TEXT-9471",
             "transport": {"requests": 48, "input_tokens": 1_250_000,
                           "output_tokens": 196_608,
                           "model": "SENTINEL-TEXT-9471"}}}}),
        encoding="utf-8")
    rows = request_log.failed_section_attempts(work)
    assert rows[0]["spend"] == {"requests": 48, "input_tokens": 1_250_000,
                                "output_tokens": 196_608}
    lines: list[str] = []
    request_log.diagnose(tmp_path, out=lines.append)
    text = "\n".join(lines)
    assert "spend: 48 requests, 1,250,000 input tokens, " \
           "196,608 output tokens" in text
    assert "SENTINEL-TEXT-9471" not in text


def test_spend_numbers_keeps_only_whole_numbers():
    numbers = request_log.spend_numbers({"spend": {
        "requests": 4, "transport": {"output_tokens": 900, "requests": 5,
                                     "input_tokens": "a lot",
                                     "reasoning_tokens": True}}})
    assert numbers == {"requests": 5, "output_tokens": 900}
    assert request_log.spend_numbers(None) == {}
    assert request_log.spend_numbers({"spend": "x"}) == {}
