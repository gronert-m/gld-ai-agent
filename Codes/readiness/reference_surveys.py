"""Read-only discovery and confined paths for other years of one GLD survey."""
from __future__ import annotations

import copy
import json
import os
import re
from collections import deque
from pathlib import Path, PurePosixPath


MAX_DEPTH = 3
MAX_DIRECTORIES = 500
MAX_DIRECTORY_ENTRIES = 1000
MAX_YEARS = 20
MAX_RESULTS = 50
MAX_RESPONSE_CHARS = 20_000
MAX_VERSION_PATHS = 5
MAX_VERSION_PATH_CHARS = 2_000
MAX_WARNING_CHARS = 2_000

_HARMONIZED = re.compile(r"^(?P<base>.+)_V(?P<master>\d{2})_M_V\d{2}_A_GLD$", re.IGNORECASE)
_RAW = re.compile(r"^(?P<base>.+)_V(?P<master>\d{2})_M$", re.IGNORECASE)
_SURVEY = re.compile(r"^(?P<country>[A-Za-z]{3})_(?P<year>\d{4})_(?P<survey>.+)$")


def _identity(name: str) -> dict | None:
    kind = "container"
    version = _HARMONIZED.fullmatch(name)
    if version:
        kind = "harmonized"
    else:
        version = _RAW.fullmatch(name)
        if version:
            kind = "raw"
    base = version["base"] if version else name
    match = _SURVEY.fullmatch(base)
    if not match:
        return None
    return {"country": match["country"].upper(), "year": int(match["year"]),
            "survey": match["survey"], "base": base, "kind": kind,
            "master_version": int(version["master"]) if version else None}


def _root_path(value: Path, label: str) -> Path:
    """Configured roots are trusted boundaries; canonicalize user path aliases."""
    return Path(value).expanduser().resolve()


def _relative_path(value: str, label: str) -> PurePosixPath:
    if not isinstance(value, str) or not value or "\\" in value or "\x00" in value:
        raise ValueError(f"{label} must be a nonempty relative POSIX path")
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError(f"{label} must stay inside its reference folder")
    return path


def _json_size(value) -> int:
    return len(json.dumps(value, ensure_ascii=False))


def _bounded_result(result: dict) -> dict:
    """Keep discovery within the chat budget without publishing hidden IDs."""
    paths_shortened = False
    for entry in result["surveys"]:
        keys = ("raw_paths", "harmonized_paths")
        paths = {key: entry[key][:MAX_VERSION_PATHS] for key in keys}
        while _json_size(paths) > MAX_VERSION_PATH_CHARS and any(paths.values()):
            longest = max(keys, key=lambda key: sum(len(path) for path in paths[key]))
            paths[longest].pop()
        if any(paths[key] != entry[key] for key in keys):
            entry.update({f"{key}_total": len(entry[key]) for key in keys})
            entry.update(paths, paths_truncated=True)
            paths_shortened = True

    warnings = []
    warnings_shortened = False
    for warning in result["warnings"]:
        shortened = warning if len(warning) <= 500 else warning[:500] + " [shortened]"
        if _json_size([*warnings, shortened]) <= MAX_WARNING_CHARS:
            warnings.append(shortened)
            warnings_shortened |= shortened != warning
        else:
            warnings_shortened = True
    result["warnings"] = warnings
    if warnings_shortened:
        result["truncated"] = True
        result["warnings_truncated"] = True
        warnings.append("Some scan warnings were shortened or omitted to keep the response bounded.")
    if paths_shortened:
        result["truncated"] = True
        warnings.append("Version paths were shortened; path totals include every discovered version. "
                        "Use list_reference_files on the reference to browse all versions.")
    if _json_size(result) > MAX_RESPONSE_CHARS:
        result["truncated"] = True
        warnings.append("Discovery response limit reached; some references were omitted. "
                        "Filter years or lower limit to inspect a smaller selection.")
        while result["surveys"] and _json_size(result) > MAX_RESPONSE_CHARS:
            result["surveys"].pop()
    if _json_size(result) > MAX_RESPONSE_CHARS:
        raise ValueError("Configured survey paths exceed the discovery response limit; use shorter root paths")
    return result


