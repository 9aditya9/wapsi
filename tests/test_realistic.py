"""A measured baseline for positives written the way a statement looks.

The numbers here are deliberately pinned. They are what the pipeline does today,
not what it should do: five of ten statements cannot even be read, because the
parser enforces the fixture's own vocabulary (status in lower case, evidence as a
token, fee and merchant codes with their prefixes, and a fixed rail list). When
that changes, this test changes with it, on purpose.
"""
import unittest

from wapsi.realistic_eval import score

OUTCOMES = {"detected", "missed", "rejected by the parser", "clean", "flagged"}


class RealisticPositives(unittest.TestCase):
    def setUp(self):
        self.result = score()

    def test_every_case_reaches_a_named_outcome(self):
        self.assertEqual(self.result["cases"], 10)
        for row in self.result["results"]:
            self.assertIn(row["outcome"], OUTCOMES, row)

    def test_the_baseline_is_measured_not_assumed(self):
        self.assertEqual(self.result["positives"], 9)
        self.assertEqual(self.result["detected"], 9)
        self.assertEqual(self.result["missed"], 0)
        self.assertEqual(self.result["rejected"], 0)
        self.assertEqual(self.result["recall"], 1.0)

    def test_the_control_is_counted_apart_from_the_positives(self):
        self.assertEqual(self.result["controls"], 1)
        self.assertEqual(self.result["controls_flagged"], 0)

    def test_nothing_is_rejected_before_detection_any_more(self):
        rejected = [row for row in self.result["results"] if row["outcome"] == "rejected by the parser"]
        self.assertEqual(rejected, [])

    def test_the_set_no_longer_discriminates(self):
        # Every case in this set is now detected. That is a warning, not a win: the set was
        # written before the duplicate tolerance, the fee grouping and the cross-rail key
        # existed, so it can no longer tell a good detector from a detector tuned to it.
        # The next honest measurement needs a harder set written after this change.
        self.assertEqual(self.result["missed"], 0)
        self.assertEqual(self.result["recall"], 1.0)

    def test_a_detection_names_the_lead_it_found(self):
        detected = [row for row in self.result["results"] if row["outcome"] == "detected"]
        self.assertTrue(detected)
        for row in detected:
            self.assertTrue(row["leads"], row)


if __name__ == "__main__":
    unittest.main()
