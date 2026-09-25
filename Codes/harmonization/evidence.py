"""Measure card duties from the final code and input, never model statistics.

Requests name the columns, bracket bounds, and choice of coding. Measurements
are rebuilt at submission so a trial run cannot validate a different block.
"""
from __future__ import annotations

import copy
import hashlib
import math
from pathlib import Path

import numpy as np

import engine
import enumeration
from imputation_bounds import verify_brackets


def _key_text(key: tuple) -> str:
    """One unmatched crosswalk key as the card lists it: each part as
    a code text, composite keys joined with a comma."""
    parts = []
    for part in key:
        if isinstance(part, tuple) and len(part) == 2 and part[0] == 'miss':
            parts.append(str(part[1]))
        elif isinstance(part, float):
            parts.append(engine._code_text(part))
        else:
            parts.append(str(part))
    return ','.join(parts)


def _values(frame, name):
    if name not in frame:
        raise ValueError(f"the evidence column {name} does not exist")
    return engine._to_value(frame[name])


def _missing(value):
    return engine._is_missing(value.arr) if value.kind == "num" else value.arr == ""


def _band_sensitivity(frame, source, value, brackets, rules, weight):
    """Measure bracket scenarios for either numeric or exact string codes.

    ``engine.sensitivity`` deliberately accepts numeric coded categories only.
    For a string-coded survey question, translate the already verified exact
    category identities to private numeric codes and retain the original
    weight column.  Bounds and row membership have already been checked before
    this helper runs, so the translation changes representation, not meaning.
    """
    if value.kind == "num":
        return engine.sensitivity(frame, source, brackets, rules, weight=weight)

    private_source = "__gld_verified_band_code__"
    private_weight = "__gld_verified_band_weight__"
    translated = np.full(len(frame), engine.DOT)
    numeric_brackets = {}
    for number, (code, pair) in enumerate(brackets.items(), start=1):
        translated[value.arr == code] = float(number)
        numeric_brackets[str(number)] = pair
    held = frame.iloc[:, 0:0].copy()
    held[private_source] = translated
    measured_weight = None
    if weight is not None:
        if weight not in frame:
            raise engine.Refusal(f"the weight column {weight} does not exist")
        held[private_weight] = frame[weight]
        measured_weight = private_weight
    return engine.sensitivity(
        held, private_source, numeric_brackets, rules, weight=measured_weight)


def agreement(frame, left, right):
    """Counts only, including for high-cardinality or text columns."""
    a, b = _values(frame, left), _values(frame, right)
    if a.kind != b.kind:
        raise ValueError(f"{left} and {right} have different types")
    both = ~_missing(a) & ~_missing(b)
    equal = both & (a.arr == b.arr)
    n = int(both.sum())
    return {"left": left, "right": right, "rows": len(frame),
            "both_nonmissing": n, "equal_rows": int(equal.sum()),
            "different_rows": int((both & ~equal).sum()),
            "left_missing": int(_missing(a).sum()),
            "right_missing": int(_missing(b).sum()),
            "agreement_share": float(equal.sum()) / n if n else None}


def _names(fact):
    return list(dict.fromkeys(([fact['variable']] if fact.get('variable') else [])
                              + list(fact.get('variables') or [])))


def _dependencies(block):
    """Track data dependencies of assignments, including their if conditions."""
    dependencies = {}
    def names(node):
        if node[0] == 'var':
            return {node[1]} | set(dependencies.get(node[1], ()))
        if node[0] in ('text', 'const'):
            return set()
        children = node[2] if node[0] == 'call' else node[2:]
        return set().union(*(names(child) for child in children)) if children else set()
    for no, line in engine.code_lines(block):
        match = engine._ASSIGN.match(line)
        if match and line.split()[0] in engine._GEN_WORDS | {'replace'}:
            expression, condition = engine._split_if(match['rest'], no)
            used = names(engine._parse_expression(expression, no))
            if condition:
                used |= names(engine._parse_expression(condition, no))
                used |= dependencies.get(match['name'], {match['name']})
            dependencies[match['name']] = used
    return dependencies


