"""Publish a reproducible do-file and a receipt that distinguishes real verification."""
from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path

import assembly_stata
from assembly_plan import _atomic_json

OWNER = 'gld-person-assembly-stata-v1'
SCRIPT = 'DatasetAssembly.do'
RECEIPT = 'assembly-stata.json'
REPORT = 'assembly-stata.md'


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _safe(root: Path) -> None:
    if root.is_symlink() or any((root / name).is_symlink() for name in (SCRIPT, RECEIPT, REPORT)):
        raise ValueError('Assembly script/report paths must not be symlinks')


def _write(root: Path, result: dict) -> None:
    _safe(root)
    root.mkdir(parents=True, exist_ok=True)
    _atomic_json(root / RECEIPT, result)
    lines = ['# Stata assembly reproduction', '', f"Status: {result['status']}", '',
             'The do-file reads raw sources, uses temporary intermediates, and saves to `stata-reproduced`.',
             'Only a verified result means Stata ran and its output matched the Python assembly.', '']
    lines += [f"- {i['severity']}: {i['message']}" for i in result.get('issues', [])]
    for row in result.get('outputs', []):
        lines.append(f"- {row['id']}: {row['rows']} rows; matched: {row['matched']}")
    (root / REPORT).write_text('\n'.join(lines) + '\n', encoding='utf-8')


def invalidate(output_dir: Path, *, preserve_script: bool = False) -> None:
    """Retire verification; classification-only runs keep the existing script."""
    root = Path(output_dir)
    receipt, script = root / RECEIPT, root / SCRIPT
    if root.is_symlink() or receipt.is_symlink():
        raise ValueError('Assembly directory and receipt must not be symlinks')
    if not receipt.exists():
        if preserve_script:
            # Describing relationships neither replaces nor verifies an
            # existing handwritten script, so it needs no ownership receipt.
            return
        if script.exists() or (root / REPORT).exists():
            raise ValueError('An unowned assembly do-file/report exists; move it before rebuilding')
        return
    previous = json.loads(receipt.read_text(encoding='utf-8'))
    if previous.get('managed_by') != OWNER:
        raise ValueError('An unowned assembly script receipt exists')
    previous.update(status='not_run', outputs=[], issues=[{
        'severity': 'blocking', 'message': 'A new preparation started; prior Stata verification is not current.'}])
    # Retire an owned receipt before inspecting other paths. A replaced script
    # or report must not leave an old successful verification marked current.
    _atomic_json(receipt, previous)
    _safe(root)
    if preserve_script:
        _write(root, previous)
        return
    changed = script.exists() and _sha(script) != previous.get('script_sha256')
    _write(root, previous)
    if changed:
        raise ValueError('The previous assembly do-file was edited; it was preserved')
    script.unlink(missing_ok=True)


def publish(plan: dict, assembly: dict, stata_dir: Path, output_dir: Path, *,
            durable_output_dir: Path | None = None, stata_executable=None,
            verify: bool = False, timeout: int = 300, workbook_reference: dict | None = None,
            verification_refusal: str = "") -> dict:
    """Generate first, then optionally run a fresh, isolated Stata reproduction."""
    root = Path(output_dir)
    invalidate(root)
    result = {'managed_by': OWNER, 'status': 'failed', 'script': SCRIPT,
              'plan_sha256': assembly.get('plan_sha256'),
              'source_fingerprints': assembly.get('source_fingerprints', {}),
              'workbook_metadata': workbook_reference or {'status': 'missing'},
              'outputs': [], 'issues': []}
    staging = None
    try:
        text = assembly_stata.generate_do(plan, assembly, stata_dir, durable_output_dir or root)
        root.mkdir(parents=True, exist_ok=True)
        _safe(root)
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', prefix='.assembly-do-',
                                         suffix='.tmp', dir=root, delete=False) as stream:
            staging = Path(stream.name)
            stream.write(text)
        staging.replace(root / SCRIPT)
        staging = None
        result.update(status='generated', script_sha256=_sha(root / SCRIPT))
        _write(root, result)
        if verify:
            if verification_refusal:
                result.update(status='failed', outputs=[])
                result['issues'].append({'severity': 'blocking', 'message': verification_refusal})
                _write(root, result)
                return result
            if not stata_executable:
                result.update(status='failed', outputs=[])
                result['issues'].append({'severity': 'blocking', 'message':
                    'Stata verification was requested but no Stata executable is available.'})
                _write(root, result)
                return result
            checked = assembly_stata.verify_do(plan, assembly, stata_dir, root,
                                               stata_executable, timeout=timeout)
            rows = checked.get('outputs', [])
            if checked.get('status') == 'verified':
                expected = {row['id']: row['rows'] for row in assembly['outputs']}
                actual = {row['id']: row['rows'] for row in rows}
                if (not expected or len(rows) != len(expected) or actual != expected
                        or not all(row.get('matched') is True for row in rows)
                        or any(issue.get('severity') == 'blocking' for issue in checked.get('issues', []))):
                    raise ValueError('Stata verification did not account for every expected output')
            elif checked.get('status') != 'failed':
                raise ValueError('Stata verifier returned an unsupported completion status')
            result.update(status=checked['status'], issues=checked.get('issues', []),
                          outputs=[{k: row[k] for k in ('id', 'rows', 'matched')} for row in rows])
        else:
            result['issues'].append({'severity': 'review', 'message':
                'Do-file generated; run prep with --verify-assembly to test it in Stata.'})
    except Exception as exc:
        result.update(status='failed', outputs=[])
        result['issues'].append({'severity': 'blocking', 'message':
                                f'{type(exc).__name__}: Stata assembly generation or verification failed.'})
    finally:
        if staging is not None:
            staging.unlink(missing_ok=True)
    _write(root, result)
    return result
