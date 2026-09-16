"""Convert a Nesstar container into one validated Stata file per dataset.

Nesstar is a legacy proprietary archive format. Several national statistical
offices still deliver a survey as a single ``.Nesstar`` container plus a
companion DDI XML file that describes the datasets inside it. A harmonizer
cannot open either one in Stata, so the survey stops before data-check.

This tool reads the container with the third-party ``nesstar-converter``
package, writes each internal dataset to its own ``.dta``, validates every
file by reopening it, and only then publishes them into the raw master
folder. The source container is never modified.

It is the first tool in Codes/tools that writes. It is registered with
``gated=True``, so the person at the keyboard reads the red box and types yes
before anything lands on disk.
"""
from __future__ import annotations

import importlib
import os
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
from importlib import metadata
from pathlib import Path
from typing import Any, Callable

from conversion_records import (
    REPLACED_DIRNAME,
    SCRIPT_SUFFIX,
    back_up_existing,
    build_config,
    clean_text,
    current_user,
    relative_to_workspace as _relative,
    safe_detail,
    sha256_of,
    verify_outputs,
    write_records,
)
from gld_folders import MASTER_NAME, SURVEY_NAME
from safety import is_inside_workspace, resolve_inside_workspace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "datacheck"))
from name_lineage import fingerprint_file, write_name_lineage  # noqa: E402

NESSTAR_MAGIC = b"NESSTART"
STATA_FORMAT_VERSION = 118
MAX_LISTED_COLUMNS = 50
# A DDI file is XML from outside the Bank. xml.etree expands internal
# entities, so a small file can claim to hold billions of nodes. The cap and
# the entity refusal below bound both the read and the expansion.
MAX_DDI_BYTES = 64 * 1024 * 1024
# An entity declaration is looked for over the whole file and in the encodings
# XML allows, because a scan of the first bytes of UTF-8 alone misses both a
# late declaration and a UTF-16 document.
ENTITY_MARKERS = (
    b"<!ENTITY",
    "<!ENTITY".encode("utf-16-le"),
    "<!ENTITY".encode("utf-16-be"),
)
SCAN_CHUNK_BYTES = 1024 * 1024
# Above this many bytes in one value, Stata needs its long-string type. pandas
# chooses by character count, then encodes the fixed-width branch as ASCII, so
# a non-Latin value in between raises unless the column is named explicitly.
STATA_FIXED_STR_MAX = 2045
# A replaced file is moved here, never destroyed. The name starts with a dot,
# so the folder walks that build the GLD audit skip it.
# Stata refuses these as variable names. pandas renames them silently, which
# would leave the report disagreeing with the file, so they are renamed here
# with the same rule as any other collision and named in renamed_columns. The
# real list is read from pandas at run time so the two cannot drift; this is
# the fallback for when that lookup fails.
STATA_RESERVED = frozenset({
    "_all", "_b", "_coef", "_cons", "_n", "_pi", "_pred", "_rc", "_se",
    "_skip", "byte", "double", "float", "if", "in", "int", "long", "str",
    "strl", "using", "with",
})


