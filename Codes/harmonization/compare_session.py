"""One bounded reuse-assessment conversation using the standard WB gateway.

Accepted decisions are written before the tool says accepted. A transport or
request-log failure afterwards cannot discard them. Batches let a whole survey
fit the model's response limit without inventing an agent for every variable.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Callable, Mapping

import compare_assessment as assessment

REQUEST_LIMIT = 50
MAX_NO_PROGRESS = 3
PROMPT = Path(__file__).resolve().parent / 'prompts' / 'reuse-assessment.md'
load_saved_assessment = assessment.load_saved_assessment
AssessmentError = assessment.AssessmentError


def _tool(name: str, description: str, spec: dict) -> dict:
    return {'name': name, 'description': description, 'input_schema': spec}


def _object(properties: dict, required: list | None = None) -> dict:
    return {'type': 'object', 'properties': properties,
            'required': list(properties) if required is None else required,
            'additionalProperties': False}


def _reusable(row: Any, current: Mapping) -> bool:
    inputs = row.get('inputs') if isinstance(row, Mapping) else None
    if not isinstance(inputs, list):
        return False
    for item in inputs:
        now = current.get(assessment.input_key(item))
        if now is None or (now['sha256'], now['name']) != (item.get('sha256'), item.get('name')):
            return False
    return True


def read_draft(packet: Mapping[str, Any], folder: Path | str
               ) -> tuple[dict[str, dict], set[tuple[str, int]], list]:
    """The draft of an interrupted session in ``folder``: the decisions that
    a resumed session uses, the document pages that it read, and the rows
    that stay in the draft as they are. It writes nothing.

    Moved (2026-10-22, reuse review fix) from
    AssessmentSession._load_checkpoint, with no change of the rule."""
    saved: dict[str, dict] = {}
    pages: set[tuple[str, int]] = set()
    kept: list = []
    try:
        checkpoint = json.loads((Path(folder) / 'assessment-draft.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return saved, pages, kept
    if not isinstance(checkpoint, Mapping):
        return saved, pages, kept
    current = assessment.current_inputs(packet)
    documents = {key[1]: item['sha256'] for key, item in current.items() if key[0] == 'document'}
    for item in checkpoint.get('read_document_pages') or []:
        if isinstance(item, list) and len(item) == 3 and documents.get(item[0]) == item[2]:
            pages.add((item[0], item[1]))
    rows = checkpoint.get('rows')
    if rows is None and isinstance(checkpoint.get('variables'), list):
        # The draft of before has no record of its inputs.
        rows = [{'decision': row, 'inputs': None} for row in checkpoint['variables']]
    for row in rows if isinstance(rows, list) else []:
        try:
            if not _reusable(row, current):
                raise AssessmentError('A cited input changed.')
            decision = assessment.validate_variable(row['decision'], packet, read_pages=pages)
        except (AssessmentError, KeyError, TypeError):
            kept.append(row)
            continue
        saved[decision['variable']] = decision
    return saved, pages, kept


class AssessmentSession:
    def __init__(self, packet: Mapping[str, Any], folder: Path | str, *,
                 runner_factory: Callable | None = None,
                 observer: Callable | None = None):
        import section_session
        self.runtime = section_session
        self.packet, self.folder = packet, Path(folder)
        self.runner_factory, self.observer = runner_factory, observer
        self.runner = None
        self.accepted = None
        self.no_progress = self.refusals = self.requests = 0
        self._progress = self._refused = False
        self._seen = set()
        self.stop_reason = ''
        self.audit_complete = True
        self.saved_variables: dict[str, dict] = {}
        self.read_document_pages: set[tuple[str, int]] = set()
        # The draft rows whose cited inputs changed. They stay in the draft.
        self._kept_rows: list = []
        self._load_checkpoint()
        manifest = {'source': 'comparison', 'documents': [], 'files': []}
        for row in packet['documents']:
            manifest['documents' if row['kind'] == 'pdf' else 'files'].append(row)
        self.documents = section_session.QuestionnaireToolProvider(
            {'questionnaires': manifest}, packet.get('_document_paths', {}),
            page_form='once', attached=())
        self.tools = self._tools()
        self.request_log = section_session.ValueFreeRequestLog(
            self.folder / 'assessment-requests.jsonl', agent='reuse-assessment',
            variable='comparison', section='comparison',
            attempt_id=packet['input_revision'][:16], output_root=self.folder)

    # CHANGED (2026-10-22, reuse review fix): each draft row keeps the
    # inputs that it cites. A resumed session uses a row whose cited inputs
    # did not change; the other rows stay in the draft and are never
    # overwritten. Before, one changed input anywhere dropped the whole draft
    # and the next save overwrote it. read_draft does the work, so the
    # consent screen can count the saved decisions with no session.
    def _load_checkpoint(self):
        self.saved_variables, self.read_document_pages, self._kept_rows = \
            read_draft(self.packet, self.folder)

    def _save(self, name: str, value: dict):
        self.runtime._atomic_json(self.folder / name, value, root=self.folder)

    def _checkpoint(self):
        current = assessment.current_inputs(self.packet)
        rows = [{'decision': row, 'inputs': assessment.input_record(
                    self.packet, assessment.cited_keys(row, self.packet))}
                for row in self.saved_variables.values()]
        self._save('assessment-draft.json', {
            'schema': 'gld-reuse-draft/2',
            'input_revision': self.packet['input_revision'],
            'rows': [*self._kept_rows, *rows],
            'read_document_pages': sorted(
                [ref, page, current[('document', ref)]['sha256']]
                for ref, page in self.read_document_pages if ('document', ref) in current)})

    def _tools(self):
        full = assessment.schema()
        variable_batch = _object({'variables': {'type': 'array', 'minItems': 1,
            'maxItems': 20, 'items': {'$ref': '#/$defs/variable'}}})
        variable_batch['$defs'] = full['$defs']
        finish = copy.deepcopy(full)
        finish['properties'] = {key: value for key, value in full['properties'].items()
                                if key not in ('schema', 'input_revision', 'variables')}
        finish['required'] = list(finish['properties'])
        return [
            _tool('read_comparison_profiles', 'Read detailed aggregate profiles and value labels for up to 40 ids from the profile index.',
                  _object({'profile_ids': {'type': 'array', 'minItems': 1, 'maxItems': 40,
                                           'uniqueItems': True, 'items': {'type': 'string'}}})),
            _tool('read_reference_code', 'Read exact lines of the previous-year do-file, including shared setup or helpers. This never runs code.',
                  _object({'start_line': {'type': 'integer', 'minimum': 1},
                           'end_line': {'type': 'integer', 'minimum': 1}})),
            *self.documents.tool_schemas(),
            _tool('record_variable_assessments', 'Save a batch of variable decisions immediately. Revise a saved decision by submitting that variable again. These are recommendations, not human approvals.', variable_batch),
            _tool('finish_assessment', 'Finish the assessment using every saved variable decision and review every listed new source.', finish),
            _tool('submit_assessment', 'Alternatively, submit the whole completed assessment in one call.', full),
        ]

    def should_stop(self):
        return bool(self.accepted is not None or self.stop_reason or
                    self.no_progress >= MAX_NO_PROGRESS or self.refusals >= MAX_NO_PROGRESS)

    def _observe(self, record):
        # CHANGED (2026-10-22, reuse review fix): refusals count per request,
        # as in section_session. Before, three refused calls of one response
        # stopped the session after its first request.
        self.requests += 1
        if self._progress:
            self.no_progress = self.refusals = 0
        else:
            if not (record.get('status') == 'error' and record.get('server_retry') is True):
                self.no_progress += 1
            if self._refused:
                self.refusals += 1
        self._progress = self._refused = False
        try:
            self.request_log(record)
        except Exception:
            self.audit_complete = False
            self.stop_reason = 'The request log could not be saved; accepted decisions were kept.'
            raise
        if self.observer:
            # UI callbacks must not invalidate a persisted assessment.
            try:
                self.observer(dict(record))
            except Exception:
                pass

    def _fresh(self, key):
        if key in self._seen:
            return False
        self._seen.add(key)
        self._progress = True
        return True

    def _save_reads(self):
        """Keep the pages read so far, so a resumed session knows them."""
        try:
            self._checkpoint()
        except OSError:
            pass

    def _record(self, rows):
        """Check each row on its own; save the rows that pass."""
        if not isinstance(rows, list) or not 1 <= len(rows) <= 20:
            raise AssessmentError('Save 1 to 20 variable decisions in a batch.')
        checked, refused, seen = [], [], set()
        for number, row in enumerate(rows, 1):
            name = row.get('variable') if isinstance(row, Mapping) else None
            name = name if isinstance(name, str) and name else f'row {number}'
            try:
                if name in seen:
                    raise AssessmentError('A batch cannot repeat a variable.')
                seen.add(name)
                checked.append(assessment.validate_variable(
                    row, self.packet, read_pages=self.read_document_pages))
            except (AssessmentError, KeyError, TypeError) as error:
                refused.append({'variable': name, 'reason': str(error)})
        changed = [row for row in checked if self.saved_variables.get(row['variable']) != row]
        if not changed:
            if refused:
                raise AssessmentError('No decision was saved. ' + ' '.join(
                    f"{row['variable']}: {row['reason']}" for row in refused))
            raise AssessmentError('These variable decisions were already saved; continue with the remaining work.')
        self.saved_variables.update({row['variable']: row for row in changed})
        self._checkpoint()
        self._fresh(('variables', assessment.digest(changed)))
        reply = {'status': 'accepted', 'saved_variables': list(self.saved_variables),
                 'remaining_variables': [name for name in self.packet['requested_variables']
                                         if name not in self.saved_variables]}
        if refused:
            reply['refused'] = refused
        flags = {row['variable']: row[assessment.FLAGS] for row in changed
                 if row.get(assessment.FLAGS)}
        if flags:
            reply['flags'] = flags
        return json.dumps(reply, ensure_ascii=False)

    def dispatch(self, name: str, arguments: Mapping[str, Any]):
        try:
            if self.should_stop():
                return json.dumps({'status': 'stopped', 'accepted': self.accepted is not None})
            if not isinstance(arguments, Mapping):
                raise AssessmentError('Tool arguments must be an object.')
            if name == 'read_comparison_profiles':
                ids = arguments.get('profile_ids')
                if not isinstance(ids, list) or not 1 <= len(ids) <= 40 or len(ids) != len(set(ids)):
                    raise AssessmentError('Read 1 to 40 distinct profile ids.')
                if any(identity not in self.packet['profiles'] for identity in ids):
                    raise AssessmentError('Use profile ids from the supplied index.')
                for identity in ids:
                    self._fresh(('profile', identity))
                return json.dumps({'profiles': [self.packet['profiles'][identity] for identity in ids]}, ensure_ascii=False)
            if name == 'read_reference_code':
                start, end = arguments.get('start_line'), arguments.get('end_line')
                lines = self.packet['reference_program']['text'].splitlines()
                if (not isinstance(start, int) or isinstance(start, bool) or
                    not isinstance(end, int) or isinstance(end, bool) or
                    start < 1 or start > end or end > len(lines) or end - start >= 200):
                    raise AssessmentError('Read 1 to 200 existing program lines at a time.')
                self._fresh(('code', start, end))
                return json.dumps({'ref': 'reference-do', 'start_line': start,
                                   'end_line': end, 'text': '\n'.join(lines[start - 1:end])})
            if name == 'search_questionnaire' and self.documents.handles(name):
                result = self.documents.search(arguments)
                self._fresh(('search', json.dumps(arguments, sort_keys=True)))
                return json.dumps(result, ensure_ascii=False)
            if name == 'read_questionnaire_pages' and self.documents.handles(name):
                result = self.documents.read_pages(arguments, request=self.requests + 1)
                if result.fresh:
                    self._fresh(('pages', json.dumps(arguments, sort_keys=True)))
                    self.read_document_pages.update(self.documents.pages_seen)
                    self._save_reads()
                return result.reply
            if name == 'read_questionnaire_file' and self.documents.handles(name):
                result = self.documents.file_read(arguments, request=self.requests + 1)
                if result.fresh:
                    self._fresh(('file', result.key))
                    self.read_document_pages.add((arguments['document_id'], 1))
                    self._save_reads()
                return result.reply
            if name == 'record_variable_assessments':
                return self._record(arguments.get('variables'))
            if name not in ('finish_assessment', 'submit_assessment'):
                raise AssessmentError('Choose one of the tools offered in this session.')
            value = dict(arguments)
            if name == 'finish_assessment':
                value.update(schema=assessment.SCHEMA, input_revision=self.packet['input_revision'],
                             variables=list(self.saved_variables.values()))
            checked = assessment.validate_assessment(
                value, self.packet, read_pages=self.read_document_pages)
            checked['inputs'] = assessment.assessment_inputs(
                self.packet, checked, self.read_document_pages)
            self._save('assessment.json', checked)
            self.accepted = checked  # Only acknowledge after the durable write.
            self._progress = True
            flagged = sum(bool(row.get(assessment.FLAGS)) for row in checked['variables'])
            return json.dumps({'status': 'accepted', 'variables': len(checked['variables']),
                               'flagged_variables': flagged,
                               'message': 'Saved for the ordinary per-variable execution and approval.'})
        except (AssessmentError, self.runtime.SectionSessionError, OSError, TypeError, KeyError) as error:
            self._refused = True
            if isinstance(error, OSError):
                self.stop_reason = 'The local save failed; previously accepted decisions were kept.'
            return json.dumps({'status': 'refused', 'reason': str(error)})

    def _inputs_current(self) -> bool:
        """Use the build snapshots; only a changed file needs another hash."""
        import compare_inventory
        for item in self.packet.get('_input_files', []):
            try:
                path = Path(item['path'])
                stat = path.stat()
                if (stat.st_size, stat.st_mtime_ns) == (item.get('size'), item.get('mtime_ns')):
                    continue
                if compare_inventory.file_sha256(path) != item['sha256']:
                    return False
            except OSError:
                return False
        return True

    def run(self) -> dict:
        import readiness_chat
        import session_limits
        build = self.runner_factory or readiness_chat.build_runner
        try:
            if not self._inputs_current():
                self.stop_reason = 'The comparison inputs changed before assessment. Rebuild the comparison before starting a paid session.'
                raise AssessmentError(self.stop_reason)
            self.runner = build('company', PROMPT.read_text(encoding='utf-8'), self.tools,
                                self.dispatch, observer=self._observe)
            self.runner.configure_limits(max_requests=REQUEST_LIMIT, should_stop=self.should_stop)
            self.runtime.set_server_retries(self.runner, session_limits.SERVER_RETRIES)
            self.runtime.set_prompt_cache_key(self.runner, self.runtime.prompt_cache_key(
                self.packet['target_survey'], 'reuse-assessment'))
            def tell(**event):
                if self.observer:
                    try:
                        self.observer(event)
                    except Exception:
                        pass
            self.runtime.set_wait_hook(self.runner, tell)
            def initial():
                # A lost chain must be able to reread its sources.
                self.documents.forget_reads()
                self._seen.clear()
                return json.dumps(assessment.opening(self.packet, list(self.saved_variables.values())),
                                  ensure_ascii=False)
            self.runner.run_turn(initial(), retry_text=initial)
            # The shared transport pauses after 24 tool rounds per turn.
            # Continue the same conversation within this session's total cap.
            while not self.should_stop() and self.requests < REQUEST_LIMIT:
                before = self.requests
                self.runner.run_turn(
                    'Continue the assessment using the saved decisions. Finish the remaining variables and new-source review.',
                    retry_text=initial)
                if self.requests == before:
                    break
        except (Exception, KeyboardInterrupt) as error:
            self.stop_reason = self.stop_reason or f'The assessment stopped ({type(error).__name__}); saved decisions were kept.'
        finally:
            try:
                usage = self.runner.usage() if self.runner is not None else {}
            except Exception:
                usage = {}
                self.audit_complete = False
            current = self._inputs_current()
            if not current:
                self.stop_reason = 'The comparison inputs changed during assessment. Saved decisions were kept; rebuild the comparison before using them.'
            if usage.get('requests', 0) != self.request_log.records:
                self.audit_complete = False
            status = {'input_revision': self.packet['input_revision'],
                      'accepted': self.accepted is not None, 'current': current, 'usage': usage,
                      'audit_complete': self.audit_complete, 'stop_reason': self.stop_reason,
                      'saved_variables': list(self.saved_variables),
                      'request_limit': REQUEST_LIMIT, 'no_progress_limit': MAX_NO_PROGRESS}
            try:
                self._save('assessment-status.json', status)
            except OSError:
                pass
        if self.accepted is not None and current:
            return self.accepted
        reason = self.stop_reason or ('The assessment stopped after three requests or refusals with no progress.'
                                     if self.should_stop() else 'The assessment ended before all decisions were submitted.')
        raise AssessmentError(reason)


def run_assessment(result: Any, folder: Path | str, *, packet: Mapping[str, Any] | None = None,
                   runner_factory: Callable | None = None, observer: Callable | None = None) -> dict:
    packet = packet if packet is not None else assessment.build_packet(result)
    cached = assessment.load_saved_assessment(folder, packet)
    if cached is not None:
        return cached
    return AssessmentSession(packet, folder, runner_factory=runner_factory, observer=observer).run()
