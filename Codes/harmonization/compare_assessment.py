"""Evidence and checked decisions for one previous-year reuse assessment.

The measurements are facts, not decisions about question equivalence. The
assessment agent chooses a route; the normal variable workflow still executes,
checks and asks the person to approve each resulting construction.
"""
from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

import compare_inventory  # noqa: F401  It puts Codes/varprofile on the path.
import compare_logic

HERE = Path(__file__).resolve().parent
SCHEMA = 'gld-reuse-assessment/1'
SCHEMA_PATH = HERE / 'schemas' / 'reuse-assessment.schema.json'
ROUTES = ('reuse', 'reuse_renamed', 'reuse_recoded', 'fill', 'find_fill',
          'unresolved', 'unavailable')
REUSE_ROUTES = frozenset(ROUTES[:3])


class AssessmentError(ValueError):
    """An incomplete or ungrounded assessment, with a repairable explanation."""


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    allow_nan=False).encode('utf-8')).hexdigest()


def schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding='utf-8'))


def _documents(survey: Path, side: str, columns: list[dict]) -> tuple[list, dict, list]:
    """Use the same document selection and export exclusions as Find/Fill."""
    import label_fill_sources
    import document_access

    sources = label_fill_sources.fill_sources(
        survey, [row['name'] for row in columns], with_readability=False,
        include=(), save_hashes=False)
    manifest = copy.deepcopy(sources.manifest)
    books = document_access._codebooks(survey, save=False)
    known = {row['sha256'] for kind in ('documents', 'files') for row in manifest.get(kind, [])}
    for book in books.found:
        if book['sha256'] not in known:
            manifest.setdefault('files', []).append({key: book[key]
                for key in ('id', 'ref', 'sha256', 'size')})
    held, paths = [], {}
    for kind in ('documents', 'files'):
        for item in manifest.get(kind, []):
            entry = dict(item)
            entry['original_id'] = entry['id']
            entry['id'] = f'{side}-{entry["id"]}'
            entry['side'] = side
            entry['kind'] = 'pdf' if kind == 'documents' else 'file'
            path = (survey / entry['ref']).resolve()
            if not path.is_relative_to(survey.resolve()):
                raise AssessmentError('A comparison document leaves its selected master folder.')
            paths[entry['id']] = str(path)
            held.append(entry)
    notes = [f'{item.ref}: {item.detail}' for item in (*sources.flagged, *sources.not_listed)]
    return held, paths, [*notes, *books.notes]


def _value_labels(kind: str, side: Mapping[str, Any]) -> dict[str, Any]:
    """The value labels of one profile under the privacy gate of Fill.

    Added (2026-10-22, reuse review fix). The labels go to the model only
    when the column has at most MAX_SHOWN_CODES (40) distinct values and
    labels, as in payload_builder._profiles. Else the profile says why in
    codes_withheld. Before, a label set of up to 100 entries went to the
    model, for example the names of interviewers."""
    labels = side.get('value_labels') or {}
    if kind == 'identifier':
        return {'value_labels': {}, **({'codes_withheld': 'it identifies rows'} if labels else {})}
    if kind == 'text':
        return {'value_labels': {}, **({'codes_withheld': 'it holds free text'} if labels else {})}
    distinct = (side.get('stats') or {}).get('distinct')
    limit = compare_inventory.MAX_SHOWN_CODES
    if isinstance(distinct, int) and distinct > limit:
        return {'value_labels': {}, 'codes_withheld': f'it has more than {limit} distinct values'}
    if len(labels) > limit:
        return {'value_labels': {}, 'codes_withheld': f'it has more than {limit} value labels'}
    return {'value_labels': labels}


