"""The column index in the opening of the lstatus session.

Added (2026-10-01, column index). Owner, 2026-10-01: "ahh so i mean by
columns, i was referring to the fields.. yes, i think we should do that".
The opening of the lstatus session (and of its automatic revision, and of
the generic variable session, which use the same class) holds the column
index of the find (questionnaire_extract.column_index) in place of the full
"columns" list of the shared payload. The agent reads a full profile and
the codes with read_column_profiles. The payload files, the fill opening
and the find opening do not change.

Each check runs in both directions: it passes the correct opening, and it
finds the fault that it looks for. The file golden/openings-fill-find.txt
holds the fill opening and the find opening that the code of commit 13cc3b6
(before this change) made from the same fixtures. Every survey, column,
label and value is invented. No model call and no network call happen.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import geo_fixtures as geo  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import section_session  # noqa: E402
import test_section_session as session_tests  # noqa: E402

# CHANGED (2026-10-04, routes for every category variable): the golden
# file holds the openings of the routes build. urban is a category variable,
# so the GEO fill opening has "route_variables": ["urban"] in runtime, the
# output schema of urban has the route shape of lstatus and the question
# input, and the contract and the find brief of urban allow
# multi_question_construction. The packed schemas moved "$defs/input" and
# "description" from "shared" to each variable, because urban now differs.
# No other byte changed (a structural diff of the two files gave only these
# paths). Owner, 2026-10-04: "ok so that should be possible with any GLD
# variable.., to build with several questions", then "yes do that".
# CHANGED (2026-10-04, addition D of the routes build): the output schema of
# urban also has "$defs/data_step" and the route properties chain_source and
# data_steps. A structural diff of the two files gave only these three
# paths, in the fill opening. The find opening did not change, and the GEO
# fixture has a questionnaire, so the runtime has no route_chain. Owner,
# 2026-10-04: "if no questionnaire, then it should imply the route based on
# the missing, or near missing responses".
# CHANGED (2026-10-05, hotfix of the strategy list): the GEO batch holds
# urban, a route variable, so "runtime/executable_strategies" of the fill
# opening ends with "multi_question_construction". A structural diff of the
# two files gave only this path. The find opening did not change. Owner,
# 2026-10-05: "we should dadd that fo rall variables taht allow
# multi_question_construction".
# CHANGED (2026-10-05, the subnatid1 rule "code - name"): the golden file
# holds the new "format" statement of the subnatid1 contract in the GEO fill
# opening. The statement is now a User decision: the value is
# "<code> - <name>" when the source has a code and a name, and code writes
# the text. A script replaced the one old statement object with the new one
# in the old file and got the new file exactly, so no other byte changed.
# Owner, 2026-10-05, on the rule "code - name": "ok add it in the next
# things to do".
# The two notes of 2026-10-05 above change different paths of the fill
# opening: runtime/executable_strategies (the hotfix), and the
# source_heading and statement of the subnatid1 format requirement. A
# script applied the subnatid1 change to the golden file of the hotfix
# and checked that the result differs from the file before both changes
# in exactly these three paths.
# CHANGED (2026-10-07, small [s] context): the GEO fill opening holds the
# part "column_names" (the six invented column names, once) before
# "evidence". Before, the tool definitions listed the names as allowed
# values, and the opening held no list. A script inserted the one part into
# the fill opening of the old file, serialized it as the session does, and
# got the new file exactly. The structural diff gives one added key and no
# changed key. The find opening did not change. Owner, 2026-10-06: "no
# thats fine... we need descriptions".
GOLDEN = HERE / "golden" / "openings-fill-find.txt"
PROMPTS = HERE.parent / "prompts"
# The keys of a full column entry that the index never holds.
FULL_KEYS = ("min", "max", "mean", "classification_reason")
INDEX_FIELDS = ["name", "label", "storage", "distinct", "value_labels"]


def full_keys(value) -> set[str]:
    """The keys of FULL_KEYS that occur anywhere in ``value``."""
    found: set[str] = set()
    if isinstance(value, dict):
        found.update(key for key in value if key in FULL_KEYS)
        for item in value.values():
            found |= full_keys(item)
    elif isinstance(value, list):
        for item in value:
            found |= full_keys(item)
    return found


class IndexCase(unittest.TestCase):
    """The lstatus fixture of test_section_session with the six invented GEO
    columns, whose entries hold min, max, mean and classification_reason."""

    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)
        self.shared["columns"] = geo.geo_columns()
        self.categories = geo.geo_categories()
        self.shared["categorical_profiles"]["sha256"] = \
            session_tests._shared_sha(self.categories)
        self.task["shared_payload"]["sha256"] = \
            session_tests._shared_sha(self.shared)

    def make_session(self, action=lambda _dispatch: None, **options):
        return session_tests.SectionSessionCase.make_session(
            self, action, **options)


class TheOpeningTests(IndexCase):
    def test_the_opening_holds_the_index_and_no_full_column_entry(self):
        built, _holder, _draft = self.make_session()
        text = built._initial_text
        opening = json.loads(text)
        self.assertEqual(["message_type", "agent", "shared_payload",
                          "variable_task"], list(opening))
        shared = opening["shared_payload"]
        self.assertNotIn("columns", shared)
        index = shared["column_index"]
        self.assertEqual(qx.column_index(self.shared, self.categories), index)
        self.assertEqual(6, index["columns_total"])
        self.assertEqual(INDEX_FIELDS, index["fields"])
        rows = {row[0]: row for row in index["rows"]}
        self.assertEqual(["hhid", "pid", "Region", "Urban_Rural",
                          "district_name", "income"], list(rows))
        self.assertEqual(["Region", "Region (reviewed)", "byte", 3, True],
                         rows["Region"])
        self.assertEqual(["income", "Monthly income", "double", 90, False],
                         rows["income"])
        # Every other key of the shared payload stays, with its value.
        self.assertEqual({key: value for key, value in self.shared.items()
                          if key != "columns"},
                         {key: value for key, value in shared.items()
                          if key != "column_index"})
        self.assertEqual(set(), full_keys(shared))
        for word in (str(geo.MEAN_SENTINEL), geo.CATEGORY_SENTINEL, "20000"):
            self.assertNotIn(word, text)
        self.assertEqual(self.task, opening["variable_task"])

    def test_the_key_check_finds_a_full_column_entry(self):
        # The other direction: the shared payload with its full column list,
        # which the opening sent before, holds every key of FULL_KEYS.
        self.assertEqual(set(FULL_KEYS), full_keys(self.shared))
        self.assertEqual({"mean"}, full_keys({"column_index": {
            "rows": [["income", {"mean": 1}]]}}))

    def test_the_revision_opening_keeps_the_index_and_the_order(self):
        first, _holder, _draft = self.make_session()
        revision, _holder, _draft = self.make_session(
            review_feedback="Check the search route.")
        revision_text = revision._initial_text
        # The prompt cache rule of 2026-09-29: a revision starts with the
        # same text as the first attempt.
        self.assertTrue(revision_text.startswith(first._initial_text[:-1]))
        self.assertEqual(json.loads(first._initial_text)["shared_payload"],
                         json.loads(revision_text)["shared_payload"])

    def test_the_automatic_revision_with_a_prior_attempt_gets_the_index(self):
        built = section_session.VariableAgentSession(allowed_row_units=section_session.LSTATUS_ROW_UNITS,
            shared_payload=self.shared, task_payload=self.task,
            questionnaire_paths={"labor-form": self.pdf},
            categorical_profiles=self.categories,
            proposal_path=self.root / "Work" / "harmonization" / "p.json",
            request_log_path=self.root / "Work" / "harmonization" / "r.jsonl",
            attempt_id="attempt-2",
            runner_factory=lambda *_a, **_k: session_tests.ScriptedRunner(
                None, None, lambda _dispatch: None),
            output_root=self.root / "Work" / "harmonization",
            prior_attempt={"proposal": {"status": "partial"}},
        )
        opening = json.loads(built._initial_text)
        self.assertEqual(["message_type", "agent", "shared_payload",
                          "variable_task", "prior_attempt"], list(opening))
        self.assertNotIn("columns", opening["shared_payload"])
        self.assertEqual(6, opening["shared_payload"]["column_index"][
            "columns_total"])
        self.assertEqual(set(), full_keys(opening["shared_payload"]))

    def test_the_generic_variable_session_gets_the_index_too(self):
        shared = json.loads(json.dumps(self.shared))
        shared["section"] = "DEM"
        shared["assigned_variables"] = ["age"]
        task = json.loads(json.dumps(self.task))
        task["section"] = "DEM"
        task["variable"] = "age"
        task["shared_payload"]["sha256"] = session_tests._shared_sha(shared)
        built = section_session.VariableAgentSession(
            shared_payload=shared, task_payload=task,
            questionnaire_paths={"labor-form": self.pdf},
            categorical_profiles=self.categories,
            proposal_path=self.root / "Work" / "harmonization" / "age.json",
            request_log_path=self.root / "Work" / "harmonization" / "a.jsonl",
            attempt_id="age-attempt",
            runner_factory=lambda *_a, **_k: session_tests.ScriptedRunner(
                None, None, lambda _dispatch: None),
            proposal_session_factory=lambda **_kwargs: session_tests.FakeDraft(),
            output_root=self.root / "Work" / "harmonization",
        )
        opening = json.loads(built._initial_text)
        self.assertEqual("variable-specialist", opening["agent"])
        self.assertNotIn("columns", opening["shared_payload"])
        self.assertEqual(qx.column_index(shared, self.categories),
                         opening["shared_payload"]["column_index"])


class TheProfileToolTests(IndexCase):
    def test_the_tool_returns_the_full_entry_and_the_codes(self):
        replies = []
        proposal = {"variable": "lstatus", "survey_id": "GEO_2024_LFS"}

        def action(dispatch):
            replies.append(json.loads(dispatch(
                "read_column_profiles", {"columns": ["Region", "income"]})))
            dispatch("submit_variable_proposal",
                     {"variable": "lstatus", "proposal": proposal})

        built, holder, _draft = self.make_session(action)
        offered = next(tool for tool in holder["tools"]
                       if tool["name"] == "read_column_profiles")
        self.assertEqual(50, offered["input_schema"]["properties"]["columns"][
            "maxItems"])
        built.run()
        columns = {row["variable"]: row for row in self.shared["columns"]}
        reply = replies[0]
        # The full entry, with the keys that the index leaves out.
        self.assertEqual([columns["Region"], columns["income"]],
                         reply["columns"])
        self.assertEqual(set(FULL_KEYS), full_keys(reply["columns"]))
        self.assertEqual(geo.MEAN_SENTINEL, reply["columns"][1]["mean"])
        # The codes of a categorical column, with their labels.
        region = next(row for row in self.categories["columns"]
                      if row["variable"] == "Region")
        self.assertEqual({"Region": region}, reply["categories"])
        self.assertEqual(["1", "2", "3"],
                         [value["raw_value"]
                          for value in reply["categories"]["Region"]["values"]])

    def test_the_tool_refuses_an_unknown_column_and_too_many_columns(self):
        built, _holder, _draft = self.make_session()
        with self.assertRaisesRegex(section_session.SectionSessionError,
                                    "unknown assembled column"):
            built.profiles.read(["no_such_column"])
        with self.assertRaisesRegex(section_session.SectionSessionError,
                                    "1-50 distinct"):
            built.profiles.read([f"c{number}" for number in range(51)])


class ThePromptTests(unittest.TestCase):
    def test_both_prompts_name_the_index_and_the_profile_tool(self):
        # CHANGED (2026-10-05, option B): lstatus-specialist.md is gone with
        # the lstatus session, so the loop holds variable-specialist.md
        # only. The LS fill prompt names the index in its LS passage, which
        # the GEO fill does not get. The owner asked to "move lstatus onto
        # the normal LS fill with the coming routes".
        fill = section_session.FILL_PROMPT.read_text(encoding="utf-8")
        ls = " ".join(section_session.prompt_for_section(fill, "LS").split())
        geo = " ".join(section_session.prompt_for_section(fill, "GEO").split())
        passage = "The LS evidence also holds `column_index`"
        self.assertIn(passage, ls)
        self.assertIn("read the full profile and the codes of each column that "
                      "you use with `read_column_profiles`.", ls)
        self.assertNotIn(passage, geo)
        for name, step in (("variable-specialist.md", "proposal"),):
            with self.subTest(prompt=name):
                text = " ".join((PROMPTS / name).read_text(
                    encoding="utf-8").split())
                self.assertIn("The shared payload in the first message holds "
                              "`column_index`. It is a short index of every "
                              "column of the approved assembled dataset.", text)
                self.assertIn("The index does not hold the full profiles.",
                              text)
                self.assertIn(f"Before you build the {step}, read the full "
                              "profile and the codes of each column that you "
                              "use with `read_column_profiles`. One call "
                              "reads up to 50 columns.", text)
                self.assertNotIn("to inspect likely source columns", text)
                self.assertNotIn("\u2014", text)


def build_openings() -> str:
    """The fill opening and the find opening of the GEO fixtures."""
    case = unittest.TestCase()
    session_tests.SectionSessionCase.setUp(case)
    try:
        fill_runners: list = []
        build = geo.write_geo_payload(case, variables=geo.BATCH)
        section_session.run_section_fill(
            case.root, build, section="GEO", variables=list(geo.BATCH),
            find=geo.batch_find(), batch_id="b1",
            runner_factory=geo.factory(fill_runners, [[
                geo.call("subnatid1", geo.subnatid1_recode()),
                geo.call("survey", geo.survey_unresolved()),
                geo.call("urban", geo.urban_recode())]]))
        find_runners: list = []
        qx.find_or_load(case.root, geo.write_geo_payload(case),
                        section="GEO",
                        runner_factory=geo.factory(
                            find_runners, [[(qx.FIND_TOOL, geo.good_find())]]))
        texts = {"fill opening": fill_runners[0].texts[0],
                 "find opening": find_runners[0].texts[0]}
        for text in texts.values():
            if str(case.root) in text or str(case.root.resolve()) in text:
                raise AssertionError("an opening holds the temporary path")
        return "".join(f"== {title} ==\n{text}\n"
                       for title, text in texts.items())
    finally:
        case.doCleanups()


# The mark that takes the place of each part of an opening that the
# knowledge base gives.
KB_MARK = "<from the knowledge base>"


def _canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def masked(text: str) -> str:
    """``text`` with ``KB_MARK`` in place of each part that the knowledge
    base gives: the contract (knowledge) of each task, and the
    ``x-contract.source_sha256`` of each output schema. Every other byte
    stays. A message line whose JSON does not give back the same bytes
    stays unchanged, so the byte check still finds every other change."""
    lines = text.split("\n")
    for number, line in enumerate(lines):
        if not line.startswith("{"):
            continue
        try:
            message = json.loads(line)
        except ValueError:
            continue
        if "{" + ",".join(json.dumps(key) + ":" + _canonical(value)
                          for key, value in message.items()) + "}" != line:
            continue
        tasks = message.get("tasks")
        if isinstance(tasks, dict):
            for task in tasks.get("variables") or []:
                if isinstance(task, dict) and "contract" in task:
                    task["contract"] = KB_MARK
            packed = tasks.get("output_schemas") or {}
            schemas = list((packed.get("own") or {}).values()) + [packed.get("shared")]
            for schema in schemas:
                link = schema.get("x-contract") if isinstance(schema, dict) else None
                if isinstance(link, dict) and "source_sha256" in link:
                    link["source_sha256"] = KB_MARK
        lines[number] = "{" + ",".join(json.dumps(key) + ":" + _canonical(value)
                                       for key, value in message.items()) + "}"
    return "\n".join(lines)


class TheOtherOpeningsTests(unittest.TestCase):
    def test_the_fill_and_find_openings_keep_their_bytes(self):
        # CHANGED (2026-10-09, kb-k0): the byte comparison puts one mark in
        # place of each task's contract and each output schema's
        # x-contract.source_sha256, in both texts. These parts come from the
        # VAR pages and the policy statements, so a correct change to the
        # knowledge base (for example a new bullet on VAR-urban.md) changed
        # this golden file before. Every other byte of the two openings is
        # still compared, and the other direction below still finds a
        # changed fill opening. The golden file does not change. Owner,
        # 2026-10-09, to the declared test changes: "Yes, as recommended".
        # CHANGED (2026-10-27, check audit): the golden file changed in three
        # texts only: the fill rule "Each variable gets one submission and up
        # to two repairs." is the progress rule
        # (section_session.FILL_BUDGET_RULE), and the formula of the
        # arithmetic operation has no "maxItems":8 and says "2 or more
        # terms" (it said "2 to 8 terms").
        # CHANGED (2026-10-27, check audit, the card checks): the golden file
        # changed in the output schemas only. dependencies left the required
        # list and its description says that the runtime fills it, and the
        # two descriptions of a data step say "Bind it, so that code can
        # count the step." (they said "It needs a matched binding.").
        golden = GOLDEN.read_text(encoding="utf-8")
        built = build_openings()
        self.assertEqual(golden.count(KB_MARK), 0)
        self.assertEqual(masked(golden), masked(built))
        # The mask hides the three contracts and the three page hashes, and
        # nothing else.
        self.assertEqual(6, masked(golden).count(KB_MARK))

    def test_the_mask_hides_a_knowledge_base_change_only(self):
        # Added (2026-10-09, kb-k0). An INVENTED bullet in the urban
        # contract and a new hash of its page give the same masked text.
        golden = GOLDEN.read_text(encoding="utf-8")
        bullet = "- Treating source placeholder codes as valid harmonized values."
        page_hash = "3818760373f7084c3d8500683956632d238264250d4d2bcd599a44230776662f"
        self.assertEqual(3, golden.count(bullet))
        self.assertEqual(2, golden.count(page_hash))
        changed = golden.replace(
            bullet, bullet + "\\n- An invented bullet of a later page.", 1
        ).replace(page_hash, "0" * 64)
        self.assertNotEqual(golden, changed)
        self.assertEqual(masked(golden), masked(changed))
        # The other direction: a change outside the contract, such as the
        # instructions of a task, stays visible.
        fill = golden.split("\n")[1]
        task = json.loads(fill)["tasks"]["variables"][0]
        old = _canonical(task["instructions"])
        self.assertIn(old, fill)
        other = golden.replace(old, _canonical(["an invented instruction"]), 1)
        self.assertNotEqual(masked(golden), masked(other))
        # A message line that does not give back its bytes is not masked.
        spaced = golden.replace('{"message_type":', '{ "message_type":', 1)
        self.assertNotEqual(masked(golden), masked(spaced))

    def test_the_byte_check_finds_a_changed_fill_opening(self):
        # The other direction: a fill opening that also sent the column
        # index differs from the golden file.
        parts = section_session.SectionFillSession._opening_parts

        def with_index(self):
            changed = parts(self)
            return [(key, {**value, "column_index": {}})
                    if key == "shared_payload" else (key, value)
                    for key, value in changed]

        with mock.patch.object(section_session.SectionFillSession,
                               "_opening_parts", with_index):
            text = build_openings()
        self.assertNotEqual(GOLDEN.read_text(encoding="utf-8"), text)
        self.assertIn('"column_index":{}', text)
        # Added (2026-10-09, kb-k0): the masked comparison finds it too.
        self.assertNotEqual(masked(GOLDEN.read_text(encoding="utf-8")), masked(text))


if __name__ == "__main__":
    if sys.argv[1:] == ["--write-golden"]:
        # Run this only with the code of the commit before a change, to
        # record the openings that the change must keep.
        GOLDEN.write_text(build_openings(), encoding="utf-8")
    else:
        unittest.main()
