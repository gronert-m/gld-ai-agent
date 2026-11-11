"""Analysis smoke tests and offline checks of the pinned runtime dependency tree."""
from importlib import metadata
from pathlib import Path
import sys
import unittest

from packaging.markers import default_environment
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from check_analysis import AnalysisChecks

ANALYSIS = {"statsmodels", "scipy", "scikit-learn", "matplotlib", "duckdb"}
INSTALL = HERE.parent / "install"


def requirements(filename):
    return [Requirement(line) for line in (INSTALL / filename).read_text().splitlines()
            if line.strip() and not line.lstrip().startswith("#")]


class AnalysisDependencyChecks(unittest.TestCase):
    def test_direct_pins_match_lock_and_installed_runtime(self):
        inputs = {canonicalize_name(req.name): req for req in requirements("requirements.in")}
        locked = {canonicalize_name(req.name): req for req in requirements("requirements.lock")}
        for name in ANALYSIS | {"numpy", "pandas"}:
            with self.subTest(package=name):
                self.assertIn(name, inputs)
                self.assertIn(name, locked)
                self.assertIsNone(inputs[name].marker)
                self.assertIsNone(locked[name].marker)
                self.assertEqual(inputs[name].specifier, locked[name].specifier)
                self.assertEqual(1, len(locked[name].specifier))
                self.assertEqual("==", next(iter(locked[name].specifier)).operator)
                self.assertIn(metadata.version(name), locked[name].specifier)
        self.assertEqual("==2.2.6", str(locked["numpy"].specifier))
        self.assertEqual("==2.2.3", str(locked["pandas"].specifier))

    def test_analysis_transitives_are_pinned_for_all_targets(self):
        for platform, machine in (("win32", "AMD64"), ("darwin", "arm64")):
            for version in ("3.12", "3.13"):
                environment = {**default_environment(), "sys_platform": platform,
                               "os_name": "nt" if platform == "win32" else "posix",
                               "platform_system": "Windows" if platform == "win32" else "Darwin",
                               "platform_machine": machine, "python_version": version,
                               "python_full_version": version + ".0", "extra": ""}
                locked = {canonicalize_name(req.name): req for req in requirements("requirements.lock")
                          if req.marker is None or req.marker.evaluate(environment)}
                pending, visited = list(ANALYSIS), set()
                while pending:
                    name = canonicalize_name(pending.pop())
                    if name in visited:
                        continue
                    visited.add(name)
                    with self.subTest(platform=platform, python=version, package=name):
                        self.assertIn(name, locked)
                        pins = list(locked[name].specifier)
                        self.assertEqual(1, len(pins))
                        self.assertEqual("==", pins[0].operator)
                        self.assertNotIn("*", pins[0].version)
                        installed = metadata.distribution(name)
                        self.assertEqual(pins[0].version, installed.version)
                        python_spec = installed.metadata.get("Requires-Python")
                        if python_spec:
                            from packaging.specifiers import SpecifierSet
                            self.assertIn(version + ".0", SpecifierSet(python_spec))
                        for raw in installed.requires or []:
                            dependency = Requirement(raw)
                            if dependency.marker and not dependency.marker.evaluate(environment):
                                continue
                            child = canonicalize_name(dependency.name)
                            self.assertIn(child, locked, raw)
                            self.assertIn(metadata.version(child), dependency.specifier, raw)
                            pending.append(child)


if __name__ == "__main__":
    unittest.main()