def build_packet(result: Any) -> dict[str, Any]:
    """Build without paid calls or writes; all data values are aggregates.

    The private document paths stay local. A separate opening sends a compact
    index, while the agent can retrieve every full profile and code passage.
    """
    profiles: dict[str, dict] = {}
    by_source: dict[tuple[str, str, str], str] = {}
    observations = []
    for record in result.comparison.records:
        public = record.as_dict()
        differences = {'C1': 'Response categories or category labels differ.',
                       'C2': 'The missing share differs.', 'C3': 'Storage type or units differ.',
                       'C4': 'The distributions differ.', 'C5': 'The variable label differs.',
                       'E': 'Time, identifier or weight metadata differ.'}
        # Legacy findings can interpolate raw string answers or identifier
        # values into their prose. Send only the finding kind; safe profiles
        # supply the category metadata and aggregate numbers for reasoning.
        pair = {'id': record.id, 'reference': None, 'target': None,
                'observed_differences': [{'code': row['code'],
                    'text': differences.get(row['code'], 'An input difference was measured.')}
                    for row in public['changes'] + public['notes']]}
        for key, public_key in (('reference', 'reference'), ('target', 'new')):
            side = public[public_key]
            if side is None:
                continue
            source_key = (key, side['file'], side['name'])
            identity = by_source.get(source_key)
            if identity is None:
                identity = f'{key}-profile-{len(profiles) + 1:05d}'
                by_source[source_key] = identity
                # as_dict already withholds identifier values and text answers.
                profiles[identity] = {
                    'id': identity, 'side': key, 'dataset': side['file'],
                    'variable': side['name'], 'label': side['label'],
                    'storage': side['storage'], 'statistics': side['stats'],
                    **_value_labels(record.kind, side)}
            pair[key] = identity
        # Do not send the heuristic SS/SR/NS class as a semantic conclusion.
        observations.append(pair)

    variables = []
    for item in result.variables:
        if item.get('class') == 'built_by_code':
            continue
        # CHANGED (2026-10-26, compare readable page): each input says
        # whether it is a main source ("main") or only a helper.
        entry = {'variable': item['variable'], 'section': item.get('agent'),
                 'depends_on': item.get('depends_on', []),
                 'inputs': [{key: value for key, value in source.items()
                            if key in ('name', 'reference_name', 'role', 'main', 'record', 'literal_codes', 'literal_ranges', 'via')}
                           for source in item.get('inputs', [])], 'helpers': item.get('helpers', {}),
                 'lookups': item.get('lookups', []),
                 'previous_code': item.get('reference_logic', {})}
        # This field is evidence about local execution, never semantic reuse.
        entry['local_translation'] = {
            'available': item.get('card', {}).get('source') == 'code',
            'reason': 'Executable translation available.' if item.get('card', {}).get('source') == 'code'
                      else 'No verified executable translation is available; Fill may reuse the approach.'}
        variables.append(entry)

    # Use the exact program selected by the comparison, not a target-year key.
    source_text = compare_logic.read_do_text(result.do_file)
    if hashlib.sha256(result.do_file.read_bytes()).hexdigest() != result.do_sha256:
        raise AssessmentError('The reference do-file changed during the comparison.')
    new_sources = []
    for record in result.comparison.records:
        if record.new is not None and (record.reference is None or
                                       record.reference.name != record.new.name):
            source = {'dataset': record.new.file(), 'variable': record.new.name}
            if source not in new_sources:
                new_sources.append(source)
    # CHANGED (2026-10-26, compare readable page): the free label of a new
    # column (the data, the label review of prep or a codebook) goes in
    # new_source_labels, so the agent does not search for it. The opening
    # also names each
    # changed helper input once (shared_input_changes), so the agent does
    # not read one change under each variable that uses it as a helper.
    # Owner, 2026-10-26: "age is just not the important variable here ...
    # We should just show that for age, not for every GLD variable".
    import compare_plan

    # The labels have their own list: a new_sources entry is a source of the
    # schema, which the agent copies into its answer.
    labels = compare_plan.new_labels(result) if new_sources else {}
    free = []
    for source in new_sources:
        label = labels.get((source['dataset'], source['variable']))
        if label is not None:
            free.append({**source, 'label': label.text,
                         'label_source': label.note() or 'data'})
    shared = [{'record': item['record'], 'variable': item['name'], 'codes': item['codes'],
               'main_for': item['main'], 'helper_for': item['helper']}
              for item in compare_plan.shared_changes(result)] \
        if getattr(result, 'variables', None) else []
    documents, document_paths, document_notes = [], {}, []
    for side, master in (('reference', result.ref_master), ('target', result.new_master)):
        columns = [{'name': row['variable']} for row in profiles.values()
                   if row['side'] == side]
        found, paths, notes = _documents(master, side, columns)
        documents.extend(found)
        document_paths.update(paths)
        document_notes.extend(notes)

    ref_sets = [one for one, _ in result.comparison.pairs] + list(result.comparison.reference_only)
    new_sets = [two for _, two in result.comparison.pairs] + list(result.comparison.new_only)
    packet = {
        'schema': 'gld-reuse-assessment-input/1',
        'reference_survey': result.reference.name,
        'target_survey': result.new.name,
        'reference_program': {'id': 'reference-do', 'file': result.do_file.name,
                              'sha256': result.do_sha256, 'text': source_text},
        'requested_variables': [row['variable'] for row in variables],
        'variables': variables, 'profiles': profiles, 'observations': observations,
        'new_sources': new_sources, 'new_source_labels': free,
        'shared_input_changes': shared,
        'documents': documents,
        'document_notes': document_notes,
        'shared_setup_observations': result.assembly,
        'unloaded_reference_files': result.unloaded,
        'raw_files': {side: [{'file': item.path.name, 'sha256': item.sha256}
                             for item in datasets]
                      for side, datasets in (('reference', ref_sets), ('target', new_sets))},
    }
    # CHANGED (2026-10-22, reuse review fix): the key holds only the inputs
    # that the model saw: the reference do-file and the raw files here, and
    # the documents that the assessment read or cites in its saved "inputs".
    # The prompt and schema sha256, the folder lists and local_translation
    # left the key. Before, any of them discarded the paid assessment.
    packet['input_revision'] = input_revision(packet)
    packet['_document_paths'] = document_paths
    packet['_input_files'] = [
        {**item, 'path': str(path)} for item, path in [
            (_item('program', 'reference', result.do_file.name, result.do_sha256), result.do_file),
            *((_item('data', 'reference', item.path.name, item.sha256), item.path) for item in ref_sets),
            *((_item('data', 'target', item.path.name, item.sha256), item.path) for item in new_sets),
            *((_item('document', item['side'], item['ref'], item['sha256'], item['id']),
               document_paths[item['id']]) for item in documents)]]
    for item in packet['_input_files']:
        stat = Path(item['path']).stat()
        item['size'], item['mtime_ns'] = stat.st_size, stat.st_mtime_ns
    return packet


