"""The Schema Studio page that Folder Chat serves at /studio.

The copy lives in studio/schema-studio.html. Each response gets a new script
nonce and a strict Content-Security-Policy. The marker meta tells the page that
Folder Chat serves it. The Google Fonts import goes, so the page makes no
request to a host that is not local.
"""
import re

TITLE = '<title>Schema Studio</title>'
MARKER = 'studio-host'
MAX_BYTES = 16 * 1024 * 1024
FONT_IMPORT = re.compile(r'^@import url\("https://fonts\.googleapis\.com/[^"]*"\);\n', re.M)
SCRIPT_LINE = re.compile(r'^<script>$', re.M)
HEAD = ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        '<meta name="studio-host" content="folder-chat"></head><body>\n')
TAIL = '\n</body></html>\n'
MISSING = 'Schema Studio is not installed. Run studio_refresh.py.'
DAMAGED = 'The Schema Studio copy is not valid. Run studio_refresh.py.'


def problems(text, size=None):
    """Give the reasons why a page source is not a Schema Studio page that Folder Chat can serve."""
    found = []
    if (len(text.encode('utf-8')) if size is None else size) > MAX_BYTES:
        found.append('The source is larger than 16 MiB.')
    if not text.startswith(TITLE):
        found.append('The source does not start with ' + TITLE + '.')
    if len(SCRIPT_LINE.findall(text)) != 1:
        found.append('The source does not have exactly one line <script>.')
    if MARKER not in text:
        found.append('The source does not hold the text studio-host.')
    return found


def document(source, nonce):
    if len(SCRIPT_LINE.findall(source)) != 1:
        raise ValueError(DAMAGED)
    body = FONT_IMPORT.sub('', source, count=1)
    body = SCRIPT_LINE.sub('<script nonce="%s">' % nonce, body, count=1)
    return HEAD + body + TAIL


def csp(nonce):
    return ("default-src 'self'; script-src 'nonce-%s'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; object-src 'none'; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'none'" % nonce)