def convert_nesstar_to_dta(
    *,
    workspace: Path,
    input_path: str,
    ddi_path: str | None = None,
    output_directory: str | None = None,
    overwrite: bool = False,
    metadata_dir: str | Path | None = None,
    recorded_by: str | None = None,
) -> dict[str, Any]:
    """Convert every dataset in a Nesstar container to a validated Stata file.

    ``metadata_dir`` and ``recorded_by`` are bound by the pack at mount time,
    never taken from the model, so nothing in a survey folder can redirect
    where the records go or forge who confirmed the conversion.
    """

    workspace = Path(workspace).resolve()
    source = resolve_inside_workspace(workspace, input_path)
    _validate_nesstar_source(source, input_path)
    ddi = _resolve_ddi(workspace, source, ddi_path)
    output = _resolve_output_directory(workspace, source, output_directory)
    converter, parser_version = _load_nesstar_converter()
    source_fingerprint = fingerprint_file(source)
    ddi_fingerprint = fingerprint_file(ddi)

    try:
        output.mkdir(parents=True, exist_ok=True)
        # The staging folder sits inside the destination, so a publish is a
        # rename on one filesystem and never a half-copied file. A failure
        # anywhere below removes it and leaves the destination untouched.
        # Cleanup errors are ignored: a scanner or a sync client holding a
        # handle must not turn a finished conversion into a reported failure.
        staging_area = tempfile.TemporaryDirectory(
            prefix=".nesstar-conversion-",
            dir=output,
            ignore_cleanup_errors=True,
        )
    except OSError as exc:
        raise RuntimeError(
            f"Cannot write into {_relative(output, workspace)}: "
            f"{exc.strerror or type(exc).__name__}"
        ) from exc
    with staging_area as temporary_directory:
        staging = Path(temporary_directory).resolve()
        try:
            report = converter(
                str(source),
                str(ddi),
                str(staging),
                formats=["parquet"],
                year=_infer_year(source),
                verbose=False,
            )
        except Exception as exc:
            # The parser is third-party code reading an opaque binary. Its
            # message names the absolute paths it was working on, and that
            # string would otherwise reach the model and the report.
            raise RuntimeError(
                f"The Nesstar parser failed on "
                f"{_relative(source, workspace)}: "
                f"{safe_detail(exc, staging, workspace)}"
            ) from exc
        _materialize_stata_outputs(report, staging, ddi)
        converted = _validated_outputs(report, staging)
        import pandas as pd

        for item in converted:
            item["staged_lineage"] = write_name_lineage(
                item["staged_path"], source,
                columns=item["name_columns"],
                importer={"name": "nesstar-converter", "version": parser_version,
                          "pandas_version": pd.__version__,
                          "options": {"intermediate_format": "parquet",
                                      "year": _infer_year(source),
                                      "stata_format_version": STATA_FORMAT_VERSION,
                                      "write_index": False, "value_types": "text",
                                      "variable_labels": "DDI", "value_labels": False,
                                      "name_sanitizer": "nesstar_ascii_unique_v1"}},
                source_selection={**item["source_selection"], "full_table": True,
                                  "order_preserved": True, "ddi": ddi_fingerprint},
                source_fingerprint=source_fingerprint,
            )
        destinations = _preflight_destinations(
            converted, output, overwrite, workspace
        )
        if fingerprint_file(source) != source_fingerprint:
            raise RuntimeError("Nesstar source changed during conversion; nothing was published")
        if fingerprint_file(ddi) != ddi_fingerprint:
            raise RuntimeError("DDI metadata changed during conversion; nothing was published")

        published: list[dict[str, Any]] = []
        for item, destination, replaced in destinations:
            try:
                size = item["staged_path"].stat().st_size
                digest = sha256_of(item["staged_path"])
                backup, lineage_backup = _publish_dataset(item, destination, workspace)
            except OSError as exc:
                # A file lock or a full disk can stop a publish halfway. Say
                # which datasets already landed, so the person knows the state.
                raise RuntimeError(
                    _publish_failure(destination, workspace, published, exc)
                ) from exc
            published.append(
                {
                    "dataset": item["dataset"],
                    "path": _relative(destination, workspace),
                    "replaced_file_kept_at": (
                        _relative(backup, workspace) if backup else None
                    ),
                    "rows": item["rows"],
                    "columns": item["columns"],
                    "column_names": item["column_names"],
                    "column_names_truncated": item["column_names_truncated"],
                    "renamed_columns": item["renamed_columns"],
                    "name_lineage": _relative(Path(str(destination) + ".names.json"), workspace),
                    "name_lineage_columns": item["columns"],
                    "replaced_name_lineage_kept_at": (
                        _relative(lineage_backup, workspace) if lineage_backup else None
                    ),
                    "size_bytes": size,
                    "sha256": digest,
                    "validation_passed": True,
                    "reopened_successfully": True,
                    "replaced_existing_file": replaced,
                }
            )

    report = {
        "ok": True,
        "source": _relative(source, workspace),
        "ddi": _relative(ddi, workspace),
        "output_directory": _relative(output, workspace),
        "parser": "nesstar-converter",
        "parser_version": parser_version,
        "stata_format_version": STATA_FORMAT_VERSION,
        "datasets_converted": len(published),
        "total_rows": sum(item["rows"] for item in published),
        "metadata": {
            "variable_labels": "preserved when present in the DDI XML",
            "value_labels": "not yet written from DDI category metadata",
            "value_types": "every value is written as text, so codes keep "
                           "their leading zeros; destring in harmonization",
        },
        "outputs": published,
    }
    # The files are on disk now. Everything below describes them, so a
    # failure here is reported and never raised.
    report["records"] = _write_conversion_records(
        workspace=workspace,
        source=source,
        ddi=ddi,
        output=output,
        parser_version=parser_version,
        published=published,
        metadata_dir=metadata_dir,
        recorded_by=recorded_by,
        report_extra=report,
    )
    return report