def input_revision(packet: Mapping[str, Any]) -> str:
    """The digest of the reference do-file and the raw files of both years."""
    program = packet.get('reference_program') or {}
    return digest({'reference_program': {'file': program.get('file'), 'sha256': program.get('sha256')},
                   'raw_files': packet.get('raw_files') or {}})


# The key of the inputs of an assessment that does not record them.
UNRECORDED = ('unrecorded',)


def _item(kind: str, side: str, name: str, sha256: str, identity: str | None = None) -> dict:
    item = {'kind': kind, 'side': side, 'name': name, 'sha256': sha256}
    if identity is not None:
        item['id'] = identity
    return item


def input_key(item: Mapping[str, Any]) -> tuple:
    """('program',), ('data', side, file name) or ('document', id)."""
    if item['kind'] == 'document':
        return ('document', item['id'])
    if item['kind'] == 'data':
        return ('data', item['side'], item['name'])
    return ('program',)


def input_label(item: Mapping[str, Any]) -> str:
    kind = {'program': 'do-file', 'data': 'file', 'document': 'document'}.get(item.get('kind'), 'file')
    return f"the {item.get('side')} {kind} {item.get('name')}"


def current_inputs(packet: Mapping[str, Any]) -> dict[tuple, dict]:
    """The inputs that a model of this packet can see, by input_key."""
    held = {}
    program = packet.get('reference_program') or {}
    if program.get('sha256'):
        held[('program',)] = _item('program', 'reference', program.get('file') or 'reference-do',
                                   program['sha256'])
    for side, rows in (packet.get('raw_files') or {}).items():
        for row in rows:
            item = _item('data', side, row['file'], row['sha256'])
            held[input_key(item)] = item
    for row in packet.get('documents') or []:
        if row.get('sha256'):
            item = _item('document', row.get('side'), row.get('ref'), row['sha256'], row['id'])
            held[input_key(item)] = item
    return held


