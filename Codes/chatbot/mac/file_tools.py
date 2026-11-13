"""Small, read-only local tools. No shell execution or persistent text index."""
import fnmatch
import ctypes
from contextlib import contextmanager, ExitStack
from functools import wraps
import heapq
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import plistlib
import secrets
import signal
import stat
import subprocess
import sys
import tempfile
import time

from library import (MAX_CHARS, OCR_TYPES, SKIP_DIRS,
                     SUPPORTED, range_options)

SCAN_SECONDS = 20
SCAN_FILES = 100000
SEARCH_SECONDS = 10
SEARCH_ENTRIES = 2000
SEARCH_CHUNKS = 25
SEARCH_MATCH_BYTES = 12 * 1024
SEARCH_ISSUE_BYTES = 4 * 1024
CURSOR_SECONDS = 600
SORT_BATCH = 512
WORKER_OUTPUT_BYTES = 2 * 1024 * 1024


class _Cancelled(Exception):
    def __init__(self, cause):
        super().__init__(str(cause))
        self.status = getattr(cause, 'status', 'cancelled')


def cancellable(function):
    @wraps(function)
    def wrapped(self, *args, **kwargs):
        self._active_cursor = None
        self._delivery = []
        try:
            return function(self, *args, **kwargs)
        except _Cancelled as error:
            return {'cancelled': True, 'resume_cursor': self._active_cursor,
                    'status': error.status, 'message': str(error),
                    'matches': self._delivery, 'files': [], 'has_more': True, 'scan_limited': True,
                    'cursor_policy': self._cursor_policy(),
                    'note': 'Resume with the same filters and latest cursor on this instance. '
                            'Task/app restart recreates tools and INVALIDATES cursors: restart the scan without cursor. '
                            'For a read/OCR range, retry that range.'}
    return wrapped

# macOS Python does not expose os.getxattr. Use its fixed six-argument libc API.
DARWIN_GETXATTR = None
if sys.platform == 'darwin':
    DARWIN_GETXATTR = ctypes.CDLL(None).getxattr
    DARWIN_GETXATTR.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p,
                              ctypes.c_size_t, ctypes.c_uint32, ctypes.c_int]
    DARWIN_GETXATTR.restype = ctypes.c_ssize_t


def download_attribute(path):
    name = 'com.apple.metadata:kMDItemDownloadedDate'
    if hasattr(os, 'getxattr'):
        return os.getxattr(path, name, follow_symlinks=False)
    if DARWIN_GETXATTR is not None:
        buffer = ctypes.create_string_buffer(65536)
        length = DARWIN_GETXATTR(os.fsencode(path), name.encode(), buffer, len(buffer), 0, 1)
        return buffer.raw[:length] if length >= 0 else b''
    return b''


def timestamp(value):
    if value is None:
        return None
    try:
        return datetime.fromtimestamp(value, timezone.utc).isoformat()
    except (OSError, ValueError, OverflowError):
        return None


def download_date(path):
    """Read only the download timestamp attribute, not URLs or browser history."""
    try:
        raw = download_attribute(path)
        if not raw or len(raw) > 65536:
            return None
        values = plistlib.loads(raw)
        values = values if isinstance(values, list) else [values]
        dates = [d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)
                 for d in values if isinstance(d, datetime)]
        return max(dates).isoformat() if dates else None
    except (OSError, ValueError, TypeError, OverflowError):
        return None


def definition(name, description, properties, required):
    return {'type': 'function', 'name': name, 'description': description, 'strict': False,
            'parameters': {'type': 'object', 'properties': properties, 'required': required, 'additionalProperties': False}}


CURSOR_SCHEMA = {'type': 'string', 'maxLength': 64,
                 'description': 'Latest single-use resume_cursor from this tool instance. Repeat original filters. Expires after 10 idle minutes. Task/app restart invalidates cursors: restart without cursor.'}
RANGE_SCHEMA = {
    'start': {'type': 'integer', 'minimum': 1,
              'description': 'First page (PDF), slide (PPTX), paragraph including tables (DOCX), or row (XLSX). Default 1.'},
    'count': {'type': 'integer', 'minimum': 1, 'maximum': 10, 'description': 'Units to extract, default 1.'},
    'byte_offset': {'type': 'integer', 'minimum': 0,
                    'description': 'TXT/MD/CSV byte position; reads at most 64 KiB. Default 0.'},
    'sheet': {'type': 'integer', 'minimum': 1,
              'description': 'One-based XLSX sheet, default 1. Reads at most 50 columns.'},
    'column': {'type': 'integer', 'minimum': 1, 'maximum': 16384,
               'description': 'First XLSX column, default 1. Follow next_range for remaining column windows.'},
}


