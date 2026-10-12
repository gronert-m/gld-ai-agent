"""Keep edits from installed commands in a separate development checkout."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import uuid


def development_root(source):
    root = os.environ.get("GLD_INSTALL_ROOT")
    if root and Path(source).resolve().is_relative_to((Path(root) / "releases").resolve()):
        return Path(root) / "development"
    return Path(source)


def ensure_development(source, git):
    root = os.environ.get("GLD_INSTALL_ROOT")
    if not root or Path(source).resolve() != (Path(root) / "development").resolve():
        return
    root = Path(root)
    # Import only inside a managed installation. Existing developer checkouts
    # retain their branch selection and never create this folder.
    from importlib.util import module_from_spec, spec_from_file_location
    import json
    state = json.loads((root / "current.json").read_text(encoding="utf-8"))
    manager = root / "releases" / state["active"] / "code/Codes/install/gld.py"
    spec = spec_from_file_location("_gld_install_manager", manager)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    with module.FileLock(root / "development.lock"):
        source = Path(source)
        if source.exists():
            if not (source / ".git").exists():
                raise RuntimeError("GLD's development folder already exists but is not a Git checkout.")
            return
        temporary = root / ("development-" + uuid.uuid4().hex)
        try:
            module.run([git, "clone", "--quiet", "--branch", "harmonization-2",
                        module.REPOSITORY, temporary])
            temporary.rename(source)
        except BaseException:
            import shutil
            shutil.rmtree(temporary, ignore_errors=True)
            raise
