"""The demo command runs on a fresh checkout and prints the numbers it claims."""
import io
import unittest
from contextlib import redirect_stdout

from wapsi.__main__ import demo


class Demo(unittest.TestCase):
    def setUp(self):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            demo()
        self.output = buffer.getvalue()

    def test_it_reports_the_planted_and_clean_numbers(self):
        self.assertIn("planted issues found: 24 of 24", self.output)
        self.assertIn("alerts on clean statements: 0 across 6", self.output)
        self.assertIn("identifiers absent from output: 132 of 132", self.output)

    def test_it_reports_money_in_rupees(self):
        self.assertIn("money found: 1138.77", self.output)
        self.assertIn("compensation unpaid: 4600.00", self.output)
        self.assertIn("open cases: 24", self.output)

    def test_it_walks_one_case_with_its_timeline(self):
        self.assertIn("one case, end to end:", self.output)
        self.assertIn("RBI reversal deadline in fixture", self.output)
        self.assertIn("Linked reversal posted", self.output)

    def test_it_says_which_claims_are_not_late_yet(self):
        self.assertIn("payments inside their deadline, no reversal yet:", self.output)


if __name__ == "__main__":
    unittest.main()
