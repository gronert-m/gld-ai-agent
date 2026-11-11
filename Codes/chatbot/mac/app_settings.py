"""Portable non-secret settings, with process variables taking precedence."""
import os
from pathlib import Path

from dotenv import dotenv_values
from app_credentials import check_private_file

BASE = Path(__file__).resolve().parent
KEYS = frozenset({
    'FOUNDRY_PROJECT_ENDPOINT', 'FOUNDRY_AGENT_NAME', 'AZURE_TENANT_ID',
    'FILES_ROOT', 'CHAT_STATE_DIR', 'CHAT_REMOTE_HOST', 'PORT',
    'STUDIO_PAGE', 'STUDIO_BOARDS_DIR',
})


def setting(key, default=''):
    if key not in KEYS:
        raise ValueError('Use the credential provider for secret settings.')
    if key in os.environ:
        return os.environ[key] or default
    path = BASE / '.env'
    if path.exists() or path.is_symlink():
        check_private_file(path)
        return dotenv_values(path, interpolate=False).get(key) or default
    return default