def _write_conversion_records(
    *,
    workspace: Path,
    source: Path,
    ddi: Path,
    output: Path,
    parser_version: str,
    published: list[dict[str, Any]],
    metadata_dir: str | Path | None,
    recorded_by: str | None,
    report_extra: dict[str, Any],
) -> dict[str, Any]:
    """Write the script and the receipts, or say why they were skipped."""
    try:
        master = _gld_master_from_output(output)
        script_path = (
            master / "Programs" / f"{master.name}{SCRIPT_SUFFIX}"
            if master is not None
            else None
        )
        records_dir = _records_dir(workspace, output, metadata_dir)
        config = build_config(
            workspace=workspace,
            script_path=script_path if script_path is not None else output,
            source=source,
            ddi=ddi,
            output=output,
            parser="nesstar-converter",
            parser_version=parser_version,
            stata_format_version=STATA_FORMAT_VERSION,
            published=published,
            recorded_by=clean_text(recorded_by, 60) or current_user(),
        )
        return write_records(
            workspace=workspace,
            metadata_dir=records_dir,
            script_path=script_path,
            config=config,
            master_folder=master,
            tools_dir=Path(__file__).resolve().parent,
            report_extra=report_extra,
        )
    except Exception as exc:  # the .dta files are published; say what failed
        return {
            "ok": False,
            "written": {},
            "skipped": [],
            "notes": [],
            "errors": [f"records: {safe_detail(exc, workspace)}"],
        }


def _records_dir(
    workspace: Path,
    output: Path,
    metadata_dir: str | Path | None,
) -> Path | None:
    """Where the report and the receipts go.

    A folder given at mount time wins. Otherwise it is inferred from the GLD
    layout, the same place run_readiness writes its reports, and a layout
    that does not match means no receipts rather than receipts in a
    surprising folder.
    """
    if metadata_dir is not None:
        candidate = Path(metadata_dir)
        candidate = (candidate if candidate.is_absolute()
                     else workspace / candidate)
        if not is_inside_workspace(candidate, workspace):
            raise RuntimeError("The metadata folder resolves outside the workspace")
        return candidate
    master = _gld_master_from_output(output)
    if master is None:
        return None
    container = master.parent
    try:
        harmonized = sorted(
            child
            for child in container.iterdir()
            if child.is_dir()
            and not child.is_symlink()
            and child.name.endswith("_A_GLD")
        )
    except OSError:
        return None
    if not harmonized:
        return None
    target = harmonized[-1]
    if not is_inside_workspace(target, workspace):
        return None
    return target / "Work" / "harmonization-readiness" / "metadata"


def _gld_master_from_output(output: Path) -> Path | None:
    """The raw ``_V##_M`` folder when the output is its ``Data/Stata``."""
    if output.name.lower() != "stata" or output.parent.name.lower() != "data":
        return None
    master = output.parent.parent
    return master if MASTER_NAME.fullmatch(master.name) else None


# ---------------------------------------------------------------------------
# what the generated script calls
# ---------------------------------------------------------------------------


def verify_from_record(base: Path, record: dict[str, Any]) -> dict[str, Any]:
    """Check the recorded .dta files without converting anything."""
    result = verify_outputs(Path(base), record)
    result["source_unchanged"] = _source_unchanged(Path(base), record)
    if result["source_unchanged"] is False:
        result["problems"].append(
            "the source container no longer matches the hash recorded at "
            "conversion time, so these files were made from different data"
        )
        result["ok"] = False
    return result


def rerun_from_record(
    base: Path,
    record: dict[str, Any],
    overwrite: bool = False,
) -> dict[str, Any]:
    """Convert again from a record, and say whether the result still agrees.

    A container the office corrected produces different counts. That is the
    thing worth knowing, so a difference makes this fail rather than pass
    quietly.
    """
    base = Path(base).resolve()
    result = convert_nesstar_to_dta(
        workspace=base,
        input_path=record["input_path"],
        ddi_path=record["ddi_path"],
        output_directory=record["output_directory"],
        overwrite=overwrite,
    )
    recorded = {
        clean_text(item.get("dataset"), 120): (item.get("rows"), item.get("columns"))
        for item in record.get("datasets", [])
    }
    found = {
        clean_text(item.get("dataset"), 120): (item.get("rows"), item.get("columns"))
        for item in result.get("outputs", [])
    }
    differences: list[str] = []
    for name, before in sorted(recorded.items()):
        after = found.get(name)
        if after is None:
            differences.append(f"{name}: in the record, not in the container now")
        elif after != before:
            differences.append(
                f"{name}: {before[0]} rows and {before[1]} columns when "
                f"recorded, {after[0]} and {after[1]} now"
            )
    for name in sorted(set(found) - set(recorded)):
        differences.append(f"{name}: in the container now, not in the record")
    result["matches_record"] = not differences
    result["differences"] = differences
    result["source_unchanged"] = _source_unchanged(base, record)
    result["ok"] = bool(result.get("ok")) and not differences
    return result


