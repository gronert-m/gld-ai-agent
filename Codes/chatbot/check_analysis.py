"""Offline analysis checks using synthetic data; no sign-in or model calls.

Run with the installed Python, or add --sandbox on Mac to exercise the actual
local_execution policy. Sandbox failures are reported without an unsafe retry.
"""
from pathlib import Path
import argparse
import os
import sys
import tempfile
import unittest
from unittest.mock import patch


class AnalysisChecks(unittest.TestCase):
    def test_statsmodels_regression_and_formula(self):
        import numpy as np
        import pandas as pd
        import statsmodels.api as sm
        import statsmodels.formula.api as smf

        data = pd.DataFrame({"x": np.arange(8, dtype=float)})
        data["y"] = 2 + 3 * data["x"]
        matrix = sm.OLS(data["y"], sm.add_constant(data[["x"]])).fit()
        formula = smf.ols("y ~ x", data=data).fit()
        for result in (matrix, formula):
            np.testing.assert_allclose(result.params, [2, 3], atol=1e-10)
            np.testing.assert_allclose(result.predict(), data["y"], atol=1e-10)
            self.assertAlmostEqual(1.0, result.rsquared)

    def test_scipy_linear_algebra_and_statistics(self):
        import numpy as np
        from scipy import linalg, stats

        np.testing.assert_allclose(linalg.solve([[3, 1], [1, 2]], [9, 8]), [2, 3])
        regression = stats.linregress([0, 1, 2, 3, 4], [2, 5, 8, 11, 14])
        self.assertAlmostEqual(3.0, regression.slope)
        self.assertAlmostEqual(2.0, regression.intercept)
        self.assertLess(regression.pvalue, 1e-10)

    def test_sklearn_fit_and_predict(self):
        import numpy as np
        import pandas as pd
        from sklearn.linear_model import LinearRegression
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler

        data = pd.DataFrame({"x": np.arange(8, dtype=float)})
        model = make_pipeline(StandardScaler(), LinearRegression(n_jobs=1))
        model.fit(data, 2 + 3 * data["x"])
        predictions = model.predict(pd.DataFrame({"x": [8.0, 9.0]}))
        np.testing.assert_allclose(predictions, [26, 29], atol=1e-10)

    def test_matplotlib_png(self):
        with tempfile.TemporaryDirectory(prefix="gld-analysis-plot-") as scratch:
            root = Path(scratch)
            with patch.dict(os.environ, {"MPLBACKEND": "Agg", "MPLCONFIGDIR": str(root / "cache")}):
                from matplotlib.backends.backend_agg import FigureCanvasAgg
                from matplotlib.figure import Figure
                from PIL import Image

                figure = Figure(figsize=(4, 3), dpi=100)
                FigureCanvasAgg(figure)
                axes = figure.subplots()
                axes.plot([0, 1, 2, 3], [2, 5, 8, 11], marker="o")
                axes.set(xlabel="Synthetic x", ylabel="Synthetic y")
                png = root / "analysis.png"
                figure.savefig(png, format="png")
                self.assertTrue(png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
                with Image.open(png) as rendered:
                    self.assertEqual("PNG", rendered.format)
                    self.assertEqual((400, 300), rendered.size)
                    rendered.load()
                    self.assertTrue(any(low < high for low, high in rendered.convert("RGB").getextrema()))

    def test_duckdb_sql(self):
        import duckdb

        with duckdb.connect(":memory:", config={"threads": 1, "enable_external_access": False}) as database:
            result = database.execute("SELECT SUM(i) FROM range(5) AS synthetic(i)").fetchone()
        self.assertEqual((10,), result)

    def test_duckdb_pandas_query(self):
        import duckdb
        import pandas as pd

        data = pd.DataFrame({"group_name": ["a", "a", "b"], "value": [1.0, 3.0, 8.0]})
        with duckdb.connect(":memory:", config={"threads": 1, "enable_external_access": False}) as database:
            database.register("synthetic", data)
            result = database.execute(
                "SELECT group_name, COUNT(*) AS n, AVG(value) AS mean "
                "FROM synthetic GROUP BY group_name ORDER BY group_name"
            ).fetchdf()
        self.assertEqual([
            {"group_name": "a", "n": 2, "mean": 2.0},
            {"group_name": "b", "n": 1, "mean": 8.0},
        ], result.to_dict("records"))


def run_sandbox_checks():
    if sys.platform != "darwin":
        raise SystemExit("Analysis sandbox checks require macOS.")
    here = Path(__file__).resolve().parent
    sys.path.insert(0, str(here / "mac"))
    from local_execution import ExecutionTools

    with tempfile.TemporaryDirectory(prefix="gld-analysis-check-") as scratch:
        execution = ExecutionTools([], excluded=here, state=Path(scratch) / "state",
                                   mode="auto", allow_publish=False)
        try:
            if not execution.available:
                print(execution.unavailable_reason, file=sys.stderr)
                return 1
            source = Path(__file__).read_text(encoding="utf-8")
            failed = False
            # Separate workers keep a native-library crash from hiding later checks.
            for name in unittest.defaultTestLoader.getTestCaseNames(AnalysisChecks):
                argv = ["check_analysis.py", "--test", name]
                code = "import sys\nsys.argv = " + repr(argv) + "\n" + source
                result = execution.run_python(code, inputs=[], duration_seconds=120)
                for stream in ("stdout", "stderr"):
                    print(result.get(stream, ""), end="", file=getattr(sys, stream))
                if not result["ok"]:
                    failed = True
                    print(f"Sandbox {name}: {result['status']} (returncode={result.get('returncode')})",
                          file=sys.stderr)
            return int(failed)
        finally:
            execution.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sandbox", action="store_true", help="Run in the actual Mac execution sandbox.")
    parser.add_argument("--test", choices=unittest.defaultTestLoader.getTestCaseNames(AnalysisChecks),
                        help="Run one installed-runtime check.")
    args = parser.parse_args()
    if args.sandbox and args.test:
        parser.error("--sandbox runs every check in its own worker; do not combine with --test.")
    if args.sandbox:
        return run_sandbox_checks()
    suite = (unittest.TestSuite([AnalysisChecks(args.test)]) if args.test else
             unittest.defaultTestLoader.loadTestsFromTestCase(AnalysisChecks))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return int(not result.wasSuccessful())


if __name__ == "__main__":
    raise SystemExit(main())
