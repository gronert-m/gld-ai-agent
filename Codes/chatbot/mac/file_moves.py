"""No-overwrite file transfers with bounded memory and explicit partial outcomes."""
import ctypes
import errno
import hashlib
import os
from pathlib import Path
import secrets
import stat
import sys
import time

from gld_bridge import household_guard, row_values_guard
from task_runtime import TaskStopped


CHUNK_BYTES = 1024 * 1024


def _rename_no_replace(source_dir, source_name, target_dir, target_name):
    library = ctypes.CDLL(None, use_errno=True)
    if sys.platform == 'darwin':
        function = library.renameatx_np
        flag = 0x00000004  # RENAME_EXCL from macOS sys/stdio.h.
    elif sys.platform.startswith('linux') and hasattr(library, 'renameat2'):
        function = library.renameat2
        flag = 1  # RENAME_NOREPLACE.
    else:
        raise OSError('No-overwrite moves are unavailable on this operating system.')
    function.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    function.restype = ctypes.c_int
    if function(source_dir, os.fsencode(source_name), target_dir, os.fsencode(target_name), flag):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def _identity(info):
    return info.st_dev, info.st_ino


def _stamp(info):
    return {'exists': True, 'device': info.st_dev, 'inode': info.st_ino,
            'bytes': info.st_size, 'mtime_ns': info.st_mtime_ns,
            'ctime_ns': info.st_ctime_ns, 'mode': info.st_mode,
            'uid': info.st_uid, 'gid': info.st_gid, 'links': info.st_nlink}


def _check(*tools):
    for tool in tools:
        control = getattr(tool, 'task_control', None)
        if control is not None:
            control.check()
        checker = getattr(tool, 'move_scope_check', None)
        if checker is not None and checker() is not True:
            raise PermissionError('Folder access was revoked. Move stopped.')
        if tool.mode == 'read_only':
            raise PermissionError('Writes are disabled.')


def _denied(tool, relative):
    absolute = tool.root / relative
    blocked = tool.denied_absolute | {tool.root / p for p in tool.denied_paths}
    if any(absolute == p or absolute.is_relative_to(p) or p.is_relative_to(absolute) for p in blocked):
        raise PermissionError('A write involving this path was denied this turn; it cannot be retried.')


def _parent_plan(tool, relative):
    tool.scoped_path(relative)
    parents = [tool.root]
    for part in Path(relative).parts[:-1]:
        parents.append(parents[-1] / part)
    return [(str(p), _identity(p.stat()) if p.exists() else None) for p in parents]


def _parent_bound(tool, relative, fd):
    parent = tool.scoped_path(str(Path(relative).parent), allow_root=True)
    if _identity(parent.stat()) != _identity(os.fstat(fd)):
        raise ValueError('A parent folder changed during the move.')


def _assert_source(fd, directory, name, expected):
    info = os.fstat(fd)
    named = os.stat(name, dir_fd=directory, follow_symlinks=False)
    if _stamp(info) != expected or _stamp(named) != expected:
        raise ValueError('Source changed during the move; source was kept.')
    if household_guard.starts_with_header(os.pread(fd, household_guard.FIRST_BYTES, 0)):
        raise household_guard.Refused()
    # A copy of a file of approved values is known by its first line.
    if row_values_guard.starts_with_record(os.pread(fd, row_values_guard.FIRST_BYTES, 0)):
        raise row_values_guard.Refused()


def _copy_bytes(source, output, size, check):
    digest = hashlib.sha256()
    remaining = size
    while remaining:
        check()
        block = os.read(source, min(CHUNK_BYTES, remaining))
        if not block:
            raise ValueError('Source shortened during the move.')
        digest.update(block)
        remaining -= len(block)
        view = memoryview(block)
        while view:
            check()
            written = os.write(output, view)
            if written <= 0:
                raise OSError('Could not write destination data.')
            view = view[written:]
    if os.read(source, 1):
        raise ValueError('Source grew during the move.')
    os.fsync(output)
    os.lseek(output, 0, os.SEEK_SET)
    copied = hashlib.sha256()
    while True:
        check()
        block = os.read(output, CHUNK_BYTES)
        if not block:
            break
        copied.update(block)
    if digest.digest() != copied.digest():
        raise ValueError('Destination verification failed; source was kept.')
    return digest.hexdigest()


