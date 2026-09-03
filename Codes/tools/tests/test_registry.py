"""The registry: schemas, dispatch, error capture, and the gate."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from registry import ToolRegistry


def add(a: int, b: int) -> dict:
    return {"ok": True, "sum": a + b}


def boom() -> dict:
    raise ValueError("no")


class RegistryTests(unittest.TestCase):
    def test_schemas_are_neutral_and_sorted(self):
        reg = ToolRegistry()
        reg.register("zeta", add, "z", {"type": "object", "properties": {}})
        reg.register("alpha", add, "a", {"type": "object", "properties": {}})
        names = [t["name"] for t in reg.schemas()]
        self.assertEqual(names, ["alpha", "zeta"])
        self.assertEqual(set(reg.schemas()[0]), {"name", "description", "input_schema"})

    def test_execute_renders_json_and_captures_errors(self):
        reg = ToolRegistry()
        reg.register("add", add, "", {"type": "object", "properties": {}})
        reg.register("boom", boom, "", {"type": "object", "properties": {}})
        self.assertEqual(json.loads(reg.execute("add", {"a": 2, "b": 3}))["sum"], 5)
        err = json.loads(reg.execute("boom", {}))
        self.assertFalse(err["ok"]); self.assertEqual(err["error_type"], "ValueError")
        unknown = json.loads(reg.execute("nope", {}))
        self.assertIn("unknown tool", unknown["error"])

    def test_duplicate_names_are_refused(self):
        reg = ToolRegistry()
        reg.register("add", add, "", {})
        with self.assertRaises(ValueError):
            reg.register("add", add, "", {})

    def test_gated_tool_needs_the_gate(self):
        calls = []
        reg = ToolRegistry(gate=lambda name, args: calls.append((name, args)) or False)
        reg.register("add", add, "", {}, gated=True)
        out = json.loads(reg.execute("add", {"a": 1, "b": 1}))
        self.assertFalse(out["ok"]); self.assertIn("did not confirm", out["error"])
        self.assertEqual(calls, [("add", {"a": 1, "b": 1})])
        reg2 = ToolRegistry(gate=lambda name, args: True)
        reg2.register("add", add, "", {}, gated=True)
        self.assertEqual(json.loads(reg2.execute("add", {"a": 1, "b": 1}))["sum"], 2)

    def test_ungated_tool_never_consults_the_gate(self):
        reg = ToolRegistry(gate=lambda n, a: (_ for _ in ()).throw(AssertionError("gate touched")))
        reg.register("add", add, "", {})
        self.assertEqual(json.loads(reg.execute("add", {"a": 1, "b": 1}))["sum"], 2)

    def test_huge_results_are_truncated_with_a_note(self):
        reg = ToolRegistry()
        reg.register("big", lambda: {"rows": ["x" * 1000] * 100}, "", {})
        out = reg.execute("big", {})
        self.assertIn("[truncated:", out)

    def test_dispatch_has_the_engine_shape(self):
        reg = ToolRegistry()
        reg.register("add", add, "", {})
        self.assertIsInstance(reg.dispatch("add", {"a": 1, "b": 2}), str)


if __name__ == "__main__":
    unittest.main()


class GateFailureTests(unittest.TestCase):
    def test_a_gate_that_raises_is_a_refusal_not_an_approval(self) -> None:
        ran = []

        def exploding_gate(name, args):
            raise EOFError("no stdin")

        registry = ToolRegistry(gate=exploding_gate)
        registry.register(
            name="writes",
            function=lambda: ran.append(1) or {"ok": True},
            description="a gated tool",
            parameters={"type": "object", "properties": {}},
            gated=True,
        )

        result = json.loads(registry.execute("writes", {}))

        self.assertFalse(result["ok"])
        self.assertIn("could not ask", result["error"])
        self.assertEqual(ran, [])