def cited_keys(value: Any, packet: Mapping[str, Any]) -> set[tuple]:
    """The inputs that one decision or finding rests on: the reference
    do-file (every decision saw its previous code), the raw files of its
    sources and cited profiles, and its cited documents."""
    keys = {('program',)}
    profiles = packet.get('profiles') or {}

    def data(side: str, source: Any) -> None:
        if isinstance(source, Mapping) and source.get('dataset'):
            keys.add(('data', side, Path(str(source['dataset'])).name))

    if not isinstance(value, Mapping):
        return keys
    for alignment in value.get('source_alignments') or []:
        if isinstance(alignment, Mapping):
            data('reference', alignment.get('reference'))
            for target in alignment.get('target') or []:
                data('target', target)
    for adjustment in value.get('adjustments') or []:
        if isinstance(adjustment, Mapping):
            data('reference', adjustment.get('reference'))
            data('target', adjustment.get('target'))
    data('target', value.get('source'))
    for evidence in _walk_evidence(value):
        if not isinstance(evidence, Mapping):
            continue
        if evidence.get('kind') == 'profile':
            profile = profiles.get(evidence.get('ref'))
            if profile is not None:
                data(profile['side'], profile)
        elif evidence.get('kind') == 'questionnaire':
            keys.add(('document', evidence.get('ref')))
    return keys


def input_record(packet: Mapping[str, Any], keys: Any) -> list[dict]:
    """The current inputs of ``keys``, with their sha256."""
    current = current_inputs(packet)
    return [copy.deepcopy(current[key]) for key in sorted(keys, key=str) if key in current]


def assessment_inputs(packet: Mapping[str, Any], value: Mapping[str, Any],
                      read_pages: Any = ()) -> list[dict]:
    """The inputs of an accepted assessment: the do-file, every raw file and
    each document that it read or cites."""
    keys = {key for key in current_inputs(packet) if key[0] != 'document'}
    for name in ('variables', 'new_source_review', 'shared_setup'):
        for row in value.get(name) or []:
            keys |= cited_keys(row, packet)
    keys |= {('document', ref) for ref, _page in read_pages}
    return input_record(packet, keys)


def changed_inputs(saved: Any, packet: Mapping[str, Any]) -> list[tuple[tuple, str]]:
    """(key, label) of each saved input that changed or is gone, and of each
    raw file or do-file that the saved record does not hold."""
    if not isinstance(saved, list):
        return [(UNRECORDED, 'no record of its inputs')]
    current = current_inputs(packet)
    changed, seen = [], set()
    for item in saved:
        try:
            key = input_key(item)
        except (KeyError, TypeError):
            return [(UNRECORDED, 'no record of its inputs')]
        seen.add(key)
        now = current.get(key)
        if now is None or (now['sha256'], now['name']) != (item.get('sha256'), item.get('name')):
            changed.append((key, input_label(now or item)))
    for key, item in current.items():
        if key[0] != 'document' and key not in seen:
            changed.append((key, input_label(item)))
    return changed


def decision_changes(value: Any, changed: Any, packet: Mapping[str, Any]) -> list[str]:
    """The labels of the changed inputs that one decision rests on."""
    keys = cited_keys(value, packet)
    return [label for key, label in changed or [] if key == UNRECORDED or key in keys]


NO_RECORD = 'The saved reuse assessment has no record of its inputs.'


def changes_line(changed: Any) -> str:
    """The one flag line of the compare page about the changed inputs."""
    if any(key == UNRECORDED for key, _label in changed):
        return NO_RECORD
    return ('The inputs of the saved reuse assessment changed: '
            + ', '.join(label for _key, label in changed) + '.')


def change_flags(value: Any, changed: Any, packet: Mapping[str, Any]) -> list[str]:
    """The flags of one decision whose cited inputs changed."""
    if any(key == UNRECORDED for key, _label in changed or []):
        return [NO_RECORD]
    return [f'{label[:1].upper()}{label[1:]} changed after the reuse assessment.'
            for label in decision_changes(value, changed, packet)]


@dataclass
class Saved:
    """A saved assessment, the inputs that changed since, and the line that
    says why no saved assessment can load (None when it loads or is absent)."""

    assessment: dict | None = None
    changed: list = field(default_factory=list)
    problem: str | None = None