def _source_unchanged(base: Path, record: dict[str, Any]) -> bool | None:
    recorded = str(record.get("source_sha256") or "")
    source = base / str(record.get("input_path", ""))
    if not recorded or not source.is_file():
        return None
    return sha256_of(source) == recorded


def _validate_nesstar_source(source: Path, given: str) -> None:
    if not source.exists():
        raise FileNotFoundError(f"Nesstar file does not exist: {given}")
    if not source.is_file():
        raise ValueError(f"Nesstar input is not a file: {given}")
    if source.suffix.lower() != ".nesstar":
        raise ValueError("Nesstar input must use the .Nesstar extension")
    with source.open("rb") as handle:
        magic = handle.read(len(NESSTAR_MAGIC))
    if magic != NESSTAR_MAGIC:
        raise ValueError(
            "Input is not a valid Nesstar container: expected the NESSTART signature"
        )


def _resolve_ddi(workspace: Path, source: Path, ddi_path: str | None) -> Path:
    if ddi_path is not None:
        ddi = resolve_inside_workspace(workspace, ddi_path)
        _validate_ddi(ddi, ddi_path)
        return ddi

    # Auto-discovery only ever accepts a file whose real location is inside
    # the workspace, so a planted symlink cannot feed outside XML to the
    # parser or copy outside variable labels into the survey.
    exact = [
        path
        for path in sorted(source.parent.iterdir())
        if path.is_file()
        and path.name.lower() == "ddi.xml"
        and is_inside_workspace(path, workspace)
    ]
    if len(exact) == 1:
        _validate_ddi(exact[0], exact[0].name)
        return exact[0].resolve()

    # iterdir with a lowercased suffix, not glob("*.xml"): glob is
    # case-sensitive on Linux and macOS and case-insensitive on Windows, so
    # the same folder would otherwise give the reviewer and the operator
    # different answers about a file named Codebook.XML.
    candidates = [
        path
        for path in sorted(source.parent.iterdir())
        if path.is_file()
        and path.suffix.lower() == ".xml"
        and is_inside_workspace(path, workspace)
        and _is_ddi_candidate(path)
    ]
    if len(candidates) == 1:
        _validate_ddi(candidates[0], candidates[0].name)
        return candidates[0].resolve()
    if not candidates:
        raise FileNotFoundError(
            "No companion DDI XML was found beside the Nesstar file; provide ddi_path"
        )
    names = ", ".join(path.name for path in candidates[:10])
    raise ValueError(
        f"Multiple companion DDI XML files were found ({names}); provide ddi_path"
    )


def _validate_ddi(path: Path, given: str) -> None:
    if not path.exists():
        raise FileNotFoundError(f"DDI XML does not exist: {given}")
    if not path.is_file():
        raise ValueError(f"DDI XML is not a file: {given}")
    if path.suffix.lower() != ".xml":
        raise ValueError("ddi_path must point to an XML file")
    _guard_xml_size_and_entities(path, given)
    if not _looks_like_ddi(path):
        raise ValueError("DDI XML contains no fileDscr dataset descriptions")


def _guard_xml_size_and_entities(path: Path, given: str) -> None:
    """Refuse a DDI file that is too large or declares its own entities.

    An entity declaration is how a few kilobytes of XML expand into gigabytes
    of nodes while the parser runs. A plain external DTD reference is left
    alone, because ElementTree never fetches one and legacy DDI files carry
    them.
    """
    size = path.stat().st_size
    if size > MAX_DDI_BYTES:
        raise ValueError(
            f"DDI XML is larger than {MAX_DDI_BYTES // (1024 * 1024)} MB: {given}"
        )
    overlap = max(len(marker) for marker in ENTITY_MARKERS) - 1
    tail = b""
    with path.open("rb") as handle:
        while chunk := handle.read(SCAN_CHUNK_BYTES):
            window = tail + chunk
            if any(marker in window for marker in ENTITY_MARKERS):
                raise ValueError(
                    "DDI XML declares XML entities, which this tool refuses "
                    f"to expand: {given}"
                )
            tail = window[-overlap:]


def _is_ddi_candidate(path: Path) -> bool:
    """Refuse an unsafe XML file before it is parsed, then test its shape."""
    try:
        _guard_xml_size_and_entities(path, path.name)
    except (ValueError, OSError):
        return False
    return _looks_like_ddi(path)


