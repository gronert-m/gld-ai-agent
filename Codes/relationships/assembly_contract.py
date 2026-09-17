"""Load the shared contracts used by tools, prompts and local validators."""
from copy import deepcopy
import json
from pathlib import Path

SCHEMAS = Path(__file__).parent / 'schemas'


def load_schema(name: str) -> dict:
    if name not in {'assembly-plan', 'assembly-result', 'coverage-check', 'identity-input',
                    'reshape-input', 'workbook-input'}:
        raise ValueError('unknown assembly contract')
    return json.loads((SCHEMAS / (name + '.schema.json')).read_text(encoding='utf-8'))


def input_schema(name: str) -> dict:
    schema = deepcopy(load_schema(name))
    schema.pop('$schema', None)
    schema.pop('title', None)
    return schema


def validate(name: str, value: dict) -> None:
    import jsonschema
    errors = sorted(jsonschema.Draft202012Validator(load_schema(name)).iter_errors(value),
                    key=lambda error: '/'.join(str(part) for part in error.absolute_path))
    if errors:
        error = errors[0]
        # Validation messages can stringify an offending value. Expose only
        # the field path and violated rule at a model/report boundary.
        location = '/'.join(str(part) for part in error.absolute_path) or '<root>'
        raise ValueError(f'{name}: invalid {location} ({error.validator})')
