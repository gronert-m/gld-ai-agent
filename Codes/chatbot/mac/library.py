"""Local-only document extraction and bounded SQLite full-text retrieval."""
import hashlib
import codecs
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import threading
import tempfile
import zipfile

# The rule of the files that hold row values, from the vendored GLD tools. The
# library indexes no file of approved values, so a search returns no value.
_VENDOR = str(Path(__file__).resolve().parent / 'vendor' / 'gld')
if _VENDOR not in sys.path:
    sys.path.append(_VENDOR)
import row_values_guard  # noqa: E402

SUPPORTED = {'.pdf', '.docx', '.pptx', '.xlsx', '.txt', '.md', '.csv'}
SKIP_DIRS = {'node_modules', '__pycache__', '.git', '.venv', '.local'}
# Compatibility for upload/execution callers outside the local file tools.
MAX_BYTES = 12 * 1024 * 1024
MAX_CHARS = 120000
TEXT_CHUNK_BYTES = 64 * 1024
RANGE_UNITS = 10
# Reject highly amplifying compressed members, not normally sized documents.
OFFICE_COMPRESSION_RATIO = 1000
OCR_RENDER_SIDE = 2400
OCR_TYPES = {'.png', '.jpg', '.jpeg', '.tif', '.tiff', '.bmp', '.webp'}


def range_options(start=1, count=1, byte_offset=0, sheet=1, column=1):
    if (type(start) is not int or start < 1
            or type(count) is not int or not 1 <= count <= RANGE_UNITS
            or type(byte_offset) is not int or byte_offset < 0
            or type(sheet) is not int or sheet < 1
            or type(column) is not int or not 1 <= column <= 16384):
        raise ValueError('Use positive start/sheet, count 1-10, nonnegative byte_offset, and column 1-16384.')
    return dict(start=start, count=count, byte_offset=byte_offset, sheet=sheet, column=column)


def _xml_paragraphs(archive, name, tag):
    """Stream Office XML without retaining already visited paragraphs/tables."""
    from lxml import etree
    with archive.open(name) as source:
        context = etree.iterparse(source, events=('start', 'end'), resolve_entities=False,
                                 no_network=True, load_dtd=False)
        inside = 0
        for event, element in context:
            if event == 'start':
                if element.tag == tag:
                    inside += 1
                continue
            if element.tag == tag:
                text = []
                for node in element.iter():
                    local = node.tag.rsplit('}', 1)[-1] if isinstance(node.tag, str) else ''
                    if local == 't':
                        text.append(node.text or '')
                    elif local in {'tab', 'br'}:
                        text.append('\t' if local == 'tab' else '\n')
                yield ''.join(text)
                inside -= 1
            if not inside:
                element.clear()
                parent = element.getparent()
                if parent is not None:
                    while element.getprevious() is not None:
                        del parent[0]


def validate_office_archive(archive):
    entries = archive.infolist()
    if len({item.filename for item in entries}) != len(entries):
        raise ValueError('Office archive has duplicate entries.')
    if any(item.file_size > max(1, item.compress_size) * OFFICE_COMPRESSION_RATIO for item in entries):
        raise ValueError('Office archive compression ratio exceeds the decompression safety budget.')


def _office_archive(source):
    archive = zipfile.ZipFile(source)
    try:
        validate_office_archive(archive)
    except Exception:
        archive.close()
        raise
    return archive