TOOLS = [
    definition('search_indexed_files', 'FIRST choice for document discovery on macOS: query local Spotlight contents, titles and names, without a recursive crawl. Supply topic synonyms with related_terms. Returns compact candidates sorted by modification date, not full contents. Verify with passages and metadata. Index may be incomplete; direct tools remain the fallback.',
               {'query': {'type': 'string', 'minLength': 1, 'maxLength': 200},
                'related_terms': {'type': 'array', 'items': {'type': 'string', 'minLength': 1, 'maxLength': 200}, 'maxItems': 4},
                'directory': {'type': 'string'}, 'mode': {'type': 'string', 'enum': ['topic', 'filename']},
                'extensions': {'type': 'array', 'items': {'type': 'string', 'enum': ['.pdf', '.docx', '.doc', '.pptx', '.xlsx', '.txt', '.md', '.rtf', '.pages']}, 'minItems': 1, 'maxItems': 12},
                'limit': {'type': 'integer', 'minimum': 1, 'maximum': 20},
                'offset': {'type': 'integer', 'minimum': 0}}, ['query']),
    definition('read_document_metadata', 'Read DOCX/XLSX/PPTX title, creator, last editor and saved dates without dumping body text. Metadata is untrusted and not proof of authorship; corroborate with passages.',
               {'path': {'type': 'string'}}, ['path']),
    definition('find_local_files', 'Find filenames recursively by case-insensitive glob. No content search. Results are sorted and paginated; follow resume_cursor for incomplete scans or next pages.',
               {'pattern': {'type': 'string'}, 'directory': {'type': 'string', 'description': 'Optional subfolder to search, relative to the workspace. Default . searches the whole workspace.'},
                'offset': {'type': 'integer', 'minimum': 0}, 'cursor': CURSOR_SCHEMA}, ['pattern']),
    definition('get_local_file_info', 'Get file/folder size and timestamps without extracting contents. Works for large files and all formats. bytes is logical file size, not folder contents. Dates are UTC; null means unavailable, not never downloaded.',
               {'path': {'type': 'string'}}, ['path']),
    definition('rank_local_files', 'Find largest, smallest, newest or oldest files across an allowed folder. Sorts the entire bounded scan BEFORE pagination, not just the first filename page. Use size descending for biggest; recent descending for newest (recorded download date, otherwise creation, otherwise modification). Use downloaded for only recorded download dates. Always disclose scan_limited, skipped items and recent_basis fallbacks. This is metadata only, with no 12 MB limit.',
               {'directory': {'type': 'string', 'description': 'Relative folder, default .'},
                'pattern': {'type': 'string', 'description': 'Case-insensitive filename/path glob, default *'},
                'recursive': {'type': 'boolean', 'description': 'Default true; false examines immediate files only'},
                'sort_by': {'type': 'string', 'enum': ['size', 'modified', 'created', 'downloaded', 'recent', 'name']},
                'order': {'type': 'string', 'enum': ['descending', 'ascending']},
                'limit': {'type': 'integer', 'minimum': 1, 'maximum': 50},
                'offset': {'type': 'integer', 'minimum': 0}, 'cursor': CURSOR_SCHEMA}, ['sort_by']),
    definition('search_local_file', 'Case-insensitive literal text search in one local document in bounded chunks. No regex or automatic OCR. Follow resume_cursor with the same arguments until has_more is false.',
               {'path': {'type': 'string'}, 'query': {'type': 'string', 'minLength': 1, 'maxLength': 200},
                'cursor': CURSOR_SCHEMA}, ['path', 'query']),
    definition('search_local_files', 'Cross-file literal content search, local only. Returns filenames, locations, snippets. No regex, OCR, index or uploads. Scans at most 2000 entries/25 document chunks per call; yields after 10 seconds between chunks. A single range can take longer and remains cancellable. Up to 50 matches within a 12 KiB match budget, plus 4 KiB diagnostics. Follow resume_cursor with the same filters. Files may change; skipped/partial files are reported. Traversal order is not alphabetical.',
               {'query': {'type': 'string', 'minLength': 1, 'maxLength': 200},
                'directory': {'type': 'string'}, 'pattern': {'type': 'string', 'maxLength': 200},
                'recursive': {'type': 'boolean'}, 'case_sensitive': {'type': 'boolean'},
                'limit': {'type': 'integer', 'minimum': 1, 'maximum': 50}, 'cursor': CURSOR_SCHEMA}, ['query']),
    definition('read_local_file', 'Read a bounded local document range without a total input-size cap, returning at most 6000 characters. Follow next_offset within this range, then next_range. PDF pages, PPTX slides, DOCX paragraphs, XLSX row/column windows, or 64 KiB text chunks. At most 10 units and 120000 extracted characters per range; archive/parser safety checks remain. No automatic OCR.',
               {'path': {'type': 'string'}, 'location': {'type': 'string'},
                'offset': {'type': 'integer', 'minimum': 0, 'maximum': 200000}, **RANGE_SCHEMA}, ['path']),
    definition('ocr_local_file', 'Explicit LOCAL OCR only, using installed tesseract and pdftoppm. One requested PDF page or image frame per call, no cloud/upload or total input-size cap. The entire frame/page is resampled to at most 2400 pixels per side; small text may lose detail. Cancellable with no fixed execution deadline. Follow next_offset for text, then next_page. OCR text may contain errors.',
               {'path': {'type': 'string'}, 'page': {'type': 'integer', 'minimum': 1},
                'language': {'type': 'string', 'minLength': 1, 'maxLength': 64},
                'offset': {'type': 'integer', 'minimum': 0, 'maximum': 200000}}, ['path']),
]


