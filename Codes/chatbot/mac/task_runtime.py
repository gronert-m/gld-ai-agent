"""Durable task state, incremental events, cooperative cancellation and opt-in budgets."""
import copy
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import threading
import time


def now():
    return datetime.now(timezone.utc).isoformat()


class ChatGate:
    """Independent conversations share access; configuration changes require exclusivity."""
    def __init__(self):
        self.condition = threading.Condition()
        self.exclusive = False
        self.chats = set()

    def acquire(self, blocking=True):
        with self.condition:
            if not blocking and (self.exclusive or self.chats):
                return False
            self.condition.wait_for(lambda: not self.exclusive and not self.chats)
            self.exclusive = True
            return True

    def release(self):
        with self.condition:
            if not self.exclusive:
                raise RuntimeError('Configuration lock is not held.')
            self.exclusive = False
            self.condition.notify_all()

    def acquire_chat(self, key):
        with self.condition:
            if self.exclusive or key in self.chats:
                return False
            self.chats.add(key)
            return True

    def release_chat(self, key):
        with self.condition:
            self.chats.remove(key)
            self.condition.notify_all()

    def locked(self):
        with self.condition:
            return self.exclusive or bool(self.chats)

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()


class TaskStopped(RuntimeError):
    def __init__(self, message='Stopped. You can resume this task.', status='cancelled'):
        super().__init__(message)
        self.status = status


class RunControl:
    def __init__(self, data=None, save=lambda: None, cancel=None, prefix=''):
        self.data = data if data is not None else {}
        self.data.setdefault('counts', {'model_calls': 0, 'tool_calls': 0})
        self.data.setdefault('events', [])
        self.data.setdefault('sequence', 0)
        self.data.setdefault('checkpoint', {})
        self.data.setdefault('budgets', {})
        self.save = save
        self.cancel_event = cancel or threading.Event()
        self.condition = threading.Condition(threading.RLock())
        self.callbacks = set()
        self.started = time.monotonic()
        self.allowance_start = dict(self.data['counts'])
        self.wait_seconds = 0
        self.prefix = prefix
        self._last_saved_delta = 0

    @property
    def cancelled(self):
        return self.cancel_event.is_set()

    @property
    def streaming(self):
        return bool(self.data.get('id'))

    @property
    def checkpoint(self):
        return self.data['checkpoint']

    def check(self):
        if self.cancelled:
            raise TaskStopped()
        minutes = self.data['budgets'].get('minutes', 0)
        if minutes and time.monotonic() - self.started - self.wait_seconds >= minutes * 60:
            raise TaskStopped('Paused at your task time budget. Resume to continue.', 'paused')

    def before_model(self):
        self.check()
        with self.condition:
            self.data['counts']['model_calls'] += 1
        self.emit('model_start', {'label': self.prefix + 'Thinking'})

    def before_tool(self, name):
        self.check()
        with self.condition:
            maximum = self.data['budgets'].get('tool_calls', 0)
            if maximum and self.data['counts']['tool_calls'] - self.allowance_start['tool_calls'] >= maximum:
                raise TaskStopped('Paused at your tool-call budget. Resume to continue.', 'paused')
            self.data['counts']['tool_calls'] += 1
        self.emit('tool_start', {'name': name, 'label': self.prefix + name.replace('_', ' ')})

    def emit(self, kind, payload=None):
        with self.condition:
            payload = payload or {}
            if kind == 'model_start':
                self.data['partial_text'] = ''
            elif kind == 'delta':
                self.data['partial_text'] = self.data.get('partial_text', '') + payload.get('text', '')
            self.data['sequence'] += 1
            event = {'id': self.data['sequence'], 'type': kind, 'at': now(), **copy.deepcopy(payload)}
            self.data['events'].append(event)
            self.data['events'] = self.data['events'][-200:]
            self.data['updated_at'] = now()
            if kind != 'delta' or time.monotonic() - self._last_saved_delta >= .4:
                self.save()
                self._last_saved_delta = time.monotonic()
            self.condition.notify_all()

    def set_checkpoint(self, value):
        with self.condition:
            self.data['checkpoint'] = copy.deepcopy(value)
            self.save()

    def set_chat(self, chat_id):
        with self.condition:
            self.data['chat_id'] = chat_id
            self.save()

    def cancel(self):
        self.cancel_event.set()
        with self.condition:
            callbacks = list(self.callbacks)
        for callback in callbacks:
            try:
                callback()
            except Exception:
                pass
        self.emit('stopping', {'label': 'Stopping'})

    @contextmanager
    def abort_on_cancel(self, callback):
        with self.condition:
            self.callbacks.add(callback)
        try:
            self.check()
            yield
        finally:
            with self.condition:
                self.callbacks.discard(callback)

    def child(self, label):
        return ChildControl(self, label)

    def steer(self, text):
        with self.condition:
            if self.data.get('status') not in {'queued', 'running'} or self.checkpoint.get('completed_answer'):
                raise ValueError('Only an active task can receive steering.')
            if not isinstance(text, str) or not text.strip():
                raise ValueError('Enter a nonempty direction.')
            self.data.setdefault('steering_history', []).append(text)
            self.emit('steering_queued', {'label': 'New direction saved; applying at the next safe step'})

    def take_steering(self):
        with self.condition:
            return list(self.data.get('steering_history', [])[self.checkpoint.get('steering_count', 0):])