def extract_range(source, suffix, start=1, count=1, byte_offset=0, sheet=1, column=1):
    """Extract selected units from a seekable local file, never hash/read it all."""
    options = range_options(start, count, byte_offset, sheet, column)
    size = os.fstat(source.fileno()).st_size
    if suffix not in SUPPORTED:
        raise ValueError('Unsupported text format; images require explicit OCR.')
    if suffix not in {'.txt', '.md', '.csv'} and byte_offset:
        raise ValueError('byte_offset applies only to TXT, MD and CSV.')
    if suffix != '.xlsx' and sheet != 1:
        raise ValueError('sheet applies only to XLSX.')
    if suffix != '.xlsx' and column != 1:
        raise ValueError('column applies only to XLSX.')
    parts, used, truncated, following = [], 0, False, None

    def add(label, body):
        nonlocal used, truncated
        if len(label) > 200:
            raise ValueError('Document location label exceeds the 200-character limit.')
        body = body.replace('\x00', '')
        remaining = MAX_CHARS - used
        truncated |= len(body) > remaining
        body = body[:remaining]
        parts.append((label, body))
        used += len(body)

    def next_units(number, **extra):
        return {**options, 'start': number, **extra}

    if suffix in {'.txt', '.md', '.csv'}:
        if start != 1 or count != 1:
            raise ValueError('Text ranges use byte_offset, not start/count.')
        source.seek(byte_offset)
        raw = source.read(TEXT_CHUNK_BYTES)
        decoder = codecs.getincrementaldecoder('utf-8')('replace')
        body = decoder.decode(raw, final=byte_offset + len(raw) >= size)
        consumed = len(raw) - len(decoder.getstate()[0])
        if byte_offset == 0:
            body = body.removeprefix('\ufeff')
        add('text', body)
        if byte_offset + consumed < size:
            following = {**options, 'byte_offset': byte_offset + consumed}
    elif suffix == '.pdf':
        from pypdf import PdfReader
        reader = PdfReader(source)
        if reader.is_encrypted and not reader.decrypt(''):
            return {'status': 'password required', 'parts': [], 'next_range': None}
        total = len(reader.pages)
        for index in range(start - 1, min(start - 1 + count, total)):
            add(f'page {index + 1}', reader.pages[index].extract_text() or '')
        if start - 1 + count < total:
            following = next_units(start + count)
    elif suffix == '.docx':
        with _office_archive(source) as archive:
            for number, body in enumerate(_xml_paragraphs(archive, 'word/document.xml',
                    '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p'), 1):
                if number < start:
                    continue
                if number >= start + count:
                    following = next_units(number)
                    break
                add(f'paragraph {number}', body)
    elif suffix == '.pptx':
        import posixpath
        from lxml import etree
        with _office_archive(source) as archive:
            def xml(name):
                return etree.fromstring(archive.read(name), etree.XMLParser(
                    resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False))
            relationships = {node.get('Id'): node.get('Target') for node in
                             xml('ppt/_rels/presentation.xml.rels') if node.get('TargetMode') != 'External'}
            slides = xml('ppt/presentation.xml').findall(
                './/{http://schemas.openxmlformats.org/presentationml/2006/main}sldId')
            for index in range(start - 1, min(start - 1 + count, len(slides))):
                target = relationships[slides[index].get(
                    '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')]
                member = posixpath.normpath(posixpath.join('ppt', target)) if not target.startswith('/') else target[1:]
                if not member.startswith('ppt/slides/') or not member.endswith('.xml'):
                    raise ValueError('Invalid local slide relationship.')
                texts, length = [], 0
                for body in _xml_paragraphs(archive, member,
                        '{http://schemas.openxmlformats.org/drawingml/2006/main}p'):
                    texts.append(body[:MAX_CHARS + 1 - length])
                    length += len(texts[-1]) + 1
                    if length > MAX_CHARS:
                        truncated = True
                        break
                add(f'slide {index + 1}', '\n'.join(texts))
            if start - 1 + count < len(slides):
                following = next_units(start + count)
    elif suffix == '.xlsx':
        from openpyxl import load_workbook
        with _office_archive(source):
            pass
        source.seek(0)
        book = load_workbook(source, read_only=True, data_only=True, keep_links=False)
        try:
            if sheet <= len(book.worksheets):
                selected = book.worksheets[sheet - 1]
                # Ignore producer-supplied dimensions; stream only requested rows.
                selected.reset_dimensions()
                found_next = False
                more_columns = False
                for number, row in enumerate(selected.iter_rows(min_row=start, max_row=start + count,
                                                values_only=True), start):
                    if number == start + count:
                        found_next = True
                        break
                    more_columns |= len(row) > column + 49
                    values = row[column - 1:column + 49]
                    add(f'{selected.title}, row {number}', ' | '.join(str(v) if v is not None else '' for v in values))
                if more_columns and column + 50 <= 16384:
                    following = next_units(start, column=column + 50)
                elif found_next:
                    following = next_units(start + count, column=1)
                elif sheet < len(book.worksheets):
                    following = next_units(1, sheet=sheet + 1, column=1)
        finally:
            book.close()
    return {'status': 'partial (unit character limit)' if truncated else
            'read' if any(body.strip() for _, body in parts) else 'no extractable text (may need OCR)',
            'parts': parts, 'range': options, 'next_range': following,
            'truncated': truncated, 'column_limit': 50 if suffix == '.xlsx' else None}


