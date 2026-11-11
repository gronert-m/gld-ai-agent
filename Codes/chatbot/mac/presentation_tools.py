"""Strict chart data and a shared dispatcher for independently enabled tools."""
import json
import math
from jsonschema import Draft202012Validator
from file_tools import definition

CHART = definition('create_chart', 'Display a report-style bar or line chart with a consulting blue/gray palette, direct labels and a complete PNG download. Use a concise, evidence-supported title; use only retrieved or user-provided measurements, preserve units, and name the source. Put metric/time context in subtitle and limitations in note when useful. Preserve missing observations as null, never zero. This does not change files.', {
    'title': {'type': 'string', 'minLength': 1, 'maxLength': 150},
    'type': {'type': 'string', 'enum': ['bar', 'line']},
    'labels': {'type': 'array', 'minItems': 1, 'maxItems': 50, 'items': {'type': 'string', 'maxLength': 100}},
    'series': {'type': 'array', 'minItems': 1, 'maxItems': 4, 'items': {
        'type': 'object', 'additionalProperties': False,
        'properties': {'name': {'type': 'string', 'maxLength': 100},
                       'values': {'type': 'array', 'minItems': 1, 'maxItems': 50, 'items': {'type': ['number', 'null']}}},
        'required': ['name', 'values']}},
    'unit': {'type': 'string', 'maxLength': 100},
    'source': {'type': 'string', 'minLength': 1, 'maxLength': 500},
    'subtitle': {'type': 'string', 'maxLength': 200},
    'note': {'type': 'string', 'maxLength': 500},
}, ['title', 'type', 'labels', 'series', 'unit', 'source'])


class PresentationTools:
    schemas = [CHART]
    files_enabled = False
    approval_wait_seconds = 0

    def __init__(self):
        self.events = []

    def execute(self, name, arguments):
        try:
            if name != 'create_chart' or not isinstance(arguments, str) or len(arguments) > 16000:
                raise ValueError('Invalid chart request.')
            args = json.loads(arguments)
            Draft202012Validator(CHART['parameters']).validate(args)
            for series in args['series']:
                if len(series['values']) != len(args['labels']):
                    raise ValueError('Each series must match the number of labels.')
                if any(value is not None and not math.isfinite(value) for value in series['values']):
                    raise ValueError('Chart values must be finite.')
            result = {'ok': True, 'chart': args}
        except Exception:
            result = {'ok': False, 'error': 'Invalid chart. Use 1-50 labels, matching numeric series, units, and a source.'}
        self.events.append({'tool': name, 'result': result})
        return json.dumps(result, ensure_ascii=False)


class ToolBundle:
    def __init__(self, *groups):
        self.groups = [g for g in groups if g is not None]
        self.dispatch = {s['name']: g for g in self.groups for s in g.schemas}
        self.schemas = [s for g in self.groups for s in g.schemas]
        self.events = []
        self.files_enabled = any(getattr(g, 'files_enabled', True) for g in self.groups)

    @property
    def approval_wait_seconds(self):
        return sum(getattr(g, 'approval_wait_seconds', 0) for g in self.groups)

    def execute(self, name, arguments):
        group = self.dispatch.get(name)
        if group is None:
            return json.dumps({'error': 'This tool is not enabled.'})
        result = group.execute(name, arguments)
        self.events.append(group.events[-1])
        return result