def _looks_like_ddi(path: Path) -> bool:
    try:
        for _, element in ET.iterparse(path, events=("end",)):
            if _localname(element.tag) == "fileDscr":
                return True
            element.clear()  # bound memory on a large codebook
    except (ET.ParseError, OSError, ValueError):
        return False
    return False


def _localname(tag: Any) -> str:
    return str(tag).rsplit("}", 1)[-1]


def _resolve_output_directory(
    workspace: Path,
    source: Path,
    output_directory: str | None,
) -> Path:
    if output_directory is not None:
        output = resolve_inside_workspace(workspace, output_directory)
    else:
        output = _infer_gld_stata_directory(source)
        if output is None:
            raise ValueError(
                "output_directory is required unless the input is in "
                "a GLD _V##_M/Data/Original folder"
            )
    if output.exists() and not output.is_dir():
        raise NotADirectoryError("Output path is not a directory")
    output = output.resolve()
    # An inferred folder was never checked, and Data/Stata can itself be a
    # symlink. Nothing is written until the real destination is inside.
    if not is_inside_workspace(output, workspace):
        raise ValueError("Output directory resolves outside the workspace")
    return output


def _infer_gld_stata_directory(source: Path) -> Path | None:
    original = source.parent
    data = original.parent
    master = data.parent
    if (
        original.name.lower() == "original"
        and data.name.lower() == "data"
        and MASTER_NAME.fullmatch(master.name)
    ):
        return data / "Stata"
    return None


def _load_nesstar_converter() -> tuple[Callable[..., dict[str, Any]], str]:
    try:
        module = importlib.import_module("nesstar_converter")
    except ImportError as exc:
        raise RuntimeError(
            "Nesstar conversion needs a package the pipeline does not "
            "install by default. Run: "
            'pip install "nesstar-converter>=1.0.7,<2"'
        ) from exc

    converter = getattr(module, "convert_nesstar", None)
    if not callable(converter):
        raise RuntimeError(
            "Installed nesstar-converter package does not expose convert_nesstar"
        )
    try:
        version = metadata.version("nesstar-converter")
    except metadata.PackageNotFoundError:
        version = str(getattr(module, "__version__", "unknown"))
    return converter, version


def _parser_blocks(report: Any) -> dict[str, Any]:
    if not isinstance(report, dict):
        raise RuntimeError("Nesstar parser returned an invalid conversion report")

    parser_errors = report.get("errors") or []
    if parser_errors:
        detail = "; ".join(str(error) for error in parser_errors[:5])
        raise RuntimeError(f"Nesstar conversion was incomplete: {detail}")

    blocks = report.get("blocks")
    if not isinstance(blocks, dict) or not blocks:
        raise RuntimeError("Nesstar conversion produced no datasets")
    return blocks


def _materialize_stata_outputs(report: Any, staging: Path, ddi: Path) -> None:
    blocks = _parser_blocks(report)
    labels_by_file = _ddi_variable_labels(ddi)

    for dataset, block in sorted(blocks.items()):
        if not isinstance(block, dict):
            raise RuntimeError(f"Invalid parser report for dataset {dataset}")
        validation = block.get("validation")
        if not isinstance(validation, dict) or validation.get("passed") is not True:
            raise RuntimeError(f"Internal validation failed for dataset {dataset}")

        files = block.get("files")
        if not isinstance(files, dict):
            raise RuntimeError(f"No converted files were reported for dataset {dataset}")
        # A parser-written .dta is deliberately ignored. Only the write below
        # casts values to text, attaches the DDI labels, and checks the row
        # count, and the report promises all three for every dataset.
        parquet = files.get("parquet")
        if not isinstance(parquet, dict):
            raise RuntimeError(f"No intermediate data was reported for dataset {dataset}")
        if parquet.get("error"):
            raise RuntimeError(
                f"Intermediate conversion failed for dataset {dataset}: "
                f"{parquet['error']}"
            )
        parquet_path = _staged_output_path(
            parquet,
            staging,
            ".parquet",
            str(dataset),
        )
        stata_path = parquet_path.with_suffix(".dta")
        renamed = _write_unicode_stata(
            parquet_path,
            stata_path,
            labels_by_file.get(str(block.get("fid", "")), {}),
            expected_rows=_nonnegative_int(block.get("rows"), "rows", str(dataset)),
            expected_columns=_nonnegative_int(
                block.get("columns"),
                "columns",
                str(dataset),
            ),
        )
        files["stata"] = {"path": str(stata_path)}
        block["stata_name_map"] = renamed


