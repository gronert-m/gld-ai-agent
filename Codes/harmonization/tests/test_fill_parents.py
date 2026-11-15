"""The fill graph of the sections that fill at the same time.

Added (2026-11-14, parallel sections). When sections fill at the same time,
the fill of a section starts only after each section of
schema_catalog.FILL_PARENTS has ended. So each input that a variable reads
from another section must be in the closure of the parents of its section.
Else a fill or a draft step can read an input that does not exist yet.

The test reads the static inputs: NEEDS, OPERATION_INPUTS,
EDUCATION_AGE_INPUTS and SECOND_JOB. It also checks the weight, which the
shares of each draft step read. A proposal can also declare an input of an
earlier section that is no parent. The run covers that input, because the
first draft step of a section waits for every earlier section. No model
call and no network call happen.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _folder in (HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import schema_catalog as catalog  # noqa: E402
import template_adapter  # noqa: E402


def section_of() -> dict:
    """{variable: the code of its agent} for each variable of an agent."""
    return {name: agent.code for agent in catalog.AGENTS for name in agent.variables}


def closure(code: str) -> set:
    """Each section that the fill of ``code`` waits for, also through a parent."""
    found, stack = set(), list(catalog.FILL_PARENTS[code])
    while stack:
        parent = stack.pop()
        if parent not in found:
            found.add(parent)
            stack.extend(catalog.FILL_PARENTS[parent])
    return found


def reads() -> list:
    """(variable, input) for each static input of a variable."""
    pairs = [(name, parent) for name, parents in catalog.NEEDS.items()
             for parent in parents]
    for operation in catalog.OPERATION_INPUTS:
        for name in catalog.OPERATIONS[operation].variables:
            pairs += [(name, item)
                      for item in catalog.operation_inputs(operation, name)]
    pairs += [(name, item) for name in template_adapter.education_age_variables()
              for item in catalog.EDUCATION_AGE_INPUTS]
    pairs += list(catalog.SECOND_JOB.items())
    return pairs


class FillParentsTests(unittest.TestCase):
    def test_each_agent_has_parents_that_come_earlier(self):
        self.assertEqual(catalog.AGENT_CODES, tuple(catalog.FILL_PARENTS))
        for position, code in enumerate(catalog.AGENT_CODES):
            for parent in catalog.FILL_PARENTS[code]:
                self.assertIn(parent, catalog.AGENT_CODES[:position], code)

    def test_each_input_from_another_section_is_in_the_closure(self):
        sections = section_of()
        checked = 0
        for name, item in reads():
            reader, owner = sections.get(name), sections.get(item)
            if reader is None or owner is None or reader == owner:
                continue
            checked += 1
            self.assertIn(owner, closure(reader), f"{name} reads {item}")
        self.assertGreater(checked, 0)

    def test_the_section_of_the_weight_is_in_each_closure(self):
        owner = section_of()[catalog.WEIGHT_VARIABLES[0]]
        for code in catalog.AGENT_CODES:
            if code != owner:
                self.assertIn(owner, closure(code), code)


if __name__ == "__main__":
    unittest.main()
