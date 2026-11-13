"""Local, conversation-scoped research evidence; never a source of folder grants."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time
import uuid

from jsonschema import Draft202012Validator

from file_tools import definition


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _id(value):
    return hashlib.sha256(_json(value).encode()).hexdigest()


STRING = {'type': 'string', 'minLength': 1, 'maxLength': 200}
ID = {'type': 'string', 'pattern': '^[a-f0-9]{64}$'}
FINGERPRINT_BYTES = 12 * 1024 * 1024
# Leave room below Foundry's 24 KiB tool-output envelope for structured metadata.
CANDIDATE_BYTES = 12000
OUTPUT_BYTES = 22000
SCHEMAS = [
    definition('search_documents',
               'Search selected local workspaces. filename matches literal names only; topic searches content, '
               'not titles. Supply related_terms explicitly; no semantic expansion or cloud calls. '
               'Restart by rerunning with previous_search_id to suppress previously returned evidence. '
               'Partial scans are not exhaustive. Recent ordering is only among returned candidates.',
               {'query': STRING, 'related_terms': {'type': 'array', 'items': STRING, 'maxItems': 4},
                'mode': {'type': 'string', 'enum': ['filename', 'topic']},
                'workspace': STRING, 'directory': {'type': 'string', 'maxLength': 2000},
                'sort': {'type': 'string', 'enum': ['default', 'recent']},
                'limit': {'type': 'integer', 'minimum': 1, 'maximum': 20},
                'max_calls': {'type': 'integer', 'minimum': 1, 'maximum': 12},
                'previous_search_id': ID}, ['query', 'mode']),
    definition('read_research_notebook',
               'Read revalidated observations, historical search coverage, and separate unverified model notes '
               'for this conversation and current scope. Stale or inaccessible evidence is withheld.',
               {'offset': {'type': 'integer', 'minimum': 0, 'maximum': 1000000},
                'limit': {'type': 'integer', 'minimum': 1, 'maximum': 20}}, []),
    definition('update_research_notes',
               'Replace this conversation/current-scope model notes. Notes are unverified interpretations, '
               'never observations. Evidence IDs must refer to currently accessible unchanged observations.',
               {'notes': {'type': 'string', 'maxLength': 4000},
                'evidence_ids': {'type': 'array', 'items': ID, 'maxItems': 20, 'uniqueItems': True}},
               ['notes', 'evidence_ids']),
]


class ResearchNotebookTools:
    """Construct with the current MultiWorkspaceTools, trusted state directory and chat ID.

    Expose ``schemas`` and route tool calls through ``execute(name, JSON_string)``.
    Connections are per operation; no close method or persistent cursor is needed.
    Rebuild the supplied workspace tools when grants change, as for other local tools.
    """

    def __init__(self, tools, state, chat_id, control=None):
        if not isinstance(chat_id, str) or not 1 <= len(chat_id) <= 200:
            raise ValueError('A conversation ID is required.')
        self.tools, self.chat_id, self.control = tools, chat_id, control
        self.schemas = SCHEMAS
        self.validators = {s['name']: Draft202012Validator(s['parameters']) for s in self.schemas}
        self.events = []
        state = Path(state)
        state.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = state / 'research-notebook.sqlite3'
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        os.close(fd)
        with self._db() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS observations (
                    chat TEXT, id TEXT, scope TEXT, payload TEXT, created REAL,
                    PRIMARY KEY(chat,id));
                CREATE INDEX IF NOT EXISTS observation_scope ON observations(chat,scope,created);
                CREATE TABLE IF NOT EXISTS searches (
                    chat TEXT, id TEXT, scope TEXT, config TEXT, payload TEXT, created REAL,
                    PRIMARY KEY(chat,id));
                CREATE TABLE IF NOT EXISTS search_results (
                    chat TEXT, search TEXT, observation TEXT,
                    PRIMARY KEY(chat,search,observation));
                CREATE TABLE IF NOT EXISTS notes (
                    chat TEXT, scope TEXT, payload TEXT, PRIMARY KEY(chat,scope));
            ''')

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=10)
        try:
            with db:
                yield db
        finally:
            db.close()

    def _check(self):
        if self.control is not None:
            self.control.check()

    def _scope(self):
        return _id(sorted((key, str(tool.root)) for key, tool in self.tools.workspaces.items()))

    def _fingerprint(self, workspace, path):
        tool = self.tools.workspaces[workspace]
        # Descriptor-based checks preserve existing link, root identity and protected-path guards.
        with tool._open_scoped(path) as fd:
            stamp = list(tool._stamp(os.fstat(fd)))
            fingerprint = {'root': _id(str(tool.root)), 'stat': stamp, 'strength': 'stat_only'}
            if os.fstat(fd).st_size <= FINGERPRINT_BYTES:
                digest, total = hashlib.sha256(), 0
                while True:
                    self._check()
                    block = os.read(fd, 256 * 1024)
                    if not block:
                        break
                    total += len(block)
                    if total > FINGERPRINT_BYTES:
                        raise ValueError('File grew while fingerprinting.')
                    digest.update(block)
                fingerprint.update(sha256=digest.hexdigest(), strength='sha256_and_stat')
            if (stamp != list(tool._stamp(os.fstat(fd))) or
                    stamp != list(tool._stamp(tool.scoped_path(path).stat(follow_symlinks=False)))):
                raise ValueError('File changed while fingerprinting.')
        return fingerprint

    def _valid(self, observation):
        try:
            return self._fingerprint(observation['workspace'], observation['path']) == observation['fingerprint']
        except (KeyError, OSError, ValueError):
            return False

    def execute(self, name, arguments):
        self._check()
        try:
            if name not in self.validators or not isinstance(arguments, str) or len(arguments.encode()) > 60000:
                raise ValueError('Invalid research tool call.')
            args = json.loads(arguments)
            if not self.validators[name].is_valid(args):
                raise ValueError('Invalid research tool arguments.')
            result = getattr(self, name)(**args)
        except (ValueError, TypeError, sqlite3.Error, OSError) as error:
            result = {'ok': False, 'error': str(error)[:300]}
        self.events.append({'tool': name, 'result': result})
        return _json(result)

    def search_documents(self, query, mode, related_terms=None, workspace=None, directory='.',
                         sort='default', limit=20, max_calls=6, previous_search_id=None):
        args = dict(query=query, mode=mode, related_terms=related_terms or [], directory=directory,
                    sort=sort, limit=limit, max_calls=max_calls)
        if workspace is not None:
            args['workspace'] = workspace
        if previous_search_id is not None:
            args['previous_search_id'] = previous_search_id
        if not self.validators['search_documents'].is_valid(args):
            raise ValueError('Invalid search arguments.')
        selected = [workspace] if workspace is not None else sorted(self.tools.workspaces)
        if (not selected or len(selected) > 20 or
                any(key not in self.tools.workspaces or len(key) > 200 for key in selected)):
            raise ValueError('Workspace is not selected or allowed.')
        for key in selected:
            self.tools.workspaces[key].scoped_path(directory, allow_root=True)
        terms = list(dict((term.casefold(), term) for term in [query, *(related_terms or [])]).values())
        config = dict(terms=terms, mode=mode, workspaces=selected, directory=directory, sort=sort)
        scope, search_id = self._scope(), _id(uuid.uuid4().hex)
        prior_payload = {}
        with self._db() as db:
            if previous_search_id:
                prior = db.execute('SELECT config,payload FROM searches WHERE chat=? AND id=? AND scope=?',
                                   (self.chat_id, previous_search_id, scope)).fetchone()
                if not prior or prior[0] != _json(config):
                    raise ValueError('Previous search must belong to this conversation, scope and query.')
                prior_payload = json.loads(prior[1])
        # A restart rotates independent work units, but never restores a traversal cursor.
        next_unit = prior_payload.get('next_work_unit')
        if next_unit and next_unit[0] in selected and next_unit[1] in terms:
            at = selected.index(next_unit[0])
            selected = selected[at:] + selected[:at]
            at = terms.index(next_unit[1])
            terms = terms[at:] + terms[:at]
        candidates, coverage, seen = [], [], set()
        calls, deduplicated, withheld = 0, 0, 0
        for key in selected:
            for term in terms:
                self._check()
                if calls >= max_calls or len(candidates) >= limit:
                    if coverage and coverage[-1]['status'] == 'not_started':
                        coverage[-1]['work_units'] += 1
                    else:
                        coverage.append({'status': 'not_started', 'work_units': 1})
                    continue
                cursor, offset = None, 0
                summary = {'workspace': key, 'term': term, 'status': 'not_started', 'calls': 0}
                coverage.append(summary)
                while calls < max_calls and len(candidates) < limit:
                    self._check()
                    # Escape glob syntax: filename mode treats user input as a literal fragment.
                    pattern = '*' + ''.join({'[': '[[]', '*': '[*]', '?': '[?]'}.get(c, c) for c in term) + '*'
                    if mode == 'topic':
                        name, options = 'search_local_files', dict(query=term, directory=directory, limit=20)
                    elif sort == 'recent':
                        name, options = 'rank_local_files', dict(sort_by='recent', pattern=pattern,
                                                               directory=directory, limit=20, offset=offset)
                    else:
                        name, options = 'find_local_files', dict(pattern=pattern, directory=directory, offset=offset)
                    if cursor:
                        options['cursor'] = cursor
                    scan_started_ns = time.time_ns()
                    response = json.loads(self.tools.execute(name, _json(dict(options, workspace=key))))
                    calls += 1
                    summary.update(calls=summary['calls'] + 1, status='partial')
                    for field in ('scanned_files', 'skipped_items', 'issue_count', 'scan_limited',
                                  'has_more', 'extraction_status', 'result_capped', 'phase'):
                        if field in response:
                            summary[field] = response[field]
                    if response.get('error'):
                        summary['status'] = 'error'
                        break
                    rows = response.get('matches' if mode == 'topic' else 'files', [])
                    dropped = False
                    for row in rows:
                        self._check()
                        try:
                            path = row['path']
                            fingerprint = self._fingerprint(key, path)
                            stamp = fingerprint.get('stat', [])
                            if len(stamp) >= 5 and stamp[4] > scan_started_ns:
                                # Never bind an earlier extracted snippet to a newly changed file.
                                raise ValueError('File changed during this scan; rerun the search.')
                            info = self.tools.workspaces[key].get_local_file_info(path)
                            observation = dict(workspace=key, path=path, fingerprint=fingerprint,
                                               kind='content_match' if mode == 'topic' else 'filename_candidate',
                                               location=str(row.get('location', 'filename'))[:300],
                                               offset=row.get('offset'), snippet=str(row.get('snippet', ''))[:700],
                                               recent_at=info['recent_at'], recent_basis=info['recent_basis'])
                            if mode == 'topic':
                                # Cross-file search supplies a match start, not an exact excerpt range.
                                observation['evidence_range'] = {
                                    'location': observation['location'], 'start': observation['offset'],
                                    'end': None, 'unit': 'characters_within_location'}
                            observation['id'] = _id(observation)
                            observation['provenance'] = {'tool': name, 'term': term}
                            if not self._valid(observation):
                                raise ValueError('File changed.')
                        except (KeyError, ValueError, OSError):
                            withheld += 1
                            dropped = True
                            continue
                        identity = observation['id']
                        with self._db() as db:
                            previous = previous_search_id and db.execute(
                                'SELECT 1 FROM search_results WHERE chat=? AND search=? AND observation=?',
                                (self.chat_id, previous_search_id, identity)).fetchone()
                        if identity in seen or previous:
                            deduplicated += 1
                            continue
                        if len(candidates) >= limit or len(_json(candidates + [observation]).encode()) > CANDIDATE_BYTES:
                            dropped = True
                            continue
                        seen.add(identity)
                        candidates.append(observation)
                    pending = bool(response.get('has_more') or response.get('resume_cursor'))
                    partial = (pending or dropped or response.get('scan_limited') or response.get('skipped_items')
                               or response.get('issue_count') or response.get('result_capped')
                               or response.get('extraction_status') == 'partial')
                    summary['status'] = 'partial' if partial else 'complete'
                    cursor = response.get('resume_cursor')
                    offset = response.get('next_offset') or 0
                    if not cursor or not pending or dropped:
                        break
                # Live cursors are intentionally neither exposed nor saved to disk.
                if cursor:
                    session = self.tools.workspaces[key]._sessions.pop(cursor, None)
                    if session and session.get('scan') is not None:
                        session['scan'].close()
        current = []
        for item in candidates:
            self._check()
            if self._valid(item):
                current.append(item)
            else:
                withheld += 1
        candidates = current
        if sort == 'recent':
            candidates.sort(key=lambda item: item['recent_at'] or '', reverse=True)
        scan_complete = not withheld and all(row['status'] == 'complete' for row in coverage)
        attempted = [row for row in coverage if row.get('calls')]
        next_unit = None
        if attempted and not scan_complete:
            last = attempted[-1]
            term_index = (terms.index(last['term']) + 1) % len(terms)
            workspace_index = (selected.index(last['workspace']) + (term_index == 0)) % len(selected)
            next_unit = [selected[workspace_index], terms[term_index]]
        result = dict(search_id=search_id, candidates=candidates, coverage=coverage,
                      scan_complete=scan_complete, next_work_unit=next_unit,
                      replay_stalled=bool(previous_search_id and not candidates and not scan_complete),
                      exhaustive=False, deduplicated=deduplicated, withheld=withheld,
                      notice='Coverage is limited to accessible supported extraction ranges; no OCR. '
                      'XLSX covers the first 50 columns. Filename matches are not content evidence. '
                      'Recent uses download date, then creation, then modification; returned candidates only. '
                      'Restart reruns the scan; pass previous_search_id to deduplicate, and increase max_calls '
                      'or narrow scope if the scan remains partial. A stalled replay cannot advance within the '
                      'same budget: narrow directory/query or increase max_calls (maximum 12). '
                      'Independent query/workspace units rotate on restart. Files up to 12 MiB have SHA-256 '
                      'plus stat fingerprints; larger filename candidates are explicitly stat_only.')
        while len(_json(result).encode()) > OUTPUT_BYTES and coverage:
            coverage.pop()
            result['coverage_omitted'] = result.get('coverage_omitted', 0) + 1
            result['scan_complete'] = False
        with self._db() as db:
            for item in candidates:
                db.execute('INSERT OR REPLACE INTO observations VALUES (?,?,?,?,?)',
                           (self.chat_id, item['id'], scope, _json(item), time.time()))
                db.execute('INSERT OR IGNORE INTO search_results VALUES (?,?,?)',
                           (self.chat_id, search_id, item['id']))
            if previous_search_id:
                db.execute('INSERT OR IGNORE INTO search_results SELECT chat,?,observation FROM search_results '
                           'WHERE chat=? AND search=?', (search_id, self.chat_id, previous_search_id))
            db.execute('INSERT INTO searches VALUES (?,?,?,?,?,?)',
                       (self.chat_id, search_id, scope, _json(config),
                        _json({k: v for k, v in result.items() if k != 'candidates'}), time.time()))
        return result

    def read_research_notebook(self, offset=0, limit=20):
        if not self.validators['read_research_notebook'].is_valid(dict(offset=offset, limit=limit)):
            raise ValueError('Invalid notebook page.')
        self._check()
        scope = self._scope()
        with self._db() as db:
            rows = db.execute('SELECT payload FROM observations WHERE chat=? AND scope=? '
                              'ORDER BY created DESC,id LIMIT ? OFFSET ?',
                              (self.chat_id, scope, limit + 1, offset)).fetchall()
            searches = db.execute('SELECT payload FROM searches WHERE chat=? AND scope=? '
                                  'ORDER BY created DESC LIMIT 2', (self.chat_id, scope)).fetchall()
            notes = db.execute('SELECT payload FROM notes WHERE chat=? AND scope=?',
                               (self.chat_id, scope)).fetchone()
        observations, withheld, consumed = [], 0, 0
        for row in rows[:limit]:
            self._check()
            item = json.loads(row[0])
            if self._valid(item):
                if len(_json(observations + [item]).encode()) > CANDIDATE_BYTES:
                    if not observations:
                        # Older notebook versions could store a row larger than today's output budget.
                        withheld += 1
                        consumed += 1
                        continue
                    break
                observations.append(item)
            else:
                withheld += 1
            consumed += 1
        model_notes = json.loads(notes[0]) if notes else None
        if model_notes and any(not self._load_valid(identity, scope) for identity in model_notes['evidence_ids']):
            model_notes = {'status': 'withheld_stale_references', 'unverified': True}
        if model_notes and len(model_notes.get('text', '').encode()) > 4000:
            model_notes['text'] = model_notes['text'].encode()[:4000].decode('utf-8', errors='ignore')
            model_notes['truncated'] = True
        history = []
        for row in searches:
            record = json.loads(row[0])
            if len(_json(history + [record]).encode()) <= 4000:
                history.append(record)
        return dict(observations=observations, withheld=withheld,
                    next_offset=offset + consumed if len(rows) > consumed else None,
                    searches=history, searches_truncated=len(history) < len(searches), model_notes=model_notes,
                    notice='Search coverage is historical, not a current exhaustive inventory. '
                    'Stale, inaccessible or oversized observations are withheld. '
                    'Model notes are unverified, scope-bound interpretations, not source evidence.')

    def _load_valid(self, identity, scope):
        with self._db() as db:
            row = db.execute('SELECT payload FROM observations WHERE chat=? AND scope=? AND id=?',
                             (self.chat_id, scope, identity)).fetchone()
        return bool(row and self._valid(json.loads(row[0])))

    def update_research_notes(self, notes, evidence_ids):
        self._check()
        if not self.validators['update_research_notes'].is_valid(dict(notes=notes, evidence_ids=evidence_ids)):
            raise ValueError('Invalid model notes.')
        scope = self._scope()
        if any(not self._load_valid(identity, scope) for identity in evidence_ids):
            raise ValueError('Evidence reference is unavailable or stale.')
        payload = dict(text=notes, evidence_ids=evidence_ids, unverified=True, updated_at=time.time())
        with self._db() as db:
            db.execute('INSERT OR REPLACE INTO notes VALUES (?,?,?)', (self.chat_id, scope, _json(payload)))
        return {'ok': True, 'unverified': True}