def _ddi_variable_labels(ddi: Path) -> dict[str, dict[str, str]]:
    labels: dict[str, dict[str, str]] = {}
    try:
        for _, element in ET.iterparse(ddi, events=("end",)):
            if _localname(element.tag) != "var":
                continue
            name = element.attrib.get("name", "").strip()
            file_ids = element.attrib.get("files", "").split()
            label = next(
                (
                    str(child.text).strip()
                    for child in element
                    if _localname(child.tag) == "labl" and child.text
                ),
                "",
            )
            element.clear()
            if not name or not label:
                continue
            for file_id in file_ids:
                labels.setdefault(file_id, {})[name] = label
    except (ET.ParseError, OSError, ValueError) as exc:
        raise RuntimeError(f"Unable to read DDI metadata: {ddi.name}") from exc
    return labels


def _write_unicode_stata(
    parquet_path: Path,
    stata_path: Path,
    labels: dict[str, str],
    *,
    expected_rows: int,
    expected_columns: int,
) -> list[dict[str, Any]]:
    try:
        import pandas as pd
    except ImportError as exc:
        raise RuntimeError("pandas is required to write Stata outputs") from exc

    try:
        frame = pd.read_parquet(parquet_path)
    except Exception as exc:
        raise RuntimeError(
            f"Converted intermediate file cannot be read: {parquet_path.name}"
        ) from exc
    if len(frame) != expected_rows or len(frame.columns) != expected_columns:
        raise RuntimeError(
            f"Intermediate row or column count disagrees for {parquet_path.name}"
        )

    original_names = list(frame.columns)
    if any(not isinstance(name, str) for name in original_names):
        raise RuntimeError("Nesstar source column names must be text")
    if len(set(original_names)) != len(original_names):
        # DDI labels are keyed by name, so assigning them to duplicate source
        # columns would invent a correspondence the container cannot prove.
        raise RuntimeError(
            f"Duplicate original column names in {parquet_path.name}; "
            "cannot attach DDI labels or record an unambiguous import mapping"
        )
    stata_names = _stata_variable_names(original_names)
    name_map = dict(zip(original_names, stata_names))
    columns = [
        {"source_ordinal": ordinal, "source_name": original, "target_name": stata}
        for ordinal, (original, stata) in enumerate(zip(original_names, stata_names), 1)
    ]
    frame.columns = stata_names
    # Every value is written as text on purpose. A survey code such as 0100
    # loses its leading zero the moment it becomes a number, and that is the
    # error the classification checks exist to catch.
    for column in frame.columns:
        frame[column] = frame[column].where(frame[column].notna(), "").astype(str)

    variable_labels = {
        name_map[original]: label.replace("\x00", " ").strip()[:80]
        for original, label in labels.items()
        if original in name_map and label.strip()
    }
    long_columns = [
        column
        for column in frame.columns
        if not frame.empty
        and frame[column].map(lambda value: len(value.encode("utf-8"))).max()
        > STATA_FIXED_STR_MAX
    ]
    try:
        frame.to_stata(
            stata_path,
            write_index=False,
            variable_labels=variable_labels,
            version=STATA_FORMAT_VERSION,
            convert_strl=long_columns or None,
        )
    except Exception as exc:
        raise RuntimeError(f"Unable to write Stata output: {stata_path.name}") from exc
    return columns


def _reserved_names() -> frozenset[str]:
    """Stata's reserved variable names, read from pandas when it will say.

    pandas holds 60; the constant above holds the common ones. Reading the
    real set keeps the two from drifting apart on a pandas upgrade.
    """
    try:
        from pandas.io.stata import StataParser  # noqa: PLC0415

        words = getattr(StataParser(), "RESERVED_WORDS", None)
        if words:
            return STATA_RESERVED | frozenset(str(word).lower() for word in words)
    except Exception:  # any pandas version that will not say keeps the fallback
        pass
    return STATA_RESERVED


def _stata_variable_names(names: list[str]) -> list[str]:
    reserved = _reserved_names()
    converted: list[str] = []
    used: set[str] = set()
    for original in names:
        base = re.sub(r"[^A-Za-z0-9_]", "_", original)
        if not base:
            base = "variable"
        if not re.match(r"[A-Za-z_]", base):
            base = f"_{base}"
        base = base[:32]
        candidate = base
        counter = 2
        while candidate.lower() in used or candidate.lower() in reserved:
            suffix = f"_{counter}"
            candidate = f"{base[: 32 - len(suffix)]}{suffix}"
            counter += 1
        converted.append(candidate)
        used.add(candidate.lower())
    return converted


