"""Copy the Schema Studio page into Folder Chat.

Run: .venv/bin/python -B studio_refresh.py [--source PATH] [--dest PATH]

The default source is ~/Downloads/schema-studio/schema-studio.html.
The default destination is studio/schema-studio.html in this folder. Run the
script again after each change to the page. The script refuses a source that
is not a regular file, is larger than 16 MiB, does not start with
<title>Schema Studio</title>, does not have exactly one line <script>, or does
not hold the text studio-host. It writes only the destination file, through a
temporary file in the same folder.
"""
import sys

if __name__ == '__main__':
    sys.dont_write_bytecode = True

import argparse
import hashlib
import os
from pathlib import Path
import stat
import tempfile

from studio_page import MAX_BYTES, problems

BASE = Path(__file__).resolve().parent
SOURCE = Path.home() / 'Downloads/schema-studio/schema-studio.html'
DEST = BASE / 'studio' / 'schema-studio.html'


def read_source(path):
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        raise ValueError('The source does not exist: %s' % path) from None
    if not stat.S_ISREG(info.st_mode):
        raise ValueError('The source is not a regular file: %s' % path)
    if info.st_size > MAX_BYTES:
        raise ValueError('The source is larger than 16 MiB.')
    with open(path, 'rb') as source:
        data = source.read(MAX_BYTES + 1)
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        raise ValueError('The source is not UTF-8 text.') from None
    found = problems(text, len(data))
    if found:
        raise ValueError(' '.join(found))
    return data


def copy_page(source, dest):
    data = read_source(Path(source))
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_symlink():
        raise ValueError('The destination is a symbolic link: %s' % dest)
    descriptor, temporary = tempfile.mkstemp(prefix='.studio-', suffix='.tmp', dir=dest.parent)
    try:
        with os.fdopen(descriptor, 'wb') as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.chmod(temporary, 0o644)
        os.replace(temporary, dest)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return len(data), hashlib.sha256(data).hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description='Copy the Schema Studio page into Folder Chat.')
    parser.add_argument('--source', default=str(SOURCE))
    parser.add_argument('--dest', default=str(DEST))
    args = parser.parse_args(argv)
    try:
        size, digest = copy_page(args.source, args.dest)
    except (ValueError, OSError) as error:
        print('Not copied. ' + str(error), file=sys.stderr)
        return 1
    print('Copied %s to %s.' % (args.source, args.dest))
    print('bytes: %d' % size)
    print('sha256: %s' % digest)
    return 0


if __name__ == '__main__':
    sys.exit(main())
