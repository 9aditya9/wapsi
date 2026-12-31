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
            # 31 statements since the past-window one was added on 31 December; each of the four
            # kinds now has seven true positives and no false ones.
            self.assertEqual(metrics["statements"], 31)
            self.assertEqual({kind: count["tp"] for kind, count in metrics["by_issue"].items()},
                             {"delayed_upi": 7, "duplicate_debit": 6, "fee_mismatch": 6,
                              "unwanted_autopay": 6})
            self.assertEqual({count["fp"] for count in metrics["by_issue"].values()}, {0})
            self.assertEqual({count["fp"] + count["fn"] for count in metrics["by_issue"].values()}, {0})
            self.assertEqual(metrics["clean"]["alerts"], 0)
            self.assertEqual(metrics["redaction"]["markers_planted"], metrics["redaction"]["markers_absent_after_parse"])
            self.assertGreater(dashboard["totals"]["recovered_paise"], 0)
            self.assertEqual(dashboard["totals"]["open_cases"], sum(case["open"] for case in dashboard["cases"]))
            self.assertTrue(all(case["next_review"] for case in dashboard["cases"] if case["open"]))
