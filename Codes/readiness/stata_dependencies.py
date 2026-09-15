"""Conservative, source-ordered Stata dependency evidence; never executes code."""
from __future__ import annotations

import bisect
import copy
import re
from dataclasses import dataclass
from typing import Iterable


MAX_CODE_BYTES = 1024 * 1024
MAX_LINES = 20_000
MAX_STATEMENTS = 10_000
MAX_TRACE_ITEMS = 100_000
IDENTIFIER = re.compile(r"[^\W\d]\w*", re.UNICODE)
NUMBER = re.compile(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?|\.[a-z]?(?!\w)")
STORAGE = re.compile(r"(?:byte|int|long|float|double|str(?:\d+|L)?)$", re.IGNORECASE)
FUNCTIONS = set("abs acos asin atan ceil ceiling floor int round trunc mod exp ln log log10 sqrt max min sum "
    "cond missing mi inlist inrange real string strofreal substr usubstr ustrleft ustrright subinstr "
    "strlen ustrlen ustrtrim strtrim itrim trim lower upper ustrlower ustrupper strpos strrpos "
    "regexm regexs ustrregexm ustrregexs char uchar word wordcount subword date clock daily monthly "
    "year month day dow doy week quarter yofd mofd dofm dofc dofy ym yq mdy dhms hms td tm tq "
    "total mean rowtotal rowmean rowmax rowmin rownonmiss rowmiss group count tag seq rank cut sd "
    "variance median pctile anycount anymatch anyvalue diff mode std nvals concat rowfirst rowlast".split())
EGEN_VARLIST = set("rowtotal rowmean rowmax rowmin rownonmiss rowmiss group tag concat rowfirst rowlast".split())
PREFIXES = {"quietly", "qui", "noisily", "noi", "capture", "cap"}
RECODE_NOTE = "Recode values not mentioned in a rule may carry through unchanged; check their resulting labels before treating them as missing or uncoded."


@dataclass(frozen=True)
class _Token:
    text: str
    start: int
    end: int
    kind: str


@dataclass
class _Statement:
    tokens: list[_Token]
    line_start: int
    line_end: int
    text: str


class _AnalysisLimit(Exception):
    pass


def _macro(token: _Token) -> bool:
    if token.kind == "macro":
        return True
    if token.kind != "string":
        return False
    inner = token.text[2:-2] if token.text.startswith('`"') else token.text[1:-1]
    return "$" in inner or "`" in inner


def _quoted_end(code: str, start: int) -> tuple[int, bool]:
    compound = code.startswith('`"', start)
    index = start + (2 if compound else 1)
    depth = 1
    while index < len(code):
        if compound and code.startswith('`"', index):
            depth += 1
            index += 2
        elif compound and code.startswith('"\'', index):
            depth -= 1
            index += 2
            if not depth:
                return index, True
        elif not compound and code[index] == '"':
            if index + 1 < len(code) and code[index + 1] == '"':
                index += 2
            else:
                return index + 1, True
        else:
            index += 1
    return index, False


def _lex(code: str) -> tuple[list[_Statement], list[dict]]:
    """Mask comments without shifting offsets; strings remain single tokens."""
    newlines = [-1] + [index for index, char in enumerate(code) if char == "\n"]
    line = lambda position: bisect.bisect_left(newlines, position)
    cleaned = list(code)
    issues = []

    def mask(start, end, continuation=False):
        for position in range(start, end):
            if code[position] != "\n" or continuation:
                cleaned[position] = " "

    index = 0
    physical_start = 0
    while index < len(code):
        if code[index] == '"' or code.startswith('`"', index):
            end, closed = _quoted_end(code, index)
            if not closed:
                issues.append({"line_start": line(index), "line_end": line(max(index, end - 1)),
                    "text": code[index:end], "reason": "Unterminated quoted string; source cannot be fully parsed"})
            last_newline = code.rfind("\n", index, end)
            if last_newline >= 0:
                physical_start = last_newline + 1
            index = end
        elif code.startswith("/*", index):
            start, depth = index, 1
            index += 2
            while index < len(code) and depth:
                if code.startswith("/*", index):
                    depth += 1
                    index += 2
                elif code.startswith("*/", index):
                    depth -= 1
                    index += 2
                else:
                    index += 1
            mask(start, index, continuation=True)
            last_newline = code.rfind("\n", start, index)
            if last_newline >= 0:
                physical_start = last_newline + 1
            if depth:
                issues.append({"line_start": line(start), "line_end": line(max(start, index - 1)),
                    "text": code[start:index], "reason": "Unterminated block comment"})
        elif code.startswith("//", index) or (code[index] == "*" and not "".join(cleaned[physical_start:index]).strip()):
            end = code.find("\n", index)
            end = len(code) if end < 0 else end
            continuation = code.startswith("///", index)
            mask(index, end + (end < len(code) and continuation), continuation)
            index = end
        else:
            if code[index] == "\n":
                physical_start = index + 1
            index += 1
    clean = "".join(cleaned)
    statements = []
    tokens = []
    semicolon = False

    def flush():
        nonlocal tokens, semicolon
        if not tokens:
            return
        first, last = tokens[0], tokens[-1]
        statements.append(_Statement(tokens, line(first.start), line(last.end - 1), code[first.start:last.end]))
        if len(tokens) >= 2 and tokens[0].text == "#" and tokens[1].text.lower() == "delimit":
            semicolon = len(tokens) == 3 and tokens[2].text == ";"
        tokens = []

    index = 0
    while index < len(clean):
        char = clean[index]
        if char == "\n":
            if not semicolon or (len(tokens) >= 2 and tokens[0].text == "#" and tokens[1].text.lower() == "delimit"):
                flush()
            index += 1
            continue
        if char.isspace():
            index += 1
            continue
        if char == ";" and semicolon:
            flush()
            index += 1
            continue
        start = index
        if char == '"' or clean.startswith('`"', index):
            index, _ = _quoted_end(clean, index)
            kind = "string"
        elif char == "`":
            end = clean.find("'", index + 1)
            index = len(clean) if end < 0 else end + 1
            kind = "macro"
        elif char == "$":
            match = re.match(r"\$\{[^}]*\}|\$\w+", clean[index:])
            index += len(match[0]) if match else 1
            kind = "macro"
        elif match := NUMBER.match(clean, index):
            index = match.end()
            kind = "number"
        elif match := IDENTIFIER.match(clean, index):
            index = match.end()
            kind = "identifier"
        else:
            index += 1
            kind = "symbol"
        tokens.append(_Token(clean[start:index], start, index, kind))
        if len(statements) > MAX_STATEMENTS:
            break
    if semicolon and tokens and tokens[0].text != "#":
        issues.append({"line_start": line(tokens[0].start), "line_end": line(tokens[-1].end - 1),
            "text": code[tokens[0].start:tokens[-1].end],
            "reason": "Statement in semicolon delimiter mode has no terminating semicolon"})
    flush()
    return statements, issues


def _empty() -> dict:
    return {"raw_inputs": set(), "unresolved_inputs": set(), "input_occurrences": [],
            "commands": [], "warnings": [], "analysis_complete": True,
            "label": "", "output": False, "creates_output": False, "direct_raw": None}


def _merge(*bindings: dict) -> dict:
    result = _empty()
    for binding in bindings:
        for field in ("raw_inputs", "unresolved_inputs"):
            result[field].update(binding[field])
        for field in ("input_occurrences", "commands", "warnings"):
            for value in binding[field]:
                if value not in result[field]:
                    result[field].append(copy.deepcopy(value))
        result["analysis_complete"] &= binding["analysis_complete"]
    result["commands"].sort(key=lambda command: (command["line_start"], command["line_end"]))
    result["input_occurrences"].sort(key=lambda occurrence: occurrence["start"])
    return result


def _comma(tokens: list[_Token]) -> tuple[list[_Token], list[_Token]]:
    depth = 0
    for index, token in enumerate(tokens):
        depth += token.text in {"(", "["}
        depth -= token.text in {")", "]"}
        if token.text == "," and not depth:
            return tokens[:index], tokens[index + 1:]
    return tokens, []


class _Analyzer:
    def __init__(self, raw_names: set[str], issues: list[dict]):
        self.raw_names = raw_names
        self.bindings = {name: self.raw_binding(name) for name in raw_names}
        self.issues = list(issues)
        self.notes = []
        self.unsafe = set()
        self.context = _empty()
        self.context["analysis_complete"] = not issues
        self.blocks = []
        self.seen_data = False
        self.awaiting_use = False
        self.dataset_reads = []
        self.trace_items = 0
        self.written_names = set()
        self.creations = []

    @staticmethod
    def raw_binding(name: str) -> dict:
        result = _empty()
        result["raw_inputs"].add(name)
        result["direct_raw"] = name
        return result

    def problem(self, statement: _Statement, reason: str, *, global_effect=False):
        issue = {"line_start": statement.line_start, "line_end": statement.line_end,
                 "text": statement.text, "reason": reason}
        if issue not in self.issues:
            self.issues.append(issue)
        if global_effect:
            self.context["analysis_complete"] = False
            if reason not in self.context["warnings"]:
                self.context["warnings"].append(reason)
            for binding in self.bindings.values():
                binding["analysis_complete"] = False
                if reason not in binding["warnings"]:
                    binding["warnings"].append(reason)

    def read(self, tokens: list[_Token], statement: _Statement, *, varlist=False) -> dict:
        result = _empty()
        skip = set()
        uncertain_roles = set()
        brackets = []
        for token in tokens:
            if token.text in {"(", "["}:
                brackets.append(token.text)
            elif token.text in {")", "]"}:
                expected = "(" if token.text == ")" else "["
                if not brackets or brackets.pop() != expected:
                    brackets = ["unbalanced"]
                    break
        if brackets or (tokens and tokens[0].text == "="):
            self.problem(statement, "Unbalanced or invalid expression syntax")
            result["analysis_complete"] = False
        for index, token in enumerate(tokens):
            if _macro(token):
                reason = "Macro expansion is unresolved; dependencies and command roles may change"
                self.problem(statement, reason, global_effect=True)
                result["analysis_complete"] = False
                result["warnings"].append(reason)
                self.unsafe.update(self.raw_names)
            if token.text == "." and token.kind == "symbol":
                skip.update({index - 1, index + 1})
                self.problem(statement, "Time-series, factor, or dotted reference syntax is not modeled")
                result["analysis_complete"] = False
            if token.text in {"#", "@", ":", "?", ";"} or (varlist and token.text in {"-", "*"}):
                self.problem(statement, "Unsupported expression or abbreviated variable-list syntax")
                result["analysis_complete"] = False
                if varlist:
                    uncertain_roles.update(range(len(tokens)))
            if (not varlist and token.kind == "identifier" and index + 1 < len(tokens)
                    and tokens[index + 1].text == "(" and token.text.lower() not in FUNCTIONS):
                depth = 0
                for position in range(index + 1, len(tokens)):
                    depth += tokens[position].text == "("
                    depth -= tokens[position].text == ")"
                    uncertain_roles.add(position)
                    if not depth:
                        break
        for index, token in enumerate(tokens):
            if token.kind != "identifier" or index in skip:
                continue
            name = token.text
            if name in {"_n", "_N", "_pi"} or name.lower() in {"if", "in"}:
                continue
            if not varlist and index + 1 < len(tokens) and tokens[index + 1].text == "(":
                if name.lower() not in FUNCTIONS:
                    self.problem(statement, f"Function {name!r} is not modeled; its arguments may have additional roles")
                    result["analysis_complete"] = False
                continue
            binding = self.bindings.get(name)
            if binding is None:
                if index in uncertain_roles:
                    continue
                result["unresolved_inputs"].add(name)
                result["analysis_complete"] = False
                reason = f"Input identifier {name!r} is not a known raw variable or an earlier constructed binding"
                self.problem(statement, reason)
                result["warnings"].append(reason)
                continue
            result = _merge(result, binding)
            if index in uncertain_roles:
                self.unsafe.update(binding["raw_inputs"])
            if binding["direct_raw"] == name and self.context["analysis_complete"] and index not in uncertain_roles:
                occurrence = {"name": name, "start": token.start, "end": token.end}
                if occurrence not in result["input_occurrences"]:
                    result["input_occurrences"].append(occurrence)
        return result

    def command(self, statement: _Statement) -> dict:
        return {"line_start": statement.line_start, "line_end": statement.line_end, "text": statement.text}

    def save(self, name: str, dependencies: dict, statement: _Statement, *, replace=False, label=""):
        self.written_names.add(name)
        if not replace:
            self.creations.append({"variable": name, **self.command(statement)})
        prior = self.bindings.get(name)
        if replace and prior is None:
            prior = _empty()
            prior["unresolved_inputs"].add(name)
            prior["analysis_complete"] = False
            self.problem(statement, f"Replacement target {name!r} has not been defined")
        if not replace and prior is not None:
            self.problem(statement, f"Output name {name!r} collides with an existing variable binding")
            dependencies["analysis_complete"] = False
            dependencies["warnings"].append("Output name collision requires review")
        result = _merge(self.context, *self.blocks, dependencies, prior if replace else _empty())
        result["commands"] = _merge(result, {**_empty(), "commands": [self.command(statement)]})["commands"]
        result["label"] = (prior["label"] if replace and prior else label)
        result["output"] = True
        result["creates_output"] = prior["creates_output"] if replace and prior else not replace
        if name in self.raw_names:
            self.unsafe.add(name)
            result["warnings"].append("A raw variable name is modified or reused as an output; input-only renaming is unsafe")
        self.bindings[name] = result
        self.trace_items += sum(len(result[field]) for field in ("commands", "input_occurrences", "raw_inputs", "unresolved_inputs"))
        if self.trace_items > MAX_TRACE_ITEMS:
            raise _AnalysisLimit
        self.seen_data = True

    def unknown(self, statement: _Statement, reason: str):
        self.problem(statement, reason, global_effect=True)
        self.unsafe.update(token.text for token in statement.tokens if token.text in self.raw_names)
        # Unknown transformations may write any literal identifier in their
        # arguments; keep these names out of proposed mapping destinations.
        self.written_names.update(token.text for token in statement.tokens[1:] if token.kind == "identifier")
        if any(token.kind == "macro" for token in statement.tokens):
            self.unsafe.update(self.raw_names)

    def analyze(self, statement: _Statement):
        tokens = list(statement.tokens)
        if not tokens:
            return
        if tokens[0].text == "#":
            if [token.text.lower() for token in tokens] not in (["#", "delimit", ";"], ["#", "delimit", "cr"]):
                self.unknown(statement, "Unsupported preprocessor directive")
            return
        while tokens and tokens[0].text.lower() in PREFIXES:
            prefix = tokens.pop(0).text.lower()
            if tokens and tokens[0].text == ":":
                tokens.pop(0)
            if prefix in {"capture", "cap"}:
                self.problem(statement, "capture may suppress a failed command; successful execution is not established", global_effect=True)
        if not tokens:
            self.unknown(statement, "A prefix has no analyzable command")
            return
        by = _empty()
        if tokens[0].text.lower() in {"by", "bys", "bysort"}:
            sorts_rows = tokens[0].text.lower() in {"bys", "bysort"}
            colon = next((index for index, token in enumerate(tokens) if token.text == ":"), None)
            if colon is None:
                self.unknown(statement, "by/bysort prefix has no command separator")
                return
            by_tokens, by_options = _comma(tokens[1:colon])
            by_tokens = [token for token in by_tokens if token.text not in {"(", ")"}]
            by = self.read(by_tokens, statement, varlist=True)
            if by_options and [token.text.lower() for token in by_options] != ["sort"]:
                self.problem(statement, "Unsupported by-prefix options", global_effect=True)
            sorts_rows |= bool(by_options and [token.text.lower() for token in by_options] == ["sort"])
            if sorts_rows:
                self.context = _merge(self.context, by)
                self.context["commands"].append(self.command(statement))
                self.seen_data = True
            tokens = tokens[colon + 1:]
            while tokens and tokens[0].text.lower() in {"quietly", "qui", "noisily", "noi"}:
                tokens.pop(0)
        if not tokens:
            self.unknown(statement, "No command follows the prefix")
            return
        command = tokens[0].text.lower()
        body = tokens[1:]
        if self.awaiting_use and command not in {"use", "u", "set", "version", "log", "clear"}:
            self.problem(statement, "No verified dataset is loaded after clear", global_effect=True)
        if command == "}":
            if self.blocks:
                self.blocks.pop()
            else:
                self.unknown(statement, "Unmatched closing control-flow brace")
            if body:
                self.unknown(statement, "Commands after a closing brace are not modeled")
            return
        if command in {"if", "else", "while", "foreach", "forvalues", "for", "program"}:
            self.unknown(statement, "Control flow, loops, and program bodies are not executed; output existence may depend on their conditions")
            condition = self.read([token for token in body if token.text != "{"], statement) if command in {"if", "while"} else _empty()
            if any(token.text == "{" for token in tokens):
                self.blocks.append(condition)
            return
        if any(token.kind == "macro" for token in tokens):
            self.problem(statement, "Macro expansion is unresolved; command structure may change", global_effect=True)
            self.unsafe.update(self.raw_names)
        if command in {"gen", "generate", "g", "replace", "rep", "egen", "clonevar"}:
            if body and STORAGE.fullmatch(body[0].text):
                if command in {"gen", "generate", "g", "egen"}:
                    body = body[1:]
                else:
                    self.unknown(statement, "This assignment does not support an explicit storage prefix")
                    return
            if len(body) < 3 or body[0].kind != "identifier" or body[1].text != "=":
                self.unknown(statement, "Unsupported or macro-dependent output assignment")
                return
            name = body[0].text
            expression, options = _comma(body[2:])
            dependencies = _merge(by, self.read(expression, statement))
            if command == "egen" and expression and expression[0].text.lower() in EGEN_VARLIST:
                if any(token.text in {"-", "*"} for token in expression):
                    self.problem(statement, "egen variable-list ranges or wildcards are not expanded")
                    dependencies["analysis_complete"] = False
                    self.unsafe.update(token.text for token in expression if token.text in self.raw_names)
                    dependencies["input_occurrences"] = [item for item in dependencies["input_occurrences"]
                        if not expression[0].start <= item["start"] < expression[-1].end]
            if options:
                if command == "egen":
                    position = 0
                    while position < len(options):
                        option = options[position].text.lower()
                        if option in {"missing", "label"}:
                            position += 1
                        elif option == "by" and position + 1 < len(options) and options[position + 1].text == "(":
                            end = next((i for i in range(position + 2, len(options)) if options[i].text == ")"), None)
                            if end is None:
                                break
                            dependencies = _merge(dependencies, self.read(options[position + 2:end], statement, varlist=True))
                            position = end + 1
                        else:
                            break
                    if position < len(options):
                        self.problem(statement, "Unsupported egen option; additional dependencies may be present")
                        dependencies["analysis_complete"] = False
                else:
                    self.problem(statement, "Assignment options are not modeled")
                    dependencies["analysis_complete"] = False
            label = ""
            if command == "clonevar":
                if len(expression) != 1 or expression[0].kind != "identifier":
                    self.problem(statement, "clonevar requires one explicit source variable")
                    dependencies["analysis_complete"] = False
                elif expression[0].text in self.bindings:
                    label = self.bindings[expression[0].text]["label"]
            self.save(name, dependencies, statement, replace=command in {"replace", "rep"}, label=label)
            return
        if command in {"ren", "rename"}:
            if len(body) != 2 or any(token.kind != "identifier" for token in body):
                self.unknown(statement, "Only a single explicit rename old new pair is modeled")
                return
            old, new = body
            self.written_names.add(old.text)
            dependencies = _merge(by, self.read([old], statement, varlist=True))
            prior = self.bindings.get(old.text)
            if old.text in self.raw_names:
                self.unsafe.add(old.text)
            self.save(new.text, dependencies, statement, label=prior["label"] if prior else "")
            self.bindings.pop(old.text, None)
            return
        if command in {"recode", "recodevar"}:
            main, options = _comma(body)
            first_rule = next((i for i, token in enumerate(main) if token.text == "("), None)
            if first_rule is None or not main[:first_rule] or any(token.kind != "identifier" for token in main[:first_rule]):
                self.unknown(statement, "Recode requires explicit input variables and parenthesized rules")
                return
            inputs = main[:first_rule]
            depth = 0
            condition = []
            rule_end = len(main)
            for position, token in enumerate(main[first_rule:], first_rule):
                if not depth and token.text.lower() in {"if", "in"}:
                    condition = main[position:]
                    rule_end = position
                    break
                depth += token.text == "("
                depth -= token.text == ")"
            if depth:
                self.unknown(statement, "Unbalanced recode rules")
            if any(token.kind == "identifier" and token.text.lower() not in {"else", "missing", "nonmissing", "min", "max"}
                   for token in main[first_rule:rule_end]):
                self.problem(statement, "Recode rules contain unsupported identifiers or expressions", global_effect=True)
            generated = []
            if options:
                if options[0].text.lower() not in {"gen", "generate"} or len(options) < 4 or options[1].text != "(":
                    self.unknown(statement, "Unsupported recode options")
                    return
                end = next((i for i in range(2, len(options)) if options[i].text == ")"), None)
                if end is None or any(token.kind != "identifier" for token in options[2:end]):
                    self.unknown(statement, "Recode generated names are ambiguous")
                    return
                generated = [token.text for token in options[2:end]]
                if end != len(options) - 1:
                    self.problem(statement, "Additional recode options are not modeled", global_effect=True)
            targets = generated or [token.text for token in inputs]
            if len(targets) != len(inputs):
                self.unknown(statement, "Recode input and output counts do not match")
                return
            for source, target in zip(inputs, targets):
                dependencies = _merge(by, self.read([source], statement, varlist=True), self.read(condition, statement))
                dependencies["warnings"].append(RECODE_NOTE)
                self.save(target, dependencies, statement, replace=not generated)
            if RECODE_NOTE not in self.notes:
                self.notes.append(RECODE_NOTE)
            return
        if command in {"label", "lab", "la"}:
            if body and body[0].text.lower() in {"variable", "var", "v"}:
                if len(body) != 3 or body[1].kind != "identifier" or body[2].kind != "string":
                    self.unknown(statement, "Variable label syntax is not modeled")
                    return
                self.written_names.add(body[1].text)
                binding = self.bindings.get(body[1].text)
                if binding is None:
                    self.problem(statement, "Variable label target has not been defined")
                    return
                quoted = body[2].text
                label = quoted[2:-2] if quoted.startswith('`"') else quoted[1:-1].replace('""', '"')
                binding["label"] = label
                binding["commands"].append(self.command(statement))
                if body[1].text in self.raw_names:
                    self.unsafe.add(body[1].text)
                self.seen_data = True
                if "$" in label or "`" in label:
                    self.problem(statement, "Variable label contains an unresolved macro", global_effect=True)
                return
            if body and body[0].text.lower() in {"define", "def", "values", "val", "list", "dir", "drop", "copy", "save", "language"}:
                if body[0].text.lower() in {"values", "val"}:
                    self.unsafe.update(token.text for token in body[1:] if token.text in self.raw_names)
                    targets = body[1:-1] if len(body) > 2 else body[1:]
                    self.written_names.update(token.text for token in targets if token.kind == "identifier")
                return
            self.unknown(statement, "Unsupported label command")
            return
        if command in {"use", "u"}:
            self.dataset_read(statement, command, body)
            simple = re.fullmatch(r'(?:use|u)\s+(?:"[^"\n]+"|[^\s,]+)\s*(?:,\s*clear)?', statement.text.strip(), re.IGNORECASE)
            if not self.seen_data and simple and not any(token.kind == "macro" or "$" in token.text or "`" in token.text for token in body):
                self.notes.append(f"Line {statement.line_start}: initial use assumes the caller's selected raw profile describes {statement.text.strip()}; verify the dataset path manually.")
                self.bindings = {name: self.raw_binding(name) for name in self.raw_names}
                self.awaiting_use = False
                self.seen_data = True
            else:
                self.unknown(statement, "Dataset use/switch cannot be verified against the selected raw profile")
                self.unsafe.update(self.raw_names)
                self.bindings = {name: self.raw_binding(name) for name in self.raw_names}
                for binding in self.bindings.values():
                    binding["analysis_complete"] = False
                    binding["direct_raw"] = None
                self.seen_data = True
            return
        if command in {"merge", "append", "joinby", "cross", "frames", "frame", "import", "infile", "infix", "insheet"}:
            self.dataset_read(statement, command, body)
            self.unknown(statement, "Multi-file or replaced dataset context may require inputs outside the selected raw profile")
            self.unsafe.update(self.raw_names)
            for binding in self.bindings.values():
                binding["direct_raw"] = None
            self.seen_data = True
            return
        if command in {"sort", "gsort"}:
            keys = [token for index, token in enumerate(body)
                    if not (command == "gsort" and token.text in {"+", "-"}
                            and (not index or body[index - 1].end < token.start))]
            self.context = _merge(self.context, self.read(keys, statement, varlist=True), by)
            self.context["commands"].append(self.command(statement))
            self.seen_data = True
            return
        if command in {"drop", "keep"}:
            if body and body[0].text.lower() == "if":
                self.context = _merge(self.context, self.read(body[1:], statement), by)
                self.context["commands"].append(self.command(statement))
                for name, binding in list(self.bindings.items()):
                    if binding["output"]:
                        merged = _merge(binding, self.context)
                        merged.update(output=True, creates_output=binding["creates_output"], label=binding["label"])
                        self.bindings[name] = merged
            elif body and all(token.kind == "identifier" for token in body):
                named = {token.text for token in body}
                if not named.issubset(self.bindings):
                    self.unknown(statement, "drop/keep names an undefined binding")
                if command == "keep":
                    self.context = _merge(self.context, self.read(body, statement, varlist=True))
                    self.context["commands"].append(self.command(statement))
                removed = named if command == "drop" else set(self.bindings) - named
                self.written_names.update(removed)
                for name in removed:
                    binding = self.bindings.pop(name, None)
                    if binding:
                        self.unsafe.update(binding["raw_inputs"] if not binding["output"] else ({name} & self.raw_names))
                        if binding["output"]:
                            self.notes.append(f"Line {statement.line_start}: constructed output {name!r} is dropped and is omitted from final outputs.")
            else:
                self.unknown(statement, "drop/keep ranges, wildcards, or observation syntax are not modeled")
            self.seen_data = True
            return
        if command == "clear":
            self.written_names.update(self.bindings)
            if self.seen_data:
                self.unknown(statement, "clear removes the dataset; subsequent inputs need a newly verified context")
                self.unsafe.update(self.raw_names)
                self.bindings.clear()
            else:
                self.bindings.clear()
                self.awaiting_use = True
            return
        if command in {"version", "set", "display", "di", "describe", "describe", "summarize", "sum", "tabulate", "tab", "count", "assert", "order", "format", "compress", "save", "log", "exit"}:
            # These do not define value dependencies. Assertions and output
            # paths still require ordinary execution review outside this tool.
            referenced = {token.text for token in body if token.text in self.raw_names}
            self.unsafe.update(referenced)
            if command == "format":
                self.written_names.update(token.text for token in body if token.kind == "identifier")
            elif command == "compress":
                self.written_names.update(self.bindings)
            has_expression = command in {"display", "di", "count"} and any(token.kind in {"identifier", "macro"} for token in body)
            if referenced or has_expression or command in {"describe", "summarize", "sum", "tabulate", "tab", "assert", "order", "format"}:
                self.problem(statement, "Variable roles in this non-assignment command are not included in rename occurrences")
            if command in {"exit", "compress"}:
                self.unknown(statement, "Execution termination or storage transformation requires separate review")
            if command == "set" and body and body[0].text.lower() in {"obs", "ob", "type"}:
                self.unknown(statement, "Dataset size or default storage transformation requires separate review")
            return
        self.unknown(statement, f"Unsupported command {command!r}; effects on bindings and dependencies are unknown")

    def dataset_read(self, statement: _Statement, command: str, body: list[_Token]):
        record = {"line_start": statement.line_start, "line_end": statement.line_end,
                  "text": statement.text, "command": command}
        start = next((index + 1 for index, token in enumerate(body) if token.text.lower() == "using"), 0)
        if start < len(body):
            token = body[start]
            if token.kind == "string":
                record["path"] = token.text[2:-2] if token.text.startswith('`"') else token.text[1:-1]
            elif command in {"use", "u", "append"} or start:
                path_tokens = [token]
                for following in body[start + 1:]:
                    if following.text == "," or following.start != path_tokens[-1].end:
                        break
                    path_tokens.append(following)
                record["path"] = "".join(part.text for part in path_tokens)
        self.dataset_reads.append(record)


def analyze_do_file(code: str, raw_names: Iterable[str]) -> dict:
    """Return dependency evidence and uncertainty, never an execution claim."""
    notes = ["Static analysis only: syntax, execution success, dataset identity, and semantic equivalence require review."]
    if not isinstance(code, str):
        raise TypeError("code must be a string")
    if len(code.encode("utf-8")) > MAX_CODE_BYTES or code.count("\n") + 1 > MAX_LINES:
        return {"outputs": [], "issues": [{"line_start": 1, "line_end": code.count("\n") + 1,
            "text": "", "reason": "Do-file exceeds the size or line limit; no partial source was analyzed"}],
            "analysis_complete": False, "statement_count": 0, "unsafe_rename_inputs": [], "dataset_reads": [],
            "written_names": [], "creations": [], "notes": notes}
    names = set(raw_names)
    if any(not isinstance(name, str) or IDENTIFIER.fullmatch(name) is None for name in names):
        raise ValueError("raw_names must contain complete variable identifiers")
    statements, lexical_issues = _lex(code)
    if len(statements) > MAX_STATEMENTS:
        return {"outputs": [], "issues": [{"line_start": 1, "line_end": code.count("\n") + 1,
            "text": "", "reason": "Do-file exceeds the statement limit; no partial source was analyzed"}],
            "analysis_complete": False, "statement_count": 0, "unsafe_rename_inputs": [], "dataset_reads": [],
            "written_names": [], "creations": [], "notes": notes}
    analyzer = _Analyzer(names, lexical_issues)
    try:
        for statement in statements:
            analyzer.analyze(statement)
    except _AnalysisLimit:
        return {"outputs": [], "issues": [{"line_start": 1, "line_end": code.count("\n") + 1,
            "text": "", "reason": "Dependency expansion exceeds the analysis budget; no partial source was analyzed"}],
            "analysis_complete": False, "statement_count": len(statements), "unsafe_rename_inputs": sorted(names),
            "dataset_reads": analyzer.dataset_reads, "written_names": sorted(analyzer.written_names),
            "creations": analyzer.creations, "notes": notes}
    if analyzer.blocks and statements:
        analyzer.problem(statements[-1], "Unclosed control-flow block", global_effect=True)
    outputs = []
    for name, binding in analyzer.bindings.items():
        if not binding["output"]:
            continue
        commands = sorted(binding["commands"], key=lambda item: (item["line_start"], item["line_end"]))
        outputs.append({"variable": name, "raw_inputs": sorted(binding["raw_inputs"]),
            "creates_output": binding["creates_output"],
            "unresolved_inputs": sorted(binding["unresolved_inputs"]),
            "line_start": commands[0]["line_start"], "line_end": commands[-1]["line_end"],
            "commands": commands, "label": binding["label"], "warnings": list(dict.fromkeys(binding["warnings"])),
            "analysis_complete": binding["analysis_complete"],
            "input_occurrences": sorted(binding["input_occurrences"], key=lambda item: item["start"])})
    return {"outputs": outputs, "issues": analyzer.issues,
            "analysis_complete": not analyzer.issues and all(item["analysis_complete"] for item in outputs),
            "statement_count": len(statements), "unsafe_rename_inputs": sorted(analyzer.unsafe),
            "dataset_reads": analyzer.dataset_reads,
            "written_names": sorted(analyzer.written_names), "creations": analyzer.creations,
            "notes": notes + analyzer.notes}