def _copy_metadata(source, output, info):
    # Retain extended attributes (including quarantine/tags) or keep the original.
    if sys.platform == 'darwin':
        function = ctypes.CDLL(None, use_errno=True).fcopyfile
        function.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
        function.restype = ctypes.c_int
        if function(source, output, None, 7):  # COPYFILE_METADATA: stat, ACL and xattrs, not data.
            code = ctypes.get_errno()
            raise OSError(code, os.strerror(code))
    elif hasattr(os, 'listxattr'):
        for name in os.listxattr(source):
            os.setxattr(output, name, os.getxattr(source, name))
    os.fchmod(output, stat.S_IMODE(info.st_mode) & 0o777)
    os.utime(output, ns=(info.st_atime_ns, info.st_mtime_ns))
    os.fsync(output)


def copy_file(source, path, target, destination):
    """Stage and verify a copy without loading the source into model/host memory."""
    _check(source, target)
    source_path = source.scoped_path(path)
    destination_path = target.scoped_path(destination, allow_root=True)
    if destination_path.is_dir():
        destination = str(Path(destination) / Path(path).name)
        destination_path = target.scoped_path(destination)
    if source_path == destination_path:
        raise ValueError('Source and destination are the same file.')
    for tool, relative in ((source, path), (target, destination)):
        _denied(tool, relative)
    if destination_path.exists():
        raise FileExistsError('Destination already exists. Copies never overwrite.')
    parents = _parent_plan(target, destination)
    modes = (source.mode, target.mode)
    action_id = secrets.token_hex(16)
    base = {'id': action_id, 'tool': 'copy_file', 'source': str(source_path),
            'destination': str(destination_path)}
    published = False
    with source.parent_fd(path) as (source_dir, source_name):
        fd = os.open(source_name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=source_dir)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError('Source must be a single-link regular file, not a folder or link.')
            expected = _stamp(info)
            _assert_source(fd, source_dir, source_name, expected)
            proposal = {'tool': 'copy_file', 'workspace': str(source.root),
                        'destination': str(destination_path),
                        'arguments': {'path': path, 'destination': destination,
                                      'destination_workspace': str(target.root)},
                        'files': {str(source_path): {**expected, 'fingerprint_kind': 'filesystem_metadata'},
                                  str(destination_path): {'exists': False}},
                        'diff': None, 'backup_required': False}
            source.record({**base, 'phase': 'proposed', 'bytes': info.st_size})
            if 'ask' in modes:
                started = time.monotonic()
                try:
                    approved = source.approvals is not None and source.approvals.request(proposal) is True
                finally:
                    source.approval_wait_seconds += time.monotonic() - started
                if not approved:
                    for tool, relative, absolute in ((source, path, source_path),
                                                    (target, destination, destination_path)):
                        tool.denied_paths.add(Path(relative))
                        tool.denied_absolute.add(absolute)
                    source.record({**base, 'phase': 'denied_or_expired'})
                    return {'ok': False, 'error': 'Copy denied or approval expired. Nothing changed.'}

            def check():
                _check(source, target)
                if (source.mode, target.mode) != modes:
                    raise ValueError('Write mode changed; request a fresh proposal.')
                _parent_bound(source, path, source_dir)
                for tool, relative in ((source, path), (target, destination)):
                    _denied(tool, relative)
                    tool.scoped_path(relative)

            check()
            if _parent_plan(target, destination) != parents:
                raise ValueError('Destination parent changed while awaiting approval.')
            _assert_source(fd, source_dir, source_name, expected)
            source.record({**base, 'phase': 'authorized'})
            with target.parent_fd(destination, create=True) as (target_dir, target_name):
                def bound_check():
                    check()
                    _parent_bound(target, destination, target_dir)

                bound_check()
                temporary = '.folder-chat-copy-' + secrets.token_hex(16)
                output = os.open(temporary, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                 0o600, dir_fd=target_dir)
                try:
                    digest = _copy_bytes(fd, output, info.st_size, bound_check)
                    _copy_metadata(fd, output, info)
                    bound_check()
                    _assert_source(fd, source_dir, source_name, expected)
                    copied = _stamp(os.fstat(output))
                    _rename_no_replace(target_dir, temporary, target_dir, target_name)
                    published = True
                    temporary = None
                    delivered = _stamp(os.stat(target_name, dir_fd=target_dir, follow_symlinks=False))
                    if ({k: v for k, v in copied.items() if k != 'ctime_ns'} !=
                            {k: v for k, v in delivered.items() if k != 'ctime_ns'}):
                        raise ValueError('Destination changed during publication.')
                    os.fsync(target_dir)
                finally:
                    os.close(output)
                    if temporary is not None:
                        os.unlink(temporary, dir_fd=target_dir)
            result = {'ok': True, 'path': destination, 'source_path': path,
                      'destination_root': str(target.root), 'bytes': info.st_size,
                      'method': 'streaming_copy', 'sha256': digest, 'backup': None,
                      'approval': 'ask' if 'ask' in modes else 'auto', 'action_id': action_id}
            source.record({**base, 'phase': 'completed', 'result': result})
            return result
        except Exception as error:
            try:
                source.record({**base, 'phase': 'interrupted' if isinstance(error, TaskStopped) else 'failed',
                               'error': type(error).__name__, 'destination_created': published,
                               'source_removed': False})
            except OSError:
                pass
            if isinstance(error, TaskStopped):
                raise
            if published:
                return {'ok': False, 'error': 'Destination was created; inspect both paths before retrying. ' + str(error),
                        'destination_created': True, 'source_removed': False,
                        'source': str(source_path), 'destination': str(destination_path), 'action_id': action_id}
            raise
        finally:
            os.close(fd)


