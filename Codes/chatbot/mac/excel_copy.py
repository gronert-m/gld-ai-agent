"""XLSX inspection/editing in an isolated worker, for personal OneDrive."""
import datetime
import json
import math
from pathlib import Path
import re
import sys
import warnings
import zipfile

from lxml import etree
from openpyxl import load_workbook
from openpyxl.utils.cell import range_boundaries
from openpyxl.workbook.properties import CalcProperties


def excel_bounds(address):
    if not isinstance(address, str) or not re.fullmatch(r'[A-Z]{1,3}[1-9][0-9]{0,6}(?::[A-Z]{1,3}[1-9][0-9]{0,6})?', address):
        raise ValueError('Use an explicit A1 range without a sheet prefix.')
    c1, r1, c2, r2 = range_boundaries(address)
    if c1 > c2 or r1 > r2 or c2 > 16384 or r2 > 1048576:
        raise ValueError('Range must fit Excel worksheet dimensions.')
    return c1, r1, c2, r2


class ArchiveValidator:
    """Inspect XML events without retaining decompressed worksheet trees."""

    def start(self, tag, attrs):
        local = etree.QName(tag).localname
        protected = (local == 'workbookProtection' and any(v not in {'0', 'false'} for v in attrs.values())) or (local == 'sheetProtection' and attrs.get('sheet') not in {None, '0', 'false'})
        if local in {'extLst', 'AlternateContent'} or protected:
            raise ValueError('Protected workbooks or extended Excel features are not supported by the personal editor.')
        if local == 'Relationship' and attrs.get('TargetMode') == 'External':
            raise ValueError('Workbooks with external relationships are read-only in this editor.')
        if local in {'c', 'dimension'}:
            address = attrs.get('r' if local == 'c' else 'ref')
            if address:
                excel_bounds(address)
        if local == 'row' and 'r' in attrs and not 1 <= int(attrs['r']) <= 1048576:
            raise ValueError('Row must fit Excel worksheet dimensions.')

    def end(self, tag):
        pass

    def data(self, value):
        pass

    def doctype(self, name, public_id, system_id):
        raise ValueError('Workbook XML declarations are not supported.')

    def close(self):
        pass


def inspect_archive(path):
    # Reject features that a general openpyxl round trip may silently discard.
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        allowed = re.compile(r'(\[Content_Types\]\.xml|_rels/\.rels|docProps/(app|core)\.xml|'
                             r'xl/(workbook|styles|sharedStrings)\.xml|xl/_rels/workbook\.xml\.rels|'
                             r'xl/theme/theme[0-9]+\.xml|xl/worksheets/sheet[0-9]+\.xml|'
                             r'xl/tables/table[0-9]+\.xml|xl/worksheets/_rels/sheet[0-9]+\.xml\.rels)')
        seen = set()
        for info in infos:
            if not allowed.fullmatch(info.filename) or info.flag_bits & 1 or info.filename in seen or (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError('This workbook contains unsupported features. The personal editor supports plain XLSX tables, not macros, charts, drawings, external links, or embedded objects.')
            seen.add(info.filename)
            parser = etree.XMLParser(target=ArchiveValidator(), resolve_entities=False, no_network=True)
            with archive.open(info) as source:
                for chunk in iter(lambda: source.read(64 * 1024), b''):
                    parser.feed(chunk)
            parser.close()


def serial(value):
    if isinstance(value, (datetime.datetime, datetime.date, datetime.time)):
        return value.isoformat()
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise ValueError('Unsupported cell value. This workbook needs Excel.')


def process(path, request, output=None):
    action = request['action']
    if action not in {'sheets', 'read', 'edit'}:
        raise ValueError('Unsupported workbook action.')
    if action != 'sheets':
        c1, r1, c2, r2 = excel_bounds(request['address'])
    if action == 'edit':
        values = request['values']
        if not output or len(values) != r2-r1+1 or any(len(row) != c2-c1+1 for row in values):
            raise ValueError('Values must match the exact range dimensions and specify an output workbook.')
        for row in values:
            for value in row:
                if value is not None and type(value) not in {str, int, float, bool}:
                    raise ValueError('Unsupported cell value.')
                if isinstance(value, float) and not math.isfinite(value):
                    raise ValueError('Cell numbers must be finite.')
                if isinstance(value, str) and (len(value) > 32767 or value.lstrip().startswith(('=', '+', '-', '@'))):
                    raise ValueError('Cell text must fit Excel cell storage; new formulas are not supported.')
    inspect_archive(path)
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        book = load_workbook(path, data_only=False, keep_links=False, rich_text=True, read_only=action != 'edit')
    try:
        if action == 'sheets':
            return {'sheets': [{'id': s.title, 'name': s.title} for s in book], 'partial': False}
        sheet = book[request['sheet']]
        if action == 'edit':
            for merged in sheet.merged_cells.ranges:
                if not (merged.max_col < c1 or merged.min_col > c2 or merged.max_row < r1 or merged.min_row > r2):
                    raise ValueError('Edits intersecting merged cells are not supported.')
            for r, row in enumerate(request['values'], r1):
                for c, value in enumerate(row, c1):
                    if value is not None:
                        sheet.cell(r, c).value = value
            book.calculation = CalcProperties(fullCalcOnLoad=True, forceFullCalc=True)
            book.save(output)
        values, formats = [], []
        for row in sheet.iter_rows(min_row=r1, max_row=r2, min_col=c1, max_col=c2):
            values.append([serial(cell.value) for cell in row])
            formats.append([cell.number_format for cell in row])
        return {'address': sheet.title + '!' + request['address'],
                'values': values, 'numberFormat': formats,
                'calculation': 'Formulas are preserved, not evaluated. Open the updated workbook in Excel to recalculate.'}
    finally:
        book.close()


if __name__ == '__main__':
    try:
        result = process(Path(sys.argv[1]), json.load(sys.stdin), Path(sys.argv[2]) if len(sys.argv) > 2 else None)
        print(json.dumps(result, allow_nan=False))
    except Exception as error:
        print(json.dumps({'error': str(error)[:500]}))
        sys.exit(1)
