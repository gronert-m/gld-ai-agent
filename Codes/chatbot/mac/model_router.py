"""Small, local routing policy. No extra model call, learned scores, or price claims."""
import re


COMPLEX = re.compile(r'\b(compare|analy[sz]e|audit|review|reconcile|debug|implement|plan|strategy|'
                     r'calculate|explain|reason|synthesi[sz]e|write|edit|create|merge|move|copy|'
                     r'rename|delete|modify|update|consolidate|contract|legal|medical|diagnos\w*)\b', re.I)
LOOKUP = re.compile(r'^(?:(?:please|can you|could you|would you)\s+)*'
                   r'(find|locate|search|list|show|open|read|where\b|how many\b|what is\b|what are\b|'
                   r'hi\b|hello\b|hey\b|thanks\b)', re.I)


def route_model(question, models, default, previous=None):
    available = {m['id'] for m in models}
    if default not in available:
        raise ValueError('No default chat model is available. Refresh models or reconnect Azure.')
    lookup = next((m['id'] for m in models if m.get('name', m['id']) == 'gpt-5'), default)
    text = question.strip()
    if len(available) == 1:
        model, reason = default, 'Only one chat model is available.'
    elif len(text) > 700 or COMPLEX.search(text):
        model, reason = default, 'Project default for analysis, changes, or a detailed request.'
    elif LOOKUP.search(text):
        model, reason = lookup, 'Lookup profile for a short lookup or ordinary chat.'
    elif previous in available and len(text.split()) <= 12:
        model, reason = previous, 'Kept the previous model for a short follow-up.'
    else:
        model, reason = default, 'Project default because the task is not clearly a simple lookup.'
    return {'mode': 'auto', 'model': model, 'reason': reason, 'strategy': 'local-rules-v1'}
