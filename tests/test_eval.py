from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from wapsi.evaluate import evaluate
from wapsi.fixtures import generate


class Evaluation(unittest.TestCase):
    def test_metric_counts_and_projection(self):
        with TemporaryDirectory() as folder:
            corpus = Path(folder) / "corpus"
            generate(corpus)
            metrics, dashboard = evaluate(corpus)
            self.assertEqual(metrics["statements"], 30)
            self.assertEqual({count["tp"] for count in metrics["by_issue"].values()}, {6})
            self.assertEqual({count["fp"] + count["fn"] for count in metrics["by_issue"].values()}, {0})
            self.assertEqual(metrics["clean"]["alerts"], 0)
            self.assertEqual(metrics["redaction"]["markers_planted"], metrics["redaction"]["markers_absent_after_parse"])
            self.assertGreater(dashboard["totals"]["recovered_paise"], 0)
            self.assertEqual(dashboard["totals"]["open_cases"], sum(case["open"] for case in dashboard["cases"]))
            self.assertTrue(all(case["next_review"] for case in dashboard["cases"] if case["open"]))