def opening(packet: Mapping[str, Any], saved_variables: list[dict] | None = None) -> dict:
    """Compact initial evidence. The tool index retains every raw column."""
    held = {key: value for key, value in packet.items()
            if not key.startswith('_') and key not in ('profiles', 'reference_program', 'variables')}
    held['profile_index'] = [
        {key: value for key, value in row.items()
         if key in ('id', 'side', 'dataset', 'variable', 'label', 'storage')}
        for row in packet['profiles'].values()]
    held['reference_program'] = {key: value for key, value in packet['reference_program'].items()
                                 if key != 'text'}
    held['reference_program']['lines'] = len(packet['reference_program']['text'].splitlines())
    # Keep the tagged construction excerpts, not the whole unparsed program.
    held['variables'] = packet['variables']
    if saved_variables:
        held['saved_variables'] = saved_variables
    held['validation_status'] = 'Target-year execution and human approval are pending.'
    return held


def _key(source: Mapping[str, Any]) -> tuple[str, str]:
    return str(source['dataset']), str(source['variable'])


def _walk_evidence(value: Any):
    if isinstance(value, Mapping):
        for key, entry in value.items():
            if key == 'evidence':
                yield from entry
            else:
                yield from _walk_evidence(entry)
    elif isinstance(value, list):
        for entry in value:
            yield from _walk_evidence(entry)


def _structural_check(value: Any, definition: str | None = None) -> None:
    from jsonschema import Draft202012Validator
    spec = schema()
    if definition:
        spec = {'$ref': f'#/$defs/{definition}', '$defs': spec['$defs']}
    errors = sorted(Draft202012Validator(spec).iter_errors(value),
                    key=lambda item: str(list(item.path)))
    if errors:
        first = errors[0]
        path = '.'.join(str(part) for part in first.path) or 'assessment'
        raise AssessmentError(f'{path}: {first.message}')


# CHANGED (2026-10-22, reuse review fix): the flags of a check of evidence.
# Owner, 2026-10-22: "please avoid too much strictness in the guardrails".
# A check of a cited page, a cited code line or the source bundle writes a
# flag in the saved decision ("flags", a local field outside the model
# contract). Only an id outside the packet, the schema and the route
# contract refuse.
FLAGS = 'flags'


def _bare(row: Any) -> Any:
    """The row without its local flags, for the schema check."""
    if not isinstance(row, Mapping):
        return row
    return {key: value for key, value in row.items() if key != FLAGS}


def _bare_assessment(value: Any) -> Any:
    """The assessment without its local fields ("inputs" and the flags)."""
    if not isinstance(value, Mapping):
        return value
    held = {key: entry for key, entry in value.items() if key != 'inputs'}
    for key in ('variables', 'new_source_review', 'shared_setup'):
        if isinstance(held.get(key), list):
            held[key] = [_bare(row) for row in held[key]]
    return held


def _with_flags(row: Mapping[str, Any], flags: list[str]) -> dict:
    """A copy of the row with its unique flags; no field when none."""
    result = copy.deepcopy(dict(row))
    result.pop(FLAGS, None)
    unique = list(dict.fromkeys(flag for flag in flags if isinstance(flag, str) and flag))
    if unique:
        result[FLAGS] = unique
    return result


def _kept_flags(row: Any) -> list[str]:
    held = row.get(FLAGS) if isinstance(row, Mapping) else None
    return [flag for flag in held if isinstance(flag, str)] if isinstance(held, list) else []


def _ground(value: Mapping[str, Any], packet: Mapping[str, Any]) -> list[str]:
    """The flags of the citations. An id outside the packet refuses."""
    profiles = packet['profiles']
    documents = {row['id']: row for row in packet['documents']}
    flags = []
    for evidence in _walk_evidence(value):
        ref = evidence['ref']
        if evidence['kind'] == 'profile':
            if ref not in profiles:
                raise AssessmentError(f'Unknown profile citation: {ref}.')
        elif evidence['kind'] == 'reference_code':
            if ref != 'reference-do':
                raise AssessmentError('Reference code citations must name reference-do.')
            last = len(packet['reference_program']['text'].splitlines())
            start, end = evidence.get('line_start', 1), evidence.get('line_end', last)
            if start > end or end > last:
                flags.append(f'Cites lines {start} to {end} of the reference do-file, '
                             f'which has {last} lines.')
        else:
            document = documents.get(ref)
            if document is None:
                raise AssessmentError(f'Unknown questionnaire citation: {ref}.')
            page, pages = evidence.get('page'), document.get('pages', 1)
            if page is None:
                flags.append(f'Cites {ref} with no page.')
            elif page > pages:
                flags.append(f'Cites page {page} of {ref}, which has {pages} '
                             f'page{"s" if pages != 1 else ""}.')
    return flags