def _compare_duty(answer, case, frame, facts, receipts):
    evidence = answer['case_evidence']
    if case == 'B1':
        detail = evidence.get('comparison')
        if not detail:
            raise ValueError('the case B1 card owes the provided-versus-rebuilt comparison')
        provided = detail['provided']
        if provided not in _names(facts['provided_in_data']):
            raise ValueError('the provided comparison column differs from the classified source')
        rebuilt = detail.get('rebuilt') or (answer['variable'] if detail['choice'] == 'rebuilt' else '')
        if not rebuilt or rebuilt == provided:
            raise ValueError('the B1 comparison needs a separate rebuilt column in the final block')
        components = set(_names(facts['components_in_data']))
        used = _dependencies(answer['logic']['stata_block']).get(rebuilt, set())
        if not components or not components <= used or provided in used:
            raise ValueError('the rebuilt column must use every classified component, independently of the provided result')
        measured = agreement(frame, provided, rebuilt)
        if measured['agreement_share'] is None:
            raise ValueError('the provided and rebuilt columns have no jointly observed rows to compare')
        # The final selected output must agree with the declared choice.
        chosen = provided if detail['choice'] == 'provided' else rebuilt
        target, source = _values(frame, answer['variable']), _values(frame, chosen)
        if target.kind != source.kind or not np.array_equal(target.arr, source.arr):
            raise ValueError('the final output does not match the declared provided/rebuilt choice')
        detail['rebuilt_from'] = sorted(components)
        detail['rebuilt'] = rebuilt
        detail['agreement_share'] = measured['agreement_share']
        detail['who_differs'] = (f"{measured['different_rows']} of {measured['both_nonmissing']} "
                                 'jointly observed rows differ')
        receipts['comparison'] = measured
    if case == 'I':
        detail = evidence.get('twins')
        if not detail:
            raise ValueError('the case I card owes the twins with measured disagreement')
        names = [row['variable'] for row in detail['candidates']]
        if len(names) < 2 or len(set(names)) != len(names) or set(names) != set(_names(facts['twins'])):
            raise ValueError('the twins candidates must name every distinct classified twin')
        winner = detail['winner']
        if winner not in names:
            raise ValueError('the twins winner must be one of the candidates')
        used = _dependencies(answer['logic']['stata_block']).get(answer['variable'], set())
        if winner not in used or (set(names) - {winner}) & used:
            raise ValueError('the final output must use the declared twins winner, not another twin')
        comparisons = [agreement(frame, winner, name) for name in names if name != winner]
        # One joint denominator across all twins, rather than adding pair counts.
        values = [_values(frame, name) for name in names]
        if len({v.kind for v in values}) != 1:
            raise ValueError('the twin columns have different types')
        both = np.logical_and.reduce([~_missing(v) for v in values])
        if not both.any():
            raise ValueError('the twins have no jointly observed rows')
        differing = both & np.logical_or.reduce([v.arr != values[0].arr for v in values[1:]])
        detail['disagreement_share'] = float(differing.sum()) / int(both.sum())
        for row in detail['candidates']:
            miss = _missing(_values(frame, row['variable']))
            row['n'], row['missing'] = int((~miss).sum()), int(miss.sum())
        receipts['twins'] = {'comparisons': comparisons, 'jointly_observed': int(both.sum()),
                              'different_rows': int(differing.sum())}


def _imputation(transform, answer, frame, labels, question_options):
    detail = transform['detail']
    source = detail.get('source')
    bounds = detail.get('brackets')
    point = detail.get('point')
    if not source or not bounds or point not in ('lower', 'midpoint', 'upper'):
        raise ValueError('imputation requires source, brackets {code: [lower, upper or null]}, and point')
    mapped_sources = {
        row.get('execution_variable') or row.get('variable')
        for row in (answer.get('mapping') or {}).get('sources') or []
        if row.get('execution_variable') or row.get('variable')}
    if source not in mapped_sources:
        raise ValueError('the imputation source must be one of the grounded mapping sources')
    factor = detail.get('top_factor')
    if (isinstance(factor, bool) or not isinstance(factor, (int, float))
            or not math.isfinite(factor) or factor <= 0):
        raise ValueError('imputation requires an explicit positive top_factor')
    rounding = str(detail.get('rounding') or 'none')
    if rounding not in ('none', 'floor_if_fractional'):
        raise ValueError('imputation rounding must be none or floor_if_fractional')
    if rounding != 'none' and point != 'midpoint':
        raise ValueError('floor_if_fractional is valid only with midpoint imputation')
    for code, pair in bounds.items():
        if (not isinstance(pair, list) or len(pair) != 2
                or not isinstance(pair[0], (float, int)) or not math.isfinite(pair[0])
                or (pair[1] is not None and (not isinstance(pair[1], (float, int))
                    or not math.isfinite(pair[1]) or pair[1] < pair[0]))):
            raise ValueError(f'the bracket {code} must have finite ordered bounds')
    output = detail.get('output') or answer['variable']
    if output != answer['variable'] and output not in _dependencies(
            answer['logic']['stata_block']).get(answer['variable'], set()):
        raise ValueError('the imputation output must feed the final harmonized variable')
    v, out = _values(frame, source), _values(frame, output)
    if out.kind != 'num':
        raise ValueError('bracket imputation requires a numeric output column')
    observed_codes = v.arr[~_missing(v)]
    verify_brackets(bounds, labels=labels.get(source, {}),
                    question_options=question_options.get(source, []),
                    observed_codes=observed_codes, source_kind=v.kind)
    selected = ~_missing(out)
    expected = np.full(len(frame), engine.DOT)
    canonical = ({engine._code_text(float(k)): pair for k, pair in bounds.items()}
                 if v.kind == 'num' else dict(bounds))
    for code, (low, high) in canonical.items():
        value = factor * low if high is None else {'lower': low, 'upper': high, 'midpoint': (low + high) / 2}[point]
        if high is not None and rounding == 'floor_if_fractional':
            value = math.floor(value)
        if not math.isfinite(value) or value < low:
            raise ValueError('the open-bracket imputation must be finite and at least its printed lower bound')
        expected[v.arr == (float(code) if v.kind == 'num' else code)] = value
    declared = np.zeros(len(frame), dtype=bool)
    for code in canonical:
        declared |= v.arr == (float(code) if v.kind == 'num' else code)
    if np.any(declared & _missing(out)):
        raise ValueError('the final code leaves an observed declared bracket unimputed')
    if np.any(selected & (_missing(v) | engine._is_missing(expected))):
        raise ValueError('the imputed output contains rows with no declared source bracket')
    if not np.allclose(out.arr[selected], expected[selected], rtol=1e-6, atol=1e-8):
        raise ValueError('the final code does not implement the declared bracket point and top_factor')
    # All three alternatives use exactly the rows the final code assigned.
    measured = _band_sensitivity(
        frame.loc[selected], source, _values(frame.loc[selected], source),
        canonical, {'top_factor': factor, 'rounding': rounding},
        weight=detail.get('weight'))
    if not measured['rows']:
        raise ValueError('the imputation has no coded observations to measure')
    detail['sensitivity'] = {k: measured[k] for k in ('statistic','lower','midpoint','upper')}
    if output != answer['variable']:
        detail['sensitivity']['statistic'] += f' of {output}, before later transforms'
    share = measured['top_bracket']['share']
    detail['top_bracket'] = {'rule': measured['top_bracket']['rule'], 'share': f'{100 * share:.6g}%'}
    return {'source': source, 'output': output, 'point': point,
            'rounding': rounding, **measured}


