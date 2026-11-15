"""The tool lists and both conversions of the real runner.

Added (2026-11-14, flat tool form). readiness_chat.build_runner sends each
tool list through to_responses_tools or to_openai_tools. Both read name,
description and input_schema at the top level of a tool. export_repair.TOOLS
had the wrapper form {"type": "function", "function": {...}}, and both
conversions raised KeyError before request 1.

The scope is fixed. This search found the files that give a tool list to
the real runner on 2026-11-14:

    grep -rlE "readiness_chat\\.build_runner|_GATEWAY_BUILD|wba\\.tool_schemas" \\
        Codes wba --include='*.py' | grep -v /tests/

The test covers the static lists of those files and the tool builders that
need no session. The builders get INVENTED variable names. A session that
builds its list in a method is covered by its own tests.

CHANGED (2026-11-14, the general agent): the list of the six tools of the
general agent (general_tools.GeneralTools.schemas) joins the scope. Its
builder needs the GLD template only, and no session.
"""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
for _folder in (ROOT / "wba", ROOT / "Codes" / "varprofile", ROOT / "Codes" / "assembly",
                HERE.parent, ROOT / "Codes" / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import readiness_chat  # noqa: E402

CONVERSIONS = (readiness_chat.to_responses_tools, readiness_chat.to_openai_tools)


def static_lists(work: Path) -> dict[str, list]:
    """Each tool list that needs no session, by a label."""
    import benchmark_tools
    import data_checks
    import general_tools
    import template_adapter
    from types import SimpleNamespace
    import duplicate_agent
    import export_repair
    import key_agent
    import questionnaire_extract
    import route_chain
    import second_look
    import wba

    lists = {
        "export_repair.TOOLS": export_repair.TOOLS,
        "key_agent.TOOL_SCHEMAS": key_agent.TOOL_SCHEMAS,
        "duplicate_agent.TOOL_SCHEMAS": duplicate_agent.TOOL_SCHEMAS,
        "wba.tool_schemas()": wba.tool_schemas(),
        "readiness_chat.CALL_TOOL": [readiness_chat.CALL_TOOL],
        "readiness_chat.DESCRIBE_TOOL": [readiness_chat.DESCRIBE_TOOL],
        # CHANGED (2026-11-14, the general agent): the tools of the agent.
        "general_tools.GeneralTools.schemas()": general_tools.GeneralTools(
            SimpleNamespace(template=template_adapter.Template.from_path())).schemas(),
        "builders": [
            route_chain.tool_schema(["age"]),
            questionnaire_extract.tool_schema({"type": "object", "properties": {}}),
            second_look.keep_schema(["lstatus"]),
            second_look.lens_schema(["lstatus"]),
            data_checks.count_schema(["age"]),
            data_checks.household_schema(),
            benchmark_tools.lookup_schema(["age"]),
        ],
    }
    for folder in ("data", "docs", "survey"):
        (work / folder).mkdir()
    for stage in ("readiness", "prep", "plan"):
        for changes in (False, True):
            tools, dispatch = readiness_chat.build_tools(
                work / "data", work / "docs", survey_root=work / "survey",
                stage=stage, code_changes=changes)
            lists[f"build_tools {stage} {changes}"] = tools
            if stage == "plan":
                lists[f"plan_tiers {changes}"] = readiness_chat.plan_tiers(tools, dispatch)[0]
    return lists


class TheToolContractTests(unittest.TestCase):
    def test_both_conversions_accept_each_tool_list(self):
        with tempfile.TemporaryDirectory() as folder:
            lists = static_lists(Path(folder))
        failed = []
        for label, tools in lists.items():
            self.assertTrue(tools, label)
            for convert in CONVERSIONS:
                try:
                    converted = convert(list(tools))
                except Exception as error:  # noqa: BLE001 - the test lists each one
                    failed.append(f"{label} {convert.__name__}: {type(error).__name__} {error}")
                    continue
                self.assertEqual(len(tools), len(converted), label)
        self.assertEqual([], failed)


if __name__ == "__main__":
    unittest.main()
