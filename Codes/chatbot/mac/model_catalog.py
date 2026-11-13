"""Requested model labels; deployment discovery remains the source of availability."""
REQUESTED = {
    'gpt-6.1-sol': ('GPT-6.1 Sol', 'OpenAI'),
    'gpt-5.6-sol': ('GPT-5.6 Sol', 'OpenAI'),
    'claude-opus-5-5': ('Claude Opus 5.5', 'Anthropic'),
    'claude-sonnet-5-5': ('Claude Sonnet 5.5', 'Anthropic'),
}


def describe(deployment, model_name, publisher='', default=False):
    label, provider = REQUESTED.get(model_name, (model_name, publisher))
    anthropic = provider.lower() == 'anthropic' or model_name.startswith('claude-')
    return {'id': deployment, 'name': model_name, 'label': label if deployment == model_name else f'{label} ({deployment})',
            'provider': 'Anthropic' if anthropic else provider or 'OpenAI',
            'api': 'claude_messages' if anthropic else 'responses', 'default': default}


def pending_models(deployments, discovery_ok=True):
    deployed = {m['name'] for m in deployments}
    return [{'id': name, 'name': name, 'label': label, 'provider': provider,
             'reason': 'Not deployed in this project' if discovery_ok else 'Deployment status unavailable'}
            for name, (label, provider) in REQUESTED.items() if name not in deployed]