def _lookup_receipts(answer, frame, source_frame, using, inventory):
    transforms = [t for t in answer.get('transforms', []) if t['type'] == 'lookup']
    lines = engine.code_lines(answer['logic']['stata_block'])
    joins = [(i, engine._MERGE.match(line)) for i, (_, line) in enumerate(lines) if line.startswith('merge ')]
    if len(joins) != len(transforms):
        raise ValueError('every executed crosswalk merge needs exactly one lookup transform')
    receipts = []
    for transform, (at, match) in zip(transforms, joins):
        detail = transform['detail']
        named = str(detail.get('crosswalk') or '')
        if match is None or Path(match['path'].strip('"').replace('\\','/')).name != Path(named.replace('\\','/')).name:
            raise ValueError('the declared crosswalk does not match the executed merge')
        if inventory is None:
            raise ValueError('lookup requires the approved crosswalk inventory')
        interpreter = engine.Interpreter(using=using, inventory=inventory)
        right = interpreter._resolve_using(match['path'].strip('"'), lines[at][0])
        prefix = '\n'.join(line for _, line in lines[:at])
        left = engine.execute(source_frame, prefix, using=using, inventory=inventory)['frame'] if prefix else source_frame
        keys = match['keys'].split()
        def keyset(frame):
            return list(zip(*[map(engine._key_part, _values(frame,k).arr) for k in keys]))
        valid = set(keyset(right))
        unmatched = np.array([key not in valid for key in keyset(left)], dtype=bool)
        missing_keys = [key for key, missing in zip(keyset(left), unmatched) if missing]
        # The restricted engine preserves master row order and count. Report
        # where those rows actually ended up after the whole block ran.
        output = _values(frame, answer['variable'])
        n_missing = int((unmatched & _missing(output)).sum())
        n_nonmissing = int(unmatched.sum()) - n_missing
        if not missing_keys:
            disposition = 'not applicable'
        elif not n_nonmissing:
            disposition = 'missing'
        elif not n_missing:
            disposition = 'nonmissing'
        else:
            disposition = f'{n_missing} missing, {n_nonmissing} nonmissing'
        # The unmatched keys are counted and listed. They are crosswalk
        # codes, so the card lists them, capped at the enumeration cap
        # with a count of the rest.
        listed = sorted({_key_text(key) for key in missing_keys})
        cap = enumeration.MAX_ENUMERATED_VALUES
        counts = {'codes': len(set(missing_keys)), 'rows': len(missing_keys), 'to': disposition,
                  'listed': listed[:cap], 'unlisted': max(0, len(listed) - cap)}
        detail['unmatched'] = counts
        receipts.append({'crosswalk': named, 'keys': keys, **counts})
    return receipts


def measure(answer, case, frame, source_frame, facts, *, using=None, inventory=None,
            labels=None, question_options=None):
    """Return (answer with computed evidence, counts-only receipts)."""
    answer = copy.deepcopy(answer)
    receipts = {'block_sha256': hashlib.sha256(answer['logic']['stata_block'].encode()).hexdigest()}
    _compare_duty(answer, case, frame, facts, receipts)
    receipts['lookups'] = _lookup_receipts(answer, frame, source_frame, using, inventory)
    receipts['imputations'] = [_imputation(t, answer, frame, labels or {}, question_options or {})
                              for t in answer.get('transforms', []) if t['type'] == 'imputation']
    return answer, receipts
