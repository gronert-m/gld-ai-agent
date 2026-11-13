"""Read the GLD do-file of a reference year into one record for each block.

The steps of this module read the reference GLD do-file as text. They never
run it. Each step takes the records of the step before it and returns new
records with more fields filled. The steps run in this order:

1. read_do_file makes one record for each GLD variable. It records the block
   lines, the raw inputs, the GLD parents, the lookups, the unplaced names,
   the macros, the row filters, the reference-year lines and the sample rules.
2. place_names places each name by its position in the do-file.
3. later_lines records the later lines and keeps one branch of each cleanup
   loop.
4. find_cross_writes records the block lines that write another GLD variable
   or a raw column.
5. find_input_changes records the lines that change a raw input of a block.
6. place_helpers records the lines and the position of each helper.

The parser is compare_logic. Reader adds three things to compare_logic.Logic.
It finds the loaded files from the data_file rows of the reference folder. It
can place a name by its position in the do-file. It keeps the names and the
storage of the reference harmonized .dta, and never its values.

Each step takes an optional reader, so the caller can parse the do-file one
time for all six steps. Without a reader, a step makes its own.

Added (2026-11-12, reference payload). This is the reader of the stopped
command build (compare/reference.py, commit 5567386c). The schema checks of
that build did not come with it. reference_payload.py is its only caller.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

import compare_logic
from compare_logic import Line, Parsed, parse_line, words


LOADS = {"use", "merge", "append"}
# A line with one of these commands changes no value, so a year in it is text.
TEXT_COMMANDS = {"la", "lab", "labe", "label", "note", "notes", "di", "dis",
                 "disp", "display"}
PREFIX = r"(?:(?:cap|capt|capture|qui|quietly|noi|noisily):?\s+)*"
# A keep or drop line that selects rows, also after a by prefix.
ROW_FILTER = re.compile(r"(?:^|:)\s*" + PREFIX
                        + r"(?:(?:drop|keep)\s+(?:if|in)\b|duplicates\s+drop\b)")
# compare_logic reads mvdecode as a line with no logic, but it writes its varlist.
MV_LINE = re.compile(r"^\s*" + PREFIX + r"mv(?:de|en)code\s+([^,]*)")
ALL_NAMES = re.compile(r"(?<![A-Za-z0-9_])_all(?![A-Za-z0-9_])")
NUMBER_VALUE = re.compile(r"^(?:\.[a-z]?|-?\d+(?:\.\d+)?)$")
ROLE_ORDER = compare_logic.ROLE_ORDER


def _new_id(kind: str, *parts: Any) -> str:
    """A stable id for one record: the kind and a short hash of its parts."""
    text = json.dumps([str(part) for part in parts], ensure_ascii=False)
    return f"{kind}-{hashlib.sha256(text.encode('utf-8')).hexdigest()[:12]}"


@lru_cache(maxsize=1)
def template_names() -> frozenset[str]:
    """Return the GLD variables of the pinned GLD template."""
    import template_adapter  # noqa: PLC0415 - the template is read only when needed

    return frozenset(template_adapter.Template.from_path().blocks)


def _open_dataset(path: Path) -> Any:
    """Read the names, labels and storage of one file. It reads no data row."""
    import compare_inventory  # noqa: PLC0415 - pyreadstat loads only when needed

    path = Path(path)
    return compare_inventory.read_dataset(path, path.parent.name)


def _file_key(text: str) -> str:
    name = re.split(r"[\\/]", text.replace("\\", "/"))[-1].strip().strip('"')
    if name and not Path(name).suffix:
        name += ".dta"
    return name.casefold()


def _inside(number: int, spans: Iterable[tuple[int, int]]) -> bool:
    return any(start <= number <= end for start, end in spans)


class Reader(compare_logic.Logic):
    """The reference do-file, parsed one time for all steps of this module.

    The reader finds each loaded file from the data_file rows. Old code looked
    for the file under the raw master itself. ``harmonized`` is the metadata
    of the reference harmonized .dta: its names and its storage.
    """

    def __init__(self, text: str, path: Path, data_files: Iterable[dict],
                 open_dataset: Callable[[Path], Any], gld_names: Iterable[str],
                 harmonized: Any = None, year: int | None = None) -> None:
        self._by_text: dict[str, dict] = {}
        self._by_name: dict[str, dict] = {}
        self._file_texts: dict[str, str] = {}
        for row in data_files:
            self._by_text.setdefault(row["path"].strip().strip('"'), row)
            self._by_name.setdefault(_file_key(row["path"]), row)
        super().__init__(text, Path(path), None, open_dataset, gld_names)
        self._all_raw = self.raw
        self._by_position = False
        self._variables: dict[tuple[str, bool], compare_logic.VariableLogic] = {}
        self._later: dict[str, dict[int, Line]] = {}
        self._made: dict[str, int] | None = None
        self._assembly: list | None = None
        self.loop_lines = {line.number for _, _, body in self.loops for line in body}
        self.harmonized_names = list(getattr(harmonized, "names", None) or [])
        self.storage = dict(getattr(harmonized, "storage", None) or {})
        self.year = year

    # -- the loaded files ---------------------------------------------------

    def _resolve(self, text: str) -> tuple[Path | None, bool]:
        """Find a loaded file from its data_file row. A name with a macro is a
        tempfile, as in compare_logic."""
        name = re.split(r"[\\/]", text.replace("\\", "/"))[-1].strip()
        if not name or "`" in name or "$" in name:
            return None, True
        row = self._by_text.get(text.strip().strip('"')) or self._by_name.get(_file_key(text))
        if row is None or not row.get("found"):
            return None, False
        resolved = Path(row["resolved_path"])
        self._file_texts[str(resolved)] = row["path"]
        return resolved, False

    def file_text(self, path: Path | None) -> str | None:
        """Return the path of a loaded file as the do-file names it."""
        return None if path is None else self._file_texts.get(str(path))

    # -- the position of a name ---------------------------------------------

    def made_at(self, name: str) -> int | None:
        """Return the line after which the GLD variable exists: the close tag
        of its first block, or an earlier line of another block that makes it."""
        if self._made is None:
            made = {variable: spans[0][1] for variable, spans in self.blocks.items()}
            for item in self.parsed:
                block = self._in_any_block(item.line.number)
                if block is None:
                    continue
                for created in item.creates:
                    if created != block and created in self.gld_names:
                        made[created] = min(made.get(created, item.line.number),
                                            item.line.number)
            self._made = made
        return self._made.get(name)

    def kind(self, name: str, at: int) -> str:
        """Place one name that the line at ``at`` reads or writes.

        A GLD variable that an earlier block made is "gld", also when a loaded
        file has a column with the same name. Else the order of compare_logic
        holds: "raw", "gld", "helper", "lookup" and "unknown"."""
        made = self.made_at(name) if name in self.gld_names else None
        if made is not None and made < at:
            return "gld"
        if name in self._all_raw:
            return "raw"
        if name in self.gld_names:
            return "gld"
        if name in self.helper_names:
            return "helper"
        if name in self.lookup_names:
            return "lookup"
        return "unknown"

    @contextmanager
    def _view(self, at: int) -> Iterator[None]:
        """Show compare_logic only the raw columns that are raw at line ``at``."""
        held = self.raw, self._by_position
        self.raw = {name: data for name, data in self._all_raw.items()
                    if self.kind(name, at) == "raw"}
        self._by_position = True
        try:
            yield
        finally:
            self.raw, self._by_position = held

    def variable(self, variable: str, by_position: bool = False
                 ) -> compare_logic.VariableLogic:
        """Logic.variable, one time for each variable. With by_position, each
        name is placed by the open tag of the block, and each helper name by
        the line that makes it. The raw column with the name of the variable
        itself is placed too (_own_input)."""
        key = (variable, by_position)
        if key not in self._variables:
            if by_position:
                spans = self.blocks.get(variable)
                at = spans[0][0] if spans else len(self.physical) + 1
                with self._view(at):
                    logic = super().variable(variable)
                    self._own_input(logic, at)
                self._variables[key] = logic
            else:
                self._variables[key] = super().variable(variable)
        return self._variables[key]

    def _own_input(self, logic: compare_logic.VariableLogic, at: int) -> None:
        """Add the raw column with the name of the variable as an input.

        Logic.variable never places the name of the variable itself. But a
        loaded raw file can hold that name, for example a raw age read by the
        age block. When no earlier block made the name and a block line reads
        or changes the column before a line of the block makes it, the column
        is a raw input. The input gets the role of that line. A line that
        changes the column in place (replace, recode, destring) keeps the raw
        values of the other rows, so its role is value. A block with no line
        that makes the column keeps the raw column as the GLD value, for
        example a block with only a label line or an empty block. Then the
        column is a value input too. A block whose own column gives the value
        sets more than missing values. A name that no loaded raw file holds
        is never an input."""
        variable = logic.variable
        if variable in logic.inputs or self.kind(variable, at) != "raw":
            return
        first = "value"
        for line in logic.lines:
            item = self.parse(line)
            roles = [role for name, role in _reads(self, item) if name == variable]
            if _writes(item, variable) and variable not in item.creates:
                roles.append("value")
            if roles:
                first = min(roles, key=ROLE_ORDER.__getitem__)
                break
            if variable in item.creates:
                return
        own = compare_logic.Input(variable, first,
                                  getattr(self._all_raw[variable], "path", None))
        logic.inputs = {variable: own, **logic.inputs}
        logic.missing_only = logic.missing_only and own.role != "value"

    def _helper(self, name: str, use: int, *rest: Any) -> None:
        if not self._by_position:
            super()._helper(name, use, *rest)
            return
        made = [item.line.number for item in self.definitions.get(name, [])
                if item.line.number < use]
        with self._view(made[-1] if made else use):
            super()._helper(name, use, *rest)

    def helper_reads(self, name: str, use: int, variable: str) -> dict[str, Any]:
        """Resolve one helper that the line at ``use`` reads, by position."""
        raw: dict[str, str] = {}
        found: dict[str, list] = {"gld": [], "lookups": [], "unknown": [],
                                  "helpers": [], "blocks": []}

        def add(column: str, role: str, via: str | None = None) -> None:
            raw.setdefault(column, via or name)

        with self._view(use):
            self._helper(name, use, variable, add, found["gld"], found["lookups"],
                         found["unknown"], found["helpers"], found["blocks"], {name})
        found["raw"] = raw
        return found

    # -- lines -------------------------------------------------------------

    def block_order(self) -> list[str]:
        return sorted(self.blocks, key=lambda name: self.blocks[name][0][0])

    def later(self, variable: str) -> dict[int, Line]:
        """Logic.later_lines by line number. A loop line holds the variable."""
        if variable not in self._later:
            self._later[variable] = {line.number: line for line in self.later_lines(variable)}
        return self._later[variable]

    def item_at(self, number: int, member: str | None = None) -> Parsed | None:
        """Return the parsed line at ``number``. A loop line gets ``member``
        in place of the loop name, when the loop holds that member."""
        for token, members, body in self.loops:
            if member not in members:
                continue
            for line in body:
                if line.number == number:
                    code = line.code.replace("`" + token + "'", member)
                    if code != line.code:
                        return parse_line(Line(line.number, line.end, code))
        return self.by_number.get(number)

    def writers(self, name: str, bound: int, skip: Iterable[tuple[int, int]]
                ) -> list[Parsed]:
        """Return each line before ``bound`` and outside ``skip`` that writes
        the column ``name``. A loop over a list that holds the name counts."""
        skip = list(skip)
        found: dict[int, Parsed] = {}
        for item in self.parsed:
            number = item.line.number
            if number < bound and not _inside(number, skip) \
                    and item.command not in LOADS and _writes(item, name):
                found[number] = item
        for token, members, body in self.loops:
            if name not in members:
                continue
            for line in body:
                if line.number >= bound or _inside(line.number, skip) or line.number in found:
                    continue
                code = line.code.replace("`" + token + "'", name)
                if code != line.code:
                    item = parse_line(Line(line.number, line.end, code))
                    if _writes(item, name):
                        found[line.number] = item
        return [found[number] for number in sorted(found)]

    def block_items(self) -> Iterator[tuple[str, Parsed]]:
        """Yield each line inside a block with the name of its block. A loop
        line inside a block comes one time for each member of the loop."""
        for item in self.parsed:
            block = self._in_any_block(item.line.number)
            if block is not None:
                yield block, item
        for token, members, body in self.loops:
            for line in body:
                block = self._in_any_block(line.number)
                if block is None:
                    continue
                for member in members:
                    code = line.code.replace("`" + token + "'", member)
                    if code != line.code:
                        yield block, parse_line(Line(line.number, line.end, code))

    def sample_rules(self, names: Iterable[str]) -> list[int]:
        """The keep and drop lines before the first block that read a name."""
        if self._assembly is None:
            self._assembly = self.assembly_lines()
        names = set(names)
        return [number for number, code, read in self._assembly
                if ROW_FILTER.search(code) and names & set(read)]

    def year_lines(self, lines: Iterable[Line]) -> list[int]:
        """The lines with a literal equal to the reference year."""
        if self.year is None:
            return []
        pattern = re.compile(r"(?<![0-9A-Za-z_.])" + str(self.year) + r"(?![0-9A-Za-z_])")
        return sorted({line.number for line in lines if pattern.search(line.code)
                       and self.parse(line).command not in TEXT_COMMANDS})


def _writes(item: Parsed, name: str) -> bool:
    """True when the line writes the column: it makes it, changes it, or
    names it in mvdecode or mvencode."""
    if name in item.creates or name in item.assigns:
        return True
    if item.command in ("mvdecode", "mvencode"):
        found = MV_LINE.match(item.line.code)
        if found:
            return name in words(found.group(1)) or bool(ALL_NAMES.search(found.group(1)))
    return False


def _reads(reader: Reader, item: Parsed) -> list[tuple[str, str]]:
    """The names that a line reads, each with its role, as Logic.variable
    reads them."""
    if item.quiet and not item.contexts and not item.conditions:
        return []
    found = [(name, "value") for low, high in item.ranges
             for name in reader._expand(low, high)]
    found += [(name, "value") for name in item.values]
    found += [(name, "condition") for name in item.conditions]
    found += [(name, "context") for name in item.contexts]
    return found


def make_reader(folder: dict[str, Any], *, open_dataset: Callable[[Path], Any] | None = None,
                gld_names: Iterable[str] | None = None, text: str | None = None) -> Reader:
    """Parse the reference do-file of the reference intake folder.

    open_dataset reads the metadata of one file, and a test passes a fake.
    gld_names are the GLD variables, by default those of the pinned template.
    text is the do-file text, by default read from do_file_path."""
    open_dataset = open_dataset or _open_dataset
    path = Path(folder["do_file_path"])
    if text is None:
        text = compare_logic.read_do_text(path)
    harmonized = open_dataset(Path(folder["harmonized_dta_path"]))
    names = template_names() if gld_names is None else gld_names
    return Reader(text, path, folder["survey_metadata"].get("data_files", []),
                  open_dataset, names, harmonized=harmonized, year=folder.get("year"))


def _input_row(reader: Reader, item: compare_logic.Input) -> dict[str, Any]:
    row: dict[str, Any] = {"name": item.name, "role": item.role, "main": bool(item.main)}
    data_file = reader.file_text(item.file)
    if data_file:
        row["data_file"] = data_file
    if item.role == "helper":
        row["via"] = item.via
    return row


def _set_names(pair: dict[str, Any], reader: Reader,
               logic: compare_logic.VariableLogic) -> None:
    """Put the names that Logic.variable placed into the pair."""
    variable = pair["gld_variable"]
    pair["source_variables"] = [_input_row(reader, item) for item in logic.inputs.values()]
    pair["gld_parents"] = [name for name in dict.fromkeys(logic.gld) if name != variable]
    pair["lookups"] = list(dict.fromkeys(logic.lookups))
    pair["unknown_names"] = list(dict.fromkeys(logic.unknown))
    pair["macros"] = list(dict.fromkeys(logic.macros))
    pair["missing_only"] = logic.missing_only
    pair["sample_rule_lines"] = reader.sample_rules(logic.inputs)


def _add_unique(pair: dict[str, Any], key: str, values: Iterable[Any]) -> None:
    held = pair.setdefault(key, [])
    for value in values:
        if value not in held:
            held.append(value)


def _no_block_pair(folder: dict[str, Any], variable: str, flag: str) -> dict[str, Any]:
    return {"id": _new_id("grp", folder["id"], variable), "gld_variable": variable,
            "intake_folder_id": folder["id"], "has_block": False, "flags": [flag]}


def _kept_later(pair: dict[str, Any], reader: Reader) -> list[Line]:
    later = reader.later(pair["gld_variable"])
    if "later_lines" in pair:
        kept = set(pair["later_lines"])
    else:
        kept = set(later) - set(pair.get("left_out_cleanup_lines", []))
    return [later[number] for number in sorted(later) if number in kept]


def _check_all(pairs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return list(pairs)


# ---------------------------------------------------------------------------
# the steps
# ---------------------------------------------------------------------------


def read_do_file(folder: dict[str, Any], *, reader: Reader | None = None,
                 open_dataset: Callable[[Path], Any] | None = None,
                 gld_names: Iterable[str] | None = None) -> list[dict[str, Any]]:
    """Make one GLD Reference Pair for each GLD variable of the reference.

    Code parses the do-file text and never runs it. A block gets its lines,
    its raw inputs with role, main flag and helper name, its GLD parents,
    lookups, unplaced names and macros, as Logic.variable reads them. Code
    also records the row filters in the block, the lines with a literal equal
    to the reference year and the sample rules before the first block that
    read an input. A GLD variable in the reference harmonized .dta with no
    block gets a pair with has_block no and a flag.
    """
    reader = reader or make_reader(folder, open_dataset=open_dataset, gld_names=gld_names)
    pairs = []
    for variable in reader.block_order():
        logic = reader.variable(variable)
        pair: dict[str, Any] = {
            "id": _new_id("grp", folder["id"], variable),
            "gld_variable": variable, "intake_folder_id": folder["id"],
            "has_block": True, "block_lines": [[start, end] for start, end in logic.blocks]}
        _set_names(pair, reader, logic)
        pair["row_filter_lines"] = [line.number for line in logic.lines
                                    if ROW_FILTER.search(line.code)]
        pair["reference_year_lines"] = reader.year_lines(logic.lines + logic.later)
        pair["flags"] = []
        pairs.append(pair)
    for variable in sorted(set(reader.harmonized_names) & reader.gld_names - set(reader.blocks)):
        pairs.append(_no_block_pair(
            folder, variable, f"The reference harmonized .dta has {variable}, but the "
                              "reference do-file has no block for it."))
    return _check_all(pairs)


def place_names(pairs: list[dict[str, Any]], folder: dict[str, Any], *,
                reader: Reader | None = None) -> list[dict[str, Any]]:
    """Place each name that a line reads by its position in the do-file.

    A name that an earlier GLD block made is a GLD parent, also when a loaded
    file has a column with the same name. Before, the raw column won, so a
    block that read the harmonized age lost its GLD parent. A helper name is
    placed at the line that makes the helper. A raw column with the name of
    the variable itself is a raw input when a block line reads or changes it
    before a line of the block makes it, or when no line of the block makes it
    (Reader._own_input).
    """
    reader = reader or make_reader(folder)
    out = copy.deepcopy(pairs)
    for pair in out:
        if pair.get("has_block"):
            _set_names(pair, reader, reader.variable(pair["gld_variable"], by_position=True))
    return _check_all(out)


def later_lines(pairs: list[dict[str, Any]], folder: dict[str, Any], *,
                reader: Reader | None = None) -> list[dict[str, Any]]:
    """Record the lines after the block that change the variable.

    In a cleanup loop, code keeps only the lines whose value fits the storage
    of the variable in the reference harmonized .dta: "." for a number and
    "" for text. It records the other lines in left_out_cleanup_lines,
    because the string branch on a numeric variable stops the copied block,
    and the target template runs its own cleanup. When the harmonized .dta
    does not have the variable, code leaves out both branches. It gives a
    flag, unless every line of the variable sets a missing value.
    """
    reader = reader or make_reader(folder)
    out = copy.deepcopy(pairs)
    for pair in out:
        if not pair.get("has_block"):
            continue
        variable = pair["gld_variable"]
        storage = reader.storage.get(variable)
        kinds: dict[int, str] = {}
        for number, line in reader.later(variable).items():
            if number in reader.loop_lines:
                kind = _value_kind(line.code)
                if kind:
                    kinds[number] = kind
        both = len(set(kinds.values())) > 1
        left = sorted(number for number, kind in kinds.items()
                      if (storage and kind != storage) or (not storage and both))
        pair["later_lines"] = sorted(set(reader.later(variable)) - set(left))
        pair["left_out_cleanup_lines"] = left
        for key in ("reference_year_lines", "row_filter_lines"):
            if key in pair:
                pair[key] = [number for number in pair[key] if number not in left]
        # A variable that is all missing gains nothing from the cleanup, so it
        # gets no flag.
        if not storage and both and not pair.get("missing_only"):
            pair.setdefault("flags", []).append(
                f"The reference harmonized .dta does not have {variable}, so code leaves "
                f"out both branches of the cleanup loop at lines {_numbers(left)}. The "
                "target template runs its own cleanup.")
    return _check_all(out)


def _value_kind(code: str) -> str | None:
    """Return "text" or "number" for the value that a line writes."""
    value = compare_logic._value_text(code).strip()
    if value.startswith('"') or value.startswith('`"'):
        return "text"
    if NUMBER_VALUE.match(value):
        return "number"
    return None


def _numbers(numbers: list[int]) -> str:
    text = [str(number) for number in numbers]
    return text[0] if len(text) == 1 else ", ".join(text[:-1]) + " and " + text[-1]


def find_cross_writes(pairs: list[dict[str, Any]], folder: dict[str, Any], *,
                      reader: Reader | None = None) -> list[dict[str, Any]]:
    """Find the block lines that write another GLD variable or a raw column.

    A line inside one block that makes or changes another GLD variable goes
    into cross_writes of its block and into cross_writers of the written
    variable. A line that only sets a missing value counts too, because it
    also changes the written variable. A block line or a kept later line that
    writes a raw column goes into raw_writes, because the copied text must
    restore the column. A name is placed by its position in the do-file.
    """
    reader = reader or make_reader(folder)
    out = copy.deepcopy(pairs)
    by_name = {pair["gld_variable"]: pair for pair in out}
    for pair in out:
        pair["cross_writers"] = []
        if pair.get("has_block"):
            pair["cross_writes"] = []
            pair["raw_writes"] = []
    for block, item in reader.block_items():
        writer = by_name.get(block)
        if writer is None or not writer.get("has_block"):
            continue
        number = item.line.number
        for name in dict.fromkeys(item.creates + item.assigns):
            if name == block:
                continue
            kind = reader.kind(name, number)
            if kind == "gld":
                _add_unique(writer, "cross_writes", [{"line": number, "gld_variable": name}])
                written = by_name.get(name)
                if written is None:
                    written = _no_block_pair(
                        folder, name, f"The reference do-file has no block for {name}, "
                                      f"but line {number} of the {block} block writes it.")
                    written["cross_writers"] = []
                    by_name[name] = written
                    out.append(written)
                _add_unique(written, "cross_writers", [{"line": number, "writer": block}])
            elif kind == "raw":
                _add_unique(writer, "raw_writes", [{"line": number, "column": name}])
    for pair in out:
        if not pair.get("has_block"):
            continue
        variable = pair["gld_variable"]
        for line in _kept_later(pair, reader):
            item = reader.parse(line)
            for name in dict.fromkeys(item.creates + item.assigns):
                if name != variable and reader.kind(name, line.number) == "raw":
                    _add_unique(pair, "raw_writes", [{"line": line.number, "column": name}])
    for pair in out:
        for key, sort in (("cross_writes", "gld_variable"), ("cross_writers", "writer"),
                          ("raw_writes", "column")):
            if key in pair:
                pair[key].sort(key=lambda row: (row["line"], row[sort]))
    return _check_all(out)


def find_input_changes(pairs: list[dict[str, Any]], folder: dict[str, Any], *,
                       reader: Reader | None = None) -> list[dict[str, Any]]:
    """Find the lines that change a raw input of a block before the block reads it.

    A line before the open tag, outside the block, that writes a raw input of
    the block is an input change line. So is a line after the block that
    writes a raw input of a kept later line, before that later line. The line
    can be in section 1.3, between two blocks, inside another block or in an
    expanded loop. Code reads the names, macros and reference-year literals
    of each such line as for a block line. A raw column that the line reads
    becomes an input with the role from that line, and code looks for the
    lines that change it too.
    """
    reader = reader or make_reader(folder)
    out = copy.deepcopy(pairs)
    for pair in out:
        if pair.get("has_block"):
            _input_changes(pair, reader)
    return _check_all(out)


def _input_changes(pair: dict[str, Any], reader: Reader) -> None:
    variable = pair["gld_variable"]
    spans = reader.blocks[variable]
    rows = {row["name"]: row for row in pair.get("source_variables", [])}
    kept = _kept_later(pair, reader)
    skip = list(spans) + [(line.number, line.number) for line in kept]
    queue = [(name, spans[0][0]) for name in rows]
    for line in kept:
        queue += [(name, line.number) for name, _ in _reads(reader, reader.parse(line))
                  if name != variable and reader.kind(name, line.number) == "raw"]
    changes: dict[tuple[int, str], dict[str, Any]] = {}
    done: set[tuple[str, int]] = set()
    added: list[Line] = []

    def add_input(name: str, role: str, main: bool, via: str | None = None) -> None:
        held = rows.get(name)
        if held is None:
            held = {"name": name, "role": role, "main": main}
            data_file = reader.file_text(getattr(reader._all_raw.get(name), "path", None))
            if data_file:
                held["data_file"] = data_file
            if role == "helper":
                held["via"] = via
            rows[name] = held
            pair.setdefault("source_variables", []).append(held)
            return
        held["main"] = held["main"] or main
        if ROLE_ORDER[role] < ROLE_ORDER[held["role"]]:
            held["role"] = role
            held.pop("via", None)
            if role == "helper":
                held["via"] = via

    while queue:
        name, bound = queue.pop(0)
        if (name, bound) in done:
            continue
        done.add((name, bound))
        for item in reader.writers(name, bound, skip):
            number = item.line.number
            if (number, name) in changes:
                continue
            row: dict[str, Any] = {"line": number, "input": name,
                                   "command": item.command or "unknown"}
            block = reader._in_any_block(number)
            if block is not None:
                row["in_block"] = block
            changes[(number, name)] = row
            added.append(item.line)
            _add_unique(pair, "macros", item.macros)
            for other, role in _reads(reader, item):
                if other == variable:
                    continue
                kind = reader.kind(other, number)
                if kind == "raw":
                    add_input(other, role, role == "value"
                              or (role == "condition" and not item.missing_value))
                    queue.append((other, number))
                elif kind == "gld":
                    _add_unique(pair, "gld_parents", [other])
                elif kind == "helper":
                    found = reader.helper_reads(other, number, variable)
                    for column, via in found["raw"].items():
                        add_input(column, "helper", True, via)
                        queue.append((column, number))
                    _add_unique(pair, "gld_parents",
                                [name for name in found["gld"] if name != variable])
                    _add_unique(pair, "lookups", found["lookups"])
                    _add_unique(pair, "unknown_names", found["unknown"])
                elif kind == "lookup":
                    _add_unique(pair, "lookups", [other])
                else:
                    _add_unique(pair, "unknown_names", [other])
    pair["input_change_lines"] = sorted(changes.values(),
                                        key=lambda row: (row["line"], row["input"]))
    pair["reference_year_lines"] = sorted(set(pair.get("reference_year_lines", []))
                                          | set(reader.year_lines(added)))
    pair["sample_rule_lines"] = reader.sample_rules(rows)


def place_helpers(pairs: list[dict[str, Any]], folder: dict[str, Any], *,
                  reader: Reader | None = None) -> list[dict[str, Any]]:
    """Record the position of each helper that a pair reads.

    A helper is a name that the do-file makes and that is not a GLD variable
    or a raw column. Code records the lines that make the helper, and the
    block that holds the first line or that it is made outside every block.
    Code also records the GLD variables that the helper lines read, because a
    helper that reads a GLD variable cannot run before that variable exists.
    The macros and reference-year literals of the helper lines go into the
    pair, because the copied text carries those lines. The helpers come from
    the block, its kept later lines and its input change lines.
    """
    reader = reader or make_reader(folder)
    out = copy.deepcopy(pairs)
    for pair in out:
        if not pair.get("has_block"):
            continue
        variable = pair["gld_variable"]
        found = list(reader.variable(variable, by_position=True).helpers)
        for change in pair.get("input_change_lines", []):
            item = reader.item_at(change["line"], change["input"])
            for other, _ in _reads(reader, item) if item is not None else []:
                if other != variable and reader.kind(other, change["line"]) == "helper":
                    found += reader.helper_reads(other, change["line"], variable)["helpers"]
        helpers: dict[str, dict[str, Any]] = {}
        for entry in found:
            held = helpers.setdefault(entry["name"], {"name": entry["name"], "lines": [],
                                                      "block": entry["block"]})
            _add_unique(held, "lines", entry["lines"])
        rows = []
        carried: list[Line] = []
        for name, held in helpers.items():
            row: dict[str, Any] = {"name": name, "lines": sorted(held["lines"])}
            if held["block"]:
                row["position"] = "inside_block"
                row["made_in_block"] = held["block"]
            else:
                row["position"] = "outside_blocks"
            row["reads_gld"] = []
            for number in row["lines"]:
                item = reader.by_number.get(number)
                if item is None:
                    continue
                carried.append(item.line)
                _add_unique(pair, "macros", item.macros)
                _add_unique(row, "reads_gld", [other for other, _ in _reads(reader, item)
                                               if reader.kind(other, number) == "gld"])
            rows.append(row)
        pair["helpers"] = sorted(rows, key=lambda row: (row["lines"][0], row["name"]))
        pair["reference_year_lines"] = sorted(set(pair.get("reference_year_lines", []))
                                              | set(reader.year_lines(carried)))
    return _check_all(out)