def ocr_range(source, suffix, page=1, language='eng'):
    """Explicit local OCR of one PDF page or one image frame."""
    from PIL import Image
    if type(page) is not int or page < 1:
        raise ValueError('OCR page/frame must be a positive integer.')
    if (not isinstance(language, str) or not 1 <= len(language) <= 64
            or not all(c.isascii() and (c.isalnum() or c in '_+-') for c in language)
            or language.startswith('-')):
        raise ValueError('Use a short local Tesseract language name, such as eng or eng+spa.')
    tesseract = shutil.which('tesseract')
    renderer = shutil.which('pdftoppm') if suffix == '.pdf' else None
    if not tesseract or (suffix == '.pdf' and not renderer):
        raise ValueError('Local OCR requires tesseract and, for PDF, pdftoppm. No tools were installed.')
    if suffix != '.pdf' and suffix not in OCR_TYPES:
        raise ValueError('OCR supports PDF, PNG, JPEG, TIFF, BMP and WebP only.')
    with tempfile.TemporaryDirectory(prefix='folder-chat-ocr-') as folder:
        folder = Path(folder)
        raster = folder / 'page.png'
        processing = {'coverage': 'entire requested page', 'max_side': OCR_RENDER_SIDE}
        if suffix == '.pdf':
            from pypdf import PdfReader
            reader = PdfReader(source)
            if reader.is_encrypted and not reader.decrypt(''):
                raise ValueError('PDF password required.')
            total = len(reader.pages)
            if page > total:
                raise ValueError('PDF page not found.')
            source.seek(0)
            subprocess.run([renderer, '-f', str(page), '-l', str(page), '-singlefile', '-scale-to', str(OCR_RENDER_SIDE),
                            '-png', f'/dev/fd/{source.fileno()}', str(folder / 'page')],
                           pass_fds=(source.fileno(),), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           check=True)
        else:
            # This runs in the cancellable extraction worker. JPEG draft decoding
            # can shrink before allocation; other codecs may still decode a full frame.
            pixel_guard = Image.MAX_IMAGE_PIXELS
            Image.MAX_IMAGE_PIXELS = None
            try:
                with Image.open(source) as image:
                    total = getattr(image, 'n_frames', 1)
                    if page > total:
                        raise ValueError('Image frame not found.')
                    image.seek(page - 1)
                    original = image.size
                    image.draft('RGB', (OCR_RENDER_SIDE, OCR_RENDER_SIDE))
                    image.thumbnail((OCR_RENDER_SIDE, OCR_RENDER_SIDE), Image.Resampling.LANCZOS)
                    processing = {'coverage': 'entire requested frame', 'original_size': list(original),
                                  'ocr_size': list(image.size), 'resampled': image.size != original}
                    image.convert('RGB').save(raster)
            finally:
                Image.MAX_IMAGE_PIXELS = pixel_guard
        output = folder / 'recognized'
        subprocess.run([tesseract, str(raster), str(output), '-l', language],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        with output.with_suffix('.txt').open(encoding='utf-8', errors='replace') as handle:
            text = handle.read(MAX_CHARS + 1)
        truncated = len(text) > MAX_CHARS
        return {'status': 'partial (OCR character limit)' if truncated else 'OCR complete',
                'parts': [(f'page {page}' if suffix == '.pdf' else f'frame {page}', text[:MAX_CHARS])],
                'next_page': page + 1 if page < total else None, 'truncated': truncated,
                'engine': 'local tesseract', 'language': language, 'image_processing': processing}


def extract(path, emit=None):
    """Return a bounded preview, or emit all text incrementally for the local index."""
    path = Path(path)
    with path.open('rb') as source:
        digest = hashlib.file_digest(source, 'sha256').hexdigest()
    parts, count, truncated = [], 0, False

    def add(label, text):
        nonlocal count, truncated
        text = text.replace('\x00', '').strip()
        if emit is not None:
            for offset in range(0, len(text), MAX_CHARS):
                emit({'part': [label, text[offset:offset + MAX_CHARS]]})
            count += len(text)
            return
        if count + len(text) > MAX_CHARS:
            text = text[:max(0, MAX_CHARS - count)]
            truncated = True
        if text:
            parts.append((label, text))
            count += len(text)

    ext = path.suffix.lower()
    if ext in {'.docx', '.pptx', '.xlsx'}:
        with _office_archive(path):
            pass
    if ext == '.pdf':
        from pypdf import PdfReader
        reader = PdfReader(path)
        if reader.is_encrypted and not reader.decrypt(''):
            return {'status': 'password required', 'parts': []}
        for i, page in enumerate(reader.pages, 1):
            add(f'page {i}', page.extract_text() or '')
            if emit is None and count >= MAX_CHARS:
                truncated = True
                break
    elif ext == '.docx':
        from docx import Document
        doc = Document(path)
        add('document', '\n'.join(p.text for p in doc.paragraphs))
        for i, table in enumerate(doc.tables, 1):
            add(f'table {i}', '\n'.join(' | '.join(c.text for c in row.cells) for row in table.rows))
    elif ext == '.pptx':
        from pptx import Presentation
        presentation = Presentation(path)
        for i, slide in enumerate(presentation.slides, 1):
            texts = []
            for shape in slide.shapes:
                if shape.has_text_frame:
                    texts.append(shape.text)
                if shape.has_table:
                    texts.extend(' | '.join(c.text for c in r.cells) for r in shape.table.rows)
            add(f'slide {i}', '\n'.join(texts))
            if emit is None and count >= MAX_CHARS:
                truncated = True
                break
    elif ext == '.xlsx':
        from openpyxl import load_workbook
        book = load_workbook(path, read_only=True, data_only=True)
        try:
            for sheet in book:
                sheet.reset_dimensions()
                for n, row in enumerate(sheet.iter_rows(values_only=True), 1):
                    add(f'{sheet.title}, row {n}', ' | '.join(str(v) if v is not None else '' for v in row))
                    if emit is None and count >= MAX_CHARS:
                        truncated = True
                        break
                if truncated:
                    break
        finally:
            book.close()
    else:
        with path.open(encoding='utf-8-sig', errors='replace') as source:
            while text := source.read(MAX_CHARS + 1):
                add('text', text)
                if emit is None:
                    break
    status = 'partial (extraction limit)' if truncated else 'indexed'
    return {'status': status if count else 'no extractable text (may need OCR)', 'parts': parts, 'digest': digest}


class Library:
    def __init__(self, root, state, excluded):
        self.root = Path(root).expanduser().resolve()
        self.excluded = Path(excluded).resolve()
        self.db = Path(state) / 'library.sqlite3'
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.progress = {'running': False, 'processed': 0, 'message': 'Not indexed yet'}
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, stamp TEXT, status TEXT, digest TEXT)')
            db.execute('CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(path, label UNINDEXED, body, tokenize="unicode61")')
        os.chmod(self.db, 0o600)

    def connect(self):
        db = sqlite3.connect(self.db, timeout=30)
        db.row_factory = sqlite3.Row
        return db

    def allowed(self, path):
        path = Path(path)
        try:
            resolved = path.resolve(strict=True)
            return (resolved.is_relative_to(self.root) and not resolved.is_relative_to(self.excluded)
                    and not path.is_symlink() and not any(p.startswith('.') for p in path.relative_to(self.root).parts)
                    and not row_values_guard.holds_row_values(path, resolved))
        except (OSError, ValueError):
            return False

    @staticmethod
    def stamp(path):
        s = path.stat()
        return f'{s.st_mtime_ns}:{s.st_size}:{s.st_ino}'

    def index(self):
        if not self.lock.acquire(blocking=False):
            return
        self.stop.clear()
        self.progress = {'running': True, 'processed': 0, 'message': 'Reading local files'}
        seen, digests = set(), {}
        try:
            if not self.root.is_dir():
                raise FileNotFoundError('Folder unavailable')
            with self.connect() as db:
                for base, dirs, names in os.walk(self.root, followlinks=False):
                    dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and self.allowed(Path(base) / d))
                    for name in sorted(names):
                        if self.stop.is_set():
                            break
                        path = Path(base) / name
                        if path.suffix.lower() not in SUPPORTED or not self.allowed(path) or name.startswith('~$'):
                            continue
                        relative = str(path.relative_to(self.root))
                        seen.add(relative)
                        stamp = self.stamp(path)
                        old = db.execute('SELECT * FROM files WHERE path=?', (relative,)).fetchone()
                        # Revisit duplicates: their original copy might have been deleted.
                        if old and old['stamp'] == stamp and old['status'] in {'indexed', 'no extractable text (may need OCR)'}:
                            if old['digest']:
                                digests[old['digest']] = relative
                            continue
                        db.execute('DELETE FROM chunks WHERE path=?', (relative,))
                        try:
                            with tempfile.TemporaryFile(mode='w+t') as output:
                                process = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), '--index', str(path)],
                                                           stdout=output, stderr=subprocess.DEVNULL)
                                try:
                                    while process.poll() is None:
                                        if self.stop.wait(.05):
                                            raise InterruptedError('Indexing stopped.')
                                    if process.returncode or self.stamp(path) != stamp or not self.allowed(path):
                                        raise ValueError('File changed or extraction failed.')
                                    output.seek(0)
                                    data = {'status': 'could not read file', 'parts': []}
                                    for line in output:
                                        if self.stop.is_set():
                                            raise InterruptedError('Indexing stopped.')
                                        item = json.loads(line)
                                        if 'part' in item:
                                            label, content = item['part']
                                            for offset in range(0, len(content), 1600):
                                                db.execute('INSERT INTO chunks VALUES (?,?,?)',
                                                           (relative, label, content[offset:offset + 1800]))
                                        else:
                                            data = item
                                finally:
                                    if process.poll() is None:
                                        process.kill()
                                    process.wait()
                        except (subprocess.SubprocessError, ValueError, OSError):
                            data = {'status': 'could not read file', 'parts': []}
                        digest = data.get('digest', '')
                        if digest and digest in digests:
                            data = {'status': f'duplicate of {digests[digest]}', 'parts': []}
                        elif digest:
                            digests[digest] = relative
                        if data['status'] != 'indexed':
                            db.execute('DELETE FROM chunks WHERE path=?', (relative,))
                        db.execute('INSERT OR REPLACE INTO files VALUES (?,?,?,?)', (relative, stamp, data['status'], digest))
                        db.commit()
                        self.progress['processed'] = len(seen)
                    if self.stop.is_set():
                        break
                # Only a completed scan can identify entries that disappeared.
                for row in db.execute('SELECT path FROM files').fetchall():
                    if row['path'] not in seen and not self.stop.is_set():
                        db.execute('DELETE FROM chunks WHERE path=?', (row['path'],))
                        db.execute('DELETE FROM files WHERE path=?', (row['path'],))
                db.commit()
            self.progress['processed'] = len(seen)
            self.progress['message'] = ('Indexing stopped; refresh to continue' if self.stop.is_set() else
                                        'Local index up to date')
        except Exception:
            self.progress['message'] = 'Indexing stopped; check folder access and refresh'
        finally:
            self.progress['running'] = False
            self.lock.release()

    def search(self, query, limit=6):
        terms = list(dict.fromkeys(re.findall(r'\w+', query.lower())))[:30]
        stop = {'the', 'a', 'an', 'is', 'are', 'was', 'what', 'how', 'my', 'me', 'of', 'to', 'in', 'and', 'for', 'please', 'can', 'you', 'about', 'it', 'that', 'this'}
        terms = [t for t in terms if t not in stop]
        if not terms:
            return []
        expression = ' OR '.join('"' + t + '"' for t in terms)
        with self.connect() as db:
            rows = db.execute('SELECT c.rowid AS id, c.path, c.label, c.body, f.stamp FROM chunks c JOIN files f ON f.path=c.path WHERE chunks MATCH ? ORDER BY bm25(chunks) LIMIT 60', (expression,)).fetchall()
        results = []
        per_file = {}
        for row in rows:
            path = self.root / row['path']
            if not self.allowed(path):
                continue
            try:
                if self.stamp(path) != row['stamp']:
                    continue
            except OSError:
                continue
            if per_file.get(row['path'], 0) >= 3:
                continue
            per_file[row['path']] = per_file.get(row['path'], 0) + 1
            results.append({k: row[k] for k in ('id', 'path', 'label', 'body')})
            if len(results) >= limit:
                break
        return results

    def status(self):
        with self.connect() as db:
            counts = [dict(r) for r in db.execute('SELECT status, COUNT(*) AS count FROM files GROUP BY status')]
            chunks = db.execute('SELECT COUNT(*) FROM chunks').fetchone()[0]
        return {**self.progress, 'files': sum(r['count'] for r in counts), 'chunks': chunks, 'counts': counts}

    def files(self):
        with self.connect() as db:
            return [dict(r) for r in db.execute('SELECT path,status FROM files ORDER BY path')]


if __name__ == '__main__':
    try:
        if sys.argv[1] == '--local-range':
            fd, suffix, operation = int(sys.argv[2]), sys.argv[3], sys.argv[4]
            with os.fdopen(fd, 'rb') as source:
                info = os.fstat(source.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise ValueError('Only single-link regular files may be extracted.')
                function = ocr_range if operation == 'ocr' else extract_range
                result = function(source, suffix, **json.loads(sys.argv[5]))
        elif sys.argv[1] == '--index':
            result = extract(sys.argv[2], emit=lambda part: print(json.dumps(part), flush=True))
        else:
            result = extract(sys.argv[1])
        print(json.dumps(result))
    except Exception as error:
        print(json.dumps({'status': 'could not read file', 'parts': [],
                          'error': str(error)[:300]}))
