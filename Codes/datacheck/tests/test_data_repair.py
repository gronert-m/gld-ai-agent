"""Same-format repairs preserve strings and retain the original on failure."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
import os
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import data_repair as repair


def write_source(path, rows, *, encoding="utf-16", delimiter=";", **kwargs):
    with path.open("w", encoding=encoding, newline="") as handle:
        writer = csv.writer(handle, delimiter=delimiter, **kwargs)
        writer.writerows(rows)
    return path.read_bytes()


def read_cells(path, delimiter=","):
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.reader(handle, delimiter=delimiter))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def test_utf16_semicolon_repair_preserves_every_cell_and_archives_exact_bytes(tmp_path):
    source = tmp_path / "households.csv"
    rows = [["id", "answer", "note", "blank"],
            ["00123", "NA", 'quoted "answer", with comma', ""],
            ["00000", "null", "two\r\nphysical lines", " "],
            ["00001", "-0.00", "tabs\tremain", "NaN"]]
    original = write_source(source, rows)
    with repair.prepare_repair(source, {"encoding": "utf-16", "delimiter": ";"}) as prepared:
        assert source.read_bytes() == original
        assert read_cells(prepared.staged_path) == rows
        assert prepared.staged_path.suffix == ".csv"
        assert prepared.staged_path.parent != source.parent
        assert prepared.rows == 3 and prepared.columns == 4
        assert prepared.summary["all_cells_verified"]
        assert prepared.source_sha256 == sha(original)
        archive = tmp_path / "Archive" / source.name
        receipt = repair.publish_repair(prepared, archive)
        assert receipt["status"] == "repaired"
        assert receipt["source_path"] == str(source)
        assert archive.read_bytes() == original
        assert read_cells(source) == rows
        assert sha(source.read_bytes()) == receipt["repaired_sha256"]
    assert not prepared.staging_directory.exists()


@pytest.mark.parametrize("extension,output_delimiter", [(".tsv", "\t"), (".tab", "\t"), (".txt", ",")])
def test_repairs_keep_original_extension_and_normal_delimiter(tmp_path, extension, output_delimiter):
    source = tmp_path / ("people" + extension)
    rows = [["id", "value"], ["001", "NA"], ["002", ""]]
    write_source(source, rows, encoding="utf-32", delimiter="|")
    with repair.prepare_repair(source, {"encoding": "utf-32", "delimiter": "|"}) as prepared:
        assert prepared.output_delimiter == output_delimiter
        assert prepared.staged_path.suffix == extension
        assert read_cells(prepared.staged_path, output_delimiter) == rows


def test_declining_needs_no_publish_and_removes_temporary_repair(tmp_path):
    source = tmp_path / "data.csv"
    original = write_source(source, [["id", "v"], ["001", "NA"]])
    with repair.prepare_repair(source, {"encoding": "utf-16", "delimiter": ";"}) as prepared:
        staged = prepared.staged_path
    assert source.read_bytes() == original
    assert not staged.exists()
    assert not (tmp_path / "Archive").exists()


def test_explicit_staging_folder_is_used_and_cleaned(tmp_path):
    source = tmp_path / "source.csv"
    write_source(source, [["id", "v"], ["001", "NA"]])
    staging = tmp_path / "Work" / "data_repairs" / "staging"
    staging.mkdir(parents=True)
    with repair.prepare_repair(source, {"encoding": "utf-16", "delimiter": ";"}, staging_dir=staging) as prepared:
        assert prepared.staging_directory.parent == staging
    assert not list(staging.iterdir())


@pytest.mark.parametrize("content,message", [
    ('id,v\n1,"unfinished\n', "quoting"),
    ("id,id\n1,2\n", "duplicate"),
    ("id,\n1,2\n", "empty column"),
    ("id,v\n1,2,3\n", "different number"),
    ("id,v\n\n1,2\n", "different number"),
    ("id\n00123\n00124\n", "one column"),
])
def test_malformed_or_unsupported_structure_never_changes_original(tmp_path, content, message):
    source = tmp_path / "source.csv"
    original = content.encode("utf-16")
    source.write_bytes(original)
    with pytest.raises(repair.DataRepairError, match=message):
        repair.prepare_repair(source, {"encoding": "utf-16", "delimiter": ","})
    assert source.read_bytes() == original
    assert not (tmp_path / "Archive").exists()


def test_checks_the_whole_file_not_just_the_diagnostic_sample(tmp_path):
    source = tmp_path / "source.csv"
    source.write_text("id,v\n" + "001,ok\n" * 10000 + "002,late,extra\n", encoding="utf-8")
    assert not repair.probe_file(source)["needs_repair"]
    with pytest.raises(repair.DataRepairError, match="10002"):
        repair.prepare_repair(source, {"encoding": "utf-8", "delimiter": ","})


def test_no_undecodable_byte_is_replaced_or_dropped(tmp_path):
    source = tmp_path / "source.csv"
    original = b"id,v\n001,private-secret-\xff\n"
    source.write_bytes(original)
    with pytest.raises(repair.DataRepairError) as error:
        repair.prepare_repair(source, {"encoding": "utf-8", "delimiter": ","})
    assert "private-secret" not in str(error.value)
    assert source.read_bytes() == original


def test_source_change_during_confirmation_refuses_publish(tmp_path):
    source = tmp_path / "source.csv"
    write_source(source, [["id", "v"], ["001", "NA"]])
    archive = tmp_path / "Archive" / source.name
    with repair.prepare_repair(source, {"encoding": "utf-16", "delimiter": ";"}) as prepared:
        newer = b"id,v\n002,new version\n"
        source.write_bytes(newer)
        with pytest.raises(repair.DataRepairError, match="source changed"):
            repair.publish_repair(prepared, archive)
        assert source.read_bytes() == newer
        assert not archive.exists()


def test_staged_change_refuses_publish(tmp_path):
    source = tmp_path / "source.csv"
    original = write_source(source, [["id", "v"], ["001", "NA"]])
    archive = tmp_path / "Archive" / source.name
    with repair.prepare_repair(source, {"encoding": "utf-16", "delimiter": ";"}) as prepared:
        prepared.staged_path.write_text("id,v\n002,edited\n")
        with pytest.raises(repair.DataRepairError, match="temporary repair changed"):
            repair.publish_repair(prepared, archive)
    assert source.read_bytes() == original
    assert not archive.exists()


def test_archive_collision_is_not_overwritten(tmp_path):
    source = tmp_path / "source.csv"
    original = write_source(source, [["id", "v"], ["001", "NA"]])
    archive = tmp_path / "Archive" / source.name
    archive.parent.mkdir()
    archive.write_bytes(b"existing archive")
    with repair.prepare_repair(source, {"encoding": "utf-16", "delimiter": ";"}) as prepared:
        with pytest.raises(repair.DataRepairError, match="occupied"):
            repair.publish_repair(prepared, archive)
    assert source.read_bytes() == original
    assert archive.read_bytes() == b"existing archive"


@pytest.mark.parametrize("failure", [OSError("locked"), KeyboardInterrupt()])
def test_publish_failure_or_interrupt_keeps_original(tmp_path, monkeypatch, failure):
    source = tmp_path / "source.csv"
    original = write_source(source, [["id", "v"], ["001", "NA"]])
    archive = tmp_path / "Archive" / source.name
    with repair.prepare_repair(source, {"encoding": "utf-16", "delimiter": ";"}) as prepared:
        def fail_replace(*args):
            raise failure
        monkeypatch.setattr(repair.os, "replace", fail_replace)
        expected = KeyboardInterrupt if isinstance(failure, KeyboardInterrupt) else repair.DataRepairError
        with pytest.raises(expected):
            repair.publish_repair(prepared, archive)
        assert source.read_bytes() == original
        assert not archive.exists()


def test_interrupt_immediately_after_replacement_rolls_back(tmp_path, monkeypatch):
    source = tmp_path / "source.csv"
    original = write_source(source, [["id", "v"], ["001", "NA"]])
    archive = tmp_path / "Archive" / source.name
    real_replace = os.replace
    calls = 0
    def interrupt_after_replace(left, right):
        nonlocal calls
        calls += 1
        real_replace(left, right)
        if calls == 1:
            raise KeyboardInterrupt()
    with repair.prepare_repair(source, {"encoding": "utf-16", "delimiter": ";"}) as prepared:
        monkeypatch.setattr(repair.os, "replace", interrupt_after_replace)
        with pytest.raises(KeyboardInterrupt):
            repair.publish_repair(prepared, archive)
        assert source.read_bytes() == original
        assert not archive.exists()


def test_failed_rollback_retains_original_archive(tmp_path, monkeypatch):
    source = tmp_path / "source.csv"
    original = write_source(source, [["id", "v"], ["001", "NA"]])
    archive = tmp_path / "Archive" / source.name
    real_replace = os.replace
    calls = 0
    def failing_replace(left, right):
        nonlocal calls
        calls += 1
        if calls == 1:
            real_replace(left, right)
            raise KeyboardInterrupt()
        raise OSError("rollback unavailable")
    with repair.prepare_repair(source, {"encoding": "utf-16", "delimiter": ";"}) as prepared:
        monkeypatch.setattr(repair.os, "replace", failing_replace)
        with pytest.raises(repair.DataRepairError, match="archive was retained"):
            repair.publish_repair(prepared, archive)
        assert archive.read_bytes() == original
        assert sha(source.read_bytes()) == prepared.repaired_sha256


def test_source_symlinks_are_not_followed(tmp_path):
    target = tmp_path / "target.csv"
    original = write_source(target, [["id", "v"], ["001", "NA"]])
    link = tmp_path / "link.csv"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("symlink creation is unavailable")
    with pytest.raises(repair.DataRepairError, match="regular file"):
        repair.probe_file(link)
    with pytest.raises(repair.DataRepairError, match="regular file"):
        repair.prepare_repair(link, {"encoding": "utf-16", "delimiter": ";"})
    assert target.read_bytes() == original


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="FIFO is not available")
def test_fifo_is_refused_before_reading(tmp_path):
    source = tmp_path / "fifo.csv"
    os.mkfifo(source)
    with pytest.raises(repair.DataRepairError, match="regular file"):
        repair.probe_file(source)


def test_probe_only_returns_structure_not_header_names_or_values(tmp_path):
    source = tmp_path / "source.csv"
    write_source(source, [["private-header", "value"], ["private-cell", "00123"]])
    result = repair.probe_file(source)
    assert result["bom"] == "UTF-16 LE"
    assert result["needs_repair"]
    assert result["encoding_candidates"] == ["utf-16"]
    candidate = next(item for item in result["candidates"] if item["delimiter"] == ";")
    assert candidate["consistent"] and candidate["columns"] == 2
    assert "private-header" not in json.dumps(result)
    assert "private-cell" not in json.dumps(result)


def test_probe_marks_semicolon_csv_but_not_normal_csv(tmp_path):
    source = tmp_path / "source.csv"
    write_source(source, [["id", "v"], ["001", "NA"]], encoding="utf-8")
    assert repair.probe_file(source)["needs_repair"]
    write_source(source, [["id", "v"], ["001", "NA"]], encoding="utf-8", delimiter=",")
    assert not repair.probe_file(source)["needs_repair"]


def test_truncated_probe_does_not_mistake_partial_last_record_for_malformed_data(tmp_path, monkeypatch):
    source = tmp_path / "source.csv"
    source.write_text("id,v\n001,ok\n002,a long field\n003,ok\n")
    monkeypatch.setattr(repair, "PROBE_BYTES", 15)  # cuts through the third record
    result = repair.probe_file(source)
    assert result["sample_truncated"]
    assert not result["needs_repair"]


def test_legacy_punctuation_encoding_is_flagged_as_ambiguous(tmp_path):
    source = tmp_path / "source.csv"
    source.write_bytes("id,v\n001,\u201cquoted\u201d\n".encode("cp1252"))
    result = repair.probe_file(source)
    assert result["needs_repair"]
    assert "ambiguous" in result["reason"]


def test_unsupported_format_is_explicit(tmp_path):
    source = tmp_path / "source.xlsx"
    source.write_bytes(b"not a CSV")
    result = repair.probe_file(source)
    assert not result["supported"]
    assert result["status"] == "unsupported"
    with pytest.raises(repair.DataRepairError, match="different reader"):
        repair.prepare_repair(source, {"encoding": "utf-8", "delimiter": ","})


def test_time_limit_does_not_mutate_source(tmp_path, monkeypatch):
    source = tmp_path / "source.csv"
    original = write_source(source, [["id", "v"], ["001", "NA"]])
    monkeypatch.setattr(repair, "MAX_SECONDS", -1)
    with pytest.raises(repair.DataRepairError, match="time limit"):
        repair.prepare_repair(source, {"encoding": "utf-16", "delimiter": ";"})
    assert source.read_bytes() == original


def test_txt_with_ambiguous_header_remains_unmodified(tmp_path):
    source = tmp_path / "source.txt"
    original = write_source(source, [["id", "contains\ttab"], ["001", "NA"]])
    with pytest.raises(repair.DataRepairError, match="TXT header remains ambiguous"):
        repair.prepare_repair(source, {"encoding": "utf-16", "delimiter": ";"})
    assert source.read_bytes() == original


def test_txt_tab_in_data_survives_without_affecting_header_reading(tmp_path):
    source = tmp_path / "source.txt"
    rows = [["id", "note"], ["001", "contains\ttab"]]
    write_source(source, rows)
    with repair.prepare_repair(source, {"encoding": "utf-16", "delimiter": ";"}) as prepared:
        assert read_cells(prepared.staged_path) == rows


def test_standalone_carriage_returns_are_quoted_and_preserved(tmp_path):
    source = tmp_path / "source.csv"
    rows = [["id", "note"], ["001", "one\rtwo"]]
    write_source(source, rows)
    with repair.prepare_repair(source, {"encoding": "utf-16", "delimiter": ";"}) as prepared:
        assert read_cells(prepared.staged_path) == rows


def test_requested_quote_and_escape_settings_preserve_literal_text(tmp_path):
    source = tmp_path / "source.csv"
    rows = [["id", "note"], ["001", "one'quoted;cell"], ["002", 'slash\\and"quote']]
    write_source(source, rows, quotechar="'", escapechar="\\", doublequote=False)
    with repair.prepare_repair(source, {"encoding": "utf-16", "delimiter": ";",
                                        "quotechar": "'", "escapechar": "\\", "doublequote": False}) as prepared:
        assert read_cells(prepared.staged_path) == rows