def _staged_output_path(
    file_report: dict[str, Any],
    staging: Path,
    suffix: str,
    dataset: str,
) -> Path:
    path = Path(str(file_report.get("path", ""))).resolve()
    if staging != path and staging not in path.parents:
        raise RuntimeError(f"Parser reported output outside staging: {path.name}")
    if (
        not path.is_file()
        or path.is_symlink()
        or path.suffix.lower() != suffix
        or path.stat().st_size == 0
    ):
        raise RuntimeError(f"Invalid {suffix} output for dataset {dataset}")
    return path


def _validated_outputs(report: Any, staging: Path) -> list[dict[str, Any]]:
    blocks = _parser_blocks(report)

    outputs: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    for dataset, block in sorted(blocks.items()):
        if not isinstance(block, dict):
            raise RuntimeError(f"Invalid parser report for dataset {dataset}")
        validation = block.get("validation")
        if not isinstance(validation, dict) or validation.get("passed") is not True:
            raise RuntimeError(f"Internal validation failed for dataset {dataset}")

        files = block.get("files")
        stata = files.get("stata") if isinstance(files, dict) else None
        if not isinstance(stata, dict):
            raise RuntimeError(f"No Stata output was reported for dataset {dataset}")
        if stata.get("error"):
            raise RuntimeError(
                f"Stata output failed for dataset {dataset}: {stata['error']}"
            )

        staged_path = _staged_output_path(
            stata,
            staging,
            ".dta",
            str(dataset),
        )
        # Folded, because two block names differing only in case share one
        # file on a default macOS volume and on every Windows disk.
        folded = str(staged_path).casefold()
        if folded in seen_paths:
            raise RuntimeError(f"Duplicate Stata output was reported: {staged_path.name}")

        expected_rows = _nonnegative_int(block.get("rows"), "rows", dataset)
        expected_columns = _nonnegative_int(
            block.get("columns"),
            "columns",
            dataset,
        )
        column_names = _reopen_stata_output(
            staged_path,
            expected_rows,
            expected_columns,
        )
        source_columns = block.get("stata_name_map")
        if (not isinstance(source_columns, list) or len(source_columns) != expected_columns
                or any(not isinstance(column, dict)
                       or column.get("source_ordinal") != ordinal
                       or not isinstance(column.get("source_name"), str)
                       for ordinal, column in enumerate(source_columns, 1))):
            raise RuntimeError(f"Missing complete original column inventory for dataset {dataset}")
        # pandas may adjust names on a future release. The reopened file, not
        # the sanitizer's prediction, defines the import's actual target names.
        columns = [dict(column, target_name=actual)
                   for column, actual in zip(source_columns, column_names)]
        outputs.append(
            {
                "dataset": str(dataset),
                "staged_path": staged_path,
                "rows": expected_rows,
                "columns": expected_columns,
                "column_names": column_names[:MAX_LISTED_COLUMNS],
                "column_names_truncated": len(column_names) > MAX_LISTED_COLUMNS,
                "renamed_columns": [{"original": c["source_name"], "stata": c["target_name"]}
                                    for c in columns if c["source_name"] != c["target_name"]],
                "name_columns": columns,
                "source_selection": {"dataset_id": str(dataset), "file_id": str(block.get("fid", ""))},
            }
        )
        seen_paths.add(folded)

    return outputs


