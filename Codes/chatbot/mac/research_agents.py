"""Read-only research and separate, opt-in scratch artifact helpers."""
import copy
import hashlib
import os
import secrets
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import json
import threading
from pathlib import Path

from file_tools import definition
from task_runtime import ChildControl, RunControl, TaskStopped


ARTIFACT_TASKS = definition('delegate_artifact_tasks',
    'Delegate independent scratch-only artifact tasks, scheduled as host capacity permits. Helpers cannot publish, write source files, '
    'or delegate. Reuse task IDs to retrieve results; uncertain tasks require coordinator review.', {
    'tasks': {'type': 'array', 'minItems': 1, 'items': {
        'type': 'object', 'additionalProperties': False,
        'properties': {'id': {'type': 'string', 'minLength': 1, 'maxLength': 80},
                       'question': {'type': 'string', 'minLength': 1}},
        'required': ['id', 'question']}}}, ['tasks'])


def _worker_count(max_workers):
    if max_workers is not None:
        if type(max_workers) is not int or max_workers <= 0:
            raise ValueError('max_workers must be a positive integer or None.')
        return max_workers
    count = (getattr(os, 'process_cpu_count', os.cpu_count)() or 1)
    if hasattr(os, 'sched_getaffinity'):
        count = min(count, len(os.sched_getaffinity(0)))
    try:
        count -= int(os.getloadavg()[0])
    except (AttributeError, OSError):
        pass
    return max(1, count)


def _scheduled(tasks, investigate, check, max_workers, prefix):
    """Keep only capacity-sized work in flight; unstarted tasks remain cancellable."""
    tasks = iter(enumerate(tasks))
    pending = {}
    with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix=prefix) as pool:
        def fill():
            while len(pending) < max_workers:
                try:
                    index, task = next(tasks)
                except StopIteration:
                    return
                check()
                pending[pool.submit(investigate, task)] = (index, task)

        try:
            fill()
            while pending:
                check()
                completed, _ = wait(pending, timeout=0.1, return_when=FIRST_COMPLETED)
                for future in completed:
                    index, task = pending.pop(future)
                    yield index, task, future
                fill()
        finally:
            for future in pending:
                future.cancel()


class _ArtifactControl(ChildControl):
    def __init__(self, parent, record):
        super().__init__(parent, 'Artifact helper')
        self.record = record
        self.data.update({k: parent.data[k] for k in ('id', 'owner_id', 'conversation_id')
                          if k in parent.data})

    def emit(self, kind, payload=None):
        payload = payload or {}
        if kind.startswith('execution_'):
            safe = {k: payload[k] for k in ('elapsed_seconds', 'wall_limit_seconds',
                    'scratch_bytes', 'peak_memory_bytes', 'status', 'job_id') if k in payload}
            with self.parent.condition:
                self.record['execution_progress'] = {'phase': kind, **safe}
                self.parent.emit('artifact_helper_progress', {
                    'helper_id': self.record['helper_id'], 'phase': kind, **safe})
        else:
            super().emit(kind, payload)


class _ArtifactHelperTools:
    """Capability allowlist, enforced at dispatch as well as in model schemas."""
    READ_TOOLS = frozenset({'search_indexed_files', 'read_document_metadata', 'list_workspaces', 'list_local_directory', 'find_local_files',
                           'get_local_file_info', 'rank_local_files', 'search_local_file',
                           'search_local_files', 'read_local_file', 'ocr_local_file'})

    def __init__(self, files, execution, control, progress, check):
        self.files, self.execution, self.control = files, execution, control
        self.progress = progress
        self.check = check
        self.events, self.schemas = [], []
        self.files_enabled = bool(files)
        self.approval_wait_seconds = 0
        self.routes = {}
        for group, allowed in ((files, self.READ_TOOLS), (execution, {'run_python', 'run_terminal'})):
            for schema in getattr(group, 'schemas', []):
                if schema['name'] in allowed:
                    self.schemas.append(copy.deepcopy(schema))
                    self.routes[schema['name']] = group

    def execute(self, name, arguments):
        self.control.check()
        self.check()
        if name not in self.routes:
            return json.dumps({'ok': False, 'status': 'denied', 'error': 'Helper capability unavailable.'})
        result = self.routes[name].execute(name, arguments)
        parsed = json.loads(result)
        # Persist artifact IDs immediately, even if the next model call fails.
        self.progress(parsed.get('artifacts', []))
        self.events.append({'tool': name, 'status': parsed.get('status')})
        return result


