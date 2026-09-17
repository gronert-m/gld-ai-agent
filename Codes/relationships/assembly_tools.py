"""Local evidence tools for person-level assembly; replies contain no data rows."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import assembly_plan as engine
from assembly_contract import validate


def _sources(stata_dir: Path, names: list[str]):
    paths = engine._inventory(Path(stata_dir))
    if any(name not in paths for name in names):
        raise engine.PlanError('the tool must name existing raw dataset filenames')
    fingerprints = {name: engine._fingerprint(paths[name]) for name in names}
    tables = {name: engine._read(paths[name]) for name in names}
    return engine, paths, fingerprints, tables


def _unchanged(engine, paths, fingerprints):
    if any(engine._fingerprint(paths[name]) != value for name, value in fingerprints.items()):
        raise engine.PlanError('source data changed during the local check; repeat the check')


def _failure(exc: Exception) -> dict:
    # Reader/library exceptions can contain data values; our controlled plan
    # errors contain only field identities and aggregate explanations.
    message = str(exc) if isinstance(exc, engine.PlanError) else f'{type(exc).__name__}: local check could not complete'
    return {'status': 'blocked', 'issues': [{'severity': 'blocking', 'message': message}]}


def check_identity(stata_dir: Path, dataset: str, columns: list[str]) -> dict:
    try:
        validate('identity-input', {'dataset': dataset, 'columns': columns})
        engine, paths, fingerprints, tables = _sources(stata_dir, [dataset])
        table = tables[dataset]
        if any(column not in table.frame for column in columns):
            raise engine.PlanError('an identity column is absent from the dataset')
        missing = table.frame[columns].isna().any(axis=1)
        for column in columns:
            if table.metadata[column]['kind'] == 'string':
                missing |= table.frame[column].eq('')
        duplicate_rows = int(table.frame.duplicated(columns, keep=False).sum())
        result = {'status': 'checked', 'dataset': dataset, 'columns': columns,
                  'rows': len(table.frame), 'distinct_keys': len(table.frame[columns].drop_duplicates()),
                  'missing_key_rows': int(missing.sum()), 'duplicate_key_rows': duplicate_rows,
                  'unique': not bool(missing.any()) and duplicate_rows == 0,
                  'source_fingerprints': fingerprints, 'issues': []}
        _unchanged(engine, paths, fingerprints)
        return result
    except Exception as exc:
        return _failure(exc)


def test_reshape(stata_dir: Path, dataset: str, id_keys: list[str],
                 activity_key: list[str], values: list[str]) -> dict:
    try:
        validate('reshape-input', {'dataset': dataset, 'id_keys': id_keys,
                                  'activity_key': activity_key, 'values': values})
        engine, paths, fingerprints, tables = _sources(stata_dir, [dataset])
        group = {'id': 'activity_preview', 'label': 'Activity reshape preview', 'operation': 'reshape',
                 'inputs': [dataset], 'observation_unit': 'person', 'evidence': 'local preview',
                 'id_keys': id_keys, 'activity_key': activity_key, 'values': values}
        issues = []
        table, check = engine._reshape(group, tables[dataset])
        _unchanged(engine, paths, fingerprints)
        return {'status': 'ready', 'dataset': dataset, 'input_rows': len(tables[dataset].frame),
                'rows': len(table.frame), 'columns': list(table.frame), 'row_key': id_keys,
                'check': check, 'source_fingerprints': fingerprints, 'issues': issues}
    except Exception as exc:
        return _failure(exc)


# Prevent pytest from collecting this public tool when imported by a test.
test_reshape.__test__ = False


def check_combined_coverage(stata_dir: Path, check: dict) -> dict:
    """Prove component row/value coverage before replacing it with an export.

    All non-key columns require a mapping or an explicit omission reason.
    Missing source values may be filled in the combined file, but nonmissing
    source information must not be lost or changed. Only counts leave here.
    """
    try:
        validate('coverage-check', check)
        source, combined = check['component'], check['combined']
        if source == combined:
            raise engine.PlanError('a combined-file check must compare two different files')
        engine, paths, fingerprints, tables = _sources(stata_dir, [source, combined])
        component, target = tables[source], tables[combined]
        left_keys, right_keys = check['component_key'], check['combined_key']
        if len(left_keys) != len(right_keys):
            raise engine.PlanError('component and combined keys must have equal lengths')
        engine._unique(component, left_keys, 'component coverage key')
        engine._unique(target, right_keys, 'combined coverage key')
        mapping = dict(zip(left_keys, right_keys))
        for column, mapped in check['columns'].items():
            if column in mapping and mapping[column] != mapped:
                raise engine.PlanError('a mapped key contradicts the declared key alignment')
            mapping[column] = mapped
        omitted = {entry['variable']: entry['reason'] for entry in check['not_required']}
        if len(omitted) != len(check['not_required']) or set(omitted) & set(mapping):
            raise engine.PlanError('omitted columns must be distinct and cannot also be mapped')
        if set(component.frame) != set(mapping) | set(omitted):
            raise engine.PlanError('every component column must be mapped or explicitly listed as not required')
        if any(column not in target.frame for column in mapping.values()):
            raise engine.PlanError('a mapped combined column does not exist')
        if len(set(mapping.values())) != len(mapping):
            raise engine.PlanError('different component columns cannot be collapsed into one combined column')
        for a, b in zip(left_keys, right_keys):
            if component.metadata[a]['kind'] != target.metadata[b]['kind']:
                raise engine.PlanError('component/combined key types differ; no implicit key conversion')
        # A MultiIndex lookup preserves types and leading zeros. Local index
        # positions never enter the returned payload.
        import pandas as pd
        source_index = pd.MultiIndex.from_frame(component.frame[left_keys])
        target_index = pd.MultiIndex.from_frame(target.frame[right_keys])
        positions = target_index.get_indexer(source_index)
        covered = positions >= 0
        missing_rows = int((~covered).sum())
        result: dict[str, Any] = {'id': check['id'], 'component': source, 'combined': combined,
            'status': 'covered', 'component_rows': len(component.frame), 'combined_rows': len(target.frame),
            'matched_rows': int(covered.sum()), 'missing_rows': missing_rows,
            'columns': [], 'not_required': check['not_required'], 'issues': [],
            'source_fingerprints': fingerprints}
        if missing_rows:
            result['issues'].append({'severity': 'blocking', 'message': f'{source}: {missing_rows} component records are absent from the combined file'})
        aligned = target.frame.iloc[positions[covered]].reset_index(drop=True)
        original = component.frame.loc[covered].reset_index(drop=True)
        for column, mapped in mapping.items():
            source_meta, target_meta = component.metadata[column], target.metadata[mapped]
            mismatched = 0
            reasons = []
            if source_meta['kind'] != target_meta['kind']:
                reasons.append('storage types differ')
            if source_meta['values'] != target_meta['values']:
                reasons.append('category definitions differ')
            if (source_meta['label']
                    and source_meta['label'].strip() != target_meta['label'].strip()):
                reasons.append('variable labels differ; question equivalence needs review')
            if source_meta['format'] != target_meta['format'] and any(
                    str(value).startswith(('%t', '%d')) for value in (source_meta['format'], target_meta['format'])):
                reasons.append('date/time meanings differ')
            if not reasons:
                nonmissing = ~engine._missing(original[column], source_meta['kind'])
                equal = original[column].eq(aligned[mapped]).fillna(False)
                mismatched = int((nonmissing & ~equal).sum())
                if mismatched:
                    reasons.append(f'{mismatched} nonmissing component values are lost or changed')
            result['columns'].append({'component_variable': column, 'combined_variable': mapped,
                                      'status': 'covered' if not reasons else 'blocked',
                                      'mismatched_values': mismatched, 'reasons': reasons})
            if reasons:
                result['issues'].append({'severity': 'blocking', 'message': f'{source}/{column}: ' + '; '.join(reasons)})
        _unchanged(engine, paths, fingerprints)
        if result['issues']:
            result['status'] = 'blocked'
        return result
    except Exception as exc:
        return _failure(exc)
