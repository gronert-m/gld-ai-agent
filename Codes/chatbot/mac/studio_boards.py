"""Schema Studio board files in one folder.

A board is the JSON text of the page export "board.json". The store reads and
writes only regular files with safe names directly in its folder. It refuses a
symbolic link, a name with a path part and a file above the size cap.
"""
from datetime import datetime, timezone
import errno
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import threading
from urllib.parse import unquote

NAME = re.compile(r'[a-z0-9][a-z0-9-]{0,62}\.json')
MAX_BYTES = 4194304
MAX_LIST = 200
NAME_CHARS = 200
FORMAT = 'schema-studio/board@'


class BoardError(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def check_name(name):
    if not isinstance(name, str) or not NAME.fullmatch(name) or unquote(name) != name:
        raise BoardError(400, 'Use a board file name with small letters, digits and hyphens, and the end .json.')
    return name


def iso(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def board_name(data):
    name = data.get('name') if isinstance(data, dict) else None
    return name.strip()[:NAME_CHARS] if isinstance(name, str) else ''


def check_board(body):
    """Give the parsed board. Raise BoardError for text that is not a board file."""
    if len(body) > MAX_BYTES:
        raise BoardError(413, 'The board file is larger than 4 MiB.')
    try:
        data = json.loads(body.decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        raise BoardError(400, 'The board file is not valid JSON.') from None
    if not isinstance(data, dict) or not isinstance(data.get('format'), str) or not data['format'].startswith(FORMAT):
        raise BoardError(400, 'The file is not a board file of Schema Studio.')
    return data


class BoardStore:
    def __init__(self, directory):
        self.given = Path(directory).expanduser().absolute()
        self.lock = threading.Lock()
        self.names = {}

    @property
    def directory(self):
        return self.given

    def ensure(self):
        """Make the folder with mode 0700 when it is missing. Refuse a folder that is a symbolic link."""
        if self.given.is_symlink():
            raise BoardError(409, 'The board folder is a symbolic link. Folder Chat does not use it.')
        if not self.given.exists():
            self.given.mkdir(parents=True, mode=0o700)
            os.chmod(self.given, 0o700)
        if self.given.is_symlink() or not self.given.is_dir():
            raise BoardError(409, 'The board folder is not a folder. Folder Chat does not use it.')
        return self.given

    def _open(self, name):
        path = self.ensure() / check_name(name)
        try:
            descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            raise BoardError(404, 'The board file does not exist.') from None
        except OSError as error:
            if error.errno == errno.ELOOP:
                raise BoardError(400, 'The board file is a symbolic link. Folder Chat does not open it.') from None
            raise BoardError(400, 'Folder Chat cannot open the board file.') from None
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            os.close(descriptor)
            raise BoardError(400, 'The board file is not a regular file.')
        return descriptor, info

    def read(self, name):
        descriptor, info = self._open(name)
        try:
            if info.st_size > MAX_BYTES:
                raise BoardError(413, 'The board file is larger than 4 MiB.')
            with os.fdopen(descriptor, 'rb', closefd=False) as source:
                data = source.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise BoardError(413, 'The board file is larger than 4 MiB.')
            return data
        finally:
            os.close(descriptor)

    def _name_of(self, name, info):
        key = (name, info.st_mtime_ns, info.st_size)
        with self.lock:
            if key in self.names:
                return self.names[key]
        try:
            text = self.read(name) if info.st_size <= MAX_BYTES else b''
            value = board_name(json.loads(text.decode('utf-8'))) if text else ''
        except (BoardError, UnicodeDecodeError, ValueError):
            value = ''
        with self.lock:
            if len(self.names) > 4 * MAX_LIST:
                self.names.clear()
            self.names[key] = value
        return value

    def list(self):
        folder = self.ensure()
        found = []
        with os.scandir(folder) as entries:
            for entry in entries:
                if not NAME.fullmatch(entry.name) or not entry.is_file(follow_symlinks=False):
                    continue
                info = entry.stat(follow_symlinks=False)
                found.append((info.st_mtime, entry.name, info))
        found.sort(key=lambda item: (-item[0], item[1]))
        return {'dir': str(folder), 'boards': [
            {'file': name, 'name': self._name_of(name, info), 'bytes': info.st_size, 'modified': iso(info.st_mtime)}
            for _, name, info in found[:MAX_LIST]]}

    def write(self, name, body):
        check_name(name)
        check_board(body)
        folder = self.ensure()
        target = folder / name
        try:
            info = os.lstat(target)
        except FileNotFoundError:
            info = None
        if info is not None and (stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode)):
            raise BoardError(400, 'The board file is a symbolic link or not a regular file. Folder Chat does not write it.')
        descriptor, temporary = tempfile.mkstemp(prefix='.board-', suffix='.tmp', dir=folder)
        try:
            with os.fdopen(descriptor, 'wb') as output:
                output.write(body)
                output.flush()
                os.fsync(output.fileno())
            os.chmod(temporary, 0o600)
            if Path(temporary).parent != folder:
                raise BoardError(400, 'Folder Chat writes only in the board folder.')
            os.replace(temporary, target)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        info = os.lstat(target)
        return {'file': name, 'bytes': info.st_size, 'modified': iso(info.st_mtime)}