class ArtifactTaskAgents:
    """Separate, opt-in write-capable helper group; ResearchAgents is unchanged.

    Host API: ArtifactTaskAgents(provider_factory=..., files_factory=...,
      execution_factory=..., model=..., scopes=[{'id': ..., 'path': ...}],
      control=durable_parent, scope_check=...). Each factory takes keyword
    control, scopes, helper_id and MUST return a fresh independent instance.
    provider_factory takes only helper_id. files_factory returns read-only
    MultiWorkspaceTools (or None). execution_factory returns ExecutionTools
    with allow_publish=False and the conversation ArtifactStore. scope_check
    validates current ID AND path grants, and must raise/return False if revoked.
    Factories run on host threads, never inside a worker. They must not connect
    to external services unless independently authorized by the host.

    Parent RunControl.save must durably save data before returning. Helper
    records contain request hashes, bounded answers and artifact metadata, not
    prompts, raw tool evidence, exception strings or provider context. Protect
    these records with the same owner/conversation ACL as the artifact store.
    Running records are returned as uncertain after restart, never resubmitted.
    Coordinator uses its own publish_execution_artifact for exact approval;
    no helper has a publisher. Preserve coordinator denial restrictions as usual.
    Optional host-only max_workers controls concurrency, not total task count.
    Without it, each batch uses available CPU capacity and current host load;
    only that many requests are submitted at a time.
    """
    schemas = [ARTIFACT_TASKS]
    files_enabled = False
    approval_wait_seconds = 0

    def __init__(self, *, provider_factory, files_factory, execution_factory, model,
                 scopes, control, scope_check, max_workers=None):
        if not isinstance(control, RunControl) or not control.data.get('id'):
            raise ValueError('Artifact helpers require durable parent task control.')
        self.provider_factory, self.files_factory = provider_factory, files_factory
        self.execution_factory, self.model = execution_factory, model
        self.scopes, self.control, self.scope_check = copy.deepcopy(scopes), control, scope_check
        self.max_workers = max_workers
        _worker_count(max_workers)
        self.events = []

    def _check(self):
        self.control.check()
        if not self.scope_check(copy.deepcopy(self.scopes)):
            raise ValueError('Helper scopes are no longer authorized.')

    def _save(self, record, **updates):
        with self.control.condition:
            record.update(copy.deepcopy(updates))
            self.control.save()

    def _investigate(self, task):
        from local_execution import ExecutionTools
        from workspaces import MultiWorkspaceTools

        self._check()
        digest = hashlib.sha256(json.dumps([task['question'], self.scopes], sort_keys=True).encode()).hexdigest()
        with self.control.condition:
            records = self.control.data.setdefault('artifact_helpers', {})
            old = records.get(task['id'])
            if old is not None:
                if old['digest'] != digest:
                    return {'id': task['id'], 'status': 'conflict'}
                return {**copy.deepcopy(old), 'status': 'uncertain' if old['status'] == 'running' else old['status']}
            record = {'id': task['id'], 'helper_id': secrets.token_hex(16), 'digest': digest,
                      'status': 'running', 'artifacts': [], 'progress': 0}
            records[task['id']] = record
            self.control.save()
        child = _ArtifactControl(self.control, record)
        execution = files = provider = None
        try:
            kwargs = {'control': child, 'scopes': copy.deepcopy(self.scopes), 'helper_id': record['helper_id']}
            execution = self.execution_factory(**kwargs)
            if (not isinstance(execution, ExecutionTools) or not execution.available
                    or execution.allow_publish or execution.artifact_store is None
                    or execution.control is not child or execution.scopes != self.scopes):
                raise ValueError('Invalid isolated execution factory.')
            files = self.files_factory(**kwargs)
            if files is not None:
                if not isinstance(files, MultiWorkspaceTools):
                    raise ValueError('Expected scoped read-only files.')
                expected = {s['id']: Path(s['path']) for s in self.scopes}
                if set(files.workspaces) != set(expected) or any(
                        w.mode != 'read_only' or w.root != expected[key]
                        for key, w in files.workspaces.items()):
                    raise ValueError('File factory broadened helper access.')
                attach_control(files, child)

            def progress(artifacts):
                self._save(record, progress=record['progress'] + 1,
                           artifacts=record['artifacts'] + artifacts)
                self._check()

            helper_tools = _ArtifactHelperTools(files, execution, child, progress, self._check)
            provider = self.provider_factory(helper_id=record['helper_id'])
            self._check()
            answer = provider.chat(None, task['question'] + '\nCreate outputs only in controlled scratch. '
                'You cannot publish or change workspace files. Return artifact IDs and caveats.',
                helper_tools, lambda _: None, model=self.model, context_state={}, control=child)
            self._check()
            self._save(record, status='completed', answer=str(answer)[:16000])
        except TaskStopped as error:
            self._save(record, status=error.status)
        except Exception:
            self._save(record, status='failed', error='Helper failed; inspect recorded artifacts before retrying.')
        finally:
            # Cleanup must never mask durable results or close a shared provider.
            for resource in [execution, *getattr(files, 'workspaces', {}).values(), provider]:
                close = getattr(resource, 'close', None)
                if close:
                    try:
                        close()
                    except Exception:
                        pass
        return copy.deepcopy(record)

    def execute(self, name, arguments):
        from jsonschema import Draft202012Validator
        try:
            if name != 'delegate_artifact_tasks' or not isinstance(arguments, str):
                raise ValueError('Invalid artifact delegation.')
            args = json.loads(arguments)
            Draft202012Validator(ARTIFACT_TASKS['parameters']).validate(args)
            if len({t['id'] for t in args['tasks']}) != len(args['tasks']):
                raise ValueError('Helper IDs must be unique within a batch.')
            self._check()
            results = [None] * len(args['tasks'])
            workers = min(len(args['tasks']), _worker_count(self.max_workers))
            for index, _, future in _scheduled(args['tasks'], self._investigate, self._check,
                                               workers, 'artifact-helper'):
                results[index] = future.result()
            if not self.scope_check(copy.deepcopy(self.scopes)):
                raise ValueError('Helper scopes revoked before result delivery.')
            result = {'results': results, 'publication': 'coordinator_only'}
        except TaskStopped:
            raise
        except Exception:
            result = {'error': 'Artifact delegation rejected; check scopes, IDs and durable state.'}
        self.events.append({'tool': name, 'result': result})
        return json.dumps(result, ensure_ascii=False)