class SurveyReferences:
    """Discover adjacent survey years without traversing the user's whole disk.

    The default scope is the active container's parent. A raw or harmonized
    input nested in its matching container uses that container's parent too.
    Discovery stops at recognised survey folders and at the public scan limits.
    resolve() accepts only IDs returned by this instance's latest discover()
    and checks paths again before a reader uses them. It never creates files.
    """

    def __init__(self, survey_root: Path, reference_root: Path | None = None):
        self.survey_root = _root_path(survey_root, "active survey root")
        if not self.survey_root.is_dir():
            raise FileNotFoundError(f"Active survey folder does not exist: {self.survey_root}")
        self._active_identity = _identity(self.survey_root.name)
        if self._active_identity is None:
            raise ValueError("Active survey folder must be named CCC_YYYY_SURVEY, "
                             "optionally followed by GLD version suffixes")
        active = self._active_identity
        container = self.survey_root
        if (active["kind"] != "container"
                and container.parent.name.casefold() == active["base"].casefold()):
            container = container.parent
        self.reference_root = _root_path(
            reference_root if reference_root is not None else container.parent,
            "reference root")
        self.active = {key: active[key] for key in ("country", "year", "survey")}
        self.active["path"] = str(self.survey_root)
        self._known: dict[str, dict] = {}

    def _same_family(self, identity: dict) -> bool:
        return (identity["country"] == self.active["country"]
                and identity["survey"].casefold() == self.active["survey"].casefold())

    def _confined(self, base: Path, relative: PurePosixPath) -> Path:
        target = base
        for part in relative.parts:
            target = target / part
            if target.is_symlink():
                raise ValueError(f"Symbolic links are not allowed in reference paths: {target}")
        # Recheck the base and root as well: either can be swapped after discovery.
        for component in (base, *base.parents):
            if component.is_symlink():
                raise ValueError(f"Reference folder now uses a symbolic link: {component}")
            if component == self.reference_root:
                break
        resolved = target.resolve(strict=True)
        if not resolved.is_relative_to(self.reference_root) or not resolved.is_relative_to(base):
            raise ValueError("The requested path escapes the discovered reference folder")
        return resolved

    def _entry(self, path: Path, identity: dict, children: list[Path]) -> dict:
        raw, harmonized = [], []
        if identity["kind"] == "raw":
            raw = [str(path)]
        elif identity["kind"] == "harmonized":
            harmonized = [str(path)]
        else:
            for child in children:
                parsed = _identity(child.name)
                if not parsed or parsed["base"].casefold() != identity["base"].casefold():
                    continue
                if parsed["kind"] == "raw":
                    raw.append(str(child))
                elif parsed["kind"] == "harmonized":
                    harmonized.append(str(child))
        status = ("raw_and_harmonized" if raw and harmonized else "raw_only" if raw
                  else "harmonized_only" if harmonized else "container_only")
        masters = {_identity(Path(member).name)["master_version"]
                   for member in (*raw, *harmonized)}
        return {"reference": path.relative_to(self.reference_root).as_posix(),
                **{key: identity[key] for key in ("country", "year", "survey")},
                "path": str(path), "raw_paths": raw, "harmonized_paths": harmonized,
                "status": status,
                "multiple_versions": len(raw) > 1 or len(harmonized) > 1 or len(masters) > 1}

    def discover(self, years: list[int] | None = None, limit: int = 10) -> dict:
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_RESULTS:
            raise ValueError(f"limit must be an integer from 1 to {MAX_RESULTS}")
        if years is not None:
            if (not isinstance(years, list) or len(years) > MAX_YEARS
                    or any(isinstance(year, bool) or not isinstance(year, int)
                           or not 1000 <= year <= 9999 for year in years)):
                raise ValueError(f"years must be a list of at most {MAX_YEARS} four-digit integer years")
            wanted = set(years)
        else:
            wanted = None
        self._known = {}
        result = {"active": dict(self.active), "reference_root": str(self.reference_root),
                  "root_status": "available", "surveys": [], "truncated": False,
                  "warnings": [], "limits": {"depth": MAX_DEPTH, "directories": MAX_DIRECTORIES,
                                              "entries_per_directory": MAX_DIRECTORY_ENTRIES,
                                              "response_chars": MAX_RESPONSE_CHARS}}
        root = self.reference_root
        if not root.exists():
            result.update(root_status="missing", warnings=[f"Reference root does not exist: {root}"])
            return _bounded_result(result)
        if not root.is_dir():
            result.update(root_status="not_directory", warnings=[f"Reference root is not a directory: {root}"])
            return _bounded_result(result)
        self._confined(root, PurePosixPath("."))

        def children(path: Path) -> list[Path]:
            found = []
            try:
                with os.scandir(path) as entries:
                    for count, item in enumerate(entries, 1):
                        if count > MAX_DIRECTORY_ENTRIES:
                            result["truncated"] = True
                            result["warnings"].append(f"Directory entry limit reached; skipped children of {path}")
                            return []
                        if (not item.name.startswith(".") and not item.is_symlink()
                                and item.is_dir(follow_symlinks=False)):
                            found.append(Path(item.path))
            except OSError as exc:
                result["warnings"].append(f"Could not inspect {path}: {exc}")
                if path == root:
                    result["root_status"] = "unreadable"
            return sorted(found, key=lambda item: item.name)

        queue = deque([(root, 0)])
        entries = []
        inspected = 0
        while queue:
            if inspected >= MAX_DIRECTORIES:
                result["truncated"] = True
                result["warnings"].append("Directory scan limit reached; choose a narrower reference root")
                break
            path, depth = queue.popleft()
            inspected += 1
            try:
                self._confined(root, PurePosixPath(path.relative_to(root).as_posix()))
            except (OSError, ValueError):
                continue
            identity = _identity(path.name)
            if identity:
                if (self._same_family(identity) and identity["year"] != self.active["year"]
                        and (wanted is None or identity["year"] in wanted)):
                    entries.append(self._entry(path, identity, children(path)))
                # Raw/Doc/Work inside any recognised survey are not discovery roots.
                continue
            descendants = children(path)
            if depth >= MAX_DEPTH:
                if descendants:
                    result["truncated"] = True
                continue
            queue.extend((child, depth + 1) for child in descendants
                         if child.name.casefold() not in {"data", "doc", "work"})
        entries.sort(key=lambda entry: (abs(entry["year"] - self.active["year"]),
                                        entry["year"], entry["reference"]))
        year_counts: dict[int, int] = {}
        for entry in entries:
            year_counts[entry["year"]] = year_counts.get(entry["year"], 0) + 1
        for entry in entries:
            entry["multiple_versions"] |= year_counts[entry["year"]] > 1
        if len(entries) > limit:
            result["truncated"] = True
        result["surveys"] = entries[:limit]
        _bounded_result(result)
        self._known = {entry["reference"]: copy.deepcopy(entry) for entry in result["surveys"]}
        return result

    def resolve(self, reference: str, path: str = ".") -> tuple[dict, Path]:
        relative_reference = _relative_path(reference, "reference")
        relative_path = _relative_path(path, "path")
        if reference not in self._known:
            raise ValueError(f"Unknown reference {reference!r}; discover reference surveys first")
        base = self._confined(self.reference_root, relative_reference)
        if not base.is_dir():
            raise ValueError(f"Reference survey is no longer a directory: {reference}")
        identity = _identity(base.name)
        if (not identity or not self._same_family(identity)
                or identity["year"] == self.active["year"]):
            raise ValueError("Reference must be another year of the active country and survey family")
        resolved = self._confined(base, relative_path)
        return copy.deepcopy(self._known[reference]), resolved