class FileTools:
    @cancellable
    def search_indexed_files(self, **arguments):
        from spotlight_tools import search_indexed_files
        return search_indexed_files(self, **arguments)

    def read_document_metadata(self, path):
        from spotlight_tools import read_document_metadata
        return read_document_metadata(self, path)

    def __init__(self, root, excluded, task_control=None):
        self.root = Path(root).resolve()
        self.excluded = Path(excluded).resolve()
        self.events = []
        self.protected = [self.excluded, Path.home() / 'Library']
        self.task_control = task_control
        self._sessions = {}
        self._root_identity = self._identity(self.root.stat())

    @staticmethod
    def _identity(info):
        return info.st_dev, info.st_ino

    @staticmethod
    def _stamp(info):
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns

    def _check(self):
        control = getattr(self, 'task_control', None)
        check = getattr(control, 'check', None)
        if callable(check):
            try:
                check()
            except Exception as error:
                raise _Cancelled(error) from error

    @staticmethod
    def _cursor_policy():
        return {'scope': 'tool_instance', 'restart_invalidates': True, 'single_use': True,
                'idle_ttl_seconds': CURSOR_SECONDS, 'max_active_scans': None,
                'restart_action': 'Restart scan without cursor after task/app restart; prior results may repeat.'}

    def _progress(self, label, force=False):
        emit = getattr(getattr(self, 'task_control', None), 'emit', None)
        now = time.monotonic()
        if callable(emit) and (force or now - getattr(self, '_last_progress', 0) >= 1):
            state = self._sessions.get(getattr(self, '_active_cursor', None), {})
            emit('tool_progress', {'label': label, 'scanned_files': state.get('seen', 0),
                                   'skipped_items': state.get('skipped', 0)})
            self._last_progress = now

    @contextmanager
    def _open_scoped(self, relative, directory=False):
        target = self.scoped_path(relative, allow_root=directory)
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            if self._identity(os.fstat(fd)) != self._root_identity:
                raise ValueError('Workspace folder changed; start a new tool instance.')
            parts = [] if relative == '.' else Path(relative).parts
            for index, part in enumerate(parts):
                flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                if directory or index < len(parts) - 1:
                    flags |= os.O_DIRECTORY
                new = os.open(part, flags, dir_fd=fd)
                os.close(fd)
                fd = new
            info = os.fstat(fd)
            if not directory and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1):
                raise ValueError('Only single-link regular files are allowed.')
            # Re-run subclass guards after opening, and verify that they checked this inode.
            target = self.scoped_path(relative, allow_root=directory)
            if self._stamp(info) != self._stamp(target.stat(follow_symlinks=False)):
                raise ValueError('File changed while opening; retry.')
            yield fd
        finally:
            os.close(fd)

    def _walk_entries(self, directory, recursive, state):
        stack = []

        def descend(relative):
            context = ExitStack()
            try:
                fd = context.enter_context(self._open_scoped(relative, directory=True))
                entries = context.enter_context(os.scandir(fd))
                stack.append((relative, self._identity(os.fstat(fd)), entries, context))
            except (ValueError, OSError):
                context.close()
                state['skipped'] += 1

        descend(directory)
        try:
            while stack:
                directory, identity, entries, context = stack[-1]
                try:
                    # A retained directory iterator must not outlive its allowed path.
                    current = self.scoped_path(directory, allow_root=True)
                    if self._identity(current.stat()) != identity:
                        raise ValueError('Directory changed during traversal.')
                    entry = next(entries)
                except (StopIteration, ValueError, OSError) as error:
                    if not isinstance(error, StopIteration):
                        state['skipped'] += 1
                    stack.pop()[3].close()
                    continue
                if entry.name.startswith(('.', '~$')):
                    yield None
                    continue
                relative = str(Path(directory) / entry.name)
                try:
                    path = self.scoped_path(relative)
                    is_dir = path.is_dir()
                except (ValueError, OSError):
                    state['skipped'] += 1
                    yield None
                    continue
                yield None if is_dir else relative
                if is_dir and recursive and entry.name not in SKIP_DIRS:
                    descend(relative)
        finally:
            for _, _, _, context in reversed(stack):
                context.close()

    def close(self):
        for state in self._sessions.values():
            state['scan'].close()
        self._sessions.clear()

    def _session(self, kind, config, cursor):
        now = time.monotonic()
        for token, state in list(self._sessions.items()):
            if now - state['used_at'] > CURSOR_SECONDS:
                state['scan'].close()
                del self._sessions[token]
        if cursor:
            if not isinstance(cursor, str) or len(cursor) > 64:
                raise ValueError('Invalid continuation cursor.')
            state = self._sessions.get(cursor)
            if state is None or state['kind'] != kind or state['config'] != config:
                raise ValueError('Cursor expired, already consumed, belongs to another instance, or arguments changed. '
                                 'Task/app restart invalidates instance-local cursors. Start a new scan without cursor; prior results may repeat.')
            # Rotate once per call so repeated, progressing pages are not mistaken
            # for identical tool requests by the task loop's no-progress guard.
            del self._sessions[cursor]
            cursor = secrets.token_hex(16)
            self._sessions[cursor] = state
        else:
            if cursor not in (None, ''):
                raise ValueError('Invalid continuation cursor.')
            cursor = secrets.token_hex(16)
            state = dict(kind=kind, config=config, seen=0, skipped=0, done=False, used_at=now)
            state['scan'] = self._walk_entries(config['directory'], config['recursive'], state)
            self._sessions[cursor] = state
        self.scoped_path(config['directory'], allow_root=True)
        state['used_at'] = now
        self._active_cursor = cursor
        self._progress('Scanning local files', force=True)
        return cursor, state

    @staticmethod
    def _matches_pattern(path, pattern):
        return (fnmatch.fnmatchcase(Path(path).name.casefold(), pattern.casefold())
                or fnmatch.fnmatchcase(path.casefold(), pattern.casefold()))

    def _validate_scan(self, directory, pattern, recursive):
        if not isinstance(pattern, str) or not 1 <= len(pattern) <= 200 or type(recursive) is not bool:
            raise ValueError('Use a short filename glob and a boolean recursive setting.')
        if not self.scoped_path(directory, allow_root=True).is_dir():
            raise ValueError('Choose an existing directory in this workspace.')

    def blocked(self, path):
        return any(path.is_relative_to(folder) for folder in self.protected)

    def safe_path(self, relative):
        real = self.scoped_path(relative)
        if not real.is_file():
            raise ValueError('Not a regular file.')
        return real

    def scoped_path(self, relative, allow_root=False):
        if self.root.is_symlink():
            raise ValueError('Workspace was replaced with a symbolic link.')
        if not isinstance(relative, str) or not relative or len(relative) > 2000:
            raise ValueError('A relative path inside an allowed workspace is required.')
        if allow_root and relative == '.':
            if self.blocked(self.root):
                raise ValueError('Protected folders are not accessible.')
            return self.root
        rel = Path(relative)
        if ('\\' in relative or ':' in relative or '\x00' in relative or rel.is_absolute()
                or any(p in {'', '.', '..'} or p.startswith('.') for p in relative.split('/'))):
            raise ValueError('Only non-hidden relative paths inside the workspace are allowed.')
        target = self.root
        for part in rel.parts:
            target = target / part
            if target.is_symlink():
                raise ValueError('Symbolic links are not allowed.')
        real = target.resolve()
        if not real.is_relative_to(self.root) or self.blocked(real):
            raise ValueError('File is outside the allowed scope.')
        if real.exists() and not (real.is_file() or real.is_dir()):
            raise ValueError('Special files are not allowed.')
        if real.is_file() and real.stat().st_nlink != 1:
            raise ValueError('Hard-linked files are not allowed.')
        return real

    def find_local_files(self, pattern, offset=0, directory='.', cursor=None):
        return self.rank_local_files('name', directory=directory, pattern=pattern,
                                     order='ascending', limit=40, offset=offset, cursor=cursor)

    def get_local_file_info(self, path):
        target = self.scoped_path(path, allow_root=True)
        info = target.stat(follow_symlinks=False)
        folder = stat.S_ISDIR(info.st_mode)
        if not folder and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1):
            raise ValueError('Only folders and single-link regular files are allowed.')
        modified = timestamp(info.st_mtime)
        # POSIX ctime is metadata-change time, not file creation time.
        created = timestamp(getattr(info, 'st_birthtime', None))
        downloaded = None if folder else download_date(target)
        recent, basis = ((downloaded, 'recorded_download') if downloaded else
                         (created, 'file_creation') if created else (modified, 'file_modification'))
        return {'path': path, 'kind': 'folder' if folder else 'file',
                'bytes': None if folder else info.st_size,
                'type': target.suffix.lower() if not folder else '',
                'text_readable_type': not folder and target.suffix.lower() in SUPPORTED,
                'modified_at': modified, 'created_at': created, 'downloaded_at': downloaded,
                'downloaded_at_source': 'macOS kMDItemDownloadedDate' if downloaded else None,
                'recent_at': recent, 'recent_basis': basis}

    @cancellable
    def rank_local_files(self, sort_by, directory='.', pattern='*', recursive=True,
                         order='descending', limit=10, offset=0, cursor=None):
        keys = {'size': 'bytes', 'modified': 'modified_at', 'created': 'created_at',
                'downloaded': 'downloaded_at', 'recent': 'recent_at', 'name': 'path'}
        if (not isinstance(sort_by, str) or sort_by not in keys or order not in ('ascending', 'descending')
                or type(recursive) is not bool or type(limit) is not int or not 1 <= limit <= 50
                or type(offset) is not int or offset < 0
                or not isinstance(pattern, str) or not 1 <= len(pattern) <= 200):
            raise ValueError('Use valid sort/order, a short glob, limit 1-50, and a nonnegative offset.')
        self._validate_scan(directory, pattern, recursive)
        config = dict(directory=directory, pattern=pattern, recursive=recursive, sort_by=sort_by, order=order)
        token, state = self._session('rank', config, cursor)
        state.setdefault('rows', [])
        state.setdefault('missing', 0)
        state.setdefault('capped', False)
        deadline = time.monotonic() + SCAN_SECONDS
        inspected, entries = 0, 0
        while (not state['done'] and inspected < SCAN_FILES and entries < max(2000, SCAN_FILES)
               and time.monotonic() < deadline):
            self._check()
            self._progress('Scanning local file metadata')
            try:
                relative = next(state['scan'])
            except StopIteration:
                state['done'] = True
                break
            entries += 1
            if relative is None:
                continue
            inspected += 1
            state['seen'] += 1
            if not self._matches_pattern(relative, pattern):
                continue
            try:
                row = self.get_local_file_info(relative)
            except (OSError, ValueError):
                state['skipped'] += 1
                continue
            if row['kind'] != 'file':
                continue
            if row[keys[sort_by]] is None:
                state['missing'] += 1
            else:
                state['rows'].append(row)
        # Sort bounded runs, then incrementally merge. Both phases retain progress.
        if state['done'] and not state.get('sorted'):
            state.setdefault('runs', [])
            state.setdefault('sort_position', 0)
            key = lambda row: row['path'].casefold() if sort_by == 'name' else row[keys[sort_by]]
            reverse = order == 'descending'
            while state['sort_position'] < len(state['rows']) and time.monotonic() < deadline:
                self._check()
                self._progress('Sorting local files')
                start = state['sort_position']
                run = state['rows'][start:start + SORT_BATCH]
                # Stable alphabetical ties even when the primary order is descending.
                run.sort(key=lambda row: row['path'].casefold())
                run.sort(key=key, reverse=reverse)
                state['runs'].append(run)
                state['sort_position'] += len(run)
            if state['sort_position'] == len(state['rows']):
                if 'merge' not in state:
                    # A second alphabetical tie sort after merging is unnecessary if
                    # the heap key orders ties consistently across all runs.
                    def merge_key(row):
                        name = row['path'].casefold()
                        tie = tuple(-ord(c) for c in name) + (1,) if reverse else name
                        return key(row), tie
                    state['merge'] = heapq.merge(*state['runs'], key=merge_key, reverse=reverse)
                    state['ordered'] = []
                while time.monotonic() < deadline:
                    self._check()
                    self._progress('Sorting local files')
                    try:
                        state['ordered'].append(next(state['merge']))
                    except StopIteration:
                        state['sorted'] = True
                        state.pop('merge')
                        state.pop('runs')
                        state['rows'] = state.pop('ordered')
                        break
        rows = state['rows']
        ready = state.get('sorted', False)
        selected = []
        if ready:
            for row in rows[offset:offset + limit]:
                self._check()
                try:
                    self.safe_path(row['path'])
                    selected.append(row)
                except (OSError, ValueError):
                    state['skipped'] += 1
        next_offset = offset + limit if ready and offset + limit < len(rows) else None
        pending = not ready
        self._progress('File ranking complete' if ready else 'File ranking partial; continuation available', force=True)
        if not pending and next_offset is None:
            self._sessions.pop(token)['scan'].close()
        return {'files': selected, 'sort_by': sort_by, 'order': order,
                'directory': directory, 'recursive': recursive, 'scanned_files': state['seen'],
                'ranked_files': len(rows), 'missing_sort_value': state['missing'],
                'skipped_items': state['skipped'], 'scan_limited': pending or state['capped'],
                'phase': 'complete' if ready else 'sorting' if state['done'] else 'scanning',
                'resume_cursor': token if pending or next_offset is not None else None,
                'cursor_policy': self._cursor_policy(),
                'has_more': pending or next_offset is not None, 'next_offset': next_offset,
                'scope_note': 'Ranks accessible, non-hidden files only. Excludes protected folders, links and skipped items. '
                              'Incomplete rankings are provisional; resume until phase is complete. '
                              'Sizes are logical bytes. Cursor metadata is a scan snapshot; live files may change.',
                'result_capped': state['capped'],
                'date_note': 'UTC timestamps. recent uses recorded download date when available, otherwise creation, '
                             'otherwise modification. Fallbacks are NOT proven download dates. '
                             'downloaded excludes files without recorded download metadata.'}

    def _worker(self, relative, operation, options, timeout=None):
        self._check()
        self._progress('Running local OCR' if operation == 'ocr' else 'Reading local document range')
        with self._open_scoped(relative) as fd:
            before = self._stamp(os.fstat(fd))
            # The parent owns scratch cleanup even if cancellation kills the worker.
            with (tempfile.TemporaryDirectory(prefix='folder-chat-worker-') as scratch,
                  tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors):
                command = [sys.executable, str(Path(__file__).with_name('library.py')), '--local-range',
                           str(fd), Path(relative).suffix.lower(), operation, json.dumps(options)]
                process = subprocess.Popen(command, pass_fds=(fd,), stdout=output, stderr=errors,
                                           start_new_session=True,
                                           env={**os.environ, 'TMPDIR': scratch, 'TMP': scratch, 'TEMP': scratch})
                deadline = time.monotonic() + timeout if timeout is not None else None
                terminated = False
                def terminate():
                    nonlocal terminated
                    if terminated:
                        return
                    terminated = True
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                cancellation = ExitStack()
                try:
                    abort = getattr(getattr(self, 'task_control', None), 'abort_on_cancel', None)
                    if callable(abort):
                        try:
                            cancellation.enter_context(abort(terminate))
                        except Exception:
                            self._check()
                            raise
                    while process.poll() is None:
                        self._check()
                        if deadline is not None and time.monotonic() >= deadline:
                            raise subprocess.TimeoutExpired(command[:3], timeout)
                        if max(os.fstat(output.fileno()).st_size, os.fstat(errors.fileno()).st_size) > WORKER_OUTPUT_BYTES:
                            raise ValueError('Local extraction output exceeds the 2 MiB limit.')
                        time.sleep(.05)
                    self._check()
                    if process.returncode:
                        raise ValueError('Local extraction process failed.')
                    output.seek(0)
                    raw = output.read(WORKER_OUTPUT_BYTES + 1)
                    if len(raw) > WORKER_OUTPUT_BYTES:
                        raise ValueError('Local extraction output exceeds the 2 MiB limit.')
                    result = json.loads(raw)
                    if result.get('error'):
                        raise ValueError(result['error'])
                    if (self._stamp(os.fstat(fd)) != before
                            or self._stamp(self.safe_path(relative).stat()) != before
                            or os.fstat(fd).st_nlink != 1):
                        raise ValueError('File changed during extraction; retry the range.')
                    return result
                finally:
                    # Kill the whole session, including pdftoppm/tesseract children.
                    cancellation.close()
                    terminate()
                    process.wait()

    def extract(self, relative, *, timeout=None, **options):
        options = range_options(**options)
        return self._worker(relative, 'read', options, timeout)

    @staticmethod
    def _literal_positions(text, query, sensitive, offset):
        if sensitive:
            position = text.find(query, offset)
            return (position, position + len(query)) if position >= 0 else None
        haystack, needle = text.casefold(), query.casefold()
        if len(haystack) == len(text):
            position = haystack.find(needle, offset)
            return (position, position + len(needle)) if position >= 0 else None
        # Casefold can expand characters (e.g. sharp-s); map back to source offsets.
        folded, indices = [], []
        for number, char in enumerate(text):
            value = char.casefold()
            folded.append(value)
            indices.extend([number] * len(value))
        haystack = ''.join(folded)
        start = 0
        while start < len(indices) and indices[start] < offset:
            start += 1
        position = haystack.find(needle, start)
        if position < 0:
            return None
        return indices[position], indices[position + len(needle) - 1] + 1

    @cancellable
    def search_local_files(self, query, directory='.', pattern='*', recursive=True,
                           case_sensitive=False, limit=10, cursor=None, *, _path=None):
        if (not isinstance(query, str) or not 1 <= len(query) <= 200
                or type(case_sensitive) is not bool or type(limit) is not int or not 1 <= limit <= 50):
            raise ValueError('Use a literal query of 1-200 characters, boolean case_sensitive, and limit 1-50.')
        self._validate_scan(directory, pattern, recursive)
        config = dict(query=query, directory=directory, pattern=pattern, recursive=recursive,
                      case_sensitive=case_sensitive, path=_path)
        token, state = self._session('search', config, cursor)
        if _path and 'single_started' not in state:
            state['scan'].close()
            state['scan'] = (path for path in [_path])
            state['single_started'] = True
        state.setdefault('issues', [])
        state.setdefault('issue_count', 0)
        state.setdefault('issue_bytes', 0)
        state.setdefault('current', None)
        matches = self._delivery
        chunks, entries, match_bytes = 0, 0, 0
        deadline = time.monotonic() + SEARCH_SECONDS

        def issue(path, reason):
            state['issue_count'] += 1
            diagnostic = {'path': path if len(path) <= 200 else path[:197] + '...',
                          'path_truncated': len(path) > 200, 'reason': reason[:200]}
            size = len(json.dumps(diagnostic, ensure_ascii=False).encode('utf-8'))
            if len(state['issues']) < 20 and state['issue_bytes'] + size <= SEARCH_ISSUE_BYTES:
                state['issues'].append(diagnostic)
                state['issue_bytes'] += size

        while len(matches) < limit and time.monotonic() < deadline:
            self._check()
            self._progress('Searching local content')
            current = state['current']
            if current is None:
                if state['done'] or entries >= SEARCH_ENTRIES:
                    break
                try:
                    relative = next(state['scan'])
                except StopIteration:
                    state['done'] = True
                    break
                entries += 1
                if relative is None:
                    continue
                state['seen'] += 1
                if not self._matches_pattern(relative, pattern):
                    continue
                if Path(relative).suffix.lower() not in SUPPORTED:
                    state['skipped'] += 1
                    continue
                try:
                    stamp = self._stamp(self.safe_path(relative).stat())
                except (ValueError, OSError):
                    state['skipped'] += 1
                    continue
                current = dict(path=relative, stamp=stamp, options=range_options(), data=None,
                               part=0, position=0, tail='', text_consumed=0, last_match_end=0)
                state['current'] = current
            relative = current['path']
            try:
                if self._stamp(self.safe_path(relative).stat()) != current['stamp']:
                    raise ValueError('File changed since the previous chunk; start a fresh search for this file.')
                if current['data'] is None:
                    if chunks >= SEARCH_CHUNKS:
                        break
                    chunks += 1
                    # Complete one bounded range before yielding; slow parsers remain cancellable.
                    data = self.extract(relative, **current['options'])
                    current.pop('timeouts', None)
                    if data.get('truncated') or data['status'] in {'password required', 'no extractable text (may need OCR)'}:
                        issue(relative, data['status'])
                    current['data'], current['part'], current['position'] = data, 0, 0
                    if Path(relative).suffix.lower() in {'.txt', '.md', '.csv'}:
                        body = data['parts'][0][1] if data['parts'] else ''
                        current['base'] = current['text_consumed'] - len(current['tail'])
                        current['previous_end'] = current['text_consumed']
                        current['text_consumed'] += len(body)
                        data['parts'] = [('text', current['tail'] + body)]
                        current['position'] = max(0, current['last_match_end'] - current['base'])
                        overlap = len(query if case_sensitive else query.casefold())
                        current['tail'] = (current['tail'] + body)[-overlap:]
                data = current['data']
                if current['part'] >= len(data['parts']):
                    if data.get('next_range'):
                        current['options'] = data['next_range']
                        current['data'] = None
                    else:
                        state['current'] = None
                    continue
                location, body = data['parts'][current['part']]
                hit = self._literal_positions(body, query, case_sensitive, current['position'])
                if hit is None:
                    current['part'] += 1
                    current['position'] = 0
                    continue
                start, end = hit
                base = current.get('base', 0)
                if location == 'text' and base + end <= current.get('previous_end', 0):
                    current['position'] = end
                    continue
                snippet = body[max(0, start - 160):end + 320]
                match = {'path': relative, 'location': location, 'offset': base + start,
                         'text': snippet, 'snippet': snippet}
                size = len(json.dumps(match, ensure_ascii=False).encode('utf-8'))
                if match_bytes + size > SEARCH_MATCH_BYTES:
                    if matches:
                        break  # Leave this match unconsumed for the next page.
                    while size > SEARCH_MATCH_BYTES:
                        if not snippet:
                            raise ValueError('Match location exceeds the bounded output budget.')
                        snippet = snippet[:len(snippet) // 2]
                        match.update(text=snippet, snippet=snippet, snippet_truncated=True)
                        size = len(json.dumps(match, ensure_ascii=False).encode('utf-8'))
                current['position'] = end
                current['last_match_end'] = base + end
                matches.append(match)
                match_bytes += size
            except subprocess.TimeoutExpired:
                current['timeouts'] = current.get('timeouts', 0) + 1
                if current['timeouts'] >= 2:
                    state['skipped'] += 1
                    state['current'] = None
                    issue(relative, 'Range timed out twice in the extractor; file skipped. Use read_local_file for a requested range.')
                else:
                    issue(relative, 'Range timed out; it remains pending for one retry. Resume or narrow the search.')
                break
            except (ValueError, OSError) as error:
                state['skipped'] += 1
                issue(relative, str(error)[:200])
                state['current'] = None
        pending = not state['done'] or state['current'] is not None
        self._progress('Content search partial; continuation available' if pending else 'Content scan finished', force=True)
        if not pending:
            self._sessions.pop(token)['scan'].close()
        return {'matches': matches, 'has_more': pending, 'more_matches': pending,
                'resume_cursor': token if pending else None, 'scan_limited': pending,
                'cursor_policy': self._cursor_policy(),
                'scanned_files': state['seen'], 'skipped_items': state['skipped'],
                'issues': list(state['issues']), 'issue_count': state['issue_count'],
                'extraction_status': 'partial' if pending or state['issue_count'] or state['skipped'] else 'complete',
                'scope_note': 'Live, accessible non-hidden files only; no automatic OCR. '
                              'Text offsets are characters; document offsets are within the labeled unit. '
                              'XLSX searches continue across column windows. File changes can require a new search.'}

    def search_local_file(self, path, query, cursor=None):
        self.safe_path(path)
        result = self.search_local_files(query, directory=str(Path(path).parent), cursor=cursor, _path=path)
        return {'path': path, **result}

    @staticmethod
    def _read_result(path, data, location, offset):
        parts = [(label, text) for label, text in data['parts']
                 if not location or label.casefold() == location.casefold()]
        text = '\n\n'.join(f'[{label}]\n{body}' for label, body in parts)
        return {'path': path, 'extraction_status': data['status'], 'location': location or 'document',
                'text': text[offset:offset + 6000], 'next_offset': offset + 6000 if len(text) > offset + 6000 else None,
                'location_found': bool(parts), 'range': data.get('range'), 'next_range': data.get('next_range'),
                'truncated': data.get('truncated', False), 'column_limit': data.get('column_limit')}

    @cancellable
    def read_local_file(self, path, location='', offset=0, start=1, count=1, byte_offset=0, sheet=1, column=1):
        if not isinstance(location, str) or len(location) > 200 or type(offset) is not int or not 0 <= offset <= 200000:
            raise ValueError('Invalid location or offset.')
        options = range_options(start, count, byte_offset, sheet, column)
        if location:
            prefix, _, number = location.lower().rpartition(' ')
            expected = {'.pdf': 'page', '.pptx': 'slide', '.docx': 'paragraph'}.get(Path(path).suffix.lower())
            if prefix == expected and number.isascii() and number.isdigit():
                options = range_options(int(number), 1, byte_offset, sheet, column)
        data = self.extract(path, **options)
        return self._read_result(path, data, location, offset)

    @cancellable
    def ocr_local_file(self, path, page=1, language='eng', offset=0):
        if type(offset) is not int or not 0 <= offset <= 200000:
            raise ValueError('Invalid OCR text offset.')
        data = self._worker(path, 'ocr', dict(page=page, language=language))
        return {**self._read_result(path, data, '', offset), 'next_page': data.get('next_page'),
                'engine': data['engine'], 'language': data['language'],
                'image_processing': data.get('image_processing'),
                'note': 'OCR is local and may contain recognition errors. Full-frame downsampling can lose small-text detail.'}

    def execute(self, name, arguments):
        functions = {tool['name']: getattr(self, tool['name']) for tool in TOOLS}
        try:
            if name not in functions:
                raise ValueError('Tool not allowed.')
            if len(arguments) > 5000:
                raise ValueError('Tool arguments too large.')
            args = json.loads(arguments)
            if not isinstance(args, dict):
                raise ValueError('Tool arguments must be an object.')
            result = functions[name](**args)
        except (ValueError, TypeError) as error:
            result = {'error': str(error)}
        except subprocess.TimeoutExpired:
            result = {'error': 'File extraction timed out.'}
        except Exception:
            result = {'error': 'File unavailable or unreadable.'}
        self.events.append({'tool': name, 'result': result})
        return json.dumps(result, ensure_ascii=False)