def move_file(source, path, target, destination):
    _check(source, target)
    source_path = source.scoped_path(path)
    destination_path = target.scoped_path(destination, allow_root=True)
    if destination_path.is_dir():
        destination = str(Path(destination) / Path(path).name)
        destination_path = target.scoped_path(destination)
    if source_path == destination_path:
        raise ValueError('Source and destination are the same file.')
    for tool, relative in ((source, path), (target, destination)):
        _denied(tool, relative)
    if destination_path.exists():
        raise FileExistsError('Destination already exists. Moves never overwrite.')
    destination_parents = _parent_plan(target, destination)
    action_id = secrets.token_hex(16)
    base = {'id': action_id, 'tool': 'move_file', 'source': str(source_path),
            'destination': str(destination_path)}
    published = removed = False
    method = 'same_filesystem'
    digest = None
    with source.parent_fd(path) as (source_dir, source_name):
        fd = os.open(source_name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=source_dir)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError('Source must be a single-link regular file, not a folder or link.')
            expected = _stamp(info)
            _assert_source(fd, source_dir, source_name, expected)
            proposal = {'tool': 'move_file', 'workspace': str(source.root),
                        'destination': str(destination_path),
                        'arguments': {'path': path, 'destination': destination,
                                      'destination_workspace': str(target.root)},
                        'files': {str(source_path): {**expected, 'fingerprint_kind': 'filesystem_metadata'},
                                  str(destination_path): {'exists': False}},
                        'diff': None, 'backup_required': False}
            source.record({**base, 'phase': 'proposed', 'bytes': info.st_size})
            if source.mode == 'ask' or target.mode == 'ask':
                start = time.monotonic()
                try:
                    approved = source.approvals is not None and source.approvals.request(proposal)
                finally:
                    source.approval_wait_seconds += time.monotonic() - start
                if not approved:
                    for tool, relative, absolute in ((source, path, source_path),
                                                    (target, destination, destination_path)):
                        tool.denied_paths.add(Path(relative))
                        tool.denied_absolute.add(absolute)
                    source.record({**base, 'phase': 'denied_or_expired'})
                    return {'ok': False, 'error': 'Move denied or approval expired. Nothing changed.'}
            _check(source, target)
            _parent_bound(source, path, source_dir)
            if _parent_plan(target, destination) != destination_parents:
                raise ValueError('Destination parent changed while awaiting approval.')
            _assert_source(fd, source_dir, source_name, expected)
            source.scoped_path(path)
            target.scoped_path(destination)
            source.record({**base, 'phase': 'authorized'})
            with target.parent_fd(destination, create=True) as (target_dir, target_name):
                def check():
                    _check(source, target)
                    _parent_bound(source, path, source_dir)
                    _parent_bound(target, destination, target_dir)

                check()
                _assert_source(fd, source_dir, source_name, expected)
                try:
                    _rename_no_replace(source_dir, source_name, target_dir, target_name)
                    published = removed = True
                    if _identity(os.stat(target_name, dir_fd=target_dir, follow_symlinks=False)) != _identity(info):
                        raise ValueError('Source changed during publication. Inspect the destination.')
                except OSError as error:
                    if error.errno != errno.EXDEV or published:
                        raise
                    method = 'cross_filesystem'
                    temporary = '.folder-chat-move-' + secrets.token_hex(16)
                    output = os.open(temporary, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                     0o600, dir_fd=target_dir)
                    try:
                        digest = _copy_bytes(fd, output, info.st_size, check)
                        _copy_metadata(fd, output, info)
                        check()
                        _assert_source(fd, source_dir, source_name, expected)
                        target.scoped_path(destination)
                        copied = _stamp(os.fstat(output))
                        _rename_no_replace(target_dir, temporary, target_dir, target_name)
                        published = True
                        temporary = None
                        delivered = _stamp(os.stat(target_name, dir_fd=target_dir, follow_symlinks=False))
                        if ({k: v for k, v in copied.items() if k != 'ctime_ns'} !=
                                {k: v for k, v in delivered.items() if k != 'ctime_ns'}):
                            raise ValueError('Destination changed during publication.')
                        os.fsync(target_dir)
                        source.record({**base, 'phase': 'destination_created', 'method': method})
                        check()
                        _assert_source(fd, source_dir, source_name, expected)
                        if _stamp(os.stat(target_name, dir_fd=target_dir, follow_symlinks=False)) != delivered:
                            raise ValueError('Destination changed; source was kept.')
                        os.unlink(source_name, dir_fd=source_dir)
                        removed = True
                    finally:
                        os.close(output)
                        if temporary is not None:
                            os.unlink(temporary, dir_fd=target_dir)
                os.fsync(target_dir)
                os.fsync(source_dir)
            result = {'ok': True, 'path': destination, 'source_path': path,
                      'destination_root': str(target.root), 'bytes': info.st_size,
                      'method': method, 'sha256': digest, 'backup': None,
                      'approval': 'ask' if 'ask' in {source.mode, target.mode} else 'auto',
                      'action_id': action_id}
            source.record({**base, 'phase': 'completed', 'result': result})
            return result
        except Exception as error:
            try:
                source.record({**base, 'phase': 'interrupted' if isinstance(error, TaskStopped) else 'failed',
                               'error': type(error).__name__, 'destination_created': published,
                               'source_removed': removed})
            except OSError:
                # A full disk must not hide an already committed filesystem change.
                pass
            if isinstance(error, TaskStopped):
                raise
            if published:
                return {'ok': False, 'error': 'Destination was created; inspect both paths before retrying. ' + str(error),
                        'destination_created': True, 'source_removed': removed,
                        'source': str(source_path), 'destination': str(destination_path), 'action_id': action_id}
            raise
        finally:
            os.close(fd)
