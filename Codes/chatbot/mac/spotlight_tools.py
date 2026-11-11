"""Paginated local Spotlight discovery; index results never grant file access."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

from lxml import etree

EXTENSIONS = ('.pdf', '.docx', '.doc', '.pptx', '.xlsx', '.txt', '.md', '.rtf', '.pages')


def _literal(value):
    if (not isinstance(value, str) or not value.strip() or len(value) > 200
            or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        raise ValueError('Use a nonempty search term of at most 200 characters, without control characters.')
    return ''.join('\\' + c if c in '\\"*?' else c for c in value.strip())


def _query_paths(directory, expression, check):
    if sys.platform != 'darwin' or not Path('/usr/bin/mdfind').is_file():
        raise OSError('Spotlight is unavailable on this host.')
    check()
    with tempfile.TemporaryFile() as output:
        process = subprocess.Popen(['/usr/bin/mdfind', '-0', '-onlyin', str(directory), expression],
                                   stdout=output, stderr=subprocess.DEVNULL,
                                   env={'PATH': '/usr/bin:/bin', 'LANG': 'en_US.UTF-8'})
        try:
            while True:
                check()
                try:
                    process.wait(timeout=0.1)
                    if process.returncode:
                        raise OSError('Spotlight query failed.')
                    break
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()
        output.seek(0)
        paths, pending = [], b''
        while block := output.read(64 * 1024):
            check()
            parts = (pending + block).split(b'\0')
            pending = parts.pop()
            paths.extend(os.fsdecode(part) for part in parts if part)
        return paths, bool(pending)


def search_indexed_files(tool, query, related_terms=None, directory='.', mode='topic',
                         extensions=None, limit=12, offset=0):
    if (related_terms is not None and (not isinstance(related_terms, list) or len(related_terms) > 4)
            or not isinstance(mode, str) or mode not in {'topic', 'filename'}
            or type(limit) is not int or not 1 <= limit <= 20
            or type(offset) is not int or offset < 0):
        raise ValueError('Invalid indexed search options.')
    escaped = list(dict.fromkeys(_literal(term) for term in [query, *(related_terms or [])]))
    extensions = list(EXTENSIONS) if extensions is None else extensions
    if (not isinstance(extensions, list) or not 1 <= len(extensions) <= 12
            or any(not isinstance(e, str) or e not in EXTENSIONS for e in extensions)):
        raise ValueError('Use supported document extensions.')
    root = tool.scoped_path(directory, allow_root=True)
    if not root.is_dir():
        raise ValueError('Search directory must be an existing folder.')
    fields = ['kMDItemFSName'] if mode == 'filename' else ['kMDItemTextContent', 'kMDItemTitle', 'kMDItemFSName']
    terms_query = ' || '.join(f'{field} == "*{term}*"cd' for term in escaped for field in fields)
    types_query = ' || '.join(f'kMDItemFSName == "*{extension}"cd' for extension in extensions)
    expression = f'({terms_query}) && ({types_query})'
    tool._check()
    tool._progress('Searching Spotlight index', force=True)
    try:
        with tool._open_scoped(directory, directory=True):
            paths, partial = _query_paths(root, expression, tool._check)
    except OSError:
        return {'backend': 'spotlight', 'status': 'unavailable', 'files': [],
                'query_complete': False, 'index_complete': None, 'next_offset': None,
                'notice': 'Spotlight could not be queried. This is NOT evidence that no file exists. '
                          'Use targeted direct content search, starting with recent top-level documents.'}
    rows, seen, withheld = [], set(), 0
    for raw in paths:
        tool._check()
        try:
            path = Path(raw)
            if not path.is_absolute() or not path.is_relative_to(root):
                raise ValueError('Outside search directory.')
            relative = str(path.relative_to(tool.root))
            if relative in seen:
                continue
            seen.add(relative)
            if path.suffix.lower() not in extensions:
                continue
            with tool._open_scoped(relative) as fd:
                info = os.fstat(fd)
                rows.append({'path': relative, 'type': path.suffix.lower(), 'bytes': info.st_size,
                             'modified_at': datetime.fromtimestamp(info.st_mtime, timezone.utc).isoformat(),
                             'match_source': 'spotlight_index_unverified'})
        except (ValueError, OSError):
            withheld += 1
    rows.sort(key=lambda row: row['path'].casefold())
    rows.sort(key=lambda row: row['modified_at'], reverse=True)
    selected, size = [], 0
    for row in rows[offset:offset + limit]:
        cost = len(json.dumps(row, ensure_ascii=False).encode())
        if size + cost > 12000:
            break
        selected.append(row)
        size += cost
    next_offset = offset + len(selected) if offset + len(selected) < len(rows) else None
    return {'backend': 'spotlight', 'status': 'partial' if partial else 'ok', 'files': selected,
            'query_complete': not partial, 'index_complete': None, 'matched_accessible': len(rows),
            'withheld': withheld, 'next_offset': next_offset, 'order': 'modified_descending',
            'notice': 'Index candidates, not verified content matches. Read candidate passages and '
                      'read_document_metadata to confirm relevance/editor. Index completeness is UNKNOWN, '
                      'not a detected indexing failure. Index may be stale, incomplete, '
                      'disabled, or exclude files; zero hits is not proof of absence. Dates are live filesystem '
                      'modification times, not download dates. Pagination reruns the query; files may change. '
                      'Partial results are not globally ranked. If incomplete or unhelpful, broaden topic terms '
                      'or use targeted direct search; do not repeat an identical query indefinitely.'}


def read_document_metadata(tool, path):
    """Read bounded OOXML properties through existing descriptor-based scope guards."""
    if Path(path).suffix.lower() not in {'.docx', '.xlsx', '.pptx'}:
        raise ValueError('Metadata reader supports DOCX, XLSX, and PPTX.')
    tool._check()
    with tool._open_scoped(path) as fd:
        before = tool._stamp(os.fstat(fd))
        with os.fdopen(os.dup(fd), 'rb') as source, zipfile.ZipFile(source) as package:
            parts = [p for p in package.infolist() if p.filename == 'docProps/core.xml']
            if len(parts) != 1 or parts[0].file_size > 65536 or parts[0].flag_bits & 1:
                raise ValueError('Core properties are missing, ambiguous, encrypted, or oversized.')
            data = package.read(parts[0])
            root = etree.fromstring(data, etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True))
            if root.getroottree().docinfo.doctype:
                raise ValueError('Document type declarations are not supported.')
            allowed = {'title', 'subject', 'creator', 'lastModifiedBy', 'created', 'modified', 'revision'}
            properties = {etree.QName(child).localname: (child.text or '')[:500]
                          for child in root if isinstance(child.tag, str) and etree.QName(child).localname in allowed}
        tool._check()
        if before != tool._stamp(os.fstat(fd)) or before != tool._stamp(tool.scoped_path(path).stat()):
            raise ValueError('File changed during metadata read; retry.')
    return {'path': path, 'properties': properties,
            'notice': 'Document-supplied metadata; may be stale or edited. Corroborate with contents. Not proof of authorship.'}
