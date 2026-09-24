"""Use the whole approved assembly and explicit column provenance."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from unittest.mock import patch

import pandas as pd
import pyreadstat
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import execution_context as ec
import revisions
import execution_fixtures as fx


def _with_gld_knowledge(receipt, tmp_path):
    """Attach one real compiled page to a fixture coding receipt."""
    import variable_contract

    source = (HERE.parents[2] / "Environment Prepping" / "GLD Schema"
              / "DEM" / "VAR-age.md")
    page = tmp_path / "schema" / "DEM" / "VAR-age.md"
    page.parent.mkdir(parents=True)
    page.write_bytes(source.read_bytes())
    name = "DEM/VAR-age.md"
    contract = variable_contract.compile_page(page, source_name=name)
    validation = variable_contract.make_receipt(contract, [{
        "check": "fixture", "status": "pass",
        "message": "the fixture contract was checked",
    }])
    held = deepcopy(receipt)
    held["gld_knowledge"] = {
        "path": str(page), **ec.file_fingerprint(page),
        "contract_sha256": variable_contract.contract_hash(contract),
    }
    held["input_revision"] = revisions.fingerprint({
        key: value for key, value in held.items()
        if key != "input_revision"})
    return held, validation, page


def test_full_assembly_replaces_candidate_subsample_and_uses_canonical_work(tmp_path):
    survey, data, paths, plan = fx.write_survey(tmp_path, versioned=True)
    ctx = ec.load(survey)
    assert "V02_A_GLD/Work" in str(ctx.assembly_path)
    assert len(ctx.reader.frame("assembled.dta")) == 4
    assert ctx.resolve("D2", "raw", {"D2": "women.dta"}) == "raw"
    assert dict(ctx.reader.columns("women.dta"))["raw"] == "Survey answer"
    with pytest.raises(FileNotFoundError, match="only assembled"):
        ctx.reader.frame("women.dta")
    ctx.reader.frame("assembled.dta")["raw"] = 999
    assert ctx.reader.frame("assembled.dta")["raw"].tolist() == [1, 2, 3, 4]


def test_upstream_approval_replayed_in_dependency_order_and_failed_retry_retires(tmp_path):
    survey, data, paths, plan = fx.write_survey(tmp_path)
    first = ec.load(survey)
    age = fx.approval("age", "gen age = raw + 10", first)
    revisions.succeed(paths["cards_dir"], revisions.begin(paths["cards_dir"], "age"), age)
    second = ec.load(survey)
    adult = fx.approval("adult", "gen adult = age >= 12", second, ["age"])
    revisions.succeed(paths["cards_dir"], revisions.begin(paths["cards_dir"], "adult"), adult)
    ctx = ec.load(survey, target="coded")
    assert [c["variable"] for c in ctx.upstream_cards] == ["age", "adult"]
    assert ctx.reader.frame("assembled.dta")["adult"].tolist() == [0, 1, 1, 1]
    # A rewrite of age cannot depend on adult produced from the old age.
    rebuilding = ec.load(survey, target="age")
    assert rebuilding.upstream_cards == []
    attempt = revisions.begin(paths["cards_dir"], "age")
    with pytest.raises(ValueError, match="superseded"):
        ctx.assert_unchanged()
    revisions.fail(paths["cards_dir"], attempt, {"variable": "age", "review": {"state": "agent_failed"}})
    # The option-b ruling: the failed retry retires age, so adult's
    # block refuses at replay. The session still starts, the note
    # names adult, and nothing of the old age reaches the frame.
    after = ec.load(survey, target="coded")
    assert after.upstream_cards == []
    assert len(after.replay_notes) == 1
    assert "adult" in after.replay_notes[0]
    assert "age" not in after.reader.frame("assembled.dta").columns


def test_legacy_or_changed_input_approval_never_executes(tmp_path):
    survey, data, paths, plan = fx.write_survey(tmp_path)
    ctx = ec.load(survey)
    saved = fx.approval("age", "gen age = raw", ctx)
    saved.pop("provenance")
    revisions.succeed(paths["cards_dir"], revisions.begin(paths["cards_dir"], "age"), saved)
    with pytest.raises(ValueError, match="no versioned input"):
        ec.load(survey)
    saved = fx.approval("age", "gen age = raw", ctx)
    revisions.succeed(paths["cards_dir"], revisions.begin(paths["cards_dir"], "age"), saved)
    frame = ctx.reader.frame("assembled.dta"); frame["raw"] = 9
    pyreadstat.write_dta(frame, str(paths["assembled"]))
    with pytest.raises(ValueError, match="differs from the coding input"):
        ec.load(survey)


def test_metadata_or_assembly_changes_invalidate_existing_context(tmp_path):
    survey, data, paths, plan = fx.write_survey(tmp_path)
    ctx = ec.load(survey)
    frame, _ = ec.key_tools._read_dta(data / "women.dta")
    pyreadstat.write_dta(frame, str(data / "women.dta"), column_labels={"raw": "A changed question"})
    with pytest.raises(ValueError, match="metadata changed"):
        ctx.assert_unchanged()
    with pytest.raises(ValueError, match="metadata changed"):
        ec.validate_receipt(ctx.receipt, survey)


def test_changed_gld_knowledge_invalidates_saved_card_receipt(tmp_path):
    survey, data, paths, plan = fx.write_survey(tmp_path)
    ctx = ec.load(survey)
    receipt, validation, page = _with_gld_knowledge(ctx.receipt, tmp_path)
    assert ec.validate_receipt(
        receipt, survey, contract_validation=validation)

    page.write_text(page.read_text(encoding="utf-8") + "\n",
                    encoding="utf-8")
    with pytest.raises(ValueError, match="GLD knowledge page changed"):
        ec.validate_receipt(
            receipt, survey, contract_validation=validation)


@pytest.mark.parametrize(
    "field", ["source_sha256", "contract_sha256", "input_contract_sha256"])
def test_mismatched_knowledge_or_card_contract_receipt_is_refused(
        tmp_path, field):
    survey, data, paths, plan = fx.write_survey(tmp_path)
    ctx = ec.load(survey)
    receipt, validation, page = _with_gld_knowledge(ctx.receipt, tmp_path)
    if field == "input_contract_sha256":
        receipt["gld_knowledge"]["contract_sha256"] = "0" * 64
        receipt["input_revision"] = revisions.fingerprint({
            key: value for key, value in receipt.items()
            if key != "input_revision"})
    else:
        validation[field] = "0" * 64
    with pytest.raises(ValueError, match="binding-contract .* (stale|mismatched)"):
        ec.validate_receipt(
            receipt, survey, contract_validation=validation)


def test_incomplete_or_stale_assembly_refused_before_reading_rows(tmp_path):
    survey, data, paths, plan = fx.write_survey(tmp_path)
    plan["append_key"] = ["pid"]
    paths["assembly_plan"].write_text(json.dumps(plan))
    with pytest.raises(ValueError, match="older plan"):
        ec.load(survey)
    plan["status"] = "incomplete"
    paths["assembly_plan"].write_text(json.dumps(plan))
    with pytest.raises(ValueError, match="completed, approved"):
        ec.load(survey)


def test_lookup_frames_only_from_allowlist_and_fingerprint_changes_block(tmp_path):
    survey, data, paths, plan = fx.write_survey(tmp_path)
    pyreadstat.write_dta(pd.DataFrame({"raw": [1, 2, 3, 4], "lookup": [3, 4, 5, 6]}), str(data / "lookup.dta"))
    paths["crosswalks"].parent.mkdir(parents=True, exist_ok=True)
    paths["crosswalks"].write_text(json.dumps({"crosswalks": [{"dataset": "lookup.dta"}]}))
    ctx = ec.load(survey)
    assert list(ctx.using("lookup.dta")["lookup"]) == [3, 4, 5, 6]
    with pytest.raises(ValueError, match="approved crosswalk"):
        ctx.using("men.dta")
    paths["crosswalks"].write_text(json.dumps({"crosswalks": []}))
    with pytest.raises(ValueError, match="changed"):
        ctx.assert_unchanged()


def test_crosswalk_metadata_only_change_invalidates_saved_receipt(tmp_path):
    survey, data, paths, plan = fx.write_survey(tmp_path)
    pyreadstat.write_dta(
        pd.DataFrame({"code": [1, 2], "mapped": [3, 4]}),
        str(data / "lookup.dta"),
    )
    paths["crosswalks"].parent.mkdir(parents=True, exist_ok=True)
    paths["crosswalks"].write_text(json.dumps({"crosswalks": [{
        "dataset": "lookup.dta", "kinds": ["lookup"],
        "key": ["code"], "key_status": "unique_primary_key_found",
    }]}))
    ctx = ec.load(survey)

    paths["crosswalks"].write_text(json.dumps({"crosswalks": [{
        "dataset": "lookup.dta", "kinds": ["lookup"],
        "key": ["mapped"], "key_status": "duplicate_key",
    }]}))
    with pytest.raises(ValueError, match="crosswalk inventory changed"):
        ec.validate_receipt(ctx.receipt, survey)


def test_key_aliases_are_explicit_and_dropped_overlaps_cannot_be_guessed(tmp_path):
    survey, data, paths, plan = fx.write_survey(tmp_path)
    headers = {p.name: ec._header(p) for p in data.glob("*.dta")}
    headers["women.dta"].column_names = ["line", "raw", "sample"]
    plan["steps"] = [{"n": 1, "operation": "merge", "input": "women.dta", "left_key": ["pid"],
                      "right_key": ["line"], "using_columns_dropped": ["raw"]}]
    mapped = ec._column_mapping(plan, headers, {"pid", "raw", "sample"})
    assert mapped["women.dta"]["line"] == "pid"
    assert "raw" not in mapped["women.dta"]


def test_stata_tagged_missing_is_numeric_in_execution_and_missing_in_profile(tmp_path):
    import engine
    survey, data, paths, plan = fx.write_survey(tmp_path)
    frame = pd.DataFrame({"pid": [1, 2, 1, 2], "sample": [1, 1, 2, 2], "raw": [1, "a", 3, 4]})
    pyreadstat.write_dta(frame, str(paths["assembled"]), missing_user_values={"raw": ["a"]},
                         variable_value_labels={"raw": {1: "Yes", "a": "Not stated"}})
    ctx = ec.load(survey)
    observed = ctx.reader.frame("assembled.dta")
    coded = engine.execute(observed, "gen tagged = raw == .a")["frame"]
    assert coded["tagged"].tolist() == [0, 1, 0, 0]
    profiled, _ = ctx.reader.profile_inputs()
    assert profiled["raw"].isna().sum() == 1
    assert not observed["raw"].isna().any()
    frame["pid"] = [1, "a", 1, 2]
    pyreadstat.write_dta(frame, str(paths["assembled"]), missing_user_values={"raw": ["a"], "pid": ["a"]})
    with pytest.raises(ValueError, match="identity is missing"):
        ec.load(survey)


def test_lookup_column_resolves_only_from_its_named_allowlisted_header(tmp_path):
    survey, data, paths, plan = fx.write_survey(tmp_path)
    pyreadstat.write_dta(pd.DataFrame({"code": [1, 2], "mapped": [3, 4]}), str(data / "lookup.dta"))
    paths["crosswalks"].parent.mkdir(parents=True, exist_ok=True)
    paths["crosswalks"].write_text(json.dumps({"crosswalks": [{"dataset": "lookup.dta"}]}))
    ctx = ec.load(survey)
    assert ctx.resolve("D3", "mapped", {"D3": "lookup.dta"}) == "mapped"
    assert ctx.profile_source("D3", {"D3": "lookup.dta"}) == ("lookup.dta", data / "lookup.dta")
    assert "mapped" not in ctx.reader.frame("assembled.dta")
    with pytest.raises(ValueError, match="does not exist"):
        ctx.resolve("lookup.dta", "raw")



def test_an_object_int_column_reaches_the_engine_numeric(tmp_path):
    """An int column with missing rows must reach the engine numeric.

    pyreadstat answers such a column as objects, ints beside nan, and
    the engine would read the object dtype as a string column.
    """
    path = tmp_path / "one.dta"
    frame = pd.DataFrame({"Employed": [1.0, 0.0, None],
                          "name": ["a", "b", "c"]})
    pyreadstat.write_dta(frame, str(path))
    loaded, _meta = ec._execution_frame(path)
    assert pd.api.types.is_numeric_dtype(loaded["Employed"])
    assert str(loaded["name"].dtype) == "object"


def test_pending_cards_feed_the_frame_and_only_approved_feed_the_template(tmp_path):
    """The option-b ruling: the session frame carries a pending card's
    output, and the template do-file still withholds it."""
    import template_builder
    survey, data, paths, plan = fx.write_survey(tmp_path)
    first = ec.load(survey)
    lstatus = fx.approval("lstatus", "gen lstatus = cond(raw <= 2, 1, 2)", first)
    lstatus["review"] = {"state": "pending_review"}
    lstatus["section"] = "labor"
    revisions.succeed(paths["cards_dir"], revisions.begin(paths["cards_dir"], "lstatus"), lstatus)
    ctx = ec.load(survey, target="empstat")
    assert [c["variable"] for c in ctx.upstream_cards] == ["lstatus"]
    assert ctx.reader.frame("assembled.dta")["lstatus"].tolist() == [1, 1, 2, 2]
    assert ctx.replay_notes == ()
    recorded = {row["variable"]: row["card_sha256"] for row in ctx.receipt["upstream"]}
    assert recorded == {"lstatus": revisions.fingerprint(lstatus)}
    text = template_builder.build_do(survey, cards_dir=paths["cards_dir"])
    assert "lstatus is not approved yet" in text
    assert "gen lstatus" not in text
    approved = fx.approval("age", "gen age = raw + 10", ec.load(survey, target="empstat"))
    revisions.succeed(paths["cards_dir"], revisions.begin(paths["cards_dir"], "age"), approved)
    text = template_builder.build_do(survey, cards_dir=paths["cards_dir"])
    assert "gen age = raw + 10" in text
    keep_lines = [line for line in text.splitlines()
                  if line.startswith("keep ")]
    assert keep_lines == ["keep age"]


def test_a_refused_replay_block_skips_the_card_and_names_it(tmp_path):
    survey, data, paths, plan = fx.write_survey(tmp_path)
    first = ec.load(survey)
    broken = fx.approval("empstat", "gen empstat = 1 if lstatus == 1", first)
    broken["review"] = {"state": "pending_review"}
    revisions.succeed(paths["cards_dir"], revisions.begin(paths["cards_dir"], "empstat"), broken)
    ctx = ec.load(survey, target="wage")
    assert ctx.upstream_cards == []
    assert len(ctx.replay_notes) == 1
    assert "empstat" in ctx.replay_notes[0]
    assert "lstatus" in ctx.replay_notes[0]
    assert "empstat" not in ctx.reader.frame("assembled.dta").columns
    assert ctx.receipt["upstream"] == []
    ctx.assert_unchanged()


def test_replay_accepts_a_numeric_dtype_change_on_the_key_columns(tmp_path):
    # engine.execute can return an integer key column as float64.
    # The values still name the same rows, so load accepts the replay.
    survey, data, paths, plan = fx.write_survey(tmp_path)
    first = ec.load(survey)
    age = fx.approval("age", "gen age = raw + 10", first)
    revisions.succeed(paths["cards_dir"], revisions.begin(paths["cards_dir"], "age"), age)
    import engine as engine_mod
    real = engine_mod.execute

    def widened(frame, block, **kwargs):
        ran = real(frame, block, **kwargs)
        for column in ("sample", "pid"):
            kind = ran["frame"][column].dtype.kind
            target = "float64" if kind in "iu" else "int64"
            ran["frame"][column] = ran["frame"][column].astype(target)
        return ran

    with patch.object(engine_mod, "execute", widened):
        ctx = ec.load(survey)
    assert ctx.reader.frame("assembled.dta")["age"].tolist() == [11, 12, 13, 14]
    assert [c["variable"] for c in ctx.upstream_cards] == ["age"]


def test_replay_refuses_changed_key_values_in_any_dtype(tmp_path):
    survey, data, paths, plan = fx.write_survey(tmp_path)
    first = ec.load(survey)
    age = fx.approval("age", "gen age = raw + 10", first)
    revisions.succeed(paths["cards_dir"], revisions.begin(paths["cards_dir"], "age"), age)
    import engine as engine_mod
    real = engine_mod.execute

    def shifted(frame, block, **kwargs):
        ran = real(frame, block, **kwargs)
        ran["frame"]["pid"] = ran["frame"]["pid"].astype("float64") + 1.0
        return ran

    with patch.object(engine_mod, "execute", shifted):
        with pytest.raises(ValueError, match="row identity"):
            ec.load(survey)