def _unread(value: Mapping[str, Any], packet: Mapping[str, Any],
            read_pages: Any) -> list[str]:
    """The flags of cited document pages that the session did not read."""
    documents = {row['id']: row for row in packet['documents']}
    flags = []
    for evidence in _walk_evidence(value):
        if evidence['kind'] != 'questionnaire':
            continue
        ref, page = evidence['ref'], evidence.get('page')
        pages = documents.get(ref, {}).get('pages', 1)
        if page is None or page > pages or (ref, page) in read_pages:
            continue
        flags.append(f'Cites page {page} of {ref}, which the session did not read.')
    return flags


def validate_variable(value: Mapping[str, Any], packet: Mapping[str, Any], *,
                      read_pages: Any = None) -> dict:
    """The checked decision with its flags, or AssessmentError.

    ``read_pages`` is the set of (document id, page) that the session read.
    With it, the flags are made again. Without it (a saved decision), the
    saved flags stay and the new flags join them."""
    kept = [] if read_pages is not None else _kept_flags(value)
    value = _bare(value)
    _structural_check(value, 'variable')
    if value['variable'] not in packet['requested_variables']:
        raise AssessmentError(f'Unrequested GLD variable: {value["variable"]}.')
    known = {side: {_key(row) for row in packet['profiles'].values() if row['side'] == side}
             for side in ('reference', 'target')}
    for alignment in value['source_alignments']:
        old = alignment['reference']
        if old is not None and _key(old) not in known['reference']:
            raise AssessmentError(f'Unknown reference source: {_key(old)}.')
        for source in alignment['target']:
            if _key(source) not in known['target']:
                raise AssessmentError(f'Unknown target source: {_key(source)}.')
        if value['route'] in REUSE_ROUTES and (
                alignment['relationship'] in ('different', 'unresolved') or not alignment['target']):
            raise AssessmentError('A reuse route needs compatible target inputs for every alignment.')
    for adjustment in value['adjustments']:
        for side, key in (('reference', 'reference'), ('target', 'target')):
            source = adjustment.get(key)
            if source is not None and _key(source) not in known[side]:
                raise AssessmentError(f'Unknown {side} adjustment source: {_key(source)}.')
    if value['route'] == 'reuse' and (
            value['adjustments'] or any(row['relationship'] == 'equivalent_with_adjustments'
            or (row['reference'] is not None and any(source['variable'] != row['reference']['variable']
                for source in row['target'])) for row in value['source_alignments'])):
        raise AssessmentError('Use an edit route when the source or construction needs adjustments.')
    if value['route'] == 'reuse_renamed' and not any(
            row['kind'] == 'rename' for row in value['adjustments']):
        raise AssessmentError('reuse_renamed needs an explicit rename adjustment.')
    if value['route'] == 'reuse_recoded' and not any(
            entry['kind'] == 'recode' and entry.get('code_map') for entry in value['adjustments']):
        raise AssessmentError('reuse_recoded needs an explicit reference-code to target-codes mapping.')
    prior = next((row for row in packet.get('variables', []) if row['variable'] == value['variable']), {})
    flags = _ground(value, packet)
    if value['route'] in REUSE_ROUTES:
        records = {row['id']: row for row in packet.get('observations', [])}
        required = set()
        for source in prior.get('inputs', []):
            record = records.get(source.get('record'), {})
            profile = packet['profiles'].get(record.get('reference'))
            if profile is not None:
                required.add(_key(profile))
        aligned = {_key(row['reference']) for row in value['source_alignments']
                   if row['reference'] is not None}
        # CHANGED (2026-10-22, reuse review fix): a flag, not a refusal.
        # The list comes from the local parser, so it can name an input that
        # the construction does not need. An input with no alignment keeps
        # the variable out of a code card (compare_plan.apply_assessment).
        missing = sorted(required - aligned)
        if missing:
            flags.append('The decision does not align the previous input'
                         f'{"s" if len(missing) != 1 else ""} '
                         + ', '.join(f'{dataset}: {name}' for dataset, name in missing)
                         + ', so Fill checks the construction.')
    if value['route'] == 'fill' and prior.get('inputs') and not any(
            row['target'] for row in value['source_alignments']):
        raise AssessmentError('Use find_fill when the current sources have not been identified.')
    if read_pages is not None:
        flags += _unread(value, packet, read_pages)
    return _with_flags(value, kept + flags)