class ChildControl(RunControl):
    """Child research shares cancellation/budgets, but cannot replace the parent checkpoint."""
    def __init__(self, parent, label):
        super().__init__(cancel=parent.cancel_event, prefix=label + ': ')
        self.parent = parent

    def check(self):
        self.parent.check()

    @property
    def streaming(self):
        return self.parent.streaming

    def before_model(self):
        self.check()
        with self.parent.condition:
            self.parent.data['counts']['model_calls'] += 1
        self.emit('research_progress', {'label': self.prefix + 'thinking'})

    def before_tool(self, name):
        self.parent.before_tool(name)
        self.emit('research_progress', {'label': self.prefix + name.replace('_', ' ')})

    def emit(self, kind, payload=None):
        if kind != 'delta':
            self.parent.emit('research_progress', {'label': self.prefix + (payload or {}).get('label', kind)})

    def abort_on_cancel(self, callback):
        return self.parent.abort_on_cancel(callback)


class TaskStore:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.lock = threading.RLock()
        self.controls = {}
        self.waiting = {}
        # A restart is never permission to repeat an in-flight write.
        for path in self.directory.glob('*.json'):
            try:
                data = json.loads(path.read_text())
                if data['status'] in {'queued', 'running', 'stopping', 'waiting'}:
                    data.update(status='interrupted', notice='The app restarted. Review and resume when ready.')
                    self._write(data)
            except (OSError, ValueError, KeyError):
                continue

    def _write(self, data):
        target = self.directory / (data['id'] + '.json')
        temporary = target.with_suffix('.tmp')
        with open(temporary, 'w', opener=lambda p, f: os.open(p, f, 0o600)) as output:
            json.dump(data, output)
        temporary.replace(target)

    def _save_control(self, control):
        with self.lock:
            if self.controls.get(control.data['id']) is control:
                self._write(control.data)

    def read(self, key):
        if not isinstance(key, str) or not key or len(key) > 100 or not all(c.isalnum() or c in '-_' for c in key):
            raise ValueError('Invalid task ID.')
        with self.lock:
            if key in self.controls:
                control = self.controls[key]
                with control.condition:
                    return copy.deepcopy(control.data)
            path = self.directory / (key + '.json')
            if not path.is_file():
                raise ValueError('Task not found.')
            return json.loads(path.read_text())

    def public(self, data):
        return {k: copy.deepcopy(data.get(k)) for k in ('id', 'chat_id', 'status', 'notice', 'created_at',
                'updated_at', 'counts', 'sequence', 'events', 'partial_text', 'result', 'budgets', 'title')}

    def list(self):
        result = []
        for path in self.directory.glob('*.json'):
            try:
                data = self.read(path.stem)
                result.append({**{k: data.get(k) for k in ('id', 'chat_id', 'title', 'status', 'updated_at', 'notice')},
                               'gateway': data.get('config', {}).get('_gateway', 'foundry')})
            except (ValueError, OSError):
                continue
        return sorted(result, key=lambda d: d.get('updated_at') or '', reverse=True)

    @staticmethod
    def _lane(config):
        return config.get('_gateway', 'foundry'), config.get('chat_id')

    def submit(self, config, runner, budgets=None, resume=None, enqueue=False):
        with self.lock:
            occupied = any(self._lane(c.data['config']) == self._lane(config) and
                           (key != resume or c.data['status'] not in {'cancelled','paused','interrupted','failed'})
                           for key, c in self.controls.items())
            if occupied and not enqueue:
                raise ValueError('A task is already running in this conversation. Queue the message or use another conversation.')
            if resume:
                data = self.read(resume)
                if data['status'] not in {'cancelled', 'paused', 'interrupted', 'failed'}:
                    raise ValueError('This task cannot be resumed.')
                if (data.get('result') or {}).get('messages') and data['status'] == 'failed' and not data.get('checkpoint'):
                    raise ValueError('Start a new message for this failed request.')
                data['config'] = config
                data['budgets'] = budgets or {}
            else:
                data = {'id': secrets.token_urlsafe(18), 'created_at': now(), 'config': config,
                        'title': config['question'][:70], 'budgets': budgets or {}, 'chat_id': config.get('chat_id')}
            data.update(status='waiting' if occupied else 'queued', updated_at=now(),
                        notice='Waiting for the previous message in this conversation' if occupied else '', result=None)
            control = RunControl(data)
            # One lock order protects both snapshots and worker replacement.
            control.condition = threading.Condition(self.lock)
            control.save = lambda: self._save_control(control)
            self.controls[data['id']] = control
            control.save()
            if occupied:
                self.waiting[data['id']] = runner
            else:
                threading.Thread(target=self._run, args=(control, runner), daemon=True).start()
            return self.public(data)

    def _run(self, control, runner):
        try:
            control.data['status'] = 'running'
            control.emit('running', {'label': 'Working'})
            result = runner(control)
            if hasattr(result, 'body'):
                result = json.loads(result.body)
                control.data['status'] = 'failed'
                control.data['notice'] = result.get('detail', 'Request failed.')
            else:
                control.data['status'] = 'completed'
            control.data['result'] = result
        except TaskStopped as error:
            control.data.update(status=error.status, notice=str(error))
        except Exception as error:
            control.data.update(status='failed', notice=str(getattr(error, 'detail', '')) or
                                (str(error) if isinstance(error, (RuntimeError, ValueError)) else 'Task failed. Review the conversation before retrying.'))
        finally:
            control.emit('finished', {'status': control.data['status'], 'notice': control.data.get('notice', '')})
            with self.lock:
                if self.controls.get(control.data['id']) is not control:
                    return
                self.controls.pop(control.data['id'], None)
                waiting = [key for key in self.waiting if
                           self._lane(self.controls[key].data['config']) == self._lane(control.data['config'])]
                if waiting and control.data['status'] == 'completed':
                    key = waiting[0]
                    next_runner = self.waiting.pop(key)
                    next_control = self.controls[key]
                    next_control.data.update(status='queued', notice='')
                    next_control.started = time.monotonic()
                    next_control.save()
                    threading.Thread(target=self._run, args=(next_control, next_runner), daemon=True).start()
                elif waiting:
                    # Do not run follow-ups against a failed or interrupted predecessor.
                    for key in waiting:
                        queued = self.controls[key]
                        queued.data.update(status='interrupted', notice='Previous task stopped. Review and resume this queued message.')
                        queued.emit('finished', {'status':'interrupted'})
                        self.controls.pop(key, None)
                        self.waiting.pop(key, None)

    def cancel(self, key):
        with self.lock:
            control = self.controls.get(key)
            if control and control.data['status'] == 'waiting':
                self.waiting.pop(key, None)
                control.data.update(status='cancelled', notice='Removed from queue.')
                control.emit('finished', {'status':'cancelled'})
                self.controls.pop(key, None)
            if control and control.data['status'] in {'queued', 'running', 'stopping'}:
                control.data['status'] = 'stopping'
                control.cancel()
        return self.public(self.read(key))

    def events(self, key, after=0):
        while True:
            data = self.read(key)
            # A snapshot also repairs a reconnect that missed the bounded event buffer.
            yield 'data: ' + json.dumps({'type': 'snapshot', 'task': self.public(data)}) + '\n\n'
            after = data['sequence']
            if data['status'] not in {'queued', 'running', 'stopping', 'waiting'}:
                return
            control = self.controls.get(key)
            if control is None:
                return
            with control.condition:
                control.condition.wait_for(lambda: control.data['sequence'] > after, timeout=10)
            time.sleep(.05)
