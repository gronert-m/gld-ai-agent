"""A registry of tools any agent can mount.

A tool is a name, the function that does the work, and a schema describing
its arguments. The registry hands the schemas to a model in the neutral shape
the readiness engine already converts to every provider's format, and it runs
a tool by name with every exception turned into a structured error the model
can read and recover from.

The one addition over a plain lookup table is the gate. A tool registered with
``gated=True`` does not run until the gate callable returns True, which in the
agents means the person at the keyboard has read the red box and typed yes.
The registry itself has no opinion about how the box is drawn: the agent
passes its own gate at construction, and the default is a plain prompt so the
registry works with no other module on the path.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable

ToolFn = Callable[..., Any]
GateFn = Callable[[str, dict], bool]

MAX_RESULT_CHARS = 60_000


@dataclass(frozen=True)
class Tool:
    name: str
    function: ToolFn
    description: str
    parameters: dict
    gated: bool


def _yes(answer: Any) -> bool:
    """Whether a typed answer is a yes, by the pipeline's one rule."""
    import sys  # noqa: PLC0415
    from pathlib import Path as _Path  # noqa: PLC0415

    readiness = str(_Path(__file__).resolve().parents[1] / "readiness")
    if readiness not in sys.path:
        sys.path.insert(0, readiness)
    try:
        import ui  # noqa: PLC0415

        return ui.is_yes(answer)
    except Exception:
        # CHANGED (2026-10-15, reply style): the copy of ui.YES_WORDS
        # and of ui.yes_text. A test keeps them equal.
        text = " ".join(str(answer or "").lower().replace(",", " ")
                        .split()).rstrip(".!, ")
        return text in {
            "y", "ye", "yes", "yeas", "yess", "yesss", "ys", "yse", "yes'",
            "yea", "yeah", "yeh", "yep", "yup", "yah", "yuh",
            "sure", "ok", "okay", "yes please"}


def plain_gate(name: str, args: dict) -> bool:
    """The default gate: print the call, wait for a typed yes."""
    print(f"\n  The agent proposes to run {name} with:")
    for key, value in args.items():
        print(f"    {key}: {value!r}")
    return _yes(input(f"  Type yes to run {name}: "))


class ToolRegistry:
    def __init__(self, gate: GateFn = plain_gate) -> None:
        self._tools: dict[str, Tool] = {}
        self._gate = gate
        self._turn_hooks: list[Callable[[], Any]] = []

    def register(
        self,
        name: str,
        function: ToolFn,
        description: str,
        parameters: dict,
        gated: bool = False,
        on_turn: Callable[[], Any] | None = None,
    ) -> None:
        """Add one tool. ``on_turn`` runs at each new_turn().

        CHANGED (2026-10-07, calculation tool): ``on_turn``, so a tool with
        a cap per turn (run_calculation) starts its count again when the
        person sends a message."""
        if name in self._tools:
            raise ValueError(f"tool already registered: {name}")
        self._tools[name] = Tool(name, function, description, parameters, gated)
        if on_turn is not None:
            self._turn_hooks.append(on_turn)

    def new_turn(self) -> None:
        """A new message of the person: each turn hook runs once."""
        for hook in self._turn_hooks:
            hook()

    def has(self, name: str) -> bool:
        return name in self._tools

    def names(self) -> list[str]:
        return sorted(self._tools)

    def schemas(self) -> list[dict]:
        """Neutral schemas: {name, description, input_schema}."""
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "input_schema": tool.parameters,
            }
            for tool in (self._tools[n] for n in sorted(self._tools))
        ]

    def execute(self, name: str, args: dict | None = None) -> str:
        """Run one tool and return its result as a string for the model.

        Dict and list results are rendered as JSON. A gated tool runs only
        when the gate returns True. No exception escapes: the model gets a
        structured error and the conversation continues.
        """
        args = dict(args or {})
        tool = self._tools.get(name)
        if tool is None:
            return _render({"ok": False, "error": f"unknown tool: {name}"})
        if tool.gated:
            # A gate that cannot ask must refuse. On a closed or captured
            # stdin input() raises, and that must not escape and end the
            # session, nor be read as approval.
            try:
                approved = self._gate(name, args)
            except Exception as exc:
                return _render({
                    "ok": False,
                    "error": "could not ask the person at the keyboard to "
                             f"confirm ({type(exc).__name__}); nothing ran.",
                })
            if not approved:
                return _render({
                    "ok": False,
                    "error": "the person at the keyboard did not confirm; "
                             "nothing ran.",
                })
        try:
            result = tool.function(**args)
        except Exception as exc:  # surfaced to the model, never crashes the loop
            return _render({
                "ok": False,
                "error": str(exc),
                "error_type": type(exc).__name__,
            })
        return _render(result)

    # A bound method with the (name, args) -> str shape the chat engines expect.
    def dispatch(self, name: str, args: dict) -> str:
        return self.execute(name, args)


def _render(result: Any) -> str:
    if isinstance(result, str):
        text = result
    else:
        text = json.dumps(result, indent=2, default=str, ensure_ascii=False)
    if len(text) > MAX_RESULT_CHARS:
        return text[:MAX_RESULT_CHARS] + (
            f"\n[truncated: {len(text) - MAX_RESULT_CHARS:,} more characters; the "
            "text above is cut mid-JSON. Narrow the request: a smaller root, "
            "fewer checks, or lower max_* limits]"
        )
    return text