def validate_assessment(value: Mapping[str, Any], packet: Mapping[str, Any], *,
                        read_pages: Any = None) -> dict:
    """Validate structure and references, without trying to replace agent judgment."""
    rows = value.get('variables') if isinstance(value, Mapping) else None
    value = _bare_assessment(value)
    _structural_check(value)
    if value['input_revision'] != packet['input_revision']:
        raise AssessmentError('input_revision must match the supplied comparison inputs.')
    names = [row['variable'] for row in value['variables']]
    expected = set(packet['requested_variables'])
    if len(names) != len(set(names)) or set(names) != expected:
        missing = ', '.join(sorted(expected - set(names))) or 'none'
        raise AssessmentError(f'Account for each requested GLD variable exactly once. Missing: {missing}.')
    checked = [validate_variable(row, packet, read_pages=read_pages) for row in rows]
    new_keys = [_key(row['source']) for row in value['new_source_review']]
    if len(new_keys) != len(set(new_keys)) or set(new_keys) != {_key(row) for row in packet['new_sources']}:
        raise AssessmentError('Review each listed new target source exactly once, including renames and no-action sources.')
    for row in [*value['new_source_review'], *value['shared_setup']]:
        if not set(row['affected_variables']) <= expected:
            raise AssessmentError('An affected_variables entry is outside the requested GLD variables.')
    result = copy.deepcopy(dict(value))
    for key in ('new_source_review', 'shared_setup'):
        result[key] = [_with_flags(row, _ground(row, packet) + (
            _unread(row, packet, read_pages) if read_pages is not None else []))
            for row in value[key]]
    order = {name: index for index, name in enumerate(packet['requested_variables'])}
    result['variables'] = sorted(checked, key=lambda row: order[row['variable']])
    return result


def read_saved(folder: Path | str, packet: Mapping[str, Any]) -> Saved:
    """The saved assessment checked against the current schema.

    CHANGED (2026-10-22, reuse review fix): a saved answer that matches the
    current schema loads, also when an input changed. A content check that
    the saved answer no longer passes is a flag on its decision. The caller
    names the changed inputs and offers a new assessment."""
    path = Path(folder) / 'assessment.json'
    if not path.is_file():
        return Saved()
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
        _structural_check(_bare_assessment(value))
    except (OSError, ValueError):
        return Saved(problem='The saved reuse assessment cannot be read or does not match '
                             'the current schema, so it does not load.')
    result = copy.deepcopy(value)
    order = {name: index for index, name in enumerate(packet['requested_variables'])}
    rows = []
    for row in value['variables']:
        try:
            rows.append(validate_variable(row, packet))
        except (AssessmentError, KeyError, TypeError) as error:
            rows.append(_with_flags(row, _kept_flags(row) + [
                f'The saved decision does not pass the current check: {error}']))
    result['variables'] = sorted(rows, key=lambda row: order.get(row['variable'], len(order)))
    for key in ('new_source_review', 'shared_setup'):
        held = []
        for row in value[key]:
            try:
                flags = _ground(_bare(row), packet)
            except (AssessmentError, KeyError, TypeError) as error:
                flags = [f'The saved finding does not pass the current check: {error}']
            held.append(_with_flags(row, _kept_flags(row) + flags))
        result[key] = held
    return Saved(result, changed_inputs(value.get('inputs'), packet))


def load_saved_assessment(folder: Path | str, packet: Mapping[str, Any]) -> dict | None:
    """A saved assessment whose inputs did not change resumes before sign-in
    or any paid request."""
    saved = read_saved(folder, packet)
    return saved.assessment if saved.assessment is not None and not saved.changed else None