RESEARCH = definition('delegate_research', 'Run independent read-only research tasks, scheduled as host capacity permits. Helpers use the same selected folders and model, cannot write, execute code, delegate further, or expand access. Each returns an answer and source-tool evidence. Use for genuinely independent questions; verify the findings before editing.', {
    'tasks': {'type': 'array', 'minItems': 1, 'items': {
        'type': 'object', 'additionalProperties': False,
        'properties': {'name': {'type': 'string', 'minLength': 1, 'maxLength': 80},
                       'question': {'type': 'string', 'minLength': 1}},
        'required': ['name', 'question']}}}, ['tasks'])


def attach_control(tools, control):
    if tools is None:
        return
    tools.task_control = control
    for child in getattr(tools, 'groups', []):
        attach_control(child, control)
    for child in getattr(tools, 'workspaces', {}).values():
        attach_control(child, control)
    if getattr(tools, 'files', None) is not None:
        attach_control(tools.files, control)


def tool_nodes(tools):
    if tools is None:
        return
    yield tools
    for child in getattr(tools, 'groups', []):
        yield from tool_nodes(child)
    for child in getattr(tools, 'workspaces', {}).values():
        yield from tool_nodes(child)
    if getattr(tools, 'files', None) is not None:
        yield from tool_nodes(tools.files)


def tool_restrictions(tools):
    paths, cloud, execution = set(), set(), set()
    for node in tool_nodes(tools):
        paths.update(str(p) for p in getattr(node, 'denied_absolute', set()))
        if hasattr(node, 'root'):
            paths.update(str(node.root / p) for p in getattr(node, 'denied_paths', set()))
        cloud.update(getattr(node, 'denied', set()))
        execution.update(getattr(node, '_denied', set()))
    return {'paths': sorted(paths), 'cloud': sorted(cloud), 'execution': sorted(execution)}


def restore_restrictions(tools, saved):
    for node in tool_nodes(tools):
        if hasattr(node, 'denied_absolute'):
            node.denied_absolute.update(Path(p) for p in saved.get('paths', []))
        if hasattr(node, 'denied'):
            node.denied.update(saved.get('cloud', []))
        if hasattr(node, '_denied'):
            node._denied.update(saved.get('execution', []))


class ResearchAgents:
    schemas = [RESEARCH]
    files_enabled = False
    approval_wait_seconds = 0

    def __init__(self, provider, model, factory, control=None, *, max_workers=None):
        self.provider, self.model, self.factory = provider, model, factory
        self.control = control or RunControl()
        self.max_workers = max_workers
        _worker_count(max_workers)
        self.events = []

    def investigate(self, task):
        child = self.control.child(task['name'])
        child.check()
        provider = copy.copy(self.provider)
        provider.lock = threading.Lock()
        tools = self.factory()
        attach_control(tools, child)
        try:
            answer = provider.chat(None, task['question'] + '\nReturn findings with exact file/page citations. '
                'This is a read-only research assignment, not authorization to change files.', tools, lambda _: None,
                model=self.model, context_state={}, control=child)
            return {'name': task['name'], 'answer': answer, 'evidence': tools.events if tools else []}
        finally:
            if getattr(provider, 'claude', None) is not getattr(self.provider, 'claude', None) and provider.claude:
                provider.claude.close()

    def execute(self, name, arguments):
        from jsonschema import Draft202012Validator
        try:
            if name != 'delegate_research' or not isinstance(arguments, str):
                raise ValueError('Invalid research request.')
            args = json.loads(arguments)
            Draft202012Validator(RESEARCH['parameters']).validate(args)
            self.control.check()
            results = []
            workers = min(len(args['tasks']), _worker_count(self.max_workers))
            for _, task, future in _scheduled(args['tasks'], self.investigate, self.control.check,
                                              workers, 'research'):
                self.control.check()
                try:
                    results.append(future.result())
                except TaskStopped:
                    raise
                except Exception:
                    results.append({'name': task['name'], 'error': 'Research helper failed; do not infer missing findings.'})
            result = {'results': results, 'read_only': True, 'notice': 'Helper conclusions are not independent verification; check the cited evidence.'}
        except TaskStopped:
            raise
        except Exception as error:
            result = {'error': str(error)[:500]}
        self.events.append({'tool': name, 'result': result})
        return json.dumps(result, ensure_ascii=False)
