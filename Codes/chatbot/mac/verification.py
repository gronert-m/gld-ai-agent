"""Task-bound verification, not an assertion that an entire deliverable is correct.

Integration: construct VerificationTools(workspace, trusted_db_path, task_id), then
register each schema with its same-named bound method in the host registry. The
host owns task IDs, database location, blocked/stopped signals, and objective
approval. Do not expose these constructor/evaluator parameters to the model.
Completion requires objective_authorizer to explicitly approve the exact objective
and checks. scope_check must consult live grants when the host supports revocation.
All artifact reads go through the supplied WorkspaceTools instance. SQLite and
the fixed bundled skill resources are application-owned, not workspace inputs.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
from fractions import Fraction
import copy
import hashlib
import io
import json
import math
from pathlib import Path
import sqlite3

from jsonschema import Draft202012Validator
from file_tools import definition


def _object(properties, required):
    return {'type': 'object', 'properties': properties, 'required': required,
            'additionalProperties': False}


TEXT = {'type': 'string', 'minLength': 1, 'maxLength': 6000}
PATH = {'type': 'string', 'minLength': 1, 'maxLength': 1000}
NUMBER = {'type': 'number'}
MATRIX = {'type': 'array', 'minItems': 1, 'maxItems': 1000, 'items': {
    'type': 'array', 'minItems': 1, 'maxItems': 1000,
    'items': {'type': ['string', 'number', 'boolean', 'null']}}}
PARAMETERS = {
    'search_candidate': _object({'path': PATH, 'sha256': {
        'type': 'string', 'pattern': '^[0-9a-f]{64}$'}}, ['path', 'sha256']),
    'xlsx_range': _object({'path': PATH, 'sheet': TEXT, 'cell_range': TEXT,
                           'values': MATRIX}, ['path', 'sheet', 'cell_range', 'values']),
    'xlsx_total': _object({'path': PATH, 'sheet': TEXT, 'cell_range': TEXT,
                           'total_cell': TEXT, 'expected_total': NUMBER},
                          ['path', 'sheet', 'cell_range', 'total_cell', 'expected_total']),
    'docx_text': _object({'path': PATH, 'expected_text': TEXT}, ['path', 'expected_text']),
    'pdf_page_count': _object({'path': PATH, 'page_count': {
        'type': 'integer', 'minimum': 1, 'maximum': 300}}, ['path', 'page_count']),
    'assertion': _object({}, []),
}
CHECK = _object({'id': {'type': 'string', 'pattern': '^[a-zA-Z0-9_-]{1,80}$'},
                 'description': TEXT, 'validator': {'enum': list(PARAMETERS)},
                 'parameters': {'type': 'object'}}, ['id', 'description', 'validator', 'parameters'])
VERIFICATION_TOOLS = [
    definition('set_task_objective', 'Record the requested objective and mandatory checks. '
               'Immutable once set; model-supplied expectations are not independent proof of user intent.',
               {'objective': TEXT, 'checks': {'type': 'array', 'minItems': 1, 'maxItems': 50,
                                             'items': CHECK}}, ['objective', 'checks']),
    definition('record_verification', 'Run the objective check server-side, or record an explicitly '
               'unverified model assertion. Cannot supply a passed status.',
               {'check_id': TEXT, 'method': {'enum': ['deterministic', 'model_assertion']},
                'evidence_source': TEXT, 'note': {'type': 'string', 'maxLength': 6000}},
               ['check_id', 'method', 'evidence_source']),
    definition('inspect_verification', 'Inspect the ledger and current evidence freshness. '
               'Completed means only the recorded checks passed, not universal correctness.', {}, []),
]

SKILLS = {
    'document-discovery': 'Find and confirm document candidates without claiming exhaustive search.',
    'receipts-to-excel': 'Extract receipt fields into Excel with source references and checked totals.',
    'comparison': 'Compare specified documents using scoped, traceable evidence.',
    'verification': 'Define acceptance checks and report verified results and remaining uncertainty.',
}
SKILL_TOOLS = [
    definition('list_workflow_skills', 'List metadata for static bundled workflow skills.', {}, []),
    definition('read_workflow_skill', 'Read one static bundled workflow skill by its allowlisted name.',
               {'name': {'enum': list(SKILLS)}}, ['name']),
]


def list_workflow_skills():
    return {'skills': [{'name': name, 'description': description} for name, description in SKILLS.items()]}


def read_workflow_skill(name):
    if name not in SKILLS:
        raise ValueError('Unknown bundled skill.')
    base = Path(__file__).resolve().parent / 'skills'
    folder = base / name
    resource = folder / 'SKILL.md'
    if base.is_symlink() or folder.is_symlink() or resource.is_symlink():
        raise ValueError('Bundled skills cannot be symbolic links.')
    return {'name': name, 'description': SKILLS[name], 'text': resource.read_text(encoding='utf-8')}


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)


class VerificationTools:
    """One task and one scoped workspace per adapter; DB may contain many tasks.

    Use globally unique task IDs, bound by the host to the same workspace across
    restarts. A changed objective requires a new task ID; history is append-only.
    """
    schemas = VERIFICATION_TOOLS + SKILL_TOOLS
    list_workflow_skills = staticmethod(list_workflow_skills)
    read_workflow_skill = staticmethod(read_workflow_skill)

    def __init__(self, workspace, database, task_id, *, objective_authorizer=None, scope_check=None):
        if not isinstance(task_id, str) or not task_id:
            raise ValueError('A host-supplied task ID is required.')
        self.workspace, self.database, self.task_id = workspace, str(database), task_id
        self.objective_authorizer, self.scope_check = objective_authorizer, scope_check
        self._root = str(workspace.root.resolve())
        self._key = hashlib.sha256(_json([task_id, self._root]).encode()).hexdigest()
        with self._connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS verification_objectives (
                    task_id TEXT PRIMARY KEY, objective TEXT NOT NULL,
                    checks_json TEXT NOT NULL, created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS verification_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL,
                    check_id TEXT NOT NULL, record_json TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS verification_task_records
                    ON verification_records(task_id, id);
            ''')

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.database, timeout=15)
        try:
            with db:
                yield db
        finally:
            db.close()

    def _validate(self, name, arguments):
        spec = next(s for s in self.schemas if s['name'] == name)
        Draft202012Validator(spec['parameters']).validate(arguments)
        if len(_json(arguments)) > 150000:
            raise ValueError('Verification arguments exceed the size limit.')

    def _check_scope(self):
        if str(self.workspace.root.resolve()) != self._root:
            raise PermissionError('Workspace identity changed.')
        if self.scope_check is not None:
            try:
                allowed = self.scope_check() is True
            except Exception as error:
                from task_runtime import TaskStopped
                if isinstance(error, TaskStopped):
                    raise
                raise PermissionError('Workspace grant could not be confirmed.') from error
            if not allowed:
                raise PermissionError('Workspace grant has been revoked.')
        self.workspace.scoped_path('.', allow_root=True)

    def set_task_objective(self, objective, checks):
        self._check_scope()
        self._validate('set_task_objective', {'objective': objective, 'checks': checks})
        if len({c['id'] for c in checks}) != len(checks):
            raise ValueError('Check IDs must be unique.')
        for check in checks:
            Draft202012Validator(PARAMETERS[check['validator']]).validate(check['parameters'])
            path = check['parameters'].get('path')
            if path is not None:
                self.workspace.scoped_path(path)
        encoded = _json(checks)
        with self._connect() as db:
            db.execute('INSERT OR IGNORE INTO verification_objectives VALUES (?, ?, ?, ?)',
                       (self._key, objective, encoded, datetime.now(timezone.utc).isoformat()))
            row = db.execute('SELECT objective, checks_json FROM verification_objectives WHERE task_id=?',
                             (self._key,)).fetchone()
            if row != (objective, encoded):
                raise ValueError('Objective is already fixed; create a new task for changed requirements.')
        return {'ok': True, 'task_id': self.task_id, 'objective': objective,
                'expectations_provenance': 'caller_supplied; host must confirm alignment with user request'}

    def _objective(self):
        with self._connect() as db:
            row = db.execute('SELECT objective, checks_json FROM verification_objectives WHERE task_id=?',
                             (self._key,)).fetchone()
        return (row[0], json.loads(row[1])) if row else (None, [])

    def _run(self, check):
        kind, p = check['validator'], check['parameters']
        if kind == 'assertion':
            return 'not_checked', 'No deterministic validator for this requirement.', None
        path = p['path']
        before, data = self.workspace.snapshot(path)
        if data is None:
            return 'failed', 'Expected file is missing or is not a regular file.', None
        status, detail = 'passed', 'Requested deterministic check matched.'
        if kind == 'search_candidate':
            if before['sha256'] != p['sha256']:
                status, detail = 'failed', 'Candidate fingerprint differs from the requested fingerprint.'
            else:
                detail = 'File exists and fingerprint matches; relevance and search completeness are unverified.'
        elif kind in {'xlsx_range', 'xlsx_total'}:
            result = self.workspace.read_workbook_range(path, p['sheet'], p['cell_range'])
            if result['fingerprint'] != before:
                return 'not_checked', 'File changed during verification.', None
            values, types = result['values'], result['types']
            if kind == 'xlsx_total':
                from document_tools import _bounds
                left, top, right, bottom = _bounds(p['total_cell'])
                if (left, top) != (right, bottom):
                    raise ValueError('total_cell must name exactly one cell.')
                a, b, c, d = _bounds(p['cell_range'])
                if a <= left <= c and b <= top <= d:
                    raise ValueError('Total cell cannot be part of its input range.')
                total = self.workspace.read_workbook_range(path, p['sheet'], p['total_cell'])
                if total['fingerprint'] != before:
                    return 'not_checked', 'File changed during verification.', None
                values = values + total['values']
                types = types + total['types']
            if any(t == 'f' for row in types for t in row):
                status, detail = 'not_checked', 'Formulas are unevaluated; cached values are not proof.'
            elif kind == 'xlsx_range':
                expected = p['values']
                matches = len(values) == len(expected) and all(
                    len(row) == len(wanted) and all(
                        type(v) is type(e) and v == e or
                        type(v) in {int, float} and type(e) in {int, float} and v == e
                        for v, e in zip(row, wanted)) for row, wanted in zip(values, expected))
                if not matches:
                    status, detail = 'failed', 'Exact requested range values do not match (including blanks).'
            else:
                flat = [v for row in values for v in row]
                if any(type(v) not in {int, float} or not math.isfinite(v) for v in flat) or any(
                        t != 'n' for row in types for t in row):
                    status, detail = 'not_checked', 'Totals require only finite plain numeric cells, with no blanks.'
                else:
                    actual = sum((Fraction(str(v)) for row in result['values'] for v in row), Fraction(0))
                    if actual != Fraction(str(flat[-1])) or actual != Fraction(str(p['expected_total'])):
                        status, detail = 'failed', 'Input sum, stored total and requested total do not all agree.'
        elif kind == 'docx_text':
            texts, start = [], 0
            while True:
                result = self.workspace.read_document_paragraphs(path, start=start, limit=100)
                if result['fingerprint'] != before:
                    return 'not_checked', 'File changed during verification.', None
                texts.extend(p['text'] for p in result['paragraphs'])
                start = result['next_start']
                if start is None:
                    break
                if sum(map(len, texts)) > 1000000:
                    return 'not_checked', 'Document exceeds verification text limit.', None
            if p['expected_text'] not in '\n'.join(texts):
                status, detail = 'failed', 'Expected text was not found in top-level body paragraphs.'
            else:
                detail = 'Expected text found in body paragraphs; tables, headers, layout are not checked.'
        elif kind == 'pdf_page_count':
            from pypdf import PdfReader
            self.workspace._document_suffix(path, '.pdf')
            reader = PdfReader(io.BytesIO(data), strict=True)
            if reader.is_encrypted:
                return 'not_checked', 'Encrypted PDF cannot be verified.', None
            self.workspace._document_pdf_check(reader)
            if len(reader.pages) != p['page_count']:
                status, detail = 'failed', 'PDF page count does not match.'
        after, _ = self.workspace.snapshot(path)
        if after != before:
            return 'not_checked', 'File changed during verification.', None
        return status, detail, {'path': path, 'sha256': before['sha256']}

    def record_verification(self, check_id, method, evidence_source, note=''):
        self._check_scope()
        self._validate('record_verification', dict(check_id=check_id, method=method,
                                                  evidence_source=evidence_source, note=note))
        _, checks = self._objective()
        check = next((c for c in checks if c['id'] == check_id), None)
        if check is None:
            raise ValueError('Set an objective containing this check first.')
        status, detail, fingerprint = 'not_checked', 'Model assertion is unverified.', None
        if method == 'deterministic':
            try:
                status, detail, fingerprint = self._run(check)
            except Exception as error:
                # Cancellation must retain the host runtime's stop semantics.
                from task_runtime import TaskStopped
                if isinstance(error, TaskStopped):
                    raise
                detail = 'Validator could not safely inspect the artifact: ' + type(error).__name__
        self._check_scope()
        record = {'check_id': check_id, 'status': status, 'method': method,
                  'evidence_source': evidence_source, 'source_provenance': 'caller_supplied',
                  'note': note, 'detail': detail, 'fingerprint': fingerprint,
                  'validator': check['validator'], 'at': datetime.now(timezone.utc).isoformat()}
        with self._connect() as db:
            cursor = db.execute('INSERT INTO verification_records(task_id,check_id,record_json) VALUES(?,?,?)',
                                (self._key, check_id, _json(record)))
            record['id'] = cursor.lastrowid
        return record

    def inspect_verification(self):
        return self.evaluate_completion()

    def evaluate_completion(self, *, stopped=False, blocked=False):
        try:
            self._check_scope()
        except (ValueError, OSError):
            return {'task_id': self.task_id, 'status': 'stopped' if stopped else 'blocked',
                    'objective': None, 'checks': [], 'records': [], 'current_checks': [],
                    'scope': 'Workspace unavailable or revoked; ledger details withheld.'}
        objective, checks = self._objective()
        with self._connect() as db:
            rows = db.execute('SELECT id, record_json FROM verification_records WHERE task_id=? ORDER BY id',
                              (self._key,)).fetchall()
        history = [dict(json.loads(raw), id=key) for key, raw in rows]
        latest = {r['check_id']: r for r in history}
        current = []
        for check in checks:
            record = dict(latest.get(check['id'], {'check_id': check['id'], 'status': 'not_checked',
                                                 'detail': 'No verification recorded.'}))
            fingerprint = record.get('fingerprint')
            if fingerprint:
                try:
                    metadata, data = self.workspace.snapshot(fingerprint['path'])
                    fresh = data is not None and metadata.get('sha256') == fingerprint['sha256']
                except Exception as error:
                    from task_runtime import TaskStopped
                    if isinstance(error, TaskStopped):
                        raise
                    fresh = False
                if not fresh:
                    record.update(status='not_checked', detail='Evidence is stale or inaccessible; rerun this check.')
            current.append(record)
        approved = False
        if objective is not None and self.objective_authorizer is not None:
            try:
                approved = self.objective_authorizer(objective, copy.deepcopy(checks)) is True
            except Exception:
                approved = False
        try:
            self._check_scope()
        except (ValueError, OSError):
            return {'task_id': self.task_id, 'status': 'stopped' if stopped else 'blocked',
                    'objective': None, 'checks': [], 'records': [], 'current_checks': [],
                    'scope': 'Workspace unavailable or revoked; ledger details withheld.'}
        status = ('stopped' if stopped else 'blocked' if blocked else 'completed' if
                  approved and checks and all(r['status'] == 'passed' for r in current) else 'needs_review')
        return {'task_id': self.task_id, 'objective': objective, 'checks': checks, 'records': history,
                'objective_approved': approved,
                'current_checks': current, 'status': status,
                'scope': 'Only recorded checks; caller-supplied expectations require host/user confirmation. '
                         'No claim of semantic correctness, completeness, rendering, or source authenticity.'}


class MultiVerificationTools:
    """ToolBundle group over an existing MultiWorkspaceTools instance.

    Host callbacks: scope_check(workspace_id) -> bool and
    objective_authorizer(workspace_id, objective, checks) -> bool. Without the
    latter, checks can pass but completion remains needs_review. Keep callbacks
    independent of model claims. Live grant checks must confirm the selected root,
    not just a possibly reused workspace ID. No model-facing database or task-ID
    arguments. Aggregation requires every selected workspace to have approved,
    passing checks; unused workspaces therefore keep the result needs_review.
    """
    approval_wait_seconds = 0
    files_enabled = False

    def __init__(self, files, database, task_id, *, objective_authorizer=None, scope_check=None):
        self.files = files
        self.events = []
        self.task_control = None
        self.verifiers = {}
        for key, workspace in files.workspaces.items():
            def allowed(key=key, workspace=workspace):
                return (files.workspaces.get(key) is workspace and
                        (scope_check is None or scope_check(key) is True))

            def approved(objective, checks, key=key):
                return (objective_authorizer is not None and
                        objective_authorizer(key, objective, checks) is True)

            self.verifiers[key] = VerificationTools(workspace, database, task_id,
                scope_check=allowed, objective_authorizer=approved)
        self.schemas = copy.deepcopy(VERIFICATION_TOOLS + SKILL_TOOLS)
        for spec in self.schemas[:len(VERIFICATION_TOOLS)]:
            spec['parameters']['properties']['workspace'] = {'type': 'string', 'enum': list(self.verifiers)}
            spec['parameters']['required'].append('workspace')
        self.validators = {s['name']: Draft202012Validator(s['parameters']) for s in self.schemas}

    def execute(self, name, arguments):
        from task_runtime import TaskStopped
        workspace = None
        try:
            if name not in self.validators or not isinstance(arguments, str) or len(arguments) > 150000:
                raise ValueError('Invalid verification tool call.')
            args = json.loads(arguments)
            self.validators[name].validate(args)
            _json(args)
            if self.task_control is not None:
                self.task_control.check()
            if name == 'list_workflow_skills':
                result = list_workflow_skills()
            elif name == 'read_workflow_skill':
                result = read_workflow_skill(**args)
            else:
                workspace = args.pop('workspace')
                result = getattr(self.verifiers[workspace], name)(**args)
                result['workspace'] = workspace
        except TaskStopped:
            raise
        except Exception:
            result = {'ok': False, 'error': 'Verification call rejected or unavailable; no completion inferred.'}
        self.events.append({'tool': name, 'workspace': workspace, 'result': result})
        return json.dumps(result, ensure_ascii=False, allow_nan=False)

    def evaluate_completion(self, *, stopped=False, blocked=False):
        results = {key: verifier.evaluate_completion(stopped=stopped, blocked=blocked)
                   for key, verifier in self.verifiers.items()}
        statuses = [r['status'] for r in results.values()]
        status = ('stopped' if stopped or 'stopped' in statuses else
                  'blocked' if blocked or 'blocked' in statuses else
                  'completed' if statuses and all(s == 'completed' for s in statuses) else 'needs_review')
        return {'status': status, 'results': results}

    def inspect_verification(self):
        """Host-only aggregate inspection; model tool requires a workspace."""
        return self.evaluate_completion()