def _nonnegative_int(value: Any, field: str, dataset: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise RuntimeError(f"Invalid {field} count for dataset {dataset}")
    return value


def _reopen_stata_output(
    path: Path,
    expected_rows: int,
    expected_columns: int,
) -> list[str]:
    try:
        from pandas.io.stata import StataReader
    except ImportError as exc:
        raise RuntimeError("pandas is required to validate Stata outputs") from exc

    try:
        with StataReader(path, convert_categoricals=False) as reader:
            # read(1) raises StopIteration on a file with no observations, so
            # an empty roster level would abort a conversion that is correct.
            sample = reader.read(1) if expected_rows else reader.read(0)
    except Exception as exc:
        raise RuntimeError(f"Generated Stata file cannot be reopened: {path.name}") from exc

    if expected_rows > 0 and len(sample) != 1:
        raise RuntimeError(f"Generated Stata file has no readable observations: {path.name}")
    if expected_rows == 0 and len(sample) != 0:
        raise RuntimeError(f"Generated Stata row count disagrees with parser report: {path.name}")
    if len(sample.columns) != expected_columns:
        raise RuntimeError(
            f"Generated Stata column count disagrees with parser report: {path.name}"
        )
    return [str(name) for name in sample.columns]


def _preflight_destinations(
    converted: list[dict[str, Any]],
    output: Path,
    overwrite: bool,
    workspace: Path,
) -> list[tuple[dict[str, Any], Path, bool]]:
    """Decide every destination before a single file moves.

    Nothing is published unless every destination is safe, so a conflict on
    the third dataset cannot leave the first two half-written.
    """
    destinations: list[tuple[dict[str, Any], Path, bool]] = []
    conflicts: list[str] = []
    taken: set[str] = set()
    for item in converted:
        destination = output / Path(item["staged_path"].name).name
        if destination.parent.resolve() != output:
            raise RuntimeError("Refusing an output name that leaves the folder")
        # Two datasets that want one file would overwrite each other with no
        # backup. Names are folded on every platform, not only where the
        # filesystem folds: os.path.normcase does nothing on Linux and macOS,
        # yet a default macOS volume and every Windows disk fold anyway. A
        # pair differing only in case is refused everywhere, so the answer
        # does not depend on which machine runs it.
        key = destination.name.casefold()
        if key in taken:
            raise RuntimeError(
                f"Two datasets would be written to the same file: {destination.name}"
            )
        taken.add(key)
        exists = destination.exists()
        for path in (destination, Path(str(destination) + ".names.json")):
            if path.is_symlink() or (path.exists() and not path.is_file()):
                raise RuntimeError(f"Unsafe existing output path: {path.name}")
            if path.exists() and not overwrite:
                conflicts.append(path.name)
        destinations.append((item, destination, exists))
    if conflicts:
        names = ", ".join(conflicts[:10])
        raise FileExistsError(
            f"Stata output already exists ({names}); set overwrite=true to replace it"
        )
    if any(replaced or Path(str(destination) + ".names.json").exists()
           for _, destination, replaced in destinations):
        _preflight_backup_folder(workspace, output)
    return destinations


def _publish_dataset(item: dict[str, Any], destination: Path,
                     workspace: Path) -> tuple[Path | None, Path | None]:
    """Publish the validated data and its map, restoring both on an I/O failure.

    A process interruption can still occur between the two replacements. The
    manifest's target fingerprint makes that incomplete pair fail verification.
    """
    targets = (destination, Path(str(destination) + ".names.json"))
    staged = (item["staged_path"], item["staged_lineage"])
    backups: dict[Path, Path] = {}
    installed: list[Path] = []
    try:
        for target in targets:
            if target.exists():
                backups[target] = back_up_existing(target, workspace)
        for source, target in zip(staged, targets):
            os.replace(source, target)
            installed.append(target)
    except OSError:
        try:
            for target in reversed(installed):
                target.unlink(missing_ok=True)
            for target, backup in backups.items():
                os.replace(backup, target)
        except OSError as restore_error:
            kept = ", ".join(_relative(path, workspace) for path in backups.values())
            raise RuntimeError(
                f"Conversion publication and restoration failed for {destination.name}; "
                f"check the output folder and retained backups: {kept}"
            ) from restore_error
        raise
    return backups.get(targets[0]), backups.get(targets[1])


def _preflight_backup_folder(workspace: Path, output: Path) -> None:
    """Make the backup folder before anything moves, and prove it is safe.

    Path.mkdir(exist_ok=True) accepts a symlink to a directory, so a planted
    .replaced link would carry a replaced survey file out of the workspace.
    Creating it here also proves the folder can be written before the first
    publish, instead of failing between two datasets.
    """
    folder = output / REPLACED_DIRNAME
    if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
        raise RuntimeError(
            f"Unsafe backup folder: {REPLACED_DIRNAME} beside the output is "
            "not a plain directory"
        )
    try:
        folder.mkdir(exist_ok=True)
    except OSError as exc:
        raise RuntimeError(
            f"Cannot create the backup folder {_relative(folder, workspace)}: "
            f"{exc.strerror or type(exc).__name__}"
        ) from exc
    if not is_inside_workspace(folder, workspace):
        raise RuntimeError("The backup folder resolves outside the workspace")


def _publish_failure(
    destination: Path,
    workspace: Path,
    published: list[dict[str, Any]],
    exc: OSError,
) -> str:
    landed = [str(entry["path"]) for entry in published]
    detail = exc.strerror or type(exc).__name__
    message = (
        f"Could not publish {_relative(destination, workspace)}: {detail}."
    )
    if landed:
        return message + (
            " These datasets were already written and were left in place: "
            + ", ".join(landed)
            + "."
        )
    return message + " Nothing was written."


def _infer_year(path: Path) -> str:
    for parent in path.parents:
        match = SURVEY_NAME.match(parent.name)
        if match:
            return match.group("year")
    return "unknown"
