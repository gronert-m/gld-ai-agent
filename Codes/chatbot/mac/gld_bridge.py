"""Pinned GLD audit registry; execution stays in a bounded local child process."""
import json
import os
from pathlib import Path
import subprocess
import sys

VENDOR = Path(__file__).resolve().parent / 'vendor' / 'gld'
sys.path.insert(0, str(VENDOR))
from registry import ToolRegistry
from audit_pack import gld_pack
import household_guard
# A file that holds row values (Work/harmonization/approved-values) gets the
# same refusal as the household list. The vendored copy equals
# Codes/readiness/row_values_guard.py. tests/test_row_values_mac.py keeps the
# two the same.
import row_values_guard


def catalog():
    registry = ToolRegistry(gate=lambda *_: False)
    gld_pack(registry, Path.cwd())
    return [{'type': 'function', 'name': s['name'], 'description': s['description'],
             'parameters': s['input_schema'], 'strict': False} for s in registry.schemas()]


GLD_TOOLS = catalog()


def run(root, excluded, name, args):
    payload = {'root': str(root), 'excluded': [str(p) for p in excluded], 'name': name, 'args': args}
    result = subprocess.run([sys.executable, '-B', __file__], input=json.dumps(payload),
                            capture_output=True, text=True, timeout=30, check=True,
                            env={k: v for k, v in os.environ.items() if k in {'PATH', 'SYSTEMROOT', 'LANG'}})
    return json.loads(result.stdout)


if __name__ == '__main__':
    from file_tools import FileTools
    import safety
    import gld_audit
    import gld_folders
    import stata_analysis
    import classifications
    data = json.load(sys.stdin)
    scope = FileTools(data['root'], data['excluded'][0])
    excluded = [Path(p).resolve() for p in data['excluded']]

    def resolve(workspace, cwd=None):
        candidate = Path(cwd) if cwd else Path('.')
        if candidate.is_absolute():
            candidate = candidate.relative_to(scope.root)
        target = scope.scoped_path(str(candidate), allow_root=True)
        if any(target.is_relative_to(p) for p in excluded):
            raise ValueError('Protected app data is outside tool scope.')
        household_guard.check(str(candidate), target)
        row_values_guard.check(str(candidate), target)
        if target.is_file() and target.stat().st_size > 12 * 1024 * 1024:
            raise ValueError('File exceeds the reading limit.')
        return target

    def inside(path, workspace):
        try:
            resolve(workspace, str(path))
            return True
        except (ValueError, OSError):
            return False

    # Keep the original algorithms but apply this app's stricter no-symlink scope.
    for module in (safety, gld_audit, gld_folders, stata_analysis, classifications):
        if hasattr(module, 'resolve_inside_workspace'):
            module.resolve_inside_workspace = resolve
        if hasattr(module, 'is_inside_workspace'):
            module.is_inside_workspace = inside
    registry = ToolRegistry(gate=lambda *_: False)
    gld_pack(registry, scope.root)
    output = registry.execute(data['name'], data['args'])
    try:
        result = json.loads(output)
    except ValueError:
        result = {'text': output, 'possibly_truncated': True}
    print(json.dumps(result))
