"""Private-file check retained for local settings and Microsoft 365 tokens.

Model credentials belong to Codes/readiness/wb_auth.py, shared with WBA.
"""
import os
import stat


def check_private_file(path):
    if path.is_symlink():
        raise ValueError('Credential file must not be a symbolic link.')
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
        raise ValueError('Credential file must be owned by you and accessible only to you (mode 600).')
